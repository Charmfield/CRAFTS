"""Module 10 database mode: a mode already recorded in the user's experimental database.

A run may name an experimental-database directory (written by the hadron-decay-database
workflow).  When one of its modes is this run's mode, Module 10 takes that mode's file as a
whole: every channel and measurement in it is the run's primary experimental retrieval, and
no paper search runs for the mode.  Relative-branching denominators come from the database's
mode files.  The retrieval then passes through the unchanged Module 10 result, selection and
report, and on to Module 11.  The skill stores no database content.
"""

from __future__ import annotations

import json
import re
import uuid
from copy import deepcopy
from pathlib import Path
from typing import Mapping, Sequence
from experimental_database_io import load_database
from spin_observable_response import angular_observables_in_scope

DATABASE_INDEX_SCHEMA = "su3-experimental-database-index"
DATABASE_MODE_SCHEMA = "su3-experimental-mode-database"
CONVENTION_EVENT = "module10_database_convention_required"
_ANGULAR = "angular_distribution_parameter"


# ---------------------------------------------------------------- mode identity
def _local(component_id: object) -> str:
    return str(component_id).removeprefix("component:")


def _physical_families() -> tuple[dict[str, str], dict[str, set[str]], dict[str, set[str]]]:
    """Registry key -> physical family; family -> physical components; registry key -> components.

    Octet and nonet light mesons form one physical family: their physical external states
    (after the eta/eta', omega/phi and K_S/K_L transforms) are the same particles.
    """
    from module10_documentary import _physical_choices_for_basis
    from su3_particle_registry import MULTIPLET_FAMILIES, REGISTRY, get_component_registry_entry

    family_of = {key: name for name, family in MULTIPLET_FAMILIES.items()
                 for key in family["registry_keys"].values()}
    physical: dict[str, set[str]] = {}
    components: dict[str, set[str]] = {}
    for key in REGISTRY:
        basis = {row["component_id"] for row in get_component_registry_entry(key)["components"]}
        components[key] = basis
        physical.setdefault(family_of[key], set()).update(
            choice for component in basis for choice in _physical_choices_for_basis(component))
    return family_of, physical, components


def run_mode_identity(module9_index: Mapping[str, object]) -> dict[str, object]:
    handoff = module9_index["runtime_context"]["module8_handoff"]
    identities = handoff["particle_identity_authority"]
    kinematics = handoff["particle_kinematics"]
    family_of, _, _ = _physical_families()
    return {
        "parent_registry_key": identities["parent"]["registry_key"],
        "parent_spin_parity": (int(kinematics["parent"]["spin_twice"]), int(kinematics["parent"]["intrinsic_parity"])),
        "daughter_families": sorted(family_of[row["registry_key"]] for row in identities["daughters"]),
        "daughter_spin_parities": sorted((int(row["spin_twice"]), int(row["intrinsic_parity"]))
                                         for row in kinematics["daughters"]),
    }


def spec_mode_identity(spec: Mapping[str, object]) -> dict[str, object]:
    """The run input's mode identity, known before Module 0: declared registry keys, spins and parities."""

    family_of, _, _ = _physical_families()
    process = spec["flavor_spec"]["process"]
    spin = spec["spin_kinematics"]
    return {
        "parent_registry_key": process["initial_particles"][0]["multiplet"],
        "parent_spin_parity": (int(spin["parent"]["spin_twice"]), int(spin["parent"]["intrinsic_parity"])),
        "daughter_families": sorted(family_of[row["multiplet"]] for row in process["final_particles"]),
        "daughter_spin_parities": sorted((int(row["spin_twice"]), int(row["intrinsic_parity"]))
                                         for row in spin["daughters"]),
    }


def database_spin_parities(mode: Mapping[str, object]) -> tuple[tuple[int, int], list[tuple[int, int]]]:
    """The mode's parent and sorted daughter (spin_twice, parity) pairs; channels are not needed."""

    identity = mode["mode_identity"]
    return ((int(identity["parent"]["spin_twice"]), int(identity["parent"]["intrinsic_parity"])),
            sorted((int(row["spin_twice"]), int(row["intrinsic_parity"])) for row in identity["ordered_daughters"]))


def database_mode_identity(mode: Mapping[str, object]) -> dict[str, object]:
    """Use the explicit identity shared by measured and empty mode files."""
    family_of, _, components = _physical_families()
    identity = mode["mode_identity"]
    keys = [row["registry_key"] for row in identity["ordered_daughters"]]
    unknown = ([identity["parent"]["registry_key"]] if identity["parent"]["registry_key"] not in components else []) + [key for key in keys if key not in family_of]
    if unknown:
        raise ValueError(f"database mode {mode.get('mode_id')!r}: unknown registry keys {unknown}")
    parent, daughters = database_spin_parities(mode)
    return {"parent_registry_key": identity["parent"]["registry_key"], "parent_spin_parity": parent,
            "daughter_families": sorted(family_of[key] for key in keys), "daughter_spin_parities": daughters}


def database_mode_measurement_count(database: Mapping[str, object]) -> int:
    """How many measurement representations the run's database mode file records."""

    return sum(1 for _ in _representations(database["mode"]))


def find_database_mode(database_dir: str | Path, wanted: Mapping[str, object]) -> dict[str, object] | None:
    """Load the database and return the one mode file with the run's mode identity, or None.

    ``wanted`` is ``spec_mode_identity`` at initialization or ``run_mode_identity`` after Module 9.
    """

    root = Path(database_dir).expanduser().resolve()
    index, loaded_modes, source_rows = load_database(root)
    if index.get("schema") != DATABASE_INDEX_SCHEMA:
        raise ValueError(f"{root / 'index.json'} is not an experimental-database index")
    matches = []
    modes = {}
    for entry in index["modes"]:
        mode = loaded_modes[entry["mode_id"]]
        if mode.get("schema") != DATABASE_MODE_SCHEMA:
            raise ValueError(f"{entry['file']} is not an experimental-database mode file")
        modes[mode["mode_id"]] = mode
        # Different spins or parities already decide "not this mode", also for a mode with no channels.
        if database_spin_parities(mode) != (wanted["parent_spin_parity"], wanted["daughter_spin_parities"]):
            continue
        if database_mode_identity(mode) == wanted:
            matches.append(entry)
    if not matches:
        return None
    if len(matches) > 1:
        raise ValueError("several database modes have this run's identity: "
                         + ", ".join(entry["mode_id"] for entry in matches))
    sources = {row['source_id']:row for row in source_rows}
    entry = matches[0]
    return {"directory": str(root), "index": index, "entry": entry, "mode": modes[entry["mode_id"]],
            "modes": modes, "sources": sources}


# ---------------------------------------------------------------- angular conventions
def _angular_scope(mode: Mapping[str, object]) -> bool:
    """Four or more final-state particles: the run builds no angular observable to map onto."""
    return angular_observables_in_scope(len(mode["mode_identity"]["ordered_daughters"]))


def _representations(mode: Mapping[str, object]):
    for channel in mode["channels"]:
        for measurement in channel["measurements"]:
            for representation in measurement["representations"]:
                yield channel, measurement, representation


def module8_database_definitions(database_dir: str | Path, mode_file: str) -> dict | None:
    """The angular definitions the run's database mode file uses, shown in main's Module 8 packet.

    Module 8's definitions seal before Module 10, whose convention step can only map each database
    definition onto one of them or declare it unrelated, so main sees the database's definitions first.
    """

    from experimental_database_io import database_lock

    with database_lock(Path(database_dir).expanduser()) as root:
        mode = json.loads((root / mode_file).read_text())
    declared = {row["definition_id"]: row for row in (mode.get("mode_definition") or {}).get("observables", ())}
    used: dict[str, dict] = {}
    for _channel, measurement, representation in _representations(mode):
        if representation["observable_family"] == _ANGULAR:
            row = used.setdefault(str(representation["canonical_definition_id"]), {"count": 0, "sources": set()})
            row["count"] += 1
            row["sources"].add(str(measurement["source_id"]))
    if not used:
        return None
    return {
        "database_mode_id": mode["mode_id"],
        "definitions_in_use": [{"database_definition_id": key,
                                "symbol_tex": declared.get(key, {}).get("symbol_tex"),
                                "definition_tex": declared.get(key, {}).get("definition_tex"),
                                "unit": declared.get(key, {}).get("unit"),
                                "representation_count": row["count"],
                                "source_ids": sorted(row["sources"])} for key, row in sorted(used.items())],
        "instruction": ("A coverage check, not a source of definitions. First derive every applicable angular "
                        "definition from this construction and the mode-relevant literature exactly as without a "
                        "database; this list neither replaces, seeds nor limits that derivation. Then check it "
                        "against these definitions, whose values the run's database mode file reports: your "
                        "definitions seal before Module 10, whose convention step can only map a database "
                        "definition onto one of them or declare it unrelated, so a listed parameter this "
                        "construction admits but your derivation left out must be added; it is necessary even "
                        "when it re-parameterizes another."),
    }


def convention_question(database: Mapping[str, object], definitions: Sequence[Mapping[str, object]]) -> dict | None:
    """Main's explicit database-to-project relation for every angular definition the mode file uses."""

    if not _angular_scope(database["mode"]):
        return None
    used: dict[str, int] = {}
    for _channel, _measurement, representation in _representations(database["mode"]):
        if representation["observable_family"] == _ANGULAR:
            key = str(representation["canonical_definition_id"])
            used[key] = used.get(key, 0) + 1
    if not used:
        return None
    return {
        "schema": "su3-module10-database-convention-question",
        "database_mode_id": database["mode"]["mode_id"],
        "database_mode_definition": database["mode"]["mode_definition"],
        "database_definitions_in_use": [{"database_definition_id": key, "representation_count": count}
                                        for key, count in sorted(used.items())],
        "project_definitions": list(definitions),
        "submission_schema": {"mappings": [{
            "database_definition_id": "listed database definition",
            "project_definition_id": "the current Module 8 definition it relates to, or null when unrelated",
            "transform": "{sign, offset, periodic_interval} giving project = transform(database), as in a source "
                         "comparison; null when unrelated",
            "reason": "the derivation: orders, axes, normalizations and phases compared"}]},
        "instruction": ("Derive the current Module 8 definitions independently, then compare each listed database "
                        "definition with them: daughter order, spin axes, wave normalization, phase and unit. "
                        "A shared symbol or convention_id is not evidence of equality."),
    }


def validate_conventions(submission: Mapping[str, object], question: Mapping[str, object]) -> dict[str, dict]:
    from module10_semantic_reader import _ANGULAR_TRANSFORM_SCHEMA, _validate_schema_node

    if set(submission) != {"mappings"}:
        raise ValueError("submit exactly {'mappings': [...]}")
    wanted = {row["database_definition_id"] for row in question["database_definitions_in_use"]}
    project = {row["definition_id"] for row in question["project_definitions"]}
    mappings: dict[str, dict] = {}
    for position, row in enumerate(submission["mappings"]):
        if set(row) != {"database_definition_id", "project_definition_id", "transform", "reason"}:
            raise ValueError("each mapping has database_definition_id, project_definition_id, transform, reason")
        key = str(row["database_definition_id"])
        if key not in wanted or key in mappings:
            raise ValueError(f"{key}: not a listed database definition, or mapped twice")
        if not str(row["reason"]).strip():
            raise ValueError(f"{key}: give the derivation")
        if row["project_definition_id"] is None:
            if row["transform"] is not None:
                raise ValueError(f"{key}: an unrelated definition takes transform null")
        else:
            if row["project_definition_id"] not in project:
                raise ValueError(f"{key}: {row['project_definition_id']!r} is not a current Module 8 definition")
            _validate_schema_node(row["transform"], _ANGULAR_TRANSFORM_SCHEMA, f"/mappings/{position}/transform")
        mappings[key] = {"project_definition_id": row["project_definition_id"],
                         "transform": deepcopy(row["transform"]), "reason": str(row["reason"])}
    if set(mappings) != wanted:
        raise ValueError("map every listed database definition once")
    return mappings


# ---------------------------------------------------------------- records
def _publication_year(source: Mapping[str, object]) -> int:
    """Bibliographic ordering year; never an INSPIRE citation-count access date.

    Some theses have no year in the provider body. Their provider texkey is
    retained as the fallback bibliographic year, as arXiv is for preprints.
    This does not set or advance the database literature coverage.
    """

    if source.get("source_kind") == "pdg_listing":
        return int(source["pdg_edition"])
    citation = "\n".join(line for line in str(source.get("citation_latex_us") or "").splitlines()
                         if not line.lstrip().startswith("%"))
    years = re.findall(r"\((\d{4})\)", citation) or re.findall(r"\b((?:19|20)\d{2})\b", citation.split("doi:")[0])
    if years:
        return int(years[-1])
    texkey_year = re.search(r":((?:19|20)\d{2})", str(source.get("inspire_texkey") or ""))
    if texkey_year:
        return int(texkey_year[1])
    arxiv = re.match(r"(\d{2})(\d{2})\.\d{4,5}", str(source.get("arxiv_id") or ""))
    if arxiv:
        return 2000 + int(arxiv[1])
    raise ValueError(f"database source {source['source_id']} has no recoverable publication year")


def _public_source(source: Mapping[str, object], public_id: str, target_ids: set[str]) -> dict[str, object]:
    pdg = source.get("source_kind") == "pdg_listing"
    return {
        "source_id": public_id,
        "database_source_id": source["source_id"],
        "source_kind": "pdg_listing" if pdg else "formal_paper",
        "title": source.get("title") or "",
        "publication_year": _publication_year(source),
        "arxiv_id": source.get("arxiv_id") or None,
        "doi": source.get("doi") or None,
        "url": source.get("url") or source.get("listing_url") or None,
        "channel_refs": sorted(target_ids),
        "claimed_target_ids": [],
        "resolved_target_ids": sorted(target_ids),
        "unresolved_target_ids": [],
        "full_text_locator": source.get("listing_url") if pdg else source.get("url"),
        "ai_analysis": None,
        "document_attempts": [],
        "resolver_attempts": [{"resolver_kind":"inspire_latex_us_citation",
            "record_id":source.get("inspire_control_number"), "inspire_key":source.get("inspire_texkey"),
            "latex_us_body":source["citation_latex_us"], "outcome":"citation_adopted"}],
        "retrieval_diagnostics": [],
    }


def _angular_fields(representation, mapping, project_definitions):
    """Project-convention value and convention evidence, via main's database-to-project transform."""
    from module10_semantic_reader import _apply_numeric_transform

    report = representation["source_report"]
    convention = report["convention"]
    database_conversion = representation["conversion_to_common"]
    identity = mapping["transform"] == {"sign": 1, "offset": None, "periodic_interval": None}
    value, conversion = ((deepcopy(representation["numeric_result"]), None) if identity else
                         _apply_numeric_transform(representation["numeric_result"], mapping["transform"],
                                                  pointer="/database"))
    database_identity = not database_conversion["changes_value"]
    definition = project_definitions[mapping["project_definition_id"]]
    project_convention = definition["convention"]["convention_id"]
    state = ("assumed_module8_convention" if convention["definition_state"] == "not_explicit"
             else "exact_match" if identity and database_identity else "explicit_conversion")
    conversion = conversion or {"transform": deepcopy(mapping["transform"]), "changes_value": False,
                                "formula_tex": "y=x", "periods_subtracted": 0,
                                "source_unit": value["unit_literal"], "project_unit": value["unit_literal"]}
    if not database_identity:
        # The value shown was already converted by the database; the note states that step too.
        conversion = {**conversion, "changes_value": True,
                      "formula_tex": (database_conversion["formula_tex"] if identity else
                                      database_conversion["formula_tex"] + r",\quad\text{then }" + conversion["formula_tex"])}
    conversion = {**conversion,
                  # The source resolution was fixed when the database converted the original value.
                  "display_precision": deepcopy(database_conversion.get("display_precision")),
                  "source_component": report["observable_component"],
                  "project_component": definition["observable_component"],
                  "application_stage": "module10_experimental_database",
                  "database_conversion": deepcopy(database_conversion),
                  "database_definition_id": representation["canonical_definition_id"]}
    angular = {
        "schema": "su3-angular-convention-evidence",
        "source_convention_id": ("source_undeclared" if convention["definition_state"] == "not_explicit"
                                 else project_convention if state == "exact_match"
                                 else project_convention + "_source_convention"),
        "project_convention_id": project_convention,
        "definition_expression": convention.get("definition_expression"),
        "definition_match_state": convention["definition_state"],
        "normalization_state": convention.get("normalization_state"),
        "phase_evidence": deepcopy(convention.get("phase_evidence")),
        "conversion": conversion,
    }
    if state == "assumed_module8_convention":
        angular["binding_assumption"] = "source_convention_undeclared_assumed_equal"
    axes = convention.get("axes") or {}
    axis = {"schema": "su3-angular-axis-convention-evidence", "source_text": axes.get("source_text"),
            "handedness": axes.get("handedness"), "z_axis_component_id": axes.get("z_axis_component_id"),
            "z_axis_direction": axes.get("z_axis_direction"),
            "source_ordered_daughter_component_ids": list(axes.get("source_ordered_daughter_component_ids") or ()),
            "daughter_order_match_state": "exact_match"}
    # The mapped Module 8 definition owns the observable identity (form and component).
    return (value, angular, axis, state, (definition["observable_form"], definition["observable_component"]),
            convention.get("analyzer_identity"))


def _channel_key(channel):
    return (_local(channel["parent_component_id"]),
            tuple(sorted(_local(c) for c in channel["ordered_daughter_component_ids"])))


def _decisions(representation, measurement, source_id, value, display_precision):
    """The live reader's closed decision record: the database note plus its located value conclusions.

    Conclusions in the reader's closed shape are taken as stored. Otherwise the conclusions are every
    alternative the database attaches the same decision to (one representation each), with its own value
    and references; a decision held by one representation alone also keeps its stored entries as text.
    """
    from module10_experimental_math import _exact_value_math_literal, _presentation_math_literal, _tex_token

    def located(rep, token):
        return {"value_tex_token": token, "locations": [
            {"source_position": row["source_position"], "line": row["line"],
             "locator_token": _tex_token("text", f"{row['source_position']}, line {row['line']}")}
            for row in rep.get("source_references") or () if row.get("line") is not None]}

    def value_token(rep):
        if rep is not representation and rep["observable_family"] != "branching_fraction":
            return _tex_token("text", rep.get("reported_literal") or rep["source_report"]["literal"])
        own = value if rep is representation else rep["numeric_result"]
        value_tex = {"upper_limit": "<", "lower_limit": ">"}.get(own["relation"], "") + \
            _exact_value_math_literal(own, display_precision=display_precision if rep is representation else None)
        if own["unit_literal"]:
            value_tex += r"\,\mathrm{" + _presentation_math_literal(own["unit_literal"]) + "}"
        return _tex_token("math_tex", value_tex)

    decisions = []
    for position, raw in enumerate(representation.get("source_decisions") or ()):
        conclusions = deepcopy(raw.get("conclusions"))
        if not conclusions or any(not isinstance(item, dict) or set(item) != {"value_tex_token", "locations"}
                                  for item in conclusions):
            alternatives = [rep for rep in measurement["representations"]
                            if any(d.get("description") == raw["description"] for d in rep.get("source_decisions") or ())]
            stored = [] if len(alternatives) > 1 else [
                located(representation, _tex_token("text", "; ".join(f"{key}: {entry}" for key, entry in item.items())))
                for item in conclusions or () if isinstance(item, dict) and item]
            conclusions = [located(rep, value_token(rep)) for rep in alternatives or [representation]] + stored
        decisions.append({
            "decision_id": f"database-decision:{uuid.uuid5(uuid.NAMESPACE_URL, measurement['measurement_id'] + ':' + str(position))}",
            "source_id": source_id, "description": raw["description"],
            "source_positions": list(raw["source_positions"]), "conclusions": conclusions})
    return decisions


def _row(*, target_id, representation, measurement, source_id, year, numeric_result, angular=None):
    from module10_measurement_authority import build_measurement_authority

    numerator = deepcopy(representation["numerator_signature"])
    original = representation.get("numeric_authority")
    # The database's conclusion is the value; no paper is read in this run.
    authority = {"kind": "experimental_database",
                 "original_kind": "pdg_exact_listing_summary" if original else "formal_paper_fulltext",
                 "source": source_id, "locator": representation.get("source_locator"),
                 "database_measurement_id": measurement["measurement_id"],
                 **({"original_authority": deepcopy(original)} if original else {})}
    value, angular_convention, axis, state, identity, analyzer = angular or (
        numeric_result, None, None, None, (representation["observable_form"], None), None)
    literal = (representation["source_report"]["literal"] if angular else representation["reported_literal"])
    return build_measurement_authority(
        experimental_target_id=target_id,
        numerator_signature=numerator,
        denominator_signature=deepcopy(representation["denominator_signature"]),
        secondary_decay_signatures=representation.get("secondary_decay_signatures"),
        observable_family=representation["observable_family"],
        observable_form=identity[0],
        observable_component=identity[1],
        source_observable_label=(representation["source_report"]["observable_component"] if angular else None),
        angular_convention=angular_convention,
        axis_convention=axis,
        analyzer_identity=analyzer,
        convention_match_state=state,
        convention_eligible_for_analysis=None if angular is None else True,
        convention_analysis_exclusion_reason=None,
        source_id=source_id,
        source_ids=(),
        publication_year=year,
        numeric_authority=authority,
        numeric_result=value,
        literal=literal,
        unit_literal=value["unit_literal"],
        source_locator=representation.get("source_locator"),
        source_references=[{key: reference.get(key) for key in ("locator", "source_position", "line", "location")}
                           for reference in representation.get("source_references") or ()],
        dynamical_content=numerator["dynamical_scope"],
        dynamical_qualifier=numerator["dynamical_qualifier"],
        assumptions=(),
        relative_denominator_literal=(None if representation["denominator_signature"] is None
                                      else json.dumps(representation["denominator_signature"], sort_keys=True)),
        relative_denominator_provenance=None,
        derived_from_measurement_ids=(),
        source_estimate_id=measurement["measurement_id"],
        source_analysis_label=None,
        source_decisions=_decisions(representation, measurement, source_id, value,
                                    ((angular_convention or {}).get("conversion") or {}).get("display_precision")),
        # The database marks each saved value as measured (native) or calculated (derived_equivalent);
        # an unmarked value (absent or null mark) is native.
        representation_role=representation.get("representation_role") or "native",
        presentation_selected=True,
        presentation_exclusion_reason=None,
    )


def database_retrieval(action, database, *, definitions, conventions) -> dict[str, object]:
    """The sealed primary retrieval of this run, taken from the mode's database file as a whole."""
    from module10_measurement_authority import has_theory_zero_operand

    targets = action.targets
    project = {row["definition_id"]: row for row in definitions}
    sources = database["sources"]
    angular_scope = _angular_scope(database["mode"])
    rows, omitted = [], {"theory_zero_operand": 0, "unrelated_angular_definition": 0,
                         "angular_outside_four_body_scope": 0}
    for channel, measurement, representation in _representations(database["mode"]):
        # A record belongs to its database channel's physical target; its own signatures keep the
        # source's identities, and the result builder decides their bindability as in any run.
        key = _channel_key(channel)
        if key in targets.zero_rate_identities:
            omitted["theory_zero_operand"] += 1
            continue
        rows_for_channel = targets.targets_by_signature.get(key, ())
        if len(rows_for_channel) != 1:
            raise ValueError(f"database channel {channel['channel_id']} is not one channel of this run's mode")
        target = rows_for_channel[0]
        source = sources[measurement["source_id"]]
        angular = None
        if representation["observable_family"] == _ANGULAR:
            if not angular_scope:
                omitted["angular_outside_four_body_scope"] += 1
                continue
            mapping = conventions[str(representation["canonical_definition_id"])]
            if mapping["project_definition_id"] is None:
                omitted["unrelated_angular_definition"] += 1
                continue
            angular = _angular_fields(representation, mapping, project)
        row = _row(target_id=target["experimental_target_id"],
                   representation=representation, measurement=measurement, source_id=measurement["source_id"],
                   year=_publication_year(source), numeric_result=representation["numeric_result"], angular=angular)
        # The database keeps every physical channel; the run's own amplitude choice omits only
        # identically zero channels and ratios with them.
        if has_theory_zero_operand(row, targets.zero_rate_identities):
            omitted["theory_zero_operand"] += 1
            continue
        rows.append(row)
    used = sorted({row["source_id"] for row in rows},
                  key=lambda sid: (sources[sid].get("source_kind") == "pdg_listing", _publication_year(sources[sid]), sid))
    public_id = {sid: f"source:{i}" for i, sid in enumerate(used, 1)}
    targets_by_source: dict[str, set[str]] = {}
    sources_by_target: dict[str, set[str]] = {}
    for row in rows:
        new = public_id[row["source_id"]]
        targets_by_source.setdefault(new, set()).add(row["experimental_target_id"])
        sources_by_target.setdefault(row["experimental_target_id"], set()).add(new)
        row["source_id"] = new
        row["numeric_authority"]["source"] = new
        for decision in row["source_decisions"]:
            decision["source_id"] = new
    public_sources = [_public_source(sources[sid], public_id[sid], targets_by_source[public_id[sid]]) for sid in used]
    channels = []
    for target_id, raw in targets.channel_rows.items():
        record = dict(raw)
        record["query"] = f"experimental database updated {database['index']['updated_at']}: {database['entry']['file']}"
        record["request_id"] = None
        record["source_ids"] = sorted(sources_by_target.get(target_id, ()))
        record["claiming_source_ids"] = []
        record["evidence_resolution_state"] = ("measurement_resolved" if target_id in sources_by_target
                                               else "no_measurement_found")
        record["multiple_experimental_measurements"] = len(sources_by_target.get(target_id, ())) >= 2
        channels.append(record)
    provenance = {
        "directory": database["directory"],
        "updated_at": database["index"]["updated_at"],
        "literature_through_date": database["index"]["literature_scope"]["through_date"],
        "literature_first_year": database["index"]["literature_scope"]["first_year"],
        "mode_id": database["mode"]["mode_id"],
        "mode_file": database["entry"]["file"],
        "mode_measurement_count": database_mode_measurement_count(database),
        "mode_literature_through_date": database["entry"]["literature_through_date"],
        "omitted_representation_counts": omitted,
        "convention_mappings": deepcopy(conventions),
    }
    papers = sum(source["source_kind"] == "formal_paper" for source in public_sources)
    summary = {
        "as_of_date": action.as_of_date, "state": "complete", "target_count": len(targets.rows),
        "request_count": 0, "response_count": 0, "search_request_count": 0,
        "global_decay_parameter_query_count": 0, "system_https_request_count": 0,
        "source_count": len(public_sources), "document_count": 0, "measurement_count": len(rows),
        "blocker_count": 0, "source_retrieval_diagnostic_count": 0, "parent_page_count": 0,
        "canonical_paper_count": papers, "formal_document_count": 0, "semantic_processed_paper_count": 0,
        "source_access_prevented_paper_count": 0, "semantic_publication_discarded_paper_count": 0,
        "unclosed_paper_count": 0, "exact_target_match_count": len(rows), "current_paper_measurement_count": 0,
        "claimed_target_count": 0, "unresolved_claimed_target_count": 0,
        "relative_denominator_dependency_count": 0, "relative_denominator_candidate_count": 0,
        "experimental_database": provenance,
    }
    return {"observable_definitions": list(definitions), "searched_channels": channels, "sources": public_sources,
            "measurements": rows, "relative_denominator_dependencies": [], "blockers": [],
            "search_summary": summary}


def database_denominator_search(database, requests) -> dict[str, object]:
    """Each reference's absolute values and its ratios to other references, read from the database's mode files."""

    sources = database["sources"]
    rows, used = [], {}
    for request in requests:
        wanted = request["denominator_signature"]
        key = (_local(wanted["parent_component_id"]), sorted(_local(c) for c in wanted["daughter_component_multiset"]),
               wanted["dynamical_scope"], wanted["dynamical_qualifier"])
        for mode in database["modes"].values():
            for _channel, measurement, representation in _representations(mode):
                signature = representation["numerator_signature"]
                if (representation["observable_form"] not in {"absolute_branching_fraction", "relative_branching_fraction"}
                        or (_local(signature["parent_component_id"]),
                            sorted(_local(c) for c in signature["daughter_component_multiset"]),
                            signature["dynamical_scope"], signature["dynamical_qualifier"]) != key):
                    continue
                source = sources[measurement["source_id"]]
                rows.append(_row(target_id=request["lookup_target_id"], representation=representation,
                                 measurement=measurement, source_id=measurement["source_id"],
                                 year=_publication_year(source), numeric_result=representation["numeric_result"]))
                used.setdefault(measurement["source_id"], set()).add(request["lookup_target_id"])
    fresh_sources = [_public_source(sources[sid], sid, lookups) for sid, lookups in sorted(used.items())]
    summary = {"source_count": len(fresh_sources), "measurement_count": len(rows),
               "canonical_paper_count": sum(source["source_kind"] == "formal_paper" for source in fresh_sources),
               "semantic_publication_discarded_paper_count": 0}
    return {"sources": fresh_sources, "measurements": rows, "blockers": [], "search_summary": summary}


__all__ = ["CONVENTION_EVENT", "convention_question", "database_denominator_search", "database_retrieval",
           "database_mode_measurement_count", "find_database_mode", "module8_database_definitions",
           "run_mode_identity", "spec_mode_identity", "validate_conventions"]
