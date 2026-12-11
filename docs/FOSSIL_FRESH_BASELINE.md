# Fresh Fossil original baseline on Linux

The reviewed local `scripts/fossil/` directory matches all 983 files in the
commit-specific ZIP for `1573b8e66e402f7d3f5cf70d37036a4ba2966edd`
(Fossil 2.28). The ZIP SHA-256 and every file hash are in
`handoff/fossil-source-manifest.json`. This is a new server baseline, not a
replay of the archived macOS experiments.

## Transfer and verify source

Copy these paths to the same relative locations in the Linux checkout:

- `scripts/fossil/` (the full directory, including dotfiles)
- `handoff/fossil-source-manifest.json`
- `scripts/fossil_fresh_baseline.py`

From the repository root, verify the source before building:

```sh
python3 -B scripts/fossil_fresh_baseline.py --verify-source
```

The expected result is `"status": "verified"` and `"verified_files": 983`.
The check reads every source file and does not run Fossil or build anything.

## Build the original Linux binary

The copied ZIP may lose executable permission when transferred from Windows.
Use an out-of-tree build so the pinned source bytes remain unchanged:

```sh
chmod u+x scripts/fossil/configure scripts/fossil/autosetup/autosetup-find-tclsh
mkdir -p evidence/fossil-build-v1
cd evidence/fossil-build-v1
../../scripts/fossil/configure --with-openssl=none --with-sqlite=tree > configure.log 2>&1
make -j8 > build.log 2>&1
./fossil version -v
cd ../..
```

Keep the configure and build logs with the binary. This local timeline workload
does not need TLS; `--with-openssl=none` makes that build choice explicit.
`--with-sqlite=tree` uses the pinned source's SQLite amalgamation instead of
the server's older system SQLite. If configuration or compilation fails, stop
and send the failing command plus the end of its log. The source's `BUILD.txt`
documents out-of-tree builds. Do not use a distribution Fossil binary in place
of this build.

## Run the original baseline

Run one size at a time, only after the original binary reports version 2.28:

```sh
python3 -B scripts/fossil_fresh_baseline.py --size 100 \
  --out evidence/fossil-fresh-100-v1
cat evidence/fossil-fresh-100-v1/report.json

python3 -B scripts/fossil_fresh_baseline.py --size 2000 \
  --out evidence/fossil-fresh-2000-v1
cat evidence/fossil-fresh-2000-v1/report.json
```

The script generates a complete deterministic repository history with two
branches, seven authors, Unicode content, and markup comments. For default,
full, and hash-only timeline output, it runs one warmup and two originals,
checks exact output stability, and compares every SQLite table and schema
before and after. All command outputs and a command log remain under the
new evidence directory. This establishes original-program behavior only;
there is no candidate, recovery, admission, or speedup result.

## Next: original/original hash timeline control

After both original baselines pass, copy `scripts/fossil_fresh_aa.py` to the
Linux checkout and run it from the repository root:

```sh
python3 -B scripts/fossil_fresh_aa.py --out evidence/fossil-fresh-aa-2000-v1
cat evidence/fossil-fresh-aa-2000-v1/report.json
```

Both arms use the identical pinned binary, complete 2,000-commit repository,
and hash-only timeline command. The script fixes two warmups, eight balanced
pairs, and acceptance limits in `protocol.json` before measurement. It records
every process wall time and child CPU time, compares stdout and stderr with the
passed original baseline, and verifies complete repository state. A `noisy`
status retains all runs and blocks candidate timing until the cause is
understood. Passing this control does not admit a candidate or establish a
speedup.

## Continue method development: native boundary on Linux

After the A/A control, copy `scripts/fossil_native_boundary.py` to the Linux
checkout and run:

```sh
python3 -B scripts/fossil_native_boundary.py \
  --out evidence/fossil-native-boundary-v1
cat evidence/fossil-native-boundary-v1/report.json
```

This binds the exact freshly built x86-64 ELF binary, Build ID, six native
symbols, and pinned C declarations. It records the SQLite step, text-pointer,
and wiki callback obligations for the next native region backend. Its
`candidate_admission: unknown` result is deliberate: source and symbol facts
do not establish pointer lifetime, callback preservation, recovered-function
lowering, or a safe optimized candidate. It executes neither Fossil nor an
optimized binary and produces no timing result.
