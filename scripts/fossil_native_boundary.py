#!/usr/bin/env python3
"""Bind the fresh Linux Fossil binary to native source boundary obligations.

This is a source/symbol fact extractor, not decompilation or admission. It
records unresolved pointer and callback semantics before any native lowering.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess

from fossil_fresh_baseline import ROOT, SOURCE, save, sha, source_identity

BINARY = ROOT / 'evidence' / 'fossil-build-v1' / 'fossil'
BINARY_SHA256 = 'ddeb26c2b3634227d9bb7e96fd2a63b08fc61fdeef13fbb9216266f32836db80'
BUILD_ID = '99c6f3f3c7dd683a689fd55ea1ad9b3f1a975a27'
SIGNATURES = {
    'db_step': ('db.c', r'\bint\s+db_step\s*\(\s*Stmt\s*\*\s*pStmt\s*\)'),
    'db_column_int': ('db.c', r'\bint\s+db_column_int\s*\(\s*Stmt\s*\*\s*pStmt\s*,\s*int\s+N\s*\)'),
    'db_column_text': ('db.c', r'\bconst\s+char\s*\*\s*db_column_text\s*\(\s*Stmt\s*\*\s*pStmt\s*,\s*int\s+N\s*\)'),
    'print_timeline': ('timeline.c', r'\bvoid\s+print_timeline\s*\(\s*Stmt\s*\*\s*q\s*,\s*int\s+nLimit\s*,\s*int\s+width\s*,\s*const\s+char\s*\*\s*zFormat\s*,\s*int\s+verboseFlag\s*\)'),
    'timeline_query_for_tty': ('timeline.c', r'\bconst\s+char\s*\*\s*timeline_query_for_tty\s*\(\s*void\s*\)'),
    'timeline_cmd': ('timeline.c', r'\bvoid\s+timeline_cmd\s*\(\s*void\s*\)'),
}


def command(*argv):
    result = subprocess.run(argv, capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise RuntimeError(f'{argv[0]} failed: {result.stderr.strip()}')
    return result.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True,
                        help='New evidence directory inside the repository')
    args = parser.parse_args()
    identity = source_identity(parser)
    if not BINARY.is_file() or sha(BINARY) != BINARY_SHA256:
        parser.error('The exact fresh Linux Fossil binary is missing or changed')
    out = args.out.resolve()
    if not out.is_relative_to(ROOT) or out.exists():
        parser.error('--out must name a new directory inside this repository')
    out.mkdir(parents=True)
    report = {'status': 'running', 'source': identity,
              'binary_sha256': BINARY_SHA256,
              'scope': 'fresh x86-64 native source/symbol boundary'}
    try:
        header = command('readelf', '-h', str(BINARY))
        notes = command('readelf', '-n', str(BINARY))
        symbols = command('nm', '-an', str(BINARY))
        if not (re.search(r'Class:\s+ELF64\b', header) and
                re.search(r'Type:\s+DYN\b', header) and
                re.search(r'Machine:\s+Advanced Micro Devices X86-64\b', header)):
            raise ValueError('Expected ELF64 x86-64 PIE binary not found')
        ids = re.findall(r'Build ID:\s*([0-9a-fA-F]+)', notes)
        if BUILD_ID not in ids:
            raise ValueError('ELF Build ID differs from the reviewed Linux build')
        addresses = {}
        for line in symbols.splitlines():
            match = re.fullmatch(r'([0-9a-fA-F]+)\s+([Tt])\s+(\S+)', line.strip())
            if match and match[3] in SIGNATURES:
                if match[3] in addresses:
                    raise ValueError(f'Duplicate target symbol: {match[3]}')
                addresses[match[3]] = {'address': '0x' + match[1],
                                        'symbol_kind': match[2]}
        if set(addresses) != set(SIGNATURES):
            raise ValueError(f'Missing target symbols: {sorted(set(SIGNATURES) - set(addresses))}')
        source_text = {name: (SOURCE / 'src' / name).read_text()
                       for name in ('db.c', 'timeline.c')}
        functions = {}
        for name, (filename, pattern) in SIGNATURES.items():
            matches = list(re.finditer(pattern, source_text[filename], re.S))
            if len(matches) != 1:
                raise ValueError(f'Expected one pinned source signature for {name}')
            line = source_text[filename].count('\n', 0, matches[0].start()) + 1
            functions[name] = {**addresses[name],
                               'source': 'scripts/fossil/src/' + filename,
                               'source_line': line,
                               'source_sha256': sha(SOURCE / 'src' / filename),
                               'declaration': matches[0].group(0)}
        db_text = source_text['db.c']
        timeline_text = source_text['timeline.c']
        required_facts = {
            'db_step_calls_sqlite': 'rc = sqlite3_step(pStmt->pStmt);' in db_text,
            'db_column_int_calls_sqlite': 'return sqlite3_column_int(pStmt->pStmt, N);' in db_text,
            'db_column_text_calls_sqlite': 'return (char*)sqlite3_column_text(pStmt->pStmt, N);' in db_text,
            'timeline_registers_wiki_callback': bool(re.search(
                r'sqlite3_create_function\s*\(\s*g\.db\s*,\s*"wiki_to_text".*?wiki_to_text_sqlfunc',
                timeline_text, re.S)),
        }
        if not all(required_facts.values()):
            raise ValueError(f'Pinned source boundary changed: {required_facts}')
        obligations = [
            {'id': 'sqlite_step_effects', 'status': 'unresolved',
             'reason': 'sqlite3_step can execute SQL functions and report failures; source call alone is not an effect summary'},
            {'id': 'text_pointer_lifetime', 'status': 'unresolved',
             'reason': 'db_column_text returns a const char pointer from sqlite3_column_text; borrowing and invalidation across step/finalize need a checked native rule'},
            {'id': 'wiki_callback_registration', 'status': 'unresolved',
             'reason': 'timeline_query_for_tty registers wiki_to_text; removing its SQL use does not by itself justify dropping registration or callback effects'},
            {'id': 'native_lowering', 'status': 'unresolved',
             'reason': 'No x86-64 recovered-function lowering and whole-region typed/effect correspondence is bound'},
        ]
        record = {'schema': 'fossil-native-boundary/v1',
                  'source': identity,
                  'binary': {'path': BINARY.relative_to(ROOT).as_posix(),
                             'sha256': BINARY_SHA256,
                             'build_id': BUILD_ID,
                             'elf_class': 'ELF64', 'machine': 'x86-64', 'type': 'PIE'},
                  'functions': functions, 'source_facts': required_facts,
                  'obligations': obligations,
                  'candidate_admission': 'unknown',
                  'selection': None,
                  'interpretation': 'Source declarations and ELF symbols are bound; effects, ownership and lowering remain unproved'}
        save(out / 'boundary.json', record)
        report.update(status='analyzed', functions=len(functions),
                      unresolved=[row['id'] for row in obligations],
                      candidate_admission='unknown', selection=None,
                      boundary='boundary.json',
                      limitation='No candidate or native backend admitted; no binary decompilation or performance comparison')
    except BaseException as error:
        report.update(status='failed', error=f'{type(error).__name__}: {error}')
        raise
    finally:
        save(out / 'report.json', report)
        print(json.dumps({'status': report['status'], 'output': str(out)}), flush=True)


if __name__ == '__main__':
    main()
