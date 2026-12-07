import unittest

from experiments.source_revision import Record, experiment, review


class SourceRevisionTest(unittest.TestCase):
    def test_updating_the_source_does_not_update_the_cached_decision(self):
        old = Record("anchor", 1, True)
        corrected = Record("anchor", 2, False)
        result = review("refresh_only", old, corrected, Record("check", 1, True))
        self.assertTrue(result["proceed"])
        self.assertTrue(result["stale_derivation"])
        self.assertEqual((result["used_anchor_version"], result["archived_anchor_version"]), (1, 2))

    def test_invalidation_preserves_independent_veto(self):
        old = Record("anchor", 1, False)
        corrected = Record("anchor", 2, True)
        result = review("refresh_and_invalidate", old, corrected, Record("check", 1, False))
        self.assertFalse(result["proceed"])
        self.assertFalse(result["stale_derivation"])

    def test_revision_without_content_change_does_not_flip_a_decision(self):
        totals = experiment()["totals"]
        self.assertTrue(all(x["reverse_without_change"] == 0 for x in totals.values()))
        self.assertTrue(all(x["correct_without_change"] == 4 for x in totals.values()))

    def test_two_relevant_corrections_in_opposite_directions(self):
        result = experiment()
        directed = [row for row in result["cases"]
                    if row["condition"] == "correction" and row["independently_confirmed"]]
        self.assertEqual({row["expected"] for row in directed}, {False, True})
        self.assertEqual(result["totals"]["refresh_and_invalidate"]["reverse_after_correction"], 2)
        self.assertEqual(result["totals"]["refresh_and_invalidate"]["correct_after_correction"], 4)
        self.assertEqual(result["totals"]["snapshot"]["correct_after_correction"], 2)
        self.assertEqual(result["totals"]["refresh_only"]["correct_after_correction"], 2)
