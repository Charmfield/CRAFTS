"""Resolve an original document through the shared reference catalog."""
import json
import os
from pathlib import Path
from functools import lru_cache

@lru_cache(maxsize=1)
def _path_index():
    root=Path(os.environ.get('SU3_REFERENCE_ROOT',str(Path(__file__).resolve().parents[2]/'SU(3) Database'/'References')))
    return json.loads((root/'path_index.json').read_text())

def resolve_original_document(path):
    candidate=Path(path).expanduser().absolute()
    if candidate.is_file():return candidate.resolve()
    retained=_path_index().get(str(candidate))
    if retained is not None:return Path(retained)
    raise FileNotFoundError(f'Original document not present in the shared References catalog: {candidate}')
