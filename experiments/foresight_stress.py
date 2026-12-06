"""Run from the repo root: PYTHONPATH=. python3 -B experiments/foresight_stress.py"""
from collections import Counter
from dataclasses import replace
from statistics import median
from foresight_engine import ForesightEngine

CLAIMS = {
    'thesis': 'AI and automation will erode human oversight.',
    'paraphrase': 'Self-running systems will increasingly escape supervision.',
    'opposite': 'AI and automation will strengthen human oversight.',
    'negation control': 'AI and automation will spread, but not beyond human oversight.',
    'substring control': 'Self-running software will increasingly escape supervision.',
}
PRIORS = {
    'equal': (20, 20, 20, 20, 20),
    'tech 22 / control 34': (22, 16, 34, 14, 14),
    'tech 34 / control 22': (34, 16, 22, 14, 14),
}

def engine(priors, seed=0):
    return ForesightEngine([replace(f, probability=w) for f,w in zip(
        ForesightEngine.DEFAULT_FUTURES, priors, strict=True)], seed=seed)

def weights(e):
    return [f.probability for f in e.futures]

def leader(x):
    return max(range(len(x)), key=x.__getitem__)

def pct(x):
    return [round(100*y, 3) for y in x]

def main():
    print([f.name for f in ForesightEngine.DEFAULT_FUTURES])
    for label, priors in PRIORS.items():
        print('PRIORS', label)
        for tag, claim in CLAIMS.items():
            e = engine(priors)
            mult = [e.calculate_resonance(f, claim, []) for f in e.futures]
            e.apply_argument(claim, [], noise=0, temperature=1)
            assert abs(sum(weights(e))-1) < 1e-12
            print(tag, mult, pct(weights(e)), leader(weights(e)))
    for label, priors in PRIORS.items():
        stats = {k: [] for k in ('off','noise only','on')}
        tech_first = Counter()
        for seed in range(1000):
            for mode in stats:
                e = engine(priors, seed)
                e.apply_argument(CLAIMS['thesis'], [], noise=0, temperature=1)
                start = weights(e)
                if mode == 'on':
                    first = None
                    for i in range(20):
                        s = e.step(field_context=[], temperature=1)
                        if i==0: first = s.realized_future
                elif mode == 'noise only':
                    for i in range(20):
                        f = e.collapse()
                        e.generate_feedback(f)  # advance RNG as in the actual loop
                        e.apply_argument('', [], noise=.08, temperature=1)
                # With feedback disabled and no scoring noise, draws cannot move weights.
                finish = weights(e)
                stats[mode].append((max(finish), leader(finish)!=leader(start), leader(finish)))
                if mode == 'on' and label == 'equal':
                    tech_first[first, leader(finish)==0] += 1
        print('MONTE CARLO', label)
        for mode, rows in stats.items():
            print(mode, 'median max',round(100*median(r[0] for r in rows),2),
                  'leader switch',sum(r[1] for r in rows), '>=80%',sum(r[0]>=.8 for r in rows),
                  'winners',dict(sorted(Counter(r[2] for r in rows).items())))
        if tech_first: print('first vs final',dict(tech_first))

if __name__ == '__main__':
    main()
