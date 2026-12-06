#!/usr/bin/env python
"""Lift exact SU(3)_F channel maps into current-run partial-wave amplitudes.

This module contains only process-independent algorithms. It derives the
internal Modules 0--7 flavor state and a fresh Module 8 spin state in memory,
then exposes the Module 9 query surface without a report or file-writing entry
point.
"""

from __future__ import annotations

import copy
from collections import defaultdict
from collections.abc import Iterable, Mapping, MutableMapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from itertools import permutations, product
from math import factorial
from pathlib import Path
import json
import re
import tempfile
import time
from types import MappingProxyType
from typing import Dict, List, Tuple

from project_hamiltonian import flavor_breaking_spurion
from run_module7_kpw import _run_module7
from run_su3_pipeline import (
    SPURION_TENSOR,
    _prepare_pipeline_input,
    _run_pipeline,
    _without_default_su3_breaking,
)
from su3_common import require_answer_free_input
from su3_particle_registry import (
    normalize_exact_ast,
    validate_component_registry,
)
from su3_resource_policy import ResourcePolicy
from spin_observable_response import angular_observables_in_scope


MODULE9_TEMPLATE_SCHEMA = "su3-module9-ordered-flavor-template"
MODULE9_CHANNEL_SCHEMA = "su3-module9-ordered-channel-map"
MODULE9_LIFTED_SCHEMA = "su3-module9-lifted-wave-map"
MODULE9_PHYSICAL_SCHEMA = "su3-module9-physical-amplitude"
MODULE9_RUN_INPUT_SCHEMA = "su3-module9-run-input"
MODULE9_SPIN_DECLARATION_SCHEMA = "su3-module9-spin-kinematics-declaration"
MODULE9_INDEX_SCHEMA = "su3-module9-channel-observable-index"
MODULE9_QUERY_SCHEMA = "su3-module9-channel-query"
MODULE9_MATERIALIZED_WAVE_SCHEMA = "su3-module9-materialized-channel-wave"
MODULE9_MATERIALIZATION_CACHE_SCHEMA = (
    "su3-module9-transient-materialization-cache"
)
MODULE9_FAILURE_SCHEMA = "su3-module9-failure"
MODULE9_SLOT_PERMUTATION_AUTHORITY_SCHEMA = (
    "su3-module9-slot-permutation-authority"
)
MODULE9_CHANNEL_STABILIZER_SCHEMA = (
    "su3-module9-physical-identical-stabilizer"
)
MODULE9_COMPONENT_CENSUS_SCHEMA = (
    "su3-module9-physical-component-census-authority"
)
MODULE9_FLAVOR_SPIN_BOUNDARY_SCHEMA = (
    "su3-module9-flavor-spin-identity-boundary-certificate"
)
MODULE9_PRIVATE_STAGE_DIGEST_SCHEMA = (
    "su3-integrated-private-stage-certificate-digest"
)
MODULE4_RENDERER_CERTIFICATE_SCHEMA = "su3-module4-renderer-certificate"
MODULE9_PRODUCER_DIAGNOSTICS_SCHEMA = (
    "su3-module9-producer-stage-diagnostics"
)
MODULE9_SHORT_DISTANCE_SOURCE_SCHEMA = (
    "su3-module9-short-distance-source"
)
MODULE9_SHORT_DISTANCE_FACTOR_SCHEMA = (
    "su3-module9-short-distance-factor"
)
MODULE9_AMPLITUDE_TERM_SCHEMA = (
    "su3-module9-source-resolved-amplitude-term"
)
MODULE9_KPW_PERMUTATION_CERTIFICATE_SCHEMA = (
    "su3-module9-kpw-generator-covariance-certificate"
)
MODULE9_FLAVOR_LIFT_AUTHORITY_SCHEMA = (
    "su3-module9-flavor-lift-authority"
)
MODULE9_FLAVOR_GEOMETRY_SCHEMA = (
    "su3-module9-validated-flavor-geometry"
)
MODULE9_COMPATIBILITY_BLOCK_SCHEMA = (
    "su3-module9-wave-compatibility-block"
)
MODULE9_NAMESPACE_VIEW_SCHEMA = (
    "su3-module9-reduced-coefficient-namespace-view"
)
MODULE9_CHANNEL_AMPLITUDE_AUTHORITY_SCHEMA = (
    "su3-module9-channel-amplitude-authority"
)
MODULE9_OBSERVABLE_REFERENCE_AST_SCHEMA = (
    "su3-module9-observable-reference-ast"
)
MODULE9_LOGICAL_EXPORT_VIEW_SCHEMA = "su3-module9-logical-index-export-view"
MODULE1_SHORT_DISTANCE_MONOMIAL_SCHEMA = "su3-short-distance-monomial"


class _Module9TypedError(ValueError):
    """Fail closed with a language-neutral category and error code."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        category: str = "contract_validation_blocker",
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = str(code)
        self.category = str(category)
        self.details = dict(details or {})


class _ProducerStageDiagnostics:
    """Current-run timing ledger; excluded from scientific fingerprints."""

    __slots__ = ("_active_stage", "_started", "_rows")

    def __init__(self) -> None:
        self._active_stage = ""
        self._started = 0.0
        self._rows: List[Dict[str, object]] = []

    def begin(self, stage: str) -> None:
        if self._active_stage:
            raise RuntimeError("producer diagnostics already has an active stage")
        self._active_stage = str(stage)
        self._started = time.perf_counter()

    def complete(self, *, authority_ref: str = "") -> None:
        if not self._active_stage:
            raise RuntimeError("producer diagnostics has no active stage")
        self._rows.append(
            {
                "ordinal": len(self._rows),
                "stage": self._active_stage,
                "status": "complete",
                "elapsed_milliseconds": round(
                    1000.0 * (time.perf_counter() - self._started), 3
                ),
                "authority_ref": str(authority_ref),
            }
        )
        self._active_stage = ""
        self._started = 0.0

    def checkpoint(
        self,
        stage: str,
        *,
        started: float,
        authority_ref: str = "",
    ) -> None:
        if not self._active_stage:
            raise RuntimeError("producer diagnostics has no parent stage")
        self._rows.append(
            {
                "ordinal": len(self._rows),
                "stage": str(stage),
                "parent_stage": self._active_stage,
                "status": "complete",
                "elapsed_milliseconds": round(
                    1000.0 * (time.perf_counter() - float(started)), 3
                ),
                "authority_ref": str(authority_ref),
            }
        )

    def snapshot(
        self, *, final_status: str, failed_stage: str | None = None
    ) -> Dict[str, object]:
        rows = [dict(row) for row in self._rows]
        active_stage = self._active_stage or str(failed_stage or "")
        if active_stage:
            rows.append(
                {
                    "ordinal": len(rows),
                    "stage": active_stage,
                    "status": "failed" if final_status != "complete" else "active",
                    "elapsed_milliseconds": round(
                        1000.0 * (time.perf_counter() - self._started), 3
                    )
                    if self._active_stage
                    else None,
                    "authority_ref": "",
                }
            )
        payload: Dict[str, object] = {
            "schema": MODULE9_PRODUCER_DIAGNOSTICS_SCHEMA,
            "final_status": str(final_status),
            "stages": rows,
            "scientific_fingerprint_scope": "excluded_nonphysical_diagnostics",
        }
        payload["fingerprint"] = _fingerprint(payload)
        return payload


class _FrozenDict(dict):
    """Recursively frozen JSON mapping used by sealed channel fragments."""

    @staticmethod
    def _reject_mutation(*args: object, **kwargs: object) -> object:
        raise TypeError("sealed channel amplitude authorities are immutable")

    __setitem__ = _reject_mutation
    __delitem__ = _reject_mutation
    clear = _reject_mutation
    pop = _reject_mutation
    popitem = _reject_mutation
    setdefault = _reject_mutation
    update = _reject_mutation

    def __deepcopy__(self, memo: dict[int, object]) -> "_FrozenDict":
        return self

    def __reduce__(self) -> object:
        return (_FrozenDict, (dict(self),))  # a run checkpoint rebuilds it frozen


class _FrozenRuntimeList(list):
    """List-compatible immutable sequence for a closed Module 9 index."""

    @staticmethod
    def _reject_mutation(*args: object, **kwargs: object) -> object:
        raise TypeError("sealed Module 9 runtime authorities are immutable")

    __setitem__ = _reject_mutation
    __delitem__ = _reject_mutation
    __iadd__ = _reject_mutation
    __imul__ = _reject_mutation
    append = _reject_mutation
    clear = _reject_mutation
    extend = _reject_mutation
    insert = _reject_mutation
    pop = _reject_mutation
    remove = _reject_mutation
    reverse = _reject_mutation
    sort = _reject_mutation

    def __deepcopy__(self, memo: dict[int, object]) -> "_FrozenRuntimeList":
        return self

    def __reduce__(self) -> object:
        return (_FrozenRuntimeList, (list(self),))  # a run checkpoint rebuilds it frozen


def _freeze_runtime_authority(value: object) -> object:
    """Freeze JSON-like Module 9 state while preserving list schema types."""

    if isinstance(value, _FrozenDict) or isinstance(value, _FrozenRuntimeList):
        return value
    if isinstance(value, Mapping):
        return _FrozenDict(
            {
                str(key): _freeze_runtime_authority(child)
                for key, child in value.items()
            }
        )
    if isinstance(value, (list, tuple)):
        return _FrozenRuntimeList(
            [_freeze_runtime_authority(child) for child in value]
        )
    return value


def _thaw_runtime_authority(value: object) -> object:
    if isinstance(value, Mapping):
        return {
            str(key): _thaw_runtime_authority(child)
            for key, child in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_thaw_runtime_authority(child) for child in value]
    return copy.deepcopy(value)


def _freeze_channel_authority(value: object) -> object:
    if isinstance(value, Mapping):
        return _FrozenDict(
            {
                str(key): _freeze_channel_authority(child)
                for key, child in value.items()
            }
        )
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_channel_authority(child) for child in value)
    return value


def _thaw_channel_authority(value: object) -> object:
    if isinstance(value, Mapping):
        return {
            str(key): _thaw_channel_authority(child)
            for key, child in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_thaw_channel_authority(child) for child in value]
    return copy.deepcopy(value)


def _restore_sealed_channel_index(items: Dict[str, object], frozen: bool) -> "_SealedChannelIndex":
    index = _SealedChannelIndex(items)
    index._channel_lookup = MappingProxyType({str(channel.get("channel_id", "")): channel
                                              for channel in index.get("channels") or () if isinstance(channel, Mapping)})
    index._deep_frozen = frozen
    return index


class _SealedChannelIndex(dict):
    """Dict-compatible sealed current-run index; a run checkpoint saves and restores it whole."""

    __slots__ = ("_channel_lookup", "_deep_frozen")

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self._channel_lookup: Mapping[str, Mapping[str, object]] = (
            MappingProxyType({})
        )
        self._deep_frozen = False

    def _require_mutable(self) -> None:
        if self._deep_frozen:
            raise TypeError("sealed Module 9 channel index is immutable")

    def __setitem__(self, key: object, value: object) -> None:
        self._require_mutable()
        super().__setitem__(key, value)

    def __delitem__(self, key: object) -> None:
        self._require_mutable()
        super().__delitem__(key)

    def clear(self) -> None:
        self._require_mutable()
        super().clear()

    def pop(self, key: object, default: object = None) -> object:
        self._require_mutable()
        return super().pop(key, default)

    def popitem(self) -> Tuple[object, object]:
        self._require_mutable()
        return super().popitem()

    def setdefault(self, key: object, default: object = None) -> object:
        self._require_mutable()
        return super().setdefault(key, default)

    def update(self, *args: object, **kwargs: object) -> None:
        self._require_mutable()
        super().update(*args, **kwargs)

    def __ior__(self, other: object) -> "_SealedChannelIndex":
        self._require_mutable()
        return super().__ior__(other)

    def __reduce__(self) -> object:
        return (_restore_sealed_channel_index, (dict(self), self._deep_frozen))

    def canonical_export(self) -> Dict[str, object]:
        """Return the deterministic logical object without opaque live handles.

        Values are already sealed by content fingerprints.  Deliberately use a
        shallow structural projection here: generic deepcopy of ``module8_run``
        or another identity-bound runtime authority is forbidden.
        """

        public = {
            key: value
            for key, value in self.items()
            if key not in {
                "runtime_context",
                # Producer timings remain available on the live current-run
                # index, but are intentionally outside the deterministic
                # logical machine export.
                "producer_stage_diagnostics",
            }
        }
        runtime = self.get("runtime_context", {})
        refs = {}
        logical_runtime = {}
        if isinstance(runtime, Mapping):
            for key in (
                "module8_handoff",
                "flavor_lift_authority",
                "wave_runtime_authority",
                "physical_channels",
                "channel_amplitude_authorities",
                "materialization_cache",
            ):
                value = runtime.get(key)
                if isinstance(value, Mapping):
                    logical_runtime[key] = value
                    authority_fingerprint = str(value.get("fingerprint", ""))
                    if key == "module8_handoff":
                        authority_fingerprint = str(
                            self.get("module8_handoff_fingerprint", "")
                        )
                    elif key == "physical_channels":
                        authority_fingerprint = str(
                            self.get("physical_amplitude_fingerprint", "")
                        )
                    refs[key] = {
                        "fingerprint": authority_fingerprint,
                        "record_count": len(value),
                    }
            refs["module8_run"] = {
                "kind": "opaque_current_run_handle",
                "exported": False,
                "handoff_fingerprint": str(
                    self.get("module8_handoff_fingerprint", "")
                ),
            }
        authentication = {
            "index_fingerprint": str(self.get("fingerprint", "")),
            "runtime_header_commitment": _fingerprint(
                _runtime_header_projection(self)
            ),
            "channel_commitment_count": len(self.get("channels", [])),
            "physical_row_commitment_count": len(
                runtime.get("physical_channels", {})
            ),
            "opaque_handles_exported": False,
            "recursive_scientific_validation_replayed": False,
        }
        payload = {
            "schema": MODULE9_LOGICAL_EXPORT_VIEW_SCHEMA,
            "public_index": public,
            "logical_runtime_authorities": logical_runtime,
            "runtime_authority_refs": refs,
            "authentication": authentication,
        }
        payload["fingerprint"] = _fingerprint(
            {
                "schema": payload["schema"],
                "public_index_fingerprint": str(self.get("fingerprint", "")),
                "runtime_authority_refs": refs,
                "authentication": authentication,
            }
        )
        return payload


_MODULE9_FORBIDDEN_HANDOFF_KEYS = {
    "paper",
    "literature",
    "title",
    "link",
    "url",
    "do" + "i",
    "ar" + "xiv",
    "ar" + "xiv_id",
    "citation",
    "citations",
    "reference",
    "references",
    "bibliography",
    "pdf",
    "local_path",
    "report_path",
    "expected_amplitude",
    "expected_rank",
    "expected_channel_map",
}


_CANONICAL_JSON_ENCODE = json.JSONEncoder(
    sort_keys=True, separators=(",", ":"), ensure_ascii=False
).encode


def _canonical_json(value: object) -> str:
    return _CANONICAL_JSON_ENCODE(value)


def _fingerprint(value: object) -> str:
    return sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _unknown_keys(
    value: Mapping[str, object], allowed: Iterable[str], context: str
) -> None:
    unknown = sorted(set(map(str, value)) - set(allowed))
    if unknown:
        raise ValueError(f"{context} contains unsupported keys: {unknown}")


def _scan_forbidden_keys(value: object, path: str = "handoff") -> None:
    if isinstance(value, Mapping):
        for key, child in value.items():
            token = re.sub(r"[^a-z0-9]+", "_", str(key).lower()).strip("_")
            if token in _MODULE9_FORBIDDEN_HANDOFF_KEYS:
                raise ValueError(f"{path}.{key} is forbidden in a Module 9 handoff")
            _scan_forbidden_keys(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _scan_forbidden_keys(child, f"{path}[{index}]")


def _permutation_parity(values: Sequence[int]) -> int:
    inversions = sum(
        values[i] > values[j]
        for i in range(len(values))
        for j in range(i + 1, len(values))
    )
    return -1 if inversions % 2 else 1


def _derive_permutation_groups(
    spec: Mapping[str, object],
) -> List[Dict[str, object]]:
    process_data = spec.get("process", {})
    if not isinstance(process_data, Mapping):
        raise ValueError("Module 9 requires a process object")
    final = process_data.get("final_particles", [])
    if not isinstance(final, list):
        raise ValueError("process.final_particles must be a list")
    groups: Dict[str, List[Tuple[int, Mapping[str, object]]]] = {}
    for index, particle in enumerate(final):
        if not isinstance(particle, Mapping):
            raise ValueError("process.final_particles entries must be objects")
        if "identical_group" in particle:
            raise _Module9TypedError(
                "obsolete_identical_group_field",
                "use only exchangeable_slot_group in the current input",
            )
        group = str(particle.get("exchangeable_slot_group", "")).strip()
        if group:
            groups.setdefault(group, []).append((index, particle))
    output: List[Dict[str, object]] = []
    for group, members in sorted(groups.items()):
        if len(members) < 2:
            continue
        signs = {
            int(particle.get("exchange_sign", 1))
            for _index, particle in members
        }
        if not signs <= {-1, 1} or len(signs) != 1:
            raise ValueError(
                f"identical group {group} has inconsistent statistics signs"
            )
        multiplets = {str(particle.get("multiplet", "")) for _, particle in members}
        if len(multiplets) != 1:
            raise ValueError(
                f"identical group {group} contains different multiplets"
            )
        sign = next(iter(signs))
        output.append(
            {
                "group_id": group,
                "member_particle_ids": [
                    str(particle.get("id", f"F{index + 1}"))
                    for index, particle in members
                ],
                "member_final_positions": [index for index, _particle in members],
                "multiplet": next(iter(multiplets)),
                "statistics": "boson" if sign == 1 else "fermion",
                "exchange_sign": sign,
                "authority_role": "slot_permutation_only",
                "projector_normalization": "unnormalized_permutation_sum",
                "full_slot_permutation_order": factorial(len(members)),
            }
        )
    return output


def _make_ordered_slot_spec(
    spec: Mapping[str, object],
) -> Tuple[
    Dict[str, object],
    List[Dict[str, object]],
    List[Dict[str, object]],
    str,
]:
    """Derive the private ordered-slot flavor input without mutating *spec*."""

    process_data = spec.get("process", {})
    if not isinstance(process_data, Mapping):
        raise ValueError("Module 9 requires a process object")
    groups = _derive_permutation_groups(spec)
    physical_groups: List[Dict[str, object]] = []
    ordered = copy.deepcopy(dict(spec))
    ordered_process = ordered.get("process", {})
    if not isinstance(ordered_process, MutableMapping):
        raise ValueError("copied process object is malformed")
    final = ordered_process.get("final_particles", [])
    if not isinstance(final, list):
        raise ValueError("copied final-particle collection is malformed")
    for particle in final:
        if isinstance(particle, MutableMapping):
            particle.pop("physical_identical_group", None)
    return ordered, groups, physical_groups, _fingerprint(spec)


def _sector_key(
    realization: Mapping[str, object],
    flavor_sector: Mapping[str, object],
    case: Mapping[str, object],
) -> Dict[str, object]:
    return {
        "operator_source": str(realization.get("operator_source", "")),
        "operator_family": str(realization.get("operator_family", "")),
        "operator_record_fingerprint": str(
            realization.get("operator_record_fingerprint", "")
        ),
        "ckm": realization.get("ckm"),
        "wilson": realization.get("wilson"),
        "renormalization_scale": copy.deepcopy(
            realization.get("renormalization_scale")
        ),
        "renormalization_scheme": copy.deepcopy(
            realization.get("renormalization_scheme")
        ),
        "hamiltonian_irrep": str(realization.get("hamiltonian_irrep", "")),
        "multiplicity_embedding": copy.deepcopy(
            realization.get("multiplicity_embedding")
        ),
        "physical_multiplicity_mode": str(
            realization.get("physical_multiplicity_mode", "")
        ),
        "coefficient_namespace": str(
            realization.get("coefficient_namespace", "")
        ),
        "flavor_sector_id": str(flavor_sector.get("sector_id", "")),
        "kpw_application_mode": str(case.get("kpw_application_mode", "")),
        "kpw_pair_projector": copy.deepcopy(
            case.get("hamiltonian_pair_projector")
        ),
        **(
            {"breaking_order": int(realization["breaking_order"])}
            if int(realization.get("breaking_order", 0))
            else {}
        ),
    }


def _substitute_short_distance_flavor_token(
    expression: str, variable: str, flavor: str
) -> str:
    """Specialize one declared flavor label without rewriting ordinary words."""

    escaped = re.escape(variable)
    output = expression.replace("{" + variable + "}", flavor)
    patterns = (
        rf"(?<=_){escaped}(?=$|[^A-Za-z0-9])",
        rf"(?<=V_[A-Za-z]){escaped}(?=$|[^A-Za-z0-9])",
        rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])",
    )
    for pattern in patterns:
        output = re.sub(pattern, flavor, output)
    return output


def _validate_module1_short_distance_monomial(
    monomial: Mapping[str, object],
    *,
    operator_source: str,
    operator_record_fingerprint: str,
    wilson: str,
    renormalization_scale: object,
    renormalization_scheme: object,
) -> None:
    """Recursively validate one executable Module 1 CKM--Wilson monomial."""

    if monomial.get("schema") != MODULE1_SHORT_DISTANCE_MONOMIAL_SCHEMA:
        raise ValueError(
            "physical Hamiltonian component has a stale short-distance schema"
        )
    ckm =str(monomial.get("ckm", "")).strip()
    component_wilson = str(monomial.get("wilson", "")).strip()
    display = str(monomial.get("display", "")).strip()
    if not ckm or not component_wilson or not display:
        raise ValueError(
            "physical Hamiltonian component has an incomplete CKM/Wilson monomial"
        )
    expected_display = f"{ckm} {component_wilson}"
    expected_ast = {
        "op": "mul",
        "factors": [
            {"kind": "ckm", "expression": ckm},
            {"kind": "wilson", "expression": component_wilson},
        ],
    }
    if not (
        str(monomial.get("operator_source", "")) == operator_source
        and str(monomial.get("operator_record_fingerprint", ""))
        == operator_record_fingerprint
        and component_wilson == wilson
        and _canonical_json(monomial.get("renormalization_scale"))
        == _canonical_json(renormalization_scale)
        and _canonical_json(monomial.get("renormalization_scheme"))
        == _canonical_json(renormalization_scheme)
        and display == expected_display
        and _canonical_json(monomial.get("monomial_ast"))
        == _canonical_json(expected_ast)
    ):
        raise ValueError(
            "typed component CKM/Wilson monomial disagrees with its source "
            "identity, scale, scheme, display, or executable AST"
        )


def _authorized_component_monomials(
    physical_source: Mapping[str, object],
) -> Dict[str, Dict[str, object]]:
    """Re-derive and validate all legal component CKM specializations."""

    operator_source = str(physical_source.get("operator_source", ""))
    record_fingerprint = str(
        physical_source.get("operator_record_fingerprint", "")
    )
    source_ckm = str(physical_source.get("ckm", "")).strip()
    source_wilson = str(physical_source.get("wilson", "")).strip()
    scale = physical_source.get("renormalization_scale")
    scheme = physical_source.get("renormalization_scheme")
    component_rule = physical_source.get("component_rule")
    if not isinstance(component_rule, Mapping):
        raise ValueError(
            "physical Hamiltonian source lost its component-specialization rule"
        )
    transition_labels = component_rule.get(
        "symbolic_transition_labels", []
    )
    flavor_domains = component_rule.get("flavor_domains", {})
    catalog = component_rule.get("short_distance_monomials")
    if (
        not isinstance(transition_labels, list)
        or any(not str(label).strip() for label in transition_labels)
        or not isinstance(flavor_domains, Mapping)
        or not isinstance(catalog, Mapping)
        or not catalog
    ):
        raise ValueError(
            "physical Hamiltonian component-specialization rule is malformed"
        )
    labels = [str(label) for label in transition_labels]
    if len(labels) != len(set(labels)):
        raise ValueError("component CKM specialization labels are duplicated")
    domains: List[List[str]] = []
    for label in labels:
        domain = flavor_domains.get(label)
        if (
            not isinstance(domain, list)
            or not domain
            or any(not str(flavor).strip() for flavor in domain)
        ):
            raise ValueError(
                f"component CKM specialization label {label!r} has no domain"
            )
        domains.append([str(flavor) for flavor in domain])
    expected_ckm = set()
    assignment_space = product(*domains) if domains else [()]
    for values in assignment_space:
        specialized = source_ckm
        for label, flavor in zip(labels, values):
            specialized = _substitute_short_distance_flavor_token(
                specialized, label, flavor
            )
        from su3_hamiltonian_scope import project_ckm_terms
        expected_ckm.update(term for _weight, term in project_ckm_terms(
            specialized, component_rule['ckm_approximation']))
    expected_displays = {
        f"{ckm} {source_wilson}" for ckm in expected_ckm
    }
    if set(map(str, catalog)) != expected_displays:
        raise ValueError(
            "Module 1 CKM/Wilson catalog is not the exact set of legal "
            "source-template flavor specializations"
        )
    output: Dict[str, Dict[str, object]] = {}
    for raw_display, raw_monomial in catalog.items():
        display = str(raw_display)
        if not isinstance(raw_monomial, Mapping):
            raise ValueError("Module 1 short-distance catalog is malformed")
        _validate_module1_short_distance_monomial(
            raw_monomial,
            operator_source=operator_source,
            operator_record_fingerprint=record_fingerprint,
            wilson=source_wilson,
            renormalization_scale=scale,
            renormalization_scheme=scheme,
        )
        if (
            str(raw_monomial.get("display", "")) != display
            or str(raw_monomial.get("ckm", "")) not in expected_ckm
        ):
            raise ValueError(
                "Module 1 short-distance catalog contains an unauthorized "
                "component CKM specialization"
            )
        output[display] = copy.deepcopy(dict(raw_monomial))
    return output


def _short_distance_source(
    realization: Mapping[str, object],
    physical_source: Mapping[str, object],
    module1_projection_source: Mapping[str, object],
) -> Dict[str, object]:
    """Validate the source-level CKM/Wilson provenance kept by Module 9."""

    compared_fields = (
        "operator_source",
        "operator_family",
        "operator_record_fingerprint",
        "ckm",
        "wilson",
        "renormalization_scale",
        "renormalization_scheme",
    )
    for field in compared_fields:
        if _canonical_json(realization.get(field)) != _canonical_json(
            physical_source.get(field)
        ):
            raise ValueError(
                "Module 2 and Module 7 disagree on short-distance source "
                f"metadata field {field!r}"
            )
    ckm = str(realization.get("ckm", "")).strip()
    wilson = str(realization.get("wilson", "")).strip()
    record_fingerprint = str(
        realization.get("operator_record_fingerprint", "")
    )
    if not re.fullmatch(r"[0-9a-f]{64}", record_fingerprint):
        raise ValueError(
            "every Module 9 source requires its canonical operator-record "
            "fingerprint"
        )
    if not ckm or not wilson:
        raise ValueError(
            "every Module 9 source requires explicit symbolic CKM and Wilson factors"
        )
    operator_source = str(realization.get("operator_source", ""))
    if (
        str(module1_projection_source.get("operator_source", ""))
        != operator_source
        or module1_projection_source.get("status") != "complete"
    ):
        raise ValueError(
            "Module 2 source has no matching successful Module 1 projector "
            "authority"
        )
    canonical_rule = module1_projection_source.get("component_rule")
    physical_rule = physical_source.get("component_rule")
    if (
        not isinstance(canonical_rule, Mapping)
        or _canonical_json(canonical_rule) != _canonical_json(physical_rule)
    ):
        raise ValueError(
            "Module 2 component-specialization rule disagrees with canonical "
            "Module 1"
        )
    canonical_components = module1_projection_source.get(
        "projected_components"
    )
    selected_components = physical_source.get("projected_components")
    if not isinstance(canonical_components, Mapping) or not isinstance(
        selected_components, Mapping
    ):
        raise ValueError(
            "Module 1 or Module 2 lost projected Hamiltonian components"
        )
    authorized_projected_components: Dict[str, object] = {}
    for tensor_name, entries in selected_components.items():
        canonical_entries = canonical_components.get(tensor_name)
        if (
            not isinstance(entries, list)
            or not isinstance(canonical_entries, list)
            or _canonical_json(entries) != _canonical_json(canonical_entries)
        ):
            raise ValueError(
                "Module 2 projected Hamiltonian value terms disagree with "
                f"canonical Module 1 tensor {tensor_name!r}"
            )
        authorized_projected_components[str(tensor_name)] = copy.deepcopy(
            canonical_entries
        )
    if not authorized_projected_components:
        raise ValueError(
            "Module 2 selected no canonical Module 1 projected component"
        )
    canonical_metadata = module1_projection_source.get(
        "physical_coefficient_metadata", {}
    )
    if not isinstance(canonical_metadata, Mapping) or any(
        _canonical_json(canonical_metadata.get(field))
        != _canonical_json(physical_source.get(field))
        for field in (
            "ckm",
            "wilson",
            "renormalization_scale",
            "renormalization_scheme",
        )
    ):
        raise ValueError(
            "Module 2 short-distance metadata disagrees with canonical "
            "Module 1"
        )
    canonical_physical_source = {
        **copy.deepcopy(dict(physical_source)),
        "component_rule": copy.deepcopy(dict(canonical_rule)),
        "projected_components": copy.deepcopy(
            authorized_projected_components
        ),
    }
    authorized_monomials = _authorized_component_monomials(
        canonical_physical_source
    )
    module1_projection_authority = {
        "operator_source": operator_source,
        "component_rule": copy.deepcopy(dict(canonical_rule)),
        "projected_components": copy.deepcopy(
            authorized_projected_components
        ),
        "physical_coefficient_metadata": copy.deepcopy(
            dict(canonical_metadata)
        ),
    }
    payload: Dict[str, object] = {
        "schema": MODULE9_SHORT_DISTANCE_SOURCE_SCHEMA,
        "operator_source": str(realization.get("operator_source", "")),
        "operator_family": str(realization.get("operator_family", "")),
        "operator_record_fingerprint": record_fingerprint,
        "ckm": ckm,
        "wilson": wilson,
        "renormalization_scale": copy.deepcopy(
            realization.get("renormalization_scale")
        ),
        "renormalization_scheme": copy.deepcopy(
            realization.get("renormalization_scheme")
        ),
        "factorization_scope": (
            "source_record_before_physical_hamiltonian_component_substitution"
        ),
        "component_specialization_rule": {
            "ckm_approximation": canonical_rule["ckm_approximation"],
            "symbolic_transition_labels": copy.deepcopy(
                physical_source.get("component_rule", {}).get(
                    "symbolic_transition_labels", []
                )
            ),
            "flavor_domains": copy.deepcopy(
                physical_source.get("component_rule", {}).get(
                    "flavor_domains", {}
                )
            ),
        },
        "authorized_component_monomials": authorized_monomials,
        "authorized_projected_components": authorized_projected_components,
        "module1_component_rule": copy.deepcopy(dict(canonical_rule)),
        "module1_physical_coefficient_metadata": copy.deepcopy(
            dict(canonical_metadata)
        ),
        "module1_projection_authority_fingerprint": _fingerprint(
            module1_projection_authority
        ),
    }
    payload["fingerprint"] = _fingerprint(payload)
    return payload


def _short_distance_source_refs(
    payload: Mapping[str, object],
) -> Mapping[str, Mapping[str, object]]:
    """Return the canonical short-distance source catalog."""

    raw = payload.get("short_distance_sources")
    if not isinstance(raw, Mapping) or not raw:
        raise ValueError(
            "Module 9 state lost its short-distance source references"
        )
    return raw  # type: ignore[return-value]


def _component_short_distance_factor(
    source: Mapping[str, object],
    component_monomial: Mapping[str, object],
) -> Dict[str, object]:
    """Bind one exact projected Hamiltonian monomial to its source metadata."""

    if not isinstance(component_monomial, Mapping):
        raise ValueError(
            "physical Hamiltonian component lost its typed CKM/Wilson monomial"
        )
    _validate_module1_short_distance_monomial(
        component_monomial,
        operator_source=str(source.get("operator_source", "")),
        operator_record_fingerprint=str(
            source.get("operator_record_fingerprint", "")
        ),
        wilson=str(source.get("wilson", "")),
        renormalization_scale=source.get("renormalization_scale"),
        renormalization_scheme=source.get("renormalization_scheme"),
    )
    display = str(component_monomial.get("display", "")).strip()
    authorized = source.get("authorized_component_monomials")
    if (
        not isinstance(authorized, Mapping)
        or display not in authorized
        or _canonical_json(authorized[display])
        != _canonical_json(component_monomial)
    ):
        raise ValueError(
            "component CKM/Wilson monomial is not an authorized flavor "
            "specialization of its operator source"
        )
    payload: Dict[str, object] = {
        "schema": MODULE9_SHORT_DISTANCE_FACTOR_SCHEMA,
        "operator_source": str(source.get("operator_source", "")),
        "operator_family": str(source.get("operator_family", "")),
        "operator_record_fingerprint": str(
            source.get("operator_record_fingerprint", "")
        ),
        "source_fingerprint": str(source.get("fingerprint", "")),
        "source_ckm": str(source.get("ckm", "")),
        "source_wilson": str(source.get("wilson", "")),
        "renormalization_scale": copy.deepcopy(
            source.get("renormalization_scale")
        ),
        "renormalization_scheme": copy.deepcopy(
            source.get("renormalization_scheme")
        ),
        "component_monomial": display,
        "component_monomial_fingerprint": str(
            component_monomial.get("fingerprint", "")
        ),
        "component_monomial_ast": copy.deepcopy(dict(component_monomial)),
        "component_multiplier_ast": copy.deepcopy(
            component_monomial.get("monomial_ast")
        ),
        "factorization_rule": (
            "keep_termwise_unless_the_exact_component_monomial_is_identical"
        ),
    }
    payload["fingerprint"] = _fingerprint(payload)
    return payload


def _cached_component_short_distance_factor(
    source: Mapping[str, object],
    component_monomial: Mapping[str, object],
    cache: MutableMapping[Tuple[str, str], Mapping[str, object]],
) -> Mapping[str, object]:
    """Return one immutable exact factor from the current-run cache."""

    key = (
        str(source.get("fingerprint", "")),
        str(component_monomial.get("fingerprint", "")),
    )
    factor = cache.get(key)
    if factor is None:
        factor = _freeze_runtime_authority(
            _component_short_distance_factor(source, component_monomial)
        )
        cache[key] = factor
    return factor


def _source_resolved_amplitude_term(
    exact_flavor_coefficient: Mapping[str, object],
    short_distance_factor: Mapping[str, object],
    reduced_coefficient_id: str,
    *,
    wave_id: str | None = None,
) -> Dict[str, object]:
    """Create the exact product flavor x CKM/Wilson x reduced coefficient."""

    coefficient_id = str(reduced_coefficient_id).strip()
    if not coefficient_id:
        raise ValueError("source-resolved amplitude term has no coefficient ID")
    payload: Dict[str, object] = {
        "schema": MODULE9_AMPLITUDE_TERM_SCHEMA,
        "op": "mul",
        "factors": [
            {
                "role": "exact_su3_flavor_coefficient",
                "value": copy.deepcopy(dict(exact_flavor_coefficient)),
            },
            {
                "role": "short_distance_ckm_wilson_monomial",
                "monomial_ast": copy.deepcopy(
                    short_distance_factor.get("component_multiplier_ast")
                ),
            },
            {
                "role": "independent_reduced_coefficient",
                "coefficient_id": coefficient_id,
            },
        ],
    }
    if wave_id is not None:
        payload["wave_id"] = str(wave_id)
    return payload


def _component_registry_entries(
    registry: Mapping[str, object],
) -> Dict[str, Mapping[str, object]]:
    """Return validated registry entries keyed by their stable registry IDs."""

    raw = registry.get("entries")
    if not isinstance(raw, Mapping) or not raw:
        raise ValueError("component registry has no keyed entries")
    output: Dict[str, Mapping[str, object]] = {}
    for raw_key, wrapper in raw.items():
        key = str(raw_key)
        if not isinstance(wrapper, Mapping):
            raise ValueError(f"component registry wrapper {key!r} is malformed")
        entry = wrapper.get("entry")
        if not isinstance(entry, Mapping):
            raise ValueError(f"component registry entry {key!r} is missing")
        validate_component_registry(entry)
        if str(entry.get("registry_key", "")) != key:
            raise ValueError(f"component registry key {key!r} is inconsistent")
        output[key] = entry
    return output


def _flatten_registry_components(
    entry: Mapping[str, object], *, stage: str
) -> List[Dict[str, object]]:
    tensor = entry.get("annihilation_tensor", {})
    if not isinstance(tensor, Mapping):
        raise ValueError("component registry tensor declaration is malformed")
    annihilation_order = tensor.get("index_order", [])
    if not isinstance(annihilation_order, list):
        raise ValueError("component registry index order is malformed")
    if stage == "initial":
        coordinate_permutation = list(range(len(annihilation_order)))
    elif stage == "final":
        transform = entry.get("production_transform", {})
        if not isinstance(transform, Mapping):
            raise ValueError("component registry production transform is missing")
        coordinate_permutation = transform.get("coordinate_permutation", [])
        production_order = transform.get("production_index_order", [])
        if (
            not isinstance(coordinate_permutation, list)
            or not isinstance(production_order, list)
            or len(coordinate_permutation) != len(annihilation_order)
            or sorted(coordinate_permutation) != list(range(len(annihilation_order)))
            or len(production_order) != len(annihilation_order)
        ):
            raise ValueError("component registry production transform is malformed")
    else:
        raise ValueError(f"unsupported external stage {stage!r}")

    rows: List[Dict[str, object]] = []
    for component in entry.get("components", []):
        if not isinstance(component, Mapping):
            raise ValueError("component registry component is malformed")
        component_id = str(component.get("component_id", "")).strip()
        if not component_id:
            raise ValueError("component registry component ID is empty")
        sparse_entries = component.get("entries", [])
        if not isinstance(sparse_entries, list) or not sparse_entries:
            raise ValueError(f"component registry {component_id!r} is empty")
        for sparse in sparse_entries:
            if not isinstance(sparse, Mapping):
                raise ValueError(
                    f"component registry {component_id!r} sparse row is malformed"
                )
            raw_indices = sparse.get("indices", [])
            if (
                not isinstance(raw_indices, list)
                or len(raw_indices) != len(coordinate_permutation)
            ):
                raise ValueError(
                    f"component registry {component_id!r} index rank is malformed"
                )
            coefficient = sparse.get("coefficient")
            if not isinstance(coefficient, Mapping):
                raise ValueError(
                    f"component registry {component_id!r} coefficient is missing"
                )
            index_orbit = (
                sorted(set(permutations(raw_indices)))
                if tensor.get("symmetry") == "fully_symmetric"
                else [tuple(raw_indices)]
            )
            for orbit_indices in index_orbit:
                rows.append(
                    {
                        "component_id": component_id,
                        "indices": [
                            int(orbit_indices[position])
                            for position in coordinate_permutation
                        ],
                        "coefficient": normalize_exact_ast(coefficient),
                    }
                )
    return rows


def _normal_component_rows(
    particles: Mapping[str, object],
) -> Dict[str, List[Dict[str, object]]]:
    registry = particles.get("component_registry")
    if not isinstance(registry, Mapping):
        raise ValueError("Module 0 component registry is missing")
    entries = _component_registry_entries(registry)
    raw_bindings = registry.get("bindings")
    if not isinstance(raw_bindings, list):
        raise ValueError("component registry bindings are missing")
    bindings: Dict[Tuple[str, str], Mapping[str, object]] = {}
    for binding in raw_bindings:
        if not isinstance(binding, Mapping):
            raise ValueError("component registry binding is malformed")
        key = (str(binding.get("stage", "")), str(binding.get("particle_id", "")))
        if key in bindings:
            raise ValueError(f"component registry binding {key!r} is duplicated")
        bindings[key] = binding
    output: Dict[str, List[Dict[str, object]]] = {}
    missing = []
    for stage, collection, prefix in (
        ("initial", particles.get("initial", []), "I:"),
        ("final", particles.get("final", []), "F:"),
    ):
        if not isinstance(collection, list):
            raise ValueError(f"normalized {stage} particles are malformed")
        for particle in collection:
            if not isinstance(particle, Mapping):
                raise ValueError(f"normalized {stage} particle is malformed")
            particle_id = str(particle.get("id", ""))
            tensor_name = prefix + particle_id
            binding = bindings.get((stage, particle_id))
            if binding is None:
                missing.append(tensor_name)
                continue
            registry_key = str(binding.get("registry_key", ""))
            entry = entries.get(registry_key)
            if entry is None:
                raise ValueError(
                    f"component registry binding {tensor_name} names an unknown entry"
                )
            output[tensor_name] = _flatten_registry_components(entry, stage=stage)
    if missing:
        raise ValueError(
            "component registry does not cover every ordered external tensor: "
            + ", ".join(missing)
        )
    return output


def _module2_lookup(
    pipeline: Mapping[str, object],
) -> Dict[str, Mapping[str, object]]:
    """Index Module 2 by complete source/projector/multiplicity/flavor authority."""

    output: Dict[str, Mapping[str, object]] = {}
    for case in pipeline.get("module2_ira_cases", []):
        if not isinstance(case, Mapping):
            continue
        physical_source = case.get("physical_hamiltonian_source")
        flavor_sector = case.get("flavor_sector")
        if not isinstance(physical_source, Mapping) or not isinstance(
            flavor_sector, Mapping
        ):
            raise ValueError(
                "Module 2 case lost physical source or flavor-sector authority"
            )
        source_authority = {
            field: copy.deepcopy(physical_source.get(field))
            for field in (
                "operator_source",
                "operator_family",
                "operator_record_fingerprint",
                "ckm",
                "wilson",
                "renormalization_scale",
                "renormalization_scheme",
            )
        }
        case_irrep = str(case.get("hamiltonian_irrep", ""))
        if (
            source_authority["operator_source"] != case.get("operator_source")
            or (
                case.get("operator_family") is not None
                and source_authority["operator_family"]
                != case.get("operator_family")
            )
            or not str(source_authority["operator_record_fingerprint"] or "")
            or not case_irrep
            or (
                physical_source.get("hamiltonian_irrep") is not None
                and str(physical_source.get("hamiltonian_irrep")) != case_irrep
            )
            or (
                case.get("hamiltonian_projector") is not None
                and _canonical_json(case.get("hamiltonian_projector"))
                != _canonical_json(
                    physical_source.get("hamiltonian_projector")
                )
            )
            or (
                case.get("hamiltonian_multiplicity_embedding") is not None
                and _canonical_json(
                    case.get("hamiltonian_multiplicity_embedding")
                )
                != _canonical_json(
                    physical_source.get("multiplicity_embedding")
                )
            )
        ):
            raise ValueError(
                "Module 2 case and physical source disagree on exact authority"
            )
        flavor_semantics = {
            key: copy.deepcopy(value)
            for key, value in flavor_sector.items()
            if key != "sector_id"
        }
        key = _canonical_json(
            {
                "source": source_authority,
                "hamiltonian_irrep": case_irrep,
                "breaking_order": int(case.get("breaking_order", 0)),
                "hamiltonian_projector": copy.deepcopy(
                    physical_source.get("hamiltonian_projector")
                ),
                "multiplicity_embedding": copy.deepcopy(
                    physical_source.get("multiplicity_embedding")
                ),
                "raw_hamiltonian_shape": copy.deepcopy(
                    physical_source.get("raw_hamiltonian_shape")
                ),
                "canonical_hamiltonian_shape": copy.deepcopy(
                    physical_source.get("canonical_hamiltonian_shape")
                ),
                "flavor_semantics": flavor_semantics,
            }
        )
        if key in output:
            raise ValueError(
                "Module 2 complete source/projector/multiplicity/flavor "
                "authority is duplicated"
            )
        output[key] = case
    return output


def _select_module2_case(
    module2_lookup: Mapping[str, Mapping[str, object]],
    realization: Mapping[str, object],
    structural_case: Mapping[str, object],
) -> Mapping[str, object]:
    """Resolve Module 7 to exactly one Module 2 parent using complete authority."""

    overlapping_fields = (
        "operator_source",
        "operator_family",
        "operator_record_fingerprint",
        "ckm",
        "wilson",
        "renormalization_scale",
        "renormalization_scheme",
        "multiplicity_embedding",
    )
    matches = []
    for candidate in module2_lookup.values():
        physical_source = candidate.get("physical_hamiltonian_source")
        if not isinstance(physical_source, Mapping):
            continue
        if str(candidate.get("hamiltonian_irrep", "")) != str(
            realization.get("hamiltonian_irrep", "")
        ) or int(candidate.get("breaking_order", 0)) != int(
            realization.get("breaking_order", 0)
        ):
            continue
        if any(
            _canonical_json(physical_source.get(field))
            != _canonical_json(realization.get(field))
            for field in overlapping_fields
        ):
            continue
        matches.append(candidate)

    evaluation_sector = structural_case.get("evaluation_hamiltonian_sector")
    if isinstance(evaluation_sector, Mapping):
        projector = evaluation_sector.get("projector")
        if projector is not None:
            matches = [
                candidate
                for candidate in matches
                if _canonical_json(
                    candidate.get("physical_hamiltonian_source", {}).get(
                        "hamiltonian_projector"
                    )
                )
                == _canonical_json(projector)
            ]
    if len(matches) != 1:
        raise ValueError(
            "Module 7 realization does not select exactly one Module 2 parent "
            "under complete source/operator fingerprint/CKM/Wilson metadata/"
            "irrep/projector/multiplicity/flavor authority"
        )
    return matches[0]


def _module1_projection_lookup(
    pipeline: Mapping[str, object],
) -> Dict[str, Mapping[str, object]]:
    report = pipeline.get("hamiltonian_projector_report")
    if not isinstance(report, Mapping) or report.get("status") != "complete":
        raise ValueError(
            "Module 9 requires the successful canonical Module 1 projector "
            "authority"
        )
    output: Dict[str, Mapping[str, object]] = {}
    for source in report.get("sources", []):
        if not isinstance(source, Mapping):
            raise ValueError("Module 1 projector source is malformed")
        source_id = str(source.get("operator_source", ""))
        if not source_id or source_id in output:
            raise ValueError("Module 1 projector source ID is empty or duplicated")
        if source.get("status") != "complete":
            raise ValueError(
                f"Module 1 projector source {source_id!r} did not pass"
            )
        if not isinstance(source.get("component_rule"), Mapping) or not isinstance(
            source.get("projected_components"), Mapping
        ):
            raise ValueError(
                f"Module 1 projector source {source_id!r} lost exact components"
            )
        output[source_id] = source
    if not output:
        raise ValueError("Module 1 projector authority contains no sources")
    return output


def _ira_pairing_terms(
    value: Mapping[str, object], context: str
) -> List[Dict[str, object]]:
    raw_pairs = value.get("pairs")
    if not isinstance(raw_pairs, list) or not raw_pairs:
        raise ValueError(f"{context}.pairs must be a nonempty list")
    tensors: Dict[str, Dict[str, Dict[int, str]]] = {}
    endpoint_pattern = re.compile(r"^(.+)\.([ul])([0-9]+)$")
    for pair_index, raw_pair in enumerate(raw_pairs):
        if not isinstance(raw_pair, Mapping) or set(raw_pair) != {"upper", "lower"}:
            raise ValueError(f"{context}.pairs[{pair_index}] is malformed")
        label = f"d{pair_index}"
        for variance_key, endpoint_value in (
            ("upper", raw_pair["upper"]),
            ("lower", raw_pair["lower"]),
        ):
            match = endpoint_pattern.fullmatch(str(endpoint_value))
            expected_letter = "u" if variance_key == "upper" else "l"
            if match is None or match.group(2) != expected_letter:
                raise ValueError(
                    f"{context}.pairs[{pair_index}].{variance_key} is malformed"
                )
            tensor_name = match.group(1)
            position = int(match.group(3))
            variance_rows = tensors.setdefault(
                tensor_name, {"upper": {}, "lower": {}}
            )[variance_key]
            if position in variance_rows:
                raise ValueError(
                    f"{context} repeats endpoint {tensor_name}.{expected_letter}{position}"
                )
            variance_rows[position] = label
    factors = []
    for tensor_name in sorted(tensors):
        invariant = re.fullmatch(r"epsilon_(upper|lower)_[0-9]+", tensor_name)
        factor: Dict[str, object] = {
            "tensor": f"epsilon_{invariant.group(1)}" if invariant else tensor_name
        }
        for variance_key in ("upper", "lower"):
            positions = tensors[tensor_name][variance_key]
            if positions and sorted(positions) != list(range(max(positions) + 1)):
                raise ValueError(
                    f"{context} omits a {tensor_name}.{variance_key} endpoint"
                )
            factor[variance_key] = [
                positions[position] for position in sorted(positions)
            ]
        factors.append(factor)
    return [{"sign": 1, "factors": factors}]


def _validate_contraction_ast(value: object, context: str) -> Dict[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{context} must be an exact contraction AST")
    if value.get("schema") != "su3-contraction-ast":
        raise ValueError(f"{context} uses an unsupported contraction-AST schema")
    kind = str(value.get("kind", ""))
    if kind == "ira_pairing":
        terms: object = _ira_pairing_terms(value, context)
    elif kind == "tda_linear_combination":
        terms = value.get("terms")
    else:
        raise ValueError(f"{context} has unsupported contraction kind {kind!r}")
    if not isinstance(terms, list) or not terms:
        raise ValueError(f"{context}.terms must be a nonempty list")
    normalized_terms = []
    for term_index, term in enumerate(terms):
        if not isinstance(term, Mapping):
            raise ValueError(f"{context}.terms[{term_index}] must be an object")
        _unknown_keys(term, {"sign", "factors"}, f"{context}.terms[{term_index}]")
        sign = term.get("sign")
        if isinstance(sign, bool) or not isinstance(sign, int) or sign not in {-1, 1}:
            raise ValueError(f"{context}.terms[{term_index}].sign must be +/-1")
        factors = term.get("factors")
        if not isinstance(factors, list) or not factors:
            raise ValueError(
                f"{context}.terms[{term_index}].factors must be nonempty"
            )
        occurrences: Dict[str, List[str]] = {}
        normalized_factors = []
        for factor_index, factor in enumerate(factors):
            if not isinstance(factor, Mapping):
                raise ValueError(
                    f"{context}.terms[{term_index}].factors[{factor_index}] malformed"
                )
            _unknown_keys(
                factor,
                {"tensor", "upper", "lower"},
                f"{context}.terms[{term_index}].factors[{factor_index}]",
            )
            tensor = str(factor.get("tensor", "")).strip()
            upper = factor.get("upper", [])
            lower = factor.get("lower", [])
            if not tensor or not isinstance(upper, list) or not isinstance(lower, list):
                raise ValueError(f"{context} contains an invalid tensor factor")
            labels = [str(item) for item in upper + lower]
            if any(not label for label in labels):
                raise ValueError(f"{context} contains an empty dummy label")
            for label in upper:
                occurrences.setdefault(str(label), []).append("upper")
            for label in lower:
                occurrences.setdefault(str(label), []).append("lower")
            normalized_factors.append(
                {
                    "tensor": tensor,
                    "upper": [str(item) for item in upper],
                    "lower": [str(item) for item in lower],
                }
            )
        bad = {
            label: variances
            for label, variances in occurrences.items()
            if sorted(variances) != ["lower", "upper"]
        }
        if bad:
            raise ValueError(
                f"{context} does not close every dummy index once up and once down: {bad}"
            )
        normalized_terms.append({"sign": sign, "factors": normalized_factors})
    normalized = {
        "schema": "su3-module9-contraction-terms",
        "source_kind": kind,
        "source_candidate_id": copy.deepcopy(value.get("candidate_id")),
        "terms": normalized_terms,
    }
    normalized["fingerprint"] = _fingerprint(normalized)
    return normalized


def _shape_tuple(value: object, *, context: str) -> Tuple[int, int]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{context} is missing")
    upper, lower = value.get("upper"), value.get("lower")
    if (
        isinstance(upper, bool)
        or not isinstance(upper, int)
        or upper < 0
        or isinstance(lower, bool)
        or not isinstance(lower, int)
        or lower < 0
    ):
        raise ValueError(f"{context} is malformed")
    return int(upper), int(lower)


def _validate_post_kpw_hamiltonian_support(
    independent_rank: int,
    basis_rows: Sequence[Mapping[str, object]],
    observed_hamiltonian_shapes: set[Tuple[int, int]],
    hamiltonian_ast_authority: Mapping[str, object],
) -> None:
    if independent_rank > 0 and not basis_rows:
        raise ValueError("a nonzero post-KPW sector has no explicit basis rows")
    if not basis_rows:
        return
    expected_ast_shape = _shape_tuple(
        hamiltonian_ast_authority.get("ast_shape"),
        context="Module 9 Hamiltonian AST authority shape",
    )
    if observed_hamiltonian_shapes != {expected_ast_shape}:
        raise ValueError(
            f"post-KPW Hamiltonian AST signature "
            f"{sorted(observed_hamiltonian_shapes)} does not match "
            "the authoritative "
            f"{hamiltonian_ast_authority['ast_basis']} signature "
            f"{expected_ast_shape}"
        )


def _module7_hamiltonian_ast_authority(
    case: Mapping[str, object],
    realization: Mapping[str, object],
    physical_source: Mapping[str, object],
) -> Dict[str, object]:
    """Keep raw-mother provenance distinct from the Module 7 AST shape."""

    raw_shape = _shape_tuple(
        physical_source.get("raw_hamiltonian_shape"),
        context="Module 2 raw Hamiltonian mother shape",
    )
    canonical_shape = _shape_tuple(
        physical_source.get("canonical_hamiltonian_shape"),
        context="Module 2 canonical Hamiltonian shape",
    )
    reported_raw = case.get("hamiltonian_shape")
    if reported_raw is not None and (
        not isinstance(reported_raw, list)
        or len(reported_raw) != 2
        or any(
            isinstance(item, bool) or not isinstance(item, int) or item < 0
            for item in reported_raw
        )
        or tuple(map(int, reported_raw)) != raw_shape
    ):
        raise ValueError(
            "Module 7 raw mother Hamiltonian shape disagrees with Module 2"
        )

    realization_mode = str(
        realization.get("physical_multiplicity_mode", "")
    )
    case_mode = str(case.get("physical_multiplicity_mode", realization_mode))
    if case_mode and realization_mode and case_mode != realization_mode:
        raise ValueError(
            "Module 7 case and realization disagree on physical multiplicity"
        )
    mode = realization_mode or case_mode
    source_embedding = physical_source.get("multiplicity_embedding")
    realization_embedding = realization.get("multiplicity_embedding")
    if _canonical_json(source_embedding) != _canonical_json(
        realization_embedding
    ):
        raise ValueError(
            "Module 2 and Module 7 disagree on multiplicity provenance"
        )

    evaluation_sector = case.get("evaluation_hamiltonian_sector")
    certificate = case.get("physical_projection_certificate")
    if mode == "linked_multiplicity_embedding":
        if not isinstance(evaluation_sector, Mapping):
            raise ValueError("linked compact evaluation sector is missing")
        evaluation_shape = {
            "upper": evaluation_sector.get("canonical_upper"),
            "lower": evaluation_sector.get("canonical_lower"),
        }
        if _shape_tuple(
            evaluation_shape,
            context="Module 7 linked compact evaluation shape",
        ) != canonical_shape:
            raise ValueError(
                "linked compact AST shape disagrees with Module 2 canonical "
                "Hamiltonian shape"
            )
        if (
            not isinstance(source_embedding, Mapping)
            or _canonical_json(
                evaluation_sector.get("multiplicity_embedding")
            )
            != _canonical_json(source_embedding)
            or not isinstance(certificate, Mapping)
            or not bool(
                certificate.get("fixed_multiplicity_embedding_not_split")
            )
            or not bool(
                certificate.get("raw_mother_slots_retained_when_required")
            )
            or not bool(
                certificate.get("constructed_in_physical_source_sector")
            )
        ):
            raise ValueError(
                "linked compact evaluation lost fixed-multiplicity/raw-mother "
                "provenance"
            )
        if case.get("contraction_basis_origin") == "tda":
            # Independent graph contractions retain the mother tensor slots;
            # its fixed physical triplet embedding is substituted numerically.
            ast_shape = raw_shape
            ast_basis = "linked_physical_raw_embedding"
        else:
            ast_shape = canonical_shape
            ast_basis = "linked_physical_compact_embedding"
    else:
        ast_shape = raw_shape
        ast_basis = "raw_mother_tensor"

    authority: Dict[str, object] = {
        "schema": "su3-module9-hamiltonian-ast-authority",
        "physical_multiplicity_mode": mode,
        "ast_basis": ast_basis,
        "ast_shape": {"upper": ast_shape[0], "lower": ast_shape[1]},
        "raw_mother_shape": {"upper": raw_shape[0], "lower": raw_shape[1]},
        "canonical_physical_shape": {
            "upper": canonical_shape[0],
            "lower": canonical_shape[1],
        },
        "hamiltonian_projector": copy.deepcopy(
            physical_source.get("hamiltonian_projector")
        ),
        "multiplicity_provenance": {
            "module2_physical_embedding": copy.deepcopy(source_embedding),
            "module7_source_embedding": copy.deepcopy(
                realization_embedding
            ),
            "module7_evaluation_embedding": copy.deepcopy(
                evaluation_sector.get("multiplicity_embedding")
                if isinstance(evaluation_sector, Mapping)
                else None
            ),
        },
        "module7_raw_hamiltonian_sector": copy.deepcopy(
            case.get("raw_hamiltonian_sector")
        ),
        "module7_evaluation_hamiltonian_sector": copy.deepcopy(
            evaluation_sector
        ),
        "module7_physical_projection_certificate": copy.deepcopy(
            certificate
        ),
    }
    authority["fingerprint"] = _fingerprint(authority)
    return authority


def _build_ordered_flavor_template(
    spec: Mapping[str, object],
    pipeline: Mapping[str, object],
    module7: Mapping[str, object],
    *,
    permutation_groups: Sequence[Mapping[str, object]] | None = None,
    physical_identical_groups: Sequence[Mapping[str, object]] | None = None,
    authoritative_spec_fingerprint: str | None = None,
) -> Dict[str, object]:
    """Build the private post-KPW flavor handoff consumed by Module 9."""

    if pipeline.get("status") != "pending_user_review":
        raise ValueError("ordered Modules 0--6 state did not pass")
    if module7.get("status") != "pending_user_review":
        raise ValueError("ordered Module 7 state did not pass")
    particles = pipeline.get("graph_ast", {}).get("particles", {})
    if not isinstance(particles, Mapping):
        raise ValueError("ordered pipeline particle state is missing")
    component_rows = _normal_component_rows(particles)
    groups = [
        copy.deepcopy(dict(item))
        for item in (permutation_groups or [])
        if isinstance(item, Mapping)
    ]
    physical_groups = [
        copy.deepcopy(dict(item))
        for item in (physical_identical_groups or [])
        if isinstance(item, Mapping)
    ]
    module2 = _module2_lookup(pipeline)
    module1 = _module1_projection_lookup(pipeline)
    sectors: List[Dict[str, object]] = []
    seen_keys: set[str] = set()
    for case in module7.get("structural_cases", []):
        if not isinstance(case, Mapping):
            continue
        if not bool(case.get("equivalence", {}).get("passed")):
            raise ValueError("Module 7 contains a failed structural case")
        kpw_support = {
            "case_group_fingerprint": str(
                case.get("case_group_fingerprint", "")
            ),
            "kpw_application_mode": str(case.get("kpw_application_mode", "")),
            "kpw_color_rule": copy.deepcopy(case.get("kpw_color_rule")),
            "hamiltonian_pair_projector": copy.deepcopy(
                case.get("hamiltonian_pair_projector")
            ),
            "local_graph_audit": copy.deepcopy(case.get("local_graph_audit", {})),
            "local_ira_audit": copy.deepcopy(case.get("local_ira_audit", {})),
            "rank_checks": copy.deepcopy(
                case.get("equivalence", {}).get("rank_checks", [])
            ),
        }
        kpw_support["fingerprint"] = _fingerprint(kpw_support)
        for realization in case.get("source_realizations", []):
            if not isinstance(realization, Mapping):
                continue
            lookup_key = (
                str(realization.get("operator_source", "")),
                str(
                    realization.get(
                        "hamiltonian_irrep",
                        case.get("hamiltonian_sector", ""),
                    )
                ),
            )
            module2_case = _select_module2_case(module2, realization, case)
            flavor_sector = module2_case.get("flavor_sector", {})
            if not isinstance(flavor_sector, Mapping):
                raise ValueError(f"Module 2 source sector {lookup_key} lost flavor metadata")
            key = _sector_key(realization, flavor_sector, case)
            key_fingerprint = _fingerprint(key)
            if key_fingerprint in seen_keys:
                raise ValueError("Module 9 source-sector key is duplicated")
            seen_keys.add(key_fingerprint)
            physical_source = module2_case.get("physical_hamiltonian_source", {})
            if not isinstance(physical_source, Mapping):
                raise ValueError(f"Module 2 source sector {lookup_key} lost components")
            module1_projection_source = module1.get(lookup_key[0])
            if module1_projection_source is None:
                raise ValueError(
                    f"Module 2 source sector {lookup_key} has no canonical "
                    "Module 1 projector source"
                )
            short_distance_source = _short_distance_source(
                realization,
                physical_source,
                module1_projection_source,
            )
            projected = physical_source.get("projected_components", {})
            if not isinstance(projected, Mapping) or not projected:
                raise ValueError(f"Module 2 source sector {lookup_key} has no components")
            raw_hamiltonian_shape = physical_source.get(
                "raw_hamiltonian_shape"
            )
            canonical_hamiltonian_shape = physical_source.get(
                "canonical_hamiltonian_shape"
            )
            hamiltonian_projector = str(
                physical_source.get("hamiltonian_projector", "")
            )
            for shape_name, shape in (
                ("raw", raw_hamiltonian_shape),
                ("canonical", canonical_hamiltonian_shape),
            ):
                if (
                    not isinstance(shape, Mapping)
                    or isinstance(shape.get("upper"), bool)
                    or not isinstance(shape.get("upper"), int)
                    or int(shape.get("upper")) < 0
                    or isinstance(shape.get("lower"), bool)
                    or not isinstance(shape.get("lower"), int)
                    or int(shape.get("lower")) < 0
                ):
                    raise ValueError(
                        f"Module 2 source sector {lookup_key} lost its "
                        f"{shape_name} Hamiltonian signature"
                    )
            if not hamiltonian_projector:
                raise ValueError(
                    f"Module 2 source sector {lookup_key} lost its projector"
                )
            hamiltonian_ast_authority = (
                _module7_hamiltonian_ast_authority(
                    case, realization, physical_source
                )
            )
            breaking_order = int(realization.get("breaking_order", 0))
            physical_spurion = (
                {
                    "physical_spurion_source": copy.deepcopy(
                        dict(module2_case["physical_spurion_source"])
                    )
                }
                if breaking_order
                else {}
            )
            basis_rows = []
            observed_hamiltonian_shapes: set[Tuple[int, int]] = set()
            for basis, tda_basis in zip(case["ira"]["minimal_basis"], case["tda"]["minimal_basis"], strict=True):
                if not isinstance(basis, Mapping):
                    continue
                combinations = []
                for term_index, term in enumerate(
                    basis.get("linear_combination", [])
                ):
                    if not isinstance(term, Mapping):
                        raise ValueError("post-KPW IRA linear combination malformed")
                    ast = _validate_contraction_ast(
                        term.get("contraction_ast"),
                        (
                            f"Module 7 {case.get('case_id')} "
                            f"{basis.get('basis_label')} term {term_index}"
                        ),
                    )
                    term_hamiltonian_factors = []
                    for ast_term in ast.get("terms", []):
                        hamiltonian_factors = [
                            factor
                            for factor in ast_term.get("factors", [])
                            if isinstance(factor, Mapping)
                            and factor.get("tensor") == "H"
                        ]
                        spurion_count = sum(
                            isinstance(factor, Mapping)
                            and factor.get("tensor") == SPURION_TENSOR
                            for factor in ast_term.get("factors", [])
                        )
                        if len(hamiltonian_factors) != 1:
                            raise ValueError(
                                "every contraction term must contain exactly "
                                "one Hamiltonian factor"
                            )
                        if spurion_count != breaking_order:
                            raise ValueError(
                                "every contraction term must contain exactly "
                                "as many spurion factors as its SU(3)-breaking "
                                "order (at most one)"
                            )
                        term_hamiltonian_factors.extend(
                            hamiltonian_factors
                        )
                    observed_hamiltonian_shapes.update(
                        (
                            len(factor.get("upper", [])),
                            len(factor.get("lower", [])),
                        )
                        for factor in term_hamiltonian_factors
                    )
                    combinations.append(
                        {
                            "exact_scalar": copy.deepcopy(
                                term.get(
                                    "coefficient_ast",
                                    term.get(
                                        "exact_scalar_ast",
                                        term.get("coefficient", "1"),
                                    ),
                                )
                            ),
                            "parent_basis_label": str(
                                term.get("ira_basis_label", "")
                            ),
                            "contraction_ast": ast,
                        }
                    )
                if not combinations:
                    raise ValueError("post-KPW IRA basis has no exact terms")
                basis_id = str(basis.get("basis_label", "")).strip()
                if not basis_id:
                    raise ValueError("post-KPW IRA basis label is empty")
                namespace = str(realization.get("coefficient_namespace", "source"))
                basis_rows.append(
                    {
                        "basis_id": basis_id,
                        "reduced_coefficient_id": (
                            f"{namespace}:sector:{key_fingerprint}:basis:{basis_id}"
                        ),
                        "linear_combination": combinations,
                        "topology_origin": {key: tda_basis[key] for key in
                                            ("diagram_class", "graph_panel_id", "visual_panel", "basis_label")},
                        "physical_wave_support": [pair["wave_id"] for pair in case["physical_basis"]["independent_pairs"]
                                                  if pair["basis_label"] == basis_id],
                    }
                )
            independent_rank = int(
                case.get("ira", {}).get("independent_rank", 0)
            )
            _validate_post_kpw_hamiltonian_support(
                independent_rank,
                basis_rows,
                observed_hamiltonian_shapes,
                hamiltonian_ast_authority,
            )
            sectors.append(
                {
                    "source_sector_key": key,
                    "source_sector_fingerprint": key_fingerprint,
                    "source_realization": copy.deepcopy(dict(realization)),
                    "short_distance_source": short_distance_source,
                    "flavor_sector": copy.deepcopy(dict(flavor_sector)),
                    "kpw_support": kpw_support,
                    "physical_hamiltonian_components": copy.deepcopy(
                        dict(projected)
                    ),
                    "raw_hamiltonian_shape": copy.deepcopy(
                        dict(raw_hamiltonian_shape)
                    ),
                    "canonical_hamiltonian_shape": copy.deepcopy(
                        dict(canonical_hamiltonian_shape)
                    ),
                    "hamiltonian_projector": hamiltonian_projector,
                    "hamiltonian_multiplicity_embedding": copy.deepcopy(
                        physical_source.get("multiplicity_embedding")
                    ),
                    "hamiltonian_ast_shape": copy.deepcopy(
                        hamiltonian_ast_authority["ast_shape"]
                    ),
                    "hamiltonian_ast_authority": (
                        hamiltonian_ast_authority
                    ),
                    **physical_spurion,
                    "basis": basis_rows,
                    "independent_rank": independent_rank,
                    "physical_basis": copy.deepcopy(case["physical_basis"]),
                }
            )
    if not sectors:
        raise ValueError("Module 9 received no post-KPW source sectors")
    ordered_slots = {
        "initial": [
            {
                "position": index,
                "particle_id": str(item.get("id", "")),
                "multiplet": str(item.get("multiplet", "")),
                "multiplet_component": str(
                    item.get("component_id", "")
                ),
                "particle_or_antiparticle": str(
                    item.get("particle_or_antiparticle", "")
                ),
                "tensor_name": f"I:{item.get('id', '')}",
            }
            for index, item in enumerate(particles.get("initial", []))
            if isinstance(item, Mapping)
        ],
        "final": [
            {
                "position": index,
                "particle_id": str(item.get("id", "")),
                "multiplet": str(item.get("multiplet", "")),
                "multiplet_component": str(
                    item.get("component_id", "")
                ),
                "particle_or_antiparticle": str(
                    item.get("particle_or_antiparticle", "")
                ),
                "tensor_name": f"F:{item.get('id', '')}",
            }
            for index, item in enumerate(particles.get("final", []))
            if isinstance(item, Mapping)
        ],
    }
    short_distance_sources: Dict[str, Dict[str, object]] = {}
    for sector in sectors:
        source = sector.get("short_distance_source")
        if not isinstance(source, Mapping):
            raise ValueError(
                "ordered flavor sector lost its short-distance authority"
            )
        fingerprint = str(source.get("fingerprint", ""))
        previous = short_distance_sources.get(fingerprint)
        if (
            previous is not None
            and _canonical_json(previous) != _canonical_json(source)
        ):
            raise ValueError(
                "one short-distance source fingerprint has inconsistent "
                "component authorization data"
            )
        short_distance_sources[fingerprint] = copy.deepcopy(dict(source))
    payload: Dict[str, object] = {
        "schema": MODULE9_TEMPLATE_SCHEMA,
        "status": "pending_user_review",
        "authoritative_spec_fingerprint": (
            authoritative_spec_fingerprint or _fingerprint(spec)
        ),
        "ordered_spec_fingerprint": _fingerprint(spec),
        "ordered_slots": ordered_slots,
        "permutation_groups": groups,
        "physical_identical_groups": physical_groups,
        "component_registry_fingerprints": {
            key: str(value.get("fingerprint", ""))
            for key, value in sorted(
                particles["component_registry"].get("entries", {}).items()
            )
            if isinstance(value, Mapping)
        },
        "component_rows": component_rows,
        "sectors": sectors,
        "short_distance_sources": short_distance_sources,
        "short_distance_sources_explicit": True,
        "component_identity_catalog": _component_identity_catalog(
            particles
        ),
        "declared_operator_source_domain": copy.deepcopy(
            pipeline.get("declared_operator_source_domain", {})
        ),
        "integrated_private_stage_certificate_digest": copy.deepcopy(
            pipeline.get("integrated_private_stage_certificate_digest", {})
        ),
        "kpw_permutation_commutation": {},
    }
    payload["kpw_permutation_commutation"] = (
        _validate_kpw_permutation_commutation(payload)
    )
    payload["fingerprint"] = _fingerprint(
        {key: value for key, value in payload.items() if key != "fingerprint"}
    )
    return payload


_CENSUS_FLAVORS = ("u", "d", "s", "c", "b")
_CENSUS_CONSERVED_QUANTUM_NUMBERS = (
    "electric_charge",
    "baryon_number",
    "lepton_number",
)


def _component_identity_catalog(
    particles: Mapping[str, object],
) -> Dict[str, object]:
    """Bind every external tensor component to canonical registry metadata."""

    registry = particles.get("component_registry")
    if not isinstance(registry, Mapping):
        raise ValueError("Module 0 component registry is missing")
    entries = _component_registry_entries(registry)
    raw_bindings = registry.get("bindings", [])
    if not isinstance(raw_bindings, list):
        raise ValueError("component registry bindings are missing")
    bindings = {
        (str(row.get("stage", "")), str(row.get("particle_id", ""))): row
        for row in raw_bindings
        if isinstance(row, Mapping)
    }
    tensor_catalog: Dict[str, object] = {}
    for stage, rows, prefix in (
        ("initial", particles.get("initial", []), "I:"),
        ("final", particles.get("final", []), "F:"),
    ):
        if not isinstance(rows, list):
            raise ValueError(f"normalized {stage} particles are malformed")
        for particle in rows:
            if not isinstance(particle, Mapping):
                raise ValueError(f"normalized {stage} particle is malformed")
            particle_id = str(particle.get("id", ""))
            binding = bindings.get((stage, particle_id))
            if not isinstance(binding, Mapping):
                raise ValueError(
                    f"component registry binding {(stage, particle_id)!r} is missing"
                )
            registry_key = str(binding.get("registry_key", ""))
            entry = entries.get(registry_key)
            if not isinstance(entry, Mapping):
                raise ValueError(
                    f"component registry binding {(stage, particle_id)!r} is stale"
                )
            component_rows: Dict[str, object] = {}
            for component in entry.get("components", []):
                if not isinstance(component, Mapping):
                    continue
                component_id = str(component.get("component_id", ""))
                identity = component.get("canonical_identity")
                if not isinstance(identity, Mapping):
                    raise ValueError(
                        f"registry component {component_id!r} has no canonical identity"
                    )
                net_flavor = identity["net_flavor"]
                component_rows[component_id] = {
                    "canonical_component_id": str(
                        identity["canonical_component_id"]
                    ),
                    "particle_or_antiparticle": str(
                        identity["particle_assignment"]
                    ),
                    "quantum_numbers": {
                        "electric_charge": identity["charge"],
                        "baryon_number": identity["baryon_number"],
                        "lepton_number": 0,
                        "strangeness": identity["strangeness"],
                        "charm": identity["charm"],
                        "bottom": identity["bottomness"],
                    },
                    "flavor_vector": {
                        flavor: net_flavor[flavor]
                        for flavor in _CENSUS_FLAVORS
                    },
                    "metadata_complete": True,
                }
            tensor_catalog[prefix + particle_id] = {
                "stage": stage,
                "particle_id": particle_id,
                "multiplet": str(particle.get("multiplet", "")),
                "registry_key": registry_key,
                "registry_fingerprint": str(binding.get("fingerprint", "")),
                "components": component_rows,
            }
    payload: Dict[str, object] = {
        "schema": "su3-module9-component-identity-catalog",
        "registry_bundle_fingerprint": str(registry.get("fingerprint", "")),
        "metadata_complete": True,
        "tensors": tensor_catalog,
    }
    payload["fingerprint"] = _fingerprint(payload)
    return payload


def _declared_operator_source_domain(
    records: Sequence[Mapping[str, object]],
) -> Dict[str, object]:
    """Reduce Q1--Q10 records to their exact additive flavor-change domain."""

    deltas: Dict[str, Dict[str, object]] = {}
    record_refs = []
    for record in sorted(records, key=lambda row: str(row.get("id", ""))):
        record_id = str(record.get("id", ""))
        record_fingerprint = str(record.get("record_fingerprint", ""))
        fields = record.get("fields", [])
        domains = record.get("flavor_domains", {})
        if not record_id or not isinstance(fields, list) or not isinstance(
            domains, Mapping
        ):
            raise ValueError("compiled operator source-domain record is malformed")
        labels = sorted(map(str, domains))
        assignment_space = product(
            *[
                [str(value) for value in domains[label]]
                for label in labels
            ]
        ) if labels else [()]
        record_delta_ids = set()
        for values in assignment_space:
            assignment = dict(zip(labels, values))
            vector: Dict[str, int] = {flavor: 0 for flavor in _CENSUS_FLAVORS}
            unresolved: Dict[str, int] = {}
            for field in fields:
                if not isinstance(field, Mapping):
                    raise ValueError("compiled operator field is malformed")
                raw_flavor = str(field.get("flavor", ""))
                flavor = assignment.get(raw_flavor, raw_flavor)
                role = str(field.get("role", ""))
                barred = bool(field.get("barred"))
                endpoint = field.get("su3_endpoint", {})
                if role == "active_heavy":
                    sign = 1 if barred else -1
                elif not endpoint and role in {
                    "produced_quark",
                    "produced_antiquark",
                }:
                    # A heavy (c, b) produced field is an SU(3)_F singlet and
                    # carries no su3_endpoint.  Its sign follows the field role.
                    sign = 1 if role == "produced_quark" else -1
                    if barred != (sign > 0):
                        raise ValueError(
                            "compiled heavy produced field contradicts its role"
                        )
                elif not endpoint and role in {
                    "summed_pair_quark",
                    "summed_pair_antiquark",
                }:
                    # A summed heavy penguin pair (c cbar or b bbar) is flavor
                    # neutral.
                    continue
                elif isinstance(endpoint, Mapping):
                    physical_role = str(endpoint.get("physical_role", ""))
                    if physical_role == "produced_quark":
                        sign = 1
                    elif physical_role == "produced_antiquark":
                        sign = -1
                    else:
                        raise ValueError(
                            "compiled operator endpoint has no physical role"
                        )
                else:
                    continue
                target = vector if flavor in vector else unresolved
                target[flavor] = int(target.get(flavor, 0)) + sign
            if any(value for value in unresolved.values()):
                raise ValueError(
                    "compiled operator source domain has an unresolved net flavor"
                )
            delta = {key: int(vector[key]) for key in _CENSUS_FLAVORS}
            delta_id = _fingerprint(delta)
            deltas.setdefault(delta_id, delta)
            record_delta_ids.add(delta_id)
        record_refs.append(
            {
                "operator_record_id": record_id,
                "operator_record_fingerprint": record_fingerprint,
                "delta_flavor_ids": sorted(record_delta_ids),
            }
        )
    payload: Dict[str, object] = {
        "schema": "su3-module9-declared-operator-source-domain",
        "operator_record_refs": record_refs,
        "delta_flavor_vectors": {
            key: deltas[key] for key in sorted(deltas)
        },
    }
    payload["fingerprint"] = _fingerprint(payload)
    return payload


def _integrated_private_stage_certificate_digest(
    pipeline: Mapping[str, object],
    module7: Mapping[str, object],
) -> Dict[str, object]:
    """Expose only scalar certificates from private Modules 0--7."""

    def case_rows(raw_cases: object, *, module: str) -> List[Dict[str, object]]:
        if not isinstance(raw_cases, list):
            return []
        rows = []
        for case in raw_cases:
            if not isinstance(case, Mapping):
                continue
            finite = case.get("finite_field_validation", {})
            if not isinstance(finite, Mapping):
                finite = {}
            rows.append(
                {
                    "case_ref": _fingerprint(
                        {
                            "operator_source": case.get("operator_source"),
                            "hamiltonian_irrep": case.get("hamiltonian_irrep"),
                            "label": case.get("label"),
                        }
                    ),
                    "module": module,
                    "lr_singlet_multiplicity": case.get(
                        "singlet_multiplicity_before_identical_projection"
                    ),
                    "rank": case.get(
                        "independent_rank",
                        case.get("full_graph_orientation_rank"),
                    ),
                    "nullity": case.get("nullity"),
                    "prime_stability": finite.get(
                        "stable",
                        finite.get("all_primes_agree"),
                    ),
                    "prime_count": len(finite.get("evaluations", []))
                    if isinstance(finite.get("evaluations"), list)
                    else None,
                    "status": str(case.get("status", "")),
                }
            )
        return sorted(rows, key=lambda row: str(row["case_ref"]))

    comparison_rows = []
    for case in pipeline.get("module6_comparison_cases", []):
        if not isinstance(case, Mapping):
            continue
        comparison = case.get("comparison", {})
        cases = comparison.get("cases", []) if isinstance(comparison, Mapping) else []
        comparison_rows.append(
            {
                "case_ref": _fingerprint({"label": case.get("label")}),
                "comparison_count": len(cases) if isinstance(cases, list) else 0,
                "containment_passed": all(
                    item.get("containment_audit_passed") is True
                    for item in cases
                    if isinstance(item, Mapping)
                ),
                "equivalence_passed": all(
                    item.get("equivalent") is True
                    for item in cases
                    if isinstance(item, Mapping)
                ),
            }
        )
    module7_rows = []
    for case in module7.get("structural_cases", []):
        if not isinstance(case, Mapping):
            continue
        equivalence = case.get("equivalence", {})
        module7_rows.append(
            {
                "case_ref": _fingerprint(
                    {
                        "source": case.get("representative_source"),
                        "sector": case.get("hamiltonian_sector"),
                    }
                ),
                "kpw_sector_status": str(case.get("status", "")),
                "equivalence_passed": equivalence.get("passed")
                if isinstance(equivalence, Mapping)
                else None,
            }
        )
    graph = pipeline.get("graph_ast", {})
    graph_authority = pipeline.get("graph_authority", {})
    raw_module4 = pipeline.get("private_stage_statuses", {}).get("module4", {})
    if not isinstance(raw_module4, Mapping):
        raise ValueError("Module 4 private-stage status is malformed")
    if dict(raw_module4) == {
        "renderer_status": "not_requested",
        "layout_certificate": None,
    }:
        module4_digest: Dict[str, object] = dict(raw_module4)
    else:
        layout_certificate = raw_module4.get("layout_certificate")
        if not isinstance(layout_certificate, Mapping):
            raise ValueError("formal Module 4 lost its layout certificate")
        module4_digest = {
            "schema": MODULE4_RENDERER_CERTIFICATE_SCHEMA,
            "renderer_status": str(raw_module4.get("renderer_status", "")),
            "graph_authority_fingerprint": _fingerprint(
                dict(graph_authority)
            ),
            "graph_fingerprint": str(
                graph_authority.get("graph_fingerprint", "")
            ),
            "tikz_source_fingerprint": str(
                raw_module4.get("tikz_source_fingerprint", "")
            ),
            "layout_report_fingerprint": str(
                layout_certificate.get("fingerprint", "")
            ),
            "automatic_checks_passed": bool(
                layout_certificate.get("automatic_checks_passed")
            ),
            "panel_count": len(layout_certificate.get("panels", [])),
            "layout_unresolved_topology_count": len(
                layout_certificate.get("layout_unresolved_topologies", [])
            ),
        }
        module4_digest["fingerprint"] = _fingerprint(module4_digest)
    payload: Dict[str, object] = {
        "schema": MODULE9_PRIVATE_STAGE_DIGEST_SCHEMA,
        "input_fingerprints": {
            "operator_report": _fingerprint(
                pipeline.get("operator_report", {})
            ),
            "hamiltonian_projector_report": _fingerprint(
                pipeline.get("hamiltonian_projector_report", {})
            ),
        },
        "enumeration_counts": {
            "graph_panel_count": len(graph.get("panels", []))
            if isinstance(graph, Mapping)
            and isinstance(graph.get("panels"), list)
            else None,
            "module2_case_count": len(pipeline.get("module2_ira_cases", [])),
            "module5_case_count": len(pipeline.get("module5_tda_cases", [])),
            "module6_case_count": len(
                pipeline.get("module6_comparison_cases", [])
            ),
            "module7_case_count": len(module7.get("structural_cases", [])),
        },
        "module2_certificates": case_rows(
            pipeline.get("module2_ira_cases", []), module="module2"
        ),
        "module5_certificates": case_rows(
            pipeline.get("module5_tda_cases", []), module="module5"
        ),
        "module6_certificates": sorted(
            comparison_rows, key=lambda row: str(row["case_ref"])
        ),
        "module7_certificates": sorted(
            module7_rows, key=lambda row: str(row["case_ref"])
        ),
        "module4": module4_digest,
        "authority_fingerprints": {
            "graph_authority": _fingerprint(dict(graph_authority))
            if isinstance(graph_authority, Mapping)
            else "",
            "module7_source_projection": _fingerprint(
                module7.get("source_specific_projection_audit", {})
            ),
        },
        "typed_summary_status": {
            "pipeline": str(pipeline.get("status", "")),
            "module7": str(module7.get("status", "")),
        },
    }
    payload["fingerprint"] = _fingerprint(payload)
    return payload


def _run_ordered_modules_0_7_core(
    ordered_spec: Mapping[str, object],
    *,
    permutation_groups: Sequence[Mapping[str, object]],
    physical_identical_groups: Sequence[Mapping[str, object]],
    authoritative_spec_fingerprint: str,
    jobs: int,
    run_kind: str,
    parallel_work_dir: Path | None,
    prepared_input: Mapping[str, object] | None = None,
    module8_handoff: Mapping[str, object],
    module8_run: object,
    theory_choices: Mapping[str, object],
) -> Dict[str, object]:
    """Run one ordered Modules 0--7 realization without entering Module 9."""

    pipeline = _run_pipeline(
        ordered_spec,
        jobs=jobs,
        run_kind=run_kind,
        parallel_work_dir=parallel_work_dir if jobs > 1 else None,
        prepared_input=prepared_input,
        theory_choices=theory_choices,
    )
    module7 = _run_module7(
        {
            "graph": pipeline["graph_ast"],
            "graph_authority": pipeline["graph_authority"],
            "module6_cases": pipeline["module6_comparison_cases"],
            "records": pipeline["operator_report"]["operator_records"],
            "module8_handoff": module8_handoff,
        },
        jobs=jobs,
        parallel_work_dir=parallel_work_dir if jobs > 1 else None,
    )
    records = pipeline.get("operator_report", {}).get("operator_records", [])
    if not isinstance(records, list) or any(
        not isinstance(record, Mapping) for record in records
    ):
        raise ValueError("Modules 0--7 lost the compiled operator source domain")
    source_domain = _declared_operator_source_domain(records)
    private_digest = _integrated_private_stage_certificate_digest(
        pipeline, module7
    )
    narrow_pipeline = {
        "status": pipeline.get("status"),
        "graph_ast": {
            "particles": pipeline.get("graph_ast", {}).get("particles", {})
        },
        "module2_ira_cases": pipeline.get("module2_ira_cases", []),
        "hamiltonian_projector_report": pipeline.get(
            "hamiltonian_projector_report", {}
        ),
        "declared_operator_source_domain": source_domain,
        "integrated_private_stage_certificate_digest": private_digest,
    }
    narrow_module7 = {
        "status": module7.get("status"),
        "structural_cases": module7.get("structural_cases", []),
    }
    ordered_template = _build_ordered_flavor_template(
        ordered_spec,
        narrow_pipeline,
        narrow_module7,
        permutation_groups=permutation_groups,
        physical_identical_groups=physical_identical_groups,
        authoritative_spec_fingerprint=authoritative_spec_fingerprint,
    )
    from post_kpw_physical_basis import tda_basis_report, complete_source_parameter_basis
    tda_template = _build_ordered_flavor_template(
        ordered_spec, narrow_pipeline, tda_basis_report(narrow_module7),
        permutation_groups=permutation_groups, physical_identical_groups=physical_identical_groups,
        authoritative_spec_fingerprint=authoritative_spec_fingerprint)
    return {"ordered_template": ordered_template, "prepared_expansion": complete_source_parameter_basis(
        ordered_template, tda_template, module8_handoff, module8_run, active_heavy=next(
            field["flavor"] for record in records for field in record["fields"]
            if field["role"] == "active_heavy"), theory_choices=theory_choices)}


_KPW_POLICY_ID = "graph_local_deletion_predicate"
_KPW_SUPPORT_KEYS = {
    "case_group_fingerprint",
    "kpw_application_mode",
    "kpw_color_rule",
    "hamiltonian_pair_projector",
    "local_graph_audit",
    "local_ira_audit",
    "rank_checks",
    "fingerprint",
}
_KPW_GRAPH_AUDIT_KEYS = {
    "panel_count_before_kpw",
    "removed_panel_count",
    "removed_panels",
}
_KPW_REMOVED_PANEL_AGGREGATE_KEYS = {
    "panel",
    "graph_panel_id",
    "compatible_orientations_before_kpw",
    "compatible_orientations_after_kpw",
    "removed",
    "reasons",
    "orientation_audits",
}
_KPW_ORIENTATION_AUDIT_KEYS = {
    "panel",
    "graph_panel_id",
    "algebraic_orbit",
    "fock_slot_incidence_certificate",
    "hamiltonian_pair_projector",
    "operator_color_symmetry",
    "hamiltonian_pair_line_partners",
    "incoming_light_line_partner",
    "incoming_pair_initial_baryon",
    "weak_pair_final_baryon_incidences",
    "weak_pair_final_baryons",
    "initial_spectator_audits",
    "weak_pair_enters_same_baryon",
    "spectator_pair_symmetry_mismatch",
    "removed",
    "reasons",
}
_KPW_ORIENTATION_PREDICATE_FIELDS = [
    "hamiltonian_pair_projector",
    "operator_color_symmetry",
    "fock_slot_incidence_certificate",
    "incoming_pair_initial_baryon",
    "weak_pair_final_baryon_incidences",
    "weak_pair_final_baryons",
    "initial_spectator_audits",
    "weak_pair_enters_same_baryon",
    "spectator_pair_symmetry_mismatch",
    "removed",
    "reasons",
]
_KPW_REMOVED_PANEL_PREDICATE_FIELDS = [
    "panel",
    "graph_panel_id",
    "compatible_orientations_before_kpw",
    "compatible_orientations_after_kpw",
    "removed",
    "reasons",
    "orientation_predicates",
]


def _kpw_predicate_projection(
    support: Mapping[str, object],
) -> Dict[str, object]:
    """Extract the closed data read by the graph-local KPW predicate."""

    _unknown_keys(
        support, _KPW_SUPPORT_KEYS, "Module 9 graph-local KPW support"
    )
    audit = support.get("local_graph_audit")
    if not isinstance(audit, Mapping):
        raise ValueError("graph-local KPW audit is missing")
    _unknown_keys(
        audit, _KPW_GRAPH_AUDIT_KEYS, "Module 9 graph-local KPW audit"
    )
    panels = audit.get("removed_panels")
    before_count = audit.get("panel_count_before_kpw")
    removed_count = audit.get("removed_panel_count")
    if (
        isinstance(before_count, bool)
        or not isinstance(before_count, int)
        or before_count < 0
        or isinstance(removed_count, bool)
        or not isinstance(removed_count, int)
        or removed_count < 0
        or removed_count > before_count
        or not isinstance(panels, list)
        or len(panels) != removed_count
    ):
        raise ValueError("graph-local KPW audit counts are malformed")
    predicate_rows = []
    for panel in panels:
        if not isinstance(panel, Mapping):
            raise ValueError("graph-local KPW removed-panel row is malformed")
        _unknown_keys(
            panel,
            _KPW_REMOVED_PANEL_AGGREGATE_KEYS,
            "Module 9 graph-local KPW removed-panel row",
        )
        if set(panel) != _KPW_REMOVED_PANEL_AGGREGATE_KEYS:
            raise ValueError(
                "graph-local KPW removed-panel aggregate fields are incomplete"
            )
        compatible_before = panel.get(
            "compatible_orientations_before_kpw"
        )
        compatible_after = panel.get(
            "compatible_orientations_after_kpw"
        )
        reasons = panel.get("reasons")
        orientation_audits = panel.get("orientation_audits")
        if (
            isinstance(compatible_before, bool)
            or not isinstance(compatible_before, int)
            or compatible_before <= 0
            or isinstance(compatible_after, bool)
            or not isinstance(compatible_after, int)
            or compatible_after != 0
            or panel.get("removed") is not True
            or not isinstance(reasons, list)
            or any(not isinstance(reason, str) for reason in reasons)
            or not isinstance(orientation_audits, list)
            or len(orientation_audits) != compatible_before
        ):
            raise ValueError(
                "graph-local KPW removed-panel aggregate is malformed"
            )
        orientation_predicates = []
        orientation_reason_union = set()
        for orientation in orientation_audits:
            if not isinstance(orientation, Mapping):
                raise ValueError(
                    "graph-local KPW orientation audit is malformed"
                )
            _unknown_keys(
                orientation,
                _KPW_ORIENTATION_AUDIT_KEYS,
                "Module 9 graph-local KPW orientation audit",
            )
            orientation_reasons = orientation.get("reasons")
            if (
                set(orientation) != _KPW_ORIENTATION_AUDIT_KEYS
                or orientation.get("panel") != panel.get("panel")
                or orientation.get("graph_panel_id")
                != panel.get("graph_panel_id")
                or orientation.get("removed") is not True
                or not isinstance(orientation_reasons, list)
                or any(
                    not isinstance(reason, str)
                    for reason in orientation_reasons
                )
            ):
                raise ValueError(
                    "graph-local KPW orientation audit is malformed"
                )
            orientation_reason_union.update(orientation_reasons)
            orientation_predicates.append(
                {
                    key: copy.deepcopy(orientation[key])
                    for key in _KPW_ORIENTATION_PREDICATE_FIELDS
                }
            )
        if reasons != sorted(orientation_reason_union):
            raise ValueError(
                "graph-local KPW removed-panel reasons are stale"
            )
        predicate = {
            "panel": copy.deepcopy(panel["panel"]),
            "graph_panel_id": copy.deepcopy(panel["graph_panel_id"]),
            "compatible_orientations_before_kpw": compatible_before,
            "compatible_orientations_after_kpw": compatible_after,
            "removed": True,
            "reasons": copy.deepcopy(reasons),
            "orientation_predicates": orientation_predicates,
        }
        predicate_rows.append(predicate)
    return {
        "policy_id": _KPW_POLICY_ID,
        "case_group_fingerprint": str(
            support.get("case_group_fingerprint", "")
        ),
        "kpw_application_mode": str(
            support.get("kpw_application_mode", "")
        ),
        "panel_count_before_kpw": before_count,
        "removed_panel_count": removed_count,
        "removed_panel_predicates": predicate_rows,
    }


def _relabel_kpw_projection(
    value: object,
    particle_relabeling: Mapping[str, str],
) -> object:
    if isinstance(value, Mapping):
        return {
            str(key): _relabel_kpw_projection(item, particle_relabeling)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [
            _relabel_kpw_projection(item, particle_relabeling)
            for item in value
        ]
    if isinstance(value, tuple):
        return [
            _relabel_kpw_projection(item, particle_relabeling)
            for item in value
        ]
    if isinstance(value, str):
        return particle_relabeling.get(value, value)
    return copy.deepcopy(value)


def _canonical_identical_kpw_projection(
    value: object,
    statistics_rows: Sequence[Mapping[str, object]],
) -> object:
    canonical_ids = {}
    for row in statistics_rows:
        group_id = str(row.get("group_id", ""))
        for member in row.get("member_particle_ids", []):
            canonical_ids[str(member)] = f"@exchangeable_slot_group:{group_id}"
    return _relabel_kpw_projection(value, canonical_ids)


def _adjacent_generator_rows(
    *,
    group_id: str,
    members: Sequence[str],
    positions: Sequence[int],
    final_count: int,
) -> List[Dict[str, object]]:
    generators = []
    for adjacent_index in range(len(members) - 1):
        left_position = int(positions[adjacent_index])
        right_position = int(positions[adjacent_index + 1])
        slot_permutation = list(range(final_count))
        slot_permutation[left_position] = right_position
        slot_permutation[right_position] = left_position
        generators.append(
            {
                "generator_id": (
                    f"{group_id}:adjacent:{adjacent_index}:"
                    f"{adjacent_index + 1}"
                ),
                "group_id": group_id,
                "adjacent_pair_index": adjacent_index,
                "member_particle_ids": [
                    str(members[adjacent_index]),
                    str(members[adjacent_index + 1]),
                ],
                "member_final_positions": [
                    left_position,
                    right_position,
                ],
                "slot_permutation": slot_permutation,
            }
        )
    return generators


def _generator_covariance_proof(
    generator: Mapping[str, object],
    support_row: Mapping[str, object],
    statistics_rows: Sequence[Mapping[str, object]],
) -> Dict[str, object]:
    members = list(map(str, generator.get("member_particle_ids", [])))
    if len(members) != 2:
        raise ValueError("KPW adjacent generator has the wrong support")
    relabeling = {members[0]: members[1], members[1]: members[0]}
    projection = support_row.get("predicate_invariants")
    before = _canonical_identical_kpw_projection(
        projection, statistics_rows
    )
    after = _canonical_identical_kpw_projection(
        _relabel_kpw_projection(projection, relabeling),
        statistics_rows,
    )
    before_fingerprint = _fingerprint(before)
    after_fingerprint = _fingerprint(after)
    panel_predicates = (
        projection.get("removed_panel_predicates")
        if isinstance(projection, Mapping)
        else None
    )
    if not isinstance(panel_predicates, list):
        raise ValueError("KPW removed-panel predicates are malformed")
    orientation_proofs = []
    for panel_index, panel_predicate in enumerate(panel_predicates):
        orientations = (
            panel_predicate.get("orientation_predicates")
            if isinstance(panel_predicate, Mapping)
            else None
        )
        if not isinstance(orientations, list):
            raise ValueError("KPW orientation predicates are malformed")
        for orientation_index, orientation in enumerate(orientations):
            orientation_before = _canonical_identical_kpw_projection(
                orientation, statistics_rows
            )
            orientation_after = _canonical_identical_kpw_projection(
                _relabel_kpw_projection(orientation, relabeling),
                statistics_rows,
            )
            orientation_before_fingerprint = _fingerprint(
                orientation_before
            )
            orientation_after_fingerprint = _fingerprint(
                orientation_after
            )
            orientation_proofs.append(
                {
                    "removed_panel_predicate_index": panel_index,
                    "orientation_predicate_index": orientation_index,
                    "canonical_before_fingerprint": (
                        orientation_before_fingerprint
                    ),
                    "canonical_after_relabeling_fingerprint": (
                        orientation_after_fingerprint
                    ),
                    "covariant": (
                        orientation_before_fingerprint
                        == orientation_after_fingerprint
                    ),
                }
            )
    orientation_covariant = all(
        proof["covariant"] is True for proof in orientation_proofs
    )
    return {
        **copy.deepcopy(dict(generator)),
        "source_sector_fingerprint": str(
            support_row.get("source_sector_fingerprint", "")
        ),
        "kpw_support_fingerprint": str(
            support_row.get("kpw_support_fingerprint", "")
        ),
        "kpw_policy_id": _KPW_POLICY_ID,
        "predicate_invariants_fingerprint": str(
            support_row.get("predicate_invariants_fingerprint", "")
        ),
        "canonical_before_fingerprint": before_fingerprint,
        "canonical_after_relabeling_fingerprint": after_fingerprint,
        "removed_panel_predicate_count": len(panel_predicates),
        "orientation_predicate_count": len(orientation_proofs),
        "orientation_predicate_covariance_proofs": orientation_proofs,
        "covariant": (
            before_fingerprint == after_fingerprint
            and orientation_covariant
        ),
    }


def _validate_kpw_permutation_commutation(
    template: Mapping[str, object],
) -> Dict[str, object]:
    """Certify one typed equivariant KPW/external-relabeling action."""

    rows = template.get("component_rows", {})
    final_slots = template.get("ordered_slots", {}).get("final", [])
    groups = [
        group
        for group in template.get("permutation_groups", [])
        if isinstance(group, Mapping)
    ]
    if not isinstance(rows, Mapping) or not isinstance(final_slots, list):
        raise ValueError("ordered slot/component authority is missing")
    by_id = {
        str(item.get("particle_id", "")): item
        for item in final_slots
        if isinstance(item, Mapping)
    }
    by_position = {
        int(item.get("position", -1)): item
        for item in final_slots
        if isinstance(item, Mapping)
    }
    failures = []
    statistics_rows = []
    generator_rows = []
    for group in groups:
        group_id = str(group.get("group_id", ""))
        members = [
            str(item)
            for item in group.get("member_particle_ids", [])
        ]
        positions = [
            int(item)
            for item in group.get("member_final_positions", [])
        ]
        signatures = []
        bindings = []
        aligned = (
            len(members) == len(positions)
            and len(members) >= 2
            and len(set(members)) == len(members)
            and len(set(positions)) == len(positions)
        )
        for member, position in zip(members, positions):
            slot = by_id.get(member)
            aligned = (
                aligned
                and slot is not None
                and by_position.get(position) is slot
            )
            if slot is None:
                continue
            tensor_name = str(slot.get("tensor_name", ""))
            component_signature = [
                (
                    str(item.get("component_id", "")),
                    tuple(item.get("indices", [])),
                    _canonical_json(item.get("coefficient")),
                )
                for item in rows.get(tensor_name, [])
                if isinstance(item, Mapping)
            ]
            signatures.append(
                (
                    str(slot.get("multiplet", "")),
                    component_signature,
                )
            )
            bindings.append(
                {
                    "position": position,
                    "particle_id": member,
                    "tensor_name": tensor_name,
                }
            )
        uniform_components = (
            len(signatures) == len(members)
            and bool(signatures)
            and bool(signatures[0][1])
            and all(
                signature == signatures[0]
                for signature in signatures[1:]
            )
        )
        permutation_rows = _group_permutations([group])
        complete_bijection = (
            aligned
            and len(permutation_rows) == factorial(len(positions))
            and all(
                set(mapping) == set(positions)
                and set(mapping.values()) == set(positions)
                for mapping, _sign, _labels in permutation_rows
            )
        )
        if not group_id:
            failures.append("an identical-particle group has no ID")
        if not aligned:
            failures.append(
                f"group {group_id!r} is not aligned with ordered final slots"
            )
        if not uniform_components:
            failures.append(
                f"group {group_id!r} has nonuniform component dictionaries"
            )
        if not complete_bijection:
            failures.append(
                f"group {group_id!r} is not a complete slot bijection action"
            )
        statistics = str(group.get("statistics", ""))
        exchange_sign = int(group.get("exchange_sign", 0))
        if statistics not in {"boson", "fermion"} or exchange_sign not in {
            -1,
            1,
        }:
            failures.append(
                f"group {group_id!r} has a malformed statistics action"
            )
        binding_fingerprint = _fingerprint(bindings)
        statistics_rows.append(
            {
                "group_id": group_id,
                "member_particle_ids": members,
                "member_final_positions": positions,
                "statistics": statistics,
                "exchange_sign": exchange_sign,
                "slot_tensor_binding_fingerprint": binding_fingerprint,
                "complete_permutation_count": len(permutation_rows),
            }
        )
        generator_rows.extend(
            _adjacent_generator_rows(
                group_id=group_id,
                members=members,
                positions=positions,
                final_count=len(final_slots),
            )
        )
    support_rows = []
    for sector in template.get("sectors", []):
        if not isinstance(sector, Mapping):
            continue
        support = sector.get("kpw_support")
        if not isinstance(support, Mapping):
            failures.append("a source sector lost graph-local KPW support")
            continue
        try:
            predicate_invariants = _kpw_predicate_projection(support)
        except ValueError as exc:
            failures.append(str(exc))
            continue
        application_mode = str(
            support.get("kpw_application_mode", "")
        )
        case_group = str(
            support.get("case_group_fingerprint", "")
        )
        local_graph_audit = support.get("local_graph_audit")
        if (
            not application_mode
            or not case_group
            or not isinstance(local_graph_audit, Mapping)
        ):
            failures.append(
                "a source sector lost its current graph-local KPW policy"
            )
        support_rows.append(
            {
                "source_sector_fingerprint": str(
                    sector.get("source_sector_fingerprint", "")
                ),
                "kpw_support_fingerprint": str(
                    support.get("fingerprint", "")
                ),
                "kpw_application_mode": application_mode,
                "kpw_policy_id": _KPW_POLICY_ID,
                "predicate_invariants": predicate_invariants,
                "predicate_invariants_fingerprint": _fingerprint(
                    predicate_invariants
                ),
            }
        )
    if any(
        not row["source_sector_fingerprint"]
        or not row["kpw_support_fingerprint"]
        or not row["predicate_invariants_fingerprint"]
        for row in support_rows
    ):
        failures.append(
            "at least one source sector lost its KPW support/policy reference"
        )
    if len(
        {
            row["source_sector_fingerprint"]
            for row in support_rows
        }
    ) != len(support_rows):
        failures.append("source-sector KPW support references are duplicated")
    covariance_proofs = [
        _generator_covariance_proof(
            generator, support_row, statistics_rows
        )
        for generator in generator_rows
        for support_row in support_rows
    ]
    failures.extend(
        "KPW deletion predicate is not covariant under generator "
        + str(proof.get("generator_id", ""))
        for proof in covariance_proofs
        if proof.get("covariant") is not True
    )
    audit: Dict[str, object] = {
        "schema": MODULE9_KPW_PERMUTATION_CERTIFICATE_SCHEMA,
        "method": "typed_generator_covariance_proof",
        "generation_boundary": "ordered_post_kpw_flavor_template",
        "kpw_policy": {
            "schema": "su3-module9-kpw-policy-binding",
            "policy_id": _KPW_POLICY_ID,
            "predicate_fields": {
                "removed_panel_aggregate": list(
                    _KPW_REMOVED_PANEL_PREDICATE_FIELDS
                ),
                "orientation_predicate": list(
                    _KPW_ORIENTATION_PREDICATE_FIELDS
                ),
            },
        },
        "sector_policy_bindings": support_rows,
        "statistics_action_refs": statistics_rows,
        "final_slot_count": len(final_slots),
        "adjacent_generators": generator_rows,
        "generator_covariance_proofs": covariance_proofs,
        "checked_group_count": len(groups),
        "checked_source_sector_count": len(support_rows),
        "checked_generator_count": len(generator_rows),
        "failures": failures,
        "passed": not failures,
    }
    audit["fingerprint"] = _fingerprint(audit)
    if failures:
        raise ValueError(
            "KPW and identical-particle relabeling are incompatible: "
            + "; ".join(failures)
        )
    return audit


def _squarefree(value: int) -> Tuple[int, int]:
    if value < 0:
        raise ValueError("radical coefficients must be real")
    if value == 0:
        return 0, 1
    outside = 1
    inside = value
    divisor = 2
    while divisor * divisor <= inside:
        square = divisor * divisor
        while inside % square == 0:
            outside *= divisor
            inside //= square
        divisor += 1
    return outside, inside


@dataclass(frozen=True)
class RadicalExpr:
    terms: Tuple[Tuple[Fraction, Fraction], ...]

    @staticmethod
    def zero() -> "RadicalExpr":
        return RadicalExpr(())

    @staticmethod
    def rational(value: Fraction | int) -> "RadicalExpr":
        coefficient = Fraction(value)
        return RadicalExpr(()) if not coefficient else RadicalExpr(((Fraction(1), coefficient),))

    @staticmethod
    def radical(value: Fraction) -> "RadicalExpr":
        if value < 0:
            raise ValueError("negative real radicand is unsupported")
        if value == 0:
            return RadicalExpr.zero()
        num_out, num_in = _squarefree(value.numerator)
        den_out, den_in = _squarefree(value.denominator)
        coefficient = Fraction(num_out, den_out)
        radicand = Fraction(num_in, den_in)
        return RadicalExpr(((radicand, coefficient),))

    def _dict(self) -> Dict[Fraction, Fraction]:
        return {radicand: coefficient for radicand, coefficient in self.terms}

    @staticmethod
    def _from_dict(values: Mapping[Fraction, Fraction]) -> "RadicalExpr":
        return RadicalExpr(
            tuple(
                (radicand, coefficient)
                for radicand, coefficient in sorted(values.items())
                if coefficient
            )
        )

    def __add__(self, other: "RadicalExpr") -> "RadicalExpr":
        if not self.terms:
            return other
        if not other.terms:
            return self
        if self.terms[0][0] == 1 == other.terms[0][0] and (
            len(self.terms) == len(other.terms) == 1
        ):
            return RadicalExpr.rational(
                self.terms[0][1] + other.terms[0][1]
            )
        values = self._dict()
        for radicand, coefficient in other.terms:
            values[radicand] = values.get(radicand, Fraction(0)) + coefficient
        return self._from_dict(values)

    def __neg__(self) -> "RadicalExpr":
        return RadicalExpr(tuple((radicand, -coefficient) for radicand, coefficient in self.terms))

    def __sub__(self, other: "RadicalExpr") -> "RadicalExpr":
        return self + (-other)

    def __mul__(self, other: "RadicalExpr") -> "RadicalExpr":
        if not self.terms or not other.terms:
            return RadicalExpr.zero()
        if len(self.terms) == 1 and self.terms[0][0] == 1:
            scalar = self.terms[0][1]
            return RadicalExpr(
                tuple(
                    (radicand, scalar * coefficient)
                    for radicand, coefficient in other.terms
                )
            )
        if len(other.terms) == 1 and other.terms[0][0] == 1:
            scalar = other.terms[0][1]
            return RadicalExpr(
                tuple(
                    (radicand, scalar * coefficient)
                    for radicand, coefficient in self.terms
                )
            )
        values: Dict[Fraction, Fraction] = {}
        for left_rad, left_coefficient in self.terms:
            for right_rad, right_coefficient in other.terms:
                normalized = RadicalExpr.radical(left_rad * right_rad)
                for radicand, coefficient in normalized.terms:
                    values[radicand] = values.get(radicand, Fraction(0)) + (
                        left_coefficient * right_coefficient * coefficient
                    )
        return self._from_dict(values)

    def serialize(self) -> Dict[str, object]:
        return {
            "terms": [
                {
                    "coefficient": {
                        "numerator": coefficient.numerator,
                        "denominator": coefficient.denominator,
                    },
                    "radicand": {
                        "numerator": radicand.numerator,
                        "denominator": radicand.denominator,
                    },
                }
                for radicand, coefficient in self.terms
            ]
        }


def _fraction_from_string(value: str) -> Fraction:
    text = value.strip()
    if re.fullmatch(r"[+-]?\d+(?:/\d+)?", text) is None:
        raise ValueError(f"expected an exact rational scalar, got {value!r}")
    return Fraction(text)


def _exact_expr(value: object) -> RadicalExpr:
    if isinstance(value, bool):
        raise ValueError("boolean is not an exact scalar")
    if isinstance(value, int):
        return RadicalExpr.rational(value)
    if isinstance(value, str):
        return RadicalExpr.rational(_fraction_from_string(value))
    if not isinstance(value, Mapping):
        raise ValueError(f"malformed exact scalar AST: {value!r}")
    op = str(value.get("op", ""))
    if op == "rat":
        if set(value) != {"op", "numerator", "denominator"}:
            raise ValueError("rat AST is not current closed-schema")
        numerator = value["numerator"]
        denominator = value["denominator"]
        if (
            isinstance(numerator, bool)
            or not isinstance(numerator, int)
            or isinstance(denominator, bool)
            or not isinstance(denominator, int)
            or denominator == 0
        ):
            raise ValueError("rat AST requires integer numerator and denominator")
        return RadicalExpr.rational(Fraction(numerator, denominator))
    if op == "sqrt":
        if set(value) != {"op", "arg"}:
            raise ValueError("sqrt AST is not current closed-schema")
        child = _exact_expr(value["arg"])
        if len(child.terms) != 1 or child.terms[0][0] != 1:
            raise ValueError("sqrt AST requires one nonnegative rational")
        rational = child.terms[0][1]
        return RadicalExpr.radical(rational)
    if op == "neg":
        if set(value) != {"op", "arg"}:
            raise ValueError("neg AST is not current closed-schema")
        return -_exact_expr(value["arg"])
    if op in {"add", "mul"}:
        if set(value) != {"op", "args"}:
            raise ValueError(f"{op} AST is not current closed-schema")
        raw_items = value["args"]
        if not isinstance(raw_items, list) or not raw_items:
            raise ValueError(f"{op} AST requires a nonempty list")
        result = RadicalExpr.zero() if op == "add" else RadicalExpr.rational(1)
        for item in raw_items:
            result = (
                result + _exact_expr(item)
                if op == "add"
                else result * _exact_expr(item)
            )
        return result
    raise ValueError(f"unsupported exact scalar AST operation {op!r}")


def _epsilon_rows(rank: int = 3) -> List[Dict[str, object]]:
    if rank != 3:
        raise ValueError("only rank-three Levi-Civita tensors are supported")
    rows = []
    for values in permutations((1, 2, 3)):
        rows.append(
            {
                "component_id": "epsilon",
                "indices": list(values),
                "coefficient": {"op": "rat", "numerator": _permutation_parity(values), "denominator": 1},
            }
        )
    return rows


_PHYSICAL_SPURION = flavor_breaking_spurion()


def _spurion_rows() -> List[Dict[str, object]]:
    """Exact rows of the physical spurion S = diag(1, 1, -2)/sqrt(6)."""

    return [
        {
            "component_id": SPURION_TENSOR,
            "indices": list(component["indices"]),
            "coefficient": copy.deepcopy(component["coefficient"]),
        }
        for component in _PHYSICAL_SPURION["components"]
    ]


def _delta_rows() -> List[Dict[str, object]]:
    return [
        {
            "component_id": "delta",
            "indices": [index, index],
            "coefficient": {"op": "rat", "numerator": 1, "denominator": 1},
        }
        for index in (1, 2, 3)
    ]


def _levi_civita(indices: Sequence[int]) -> int:
    if len(indices) != 3 or len(set(indices)) != 3:
        return 0
    return _permutation_parity(indices)


def _raw_hamiltonian_embeddings(
    tensor_name: str,
    indices: Sequence[int],
) -> List[Tuple[str, List[int], Fraction]]:
    """Embed canonical trace irreps back into the raw contraction tensor.

    Modules 2--7 deliberately retain the raw Hamiltonian slots in their exact
    contraction AST.  Module 1 stores trace irreps in their canonical vector
    form, so physical substitution must apply the same exact reconstruction
    projectors before evaluating those ASTs.
    """

    if len(indices) != 1:
        return []
    component = int(indices[0])
    output: List[Tuple[str, List[int], Fraction]] = []
    if tensor_name in {"H(3_S)^i", "H(3_A)^i"}:
        symmetric = tensor_name == "H(3_S)^i"
        denominator = 4 if symmetric else 2
        for first, second, lower in product((1, 2, 3), repeat=3):
            numerator = int(lower == first and second == component)
            numerator += (
                int(lower == second and first == component)
                if symmetric
                else -int(lower == second and first == component)
            )
            if numerator:
                output.append(
                    (
                        f"raw_embedding:{tensor_name}",
                        [first, second, lower],
                        Fraction(numerator, denominator),
                    )
                )
        return output
    if tensor_name in {"H(bar3_S)_i", "H(bar3_A)_i"}:
        symmetric = tensor_name == "H(bar3_S)_i"
        denominator = 4 if symmetric else 2
        for upper, first, second in product((1, 2, 3), repeat=3):
            numerator = int(upper == first and second == component)
            numerator += (
                int(upper == second and first == component)
                if symmetric
                else -int(upper == second and first == component)
            )
            if numerator:
                output.append(
                    (
                        f"raw_embedding:{tensor_name}",
                        [upper, first, second],
                        Fraction(numerator, denominator),
                    )
                )
        return output
    if tensor_name == "H(3)^i":
        for first, second in product((1, 2, 3), repeat=2):
            coefficient = _levi_civita((first, second, component))
            if coefficient:
                output.append(
                    (
                        f"raw_embedding:{tensor_name}",
                        [first, second],
                        Fraction(coefficient),
                    )
                )
        return output
    if tensor_name == "H(bar3)_i":
        for first, second in product((1, 2, 3), repeat=2):
            coefficient = _levi_civita((first, second, component))
            if coefficient:
                output.append(
                    (
                        f"raw_embedding:{tensor_name}",
                        [first, second],
                        Fraction(coefficient),
                    )
                )
        return output
    return []


def _projected_hamiltonian_tables(
    projected: Mapping[str, object],
) -> Tuple[
    Dict[str, Dict[Tuple[Tuple[int, ...], str], Fraction]],
    Dict[str, Dict[str, object]],
]:
    tables: Dict[
        str, Dict[Tuple[Tuple[int, ...], str], Fraction]
    ] = {}
    short_distance_monomials: Dict[str, Dict[str, object]] = {}
    for tensor_name, entries in sorted(projected.items()):
        if not isinstance(entries, list):
            continue
        table = tables.setdefault(str(tensor_name), {})
        for entry in entries:
            if not isinstance(entry, Mapping):
                continue
            indices = entry.get("indices", [])
            value = str(entry.get("value", "")).strip()
            if (
                not isinstance(indices, list)
                or any(
                    isinstance(index, bool)
                    or not isinstance(index, int)
                    or index not in {1, 2, 3}
                    for index in indices
                )
                or not value
            ):
                raise ValueError("physical Hamiltonian component is malformed")
            raw_value_terms = entry.get("value_terms")
            if not isinstance(raw_value_terms, list) or not raw_value_terms:
                raise ValueError(
                    "physical Hamiltonian machine value_terms are required so "
                    "CKM/Wilson factors cannot be inferred from display text"
                )
            for raw_value_term in raw_value_terms:
                if not isinstance(raw_value_term, Mapping):
                    raise ValueError("physical Hamiltonian machine term is malformed")
                symbol = str(raw_value_term.get("symbol", "")).strip()
                coefficient = raw_value_term.get("coefficient")
                if not symbol or not isinstance(coefficient, Mapping):
                    raise ValueError("physical Hamiltonian machine term is malformed")
                monomial = raw_value_term.get("short_distance_monomial")
                if not isinstance(monomial, Mapping):
                    raise ValueError(
                        "physical Hamiltonian machine term lost its typed "
                        "CKM/Wilson monomial"
                    )
                if (
                    monomial.get("schema")
                    != MODULE1_SHORT_DISTANCE_MONOMIAL_SCHEMA
                ):
                    raise ValueError(
                        "physical Hamiltonian machine term has a stale "
                        "short-distance schema"
                    )
                if str(monomial.get("display", "")).strip() != symbol:
                    raise ValueError(
                        "typed CKM/Wilson monomial disagrees with its exact symbol"
                    )
                monomial_ast = monomial.get("monomial_ast")
                expected_ast = {
                    "op": "mul",
                    "factors": [
                        {
                            "kind": "ckm",
                            "expression": str(monomial.get("ckm", "")),
                        },
                        {
                            "kind": "wilson",
                            "expression": str(monomial.get("wilson", "")),
                        },
                    ],
                }
                if _canonical_json(monomial_ast) != _canonical_json(expected_ast):
                    raise ValueError(
                        "typed short-distance AST does not equal CKM times Wilson"
                    )
                previous_monomial = short_distance_monomials.get(symbol)
                if (
                    previous_monomial is not None
                    and _canonical_json(previous_monomial)
                    != _canonical_json(monomial)
                ):
                    raise ValueError(
                        "one physical Hamiltonian symbol has inconsistent "
                        "short-distance provenance"
                    )
                short_distance_monomials[symbol] = copy.deepcopy(dict(monomial))
                numerator = coefficient.get("numerator")
                denominator = coefficient.get("denominator")
                if (
                    isinstance(numerator, bool)
                    or not isinstance(numerator, int)
                    or isinstance(denominator, bool)
                    or not isinstance(denominator, int)
                    or denominator == 0
                ):
                    raise ValueError(
                        "physical Hamiltonian machine coefficient is malformed"
                    )
                key = (tuple(map(int, indices)), symbol)
                table[key] = table.get(key, Fraction(0)) + Fraction(
                    numerator, denominator
                )
    filtered_tables = {
        name: {
            key: coefficient
            for key, coefficient in table.items()
            if coefficient
        }
        for name, table in tables.items()
    }
    if not short_distance_monomials:
        raise ValueError("physical Hamiltonian has no typed short-distance monomial")
    return filtered_tables, short_distance_monomials


def _hamiltonian_rows(
    projected: Mapping[str, object],
    *,
    raw_shape: Mapping[str, object],
    projector: str,
    ast_shape: Mapping[str, object] | None = None,
    physical_multiplicity_mode: str = "",
    multiplicity_embedding: object = None,
) -> List[Dict[str, object]]:
    raw_upper, raw_lower = _shape_tuple(
        raw_shape, context="raw Hamiltonian variance signature"
    )
    raw_rank = raw_upper + raw_lower
    selected_upper, selected_lower = (
        _shape_tuple(
            ast_shape, context="Hamiltonian contraction-AST signature"
        )
        if ast_shape is not None
        else (raw_upper, raw_lower)
    )
    linked_embedding = (
        physical_multiplicity_mode == "linked_multiplicity_embedding"
    )
    linked_compact = linked_embedding and (selected_upper, selected_lower) != (raw_upper, raw_lower)
    if linked_embedding:
        if not isinstance(multiplicity_embedding, Mapping):
            raise ValueError(
                "linked compact Hamiltonian rows lost multiplicity provenance"
            )
    elif (selected_upper, selected_lower) != (raw_upper, raw_lower):
        raise ValueError(
            "only a linked physical multiplicity embedding may use a compact "
            "Hamiltonian AST shape"
        )
    projector = str(projector).strip()
    if not projector:
        raise ValueError("Hamiltonian projector is missing")
    tables, short_distance_monomials = _projected_hamiltonian_tables(
        projected
    )
    rows: List[Dict[str, object]] = []

    def emit(
        source_tensor: str,
        indices: Sequence[int],
        symbol: str,
        coefficient: Fraction,
    ) -> None:
        if len(indices) != selected_upper + selected_lower:
            raise ValueError(
                "Hamiltonian reconstruction produced the wrong AST rank"
            )
        if not coefficient:
            return
        rows.append(
            {
                "component_id": (
                    f"ast_u{selected_upper}_l{selected_lower}:"
                    f"{projector}:{source_tensor}:"
                    f"{','.join(map(str, indices))}:{symbol}"
                ),
                "indices": list(map(int, indices)),
                "upper_count": selected_upper,
                "lower_count": selected_lower,
                "projector": projector,
                "raw_tensor_id": (
                    f"H:u{raw_upper}:l{raw_lower}"
                ),
                "ast_tensor_id": (
                    f"H:u{selected_upper}:l{selected_lower}"
                ),
                "physical_multiplicity_mode": (
                    physical_multiplicity_mode
                ),
                "multiplicity_embedding": copy.deepcopy(
                    multiplicity_embedding
                ),
                "coefficient": {
                    "op": "rat",
                    "numerator": coefficient.numerator,
                    "denominator": coefficient.denominator,
                },
                "hamiltonian_tensor": source_tensor,
                "hamiltonian_value": symbol,
                "short_distance_monomial": copy.deepcopy(
                    short_distance_monomials[symbol]
                ),
            }
        )

    def vector_table(
        name: str,
    ) -> Dict[Tuple[Tuple[int, ...], str], Fraction]:
        table = tables.get(name)
        if table is None:
            raise ValueError(
                f"projected Hamiltonian table {name!r} is missing"
            )
        if any(len(indices) != 1 for indices, _symbol in table):
            raise ValueError(
                f"projected Hamiltonian table {name!r} is not a vector"
            )
        return table

    def fixed_triplet_table(
        symmetric_name: str,
        antisymmetric_name: str,
        *,
        kind: str,
    ) -> Dict[Tuple[Tuple[int, ...], str], Fraction]:
        symmetric = vector_table(symmetric_name)
        antisymmetric = vector_table(antisymmetric_name)
        output: Dict[Tuple[Tuple[int, ...], str], Fraction] = {}
        for key in set(symmetric) | set(antisymmetric):
            symmetric_value = symmetric.get(key, Fraction(0))
            antisymmetric_value = antisymmetric.get(key, Fraction(0))
            if kind == "qcd":
                canonical = symmetric_value / 2
                relation_passed = antisymmetric_value == -canonical
            elif kind == "ew":
                canonical = symmetric_value
                relation_passed = antisymmetric_value == canonical
            else:  # pragma: no cover - private caller is closed.
                raise ValueError("unknown fixed triplet embedding")
            if not relation_passed:
                raise ValueError(
                    f"{kind} triplet multiplicity components violate their "
                    "exact fixed embedding"
                )
            if canonical:
                output[key] = canonical
        if not output:
            raise ValueError("fixed triplet canonical component table is empty")
        return output

    if projector == "identity":
        candidate_names = [
            name
            for name, table in tables.items()
            if table and all(len(indices) == raw_rank for indices, _symbol in table)
        ]
        if len(candidate_names) != 1:
            raise ValueError(
                "identity Hamiltonian substitution requires exactly one "
                f"raw-shape component table, found {candidate_names}"
            )
        source_name = candidate_names[0]
        for (indices, symbol), coefficient in tables[source_name].items():
            emit(source_name, indices, symbol, coefficient)
    elif projector == "matrix_singlet":
        if (raw_upper, raw_lower) != (1, 1):
            raise ValueError("matrix singlet requires raw H^i_j")
        for (indices, symbol), coefficient in tables.get("H(1)", {}).items():
            if indices:
                raise ValueError("H(1)=Tr H must be a scalar component")
            for index in (1, 2, 3):
                emit("H(1)", [index, index], symbol, coefficient / 3)
    elif projector in {
        "triplet_s",
        "triplet_a",
        "bartriplet_s",
        "bartriplet_a",
        "two_upper_bar3",
        "two_lower_3",
    }:
        source_name = {
            "triplet_s": "H(3_S)^i",
            "triplet_a": "H(3_A)^i",
            "bartriplet_s": "H(bar3_S)_i",
            "bartriplet_a": "H(bar3_A)_i",
            "two_upper_bar3": "H(bar3)_i",
            "two_lower_3": "H(3)^i",
        }[projector]
        expected_shapes = {
            "triplet_s": (2, 1),
            "triplet_a": (2, 1),
            "bartriplet_s": (1, 2),
            "bartriplet_a": (1, 2),
            "two_upper_bar3": (2, 0),
            "two_lower_3": (0, 2),
        }
        if (raw_upper, raw_lower) != expected_shapes[projector]:
            raise ValueError(
                f"{projector} requires raw signature "
                f"{expected_shapes[projector]}"
            )
        for (indices, symbol), coefficient in vector_table(
            source_name
        ).items():
            for _embedding_name, raw_indices, factor in (
                _raw_hamiltonian_embeddings(source_name, indices)
            ):
                emit(source_name, raw_indices, symbol, coefficient * factor)
    elif projector in {
        "qcd_triplet",
        "ew_triplet",
        "barqcd_triplet",
        "barew_triplet",
    }:
        conjugate = projector.startswith("bar")
        kind = "qcd" if "qcd" in projector else "ew"
        symmetric_name = (
            "H(bar3_S)_i" if conjugate else "H(3_S)^i"
        )
        antisymmetric_name = (
            "H(bar3_A)_i" if conjugate else "H(3_A)^i"
        )
        canonical = fixed_triplet_table(
            symmetric_name, antisymmetric_name, kind=kind
        )
        expected_shape = (1, 2) if conjugate else (2, 1)
        if (raw_upper, raw_lower) != expected_shape:
            raise ValueError(
                f"{projector} requires raw signature {expected_shape}"
            )
        compact_shape = (0, 1) if conjugate else (1, 0)
        if linked_compact:
            if (selected_upper, selected_lower) != compact_shape:
                raise ValueError(
                    f"{projector} linked compact AST requires signature "
                    f"{compact_shape}"
                )
            for (indices, symbol), coefficient in canonical.items():
                emit(
                    f"canonical:{projector}",
                    indices,
                    symbol,
                    coefficient,
                )
        else:
            for (indices, symbol), coefficient in canonical.items():
                component = indices[0]
                for raw_indices in product((1, 2, 3), repeat=3):
                    if conjugate:
                        upper, first, second = raw_indices
                        delta_first = int(
                            upper == first and second == component
                        )
                        delta_second = int(
                            upper == second and first == component
                        )
                    else:
                        first, second, lower = raw_indices
                        delta_first = int(
                            lower == first and second == component
                        )
                        delta_second = int(
                            lower == second and first == component
                        )
                    embedding = (
                        Fraction(delta_second)
                        if kind == "qcd"
                        else Fraction(
                            3 * delta_first - delta_second, 4
                        )
                    )
                    if embedding:
                        emit(
                            f"canonical:{projector}",
                            raw_indices,
                            symbol,
                            coefficient * embedding,
                        )
    else:
        raise ValueError(
            f"unsupported Hamiltonian reconstruction projector {projector!r}"
        )
    if not rows:
        raise ValueError(
            "physical Hamiltonian component table has no exact AST-shape rows"
        )
    return rows


def _factor_rows(
    factor: Mapping[str, object],
    components: Mapping[str, Sequence[Mapping[str, object]]],
    hamiltonian: Sequence[Mapping[str, object]],
) -> List[Dict[str, object]]:
    tensor = str(factor["tensor"])
    labels = [*factor.get("upper", []), *factor.get("lower", [])]
    if tensor == "H":
        source = hamiltonian
    elif tensor in {"epsilon_upper", "epsilon_lower"}:
        source = _epsilon_rows()
    elif tensor == "delta":
        source = _delta_rows()
    elif tensor == SPURION_TENSOR:
        source = _spurion_rows()
    else:
        source = components.get(tensor, [])
    rows = []
    for component in source:
        indices = component.get("indices", [])
        if tensor == "H" and (
            int(component.get("upper_count", -1))
            != len(factor.get("upper", []))
            or int(component.get("lower_count", -1))
            != len(factor.get("lower", []))
        ):
            continue
        if len(indices) != len(labels):
            continue
        assignments: Dict[str, int] = {}
        consistent = True
        for label, index in zip(map(str, labels), map(int, indices)):
            if label in assignments and assignments[label] != index:
                consistent = False
                break
            assignments[label] = index
        if not consistent:
            # A repeated dummy label inside one tensor is a trace/diagonal
            # condition, not a dictionary overwrite.  Nonmatching component
            # indices therefore contribute exactly zero.
            continue
        rows.append(
            {
                "labels": assignments,
                "physical_components": (
                    {}
                    if tensor
                    in {"H", "epsilon_upper", "epsilon_lower", "delta", SPURION_TENSOR}
                    else {tensor: str(component.get("component_id", ""))}
                ),
                "coefficient": _exact_expr(component.get("coefficient", 1)),
                "hamiltonian_tensor": component.get("hamiltonian_tensor"),
                "hamiltonian_value": component.get("hamiltonian_value"),
                "short_distance_monomial": component.get(
                    "short_distance_monomial"
                ),
            }
        )
    return rows


def _join_factor_rows(
    left_rows: Sequence[Mapping[str, object]],
    right_rows: Sequence[Mapping[str, object]],
) -> List[Dict[str, object]]:
    if not left_rows or not right_rows:
        return []
    left_label_names = _uniform_factor_table_labels(left_rows)
    right_label_names = _uniform_factor_table_labels(right_rows)
    if left_label_names is None or right_label_names is None:
        return _join_factor_rows_nested(left_rows, right_rows)
    shared_labels = tuple(sorted(left_label_names & right_label_names))
    if not shared_labels:
        return _join_factor_rows_nested(left_rows, right_rows)

    right_index: Dict[Tuple[int, ...], List[Mapping[str, object]]] = defaultdict(list)
    for right in right_rows:
        right_labels = right["labels"]
        right_index[
            tuple(int(right_labels[label]) for label in shared_labels)
        ].append(right)
    output = []
    for left in left_rows:
        left_labels = left["labels"]
        key = tuple(int(left_labels[label]) for label in shared_labels)
        for right in right_index.get(key, []):
            output.append(_merge_factor_rows(left, right))
    return output


def _uniform_factor_table_labels(
    rows: Sequence[Mapping[str, object]],
) -> set[str] | None:
    """Return one homogeneous label set, or ``None`` for a ragged table."""

    if not rows:
        return set()
    first = set(map(str, rows[0]["labels"]))
    if any(set(map(str, row["labels"])) != first for row in rows[1:]):
        return None
    return first


def _merge_factor_rows(
    left: Mapping[str, object], right: Mapping[str, object]
) -> Dict[str, object]:
    left_labels = left["labels"]
    right_labels = right["labels"]
    left_h = left.get("hamiltonian_value")
    right_h = right.get("hamiltonian_value")
    if left_h is not None and right_h is not None:
        raise ValueError("one contraction term contains more than one Hamiltonian factor")
    left_short_distance = left.get("short_distance_monomial")
    right_short_distance = right.get("short_distance_monomial")
    if left_short_distance is not None and right_short_distance is not None:
        raise ValueError(
            "one contraction term contains more than one "
            "short-distance Hamiltonian factor"
        )
    physical = dict(left.get("physical_components", {}))
    for tensor, component in right.get("physical_components", {}).items():
        if tensor in physical and physical[tensor] != component:
            raise ValueError("one tensor factor received conflicting components")
        physical[tensor] = component
    return {
        "labels": {**left_labels, **right_labels},
        "physical_components": physical,
        "coefficient": left["coefficient"] * right["coefficient"],
        "hamiltonian_tensor": (
            left.get("hamiltonian_tensor")
            if left_h is not None
            else right.get("hamiltonian_tensor")
        ),
        "hamiltonian_value": left_h if left_h is not None else right_h,
        "short_distance_monomial": (
            left_short_distance
            if left_short_distance is not None
            else right_short_distance
        ),
    }


def _join_factor_rows_nested(
    left_rows: Sequence[Mapping[str, object]],
    right_rows: Sequence[Mapping[str, object]],
) -> List[Dict[str, object]]:
    """Reference-order fallback for disconnected or ragged factor tables."""

    output = []
    for left in left_rows:
        left_labels = left["labels"]
        for right in right_rows:
            right_labels = right["labels"]
            if any(
                label in left_labels and left_labels[label] != value
                for label, value in right_labels.items()
            ):
                continue
            output.append(_merge_factor_rows(left, right))
    return output


def _compatible_factor_join_count(
    left_rows: Sequence[Mapping[str, object]],
    right_rows: Sequence[Mapping[str, object]],
) -> int:
    """Count the exact label-compatible output rows without materializing them."""

    if not left_rows or not right_rows:
        return 0
    left_label_names = _uniform_factor_table_labels(left_rows)
    right_label_names = _uniform_factor_table_labels(right_rows)
    if left_label_names is None or right_label_names is None:
        return sum(
            not any(
                label in left["labels"] and left["labels"][label] != value
                for label, value in right["labels"].items()
            )
            for left in left_rows
            for right in right_rows
        )
    shared_labels = tuple(sorted(left_label_names & right_label_names))
    if not shared_labels:
        return len(left_rows) * len(right_rows)
    right_counts: Dict[Tuple[int, ...], int] = defaultdict(int)
    for right in right_rows:
        right_labels = right["labels"]
        right_counts[
            tuple(int(right_labels[label]) for label in shared_labels)
        ] += 1
    return sum(
        right_counts.get(
            tuple(int(left["labels"][label]) for label in shared_labels), 0
        )
        for left in left_rows
    )


def _select_next_factor_table(
    joined: Sequence[Mapping[str, object]],
    remaining: Sequence[Tuple[int, Sequence[Mapping[str, object]]]],
) -> int:
    """Select one deterministic connected join with the smallest exact output."""

    joined_labels = _uniform_factor_table_labels(joined)
    joined_names = joined_labels if joined_labels is not None else set().union(
        *(set(map(str, row["labels"])) for row in joined)
    )
    scores = []
    for position, (original_index, factor_rows) in enumerate(remaining):
        if not factor_rows:
            score = (-1, 0, 0, 0, original_index)
        else:
            table_labels = _uniform_factor_table_labels(factor_rows)
            table_names = (
                table_labels
                if table_labels is not None
                else set().union(
                    *(set(map(str, row["labels"])) for row in factor_rows)
                )
            )
            shared_count = len(joined_names & table_names)
            predicted = _compatible_factor_join_count(joined, factor_rows)
            score = (
                0 if shared_count else 1,
                predicted,
                -shared_count,
                len(factor_rows),
                original_index,
            )
        scores.append((score, position))
    return min(scores)[1]


def _evaluate_contraction(
    ast: Mapping[str, object],
    components: Mapping[str, Sequence[Mapping[str, object]]],
    hamiltonian: Sequence[Mapping[str, object]],
    *,
    components_fingerprint: str = "",
    hamiltonian_fingerprint: str = "",
    factor_row_cache: MutableMapping[
        Tuple[str, str, str], Sequence[Mapping[str, object]]
    ] | None = None,
) -> List[Dict[str, object]]:
    if factor_row_cache is not None:
        components_fingerprint = (
            components_fingerprint or _fingerprint(components)
        )
        hamiltonian_fingerprint = (
            hamiltonian_fingerprint or _fingerprint(hamiltonian)
        )
    output = []
    for term in ast.get("terms", []):
        factor_tables = []
        for factor in term.get("factors", []):
            factor_key = _fingerprint(factor)
            cache_key = (
                components_fingerprint,
                hamiltonian_fingerprint
                if str(factor.get("tensor", "")) == "H"
                else "",
                factor_key,
            )
            factor_rows = (
                factor_row_cache.get(cache_key)
                if factor_row_cache is not None
                else None
            )
            if factor_rows is None:
                factor_rows = _factor_rows(factor, components, hamiltonian)
                if factor_row_cache is not None:
                    factor_row_cache[cache_key] = factor_rows
            factor_tables.append(factor_rows)
        remaining = list(enumerate(factor_tables))
        joined: List[Dict[str, object]] = [
            {
                "labels": {},
                "physical_components": {},
                "coefficient": RadicalExpr.rational(int(term["sign"])),
                "hamiltonian_tensor": None,
                "hamiltonian_value": None,
                "short_distance_monomial": None,
            }
        ]
        while remaining:
            selected = _select_next_factor_table(joined, remaining)
            _original_index, factor_rows = remaining.pop(selected)
            joined = _join_factor_rows(joined, factor_rows)
            if not joined:
                break
        output.extend(joined)
    return output


def _aggregate_contraction_rows(
    rows: Sequence[Mapping[str, object]],
) -> List[Dict[str, object]]:
    """Sum fully contracted rows by the metadata consumed by channel expansion."""

    def metadata_key(value: object) -> object:
        try:
            hash(value)
        except TypeError:
            return (type(value).__name__, _canonical_json(value))
        return (type(value).__name__, value)

    coefficients: Dict[Tuple[object, ...], RadicalExpr] = {}
    metadata: Dict[Tuple[object, ...], Dict[str, object]] = {}
    monomial_fingerprints: Dict[int, str] = {}
    for row in rows:
        physical_key = tuple(
            sorted(
                (str(tensor), str(component))
                for tensor, component in row.get(
                    "physical_components", {}
                ).items()
            )
        )
        monomial = row.get("short_distance_monomial")
        monomial_identity = id(monomial)
        monomial_fingerprint = monomial_fingerprints.get(
            monomial_identity
        )
        if monomial_fingerprint is None:
            monomial_fingerprint = _fingerprint(monomial)
            monomial_fingerprints[monomial_identity] = monomial_fingerprint
        key = (
            physical_key,
            metadata_key(row.get("hamiltonian_tensor")),
            metadata_key(row.get("hamiltonian_value")),
            monomial_fingerprint,
        )
        coefficients[key] = coefficients.get(
            key, RadicalExpr.zero()
        ) + row["coefficient"]
        if key not in metadata:
            metadata[key] = {
                "labels": {},
                "physical_components": dict(
                    row.get("physical_components", {})
                ),
                "hamiltonian_tensor": row.get("hamiltonian_tensor"),
                "hamiltonian_value": row.get("hamiltonian_value"),
                "short_distance_monomial": copy.deepcopy(monomial),
            }
    return [
        {**metadata[key], "coefficient": coefficient}
        for key, coefficient in coefficients.items()
        if coefficient.terms
    ]


def _cached_aggregated_contraction(
    contraction_key: Tuple[str, str, str],
    ast: Mapping[str, object],
    components: Mapping[str, Sequence[Mapping[str, object]]],
    hamiltonian: Sequence[Mapping[str, object]],
    cache: MutableMapping[Tuple[str, str, str], List[Dict[str, object]]],
    factor_row_cache: MutableMapping[
        Tuple[str, str, str], Sequence[Mapping[str, object]]
    ],
) -> List[Dict[str, object]]:
    """Evaluate once, retain only the exact fully aggregated rows."""

    aggregated = cache.get(contraction_key)
    if aggregated is None:
        raw_rows = _evaluate_contraction(
            ast,
            components,
            hamiltonian,
            components_fingerprint=contraction_key[0],
            hamiltonian_fingerprint=contraction_key[1],
            factor_row_cache=factor_row_cache,
        )
        aggregated = _aggregate_contraction_rows(raw_rows)
        cache[contraction_key] = aggregated
    return aggregated


def _permuted_component_tuple(
    values: Tuple[str, ...], mapping: Mapping[int, int]
) -> Tuple[str, ...]:
    result = list(values)
    for target, source in mapping.items():
        result[int(target)] = values[int(source)]
    return tuple(result)


def _exact_census_number(value: object, *, context: str) -> Fraction:
    if isinstance(value, bool):
        raise ValueError(f"{context} must be an exact number")
    if isinstance(value, int):
        return Fraction(value)
    if isinstance(value, str):
        try:
            return Fraction(value)
        except (ValueError, ZeroDivisionError) as exc:
            raise ValueError(f"{context} must be an exact rational") from exc
    if (
        isinstance(value, Mapping)
        and value.get("op") == "rat"
        and set(value) == {"op", "numerator", "denominator"}
    ):
        numerator = value["numerator"]
        denominator = value["denominator"]
        if isinstance(numerator, int) and isinstance(denominator, int):
            return Fraction(numerator, denominator)
    raise ValueError(f"{context} must be an exact rational")


def _census_identity_row(
    catalog: Mapping[str, object], tensor_name: str, component_id: str
) -> Mapping[str, object]:
    tensors = catalog.get("tensors", {})
    tensor = tensors.get(tensor_name) if isinstance(tensors, Mapping) else None
    components = tensor.get("components", {}) if isinstance(tensor, Mapping) else None
    row = components.get(component_id) if isinstance(components, Mapping) else None
    if not isinstance(row, Mapping):
        raise ValueError(
            f"component identity catalog has no {tensor_name}:{component_id}"
        )
    return row


_CHANNEL_PROJECTION_FIELDS = (
    "position",
    "particle_id",
    "component_id",
    "canonical_component_id",
)


def _channel_projection_cache_key(
    physical_components: Mapping[str, object],
) -> Tuple[Tuple[str, str], ...]:
    return tuple(
        sorted(
            (str(tensor), str(component))
            for tensor, component in physical_components.items()
        )
    )


def _build_channel_projection(
    physical_components: Mapping[str, object],
    initial_slots: Sequence[Mapping[str, object]],
    final_slots: Sequence[Mapping[str, object]],
    identity_catalog: Mapping[str, object],
) -> Tuple[
    Tuple[Tuple[str, ...], Tuple[str, ...]],
    Tuple[Tuple[object, ...], ...],
    Tuple[Tuple[object, ...], ...],
]:
    """Build one immutable component-to-channel projection."""

    def project(
        slots: Sequence[Mapping[str, object]],
    ) -> Tuple[Tuple[object, ...], ...]:
        output = []
        for slot in slots:
            tensor_name = str(slot["tensor_name"])
            component_id = str(physical_components[tensor_name])
            output.append(
                (
                    int(slot["position"]),
                    str(slot["particle_id"]),
                    component_id,
                    str(
                        _census_identity_row(
                            identity_catalog, tensor_name, component_id
                        ).get("canonical_component_id", "")
                    ),
                )
            )
        return tuple(output)

    initial = project(initial_slots)
    final = project(final_slots)
    channel_key = (
        tuple(str(row[2]) for row in initial),
        tuple(str(row[2]) for row in final),
    )
    return channel_key, initial, final


def _materialize_channel_projection(
    rows: Sequence[Sequence[object]],
) -> List[Dict[str, object]]:
    return [dict(zip(_CHANNEL_PROJECTION_FIELDS, row)) for row in rows]


def _enumerate_component_census_seed(
    template: Mapping[str, object],
) -> Dict[str, object]:
    """Enumerate the ordered external component universe exactly once."""

    slots = template.get("ordered_slots", {})
    identity_catalog = template.get("component_identity_catalog", {})
    if not isinstance(identity_catalog, Mapping):
        raise ValueError("component identity catalog is missing")
    component_rows = template.get("component_rows", {})
    source_domain = template.get("declared_operator_source_domain", {})
    if not all(
        isinstance(value, Mapping)
        for value in (slots, component_rows, identity_catalog, source_domain)
    ):
        raise ValueError("component census lost one of its producing authorities")
    initial_slots = sorted(
        [row for row in slots.get("initial", []) if isinstance(row, Mapping)],
        key=lambda row: int(row.get("position", -1)),
    )
    final_slots = sorted(
        [row for row in slots.get("final", []) if isinstance(row, Mapping)],
        key=lambda row: int(row.get("position", -1)),
    )
    all_slots = [*initial_slots, *final_slots]
    component_domains: List[List[str]] = []
    for slot in all_slots:
        tensor_name = str(slot.get("tensor_name", ""))
        rows = component_rows.get(tensor_name)
        if not isinstance(rows, list) or not rows:
            raise ValueError(f"component census has no domain for {tensor_name}")
        domain = sorted(
            {
                str(row.get("component_id", ""))
                for row in rows
                if isinstance(row, Mapping)
                and str(row.get("component_id", ""))
            }
        )
        if not domain:
            raise ValueError(f"component census has an empty domain for {tensor_name}")
        component_domains.append(domain)
    allowed_delta_rows = source_domain.get("delta_flavor_vectors", {})
    if not isinstance(allowed_delta_rows, Mapping):
        raise ValueError("declared operator source domain is malformed")
    allowed_deltas = {
        tuple(int(row.get(flavor, 0)) for flavor in _CENSUS_FLAVORS)
        for row in allowed_delta_rows.values()
        if isinstance(row, Mapping)
    }
    metadata_complete = identity_catalog.get("metadata_complete") is True
    groups = [
        row
        for row in template.get("permutation_groups", [])
        if isinstance(row, Mapping)
    ]
    records = []
    for assignment in product(*component_domains):
        initial_ids = tuple(assignment[: len(initial_slots)])
        final_ids = tuple(assignment[len(initial_slots) :])
        initial_identity = [
            _census_identity_row(
                identity_catalog,
                str(slot.get("tensor_name", "")),
                component_id,
            )
            for slot, component_id in zip(initial_slots, initial_ids)
        ]
        final_identity = [
            _census_identity_row(
                identity_catalog,
                str(slot.get("tensor_name", "")),
                component_id,
            )
            for slot, component_id in zip(final_slots, final_ids)
        ]
        initial_canonical_component_ids = tuple(
            str(row.get("canonical_component_id", ""))
            for row in initial_identity
        )
        final_canonical_component_ids = tuple(
            str(row.get("canonical_component_id", ""))
            for row in final_identity
        )
        if (
            any(not item for item in initial_canonical_component_ids)
            or any(not item for item in final_canonical_component_ids)
        ):
            raise ValueError(
                "component census cannot seal an empty canonical component ID"
            )
        channel_id = ",".join(initial_ids) + "->" + ",".join(final_ids)
        canonical_final = _canonical_final_components(final_ids, groups)
        physical_channel_id = (
            ",".join(initial_ids) + "->" + ",".join(canonical_final)
        )
        conserved_closed = True
        delta_vector: Dict[str, int] | None = None
        if metadata_complete:
            for quantum_number in _CENSUS_CONSERVED_QUANTUM_NUMBERS:
                initial_total = sum(
                    (
                        _exact_census_number(
                            row.get("quantum_numbers", {}).get(quantum_number),
                            context=f"{channel_id}:{quantum_number}:initial",
                        )
                        for row in initial_identity
                    ),
                    Fraction(0),
                )
                final_total = sum(
                    (
                        _exact_census_number(
                            row.get("quantum_numbers", {}).get(quantum_number),
                            context=f"{channel_id}:{quantum_number}:final",
                        )
                        for row in final_identity
                    ),
                    Fraction(0),
                )
                if initial_total != final_total:
                    conserved_closed = False
                    break
            if conserved_closed:
                delta_vector = {}
                for flavor in _CENSUS_FLAVORS:
                    initial_total = sum(
                        int(row.get("flavor_vector", {}).get(flavor, 0))
                        for row in initial_identity
                    )
                    final_total = sum(
                        int(row.get("flavor_vector", {}).get(flavor, 0))
                        for row in final_identity
                    )
                    delta_vector[flavor] = final_total - initial_total
        if not conserved_closed:
            provisional = "external_quantum_numbers_not_closed"
        elif metadata_complete and tuple(
            int(delta_vector.get(flavor, 0)) for flavor in _CENSUS_FLAVORS
        ) not in allowed_deltas:
            provisional = "outside_declared_operator_source_domain"
        else:
            provisional = "declared_source_domain_pending_exact_amplitude"
        record = {
            "ordered_channel_id": channel_id,
            "physical_channel_id": physical_channel_id,
            "initial_component_ids": list(initial_ids),
            "final_component_ids": list(final_ids),
            "initial_canonical_component_ids": list(
                initial_canonical_component_ids
            ),
            "final_canonical_component_ids": list(
                final_canonical_component_ids
            ),
            "provisional_classification": provisional,
        }
        record["component_ref"] = _fingerprint(record)
        records.append(record)
    records.sort(key=lambda row: str(row["ordered_channel_id"]))
    return {
        "records": records,
        "metadata_complete": metadata_complete,
        "ordered_component_count": len(records),
        "identity_catalog_fingerprint": str(identity_catalog.get("fingerprint", "")),
        "declared_operator_source_domain_fingerprint": str(
            source_domain.get("fingerprint", "")
        ),
        "component_registry_fingerprints": copy.deepcopy(
            template.get("component_registry_fingerprints", {})
        ),
    }


def _seal_component_census(
    seed: Mapping[str, object],
    *,
    ordered_channels: Sequence[Mapping[str, object]],
    permutation_groups: Sequence[Mapping[str, object]],
    flavor_spin_boundary_certificate: Mapping[str, object],
) -> Dict[str, object]:
    parent_particle_id = str(
        flavor_spin_boundary_certificate.get("parent_particle_id", "")
    )
    daughter_particle_ids = tuple(
        str(item)
        for item in flavor_spin_boundary_certificate.get(
            "ordered_daughter_particle_ids", []
        )
    )
    parent_slot_position = flavor_spin_boundary_certificate.get(
        "parent_slot_position"
    )
    daughter_slot_positions = tuple(
        flavor_spin_boundary_certificate.get(
            "ordered_daughter_slot_positions", []
        )
    )
    if (
        not parent_particle_id
        or not daughter_particle_ids
        or any(not item for item in daughter_particle_ids)
        or parent_slot_position != 0
        or daughter_slot_positions != tuple(range(len(daughter_particle_ids)))
    ):
        raise ValueError(
            "flavor--spin boundary lacks canonical particle slot identities"
        )
    nonzero_ids = {
        str(channel.get("channel_id", ""))
        for channel in ordered_channels
        if isinstance(channel, Mapping)
    }
    categories: Dict[str, List[str]] = {
        "external_quantum_numbers_not_closed": [],
        "outside_declared_operator_source_domain": [],
        "in_source_domain_theory_zero": [],
        "in_source_domain_nonzero": [],
    }
    records = []
    for raw in seed.get("records", []):
        if not isinstance(raw, Mapping):
            raise ValueError("component census seed is malformed")
        provisional = str(raw.get("provisional_classification", ""))
        channel_id = str(raw.get("ordered_channel_id", ""))
        if channel_id in nonzero_ids and provisional != (
            "declared_source_domain_pending_exact_amplitude"
        ):
            raise ValueError(
                "exact nonzero channel lies outside the sealed component census domain"
            )
        if provisional == "external_quantum_numbers_not_closed":
            classification = provisional
        elif provisional == "outside_declared_operator_source_domain":
            classification = provisional
        elif channel_id in nonzero_ids:
            classification = "in_source_domain_nonzero"
        else:
            classification = "in_source_domain_theory_zero"
        record = {
            key: copy.deepcopy(value)
            for key, value in raw.items()
            if key not in {"provisional_classification", "component_ref"}
        }
        record["classification"] = classification
        record["component_ref"] = _fingerprint(record)
        categories[classification].append(str(record["component_ref"]))
        records.append(record)
    all_refs = [str(row["component_ref"]) for row in records]
    category_refs = [item for rows in categories.values() for item in rows]
    if len(all_refs) != len(set(all_refs)) or sorted(all_refs) != sorted(category_refs):
        raise ValueError("component census categories are not an exact partition")
    physical_members: Dict[str, List[Mapping[str, object]]] = {}
    for row in records:
        physical_id = str(row["physical_channel_id"])
        physical_members.setdefault(physical_id, []).append(row)
    physical_rows: Dict[str, Dict[str, object]] = {}
    for physical_id, members in sorted(physical_members.items()):
        classifications = {
            str(member.get("classification", "")) for member in members
        }
        source_domain_pair = {
            "in_source_domain_theory_zero",
            "in_source_domain_nonzero",
        }
        if len(classifications) == 1:
            physical_classification = next(iter(classifications))
        elif classifications.issubset(source_domain_pair):
            physical_classification = (
                "in_source_domain_nonzero"
                if "in_source_domain_nonzero" in classifications
                else "in_source_domain_theory_zero"
            )
        else:
            raise ValueError(
                "ordered representatives of one physical component channel "
                "have incompatible external/source-domain classifications"
            )
        member_refs = sorted(str(member["component_ref"]) for member in members)
        initial_component_sets = {
            tuple(map(str, member.get("initial_component_ids", [])))
            for member in members
        }
        initial_canonical_sets = {
            tuple(
                map(
                    str,
                    member.get("initial_canonical_component_ids", []),
                )
            )
            for member in members
        }
        visible_canonical_sets: set[Tuple[str, ...]] = set()
        for member in members:
            local_final = tuple(
                map(str, member.get("final_component_ids", []))
            )
            registry_final = tuple(
                map(
                    str,
                    member.get("final_canonical_component_ids", []),
                )
            )
            if (
                len(local_final) != len(registry_final)
                or len(local_final) != len(daughter_particle_ids)
            ):
                raise ValueError(
                    "component census daughter identity arity is inconsistent"
                )
            local_to_canonical: Dict[str, str] = {}
            for local_id, canonical_id in zip(local_final, registry_final):
                previous = local_to_canonical.setdefault(
                    local_id, canonical_id
                )
                if previous != canonical_id:
                    raise ValueError(
                        "one component ID maps to multiple canonical identities"
                    )
            canonical_local_final = _canonical_final_components(
                local_final, permutation_groups
            )
            visible_canonical_sets.add(
                tuple(
                    local_to_canonical[component_id]
                    for component_id in canonical_local_final
                )
            )
        if (
            len(initial_component_sets) != 1
            or len(initial_canonical_sets) != 1
            or len(visible_canonical_sets) != 1
        ):
            raise ValueError(
                "one physical component orbit has inconsistent canonical identity"
            )
        initial_components = next(iter(initial_component_sets))
        initial_canonical_components = next(iter(initial_canonical_sets))
        visible_canonical_components = next(iter(visible_canonical_sets))
        if (
            len(initial_components) != 1
            or len(initial_canonical_components) != 1
            or not initial_canonical_components[0]
            or any(not item for item in visible_canonical_components)
        ):
            raise ValueError(
                "physical component query identity requires one canonical parent"
            )
        canonical_query_identity = {
            "parent_particle_id": parent_particle_id,
            "parent_component_id": initial_canonical_components[0],
            "parent_slot_position": 0,
            "ordered_visible_particle_ids": list(daughter_particle_ids),
            "ordered_visible_component_ids": list(
                visible_canonical_components
            ),
            "ordered_visible_slot_positions": list(
                daughter_slot_positions
            ),
        }
        row = {
            "physical_channel_id": physical_id,
            "classification": physical_classification,
            "member_ordered_component_refs": member_refs,
            "canonical_query_identity": canonical_query_identity,
        }
        row["physical_component_ref"] = _fingerprint(row)
        physical_rows[physical_id] = row
    payload: Dict[str, object] = {
        "schema": MODULE9_COMPONENT_CENSUS_SCHEMA,
        "sealed": True,
        "ordered_component_count": int(seed.get("ordered_component_count", -1)),
        "metadata_complete": seed.get("metadata_complete") is True,
        "ordered_component_records": records,
        "category_refs": {
            key: sorted(value) for key, value in sorted(categories.items())
        },
        "normalized_physical_channels": [
            physical_rows[key] for key in sorted(physical_rows)
        ],
        "module10_coverage_contract": {
            "query_unit": "normalized_physical_component_channel",
            "query_ref_field": "physical_component_ref",
            "ordered_partition_preserved": True,
            "ordered_coverage_field": "member_ordered_component_refs",
            "flavor_expansion_reexecution_permitted": False,
        },
        "declared_operator_source_domain_ref": str(
            seed.get("declared_operator_source_domain_fingerprint", "")
        ),
        "component_registry_fingerprints": copy.deepcopy(
            seed.get("component_registry_fingerprints", {})
        ),
        "component_identity_catalog_ref": str(
            seed.get("identity_catalog_fingerprint", "")
        ),
        "partition_certificate": {
            "mutually_exclusive": True,
            "exhaustive": True,
            "union_count": len(category_refs),
        },
    }
    payload["fingerprint"] = _fingerprint(payload)
    return payload


def _expand_physical_channels(
    template: Mapping[str, object],
    *,
    census_seed: Mapping[str, object],
    flavor_spin_boundary_certificate: Mapping[str, object],
) -> Dict[str, object]:
    """Substitute exact components and return the ordered sparse flavor map."""

    if template.get("schema") != MODULE9_TEMPLATE_SCHEMA:
        raise ValueError("unsupported Module 9 flavor-template schema")
    if template.get("short_distance_sources_explicit") is not True:
        raise ValueError("ordered flavor template lost explicit CKM/Wilson sources")
    short_distance_sources = _short_distance_source_refs(template)
    components = template.get("component_rows", {})
    if not isinstance(components, Mapping):
        raise ValueError("component rows are missing")
    identity_catalog = template.get("component_identity_catalog", {})
    if not isinstance(identity_catalog, Mapping):
        raise ValueError("component identity catalog is missing")
    slots = template.get("ordered_slots", {})
    initial_slots = [
        item for item in slots.get("initial", []) if isinstance(item, Mapping)
    ]
    final_slots = [
        item for item in slots.get("final", []) if isinstance(item, Mapping)
    ]
    channels: Dict[str, Dict[str, object]] = {}
    zero_sectors = []
    components_fingerprint = _fingerprint(components)
    aggregated_contraction_cache: Dict[
        Tuple[str, str, str], List[Dict[str, object]]
    ] = {}
    factor_row_cache: Dict[
        Tuple[str, str, str], Sequence[Mapping[str, object]]
    ] = {}
    short_distance_factor_cache: Dict[
        Tuple[str, str], Mapping[str, object]
    ] = {}
    channel_projection_cache: Dict[
        Tuple[Tuple[str, str], ...],
        Tuple[
            Tuple[Tuple[str, ...], Tuple[str, ...]],
            Tuple[Tuple[object, ...], ...],
            Tuple[Tuple[object, ...], ...],
        ],
    ] = {}
    for sector in template.get("sectors", []):
        if not isinstance(sector, Mapping):
            continue
        short_distance_source = sector.get("short_distance_source")
        if not isinstance(short_distance_source, Mapping):
            raise ValueError(
                "ordered flavor sector lost its CKM/Wilson source metadata"
            )
        source_fingerprint = str(
            short_distance_source.get("fingerprint", "")
        )
        projected_components = sector.get(
            "physical_hamiltonian_components", {}
        )
        spurion = sector.get("physical_spurion_source")
        if spurion is not None and (
            not isinstance(spurion, Mapping)
            or spurion.get("fingerprint") != _PHYSICAL_SPURION["fingerprint"]
        ):
            raise ValueError(
                "ordered flavor sector's spurion disagrees with the Module 1 "
                "physical spurion"
            )
        hamiltonian = _hamiltonian_rows(
            projected_components,
            raw_shape=sector.get("raw_hamiltonian_shape", {}),
            projector=str(sector.get("hamiltonian_projector", "")),
            ast_shape=sector.get("hamiltonian_ast_shape"),
            physical_multiplicity_mode=str(
                sector.get("source_realization", {}).get(
                    "physical_multiplicity_mode", ""
                )
            ),
            multiplicity_embedding=sector.get(
                "hamiltonian_multiplicity_embedding"
            ),
        )
        hamiltonian_fingerprint = _fingerprint(hamiltonian)
        sealed_source_sector_key = _freeze_runtime_authority(
            sector.get("source_sector_key", {})
        )
        sector_term_count = 0
        for basis in sector.get("basis", []):
            if not isinstance(basis, Mapping):
                continue
            reduced_coefficient = str(basis.get("reduced_coefficient_id", ""))
            accumulator: Dict[Tuple[object, ...], RadicalExpr] = {}
            row_metadata: Dict[Tuple[object, ...], Dict[str, object]] = {}
            for linear_term in basis.get("linear_combination", []):
                if not isinstance(linear_term, Mapping):
                    continue
                scalar = _exact_expr(linear_term.get("exact_scalar", "1"))
                contraction_ast = linear_term["contraction_ast"]
                contraction_key = (
                    components_fingerprint,
                    hamiltonian_fingerprint,
                    _fingerprint(contraction_ast),
                )
                aggregated = _cached_aggregated_contraction(
                    contraction_key,
                    contraction_ast,
                    components,
                    hamiltonian,
                    aggregated_contraction_cache,
                    factor_row_cache,
                )
                for row in aggregated:
                    numeric = scalar * row["coefficient"]
                    if not numeric.terms:
                        continue
                    physical = row["physical_components"]
                    projection_key = _channel_projection_cache_key(physical)
                    projection = channel_projection_cache.get(projection_key)
                    try:
                        if projection is None:
                            projection = _build_channel_projection(
                                physical,
                                initial_slots,
                                final_slots,
                                identity_catalog,
                            )
                            channel_projection_cache[projection_key] = projection
                    except KeyError as exc:
                        raise ValueError(
                            f"contraction did not assign every external tensor: {exc}"
                        ) from exc
                    channel_key, initial_rows, final_rows = projection
                    term_key = (
                        channel_key,
                        reduced_coefficient,
                        str(row.get("hamiltonian_tensor", "")),
                        str(row.get("hamiltonian_value", "")),
                    )
                    accumulator[term_key] = accumulator.get(
                        term_key, RadicalExpr.zero()
                    ) + numeric
                    if term_key not in row_metadata:
                        row_metadata[term_key] = {
                            "initial": _materialize_channel_projection(
                                initial_rows
                            ),
                            "final_ordered": _materialize_channel_projection(
                                final_rows
                            ),
                            "reduced_coefficient_id": reduced_coefficient,
                            "hamiltonian_tensor": str(
                                row.get("hamiltonian_tensor", "")
                            ),
                            "hamiltonian_component": str(
                                row.get("hamiltonian_value", "")
                            ),
                            # Read-only: only its fingerprint keys the cached
                            # factor, whose builder copies it.
                            "short_distance_monomial": row.get(
                                "short_distance_monomial"
                            ),
                        }
            for term_key, coefficient in accumulator.items():
                if not coefficient.terms:
                    continue
                metadata = row_metadata[term_key]
                initial_key = ",".join(
                    item["component_id"] for item in metadata["initial"]
                )
                final_key = ",".join(
                    item["component_id"] for item in metadata["final_ordered"]
                )
                channel_id = f"{initial_key}->{final_key}"
                channel = channels.setdefault(
                    channel_id,
                    {
                        "channel_id": channel_id,
                        "initial": metadata["initial"],
                        "final_ordered": metadata["final_ordered"],
                        "terms": [],
                    },
                )
                exact_flavor_coefficient = _freeze_runtime_authority(
                    coefficient.serialize()
                )
                short_distance_factor = _cached_component_short_distance_factor(
                    short_distance_source,
                    metadata["short_distance_monomial"],
                    short_distance_factor_cache,
                )
                channel_term: Dict[str, object] = {
                    "source_sector_fingerprint": str(
                        sector.get("source_sector_fingerprint", "")
                    ),
                    "source_sector_key": sealed_source_sector_key,
                    "short_distance_source_fingerprint": source_fingerprint,
                    "kpw_support_fingerprint": str(
                        sector.get("kpw_support", {}).get(
                            "fingerprint", ""
                        )
                    ),
                    "reduced_coefficient_id": metadata[
                        "reduced_coefficient_id"
                    ],
                    "exact_flavor_coefficient": exact_flavor_coefficient,
                    "short_distance_factor": short_distance_factor,
                    "hamiltonian_tensor": metadata["hamiltonian_tensor"],
                    "hamiltonian_component": metadata[
                        "hamiltonian_component"
                    ],
                }
                channel_term["source_resolved_amplitude_term"] = (
                    _source_resolved_amplitude_term(
                        exact_flavor_coefficient,
                        short_distance_factor,
                        str(channel_term["reduced_coefficient_id"]),
                    )
                )
                channel["terms"].append(
                    _seal_generated_channel_term(channel_term)
                )
                sector_term_count += 1
        if sector_term_count == 0:
            zero_sectors.append(
                {
                    "source_sector_fingerprint": str(
                        sector.get("source_sector_fingerprint", "")
                    ),
                    "reason": "exact physical component substitution produced no channel",
                }
            )
    ordered_channels = []
    for channel_id in sorted(channels):
        channel = channels[channel_id]
        channel["terms"].sort(
            key=lambda term: (
                str(term["source_sector_fingerprint"]),
                str(term["reduced_coefficient_id"]),
                str(term["hamiltonian_tensor"]),
                str(term["hamiltonian_component"]),
            )
        )
        ordered_channels.append(channel)
    component_census = _seal_component_census(
        census_seed,
        ordered_channels=ordered_channels,
        permutation_groups=[
            item
            for item in template.get("permutation_groups", [])
            if isinstance(item, Mapping)
        ],
        flavor_spin_boundary_certificate=flavor_spin_boundary_certificate,
    )
    payload: Dict[str, object] = {
        "schema": MODULE9_CHANNEL_SCHEMA,
        "status": "pending_user_review",
        "ordered_template_fingerprint": str(template.get("fingerprint", "")),
        "ordered_slots": copy.deepcopy(template.get("ordered_slots", {})),
        "permutation_groups": copy.deepcopy(
            template.get("permutation_groups", [])
        ),
        "physical_identical_groups": copy.deepcopy(
            template.get("physical_identical_groups", [])
        ),
        "channels": ordered_channels,
        "flavor_spin_identity_boundary_certificate": dict(
            flavor_spin_boundary_certificate
        ),
        "physical_component_census_authority": component_census,
        "integrated_private_stage_certificate_digest": copy.deepcopy(
            template.get("integrated_private_stage_certificate_digest", {})
        ),
        "short_distance_sources": copy.deepcopy(
            dict(short_distance_sources)
        ),
        "short_distance_factors_explicit": True,
        "amplitude_term_contract": (
            "exact_su3_flavor_coefficient_times_component_ckm_wilson_"
            "monomial_times_independent_reduced_coefficient"
        ),
        "zero_support_sectors": zero_sectors,
        "reduced_coefficient_origins": {
            basis["reduced_coefficient_id"]: basis["topology_origin"]
            for sector in template["sectors"] for basis in sector["basis"]},
        "reduced_coefficient_wave_support": {
            basis["reduced_coefficient_id"]: basis["physical_wave_support"]
            for sector in template["sectors"] for basis in sector["basis"]},
        # Each column's exact IRA invariants (Module 7 makes it equal to its TDA column); Module 11 writes H_eff in them.
        "reduced_coefficient_contractions": {
            basis["reduced_coefficient_id"]: {
                "linear_combination": basis["linear_combination"],
                "hamiltonian_ast_shape": sector["hamiltonian_ast_shape"],
                "canonical_hamiltonian_shape": sector["canonical_hamiltonian_shape"]}
            for sector in template["sectors"] for basis in sector["basis"]},
        "physical_parameter_reductions": {
            sector["source_sector_fingerprint"]: sector["physical_basis"] for sector in template["sectors"]},
        "source_sector_ranks": [
            {
                "source_sector_fingerprint": str(
                    sector.get("source_sector_fingerprint", "")
                ),
                "post_kpw_independent_rank": int(
                    sector.get("independent_rank", 0)
                ),
            }
            for sector in template.get("sectors", [])
            if isinstance(sector, Mapping)
        ],
    }
    payload["kpw_permutation_commutation"] = copy.deepcopy(
        dict(template.get("kpw_permutation_commutation", {}))
    )
    # The map is fully determined by its ordered template; that identity labels it without hashing the map.
    payload["fingerprint"] = f"{MODULE9_CHANNEL_SCHEMA}:{template.get('fingerprint', '')}"
    return payload


def _seal_generated_channel_term(term: Mapping[str, object]) -> _FrozenDict:
    """Deep-freeze one channel term.

    Channel terms are immutable from here on; their nested nodes are shared by
    every later map, geometry, and authority.
    """

    return _freeze_runtime_authority(
        {str(key): _freeze_runtime_authority(value) for key, value in term.items()}
    )


def _module8_live_handoff(
    module8_run: object,
) -> Tuple[Mapping[str, object], str]:
    """Return the live Module 8 handoff and its fingerprint."""

    try:
        from module8_spin_kinematics import _module8_handoff_same_run
    except ImportError as exc:
        raise ValueError(
            "Module 8 current-run handoff accessor is unavailable"
        ) from exc
    return _module8_handoff_same_run(module8_run)


def _module8_wave_source(
    module8_run: object,
) -> Tuple[List[Mapping[str, object]], Mapping[str, object] | None]:
    handoff, _handoff_fingerprint = _module8_live_handoff(module8_run)
    spin_basis = handoff.get("spin_basis", {})
    if not isinstance(spin_basis, Mapping):
        raise ValueError("Module 8 spin basis is malformed")
    if "waves" in spin_basis:
        waves = spin_basis.get("waves")
        if not isinstance(waves, list) or not waves:
            raise ValueError("Module 8 finite wave collection is malformed")
        return (
            [item for item in waves if isinstance(item, Mapping)],
            None,
        )
    generator = spin_basis.get("wave_generator")
    if not isinstance(generator, Mapping):
        raise ValueError("Module 8 lazy wave generator is malformed")
    return [], generator


def _validate_module8_permutation_match(
    channel_map: Mapping[str, object],
    module8_handoff: Mapping[str, object],
) -> None:
    """Close particle identity and slot-action equality before expansion."""

    raw_mode = module8_handoff.get("ordered_mode", {})
    if not isinstance(raw_mode, Mapping):
        raise ValueError("Module 8 ordered mode is missing")
    ordered_slots = channel_map.get("ordered_slots", {})
    if not isinstance(ordered_slots, Mapping):
        raise ValueError("flavor ordered-slot authority is missing")
    initial_slots = sorted(
        [
            item
            for item in ordered_slots.get("initial", [])
            if isinstance(item, Mapping)
        ],
        key=lambda item: int(item.get("position", -1)),
    )
    if len(initial_slots) != 1:
        raise _Module9TypedError(
            "parent_slot_cardinality_mismatch",
            "Module 9 flavor input must expose exactly one ordered parent slot",
            category="physics_blocker",
        )
    flavor_parent_id = str(initial_slots[0].get("particle_id", ""))
    spin_parent_id = str(raw_mode.get("parent_id", ""))
    if spin_parent_id != flavor_parent_id:
        raise _Module9TypedError(
            "parent_particle_identity_mismatch",
            "flavor and spin parent ID disagree (different parent particle IDs)",
            details={
                "flavor_parent_id": flavor_parent_id,
                "spin_parent_id": spin_parent_id,
            },
        )
    daughter_ids = raw_mode.get("daughter_ids", [])
    if not isinstance(daughter_ids, list):
        raise ValueError("Module 8 daughter ordering is malformed")
    final_slots = ordered_slots.get("final", [])
    if not isinstance(final_slots, list) or len(final_slots) != len(daughter_ids):
        raise ValueError("flavor and spin branches have different final-slot counts")
    ordered_flavor_ids = [
        str(item.get("particle_id", ""))
        for item in sorted(
            (
                item
                for item in final_slots
                if isinstance(item, Mapping)
            ),
            key=lambda item: int(item.get("position", -1)),
        )
    ]
    if list(map(str, daughter_ids)) != ordered_flavor_ids:
        raise _Module9TypedError(
            "ordered_daughter_identity_mismatch",
            "flavor and spin branches have different ordered daughter IDs",
            details={
                "flavor_daughter_ids": ordered_flavor_ids,
                "spin_daughter_ids": list(map(str, daughter_ids)),
            },
        )

    flavor_groups = {}
    for group in channel_map.get("permutation_groups", []):
        if not isinstance(group, Mapping):
            continue
        flavor_groups[str(group.get("group_id", ""))] = {
            "slots": sorted(
                int(item)
                for item in group.get("member_final_positions", [])
            ),
            "statistics": str(group.get("statistics", "")),
        }
    handoff_schema = str(module8_handoff.get("schema", ""))
    spin_group_rows = raw_mode.get("exchangeable_slot_groups", [])
    spin_groups = {}
    for group in spin_group_rows:
        if not isinstance(group, Mapping):
            continue
        spin_groups[str(group.get("group_id", ""))] = {
            "slots": sorted(int(item) for item in group.get("slots", [])),
            "statistics": str(group.get("statistics", "")),
        }
    if flavor_groups != spin_groups:
        raise _Module9TypedError(
            "slot_permutation_authority_mismatch",
            "flavor and spin branches declare different slot-permutation actions",
            details={
                "flavor_slot_groups": flavor_groups,
                "spin_slot_groups": spin_groups,
            },
        )

    if handoff_schema != "su3-module8-transient-handoff":
        raise _Module9TypedError(
            "module8_handoff_schema_mismatch",
            "Module 8 handoff does not use the current schema",
        )
    identity_authority = module8_handoff.get("particle_identity_authority")
    policy = module8_handoff.get("physical_identity_policy")
    slot_authority = module8_handoff.get("slot_permutation_authority")
    if not all(
        isinstance(value, Mapping)
        for value in (identity_authority, policy, slot_authority)
    ):
        raise _Module9TypedError(
            "module8_identity_authority_missing",
            "Module 8 current handoff lost a particle or slot identity authority",
        )
    for authority, expected_schema, label in (
        (
            identity_authority,
            "su3-particle-identity-authority",
            "particle identity authority",
        ),
        (
            policy,
            "su3-physical-identity-policy",
            "physical identity policy",
        ),
        (
            slot_authority,
            "su3-slot-permutation-authority",
            "slot permutation authority",
        ),
    ):
        if authority.get("schema") != expected_schema:
            raise _Module9TypedError(
                "module8_identity_schema_mismatch",
                f"Module 8 {label} has an unsupported schema",
            )
    current_identity_authority_keys = {
        "schema",
        "binding_source",
        "registry_bundle_fingerprint",
        "parent",
        "daughters",
        "fingerprint",
    }
    current_identity_policy_keys = {
        "schema",
        "resolution",
        "physical_identical_groups",
        "statistics_divisor_scope",
        "fingerprint",
    }
    current_identity_binding_keys = {
        "slot_id",
        "slot_position",
        "particle_id",
        "registry_key",
        "registry_fingerprint",
        "multiplet_component_id",
        "canonical_component_id",
        "particle_assignment",
        "quantum_numbers",
        "net_flavor",
        "identity_resolution",
    }
    if set(identity_authority) != current_identity_authority_keys:
        raise _Module9TypedError(
            "module8_identity_authority_not_closed",
            "Module 8 particle identity authority is not current closed-schema",
        )
    if set(policy) != current_identity_policy_keys:
        raise _Module9TypedError(
            "module8_identity_policy_not_closed",
            "Module 8 physical identity policy is not current closed-schema",
        )
    resolution = str(raw_mode["identical_particle_resolution"])
    if resolution != str(policy["resolution"]):
        raise _Module9TypedError(
            "physical_identity_resolution_mismatch",
            "Module 8 ordered mode and physical identity policy disagree",
        )
    if resolution not in {
        "resolved_in_spin_input",
        "deferred_to_component_expansion",
    }:
        raise _Module9TypedError(
            "physical_identity_resolution_invalid",
            "Module 8 physical identical-particle resolution is invalid",
        )
    if resolution == "deferred_to_component_expansion" and raw_mode.get(
        "physical_identical_groups", []
    ):
        raise _Module9TypedError(
            "deferred_identity_has_physical_groups",
            "deferred component identity cannot preload physical identical groups",
        )

    raw_flavor_physical_groups = channel_map.get(
        "physical_identical_groups", []
    )
    raw_spin_physical_groups = raw_mode.get("physical_identical_groups", [])
    policy_physical_groups = policy.get("physical_identical_groups", [])
    if not all(
        isinstance(value, list)
        for value in (
            raw_flavor_physical_groups,
            raw_spin_physical_groups,
            policy_physical_groups,
        )
    ):
        raise _Module9TypedError(
            "physical_identical_membership_mismatch",
            "flavor or spin physical-identical membership is malformed",
        )

    def normalized_physical_groups(
        rows: Sequence[object], *, flavor: bool
    ) -> List[Dict[str, object]]:
        normalized = []
        seen_group_ids = set()
        for row in rows:
            if not isinstance(row, Mapping):
                raise _Module9TypedError(
                    "physical_identical_membership_mismatch",
                    "one physical-identical membership row is malformed",
                )
            group_id = str(row.get("group_id", ""))
            positions = row.get(
                "member_final_positions" if flavor else "slots", []
            )
            if (
                not group_id
                or group_id in seen_group_ids
                or not isinstance(positions, list)
                or len(positions) < 2
                or any(isinstance(value, bool) for value in positions)
            ):
                raise _Module9TypedError(
                    "physical_identical_membership_mismatch",
                    "physical-identical group IDs or ordered slots are invalid",
                )
            seen_group_ids.add(group_id)
            normalized.append(
                {
                    "group_id": group_id,
                    "slots": [int(value) for value in positions],
                    "statistics": str(row.get("statistics", "")),
                    "canonical_component_id": str(
                        row.get("canonical_component_id", "")
                    ),
                }
            )
        return sorted(normalized, key=lambda row: str(row["group_id"]))

    flavor_physical_groups = normalized_physical_groups(
        raw_flavor_physical_groups, flavor=True
    )
    spin_physical_groups = normalized_physical_groups(
        raw_spin_physical_groups, flavor=False
    )
    policy_groups = normalized_physical_groups(
        policy_physical_groups, flavor=False
    )
    if (
        flavor_physical_groups != spin_physical_groups
        or spin_physical_groups != policy_groups
    ):
        raise _Module9TypedError(
            "physical_identical_membership_mismatch",
            "flavor and spin branches disagree on complete physical-identical group ID, component, statistics, or ordered membership",
            details={
                "flavor_physical_identical_groups": flavor_physical_groups,
                "spin_physical_identical_groups": spin_physical_groups,
                "policy_physical_identical_groups": policy_groups,
            },
        )

    parent_binding = identity_authority["parent"]
    daughter_bindings = identity_authority["daughters"]
    if not isinstance(parent_binding, Mapping) or not isinstance(
        daughter_bindings, list
    ):
        raise _Module9TypedError(
            "particle_identity_binding_malformed",
            "Module 8 particle identity bindings are malformed",
        )
    if set(parent_binding) != current_identity_binding_keys:
        raise _Module9TypedError(
            "parent_identity_binding_not_closed",
            "Module 8 parent identity binding is not current closed-schema",
        )
    if str(parent_binding["particle_id"]) != flavor_parent_id:
        raise _Module9TypedError(
            "parent_canonical_identity_mismatch",
            "flavor and spin parent canonical identities disagree",
        )
    identity_catalog = channel_map.get("component_identity_catalog", {})
    if not isinstance(identity_catalog, Mapping) or identity_catalog.get(
        "metadata_complete"
    ) is not True:
        raise _Module9TypedError(
            "canonical_component_metadata_incomplete",
            "Module 8 current schema requires complete canonical component quantum metadata",
        )
    authority_bundle_fingerprint = str(
        identity_authority.get("registry_bundle_fingerprint", "")
    )
    catalog_bundle_fingerprint = str(
        identity_catalog.get("registry_bundle_fingerprint", "")
    )
    if (
        not authority_bundle_fingerprint
        or not catalog_bundle_fingerprint
        or authority_bundle_fingerprint != catalog_bundle_fingerprint
    ):
        raise _Module9TypedError(
            "registry_bundle_fingerprint_mismatch",
            "flavor and spin branches bind different particle registries",
        )

    catalog_tensors = identity_catalog.get("tensors", {})
    if not isinstance(catalog_tensors, Mapping):
        raise _Module9TypedError(
            "component_identity_catalog_malformed",
            "flavor component-identity catalog is malformed",
        )

    def validate_registry_binding(
        binding: Mapping[str, object],
        flavor_slot: Mapping[str, object],
        *,
        stage: str,
        position: int,
    ) -> None:
        tensor_name = str(flavor_slot.get("tensor_name", ""))
        tensor_identity = catalog_tensors.get(tensor_name)
        if not isinstance(tensor_identity, Mapping):
            raise _Module9TypedError(
                "flavor_slot_registry_identity_missing",
                f"{stage} flavor slot {position} has no registry identity",
            )
        comparisons = {
            "particle_id": (
                str(flavor_slot.get("particle_id", "")),
                str(binding.get("particle_id", "")),
            ),
            "registry_key": (
                str(tensor_identity.get("registry_key", "")),
                str(binding.get("registry_key", "")),
            ),
            "registry_fingerprint": (
                str(tensor_identity.get("registry_fingerprint", "")),
                str(binding.get("registry_fingerprint", "")),
            ),
        }
        for field, (flavor_value, spin_value) in comparisons.items():
            if flavor_value != spin_value:
                raise _Module9TypedError(
                    f"{stage}_{field}_mismatch",
                    f"flavor and spin {stage} {field} disagree at slot {position}",
                    details={
                        "stage": stage,
                        "slot_position": position,
                        "field": field,
                        "flavor_value": flavor_value,
                        "spin_value": spin_value,
                    },
                )
        flavor_component = str(flavor_slot.get("multiplet_component", ""))
        spin_component_raw = binding.get("multiplet_component_id")
        spin_component = (
            str(spin_component_raw) if spin_component_raw is not None else ""
        )
        if bool(flavor_component) != bool(spin_component):
            raise _Module9TypedError(
                f"{stage}_component_resolution_mismatch",
                f"flavor and spin {stage} component resolution disagree at slot {position}",
            )
        if not flavor_component:
            if str(binding.get("identity_resolution", "")) == "resolved_component":
                raise _Module9TypedError(
                    f"{stage}_component_resolution_mismatch",
                    f"spin {stage} slot {position} resolves a component that flavor leaves open",
                )
            return
        if flavor_component != spin_component:
            raise _Module9TypedError(
                f"{stage}_multiplet_component_mismatch",
                f"flavor and spin {stage} multiplet components disagree at slot {position}",
            )
        component_rows = tensor_identity.get("components", {})
        canonical = (
            component_rows.get(flavor_component)
            if isinstance(component_rows, Mapping)
            else None
        )
        if not isinstance(canonical, Mapping):
            raise _Module9TypedError(
                f"{stage}_canonical_component_missing",
                f"flavor {stage} component has no canonical registry row",
            )
        expected_quantum = canonical.get("quantum_numbers", {})
        binding_quantum = binding.get("quantum_numbers", {})
        expected_flavor = canonical.get("flavor_vector", {})
        binding_flavor = binding.get("net_flavor", {})
        expected_assignment = str(
            canonical.get("particle_or_antiparticle", "")
        )
        if (
            str(canonical.get("canonical_component_id", ""))
            != str(binding.get("canonical_component_id", ""))
            or expected_assignment != str(binding.get("particle_assignment", ""))
            or not isinstance(expected_quantum, Mapping)
            or not isinstance(binding_quantum, Mapping)
            or not isinstance(expected_flavor, Mapping)
            or not isinstance(binding_flavor, Mapping)
            or {
                "charge": expected_quantum.get("electric_charge"),
                "baryon_number": expected_quantum.get("baryon_number"),
                "strangeness": expected_quantum.get("strangeness"),
                "charm": expected_quantum.get("charm"),
                "bottomness": expected_quantum.get("bottom"),
            }
            != dict(binding_quantum)
            or dict(expected_flavor) != dict(binding_flavor)
        ):
            raise _Module9TypedError(
                f"{stage}_canonical_component_metadata_mismatch",
                f"flavor and spin {stage} canonical component metadata disagree",
                details={"stage": stage, "slot_position": position},
            )

    if int(parent_binding["slot_position"]) != 0 or str(
        parent_binding["slot_id"]
    ) != flavor_parent_id:
        raise _Module9TypedError(
            "parent_slot_identity_mismatch",
            "Module 8 parent binding does not name the ordered flavor parent slot",
        )
    validate_registry_binding(
        parent_binding,
        initial_slots[0],
        stage="parent",
        position=0,
    )
    # The current binding list is the canonical daughter-slot ordering and
    # every slot-position/identity field is mandatory.
    normalized_daughters = list(daughter_bindings)
    if any(not isinstance(row, Mapping) for row in normalized_daughters):
        raise _Module9TypedError(
            "daughter_identity_binding_malformed",
            "Module 8 daughter identity bindings must be current records",
        )
    if len(normalized_daughters) != len(ordered_flavor_ids):
        raise _Module9TypedError(
            "daughter_identity_binding_count_mismatch",
            "flavor and spin daughter identity binding counts disagree",
        )
    for position, (binding, flavor_slot) in enumerate(
        zip(normalized_daughters, sorted(
            [item for item in final_slots if isinstance(item, Mapping)],
            key=lambda item: int(item.get("position", -1)),
        ))
    ):
        if set(binding) != current_identity_binding_keys:
            raise _Module9TypedError(
                "daughter_identity_binding_not_closed",
                "Module 8 daughter identity binding is not current closed-schema",
                details={"slot_position": position},
            )
        declared_position = binding["slot_position"]
        if int(declared_position) != position:
            raise _Module9TypedError(
                "daughter_slot_position_mismatch",
                "Module 8 daughter identity bindings are not in ordered slot positions",
            )
        binding_slot_id = str(binding["slot_id"])
        flavor_particle_id = str(flavor_slot.get("particle_id", ""))
        if binding_slot_id != flavor_particle_id:
            raise _Module9TypedError(
                "daughter_slot_identity_mismatch",
                "Module 8 daughter slot ID disagrees with the flavor particle ID",
                details={
                    "slot_position": position,
                    "flavor_particle_id": flavor_particle_id,
                    "spin_slot_id": binding_slot_id,
                },
            )
        validate_registry_binding(
            binding,
            flavor_slot,
            stage="daughter",
            position=position,
        )


def _flavor_spin_identity_boundary_certificate(
    ordered_template: Mapping[str, object],
    module8_handoff: Mapping[str, object],
) -> Dict[str, object]:
    """Validate flavor/spin identity once, before component enumeration."""

    _validate_module8_permutation_match(ordered_template, module8_handoff)
    slots = ordered_template.get("ordered_slots", {})
    mode = module8_handoff.get("ordered_mode", {})
    identity = module8_handoff.get("particle_identity_authority", {})
    slot_action = _module8_slot_action_source(module8_handoff)
    if not all(
        isinstance(value, Mapping) for value in (slots, mode, identity, slot_action)
    ):
        raise _Module9TypedError(
            "flavor_spin_boundary_authority_missing",
            "flavor--spin identity boundary lost one of its producing authorities",
        )
    initial = sorted(
        [row for row in slots.get("initial", []) if isinstance(row, Mapping)],
        key=lambda row: int(row.get("position", -1)),
    )
    final = sorted(
        [row for row in slots.get("final", []) if isinstance(row, Mapping)],
        key=lambda row: int(row.get("position", -1)),
    )
    payload: Dict[str, object] = {
        "schema": MODULE9_FLAVOR_SPIN_BOUNDARY_SCHEMA,
        "sealed": True,
        "validation_point": "before_physical_component_enumeration",
        "ordered_template_fingerprint": str(
            ordered_template.get("fingerprint", "")
        ),
        "module8_handoff_fingerprint": _fingerprint(module8_handoff),
        "module8_particle_identity_authority_ref": (
            str(identity.get("fingerprint", "")) or _fingerprint(identity)
        ),
        "module8_slot_permutation_authority_ref": (
            str(slot_action.get("fingerprint", "")) or _fingerprint(slot_action)
        ),
        "flavor_component_identity_catalog_ref": str(
            ordered_template.get("component_identity_catalog", {}).get(
                "fingerprint", ""
            )
        ),
        "parent_particle_id": str(initial[0].get("particle_id", "")),
        "parent_slot_position": int(initial[0].get("position", -1)),
        "ordered_daughter_particle_ids": [
            str(row.get("particle_id", "")) for row in final
        ],
        "ordered_daughter_slot_positions": [
            int(row.get("position", -1)) for row in final
        ],
        "canonical_identity_fields_validated": [
            "particle_id",
            "multiplet_component_id",
            "canonical_component_id",
            "particle_assignment",
            "charge",
            "baryon_number",
            "strangeness",
            "charm",
            "bottomness",
            "net_flavor",
            "registry_key",
            "registry_fingerprint",
            "slot_position",
            "physical_identical_membership",
        ],
        "physical_identical_groups_validated": copy.deepcopy(
            ordered_template.get("physical_identical_groups", [])
        ),
        "passed": True,
    }
    payload["fingerprint"] = _fingerprint(payload)
    return payload


def _module8_slot_action_source(
    module8_handoff: Mapping[str, object],
) -> Mapping[str, object]:
    schema = str(module8_handoff.get("schema", ""))
    key = "slot_permutation_authority"
    authority = module8_handoff.get(key)
    if not isinstance(authority, Mapping):
        raise _Module9TypedError(
            "slot_permutation_authority_missing",
            "Module 8 handoff has no complete slot-permutation authority",
        )
    if schema != "su3-module8-transient-handoff":
        raise _Module9TypedError(
            "module8_handoff_schema_mismatch",
            "Module 8 handoff does not use the current schema",
        )
    if authority.get("schema") != "su3-slot-permutation-authority":
        raise _Module9TypedError(
            "slot_permutation_authority_schema_mismatch",
            "Module 8 slot-permutation authority schema is unsupported",
        )
    return authority


_NAMESPACE_SUBSTITUTION_RULE = "append_structural_wave_id"


def _wave_compatibility_key(
    term: Mapping[str, object],
    *,
    ordered_flavor_template_fingerprint: str,
    total_permutation_action_fingerprint: str,
) -> Dict[str, object]:
    """Return the complete key that authorizes flavor-geometry reuse."""

    source_sector_fingerprint = str(
        term.get("source_sector_fingerprint", "")
    )
    kpw_support_fingerprint = str(
        term.get("kpw_support_fingerprint", "")
    )
    if (
        not source_sector_fingerprint
        or not ordered_flavor_template_fingerprint
        or not kpw_support_fingerprint
        or not total_permutation_action_fingerprint
    ):
        raise ValueError(
            "wave compatibility key lost its source-sector, ordered-template, "
            "KPW-support, or total-permutation authority"
        )
    return {
        "source_sector_fingerprint": source_sector_fingerprint,
        "ordered_flavor_template_fingerprint": (
            ordered_flavor_template_fingerprint
        ),
        "kpw_support_fingerprint": kpw_support_fingerprint,
        "total_permutation_action_fingerprint": (
            total_permutation_action_fingerprint
        ),
    }


def _build_flavor_lift_authority(
    channel_map: Mapping[str, object],
    *,
    waves: Sequence[Mapping[str, object]],
    total_permutation_action_fingerprint: str,
    short_distance_sources: Mapping[str, Mapping[str, object]],
) -> Tuple[Dict[str, object], Dict[str, str]]:
    """Store one validated flavor map and only wave-local rename views."""

    ordered_template_fingerprint = str(
        channel_map.get("ordered_template_fingerprint", "")
    )
    channel_map_fingerprint = str(channel_map.get("fingerprint", ""))
    if not ordered_template_fingerprint or not channel_map_fingerprint:
        raise ValueError(
            "ordered channel map lost its ordered-template authority"
        )
    block_builders: Dict[str, Dict[str, object]] = {}
    geometry_catalog: Dict[str, Dict[str, object]] = {}
    channel_geometry_ids: Dict[str, str] = {}
    base_namespace_owner: Dict[str, str] = {}
    seen_channel_ids = set()

    for channel in channel_map.get("channels", []):
        if not isinstance(channel, Mapping):
            raise ValueError("ordered channel-map entry is malformed")
        channel_id = str(channel.get("channel_id", ""))
        if not channel_id or channel_id in seen_channel_ids:
            raise ValueError("ordered channel IDs are empty or duplicated")
        seen_channel_ids.add(channel_id)
        terms = [
            term
            for term in channel.get("terms", [])
            if isinstance(term, Mapping)
        ]
        term_block_ids: List[str] = []
        for term in terms:
            source = short_distance_sources.get(
                str(term.get("short_distance_source_fingerprint", ""))
            )
            if source is None:
                raise ValueError(
                    "ordered channel term has no canonical short-distance source"
                )
            compatibility_key = _wave_compatibility_key(
                term,
                ordered_flavor_template_fingerprint=(
                    ordered_template_fingerprint
                ),
                total_permutation_action_fingerprint=(
                    total_permutation_action_fingerprint
                ),
            )
            block_id = _fingerprint(compatibility_key)
            term_block_ids.append(block_id)
            builder = block_builders.setdefault(
                block_id,
                {
                    "compatibility_key": compatibility_key,
                    "base_ids": set(),
                    "term_occurrence_count": 0,
                },
            )
            base_id = str(term.get("reduced_coefficient_id", ""))
            if not base_id:
                raise ValueError(
                    "ordered flavor term has no reduced-coefficient ID"
                )
            previous_block = base_namespace_owner.get(base_id)
            if previous_block is not None and previous_block != block_id:
                raise ValueError(
                    "one reduced-coefficient namespace was reused across "
                    "incompatible flavor/KPW/permutation blocks"
                )
            base_namespace_owner[base_id] = block_id
            builder["base_ids"].add(base_id)
            builder["term_occurrence_count"] = int(
                builder["term_occurrence_count"]
            ) + 1

        # One geometry per ordered channel; the unique channel ID names it.
        geometry_id = f"flavor-geometry:{channel_id}"
        geometry: Dict[str, object] = {
            "schema": MODULE9_FLAVOR_GEOMETRY_SCHEMA,
            "geometry_id": geometry_id,
            "channel_id": channel_id,
            "terms": copy.deepcopy(terms),
            "term_compatibility_block_ids": list(term_block_ids),
            "term_count": len(terms),
        }
        geometry_catalog[geometry_id] = geometry
        channel_geometry_ids[channel_id] = geometry_id

    compatibility_blocks: Dict[str, Dict[str, object]] = {}
    for block_id in sorted(block_builders):
        builder = block_builders[block_id]
        block: Dict[str, object] = {
            "schema": MODULE9_COMPATIBILITY_BLOCK_SCHEMA,
            "compatibility_block_id": block_id,
            "compatibility_key": copy.deepcopy(
                builder["compatibility_key"]
            ),
            "base_reduced_coefficient_ids": sorted(builder["base_ids"]),
            "namespace_substitution_rule": _NAMESPACE_SUBSTITUTION_RULE,
            "term_occurrence_count": int(
                builder["term_occurrence_count"]
            ),
        }
        block["fingerprint"] = _fingerprint(block)
        compatibility_blocks[block_id] = block

    finite_wave_ids = []
    namespace_views: Dict[str, Dict[str, object]] = {}
    for wave in waves:
        wave_id = str(wave.get("wave_id", ""))
        if not wave_id or wave_id in finite_wave_ids:
            raise ValueError("Module 8 finite wave IDs are empty or duplicated")
        finite_wave_ids.append(wave_id)
        for block_id, block in compatibility_blocks.items():
            view_id = _fingerprint(
                {
                    "compatibility_block_id": block_id,
                    "wave_id": wave_id,
                }
            )
            view: Dict[str, object] = {
                "schema": MODULE9_NAMESPACE_VIEW_SCHEMA,
                "namespace_view_id": view_id,
                "compatibility_block_id": block_id,
                "wave_id": wave_id,
            }
            view["fingerprint"] = _fingerprint(view)
            namespace_views[view_id] = view

    authority: Dict[str, object] = {
        "schema": MODULE9_FLAVOR_LIFT_AUTHORITY_SCHEMA,
        "ordered_channel_map_fingerprint": channel_map_fingerprint,
        "ordered_flavor_template_fingerprint": ordered_template_fingerprint,
        "total_permutation_action_fingerprint": (
            total_permutation_action_fingerprint
        ),
        "flavor_geometries": geometry_catalog,
        "compatibility_blocks": compatibility_blocks,
        "coefficient_namespace_views": namespace_views,
        "finite_wave_ids": finite_wave_ids,
        "reduced_coefficient_origins": copy.deepcopy(channel_map["reduced_coefficient_origins"]),
        "reduced_coefficient_wave_support": copy.deepcopy(channel_map["reduced_coefficient_wave_support"]),
        "reduced_coefficient_contractions": copy.deepcopy(channel_map["reduced_coefficient_contractions"]),
        "physical_parameter_reductions": copy.deepcopy(channel_map["physical_parameter_reductions"]),
        "global_parameter_basis": copy.deepcopy(channel_map.get("global_parameter_basis")),
    }
    return authority, channel_geometry_ids


def _namespace_view_ids_for_geometry(
    authority: Mapping[str, object],
    *,
    geometry_id: str,
    wave_id: str,
) -> List[str]:
    geometries = authority.get("flavor_geometries", {})
    views = authority.get("coefficient_namespace_views", {})
    if not isinstance(geometries, Mapping) or not isinstance(views, Mapping):
        raise ValueError("flavor-lift catalogs are malformed")
    geometry = geometries.get(geometry_id)
    if not isinstance(geometry, Mapping):
        raise ValueError("finite wave references an unknown flavor geometry")
    required_blocks = sorted(
        set(
            map(
                str,
                geometry.get("term_compatibility_block_ids", []),
            )
        )
    )
    output = []
    for block_id in required_blocks:
        view_id = _fingerprint(
            {
                "compatibility_block_id": block_id,
                "wave_id": wave_id,
            }
        )
        view = views.get(view_id)
        if (
            not isinstance(view, Mapping)
            or str(view.get("compatibility_block_id", "")) != block_id
            or str(view.get("wave_id", "")) != wave_id
        ):
            raise ValueError(
                "finite wave lacks a namespace view for one compatibility block"
            )
        output.append(view_id)
    return output


def _lift_channel_map_to_waves_core(
    channel_map: Mapping[str, object],
    module8_handoff: Mapping[str, object],
    *,
    module8_run: object,
) -> Dict[str, object]:
    """Bind one validated flavor map to independent lazy wave namespaces."""

    if channel_map.get("schema") != MODULE9_CHANNEL_SCHEMA:
        raise ValueError("unsupported ordered channel-map schema")
    if channel_map.get("short_distance_factors_explicit") is not True:
        raise ValueError("ordered channel map lost explicit CKM/Wilson factors")
    short_distance_sources = _short_distance_source_refs(channel_map)
    boundary_certificate = channel_map[
        "flavor_spin_identity_boundary_certificate"
    ]
    module8_handoff_fingerprint = _module8_live_handoff(module8_run)[1]
    waves, wave_generator = _module8_wave_source(module8_run)
    permutation_action = _module8_slot_action_source(module8_handoff)
    permutation_fingerprint = _fingerprint(permutation_action)
    flavor_authority, channel_geometry_ids = _build_flavor_lift_authority(
        channel_map,
        waves=waves,
        total_permutation_action_fingerprint=permutation_fingerprint,
        short_distance_sources=short_distance_sources,
    )
    finite_wave_catalog = {
        str(wave.get("wave_id", "")): _freeze_runtime_authority(wave)
        for wave in waves
        if isinstance(wave, Mapping)
    }
    lifted_channels = []
    for channel in channel_map.get("channels", []):
        if not isinstance(channel, Mapping):
            continue
        channel_id = str(channel.get("channel_id", ""))
        geometry_id = channel_geometry_ids.get(channel_id)
        if not geometry_id:
            raise ValueError("ordered channel has no validated flavor geometry")
        wave_refs = []
        for wave in waves:
            wave_id = str(wave.get("wave_id", ""))
            if not wave_id:
                raise ValueError("Module 8 wave ID is empty")
            namespace_view_ids = _namespace_view_ids_for_geometry(
                flavor_authority,
                geometry_id=geometry_id,
                wave_id=wave_id,
            )
            wave_refs.append(
                {
                    "wave_id": wave_id,
                    "flavor_geometry_id": geometry_id,
                    "namespace_view_ids": namespace_view_ids,
                }
            )
        lifted_channel = {
            "channel_id": channel_id,
            "initial": copy.deepcopy(channel.get("initial", [])),
            "final_ordered": copy.deepcopy(
                channel.get("final_ordered", [])
            ),
            "flavor_geometry_id": geometry_id,
        }
        if wave_generator is None:
            lifted_channel["finite_wave_refs"] = wave_refs
        else:
            geometry = flavor_authority.get(
                "flavor_geometries", {}
            ).get(geometry_id)
            if not isinstance(geometry, Mapping):
                raise ValueError(
                    "lazy lifted channel lost its flavor geometry"
                )
            lifted_channel["lazy_wave_ref"] = {
                "flavor_geometry_id": geometry_id,
                "compatibility_block_ids": sorted(
                    set(
                        map(
                            str,
                            geometry.get(
                                "term_compatibility_block_ids", []
                            ),
                        )
                    )
                ),
            }
        lifted_channels.append(lifted_channel)
    payload: Dict[str, object] = {
        "schema": MODULE9_LIFTED_SCHEMA,
        "status": "pending_user_review",
        "ordered_channel_map_fingerprint": str(
            channel_map.get("fingerprint", "")
        ),
        "module8_handoff_fingerprint": module8_handoff_fingerprint,
        "permutation_groups": copy.deepcopy(
            channel_map.get("permutation_groups", [])
        ),
        "kpw_permutation_commutation": copy.deepcopy(
            channel_map.get("kpw_permutation_commutation", {})
        ),
        "slot_permutation_authority": copy.deepcopy(
            dict(permutation_action)
        ),
        "flavor_spin_identity_boundary_certificate": dict(
            boundary_certificate
        ),
        "physical_component_census_authority": copy.deepcopy(
            channel_map.get("physical_component_census_authority", {})
        ),
        "integrated_private_stage_certificate_digest": copy.deepcopy(
            channel_map.get("integrated_private_stage_certificate_digest", {})
        ),
        "wave_lift_mode": (
            "finite_explicit"
            if wave_generator is None
            else "lazy_untruncated_jacobi"
        ),
        "module8_finite_wave_catalog": finite_wave_catalog,
        "module8_lazy_wave_generator": wave_generator,
        "short_distance_sources": channel_map["short_distance_sources"],
        "flavor_lift_authority": flavor_authority,
        "short_distance_factors_explicit": True,
        "finite_total_rank_reported": wave_generator is None,
        "channels": lifted_channels,
    }
    # Labelled by the channel map and Module 8 handoff it lifts; the lifted content is not hashed.
    payload["fingerprint"] = (
        f"{MODULE9_LIFTED_SCHEMA}:{payload['ordered_channel_map_fingerprint']}:{module8_handoff_fingerprint}"
    )
    return payload


def _lift_channel_map_to_waves_same_run(
    channel_map: Mapping[str, object],
    module8_handoff: Mapping[str, object],
    module8_run: object,
) -> Dict[str, object]:
    return _lift_channel_map_to_waves_core(
        channel_map,
        module8_handoff,
        module8_run=module8_run,
    )


def _group_permutations(
    groups: Sequence[Mapping[str, object]],
) -> List[Tuple[Dict[int, int], int, Dict[str, List[int]]]]:
    if not groups:
        return [({}, 1, {})]
    choices = []
    for group in groups:
        positions = [int(item) for item in group.get("member_final_positions", [])]
        sign = int(group.get("exchange_sign", 1))
        rows = []
        for permutation in permutations(range(len(positions))):
            mapping = {
                positions[index]: positions[permutation[index]]
                for index in range(len(positions))
            }
            rows.append(
                (
                    mapping,
                    1 if sign == 1 else _permutation_parity(permutation),
                    {str(group.get("group_id", "")): list(permutation)},
                )
            )
        choices.append(rows)
    output = []
    for selected in product(*choices):
        mapping: Dict[int, int] = {}
        sign = 1
        labels: Dict[str, List[int]] = {}
        for submapping, subsign, sublabels in selected:
            mapping.update(submapping)
            sign *= subsign
            labels.update(sublabels)
        output.append((mapping, sign, labels))
    return output


def _compose_slot_actions(
    left: Tuple[int, ...], right: Tuple[int, ...]
) -> Tuple[int, ...]:
    """Compose pullbacks: apply ``left`` and then ``right``."""

    return tuple(left[right[index]] for index in range(len(left)))


def _generator_words(
    final_count: int,
    permutation_representation: Mapping[str, object],
) -> Dict[Tuple[int, ...], Dict[str, object]]:
    raw_generators = permutation_representation.get("generators", [])
    if not isinstance(raw_generators, list):
        raise ValueError("Module 8 permutation generators are malformed")
    generators = []
    for raw_generator in raw_generators:
        if not isinstance(raw_generator, Mapping):
            raise ValueError("Module 8 permutation generator is malformed")
        permutation = raw_generator.get("slot_permutation", [])
        if (
            not isinstance(permutation, list)
            or len(permutation) != final_count
            or sorted(permutation) != list(range(final_count))
        ):
            raise ValueError("Module 8 slot permutation has the wrong degree")
        generators.append(
            (
                tuple(int(item) for item in permutation),
                str(raw_generator.get("generator_id", "")),
                int(raw_generator.get("statistics_sign", 0)),
                copy.deepcopy(dict(raw_generator)),
            )
        )
    identity = tuple(range(final_count))
    words: Dict[Tuple[int, ...], Dict[str, object]] = {
        identity: {
            "generator_ids": [],
            "statistics_sign": 1,
            "generator_records": [],
        }
    }
    frontier = [identity]
    while frontier:
        current = frontier.pop(0)
        current_word = words[current]
        for permutation, generator_id, sign, generator_record in generators:
            composed = _compose_slot_actions(current, permutation)
            if composed in words:
                continue
            words[composed] = {
                "generator_ids": [
                    *current_word["generator_ids"],
                    generator_id,
                ],
                "statistics_sign": int(current_word["statistics_sign"]) * sign,
                "generator_records": [
                    *current_word["generator_records"],
                    generator_record,
                ],
            }
            frontier.append(composed)
    return words


_SYNCHRONIZED_SLOT_ACTION_DOMAINS = (
    "flavor_component_assignment",
    "momenta",
    "jacobi_coordinates",
    "helicities",
    "spin_frames",
    "wave_keys",
    "flavor_terms",
    "kpw_support",
)


def _build_slot_permutation_authority(
    groups: Sequence[Mapping[str, object]],
    *,
    final_count: int,
    module8_authority: Mapping[str, object],
) -> Tuple[Dict[str, object], Dict[str, Dict[str, object]]]:
    """Seal the full slot group once and share its action records by ID."""

    rows = _group_permutations(groups)
    words = _generator_words(final_count, module8_authority)
    elements = []
    action_catalog: Dict[str, Dict[str, object]] = {}
    for mapping, statistics_sign, labels in rows:
        full_action = tuple(mapping.get(index, index) for index in range(final_count))
        word = words.get(full_action)
        if word is None:
            raise ValueError(
                "Module 8 generators do not generate the complete declared slot group"
            )
        if int(word.get("statistics_sign", 0)) != statistics_sign:
            raise ValueError(
                "Module 8 and flavor statistics signs disagree for a slot action"
            )
        action_id = _fingerprint(
            {
                "slot_permutation": list(full_action),
                "statistics_sign": statistics_sign,
                "generator_word": word.get("generator_ids", []),
            }
        )
        action_record: Dict[str, object] = {
            "action_id": action_id,
            "slot_permutation": list(full_action),
            "statistics_sign": statistics_sign,
            "generator_word": copy.deepcopy(word.get("generator_ids", [])),
            "generator_records": copy.deepcopy(
                word.get("generator_records", [])
            ),
            "synchronized_domains": list(_SYNCHRONIZED_SLOT_ACTION_DOMAINS),
        }
        action_record["fingerprint"] = _fingerprint(action_record)
        action_catalog[action_id] = _freeze_runtime_authority(action_record)
        elements.append(
            {
                "action_id": action_id,
                "slot_permutation": list(full_action),
                "statistics_sign": statistics_sign,
                "group_labels": copy.deepcopy(labels),
            }
        )
    elements.sort(key=lambda row: tuple(row["slot_permutation"]))
    if len(elements) != len(
        {tuple(row["slot_permutation"]) for row in elements}
    ):
        raise ValueError("slot-permutation authority contains duplicate elements")
    declared_group_order = module8_authority.get("group_order")
    if declared_group_order is not None and int(declared_group_order) != len(elements):
        raise ValueError(
            "Module 8 and flavor branches disagree on full slot-group order"
        )
    raw_elements = module8_authority.get("elements")
    if isinstance(raw_elements, list) and raw_elements:
        module8_elements = set()
        for row in raw_elements:
            permutation = (
                row.get("slot_permutation") if isinstance(row, Mapping) else row
            )
            if not isinstance(permutation, list):
                raise ValueError("Module 8 slot-group element is malformed")
            module8_elements.add(tuple(map(int, permutation)))
        if module8_elements != {
            tuple(row["slot_permutation"]) for row in elements
        }:
            raise ValueError(
                "Module 8 and flavor branches have different full slot groups"
            )
    compact_groups = [
        {
            "group_id": str(group.get("group_id", "")),
            "member_final_positions": sorted(
                map(
                    int,
                    group.get("member_final_positions", []),
                )
            ),
            "statistics": str(group.get("statistics", "")),
            "exchange_sign": int(group.get("exchange_sign", 1)),
        }
        for group in groups
    ]
    payload: Dict[str, object] = {
        "schema": MODULE9_SLOT_PERMUTATION_AUTHORITY_SCHEMA,
        "sealed": True,
        "final_slot_count": final_count,
        "group_order": len(elements),
        "exchangeable_slot_groups": compact_groups,
        "elements": elements,
        "action_record_refs": {
            action_id: str(record["fingerprint"])
            for action_id, record in sorted(action_catalog.items())
        },
        "synchronized_domains": list(_SYNCHRONIZED_SLOT_ACTION_DOMAINS),
        "statistics_projection_role": "none",
        "phase_space_divisor_role": "none",
        "module8_authority_fingerprint": (
            str(module8_authority.get("fingerprint", ""))
            or _fingerprint(module8_authority)
        ),
    }
    payload["fingerprint"] = _fingerprint(payload)
    return payload, action_catalog


def _channel_physical_identical_stabilizer(
    final_components: Tuple[str, ...],
    slot_authority: Mapping[str, object],
) -> Dict[str, object]:
    """Derive one channel stabilizer from canonical component IDs."""

    if not final_components or any(
        not str(component_id) for component_id in final_components
    ):
        raise _Module9TypedError(
            "canonical_component_identity_missing",
            "physical channel has an empty canonical component ID",
        )
    if slot_authority.get("schema") != MODULE9_SLOT_PERMUTATION_AUTHORITY_SCHEMA:
        raise ValueError("physical stabilizer has no slot-group authority")
    elements = slot_authority.get("elements", [])
    if not isinstance(elements, list) or not elements:
        raise ValueError("slot-permutation authority has no elements")
    stabilizer_ids = []
    for element in elements:
        if not isinstance(element, Mapping):
            raise ValueError("slot-permutation element is malformed")
        permutation = element.get("slot_permutation", [])
        if not isinstance(permutation, list) or len(permutation) != len(
            final_components
        ):
            raise ValueError("slot-permutation element has the wrong degree")
        mapping = {
            position: int(source)
            for position, source in enumerate(permutation)
            if int(source) != position
        }
        if _permuted_component_tuple(final_components, mapping) == final_components:
            stabilizer_ids.append(str(element.get("action_id", "")))
    if not stabilizer_ids:
        raise ValueError("physical component assignment has no identity stabilizer")
    actual_groups = []
    multiplicity_divisor = 1
    for group in slot_authority.get("exchangeable_slot_groups", []):
        if not isinstance(group, Mapping):
            raise ValueError("slot-permutation group is malformed")
        positions = list(map(int, group.get("member_final_positions", [])))
        multiplicities: Dict[str, List[int]] = {}
        for position in positions:
            multiplicities.setdefault(final_components[position], []).append(position)
        for component_id, members in sorted(multiplicities.items()):
            if len(members) < 2:
                continue
            factor = factorial(len(members))
            multiplicity_divisor *= factor
            actual_groups.append(
                {
                    "exchangeable_group_id": str(group.get("group_id", "")),
                    "canonical_component_id": component_id,
                    "member_final_positions": members,
                    "multiplicity": len(members),
                    "factorial": factor,
                }
            )
    stabilizer_order = len(stabilizer_ids)
    group_order = int(slot_authority.get("group_order", 0))
    if stabilizer_order != multiplicity_divisor:
        raise ValueError(
            "physical stabilizer order disagrees with component multiplicities"
        )
    if group_order < stabilizer_order or group_order % stabilizer_order:
        raise ValueError("physical stabilizer does not divide the full slot group")
    payload: Dict[str, object] = {
        "schema": MODULE9_CHANNEL_STABILIZER_SCHEMA,
        "sealed": True,
        "slot_permutation_authority_ref": str(
            slot_authority.get("fingerprint", "")
        ),
        "canonical_component_ids": list(final_components),
        "stabilizer_action_ids": sorted(stabilizer_ids),
        "stabilizer_order": stabilizer_order,
        "orbit_size": group_order // stabilizer_order,
        "actual_identical_component_groups": actual_groups,
        "phase_space_divisor": stabilizer_order,
        "rate_application_count": 1,
        "amplitude_projection_count": 0,
        "factorial_applied_exactly_once": True,
    }
    payload["fingerprint"] = _fingerprint(payload)
    return payload


def _canonical_final_components(
    final_components: Tuple[str, ...],
    groups: Sequence[Mapping[str, object]],
) -> Tuple[str, ...]:
    canonical = list(final_components)
    for group in groups:
        positions = sorted(
            int(item) for item in group.get("member_final_positions", [])
        )
        values = sorted(final_components[position] for position in positions)
        for position, value in zip(positions, values):
            canonical[position] = value
    return tuple(canonical)


def _ast_rational_value(value: object) -> Fraction | None:
    if (
        not isinstance(value, Mapping)
        or value.get("op") != "rat"
        or set(value) != {"op", "numerator", "denominator"}
    ):
        return None
    numerator = value["numerator"]
    denominator = value["denominator"]
    if (
        isinstance(numerator, bool)
        or not isinstance(numerator, int)
        or isinstance(denominator, bool)
        or not isinstance(denominator, int)
        or denominator == 0
    ):
        return None
    return Fraction(numerator, denominator)


def _ast_rat(value: Fraction | int) -> Dict[str, object]:
    fraction = Fraction(value)
    return {
        "op": "rat",
        "numerator": fraction.numerator,
        "denominator": fraction.denominator,
    }


def _ast_mul(left: object, right: object) -> object:
    left_value = _ast_rational_value(left)
    right_value = _ast_rational_value(right)
    if left_value == 0 or right_value == 0:
        return _ast_rat(0)
    if left_value == 1:
        return copy.deepcopy(right)
    if right_value == 1:
        return copy.deepcopy(left)
    if left_value is not None and right_value is not None:
        return _ast_rat(left_value * right_value)
    return {
        "op": "mul",
        "args": [copy.deepcopy(left), copy.deepcopy(right)],
    }


def _ast_add(values: Sequence[object]) -> object:
    nonzero = [
        copy.deepcopy(value)
        for value in values
        if _ast_rational_value(value) != 0
    ]
    if not nonzero:
        return _ast_rat(0)
    if len(nonzero) == 1:
        return nonzero[0]
    if all(_ast_rational_value(value) is not None for value in nonzero):
        return _ast_rat(
            sum(
                (_ast_rational_value(value) for value in nonzero),
                Fraction(0),
            )
        )
    return {"op": "add", "args": nonzero}


def _canonical_wave_scalar(value: RadicalExpr) -> RadicalExpr:
    """Rationalize square-root denominators so composed recouplings cancel exactly."""
    result = RadicalExpr.zero()
    for radicand, coefficient in value.terms:
        result += (RadicalExpr.radical(Fraction(radicand.numerator * radicand.denominator))
                   * RadicalExpr.rational(coefficient / radicand.denominator))
    return result


def _wave_scalar_ast(value: RadicalExpr) -> object:
    terms = []
    for radicand, coefficient in value.terms:
        scalar = _ast_rat(coefficient)
        terms.append(scalar if radicand == 1 else _ast_mul(
            scalar, {"op": "sqrt", "arg": _ast_rat(radicand)}))
    return _ast_add(terms)


def _finite_wave_action_matrix(wave_count, generator_records):
    """Coefficient action T[target, source], with K_source(pi.x)=sum_target K_target(x) T[target,source]."""
    action = [[RadicalExpr.rational(int(i == j)) for j in range(wave_count)]
              for i in range(wave_count)]
    for generator in generator_records:
        basis = [[_canonical_wave_scalar(_exact_expr(x)) for x in row]
                 for row in generator["wave_matrix"]]
        # Slot tuples compose as p[q[i]]. The coefficient representation follows
        # that same order, so the next generator multiplies on the right.
        action = [[_canonical_wave_scalar(sum(
            (action[i][k] * basis[j][k] for k in range(wave_count)), RadicalExpr.zero()))
            for j in range(wave_count)] for i in range(wave_count)]
    return [[_wave_scalar_ast(value) for value in row] for row in action]


def _apply_generator_word_to_waves(waves, generator_records, *, action_matrix=None):
    """Express the complete slot pullback once in the unchanged common finite wave basis."""
    matrix = (_finite_wave_action_matrix(len(waves), generator_records)
              if action_matrix is None else action_matrix)
    output = []
    for target, row in zip(waves, matrix):
        wave = dict(target)
        wave["permutation_wave_mixture"] = [
            {"coefficient_ast": coefficient, "source_wave": source}
            for source, coefficient in zip(waves, row) if _ast_rational_value(coefficient) != 0
        ]
        wave["namespace_view_ids"] = []
        output.append(wave)
    return output


def _symmetrize_full_amplitude(
    lifted: Mapping[str, object],
) -> Dict[str, object]:
    """Apply the unnormalized complete Bose/Fermi permutation sum."""

    if lifted.get("schema") != MODULE9_LIFTED_SCHEMA:
        raise ValueError("unsupported lifted-wave-map schema")
    if lifted.get("short_distance_factors_explicit") is not True:
        raise ValueError("lifted amplitude lost its explicit CKM/Wilson factors")
    flavor_authority = lifted.get("flavor_lift_authority")
    if not isinstance(flavor_authority, Mapping):
        raise ValueError("lifted amplitude lost its flavor-lift authority")
    groups = [
        item
        for item in lifted.get("permutation_groups", [])
        if isinstance(item, Mapping)
    ]
    permutation_rows = _group_permutations(groups)
    module8_slot_authority = lifted.get("slot_permutation_authority", {})
    if not isinstance(module8_slot_authority, Mapping):
        raise ValueError("Module 8 slot-permutation authority is missing")
    raw_channels = [
        channel
        for channel in lifted.get("channels", [])
        if isinstance(channel, Mapping)
    ]
    finite_wave_catalog = lifted.get("module8_finite_wave_catalog")
    lazy_wave_generator = lifted.get("module8_lazy_wave_generator")
    if not isinstance(finite_wave_catalog, Mapping):
        raise ValueError("lifted Module 8 finite-wave catalog is malformed")
    final_counts = {
        len(
            [
                item
                for item in channel.get("final_ordered", [])
                if isinstance(item, Mapping)
            ]
        )
        for channel in raw_channels
    }
    if len(final_counts) > 1:
        raise ValueError("ordered channels do not have one final-slot count")
    final_count = module8_slot_authority.get("daughter_slot_count")
    if (
        isinstance(final_count, bool)
        or not isinstance(final_count, int)
        or final_count < 0
    ):
        raise ValueError("Module 8 daughter-slot count is malformed")
    if final_counts and next(iter(final_counts)) != final_count:
        raise ValueError(
            "ordered channels disagree with the Module 8 daughter-slot count"
        )
    slot_authority, action_catalog = _build_slot_permutation_authority(
        groups,
        final_count=final_count,
        module8_authority=module8_slot_authority,
    )
    action_by_permutation = {
        tuple(row["slot_permutation"]): str(row["action_id"])
        for row in slot_authority["elements"]
    }
    channel_lookup: Dict[
        Tuple[Tuple[str, ...], Tuple[str, ...]], Mapping[str, object]
    ] = {}
    orbit_keys = set()
    for channel in raw_channels:
        initial_components = tuple(
            str(item.get("component_id", ""))
            for item in channel.get("initial", [])
            if isinstance(item, Mapping)
        )
        final_components = tuple(
            str(item.get("component_id", ""))
            for item in channel.get("final_ordered", [])
            if isinstance(item, Mapping)
        )
        key = (initial_components, final_components)
        if key in channel_lookup:
            raise ValueError("ordered physical channel is duplicated")
        channel_lookup[key] = channel
        orbit_keys.add(
            (
                initial_components,
                _canonical_final_components(final_components, groups),
            )
        )

    grouped_channels: Dict[str, Dict[str, object]] = {}
    missing_zero_images = 0
    raw_image_count = 0
    for initial_components, canonical_components in sorted(orbit_keys):
        representative = next(
            channel
            for (initial, final), channel in channel_lookup.items()
            if initial == initial_components
            and _canonical_final_components(final, groups)
            == canonical_components
        )
        canonical_final = [
            dict(item)
            for item in representative.get("final_ordered", [])
            if isinstance(item, Mapping)
        ]
        canonical_identity_by_component: Dict[str, str] = {}
        for item in canonical_final:
            local_component_id = str(item.get("component_id", ""))
            canonical_component_id = str(
                item.get("canonical_component_id", "")
            )
            if not local_component_id or not canonical_component_id:
                raise _Module9TypedError(
                    "canonical_component_identity_missing",
                    "physical-channel construction requires a canonical component ID",
                )
            previous = canonical_identity_by_component.setdefault(
                local_component_id, canonical_component_id
            )
            if previous != canonical_component_id:
                raise _Module9TypedError(
                    "canonical_component_identity_inconsistent",
                    "one registry component maps to multiple canonical component IDs",
                )
        for position, component_id in enumerate(canonical_components):
            target = next(
                item
                for item in canonical_final
                if int(item.get("position", -1)) == position
            )
            target["component_id"] = component_id
            target["canonical_component_id"] = canonical_identity_by_component[
                component_id
            ]
        canonical_component_ids = tuple(
            str(item["canonical_component_id"])
            for item in sorted(
                canonical_final,
                key=lambda item: int(item.get("position", -1)),
            )
        )
        physical_id = (
            ",".join(initial_components)
            + "->"
            + ",".join(canonical_components)
        )
        physical = {
            "physical_channel_id": physical_id,
            "initial": copy.deepcopy(representative.get("initial", [])),
            "final_canonical": canonical_final,
            "permutation_addends": [],
            "physical_identical_stabilizer": (
                _channel_physical_identical_stabilizer(
                    canonical_component_ids, slot_authority
                )
            ),
        }
        for mapping, statistics_sign, permutation_labels in permutation_rows:
            full_action = tuple(mapping.get(index, index) for index in range(final_count))
            action_id = action_by_permutation.get(full_action)
            if not action_id:
                raise ValueError("complete slot action lost one permutation record")
            permuted_components = _permuted_component_tuple(
                canonical_components, mapping
            )
            source_channel = channel_lookup.get(
                (initial_components, permuted_components)
            )
            raw_image_count += 1
            if source_channel is None:
                missing_zero_images += 1
                continue
            source_wave_refs = source_channel.get("finite_wave_refs")
            lazy_wave_ref = source_channel.get("lazy_wave_ref")
            if isinstance(source_wave_refs, list) and isinstance(
                lazy_wave_ref, Mapping
            ):
                raise ValueError(
                    "one lifted channel cannot be finite and lazy"
                )
            physical["permutation_addends"].append(
                {
                    "ordered_channel_id": str(
                        source_channel.get("channel_id", "")
                    ),
                    "slot_permutation": copy.deepcopy(permutation_labels),
                    "statistics_sign": statistics_sign,
                    "flavor_slot_pullback": list(full_action),
                    "momentum_slot_pullback": list(full_action),
                    "helicity_slot_pullback": list(full_action),
                    "spin_frame_slot_pullback": list(full_action),
                    "jacobi_coordinate_action_ref": action_id,
                    "wave_key_action_ref": action_id,
                    "flavor_term_action_ref": action_id,
                    "kpw_support_action_ref": action_id,
                    "wave_action_id": action_id,
                    "flavor_geometry_id": str(
                        source_channel.get("flavor_geometry_id", "")
                    ),
                    "basis_component_ids_in_external_slots": [
                        str(item.get("canonical_component_id") or "")
                        for item in sorted(
                            (
                                item
                                for item in source_channel.get("final_ordered", [])
                                if isinstance(item, Mapping)
                            ),
                            key=lambda item: int(item.get("position", -1)),
                        )
                    ],
                }
            )
        grouped_channels[physical_id] = physical
    wave_runtime_authority: Dict[str, object] = {
        "finite_wave_catalog": finite_wave_catalog,
        "lazy_wave_generator": lazy_wave_generator,
        "permutation_actions": action_catalog,
        "finite_action_matrices": {
            action_id: _finite_wave_action_matrix(len(finite_wave_catalog), action["generator_records"])
            for action_id, action in action_catalog.items()
        } if finite_wave_catalog else {},
    }
    wave_runtime_authority["fingerprint"] = _fingerprint(
        wave_runtime_authority
    )
    payload: Dict[str, object] = {
        "schema": MODULE9_PHYSICAL_SCHEMA,
        "status": "pending_user_review",
        "lifted_map_fingerprint": str(lifted.get("fingerprint", "")),
        "symmetrization": "unnormalized_complete_permutation_sum",
        "short_distance_sources": lifted["short_distance_sources"],
        "flavor_lift_authority": flavor_authority,
        "wave_runtime_authority": wave_runtime_authority,
        "slot_permutation_authority": slot_authority,
        "flavor_spin_identity_boundary_certificate": dict(
            lifted.get("flavor_spin_identity_boundary_certificate", {})
        ),
        "physical_component_census_authority": copy.deepcopy(
            lifted.get("physical_component_census_authority", {})
        ),
        "integrated_private_stage_certificate_digest": copy.deepcopy(
            lifted.get("integrated_private_stage_certificate_digest", {})
        ),
        "short_distance_factors_explicit": True,
        "phase_space_divisor_scope": "per_channel_physical_stabilizer",
        "factorial_applied_exactly_once_per_channel": True,
        "permutation_orbit_audit": {
            "physical_orbit_count": len(grouped_channels),
            "raw_image_count": raw_image_count,
            "nonzero_image_count": raw_image_count - missing_zero_images,
            "zero_image_count": missing_zero_images,
            "ordered_channel_count": len(raw_channels),
            "ordered_orbits_counted_once": True,
            "all_physical_labels_transformed_together": True,
            "full_slot_group_order": int(slot_authority["group_order"]),
            "action_catalog_complete_before_nonzero_image_lookup": True,
        },
        "channels": [
            grouped_channels[key] for key in sorted(grouped_channels)
        ],
    }
    # Labelled by the lifted map it symmetrizes; the amplitudes are not hashed.
    payload["fingerprint"] = f"{MODULE9_PHYSICAL_SCHEMA}:{payload['lifted_map_fingerprint']}"
    return payload


def _formal_symbol(name: str, **metadata: object) -> Dict[str, object]:
    payload: Dict[str, object] = {"op": "symbol", "name": str(name)}
    payload.update(copy.deepcopy(metadata))
    return payload


def _formal_sum(terms: Sequence[object]) -> Dict[str, object]:
    return {"op": "add", "terms": [copy.deepcopy(item) for item in terms]}


def _formal_product(factors: Sequence[object]) -> Dict[str, object]:
    return {
        "op": "mul",
        "factors": [copy.deepcopy(item) for item in factors],
    }


def _formal_power(base: object, exponent: object) -> Dict[str, object]:
    return {
        "op": "pow",
        "base": copy.deepcopy(base),
        "exponent": copy.deepcopy(exponent),
    }


def _formal_fraction(
    numerator: object, denominator: object
) -> Dict[str, object]:
    return {
        "op": "div",
        "numerator": copy.deepcopy(numerator),
        "denominator": copy.deepcopy(denominator),
    }


def _kallen_ast(x_value: object, y_value: object, z_value: object) -> Dict[str, object]:
    """Return the exact Kallen polynomial without an opaque helper symbol."""

    return _formal_sum(
        [
            _formal_power(x_value, 2),
            _formal_power(y_value, 2),
            _formal_power(z_value, 2),
            _formal_product([-2, x_value, y_value]),
            _formal_product([-2, x_value, z_value]),
            _formal_product([-2, y_value, z_value]),
        ]
    )


def _symbolic_kinematic_dictionary(
    module8_handoff: Mapping[str, object],
) -> Dict[str, object]:
    """Build the exact Lorentz phase space and recursive Jacobi kinematics."""

    mode = module8_handoff.get("ordered_mode", {})
    phase_space = module8_handoff.get("phase_space", {})
    if not isinstance(mode, Mapping) or not isinstance(phase_space, Mapping):
        raise ValueError("Module 8 handoff lost its kinematic declarations")
    daughter_ids = mode.get("daughter_ids", [])
    if not isinstance(daughter_ids, list) or not daughter_ids:
        raise ValueError("Module 8 handoff has no ordered daughters")
    daughter_count = len(daughter_ids)
    declared_symbols = phase_space.get("kinematic_symbols", [])
    if not isinstance(declared_symbols, list):
        raise ValueError("Module 8 kinematic-symbol declaration is malformed")
    declared_names = [str(item) for item in declared_symbols]
    particle_kinematics = module8_handoff.get("particle_kinematics")
    if isinstance(particle_kinematics, Mapping):
        parent_record = particle_kinematics.get("parent")
        daughter_records = particle_kinematics.get("daughters")
        if not isinstance(parent_record, Mapping) or not isinstance(
            daughter_records, list
        ) or len(daughter_records) != daughter_count or any(
            not isinstance(item, Mapping) for item in daughter_records
        ):
            raise ValueError("Module 8 particle-kinematics records are malformed")
        parent_mass = str(parent_record.get("mass_symbol", "")).strip()
        daughter_masses = [
            str(item.get("mass_symbol", "")).strip()
            for item in daughter_records
            if isinstance(item, Mapping)
        ]
        if not parent_mass or any(not item for item in daughter_masses):
            raise ValueError("Module 8 particle masses are not fully declared")
    else:
        parent_mass = declared_names[0] if declared_names else "M"
        daughter_masses = [
            declared_names[index + 1]
            if index + 1 < len(declared_names)
            else f"m_{index + 1}"
            for index in range(daughter_count)
        ]
    parent_mass_ast = _formal_symbol(
        parent_mass,
        role="parent_mass",
        particle_id=str(mode.get("parent_id", "")),
    )
    mass_asts = [
        _formal_symbol(
            mass,
            role="daughter_mass",
            particle_id=str(daughter_ids[index]),
        )
        for index, mass in enumerate(daughter_masses)
    ]
    raw_coupling_order = (
        particle_kinematics.get("jacobi_coupling_order")
        if isinstance(particle_kinematics, Mapping)
        else None
    )
    if raw_coupling_order is None:
        spin_basis = module8_handoff.get("spin_basis", {})
        generator = (
            spin_basis.get("wave_generator", {})
            if isinstance(spin_basis, Mapping)
            else {}
        )
        raw_coupling_order = (
            generator.get("coupling_order")
            if isinstance(generator, Mapping)
            else None
        )
    coupling_order = (
        list(range(daughter_count))
        if raw_coupling_order is None
        else [int(item) for item in raw_coupling_order]
    )
    if sorted(coupling_order) != list(range(daughter_count)):
        raise ValueError("Module 8 Jacobi coupling order is not a slot permutation")
    coupled_mass_asts = [mass_asts[index] for index in coupling_order]
    declared_internal = phase_space.get("internal_variables", [])
    if not isinstance(declared_internal, list):
        raise ValueError("Module 8 internal-variable declaration is malformed")
    declared_cluster_ids = [
        str(item.get("id", ""))
        for item in declared_internal
        if isinstance(item, Mapping)
        and "mass_squared" in str(item.get("kind", ""))
        and str(item.get("id", "")).strip()
    ]
    invariant_asts: List[Dict[str, object]] = []
    for index in range(max(0, daughter_count - 2)):
        invariant_asts.append(
            _formal_symbol(
                (
                    declared_cluster_ids[index]
                    if index < len(declared_cluster_ids)
                    else f"s_{index + 2}"
                ),
                role="left_associated_cluster_mass_squared",
                daughter_positions=copy.deepcopy(
                    coupling_order[: index + 2]
                ),
                definition={
                    "op": "lorentz_square",
                    "argument": _formal_sum(
                        [
                            _formal_symbol(
                                f"p_{physical_position + 1}",
                                role="daughter_four_momentum",
                            )
                            for physical_position in coupling_order[
                                : index + 2
                            ]
                        ]
                    ),
                },
            )
        )
    cluster_mass_squared: List[object] = [
        _formal_power(coupled_mass_asts[0], 2),
        *invariant_asts,
        _formal_power(parent_mass_ast, 2),
    ]
    jacobi_rows = []
    exact_jacobi_definitions = (
        particle_kinematics.get("jacobi_momentum_definitions", [])
        if isinstance(particle_kinematics, Mapping)
        else []
    )
    if not isinstance(exact_jacobi_definitions, list):
        raise ValueError("Module 8 Jacobi-momentum definitions are malformed")
    for index in range(daughter_count - 1):
        parent_cluster = cluster_mass_squared[index + 1]
        left_cluster = cluster_mass_squared[index]
        right_mass_squared = _formal_power(
            coupled_mass_asts[index + 1], 2
        )
        denominator = _formal_product(
            [2, _formal_power(parent_cluster, {"numerator": 1, "denominator": 2})]
        )
        momentum = _formal_fraction(
            _formal_power(
                _kallen_ast(
                    parent_cluster, left_cluster, right_mass_squared
                ),
                {"numerator": 1, "denominator": 2},
            ),
            denominator,
        )
        left_energy = _formal_fraction(
            _formal_sum(
                [parent_cluster, left_cluster, _formal_product([-1, right_mass_squared])]
            ),
            denominator,
        )
        right_energy = _formal_fraction(
            _formal_sum(
                [parent_cluster, right_mass_squared, _formal_product([-1, left_cluster])]
            ),
            denominator,
        )
        jacobi_symbol = (
            str(phase_space.get("jacobi_momenta", [])[index])
            if isinstance(phase_space.get("jacobi_momenta"), list)
            and index < len(phase_space.get("jacobi_momenta", []))
            else f"q_{index + 1}"
        )
        authoritative_definition = (
            exact_jacobi_definitions[index]
            if index < len(exact_jacobi_definitions)
            and isinstance(exact_jacobi_definitions[index], Mapping)
            else None
        )
        if (
            authoritative_definition is not None
            and str(authoritative_definition.get("symbol", ""))
            != jacobi_symbol
        ):
            raise ValueError(
                "Module 8 Jacobi definition and phase-space ordering disagree"
            )
        jacobi_rows.append(
            {
                "jacobi_index": index + 1,
                "jacobi_symbol": jacobi_symbol,
                "coupled_physical_slots": copy.deepcopy(
                    coupling_order[: index + 2]
                ),
                "parent_cluster_mass_squared": copy.deepcopy(parent_cluster),
                "left_cluster_mass_squared": copy.deepcopy(left_cluster),
                "right_particle_mass_squared": copy.deepcopy(right_mass_squared),
                "momentum_magnitude": (
                    copy.deepcopy(
                        authoritative_definition.get("definition")
                    )
                    if authoritative_definition is not None
                    else momentum
                ),
                "definition_dependencies": (
                    copy.deepcopy(
                        authoritative_definition.get("dependencies", [])
                    )
                    if authoritative_definition is not None
                    else []
                ),
                "left_cluster_energy_in_parent_cluster_rest_frame": left_energy,
                "right_particle_energy_in_parent_cluster_rest_frame": right_energy,
            }
        )
    four_momenta = [
        {
            "particle_id": str(daughter_ids[index]),
            "four_momentum_symbol": f"p_{index + 1}^mu",
            "mass_symbol": daughter_masses[index],
            "mass_shell": {
                "op": "eq",
                "left": {
                    "op": "lorentz_square",
                    "argument": _formal_symbol(f"p_{index + 1}"),
                },
                "right": _formal_power(mass_asts[index], 2),
            },
            "energy_definition": {
                "op": "sqrt",
                "argument": _formal_sum(
                    [
                        _formal_power(mass_asts[index], 2),
                        _formal_power(
                            _formal_symbol(
                                f"|p_{index + 1}|",
                                role="three_momentum_magnitude_in_selected_frame",
                            ),
                            2,
                        ),
                    ]
                ),
            },
            "helicity_symbol": f"lambda_{index + 1}",
        }
        for index in range(daughter_count)
    ]
    two_pi = _formal_product([2, _formal_symbol("pi", role="constant")])
    one_particle_measures = [
        {
            "op": "div",
            "numerator": {
                "op": "differential",
                "variable": f"bold_p_{index + 1}",
                "degree": 3,
            },
            "denominator": _formal_product(
                [
                    _formal_power(two_pi, 3),
                    2,
                    _formal_symbol(
                        f"E_{index + 1}",
                        role="on_shell_daughter_energy",
                        definition=copy.deepcopy(
                            four_momenta[index]["energy_definition"]
                        ),
                    ),
                ]
            ),
        }
        for index in range(daughter_count)
    ]
    direct_measure = _formal_product(
        [
            _formal_power(two_pi, 4),
            {
                "op": "delta_four",
                "argument": _formal_sum(
                    [
                        _formal_symbol("p_parent", role="parent_four_momentum"),
                        *[
                            _formal_product(
                                [
                                    -1,
                                    _formal_symbol(
                                        f"p_{index + 1}",
                                        role="daughter_four_momentum",
                                    ),
                                ]
                            )
                            for index in range(daughter_count)
                        ],
                    ]
                ),
            },
            *one_particle_measures,
        ]
    )
    two_body_phase_spaces = []
    recursive_frames = []
    for index, row in enumerate(jacobi_rows):
        parent_s = copy.deepcopy(row["parent_cluster_mass_squared"])
        parent_sqrt = _formal_power(
            copy.deepcopy(parent_s), {"numerator": 1, "denominator": 2}
        )
        solid_angle_id = f"dOmega_{index + 1}"
        two_body_phase_spaces.append(
            {
                "op": "two_body_lorentz_phase_space",
                "jacobi_index": index + 1,
                "parent_cluster_mass_squared": copy.deepcopy(parent_s),
                "left_cluster_mass_squared": copy.deepcopy(
                    row["left_cluster_mass_squared"]
                ),
                "right_particle_mass_squared": copy.deepcopy(
                    row["right_particle_mass_squared"]
                ),
                "momentum_magnitude": copy.deepcopy(row["momentum_magnitude"]),
                "solid_angle": {
                    "op": "differential_solid_angle",
                    "id": solid_angle_id,
                },
                "exact_density": _formal_fraction(
                    _formal_product(
                        [
                            copy.deepcopy(row["momentum_magnitude"]),
                            {
                                "op": "differential_solid_angle",
                                "id": solid_angle_id,
                            },
                        ]
                    ),
                    _formal_product(
                        [
                            16,
                            _formal_power(
                                _formal_symbol("pi", role="constant"), 2
                            ),
                            parent_sqrt,
                        ]
                    ),
                ),
            }
        )
        recursive_frames.append(
            {
                "jacobi_index": index + 1,
                "parent_cluster_rest_frame": {
                    "op": "rest_frame",
                    "cluster_mass_squared": copy.deepcopy(parent_s),
                },
                "rotation_to_declared_body_frame": {
                    "op": "rotation",
                    "convention": "active_zyz",
                    "angles": copy.deepcopy(
                        phase_space.get("overall_orientation", [])
                        if index == len(jacobi_rows) - 1
                        else [
                            item.get("id")
                            for item in declared_internal
                            if isinstance(item, Mapping)
                            and "angle" in str(item.get("kind", "")).lower()
                        ]
                    ),
                },
                "boost_left_cluster_to_parent_frame": {
                    "op": "lorentz_boost",
                    "direction": {
                        "op": "jacobi_unit_vector",
                        "jacobi_index": index + 1,
                    },
                    "beta": _formal_fraction(
                        copy.deepcopy(row["momentum_magnitude"]),
                        copy.deepcopy(
                            row[
                                "left_cluster_energy_in_parent_cluster_rest_frame"
                            ]
                        ),
                    ),
                    "gamma": _formal_fraction(
                        copy.deepcopy(
                            row[
                                "left_cluster_energy_in_parent_cluster_rest_frame"
                            ]
                        ),
                        _formal_power(
                            copy.deepcopy(row["left_cluster_mass_squared"]),
                            {"numerator": 1, "denominator": 2},
                        ),
                    ),
                },
                "boost_right_particle_to_parent_frame": {
                    "op": "lorentz_boost",
                    "direction": {
                        "op": "neg",
                        "argument": {
                            "op": "jacobi_unit_vector",
                            "jacobi_index": index + 1,
                        },
                    },
                    "beta": _formal_fraction(
                        copy.deepcopy(row["momentum_magnitude"]),
                        copy.deepcopy(
                            row[
                                "right_particle_energy_in_parent_cluster_rest_frame"
                            ]
                        ),
                    ),
                    "gamma": _formal_fraction(
                        copy.deepcopy(
                            row[
                                "right_particle_energy_in_parent_cluster_rest_frame"
                            ]
                        ),
                        copy.deepcopy(coupled_mass_asts[index + 1]),
                    ),
                },
            }
        )
    cluster_ranges = []
    for index, invariant in enumerate(invariant_asts):
        cluster_size = index + 2
        parent_cluster = cluster_mass_squared[index + 2]
        lower_mass = _formal_sum(
            [copy.deepcopy(item) for item in coupled_mass_asts[:cluster_size]]
        )
        upper_mass = _formal_sum(
            [
                _formal_power(
                    copy.deepcopy(parent_cluster),
                    {"numerator": 1, "denominator": 2},
                ),
                _formal_product(
                    [-1, copy.deepcopy(coupled_mass_asts[cluster_size])]
                ),
            ]
        )
        cluster_ranges.append(
            {
                "invariant": copy.deepcopy(invariant),
                "lower": _formal_power(lower_mass, 2),
                "upper": _formal_power(upper_mass, 2),
                "nested_invariant_order": "outer_to_inner",
            }
        )
    recursive_factors: List[object] = [
        _formal_fraction(
            {
                "op": "differential",
                "variable": str(invariant.get("name", f"s_{index + 2}")),
                "range": copy.deepcopy(cluster_ranges[index]),
            },
            copy.deepcopy(two_pi),
        )
        for index, invariant in enumerate(invariant_asts)
    ]
    recursive_factors.extend(
        copy.deepcopy(two_body_phase_spaces[index])
        for index in reversed(range(len(two_body_phase_spaces)))
    )
    phase_space_measure: Dict[str, object] = {
        "op": "lorentz_invariant_phase_space",
        "body_count": daughter_count,
        "convention": (
            "dPhi_n=(2pi)^4 delta4(p_parent-sum p_i) "
            "product_i[d3p_i/((2pi)^3 2E_i)]"
        ),
        "direct_exact_ast": direct_measure,
        "recursive_exact_ast": _formal_product(recursive_factors),
        "cluster_invariants": copy.deepcopy(invariant_asts),
        "cluster_ranges": copy.deepcopy(cluster_ranges),
        "two_body_steps": copy.deepcopy(two_body_phase_spaces),
        "jacobi_kinematics": copy.deepcopy(jacobi_rows),
        "recursive_rotations_and_boosts": copy.deepcopy(recursive_frames),
    }
    return {
        "schema": "su3-module9-kinematic-dictionary",
        "chart_id": str(phase_space.get("chart_id", "")),
        "body_frame": str(phase_space.get("body_frame", "")),
        "parent_mass": {
            "symbol": parent_mass,
            "particle_id": str(mode.get("parent_id", "")),
        },
        "daughter_masses": [
            {
                "symbol": daughter_masses[index],
                "particle_id": str(daughter_ids[index]),
            }
            for index in range(daughter_count)
        ],
        "internal_variables": copy.deepcopy(declared_internal),
        "overall_orientation": copy.deepcopy(
            phase_space.get("overall_orientation", [])
        ),
        "cluster_invariants": invariant_asts,
        "cluster_ranges": cluster_ranges,
        "jacobi_coupling_order": coupling_order,
        "jacobi_kinematics": jacobi_rows,
        "recursive_rotations_and_boosts": recursive_frames,
        "four_momenta": four_momenta,
        "kallen_polynomial": {
            "arguments": ["x", "y", "z"],
            "definition": _kallen_ast(
                _formal_symbol("x"),
                _formal_symbol("y"),
                _formal_symbol("z"),
            ),
        },
        "phase_space_measure": phase_space_measure,
    }


def _materialize_geometry_terms(
    authority: Mapping[str, object],
    *,
    geometry_id: str,
    wave_id: str,
    short_distance_sources: Mapping[str, Mapping[str, object]],
) -> List[Dict[str, object]]:
    """Apply one proven namespace bijection to one validated flavor geometry."""

    geometries = authority.get("flavor_geometries", {})
    blocks = authority.get("compatibility_blocks", {})
    if not all(
        isinstance(item, Mapping)
        for item in (geometries, blocks)
    ):
        raise ValueError("flavor-lift authority catalogs are malformed")
    geometry = geometries.get(geometry_id)
    if not isinstance(geometry, Mapping):
        raise ValueError("materialized wave references an unknown flavor geometry")
    terms = geometry.get("terms")
    block_ids = geometry.get("term_compatibility_block_ids")
    if (
        not isinstance(terms, list)
        or not isinstance(block_ids, list)
        or len(terms) != len(block_ids)
    ):
        raise ValueError("materialized flavor geometry is malformed")

    lifted_terms = []
    for base_term, raw_block_id in zip(terms, block_ids):
        if not isinstance(base_term, Mapping):
            raise ValueError("validated base flavor term is malformed")
        block_id = str(raw_block_id)
        block = blocks.get(block_id)
        if not isinstance(block, Mapping):
            raise ValueError(
                "validated base flavor term lost its compatibility block"
            )
        base_id = str(base_term.get("reduced_coefficient_id", ""))
        if wave_id not in authority["global_parameter_basis"]["independent_wave_support"].get(base_id, []):
            continue
        block_base_ids = set(
            map(str, block.get("base_reduced_coefficient_ids", []))
        )
        if not base_id or base_id not in block_base_ids:
            raise ValueError(
                "namespace bijection does not cover one base coefficient"
            )
        lifted_id = f"{base_id}::wave:{wave_id}"
        source = short_distance_sources.get(
            str(base_term.get("short_distance_source_fingerprint", ""))
        )
        if source is None:
            raise ValueError(
                "materialized wave term lost short-distance source authority"
            )
        # The only new operation is this deterministic coefficient
        # substitution.  This term is a producer-owned shell; its immutable
        # nested coefficient/source nodes are shared with the base term.
        term = dict(base_term)
        term["base_reduced_coefficient_id"] = base_id
        term["reduced_coefficient_id"] = lifted_id
        term["wave_id"] = wave_id
        term["shared_flavor_map_id"] = block_id
        term["compatibility_key"] = copy.deepcopy(
            block.get("compatibility_key")
        )
        term["source_resolved_amplitude_term"] = (
            _source_resolved_amplitude_term(
                term["exact_flavor_coefficient"],
                term["short_distance_factor"],
                lifted_id,
                wave_id=wave_id,
            )
        )
        lifted_terms.append(term)
    return lifted_terms


def _wave_record_parts(
    wave: Mapping[str, object],
    *,
    target_wave_id: str | None = None,
    prefactors: Sequence[object] = (),
) -> List[Dict[str, object]]:
    target_id = target_wave_id or str(wave.get("wave_id", ""))
    applied_prefactors = list(prefactors)
    factor = wave.get("permutation_wave_factor")
    if factor is not None:
        applied_prefactors.append(copy.deepcopy(factor))
    mixture = wave.get("permutation_wave_mixture")
    if isinstance(mixture, list):
        output: List[Dict[str, object]] = []
        for item in mixture:
            if not isinstance(item, Mapping) or not isinstance(
                item.get("source_wave"), Mapping
            ):
                raise ValueError("finite permutation wave mixture is malformed")
            output.extend(
                _wave_record_parts(
                    item["source_wave"],
                    target_wave_id=target_id,
                    prefactors=[
                        *applied_prefactors,
                        copy.deepcopy(item.get("coefficient_ast")),
                    ],
                )
            )
        return output
    return [
        {
            "target_wave_id": target_id,
            "wave": wave,
            "prefactors": applied_prefactors,
        }
    ]


def _wave_amplitude_piece(
    *,
    wave: Mapping[str, object],
    terms: Sequence[Mapping[str, object]],
    statistics_sign: int,
    prefactors: Sequence[object],
    permutation_context: Mapping[str, object],
    spin_kernel: Mapping[str, object] | None = None,
) -> Tuple[Dict[str, object], List[Dict[str, object]]]:
    source_terms = []
    source_term_asts = []
    for term in terms:
        amplitude_term = term.get("source_resolved_amplitude_term")
        if not isinstance(amplitude_term, Mapping):
            raise ValueError("lifted wave lost its source-resolved amplitude AST")
        contextual_term = dict(term)
        contextual_term["permutation_context"] = permutation_context
        source_terms.append(contextual_term)
        source_term_asts.append(amplitude_term)
    flavor_amplitude = {"op": "add", "terms": source_term_asts}
    factors: List[object] = [
        statistics_sign,
        *list(prefactors),
        {
            "op": "kernel",
            "value": wave.get("spin_angular_kernel") if spin_kernel is None else spin_kernel,
        },
        {
            "op": "barrier",
            "value": wave.get("barrier_factor"),
        },
        flavor_amplitude,
    ]
    return (
        {
            "op": "permutation_addend",
            "permutation": permutation_context,
            "value": {"op": "mul", "factors": factors},
        },
        source_terms,
    )


def _wave_physical_scalar_piece(
    *,
    wave: Mapping[str, object],
    terms: Sequence[Mapping[str, object]],
    statistics_sign: int,
    prefactors: Sequence[object],
    permutation_context: Mapping[str, object],
) -> Dict[str, object]:
    """Return one barrier-dressed channel partial wave without its spin kernel."""

    source_term_asts = []
    for term in terms:
        amplitude_term = term.get("source_resolved_amplitude_term")
        if not isinstance(amplitude_term, Mapping):
            raise ValueError(
                "physical partial wave lost its source-resolved flavor term"
            )
        source_term_asts.append(amplitude_term)
    # A projected basis can leave an ordered fragment zero. The empty sum is
    # its exact zero amplitude, not a missing construction.
    return {
        "op": "permutation_addend",
        "permutation": permutation_context,
        "value": {
            "op": "mul",
            "factors": [
                statistics_sign,
                *list(prefactors),
                {
                    "op": "barrier",
                    "value": wave.get("barrier_factor"),
                },
                {"op": "add", "terms": source_term_asts},
            ],
        },
    }


def _selected_action_record(
    addend: Mapping[str, object],
    wave_runtime_authority: Mapping[str, object],
) -> Mapping[str, object]:
    actions = wave_runtime_authority.get("permutation_actions")
    action_id = str(addend.get("wave_action_id", ""))
    action = actions.get(action_id) if isinstance(actions, Mapping) else None
    if (
        not isinstance(action, Mapping)
        or str(action.get("action_id", "")) != action_id
    ):
        raise ValueError("selected permutation action reference is stale")
    return action


def _selected_permutation_context(
    addend: Mapping[str, object],
    action: Mapping[str, object],
) -> Dict[str, object]:
    records = [
        record
        for record in action.get("generator_records", [])
        if isinstance(record, Mapping)
    ]
    return {
        "ordered_channel_id": str(addend.get("ordered_channel_id", "")),
        "slot_permutation": copy.deepcopy(
            addend.get("slot_permutation", {})
        ),
        "flavor_slot_pullback": copy.deepcopy(
            addend.get("flavor_slot_pullback", [])
        ),
        "momentum_slot_pullback": copy.deepcopy(
            addend.get("momentum_slot_pullback", [])
        ),
        "helicity_slot_pullback": copy.deepcopy(
            addend.get("helicity_slot_pullback", [])
        ),
        "spin_frame_slot_pullback": copy.deepcopy(
            addend.get("spin_frame_slot_pullback", [])
        ),
        "generator_word": copy.deepcopy(
            action.get("generator_word", [])
        ),
        "internal_variable_actions": [
            copy.deepcopy(record.get("internal_variable_action", {}))
            for record in records
        ],
        "helicity_transports": [
            copy.deepcopy(record.get("helicity_transport", []))
            for record in records
        ],
        "wave_basis_actions": [
            copy.deepcopy(
                record.get("wave_matrix", record.get("wave_key_action", {}))
            )
            for record in records
        ],
    }


def _selected_finite_addend_waves(
    addend: Mapping[str, object],
    *,
    wave_runtime_authority: Mapping[str, object],
    flavor_authority: Mapping[str, object],
) -> List[Dict[str, object]]:
    catalog = wave_runtime_authority.get("finite_wave_catalog")
    if not isinstance(catalog, Mapping):
        raise ValueError("selected finite-wave catalog is malformed")
    geometry_id = str(addend.get("flavor_geometry_id", ""))
    base_waves = []
    for raw_wave_id in flavor_authority.get("finite_wave_ids", []):
        wave_id = str(raw_wave_id)
        wave = catalog.get(wave_id)
        if not isinstance(wave, Mapping):
            raise ValueError("selected finite-wave reference is stale")
        base_waves.append(
            {
                **dict(wave),
                "flavor_geometry_id": geometry_id,
                "namespace_view_ids": _namespace_view_ids_for_geometry(
                    flavor_authority,
                    geometry_id=geometry_id,
                    wave_id=wave_id,
                ),
            }
        )
    action = _selected_action_record(addend, wave_runtime_authority)
    return _apply_generator_word_to_waves(
        base_waves,
        [
            record
            for record in action.get("generator_records", [])
            if isinstance(record, Mapping)
        ],
        action_matrix=wave_runtime_authority["finite_action_matrices"][action["action_id"]],
    )


def _finite_wave_entries(
    physical_channel: Mapping[str, object],
    *,
    flavor_authority: Mapping[str, object],
    wave_runtime_authority: Mapping[str, object],
    short_distance_sources: Mapping[str, Mapping[str, object]],
    selected_wave_id: str | None = None,
) -> Tuple[List[Dict[str, object]], Dict[str, List[Mapping[str, object]]]]:
    """Construct finite waves once for the sealed channel authority."""

    grouped: Dict[str, Dict[str, object]] = {}
    projection_pieces: Dict[str, List[Mapping[str, object]]] = {}
    geometry_terms = {}
    for addend in physical_channel.get("permutation_addends", []):
        if not isinstance(addend, Mapping):
            raise ValueError("finite physical permutation addend is malformed")
        action = _selected_action_record(
            addend, wave_runtime_authority
        )
        permutation_context = _freeze_runtime_authority(_selected_permutation_context(addend, action))
        statistics_sign = int(addend.get("statistics_sign", 1))
        addend_pieces = projection_pieces.setdefault(_canonical_json(addend.get("slot_permutation", {})), [])
        for raw_wave in _selected_finite_addend_waves(
            addend,
            wave_runtime_authority=wave_runtime_authority,
            flavor_authority=flavor_authority,
        ):
            if not isinstance(raw_wave, Mapping):
                raise ValueError("finite physical wave is malformed")
            target_id = str(raw_wave.get("wave_id", ""))
            if not target_id:
                raise ValueError("finite physical wave has no wave ID")
            if selected_wave_id is not None and target_id != selected_wave_id:
                continue
            entry = grouped.setdefault(
                target_id,
                {
                    "wave_id": target_id,
                    "wave_key": copy.deepcopy(raw_wave.get("wave_key")),
                    "wave_symbol": str(raw_wave.get("wave_symbol", "")),
                    "coupling_key": copy.deepcopy(
                        raw_wave.get("coupling_key")
                    ),
                    "parity_class": copy.deepcopy(
                        raw_wave.get("parity_class")
                    ),
                    "reduced_amplitude": copy.deepcopy(
                        raw_wave.get("reduced_amplitude")
                    ),
                    "physical_amplitude": copy.deepcopy(
                        raw_wave.get("physical_amplitude")
                    ),
                    "barrier_factor": copy.deepcopy(
                        raw_wave.get("barrier_factor")
                    ),
                    "spin_angular_kernel": raw_wave.get("spin_angular_kernel"),
                    "internal_dependencies": copy.deepcopy(
                        raw_wave.get("internal_dependencies", [])
                    ),
                    "permutation_recoupling": copy.deepcopy(
                        raw_wave.get("permutation_recoupling")
                    ),
                    "amplitude_addends": [],
                    "physical_scalar_addends": [],
                    "source_resolved_flavor_terms": [],
                },
            )
            for part in _wave_record_parts(
                raw_wave, target_wave_id=target_id
            ):
                source_wave = part["wave"]
                source_wave_id = str(source_wave.get("wave_id", ""))
                term_key = (str(source_wave.get("flavor_geometry_id", "")), source_wave_id)
                if term_key not in geometry_terms:
                    geometry_terms[term_key] = _materialize_geometry_terms(
                        flavor_authority,
                        geometry_id=term_key[0],
                        wave_id=source_wave_id,
                        short_distance_sources=short_distance_sources,
                    )
                terms = geometry_terms[term_key]
                piece, contextual_terms = _wave_amplitude_piece(
                    wave=source_wave,
                    terms=terms,
                    statistics_sign=statistics_sign,
                    prefactors=part["prefactors"],
                    permutation_context=permutation_context,
                    spin_kernel=raw_wave["spin_angular_kernel"],
                )
                entry["amplitude_addends"].append(piece)
                addend_pieces.append(piece)
                entry["physical_scalar_addends"].append(
                    _wave_physical_scalar_piece(
                        wave=source_wave,
                        terms=terms,
                        statistics_sign=statistics_sign,
                        prefactors=part["prefactors"],
                        permutation_context=permutation_context,
                    )
                )
                entry["source_resolved_flavor_terms"].extend(
                    contextual_terms
                )
    output = []
    for wave_id in sorted(grouped):
        entry = grouped[wave_id]
        entry["full_wave_amplitude_ast"] = {
            "op": "add",
            "terms": entry.pop("amplitude_addends"),
        }
        entry["channel_physical_partial_wave_ast"] = {
            "op": "add",
            "terms": entry.pop("physical_scalar_addends"),
        }
        output.append(entry)
    return output, projection_pieces


def _finite_external_projection_terms(
    physical_channel: Mapping[str, object],
    *,
    wave_runtime_authority: Mapping[str, object],
    amplitude_pieces_by_permutation: Mapping[str, Sequence[Mapping[str, object]]],
) -> List[Dict[str, object]]:
    """Group the already constructed finite pieces by ordered permutation addend."""

    terms: List[Dict[str, object]] = []
    for ordinal, addend in enumerate(
        physical_channel.get("permutation_addends", [])
    ):
        if not isinstance(addend, Mapping):
            raise ValueError("finite external projection addend is malformed")
        basis_ids = list(
            map(str, addend.get("basis_component_ids_in_external_slots", []))
        )
        if not basis_ids or any(not item for item in basis_ids):
            raise ValueError("finite external projection lost basis slot identities")
        action = _selected_action_record(addend, wave_runtime_authority)
        statistics_sign = int(addend.get("statistics_sign", 1))
        amplitude_pieces = amplitude_pieces_by_permutation.get(_canonical_json(addend.get("slot_permutation", {})), [])
        if not amplitude_pieces:
            raise ValueError("finite external projection term has no amplitude")
        slot_action_id = str(action.get("action_id", ""))
        if not slot_action_id:
            raise ValueError("finite external projection lost its slot action")
        term: Dict[str, object] = {
            "projection_term_id": f"external-projection-term:{ordinal + 1}",
            "slot_action_id": slot_action_id,
            "basis_component_ids_in_external_slots": basis_ids,
            "statistics_sign": statistics_sign,
            "slot_permutation": copy.deepcopy(
                addend.get("slot_permutation", {})
            ),
            "amplitude_fragment_ast": {
                "op": "add",
                "terms": amplitude_pieces,
            },
        }
        terms.append(term)
    return terms


def _lazy_total_amplitude_ast(
    physical_channel: Mapping[str, object],
    *,
    wave_runtime_authority: Mapping[str, object],
    flavor_authority: Mapping[str, object],
) -> Dict[str, object]:
    addends = []
    for addend in physical_channel.get("permutation_addends", []):
        if not isinstance(addend, Mapping):
            raise ValueError("physical permutation addend is malformed")
        action = _selected_action_record(
            addend, wave_runtime_authority
        )
        records = [
            record
            for record in action.get("generator_records", [])
            if isinstance(record, Mapping)
        ]
        wave_generator = wave_runtime_authority.get(
            "lazy_wave_generator"
        )
        if not isinstance(wave_generator, Mapping):
            raise ValueError("lazy physical runtime lost its wave generator")
        geometry_id = str(addend.get("flavor_geometry_id", ""))
        if not geometry_id:
            raise ValueError(
                "lazy wave sum lost its validated flavor geometry"
            )
        geometry = flavor_authority.get("flavor_geometries", {}).get(
            geometry_id
        )
        if not isinstance(geometry, Mapping):
            raise ValueError(
                "lazy wave sum lost its selected flavor geometry"
            )
        base_geometry_ref = {
            "op": "validated_flavor_geometry_ref",
            "flavor_geometry_id": geometry_id,
            "compatibility_block_ids": sorted(
                set(
                    map(
                        str,
                        geometry.get("term_compatibility_block_ids", []),
                    )
                )
            ),
        }
        addends.append(
            {
                "op": "lazy_untruncated_wave_sum",
                "statistics_sign": int(addend.get("statistics_sign", 1)),
                "generator_word": copy.deepcopy(
                    action.get("generator_word", [])
                ),
                "slot_permutation": copy.deepcopy(
                    addend.get("slot_permutation", {})
                ),
                "wave_generator": copy.deepcopy(
                    wave_generator
                ),
                "applied_wave_key_actions": copy.deepcopy(
                    [
                        record.get("wave_key_action", {})
                        for record in records
                    ]
                ),
                "flavor_slot_pullback": copy.deepcopy(
                    addend.get("flavor_slot_pullback", [])
                ),
                "momentum_slot_pullback": copy.deepcopy(
                    addend.get("momentum_slot_pullback", [])
                ),
                "helicity_slot_pullback": copy.deepcopy(
                    addend.get("helicity_slot_pullback", [])
                ),
                "spin_frame_slot_pullback": copy.deepcopy(
                    addend.get("spin_frame_slot_pullback", [])
                ),
                "internal_variable_actions": [
                    copy.deepcopy(
                        record.get("internal_variable_action", {})
                    )
                    for record in records
                ],
                "helicity_transports": [
                    copy.deepcopy(record.get("helicity_transport", []))
                    for record in records
                ],
                "base_flavor_amplitude_ast": copy.deepcopy(
                    base_geometry_ref
                ),
                "summand_contract": {
                    "op": "mul",
                    "factors": [
                        {
                            "op": "materialized_spin_angular_kernel",
                            "wave_key": "$generated_wave_key",
                        },
                        {
                            "op": "materialized_barrier_factor",
                            "wave_key": "$generated_wave_key",
                        },
                        {
                            "op": "rebind_reduced_coefficient_namespace",
                            "wave_key": "$generated_wave_key",
                            "rule": (
                                "apply the canonical block-local namespace "
                                "bijection; keep every validated component "
                                "CKM/Wilson monomial unchanged"
                            ),
                            "argument": copy.deepcopy(base_geometry_ref),
                        },
                    ],
                },
            }
        )
    if not addends:
        raise ValueError("lazy physical channel contains no wave-generator addend")
    return {
        "op": "add",
        "terms": addends,
        "finite_wave_count": None,
        "finite_total_rank": None,
    }


def _lazy_external_projection_terms(
    physical_channel: Mapping[str, object],
    *,
    total_amplitude_ast: Mapping[str, object],
    wave_runtime_authority: Mapping[str, object],
) -> List[Dict[str, object]]:
    addends = [
        item
        for item in physical_channel.get("permutation_addends", [])
        if isinstance(item, Mapping)
    ]
    fragments = [
        item
        for item in total_amplitude_ast.get("terms", [])
        if isinstance(item, Mapping)
    ]
    if len(addends) != len(fragments) or not addends:
        raise ValueError("lazy external projection coverage is incomplete")
    terms: List[Dict[str, object]] = []
    for ordinal, (addend, fragment) in enumerate(
        zip(addends, fragments, strict=True), start=1
    ):
        basis_ids = list(
            map(str, addend.get("basis_component_ids_in_external_slots", []))
        )
        if not basis_ids or any(not item for item in basis_ids):
            raise ValueError("lazy external projection lost basis slot identities")
        action = _selected_action_record(addend, wave_runtime_authority)
        slot_action_id = str(action.get("action_id", ""))
        if not slot_action_id:
            raise ValueError("lazy external projection lost its slot action")
        term: Dict[str, object] = {
            "projection_term_id": f"external-projection-term:{ordinal}",
            "slot_action_id": slot_action_id,
            "basis_component_ids_in_external_slots": basis_ids,
            "statistics_sign": int(addend.get("statistics_sign", 1)),
            "slot_permutation": copy.deepcopy(
                addend.get("slot_permutation", {})
            ),
            "amplitude_fragment_ast": copy.deepcopy(dict(fragment)),
        }
        terms.append(term)
    return terms


def _channel_source_term_references(
    physical_channel: Mapping[str, object],
) -> List[Dict[str, object]]:
    output = []
    for addend in physical_channel.get("permutation_addends", []):
        if not isinstance(addend, Mapping):
            raise ValueError("lazy physical permutation addend is malformed")
        context = {
            "ordered_channel_id": str(addend.get("ordered_channel_id", "")),
            "statistics_sign": int(addend.get("statistics_sign", 1)),
            "slot_permutation": copy.deepcopy(
                addend.get("slot_permutation", {})
            ),
        }
        geometry_id = str(addend.get("flavor_geometry_id", ""))
        if not geometry_id:
            raise ValueError("lazy base flavor geometry reference is empty")
        output.append(
            {
                "op": "validated_flavor_geometry_ref",
                "flavor_geometry_id": geometry_id,
                "permutation_context": copy.deepcopy(context),
            }
        )
    return output


def _materialize_base_source_terms(
    references: Sequence[Mapping[str, object]],
    *,
    flavor_authority: Mapping[str, object],
) -> List[Dict[str, object]]:
    geometries = flavor_authority.get("flavor_geometries", {})
    if not isinstance(geometries, Mapping):
        raise ValueError("flavor geometry catalog is malformed")
    output = []
    for reference in references:
        if not isinstance(reference, Mapping) or set(reference) != {
            "op",
            "flavor_geometry_id",
            "permutation_context",
        }:
            raise ValueError("flavor geometry reference is not closed")
        if reference.get("op") != "validated_flavor_geometry_ref":
            raise ValueError("unsupported flavor geometry reference")
        geometry = geometries.get(
            str(reference.get("flavor_geometry_id", ""))
        )
        if not isinstance(geometry, Mapping):
            raise ValueError("flavor geometry reference is stale")
        for term in geometry.get("terms", []):
            if not isinstance(term, Mapping):
                raise ValueError("validated flavor geometry term is malformed")
            output.append(
                {
                    **copy.deepcopy(dict(term)),
                    "permutation_context": copy.deepcopy(
                        reference.get("permutation_context")
                    ),
                }
            )
    return output


def _json_pointer_escape(value: str) -> str:
    """RFC 6901 token escaping for stable in-memory/export references."""

    return str(value).replace("~", "~0").replace("/", "~1")


def _observable_reference_asts(
    *,
    channel_id: str,
    amplitude_authority_fingerprint: str,
    amplitude_pointer: str,
    kinematic_dictionary_ref: str,
    identical_stabilizer_ref: str,
    module8_handoff_ref: str,
    module8_spin_response_ref: str,
    angular_observables: bool,
) -> Dict[str, Dict[str, object]]:
    """Build compact observables that refer to one sealed amplitude authority."""

    amplitude_ref = {
        "op": "channel_amplitude_authority_ref",
        "channel_id": channel_id,
        "json_pointer": amplitude_pointer,
        "fingerprint": amplitude_authority_fingerprint,
    }
    rate_ref = {
        "op": "differential_rate_from_amplitude_ref",
        "amplitude": copy.deepcopy(amplitude_ref),
        "kinematic_dictionary_ref": kinematic_dictionary_ref,
        "physical_identical_stabilizer_ref": identical_stabilizer_ref,
        "statistics_divisor_application_count": 1,
        "module8_handoff_ref": module8_handoff_ref,
        "module8_spin_response_ref": module8_spin_response_ref,
    }
    constructions: Dict[str, Dict[str, object]] = {
        "differential_rate": rate_ref,
        "total_rate": {
            "op": "integrate_over_declared_complete_phase_space",
            "integrand": copy.deepcopy(rate_ref),
        },
        "branching_fraction": {
            "op": "mul",
            "factors": [
                {"op": "symbol", "name": "tau_parent"},
                {
                    "op": "integrate_over_declared_complete_phase_space",
                    "integrand": copy.deepcopy(rate_ref),
                },
            ],
        },
    }
    if angular_observables:
        constructions["angular_distribution"] = {
            "op": "retain_declared_angular_and_internal_variables",
            "source": copy.deepcopy(rate_ref),
            "module8_observable_definitions_ref": "authority:module8_observable_definitions",
        }
        constructions["spin_density_response"] = {
            "op": "density_response_from_amplitude_ref",
            "amplitude": copy.deepcopy(amplitude_ref),
            "module8_observable_definitions_ref": "authority:module8_observable_definitions",
            "module8_handoff_ref": module8_handoff_ref,
            "module8_spin_response_ref": module8_spin_response_ref,
        }
    output: Dict[str, Dict[str, object]] = {}
    for observable_kind in sorted(constructions):
        record: Dict[str, object] = {
            "schema": MODULE9_OBSERVABLE_REFERENCE_AST_SCHEMA,
            "observable_kind": observable_kind,
            "channel_id": channel_id,
            "channel_amplitude_authority_ref": (
                amplitude_authority_fingerprint
            ),
            "channel_amplitude_json_pointer": amplitude_pointer,
            "construction_ast": constructions[observable_kind],
        }
        record["fingerprint"] = _fingerprint(record)
        output[observable_kind] = record
    return output


def _seal_channel_amplitude_authority(
    *,
    channel_id: str,
    physical_channel: Mapping[str, object],
    mode: str,
    finite_waves: Sequence[Mapping[str, object]],
    lazy_generator: Mapping[str, object] | None,
    flavor_authority: Mapping[str, object],
    wave_runtime_authority: Mapping[str, object],
    short_distance_sources: Mapping[str, Mapping[str, object]],
    global_finite_rank: int | None,
    kinematic_dictionary_ref: str,
    module8_handoff_ref: str,
    module8_spin_response_ref: str,
) -> Mapping[str, object]:
    """Construct and seal one channel's complete logical amplitude once."""

    stabilizer = physical_channel.get("physical_identical_stabilizer")
    if not isinstance(stabilizer, Mapping):
        raise ValueError("channel amplitude authority lost its stabilizer")
    if mode == "finite_explicit":
        resolved_waves, projection_pieces = _finite_wave_entries(
            physical_channel,
            flavor_authority=flavor_authority,
            wave_runtime_authority=wave_runtime_authority,
            short_distance_sources=short_distance_sources,
        )
        if len(resolved_waves) != len(finite_waves):
            raise ValueError(
                "channel amplitude authority resolved a different finite wave count"
            )
        source_terms = [
            term
            for wave in resolved_waves
            for term in wave.get("source_resolved_flavor_terms", [])
            if isinstance(term, Mapping)
        ]
        wave_family: Dict[str, object] = {
            "kind": "finite_explicit",
            "waves": resolved_waves,
            "finite_wave_count": len(resolved_waves),
            "finite_total_rank": global_finite_rank,
            "channel_coefficient_support_size": (
                _finite_namespace_support_size(
                    resolved_waves,
                    flavor_authority=flavor_authority,
                )
            ),
        }
        total_amplitude_ast = {
            "op": "add",
            "terms": [wave["full_wave_amplitude_ast"] for wave in resolved_waves],
        }
        external_projection_terms = _finite_external_projection_terms(
            physical_channel,
            wave_runtime_authority=wave_runtime_authority,
            amplitude_pieces_by_permutation=projection_pieces,
        )
        lazy_generator_fingerprint = ""
    elif mode == "lazy_untruncated_jacobi":
        if not isinstance(lazy_generator, Mapping):
            raise ValueError("lazy channel amplitude authority lost its generator")
        references = _channel_source_term_references(physical_channel)
        source_terms = _materialize_base_source_terms(
            references, flavor_authority=flavor_authority
        )
        wave_family = {
            "kind": "lazy_untruncated_jacobi",
            "wave_generator": copy.deepcopy(dict(lazy_generator)),
            "finite_wave_count": None,
            "finite_total_rank": None,
        }
        total_amplitude_ast = _lazy_total_amplitude_ast(
            physical_channel,
            wave_runtime_authority=wave_runtime_authority,
            flavor_authority=flavor_authority,
        )
        external_projection_terms = _lazy_external_projection_terms(
            physical_channel,
            total_amplitude_ast=total_amplitude_ast,
            wave_runtime_authority=wave_runtime_authority,
        )
        lazy_generator_fingerprint = str(
            lazy_generator.get("fingerprint", "")
        ) or _fingerprint(lazy_generator)
    else:
        raise ValueError("unsupported channel amplitude authority mode")
    authority: Dict[str, object] = {
        "schema": MODULE9_CHANNEL_AMPLITUDE_AUTHORITY_SCHEMA,
        "channel_id": channel_id,
        "physical_channel_fingerprint": _fingerprint(physical_channel),
        "physical_identical_stabilizer_ref": str(
            stabilizer.get("fingerprint", "")
        ),
        "kinematic_dictionary_ref": kinematic_dictionary_ref,
        "module8_handoff_ref": module8_handoff_ref,
        "module8_spin_response_ref": module8_spin_response_ref,
        "wave_lift_mode": mode,
        "source_resolved_flavor_terms": source_terms,
        "wave_family": wave_family,
        "total_amplitude_ast": total_amplitude_ast,
        "external_state_projection_terms": external_projection_terms,
        "source_resolved_term_count": len(source_terms),
        "lazy_generator_fingerprint": lazy_generator_fingerprint,
        "construction_policy": "once_at_channel_index_producer",
        "external_projection_sum_contract": (
            "total_amplitude_equals_sum_of_ordered_projection_fragments"
        ),
    }
    # The channel ID labels its single amplitude authority; the amplitude is not hashed.
    authority["fingerprint"] = f"{MODULE9_CHANNEL_AMPLITUDE_AUTHORITY_SCHEMA}:{channel_id}"
    return _freeze_runtime_authority(authority)


def _finite_namespace_support_size(
    waves: Sequence[Mapping[str, object]],
    *,
    flavor_authority: Mapping[str, object],
) -> int:
    namespace_catalog = flavor_authority.get(
        "coefficient_namespace_views", {}
    )
    if not isinstance(namespace_catalog, Mapping):
        raise ValueError("finite namespace-view catalog is malformed")
    support_ids = set()
    for wave in waves:
        if not isinstance(wave, Mapping):
            raise ValueError("finite wave view is malformed")
        for view_ref in wave.get("flavor_namespace_views", []):
            if not isinstance(view_ref, Mapping):
                raise ValueError("finite wave namespace reference is malformed")
            for view_id in view_ref.get("namespace_view_ids", []):
                view = namespace_catalog.get(str(view_id))
                if not isinstance(view, Mapping):
                    raise ValueError(
                        "finite wave namespace reference is stale"
                    )
                block_id = str(
                    view.get("compatibility_block_id", "")
                )
                wave_id = str(view.get("wave_id", ""))
                block = flavor_authority.get(
                    "compatibility_blocks", {}
                ).get(block_id)
                if not isinstance(block, Mapping) or not wave_id:
                    raise ValueError(
                        "finite wave namespace block reference is stale"
                    )
                support_ids.update(
                    f"{base_id}::wave:{wave_id}"
                    for base_id in map(
                        str,
                        block.get("base_reduced_coefficient_ids", []),
                    )
                    if wave_id in flavor_authority["global_parameter_basis"]["independent_wave_support"].get(base_id, [])
                )
    return len(support_ids)


def _runtime_header_projection(
    index: Mapping[str, object],
) -> Dict[str, object]:
    """Return the fixed-size public-query header commitment."""

    return {
        "schema": index.get("schema"),
        "status": index.get("status"),
        "retention": index.get("retention"),
        "failure": index.get("failure"),
        "fingerprint": index.get("fingerprint"),
        "run_kind": index.get("run_kind"),
        "module8_handoff_fingerprint": index.get(
            "module8_handoff_fingerprint"
        ),
        "wave_lift_mode": index.get("wave_lift_mode"),
    }


def _compact_observable_reference_ast_refs(
    channel: Mapping[str, object],
) -> Dict[str, object]:
    raw = channel.get("observable_reference_asts")
    if not isinstance(raw, Mapping):
        raise ValueError("channel observable reference catalog is malformed")
    output: Dict[str, object] = {}
    for kind, record in raw.items():
        if not isinstance(record, Mapping):
            raise ValueError("channel observable reference is malformed")
        output[str(kind)] = {
            "schema": str(record.get("schema", "")),
            "fingerprint": str(record.get("fingerprint", "")),
            "channel_amplitude_authority_ref": str(
                record.get("channel_amplitude_authority_ref", "")
            ),
            "channel_amplitude_json_pointer": str(
                record.get("channel_amplitude_json_pointer", "")
            ),
        }
    return output


def _compact_channel_query_metadata(
    channel: Mapping[str, object],
) -> Dict[str, object]:
    reference = channel.get("channel_amplitude_authority_ref")
    if not isinstance(reference, Mapping):
        raise ValueError("channel amplitude authority reference is malformed")
    payload: Dict[str, object] = {
        "channel_id": str(channel.get("channel_id", "")),
        "channel_amplitude_json_pointer": str(
            reference.get("json_pointer", "")
        ),
        "source_resolved_term_count": int(
            reference.get("source_resolved_term_count", -1)
        ),
        "channel_amplitude_authority_fingerprint": str(
            reference.get("fingerprint", "")
        ),
        "lazy_generator_fingerprint": str(
            reference.get("lazy_generator_fingerprint", "")
        ),
        "observable_reference_ast_refs": (
            _compact_observable_reference_ast_refs(channel)
        ),
    }
    payload["metadata_commitment"] = _fingerprint(payload)
    return payload


def _finite_wave_selector_key(wave_key: object) -> str:
    if isinstance(wave_key, str):
        return "wave_id:" + wave_key
    return "wave_key:" + _fingerprint(wave_key)


def _deep_freeze_index_runtime(index: _SealedChannelIndex) -> None:
    """Freeze every Module 9-owned nested authority."""

    runtime = index.get("runtime_context")
    if not isinstance(runtime, Mapping):
        raise ValueError("Module 9 index lost its runtime context before sealing")
    frozen_runtime = {
        key: (
            value
            if key == "module8_run"
            else _freeze_runtime_authority(value)
        )
        for key, value in runtime.items()
    }
    for key, value in list(index.items()):
        index[key] = (
            _FrozenDict(frozen_runtime)
            if key == "runtime_context"
            else _freeze_runtime_authority(value)
        )
    channels = index.get("channels")
    index._channel_lookup = MappingProxyType(
        {
            str(channel.get("channel_id", "")): channel
            for channel in channels
            if isinstance(channel, Mapping)
        }
    )
    index._deep_frozen = True


def _closed_materialization_cache(
    records_by_channel: Mapping[str, Sequence[Mapping[str, object]]],
) -> Dict[str, object]:
    entries: Dict[str, object] = {}
    channel_refs: Dict[str, List[Dict[str, object]]] = {}
    for channel_id in sorted(map(str, records_by_channel)):
        refs = []
        for record in records_by_channel[channel_id]:
            if not isinstance(record, Mapping):
                raise ValueError("materialization cache received a malformed record")
            fingerprint = str(record.get("fingerprint", ""))
            if not fingerprint:
                raise ValueError("materialization cache record has no fingerprint")
            cache_key = _fingerprint(
                {
                    "channel_id": channel_id,
                    "wave_id": str(record.get("wave_id", "")),
                    "wave_key": record.get("wave_key"),
                    "record_fingerprint": fingerprint,
                }
            )
            if cache_key in entries:
                raise ValueError("materialization cache key is duplicated")
            entries[cache_key] = record
            refs.append(
                {
                    "cache_key": cache_key,
                    "wave_id": str(record.get("wave_id", "")),
                    "record_fingerprint": fingerprint,
                }
            )
        if refs:
            channel_refs[channel_id] = refs
    payload: Dict[str, object] = {
        "schema": MODULE9_MATERIALIZATION_CACHE_SCHEMA,
        "retention": "in_memory_current_run_only",
        "entries": entries,
        "channel_refs": channel_refs,
        "entry_count": len(entries),
    }
    payload["fingerprint"] = _fingerprint(payload)
    return payload


def _build_channel_observable_index(
    *,
    flavor_spec_fingerprint: str,
    ordered_template: Mapping[str, object],
    channel_map: Mapping[str, object],
    lifted: Mapping[str, object],
    physical: Mapping[str, object],
    module8_handoff: Mapping[str, object],
    jobs: int,
    run_kind: str,
    module8_run: object,
    producer_stage_diagnostics: Mapping[str, object],
    diagnostics_ledger: _ProducerStageDiagnostics,
) -> Dict[str, object]:
    """Close the complete transient channel-to-observable index."""

    if physical.get("schema") != MODULE9_PHYSICAL_SCHEMA:
        raise ValueError("physical-amplitude handoff has an unsupported schema")
    kinematics = _symbolic_kinematic_dictionary(module8_handoff)
    mode = str(lifted.get("wave_lift_mode", ""))
    if mode not in {"finite_explicit", "lazy_untruncated_jacobi"}:
        raise ValueError("Module 9 wave-lift mode is unsupported")
    finite_waves, lazy_generator = _module8_wave_source(module8_run)
    flavor_authority = physical.get("flavor_lift_authority")
    if not isinstance(flavor_authority, Mapping):
        raise ValueError(
            "physical-amplitude handoff lost its flavor-lift authority"
        )
    wave_runtime_authority = physical.get("wave_runtime_authority")
    if not isinstance(wave_runtime_authority, Mapping):
        raise ValueError(
            "physical-amplitude handoff lost its wave-runtime authority"
        )
    short_distance_sources = _short_distance_source_refs(channel_map)
    global_finite_rank = (
        len(channel_map["global_parameter_basis"]["pivots"])
        if mode == "finite_explicit"
        else None
    )
    slot_authority = physical.get("slot_permutation_authority")
    boundary_certificate = physical.get(
        "flavor_spin_identity_boundary_certificate"
    )
    component_census = physical.get("physical_component_census_authority")
    private_digest = physical.get(
        "integrated_private_stage_certificate_digest"
    )
    if not all(
        isinstance(value, Mapping)
        for value in (
            slot_authority,
            boundary_certificate,
            component_census,
            private_digest,
        )
    ):
        raise ValueError("Module 9 physical handoff lost a sealed authority")
    channels = []
    physical_channels: Dict[str, Dict[str, object]] = {}
    channel_amplitude_authorities: Dict[str, Mapping[str, object]] = {}
    kinematic_dictionary_ref = _fingerprint(kinematics)
    module8_handoff_ref = _module8_live_handoff(module8_run)[1]
    module8_spin_response_ref = _fingerprint(
        module8_handoff.get("spin_response", {})
    )
    angular_observables = angular_observables_in_scope(
        len(module8_handoff["particle_kinematics"]["daughters"])
    )
    amplitude_sealing_started = time.perf_counter()
    for raw_channel in physical.get("channels", []):
        if not isinstance(raw_channel, Mapping):
            raise ValueError("physical-amplitude channel entry is malformed")
        channel_id = str(raw_channel.get("physical_channel_id", ""))
        if not channel_id or channel_id in physical_channels:
            raise ValueError(
                "physical channel IDs are empty or duplicated"
            )
        physical_channels[channel_id] = raw_channel
        stabilizer = raw_channel.get("physical_identical_stabilizer")
        if not isinstance(stabilizer, Mapping):
            raise ValueError("physical channel lost its identical stabilizer")
        amplitude_authority = _seal_channel_amplitude_authority(
            channel_id=channel_id,
            physical_channel=raw_channel,
            mode=mode,
            finite_waves=finite_waves,
            lazy_generator=lazy_generator,
            flavor_authority=flavor_authority,
            wave_runtime_authority=wave_runtime_authority,
            short_distance_sources=short_distance_sources,
            global_finite_rank=global_finite_rank,
            kinematic_dictionary_ref=kinematic_dictionary_ref,
            module8_handoff_ref=module8_handoff_ref,
            module8_spin_response_ref=module8_spin_response_ref,
        )
        channel_amplitude_authorities[channel_id] = amplitude_authority
        amplitude_pointer = (
            "/runtime_context/channel_amplitude_authorities/"
            + _json_pointer_escape(channel_id)
        )
        amplitude_ref = {
            "schema": MODULE9_CHANNEL_AMPLITUDE_AUTHORITY_SCHEMA,
            "json_pointer": amplitude_pointer,
            "fingerprint": str(amplitude_authority["fingerprint"]),
            "source_resolved_term_count": int(
                amplitude_authority["source_resolved_term_count"]
            ),
            "lazy_generator_fingerprint": str(
                amplitude_authority["lazy_generator_fingerprint"]
            ),
        }
        observable_reference_asts = _observable_reference_asts(
            channel_id=channel_id,
            amplitude_authority_fingerprint=str(
                amplitude_authority["fingerprint"]
            ),
            amplitude_pointer=amplitude_pointer,
            kinematic_dictionary_ref=kinematic_dictionary_ref,
            identical_stabilizer_ref=str(stabilizer.get("fingerprint", "")),
            module8_handoff_ref=module8_handoff_ref,
            module8_spin_response_ref=module8_spin_response_ref,
            angular_observables=angular_observables,
        )
        external_projection_terms = amplitude_authority.get(
            "external_state_projection_terms"
        )
        if not isinstance(external_projection_terms, Sequence) or isinstance(
            external_projection_terms, (str, bytes, bytearray, Mapping)
        ):
            raise ValueError("channel external projection authority is malformed")
        external_projection_ref: Dict[str, object] = {
            "schema": "su3-module9-external-state-projection-authority-ref",
            "channel_id": channel_id,
            "channel_amplitude_authority_ref": str(
                amplitude_authority["fingerprint"]
            ),
            "terms": [
                {
                    "projection_term_id": str(term["projection_term_id"]),
                    "slot_action_id": str(term["slot_action_id"]),
                    "basis_component_ids_in_external_slots": list(
                        map(
                            str,
                            term["basis_component_ids_in_external_slots"],
                        )
                    ),
                    "json_pointer": (
                        amplitude_pointer
                        + "/external_state_projection_terms/"
                        + str(ordinal)
                    ),
                }
                for ordinal, term in enumerate(external_projection_terms)
                if isinstance(term, Mapping)
            ],
        }
        if len(external_projection_ref["terms"]) != len(external_projection_terms):
            raise ValueError("channel external projection term is malformed")
        external_projection_ref["fingerprint"] = _fingerprint(
            external_projection_ref
        )
        if mode == "finite_explicit":
            if not finite_waves:
                raise ValueError(
                    f"finite physical channel {channel_id} has no waves"
                )
            wave_family: Dict[str, object] = {
                "kind": "finite_explicit",
                "finite_wave_count": len(finite_waves),
                "finite_total_rank": global_finite_rank,
            }
        else:
            wave_family = {
                "kind": "lazy_untruncated_jacobi",
                "finite_wave_count": None,
                "finite_total_rank": None,
            }
        channel_entry: Dict[str, object] = {
            "channel_id": channel_id,
            "initial": copy.deepcopy(raw_channel.get("initial", [])),
            "final_canonical": copy.deepcopy(
                raw_channel.get("final_canonical", [])
            ),
            "wave_family": wave_family,
            "physical_channel_fingerprint": _fingerprint(raw_channel),
            "physical_identical_stabilizer": copy.deepcopy(
                dict(stabilizer)
            ),
            "channel_amplitude_authority_ref": amplitude_ref,
            "external_state_projection_authority_ref": external_projection_ref,
            "observable_reference_asts": observable_reference_asts,
        }
        channels.append(channel_entry)
    amplitude_catalog_ref = _fingerprint(
        {
            channel_id: str(authority.get("fingerprint", ""))
            for channel_id, authority in sorted(
                channel_amplitude_authorities.items()
            )
        }
    )
    diagnostics_ledger.checkpoint(
        "channel_amplitude_sealing",
        started=amplitude_sealing_started,
        authority_ref=amplitude_catalog_ref,
    )
    reference_index_started = time.perf_counter()
    payload = _SealedChannelIndex({
        "schema": MODULE9_INDEX_SCHEMA,
        "status": "pending_user_review",
        "retention": "in_memory_current_run_only",
        "failure": None,
        "flavor_spec_fingerprint": flavor_spec_fingerprint,
        "ordered_template_fingerprint": str(
            ordered_template.get("fingerprint", "")
        ),
        "ordered_channel_map_fingerprint": str(
            channel_map.get("fingerprint", "")
        ),
        "lifted_map_fingerprint": str(lifted.get("fingerprint", "")),
        "physical_amplitude_fingerprint": str(
            physical.get("fingerprint", "")
        ),
        "module8_handoff_fingerprint": module8_handoff_ref,
        "jobs": jobs,
        "run_kind": run_kind,
        "wave_lift_mode": mode,
        "finite_total_rank_reported": mode == "finite_explicit",
        "finite_total_rank": global_finite_rank,
        "short_distance_sources": copy.deepcopy(
            channel_map.get("short_distance_sources", {})
        ),
        "short_distance_factors_explicit": True,
        "kinematic_dictionary": kinematics,
        "slot_permutation_authority": copy.deepcopy(dict(slot_authority)),
        "flavor_spin_identity_boundary_certificate": copy.deepcopy(
            dict(boundary_certificate)
        ),
        "physical_component_census_authority": copy.deepcopy(
            dict(component_census)
        ),
        "integrated_private_stage_certificate_digest": copy.deepcopy(
            dict(private_digest)
        ),
        "producer_stage_diagnostics": dict(producer_stage_diagnostics),
        "identical_particle_normalization": {
            "symmetrization": str(physical.get("symmetrization", "")),
            "slot_permutation_authority_ref": str(
                slot_authority.get("fingerprint", "")
            ),
            "phase_space_divisor_scope": "per_channel_physical_stabilizer",
            "factorial_applied_exactly_once_per_channel": bool(
                physical.get("factorial_applied_exactly_once_per_channel")
            ),
        },
        "channels": sorted(channels, key=lambda item: str(item["channel_id"])),
        "runtime_context": {
            "module8_run": module8_run,
            "module8_handoff": module8_handoff,
            "flavor_lift_authority": flavor_authority,
            "wave_runtime_authority": wave_runtime_authority,
            "physical_channels": physical_channels,
            "channel_amplitude_authorities": channel_amplitude_authorities,
            "materialization_cache": _closed_materialization_cache({}),
        },
        "validation": {
            "ordered_flavor_expansion": True,
            "source_resolved_ckm_wilson": True,
            "kpw_permutation_commutation": (
                channel_map.get(
                    "kpw_permutation_commutation", {}
                ).get("passed")
                is True
            ),
            "full_identical_particle_action": True,
            "slot_action_separate_from_physical_statistics": True,
            "physical_component_census_reused": True,
            "flavor_geometry_validated_once_per_authority": True,
            "wave_namespace_bijections_validated_per_compatibility_block": True,
            "source_resolved_amplitude_sealed_once_per_channel": True,
            "observable_reference_ast_only": True,
            "no_persistent_serialization": True,
        },
    })
    payload._channel_lookup = MappingProxyType(
        {
            str(channel["channel_id"]): channel
            for channel in payload["channels"]
            if isinstance(channel, Mapping)
        }
    )
    payload["fingerprint"] = _module9_index_fingerprint(payload)
    diagnostics_ledger.checkpoint(
        "channel_reference_index_assembly",
        started=reference_index_started,
        authority_ref=str(payload["fingerprint"]),
    )
    return payload


def _module9_index_fingerprint(
    index: Mapping[str, object],
) -> str:
    """Hash compact authority refs, never one monolithic logical object."""

    runtime = index.get("runtime_context", {})
    authority = (
        runtime.get("flavor_lift_authority", {})
        if isinstance(runtime, Mapping)
        else {}
    )
    physical_channels = (
        runtime.get("physical_channels", {})
        if isinstance(runtime, Mapping)
        else {}
    )
    wave_runtime = (
        runtime.get("wave_runtime_authority", {})
        if isinstance(runtime, Mapping)
        else {}
    )
    channel_amplitudes = (
        runtime.get("channel_amplitude_authorities", {})
        if isinstance(runtime, Mapping)
        else {}
    )
    channels = index.get("channels", [])
    sources = index.get("short_distance_sources", {})
    if not isinstance(channels, list) or not isinstance(sources, Mapping):
        raise ValueError("Module 9 index fingerprint input is malformed")
    payload = {
        "schema": index.get("schema"),
        "run_kind": index.get("run_kind"),
        "status": index.get("status"),
        "retention": index.get("retention"),
        "failure": index.get("failure"),
        "flavor_spec_fingerprint": index.get("flavor_spec_fingerprint"),
        "ordered_template_fingerprint": index.get(
            "ordered_template_fingerprint"
        ),
        "ordered_channel_map_fingerprint": index.get(
            "ordered_channel_map_fingerprint"
        ),
        "lifted_map_fingerprint": index.get("lifted_map_fingerprint"),
        "physical_amplitude_fingerprint": index.get(
            "physical_amplitude_fingerprint"
        ),
        "module8_handoff_fingerprint": index.get(
            "module8_handoff_fingerprint"
        ),
        "wave_lift_mode": index.get("wave_lift_mode"),
        "finite_total_rank_reported": index.get(
            "finite_total_rank_reported"
        ),
        "finite_total_rank": index.get("finite_total_rank"),
        "short_distance_factors_explicit": index.get(
            "short_distance_factors_explicit"
        ),
        "kinematic_dictionary_ref": _fingerprint(
            index.get("kinematic_dictionary", {})
        ),
        "slot_permutation_authority_ref": str(
            index.get("slot_permutation_authority", {}).get(
                "fingerprint", ""
            )
        ),
        "flavor_spin_identity_boundary_ref": str(
            index.get("flavor_spin_identity_boundary_certificate", {}).get(
                "fingerprint", ""
            )
        ),
        "physical_component_census_ref": str(
            index.get("physical_component_census_authority", {}).get(
                "fingerprint", ""
            )
        ),
        "integrated_private_stage_certificate_ref": str(
            index.get("integrated_private_stage_certificate_digest", {}).get(
                "fingerprint", ""
            )
        ),
        "identical_particle_normalization": index.get(
            "identical_particle_normalization"
        ),
        "source_refs": [
            {
                "source_id": str(source_id),
                "fingerprint": str(source.get("fingerprint", ""))
                if isinstance(source, Mapping)
                else "",
            }
            for source_id, source in sorted(
                sources.items(), key=lambda item: str(item[0])
            )
        ],
        "channel_refs": [
            {
                "channel_id": str(channel.get("channel_id", "")),
                "fingerprint": _fingerprint(channel),
            }
            for channel in channels
            if isinstance(channel, Mapping)
        ],
        "validation": index.get("validation"),
    }
    payload["runtime_context_refs"] = {
        "module8_handoff_fingerprint": str(
            index.get("module8_handoff_fingerprint", "")
        ),
        "flavor_lift_authority_fingerprint": str(
            authority.get("fingerprint", "")
        )
        if isinstance(authority, Mapping)
        else "",
        "physical_amplitude_fingerprint": str(
            index.get("physical_amplitude_fingerprint", "")
        ),
        "wave_runtime_authority_fingerprint": str(
            wave_runtime.get("fingerprint", "")
        )
        if isinstance(wave_runtime, Mapping)
        else "",
        "physical_channel_count": (
            len(physical_channels)
            if isinstance(physical_channels, Mapping)
            else -1
        ),
        "channel_amplitude_authority_count": (
            len(channel_amplitudes)
            if isinstance(channel_amplitudes, Mapping)
            else -1
        ),
    }
    return _fingerprint(payload)


def _physical_channel_runtime(
    index: Mapping[str, object],
    channel: Mapping[str, object],
) -> Mapping[str, object]:
    """Resolve one selected physical-channel authority row."""

    runtime = index.get("runtime_context")
    catalog = (
        runtime.get("physical_channels")
        if isinstance(runtime, Mapping)
        else None
    )
    channel_id = str(channel.get("channel_id", ""))
    raw = catalog.get(channel_id) if isinstance(catalog, Mapping) else None
    if not isinstance(raw, Mapping):
        raise ValueError("selected physical-channel authority is unavailable")
    return raw


def _channel_amplitude_authority(
    index: Mapping[str, object],
    channel: Mapping[str, object],
) -> Mapping[str, object]:
    """Resolve exactly one sealed channel-amplitude fragment."""

    runtime = index.get("runtime_context")
    catalog = (
        runtime.get("channel_amplitude_authorities")
        if isinstance(runtime, Mapping)
        else None
    )
    channel_id = str(channel.get("channel_id", ""))
    authority = catalog.get(channel_id) if isinstance(catalog, Mapping) else None
    if not isinstance(authority, Mapping):
        raise ValueError("selected channel amplitude authority is unavailable")
    return authority


def _module9_failure(
    *,
    api: str,
    stage: str,
    error: BaseException,
    producer_diagnostics: Mapping[str, object] | None = None,
    upstream_certificate_refs: Mapping[str, object] | None = None,
) -> Dict[str, object]:
    if isinstance(error, _Module9TypedError):
        status = error.category
        error_code = error.code
        details = dict(error.details)
        resource_blocker_type = None
    elif isinstance(error, MemoryError):
        status = "computation_resource_blocker"
        error_code = "memory_exhausted"
        details = {}
        resource_blocker_type = "memory"
    elif isinstance(error, TimeoutError):
        status = "computation_resource_blocker"
        error_code = "computation_timeout"
        details = {}
        resource_blocker_type = "time"
    elif isinstance(error, RuntimeError) and (
        "start a new process before the current process has finished"
        in str(error)
    ):
        status = "computation_resource_blocker"
        error_code = "process_bootstrap_guard_missing"
        details = {
            "execution_contract": (
                "guard the Windows multiprocessing entry point with "
                "if __name__ == '__main__'"
            )
        }
        resource_blocker_type = "process_bootstrap"
    elif isinstance(error, OSError):
        status = "computation_resource_blocker"
        error_code = "filesystem_or_process_resource_error"
        details = {"errno": getattr(error, "errno", None)}
        resource_blocker_type = "filesystem_or_process"
    elif isinstance(error, (KeyError, TypeError, ValueError)) and stage in {
        "input_validation",
        "integrated_input_validation",
        "channel_query",
        "wave_materialization",
        "requested_wave_materialization",
    }:
        status = "contract_validation_blocker"
        error_code = "invalid_public_request"
        details = {}
        resource_blocker_type = None
    else:
        status = "needs_rule_update"
        error_code = "untyped_internal_validation_failure"
        details = {}
        resource_blocker_type = None
    payload: Dict[str, object] = {
        "schema": MODULE9_FAILURE_SCHEMA,
        "status": status,
        "retention": "in_memory_current_run_only",
        "api": api,
        "stage": stage,
        "error_type": type(error).__name__,
        "error_code": error_code,
        "message": str(error),
        "details": details,
        "resource_blocker_type": resource_blocker_type,
        "producer_stage_diagnostics": dict(producer_diagnostics or {}),
        "upstream_certificate_refs": dict(
            upstream_certificate_refs or {}
        ),
        "upstream_certificates_preserved": bool(upstream_certificate_refs),
        "partial_result_delivered": False,
    }
    payload["fingerprint"] = _fingerprint(payload)
    return payload


def _resolve_run_input(
    spec: Mapping[str, object],
) -> Tuple[Dict[str, object], Dict[str, object]]:
    if not isinstance(spec, Mapping):
        raise ValueError("Module 9 run input must be an object")
    _unknown_keys(
        spec,
        {"schema", "flavor_spec", "spin_kinematics", "theory_choices"},
        "Module 9 run input",
    )
    if spec.get("schema") != MODULE9_RUN_INPUT_SCHEMA:
        raise ValueError(
            f"Module 9 run input must use schema {MODULE9_RUN_INPUT_SCHEMA}"
        )
    from su3_hamiltonian_scope import resolved_run_input
    spec = resolved_run_input(spec)
    flavor_spec = spec.get("flavor_spec")
    spin_declaration = spec.get("spin_kinematics")
    if not isinstance(flavor_spec, Mapping) or not isinstance(
        spin_declaration, Mapping
    ):
        raise ValueError(
            "Module 9 run input requires flavor_spec and a spin declaration"
        )
    allowed = {
        "schema",
        "mode_id",
        "parent",
        "daughters",
        "phase_space_chart",
        "parent_density",
        "daughter_spin_roles",
    }
    unknown = sorted(set(spin_declaration) - allowed)
    required = {
        "schema",
        "mode_id",
        "parent",
        "daughters",
        "daughter_spin_roles",
    }
    missing = sorted(required - set(spin_declaration))
    if unknown or missing:
        raise ValueError(
            "Module 9 spin declaration is not closed: "
            f"unknown={unknown}, missing={missing}"
        )
    if spin_declaration.get("schema") != MODULE9_SPIN_DECLARATION_SCHEMA:
        raise ValueError("Module 9 spin declaration has an unsupported schema")
    require_answer_free_input(
        spin_declaration, context="Module 9 spin declaration"
    )
    _scan_forbidden_keys(spin_declaration, "Module 9 spin declaration")
    return (
        dict(_without_default_su3_breaking(copy.deepcopy(dict(flavor_spec)))),
        copy.deepcopy(dict(spin_declaration)),
    )


def _prepare_integrated_module0_flavor_run(
    flavor_spec: Mapping[str, object],
    spin_declaration: Mapping[str, object],
) -> Tuple[
    Dict[str, object],
    List[Dict[str, object]],
    str,
    Dict[str, object],
]:
    """Run only integrated Module 0 and prepare the ordered flavor input."""

    integrated_spec = copy.deepcopy(dict(flavor_spec))
    process = integrated_spec.get("process")
    if not isinstance(process, MutableMapping):
        raise ValueError("integrated flavor process is malformed")
    final_particles = process.get("final_particles")
    if not isinstance(final_particles, list):
        raise ValueError("integrated flavor final-particle list is malformed")
    spin_by_slot = {
        str(row.get("slot_id", "")): row
        for row in spin_declaration["daughters"]
        if isinstance(row, Mapping)
    }
    for particle in final_particles:
        if not isinstance(particle, MutableMapping):
            raise ValueError("integrated flavor final particle is malformed")
        particle_id = str(particle.get("id", ""))
        spin_row = spin_by_slot.get(particle_id)
        if not isinstance(spin_row, Mapping):
            raise ValueError(
                f"spin declaration has no ordered daughter {particle_id!r}"
            )
        derived_sign = (
            1 if int(spin_row.get("spin_twice", -1)) % 2 == 0 else -1
        )
        if "exchange_sign" in particle and int(particle["exchange_sign"]) != derived_sign:
            raise _Module9TypedError(
                "exchange_statistics_mismatch",
                "flavor exchange_sign disagrees with daughter spin statistics",
                details={"particle_id": particle_id},
            )
        particle["exchange_sign"] = derived_sign
    ordered, groups, _ignored_physical_groups, _derived_fingerprint = (
        _make_ordered_slot_spec(integrated_spec)
    )
    authoritative_fingerprint = _fingerprint(flavor_spec)
    prepared_input = _prepare_pipeline_input(ordered)
    particle_data = prepared_input.get("particle_data")
    if not isinstance(particle_data, Mapping):
        raise ValueError("prepared Module 0 produced no normalized particles")
    component_registry = particle_data.get("component_registry")
    if not isinstance(component_registry, Mapping):
        raise ValueError("prepared Module 0 produced no component registry")
    return ordered, groups, authoritative_fingerprint, prepared_input


def _prepare_integrated_module8_group_declarations(
    prepared_input: Mapping[str, object],
    groups: Sequence[Mapping[str, object]],
    spin_declaration: Mapping[str, object],
) -> Tuple[
    List[Dict[str, object]],
    List[Dict[str, object]],
    List[Dict[str, object]],
]:
    """Derive the shared exchange and resolved-identity group declarations."""

    particle_data = prepared_input["particle_data"]
    component_registry = particle_data["component_registry"]
    exchangeable_declarations = [
        {
            "group_id": str(group["group_id"]),
            "slots": list(group["member_particle_ids"]),
        }
        for group in groups
    ]
    binding_by_final_position = {
        int(binding["slot_position"]): binding
        for binding in component_registry.get("bindings", [])
        if isinstance(binding, Mapping) and binding.get("stage") == "final"
    }
    physical_declarations = []
    physical_groups = []
    if all(
        binding_by_final_position.get(position, {}).get("identity_resolution")
        == "resolved_component"
        for position in range(len(spin_declaration["daughters"]))
    ):
        for group in groups:
            grouped_components: Dict[str, List[str]] = {}
            for position, slot_id in zip(
                group["member_final_positions"],
                group["member_particle_ids"],
            ):
                canonical = str(
                    binding_by_final_position[int(position)].get(
                        "canonical_component_id", ""
                    )
                )
                grouped_components.setdefault(canonical, []).append(str(slot_id))
            for component_index, (canonical, slots) in enumerate(
                sorted(grouped_components.items())
            ):
                if len(slots) >= 2:
                    group_id = f"{group['group_id']}:component:{component_index}"
                    physical_declarations.append(
                        {
                            "group_id": group_id,
                            "slots": slots,
                            "canonical_component_id": canonical,
                        }
                    )
                    physical_groups.append(
                        {
                            "group_id": group_id,
                            "member_particle_ids": slots,
                            "member_final_positions": [
                                int(position)
                                for slot in slots
                                for position, member in zip(
                                    group["member_final_positions"],
                                    group["member_particle_ids"],
                                )
                                if str(member) == slot
                            ],
                            "statistics": str(group["statistics"]),
                            "canonical_component_id": canonical,
                            "exchangeable_slot_group": str(group["group_id"]),
                        }
                    )
    return exchangeable_declarations, physical_declarations, physical_groups


def _run_integrated_module8_spin_run(
    prepared_input: Mapping[str, object],
    spin_declaration: Mapping[str, object],
    *,
    exchangeable_declarations: Sequence[Mapping[str, object]],
    physical_declarations: Sequence[Mapping[str, object]],
    physical_groups: Sequence[Mapping[str, object]],
) -> Tuple[List[Dict[str, object]], Mapping[str, object], object]:
    """Run Module 8 from group declarations already derived at Module 0."""

    component_registry = prepared_input["particle_data"]["component_registry"]
    try:
        from module8_spin_kinematics import (
            _build_spin_kinematics_input,
            _module8_handoff_same_run,
            run_module8,
        )
    except ImportError as exc:
        raise ValueError(
            "Module 8 input-only current-run API is unavailable"
        ) from exc
    spin_input = _build_spin_kinematics_input(
        mode_id=spin_declaration["mode_id"],
        component_registry=component_registry,
        parent=spin_declaration["parent"],
        daughters=spin_declaration["daughters"],
        exchangeable_slot_groups=exchangeable_declarations,
        physical_identical_groups=physical_declarations,
        phase_space_chart=spin_declaration.get("phase_space_chart"),
        parent_density=spin_declaration.get("parent_density"),
        daughter_spin_roles=spin_declaration["daughter_spin_roles"],
    )
    module8_run = run_module8(spin_input)
    module8_handoff, _handoff_fingerprint = _module8_handoff_same_run(
        module8_run
    )
    return [dict(group) for group in physical_groups], module8_handoff, module8_run


def _prepare_integrated_module8_spin_run(
    prepared_input: Mapping[str, object],
    groups: Sequence[Mapping[str, object]],
    spin_declaration: Mapping[str, object],
) -> Tuple[List[Dict[str, object]], Mapping[str, object], object]:
    """Build and run only Module 8 from one prepared Module 0 authority."""

    (
        exchangeable_declarations,
        physical_declarations,
        physical_groups,
    ) = _prepare_integrated_module8_group_declarations(
        prepared_input,
        groups,
        spin_declaration,
    )
    return _run_integrated_module8_spin_run(
        prepared_input,
        spin_declaration,
        exchangeable_declarations=exchangeable_declarations,
        physical_declarations=physical_declarations,
        physical_groups=physical_groups,
    )


def _prepare_integrated_flavor_spin_run(
    flavor_spec: Mapping[str, object],
    spin_declaration: Mapping[str, object],
) -> Tuple[
    Dict[str, object],
    List[Dict[str, object]],
    List[Dict[str, object]],
    str,
    Dict[str, object],
    Dict[str, object],
    object,
]:
    """Run Module 0 once, then derive Module 8 from that same registry."""

    (
        ordered,
        groups,
        authoritative_fingerprint,
        prepared_input,
    ) = _prepare_integrated_module0_flavor_run(
        flavor_spec,
        spin_declaration,
    )
    (
        physical_groups,
        module8_handoff,
        module8_run,
    ) = _prepare_integrated_module8_spin_run(
        prepared_input,
        groups,
        spin_declaration,
    )
    return (
        ordered,
        groups,
        physical_groups,
        authoritative_fingerprint,
        prepared_input,
        module8_handoff,
        module8_run,
    )


def _normalize_jobs(jobs: object) -> int:
    if jobs == "auto":
        policy = ResourcePolicy.local()
        return policy.workers_for(policy.logical_cores)
    if isinstance(jobs, bool):
        raise ValueError("jobs must be 'auto' or a positive integer")
    try:
        converted = int(jobs)
    except (TypeError, ValueError) as exc:
        raise ValueError("jobs must be 'auto' or a positive integer") from exc
    if converted < 1:
        raise ValueError("jobs must be positive")
    return converted


def _selected_channel_recipe(
    index: Mapping[str, object],
    channel: Mapping[str, object],
    *,
    wave_key: object | None = None,
) -> Dict[str, object]:
    """Resolve one channel and its requested wave recipe."""

    physical_runtime = _physical_channel_runtime(index, channel)
    amplitude_authority = _channel_amplitude_authority(index, channel)
    family = channel.get("wave_family")
    authority_family = amplitude_authority.get("wave_family")
    if not isinstance(family, Mapping) or not isinstance(
        authority_family, Mapping
    ):
        raise ValueError("selected channel wave recipe is malformed")
    selected_wave: Mapping[str, object] | None = None
    if family.get("kind") == "finite_explicit":
        if wave_key is None:
            raise ValueError("finite materialization requires one explicit wave key")
        selector = _finite_wave_selector_key(wave_key)
        selected_wave = next(
            (
                wave
                for wave in authority_family.get("waves", [])
                if isinstance(wave, Mapping)
                and selector
                in (
                    _finite_wave_selector_key(str(wave.get("wave_id", ""))),
                    _finite_wave_selector_key(wave.get("wave_key")),
                )
            ),
            None,
        )
        if selected_wave is None:
            raise KeyError(f"finite channel has no requested wave {wave_key!r}")
    return {
        "physical_runtime": physical_runtime,
        "selected_wave": selected_wave,
        "channel_amplitude_authority": amplitude_authority,
    }


def _materialize_wave_or_raise(
    index: Mapping[str, object],
    channel_id: str,
    wave_key: object,
    *,
    _channel_override: Mapping[str, object] | None = None,
    _selected_recipe: Mapping[str, object] | None = None,
) -> Dict[str, object]:
    channel = _channel_override
    if channel is None:
        channel = (
            index._channel_lookup.get(str(channel_id))
            if isinstance(index, _SealedChannelIndex)
            else None
        )
    if not isinstance(channel, Mapping):
        raise KeyError(f"unknown Module 9 physical channel {channel_id!r}")
    selected_recipe = _selected_recipe
    if selected_recipe is None:
        selected_recipe = _selected_channel_recipe(
            index,
            channel,
            wave_key=wave_key,
        )
    family = channel.get("wave_family")
    if not isinstance(family, Mapping):
        raise ValueError("physical channel lost its wave family")
    runtime = index.get("runtime_context", {})
    if not isinstance(runtime, Mapping):
        raise ValueError("transient Module 9 runtime context is unavailable")
    if family.get("kind") == "finite_explicit":
        selected_wave = (
            selected_recipe.get("selected_wave")
            if isinstance(selected_recipe, Mapping)
            else None
        )
        if not isinstance(selected_wave, Mapping):
            raise KeyError(f"finite channel has no requested wave {wave_key!r}")
        resolved = _thaw_channel_authority(selected_wave)
        if not isinstance(resolved, Mapping):
            raise ValueError("selected finite-wave authority is malformed")
        raw_wave = {
            **dict(resolved),
            "finite_wave_count": int(family.get("finite_wave_count", 0)),
            "finite_total_rank": family.get("finite_total_rank"),
        }
        return _close_materialized_wave(
            index,
            channel=channel,
            channel_id=str(channel_id),
            mode="finite_explicit",
            raw_wave=raw_wave,
        )
    if family.get("kind") != "lazy_untruncated_jacobi":
        raise ValueError("physical channel has an unsupported wave family")
    if not isinstance(wave_key, Mapping):
        raise ValueError("lazy Jacobi materialization requires a complete wave key")
    flavor_authority = runtime.get("flavor_lift_authority")
    wave_runtime = runtime.get("wave_runtime_authority")
    if not isinstance(flavor_authority, Mapping) or not isinstance(
        wave_runtime, Mapping
    ):
        raise ValueError("transient flavor-lift authority is unavailable")
    sources = _short_distance_source_refs(index)
    physical_runtime = (
        selected_recipe.get("physical_runtime")
        if isinstance(selected_recipe, Mapping)
        else _physical_channel_runtime(index, channel)
    )
    if not isinstance(physical_runtime, Mapping):
        raise ValueError("channel lost its physical permutation runtime")
    try:
        from module8_spin_kinematics import (
            _materialize_jacobi_wave_same_run,
        )
    except ImportError as exc:
        raise ValueError(
            "Module 8 private same-run lazy materializer "
            "is unavailable"
        ) from exc
    record = _materialize_jacobi_wave_same_run(
        runtime.get("module8_run"),
        wave_key,
    )
    if not isinstance(record, Mapping):
        raise ValueError("Module 8 lazy materializer returned no wave record")
    if (
        record.get("schema")
        != "su3-module8-materialized-jacobi-wave"
        or record.get("status") != "complete"
        or record.get("retention") != "in_memory_current_run_only"
    ):
        raise ValueError("Module 8 lazy materializer returned a stale record")
    wave_id = str(record.get("wave_id", ""))
    if not wave_id:
        raise ValueError("materialized Jacobi wave has no structural ID")
    amplitude_addends = []
    physical_scalar_addends = []
    source_terms = []
    for addend in physical_runtime.get("permutation_addends", []):
        if not isinstance(addend, Mapping):
            raise ValueError("lazy physical permutation addend is malformed")
        action = _selected_action_record(addend, wave_runtime)
        records = [
            item
            for item in action.get("generator_records", [])
            if isinstance(item, Mapping)
        ]
        wave_key_actions = [
            copy.deepcopy(item.get("wave_key_action", {}))
            for item in records
        ]
        terms = _materialize_geometry_terms(
            flavor_authority,
            geometry_id=str(addend.get("flavor_geometry_id", "")),
            wave_id=wave_id,
            short_distance_sources=sources,
        )
        permutation_context = _selected_permutation_context(
            addend, action
        )
        permutation_context["wave_key_actions"] = wave_key_actions
        permutation_context["exact_recoupling"] = copy.deepcopy(
            record.get("permutation_recoupling")
        )
        piece, contextual_terms = _wave_amplitude_piece(
            wave=record,
            terms=terms,
            statistics_sign=int(addend.get("statistics_sign", 1)),
            prefactors=[
                {
                    "op": "apply_exact_wave_recoupling",
                    "generator_word": copy.deepcopy(
                        action.get("generator_word", [])
                    ),
                    "wave_key_actions": wave_key_actions,
                    "recoupling": copy.deepcopy(
                        record.get("permutation_recoupling")
                    ),
                }
            ],
            permutation_context=permutation_context,
        )
        amplitude_addends.append(piece)
        physical_scalar_addends.append(
            _wave_physical_scalar_piece(
                wave=record,
                terms=terms,
                statistics_sign=int(addend.get("statistics_sign", 1)),
                prefactors=[
                    {
                        "op": "apply_exact_wave_recoupling",
                        "generator_word": copy.deepcopy(
                            action.get("generator_word", [])
                        ),
                        "wave_key_actions": wave_key_actions,
                        "recoupling": copy.deepcopy(
                            record.get("permutation_recoupling")
                        ),
                    }
                ],
                permutation_context=permutation_context,
            )
        )
        source_terms.extend(contextual_terms)
    if not amplitude_addends:
        raise ValueError("materialized lazy channel has no permutation addends")
    raw_wave = {
        "wave_id": wave_id,
        "wave_key": copy.deepcopy(record.get("wave_key")),
        "wave_symbol": str(record.get("wave_symbol", "")),
        "coupling_key": copy.deepcopy(record.get("coupling_key")),
        "parity_class": copy.deepcopy(record.get("parity_class")),
        "reduced_amplitude": copy.deepcopy(record.get("reduced_amplitude")),
        "physical_amplitude": copy.deepcopy(record.get("physical_amplitude")),
        "barrier_factor": copy.deepcopy(record.get("barrier_factor")),
        "spin_angular_kernel": copy.deepcopy(
            record.get("spin_angular_kernel")
        ),
        "internal_dependencies": copy.deepcopy(
            record.get("internal_dependencies")
        ),
        "permutation_recoupling": copy.deepcopy(
            record.get("permutation_recoupling")
        ),
        "source_resolved_flavor_terms": source_terms,
        "channel_physical_partial_wave_ast": _formal_sum(
            physical_scalar_addends
        ),
        "full_wave_amplitude_ast": _formal_sum(amplitude_addends),
        "finite_wave_count": None,
        "finite_total_rank": None,
    }
    return _close_materialized_wave(
        index,
        channel=channel,
        channel_id=str(channel_id),
        mode="lazy_untruncated_jacobi",
        raw_wave=raw_wave,
    )


_MATERIALIZED_WAVE_DATA_KEYS = {
    "wave_id",
    "wave_key",
    "wave_symbol",
    "coupling_key",
    "parity_class",
    "reduced_amplitude",
    "physical_amplitude",
    "barrier_factor",
    "spin_angular_kernel",
    "internal_dependencies",
    "permutation_recoupling",
    "source_resolved_flavor_terms",
    "channel_physical_partial_wave_ast",
    "full_wave_amplitude_ast",
    "finite_wave_count",
    "finite_total_rank",
}


def _close_materialized_wave(
    index: Mapping[str, object],
    *,
    channel: Mapping[str, object],
    channel_id: str,
    mode: str,
    raw_wave: Mapping[str, object],
) -> Dict[str, object]:
    _unknown_keys(
        raw_wave,
        _MATERIALIZED_WAVE_DATA_KEYS,
        "Module 9 materialized-wave data",
    )
    if not str(raw_wave.get("wave_id", "")):
        raise ValueError("materialized channel wave has no wave ID")
    if not isinstance(
        raw_wave.get("channel_physical_partial_wave_ast"), Mapping
    ) or not isinstance(raw_wave.get("full_wave_amplitude_ast"), Mapping):
        raise ValueError("materialized channel wave lost an executable amplitude")
    authority_fingerprint = _fingerprint(
        {
            "channel_id": channel_id,
            "physical_channel_fingerprint": str(
                channel.get("physical_channel_fingerprint", "")
            ),
            "flavor_lift_authority_fingerprint": str(
                index.get("runtime_context", {})
                .get("flavor_lift_authority", {})
                .get("fingerprint", "")
            )
            if isinstance(index.get("runtime_context"), Mapping)
            else "",
            "module8_handoff_fingerprint": index.get(
                "module8_handoff_fingerprint"
            ),
            "wave_runtime_authority_fingerprint": str(
                index.get("runtime_context", {})
                .get("wave_runtime_authority", {})
                .get("fingerprint", "")
            )
            if isinstance(index.get("runtime_context"), Mapping)
            else "",
            "short_distance_source_fingerprints": sorted(
                _short_distance_source_refs(index)
            ),
        }
    )
    payload: Dict[str, object] = {
        "schema": MODULE9_MATERIALIZED_WAVE_SCHEMA,
        "status": "pending_user_review",
        "retention": "in_memory_current_run_only",
        "channel_id": channel_id,
        "wave_lift_mode": mode,
        "channel_runtime_fingerprint": authority_fingerprint,
        **copy.deepcopy(dict(raw_wave)),
    }
    payload["fingerprint"] = _fingerprint(payload)
    return payload


def materialize_wave(
    index: Mapping[str, object],
    channel_id: str,
    wave_key: object,
) -> Dict[str, object]:
    """Materialize one finite or lazy wave without serializing runtime state."""

    try:
        return _materialize_wave_or_raise(index, channel_id, wave_key)
    except Exception as exc:  # fail-closed public boundary
        return _module9_failure(
            api="materialize_wave",
            stage="wave_materialization",
            error=exc,
        )


def query_channel(
    index: Mapping[str, object],
    channel_id: str,
    *,
    wave_key: object | None = None,
) -> Dict[str, object]:
    """Query one physical channel, optionally resolving one wave on demand."""

    try:
        if wave_key is not None:
            return _materialize_wave_or_raise(index, channel_id, wave_key)
        channel = (
            index._channel_lookup.get(str(channel_id))
            if isinstance(index, _SealedChannelIndex)
            else None
        )
        if not isinstance(channel, Mapping):
            raise KeyError(f"unknown Module 9 physical channel {channel_id!r}")
        selected_id = str(channel_id)
        metadata = _compact_channel_query_metadata(channel)
        payload: Dict[str, object] = {
            "schema": MODULE9_QUERY_SCHEMA,
            "status": "pending_user_review",
            "retention": "in_memory_current_run_only",
            "index_fingerprint": str(index.get("fingerprint", "")),
            "channel_id": selected_id,
            "channel_amplitude_json_pointer": str(
                metadata.get("channel_amplitude_json_pointer", "")
            ),
            "source_resolved_term_count": int(
                metadata.get("source_resolved_term_count", -1)
            ),
            "channel_amplitude_authority_fingerprint": str(
                metadata.get(
                    "channel_amplitude_authority_fingerprint", ""
                )
            ),
            "lazy_generator_fingerprint": str(
                metadata.get("lazy_generator_fingerprint", "")
            ),
            "observable_reference_ast_refs": _thaw_runtime_authority(
                metadata.get("observable_reference_ast_refs", {})
            ),
            "channel_metadata_commitment": str(
                metadata.get("metadata_commitment", "")
            ),
        }
        payload["fingerprint"] = _fingerprint(payload)
        return payload
    except Exception as exc:  # fail-closed public boundary
        return _module9_failure(
            api="query_channel",
            stage="channel_query",
            error=exc,
        )


def _complete_module9_index(
    index: _SealedChannelIndex,
    *,
    diagnostics: _ProducerStageDiagnostics,
    module8_run: object,
) -> _SealedChannelIndex:
    """Attach nonphysical diagnostics and freeze the index."""

    index["producer_stage_diagnostics"] = diagnostics.snapshot(
        final_status="complete"
    )
    # Diagnostics and the transient materialization cache are outside the
    # scientific fingerprint already issued by the index builder.
    _deep_freeze_index_runtime(index)
    return index


def run_module9(
    spec: Mapping[str, object],
    *,
    jobs: object = "auto",
    materialize_wave_keys: Sequence[object] = (),
    run_kind: str = "formal",
) -> Dict[str, object]:
    """Run Modules 0--9 and return one closed, transient symbolic index."""

    stage = "input_validation"
    diagnostics = _ProducerStageDiagnostics()
    diagnostics.begin(stage)
    upstream_certificate_refs: Dict[str, object] = {}
    try:
        if isinstance(
            materialize_wave_keys, (str, bytes, bytearray, Mapping)
        ) or not isinstance(materialize_wave_keys, Sequence):
            raise ValueError(
                "materialize_wave_keys must be a sequence of explicit "
                "{channel_id,wave_key} selectors"
            )
        if any(
            not isinstance(selector, Mapping)
            or set(selector) != {"channel_id", "wave_key"}
            for selector in materialize_wave_keys
        ):
            raise ValueError(
                "bare wave-key broadcast is unsupported; each "
                "materialization selector must contain exactly "
                "{channel_id,wave_key}"
            )
        flavor_spec, spin_declaration = _resolve_run_input(spec)
        selected_jobs = _normalize_jobs(jobs)
        if run_kind not in {"formal", "test"}:
            raise ValueError("run_kind must be 'formal' or 'test'")
        diagnostics.complete(
            authority_ref=_fingerprint(
                {
                    "flavor_spec_fingerprint": _fingerprint(flavor_spec),
                    "spin_declaration_fingerprint": _fingerprint(
                        spin_declaration
                    ),
                    "jobs": selected_jobs,
                }
            )
        )
        stage = "integrated_input_validation"
        diagnostics.begin(stage)
        (
            ordered_spec,
            permutation_groups,
            physical_identical_groups,
            authoritative_spec_fingerprint,
            prepared_input,
            module8_handoff,
            module8_run,
        ) = _prepare_integrated_flavor_spin_run(
            flavor_spec, spin_declaration
        )
        module8_handoff_fingerprint = _module8_live_handoff(module8_run)[1]
        upstream_certificate_refs["module8_handoff_fingerprint"] = (
            module8_handoff_fingerprint
        )
        diagnostics.complete(
            authority_ref=_fingerprint(
                {
                    "flavor_spec_fingerprint": _fingerprint(flavor_spec),
                    "module8_handoff_fingerprint": module8_handoff_fingerprint,
                    "jobs": selected_jobs,
                }
            )
        )
        stage = "ordered_modules_0_7"
        diagnostics.begin(stage)
        with tempfile.TemporaryDirectory(prefix="su3-module9-") as temporary:
            ordered_preparation = _run_ordered_modules_0_7_core(
                ordered_spec,
                permutation_groups=permutation_groups,
                physical_identical_groups=physical_identical_groups,
                authoritative_spec_fingerprint=authoritative_spec_fingerprint,
                jobs=selected_jobs,
                run_kind=run_kind,
                parallel_work_dir=Path(temporary) / "parallel",
                prepared_input=prepared_input,
                module8_handoff=module8_handoff,
                module8_run=module8_run,
                theory_choices=spec['theory_choices'],
            )
        ordered_template = ordered_preparation["ordered_template"]
        ordered_template_fingerprint = str(
            ordered_template.get("fingerprint", "")
        )
        upstream_certificate_refs["ordered_template_fingerprint"] = (
            ordered_template_fingerprint
        )
        upstream_certificate_refs[
            "integrated_private_stage_certificate_digest"
        ] = str(
            ordered_template.get(
                "integrated_private_stage_certificate_digest", {}
            ).get("fingerprint", "")
        )
        diagnostics.complete(authority_ref=ordered_template_fingerprint)

        stage = "flavor_spin_identity_boundary"
        diagnostics.begin(stage)
        boundary_certificate = ordered_preparation["prepared_expansion"]["boundary_certificate"]
        boundary_fingerprint = str(boundary_certificate["fingerprint"])
        upstream_certificate_refs[
            "flavor_spin_identity_boundary_certificate"
        ] = boundary_fingerprint
        diagnostics.complete(authority_ref=boundary_fingerprint)

        stage = "physical_component_census"
        diagnostics.begin(stage)
        census_seed = ordered_preparation["prepared_expansion"]["census_seed"]
        census_seed_ref = _fingerprint(census_seed)
        upstream_certificate_refs["component_census_seed_ref"] = census_seed_ref
        diagnostics.complete(authority_ref=census_seed_ref)

        stage = "physical_channel_expansion"
        diagnostics.begin(stage)
        channel_map = ordered_preparation["prepared_expansion"]["channel_map"]
        upstream_certificate_refs["ordered_channel_map_fingerprint"] = str(
            channel_map.get("fingerprint", "")
        )
        upstream_certificate_refs["physical_component_census_authority"] = str(
            channel_map.get("physical_component_census_authority", {}).get(
                "fingerprint", ""
            )
        )
        diagnostics.complete(authority_ref=str(channel_map.get("fingerprint", "")))
        stage = "partial_wave_lifting"
        diagnostics.begin(stage)
        lifted = _lift_channel_map_to_waves_same_run(
            channel_map,
            module8_handoff,
            module8_run,
        )
        upstream_certificate_refs["lifted_map_fingerprint"] = str(
            lifted.get("fingerprint", "")
        )
        diagnostics.complete(authority_ref=str(lifted.get("fingerprint", "")))
        stage = "identical_particle_symmetrization"
        diagnostics.begin(stage)
        physical = _symmetrize_full_amplitude(lifted)
        upstream_certificate_refs["physical_amplitude_fingerprint"] = str(
            physical.get("fingerprint", "")
        )
        upstream_certificate_refs["slot_permutation_authority"] = str(
            physical.get("slot_permutation_authority", {}).get(
                "fingerprint", ""
            )
        )
        diagnostics.complete(authority_ref=str(physical.get("fingerprint", "")))
        stage = "symbolic_channel_index"
        diagnostics.begin(stage)
        index = _build_channel_observable_index(
            flavor_spec_fingerprint=_fingerprint(flavor_spec),
            ordered_template=ordered_template,
            channel_map=channel_map,
            lifted=lifted,
            physical=physical,
            module8_handoff=module8_handoff,
            jobs=selected_jobs,
            run_kind=run_kind,
            module8_run=module8_run,
            producer_stage_diagnostics=diagnostics.snapshot(
                final_status="in_progress"
            ),
            diagnostics_ledger=diagnostics,
        )
        diagnostics.complete(authority_ref=str(index.get("fingerprint", "")))
        if materialize_wave_keys:
            stage = "requested_wave_materialization"
            diagnostics.begin(stage)
            requested_by_channel: Dict[str, List[object]] = {
                str(channel.get("channel_id", "")): []
                for channel in index.get("channels", [])
                if isinstance(channel, Mapping)
            }
            for selector in materialize_wave_keys:
                selected_channel = str(selector["channel_id"])
                if selected_channel not in requested_by_channel:
                    raise KeyError(
                        f"unknown materialization channel {selected_channel!r}"
                    )
                requested_by_channel[selected_channel].append(
                    copy.deepcopy(selector["wave_key"])
                )
            channels_by_id = {
                str(channel.get("channel_id", "")): channel
                for channel in index.get("channels", [])
                if isinstance(channel, Mapping)
            }
            for channel_id, wave_keys in requested_by_channel.items():
                family = channels_by_id[channel_id].get("wave_family")
                if (
                    wave_keys
                    and isinstance(family, Mapping)
                    and family.get("kind") == "finite_explicit"
                ):
                    raise ValueError(
                        "eager finite-wave selectors are unsupported; "
                        "build the index and call query_channel(index, "
                        "channel_id, wave_key=...)"
                    )
            resolved_rows: Dict[str, List[Dict[str, object]]] = {}
            for channel_id, wave_keys in requested_by_channel.items():
                if wave_keys:
                    selected_channel = channels_by_id[channel_id]
                    selected_recipe = _selected_channel_recipe(
                        index,
                        selected_channel,
                    )
                    resolved_rows[channel_id] = [
                        _materialize_wave_or_raise(
                            index,
                            channel_id,
                            wave_key,
                            _channel_override=selected_channel,
                            _selected_recipe=selected_recipe,
                        )
                        for wave_key in wave_keys
                    ]
            index["runtime_context"]["materialization_cache"] = (
                _closed_materialization_cache(resolved_rows)
            )
            diagnostics.complete(authority_ref=str(index.get("fingerprint", "")))
        return _complete_module9_index(
            index,
            diagnostics=diagnostics,
            module8_run=module8_run,
        )
    except Exception as exc:  # fail-closed public boundary
        return _module9_failure(
            api="run_module9",
            stage=stage,
            error=exc,
            producer_diagnostics=diagnostics.snapshot(
                final_status="failed", failed_stage=stage
            ),
            upstream_certificate_refs=upstream_certificate_refs,
        )


__all__ = [
    "run_module9",
    "query_channel",
    "materialize_wave",
]
