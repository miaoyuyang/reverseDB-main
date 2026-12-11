#!/usr/bin/env python3
"""Prepare one source-bound Linux Fossil C-side candidate, without running it.

The candidate keeps the original SQL, SQLite callback, column reads, prefix
work, row loop, limits, and fallbacks. It skips only the discarded mprintf
string on the exact non-verbose %H path and retains the %S hash_digits read.
This generator does not admit the candidate or measure performance.
"""
import argparse
import json
from pathlib import Path
import shutil

from fossil_fresh_baseline import ROOT, SOURCE, save, sha, source_identity

RECOVERY = ROOT / 'evidence' / 'fossil-recovery-linux-v1'
BOUNDARY = ROOT / 'evidence' / 'fossil-native-boundary-v1' / 'boundary.json'
BINARY_SHA256 = 'ddeb26c2b3634227d9bb7e96fd2a63b08fc61fdeef13fbb9216266f32836db80'
TIMELINE_SHA256 = 'bcaf148b41147b74da65868f0164504d1662f1953d320c197b9e168e5dc9dcd2'
OLD = b'''    if( zType && zType[0]=='w'
     && (zCom[0]=='+' || zCom[0]=='-' || zCom[0]==':')
    ){'''
NEW = b'''    if( zFormat && fossil_strcmp(zFormat,"%H")==0 && !verboseFlag ){
      /* %S in the discarded mprintf reads hash-digits on a non-NULL id. */
      if( zId ) (void)hash_digits(0);
    }else if( zType && zType[0]=='w'
     && (zCom[0]=='+' || zCom[0]=='-' || zCom[0]==':')
    ){'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path,
                        help='New candidate directory inside this repository')
    args = parser.parse_args()
    identity = source_identity(parser)
    original = SOURCE / 'src' / 'timeline.c'
    if sha(original) != TIMELINE_SHA256:
        parser.error('Pinned timeline.c differs from the reviewed Linux source')
    report_path = RECOVERY / 'report.json'
    recovered_path = RECOVERY / 'functions' / 'recovery.json'
    if not report_path.is_file() or not recovered_path.is_file() or not BOUNDARY.is_file():
        parser.error('Linux recovery and native boundary evidence are required')
    recovery_report = json.loads(report_path.read_text())
    recovered = json.loads(recovered_path.read_text())
    boundary = json.loads(BOUNDARY.read_text())
    if (recovery_report.get('status') != 'recovered' or
            recovery_report.get('binary_sha256') != BINARY_SHA256 or
            recovered.get('binary_sha256') != BINARY_SHA256 or
            boundary.get('binary', {}).get('sha256') != BINARY_SHA256):
        parser.error('Recovery is not bound to the pinned Linux binary')
    names = {row.get('name') for row in recovered.get('functions', [])
             if row.get('completed')}
    if not {'print_timeline', 'timeline_cmd', 'timeline_query_for_tty',
            'db_step', 'db_column_text'}.issubset(names):
        parser.error('Required native functions were not recovered')
    decompiled = (RECOVERY / 'functions' / 'print_timeline.c').read_text()
    if 'mprintf(' not in decompiled or 'hash_digits' not in (SOURCE / 'src' / 'printf.c').read_text():
        parser.error('Recovered printer or pinned formatter differs')
    data = original.read_bytes()
    start_marker = b'void print_timeline(Stmt *q,'
    end_marker = b'static void wiki_to_text_sqlfunc('
    if data.count(start_marker) != 1 or data.count(end_marker) != 1:
        parser.error('Expected one reviewed printer and wiki callback boundary')
    start = data.index(start_marker)
    end = data.index(end_marker, start)
    printer = data[start:end]
    if printer.count(OLD) != 1:
        parser.error('Expected exactly one reviewed formatter branch')
    if printer.count(b'    fossil_free(zFree);') != 1:
        parser.error('Expected exactly one formatter cleanup')
    out = args.out.resolve()
    if not out.is_relative_to(ROOT) or out.exists():
        parser.error('--out must be a new directory inside this repository')
    out.mkdir(parents=True)
    destination = out / 'source'
    shutil.copytree(SOURCE, destination)
    edited = destination / 'src' / 'timeline.c'
    edited.write_bytes(data[:start] + printer.replace(OLD, NEW, 1) + data[end:])
    save(out / 'report.json', {
        'status': 'prepared',
        'scope': 'Fossil Linux exact %H C-side discarded-string candidate',
        'source': identity,
        'binary_sha256': BINARY_SHA256,
        'original_timeline_sha256': TIMELINE_SHA256,
        'candidate_timeline_sha256': sha(edited),
        'candidate_source': edited.relative_to(ROOT).as_posix(),
        'change': 'Skip discarded mprintf on exact non-verbose %H; retain hash_digits read',
        'retained': ['original SQL and wiki callback', 'all db_column calls',
                     'prefix and private-state work', 'row loop and limits',
                     'original fallback for all other formats and verbose mode'],
        'candidate_admission': 'unknown',
        'speedup_measured': False,
        'limitation': 'Source-level candidate only; compilation, semantic screen, and timing pending',
    })
    print(json.dumps({'status': 'prepared', 'output': str(out)}))


if __name__ == '__main__':
    main()
