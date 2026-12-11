#!/usr/bin/env python3
"""Measure an A/A control on the verified 5,000-item original beets fixture.

Both arms call the same pinned ExportPlugin.run. This control does not evaluate
an optimized candidate or establish a speedup.
"""
import argparse
import json
import os
from pathlib import Path
import statistics
import sys
import time

from beets_fresh_baseline import (ROOT, SOURCE, run_export, sha, snapshot,
                                  source_identity, write_json)

BASELINE = ROOT / 'evidence' / 'beets-fresh-5000-v1'
BLOCKS = 8
MAX_MEDIAN_PAIR_PCT = 5.0
MAX_PAIR_PCT = 15.0
MAX_HALF_DRIFT_PCT = 10.0


def pct_difference(a, b):
    return 100.0 * abs(a - b) / ((a + b) / 2.0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True,
                        help='New evidence directory inside the repository')
    args = parser.parse_args()
    if not SOURCE.is_dir():
        parser.error('Pinned beets source is missing from scripts/beets')
    identity = source_identity(parser)
    baseline_report_path = BASELINE / 'report.json'
    db_path = BASELINE / 'fixture' / 'library.db'
    music = BASELINE / 'fixture' / 'music'
    if not baseline_report_path.is_file() or not db_path.is_file() or not music.is_dir():
        parser.error('The passed 5,000-item baseline fixture is missing')
    baseline = json.loads(baseline_report_path.read_text())
    if (baseline.get('status') != 'passed' or baseline.get('size') != 5000 or
            baseline.get('source') != identity or len(baseline.get('outputs', [])) != 2 or
            baseline['outputs'][0]['sha256'] != baseline['outputs'][1]['sha256']):
        parser.error('The 5,000-item baseline report is not the expected passed source')
    expected_sha = baseline['outputs'][0]['sha256']
    if sha(BASELINE / 'original-1.json') != expected_sha:
        parser.error('The original baseline output no longer matches its report')
    out = args.out.resolve()
    if not out.is_relative_to(ROOT) or out.exists():
        parser.error('--out must name a new directory inside this repository')

    # Freeze the fixed schedule and thresholds before executing any measured run.
    out.mkdir(parents=True)
    protocol = {
        'scope': 'original beets A/A control; no candidate',
        'source': identity,
        'fixture': BASELINE.relative_to(ROOT).as_posix(),
        'fixture_size': 5000,
        'entry': 'ExportPlugin.run, complete JSON library export, id+ sort',
        'boundary': 'wall and thread CPU time around ExportPlugin.run only; excludes setup and output audit',
        'warmups': 2,
        'blocks': BLOCKS,
        'arm_order': [['A', 'A_prime'] if i % 2 == 0 else ['A_prime', 'A']
                      for i in range(BLOCKS)],
        'acceptance': {
            'median_absolute_pair_difference_pct_at_most': MAX_MEDIAN_PAIR_PCT,
            'maximum_absolute_pair_difference_pct_at_most': MAX_PAIR_PCT,
            'first_vs_second_half_median_drift_pct_at_most': MAX_HALF_DRIFT_PCT,
        },
        'failure_policy': 'Keep every run; diagnose a failed control before candidate timing',
    }
    write_json(out / 'protocol.json', protocol)
    report = {'status': 'running', 'scope': protocol['scope'], 'source': identity,
              'baseline': protocol['fixture'], 'optimized': False}
    runs = []
    try:
        os.environ['BEETSDIR'] = str(BASELINE / 'config')
        os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
        sys.path.insert(0, str(SOURCE))
        import beets
        from beets.library import Library
        from beetsplug.export import ExportPlugin

        beets.config['plugins'] = []
        plugin = ExportPlugin()
        before = snapshot(db_path)
        if len(before['tables']['items']) != 5000 or len(before['tables']['albums']) != 500:
            raise ValueError('Baseline fixture counts changed')
        media_before = {p.name: sha(p) for p in sorted(music.glob('*.wav'))}
        if len(media_before) != 5000:
            raise ValueError('Baseline media count changed')
        library = Library(db_path, directory=music)
        try:
            schedule = [('warmup', None, 'A'), ('warmup', None, 'A_prime')]
            schedule += [('measured', block + 1, arm)
                         for block, order in enumerate(protocol['arm_order'])
                         for arm in order]
            for index, (phase, block, arm) in enumerate(schedule, start=1):
                target = out / f'{index:02d}-{phase}-{arm}.json'
                wall_start = time.perf_counter_ns()
                cpu_start = time.thread_time_ns()
                run_export(plugin, library, target)
                cpu_ns = time.thread_time_ns() - cpu_start
                wall_ns = time.perf_counter_ns() - wall_start
                digest = sha(target)
                if digest != expected_sha:
                    raise ValueError(f'Output differs from baseline in run {index}')
                runs.append({'index': index, 'phase': phase, 'block': block,
                             'arm': arm, 'wall_ns': wall_ns, 'cpu_ns': cpu_ns,
                             'output_sha256': digest, 'output_bytes': target.stat().st_size})
                write_json(out / 'runs.json', runs)
                print(f'{index}/{len(schedule)} {phase} {arm} complete', flush=True)
        finally:
            library._close()
        if snapshot(db_path) != before:
            raise ValueError('A/A control changed the complete database state')
        media_after = {p.name: sha(p) for p in sorted(music.glob('*.wav'))}
        if media_after != media_before:
            raise ValueError('A/A control changed media files')

        pairs = []
        for block in range(1, BLOCKS + 1):
            rows = [r for r in runs if r['block'] == block]
            a = next(r for r in rows if r['arm'] == 'A')
            b = next(r for r in rows if r['arm'] == 'A_prime')
            pairs.append({'block': block, 'A_wall_ms': a['wall_ns'] / 1e6,
                          'A_prime_wall_ms': b['wall_ns'] / 1e6,
                          'absolute_pair_difference_pct': pct_difference(a['wall_ns'], b['wall_ns'])})
        differences = [p['absolute_pair_difference_pct'] for p in pairs]
        first_half = statistics.median(r['wall_ns'] for r in runs
                                       if r['block'] is not None and r['block'] <= BLOCKS // 2)
        second_half = statistics.median(r['wall_ns'] for r in runs
                                        if r['block'] is not None and r['block'] > BLOCKS // 2)
        summary = {
            'pairs': pairs,
            'median_absolute_pair_difference_pct': statistics.median(differences),
            'maximum_absolute_pair_difference_pct': max(differences),
            'first_vs_second_half_median_drift_pct': pct_difference(first_half, second_half),
            'median_wall_ms': statistics.median(r['wall_ns'] for r in runs if r['block'] is not None) / 1e6,
            'median_cpu_ms': statistics.median(r['cpu_ns'] for r in runs if r['block'] is not None) / 1e6,
        }
        summary['accepted'] = (
            summary['median_absolute_pair_difference_pct'] <= MAX_MEDIAN_PAIR_PCT and
            summary['maximum_absolute_pair_difference_pct'] <= MAX_PAIR_PCT and
            summary['first_vs_second_half_median_drift_pct'] <= MAX_HALF_DRIFT_PCT)
        write_json(out / 'summary.json', summary)
        report.update(status='passed' if summary['accepted'] else 'noisy',
                      runs=len(runs), measured_pairs=BLOCKS, summary=summary,
                      checks=['pinned source', 'passed full fixture', 'all outputs match original baseline',
                              'complete database unchanged', 'all media retained'],
                      limitation='A/A control only; no candidate, semantic admission, or speedup')
    except BaseException as error:
        report.update(status='failed', error=f'{type(error).__name__}: {error}',
                      completed_runs=len(runs))
        raise
    finally:
        write_json(out / 'report.json', report)
        print(json.dumps({'status': report['status'], 'output': str(out)}), flush=True)


if __name__ == '__main__':
    main()
