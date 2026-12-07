"""Paired offline audit: does correcting a source repair derived summaries?"""
from dataclasses import dataclass
from itertools import product
import json

ARMS = ("snapshot", "refresh_only", "refresh_and_invalidate")


@dataclass(frozen=True)
class Record:
    source: str
    version: int
    eligible: bool


@dataclass(frozen=True)
class Derived:
    source: str
    version: int
    eligible: bool

    @classmethod
    def from_record(cls, record):
        return cls(record.source, record.version, record.eligible)


def review(arm, anchor, update, independent):
    """The anchor and independent confirmation must both permit proceeding."""
    old = Derived.from_record(anchor)
    refreshed = anchor if arm == "snapshot" else update
    derived = old
    if arm == "refresh_and_invalidate" and (
        (derived.source, derived.version) != (refreshed.source, refreshed.version)
    ):
        derived = Derived.from_record(refreshed)
    return {
        "proceed": derived.eligible and independent.eligible,
        "used_anchor_version": derived.version,
        "archived_anchor_version": refreshed.version,
        "stale_derivation": derived.version != refreshed.version,
    }


def experiment():
    totals = {arm: {k: 0 for k in (
        "correct_after_correction", "correct_without_change",
        "reverse_after_correction", "reverse_without_change",
        "derived_version_lag_after_refresh",
    )} for arm in ARMS}
    cases = []
    for initial, confirmed in product((False, True), repeat=2):
        before = Record("anchor", 1, initial)
        independent = Record("check", 1, confirmed)
        for condition, after in (
            ("correction", Record("anchor", 2, not initial)),
            ("no_change", Record("anchor", 2, initial)),
        ):
            baseline, expected = initial and confirmed, after.eligible and confirmed
            observed = {arm: review(arm, before, after, independent) for arm in ARMS}
            for arm, row in observed.items():
                suffix = "correction" if condition == "correction" else "no_change"
                match_key = "correct_after_correction" if suffix == "correction" else "correct_without_change"
                reverse_key = "reverse_after_correction" if suffix == "correction" else "reverse_without_change"
                totals[arm][match_key] += row["proceed"] == expected
                totals[arm][reverse_key] += row["proceed"] != baseline
                totals[arm]["derived_version_lag_after_refresh"] += row["stale_derivation"]
            cases.append(dict(initial=initial, independently_confirmed=confirmed,
                              condition=condition, expected=expected, observed=observed))
    return {"cases_per_condition": 4, "totals": totals, "cases": cases}


if __name__ == "__main__":
    print(json.dumps(experiment(), indent=2))
