"""Locate the jointly published experimental database, independent of chat cwd."""
import json
import os
from pathlib import Path


def resolve_experimental_database(directory=None, *, required=True):
    # Explicit paths are retained for deliberate candidate reviews and old saved runs.
    if directory is not None:
        return Path(directory).expanduser().resolve()
    root = Path(os.environ.get('SU3_DATABASE_ROOT', str(Path(__file__).resolve().parents[2] / 'SU(3) Database'))).expanduser()
    database = root / 'database'
    if 'SU3_DATABASE_ROOT' not in os.environ and not (database / 'index.json').is_file():
        # First use: copy the published database from its fixed link.
        from fetch_database import download_database
        download_database(database)
    if not (database / 'index.json').is_file():
        if not required:
            return None
        raise FileNotFoundError(f'Jointly accepted database not yet published: {database}. '
                                'Complete the candidate review; do not silently read a private draft or rerun collection.')
    if json.loads((database / 'index.json').read_text()).get('publication_status') != 'complete':
        raise ValueError(f'Formal database is not published: {database}')
    # Database readers use the native locked snapshot loader.
    return database.resolve()
