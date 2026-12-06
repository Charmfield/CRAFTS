"""Cooperative snapshot reads and validated, index-last database publication.

The directory inode is the lock: no permanent sidecar is needed. A transaction
marker prevents a crashed publication from being mistaken for a complete one.
Readers hold the shared lock until all JSON has been loaded into memory.
"""
from contextlib import contextmanager
import _portable_os as fcntl
import json
import os
from pathlib import Path
import tempfile

MARKER = '.publication-in-progress'


@contextmanager
def database_lock(directory, *, exclusive=False):
    root = Path(directory)
    if exclusive:
        root.mkdir(parents=True, exist_ok=True)
    fd = fcntl.open_directory_lock(root)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        if (root / MARKER).exists():
            raise RuntimeError(f'{root}: an interrupted database publication needs recovery')
        yield root
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _atomic_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        fcntl.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def load_database(directory):
    with database_lock(directory) as root:
        index = json.loads((root / 'index.json').read_text())
        modes = {e['mode_id']: json.loads((root / e['file']).read_text()) for e in index['modes']}
        sources = [json.loads(line) for line in (root / index['sources_file']).read_text().splitlines() if line.strip()]
    return index, modes, sources


def publish_database(directory, index, modes, sources, *, locked=False):
    from experimental_database_contract import validate_bundle
    result = validate_bundle(index, modes, sources)
    if result['errors']:
        raise ValueError('Database validation failed:\n' + '\n'.join(result['errors']))
    if not locked:
        with database_lock(directory, exclusive=True):
            return publish_database(directory, index, modes, sources, locked=True)
    root = Path(directory)
    encode = lambda value: (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode()
    payloads = [(e['file'], encode(modes[e['mode_id']])) for e in index['modes']]
    payloads += [(index['sources_file'], ''.join(json.dumps(s, ensure_ascii=False, sort_keys=True,
                  separators=(',', ':')) + '\n' for s in sorted(sources, key=lambda r:r['source_id'])).encode()),
                 ('index.json', encode(index))]
    # Validate before making any live change. Keep exact prior bytes for rollback.
    previous = {name: (root/name).read_bytes() if (root/name).exists() else None for name, _ in payloads}
    _atomic_bytes(root / MARKER, b'publication pending; readers must wait or request recovery\n')
    try:
        for name, data in payloads:
            _atomic_bytes(root / name, data)
    except BaseException:
        for name, data in previous.items():
            if data is None:
                (root/name).unlink(missing_ok=True)
            else:
                _atomic_bytes(root/name, data)
        (root/MARKER).unlink()
        raise
    (root/MARKER).unlink()
    return result
