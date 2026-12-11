#!/usr/bin/env python3
"""Recover functions from the fresh x86-64 Fossil binary using Ghidra.

This records actual decompiler output. It does not recompile, optimize, or
admit a recovered function as semantically equivalent to the original.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess

from fossil_fresh_baseline import ROOT, save, sha, source_identity

BINARY = ROOT / 'evidence' / 'fossil-build-v1' / 'fossil'
BINARY_SHA256 = 'ddeb26c2b3634227d9bb7e96fd2a63b08fc61fdeef13fbb9216266f32836db80'
BOUNDARY = ROOT / 'evidence' / 'fossil-native-boundary-v1' / 'boundary.json'
SCRIPT = ROOT / 'prototype' / 'fossil' / 'ghidra' / 'RecoverFossil.java'
FUNCTIONS = {'timeline_cmd', 'print_timeline', 'timeline_query_for_tty',
             'wiki_to_text_sqlfunc', 'wiki_convert_flags', 'wiki_convert',
             'html_to_plaintext', 'db_step', 'db_column_text', 'db_column_int'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ghidra-root', type=Path, required=True,
                        help='Extracted official Ghidra 12.2 distribution')
    parser.add_argument('--java-home', type=Path,
                        help='JDK 25 home if it is not already available')
    parser.add_argument('--out', type=Path, required=True,
                        help='New evidence directory inside the repository')
    args = parser.parse_args()
    identity = source_identity(parser)
    if not BINARY.is_file() or sha(BINARY) != BINARY_SHA256:
        parser.error('Fresh Linux Fossil binary is missing or changed')
    if not BOUNDARY.is_file():
        parser.error('Run the fresh Linux native boundary step first')
    boundary = json.loads(BOUNDARY.read_text())
    if (boundary.get('binary', {}).get('sha256') != BINARY_SHA256 or
            set(boundary.get('functions', {})) != {
                'timeline_cmd', 'print_timeline', 'timeline_query_for_tty',
                'db_step', 'db_column_text', 'db_column_int'}):
        parser.error('Linux native boundary identity differs')
    ghidra_root = args.ghidra_root.resolve()
    launcher = ghidra_root / 'support' / 'analyzeHeadless'
    properties = ghidra_root / 'Ghidra' / 'application.properties'
    if not launcher.is_file() or not properties.is_file():
        parser.error('Ghidra distribution is missing analyzeHeadless or application.properties')
    props = properties.read_text(errors='replace')
    if 'application.version=12.2' not in props.replace(' ', ''):
        parser.error('Expected the official Ghidra 12.2 distribution')
    env = dict(os.environ)
    if args.java_home is not None:
        java_home = args.java_home.resolve()
        if not (java_home / 'bin' / 'java').is_file() or not (java_home / 'bin' / 'javac').is_file():
            parser.error('--java-home must point to a complete JDK 25')
        env['JAVA_HOME'] = str(java_home)
        env['PATH'] = str(java_home / 'bin') + os.pathsep + env.get('PATH', '')
    out = args.out.resolve()
    if not out.is_relative_to(ROOT) or out.exists():
        parser.error('--out must name a new directory inside this repository')
    out.mkdir(parents=True)
    functions = out / 'functions'
    functions.mkdir()
    projects = out / 'projects'
    projects.mkdir()
    command = [str(launcher), str(projects), 'fossil_linux_v1',
               '-import', str(BINARY),
               '-scriptPath', str(SCRIPT.parent),
               '-postScript', SCRIPT.name, str(functions),
               '-analysisTimeoutPerFile', '1800', '-max-cpu', '8',
               '-log', str(out / 'ghidra.log'),
               '-scriptlog', str(out / 'script.log'), '-deleteProject']
    save(out / 'protocol.json', {
        'scope': 'fresh x86-64 Fossil native recovery; no optimization',
        'experiment_question': 'Can the exact hash-only timeline capability use less presentation work while preserving required behavior and complete repository state?',
        'next_gate': 'Review recovered ABI, SQLite effects, pointer lifetime, callback registration, and fallback contract before candidate admission',
        'source': identity, 'binary_sha256': BINARY_SHA256,
        'ghidra_root': str(ghidra_root), 'ghidra_properties_sha256': sha(properties),
        'recovery_script_sha256': sha(SCRIPT), 'command': command,
        'requested_functions': sorted(FUNCTIONS),
        'analysis_timeout_seconds': 1800,
    })
    report = {'status': 'running', 'source': identity,
              'binary_sha256': BINARY_SHA256, 'optimized': False,
              'candidate_admission': 'unknown', 'speedup_measured': False}
    try:
        result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True,
                                timeout=2100)
        (out / 'stdout.log').write_bytes(result.stdout)
        (out / 'stderr.log').write_bytes(result.stderr)
        if result.returncode:
            raise RuntimeError(f'Ghidra exited {result.returncode}; see stdout.log, stderr.log and ghidra.log')
        recovery_path = functions / 'recovery.json'
        if not recovery_path.is_file():
            raise ValueError('Ghidra did not write recovery.json')
        recovery = json.loads(recovery_path.read_text())
        records = recovery.get('functions', [])
        names = [row['name'] for row in records]
        if (set(names) != FUNCTIONS or len(names) != len(FUNCTIONS) or
                not all(row.get('completed') for row in records)):
            raise ValueError(f'Incomplete native recovery: {names}')
        if recovery.get('binary_sha256', '').lower() != BINARY_SHA256:
            raise ValueError('Recovered program differs from the pinned Linux binary')
        if not all((functions / (name + ext)).is_file()
                   for name in FUNCTIONS for ext in ('.c', '.asm')):
            raise ValueError('A recovered C or assembly artifact is missing')
        files = {p.relative_to(out).as_posix(): sha(p)
                 for p in sorted(functions.iterdir()) if p.is_file()}
        save(out / 'manifest.json', files)
        report.update(status='recovered', functions=len(records),
                      language=recovery.get('language'),
                      source_files_used=recovery.get('source_files_used'),
                      symbol_assisted=recovery.get('symbol_assisted'),
                      artifacts='functions',
                      limitation='Decompiler output only; ABI, ownership, callbacks, recompilation and candidate admission remain unresolved')
    except BaseException as error:
        report.update(status='failed', error=f'{type(error).__name__}: {error}')
        raise
    finally:
        save(out / 'report.json', report)
        print(json.dumps({'status': report['status'], 'output': str(out)}), flush=True)


if __name__ == '__main__':
    main()
