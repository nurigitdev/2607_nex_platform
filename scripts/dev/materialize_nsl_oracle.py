"""Materialize exact immutable Git blobs without changing an Oracle checkout."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess

REVISION = '28a949ec96581cbdc52c8133527b23bb5b72ee0a'
TREE = '2bec603fddd8eb27db437540ca70bbea1a922e06'


def materialize(repository, output, *, read_git=None):
    repository, output = Path(repository), Path(output)
    def git(*args):
        return subprocess.check_output(['git', '-C', str(repository), *args])
    read = read_git or git
    if read('rev-parse', REVISION + '^{tree}').decode().strip() != TREE:
        raise ValueError('Oracle tree identity changed')
    entries = read('ls-tree', '-rz', '--full-tree', REVISION, '--', 'nsl').split(b'\0')
    files = {}
    for entry in filter(None, entries):
        header, raw_path = entry.split(b'\t', 1)
        mode, kind, object_id = header.decode('ascii').split()
        name = raw_path.decode('utf-8')
        path = PurePosixPath(name)
        if mode not in ('100644', '100755') or kind != 'blob' or path.is_absolute() or '..' in path.parts or not path.parts or path.parts[0] != 'nsl' or name in files or path.as_posix() != name or '\\' in name or ':' in name:
            raise ValueError('Oracle member identity changed')
        raw = read('cat-file', 'blob', object_id)
        if len(raw) > 2_097_152:
            raise ValueError('Oracle source size exceeded')
        files[name] = raw
    if sum(name.endswith('.py') for name in files) != 65 or not 65 <= len(files) <= 128:
        raise ValueError('Oracle source inventory changed')
    if output.exists() or output.is_symlink() or output.is_junction():
        raise ValueError('Oracle snapshot already exists')
    output.mkdir(parents=True)
    for name, raw in files.items():
        destination = output.joinpath(*PurePosixPath(name).parts)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(raw)
    provenance = dict(oracle_commit=REVISION, oracle_tree=TREE, source_files_sha256={name:hashlib.sha256(raw).hexdigest() for name,raw in sorted(files.items())}, byte_source='git cat-file blob; no checkout newline conversion', original_checkout_modified=False)
    (output/'provenance.json').write_text(json.dumps(provenance, sort_keys=True)+'\n', encoding='utf-8')
    return provenance


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    materialize(args.repository, args.output)
    print(json.dumps(dict(status='PASS', oracle=REVISION, checkout_modified=False)))
