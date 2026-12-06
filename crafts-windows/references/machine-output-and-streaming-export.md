# Machine output and streaming export

## Contents

1. [Scope](#scope)
2. [Module 10 profile](#module-10-profile)
3. [Module 10 bundle](#module-10-bundle)
4. [Readers](#readers)
5. [Failures and retention](#failures-and-retention)

## Scope

Machine export is the nonphysical adapter of the existing Module 10 surface;
its public calls remain owned by `SKILL.md`. It is neither a
scientific module nor an input/result cache, and serialization never reruns
physics or evidence construction. Never serialize a live Module 8 handle,
Python identity, lock, transport context, or private runtime object. Locale and
presentation choices remain outside physics inputs.

## Module 10 profile

Module 10 uses a separate lightweight output profile. It accepts one plain
`su3-module10-result` containing exactly:

```text
schema
as_of_date
completed_at_utc
status
search_summary
sources
channels
measurements
reference_values
blockers
```

Do not compute, store, or export a SHA-256 value, fingerprint, digest,
certificate, Merkle value, fragment descriptor, term multiset, SQLite database,
runtime seal, downstream-analysis field, or compatibility table for Module 10.

Scientific records, selection states and presentation are owned by the
[experimental authority](module10-experimental-observables.md). The transient
selection view and resolved source-choice diagnostics stay outside this
ten-key result and machine bundle. An analyzed source disagreement awaiting user
choice is retained in the affected measurements' closed `source_decisions`
records so selection and reports cannot silently choose among its alternatives.

The formal Module 10 exporter accepts only a result whose
`status.scientific_status` is exactly `passed`. A non-passed result, including
one with a target-linked source-access or scientific blocker, is not admitted
at an artifact boundary and creates no `manifest.json`, `records.jsonl`, TeX,
or PDF. A source-only diagnostic, including a discarded semantic publication,
is not a blocker and does not change the root scientific status. `User
decision required` is a closed selection state rather than a blocker and does
not by itself prevent export.

Export is mechanical. It never performs retrieval, source admission,
same-paper suppression, measurement-scope selection, normalization, exact-answer
comparison, verification derivation, Module 9 lookup, or preference selection.

## Module 10 bundle

A Module 10 bundle contains exactly two files:

```text
manifest.json
records.jsonl
```

`manifest.json` has exactly:

```text
schema: su3-module10-result-stream-manifest
records_file: records.jsonl
record_counts: {header, sources, channels, measurements, reference_values, blockers}
status
```

Each JSONL record has exactly `kind`, `pointer`, and `payload`. Emit in this
order:

1. one `header` at the empty root pointer containing the root scalar fields and
   `search_summary`;
2. every `sources` record at `/sources/N`;
3. every `channels` record at `/channels/N`;
4. every `measurements` record at `/measurements/N`;
5. every `reference_values` record at `/reference_values/N`;
6. every `blockers` record at `/blockers/N`.

The Module 10 producer assigns stable readable source IDs and collection order
from canonical content and remaps references once. Export preserves that order
and those decisions. Empty collections retain a zero count.

Write both files in an owned same-filesystem temporary directory and commit the
directory atomically. If `short_path_root` is explicitly supplied, create the
temporary/final bundle beneath that root. Otherwise use the requested
destination directly. Do not predict path limits, relocate implicitly, or
create a path-preflight record.

Old Module 10 fragment bundles are unsupported. Do not provide an alias,
migration reader, or fallback.

## Readers

The bundle is written once and is not read back or re-validated. The Module 10
result is checked once, in memory, at the report boundary owned by the
[experimental authority](module10-experimental-observables.md).

`iter_reconstructed_fragments` reads `records.jsonl` sequentially and yields its
pointer/payload pairs.

`reader_complete_summary` reads only the manifest and reports completeness from
its declared status and counts. It does not reread records
or reinterpret science.

## Failures and retention

Return `export_resource_blocker` for filesystem, permission, or atomic-commit
failure and `serialization_resource_blocker` for JSON encoding or parsing
failure. Do not replace or mutate the successful scientific result and do not
write a certificate-shaped failure record.

The installed skill is test-free. Every external validation mode, raw response,
document, log, cache, export, and rollback remains outside the skill and follows
the active review/Trash policy. The actual scientific forward test begins only
from a mode supplied by the user in that task; no prior input or expected answer
may be reused.
