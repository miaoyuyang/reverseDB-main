#!/usr/bin/env python3
"""Verify pinned Fossil source and run a fresh original-only Linux baseline.

This checks complete timeline output and repository state. It does not build,
recover, transform, or benchmark an optimized Fossil binary.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'scripts' / 'fossil'
MANIFEST = ROOT / 'handoff' / 'fossil-source-manifest.json'
COMMIT = '1573b8e66e402f7d3f5cf70d37036a4ba2966edd'
ARCHIVE_SHA256 = 'bb2a40fe04873fa9c27b22b14c0657d04733163543bfd7dc0d8c72c0ca5314d3'
FOSSIL_UUID = '52445a27f116603d784ad753c6acd494e0b02aeaf8502ee0fee0aa30030f4c4e'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n')


def source_identity(parser):
    if not SOURCE.is_dir() or not MANIFEST.is_file():
        parser.error('Copy scripts/fossil and handoff/fossil-source-manifest.json first')
    manifest = json.loads(MANIFEST.read_text())
    files = manifest.get('files', {})
    if (manifest.get('source_commit') != COMMIT or
            manifest.get('archive_sha256') != ARCHIVE_SHA256 or
            manifest.get('fossil_manifest_uuid') != FOSSIL_UUID or
            len(files) != 983):
        parser.error('Fossil source manifest differs from the reviewed ZIP')
    for relative, expected in files.items():
        path = (SOURCE / relative).resolve()
        if (not path.is_relative_to(SOURCE.resolve()) or
                not path.is_file() or sha(path) != expected):
            parser.error(f'Pinned Fossil source differs: {relative}')
    actual = {p.relative_to(SOURCE).as_posix() for p in SOURCE.rglob('*') if p.is_file()}
    if actual != set(files):
        parser.error('Fossil source folder has missing or extra files')
    if (SOURCE / 'VERSION').read_text().strip() != '2.28':
        parser.error('Fossil VERSION is not 2.28')
    if (SOURCE / 'manifest.uuid').read_text().strip() != FOSSIL_UUID:
        parser.error('Fossil manifest UUID differs')
    return {'method': 'reviewed_local_zip', 'commit': COMMIT,
            'archive_url': manifest['archive_url'],
            'archive_sha256': ARCHIVE_SHA256,
            'fossil_manifest_uuid': FOSSIL_UUID,
            'verified_files': len(files)}


def state(path):
    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
        schema = db.execute(
            'SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name'
        ).fetchall()
        tables = {}
        for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
            quoted = '"' + name.replace('"', '""') + '"'
            rows = [[{'bytes_hex': x.hex()} if isinstance(x, bytes) else x for x in row]
                    for row in db.execute('SELECT * FROM ' + quoted)]
            tables[name] = sorted(rows, key=lambda row: json.dumps(row, ensure_ascii=False))
    return {'schema': [list(row) for row in schema], 'tables': tables}


def stream(n):
    result = bytearray()
    parents = {}
    for i in range(1, n + 1):
        content = f'file version {i}\n完整内容\n'.encode()
        message = f'Change {i}: <b>metadata</b> [https://example.invalid|link] café 中文\n'.encode()
        branch = 'master' if i % 5 else 'feature'
        author = f'user{i % 7}'
        result.extend(f'blob\nmark :{2*i}\ndata {len(content)}\n'.encode() + content + b'\n')
        result.extend(f'commit refs/heads/{branch}\nmark :{2*i+1}\ncommitter {author} <{author}@example.invalid> {1700000000+i*60} +0000\ndata {len(message)}\n'.encode() + message)
        parent = parents.get(branch, parents.get('master'))
        if parent:
            result.extend(f'from :{parent}\n'.encode())
        result.extend(f'M 100644 :{2*i} file-{i%11}.txt\n\n'.encode())
        parents[branch] = 2*i + 1
    return bytes(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-source', action='store_true',
                        help='Check all pinned source files and exit')
    parser.add_argument('--size', type=int, choices=(100, 2000), default=100)
    parser.add_argument('--binary', type=Path,
                        default=ROOT / 'evidence' / 'fossil-build-v1' / 'fossil')
    parser.add_argument('--out', type=Path,
                        help='New evidence directory inside this repository')
    args = parser.parse_args()
    identity = source_identity(parser)
    if args.verify_source:
        print(json.dumps({'status': 'verified', 'source': identity}))
        return
    if args.out is None:
        parser.error('--out is required for a baseline run')
    binary = args.binary.resolve()
    if not binary.is_file():
        parser.error(f'Built original Fossil binary is missing: {binary}')
    out = args.out.resolve()
    if not out.is_relative_to(ROOT) or out.exists():
        parser.error('--out must name a new directory inside this repository')
    out.mkdir(parents=True)
    protocol = {
        'scope': 'fresh original Fossil timeline baseline on Linux',
        'source': identity,
        'size': args.size,
        'fixture': 'deterministic Git fast-import, two branches, seven authors, Unicode content and markup',
        'variants': {'default': [], 'full': ['--full'], 'hash': ['--format', '%H']},
        'order': 'timeline before 2030-01-01T00:00:00Z, all rows, UTC',
        'schedule': 'one warmup and two original repetitions per variant',
        'checks': 'exact output stability and complete SQLite schema/table-state preservation',
        'timing': 'not a performance comparison; command durations are diagnostics only',
    }
    save(out / 'protocol.json', protocol)
    report = {'status': 'running', 'scope': protocol['scope'], 'source': identity,
              'size': args.size, 'optimized': False}
    commands = []
    def run(name, arguments, env):
        start = time.perf_counter_ns()
        completed = subprocess.run([str(binary), *map(str, arguments)], cwd=out,
                                   env=env, capture_output=True, timeout=600)
        elapsed_ms = (time.perf_counter_ns() - start) / 1e6
        stdout = out / f'{name}.stdout'
        stderr = out / f'{name}.stderr'
        stdout.write_bytes(completed.stdout)
        stderr.write_bytes(completed.stderr)
        commands.append({'name': name, 'argv': [str(binary), *map(str, arguments)],
                         'exit_code': completed.returncode,
                         'diagnostic_wall_ms': elapsed_ms,
                         'stdout_sha256': sha(stdout), 'stderr_sha256': sha(stderr)})
        save(out / 'commands.json', commands)
        if completed.returncode:
            raise RuntimeError(f'{name} failed with exit {completed.returncode}; see {stderr}')
        return completed.stdout
    try:
        env = dict(os.environ, FOSSIL_HOME=str(out / 'home'), LC_ALL='C', TZ='UTC')
        (out / 'home').mkdir()
        version = run('version', ['version', '-v'], env).decode(errors='replace')
        if not re.search(r'\b2\.28\b', version):
            raise ValueError('Built Fossil binary does not report version 2.28')
        fixture = out / 'history.git-export'
        fixture.write_bytes(stream(args.size))
        database = out / 'repository.fossil'
        run('import', ['import', '--git', '--no-vacuum', database, fixture], env)
        before = state(database)
        save(out / 'before-state.json', before)
        with sqlite3.connect(database) as db:
            commits = db.execute("SELECT count(*) FROM event WHERE type='ci'").fetchone()[0]
            users = db.execute('SELECT count(DISTINCT user) FROM event').fetchone()[0]
        if commits != args.size or users != 7:
            raise ValueError(f'Incomplete repository fixture: {commits} commits, {users} users')
        outputs = []
        for variant, options in protocol['variants'].items():
            arguments = ['timeline', 'before', '2030-01-01T00:00:00Z',
                         '-R', database, '-n', '0', '-W', '0', '--utc', *options]
            warmup = run(f'{variant}-warmup', arguments, env)
            if not warmup:
                raise ValueError(f'{variant} timeline output is empty')
            for repeat in (1, 2):
                value = run(f'{variant}-original-{repeat}', arguments, env)
                if value != warmup:
                    raise ValueError(f'{variant} timeline output changed in repeat {repeat}')
                outputs.append({'variant': variant, 'repeat': repeat,
                                'bytes': len(value),
                                'sha256': hashlib.sha256(value).hexdigest()})
            if state(database) != before:
                raise ValueError(f'{variant} timeline changed the complete repository state')
            print(f'{variant} complete', flush=True)
        if source_identity(parser) != identity:
            raise ValueError('Pinned source changed during baseline')
        report.update(status='passed', binary={'path': str(binary),
                                                'sha256': sha(binary),
                                                'version_output': version.strip()},
                      fixture={'commits': commits, 'authors': users,
                               'fast_import_sha256': sha(fixture)},
                      outputs=outputs,
                      checks=['pinned source', 'original binary version',
                              'full synthetic repository', 'stable complete timeline output',
                              'complete repository state unchanged'],
                      limitation='Original-only baseline; no candidate, admission or speedup')
    except BaseException as error:
        report.update(status='failed', error=f'{type(error).__name__}: {error}')
        raise
    finally:
        save(out / 'report.json', report)
        print(json.dumps({'status': report['status'], 'output': str(out)}), flush=True)


if __name__ == '__main__':
    main()
