# Recover functions from the fresh Linux Fossil binary

## Experiment question and decision rule

For the pinned Fossil 2.28 x86-64 build, ask whether the exact
`timeline --format %H` capability can be implemented with less presentation
work while preserving the required observable behavior. The candidate may
avoid wiki/comment/phase display calculations only on the declared hash-only
path. Other timeline formats and unsupported invocations must use the original
path. Success is not defined by a favorable timing number alone.

The decision order is fixed:

1. Recover the binary functions and record where decompiler types or calls are
   uncertain. Recovery is evidence, not semantic admission.
2. State the hash-only contract, including output bytes, exit status, error
   behavior, SQLite callback and read effects, repository state, and fallback
   conditions. Resolve the pointer lifetime and `sqlite3_step` obligations in
   `evidence/fossil-native-boundary-v1/boundary.json` before claiming admission.
3. Bind a concrete x86-64 candidate to this source and binary. Compare the
   candidate with the original on the full 100- and 2,000-commit fixtures,
   default/full/hash modes, and adverse paths relevant to any removed SQL work.
   A difference in a required observation rejects the candidate, regardless of
   its query count or timing.
4. Only an admitted candidate enters the fixed paired performance comparison
   against the original. Report uncertainty and the A/A noise reference. A
   slower candidate or no detectable gain is a valid negative result.

This is one Fossil module case study in the shared ten-project method. It does
not establish a general native optimization until the same admission and
measurement rules are applied to other subjects.

## Recovery command

`scripts/fossil_recover_linux.py` imports the exact x86-64 Fossil binary built
from the reviewed commit into Ghidra 12.2 and runs the existing
`prototype/fossil/ghidra/RecoverFossil.java` after analysis. It records ten
functions as C-like decompiler output and disassembly. This is new Linux
binary recovery evidence, not an optimization or semantic admission.

Prerequisites are an extracted official Ghidra 12.2 distribution and a 64-bit
JDK 25. Keep both outside the tracked source tree, such as under `downloads/`.
Do not substitute a Ghidra source ZIP for the release distribution. The script
checks the built binary hash, the completed native boundary record, Ghidra
version, recovered function set, and every generated file. It retains logs and
the exact command. If any step fails, keep the failure directory and use a new
`--out` name after fixing the cause.

Example after the prerequisites are present:

```sh
python3 -B scripts/fossil_recover_linux.py \
  --ghidra-root downloads/ghidra_12.2_PUBLIC \
  --java-home downloads/jdk-25 \
  --out evidence/fossil-recovery-linux-v1
cat evidence/fossil-recovery-linux-v1/report.json
```

If JDK 25 is already installed and found by Ghidra, omit `--java-home`.
The recovered C is a decompiler hypothesis. In particular, a pointer-returning
function must not be linked or optimized based only on a decompiler's inferred
return type. Typed ABI, ownership, callbacks, whole-region semantics, and an
executable lowering remain separate obligations.
