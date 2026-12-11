#!/usr/bin/env python3
"""Run a fixed original/original Fossil hash-timeline timing control."""
import argparse
import json
import os
from pathlib import Path
import resource
import statistics
import subprocess
import time

from fossil_fresh_baseline import ROOT, save, sha, source_identity, state

BASELINE = ROOT / 'evidence' / 'fossil-fresh-2000-v1'
BINARY = ROOT / 'evidence' / 'fossil-build-v1' / 'fossil'
BLOCKS = 8
MAX_MEDIAN_PAIR_PCT = 10.0
MAX_PAIR_PCT = 25.0
MAX_HALF_DRIFT_PCT = 15.0


def pct_difference(a, b):
    return 100.0 * abs(a - b) / ((a + b) / 2.0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True,
                        help='New evidence directory inside the repository')
    args = parser.parse_args()
    identity = source_identity(parser)
    baseline_path = BASELINE / 'report.json'
    repository = BASELINE / 'repository.fossil'
    baseline_stdout = BASELINE / 'hash-original-1.stdout'
    baseline_stderr = BASELINE / 'hash-original-1.stderr'
    if not all(p.is_file() for p in (baseline_path, repository,
                                      baseline_stdout, baseline_stderr, BINARY)):
        parser.error('Passed 2,000-commit baseline or original binary is missing')
    baseline = json.loads(baseline_path.read_text())
    expected = [row for row in baseline.get('outputs', []) if row['variant'] == 'hash']
    if (baseline.get('status') != 'passed' or baseline.get('size') != 2000 or
            baseline.get('source') != identity or len(expected) != 2 or
            expected[0]['sha256'] != expected[1]['sha256'] or
            sha(baseline_stdout) != expected[0]['sha256'] or
            sha(BINARY) != baseline.get('binary', {}).get('sha256')):
        parser.error('Original baseline, binary, or output identity changed')
    reference_state = json.loads((BASELINE / 'before-state.json').read_text())
    if state(repository) != reference_state:
        parser.error('The complete baseline repository state changed')
    out = args.out.resolve()
    if not out.is_relative_to(ROOT) or out.exists():
        parser.error('--out must name a new directory inside this repository')

    out.mkdir(parents=True)
    command = [str(BINARY), 'timeline', 'before', '2030-01-01T00:00:00Z',
               '-R', str(repository), '-n', '0', '-W', '0', '--utc',
               '--format', '%H']
    protocol = {
        'scope': 'Fossil 2,000-commit hash-only timeline A/A control',
        'source': identity,
        'binary_sha256': sha(BINARY),
        'repository': BASELINE.relative_to(ROOT).as_posix(),
        'command': command,
        'boundary': 'whole child-process wall time, including startup, repository open and stdout capture; excludes Python-side file writes and audits',
        'warmups': 2,
        'blocks': BLOCKS,
        'arm_order': [['A', 'A_prime'] if i % 2 == 0 else ['A_prime', 'A']
                      for i in range(BLOCKS)],
        'acceptance': {
            'median_absolute_pair_difference_pct_at_most': MAX_MEDIAN_PAIR_PCT,
            'maximum_absolute_pair_difference_pct_at_most': MAX_PAIR_PCT,
            'first_vs_second_half_median_drift_pct_at_most': MAX_HALF_DRIFT_PCT,
        },
        'failure_policy': 'Keep every run and diagnose a noisy control before candidate timing',
    }
    save(out / 'protocol.json', protocol)
    report = {'status': 'running', 'scope': protocol['scope'],
              'source': identity, 'optimized': False}
    runs = []
    try:
        home = out / 'home'
        home.mkdir()
        env = dict(os.environ, FOSSIL_HOME=str(home), LC_ALL='C', TZ='UTC')
        schedule = [('warmup', None, 'A'), ('warmup', None, 'A_prime')]
        schedule += [('measured', block + 1, arm)
                     for block, order in enumerate(protocol['arm_order'])
                     for arm in order]
        expected_stdout = expected[0]['sha256']
        expected_stderr = sha(baseline_stderr)
        for index, (phase, block, arm) in enumerate(schedule, start=1):
            child_before = resource.getrusage(resource.RUSAGE_CHILDREN)
            started = time.perf_counter_ns()
            completed = subprocess.run(command, cwd=out, env=env,
                                       capture_output=True, timeout=120)
            wall_ns = time.perf_counter_ns() - started
            child_after = resource.getrusage(resource.RUSAGE_CHILDREN)
            cpu_seconds = ((child_after.ru_utime + child_after.ru_stime) -
                           (child_before.ru_utime + child_before.ru_stime))
            stdout = out / f'{index:02d}-{phase}-{arm}.stdout'
            stderr = out / f'{index:02d}-{phase}-{arm}.stderr'
            stdout.write_bytes(completed.stdout)
            stderr.write_bytes(completed.stderr)
            if (completed.returncode != 0 or sha(stdout) != expected_stdout or
                    sha(stderr) != expected_stderr):
                raise ValueError(f'Run {index} differs from the original baseline; see {stdout} and {stderr}')
            runs.append({'index': index, 'phase': phase, 'block': block,
                         'arm': arm, 'wall_ns': wall_ns,
                         'child_cpu_seconds': cpu_seconds,
                         'stdout_sha256': expected_stdout,
                         'stderr_sha256': expected_stderr})
            save(out / 'runs.json', runs)
            print(f'{index}/{len(schedule)} {phase} {arm} complete', flush=True)
        if state(repository) != reference_state:
            raise ValueError('A/A control changed the complete repository state')
        if sha(BINARY) != protocol['binary_sha256']:
            raise ValueError('Original binary changed during the control')
        pairs = []
        for block in range(1, BLOCKS + 1):
            rows = [row for row in runs if row['block'] == block]
            a = next(row for row in rows if row['arm'] == 'A')
            b = next(row for row in rows if row['arm'] == 'A_prime')
            pairs.append({'block': block, 'A_wall_ms': a['wall_ns'] / 1e6,
                          'A_prime_wall_ms': b['wall_ns'] / 1e6,
                          'absolute_pair_difference_pct': pct_difference(a['wall_ns'], b['wall_ns']),
                          'signed_A_prime_minus_A_pct':
                          100.0 * (b['wall_ns'] - a['wall_ns']) /
                          ((a['wall_ns'] + b['wall_ns']) / 2.0)})
        differences = [row['absolute_pair_difference_pct'] for row in pairs]
        first_half = statistics.median(row['wall_ns'] for row in runs
                                       if row['block'] is not None and row['block'] <= BLOCKS // 2)
        second_half = statistics.median(row['wall_ns'] for row in runs
                                        if row['block'] is not None and row['block'] > BLOCKS // 2)
        measured = [row for row in runs if row['block'] is not None]
        summary = {
            'pairs': pairs,
            'median_absolute_pair_difference_pct': statistics.median(differences),
            'maximum_absolute_pair_difference_pct': max(differences),
            'first_vs_second_half_median_drift_pct': pct_difference(first_half, second_half),
            'median_wall_ms': statistics.median(row['wall_ns'] for row in measured) / 1e6,
            'median_child_cpu_ms': statistics.median(row['child_cpu_seconds'] for row in measured) * 1000,
        }
        summary['accepted'] = (
            summary['median_absolute_pair_difference_pct'] <= MAX_MEDIAN_PAIR_PCT and
            summary['maximum_absolute_pair_difference_pct'] <= MAX_PAIR_PCT and
            summary['first_vs_second_half_median_drift_pct'] <= MAX_HALF_DRIFT_PCT)
        save(out / 'summary.json', summary)
        report.update(status='passed' if summary['accepted'] else 'noisy',
                      runs=len(runs), measured_pairs=BLOCKS, summary=summary,
                      checks=['pinned source and binary', 'passed full repository fixture',
                              'all outputs match original baseline',
                              'complete repository state unchanged'],
                      limitation='A/A control only; no candidate, admission, or speedup')
    except BaseException as error:
        report.update(status='failed', error=f'{type(error).__name__}: {error}',
                      completed_runs=len(runs))
        raise
    finally:
        save(out / 'report.json', report)
        print(json.dumps({'status': report['status'], 'output': str(out)}), flush=True)


if __name__ == '__main__':
    main()
