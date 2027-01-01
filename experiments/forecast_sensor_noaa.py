"""Reproduce the fixed NOAA historical sensor replay from a normalized public data slice.

Use --extract with a directory of original GHCN-Daily by-station .csv.gz files
to reconstruct the exact slice. Replay needs only the pinned slice and protocol.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import hashlib
import json
from pathlib import Path

from foresight_forecast import digest, load, save_new
from foresight_sensors import SCHEMA

ROOT = Path(__file__).parent
PROTOCOL = ROOT / 'forecast_sensor_noaa_protocol.json'
PIN = 'c2d7e595c6e1f0f1f6c3f7a30b31550a3d538130695df81fe4b9c41054424401'
FIELDS = ['station', 'date', 'element', 'value', 'mflag', 'qflag', 'sflag', 'observation_time']


def sha256_file(p):
    sha = hashlib.sha256()
    with Path(p).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            sha.update(chunk)
    return sha.hexdigest()


def protocol():
    if sha256_file(PROTOCOL) != PIN:
        raise ValueError('pinned protocol bytes do not match')
    return load(PROTOCOL)


def extract(raw_dir, output, manifest_out):
    p = protocol()
    start, end = [s.replace('-', '') for s in p['raw_data_range']]
    rows = []
    raw = []
    for sid in p['station_ids']:
        fp = Path(raw_dir) / (sid + '.csv.gz')
        raw.append({'station': sid, 'url': p['data_url_template'].format(station=sid),
                    'sha256': sha256_file(fp), 'bytes': fp.stat().st_size})
        with gzip.open(fp, 'rt', newline='') as f:
            for r in csv.reader(f):
                if len(r) != 8:
                    raise ValueError(f'unexpected raw row shape {len(r)}')
                if (r[0] == sid and r[2] == p['element'] and start <= r[1] <= end):
                    rows.append(r)
    rows.sort(key=lambda r: (r[0],r[1]))
    if len({(r[0],r[1],r[2]) for r in rows}) != len(rows):
        raise ValueError('duplicate station/date/element in source archive')
    with Path(output).open('x', newline='', encoding='ascii') as f:
        writer=csv.writer(f, lineterminator='\n'); writer.writerow(FIELDS); writer.writerows(rows)
    manifest = {
      'study_id': p['study_id'], 'protocol_sha256': PIN, 'protocol_pin_commit': '710f0a0749a1a5ec5b8a18f54844f7ef65163748',
      'retrieval_day_utc': '2027-01-01', 'raw_downloads': raw,
      'normalized_slice_sha256': sha256_file(output), 'normalized_slice_bytes': Path(output).stat().st_size,
      'normalized_slice_rows': len(rows), 'selection': [p['raw_data_range'],p['station_ids'],p['element']],
      'normalized_format': 'Original by-station CSV rows (TMAX, date-range, three US stations only), header added, sorted by (station,date), LF; flags retained.',
      'data_source': 'NOAA National Centers for Environmental Information (GHCN-Daily, DOI 10.7289/V5D21VHZ).',
      'documentation': ['https://www.ncei.noaa.gov/products/land-based-station/global-historical-climatology-network-daily',
                        'https://www.ncei.noaa.gov/metadata/geoportal/rest/metadata/item/gov.noaa.ncdc%3AC00861/html',
                        'https://www.ncei.noaa.gov/pub/data/ghcn/daily/readme.txt'],
      'rights': 'Public US-station NOAA archive observation subset; no third-party text or private data. Source credited; license of software separate from data.',
      'vintage': 'Current reconstructed archive snapshot, no historical availability timestamps; mask is a modeled assumption, not proven.'
    }
    save_new(manifest_out, manifest)
    return manifest


def midday(day):
    return day.isoformat() + 'T12:00:00Z'


def build(slice_path, manifest_path):
    p = protocol()
    manifest = load(manifest_path)
    if manifest['protocol_sha256'] != PIN or manifest['normalized_slice_sha256'] != sha256_file(slice_path):
        raise ValueError('slice or protocol digest mismatch')
    values = {}
    observations = []
    with Path(slice_path).open(newline='', encoding='ascii') as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != FIELDS:
            raise ValueError('unexpected normalized header')
        for r in reader:
            sid = r['station']
            day = dt.datetime.strptime(r['date'], '%Y%m%d').date()
            if sid not in p['station_ids'] or r['element'] != p['element'] or not p['raw_data_range'][0] <= day.isoformat() <= p['raw_data_range'][1]:
                raise ValueError('row outside frozen protocol')
            if (sid, day) in values:
                raise ValueError('duplicate data row')
            raw = int(r['value'])
            value = None if r['qflag'].strip() or raw == -9999 else raw
            values[sid,day] = value
            root = f'{sid}:{r["date"]}:{p["element"]}'
            observations.append({'root_id':root,'source_id':sid,
                'observed_at':day.isoformat()+'T00:00:00Z',
                'known_at':midday(day+dt.timedelta(days=3)), 'value':value,
                'reference':p['data_url_template'].format(station=sid)+'#'+root})
    if len(values) != manifest['normalized_slice_rows']:
        raise ValueError('normalized row count mismatch')
    config_fields = ['max_age_days','anomaly_window_count','anomaly_min_history','anomaly_weak_z',
                     'anomaly_strong_z','rolling_training_days','prior_alpha','prior_season_strength',
                     'lr_alpha','lr_min_per_class','lr_bucket_shrink_strength','max_abs_log_lr']
    config = {k:p[k] for k in config_fields}
    config['primary_source_id'] = p['target_station']
    catalog = [{'id':sid,'physical_series':sid+':TMAX','reference':p['data_url_template'].format(station=sid),
        'group_id':p['catalog_group'],'unit':p['units'],'threshold':p['threshold'],
        'weak_margin':p['weak_margin'],'anomaly_scale_floor':p['anomaly_scale_floor']} for sid in p['station_ids']]
    cases = []
    for phase in ('train','test'):
        start, end=[dt.date.fromisoformat(x) for x in p['training_issues' if phase=='train' else 'test_issues']]
        day=start
        while day<=end:
            target=day+dt.timedelta(days=1)
            raw = values.get((p['target_station'], target))
            resolution = None if raw is None else {'value':raw>=p['threshold'],
                 'known_at':midday(target+dt.timedelta(days=3)),
                 'reference':p['data_url_template'].format(station=p['target_station'])+'#'+p['target_station']+':'+target.strftime('%Y%m%d')+':TMAX'}
            cases.append({'id':'NYCTMAX-'+day.isoformat(),'scenario_id':p['study_id'],'phase':phase,
                'issued_at':midday(day),'deadline':target.isoformat()+'T23:59:59Z','outcome':resolution})
            day += dt.timedelta(days=1)
    return {'schema':SCHEMA,'study_id':p['study_id'],'mode':p['mode'],
            'availability_basis':p['observation_availability_assumption']+' '+p['resolution_availability_assumption']+
                ' Normalized archive slice SHA256: '+manifest['normalized_slice_sha256'],
            'scenarios':[{'id':p['study_id'],'yes':'Central Park TMAX >=25°C next calendar day',
                'no':'Central Park TMAX <25°C next calendar day','resolution_rule':p['target']}],
            'config':config,'catalog':catalog,'observations':observations,'cases':cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    e=sub.add_parser('extract')
    e.add_argument('raw',type=Path); e.add_argument('slice',type=Path); e.add_argument('manifest',type=Path)
    b=sub.add_parser('build')
    b.add_argument('slice',type=Path); b.add_argument('manifest',type=Path); b.add_argument('output',type=Path)
    args=parser.parse_args()
    if args.command=='extract':
        print(json.dumps(extract(args.raw,args.slice,args.manifest),sort_keys=True))
    else:
        ds=build(args.slice,args.manifest)
        save_new(args.output,ds)
        print(digest(ds))

if __name__ == '__main__':
    main()
