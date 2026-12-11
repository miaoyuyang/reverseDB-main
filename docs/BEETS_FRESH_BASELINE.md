# Fresh beets development baseline on Linux

This creates a new synthetic beets library and checks the original complete
JSON export. It does not use historical evidence, reproduce old performance
results, or evaluate an optimized candidate.

## Obtain source

Copy the reviewed local `scripts/beets/` folder and
`handoff/beets-source-manifest.json` to the same paths on Linux, following
`docs/BEETS_SOURCE_TRANSFER.md`. No server-side GitHub download or `work/`
directory is needed for this baseline.

## Install and run, one command at a time

From the repository root after the source import succeeds:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ./scripts/beets
python -B scripts/beets_fresh_baseline.py \
  --size 100 \
  --out evidence/beets-fresh-100-v1
cat evidence/beets-fresh-100-v1/report.json
```

If the virtual environment already exists from a failed installation, use it;
there is no need to recreate it. Stop at the first failure and send its output.
If Python package installation cannot reach an index, a separate bundle of
Linux-compatible dependencies is required. Do not install the current latest
beets release in place of the pinned source.

The baseline script verifies the local source folder against its file-hash manifest, creates
100 synthetic tracks and valid WAV files, executes the pinned original
`ExportPlugin.run` twice, checks all default and flexible fields, and compares
the complete SQLite schema and table contents before and after. It records
source and package versions, output hashes, and media hashes. A passing
`report.json` establishes a new original-program baseline only. No candidate,
semantic admission, or speedup claim follows from it.

## Next: 5,000-item original A/A control

After the 100, 1,000, and 5,000-item original baselines pass, copy the current
`scripts/beets_fresh_aa.py` to the Linux server. Use the existing 5,000-item
fixture; do not copy generated evidence back to the local source tree.

```sh
python -B scripts/beets_fresh_aa.py --out evidence/beets-fresh-aa-5000-v1
cat evidence/beets-fresh-aa-5000-v1/report.json
```

The script freezes its schedule and noise limits in `protocol.json` before
timing. It runs two warmups and eight balanced original/original pairs, checks
every complete JSON output against the passed baseline, and compares the
complete database and media files before and after. `runs.json` retains every
wall and thread-CPU measurement; `summary.json` records pair variation and
drift. `status: noisy` means the control did not meet the predefined limits:
keep the entire batch and diagnose the server before candidate timing. A
passing A/A control only establishes measurement stability for this workload.

## Next: screen one source-derived candidate without timing

Copy `scripts/beets_fresh_candidate_contract.py` to the same path on Linux.
It specializes the pinned original database reader for the first branch of
`Album._albumtotal`: the candidate skips the private item flexible-attribute
read, while retaining the fixed SQL, all rows, `Results`, `Item`, and the
original field conversion. It runs one complete 100-item export per arm on
cloned databases with nonzero `tracktotal`, then injects a real SQLite
`item_attributes` read denial during the local album-total computation.

```sh
python -B scripts/beets_fresh_candidate_contract.py \
  --out evidence/beets-fresh-candidate-contract-v2
cat evidence/beets-fresh-candidate-contract-v2/report.json
```

`status: completed` means the predeclared screen ran as intended.
`admission: rejected` is the expected semantic decision if the candidate
returns a value where the original raises a database read error. Keep both
the equal successful export and the counterexample. Do not time or deploy a
rejected candidate as an admitted optimization.
