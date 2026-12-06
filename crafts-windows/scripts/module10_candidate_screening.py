"""Metadata-only candidate decisions on the existing reader lane."""
from dataclasses import dataclass
import json


@dataclass(frozen=True)
class DocumentAcquisitionOutcome:
    request_id: str


@dataclass(frozen=True)
class CandidateScreeningOutcome:
    request_id: str
    decisions: tuple[dict, ...]


def candidate_batches(candidates):
    """Use the existing 60 kB message target without truncating a candidate."""
    batch, size = [], 0
    for candidate in candidates:
        amount = len(json.dumps(candidate, ensure_ascii=False).encode('utf-8'))
        if batch and size + amount > 60000:
            yield batch
            batch, size = [], 0
        batch.append(candidate)
        size += amount
    if batch:
        yield batch


def validate_candidate_decisions(payload, candidates):
    from module10_semantic_reader import _WORKER_PROTOCOL, _validate_schema_node, SemanticSubmissionShapeError
    _validate_schema_node(payload, _WORKER_PROTOCOL['actions']['screen']['schema'], '')
    rows = payload['decisions']
    supplied = [row['candidate_id'] for row in rows]
    required = {row['candidate_id'] for row in candidates}
    if len(supplied) != len(required) or set(supplied) != required:
        raise SemanticSubmissionShapeError('Decide each delivered candidate exactly once.', pointer='/decisions')
    for index, row in enumerate(rows):
        if row['decision'] == 'exclude' and not str(row.get('reason') or '').strip():
            raise SemanticSubmissionShapeError('An exclusion needs its metadata basis.', pointer=f'/decisions/{index}/reason')
    by_id = {row['candidate_id']: dict(row) for row in rows}
    return tuple(by_id[row['candidate_id']] for row in candidates)
