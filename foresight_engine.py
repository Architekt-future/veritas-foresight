"""
Veritas Foresight — Narrative Resonance Engine v1.0
Based on TimeNavigationEngine concept by Шукач & Орфей (Oct 2025)

Philosophy:
    An argument is not just a logical construct —
    it is a vector in the probability space of possible futures.
    When you define a future, you begin to collapse it into being.

    This engine does not predict. It measures resonance.
"""

import random
import math
from dataclasses import dataclass, field
from typing import List, Dict, Optional
from datetime import datetime

from foresight_matching import contains_phrase, contains_scenario_keyword


@dataclass
class Future:
    """A possible future scenario."""
    name: str
    keywords: List[str]        # words that resonate with this future
    core_logic: str            # the fundamental assumption of this future
    probability: float = 1.0
    description: str = ''
    is_active: bool = True


@dataclass
class ResonanceSnapshot:
    """One iteration of the engine — a moment in time."""
    iteration: int
    timestamp: str
    argument: str
    probabilities_before: Dict[str, float]
    realized_future: str
    feedback_argument: str
    probabilities_after: Dict[str, float]
    field_context: List[str] = field(default_factory=list)  # hot topics from RSS


class ForesightEngine:
    """
    Narrative resonance simulator.

    How it works:
        1. You provide an argument (a claim, a narrative, a hypothesis)
        2. The engine checks how this argument resonates with possible futures
        3. Probabilities shift — some futures become more likely, others less
        4. A future is realized (stochastically)
        5. The realized future generates a feedback argument
        6. This feedback reshapes the probability field
        7. Repeat → observe how narratives self-reinforce or collapse

    The engine does not predict. It shows resonance.
    """

    # Default scenarios — can be overridden
    DEFAULT_FUTURES = [
        Future(
            name='Tech-Acceleration',
            keywords=['ai', 'quantum', 'singularity', 'agi', 'automation',
                      'intelligence', 'neural', 'model', 'compute', 'data'],
            core_logic='technology accelerates beyond human control',
            description='Rapid technological acceleration, AI dominance, post-human transition',
            probability=1.0
        ),
        Future(
            name='Green-Symbiosis',
            keywords=['climate', 'renewable', 'sustainable', 'ecology', 'green',
                      'solar', 'energy', 'nature', 'carbon', 'transition'],
            core_logic='humanity cooperates with natural systems',
            description='Ecological transition, distributed energy, human-nature balance',
            probability=1.0
        ),
        Future(
            name='Control-Consolidation',
            keywords=['surveillance', 'control', 'authoritarian', 'restrict',
                      'censor', 'monitor', 'power', 'government', 'limit', 'ban'],
            core_logic='centralized control tightens over information and people',
            description='Surveillance expansion, information control, authoritarian consolidation',
            probability=1.0
        ),
        Future(
            name='Fragmentation',
            keywords=['war', 'conflict', 'crisis', 'collapse', 'protest',
                      'revolution', 'divide', 'polariz', 'chaos', 'instability'],
            core_logic='global systems fragment into competing blocs',
            description='Geopolitical fragmentation, resource conflicts, institutional collapse',
            probability=1.0
        ),
        Future(
            name='Resilient-Adaptation',
            keywords=['community', 'local', 'resilient', 'adapt', 'cooperat',
                      'decentraliz', 'mutual', 'network', 'grassroot', 'bottom-up'],
            core_logic='communities adapt through decentralized cooperation',
            description='Bottom-up resilience, community networks, adaptive institutions',
            probability=1.0
        ),
    ]

    def __init__(self, futures: List[Future] = None, seed: Optional[int] = None,
                 *, rng: Optional[random.Random] = None):
        # Keep the legacy stream for existing callers; audits may inject a private one.
        self._rng = random if rng is None else rng
        if seed is not None:
            self._rng.seed(seed)
        self.futures = [Future(**vars(f)) for f in (futures or self.DEFAULT_FUTURES)]
        self.history: List[ResonanceSnapshot] = []
        self.iteration = 0
        self._normalize()

    def _normalize(self):
        """Normalize probabilities to sum to 1.0."""
        total = sum(f.probability for f in self.futures)
        if total <= 0:
            n = len(self.futures)
            for f in self.futures:
                f.probability = 1.0 / n
            return
        for f in self.futures:
            f.probability /= total

    def calculate_resonance(self, future: Future, argument: str,
                             field_context: List[str] = None,
                             headlines: List[str] = None) -> float:
        """
        How strongly does this argument resonate with this future?

        Resonance = keyword overlap + field context boost + logic contradiction check
        Returns a multiplier: >1.0 amplifies, <1.0 suppresses.
        """
        arg_lower = argument.lower()
        field_lower = [t.lower() for t in (field_context or [])]

        # Base resonance from keyword matching
        keyword_hits = sum(1 for kw in future.keywords if contains_scenario_keyword(arg_lower, kw))
        base_resonance = 1.0 + (keyword_hits * 0.25)  # each keyword adds 25%

        # Field context boost — if hot topics align with future keywords
        field_hits = sum(
            1 for kw in future.keywords
            for topic in field_lower
            if contains_scenario_keyword(topic, kw) or contains_phrase(kw, topic)
        )
        field_boost = 1.0 + (field_hits * 0.15)

        # Contradiction check — explicit negation of core logic
        core_words = future.core_logic.lower().split()
        negation_patterns = [f"not {w}" for w in core_words] + \
                            [f"no {w}" for w in core_words] + \
                            [f"against {w}" for w in core_words]
        if any(contains_phrase(arg_lower, pat) for pat in negation_patterns):
            return 0.2  # strong suppression

        return min(base_resonance * field_boost, 3.5)  # cap at 3.5x

    def match_headlines(self, future: Future, headlines: List[str]) -> List[str]:
        """
        Find headlines from RSS that resonate with this future.
        Returns list of matching headlines (max 3).
        """
        if not headlines:
            return []
        matched = []
        for h in headlines:
            h_lower = h.lower()
            hits = sum(1 for kw in future.keywords if contains_scenario_keyword(h_lower, kw))
            if hits >= 1:
                matched.append((hits, h))
        # Sort by hit count, return top 3
        matched.sort(reverse=True)
        return [h for _, h in matched[:3]]

    def apply_argument(self, argument: str, field_context: List[str] = None,
                       noise: float = 0.05, temperature: float = 1.0):
        """
        Apply an argument to the probability field.
        noise = randomness in resonance (imperfect influence)
        temperature = 0.0 pure determinism, 1.0 normal, 2.0 chaos
          - low temp: strong arguments dominate absolutely
          - high temp: weak arguments get random boosts, outcomes unpredictable
        """
        for f in self.futures:
            r = self.calculate_resonance(f, argument, field_context)
            # Temperature modifies noise and flattens/sharpens resonance
            effective_noise = noise * temperature
            # At high temp, resonance is flattened toward 1.0 (random wins)
            # At low temp, resonance is sharpened (strong signal wins absolutely)
            if temperature < 1.0:
                r = 1.0 + (r - 1.0) * (1.0 / max(temperature, 0.1))
                r = min(r, 5.0)
            elif temperature > 1.0:
                r = 1.0 + (r - 1.0) / temperature
            n = 1.0 + self._rng.uniform(-effective_noise, effective_noise)
            f.probability *= max(r * n, 0.01)
        self._normalize()

    def collapse(self) -> Future:
        """
        Stochastic collapse — select a future based on current probabilities.
        Not deterministic: higher probability = more likely, not certain.
        """
        weights = [f.probability for f in self.futures]
        return self._rng.choices(self.futures, weights=weights, k=1)[0]

    def generate_feedback(self, realized: Future) -> str:
        """
        The realized future speaks back — generates a new argument
        that reflects what was actualized.
        This is the self-reinforcing loop (Cassandra effect).
        """
        kw = self._rng.choice(realized.keywords)
        self._rng.random()  # Preserve the legacy sequence of draws.
        return self._rng.choice(self.feedback_templates(realized, kw))

    @staticmethod
    def feedback_templates(realized: Future, kw: str):
        """Return the possible feedback texts for one scenario keyword."""
        return [
            f"The trend toward {realized.core_logic} is accelerating — focus on {kw}",
            f"Evidence of {kw} confirms the {realized.name} trajectory",
            f"Prioritize {kw} and related strategies for {realized.name}",
            f"The {realized.name} scenario is gaining momentum through {kw}",
        ]

    def step(self, argument: str = None, field_context: List[str] = None,
             temperature: float = 1.0) -> ResonanceSnapshot:
        """
        One full iteration:
            1. Apply external argument (if any)
            2. Record probabilities
            3. Collapse to realized future
            4. Generate feedback
            5. Apply feedback (self-reinforcement)
            6. Record result
        temperature: 0.0=deterministic, 1.0=normal, 2.0=chaotic
        """
        self.iteration += 1
        field_context = field_context or []

        # Apply external argument
        if argument:
            self.apply_argument(argument, field_context, noise=0.05, temperature=temperature)

        probs_before = {f.name: round(f.probability, 4) for f in self.futures}

        # Collapse
        realized = self.collapse()

        # Generate and apply feedback
        feedback = self.generate_feedback(realized)
        self.apply_argument(feedback, field_context, noise=0.08, temperature=temperature)

        probs_after = {f.name: round(f.probability, 4) for f in self.futures}

        snapshot = ResonanceSnapshot(
            iteration=self.iteration,
            timestamp=datetime.utcnow().isoformat(),
            argument=argument or '(internal feedback only)',
            probabilities_before=probs_before,
            realized_future=realized.name,
            feedback_argument=feedback,
            probabilities_after=probs_after,
            field_context=field_context,
        )
        self.history.append(snapshot)
        return snapshot

    def run(self, argument: str, steps: int = 5,
            field_context: List[str] = None,
            temperature: float = 1.0) -> List[ResonanceSnapshot]:
        """
        Run multiple iterations with one initial argument.
        After step 1, only feedback drives the system.
        temperature: 0.0=deterministic, 1.0=normal, 2.0=chaotic
        """
        results = []
        for i in range(steps):
            arg = argument if i == 0 else None
            results.append(self.step(arg, field_context, temperature=temperature))
        return results

    def battle(self, argument_a: str, argument_b: str,
               rounds: int = 5,
               field_context: List[str] = None,
               temperature: float = 1.0) -> Dict:
        """
        Battle mode: two opposing arguments compete for the probability field.
        Each round both arguments are applied alternately.
        Returns evolution of the field and a winner.
        """
        field_context = field_context or []
        self.reset()

        history = []
        labels = []

        for r in range(1, rounds + 1):
            # Round: A fires, then B fires
            self.apply_argument(argument_a, field_context, noise=0.05, temperature=temperature)
            snap_a = {
                'round': r,
                'fired': 'A',
                'argument': argument_a,
                'probs': {f.name: round(f.probability * 100, 1) for f in self.futures},
            }

            self.apply_argument(argument_b, field_context, noise=0.05, temperature=temperature)
            snap_b = {
                'round': r,
                'fired': 'B',
                'argument': argument_b,
                'probs': {f.name: round(f.probability * 100, 1) for f in self.futures},
            }

            history.append(snap_a)
            history.append(snap_b)
            labels.append(f'{r}A')
            labels.append(f'{r}B')

        # Build chart data from battle history — only active futures
        future_names = [f.name for f in self.futures if getattr(f, 'is_active', True)]
        chart_series = {}
        for name in future_names:
            chart_series[name] = [snap['probs'].get(name, 0) for snap in history]

        final_state = self.get_state()
        dominant = final_state['dominant']
        entropy = final_state['entropy']

        # Determine winner by tracking actual probability of dominant future
        # after each A-round vs each B-round across all history
        score_a = sum(s['probs'].get(dominant, 0) for s in history if s['fired'] == 'A')
        score_b = sum(s['probs'].get(dominant, 0) for s in history if s['fired'] == 'B')
        winner = 'A' if score_a >= score_b else 'B'

        return {
            'argument_a': argument_a,
            'argument_b': argument_b,
            'rounds': rounds,
            'history': history,
            'chart_data': {
                'labels': labels,
                'series': chart_series,
            },
            'final_state': final_state,
            'winner': winner,
            'winner_argument': argument_a if winner == 'A' else argument_b,
            'dominant_future': dominant,
            'entropy': entropy,
        }

    def reset(self):
        """Reset probabilities to equal distribution."""
        for f in self.futures:
            f.probability = 1.0
        self._normalize()
        self.history = []
        self.iteration = 0

    def get_state(self, headlines: List[str] = None) -> Dict:
        """Current state of the probability field."""
        # Build chart data from history
        chart_data = self._build_chart_data()
        return {
            'iteration': self.iteration,
            'futures': [
                {
                    'name': f.name,
                    'probability': round(f.probability, 4),
                    'probability_pct': round(f.probability * 100, 1),
                    'description': f.description,
                    'core_logic': f.core_logic,
                    'matched_headlines': self.match_headlines(f, headlines or []),
                }
                for f in sorted(self.futures, key=lambda x: x.probability, reverse=True)
            ],
            'dominant': max(self.futures, key=lambda x: x.probability).name,
            'entropy': self._calculate_entropy(),
            'chart_data': chart_data,
        }

    def _build_chart_data(self) -> Dict:
        """
        Build chart-ready data from iteration history.
        Returns per-future probability evolution across all steps.
        Only includes active futures (is_active=True).
        Format: { future_name: [p0, p1, p2, ...], labels: [1, 2, 3, ...] }
        """
        if not self.history:
            return {'labels': [], 'series': {}}

        # Only active futures
        active_names = {f.name for f in self.futures if getattr(f, 'is_active', True)}
        all_names = list(self.history[0].probabilities_after.keys())
        future_names = [n for n in all_names if n in active_names]

        # Labels: sorted ascending (oldest → newest)
        snapshots = sorted(self.history, key=lambda s: s.iteration)
        labels = [s.iteration for s in snapshots]

        series = {}
        for name in future_names:
            series[name] = [
                round(s.probabilities_after.get(name, 0) * 100, 1)
                for s in snapshots
            ]

        return {'labels': labels, 'series': series}

    def _calculate_entropy(self) -> float:
        """
        Shannon entropy of the probability distribution.
        High entropy = many futures roughly equal (uncertainty).
        Low entropy = one future dominates (convergence).
        """
        probs = [f.probability for f in self.futures if f.probability > 0]
        return round(-sum(p * math.log2(p) for p in probs), 4)
