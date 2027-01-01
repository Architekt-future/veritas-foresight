# Forecast revision contract 0.1 (Foresight v0.2 candidate)

New evidence may change a probability. It may not replace the historical
prediction, question, deadline, prior or success criterion. This separate
offline CLI extends and preserves the exact v0.1 freeze/score implementation.

## Input and revision gate

A revision patch is a JSON object with:

- `question_id`, a specific ID in the frozen cohort (no new questions);
- `reason`, a human/agent review explanation;
- `outcome_status: "UNRESOLVED"`, an explicit assertion, not proof;
- `new_evidence`: newly learned records using the existing evidence schema.
  Publication may predate the forecast; availability must be after the
  previous checkpoint for that question and before/at the new checkpoint.
  Never falsely assign a later availability timestamp;
- `source_revisions`: optional corrections to existing sources. Each uses
  `source_id`, `expected_text_sha256` for the previous exact text, and a
  `replacement` record with the same ID/kind/origin and newly learned changed
  text. The previous checkpoint is retained; old derived records pointing to
  the old source are removed **only from the current projection**, with their
  IDs listed in the revision. They may not be recycled or attributed to the
  new source version;
- `groups`: complete set of scored root groups. A changed group's source set
  must contain a new or revised root. Retain the old group and old member IDs;
  neutralize a group with LR=1 if new evidence warrants it. A new copy,
  interpretation, unknown-origin or generated record cannot make the odds
  change. A new *related* source may join the same group with a single
  reassessed LR instead of being multiplied again. Re-evaluation of only the
  old evidence in the absence of novelty is not a forecast update in this
  version. Reclassification/merger of groups is deliberately not yet supported.

Original prior + current group assessments are recomputed from scratch, never
multiply by the old posterior and the new full group set. The user/agent
explicitly assesses each LR, including negative evidence: no inference solely
from the words or Veritas score. Provenance and dependency claims still require
external review. A credible newly received signal may warrant no change,
which is also a recorded result. A timestamp by itself is not evidence that
information was not already known.

Each chain is globally ordered in time, linked to the independent expected
base and previous head, and includes the change patch, result, old probability,
source retirement list and digest. Output is a new exclusively created file,
never an overwrite. Replaying all prior events must exactly reproduce each
result; an independent caller must provide the current head to avoid accepting
a rolled-back or competing branch. No trusted external clock or true
tamper-proof storage is established by this prototype. The chain is bounded
at 128 revisions, each question at the original 100 records/40 groups.

## Scoring and outcome-time leakage

Use the original immutable cohort denominator. Resolution records used by
the new CLI add `first_conclusive_at` (earliest defensible time an outcome
was knowable, distinct from later resolution entry; null if unknown).
This is an external evidence assertion. Only use revisions strictly **before**
that cutoff, and before the original deadline. A confirmed event must close
revisions immediately in practice; a dishonest caller can falsely claim
UNRESOLVED or invent a later cutoff, so still independently inspect the evidence.
For revised events where the cutoff is unknown, the original score remains
available but the paired first/last comparison is excluded. No implicit NO
from missing reports. Earlier versions and excluded revisions remain visible.

Report the original score and matched first-versus-last eligible Brier
comparison, with count of events with at least one eligible revision.
Do not score all checkpoints as new independent events, select the best
checkpoint retrospectively, or claim calibration. The latest eligible
prediction normally has more available information; improvement is descriptive
and does not prove a superior forecasting algorithm across new cohorts.

## Reproduce (fictional negative/positive controls only)

```sh
dir="$(mktemp -d)"
base=$(python3 -B foresight_forecast.py freeze experiments/forecast_contract_demo.json "$dir/base.json" --as-of 2026-01-01T00:00:00Z)
head=$(python3 -B foresight_revision.py revise "$dir/base.json" experiments/forecast_revision_demo.json "$dir/chain1.json" --expect-base "$base" --expect-head "$base" --as-of 2026-01-02T00:00:00Z)
python3 -B foresight_revision.py score "$dir/base.json" experiments/forecast_revision_resolutions_demo.json "$dir/report.json" --chain "$dir/chain1.json" --expect-base "$base" --expect-head "$head" --as-of 2026-01-06T00:00:00Z
python3 -B -m unittest -q
```

For prospective mode omit `--as-of`: only the current UTC clock is allowed
by the CLI. Pin each new chain head in a dated external record before the
outcome. Use a new filename; never modify the original cohort.

Nothing in this module automatically fetches news, learns a probability
mapping, authorizes action, changes production or contacts a paid API.
A real pilot may review new information on existing observation ticks and
prepare declared patches only when material evidence exists. No extra
scheduler or automatic source-of-truth change is introduced.
