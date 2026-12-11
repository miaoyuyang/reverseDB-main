#!/usr/bin/env python3
"""Run one reviewed, two-arm experiment and bind fresh costs to the planner.

The catalog must already contain passing semantic evidence for its candidate.
This runner checks admission before executing either arm. Exact stdout and
post-run observation equality are additional controls, not semantic proofs.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from prototype.adaptive_planning.adapters import reviewed_framework


class UnavailableMeasurements:
    def measure(self, context, candidate, store):
        return None


class BoundMeasurements:
    def measure(self, context, candidate, store):
        return candidate.get('cost')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def ref(path):
    return {'path': path.relative_to(ROOT).as_posix(), 'sha256': digest(path.read_bytes())}


def command_spec(value, name):
    if not isinstance(value, list) or not value or not all(isinstance(x, str) and x for x in value):
        raise ValueError(f'{name} must be a nonempty argument array')
    return value


def within_root(value):
    path = (ROOT / value).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError('Experiment paths must stay inside the repository')
    return path


def run_step(out, split, block, arm, step, spec, environment):
    command = command_spec(spec[step], f'{arm}.{step}')
    cwd = within_root(spec.get('cwd', '.'))
    if not cwd.is_dir():
        raise ValueError(f'Missing working directory: {cwd}')
    start = time.perf_counter_ns()
    completed = subprocess.run(command, cwd=cwd, env=environment,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               check=False)
    elapsed = (time.perf_counter_ns() - start) / 1_000_000
    prefix = f'{split}-{block:03d}-{arm}-{step}'
    stdout_path = out / f'{prefix}.stdout'
    stderr_path = out / f'{prefix}.stderr'
    stdout_path.write_bytes(completed.stdout)
    stderr_path.write_bytes(completed.stderr)
    record = {'split': split, 'block': block, 'arm': arm, 'step': step,
              'argv': command, 'cwd': cwd.relative_to(ROOT).as_posix(),
              'exit_code': completed.returncode, 'elapsed_ms': elapsed,
              'stdout_bytes': len(completed.stdout),
              'stdout': ref(stdout_path), 'stderr': ref(stderr_path)}
    write_json(out / f'{prefix}.json', record)
    if completed.returncode:
        raise RuntimeError(f'{arm} {step} failed in {split} block {block}; see {prefix}.stderr')
    if step in ('run', 'observe') and not completed.stdout:
        raise RuntimeError(f'{arm} {step} emitted no canonical observation in {split} block {block}')
    return record


def run_block(out, split, block, arms, specs, environment):
    order = arms if block % 2 == 0 else tuple(reversed(arms))
    records = {}
    for arm in order:
        spec = specs[arm]
        run_step(out, split, block, arm, 'prepare', spec, environment)
        timed = run_step(out, split, block, arm, 'run', spec, environment)
        observed = run_step(out, split, block, arm, 'observe', spec, environment)
        records[arm] = {'run': timed, 'observe': observed}
    original, candidate = arms
    for step in ('run', 'observe'):
        left = records[original][step]['stdout']['sha256']
        right = records[candidate][step]['stdout']['sha256']
        if left != right:
            raise RuntimeError(f'{step} output differs in {split} block {block}; raw output retained')
    return {arm: records[arm]['run']['elapsed_ms'] for arm in arms}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('protocol', type=Path)
    parser.add_argument('--out', type=Path, required=True,
                        help='New directory inside the repository, e.g. evidence/live-study-001')
    args = parser.parse_args()
    if not args.protocol.is_file():
        parser.error(f'Protocol file not found: {args.protocol}. For the '
                     'self-contained demonstration run '
                     '`python3 -B scripts/live_planning_demo.py build` first; '
                     'for a real project, create and fill the local protocol.')
    protocol_bytes = args.protocol.read_bytes()
    if b'replace-with-' in protocol_bytes or b'PATH_TO_' in protocol_bytes:
        parser.error('Protocol still contains example placeholders; fill in the '
                     'project labels, candidate ID, and all commands before running.')
    protocol = json.loads(protocol_bytes)
    catalog_path = Path(protocol['catalog'])
    if not catalog_path.is_absolute():
        catalog_path = args.protocol.parent / catalog_path
    if not catalog_path.is_file():
        parser.error(f'Catalog file not found: {catalog_path}. Create a reviewed '
                     'adaptive-plan-portfolio/v1 catalog and set its path in the protocol.')
    catalog_bytes = catalog_path.read_bytes()
    catalog = json.loads(catalog_bytes)
    candidates = catalog['candidates']
    if len(candidates) != 2 or {c['id'] for c in candidates} != set(protocol['commands']):
        raise ValueError('Exactly original and one candidate with matching commands are required')
    original = next(c for c in candidates if c['id'] == 'original')
    candidate = next(c for c in candidates if c['id'] != 'original')
    if not re.fullmatch(r'[A-Za-z0-9_-]+', candidate['id']):
        raise ValueError('Candidate ID must use letters, digits, underscores or hyphens')
    if any('cost' in c for c in candidates):
        raise ValueError('Input catalog must not contain archived costs')
    arms = ('original', candidate['id'])
    for arm in arms:
        spec = protocol['commands'][arm]
        for step in ('prepare', 'run', 'observe'):
            command_spec(spec.get(step), f'{arm}.{step}')
        within_root(spec.get('cwd', '.'))
    blocks = protocol['blocks']
    if (not isinstance(blocks, dict) or
            any(type(blocks.get(k)) is not int or blocks[k] < (6 if k != 'warmup' else 0)
                for k in ('warmup', 'selection', 'assessment'))):
        raise ValueError('Require nonnegative warmup and at least six selection/assessment blocks')
    if any(k not in protocol['context_labels'] or not isinstance(protocol['context_labels'][k], str)
           or not protocol['context_labels'][k]
           for k in ('project', 'workload', 'deployment', 'batch')):
        raise ValueError('Missing nonempty context labels')
    for key in ('project', 'workload', 'deployment', 'batch'):
        if catalog['context'].get(key) != protocol['context_labels'][key]:
            raise ValueError(f'{key} label must match the bound catalog context')
    preflight = reviewed_framework(ROOT, measurements=UnavailableMeasurements()).select_catalog(catalog)
    if preflight['admission'][candidate['id']]['status'] != 'eligible':
        raise ValueError('Candidate not semantically admitted: ' +
                         json.dumps(preflight['admission'][candidate['id']]))

    out = args.out.resolve()
    if not out.is_relative_to(ROOT) or out.exists():
        raise ValueError('Output must be a new directory inside the repository')
    out.mkdir(parents=True)
    (out / 'protocol.json').write_bytes(protocol_bytes)
    (out / 'catalog-input.json').write_bytes(catalog_bytes)
    write_json(out / 'preflight.json', preflight)
    write_json(out / 'runtime.json', {'platform': platform.platform(),
        'python': sys.version, 'machine': platform.machine(),
        'processor': platform.processor()})
    environment = dict(os.environ)
    overrides = protocol.get('environment', {})
    if not isinstance(overrides, dict) or not all(isinstance(k, str) and isinstance(v, str)
                                                   for k, v in overrides.items()):
        raise ValueError('environment must contain string keys and values')
    environment.update(overrides)
    timings = {'selection': {arm: [] for arm in arms},
               'assessment': {arm: [] for arm in arms}}
    try:
        for split in ('warmup', 'selection'):
            for block in range(blocks[split]):
                values = run_block(out, split, block, arms, protocol['commands'], environment)
                if split == 'selection':
                    for arm in arms:
                        timings[split][arm].append(values[arm])
        selection_ledger = out / 'selection-ledger.json'
        write_json(selection_ledger, {'protocol': ref(out / 'protocol.json'),
            'catalog_input': ref(out / 'catalog-input.json'),
            'runtime': ref(out / 'runtime.json'),
            'runs': [ref(path) for path in sorted(out.glob('selection-*.json'))]})
        for arm in arms:
            payload = {'context': candidate['context'], 'unit': 'ms',
                       'blocks': list(range(blocks['selection'])),
                       'values': timings['selection'][arm]}
            binding = out / f'{arm}-selection-cost.json'
            write_json(binding, payload)
            entry = next(c for c in candidates if c['id'] == arm)
            entry['cost'] = {**payload, 'binding': ref(binding),
                             'evidence': [ref(selection_ledger)]}
        write_json(out / 'catalog-measured.json', catalog)
        result = reviewed_framework(ROOT, measurements=BoundMeasurements()).select_catalog(catalog)
        write_json(out / 'selection.json', result)
        if candidate['id'] not in result['measured_plans']:
            raise RuntimeError('Candidate measurement rejected: ' +
                               json.dumps(result['rejected_costs']))
        for block in range(blocks['assessment']):
            values = run_block(out, 'assessment', block, arms, protocol['commands'], environment)
            for arm in arms:
                timings['assessment'][arm].append(values[arm])
        assessment_ledger = out / 'assessment-ledger.json'
        write_json(assessment_ledger, {
            'runs': [ref(path) for path in sorted(out.glob('assessment-*.json'))]})
        labels = protocol['context_labels']
        with (out / 'paired-assessment.csv').open('w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=['project', 'workload', 'candidate',
                'status', 'deployment', 'batch', 'split', 'block', 'original_ms', 'candidate_ms'])
            writer.writeheader()
            for block, (baseline, alternative) in enumerate(zip(
                    timings['assessment']['original'], timings['assessment'][candidate['id']])):
                writer.writerow({**{k: labels[k] for k in ('project', 'workload', 'deployment', 'batch')},
                                 'candidate': candidate['id'], 'status': 'admitted',
                                 'split': 'assessment', 'block': block,
                                 'original_ms': baseline, 'candidate_ms': alternative})
        write_json(out / 'completed.json', {'status': 'passed',
            'selected': result['selected'], 'protocol': ref(out / 'protocol.json'),
            'catalog_input': ref(out / 'catalog-input.json'),
            'selection_ledger': ref(selection_ledger),
            'assessment_ledger': ref(assessment_ledger),
            'assessment_pairs': blocks['assessment'],
            'scope': 'Exact command output and observation agreement under supplied contract'})
        print(json.dumps({'selected': result['selected'], 'output': str(out)}))
    except Exception as error:
        write_json(out / 'failure.json', {'status': 'failed', 'reason': f'{type(error).__name__}: {error}'})
        raise


if __name__ == '__main__':
    main()
