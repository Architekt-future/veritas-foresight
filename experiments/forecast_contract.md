# Foresight Forecast Contract 0.1 — offline research preview

The existing simulator remains a narrative-resonance engine. This **separate
module** is an experimental interface for prospective binary forecasts with
explicit resolution contracts. Neither a resonance weight nor a Veritas score
is a calibrated probability. No feedback loop can manufacture outcome evidence.

## Pipeline

1. **Observation:** record exact text, origin, parent links, publication and
   availability time, and source reference. The existing Foresight provenance
   audit gives source-only and naive resonance weights and leave-one-source-out
   sensitivity, displayed only as a diagnostic.
2. **Veritas:** optional import of an already obtained full-text analysis JSON.
   It verifies exact input and full coverage, records version (caller assertion),
   response/input digests, score and advisory state. It is not a truth label and
   has **no numerical influence** on forecast odds. No API is called.
3. **Forecast:** a reviewer specifies a binary event, deadline, explicit YES
   and NO evidence criteria, resolution source, prior, and signed-in-effect
   evidence assessments (likelihood ratios (LR<1) or (LR>1)). Source roots can
   be grouped with a single declared LR for shared dependencies; disjoint group
   membership is enforced, and derived, unknown and generated records cannot
   contribute. Unscored sources remain visible. Distinct origins are declared,
   not independently authenticated; disjoint groups are not proof of conditional
   independence. Only under such assumptions is log-odds addition appropriate.
   Formula: logit(p) = logit(prior) + sum(log(LR)); p clipped to [0.001, 0.999].
   Prior [0.01,0.99]; LR [0.1,10]. These are prototype bounds, not empirically
   optimized constants. Alternative simple benchmarks: fixed 0.50 and prior.
4. **Freeze:** write an exclusive new file (never overwrite). The complete
   cohort, declared evidence, criteria, predictions, and timestamp are hashed.
   Prospective CLI issues only with the current UTC clock; historical/synthetic
   modes require an explicit as-of time. Evidence published/known after issue
   is rejected. External pin before outcome is essential: a hash alone is not
   an independently trusted timestamp or immutable log. A source may be
   misdated or incorrectly labeled by the caller.
5. **Resolve:** separately recorded outcome and provenance, after the fixed
   deadline. YES/NO require actual evidence under the predeclared rule; UNKNOWN,
   MISSING, CANCELLED and PENDING are distinct. Resolver judgment and independence
   must be established outside the tool. A missing source never auto-resolves NO.
6. **Evaluate:** externally pinned snapshot hash, recomputed consistency;
   Brier score and baseline on the same resolved subset, due/total denominator,
   coverage, missing and cancelled counts, fixed descriptive calibration bins.
   Lower Brier is better; no claim of calibration or predictive superiority from
   a small or selected subset. Status always UNVALIDATED in this version.

## Reproduce

From repository root, offline with Python 3.11+:

```sh
dir="$(mktemp -d)"
anchor=$(python3 -B foresight_forecast.py freeze \
  experiments/forecast_contract_demo.json "$dir/cohort.json" \
  --as-of 2026-01-01T00:00:00Z)
python3 -B foresight_forecast.py score "$dir/cohort.json" \
  experiments/forecast_resolution_demo.json "$dir/report.json" \
  --expect-sha256 "$anchor" --as-of 2026-01-06T00:00:00Z
python3 -B -m unittest -q
```

All input questions, data and outcomes in the fixtures are fictional and
pre-scripted. The example is a software control, **not a backtest**.
Cohort SHA-256 `93d1aa937c85402ad32410cc649d56be0da5dc910017e9a786bf675d9e2e5f24`;
report semantic digest `416705be7d361877480859f2fd5c4eeb0225f58002c4435f5d7a25ed7f1fd7f5`.
Six questions, five due, four scored, one missing, one pending. Correct confident
forecast scores .04; wrong confident forecast scores .64. Mean Brier .2425 vs
.25 uniform/declared prior, with 80% due coverage; no inference of real predictive
skill. The adverse case matters as much as the positive control. A reprint
affects naive resonance but not scored probability; support and opposition
can cancel; an advisory annotation does not alter likelihood.

For an existing Veritas result (example filenames, supplied locally):

```sh
python3 -B foresight_forecast.py import-veritas exact-input.txt analysis.json \
  "$dir/observation.json" --version v30.8
```

Copy the resulting object into the matching evidence record's optional
`veritas` field. The version is an external receipt assertion; never treat
the service's “VERIFIED” status as verified truth. Full text and references
may be sensitive: keep real journal packets local or private, not in this
public repository. The module does not contact the service.

For prospective evaluation, use a spec with `mode: prospective` and omit
`--as-of` for both commands. Pin the returned digest via an independently
dated record **before** the outcome deadline. Resolution may occur later;
record when the resolution evidence was known, not a fictional earlier date.
One primary forecast per predeclared question and cohort; revisions use a
separate, linked immutable record and must not silently replace the first
forecast or multiply the evaluation denominator. Cross-cohort uniqueness and
version lineage are not yet enforced.

## CHIMERA / governance boundary

The prototype uses the idea of preserved obligations, not CHIMERA production
authority: prior snapshots are not modified, evaluation recomputes the frozen
computation against an independently supplied digest, tests cover tampering
and selection/missingness. A later learning gate must preserve existing test
identities/results, retain the first forecast and later corrections, compare
new rules on different, time-ordered cohorts and separately validate inherited
criteria; outcome labels/likelihood revisions must be independently reviewed.
Do not train or optimize on the test cohort. Freeze the scoring contract,
reference class and denominator before actual outcomes; report sampling and
uncertainty. A time-stamped Git reference is a useful anchor but not proof of
independent identities or cryptographic append-only storage.

No main/web route, Render, Supabase, live traffic, credential, paid API, or
automatic action is involved. No production authorization. No automatic
forecast decisions, score-based correction or release. A real, passive
prospective pilot using public or private authorized journal evidence is the
next step; do not convert past journal entries to prospective scores.
