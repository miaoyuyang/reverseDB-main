#!/usr/bin/env python3
"""Generate a fresh beets fixture and validate the original export path.

This is a new development baseline. It does not read historical evidence,
generate an optimized candidate, or measure a speedup.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from types import SimpleNamespace
import wave

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'scripts' / 'beets'
COMMIT = 'e978874d198311c51e54beb7f3df060035a10153'
ARCHIVE_SHA256 = '08ce39b6a2c4c4130901add5e50c81eaffb351c4cdc1482c674c3a543d4d2f9f'
MANIFEST = ROOT / 'handoff' / 'beets-source-manifest.json'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n')


def encode(value):
    if isinstance(value, bytes):
        return {'bytes_hex': value.hex()}
    return value


def snapshot(path):
    with sqlite3.connect(path) as db:
        schema = db.execute(
            'SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name'
        ).fetchall()
        tables = {}
        names = [row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )]
        for name in names:
            quoted = '"' + name.replace('"', '""') + '"'
            rows = [[encode(value) for value in row]
                    for row in db.execute('SELECT * FROM ' + quoted)]
            tables[name] = sorted(rows, key=lambda row: json.dumps(row, ensure_ascii=False))
    return {'schema': schema, 'tables': tables}


def create_fixture(Library, Item, folder, size):
    music = folder / 'music'
    music.mkdir(parents=True)
    db_path = folder / 'library.db'
    library = Library(db_path, directory=music)
    with library.transaction():
        group = []
        for index in range(size):
            audio = music / f'{index:06d}.wav'
            with wave.open(str(audio), 'wb') as stream:
                stream.setnchannels(1)
                stream.setsampwidth(2)
                stream.setframerate(8000)
                stream.writeframes(b'\0\0' * 80)
            item = Item(path=str(audio), title=f'Track {index % 37} café',
                        artist=f'Artist {index % 13}', album=f'Album {index // 10}',
                        albumartist=f'Artist {index // 10 % 13}',
                        track=index % 10 + 1, disc=1, year=2000 + index % 25,
                        format='WAV', length=.01, samplerate=8000,
                        bitdepth=16, channels=1, added=1700000000 + index, mtime=0)
            item['probe_tag'] = 'old'
            item['audit_note'] = f'完整-{index % 17}'
            item['rating_hint'] = index % 5
            if index % 10 == 9:
                library.add(item)
                album = library.add_album(group)
                album.added = 1700000000 + index
                album['collection_batch'] = f'batch-{index // 10 % 7}'
                album.store()
                group = []
            else:
                group.append(item)
    return library, db_path, music


def run_export(plugin, library, target):
    options = SimpleNamespace(output=str(target), append=False, format='json',
                              library=True, album=False, included_keys=[], limit=None)
    plugin.run(library, options, ['id+'])


def source_identity(parser):
    if not MANIFEST.is_file():
        parser.error(f'Pinned source manifest is missing: {MANIFEST}')
    manifest = json.loads(MANIFEST.read_text())
    if (manifest.get('source_commit') != COMMIT or
            manifest.get('archive_sha256') != ARCHIVE_SHA256 or
            len(manifest.get('files', {})) != 582):
        parser.error('Pinned beets source manifest does not match the reviewed ZIP')
    for relative, expected in manifest['files'].items():
        path = (SOURCE / relative).resolve()
        if not path.is_relative_to(SOURCE) or not path.is_file() or sha(path) != expected:
            parser.error(f'Pinned source file differs from ZIP: {relative}')
    return {'method': 'reviewed_local_zip', 'commit': COMMIT,
            'archive_url': manifest['archive_url'],
            'archive_sha256': manifest['archive_sha256'],
            'verified_files': len(manifest['files'])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-source', action='store_true',
                        help='Check scripts/beets against the pinned manifest and exit')
    parser.add_argument('--size', type=int, choices=(100, 1000, 5000), default=100)
    parser.add_argument('--out', type=Path,
                        help='New directory inside the repository, e.g. evidence/beets-fresh-001')
    args = parser.parse_args()
    if not SOURCE.is_dir():
        parser.error('Pinned beets source is missing from scripts/beets; '
                     'copy the reviewed folder and handoff/beets-source-manifest.json first.')
    identity = source_identity(parser)
    if args.verify_source:
        print(json.dumps({'status': 'verified', 'source': identity}))
        return
    if args.out is None:
        parser.error('--out is required for the baseline run')
    out = args.out.resolve()
    if not out.is_relative_to(ROOT) or out.exists():
        parser.error('--out must name a new directory inside this repository')
    out.mkdir(parents=True)
    report = {'status': 'running', 'scope': 'fresh original beets export baseline',
              'source': identity, 'size': args.size, 'optimized': False}
    try:
        config = out / 'config'
        config.mkdir()
        (config / 'config.yaml').write_text('plugins: []\n')
        os.environ['BEETSDIR'] = str(config)
        os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
        sys.path.insert(0, str(SOURCE))
        import beets
        from beets.library import Item, Library
        from beetsplug.export import ExportPlugin

        beets.config['plugins'] = []
        plugin = ExportPlugin()
        fixture = out / 'fixture'
        fixture.mkdir()
        library, db_path, music = create_fixture(Library, Item, fixture, args.size)
        before = snapshot(db_path)
        write_json(out / 'before-state.json', before)
        if len(before['tables']['items']) != args.size or len(before['tables']['albums']) != args.size // 10:
            raise ValueError('Unexpected fixture item or album count')
        media_before = {path.name: sha(path) for path in sorted(music.glob('*.wav'))}
        if len(media_before) != args.size:
            raise ValueError('Media fixture count is incomplete')
        outputs = []
        for number in (1, 2):
            target = out / f'original-{number}.json'
            run_export(plugin, library, target)
            payload = json.loads(target.read_text())
            if len(payload) != args.size:
                raise ValueError(f'Export {number} has the wrong row count')
            if not all({'audit_note', 'probe_tag', 'filesize', 'has_cover_art'} <= set(row)
                       for row in payload):
                raise ValueError(f'Export {number} omits a required default or flexible field')
            outputs.append({'path': target.relative_to(ROOT).as_posix(),
                            'sha256': sha(target), 'bytes': target.stat().st_size})
        if outputs[0]['sha256'] != outputs[1]['sha256']:
            raise ValueError('Two original exports differ')
        after = snapshot(db_path)
        write_json(out / 'after-state.json', after)
        if before != after:
            raise ValueError('Original export changed the complete database state')
        media = {path.name: sha(path) for path in sorted(music.glob('*.wav'))}
        if media != media_before:
            raise ValueError('Media files changed during original export')
        write_json(out / 'media-sha256.json', media)
        write_json(out / 'runtime.json', {
            'python': sys.version, 'sqlite': sqlite3.sqlite_version,
            'beets_version': beets.__version__, 'beets_source': str(SOURCE),
            'source_identity': identity,
            'source_files': {name: sha(SOURCE / name) for name in (
                'beets/dbcore/db.py', 'beets/library/models.py', 'beetsplug/export.py')},
            'packages': subprocess.check_output(
                [sys.executable, '-m', 'pip', 'freeze', '--all'], text=True).splitlines()
        })
        library._close()
        report.update(status='passed', outputs=outputs,
                      checks=['pinned source', 'full fixture', 'complete default and flexible fields',
                              'stable original output', 'complete database unchanged', 'all media retained'],
                      limitation='No candidate, semantic admission, or performance result')
    except BaseException as error:
        report.update(status='failed', error=f'{type(error).__name__}: {error}')
        raise
    finally:
        write_json(out / 'report.json', report)
        print(json.dumps({'status': report['status'], 'output': str(out)}), flush=True)


if __name__ == '__main__':
    main()
