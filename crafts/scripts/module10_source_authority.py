"""One validated lossless source inventory for complete reading and source citations."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType


class SourceAuthorityError(ValueError):
    """The machine-owned source-text or evidence authority is corrupt."""


_SEGMENT_KEYS = frozenset(
    {
        "document_id",
        "segment_number",
        "source_position",
        "source_locator",
        "segment_id",
        "text",
    }
)


@dataclass(frozen=True)
class ValidatedSourceTextAuthority:
    """One process-local authority created by the source-text owning boundary."""

    segments: tuple[Mapping[str, object], ...]
    segment_by_id: Mapping[str, Mapping[str, object]]
    segment_by_document_ordinal: Mapping[tuple[str, int], Mapping[str, object]]
    definition_document_ids: frozenset[str] = frozenset()


def validate_source_text_authority(
    segments: Sequence[Mapping[str, object]],
    *, definition_document_ids: frozenset[str] = frozenset(),
) -> ValidatedSourceTextAuthority:
    """Validate serialized source-text rows once and build immutable indexes."""

    if isinstance(segments, (str, bytes, bytearray, Mapping)) or not isinstance(
        segments, Sequence
    ):
        raise SourceAuthorityError("segments must be a sequence")

    normalized: list[Mapping[str, object]] = []
    by_id: dict[str, Mapping[str, object]] = {}
    by_document_page: dict[tuple[str, int], Mapping[str, object]] = {}
    for ordinal, value in enumerate(segments):
        pointer = f"/segments/{ordinal}"
        if not isinstance(value, Mapping) or set(value) != _SEGMENT_KEYS:
            raise SourceAuthorityError(f"{pointer} has an invalid closed shape")
        document_id = value.get("document_id")
        segment_number = value.get("segment_number")
        segment_id = value.get("segment_id")
        text = value.get("text")
        if (
            not isinstance(document_id, str)
            or not document_id
            or isinstance(segment_number, bool)
            or not isinstance(segment_number, int)
            or segment_number <= 0
            or not isinstance(segment_id, str)
            or not segment_id
            or not isinstance(text, str)
            or not isinstance(value["source_position"], str) or not value["source_position"]
            or not isinstance(value["source_locator"], str) or not value["source_locator"]
        ):
            raise SourceAuthorityError(f"{pointer} has an invalid source identity or text")
        page_key = (document_id, segment_number)
        if segment_id in by_id or page_key in by_document_page:
            raise SourceAuthorityError(
                f"{pointer} duplicates a segment or document/source identity"
            )
        row = MappingProxyType(
            {
                "document_id": document_id,
                "segment_number": segment_number,
                "source_position": value["source_position"],
                "source_locator": value["source_locator"],
                "segment_id": segment_id,
                "text": text,
            }
        )
        normalized.append(row)
        by_id[segment_id] = row
        by_document_page[page_key] = row

    if not normalized:
        raise SourceAuthorityError("segments must not be empty")
    return ValidatedSourceTextAuthority(
        segments=tuple(normalized),
        segment_by_id=MappingProxyType(by_id),
        segment_by_document_ordinal=MappingProxyType(by_document_page),
        definition_document_ids=definition_document_ids,
    )


def extend_source_text_authority(authority, additional):
    """Append newly admitted segments without rereading/revalidating saved segments."""
    if authority.segment_by_id.keys() & additional.segment_by_id.keys():
        raise SourceAuthorityError("appended segments duplicate an existing identity")
    return ValidatedSourceTextAuthority(
        authority.segments + additional.segments,
        MappingProxyType({**authority.segment_by_id, **additional.segment_by_id}),
        MappingProxyType({**authority.segment_by_document_ordinal, **additional.segment_by_document_ordinal}),
        authority.definition_document_ids | additional.definition_document_ids,
    )
