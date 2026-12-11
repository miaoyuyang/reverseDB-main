# Copy the reviewed beets source folder to Linux

The local `scripts/beets` directory was compared byte-for-byte against all 582
files in the commit-specific GitHub ZIP for
`e978874d198311c51e54beb7f3df060035a10153`. Its SHA-256 archive identity
and individual file hashes are recorded in `handoff/beets-source-manifest.json`.
The ZIP itself does not need to be transferred.

Copy these two paths to the same relative locations in the Linux checkout:

- `scripts/beets/` (the whole folder, including dotfiles)
- `handoff/beets-source-manifest.json`

Also copy the current `scripts/beets_fresh_baseline.py`. The old failed fetch
under `work/beets/source-e978874d` is not used. Do not merge that partial
directory into `scripts/beets`.

After copying, verify the full source folder on Linux without installing
dependencies or running the application:

```sh
python3 -B scripts/beets_fresh_baseline.py --verify-source
```

Expected output includes `"status": "verified"` and `"verified_files": 582`.

On Linux, create a virtual environment, install from this folder, and run the
new original baseline. Follow `docs/BEETS_FRESH_BASELINE.md`. The baseline
verifies every manifest-listed source file before importing beets. If the
server cannot access a Python package index, report the pip error; source
transfer and dependency installation are separate steps.
