#!/usr/bin/env python3
"""Screen the source-derived beets private-flex-read deletion candidate.

This untimed experiment compares complete exports and a real SQLite read-error
boundary. A mismatch rejects unrestricted admission, even if exports agree.
"""
import argparse
import ast
from contextlib import ExitStack
import inspect
import json
import os
from pathlib import Path
import sqlite3
import sys
import textwrap
from unittest.mock import patch

from beets_fresh_baseline import (ROOT, SOURCE, run_export, sha, snapshot,
                                  source_identity, write_json)

BASELINE = ROOT / 'evidence' / 'beets-fresh-100-v1'


def clone_database(source, target):
    with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
        src.backup(dst)


def observe(call):
    try:
        value = call()
        return {'kind': 'return', 'value': value, 'type': type(value).__name__}
    except Exception as error:
        return {'kind': 'exception', 'type': type(error).__name__,
                'message': str(error)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True,
                        help='New evidence directory inside the repository')
    parser.add_argument('--rq1', action='store_true',
                        help='Run the paired getter/export controls, without timing')
    parser.add_argument('--baseline', type=Path, default=BASELINE,
                        help='Passed 100-item baseline from this checkout')
    args = parser.parse_args()
    baseline_dir = args.baseline.resolve()
    if not baseline_dir.is_relative_to(ROOT):
        parser.error('--baseline must be inside this repository')
    if not SOURCE.is_dir():
        parser.error('Pinned beets source is missing from scripts/beets')
    identity = source_identity(parser)
    baseline_path = baseline_dir / 'report.json'
    if not baseline_path.is_file() or not (baseline_dir / 'fixture' / 'library.db').is_file():
        parser.error('The passed 100-item baseline fixture is missing')
    baseline = json.loads(baseline_path.read_text())
    if (baseline.get('status') != 'passed' or baseline.get('size') != 100 or
            baseline.get('source') != identity):
        parser.error('The 100-item baseline report does not match the pinned source')
    out = args.out.resolve()
    if not out.is_relative_to(ROOT) or out.exists():
        parser.error('--out must name a new directory inside this repository')
    out.mkdir(parents=True)
    protocol = {
        'scope': 'source-derived private flex read deletion; untimed semantic screen',
        'source': identity,
        'fixture': baseline_dir.relative_to(ROOT).as_posix(),
        'arms': ['original', 'candidate'],
        'candidate_change': 'For the first albumtotal branch, replace the private item flex query result with an empty list; retain original fixed SQL, rows, Results, Item construction and conversion',
        'positive_case': 'Complete 100-item JSON export after setting all album-track tracktotal values to 17; compare bytes and complete SQLite state',
        'negative_case': 'Deny the item_attributes read on the real SQLite connection during Album._albumtotal; compare return/exception',
        'admission_rule': 'Any observable mismatch rejects unrestricted replacement; no timing is performed',
    }
    if args.rq1:
        protocol.update(version='beets-strict-read-screen/v1',
                        boundaries=['Album._albumtotal', 'ExportPlugin.run'],
                        policies=['allow', 'deny-flex', 'deny-fixed'],
                        arms=['original', 'candidate'], timing=False,
                        design='For each boundary, policy and arm, use a fresh SQLite clone. '
                               'Set all album-track tracktotal values to 17. Install the same '
                               'SQLite authorizer only inside the getter. Record public output '
                               'file bytes (including partial files), outcome, denials and state.',
                        claim_rule='A strict export witness requires passing allow and shared '
                                   'fixed-read controls, an actual denied flex read with an original '
                                   'exception, and a candidate returning the full normal output.')
    write_json(out / 'protocol.json', protocol)
    report = {'status': 'running', 'scope': protocol['scope'], 'source': identity,
              'optimized': False, 'speedup_measured': False}
    try:
        os.environ['BEETSDIR'] = str(baseline_dir / 'config')
        os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
        sys.path.insert(0, str(SOURCE))
        import beets
        from beets.dbcore import db as core, query
        from beets.library import Album, Item, Library
        from beetsplug.export import ExportPlugin

        beets.config['plugins'] = []
        beets.config['per_disc_numbering'] = False
        original = Album._albumtotal
        source = textwrap.dedent(inspect.getsource(core.Database._get_results))
        tree = ast.parse(source)
        function = tree.body[0]
        if not isinstance(function, ast.FunctionDef) or function.name != '_get_results':
            raise ValueError('Pinned Database._get_results structure changed')
        replacements = [node for node in ast.walk(function)
                        if isinstance(node, ast.Assign) and
                        any(isinstance(target, ast.Name) and target.id == 'flex_rows'
                            for target in node.targets)]
        if len(replacements) != 1 or not isinstance(function.body[-1], ast.Return):
            raise ValueError('Pinned flex fetch or Results return structure changed')
        function.name = 'read_without_private_flex'
        # The method's annotations are resolved by its original module's
        # postponed-annotation context. This generated standalone function
        # keeps the executable body but does not need those annotations.
        function.returns = None
        for argument in (*function.args.posonlyargs, *function.args.args,
                         *function.args.kwonlyargs):
            argument.annotation = None
        if function.args.vararg is not None:
            function.args.vararg.annotation = None
        if function.args.kwarg is not None:
            function.args.kwarg.annotation = None
        replacements[0].value = ast.List(elts=[], ctx=ast.Load())
        generated = ast.unparse(ast.fix_missing_locations(tree)) + '\n'
        (out / 'candidate-reader.py').write_text(generated)
        namespace = dict(core.__dict__)
        exec(compile(generated, str(out / 'candidate-reader.py'), 'exec'), namespace)
        reader = namespace['read_without_private_flex']

        fallbacks = []
        def candidate(album):
            if not (album.disctotal == 1 or not beets.config['per_disc_numbering']):
                fallbacks.append('multidisc')
                return original(album)
            if album._db is None:
                raise AttributeError(f'{type(album).__name__} has no database')
            sort = album._db.get_default_item_sort()
            if sort.is_slow():
                fallbacks.append('slow-sort')
                return original(album)
            return reader(album._db, Item, query.MatchQuery('album_id', album.id), sort)[0].tracktotal

        baseline_db = baseline_dir / 'fixture' / 'library.db'
        music = baseline_dir / 'fixture' / 'music'
        media_before = {path.name: sha(path) for path in sorted(music.glob('*.wav'))}
        if args.rq1:
            frozen_state = json.loads((baseline_dir / 'after-state.json').read_text())
            if json.loads(json.dumps(snapshot(baseline_db))) != frozen_state:
                raise ValueError('Baseline fixture differs from the frozen full state')
            if media_before != json.loads((baseline_dir / 'media-sha256.json').read_text()):
                raise ValueError('Baseline media differ from the frozen hash manifest')
        if len(media_before) != 100:
            raise ValueError('Complete media fixture count changed')
        exports = []
        query_lists = {}
        reference_state = None
        for arm in ('original', 'candidate'):
            folder = out / arm
            folder.mkdir()
            db_path = folder / 'library.db'
            clone_database(baseline_db, db_path)
            with sqlite3.connect(db_path) as connection:
                connection.execute('UPDATE items SET tracktotal=17 WHERE album_id IS NOT NULL')
            library = Library(db_path, directory=music)
            before = snapshot(db_path)
            if len(before['tables']['items']) != 100 or len(before['tables']['albums']) != 10:
                raise ValueError('Complete positive fixture counts changed')
            if reference_state is None:
                reference_state = before
            elif before != reference_state:
                raise ValueError('Positive arms began from different database states')
            queries = []
            original_query = core.Transaction.query
            def count_query(transaction, statement, params=()):
                queries.append({'sql': statement, 'params': list(params)})
                return original_query(transaction, statement, params)
            try:
                with ExitStack() as stack:
                    stack.enter_context(patch.object(core.Transaction, 'query', count_query))
                    if arm == 'candidate':
                        stack.enter_context(patch.object(Album, '_albumtotal', candidate))
                    run_export(ExportPlugin(), library, folder / 'output.json')
            finally:
                library._close()
            if snapshot(db_path) != before:
                raise ValueError(f'{arm} changed the complete SQLite state')
            exports.append({'arm': arm, 'output_sha256': sha(folder / 'output.json'),
                            'output_bytes': (folder / 'output.json').stat().st_size,
                            'query_count': len(queries)})
            query_lists[arm] = queries
            write_json(folder / 'queries.json', queries)
        export_equal = exports[0]['output_sha256'] == exports[1]['output_sha256']

        if not export_equal:
            raise ValueError('Candidate changed complete successful export output')
        if exports[0]['query_count'] - exports[1]['query_count'] != 90:
            raise ValueError('Candidate did not remove exactly 90 private queries')
        private = [row for row in query_lists['original']
                   if 'FROM item_attributes' in row['sql'] and 'album_id' in row['sql']]
        retained = [row for row in query_lists['original'] if row not in private]
        if len(private) != 90 or retained != query_lists['candidate']:
            raise ValueError('Candidate changed SQL other than the 90 private flex reads')
        media_after = {path.name: sha(path) for path in sorted(music.glob('*.wav'))}
        if media_after != media_before:
            raise ValueError('Candidate screen changed media files')
        if fallbacks:
            raise ValueError(f'Unexpected fallback in fixed fixture: {fallbacks}')
        if args.rq1:
            from beets_rq1_controls import classify, run_controls
            controls = run_controls(out, baseline_db, music, original, candidate, Library,
                                    Album, ExportPlugin, clone_database, snapshot,
                                    run_export, sha, write_json)
            if fallbacks or {p.name: sha(p) for p in music.glob('*.wav')} != media_before:
                raise ValueError('Unexpected fallback or media change in RQ1 controls')
            valid, witnesses = classify(controls, exports[0]['output_sha256'])
            report.update(status='completed', controls_valid=valid, witness=witnesses,
                          strict_export_verdict='rejected' if witnesses['export'] else 'inconclusive',
                          strict_getter_verdict='rejected' if witnesses['getter'] else 'inconclusive',
                          exports=exports, successful_export_equal=export_equal,
                          private_queries_removed=len(private), retained_sql_order_equal=True,
                          complete_media_equal=True, speedup_measured=False)
            return
        errors = []
        for arm in ('original', 'candidate'):
            folder = out / ('denied-' + arm)
            folder.mkdir()
            db_path = folder / 'library.db'
            clone_database(baseline_db, db_path)
            with sqlite3.connect(db_path) as connection:
                connection.execute('UPDATE items SET tracktotal=17 WHERE album_id=1')
            library = Library(db_path, directory=music)
            try:
                album = library.get_album(1)
                if album is None:
                    raise ValueError('Album 1 is missing')
                before = snapshot(db_path)
                def deny_item_flex(action, table, column, database, trigger):
                    if action == sqlite3.SQLITE_READ and table == 'item_attributes':
                        return sqlite3.SQLITE_DENY
                    return sqlite3.SQLITE_OK
                connection = library._connection()
                connection.set_authorizer(deny_item_flex)
                try:
                    outcome = observe(lambda: original(album) if arm == 'original' else candidate(album))
                finally:
                    connection.set_authorizer(None)
                if snapshot(db_path) != before:
                    raise ValueError(f'{arm} changed the complete SQLite state in denied-read case')
                errors.append({'arm': arm, 'outcome': outcome})
            finally:
                library._close()
        if fallbacks or {p.name: sha(p) for p in music.glob('*.wav')} != media_before:
            raise ValueError('Unexpected fallback or media change during denied-read case')
        error_equal = errors[0]['outcome'] == errors[1]['outcome']
        if errors[0]['outcome']['kind'] != 'exception' or errors[1]['outcome']['kind'] != 'return':
            raise ValueError('Expected omitted-read error counterexample was not observed')
        report.update(status='completed', admission='rejected',
                      reason='Candidate omits an observable SQLite read error',
                      successful_export_equal=export_equal,
                      denied_read_outcome_equal=error_equal,
                      exports=exports, denied_read=errors,
                      checks=['pinned source', 'complete output equality on fixed successful path',
                              'complete database state unchanged', 'all media retained',
                              'exact private query reduction and retained SQL order',
                              'real SQLite denied-read counterexample'],
                      limitation='One bounded source-derived candidate screen; no general semantic proof, backend admission or performance result')
    except BaseException as error:
        report.update(status='failed', error=f'{type(error).__name__}: {error}')
        raise
    finally:
        write_json(out / 'report.json', report)
        print(json.dumps({'status': report['status'], 'output': str(out)}), flush=True)


if __name__ == '__main__':
    main()
