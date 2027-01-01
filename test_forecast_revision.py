import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from foresight_forecast import freeze, digest, text_digest
from foresight_revision import revise, replay, score_revisions
from test_forecast_contract import spec, record, resolution, ISSUE, DUE, EVAL

T1='2026-01-02T00:00:00Z'
T2='2026-01-03T00:00:00Z'
T3='2026-01-04T00:00:00Z'


def new_record(i='s2', when=T1, kind='source', parents=None):
    r=record(i,'Observed new counterevidence.')
    r['known_at']=when
    r['published_at']=when
    r['kind']=kind
    if kind!='source':
        r.pop('origin')
        if parents is not None:r['parents']=parents
    return r


def group(i='g2', ids=None, lr=.3333333333333333):
    return {'id':i,'source_ids':ids or ['s2'],'likelihood_ratio':lr,'basis':'explicit assessed counterevidence'}


class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.base=freeze(spec(),ISSUE)
        self.h=self.base['sha256']
        self.old=copy.deepcopy(self.base['payload']['spec']['questions'][0]['groups'])
        self.patch={'question_id':'a','reason':'new material counterevidence','outcome_status':'UNRESOLVED',
                    'new_evidence':[new_record()], 'source_revisions':[], 'groups':self.old+[group()]}

    def rev(self, patch=None, chain=None, head=None, t=T1, base=None):
        p=base or self.base
        return revise(p,p['sha256'],chain or [],head or p['sha256'],patch or self.patch,t)

    def test_correct_then_reinforce_no_overwrite(self):
        old=copy.deepcopy(self.base)
        c=self.rev()
        self.assertAlmostEqual(c[0]['payload']['previous_probability'],.75)
        self.assertAlmostEqual(c[0]['payload']['forecast']['forecast_probability'],.5)
        h=c[0]['sha256']
        p=copy.deepcopy(self.patch)
        p['new_evidence']=[new_record('s3',T2)]
        p['groups']+= [group('g3',['s3'],2)]
        c2=self.rev(p,c,h,T2)
        self.assertEqual(c,c2[:1])
        self.assertEqual(self.base,old)
        self.assertAlmostEqual(c2[-1]['payload']['forecast']['forecast_probability'],2/3)
        _,state,_=replay(self.base,self.h,c2,c2[-1]['sha256'])
        self.assertEqual(len(state['a']['versions']),3)
        for k in ('question','yes_rule','no_rule','deadline','resolution_source','prior'):
            self.assertEqual(state['a']['spec'][k],old['payload']['spec']['questions'][0][k])

    def test_repeat_copy_inert(self):
        p=copy.deepcopy(self.patch)
        p['new_evidence']=[new_record(kind='reprint',parents=['s1'])]
        p['groups']=self.old
        c=self.rev(p)
        self.assertEqual(c[-1]['payload']['forecast']['forecast_probability'],.75)
        p['groups']+= [group()]
        with self.assertRaises(ValueError):self.rev(p)

    def test_no_information_no_revision(self):
        p=copy.deepcopy(self.patch);p['new_evidence']=[]
        p['groups']=self.old
        with self.assertRaises(ValueError):self.rev(p)

    def test_old_knowledge_future_knowledge(self):
        for when in (ISSUE,T2):
            p=copy.deepcopy(self.patch);p['new_evidence']=[new_record(when=when)]
            with self.assertRaises(ValueError):self.rev(p)

    def test_no_mutating_unrelated_groups_or_criteria(self):
        p=copy.deepcopy(self.patch);p['groups'][0]['likelihood_ratio']=.1
        with self.assertRaises(ValueError):self.rev(p)
        p=copy.deepcopy(self.patch);p['deadline']=T3
        with self.assertRaises(ValueError):self.rev(p)
        p=copy.deepcopy(self.patch);p['groups']=p['groups'][1:]
        with self.assertRaises(ValueError):self.rev(p)
        p=copy.deepcopy(self.patch);p['groups'][0]['source_ids']=['s2']
        with self.assertRaises(ValueError):self.rev(p)

    def test_no_known_outcome_or_deadline(self):
        with self.assertRaises(ValueError):self.rev(t=DUE)
        p=copy.deepcopy(self.patch);p['outcome_status']='YES'
        with self.assertRaises(ValueError):self.rev(p)

    def test_related_new_evidence_reweights_group_once(self):
        p=copy.deepcopy(self.patch)
        p['groups']=[group('g1',['s1','s2'],1.5)]
        c=self.rev(p); self.assertAlmostEqual(c[-1]['payload']['forecast']['forecast_probability'],.6)
        self.assertEqual(len(c[-1]['payload']['forecast']['contributions']),1)

    def test_source_correction_replaces_not_multiplies(self):
        s=spec(); q=s['questions'][0]
        q['evidence'].append(new_record('echo',ISSUE,'reprint',['s1']))
        q['evidence'].append(new_record('echo2',ISSUE,'reprint',['echo']))
        b=freeze(s,ISSUE)
        old=q['evidence'][0]
        corrected=copy.deepcopy(old);corrected.update(text='Source explicitly withdrawn.', known_at=T1,published_at=T1)
        p=copy.deepcopy(self.patch);p['new_evidence']=[]
        p['source_revisions']=[{'source_id':'s1','expected_text_sha256':text_digest(old['text']),'replacement':corrected}]
        p['groups']=[group('g1',['s1'],1)]
        c=self.rev(p,base=b)
        self.assertEqual(c[0]['payload']['retired_derived_ids'],['echo','echo2'])
        self.assertEqual(c[0]['payload']['forecast']['forecast_probability'],.5)
        _, state, _=replay(b,b['sha256'],c,c[0]['sha256'])
        self.assertEqual([x['id'] for x in state['a']['spec']['evidence']],['s1'])
        self.assertEqual(b['payload']['spec']['questions'][0]['evidence'][0],old)
        self.assertEqual(state['a']['spec']['evidence'][0]['origin'],old['origin'])
        p2=copy.deepcopy(self.patch);p2['new_evidence']=[new_record('echo',T2)]
        p2['groups']=p['groups']
        with self.assertRaises(ValueError):self.rev(p2,c,c[0]['sha256'],T2,base=b)

    def test_source_revision_guards(self):
        old=spec()['questions'][0]['evidence'][0]
        corrected=copy.deepcopy(old);corrected.update(text='corrected',known_at=T1,published_at=T1)
        p=copy.deepcopy(self.patch);p['new_evidence']=[]
        p['source_revisions']=[{'source_id':'s1','expected_text_sha256':'0'*64,'replacement':corrected}]
        p['groups']=[group('g1',['s1'],1)]
        with self.assertRaises(ValueError):self.rev(p)
        p['source_revisions'][0]['expected_text_sha256']=text_digest(old['text'])
        p['source_revisions'][0]['replacement']['origin']='different'
        with self.assertRaises(ValueError):self.rev(p)
        p['source_revisions'][0]['replacement']['origin']=old['origin']
        p['source_revisions'][0]['replacement']['text']=old['text']
        with self.assertRaises(ValueError):self.rev(p)

    def test_replay_head_tamper_no_fork(self):
        c=self.rev();h=c[-1]['sha256']
        with self.assertRaises(ValueError):replay(self.base,self.h,[],h)
        modified=copy.deepcopy(c);modified[0]['payload']['forecast']['forecast_probability']=.99
        modified[0]['sha256']=digest(modified[0]['payload'])
        with self.assertRaises(ValueError):replay(self.base,self.h,modified,modified[0]['sha256'])
        with self.assertRaises(ValueError):replay(self.base,self.h,c,self.h)
        with self.assertRaises(ValueError):self.rev(chain=c,head=h)

    def test_two_questions_independent_observation_clock(self):
        s=spec(); b=copy.deepcopy(s['questions'][0]);b['id']='b';s['questions'].append(b)
        base=freeze(s,ISSUE)
        p=copy.deepcopy(self.patch);p['new_evidence']=[new_record(when=T1)]
        c=self.rev(p,base=base,t=T2)
        p['question_id']='b'
        # Known since b's version, even though a was revised later.
        c2=self.rev(p,c,c[-1]['sha256'],T3,base=base)
        self.assertEqual(len(c2),2)

    def test_score_early_outcome_exclusion(self):
        p=copy.deepcopy(self.patch);p['new_evidence']=[new_record(when=T2)]
        c=self.rev(p,t=T2)
        r=resolution(outcome='NO');r['first_conclusive_at']=T1
        result=score_revisions(self.base,self.h,c,c[-1]['sha256'],[r],EVAL)
        self.assertEqual(result['rows'][0]['excluded_revisions'],1)
        self.assertEqual(result['rows'][0]['last_eligible_probability'],.75)
        self.assertEqual(result['paired_brier_improvement'],0)

    def test_score_good_bad_and_unknown_cutoff(self):
        c=self.rev()
        for outcome,expected in [('NO',.3125),('YES',-.1875)]:
            r=resolution(outcome=outcome);r['first_conclusive_at']=T3
            result=score_revisions(self.base,self.h,c,c[-1]['sha256'],[r],EVAL)
            self.assertAlmostEqual(result['paired_brier_improvement'],expected)
            self.assertEqual(result['paired_events'],1)
            self.assertEqual(result['paired_revised_events'],1)
        r['first_conclusive_at']=None
        result=score_revisions(self.base,self.h,c,c[-1]['sha256'],[r],EVAL)
        self.assertEqual(result['rows'][0]['comparison_status'],'UNKNOWN_CUTOFF')
        self.assertEqual(result['original_report']['scored'],1)
        self.assertEqual(result['paired_events'],0)
        self.assertIsNone(result['paired_brier_improvement'])

    def test_exact_cutoff_at_revision_excluded(self):
        c=self.rev();r=resolution();r['first_conclusive_at']=T1
        x=score_revisions(self.base,self.h,c,c[-1]['sha256'],[r],EVAL)
        self.assertEqual(x['rows'][0]['excluded_revisions'],1)

    def test_missing_and_no_revisions(self):
        result=score_revisions(self.base,self.h,[],self.h,[],EVAL)
        self.assertEqual(result['original_report']['counts']['MISSING'],1)
        self.assertEqual(result['paired_events'],0)
        r=resolution();r['first_conclusive_at']=None
        result=score_revisions(self.base,self.h,[],self.h,[r],EVAL)
        self.assertEqual(result['paired_events'],1)
        self.assertEqual(result['paired_brier_improvement'],0)

    def test_cli_preserve_and_prospective_clock(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);b=root/'base.json';p=root/'patch.json';out=root/'chain.json'
            b.write_text(json.dumps(self.base));p.write_text(json.dumps(self.patch))
            def run(*x):return subprocess.run([sys.executable,'-B','foresight_revision.py',*map(str,x)],capture_output=True,text=True)
            args=('revise',b,p,out,'--expect-base',self.h,'--expect-head',self.h,'--as-of',T1)
            r=run(*args);self.assertEqual(r.returncode,0,r.stderr);h=r.stdout.strip()
            old=out.read_bytes()
            self.assertNotEqual(run(*args).returncode,0)
            self.assertEqual(out.read_bytes(),old)
            rr=resolution(outcome='NO');rr['first_conclusive_at']=T3
            res=root/'res.json';res.write_text(json.dumps([rr]))
            self.assertEqual(run('score',b,res,root/'score.json','--chain',out,'--expect-base',self.h,'--expect-head',h,'--as-of',EVAL).returncode,0)
            s=spec();s['mode']='prospective';bb=freeze(s,ISSUE);b.write_text(json.dumps(bb))
            self.assertNotEqual(run('revise',b,p,root/'blocked.json','--expect-base',bb['sha256'],'--expect-head',bb['sha256'],'--as-of',T1).returncode,0)

if __name__ == '__main__':unittest.main()
