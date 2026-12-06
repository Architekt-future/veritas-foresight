"""Offline, paired audit of self-generated feedback in Veritas Foresight."""
import argparse
import json
import random

from foresight_engine import ForesightEngine


FEEDBACK_NOISE = 0.08  # Same scoring noise as ForesightEngine.step.


def _weights(engine):
    return {f.name: f.probability for f in engine.futures}


def run_pair(argument, *, steps=20, seed=0, context=()):
    """Compare feedback to a blank-text control with matching draws and context."""
    if steps < 1:
        raise ValueError('steps must be positive')
    if not argument.strip():
        raise ValueError('argument must not be blank')
    context = list(context)
    schedule = random.Random(seed)
    stream = schedule.getrandbits
    feedback_rng, control_rng = random.Random(0), random.Random(0)
    feedback_engine = ForesightEngine(rng=feedback_rng)
    control_engine = ForesightEngine(rng=control_rng)
    start_weights = _weights(feedback_engine)
    # The external claim is scored once without noise; the audit begins here.
    for engine in feedback_engine, control_engine:
        engine.apply_argument(argument, context, noise=0, temperature=1)
    after_argument = _weights(feedback_engine)
    trace = []
    for step in range(1, steps + 1):
        selection_seed, wording_seed, noise_seed = (stream(64) for _ in range(3))
        # Reseed by stage so different feedback text cannot shift the next draw.
        feedback_rng.seed(selection_seed)
        control_rng.seed(selection_seed)
        selected_feedback = feedback_engine.collapse()
        selected_control = control_engine.collapse()
        feedback_rng.seed(wording_seed)
        wording = feedback_engine.generate_feedback(selected_feedback)
        feedback_rng.seed(noise_seed)
        control_rng.seed(noise_seed)
        feedback_engine.apply_argument(wording, context, noise=FEEDBACK_NOISE, temperature=1)
        control_engine.apply_argument('', context, noise=FEEDBACK_NOISE, temperature=1)
        feedback_weights = _weights(feedback_engine)
        control_weights = _weights(control_engine)
        trace.append({
            'step': step,
            'selected': {'feedback': selected_feedback.name, 'control': selected_control.name},
            'self_generated_text': wording,
            'weights': {'feedback': feedback_weights, 'control': control_weights},
            'feedback_minus_control_pp': {
                name: 100 * (weight - control_weights[name])
                for name, weight in feedback_weights.items()
            },
        })

    return {
        'method': 'paired-feedback-v1',
        'seed': seed,
        'temperature': 1,
        'noise_per_step': FEEDBACK_NOISE,
        'argument': argument,
        'fixed_context': context,
        'start_weights': start_weights,
        'after_argument': after_argument,
        'trace': trace,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('argument', help='one external argument')
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--steps', type=int, default=20)
    parser.add_argument('--context', action='append', default=[],
                        help='fixed context item (repeatable; no RSS is fetched)')
    args = parser.parse_args()
    try:
        result = run_pair(args.argument, steps=args.steps, seed=args.seed, context=args.context)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
