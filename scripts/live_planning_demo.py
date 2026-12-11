#!/usr/bin/env python3
"""Build and run a self-contained SQLite example for the live planning runner.

This is an infrastructure demonstration, not a new project evaluation.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from prototype.adaptive_planning.api import fingerprint

DATA = ROOT / 'data' / 'live-planning-demo'
PROTOCOL = ROOT / 'handoff' / 'local-live-experiment.json'
SOURCE = Path(__file__).resolve()


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(',', ':')) + '\n').encode('utf-8')


def save_json(path, value):
    path.write_bytes(json_bytes(value))


def file_ref(path):
    return {'path': path.relative_to(ROOT).as_posix(),
            'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def prepare(path, count):
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute('DROP TABLE IF EXISTS items')
        db.execute('CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL, note TEXT NOT NULL)')
        db.executemany('INSERT INTO items VALUES (?, ?, ?)',
                       ((i, f'item-{i:04d}', f'备注-{i % 7}') for i in range(count)))


def result(path, arm):
    with sqlite3.connect(path) as db:
        if arm == 'original':
            rows = db.execute('SELECT id, name, note FROM items ORDER BY id').fetchall()
            output = []
            for item_id, name, note in rows:
                note.upper()  # Pure, executed presentation work with no retained consumer.
                output.append([item_id, name])
        else:
            output = [list(row) for row in
                      db.execute('SELECT id, name FROM items ORDER BY id')]
    return json_bytes(output)


def observation(path):
    with sqlite3.connect(path) as db:
        schema = db.execute("SELECT name, sql FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
        rows = db.execute('SELECT id, name, note FROM items ORDER BY id').fetchall()
    return json_bytes({'schema': schema, 'items': rows})


def build():
    if DATA.exists() or PROTOCOL.exists():
        raise SystemExit('Demo data or local protocol already exists; preserve it or choose a clean checkout.')
    with tempfile.TemporaryDirectory(prefix='reversedb-live-demo-') as directory:
        db_path = Path(directory) / 'validation.sqlite'
        for count in (0, 1, 7, 200):
            prepare(db_path, count)
            original_output = result(db_path, 'original')
            original_state = observation(db_path)
            prepare(db_path, count)
            if result(db_path, 'without_note') != original_output or observation(db_path) != original_state:
                raise SystemExit(f'Demo semantic comparison failed for {count} rows')

    DATA.mkdir(parents=True)
    context = {
        'project': 'sqlite-demo', 'workload': 'list-all-items',
        'deployment': 'linux-stdlib', 'batch': 'demo-001',
        'source_sha256': hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        'contract': 'Successful fixed-fixture list; exact JSON and complete SQLite state',
        'timing_boundary': 'whole Python command including process startup'
    }
    context_hash = fingerprint(context)
    report = DATA / 'validation.json'
    save_json(report, {'status': 'passed', 'scope': context['contract'],
                       'checked_row_counts': [0, 1, 7, 200],
                       'checks': ['exact output', 'complete schema and rows']})
    gate_input = DATA / 'deletion-gate.json'
    save_json(gate_input, {
        'graph': {'nodes': ['result', 'items', 'note_render'],
                  'roots': [{'node': 'result'}],
                  'edges': [{'from': 'result', 'to': 'items'}]},
        'facts': {}, 'removed': ['note_render'],
        'obligations': {'source_binding_valid': True,
                        'dependency_summary_complete': True,
                        'scope_assumptions_declared': True,
                        'boundary_edits_valid': True}
    })
    artifact = file_ref(SOURCE)
    validation = {'context': context_hash, 'evidence': [file_ref(report)]}
    catalog = {
        'schema': 'adaptive-plan-portfolio/v1', 'context': context,
        'engine_bindings': [file_ref(ROOT / 'prototype' / 'module_pruning' / 'demand_model.py'),
                            file_ref(ROOT / 'prototype' / 'adaptive_planning' / 'framework.py')],
        'candidates': [
            {'id': 'original', 'family': 'original', 'context': context_hash,
             'authority': 'reviewed_experiment', 'regions': [],
             'artifacts': [artifact], 'validation': validation, 'gates': []},
            {'id': 'without_note', 'family': 'deletion', 'context': context_hash,
             'authority': 'reviewed_experiment', 'regions': ['note_render'],
             'artifacts': [artifact], 'validation': validation,
             'gates': [{'kind': 'deletion', 'input': file_ref(gate_input)}]}
        ]
    }
    catalog_path = DATA / 'catalog.json'
    save_json(catalog_path, catalog)
    db = 'data/live-planning-demo/working.sqlite'
    command = ['python3', '-B', 'scripts/live_planning_demo.py']
    arms = {}
    for arm in ('original', 'without_note'):
        arms[arm] = {
            'cwd': '.',
            'prepare': command + ['prepare', '--db', db, '--count', '200'],
            'run': command + ['run', '--db', db, '--arm', arm],
            'observe': command + ['observe', '--db', db]
        }
    save_json(PROTOCOL, {
        'catalog': '../data/live-planning-demo/catalog.json',
        'context_labels': {key: context[key] for key in
                           ('project', 'workload', 'deployment', 'batch')},
        'blocks': {'warmup': 2, 'selection': 8, 'assessment': 8},
        'environment': {}, 'commands': arms
    })
    print(f'Generated {PROTOCOL.relative_to(ROOT)} and {catalog_path.relative_to(ROOT)}')
    print('Demo only: generated validation is bounded to the synthetic cases above.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('build', 'prepare', 'run', 'observe'))
    parser.add_argument('--db', type=Path)
    parser.add_argument('--count', type=int, default=200)
    parser.add_argument('--arm', choices=('original', 'without_note'))
    args = parser.parse_args()
    if args.action == 'build':
        build()
        return
    if args.db is None:
        parser.error('--db is required for prepare, run and observe')
    db = (ROOT / args.db).resolve()
    if not db.is_relative_to(ROOT / 'data'):
        parser.error('--db must be inside the repository data directory')
    if args.action == 'prepare':
        if args.count < 0:
            parser.error('--count must be nonnegative')
        prepare(db, args.count)
    elif args.action == 'run':
        if args.arm is None:
            parser.error('--arm is required for run')
        sys.stdout.buffer.write(result(db, args.arm))
    else:
        sys.stdout.buffer.write(observation(db))


if __name__ == '__main__':
    main()
