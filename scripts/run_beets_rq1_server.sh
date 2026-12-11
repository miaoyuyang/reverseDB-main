#!/usr/bin/env bash
set -Eeuo pipefail
cd -- "$(dirname -- "$0")"
export PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1 TZ=UTC PYTHONUTF8=1
mkdir -p evidence
batch=$(mktemp -d "$PWD/evidence/rq1-beets-XXXXXXXX")
printf 'Evidence directory: %s\n' "$batch"
finish() {
    rc=$?
    trap - EXIT
    printf '%s\n' "$rc" > "$batch/exit-code.txt"
    (cd "$batch" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
    tar -czf "$batch.tar.gz" -C "$(dirname "$batch")" "$(basename "$batch")"
    printf 'Evidence archive: %s.tar.gz\n' "$batch"
    exit "$rc"
}
trap finish EXIT
python_bin=${PYTHON_BIN:-python3}
{
"$python_bin" -c 'import sys; assert (3,11)<=sys.version_info[:2]<(3,16), "Use Python 3.11 through 3.15"'
sha256sum -c KIT-SHA256SUMS > "$batch/input-verification.txt"
cp KIT-SHA256SUMS "$batch/kit-manifest.txt"
uname -a > "$batch/kernel.txt"
"$python_bin" -m venv "$batch-venv"
py="$batch-venv/bin/python"
"$py" -B scripts/beets_fresh_baseline.py --verify-source
"$py" -m pip install --report "$batch/install-report.json" -e ./scripts/beets
"$py" -m pip freeze --all > "$batch/packages.txt"
"$py" -B scripts/beets_fresh_baseline.py --size 100 --out "$batch/baseline"
"$py" -B scripts/beets_fresh_candidate_contract.py --rq1 --baseline "$batch/baseline" --out "$batch/screen"
cat "$batch/screen/report.json"
} > "$batch/run.log" 2>&1
cat "$batch/screen/report.json"
