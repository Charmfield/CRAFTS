#!/usr/bin/env python
"""Closed, in-memory-only Module 8 spin/kinematics runtime.

The payload validated here carries a current derivation from Module 8 to a
same-run downstream consumer.  It is deliberately not a serializer, cache, or
file-output API, and it rejects flavor-Hamiltonian payloads.
"""

from __future__ import annotations

import copy
from contextlib import contextmanager
from contextvars import ContextVar
from fractions import Fraction
from hashlib import sha256
from itertools import permutations, product
import json
import math
import threading
from typing import Iterator, Mapping, Sequence
from weakref import WeakKeyDictionary


_HANDOFF_SCHEMA = "su3-module8-transient-handoff"
_HANDOFF_RETENTION = "in_memory_current_run_only"
_SPIN_INPUT_SCHEMA = "su3-module8-spin-kinematics-input"
_MATERIALIZED_JACOBI_WAVE_SCHEMA = "su3-module8-materialized-jacobi-wave"
_SLOT_PERMUTATION_AUTHORITY_SCHEMA = "su3-slot-permutation-authority"
_PHYSICAL_IDENTITY_POLICY_SCHEMA = "su3-physical-identity-policy"
_PARTICLE_IDENTITY_AUTHORITY_SCHEMA = "su3-particle-identity-authority"
_PARTICLE_IDENTITY_BINDINGS_INPUT_SCHEMA = (
    "su3-module8-particle-identity-bindings-input"
)
_COMPONENT_REGISTRY_BUNDLE_SCHEMA = "su3-particle-component-registry-bundle"
_COMPONENT_IDENTITY_SCHEMA = "su3-particle-component-identity"
_LAZY_GENERATOR_AST_SCHEMA = "su3-lazy-jacobi-generator-ast"
_MEASUREMENT_KERNEL_AUTHORITY_SCHEMA = (
    "su3-module8-measurement-kernel-authority"
)
_MACHINE_RESULT_SCHEMA = "su3-module8-machine-result"


class _Module8SpinKinematicsError(ValueError):
    """Raised when a Module 8 spin/kinematics run violates its contract."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "module8_contract_violation",
        status: str = "needs_rule_update",
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


class _Module8Run:
    """Opaque identity capability for one live Module 8 derivation."""

    __slots__ = ("__weakref__",)

    def __copy__(self) -> "_Module8Run":
        raise _Module8SpinKinematicsError(
            "Module 8 runtime handles cannot be copied"
        )

    def __deepcopy__(self, memo: dict[int, object]) -> "_Module8Run":
        raise _Module8SpinKinematicsError(
            "Module 8 runtime handles cannot be deep-copied"
        )

    def __reduce__(self) -> object:
        # A run checkpoint restores the handle together with its registered construction.
        return (_restore_module8_run, _ACTIVE_MODULE8_RUNS[self])


_ACTIVE_MODULE8_RUNS: WeakKeyDictionary[
    _Module8Run,
    tuple[dict[str, object], str],
] = WeakKeyDictionary()


def _restore_module8_run(handoff: dict[str, object], fingerprint: str) -> _Module8Run:
    module8_run = _Module8Run()
    _ACTIVE_MODULE8_RUNS[module8_run] = (handoff, fingerprint)
    return module8_run


_MODE_KEYS = {
    "mode_id",
    "parent_id",
    "daughter_ids",
    "exchangeable_slot_groups",
    "physical_identical_groups",
    "identical_particle_resolution",
}
_IDENTICAL_GROUP_KEYS = {"group_id", "slots", "statistics"}
_PHYSICAL_IDENTICAL_GROUP_KEYS = _IDENTICAL_GROUP_KEYS | {
    "canonical_component_id"
}
_PARTICLE_RECORD_KEYS = {
    "slot_id",
    "spin_twice",
    "intrinsic_parity",
    "mass_symbol",
}
_PARENT_DENSITY_KEYS = {"kind", "density_id"}
_DAUGHTER_SPIN_ROLE_KEYS = {"slot_id", "role", "analyzer"}
_ANALYZER_KEYS = {
    "analyzer_id",
    "secondary_decay_id",
    "axes",
    "amplitude_contract",
}
_ANALYZER_AXES_KEYS = {
    "frame_id",
    "z_axis",
    "x_axis",
    "y_axis",
    "handedness",
}
_ANALYZER_AMPLITUDE_CONTRACT_KEYS = {
    "kind",
    "amplitude_symbols",
    "normalization",
}
_SPIN_INPUT_KEYS = {
    "schema",
    "mode_id",
    "parent",
    "daughters",
    "exchangeable_slot_groups",
    "physical_identical_groups",
    "identical_particle_resolution",
    "particle_identity_bindings",
    "phase_space_chart",
    "parent_density",
    "daughter_spin_roles",
}
_PHASE_SPACE_CHART_INPUT_KEYS = {
    "kind",
    "coupling_order",
    "internal_variables",
    "overall_orientation",
    "coordinate_ranges",
    "body_frame",
}
_PHASE_SPACE_CHART_INPUT_REQUIRED_KEYS = {"kind"}
_PHASE_SPACE_KEYS = {
    "chart_id",
    "internal_variables",
    "overall_orientation",
    "kinematic_symbols",
    "jacobi_momenta",
    "body_frame",
    "coordinate_ranges",
}
_INTERNAL_VARIABLE_KEYS = {"id", "kind"}
_COORDINATE_RANGE_KEYS = {
    "coordinate_id",
    "range_kind",
    "lower",
    "upper",
    "endpoint_policy",
}
_TWO_BODY_WAVE_KEY_KEYS = {
    "kind",
    "total_J_twice",
    "orbital_l",
    "coupled_spin_twice",
    "multiplicity",
}
_JACOBI_WAVE_KEY_KEYS = {
    "kind",
    "total_J_twice",
    "jacobi_tree_id",
    "orbital_ells",
    "orbital_coupling_path",
    "spin_coupling_path_twice",
    "multiplicity",
    "permutation_sector",
}
_JACOBI_WAVE_KEY_FIELD_ORDER = [
    "kind",
    "total_J_twice",
    "jacobi_tree_id",
    "orbital_ells",
    "orbital_coupling_path",
    "spin_coupling_path_twice",
    "multiplicity",
    "permutation_sector",
]
_MOMENTUM_POWER_KEYS = {"symbol", "power"}
_PARTICLE_IDENTITY_BINDINGS_INPUT_KEYS = {
    "schema",
    "registry_bundle_fingerprint",
    "parent",
    "daughters",
}
_IDENTITY_BINDING_KEYS = {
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
_IDENTITY_QUANTUM_NUMBER_KEYS = {
    "charge",
    "baryon_number",
    "strangeness",
    "charm",
    "bottomness",
}
_IDENTITY_NET_FLAVOR_KEYS = {"u", "d", "s", "c", "b"}
_FINITE_SPIN_RESPONSE_KEYS = {
    "kind",
    "physical_wave_ids",
    "normalization_order",
}
_GENERATED_SPIN_RESPONSE_KEYS = {
    "kind",
    "physical_wave_source",
    "normalization_order",
}


_SCALAR_AST_KEYS = {
    "symbol": {"op", "name"},
    "rat": {"op", "numerator", "denominator"},
    "sqrt": {"op", "arg"},
    "neg": {"op", "arg"},
    "mul": {"op", "args"},
    "add": {"op", "args"},
    "pow": {"op", "base", "exponent"},
    "conj": {"op", "arg"},
}
_ANGULAR_AST_KEYS = {
    "clebsch_gordan": {
        "op",
        "j1_twice",
        "m1_twice",
        "j2_twice",
        "m2_twice",
        "j_twice",
        "m_twice",
    },
    "wigner_D": {
        "op",
        "j_twice",
        "m_twice",
        "mp_twice",
        "alpha",
        "beta",
        "gamma",
    },
    "spherical_harmonic": {"op", "ell", "m", "theta", "phi"},
    "helicity_transport": {
        "op",
        "spin_twice",
        "row_twice",
        "column_twice",
        "alpha",
        "beta",
        "gamma",
    },
    "coordinate_pullback": {
        "op",
        "chart_id",
        "coordinate_id",
        "slot_permutation",
        "source_coordinates",
    },
}


def _require_mapping(value: object, context: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise _Module8SpinKinematicsError(f"{context} must be an object")
    if not all(isinstance(key, str) for key in value):
        raise _Module8SpinKinematicsError(f"{context} keys must be strings")
    return value


def _require_closed_keys(
    value: object,
    allowed: set[str],
    context: str,
    *,
    required: set[str] | None = None,
) -> Mapping[str, object]:
    mapping = _require_mapping(value, context)
    unknown = sorted(set(mapping) - allowed)
    if unknown:
        raise _Module8SpinKinematicsError(f"{context} has unknown keys: {unknown}")
    missing = sorted((required if required is not None else allowed) - set(mapping))
    if missing:
        raise _Module8SpinKinematicsError(f"{context} is missing keys: {missing}")
    return mapping


def _require_list(value: object, context: str) -> list[object]:
    if not isinstance(value, list):
        raise _Module8SpinKinematicsError(f"{context} must be a list")
    return value


def _require_string(value: object, context: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _Module8SpinKinematicsError(f"{context} must be a non-empty string")
    return value


def _require_int(
    value: object,
    context: str,
    *,
    minimum: int | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _Module8SpinKinematicsError(f"{context} must be an integer")
    if minimum is not None and value < minimum:
        raise _Module8SpinKinematicsError(f"{context} must be at least {minimum}")
    return value


def _require_unique_strings(value: object, context: str) -> list[str]:
    items = _require_list(value, context)
    result = [_require_string(item, f"{context}[{index}]") for index, item in enumerate(items)]
    if len(result) != len(set(result)):
        raise _Module8SpinKinematicsError(f"{context} must contain unique strings")
    return result


def _validate_ast(
    node: object,
    *,
    allowed_symbols: set[str] | None,
    context: str,
) -> set[str]:
    mapping = _require_mapping(node, context)
    op = _require_string(mapping.get("op"), f"{context}.op")
    allowed_keys = _SCALAR_AST_KEYS.get(op) or _ANGULAR_AST_KEYS.get(op)
    if allowed_keys is None:
        raise _Module8SpinKinematicsError(f"{context}.op {op!r} is unsupported")
    _require_closed_keys(mapping, allowed_keys, context)

    dependencies: set[str] = set()
    if op == "symbol":
        name = _require_string(mapping["name"], f"{context}.name")
        if allowed_symbols is not None and name not in allowed_symbols:
            raise _Module8SpinKinematicsError(
                f"{context} references undeclared symbol {name!r}"
            )
        dependencies.add(name)
    elif op == "rat":
        numerator = _require_int(
            mapping["numerator"], f"{context}.numerator"
        )
        denominator = _require_int(
            mapping["denominator"], f"{context}.denominator"
        )
        if denominator <= 0:
            raise _Module8SpinKinematicsError(
                f"{context}.denominator must be positive"
            )
        reduced = Fraction(numerator, denominator)
        if (
            reduced.numerator != numerator
            or reduced.denominator != denominator
        ):
            raise _Module8SpinKinematicsError(
                f"{context} must be a reduced canonical rational"
            )
    elif op in {"sqrt", "neg", "conj"}:
        dependencies |= _validate_ast(
            mapping["arg"],
            allowed_symbols=allowed_symbols,
            context=f"{context}.arg",
        )
    elif op in {"mul", "add"}:
        args = _require_list(mapping["args"], f"{context}.args")
        if not args:
            raise _Module8SpinKinematicsError(f"{context}.args must be non-empty")
        for index, argument in enumerate(args):
            dependencies |= _validate_ast(
                argument,
                allowed_symbols=allowed_symbols,
                context=f"{context}.args[{index}]",
            )
    elif op == "pow":
        dependencies |= _validate_ast(
            mapping["base"],
            allowed_symbols=allowed_symbols,
            context=f"{context}.base",
        )
        dependencies |= _validate_ast(
            mapping["exponent"],
            allowed_symbols=allowed_symbols,
            context=f"{context}.exponent",
        )
    elif op == "clebsch_gordan":
        for key in allowed_keys - {"op"}:
            _require_int(mapping[key], f"{context}.{key}")
    elif op in {"wigner_D", "helicity_transport"}:
        discrete_keys = (
            {"j_twice", "m_twice", "mp_twice"}
            if op == "wigner_D"
            else {"spin_twice", "row_twice", "column_twice"}
        )
        for key in discrete_keys:
            _require_int(mapping[key], f"{context}.{key}")
        for key in ("alpha", "beta", "gamma"):
            dependencies |= _validate_ast(
                mapping[key],
                allowed_symbols=allowed_symbols,
                context=f"{context}.{key}",
            )
    elif op == "spherical_harmonic":
        _require_int(mapping["ell"], f"{context}.ell", minimum=0)
        _require_int(mapping["m"], f"{context}.m")
        for key in ("theta", "phi"):
            dependencies |= _validate_ast(
                mapping[key],
                allowed_symbols=allowed_symbols,
                context=f"{context}.{key}",
            )
    elif op == "coordinate_pullback":
        _require_string(mapping["chart_id"], f"{context}.chart_id")
        _require_string(mapping["coordinate_id"], f"{context}.coordinate_id")
        raw_permutation = _require_list(
            mapping["slot_permutation"], f"{context}.slot_permutation"
        )
        permutation = [
            _require_int(
                item,
                f"{context}.slot_permutation[{index}]",
                minimum=0,
            )
            for index, item in enumerate(raw_permutation)
        ]
        if sorted(permutation) != list(range(len(permutation))):
            raise _Module8SpinKinematicsError(
                f"{context}.slot_permutation must be a bijection"
            )
        source_coordinates = _require_list(
            mapping["source_coordinates"], f"{context}.source_coordinates"
        )
        if not source_coordinates:
            raise _Module8SpinKinematicsError(
                f"{context}.source_coordinates must be non-empty"
            )
        for index, source_coordinate in enumerate(source_coordinates):
            dependencies |= _validate_ast(
                source_coordinate,
                allowed_symbols=allowed_symbols,
                context=f"{context}.source_coordinates[{index}]",
            )
    return dependencies


def _canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _sealed_fingerprint(value: Mapping[str, object]) -> str:
    payload = {key: child for key, child in value.items() if key != "fingerprint"}
    return sha256(_canonical_json(payload).encode("ascii")).hexdigest()


def _derived_wave_id(mode_id: str, basis_id: str, wave_key: Mapping[str, object]) -> str:
    digest = sha256(
        _canonical_json(
            {"mode_id": mode_id, "basis_id": basis_id, "wave_key": wave_key}
        ).encode("utf-8")
    ).hexdigest()[:16]
    return f"wave_{digest}"


def _rat(numerator: int, denominator: int = 1) -> dict[str, object]:
    fraction = Fraction(numerator, denominator)
    return {
        "op": "rat",
        "numerator": fraction.numerator,
        "denominator": fraction.denominator,
    }


def _symbol(name: str) -> dict[str, object]:
    return {"op": "symbol", "name": name}


def _power(base: dict[str, object], exponent: int) -> dict[str, object]:
    if exponent == 0:
        return _rat(1)
    if exponent == 1:
        return base
    return {"op": "pow", "base": base, "exponent": _rat(exponent)}


def _minimal_barrier_ast(
    momentum_powers: Sequence[Mapping[str, object]],
) -> dict[str, object]:
    """Return the canonical minimal centrifugal monomial."""

    factors: list[dict[str, object]] = []
    for index, raw in enumerate(momentum_powers):
        item = _require_closed_keys(
            raw,
            _MOMENTUM_POWER_KEYS,
            f"momentum_powers[{index}]",
        )
        symbol_name = _require_string(
            item["symbol"], f"momentum_powers[{index}].symbol"
        )
        power = _require_int(
            item["power"], f"momentum_powers[{index}].power", minimum=0
        )
        if power:
            factors.append(_power(_symbol(symbol_name), power))
    if not factors:
        return _rat(1)
    if len(factors) == 1:
        return factors[0]
    return {"op": "mul", "args": factors}


def _validate_wave_key(
    value: object,
    *,
    daughter_count: int,
    context: str,
) -> Mapping[str, object]:
    mapping = _require_mapping(value, context)
    kind = _require_string(mapping.get("kind"), f"{context}.kind")
    if kind == "two_body_ls":
        if daughter_count != 2:
            raise _Module8SpinKinematicsError(
                f"{context}.kind two_body_ls requires exactly two daughters"
            )
        result = _require_closed_keys(mapping, _TWO_BODY_WAVE_KEY_KEYS, context)
        _require_int(result["total_J_twice"], f"{context}.total_J_twice", minimum=0)
        _require_int(result["orbital_l"], f"{context}.orbital_l", minimum=0)
        _require_int(
            result["coupled_spin_twice"],
            f"{context}.coupled_spin_twice",
            minimum=0,
        )
        _require_int(result["multiplicity"], f"{context}.multiplicity", minimum=0)
        return result
    if kind == "jacobi_ls":
        if daughter_count < 3:
            raise _Module8SpinKinematicsError(
                f"{context}.kind jacobi_ls requires at least three daughters"
            )
        result = _require_closed_keys(mapping, _JACOBI_WAVE_KEY_KEYS, context)
        _require_int(result["total_J_twice"], f"{context}.total_J_twice", minimum=0)
        _require_string(result["jacobi_tree_id"], f"{context}.jacobi_tree_id")
        ells = _require_list(result["orbital_ells"], f"{context}.orbital_ells")
        if len(ells) != daughter_count - 1:
            raise _Module8SpinKinematicsError(
                f"{context}.orbital_ells must have {daughter_count - 1} entries"
            )
        for index, ell in enumerate(ells):
            _require_int(ell, f"{context}.orbital_ells[{index}]", minimum=0)
        orbital_path = _require_list(
            result["orbital_coupling_path"],
            f"{context}.orbital_coupling_path",
        )
        if len(orbital_path) != daughter_count - 2:
            raise _Module8SpinKinematicsError(
                f"{context}.orbital_coupling_path must have "
                f"{daughter_count - 2} entries"
            )
        for index, angular_momentum in enumerate(orbital_path):
            _require_int(
                angular_momentum,
                f"{context}.orbital_coupling_path[{index}]",
                minimum=0,
            )
        spin_path = _require_list(
            result["spin_coupling_path_twice"],
            f"{context}.spin_coupling_path_twice",
        )
        if len(spin_path) != daughter_count - 1:
            raise _Module8SpinKinematicsError(
                f"{context}.spin_coupling_path_twice must have "
                f"{daughter_count - 1} entries"
            )
        for index, spin_twice in enumerate(spin_path):
            _require_int(
                spin_twice,
                f"{context}.spin_coupling_path_twice[{index}]",
                minimum=0,
            )
        _require_int(result["multiplicity"], f"{context}.multiplicity", minimum=0)
        _require_string(
            result["permutation_sector"], f"{context}.permutation_sector"
        )
        return result
    raise _Module8SpinKinematicsError(
        f"{context}.kind must be 'two_body_ls' or 'jacobi_ls'"
    )


def _nonnegative_compositions(total: int, length: int) -> Iterator[tuple[int, ...]]:
    if length == 1:
        yield (total,)
        return
    for head in range(total + 1):
        for tail in _nonnegative_compositions(total - head, length - 1):
            yield (head,) + tail


def _orbital_coupling_paths(
    orbital_ells: Sequence[int],
) -> Iterator[tuple[int, ...]]:
    def extend(
        current: int,
        remaining: Sequence[int],
        path: tuple[int, ...],
    ) -> Iterator[tuple[int, ...]]:
        if not remaining:
            yield path
            return
        next_ell = remaining[0]
        for coupled in range(abs(current - next_ell), current + next_ell + 1):
            yield from extend(coupled, remaining[1:], path + (coupled,))

    yield from extend(orbital_ells[0], orbital_ells[1:], ())


def _spin_coupling_paths_twice(
    daughter_spins_twice: Sequence[int],
) -> Iterator[tuple[int, ...]]:
    def extend(
        current_twice: int,
        remaining: Sequence[int],
        path: tuple[int, ...],
    ) -> Iterator[tuple[int, ...]]:
        if not remaining:
            yield path
            return
        next_twice = remaining[0]
        for coupled_twice in range(
            abs(current_twice - next_twice),
            current_twice + next_twice + 1,
            2,
        ):
            yield from extend(
                coupled_twice,
                remaining[1:],
                path + (coupled_twice,),
            )

    yield from extend(
        daughter_spins_twice[0],
        daughter_spins_twice[1:],
        (),
    )


def _validate_slot_groups(
    value: object,
    *,
    daughter_count: int,
    context: str,
    physical: bool,
) -> list[Mapping[str, object]]:
    raw_groups = _require_list(value, context)
    groups: list[Mapping[str, object]] = []
    group_ids: set[str] = set()
    used_slots: set[int] = set()
    keys = _PHYSICAL_IDENTICAL_GROUP_KEYS if physical else _IDENTICAL_GROUP_KEYS
    for index, raw_group in enumerate(raw_groups):
        group_context = f"{context}[{index}]"
        group = _require_closed_keys(raw_group, keys, group_context)
        group_id = _require_string(group["group_id"], f"{group_context}.group_id")
        if group_id in group_ids:
            raise _Module8SpinKinematicsError(
                f"duplicate group ID {group_id!r} in {context}"
            )
        group_ids.add(group_id)
        raw_slots = _require_list(group["slots"], f"{group_context}.slots")
        if len(raw_slots) < 2:
            raise _Module8SpinKinematicsError(
                f"{group_context}.slots must contain at least two slots"
            )
        slots = [
            _require_int(slot, f"{group_context}.slots[{slot_index}]", minimum=0)
            for slot_index, slot in enumerate(raw_slots)
        ]
        if any(slot >= daughter_count for slot in slots):
            raise _Module8SpinKinematicsError(
                f"{group_context}.slots is outside daughter ordering"
            )
        if len(slots) != len(set(slots)):
            raise _Module8SpinKinematicsError(f"{group_context}.slots contains duplicates")
        overlap = used_slots.intersection(slots)
        if overlap:
            raise _Module8SpinKinematicsError(
                f"{context} overlaps at slots {sorted(overlap)}"
            )
        used_slots.update(slots)
        if group["statistics"] not in {"boson", "fermion"}:
            raise _Module8SpinKinematicsError(
                f"{group_context}.statistics must be 'boson' or 'fermion'"
            )
        if physical:
            _require_string(
                group["canonical_component_id"],
                f"{group_context}.canonical_component_id",
            )
        groups.append(group)
    return groups


def _validate_mode(
    value: object,
) -> tuple[
    str,
    int,
    list[Mapping[str, object]],
    list[Mapping[str, object]],
    str,
]:
    mode = _require_closed_keys(value, _MODE_KEYS, "ordered_mode")
    mode_id = _require_string(mode["mode_id"], "ordered_mode.mode_id")
    _require_string(mode["parent_id"], "ordered_mode.parent_id")
    daughter_ids = _require_unique_strings(
        mode["daughter_ids"], "ordered_mode.daughter_ids"
    )
    if len(daughter_ids) < 2:
        raise _Module8SpinKinematicsError("ordered_mode requires at least two daughters")
    exchangeable_groups = _validate_slot_groups(
        mode["exchangeable_slot_groups"],
        daughter_count=len(daughter_ids),
        context="ordered_mode.exchangeable_slot_groups",
        physical=False,
    )
    physical_groups = _validate_slot_groups(
        mode["physical_identical_groups"],
        daughter_count=len(daughter_ids),
        context="ordered_mode.physical_identical_groups",
        physical=True,
    )
    resolution = mode["identical_particle_resolution"]
    if resolution not in {
        "resolved_in_spin_input",
        "deferred_to_component_expansion",
    }:
        raise _Module8SpinKinematicsError(
            "ordered_mode.identical_particle_resolution is unsupported"
        )
    if resolution == "deferred_to_component_expansion" and physical_groups:
        raise _Module8SpinKinematicsError(
            "deferred physical identity requires an empty physical_identical_groups list"
        )
    exchangeable_by_slot = {
        slot: group for group in exchangeable_groups for slot in group["slots"]
    }
    for group in physical_groups:
        slots = [int(slot) for slot in group["slots"]]
        containers = {id(exchangeable_by_slot.get(slot)) for slot in slots}
        if len(containers) != 1 or any(slot not in exchangeable_by_slot for slot in slots):
            raise _Module8SpinKinematicsError(
                "each physical-identical group must be contained in one exchangeable slot group"
            )
        exchange_group = exchangeable_by_slot[slots[0]]
        if exchange_group["statistics"] != group["statistics"]:
            raise _Module8SpinKinematicsError(
                "physical and exchangeable group statistics disagree"
            )
    return (
        mode_id,
        len(daughter_ids),
        exchangeable_groups,
        physical_groups,
        str(resolution),
    )


def _is_sha256(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdef" for character in value)
    )


def _validate_identity_binding(
    value: object,
    *,
    expected_slot_id: str,
    expected_position: int,
    context: str,
) -> Mapping[str, object]:
    binding = _require_closed_keys(value, _IDENTITY_BINDING_KEYS, context)
    if binding["slot_id"] != expected_slot_id or binding["particle_id"] != expected_slot_id:
        raise _Module8SpinKinematicsError(
            f"{context} must bind the declared ordered particle ID {expected_slot_id!r}"
        )
    if binding["slot_position"] != expected_position:
        raise _Module8SpinKinematicsError(
            f"{context}.slot_position must be {expected_position}"
        )
    resolution = binding["identity_resolution"]
    if resolution == "deferred_to_component_expansion":
        _require_string(binding["registry_key"], f"{context}.registry_key")
        if not _is_sha256(binding["registry_fingerprint"]):
            raise _Module8SpinKinematicsError(
                f"{context}.registry_fingerprint must be a lowercase SHA-256"
            )
        if (
            binding["multiplet_component_id"] is not None
            or binding["canonical_component_id"] is not None
            or binding["particle_assignment"] != "component_deferred"
        ):
            raise _Module8SpinKinematicsError(
                f"{context} must defer component identity without guessing it"
            )
        expected_null = True
    elif resolution == "resolved_component":
        _require_string(binding["registry_key"], f"{context}.registry_key")
        if not _is_sha256(binding["registry_fingerprint"]):
            raise _Module8SpinKinematicsError(
                f"{context}.registry_fingerprint must be a lowercase SHA-256"
            )
        component_id = _require_string(
            binding["multiplet_component_id"],
            f"{context}.multiplet_component_id",
        )
        canonical_id = _require_string(
            binding["canonical_component_id"],
            f"{context}.canonical_component_id",
        )
        if canonical_id != f"component:{component_id}":
            raise _Module8SpinKinematicsError(
                f"{context}.canonical_component_id is not canonical"
            )
        if binding["particle_assignment"] not in {
            "particle",
            "antiparticle",
            "self_conjugate",
        }:
            raise _Module8SpinKinematicsError(
                f"{context}.particle_assignment is unsupported"
            )
        expected_null = False
    else:
        raise _Module8SpinKinematicsError(
            f"{context}.identity_resolution is unsupported"
        )
    quantum_numbers = _require_closed_keys(
        binding["quantum_numbers"],
        _IDENTITY_QUANTUM_NUMBER_KEYS,
        f"{context}.quantum_numbers",
    )
    net_flavor = _require_closed_keys(
        binding["net_flavor"],
        _IDENTITY_NET_FLAVOR_KEYS,
        f"{context}.net_flavor",
    )
    for namespace, record in (
        ("quantum_numbers", quantum_numbers),
        ("net_flavor", net_flavor),
    ):
        for key, child in record.items():
            if expected_null:
                if child is not None:
                    raise _Module8SpinKinematicsError(
                        f"{context}.{namespace}.{key} must remain null until component resolution"
                    )
            elif isinstance(child, bool) or not isinstance(child, int):
                raise _Module8SpinKinematicsError(
                    f"{context}.{namespace}.{key} must be an integer"
                )
    if not expected_null:
        u = int(net_flavor["u"])
        d = int(net_flavor["d"])
        s = int(net_flavor["s"])
        c = int(net_flavor["c"])
        b = int(net_flavor["b"])
        if (
            2 * u - d - s + 2 * c - b
            != 3 * int(quantum_numbers["charge"])
            or u + d + s + c + b
            != 3 * int(quantum_numbers["baryon_number"])
            or -s != int(quantum_numbers["strangeness"])
            or c != int(quantum_numbers["charm"])
            or -b != int(quantum_numbers["bottomness"])
        ):
            raise _Module8SpinKinematicsError(
                f"{context} has inconsistent charge/baryon/flavor metadata"
            )
    return binding


def _particle_identity_authority_from_input(
    value: object,
    *,
    parent_id: str,
    daughter_ids: Sequence[str],
) -> dict[str, object]:
    identity_input = _require_closed_keys(
        value,
        _PARTICLE_IDENTITY_BINDINGS_INPUT_KEYS,
        "spin_input.particle_identity_bindings",
    )
    if identity_input["schema"] != _PARTICLE_IDENTITY_BINDINGS_INPUT_SCHEMA:
        raise _Module8SpinKinematicsError(
            "spin_input.particle_identity_bindings has an unsupported schema"
        )
    if not _is_sha256(identity_input["registry_bundle_fingerprint"]):
        raise _Module8SpinKinematicsError(
            "particle_identity_bindings.registry_bundle_fingerprint must be a lowercase SHA-256"
        )
    parent = _validate_identity_binding(
        identity_input["parent"],
        expected_slot_id=parent_id,
        expected_position=0,
        context="spin_input.particle_identity_bindings.parent",
    )
    raw_daughters = _require_list(
        identity_input["daughters"],
        "spin_input.particle_identity_bindings.daughters",
    )
    if len(raw_daughters) != len(daughter_ids):
        raise _Module8SpinKinematicsError(
            "particle identity daughters must follow every ordered daughter slot"
        )
    daughters = [
        _validate_identity_binding(
            raw_binding,
            expected_slot_id=daughter_id,
            expected_position=index,
            context=f"spin_input.particle_identity_bindings.daughters[{index}]",
        )
        for index, (raw_binding, daughter_id) in enumerate(
            zip(raw_daughters, daughter_ids)
        )
    ]
    authority: dict[str, object] = {
        "schema": _PARTICLE_IDENTITY_AUTHORITY_SCHEMA,
        "binding_source": "declared_registry_binding",
        "registry_bundle_fingerprint": str(
            identity_input["registry_bundle_fingerprint"]
        ),
        "parent": copy.deepcopy(dict(parent)),
        "daughters": [copy.deepcopy(dict(binding)) for binding in daughters],
    }
    authority["fingerprint"] = _sealed_fingerprint(authority)
    return authority


def _build_particle_identity_bindings_input(
    component_registry: Mapping[str, object],
    *,
    parent_slot_id: str,
    daughter_slot_ids: Sequence[str],
) -> dict[str, object]:
    """Project one normalized component registry into the closed Module 8 input."""

    registry = _require_closed_keys(
        component_registry,
        {
            "schema",
            "component_identity_schema",
            "entries",
            "bindings",
            "fingerprint",
        },
        "component_registry",
    )
    if registry["schema"] != _COMPONENT_REGISTRY_BUNDLE_SCHEMA:
        raise _Module8SpinKinematicsError(
            "component_registry has an unsupported schema"
        )
    if registry["component_identity_schema"] != _COMPONENT_IDENTITY_SCHEMA:
        raise _Module8SpinKinematicsError(
            "component_registry has an unsupported component identity schema"
        )
    bundle_fingerprint = registry.get("fingerprint")
    raw_bindings = _require_list(registry.get("bindings"), "component_registry.bindings")
    by_stage_position: dict[tuple[str, int], Mapping[str, object]] = {}
    for index, raw_binding in enumerate(raw_bindings):
        context = f"component_registry.bindings[{index}]"
        binding = _require_mapping(raw_binding, context)
        stage = _require_string(binding.get("stage"), f"{context}.stage")
        position = _require_int(
            binding.get("slot_position"), f"{context}.slot_position", minimum=0
        )
        key = (stage, position)
        if key in by_stage_position:
            raise _Module8SpinKinematicsError(
                f"component_registry has duplicate binding {key!r}"
            )
        by_stage_position[key] = binding

    def project(stage: str, position: int, slot_id: str) -> dict[str, object]:
        source = by_stage_position.get((stage, position))
        if source is None:
            raise _Module8SpinKinematicsError(
                f"component_registry binding {(stage, position)!r} is missing"
            )
        source_particle_id = _require_string(
            source.get("particle_id"),
            f"component_registry binding {(stage, position)!r}.particle_id",
        )
        if source_particle_id != slot_id:
            raise _Module8SpinKinematicsError(
                f"component_registry binding {(stage, position)!r} belongs to "
                f"{source_particle_id!r}, not {slot_id!r}"
            )
        return {
            "slot_id": source_particle_id,
            "slot_position": 0 if stage == "initial" else position,
            "particle_id": source_particle_id,
            "registry_key": source.get("registry_key"),
            "registry_fingerprint": source.get("fingerprint"),
            "multiplet_component_id": source.get("multiplet_component_id"),
            "canonical_component_id": source.get("canonical_component_id"),
            "particle_assignment": source.get("particle_assignment"),
            "quantum_numbers": copy.deepcopy(source.get("quantum_numbers")),
            "net_flavor": copy.deepcopy(source.get("net_flavor")),
            "identity_resolution": source.get("identity_resolution"),
        }

    result = {
        "schema": _PARTICLE_IDENTITY_BINDINGS_INPUT_SCHEMA,
        "registry_bundle_fingerprint": str(bundle_fingerprint),
        "parent": project("initial", 0, parent_slot_id),
        "daughters": [
            project("final", position, slot_id)
            for position, slot_id in enumerate(daughter_slot_ids)
        ],
    }
    return result


def _default_coupling_order(
    daughters: Sequence[Mapping[str, object]],
    exchangeable_groups: Sequence[Mapping[str, object]],
) -> list[int]:
    """Default Jacobi order: identical particles, then the other mesons, then the remaining daughters."""

    order = list(range(len(daughters)))
    if len(daughters) < 3:
        return order
    spins = [int(row["spin_twice"]) for row in daughters]
    groups = sorted((sorted(int(slot) for slot in group["slots"]) for group in exchangeable_groups),
                    key=lambda slots: (-len(slots), slots))
    identical = [slot for slots in groups for slot in slots]
    mesons = [slot for slot in order if spins[slot] % 2 == 0 and slot not in identical]
    return identical + mesons + [slot for slot in order if slot not in identical and slot not in mesons]


def _build_spin_kinematics_input(
    *,
    mode_id: str,
    component_registry: Mapping[str, object],
    parent: Mapping[str, object],
    daughters: Sequence[Mapping[str, object]],
    exchangeable_slot_groups: Sequence[Mapping[str, object]],
    daughter_spin_roles: Sequence[Mapping[str, object]],
    physical_identical_groups: Sequence[Mapping[str, object]] = (),
    phase_space_chart: Mapping[str, object] | None = None,
    parent_density: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Build the closed Module 8 input from slot-ID declarations.

    Exchange statistics are derived from each daughter's twice-spin.  The
    caller declares only the slot membership and cannot provide a competing
    spelling or convention for the Bose/Fermi label.
    """

    parent_record = dict(
        _require_closed_keys(parent, _PARTICLE_RECORD_KEYS, "parent")
    )
    daughter_records = [
        dict(
            _require_closed_keys(
                record, _PARTICLE_RECORD_KEYS, f"daughters[{index}]"
            )
        )
        for index, record in enumerate(daughters)
    ]
    parent_slot_id = _require_string(parent_record["slot_id"], "parent.slot_id")
    daughter_slot_ids = [
        _require_string(record["slot_id"], f"daughters[{index}].slot_id")
        for index, record in enumerate(daughter_records)
    ]
    if len(daughter_slot_ids) != len(set(daughter_slot_ids)):
        raise _Module8SpinKinematicsError("daughter slot IDs must be unique")
    if parent_slot_id in set(daughter_slot_ids):
        raise _Module8SpinKinematicsError(
            "parent and daughter slot IDs must be disjoint"
        )
    slot_position = {slot_id: index for index, slot_id in enumerate(daughter_slot_ids)}

    def normalize_slots(raw_slots: object, *, context: str) -> list[int]:
        slots = _require_list(raw_slots, f"{context}.slots")
        positions: list[int] = []
        for index, slot in enumerate(slots):
            slot_id = _require_string(slot, f"{context}.slots[{index}]")
            if slot_id not in slot_position:
                raise _Module8SpinKinematicsError(
                    f"{context}.slots[{index}] names unknown daughter {slot_id!r}"
                )
            positions.append(slot_position[slot_id])
        if len(positions) < 2:
            raise _Module8SpinKinematicsError(
                f"{context}.slots must contain at least two daughters"
            )
        if len(positions) != len(set(positions)):
            raise _Module8SpinKinematicsError(
                f"{context}.slots contains duplicates"
            )
        return positions

    def derived_statistics(slots: Sequence[int]) -> str:
        spin_parities = {
            _require_int(
                daughter_records[position]["spin_twice"],
                f"daughters[{position}].spin_twice",
                minimum=0,
            )
            % 2
            for position in slots
        }
        if len(spin_parities) != 1:
            raise _Module8SpinKinematicsError(
                "one exchangeable slot group cannot mix integer- and "
                "half-integer-spin particles"
            )
        return "fermion" if next(iter(spin_parities)) else "boson"

    normalized_exchangeable = []
    for index, group in enumerate(exchangeable_slot_groups):
        context = f"exchangeable_slot_groups[{index}]"
        raw = _require_closed_keys(group, {"group_id", "slots"}, context)
        slots = normalize_slots(raw["slots"], context=context)
        normalized_exchangeable.append(
            {
                "group_id": raw.get("group_id"),
                "slots": slots,
                "statistics": derived_statistics(slots),
            }
        )
    normalized_physical = []
    for index, group in enumerate(physical_identical_groups):
        context = f"physical_identical_groups[{index}]"
        raw = _require_closed_keys(
            group,
            {"group_id", "slots", "canonical_component_id"},
            context,
        )
        slots = normalize_slots(raw["slots"], context=context)
        normalized_physical.append(
            {
                "group_id": raw.get("group_id"),
                "slots": slots,
                "statistics": derived_statistics(slots),
                "canonical_component_id": raw.get("canonical_component_id"),
            }
        )

    roles = _normalize_daughter_spin_roles(
        list(daughter_spin_roles), daughter_ids=daughter_slot_ids
    )

    identity_bindings = _build_particle_identity_bindings_input(
        component_registry,
        parent_slot_id=parent_slot_id,
        daughter_slot_ids=daughter_slot_ids,
    )
    daughter_resolutions = {
        str(binding["identity_resolution"])
        for binding in identity_bindings["daughters"]
    }
    if daughter_resolutions == {"resolved_component"}:
        derived_resolution = "resolved_in_spin_input"
    elif daughter_resolutions <= {
        "resolved_component",
        "deferred_to_component_expansion",
    }:
        derived_resolution = "deferred_to_component_expansion"
    else:
        raise _Module8SpinKinematicsError(
            "component_registry has an unsupported daughter identity resolution"
        )

    result = {
        "schema": _SPIN_INPUT_SCHEMA,
        "mode_id": mode_id,
        "parent": parent_record,
        "daughters": daughter_records,
        "exchangeable_slot_groups": normalized_exchangeable,
        "physical_identical_groups": normalized_physical,
        "identical_particle_resolution": derived_resolution,
        "particle_identity_bindings": identity_bindings,
        "phase_space_chart": dict(
            {
                "kind": (
                    "two_body_helicity_default"
                    if len(daughter_records) == 2
                    else "ordered_left_associated_default"
                ),
                "coupling_order": _default_coupling_order(
                    daughter_records, normalized_exchangeable
                ),
            }
            if phase_space_chart is None
            else _require_mapping(phase_space_chart, "phase_space_chart")
        ),
        "parent_density": dict(
            {"kind": "unpolarized"}
            if parent_density is None
            else _require_mapping(parent_density, "parent_density")
        ),
        "daughter_spin_roles": roles,
    }
    return result


def _validate_particle_identity_authority(
    value: object,
    *,
    exchangeable_groups: Sequence[Mapping[str, object]],
    physical_groups: Sequence[Mapping[str, object]],
    resolution: str,
) -> None:
    daughters = value["daughters"]
    for group in exchangeable_groups:
        slots = [int(slot) for slot in group["slots"]]
        registry_keys = {daughters[slot]["registry_key"] for slot in slots}
        registry_fingerprints = {
            daughters[slot]["registry_fingerprint"] for slot in slots
        }
        if len(registry_keys) != 1 or len(registry_fingerprints) != 1:
            raise _Module8SpinKinematicsError(
                "exchangeable slots must bind the same registry multiplet"
            )
    grouped_by_registry: dict[str, list[int]] = {}
    for slot, daughter in enumerate(daughters):
        registry_key = daughter["registry_key"]
        if isinstance(registry_key, str):
            grouped_by_registry.setdefault(registry_key, []).append(slot)
    declared_slot_sets = {
        frozenset(int(slot) for slot in group["slots"])
        for group in exchangeable_groups
    }
    for registry_key, slots in grouped_by_registry.items():
        if len(slots) >= 2 and frozenset(slots) not in declared_slot_sets:
            raise _Module8SpinKinematicsError(
                "all ordered daughter slots bound to the same registry "
                f"multiplet {registry_key!r} must form one complete exchangeable group"
            )
    if resolution == "resolved_in_spin_input":
        if any(
            binding["identity_resolution"] != "resolved_component"
            for binding in daughters
        ):
            raise _Module8SpinKinematicsError(
                "resolved identity policy requires every parent and daughter "
                "binding to resolve one canonical component"
            )
        for group in physical_groups:
            slots = [int(slot) for slot in group["slots"]]
            expected = str(group["canonical_component_id"])
            if any(
                daughters[slot]["canonical_component_id"] != expected
                or daughters[slot]["identity_resolution"] != "resolved_component"
                for slot in slots
            ):
                raise _Module8SpinKinematicsError(
                    "physical-identical slots must have the declared canonical component ID"
                )
        expected_physical_groups = {
            (
                str(daughters[slots[0]]["canonical_component_id"]),
                frozenset(slots),
            )
            for group in exchangeable_groups
            for component_id in {
                str(daughters[int(slot)]["canonical_component_id"])
                for slot in group["slots"]
            }
            for slots in [[
                int(slot)
                for slot in group["slots"]
                if str(daughters[int(slot)]["canonical_component_id"])
                == component_id
            ]]
            if len(slots) >= 2
        }
        declared_physical_groups = {
            (
                str(group["canonical_component_id"]),
                frozenset(int(slot) for slot in group["slots"]),
            )
            for group in physical_groups
        }
        if declared_physical_groups != expected_physical_groups:
            raise _Module8SpinKinematicsError(
                "physical_identical_groups must be the complete stabilizer "
                "partition derived from canonical component IDs"
            )
    else:
        if physical_groups:
            raise _Module8SpinKinematicsError(
                "deferred identity policy cannot carry physical-identical groups"
            )


def _physical_identity_policy(
    *,
    resolution: str,
    physical_groups: Sequence[Mapping[str, object]],
) -> dict[str, object]:
    policy: dict[str, object] = {
        "schema": _PHYSICAL_IDENTITY_POLICY_SCHEMA,
        "resolution": resolution,
        "physical_identical_groups": [
            copy.deepcopy(dict(group)) for group in physical_groups
        ],
        "statistics_divisor_scope": (
            "module9_per_physical_channel_stabilizer_exactly_once"
        ),
    }
    policy["fingerprint"] = _sealed_fingerprint(policy)
    return policy


def _validate_phase_space(
    value: object,
    *,
    daughter_count: int,
) -> tuple[set[str], set[str], list[str], list[str]]:
    phase_space = _require_closed_keys(value, _PHASE_SPACE_KEYS, "phase_space")
    _require_string(phase_space["chart_id"], "phase_space.chart_id")
    _require_string(phase_space["body_frame"], "phase_space.body_frame")

    raw_variables = _require_list(
        phase_space["internal_variables"], "phase_space.internal_variables"
    )
    expected_internal = 0 if daughter_count == 2 else 3 * daughter_count - 7
    if len(raw_variables) != expected_internal:
        raise _Module8SpinKinematicsError(
            "phase_space.internal_variables must contain "
            f"{expected_internal} entries for a 1->{daughter_count} decay"
        )
    internal_ids: list[str] = []
    for index, raw_variable in enumerate(raw_variables):
        context = f"phase_space.internal_variables[{index}]"
        variable = _require_closed_keys(
            raw_variable, _INTERNAL_VARIABLE_KEYS, context
        )
        internal_ids.append(_require_string(variable["id"], f"{context}.id"))
        _require_string(variable["kind"], f"{context}.kind")
    if len(internal_ids) != len(set(internal_ids)):
        raise _Module8SpinKinematicsError("phase_space internal variable IDs must be unique")

    overall_orientation = _require_unique_strings(
        phase_space["overall_orientation"], "phase_space.overall_orientation"
    )
    expected_orientation = 2 if daughter_count == 2 else 3
    if len(overall_orientation) != expected_orientation:
        raise _Module8SpinKinematicsError(
            "phase_space.overall_orientation must contain "
            f"{expected_orientation} variables"
        )
    kinematic_symbols = _require_unique_strings(
        phase_space["kinematic_symbols"], "phase_space.kinematic_symbols"
    )
    jacobi_momenta = _require_unique_strings(
        phase_space["jacobi_momenta"], "phase_space.jacobi_momenta"
    )
    if len(jacobi_momenta) != daughter_count - 1:
        raise _Module8SpinKinematicsError(
            "phase_space.jacobi_momenta must contain "
            f"{daughter_count - 1} entries"
        )
    all_symbols = set(
        internal_ids + overall_orientation + kinematic_symbols + jacobi_momenta
    )
    expected_count = (
        len(internal_ids)
        + len(overall_orientation)
        + len(kinematic_symbols)
        + len(jacobi_momenta)
    )
    if len(all_symbols) != expected_count:
        raise _Module8SpinKinematicsError(
            "phase-space symbol namespaces must be mutually disjoint"
        )
    raw_ranges = _require_list(
        phase_space["coordinate_ranges"], "phase_space.coordinate_ranges"
    )
    coordinate_ids = internal_ids + overall_orientation
    if len(raw_ranges) != len(coordinate_ids):
        raise _Module8SpinKinematicsError(
            "phase_space.coordinate_ranges must cover every internal and "
            "orientation coordinate exactly once"
        )
    seen_range_ids: list[str] = []
    for index, raw_range in enumerate(raw_ranges):
        context = f"phase_space.coordinate_ranges[{index}]"
        range_record = _require_closed_keys(
            raw_range, _COORDINATE_RANGE_KEYS, context
        )
        coordinate_id = _require_string(
            range_record["coordinate_id"], f"{context}.coordinate_id"
        )
        seen_range_ids.append(coordinate_id)
        range_kind = _require_string(
            range_record["range_kind"], f"{context}.range_kind"
        )
        if range_kind not in {
            "fixed_interval",
            "periodic_interval",
            "kinematic_nested",
        }:
            raise _Module8SpinKinematicsError(
                f"{context}.range_kind is unsupported"
            )
        _require_string(range_record["lower"], f"{context}.lower")
        _require_string(range_record["upper"], f"{context}.upper")
        endpoint_policy = _require_string(
            range_record["endpoint_policy"], f"{context}.endpoint_policy"
        )
        if endpoint_policy not in {
            "closed",
            "left_closed_right_open",
            "kinematic_boundary",
        }:
            raise _Module8SpinKinematicsError(
                f"{context}.endpoint_policy is unsupported"
            )
    if seen_range_ids != coordinate_ids:
        raise _Module8SpinKinematicsError(
            "phase_space.coordinate_ranges must follow the declared "
            "internal-then-orientation coordinate order"
        )
    return all_symbols, set(internal_ids), overall_orientation, jacobi_momenta


def _normalize_parent_density_input(value: object) -> dict[str, object]:
    parent_density = _require_closed_keys(
        value,
        _PARENT_DENSITY_KEYS,
        "spin_input.parent_density",
        required={"kind"},
    )
    kind = _require_string(
        parent_density["kind"], "spin_input.parent_density.kind"
    )
    if kind not in {"symbolic_general", "unpolarized"}:
        raise _Module8SpinKinematicsError(
            "spin_input.parent_density.kind is unsupported"
        )
    density_id = parent_density.get("density_id", "rho_parent")
    density_id = _require_string(
        density_id, "spin_input.parent_density.density_id"
    )
    return {"kind": kind, "density_id": density_id}


def _normalize_analyzer_input(
    value: object, *, context: str
) -> dict[str, object]:
    analyzer = _require_closed_keys(value, _ANALYZER_KEYS, context)
    axes = _require_closed_keys(
        analyzer["axes"], _ANALYZER_AXES_KEYS, f"{context}.axes"
    )
    normalized_axes = {
        key: _require_string(axes[key], f"{context}.axes.{key}")
        for key in ("frame_id", "z_axis", "x_axis", "y_axis", "handedness")
    }
    if normalized_axes["handedness"] != "right_handed":
        raise _Module8SpinKinematicsError(
            f"{context}.axes.handedness must be 'right_handed'"
        )
    amplitude = _require_closed_keys(
        analyzer["amplitude_contract"],
        _ANALYZER_AMPLITUDE_CONTRACT_KEYS,
        f"{context}.amplitude_contract",
    )
    if amplitude["kind"] != "secondary_decay_helicity_amplitudes":
        raise _Module8SpinKinematicsError(
            f"{context}.amplitude_contract.kind is unsupported"
        )
    amplitude_symbols = _require_unique_strings(
        amplitude["amplitude_symbols"],
        f"{context}.amplitude_contract.amplitude_symbols",
    )
    if not amplitude_symbols:
        raise _Module8SpinKinematicsError(
            f"{context}.amplitude_contract.amplitude_symbols cannot be empty"
        )
    if amplitude["normalization"] != "integrate_bilinears_then_normalize":
        raise _Module8SpinKinematicsError(
            f"{context}.amplitude_contract.normalization is unsupported"
        )
    return {
        "analyzer_id": _require_string(
            analyzer["analyzer_id"], f"{context}.analyzer_id"
        ),
        "secondary_decay_id": _require_string(
            analyzer["secondary_decay_id"], f"{context}.secondary_decay_id"
        ),
        "axes": normalized_axes,
        "amplitude_contract": {
            "kind": "secondary_decay_helicity_amplitudes",
            "amplitude_symbols": amplitude_symbols,
            "normalization": "integrate_bilinears_then_normalize",
        },
    }


def _normalize_daughter_spin_roles(
    value: object, *, daughter_ids: Sequence[str]
) -> list[dict[str, object]]:
    raw_roles = _require_list(value, "spin_input.daughter_spin_roles")
    if len(raw_roles) != len(daughter_ids):
        raise _Module8SpinKinematicsError(
            "spin_input.daughter_spin_roles must declare every ordered daughter"
        )
    normalized: list[dict[str, object]] = []
    analyzer_ids: list[str] = []
    for position, (raw_role, expected_slot_id) in enumerate(
        zip(raw_roles, daughter_ids)
    ):
        context = f"spin_input.daughter_spin_roles[{position}]"
        role_record = _require_closed_keys(
            raw_role,
            _DAUGHTER_SPIN_ROLE_KEYS,
            context,
            required={"slot_id", "role"},
        )
        slot_id = _require_string(role_record["slot_id"], f"{context}.slot_id")
        if slot_id != expected_slot_id:
            raise _Module8SpinKinematicsError(
                f"{context}.slot_id must be {expected_slot_id!r}"
            )
        role = _require_string(role_record["role"], f"{context}.role")
        if role not in {"observed", "traced", "analyzed"}:
            raise _Module8SpinKinematicsError(f"{context}.role is unsupported")
        normalized_role: dict[str, object] = {
            "slot_id": slot_id,
            "role": role,
        }
        if role == "analyzed":
            if "analyzer" not in role_record:
                raise _Module8SpinKinematicsError(
                    f"{context}.analyzer is required for role='analyzed'"
                )
            analyzer = _normalize_analyzer_input(
                role_record["analyzer"], context=f"{context}.analyzer"
            )
            analyzer_ids.append(str(analyzer["analyzer_id"]))
            normalized_role["analyzer"] = analyzer
        elif "analyzer" in role_record:
            raise _Module8SpinKinematicsError(
                f"{context}.analyzer is allowed only for role='analyzed'"
            )
        normalized.append(normalized_role)
    if len(analyzer_ids) != len(set(analyzer_ids)):
        raise _Module8SpinKinematicsError(
            "spin_input daughter analyzer IDs must be unique"
        )
    return normalized


def _parent_density_operator(
    declaration: Mapping[str, object], *, projection_order: Sequence[str]
) -> dict[str, object]:
    dimension = len(projection_order)
    density_id = str(declaration["density_id"])
    if declaration["kind"] == "unpolarized":
        entries = [
            [
                _rat(1, dimension) if row == column else _rat(0)
                for column in range(dimension)
            ]
            for row in range(dimension)
        ]
    else:
        entries = []
        for row in range(dimension):
            matrix_row: list[dict[str, object]] = []
            for column in range(dimension):
                if row <= column:
                    matrix_row.append(
                        _symbol(
                            f"{density_id}[{projection_order[row]},"
                            f"{projection_order[column]}]"
                        )
                    )
                else:
                    matrix_row.append(
                        {
                            "op": "conj",
                            "arg": _symbol(
                                f"{density_id}[{projection_order[column]},"
                                f"{projection_order[row]}]"
                            ),
                        }
                    )
            entries.append(matrix_row)
    return {
        "kind": declaration["kind"],
        "density_id": density_id,
        "basis_ref": "/spin_basis/parent_projection_order",
        "shape": [dimension, dimension],
        "entries": entries,
    }


def _measurement_kernel_authority(
    *,
    parent_density: Mapping[str, object],
    daughter_spin_roles: Sequence[Mapping[str, object]],
    daughter_ids: Sequence[str],
    parent_projection_order: Sequence[str],
    phase_space: Mapping[str, object],
) -> dict[str, object]:
    density_operator = _parent_density_operator(
        parent_density, projection_order=parent_projection_order
    )
    analyzer_kernels: list[dict[str, object]] = []
    sealed_roles: list[dict[str, object]] = []
    daughter_operations: list[dict[str, object]] = []
    for slot_position, (role, expected_slot_id) in enumerate(
        zip(daughter_spin_roles, daughter_ids)
    ):
        analyzer_ref: str | None = None
        if role["role"] == "analyzed":
            analyzer = _require_mapping(role["analyzer"], "analyzer")
            amplitude_contract = _require_mapping(
                analyzer["amplitude_contract"], "analyzer.amplitude_contract"
            )
            amplitude_symbols = [
                str(value)
                for value in _require_list(
                    amplitude_contract["amplitude_symbols"],
                    "analyzer.amplitude_symbols",
                )
            ]
            amplitude_nodes = [_symbol(value) for value in amplitude_symbols]
            kernel_matrix = [
                [
                    _mul_ast(left, {"op": "conj", "arg": right})
                    for right in amplitude_nodes
                ]
                for left in amplitude_nodes
            ]
            analyzer_ref = (
                f"/measurement_kernel_authority/analyzer_kernels/"
                f"{len(analyzer_kernels)}"
            )
            analyzer_kernels.append(
                {
                    "analyzer_id": analyzer["analyzer_id"],
                    "secondary_decay_id": analyzer["secondary_decay_id"],
                    "daughter_slot_id": expected_slot_id,
                    "axes": copy.deepcopy(dict(analyzer["axes"])),
                    "amplitude_contract": copy.deepcopy(
                        dict(amplitude_contract)
                    ),
                    "kernel_matrix_ast": kernel_matrix,
                }
            )
        sealed_roles.append(
            {
                "slot_id": expected_slot_id,
                "slot_position": slot_position,
                "role": role["role"],
                "analyzer_kernel_ref": analyzer_ref,
            }
        )
        daughter_operations.append(
            {
                "slot_id": expected_slot_id,
                "operation": {
                    "observed": "retain_density_index",
                    "traced": "trace_density_index",
                    "analyzed": "contract_analyzer_kernel",
                }[str(role["role"])],
                "analyzer_kernel_ref": analyzer_ref,
            }
        )
    authority: dict[str, object] = {
        "schema": _MEASUREMENT_KERNEL_AUTHORITY_SCHEMA,
        "parent_density_operator": density_operator,
        "daughter_spin_roles": sealed_roles,
        "analyzer_kernels": analyzer_kernels,
        "primary_measurement_kernel_ast": {
            "op": "contract_primary_amplitude_density_bilinear",
            "parent_density_ref": (
                "/measurement_kernel_authority/parent_density_operator"
            ),
            "primary_amplitude_ref": "/spin_basis",
            "conjugate_amplitude_ref": "/spin_basis",
            "daughter_operations": daughter_operations,
        },
        "phase_space_region": {
            "chart_ref": "/phase_space/chart_id",
            "body_frame_ref": "/phase_space/body_frame",
            "coordinate_ranges": copy.deepcopy(
                phase_space["coordinate_ranges"]
            ),
            "statistics_divisor_ref": (
                "/physical_identity_policy/physical_identical_groups"
            ),
            "statistics_divisor_application_count": 1,
        },
        "normalization_order": "integrate_bilinears_then_normalize",
    }
    authority["fingerprint"] = _sealed_fingerprint(authority)
    return authority


def _permutation_parity(permutation: Sequence[int]) -> int:
    inversions = sum(
        permutation[left] > permutation[right]
        for left in range(len(permutation))
        for right in range(left + 1, len(permutation))
    )
    return -1 if inversions % 2 else 1


def _derived_statistics_sign(
    permutation: Sequence[int],
    exchangeable_groups: Sequence[Mapping[str, object]],
) -> int:
    sign = 1
    for group in exchangeable_groups:
        slots = list(group["slots"])
        position = {slot: index for index, slot in enumerate(slots)}
        restricted = [position[permutation[slot]] for slot in slots]
        if group["statistics"] == "fermion":
            sign *= _permutation_parity(restricted)
    return sign


def _complete_slot_action_elements(
    *,
    daughter_count: int,
    exchangeable_groups: Sequence[Mapping[str, object]],
) -> list[dict[str, object]]:
    per_group = [
        list(permutations([int(slot) for slot in group["slots"]]))
        for group in exchangeable_groups
    ]
    combinations = product(*per_group) if per_group else [tuple()]
    raw_actions: list[tuple[tuple[int, ...], int]] = []
    for choices in combinations:
        permutation = list(range(daughter_count))
        for group, targets in zip(exchangeable_groups, choices):
            for source, target in zip(group["slots"], targets):
                permutation[int(source)] = int(target)
        raw_actions.append(
            (
                tuple(permutation),
                _derived_statistics_sign(permutation, exchangeable_groups),
            )
        )
    raw_actions.sort(key=lambda item: item[0])
    return [
        {
            "element_id": f"slot_action_{ordinal:06d}",
            "slot_permutation": list(permutation),
            "slot_exchange_sign": sign,
        }
        for ordinal, (permutation, sign) in enumerate(raw_actions)
    ]


def _build_slot_permutation_authority(
    *,
    daughter_count: int,
    exchangeable_groups: Sequence[Mapping[str, object]],
    generators: Sequence[Mapping[str, object]],
) -> dict[str, object]:
    elements = _complete_slot_action_elements(
        daughter_count=daughter_count,
        exchangeable_groups=exchangeable_groups,
    )
    authority: dict[str, object] = {
        "schema": _SLOT_PERMUTATION_AUTHORITY_SCHEMA,
        "action_scope": "ordered_exchangeable_slot_equivariance_not_statistics_divisor",
        "daughter_slot_count": daughter_count,
        "exchangeable_slot_groups": [
            copy.deepcopy(dict(group)) for group in exchangeable_groups
        ],
        "group_order": len(elements),
        "elements": elements,
        "generators": [copy.deepcopy(dict(generator)) for generator in generators],
        "synchronized_action_domains": [
            "flavor_component_assignment",
            "momenta",
            "jacobi_coordinates",
            "helicities",
            "spin_frames",
            "wave_keys",
            "flavor_terms",
            "kpw_support",
        ],
    }
    authority["fingerprint"] = _sealed_fingerprint(authority)
    return authority


from spin_observable_response import (RESPONSE_FUNCTIONALS, RESPONSE_SCHEMA, angular_observables_in_scope,
                                      validate_response)

_OBSERVABLE_INTERPRETER = ContextVar("module8_observable_interpreter", default=None)
_OBSERVABLE_DEFINITION_KEYS = {
    "definition_id", "observable_family", "observable_form", "observable_component",
    "symbol_tex", "definition_expression", "construction_refs", "normalization",
    "convention", "literature_comparisons", "naming_basis", "response_functional",
}
_OBSERVABLE_CONVENTION_KEYS = {
    "convention_id", "daughter_order_ref", "helicity_order_ref", "axes", "phase",
    "analyzer_refs",
}
_REF = "one of available_refs or a helicity_rows kernel_ref/physical_wave_ref"
_OBSERVABLE_DEFINITION_SCHEMA = {
    "definition_id": "string, unique",
    "observable_family": "angular_distribution_parameter",
    "observable_form": ["spin_density_response", "angular_distribution"],
    "observable_component": "string, unique within its observable_form",
    "symbol_tex": "string",
    "definition_expression": "string",
    "construction_refs": f"nonempty list of unique strings, each {_REF}",
    "normalization": {"expression": "string", "region_ref": _REF,
                      "order": "integrate_bilinears_then_normalize"},
    "convention": {"convention_id": "string", "axes": "string", "phase": "string",
                   "daughter_order_ref": _REF, "helicity_order_ref": _REF,
                   "analyzer_refs": f"list, each {_REF}"},
    "literature_comparisons": [{"source_url": "string", "source_title": "string",
                                "locations": "list of unique strings", "source_definition": "string",
                                "dictionary": "string", "factor_to_project_convention": [1, -1, None]}],
    "naming_basis": "string",
    "response_functional": RESPONSE_SCHEMA,
}


@contextmanager
def _module8_observable_interpreter(interpreter):
    """Bind the initiating main's interpretation to this run, outside physics input."""
    token = _OBSERVABLE_INTERPRETER.set(interpreter)
    try:
        yield
    finally:
        _OBSERVABLE_INTERPRETER.reset(token)


def _resolve_construction_ref(handoff, pointer):
    value = handoff
    for token in pointer.lstrip("/").split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        value = value[int(token)] if isinstance(value, list) else value[token]
    return value


def _response_options(handoff):
    basis = handoff["spin_basis"]
    particles = handoff["particle_kinematics"]
    daughters = particles["daughters"]
    observed = [row["slot_position"] for row in handoff["measurement_kernel_authority"]["daughter_spin_roles"]
                if row["role"] == "observed" and daughters[row["slot_position"]]["spin_twice"] == 1]
    order = particles.get("jacobi_coupling_order", list(range(len(daughters))))
    half = len(observed) == 1 and (len(daughters) == 2 or observed[0] == order[-1])
    polarized = half and particles["parent"]["spin_twice"] == 1
    available = [name for name in RESPONSE_FUNCTIONALS if half and (name == "longitudinal_polarization" or polarized)]
    symbols = {particles["parent"]["mass_symbol"], *(row["mass_symbol"] for row in daughters),
               *handoff["phase_space"]["jacobi_momenta"],
               *(row["id"] for row in handoff["phase_space"]["internal_variables"])}
    return {"available": available, "wave_count": len(basis["waves"]),
            "parent_count": len(basis["parent_projection_order"]),
            "helicity_count": len(basis["helicity_row_order"]), "symbols": symbols}


def _observable_construction(handoff):
    """Project the existing wave/kernel construction; do not derive it again."""
    basis = handoff["spin_basis"]
    waves = basis.get("waves", ())
    rows = []
    for column, helicity in enumerate(basis["helicity_row_order"]):
        kernel_refs = []
        for wi, wave in enumerate(waves):
            for row, projection in enumerate(basis["parent_projection_order"]):
                entry = wave["spin_angular_kernel"]["entries"][row][column]
                if entry != _rat(0):
                    kernel_refs.append({
                        "parent_projection": projection,
                        "physical_wave_ref": f"/spin_basis/waves/{wi}/physical_amplitude",
                        "kernel_ref": f"/spin_basis/waves/{wi}/spin_angular_kernel/entries/{row}/{column}",
                        "kernel": entry,
                    })
        if kernel_refs or not waves:
            rows.append({"helicity": helicity, "helicity_row_index": column,
                         "kernel_terms": kernel_refs})
    return {
        "mode_id": handoff["ordered_mode"]["mode_id"],
        "ordered_mode": handoff["ordered_mode"],
        "helicity_row_order": basis["helicity_row_order"],
        "ordered_particles": handoff["particle_kinematics"],
        "particle_identities": handoff["particle_identity_authority"],
        "phase_space": handoff["phase_space"],
        "waves": [{"wave_id": w["wave_id"], "wave_key": w["wave_key"],
                   "symbol": w["wave_symbol"], "barrier": w["barrier_factor"],
                   "physical_wave_ref": f"/spin_basis/waves/{i}/physical_amplitude"}
                  for i, w in enumerate(waves)],
        "wave_generator": basis.get("wave_generator"),
        "helicity_rows": rows,
        "measurement": handoff["measurement_kernel_authority"],
        "response_kind": handoff["spin_response"]["kind"],
        "definition_schema": _OBSERVABLE_DEFINITION_SCHEMA,
        "response_functionals": {name: RESPONSE_FUNCTIONALS[name] for name in _response_options(handoff)["available"]},
        "response_weight_symbols": sorted(_response_options(handoff)["symbols"]),
        "response_index_convention": "zero-based wave indices, or [parent_projection_order index, helicity_row_order index] of the body-frame amplitude",

        "available_refs": [
            "/spin_basis/helicity_row_order", "/spin_basis/parent_projection_order",
            *(f"/spin_basis/waves/{i}/{field}" for i in range(len(waves))
              for field in ("physical_amplitude", "barrier_factor")),
            *(f"/{root}/{key}" for root in ("measurement_kernel_authority", "phase_space", "ordered_mode")
              for key in handoff[root]),
        ],
        "instruction": (
            "Complete Module 8 sections 5-7 from this current construction. Define the applicable "
            "parameters that directly define the angular distribution or spin-density response, "
            "with compact mathematics and existing construction_refs. Polarization sensitivity "
            "and other measurement-performance summaries are not observable definitions and must "
            "not be renamed as angular coefficients. Retain the full "
            "density response; do not replace a larger amplitude space by three scalars. Compare "
            "original mode-relevant definitions once, reuse current-run documents, and record the "
            "notation/convention dictionary. No measured values or stored mode answers enter this "
            "declaration. Return definitions, including an empty list when no such parameter applies. "
            "definition_schema gives every closed field and value; references come from available_refs and the "
            "helicity_rows kernel refs. An invalid submission returns module8_definitions_invalid with the "
            "validator message; correct it and resubmit the same packet. "
            "Each literature comparison has source_url, source_title, locations, source_definition, "
            "dictionary, and factor_to_project_convention (+1, -1, or null for a notation dictionary). "
            "Derive the source parameter from the current angular distribution before deciding "
            "whether it is the same observable, its negative, or unrelated. Keep the internal "
            "construction unchanged; complete the coordinate/index/phase relation actually needed "
            "for that decision, rather than leaving an instruction to rotate later. Reuse established "
            "relations. Use the established symbol of the matching literature parameter in symbol_tex; "
            "an internal matrix-component ID is not its display symbol. Keep descriptive eff upright "
            "and other subscripts as defined by the source. Explain naming_basis. In response_functional, "
            "name the listed response this definition equals, or give functional=expression with "
            "a real arithmetic AST of integrated bilinears. Use physical_waves for barrier-dressed "
            "wave bilinears or spin_amplitude for body-frame kernel entries (overall orientation zero). "
            "Weights contain only listed response_weight_symbols and constants; integrate each bilinear "
            "before ratios, square roots or phases. Supply the executable expression for every admitted "
            "definition; do not replace an angular observable with none because it is not a named shortcut. "
            "Named transverse responses remain polarization responses in generalized systems, not a "
            "claim of a Lee-Yang triple. Changes to the user's physical rules require their decision."
        ),
    }


def _validated_observable_definitions(handoff, declaration):
    """Validate main's interpretation against the sealed current construction."""
    declaration = _require_closed_keys(declaration, {"definitions"}, "observable interpretation")
    definitions = _require_list(declaration["definitions"], "observable definitions")
    response_options = _response_options(handoff)
    identities = set()
    definition_ids = set()
    for index, definition in enumerate(definitions):
        context = f"observable_definitions[{index}]"
        row = _require_closed_keys(definition, _OBSERVABLE_DEFINITION_KEYS, context)
        for key in ("definition_id", "observable_component", "symbol_tex", "definition_expression", "naming_basis"):
            _require_string(row[key], f"{context}.{key}")
        if row["observable_family"] != "angular_distribution_parameter" or row["observable_form"] not in {"spin_density_response", "angular_distribution"}:
            raise _Module8SpinKinematicsError(f"{context} has an unsupported observable family/form")
        identity = (row["observable_form"], row["observable_component"])
        if identity in identities or row["definition_id"] in definition_ids:
            raise _Module8SpinKinematicsError(f"{context} repeats an observable")
        identities.add(identity)
        definition_ids.add(row["definition_id"])
        refs = _require_unique_strings(row["construction_refs"], f"{context}.construction_refs")
        if not refs:
            raise _Module8SpinKinematicsError(f"{context} requires its existing construction")
        norm = _require_closed_keys(row["normalization"], {"expression", "region_ref", "order"}, context + ".normalization")
        _require_string(norm["expression"], context + ".normalization.expression")
        if norm["order"] != "integrate_bilinears_then_normalize":
            raise _Module8SpinKinematicsError(f"{context} changes normalization order")
        convention = _require_closed_keys(row["convention"], _OBSERVABLE_CONVENTION_KEYS, context + ".convention")
        for key in ("convention_id", "axes", "phase"):
            _require_string(convention[key], f"{context}.convention.{key}")
        refs += [norm["region_ref"], convention["daughter_order_ref"], convention["helicity_order_ref"]]
        refs += _require_list(convention["analyzer_refs"], context + ".analyzer_refs")
        for ref in refs:
            if not isinstance(ref, str) or not ref.startswith(("/spin_basis/", "/measurement_kernel_authority/", "/phase_space/", "/ordered_mode/")):
                raise _Module8SpinKinematicsError(f"{context} has an invalid construction reference")
            try:
                _resolve_construction_ref(handoff, ref)
            except (KeyError, IndexError, ValueError, TypeError) as error:
                raise _Module8SpinKinematicsError(f"{context} has a stale reference: {ref}") from error
        for comparison in _require_list(row["literature_comparisons"], context + ".literature_comparisons"):
            _require_closed_keys(comparison, {"source_url", "source_title", "locations", "source_definition", "dictionary", "factor_to_project_convention"}, context + ".literature_comparison")
            for key in ("source_url", "source_title", "source_definition", "dictionary"):
                _require_string(comparison[key], f"{context}.literature_comparison.{key}")
            _require_unique_strings(comparison["locations"], context + ".literature_comparison.locations")
            if comparison["factor_to_project_convention"] not in (None, -1, 1):
                raise _Module8SpinKinematicsError(f"{context} requires a separately reviewed conversion")
        try:
            validate_response(row["response_functional"], **response_options)
        except ValueError as error:
            raise _Module8SpinKinematicsError(f"{context}.response_functional: {error}") from error
    return copy.deepcopy(definitions)


MODULE8_OBSERVABLE_DEFINITIONS_SCHEMA = "su3-module8-observable-definitions"


class _ObservableDefinitionsRequest:
    """One non-blocking current-run interpretation of a sealed construction.

    Module 8 issues the request after its handoff is sealed and returns at once.
    The initiating main's interpretation runs on one daemon thread; on success
    the definitions are sealed once as the separate
    ``module8_observable_definitions`` authority, bound to the construction
    (handoff) fingerprint.  A join returns that same sealed object or re-raises
    the original typed failure; no default is ever substituted.
    """

    __slots__ = (
        "_handoff",
        "_construction_fingerprint",
        "_condition",
        "_outcome",
        "_thread",
        "__weakref__",
    )

    def __init__(self, handoff, construction_fingerprint, interpreter, construction):
        self._handoff = handoff
        self._construction_fingerprint = str(construction_fingerprint)
        self._condition = threading.Condition()
        self._outcome = None
        self._thread = threading.Thread(
            target=self._interpret,
            args=(interpreter, construction),
            name="module8-observable-interpretation",
            daemon=True,
        )
        self._thread.start()

    def __copy__(self):
        raise _Module8SpinKinematicsError("Module 8 definition requests cannot be copied")

    def __deepcopy__(self, memo):
        raise _Module8SpinKinematicsError("Module 8 definition requests cannot be deep-copied")

    def __reduce__(self):
        raise _Module8SpinKinematicsError("Module 8 definition requests cannot be serialized")

    def _interpret(self, interpreter, construction):
        try:
            # The interpreter returns definitions accepted by this single validator;
            # an invalid submission is returned to main for correction, not a run failure.
            definitions = interpreter(construction, lambda declaration:
                _validated_observable_definitions(self._handoff, declaration))
            authority = {
                "schema": MODULE8_OBSERVABLE_DEFINITIONS_SCHEMA,
                "retention": _HANDOFF_RETENTION,
                "construction_fingerprint": self._construction_fingerprint,
                "definitions": definitions,
            }
            authority["fingerprint"] = _sealed_fingerprint(authority)
            outcome = ("sealed", authority)
        except BaseException as error:  # delivered to the joining stage
            outcome = ("failed", error)
        with self._condition:
            self._outcome = outcome
            self._condition.notify_all()

    def done(self) -> bool:
        with self._condition:
            return self._outcome is not None

    def wait(self, timeout: float | None = None) -> bool:
        with self._condition:
            return self._condition.wait_for(
                lambda: self._outcome is not None, timeout
            )

    def join(self, check_cancelled=None, *, poll_seconds: float = 0.5):
        """Block until sealed; ``check_cancelled`` may raise between polls."""
        while not self.wait(poll_seconds):
            if check_cancelled is not None:
                check_cancelled()
        state, value = self._outcome
        if state == "failed":
            raise value
        return value


_MODULE8_OBSERVABLE_REQUESTS: WeakKeyDictionary[
    object, _ObservableDefinitionsRequest
] = WeakKeyDictionary()


def _request_observable_definitions(handoff, handoff_fingerprint):
    """Issue main's interpretation for the sealed construction without waiting."""
    if not angular_observables_in_scope(len(handoff["particle_kinematics"]["daughters"])):
        # Four or more final-state particles: no angular definitions, so main is not asked.
        return _ObservableDefinitionsRequest(handoff, handoff_fingerprint, lambda *_: [], None)
    interpreter = _OBSERVABLE_INTERPRETER.get()
    if interpreter is None:
        raise _Module8SpinKinematicsError(
            "Module 8 requires the initiating main's current-run observable/literature interpretation; "
            "bind _module8_observable_interpreter around the existing run entry",
            code="module8_observable_interpretation_required")
    # A private copy: the interpreter thread never shares containers with
    # concurrent same-run consumers of the sealed handoff.
    construction = copy.deepcopy(_observable_construction(handoff))
    return _ObservableDefinitionsRequest(
        handoff, handoff_fingerprint, interpreter, construction
    )


def _module8_observable_definitions_same_run(module8_run):
    """Return the pending definitions request issued for this live run."""
    try:
        return _MODULE8_OBSERVABLE_REQUESTS[module8_run]
    except (KeyError, TypeError) as exc:
        raise _Module8SpinKinematicsError(
            "Module 8 runtime handle has no observable-definitions request"
        ) from exc


def _build_transient_handoff(
    *,
    ordered_mode: Mapping[str, object],
    phase_space: Mapping[str, object],
    spin_basis: Mapping[str, object],
    slot_permutation_generators: Sequence[Mapping[str, object]],
    spin_response: Mapping[str, object],
    particle_identity_authority: Mapping[str, object],
    particle_kinematics: Mapping[str, object] | None = None,
    measurement_declaration: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Build one current-run handoff without writing any file.

    Finite two-body waves omit machine-generated IDs.  Their ``spin_response``
    may identify physical waves by ``wave_indices``.  A direct-multibody input
    instead carries one lazy, untruncated ``wave_generator`` contract.
    """

    mode_copy = copy.deepcopy(dict(ordered_mode))
    phase_copy = copy.deepcopy(dict(phase_space))
    basis_copy = copy.deepcopy(dict(spin_basis))
    response_copy = copy.deepcopy(dict(spin_response))
    identity_copy = copy.deepcopy(dict(particle_identity_authority))
    particle_copy = (
        None
        if particle_kinematics is None
        else copy.deepcopy(dict(particle_kinematics))
    )
    measurement_copy = (
        None
        if measurement_declaration is None
        else copy.deepcopy(dict(measurement_declaration))
    )

    mode_id = _require_string(mode_copy.get("mode_id"), "ordered_mode.mode_id")
    (
        _validated_mode_id,
        daughter_count,
        exchangeable_groups,
        physical_groups,
        identity_resolution,
    ) = _validate_mode(mode_copy)
    basis_id = _require_string(basis_copy.get("basis_id"), "spin_basis.basis_id")
    has_waves = "waves" in basis_copy
    has_generator = "wave_generator" in basis_copy
    if has_waves == has_generator:
        raise _Module8SpinKinematicsError(
            "spin_basis input must contain exactly one of waves or wave_generator"
        )
    raw_waves = (
        _require_list(basis_copy["waves"], "spin_basis.waves")
        if has_waves
        else []
    )
    physical_ids: list[str] = []
    for index, raw_wave in enumerate(raw_waves):
        wave = _require_mapping(raw_wave, f"spin_basis.waves[{index}]")
        wave_key = _require_mapping(
            wave.get("wave_key"), f"spin_basis.waves[{index}].wave_key"
        )
        expected_wave_id = _derived_wave_id(mode_id, basis_id, wave_key)
        wave["wave_id"] = expected_wave_id

        reduced = _require_mapping(
            wave.get("reduced_amplitude"),
            f"spin_basis.waves[{index}].reduced_amplitude",
        )
        reduced["id"] = f"{expected_wave_id}:reduced"

        physical = _require_mapping(
            wave.get("physical_amplitude", {}),
            f"spin_basis.waves[{index}].physical_amplitude",
        )
        physical_id = f"{expected_wave_id}:physical"
        physical["id"] = physical_id
        physical["definition"] = "barrier_times_reduced"
        wave["physical_amplitude"] = physical
        physical_ids.append(physical_id)

    if has_waves:
        allowed_response_input_keys = _FINITE_SPIN_RESPONSE_KEYS | {"wave_indices"}
        _require_closed_keys(
            response_copy,
            allowed_response_input_keys,
            "spin_response input",
            required={"kind"},
        )
        if "wave_indices" in response_copy:
            raw_indices = _require_list(
                response_copy.pop("wave_indices"), "spin_response.wave_indices"
            )
            indices = [
                _require_int(
                    index,
                    f"spin_response.wave_indices[{position}]",
                    minimum=0,
                )
                for position, index in enumerate(raw_indices)
            ]
            if any(index >= len(physical_ids) for index in indices):
                raise _Module8SpinKinematicsError(
                    "spin_response.wave_indices is out of range"
                )
            if "physical_wave_ids" in response_copy:
                raise _Module8SpinKinematicsError(
                    "spin_response input cannot supply both wave_indices and "
                    "physical_wave_ids"
                )
            response_copy["physical_wave_ids"] = [
                physical_ids[index] for index in indices
            ]
        elif "physical_wave_ids" not in response_copy:
            if response_copy["kind"] == "generalized":
                response_copy["physical_wave_ids"] = physical_ids
            else:
                raise _Module8SpinKinematicsError(
                    "Lee--Yang spin_response input requires wave_indices"
                )
    else:
        _require_closed_keys(
            response_copy,
            _GENERATED_SPIN_RESPONSE_KEYS,
            "spin_response input",
            required={"kind"},
        )
        response_copy.setdefault(
            "physical_wave_source", "all_generated_physical_waves"
        )
    response_copy.setdefault(
        "normalization_order", "integrate_bilinears_then_normalize"
    )

    slot_authority = _build_slot_permutation_authority(
        daughter_count=daughter_count,
        exchangeable_groups=exchangeable_groups,
        generators=slot_permutation_generators,
    )
    physical_policy = _physical_identity_policy(
        resolution=identity_resolution,
        physical_groups=physical_groups,
    )
    payload: dict[str, object] = {
        "schema": _HANDOFF_SCHEMA,
        "retention": _HANDOFF_RETENTION,
        "status": "complete",
        "ordered_mode": mode_copy,
        "phase_space": phase_copy,
        "spin_basis": basis_copy,
        "slot_permutation_authority": slot_authority,
        "physical_identity_policy": physical_policy,
        "particle_identity_authority": identity_copy,
        "spin_response": response_copy,
    }
    if particle_copy is not None:
        payload["particle_kinematics"] = particle_copy
    if measurement_copy is None:
        raise _Module8SpinKinematicsError(
            "Module 8 requires an explicit measurement declaration"
        )
    payload["measurement_kernel_authority"] = _measurement_kernel_authority(
        parent_density=_require_mapping(
            measurement_copy["parent_density"],
            "measurement_declaration.parent_density",
        ),
        daughter_spin_roles=[
            _require_mapping(role, "measurement_declaration.daughter_spin_role")
            for role in _require_list(
                measurement_copy["daughter_spin_roles"],
                "measurement_declaration.daughter_spin_roles",
            )
        ],
        daughter_ids=[str(value) for value in mode_copy["daughter_ids"]],
        parent_projection_order=[
            str(value) for value in basis_copy["parent_projection_order"]
        ],
        phase_space=phase_copy,
    )
    return payload


def _projection_ids(spin_twice: int, prefix: str) -> list[str]:
    return [
        f"{prefix}_{projection_twice:+d}"
        for projection_twice in range(-spin_twice, spin_twice + 1, 2)
    ]


def _helicity_tuples(
    daughter_spins_twice: Sequence[int],
) -> list[tuple[int, ...]]:
    return list(
        product(
            *[
                range(-spin_twice, spin_twice + 1, 2)
                for spin_twice in daughter_spins_twice
            ]
        )
    )


def _helicity_permutation_matrix(
    helicity_tuples: Sequence[tuple[int, ...]],
    slot_permutation: Sequence[int],
) -> list[list[dict[str, object]]]:
    tuple_index = {
        helicity_tuple: index
        for index, helicity_tuple in enumerate(helicity_tuples)
    }
    size = len(helicity_tuples)
    matrix = [[_rat(0) for _ in range(size)] for _ in range(size)]
    for source_index, source_tuple in enumerate(helicity_tuples):
        target_tuple_list = [0 for _ in source_tuple]
        for source_slot, target_slot in enumerate(slot_permutation):
            target_tuple_list[target_slot] = source_tuple[source_slot]
        target_tuple = tuple(target_tuple_list)
        if target_tuple not in tuple_index:
            raise _Module8SpinKinematicsError(
                "identical-particle slot permutation changes the helicity space"
            )
        matrix[tuple_index[target_tuple]][source_index] = _rat(1)
    return matrix


def _default_internal_variables(daughter_count: int) -> list[dict[str, str]]:
    variables = [
        {"id": f"s_{cluster_size}", "kind": "cluster_mass_squared"}
        for cluster_size in range(2, daughter_count)
    ]
    if daughter_count >= 3:
        variables.append({"id": "theta_3", "kind": "body_frame_angle"})
    for daughter_index in range(4, daughter_count + 1):
        variables.extend(
            [
                {
                    "id": f"theta_{daughter_index}",
                    "kind": "body_frame_angle",
                },
                {
                    "id": f"phi_{daughter_index}",
                    "kind": "body_frame_angle",
                },
            ]
        )
    expected_count = 3 * daughter_count - 7
    if len(variables) != expected_count:
        raise _Module8SpinKinematicsError(
            "internal default Jacobi coordinate construction failed"
        )
    return variables


def _default_coordinate_ranges(
    internal_variables: Sequence[Mapping[str, object]],
    overall_orientation: Sequence[str],
) -> list[dict[str, str]]:
    ranges: list[dict[str, str]] = []
    for variable in internal_variables:
        coordinate_id = str(variable["id"])
        kind = str(variable["kind"])
        if kind == "cluster_mass_squared":
            ranges.append(
                {
                    "coordinate_id": coordinate_id,
                    "range_kind": "kinematic_nested",
                    "lower": f"kinematic_lower({coordinate_id})",
                    "upper": f"kinematic_upper({coordinate_id})",
                    "endpoint_policy": "kinematic_boundary",
                }
            )
        elif coordinate_id.startswith("phi_"):
            ranges.append(
                {
                    "coordinate_id": coordinate_id,
                    "range_kind": "periodic_interval",
                    "lower": "0",
                    "upper": "2*pi",
                    "endpoint_policy": "left_closed_right_open",
                }
            )
        else:
            ranges.append(
                {
                    "coordinate_id": coordinate_id,
                    "range_kind": "fixed_interval",
                    "lower": "0",
                    "upper": "pi",
                    "endpoint_policy": "closed",
                }
            )
    for coordinate_id in overall_orientation:
        if coordinate_id in {"alpha", "gamma", "phi"}:
            ranges.append(
                {
                    "coordinate_id": coordinate_id,
                    "range_kind": "periodic_interval",
                    "lower": "0",
                    "upper": "2*pi",
                    "endpoint_policy": "left_closed_right_open",
                }
            )
        else:
            ranges.append(
                {
                    "coordinate_id": coordinate_id,
                    "range_kind": "fixed_interval",
                    "lower": "0",
                    "upper": "pi",
                    "endpoint_policy": "closed",
                }
            )
    return ranges


def _resolve_phase_space_chart(
    *,
    chart: Mapping[str, object],
    mode_id: str,
    daughter_count: int,
    coupling_order: Sequence[int],
    kinematic_symbols: Sequence[str],
) -> dict[str, object]:
    chart_kind = str(chart["kind"])
    if chart_kind == "user_selected_complete":
        required = {
            "kind",
            "coupling_order",
            "internal_variables",
            "overall_orientation",
            "coordinate_ranges",
            "body_frame",
        }
        missing = sorted(required - set(chart))
        if missing:
            raise _Module8SpinKinematicsError(
                "spin_input.phase_space_chart user-selected chart is missing "
                f"keys: {missing}"
            )
        raw_variables = _require_list(
            chart["internal_variables"],
            "spin_input.phase_space_chart.internal_variables",
        )
        internal_variables = [
            copy.deepcopy(
                dict(
                    _require_closed_keys(
                        raw_variable,
                        _INTERNAL_VARIABLE_KEYS,
                        f"spin_input.phase_space_chart.internal_variables[{index}]",
                    )
                )
            )
            for index, raw_variable in enumerate(raw_variables)
        ]
        overall_orientation = _require_unique_strings(
            chart["overall_orientation"],
            "spin_input.phase_space_chart.overall_orientation",
        )
        coordinate_ranges = copy.deepcopy(
            _require_list(
                chart["coordinate_ranges"],
                "spin_input.phase_space_chart.coordinate_ranges",
            )
        )
        body_frame = _require_string(
            chart["body_frame"], "spin_input.phase_space_chart.body_frame"
        )
        chart_tag = sha256(
            _canonical_json(
                {
                    "internal_variables": internal_variables,
                    "overall_orientation": overall_orientation,
                    "coordinate_ranges": coordinate_ranges,
                    "body_frame": body_frame,
                    "coupling_order": list(coupling_order),
                }
            ).encode("utf-8")
        ).hexdigest()[:16]
        chart_id = f"{mode_id}:user_selected:{chart_tag}"
    else:
        forbidden_custom = {
            "internal_variables",
            "overall_orientation",
            "coordinate_ranges",
            "body_frame",
        } & set(chart)
        if forbidden_custom:
            raise _Module8SpinKinematicsError(
                "default phase-space charts cannot carry user-selected "
                f"fields: {sorted(forbidden_custom)}"
            )
        internal_variables = (
            []
            if daughter_count == 2
            else _default_internal_variables(daughter_count)
        )
        overall_orientation = (
            ["theta", "phi"]
            if daughter_count == 2
            else ["alpha", "beta", "gamma"]
        )
        coordinate_ranges = _default_coordinate_ranges(
            internal_variables, overall_orientation
        )
        coupling_order_id = "_".join(
            str(index + 1) for index in coupling_order
        )
        if daughter_count == 2:
            chart_id = f"{mode_id}:two_body_helicity"
            body_frame = "daughter_slot_1_along_positive_z"
        else:
            chart_id = (
                f"{mode_id}:ordered_left_associated_slots_{coupling_order_id}"
            )
            body_frame = (
                f"For prefix clusters C_r in Jacobi slot order {[index + 1 for index in coupling_order]}, "
                "q_r is the momentum of C_r in the rest frame of C_(r+1); "
                f"C_1 is daughter slot {coupling_order[0] + 1}. "
                "Connect nested rest frames by rotationless Lorentz boosts along "
                "q_r. Express their axes in this transported body frame, with q_1 "
                "along positive z and the first noncollinear Jacobi direction in "
                "the positive-x half of the xz plane."
            )
    phase_space = {
        "chart_id": chart_id,
        "internal_variables": internal_variables,
        "overall_orientation": overall_orientation,
        "kinematic_symbols": list(kinematic_symbols),
        "jacobi_momenta": [
            "q" if daughter_count == 2 else f"q_{index}"
            for index in range(1, daughter_count)
        ],
        "body_frame": body_frame,
        "coordinate_ranges": coordinate_ranges,
    }
    _validate_phase_space(phase_space, daughter_count=daughter_count)
    return phase_space


def _coordinate_pullback_ast(
    *,
    chart_id: str,
    coordinate_id: str,
    slot_permutation: Sequence[int],
    internal_ids: Sequence[str],
) -> dict[str, object]:
    return {
        "op": "coordinate_pullback",
        "chart_id": chart_id,
        "coordinate_id": coordinate_id,
        "slot_permutation": list(slot_permutation),
        "source_coordinates": [_symbol(symbol) for symbol in internal_ids],
    }


def _two_body_wave_symbol(wave_key: Mapping[str, object]) -> str:
    return (
        rf"{{}}^{{{int(wave_key['coupled_spin_twice']) + 1}}}"
        rf"{_spectroscopic_letter(int(wave_key['orbital_l']))}_"
        rf"{{{_angular_momentum_tex(int(wave_key['total_J_twice']))}}}"
    )


def _two_body_kernel_entry(
    *,
    total_j_twice: int,
    orbital_l: int,
    coupled_spin_twice: int,
    parent_projection_twice: int,
    helicities_twice: tuple[int, int],
    daughter_spins_twice: Sequence[int],
    theta_symbol: str,
    phi_symbol: str,
) -> dict[str, object]:
    lambda_twice = helicities_twice[0] - helicities_twice[1]
    if abs(lambda_twice) > total_j_twice:
        return _rat(0)
    normalization = {
        "op": "sqrt",
        "arg": _rat(2 * orbital_l + 1, total_j_twice + 1),
    }
    orbital_spin_cg = {
        "op": "clebsch_gordan",
        "j1_twice": 2 * orbital_l,
        "m1_twice": 0,
        "j2_twice": coupled_spin_twice,
        "m2_twice": lambda_twice,
        "j_twice": total_j_twice,
        "m_twice": lambda_twice,
    }
    daughter_spin_cg = {
        "op": "clebsch_gordan",
        "j1_twice": int(daughter_spins_twice[0]),
        "m1_twice": helicities_twice[0],
        "j2_twice": int(daughter_spins_twice[1]),
        "m2_twice": -helicities_twice[1],
        "j_twice": coupled_spin_twice,
        "m_twice": lambda_twice,
    }
    rotation = {
        "op": "conj",
        "arg": {
            "op": "wigner_D",
            "j_twice": total_j_twice,
            "m_twice": parent_projection_twice,
            "mp_twice": lambda_twice,
            "alpha": _symbol(phi_symbol),
            "beta": _symbol(theta_symbol),
            "gamma": _rat(0),
        },
    }
    return {
        "op": "mul",
        "args": [normalization, orbital_spin_cg, daughter_spin_cg, rotation],
    }


def _derive_two_body_handoff(
    *,
    mode_id: str,
    parent: Mapping[str, object],
    daughters: Sequence[Mapping[str, object]],
    ordered_mode: Mapping[str, object],
    normalized_groups: Sequence[Mapping[str, object]],
    parent_density: Mapping[str, object],
    daughter_spin_roles: Sequence[Mapping[str, object]],
    phase_space: Mapping[str, object],
    particle_identity_authority: Mapping[str, object],
) -> dict[str, object]:
    total_j_twice = int(parent["spin_twice"])
    daughter_spins_twice = [
        int(particle["spin_twice"]) for particle in daughters
    ]
    if total_j_twice % 2 != sum(daughter_spins_twice) % 2:
        raise _Module8SpinKinematicsError(
            "the declared two-body spins cannot couple to the parent spin"
        )
    orientation = [
        str(value)
        for value in _require_list(
            phase_space["overall_orientation"],
            "phase_space.overall_orientation",
        )
    ]
    parent_projection_values = list(
        range(-total_j_twice, total_j_twice + 1, 2)
    )
    helicity_tuples = [
        tuple(int(value) for value in values)
        for values in _helicity_tuples(daughter_spins_twice)
    ]
    wave_keys = []
    for coupled_spin_twice in range(
        abs(daughter_spins_twice[0] - daughter_spins_twice[1]),
        daughter_spins_twice[0] + daughter_spins_twice[1] + 1,
        2,
    ):
        maximum_l = (total_j_twice + coupled_spin_twice) // 2
        for orbital_l in range(maximum_l + 1):
            if total_j_twice not in range(
                abs(2 * orbital_l - coupled_spin_twice),
                2 * orbital_l + coupled_spin_twice + 1,
                2,
            ):
                continue
            wave_keys.append(
                {
                    "kind": "two_body_ls",
                    "total_J_twice": total_j_twice,
                    "orbital_l": orbital_l,
                    "coupled_spin_twice": coupled_spin_twice,
                    "multiplicity": 0,
                }
            )
    wave_keys.sort(
        key=lambda value: (
            int(value["orbital_l"]),
            int(value["coupled_spin_twice"]),
        )
    )
    if not wave_keys:
        raise _Module8SpinKinematicsError(
            "the declared two-body spin input has no allowed LS wave"
        )
    waves = []
    for wave_key in wave_keys:
        orbital_l = int(wave_key["orbital_l"])
        momentum_powers = [{"symbol": "q", "power": orbital_l}]
        waves.append(
            {
                "wave_key": wave_key,
                "wave_symbol": _two_body_wave_symbol(wave_key),
                "reduced_amplitude": {"arguments": []},
                "barrier_factor": {
                    "convention": "minimal_centrifugal_monomial",
                    "momentum_powers": momentum_powers,
                    "ast": _minimal_barrier_ast(momentum_powers),
                },
                "spin_angular_kernel": {
                    "shape": [
                        len(parent_projection_values),
                        len(helicity_tuples),
                    ],
                    "entries": [
                        [
                            _two_body_kernel_entry(
                                total_j_twice=total_j_twice,
                                orbital_l=orbital_l,
                                coupled_spin_twice=int(
                                    wave_key["coupled_spin_twice"]
                                ),
                                parent_projection_twice=parent_projection,
                                helicities_twice=helicity_tuple,
                                daughter_spins_twice=daughter_spins_twice,
                                theta_symbol=orientation[0],
                                phi_symbol=orientation[1],
                            )
                            for helicity_tuple in helicity_tuples
                        ]
                        for parent_projection in parent_projection_values
                    ],
                },
            }
        )

    generators = []
    for group in normalized_groups:
        slots = [int(slot) for slot in group["slots"]]
        for adjacent_index in range(len(slots) - 1):
            left = slots[adjacent_index]
            right = slots[adjacent_index + 1]
            permutation = [0, 1]
            permutation[left], permutation[right] = (
                permutation[right],
                permutation[left],
            )
            wave_matrix = [
                [_rat(0) for _ in waves] for _ in waves
            ]
            for wave_index, wave_key in enumerate(wave_keys):
                exchange_exponent = int(wave_key["orbital_l"]) + (
                    daughter_spins_twice[0]
                    + daughter_spins_twice[1]
                    - int(wave_key["coupled_spin_twice"])
                ) // 2
                wave_matrix[wave_index][wave_index] = _rat(
                    -1 if exchange_exponent % 2 else 1
                )
            generators.append(
                {
                    "generator_id": (
                        f"{group['group_id']}:swap_{left + 1}_{right + 1}"
                    ),
                    "order": 2,
                    "slot_permutation": permutation,
                    "statistics_sign": (
                        1 if group["statistics"] == "boson" else -1
                    ),
                    "internal_variable_action": {},
                    "helicity_transport": _helicity_permutation_matrix(
                        helicity_tuples, permutation
                    ),
                    "wave_matrix": wave_matrix,
                }
            )
    genuine_standard_lee_yang = (
        total_j_twice == 1
        and daughter_spins_twice == [1, 0]
        and [
            (
                int(wave_key["orbital_l"]),
                int(wave_key["coupled_spin_twice"]),
            )
            for wave_key in wave_keys
        ]
        == [(0, 1), (1, 1)]
    )
    spin_response = (
        {"kind": "standard_lee_yang", "wave_indices": [0, 1]}
        if genuine_standard_lee_yang
        else {"kind": "generalized"}
    )
    return _build_transient_handoff(
        ordered_mode=ordered_mode,
        phase_space=phase_space,
        spin_basis={
            "basis_id": f"{mode_id}:two_body_ls",
            "parent_projection_order": _projection_ids(
                total_j_twice, "m_twice"
            ),
            "helicity_row_order": [
                "lambda_twice_("
                + ",".join(str(value) for value in helicity_tuple)
                + ")"
                for helicity_tuple in helicity_tuples
            ],
            "waves": waves,
        },
        slot_permutation_generators=generators,
        spin_response=spin_response,
        particle_identity_authority=particle_identity_authority,
        particle_kinematics={
            "parent": copy.deepcopy(dict(parent)),
            "daughters": [copy.deepcopy(dict(particle)) for particle in daughters],
            "jacobi_momentum_definitions": (
                _left_associated_momentum_definitions(
                    parent=parent,
                    daughters=daughters,
                    internal_variables=[],
                    jacobi_momenta=["q"],
                )
            ),
        },
        measurement_declaration={
            "parent_density": copy.deepcopy(dict(parent_density)),
            "daughter_spin_roles": [
                copy.deepcopy(dict(role)) for role in daughter_spin_roles
            ],
        },
    )


def _derive_spin_handoff_from_input(
    spin_input: Mapping[str, object],
) -> dict[str, object]:
    """Derive the finite two-body or multibody handoff from closed input.

    The input contains particle slots and quantum numbers, never a pre-derived
    wave list or an expected result.  Two-body LS waves are enumerated exactly.
    A direct ``1->n`` mode with ``n>=3`` keeps every inner Jacobi link in S-wave
    (identical particles, then the other mesons, coupled first) and every allowed
    outer coupling, sealed as a finite wave list.
    """

    schema = spin_input.get("schema") if isinstance(spin_input, Mapping) else None
    if schema != _SPIN_INPUT_SCHEMA:
        raise _Module8SpinKinematicsError(
            f"spin_input.schema must be {_SPIN_INPUT_SCHEMA!r}"
        )
    raw = _require_closed_keys(spin_input, _SPIN_INPUT_KEYS, "spin_input")
    mode_id = _require_string(raw["mode_id"], "spin_input.mode_id")
    parent = _require_closed_keys(
        raw["parent"], _PARTICLE_RECORD_KEYS, "spin_input.parent"
    )
    daughters_raw = _require_list(raw["daughters"], "spin_input.daughters")
    if len(daughters_raw) < 2:
        raise _Module8SpinKinematicsError(
            "run_module8 requires at least two daughters"
        )
    daughters = [
        _require_closed_keys(
            value,
            _PARTICLE_RECORD_KEYS,
            f"spin_input.daughters[{index}]",
        )
        for index, value in enumerate(daughters_raw)
    ]
    all_particles = [parent] + daughters
    for index, particle in enumerate(all_particles):
        context = (
            "spin_input.parent"
            if index == 0
            else f"spin_input.daughters[{index - 1}]"
        )
        _require_string(particle["slot_id"], f"{context}.slot_id")
        _require_string(particle["mass_symbol"], f"{context}.mass_symbol")
        _require_int(particle["spin_twice"], f"{context}.spin_twice", minimum=0)
        intrinsic_parity = _require_int(
            particle["intrinsic_parity"], f"{context}.intrinsic_parity"
        )
        if intrinsic_parity not in {-1, 1}:
            raise _Module8SpinKinematicsError(
                f"{context}.intrinsic_parity must be -1 or +1"
            )
    daughter_ids = [str(particle["slot_id"]) for particle in daughters]
    if len(daughter_ids) != len(set(daughter_ids)):
        raise _Module8SpinKinematicsError(
            "spin_input daughter slot IDs must be unique ordered-slot IDs"
        )
    parent_id = str(parent["slot_id"])
    if parent_id in set(daughter_ids):
        raise _Module8SpinKinematicsError(
            "spin_input parent and daughter slot IDs must be disjoint"
        )

    chart = _require_closed_keys(
        raw["phase_space_chart"],
        _PHASE_SPACE_CHART_INPUT_KEYS,
        "spin_input.phase_space_chart",
        required=_PHASE_SPACE_CHART_INPUT_REQUIRED_KEYS,
    )
    chart_kind = chart["kind"]
    allowed_chart_kinds = (
        {
            "two_body_helicity_default",
            "automatic_standard",
            "user_selected_complete",
        }
        if len(daughters) == 2
        else {
            "ordered_left_associated_default",
            "automatic_standard",
            "user_selected_complete",
        }
    )
    if chart_kind not in allowed_chart_kinds:
        raise _Module8SpinKinematicsError(
            "spin_input.phase_space_chart.kind is unsupported"
        )
    raw_coupling_order = chart.get(
        "coupling_order", list(range(len(daughters)))
    )
    coupling_order = [
        _require_int(
            value,
            f"spin_input.phase_space_chart.coupling_order[{index}]",
            minimum=0,
        )
        for index, value in enumerate(
            _require_list(
                raw_coupling_order,
                "spin_input.phase_space_chart.coupling_order",
            )
        )
    ]
    if sorted(coupling_order) != list(range(len(daughters))):
        raise _Module8SpinKinematicsError(
            "spin_input.phase_space_chart.coupling_order must be a "
            "daughter-slot permutation"
        )
    if len(daughters) == 2 and coupling_order != [0, 1]:
        raise _Module8SpinKinematicsError(
            "the two-body helicity chart requires physical daughter order"
        )
    parent_density = _normalize_parent_density_input(raw["parent_density"])
    daughter_spin_roles = _normalize_daughter_spin_roles(
        raw["daughter_spin_roles"], daughter_ids=daughter_ids
    )

    exchangeable_groups = copy.deepcopy(
        _require_list(
            raw["exchangeable_slot_groups"],
            "spin_input.exchangeable_slot_groups",
        )
    )
    physical_groups = copy.deepcopy(
        _require_list(
            raw["physical_identical_groups"],
            "spin_input.physical_identical_groups",
        )
    )
    identity_resolution = str(raw["identical_particle_resolution"])
    particle_identity_authority = _particle_identity_authority_from_input(
        raw["particle_identity_bindings"],
        parent_id=parent_id,
        daughter_ids=daughter_ids,
    )
    ordered_mode = {
        "mode_id": mode_id,
        "parent_id": parent_id,
        "daughter_ids": daughter_ids,
        "exchangeable_slot_groups": exchangeable_groups,
        "physical_identical_groups": physical_groups,
        "identical_particle_resolution": identity_resolution,
    }
    (
        _mode_id,
        daughter_count,
        normalized_exchangeable_groups,
        normalized_physical_groups,
        normalized_identity_resolution,
    ) = _validate_mode(ordered_mode)
    _validate_particle_identity_authority(
        particle_identity_authority,
        exchangeable_groups=normalized_exchangeable_groups,
        physical_groups=normalized_physical_groups,
        resolution=normalized_identity_resolution,
    )
    for group in normalized_exchangeable_groups:
        slots = [int(slot) for slot in group["slots"]]
        reference = daughters[slots[0]]
        for slot in slots[1:]:
            candidate = daughters[slot]
            for key in ("spin_twice", "intrinsic_parity"):
                if candidate[key] != reference[key]:
                    raise _Module8SpinKinematicsError(
                        "exchangeable same-field slots must have identical spin "
                        "and intrinsic parity"
                    )
    for group in normalized_physical_groups:
        slots = [int(slot) for slot in group["slots"]]
        reference = daughters[slots[0]]
        if any(
            daughters[slot]["mass_symbol"] != reference["mass_symbol"]
            for slot in slots[1:]
        ):
            raise _Module8SpinKinematicsError(
                "physically identical slots must share one mass symbol"
            )

    ordered_mass_symbols = [
        str(parent["mass_symbol"]),
        *[str(particle["mass_symbol"]) for particle in daughters],
    ]
    unique_mass_symbols = list(dict.fromkeys(ordered_mass_symbols))
    spin_frame_symbols = [
        f"spin_frame_{component}_{slot + 1}"
        for slot, particle in enumerate(daughters)
        if int(particle["spin_twice"]) > 0 and daughter_count >= 3
        for component in ("alpha", "beta", "gamma")
    ]
    phase_space = _resolve_phase_space_chart(
        chart=chart,
        mode_id=mode_id,
        daughter_count=daughter_count,
        coupling_order=coupling_order,
        kinematic_symbols=unique_mass_symbols + spin_frame_symbols,
    )

    if daughter_count == 2:
        return _derive_two_body_handoff(
            mode_id=mode_id,
            parent=parent,
            daughters=daughters,
            ordered_mode=ordered_mode,
            normalized_groups=normalized_exchangeable_groups,
            parent_density=parent_density,
            daughter_spin_roles=daughter_spin_roles,
            phase_space=phase_space,
            particle_identity_authority=particle_identity_authority,
        )

    coupled_daughters = [daughters[index] for index in coupling_order]
    internal_variables = [
        copy.deepcopy(dict(value))
        for value in _require_list(
            phase_space["internal_variables"], "phase_space.internal_variables"
        )
    ]
    internal_ids = [variable["id"] for variable in internal_variables]
    coupling_order_id = "_".join(str(index + 1) for index in coupling_order)
    chart_id = str(phase_space["chart_id"])
    physical_daughter_spins_twice = [
        int(particle["spin_twice"]) for particle in daughters
    ]
    daughter_spins_twice = [
        int(particle["spin_twice"]) for particle in coupled_daughters
    ]
    helicity_tuples = _helicity_tuples(physical_daughter_spins_twice)
    lazy_generator_ast = {
        "schema": _LAZY_GENERATOR_AST_SCHEMA,
        "operation": "enumerate_and_materialize_one_legal_jacobi_wave_key",
        "iteration_order": "complete_total_ell_then_lexicographic",
        "legal_key_predicate": "exact_triangle_parity_multiplicity_and_total_J_rules",
        "materialization_rule": "deterministic_exact_ast_from_complete_wave_key",
        "permutation_action_ref": "slot_permutation_authority",
        "barrier_insertion_count": 1,
    }
    spin_basis = {
        "basis_id": (
            f"{mode_id}:ordered_left_associated_jacobi_ls:"
            f"slots_{coupling_order_id}"
        ),
        "parent_projection_order": _projection_ids(
            int(parent["spin_twice"]), "m_twice"
        ),
        "helicity_row_order": [
            "lambda_twice_(" + ",".join(str(value) for value in values) + ")"
            for values in helicity_tuples
        ],
        "wave_generator": {
            "kind": "untruncated_jacobi_ls",
            "iterator_contract": "lazy_complete_total_ell_then_lexicographic",
            "wave_key_fields": list(_JACOBI_WAVE_KEY_FIELD_ORDER),
            "total_J_twice": int(parent["spin_twice"]),
            "jacobi_tree_id": (
                f"ordered_left_associated_slots_{coupling_order_id}"
            ),
            "coupling_order": coupling_order,
            "daughter_spins_twice": daughter_spins_twice,
            "jacobi_momenta": list(phase_space["jacobi_momenta"]),
            "orbital_ell_domain": "all_nonnegative_integer_tuples",
            "orbital_coupling_rule": (
                "all_triangle_allowed_left_associated_paths"
            ),
            "spin_coupling_rule": (
                "all_triangle_allowed_left_associated_paths"
            ),
            "total_coupling_rule": (
                "retain_paths_coupling_L_and_S_to_total_J"
            ),
            "multiplicity_rule": (
                "enumerate_distinct_complete_coupling_paths"
            ),
            "permutation_sector_rule": (
                "emit_unsymmetrized_source_then_derive_from_"
                "permutation_generators"
            ),
            "source_permutation_sector": "unsymmetrized_source",
            "reduced_amplitude_arguments": internal_ids,
            "wave_id_contract": (
                "canonical_id_from_mode_basis_complete_wave_key"
            ),
            "barrier_contract": (
                "one_minimal_centrifugal_monomial_from_orbital_ells"
            ),
            "physical_amplitude_contract": "barrier_times_reduced",
            "kernel_contract": "derive_exact_ast_from_complete_wave_key",
            "finite_total_rank_reported": False,
            "wave_count": None,
            "total_rank": None,
            "generator_ast": lazy_generator_ast,
            "generator_fingerprint": sha256(
                _canonical_json(lazy_generator_ast).encode("ascii")
            ).hexdigest(),
        },
    }

    generators: list[dict[str, object]] = []
    for group in normalized_exchangeable_groups:
        slots = [int(slot) for slot in group["slots"]]
        for adjacent_index in range(len(slots) - 1):
            left = slots[adjacent_index]
            right = slots[adjacent_index + 1]
            permutation = list(range(daughter_count))
            permutation[left], permutation[right] = (
                permutation[right],
                permutation[left],
            )
            generators.append(
                {
                    "generator_id": (
                        f"{group['group_id']}:swap_{left + 1}_{right + 1}"
                    ),
                    "order": 2,
                    "slot_permutation": permutation,
                    "statistics_sign": (
                        1 if group["statistics"] == "boson" else -1
                    ),
                    "internal_variable_action": {
                        variable_id: _coordinate_pullback_ast(
                            chart_id=chart_id,
                            coordinate_id=variable_id,
                            slot_permutation=permutation,
                            internal_ids=internal_ids,
                        )
                        for variable_id in internal_ids
                    },
                    "helicity_transport": _helicity_permutation_matrix(
                        helicity_tuples, permutation
                    ),
                    "wave_key_action": {
                        "contract": (
                            "derive_exact_recoupling_on_demand_from_"
                            "complete_wave_key"
                        ),
                        "wave_key_fields": list(_JACOBI_WAVE_KEY_FIELD_ORDER),
                    },
                }
            )

    arguments = dict(
        ordered_mode=ordered_mode,
        phase_space=phase_space,
        spin_basis=spin_basis,
        slot_permutation_generators=generators,
        spin_response={"kind": "generalized"},
        particle_identity_authority=particle_identity_authority,
        particle_kinematics={
            "parent": copy.deepcopy(dict(parent)),
            "daughters": [copy.deepcopy(dict(particle)) for particle in daughters],
            "jacobi_momentum_definitions": (
                _left_associated_momentum_definitions(
                    parent=parent,
                    daughters=coupled_daughters,
                    internal_variables=internal_variables,
                    jacobi_momenta=phase_space["jacobi_momenta"],
                )
            ),
            "jacobi_coupling_order": coupling_order,
        },
        measurement_declaration={
            "parent_density": copy.deepcopy(dict(parent_density)),
            "daughter_spin_roles": [
                copy.deepcopy(dict(role)) for role in daughter_spin_roles
            ],
        },
    )
    handoff = _build_transient_handoff(**arguments)
    # Every inner Jacobi cluster (identical particles, then the other mesons) is kept in
    # relative S-wave; only the outermost coupling carries orbital momentum: a finite basis.
    return _s_wave_handoff(handoff, arguments)


def _add_ast(*arguments: Mapping[str, object]) -> dict[str, object]:
    return {"op": "add", "args": [copy.deepcopy(dict(item)) for item in arguments]}


def _mul_ast(*arguments: Mapping[str, object]) -> dict[str, object]:
    return {"op": "mul", "args": [copy.deepcopy(dict(item)) for item in arguments]}


def _neg_ast(argument: Mapping[str, object]) -> dict[str, object]:
    return {"op": "neg", "arg": copy.deepcopy(dict(argument))}


def _sqrt_ast(argument: Mapping[str, object]) -> dict[str, object]:
    return {"op": "sqrt", "arg": copy.deepcopy(dict(argument))}


def _pow_ast(
    base: Mapping[str, object], numerator: int, denominator: int = 1
) -> dict[str, object]:
    return {
        "op": "pow",
        "base": copy.deepcopy(dict(base)),
        "exponent": _rat(numerator, denominator),
    }


def _kallen_ast(
    x: Mapping[str, object],
    y: Mapping[str, object],
    z: Mapping[str, object],
) -> dict[str, object]:
    return _add_ast(
        _pow_ast(x, 2),
        _pow_ast(y, 2),
        _pow_ast(z, 2),
        _neg_ast(_mul_ast(_rat(2), x, y)),
        _neg_ast(_mul_ast(_rat(2), x, z)),
        _neg_ast(_mul_ast(_rat(2), y, z)),
    )


def _jacobi_momentum_definition(
    upper_mass_squared: Mapping[str, object],
    lower_mass_squared: Mapping[str, object],
    daughter_mass_squared: Mapping[str, object],
) -> dict[str, object]:
    return _mul_ast(
        _rat(1, 2),
        _sqrt_ast(
            _kallen_ast(
                upper_mass_squared,
                lower_mass_squared,
                daughter_mass_squared,
            )
        ),
        _pow_ast(upper_mass_squared, -1, 2),
    )


def _left_associated_momentum_definitions(
    *,
    parent: Mapping[str, object],
    daughters: Sequence[Mapping[str, object]],
    internal_variables: Sequence[Mapping[str, object]],
    jacobi_momenta: Sequence[str],
) -> list[dict[str, object]]:
    daughter_count = len(daughters)
    if len(jacobi_momenta) != daughter_count - 1:
        raise _Module8SpinKinematicsError(
            "Jacobi momentum count does not match the daughter count"
        )
    cluster_variables = [
        value
        for value in internal_variables
        if value["kind"] == "cluster_mass_squared"
    ]
    if len(cluster_variables) != max(0, daughter_count - 2):
        raise _Module8SpinKinematicsError(
            "the ordered left-associated chart requires n-2 "
            "cluster_mass_squared variables"
        )
    parent_mass = _symbol(str(parent["mass_symbol"]))
    daughter_masses = [
        _symbol(str(particle["mass_symbol"])) for particle in daughters
    ]
    cluster_mass_squared = [
        _symbol(str(variable["id"])) for variable in cluster_variables
    ]
    allowed_symbols = {
        str(parent["mass_symbol"]),
        *[str(particle["mass_symbol"]) for particle in daughters],
        *[str(variable["id"]) for variable in internal_variables],
    }
    definitions = []
    for index, momentum_symbol in enumerate(jacobi_momenta):
        upper_mass_squared = (
            cluster_mass_squared[index]
            if index < daughter_count - 2
            else _pow_ast(parent_mass, 2)
        )
        lower_mass_squared = (
            _pow_ast(daughter_masses[0], 2)
            if index == 0
            else cluster_mass_squared[index - 1]
        )
        added_mass_squared = _pow_ast(daughter_masses[index + 1], 2)
        definition = _jacobi_momentum_definition(
            upper_mass_squared,
            lower_mass_squared,
            added_mass_squared,
        )
        dependencies = sorted(
            _validate_ast(
                definition,
                allowed_symbols=allowed_symbols,
                context=f"jacobi_momentum_definition.{momentum_symbol}",
            )
        )
        definitions.append(
            {
                "symbol": str(momentum_symbol),
                "definition": definition,
                "dependencies": dependencies,
            }
        )
    return definitions


_SPECTROSCOPIC_LETTERS = (
    "S",
    "P",
    "D",
    "F",
    "G",
    "H",
    "I",
    "K",
    "L",
    "M",
    "N",
    "O",
    "Q",
    "R",
    "T",
    "U",
    "V",
    "W",
    "X",
    "Y",
    "Z",
)


def _angular_momentum_tex(twice_value: int) -> str:
    if twice_value % 2 == 0:
        return str(twice_value // 2)
    return rf"\frac{{{twice_value}}}{{2}}"


def _spectroscopic_letter(orbital_l: int) -> str:
    if orbital_l < len(_SPECTROSCOPIC_LETTERS):
        return _SPECTROSCOPIC_LETTERS[orbital_l]
    return rf"L_{{{orbital_l}}}"


def _jacobi_wave_symbol(wave_key: Mapping[str, object]) -> str:
    orbital_path = [int(value) for value in wave_key["orbital_coupling_path"]]
    spin_path = [
        int(value) for value in wave_key["spin_coupling_path_twice"]
    ]
    final_l = orbital_path[-1]
    final_s_twice = spin_path[-1]
    ell_text = ",".join(str(value) for value in wave_key["orbital_ells"])
    orbital_path_text = ",".join(str(value) for value in orbital_path)
    spin_path_text = ",".join(str(value) for value in spin_path)
    return (
        rf"{{}}^{{{final_s_twice + 1}}}"
        rf"{_spectroscopic_letter(final_l)}_"
        rf"{{{_angular_momentum_tex(int(wave_key['total_J_twice']))}}}"
        rf"\,[\boldsymbol{{\ell}}=({ell_text}),"
        rf"\boldsymbol{{L}}=({orbital_path_text}),"
        rf"2\boldsymbol{{S}}=({spin_path_text}),"
        rf"\mu={int(wave_key['multiplicity'])}]"
    )


_S_WAVE_RULE = "inner_jacobi_s_wave"


def _s_wave_keys(spin_basis: Mapping[str, object], group_size: int) -> list[dict[str, object]]:
    """Legal keys with every Jacobi link inside the first cluster of group_size daughters in S-wave."""

    generator = spin_basis["wave_generator"]
    total = int(generator["total_J_twice"])
    spins = [int(value) for value in generator["daughter_spins_twice"]]
    links = len(spins) - 1
    spin_paths = [[spins[0]]]
    for spin in spins[1:]:
        spin_paths = [path + [coupled] for path in spin_paths
                      for coupled in range(abs(path[-1] - spin), path[-1] + spin + 1, 2)]
    keys = []
    for path in spin_paths:
        final_spin = path[-1]
        outer = range(abs(total - final_spin) // 2, (total + final_spin) // 2 + 1) if links >= group_size else (0,)
        for orbital in outer:
            ells = [0] * (group_size - 1) + ([orbital] if links >= group_size else [])
            if not abs(2 * ells[-1] - final_spin) <= total <= 2 * ells[-1] + final_spin:
                continue
            key = dict(
                _validate_wave_key(
                    {
                        "kind": "jacobi_ls",
                        "total_J_twice": total,
                        "jacobi_tree_id": generator["jacobi_tree_id"],
                        "orbital_ells": ells,
                        "orbital_coupling_path": [0] * (links - 2) + [ells[-1]],
                        "spin_coupling_path_twice": path[1:],
                        "multiplicity": 0,
                        "permutation_sector": generator["source_permutation_sector"],
                    },
                    daughter_count=len(spins),
                    context="inner_jacobi_s_wave.wave_key",
                )
            )
            keys.append(key)
    return keys


def _racah_six_j_twice(a: int, b: int, c: int, d: int, e: int, f: int) -> tuple[Fraction, Fraction]:
    """Exact {a b c; d e f} from twice-spins as (Q, R) with value Q*sqrt(R) (Racah formula)."""

    def delta(x: int, y: int, z: int) -> Fraction:
        return Fraction(
            math.factorial((x + y - z) // 2) * math.factorial((x - y + z) // 2) * math.factorial((-x + y + z) // 2),
            math.factorial((x + y + z) // 2 + 1),
        )

    radicand = delta(a, b, c) * delta(a, e, f) * delta(d, b, f) * delta(d, e, c)
    lower = max(a + b + c, a + e + f, d + b + f, d + e + c) // 2
    upper = min(a + b + d + e, b + c + e + f, c + a + f + d) // 2
    total = Fraction(0)
    for t_value in range(lower, upper + 1):
        total += Fraction(
            (-1) ** t_value * math.factorial(t_value + 1),
            math.factorial(t_value - (a + b + c) // 2) * math.factorial(t_value - (a + e + f) // 2)
            * math.factorial(t_value - (d + b + f) // 2) * math.factorial(t_value - (d + e + c) // 2)
            * math.factorial((a + b + d + e) // 2 - t_value) * math.factorial((b + c + e + f) // 2 - t_value)
            * math.factorial((c + a + f + d) // 2 - t_value),
        )
    return total, radicand


def _identical_swap_coefficient(cluster: int, spin: int, before: int, after: int, coupled: int) -> dict[str, object]:
    """<((A b)S' c)J | ((A c)S b)J> for identical b, c of twice-spin `spin` (S = before, S' = after)."""

    if not (abs(cluster - spin) <= after <= cluster + spin and abs(after - spin) <= coupled <= after + spin):
        return _rat(0)
    six_j, radicand = _racah_six_j_twice(spin, cluster, after, spin, coupled, before)
    if six_j == 0:
        return _rat(0)
    sign = -1 if ((2 * spin + before + after) // 2) % 2 else 1
    radicand *= (before + 1) * (after + 1)
    roots = [math.isqrt(radicand.numerator), math.isqrt(radicand.denominator)]
    if roots[0] ** 2 == radicand.numerator and roots[1] ** 2 == radicand.denominator:
        value = sign * six_j * Fraction(roots[0], roots[1])
        return _rat(value.numerator, value.denominator)
    value = sign * six_j
    return _mul_ast(_rat(value.numerator, value.denominator),
                    _sqrt_ast(_rat(radicand.numerator, radicand.denominator)))


def _s_wave_exchange_matrix(
    keys: Sequence[Mapping[str, object]],
    spins: Sequence[int],
    position: int,
) -> list[list[dict[str, object]]]:
    """Exchange of identical coupling positions (position, position+1) on S-wave links: spin recoupling only."""

    matrix = [[_rat(0) for _ in keys] for _ in keys]
    for row, source in enumerate(keys):
        path = [spins[0], *(int(value) for value in source["spin_coupling_path_twice"])]
        for column, target in enumerate(keys):
            other = [spins[0], *(int(value) for value in target["spin_coupling_path_twice"])]
            if any(path[k] != other[k] for k in range(len(path)) if k != position) or (
                target["orbital_ells"] != source["orbital_ells"]
            ):
                continue
            matrix[row][column] = _identical_swap_coefficient(
                path[position - 1], spins[position], path[position], other[position], path[position + 1]
            )
    return matrix


def _s_wave_handoff(
    lazy_handoff: Mapping[str, object], arguments: Mapping[str, object]
) -> dict[str, object]:
    """Seal the finite multibody basis: every inner Jacobi link in S-wave, every outer coupling kept.

    The outer link is S-wave as well when the last daughter has an identical partner.  Identical-slot
    exchanges then act on S-wave links only, as exact spin recouplings (6j), so the basis is closed.
    """

    lazy_basis = lazy_handoff["spin_basis"]
    spins = [int(value) for value in lazy_basis["wave_generator"]["daughter_spins_twice"]]
    daughter_count = len(spins)
    authority = lazy_handoff["slot_permutation_authority"]["generators"]
    last = arguments["particle_kinematics"]["jacobi_coupling_order"][-1]
    # Identical partners stay in relative S-wave, so the outer link is S-wave too when the last daughter has one.
    last_identical = any(int(generator["slot_permutation"][last]) != last for generator in authority)
    keys = _s_wave_keys(lazy_basis, daughter_count if last_identical else daughter_count - 1)
    lazy_fingerprint = sha256(_canonical_json(lazy_handoff).encode("utf-8")).hexdigest()
    waves, records = [], []
    for key in keys:
        record = _build_materialized_jacobi_wave_record(lazy_handoff, key, lazy_fingerprint)
        records.append(record)
        waves.append({
            "wave_key": record["wave_key"],
            "wave_symbol": record["wave_symbol"],
            "reduced_amplitude": {"arguments": list(record["reduced_amplitude"]["arguments"])},
            "barrier_factor": copy.deepcopy(record["barrier_factor"]),
            "spin_angular_kernel": copy.deepcopy(record["spin_angular_kernel"]),
        })
    generators = []
    for generator in authority:
        rows = [next(row for row in record["permutation_recoupling"]["generators"]
                     if row["generator_id"] == generator["generator_id"]) for record in records]
        if all(row["wave_key_action"]["kind"] == "diagonal_exact" for row in rows):
            matrix = [[_rat(0) for _ in waves] for _ in waves]
            for index, row in enumerate(rows):
                matrix[index][index] = copy.deepcopy(row["wave_key_action"]["diagonal_phase_ast"])
        else:
            # Identical slots are adjacent in the coupling order, and every link they touch is S-wave.
            moved = [k for k, target in enumerate(rows[0]["coupling_order_permutation"]) if int(target) != k]
            if len(moved) != 2 or moved[1] != moved[0] + 1 or any(
                int(key["orbital_ells"][k]) for key in keys for k in (moved[0] - 1, moved[0])
            ):
                raise _Module8SpinKinematicsError(
                    "needs_rule_update: this chart's identical-slot exchange leaves the S-wave basis"
                )
            matrix = _s_wave_exchange_matrix(keys, spins, moved[0])
        finite = {key: copy.deepcopy(value) for key, value in generator.items() if key != "wave_key_action"}
        finite["wave_matrix"] = matrix
        generators.append(finite)
    standard = (  # a spin-1/2 daughter recoiling against a spinless S-wave cluster
        int(lazy_basis["wave_generator"]["total_J_twice"]) == 1
        and spins == [0] * (len(spins) - 1) + [1]
        and [(int(w["wave_key"]["orbital_ells"][-1]), int(w["wave_key"]["spin_coupling_path_twice"][-1]))
             for w in waves] == [(0, 1), (1, 1)]
    )
    return _build_transient_handoff(
        **{**arguments,
           "spin_basis": {
               "basis_id": f"{lazy_basis['basis_id']}:{_S_WAVE_RULE}",
               "parent_projection_order": list(lazy_basis["parent_projection_order"]),
               "helicity_row_order": list(lazy_basis["helicity_row_order"]),
               "waves": waves,
               "wave_selection": _S_WAVE_RULE,
           },
           "slot_permutation_generators": generators,
           "spin_response": ({"kind": "standard_lee_yang", "wave_indices": [0, 1]} if standard
                             else {"kind": "generalized"})},
    )


def _wave_key_belongs_to_generator(
    wave_key: Mapping[str, object],
    wave_generator: Mapping[str, object],
) -> None:
    if int(wave_key["total_J_twice"]) != int(
        wave_generator["total_J_twice"]
    ):
        raise _Module8SpinKinematicsError(
            "wave_key.total_J_twice does not match the lazy generator"
        )
    if wave_key["jacobi_tree_id"] != wave_generator["jacobi_tree_id"]:
        raise _Module8SpinKinematicsError(
            "wave_key.jacobi_tree_id does not match the lazy generator"
        )
    if (
        wave_key["permutation_sector"]
        != wave_generator["source_permutation_sector"]
    ):
        raise _Module8SpinKinematicsError(
            "materialization requires a source-sector wave key"
        )
    if int(wave_key["multiplicity"]) != 0:
        raise _Module8SpinKinematicsError(
            "the complete coupling path already fixes multiplicity; "
            "wave_key.multiplicity must be zero"
        )
    orbital_ells = tuple(int(value) for value in wave_key["orbital_ells"])
    orbital_path = tuple(
        int(value) for value in wave_key["orbital_coupling_path"]
    )
    if orbital_path not in set(_orbital_coupling_paths(orbital_ells)):
        raise _Module8SpinKinematicsError(
            "wave_key.orbital_coupling_path violates a triangle rule"
        )
    daughter_spins = [
        int(value) for value in wave_generator["daughter_spins_twice"]
    ]
    spin_path = tuple(
        int(value) for value in wave_key["spin_coupling_path_twice"]
    )
    if spin_path not in set(_spin_coupling_paths_twice(daughter_spins)):
        raise _Module8SpinKinematicsError(
            "wave_key.spin_coupling_path_twice violates a triangle rule"
        )
    final_l_twice = 2 * orbital_path[-1]
    final_s_twice = spin_path[-1]
    total_j_twice = int(wave_key["total_J_twice"])
    if total_j_twice not in range(
        abs(final_l_twice - final_s_twice),
        final_l_twice + final_s_twice + 1,
        2,
    ):
        raise _Module8SpinKinematicsError(
            "wave_key final L and S do not couple to the declared total J"
        )


def _materialized_parity_class(
    wave_key: Mapping[str, object],
    particle_kinematics: object | None,
) -> dict[str, object]:
    orbital_sum = sum(int(value) for value in wave_key["orbital_ells"])
    orbital_sign = -1 if orbital_sum % 2 else 1
    if particle_kinematics is None:
        return {
            "orbital_sum": orbital_sum,
            "orbital_parity_sign": orbital_sign,
            "orbital_class": "odd_sum_ell" if orbital_sign < 0 else "even_sum_ell",
            "final_intrinsic_product": None,
            "final_parity_sign": None,
            "parent_intrinsic_parity": None,
            "weak_parity_class": "undeclared_input_blocker",
        }
    record = _require_mapping(particle_kinematics, "particle_kinematics")
    parent = _require_mapping(record["parent"], "particle_kinematics.parent")
    daughters = _require_list(
        record["daughters"], "particle_kinematics.daughters"
    )
    intrinsic_product = 1
    for daughter in daughters:
        intrinsic_product *= int(
            _require_mapping(daughter, "particle_kinematics.daughter")[
                "intrinsic_parity"
            ]
        )
    final_sign = intrinsic_product * orbital_sign
    parent_sign = int(parent["intrinsic_parity"])
    return {
        "orbital_sum": orbital_sum,
        "orbital_parity_sign": orbital_sign,
        "orbital_class": "odd_sum_ell" if orbital_sign < 0 else "even_sum_ell",
        "final_intrinsic_product": intrinsic_product,
        "final_parity_sign": final_sign,
        "parent_intrinsic_parity": parent_sign,
        "weak_parity_class": (
            "parity_conserving"
            if parent_sign == final_sign
            else "parity_violating"
        ),
    }


def _materialized_kinematic_dependencies(
    handoff: Mapping[str, object],
    wave_generator: Mapping[str, object],
) -> dict[str, object]:
    phase_space = _require_mapping(handoff["phase_space"], "phase_space")
    internal_variables = [
        _require_mapping(value, "phase_space.internal_variable")
        for value in _require_list(
            phase_space["internal_variables"], "phase_space.internal_variables"
        )
    ]
    internal_ids = [str(value["id"]) for value in internal_variables]
    overall_orientation = [
        str(value)
        for value in _require_list(
            phase_space["overall_orientation"], "phase_space.overall_orientation"
        )
    ]
    reduced_arguments = [
        str(value)
        for value in _require_list(
            wave_generator["reduced_amplitude_arguments"],
            "wave_generator.reduced_amplitude_arguments",
        )
    ]
    particle_kinematics = handoff.get("particle_kinematics")
    if not isinstance(particle_kinematics, Mapping):
        return {
            "reduced_amplitude_arguments": reduced_arguments,
            "overall_orientation": overall_orientation,
            "internal_coordinates": internal_ids,
            "mass_symbol_order": [],
            "jacobi_momentum_definitions": [],
            "kinematic_definition_status": "undeclared_input_blocker",
            "physical_slot_order": [],
            "jacobi_coupling_order": [],
        }

    parent = _require_mapping(
        particle_kinematics["parent"], "particle_kinematics.parent"
    )
    daughters = [
        _require_mapping(value, "particle_kinematics.daughter")
        for value in _require_list(
            particle_kinematics["daughters"], "particle_kinematics.daughters"
        )
    ]
    daughter_count = len(daughters)
    coupling_order = [
        int(value)
        for value in particle_kinematics.get(
            "jacobi_coupling_order",
            wave_generator.get(
                "coupling_order", list(range(daughter_count))
            ),
        )
    ]
    coupled_daughters = [daughters[index] for index in coupling_order]
    jacobi_momenta = [
        str(value)
        for value in _require_list(
            phase_space["jacobi_momenta"], "phase_space.jacobi_momenta"
        )
    ]
    definitions = _left_associated_momentum_definitions(
        parent=parent,
        daughters=coupled_daughters,
        internal_variables=internal_variables,
        jacobi_momenta=jacobi_momenta,
    )
    return {
        "reduced_amplitude_arguments": reduced_arguments,
        "overall_orientation": overall_orientation,
        "internal_coordinates": internal_ids,
        "mass_symbol_order": [
            str(parent["mass_symbol"]),
            *[str(particle["mass_symbol"]) for particle in coupled_daughters],
        ],
        "jacobi_momentum_definitions": definitions,
        "kinematic_definition_status": "complete",
        "physical_slot_order": list(range(daughter_count)),
        "jacobi_coupling_order": coupling_order,
    }


def _is_first_pair_swap(slot_permutation: Sequence[int]) -> bool:
    return (
        len(slot_permutation) >= 2
        and list(slot_permutation[:2]) == [1, 0]
        and list(slot_permutation[2:]) == list(range(2, len(slot_permutation)))
    )


def _materialized_permutation_recoupling(
    handoff: Mapping[str, object],
    wave_key: Mapping[str, object],
    wave_id: str,
) -> dict[str, object]:
    representation = _require_mapping(
        handoff["slot_permutation_authority"],
        "slot_permutation_authority",
    )
    wave_generator = _require_mapping(
        _require_mapping(handoff["spin_basis"], "spin_basis")["wave_generator"],
        "spin_basis.wave_generator",
    )
    daughter_spins = [
        int(value) for value in wave_generator["daughter_spins_twice"]
    ]
    coupling_order = [
        int(value)
        for value in wave_generator.get(
            "coupling_order", list(range(len(daughter_spins)))
        )
    ]
    coupling_position = {
        physical_slot: position
        for position, physical_slot in enumerate(coupling_order)
    }
    generators = []
    for raw_generator in _require_list(
        representation["generators"], "slot_permutation_authority.generators"
    ):
        generator = _require_mapping(
            raw_generator, "slot_permutation_authority.generator"
        )
        permutation = [int(value) for value in generator["slot_permutation"]]
        induced_coupling_permutation = [
            coupling_position[permutation[physical_slot]]
            for physical_slot in coupling_order
        ]
        if _is_first_pair_swap(induced_coupling_permutation):
            exponent = int(wave_key["orbital_ells"][0]) + (
                daughter_spins[0]
                + daughter_spins[1]
                - int(wave_key["spin_coupling_path_twice"][0])
            ) // 2
            wave_key_action = {
                "kind": "diagonal_exact",
                "source_wave_key": copy.deepcopy(dict(wave_key)),
                "target_wave_key": copy.deepcopy(dict(wave_key)),
                "target_wave_family": "same_lazy_generated_basis",
                "diagonal_phase_ast": _rat(
                    -1 if exponent % 2 else 1
                ),
                "kernel_pullback": None,
            }
        else:
            wave_key_action = {
                "kind": "exact_complete_kernel_pullback",
                "source_wave_key": copy.deepcopy(dict(wave_key)),
                "target_wave_key": None,
                "target_wave_family": (
                    "no_finite_same_tree_recoupling_claim"
                ),
                "diagonal_phase_ast": None,
                "kernel_pullback": {
                    "kind": "complete_kernel_pullback",
                    "source_wave_id": wave_id,
                    "physical_slot_permutation": permutation,
                    "coupling_order_permutation": (
                        induced_coupling_permutation
                    ),
                    "internal_variable_action": copy.deepcopy(
                        generator["internal_variable_action"]
                    ),
                    "helicity_transport": copy.deepcopy(
                        generator["helicity_transport"]
                    ),
                    "spin_frame_slot_action": {
                        str(slot): int(target)
                        for slot, target in enumerate(permutation)
                    },
                    "momentum_action": {
                        "kind": "substitute_complete_internal_chart",
                        "coordinate_ids": sorted(
                            str(value)
                            for value in _require_mapping(
                                generator["internal_variable_action"],
                                "internal_variable_action",
                            )
                        ),
                    },
                    "statistics_sign": int(
                        generator["statistics_sign"]
                    ),
                    "evaluation_order": [
                        "pull_back_internal_coordinates_and_momenta",
                        "permute_all_physical_slots",
                        "transport_each_daughter_spin_frame",
                        "apply_full_helicity_transport",
                        "apply_statistics_sign",
                    ],
                },
            }
        generators.append(
            {
                "generator_id": str(generator["generator_id"]),
                "order": int(generator["order"]),
                "slot_permutation": permutation,
                "coupling_order_permutation": induced_coupling_permutation,
                "statistics_sign": int(generator["statistics_sign"]),
                "internal_variable_action": copy.deepcopy(
                    generator["internal_variable_action"]
                ),
                "helicity_transport": copy.deepcopy(
                    generator["helicity_transport"]
                ),
                "wave_key_action": wave_key_action,
            }
        )
    return {"generators": generators}


def _ast_product(
    factors: Sequence[Mapping[str, object]],
) -> dict[str, object]:
    if not factors:
        return _rat(1)
    if len(factors) == 1:
        return copy.deepcopy(dict(factors[0]))
    return {
        "op": "mul",
        "args": [copy.deepcopy(dict(factor)) for factor in factors],
    }


def _ast_sum(terms: Sequence[Mapping[str, object]]) -> dict[str, object]:
    if not terms:
        return _rat(0)
    if len(terms) == 1:
        return copy.deepcopy(dict(terms[0]))
    return {
        "op": "add",
        "args": [copy.deepcopy(dict(term)) for term in terms],
    }


def _jacobi_direction_angles(
    internal_variables: Sequence[Mapping[str, object]],
    jacobi_count: int,
) -> list[tuple[dict[str, object], dict[str, object]]]:
    angular_ids = [
        str(variable["id"])
        for variable in internal_variables
        if "angle" in str(variable["kind"]).lower()
    ]
    required_angles = max(0, 2 * jacobi_count - 3)
    if len(angular_ids) != required_angles:
        raise _Module8SpinKinematicsError(
            "the declared body-frame chart must provide exactly "
            f"{required_angles} angular coordinates for {jacobi_count} "
            "Jacobi directions"
        )
    directions: list[tuple[dict[str, object], dict[str, object]]] = [
        (_rat(0), _rat(0))
    ]
    if jacobi_count >= 2:
        directions.append((_symbol(angular_ids[0]), _rat(0)))
    cursor = 1
    for _ in range(2, jacobi_count):
        directions.append(
            (
                _symbol(angular_ids[cursor]),
                _symbol(angular_ids[cursor + 1]),
            )
        )
        cursor += 2
    return directions


def _physical_spins_from_generator(
    wave_generator: Mapping[str, object],
    daughter_count: int,
) -> tuple[list[int], list[int]]:
    coupling_order = [
        int(value)
        for value in wave_generator.get(
            "coupling_order", list(range(daughter_count))
        )
    ]
    coupled_spins = [
        int(value) for value in wave_generator["daughter_spins_twice"]
    ]
    physical_spins = [0 for _ in range(daughter_count)]
    for coupling_position, physical_slot in enumerate(coupling_order):
        physical_spins[physical_slot] = coupled_spins[coupling_position]
    return physical_spins, coupling_order


def _spin_frame_angles(
    *,
    physical_spins_twice: Sequence[int],
    allowed_symbols: set[str],
) -> list[tuple[dict[str, object], dict[str, object], dict[str, object]]]:
    rotations = []
    for slot, spin_twice in enumerate(physical_spins_twice):
        if spin_twice == 0:
            rotations.append((_rat(0), _rat(0), _rat(0)))
            continue
        names = tuple(
            f"spin_frame_{component}_{slot + 1}"
            for component in ("alpha", "beta", "gamma")
        )
        if not set(names).issubset(allowed_symbols):
            raise _Module8SpinKinematicsError(
                "a spinful direct-multibody daughter requires declared "
                f"spin-frame Euler symbols for physical slot {slot}"
            )
        rotations.append(tuple(_symbol(name) for name in names))
    return rotations


def _orbital_projection_terms(
    *,
    orbital_ells: Sequence[int],
    orbital_path: Sequence[int],
    directions: Sequence[tuple[dict[str, object], dict[str, object]]],
) -> list[tuple[int, list[dict[str, object]]]]:
    terms: list[tuple[int, list[dict[str, object]]]] = []
    projection_domains = [
        range(-ell, ell + 1) for ell in orbital_ells
    ]
    for projections in product(*projection_domains):
        factors: list[dict[str, object]] = [
            {
                "op": "spherical_harmonic",
                "ell": int(ell),
                "m": int(projection),
                "theta": copy.deepcopy(directions[index][0]),
                "phi": copy.deepcopy(directions[index][1]),
            }
            for index, (ell, projection) in enumerate(
                zip(orbital_ells, projections)
            )
        ]
        current_l = int(orbital_ells[0])
        current_m = int(projections[0])
        allowed = True
        for index, next_l in enumerate(orbital_ells[1:]):
            target_l = int(orbital_path[index])
            next_m = int(projections[index + 1])
            target_m = current_m + next_m
            if abs(target_m) > target_l:
                allowed = False
                break
            factors.append(
                {
                    "op": "clebsch_gordan",
                    "j1_twice": 2 * current_l,
                    "m1_twice": 2 * current_m,
                    "j2_twice": 2 * int(next_l),
                    "m2_twice": 2 * next_m,
                    "j_twice": 2 * target_l,
                    "m_twice": 2 * target_m,
                }
            )
            current_l = target_l
            current_m = target_m
        if allowed:
            terms.append((current_m, factors))
    return terms


def _spin_projection_terms(
    *,
    daughter_spins_twice: Sequence[int],
    spin_path_twice: Sequence[int],
) -> list[tuple[int, tuple[int, ...], list[dict[str, object]]]]:
    terms: list[
        tuple[int, tuple[int, ...], list[dict[str, object]]]
    ] = []
    projection_domains = [
        range(-spin_twice, spin_twice + 1, 2)
        for spin_twice in daughter_spins_twice
    ]
    for raw_projections in product(*projection_domains):
        projections = tuple(int(value) for value in raw_projections)
        factors: list[dict[str, object]] = []
        current_spin_twice = int(daughter_spins_twice[0])
        current_projection_twice = projections[0]
        allowed = True
        for index, next_spin_twice in enumerate(
            daughter_spins_twice[1:]
        ):
            target_spin_twice = int(spin_path_twice[index])
            next_projection_twice = projections[index + 1]
            target_projection_twice = (
                current_projection_twice + next_projection_twice
            )
            if abs(target_projection_twice) > target_spin_twice:
                allowed = False
                break
            factors.append(
                {
                    "op": "clebsch_gordan",
                    "j1_twice": current_spin_twice,
                    "m1_twice": current_projection_twice,
                    "j2_twice": int(next_spin_twice),
                    "m2_twice": next_projection_twice,
                    "j_twice": target_spin_twice,
                    "m_twice": target_projection_twice,
                }
            )
            current_spin_twice = target_spin_twice
            current_projection_twice = target_projection_twice
        if allowed:
            terms.append(
                (current_projection_twice, projections, factors)
            )
    return terms


def _expanded_jacobi_kernel(
    *,
    wave_generator: Mapping[str, object],
    wave_key: Mapping[str, object],
    allowed_symbols: set[str],
    internal_variables: Sequence[Mapping[str, object]],
    overall_orientation: Sequence[str],
    parent_projection_order: Sequence[str],
    helicity_row_order: Sequence[str],
) -> dict[str, object]:
    daughter_count = len(wave_generator["daughter_spins_twice"])
    physical_spins, coupling_order = _physical_spins_from_generator(
        wave_generator, daughter_count
    )
    coupled_spins = [
        int(value) for value in wave_generator["daughter_spins_twice"]
    ]
    helicity_tuples = _helicity_tuples(physical_spins)
    if len(helicity_tuples) != len(helicity_row_order):
        raise _Module8SpinKinematicsError(
            "helicity_row_order does not span the declared daughter spins"
        )
    total_j_twice = int(wave_key["total_J_twice"])
    parent_projections = list(
        range(-total_j_twice, total_j_twice + 1, 2)
    )
    if len(parent_projections) != len(parent_projection_order):
        raise _Module8SpinKinematicsError(
            "parent_projection_order does not span the parent spin"
        )
    orbital_ells = [int(value) for value in wave_key["orbital_ells"]]
    orbital_path = [
        int(value) for value in wave_key["orbital_coupling_path"]
    ]
    spin_path = [
        int(value) for value in wave_key["spin_coupling_path_twice"]
    ]
    directions = _jacobi_direction_angles(
        internal_variables, len(orbital_ells)
    )
    spin_frame_angles = _spin_frame_angles(
        physical_spins_twice=physical_spins,
        allowed_symbols=allowed_symbols,
    )
    orbital_terms = _orbital_projection_terms(
        orbital_ells=orbital_ells,
        orbital_path=orbital_path,
        directions=directions,
    )
    spin_terms = _spin_projection_terms(
        daughter_spins_twice=coupled_spins,
        spin_path_twice=spin_path,
    )
    final_l = orbital_path[-1]
    final_s_twice = spin_path[-1]
    orientation_nodes = [_symbol(value) for value in overall_orientation]
    kernel_entries = []
    for parent_projection_twice in parent_projections:
        row = []
        for helicity_tuple in helicity_tuples:
            expanded_terms: list[dict[str, object]] = []
            for orbital_projection, orbital_factors in orbital_terms:
                for (
                    spin_projection_twice,
                    coupled_spin_projections,
                    spin_factors,
                ) in spin_terms:
                    body_projection_twice = (
                        2 * orbital_projection + spin_projection_twice
                    )
                    if abs(body_projection_twice) > total_j_twice:
                        continue
                    factors = [
                        *orbital_factors,
                        *spin_factors,
                        {
                            "op": "clebsch_gordan",
                            "j1_twice": 2 * final_l,
                            "m1_twice": 2 * orbital_projection,
                            "j2_twice": final_s_twice,
                            "m2_twice": spin_projection_twice,
                            "j_twice": total_j_twice,
                            "m_twice": body_projection_twice,
                        },
                    ]
                    for coupling_position, physical_slot in enumerate(
                        coupling_order
                    ):
                        alpha, beta, gamma = spin_frame_angles[physical_slot]
                        factors.append(
                            {
                                "op": "helicity_transport",
                                "spin_twice": coupled_spins[
                                    coupling_position
                                ],
                                "row_twice": coupled_spin_projections[
                                    coupling_position
                                ],
                                "column_twice": int(
                                    helicity_tuple[physical_slot]
                                ),
                                "alpha": copy.deepcopy(alpha),
                                "beta": copy.deepcopy(beta),
                                "gamma": copy.deepcopy(gamma),
                            }
                        )
                    factors.append(
                        {
                            "op": "conj",
                            "arg": {
                                "op": "wigner_D",
                                "j_twice": total_j_twice,
                                "m_twice": parent_projection_twice,
                                "mp_twice": body_projection_twice,
                                "alpha": copy.deepcopy(
                                    orientation_nodes[0]
                                ),
                                "beta": copy.deepcopy(
                                    orientation_nodes[1]
                                ),
                                "gamma": copy.deepcopy(
                                    orientation_nodes[2]
                                ),
                            },
                        }
                    )
                    expanded_terms.append(_ast_product(factors))
            row.append(_ast_sum(expanded_terms))
        kernel_entries.append(row)
    return {
        "shape": [
            len(parent_projection_order),
            len(helicity_row_order),
        ],
        "entries": kernel_entries,
    }


def run_module8(spin_input: Mapping[str, object]) -> _Module8Run:
    """Derive one spin/kinematics basis and return an opaque live-run handle."""

    handoff = _derive_spin_handoff_from_input(spin_input)
    handoff_fingerprint = sha256(
        _canonical_json(handoff).encode("utf-8")
    ).hexdigest()
    request = _request_observable_definitions(handoff, handoff_fingerprint)
    module8_run = _Module8Run()
    _ACTIVE_MODULE8_RUNS[module8_run] = (handoff, handoff_fingerprint)
    _MODULE8_OBSERVABLE_REQUESTS[module8_run] = request
    return module8_run


def query_module8(module8_run: object) -> dict[str, object]:
    """Read the complete machine result from one live run.

    The returned mapping is a detached copy.  It cannot be replayed as input
    or used in place of the opaque run handle, so this read surface does not
    create a persistent handoff or compatibility path.
    """

    handoff, handoff_fingerprint = _module8_handoff_same_run(module8_run)
    return {
        "schema": _MACHINE_RESULT_SCHEMA,
        "retention": _HANDOFF_RETENTION,
        "status": "machine_complete",
        "handoff_fingerprint": handoff_fingerprint,
        "machine_complete": copy.deepcopy(handoff),
    }


def _module8_handoff_same_run(
    module8_run: object,
) -> tuple[dict[str, object], str]:
    """Return Module 8 state and its fingerprint for the live handle issued this run."""

    try:
        return _ACTIVE_MODULE8_RUNS[module8_run]
    except (KeyError, TypeError) as exc:
        raise _Module8SpinKinematicsError(
            "Module 8 runtime handle is unknown or no longer live"
        ) from exc


def _materialization_context_from_validated_handoff(
    handoff: Mapping[str, object],
) -> dict[str, object]:
    """Extract immutable generation data without replaying handoff validation."""

    mode = _require_mapping(handoff["ordered_mode"], "ordered_mode")
    daughter_ids = _require_list(
        mode["daughter_ids"], "ordered_mode.daughter_ids"
    )
    spin_basis = _require_mapping(handoff["spin_basis"], "spin_basis")
    phase_space = _require_mapping(handoff["phase_space"], "phase_space")
    internal_variables = [
        _require_mapping(value, "phase_space.internal_variable")
        for value in _require_list(
            phase_space["internal_variables"],
            "phase_space.internal_variables",
        )
    ]
    internal_ids = [str(value["id"]) for value in internal_variables]
    overall_orientation = [
        str(value)
        for value in _require_list(
            phase_space["overall_orientation"],
            "phase_space.overall_orientation",
        )
    ]
    kinematic_symbols = [
        str(value)
        for value in _require_list(
            phase_space["kinematic_symbols"],
            "phase_space.kinematic_symbols",
        )
    ]
    jacobi_momenta = [
        str(value)
        for value in _require_list(
            phase_space["jacobi_momenta"],
            "phase_space.jacobi_momenta",
        )
    ]
    return {
        "mode": mode,
        "daughter_count": len(daughter_ids),
        "spin_basis": spin_basis,
        "phase_space": phase_space,
        "internal_variables": internal_variables,
        "allowed_symbols": set(
            [
                *internal_ids,
                *overall_orientation,
                *kinematic_symbols,
                *jacobi_momenta,
            ]
        ),
        "overall_orientation": overall_orientation,
        "jacobi_momenta": jacobi_momenta,
    }


def _build_materialized_jacobi_wave_record(
    handoff: Mapping[str, object],
    wave_key: Mapping[str, object],
    handoff_fingerprint: str,
) -> dict[str, object]:
    context = _materialization_context_from_validated_handoff(handoff)
    spin_basis = context["spin_basis"]
    mode = context["mode"]
    daughter_count = int(context["daughter_count"])
    normalized_key = copy.deepcopy(
        dict(
            _validate_wave_key(
                wave_key,
                daughter_count=daughter_count,
                context="wave_key",
            )
        )
    )
    if normalized_key["kind"] != "jacobi_ls":
        raise _Module8SpinKinematicsError(
            "materialize_jacobi_wave requires kind='jacobi_ls'"
        )
    wave_generator = _require_mapping(
        spin_basis["wave_generator"], "spin_basis.wave_generator"
    )
    _wave_key_belongs_to_generator(normalized_key, wave_generator)

    phase_space = context["phase_space"]
    allowed_symbols = context["allowed_symbols"]
    overall_orientation = context["overall_orientation"]
    jacobi_momenta = context["jacobi_momenta"]
    basis_id = str(spin_basis["basis_id"])
    mode_id = str(mode["mode_id"])
    wave_id = _derived_wave_id(mode_id, basis_id, normalized_key)
    momentum_powers = [
        {"symbol": momentum, "power": int(ell)}
        for momentum, ell in zip(
            jacobi_momenta, normalized_key["orbital_ells"]
        )
    ]
    barrier_ast = _minimal_barrier_ast(momentum_powers)
    parent_projection_order = [
        str(value)
        for value in _require_list(
            spin_basis["parent_projection_order"],
            "spin_basis.parent_projection_order",
        )
    ]
    helicity_row_order = [
        str(value)
        for value in _require_list(
            spin_basis["helicity_row_order"], "spin_basis.helicity_row_order"
        )
    ]
    spin_angular_kernel = _expanded_jacobi_kernel(
        wave_generator=wave_generator,
        wave_key=normalized_key,
        allowed_symbols=allowed_symbols,
        internal_variables=context["internal_variables"],
        overall_orientation=overall_orientation,
        parent_projection_order=parent_projection_order,
        helicity_row_order=helicity_row_order,
    )

    dependencies = _materialized_kinematic_dependencies(handoff, wave_generator)
    coupling_order = [
        int(value)
        for value in wave_generator.get(
            "coupling_order", list(range(daughter_count))
        )
    ]
    coupling_key = copy.deepcopy(normalized_key)
    coupling_key["coupling_order"] = coupling_order
    record = {
        "schema": _MATERIALIZED_JACOBI_WAVE_SCHEMA,
        "retention": _HANDOFF_RETENTION,
        "status": "complete",
        "handoff_fingerprint": handoff_fingerprint,
        "wave_id": wave_id,
        "wave_key": normalized_key,
        "wave_symbol": _jacobi_wave_symbol(normalized_key),
        "coupling_key": coupling_key,
        "parity_class": _materialized_parity_class(
            normalized_key, handoff.get("particle_kinematics")
        ),
        "reduced_amplitude": {
            "id": f"{wave_id}:reduced",
            "arguments": copy.deepcopy(
                dependencies["reduced_amplitude_arguments"]
            ),
        },
        "barrier_factor": {
            "convention": "minimal_centrifugal_monomial",
            "momentum_powers": momentum_powers,
            "ast": barrier_ast,
        },
        "physical_amplitude": {
            "id": f"{wave_id}:physical",
            "definition": "barrier_times_reduced",
        },
        "spin_angular_kernel": spin_angular_kernel,
        "internal_dependencies": dependencies,
        "permutation_recoupling": _materialized_permutation_recoupling(
            handoff, normalized_key, wave_id
        ),
    }
    return record


def _finite_jacobi_wave_record(handoff, wave_key, handoff_fingerprint):
    """Read one sealed finite Jacobi wave without rebuilding its kernel or recoupling."""

    waves = handoff["spin_basis"]["waves"]
    wave = next((row for row in waves if row["wave_key"] == wave_key), None)
    if wave is None or wave_key.get("kind") != "jacobi_ls":
        raise _Module8SpinKinematicsError("wave_key is not a retained Jacobi wave of this run")
    phase = handoff["phase_space"]
    kinematics = handoff["particle_kinematics"]
    daughters = kinematics["daughters"]
    order = kinematics["jacobi_coupling_order"]
    return copy.deepcopy({
        "schema": _MATERIALIZED_JACOBI_WAVE_SCHEMA,
        "retention": _HANDOFF_RETENTION,
        "status": "complete",
        "handoff_fingerprint": handoff_fingerprint,
        **wave,
        "coupling_key": {**wave["wave_key"], "coupling_order": order},
        "parity_class": _materialized_parity_class(wave["wave_key"], kinematics),
        "internal_dependencies": {
            "reduced_amplitude_arguments": wave["reduced_amplitude"]["arguments"],
            "overall_orientation": phase["overall_orientation"],
            "internal_coordinates": [row["id"] for row in phase["internal_variables"]],
            "mass_symbol_order": [kinematics["parent"]["mass_symbol"],
                                  *[daughters[slot]["mass_symbol"] for slot in order]],
            "jacobi_momentum_definitions": kinematics["jacobi_momentum_definitions"],
            "kinematic_definition_status": "complete",
            "physical_slot_order": list(range(len(daughters))),
            "jacobi_coupling_order": order,
        },
        "permutation_recoupling": {
            "wave_id_order": [row["wave_id"] for row in waves],
            "generators": handoff["slot_permutation_authority"]["generators"],
        },
    })


def materialize_jacobi_wave(
    module8_run: object,
    wave_key: Mapping[str, object],
) -> dict[str, object]:
    """Materialize one exact Jacobi wave from a live Module 8 run."""

    handoff, handoff_fingerprint = _module8_handoff_same_run(module8_run)
    if "waves" in handoff["spin_basis"]:
        return _finite_jacobi_wave_record(handoff, wave_key, handoff_fingerprint)
    return _build_materialized_jacobi_wave_record(handoff, wave_key, handoff_fingerprint)


def _materialize_jacobi_wave_same_run(
    module8_run: object,
    wave_key: Mapping[str, object],
) -> dict[str, object]:
    """Private Module 9 integration path for a live Module 8 run."""

    handoff, handoff_fingerprint = _module8_handoff_same_run(module8_run)
    if "waves" in handoff["spin_basis"]:
        return _finite_jacobi_wave_record(handoff, wave_key, handoff_fingerprint)
    return _build_materialized_jacobi_wave_record(handoff, wave_key, handoff_fingerprint)


__all__ = [
    "run_module8",
    "query_module8",
    "materialize_jacobi_wave",
]
