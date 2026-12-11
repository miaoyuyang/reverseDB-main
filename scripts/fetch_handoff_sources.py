#!/usr/bin/env python3
"""Fetch pinned upstream trees; resume only an empty, matching partial fetch."""
import argparse
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--list', action='store_true')
    group.add_argument('--all', action='store_true')
    group.add_argument('--project')
    args = parser.parse_args()
    projects = json.loads((ROOT / 'handoff/artifacts.json').read_text())['projects']
    if args.list:
        for spec in projects:
            print(spec['id'], spec['commit'], spec['repository'], '->', spec['destination'])
        return
    selected = projects if args.all else [p for p in projects if p['id'] == args.project]
    if not selected:
        parser.error('Unknown project; use --list')
    for spec in selected:
        dest = (ROOT / spec['destination']).resolve()
        dest.relative_to(ROOT / 'work')
        if not re.fullmatch(r'[a-f0-9]{40}', spec['commit']):
            raise SystemExit('A full immutable Git commit is required')
        if not spec['repository'].startswith('https://github.com/'):
            raise SystemExit('Unexpected upstream host')
        def git(*argv):
            return subprocess.check_output(
                ['git', '-c', 'core.hooksPath=/dev/null',
                 '-c', 'http.version=HTTP/1.1',
                 '-c', 'core.autocrlf=false', '-c', 'core.eol=lf',
                 '-C', str(dest), *argv], text=True)
        if dest.exists():
            # A failed fetch leaves an unborn Git repository. Resume only that
            # exact state; never replace a checkout or user-created content.
            if (not (dest / '.git').is_dir() or
                    any(path.name != '.git' for path in dest.iterdir())):
                raise SystemExit(f'Refusing existing nonempty path: {dest}')
            try:
                origin = git('remote', 'get-url', 'origin').strip()
            except subprocess.CalledProcessError:
                raise SystemExit(f'Refusing partial fetch without the expected origin: {dest}') from None
            head = subprocess.run(['git', '-C', str(dest), 'rev-parse',
                                   '--verify', 'HEAD'], capture_output=True, text=True)
            if origin != spec['repository'] or head.returncode == 0 or git('status', '--porcelain').strip():
                raise SystemExit(f'Refusing existing checkout or mismatched partial fetch: {dest}')
            print('Resuming incomplete source fetch:', spec['id'], flush=True)
        else:
            dest.mkdir(parents=True)
            git('init', '--quiet')
            git('remote', 'add', 'origin', spec['repository'])
        # Persist the checkout policy so later plain `git status` checks use
        # the same bytes on Windows and Linux.
        git('config', '--local', 'core.autocrlf', 'false')
        git('config', '--local', 'core.eol', 'lf')
        try:
            git('fetch', '--depth=1', 'origin', spec['commit'])
        except subprocess.CalledProcessError:
            raise SystemExit('Source fetch failed; the incomplete checkout was '
                             f'left intact at {dest}. Check connectivity and retry this command.') from None
        git('checkout', '--detach', spec['commit'])
        if git('rev-parse', 'HEAD').strip() != spec['commit']:
            raise RuntimeError('Downloaded commit mismatch')
        if git('status', '--porcelain').strip():
            raise RuntimeError('Downloaded working tree is not clean')
        print('Verified', spec['id'], spec['commit'], flush=True)
    print('Sources only. Install/build dependencies and resolve evidence prerequisites before running experiments.')


if __name__ == '__main__':
    main()
