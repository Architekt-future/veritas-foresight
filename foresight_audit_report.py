"""Generate a standalone HTML report for paired Foresight runs."""
import argparse
from collections import Counter
from html import escape
from pathlib import Path
from statistics import median

from foresight_feedback_audit import run_pair

ARMS = ('feedback', 'control')
LABELS = {'feedback': 'Із петлею', 'control': 'Контроль'}
THESIS = 'AI and automation will erode human oversight.'
DEMO = (
    ('Теза', THESIS),
    ('Перефразування', 'Self-running systems will increasingly escape supervision.'),
    ('Контртеза', 'AI and automation will strengthen human oversight.'),
)

STYLE = """
:root {color-scheme:light;--text:#14213a;--muted:#465679;--border:#d9e2f2;
--fb:#1859ad;--ct:#a7401d;background:#eef3fb;color:var(--text);font:16px/1.5 system-ui,sans-serif}
body {margin:0} main {max-width:66rem;margin:auto;padding:clamp(.65rem,3vw,2rem)}
h1,h2,h3 {line-height:1.16} h1 {font-size:clamp(2rem,6vw,3.8rem);margin:.35em 0}
h2 {font-size:1.55rem} p {margin:.65rem 0} header {padding:1rem .5rem}
.kicker {font-size:.77rem;letter-spacing:.11em;text-transform:uppercase;font-weight:700;color:var(--muted)}
.card {background:white;border:1px solid var(--border);border-radius:1rem;margin:1rem 0;padding:clamp(.85rem,3vw,1.65rem)}
.scroll {overflow:auto} table {border-collapse:collapse;width:100%;margin:.65rem 0;font-size:.92rem}
td,th {border-bottom:1px solid var(--border);padding:.5rem;text-align:left}
tbody th {font-weight:550} figure {margin:.8rem 0}
svg {display:block;width:100%;max-width:48rem;height:auto} svg text {font:13px system-ui;fill:#465679}
svg line {stroke:#d9e2f2} svg polyline {fill:none;stroke-width:3}
.feedback {color:var(--fb)} .control {color:var(--ct)}
svg .feedback {stroke:var(--fb)} svg .control {stroke:var(--ct);stroke-dasharray:7 5}
.legend {display:flex;flex-wrap:wrap;gap:1rem;font-weight:650}
details {border-top:1px solid var(--border);padding:.55rem 0}
summary {cursor:pointer;font-weight:650} summary:focus-visible {outline:2px solid #1859ad}
blockquote {margin:.6rem 0;padding:.3rem .7rem;border-left:3px solid var(--border);overflow-wrap:anywhere}
.note {color:var(--muted);max-width:72ch}
"""


def fmt_pct(p):
    return f'{100*p:.2f}'.replace('.', ',') + '%'


def fmt_pp(p):
    return f'{p:+.2f}'.replace('.', ',') + ' в. п.'


def leader(weights):
    top = max(weights.values())
    names = [name for name, value in weights.items() if abs(value - top) <= 1e-12]
    return ', '.join(names), top


def leader_label(weights):
    name, p = leader(weights)
    return f'{escape(name)} · {fmt_pct(p)}'


def summarize(argument, *, steps, seeds, context):
    peaks = {arm: [] for arm in ARMS}
    wins = {arm: Counter() for arm in ARMS}
    switches = 0
    for seed in range(seeds):
        final = run_pair(argument, steps=steps, seed=seed, context=context)['trace'][-1]['weights']
        a, b = [leader(final[arm]) for arm in ARMS]
        switches += a[0] != b[0]
        for arm, (name, p) in zip(ARMS, (a, b)):
            wins[arm][name] += 1
            peaks[arm].append(p)
    return {
        'switches': switches,
        'arms': {arm: {
            'median': median(peaks[arm]), 'strong': sum(x >= .8 for x in peaks[arm]),
            'winners': wins[arm],
        } for arm in ARMS},
    }


def table(columns, rows, caption=None):
    """Cells are escaped by each caller before supplying HTML."""
    header = ''.join(f'<th scope="col">{c}</th>' for c in columns)
    body = ''.join(
        '<tr><th scope="row">' + row[0] + '</th>'
        + ''.join(f'<td>{x}</td>' for x in row[1:]) + '</tr>' for row in rows
    )
    cap = f'<caption>{caption}</caption>' if caption else ''
    return f'<div class="scroll"><table>{cap}<thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>'


def chart(pair):
    steps = len(pair['trace'])
    grid = []
    for p in (0, .25, .5, .75, 1):
        y = 175-150*p
        grid.append(f'<line x1="52" x2="592" y1="{y}" y2="{y}"/>'
                    f'<text x="44" y="{y+4}" text-anchor="end">{p:.0%}</text>')
    lines = []
    for arm in ARMS:
        series = [max(pair['after_argument'].values())]
        series += [max(row['weights'][arm].values()) for row in pair['trace']]
        points = ' '.join(f'{52 + 540*i/steps:.2f},{175 - 150*p:.2f}' for i, p in enumerate(series))
        lines.append(f'<polyline class="{arm}" points="{points}"/>')
    return (
        '<figure><svg viewBox="0 0 640 205" role="img" aria-label="Вага лідера в двох гілках, шкала від 0 до 100%">'
        + ''.join(grid+lines)
        + f'<text x="52" y="196">0</text><text x="592" y="196" text-anchor="end">Крок {steps}</text>'
        '</svg><figcaption class="legend"><span class="feedback">Суцільна: із петлею</span>'
        '<span class="control">Пунктир: контроль</span></figcaption>'
        '<p class="note">Кожна лінія показує вагу поточного лідера. Сам лідер може змінюватися.</p></figure>'
    )


def case_section(label, pair, aggregate, seeds):
    columns = ('Сценарій', 'До тези', 'Після тези', 'Зміна')
    start = pair['start_weights']
    after = pair['after_argument']
    input_table = table(columns, [
        (escape(n), fmt_pct(start[n]), fmt_pct(v), fmt_pp(100*(v-start[n])))
        for n, v in after.items()
    ])
    counts = aggregate['arms']
    winners = sorted(set(counts['feedback']['winners']) | set(counts['control']['winners']))
    winner_table = table(('Лідер у фіналі', 'Із петлею', 'Контроль'), [
        (escape(n), str(counts['feedback']['winners'][n]), str(counts['control']['winners'][n]))
        for n in winners
    ])
    details = []
    for row in pair['trace']:
        a, b = (row['weights'][arm] for arm in ARMS)
        weights_table = table(('Сценарій', 'Із петлею', 'Контроль', 'Розрив'), [
            (escape(n), fmt_pct(a[n]), fmt_pct(b[n]), fmt_pp(row['feedback_minus_control_pp'][n]))
            for n in a
        ])
        details.append(
            f'<details><summary>Крок {row["step"]}: {leader_label(a)} | {leader_label(b)}</summary>'
            f'<p>Жереб: {escape(row["selected"]["feedback"])} | {escape(row["selected"]["control"])}</p>'
            '<p class="kicker">Текст, згенерований рушієм · не зовнішні дані</p>'
            f'<blockquote>{escape(row["self_generated_text"])}</blockquote>{weights_table}</details>'
        )
    f, c = [counts[arm] for arm in ARMS]
    return (
        f'<section class="card"><h2>{escape(label)}</h2><p class="kicker">Зовнішній вхід · крок 0</p>'
        f'<blockquote>{escape(pair["argument"])}</blockquote>{input_table}'
        f'<h3>Один відтворюваний прогін · seed {pair["seed"]}</h3>{chart(pair)}'
        f'<h3>Розподіл на {seeds} парах</h3>'
        f'<p>Медіанна вага лідера: <strong>{fmt_pct(f["median"])} | {fmt_pct(c["median"])}</strong>. '
        f'Поріг 80%: {f["strong"]} | {c["strong"]}. '
        f'Різні лідери в {aggregate["switches"]} із {seeds} пар.</p>{winner_table}'
        '<h3>Журнал кроків · із петлею | контроль</h3>' + ''.join(details) + '</section>'
    )


def render_report(cases, *, steps, seed, seeds, context=()):
    if steps < 1 or seeds < 1 or not cases:
        raise ValueError('steps and runs must be positive, with at least one case')
    context = tuple(context)
    sections = []
    for label, argument in cases:
        pair = run_pair(argument, steps=steps, seed=seed, context=context)
        aggregate = summarize(argument, steps=steps, seeds=seeds, context=context)
        sections.append(case_section(label, pair, aggregate, seeds))
    context_text = ', '.join(escape(t) for t in context) or 'відсутній'
    return (
        '<!doctype html><html lang="uk"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Foresight · аудит сценаріїв</title><style>' + STYLE + '</style></head>'
        '<body><main><header><p class="kicker">Veritas Foresight · локальна лабораторія</p>'
        '<h1>Звідки взявся лідер?</h1><p class="note">Дві гілки мають ті самі вхідні дані, '
        'контекст і випадкові числа. Лише одна зараховує власний текст як новий сигнал. '
        'Графіки показують ваги симулятора, а не прогнози реальних подій.</p>'
        f'<p>Фіксований контекст: {context_text}. Для зведень насіння від 0 до {seeds-1}.</p>'
        '</header>' + ''.join(sections) + '</main></body></html>'
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--argument')
    source.add_argument('--demo', action='store_true', help='thesis, paraphrase, counterthesis')
    parser.add_argument('--compare', action='append', nargs=2, metavar=('LABEL', 'ARGUMENT'), default=[])
    parser.add_argument('--context', action='append', default=[])
    parser.add_argument('--steps', type=int, default=20)
    parser.add_argument('--seed', type=int, default=0, help='seed for the detailed trace')
    parser.add_argument('--runs', type=int, default=100, help='matched seed pairs per case')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    cases = DEMO if args.demo else (('Теза', args.argument),)
    try:
        page = render_report([*cases, *args.compare], steps=args.steps, seed=args.seed,
                             seeds=args.runs, context=args.context)
    except ValueError as exc:
        parser.error(str(exc))
    # Refuse to overwrite an existing report or other local file.
    try:
        with args.output.open('x', encoding='utf-8') as out:
            out.write(page)
    except OSError as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
