# Fresh two-arm planning experiment on Linux

`scripts/run_live_planning_experiment.py` is the first live measurement bridge
for the existing adaptive-planning API. It does not generate a transformation or
prove semantic equivalence. Use it only after a reviewed original and one
candidate have executable artifacts and passing semantic evidence.

For the first **real-project** step, follow `docs/BEETS_FRESH_BASELINE.md`.
That establishes a new original beets fixture and full-data oracle without
historical evidence. The two-arm runner is for a later step, after a candidate
has been implemented and admitted. The demonstration below is optional.

## First: run the self-contained demonstration

The source-only repository has no real-project catalog or fixture. Copy the new
`scripts/live_planning_demo.py` file to the Linux checkout, then run from the
repository root:

```sh
python3 -B scripts/live_planning_demo.py build
python3 -B scripts/run_live_planning_experiment.py \
  handoff/local-live-experiment.json \
  --out evidence/live-demo-001
```

`build` creates `handoff/local-live-experiment.json` and
`data/live-planning-demo/catalog.json` automatically. It checks original and
candidate output and full SQLite state for four synthetic fixture sizes before
writing a bounded validation report. The experiment runner then exercises
admission, fresh selection costs, independent assessment costs, and the original
fallback policy. Look for `completed.json` and `selection.json` under
`evidence/live-demo-001`. A different selected arm is possible because whole
Python process startup dominates this tiny workload. This demonstration is
only an infrastructure check; do not count it among the research projects or
cite its timing as application evidence. The build command refuses to replace
existing demo data or a local protocol.

Once the demonstration works, choose a real development project and follow the
steps below. Its catalog must be based on that project's actual artifacts and
reviewed semantic evidence; the demonstration's passing report cannot be
reused for it.

## Prepare the inputs

1. Work from a real Git checkout. Rebuild project artifacts on Linux and record
   their hashes, dependency versions, complete fixture identity, contract, and
   timing boundary. Keep downloads and generated data outside source control.
2. Create a `adaptive-plan-portfolio/v1` catalog following
   `paper/adaptive-planning-api.txt`. Include exactly `original` and one
   `deletion` or `fusion` candidate. Bind its context, artifacts, validation
   reports, engine versions, and family gates. Both validation reports must have
   `status: passed` or `status: pass`. Do not include cost fields: the runner
   creates fresh costs. The four context keys `project`, `workload`,
   `deployment`, and `batch` must match the protocol labels exactly.
   Compute each reference SHA-256 over the exact file bytes and compute
   candidate `context` values with `prototype.adaptive_planning.api.fingerprint`.
   The deletion/fusion gate input must use the existing checker schema; do not
   substitute a passing report for a missing gate.
3. Copy `handoff/live-experiment.example.json` to an ignored
   `handoff/local-*.json` path. Replace the catalog path, candidate ID, labels,
   and every placeholder command. The catalog path is relative to the protocol
   file. Command paths and `cwd` values should refer to this repository. Every
   command is an argument array and runs without a shell.

   ```sh
   cp handoff/live-experiment.example.json handoff/local-live-experiment.json
   # Edit handoff/local-live-experiment.json and create its referenced catalog.
   ```

   The copied example is a template, not a runnable experiment. In particular,
   `data/live-catalog.json` and the `PATH_TO_*` commands are not supplied by
   this source-only repository.
4. `prepare` must restore an independent copy of the same full fixture before
   **every** run, including warmups. `run` must emit the complete canonical
   business result on stdout and return a nonzero status on failure. `observe`
   must emit a canonical serialization of the complete post-run database state
   and any additional required effects on stdout. Keep progress messages on
   stderr. The runner requires byte-identical original/candidate stdout for
   both `run` and `observe` within every block; an unequal pair stops the run.
   These comparisons supplement the reviewed semantic evidence and do not
   replace checks for errors, concurrency, callbacks, or unsupported behavior.
   Keep credentials outside the protocol and command arguments; the protocol
   and commands are preserved in the evidence directory.

## Run on the Linux server

From the repository root, after filling the catalog and protocol:

```sh
python3 -B scripts/handoff_smoke.py
python3 -B scripts/run_live_planning_experiment.py \
  handoff/local-live-experiment.json \
  --out evidence/live-experiment-001
```

Choose a **new** output directory each time. The runner refuses to overwrite
one. It first uses the current validators to check admission. An ineligible
candidate is never executed. It then runs alternating original/candidate order
for warmup and selection blocks, binds the selection costs, and calls the
unchanged policy. Only after selection does it execute independent assessment
blocks. The output includes raw stdout/stderr and per-step records,
`selection-ledger.json`, `assessment-ledger.json`, cost bindings, `catalog-measured.json`,
`selection.json`, `runtime.json`, `paired-assessment.csv`, and either `completed.json` or
`failure.json`. `automatic_deployment` remains false.

Inspect `selection.json` for the admission, measured set, and chosen plan.
Inspect every failed run or unequal observation before interpreting timing.
For assessment plotting, install Matplotlib separately and run:

```sh
python3 scripts/plot_handoff_performance.py \
  evidence/live-experiment-001/paired-assessment.csv \
  --out output/live-experiment-001
```

The plot is descriptive. A/A noise control, independent complete-state audit,
and a fixed workload budget are still required before making a performance
claim. This first runner supports one candidate, successful command paths,
and whole-command wall time. It does not estimate analysis or construction
overhead, concurrent throughput, or cross-project generalization.
