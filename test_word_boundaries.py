from unittest import TestCase
from unittest.mock import patch

from foresight_engine import ForesightEngine
from foresight_matching import contains_phrase, contains_scenario_keyword
from foresight_rss import _extract_topics, get_field_context


class WordBoundaryTests(TestCase):
    def setUp(self):
        self.engine = ForesightEngine()
        self.tech = self.engine.futures[0]
        self.fragmentation = self.engine.futures[3]

    def test_literal_boundaries_and_whitespace(self):
        self.assertFalse(contains_phrase('software', 'war'))
        self.assertFalse(contains_phrase('said', 'AI'))
        self.assertFalse(contains_phrase('renewables', 'renewable'))
        self.assertTrue(contains_phrase('“WAR!”', 'war'))
        self.assertTrue(contains_phrase('energy\ttransition', 'energy transition'))
        self.assertFalse(contains_phrase('AI_tech', 'AI'))
        self.assertFalse(contains_phrase('передвійна', 'війна'))
        self.assertTrue(contains_phrase('згадали війну, та не «війна».', 'війна'))
        self.assertFalse(contains_phrase('hello', ' '))

    def test_explicit_stems(self):
        self.assertTrue(contains_scenario_keyword('polarization', 'polariz'))
        self.assertTrue(contains_scenario_keyword('decentralized cooperation', 'decentraliz'))
        self.assertFalse(contains_scenario_keyword('maladaptation', 'adapt'))

    def test_argument_and_context(self):
        f = self.fragmentation
        self.assertEqual(self.engine.calculate_resonance(f, 'New software', ['software']), 1)
        self.assertAlmostEqual(self.engine.calculate_resonance(f, 'War!', ['war']), 1.25 * 1.15)
        self.assertEqual(self.engine.calculate_resonance(f, 'New software', ['']), 1)

    def test_negation_requires_complete_phrase(self):
        self.assertEqual(self.engine.calculate_resonance(self.tech, 'AI is not beyond oversight.'), .2)
        self.assertEqual(self.engine.calculate_resonance(self.tech, 'There is no controlling case for AI.'), 1.25)

    def test_headlines_and_rss(self):
        self.assertEqual(self.engine.match_headlines(self.fragmentation, ['Software thrives', 'War ends']), ['War ends'])
        self.assertEqual(_extract_topics(['New software', 'Officials said']), [])
        self.assertNotIn('climate', _extract_topics(['Enough energy', 'Transition begins']))
        self.assertIn('geopolitics', _extract_topics(['War ends']))
        with patch('foresight_rss._fetch_feed', return_value='<title>Feed</title><title>New software</title>'):
            self.assertEqual(get_field_context(max_feeds=1)['crisis_level'], 0)
