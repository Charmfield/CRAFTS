#!/usr/bin/env python
"""Rule-driven SU(3) invariant enumeration and exact finite-field rank tests."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from itertools import chain, permutations, product
from math import comb, factorial
from hashlib import sha256
import json
import random
from collections.abc import Iterable, Mapping, Sequence
from typing import Dict, List, Tuple

import numpy as np


Irrep = Tuple[int, int]
IRA_SPEC_KEYS = {
    "tensors",
    "slot_permutation_groups",
    "physical_statistics_projections",
}
IRA_TENSOR_KEYS = {
    "name",
    "upper",
    "lower",
    "irrep",
    "irreps",
    "upper_symmetry",
    "lower_symmetry",
    "traceless",
    "latex",
    "fixed",
}
IRA_IRREP_KEYS = {"p", "q", "multiplicity"}
IRA_STATISTICS_PROJECTION_KEYS = {"tensors", "symmetry"}


def _physical_statistics_groups(spec: Mapping[str, object]) -> object:
    """Return only explicitly requested statistics projections.

    ``slot_permutation_groups`` deliberately does not participate: it records
    ordered-slot equivariance and cannot turn an ordered tensor product into a
    Sym/wedge power.  Only the current explicit projection field is accepted.
    """

    return spec.get("physical_statistics_projections", [])


@dataclass(frozen=True, order=True)
class Endpoint:
    tensor: str
    variance: str
    position: int

    @property
    def key(self) -> str:
        marker = "u" if self.variance == "upper" else "l"
        return f"{self.tensor}.{marker}{self.position}"


@dataclass(frozen=True)
class TensorDef:
    name: str
    upper_count: int
    lower_count: int
    upper_symmetry: str
    lower_symmetry: str
    traceless: bool
    irreps: Tuple[Tuple[Irrep, int], ...]
    latex: str
    fixed: str = ""

    @property
    def rank(self) -> int:
        return self.upper_count + self.lower_count

    def endpoints(self) -> List[Endpoint]:
        return [Endpoint(self.name, "upper", i) for i in range(self.upper_count)] + [
            Endpoint(self.name, "lower", i) for i in range(self.lower_count)
        ]


def _permutation_sign(perm: Sequence[int]) -> int:
    inversions = sum(perm[i] > perm[j] for i in range(len(perm)) for j in range(i + 1, len(perm)))
    return -1 if inversions % 2 else 1


def _normalize_symmetry(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError(f"slot symmetry must be a string, got {value!r}")
    text = value.strip().lower()
    if text not in {"none", "symmetric", "antisymmetric"}:
        raise ValueError(f"unsupported slot symmetry: {value}")
    return text


def _parse_irrep_item(raw: object) -> Tuple[Irrep, int]:
    if isinstance(raw, Mapping):
        unknown = sorted(set(map(str, raw)) - IRA_IRREP_KEYS)
        if unknown:
            raise ValueError(f"SU(3) irrep contains unsupported keys: {unknown}")
        if "p" not in raw or "q" not in raw:
            raise ValueError("SU(3) irrep mapping requires p and q")
        p = raw["p"]
        q = raw["q"]
        multiplicity = raw.get("multiplicity", 1)
    elif isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)) and len(raw) == 2:
        p, q = raw[0], raw[1]
        multiplicity = 1
    else:
        raise ValueError(f"invalid SU(3) irrep specification: {raw!r}")
    if any(isinstance(value, bool) or not isinstance(value, int) for value in (p, q, multiplicity)):
        raise ValueError("SU(3) Dynkin labels and multiplicity must be integers, not booleans or strings")
    if p < 0 or q < 0 or multiplicity < 1:
        raise ValueError(f"invalid SU(3) irrep values: {(p, q, multiplicity)}")
    return (p, q), multiplicity


def _infer_irreps(entry: Mapping[str, object], upper_count: int, lower_count: int) -> Tuple[Tuple[Irrep, int], ...]:
    if "irreps" in entry:
        raw = entry.get("irreps")
        if not isinstance(raw, list) or not raw:
            raise ValueError("tensor 'irreps' must be a nonempty list")
        return tuple(_parse_irrep_item(item) for item in raw)
    if "irrep" in entry:
        return (_parse_irrep_item(entry.get("irrep")),)
    if (upper_count, lower_count) == (1, 1) and entry.get("traceless", False) is False:
        return (((1, 1), 1), ((0, 0), 1))
    if upper_count <= 1 and lower_count <= 1:
        return ((((upper_count, lower_count), 1)),)
    upper_symmetry = _normalize_symmetry(entry.get("upper_symmetry", "symmetric" if upper_count > 1 else "none"))
    lower_symmetry = _normalize_symmetry(entry.get("lower_symmetry", "symmetric" if lower_count > 1 else "none"))
    if upper_symmetry == "symmetric" and lower_symmetry == "symmetric":
        return ((((upper_count, lower_count), 1)),)
    raise ValueError("non-canonical tensor requires an explicit irrep/irreps field")


def _index_product_irreps(upper_count: int, lower_count: int) -> Counter[Irrep]:
    decomposition: Counter[Irrep] = Counter({(0, 0): 1})
    for factor in [(1, 0)] * upper_count + [(0, 1)] * lower_count:
        updated: Counter[Irrep] = Counter()
        for left, left_multiplicity in decomposition.items():
            for result, product_multiplicity in tensor_product_irreps(left, factor):
                updated[result] += left_multiplicity * product_multiplicity
        decomposition = updated
    return decomposition


def parse_tensors(spec: Mapping[str, object]) -> List[TensorDef]:
    unknown_root = sorted(set(map(str, spec)) - IRA_SPEC_KEYS)
    if unknown_root:
        raise ValueError(f"IRA spec contains unsupported keys: {unknown_root}")
    raw_tensors = spec.get("tensors", [])
    if not isinstance(raw_tensors, list) or not raw_tensors:
        raise ValueError("spec field 'tensors' must be a nonempty list")
    tensors: List[TensorDef] = []
    names: set[str] = set()
    for tensor_index, entry in enumerate(raw_tensors):
        if not isinstance(entry, Mapping):
            raise ValueError("each tensor entry must be an object")
        unknown = sorted(set(map(str, entry)) - IRA_TENSOR_KEYS)
        if unknown:
            raise ValueError(f"tensor {tensor_index} contains unsupported keys: {unknown}")
        if not isinstance(entry.get("name"), str):
            raise ValueError("tensor names must be strings")
        name = entry["name"].strip()
        if not name or name in names:
            raise ValueError(f"tensor names must be nonempty and unique: {name!r}")
        names.add(name)
        upper = entry.get("upper", [])
        lower = entry.get("lower", [])
        if not isinstance(upper, list) or not isinstance(lower, list):
            raise ValueError(f"tensor {name}: upper/lower must be lists")
        for variance, labels in (("upper", upper), ("lower", lower)):
            if any(not isinstance(label, str) or not label.strip() for label in labels):
                raise ValueError(f"tensor {name}: {variance} labels must be non-empty strings")
            if len(set(labels)) != len(labels):
                raise ValueError(f"tensor {name}: {variance} labels must be unique")
        if "traceless" in entry and not isinstance(entry["traceless"], bool):
            raise ValueError(f"tensor {name}: traceless must be a boolean")
        if "irrep" in entry and "irreps" in entry:
            raise ValueError(f"tensor {name}: provide irrep or irreps, not both")
        for key in ("upper_symmetry", "lower_symmetry", "latex", "fixed"):
            if key in entry and not isinstance(entry[key], str):
                raise ValueError(f"tensor {name}: {key} must be a string")
        upper_count, lower_count = len(upper), len(lower)
        irreps = _infer_irreps(entry, upper_count, lower_count)
        available_irreps = _index_product_irreps(upper_count, lower_count)
        for irrep, multiplicity in irreps:
            if available_irreps.get(irrep, 0) < multiplicity:
                raise ValueError(
                    f"tensor {name}: irrep {irrep} with multiplicity {multiplicity} "
                    f"does not occur in its ({upper_count},{lower_count}) index product"
                )
        canonical_single = len(irreps) == 1 and irreps[0][0] == (upper_count, lower_count)
        upper_default = "symmetric" if canonical_single and upper_count > 1 else "none"
        lower_default = "symmetric" if canonical_single and lower_count > 1 else "none"
        traceless_default = canonical_single and upper_count > 0 and lower_count > 0
        tensors.append(
            TensorDef(
                name=name,
                upper_count=upper_count,
                lower_count=lower_count,
                upper_symmetry=_normalize_symmetry(entry.get("upper_symmetry", upper_default)),
                lower_symmetry=_normalize_symmetry(entry.get("lower_symmetry", lower_default)),
                traceless=entry.get("traceless", traceless_default),
                irreps=irreps,
                latex=str(entry.get("latex", name)),
                fixed=str(entry.get("fixed", "")),
            )
        )
    slot_groups = spec.get("slot_permutation_groups", [])
    if not isinstance(slot_groups, list):
        raise ValueError("slot_permutation_groups must be a list")
    raw_groups = _physical_statistics_groups(spec)
    if not isinstance(raw_groups, list):
        raise ValueError("physical_statistics_projections must be a list")
    for group_kind, groups in (
        ("slot_permutation_groups", slot_groups),
        ("physical_statistics_projections", raw_groups),
    ):
        used_identical_names: set[str] = set()
        for group_index, group in enumerate(groups):
            if not isinstance(group, Mapping):
                raise ValueError(f"{group_kind}[{group_index}] must be an object")
            unknown = sorted(
                set(map(str, group)) - IRA_STATISTICS_PROJECTION_KEYS
            )
            if unknown:
                raise ValueError(
                    f"{group_kind}[{group_index}] contains unsupported keys: {unknown}"
                )
            group_names = group.get("tensors")
            if not isinstance(group_names, list) or len(group_names) < 2:
                raise ValueError(
                    f"{group_kind}[{group_index}].tensors needs at least two names"
                )
            if any(not isinstance(item, str) or not item for item in group_names):
                raise ValueError(
                    f"{group_kind}[{group_index}].tensors must contain strings"
                )
            if len(set(group_names)) != len(group_names) or used_identical_names.intersection(group_names):
                raise ValueError(
                    f"tensor names must be unique within and across {group_kind}"
                )
            if any(item not in names for item in group_names):
                raise ValueError(f"{group_kind} references an unknown tensor")
            symmetry = _normalize_symmetry(group.get("symmetry", "symmetric"))
            if symmetry not in {"symmetric", "antisymmetric"}:
                raise ValueError(f"{group_kind} requires symmetric or antisymmetric exchange")
            used_identical_names.update(group_names)
    return tensors


def _epsilon_tensors(upper_count: int, lower_count: int) -> List[TensorDef]:
    difference = upper_count - lower_count
    if difference % 3:
        return []
    tensors: List[TensorDef] = []
    if difference > 0:
        for index in range(difference // 3):
            tensors.append(
                TensorDef(
                    name=f"epsilon_lower_{index}",
                    upper_count=0,
                    lower_count=3,
                    upper_symmetry="none",
                    lower_symmetry="antisymmetric",
                    traceless=False,
                    irreps=(((0, 0), 1),),
                    latex=r"\varepsilon",
                    fixed="epsilon_lower",
                )
            )
    elif difference < 0:
        for index in range((-difference) // 3):
            tensors.append(
                TensorDef(
                    name=f"epsilon_upper_{index}",
                    upper_count=3,
                    lower_count=0,
                    upper_symmetry="antisymmetric",
                    lower_symmetry="none",
                    traceless=False,
                    irreps=(((0, 0), 1),),
                    latex=r"\varepsilon",
                    fixed="epsilon_upper",
                )
            )
    return tensors


@lru_cache(maxsize=None)
def irrep_weights(p: int, q: int) -> Tuple[Tuple[Irrep, int], ...]:
    """Return SU(3) weights and multiplicities from Gelfand-Tsetlin patterns."""

    weights: Counter[Irrep] = Counter()
    m13, m23, m33 = p + q, q, 0
    for m12 in range(m23, m13 + 1):
        for m22 in range(m33, m23 + 1):
            for m11 in range(m22, m12 + 1):
                w1 = m11
                w2 = m12 + m22 - m11
                w3 = m13 + m23 + m33 - m12 - m22
                weights[(w1 - w2, w2 - w3)] += 1
    return tuple(sorted(weights.items()))


@lru_cache(maxsize=None)
def tensor_product_irreps(left: Irrep, right: Irrep) -> Tuple[Tuple[Irrep, int], ...]:
    product_weights: Counter[Irrep] = Counter()
    for (wa, ma), (wb, mb) in product(irrep_weights(*left), irrep_weights(*right)):
        product_weights[(wa[0] + wb[0], wa[1] + wb[1])] += ma * mb

    decomposition: Counter[Irrep] = Counter()
    while product_weights:
        dominant = [weight for weight, multiplicity in product_weights.items() if multiplicity and weight[0] >= 0 and weight[1] >= 0]
        if not dominant:
            raise ValueError(f"failed to decompose SU(3) weights for {left} x {right}")
        highest = max(dominant, key=lambda weight: (weight[0] + weight[1], weight[0], weight[1]))
        multiplicity = product_weights[highest]
        decomposition[highest] += multiplicity
        for weight, weight_multiplicity in irrep_weights(*highest):
            remaining = product_weights[weight] - multiplicity * weight_multiplicity
            if remaining < 0:
                raise ValueError(f"negative weight multiplicity while decomposing {left} x {right}")
            if remaining:
                product_weights[weight] = remaining
            else:
                product_weights.pop(weight, None)
    return tuple(sorted(decomposition.items()))


def representation_product(tensors: Sequence[TensorDef]) -> Dict[Irrep, int]:
    current: Counter[Irrep] = Counter({(0, 0): 1})
    for tensor in tensors:
        next_product: Counter[Irrep] = Counter()
        for left, left_multiplicity in current.items():
            for right, right_multiplicity in tensor.irreps:
                for result, product_multiplicity in tensor_product_irreps(left, right):
                    next_product[result] += left_multiplicity * right_multiplicity * product_multiplicity
        current = next_product
    return dict(sorted(current.items()))


def _multiply_irrep_decompositions(
    left: Mapping[Irrep, int], right: Mapping[Irrep, int]
) -> Dict[Irrep, int]:
    result: Counter[Irrep] = Counter()
    for left_irrep, left_multiplicity in left.items():
        for right_irrep, right_multiplicity in right.items():
            for product_irrep, product_multiplicity in tensor_product_irreps(
                left_irrep, right_irrep
            ):
                result[product_irrep] += (
                    left_multiplicity
                    * right_multiplicity
                    * product_multiplicity
                )
    return dict(sorted(result.items()))


def _decompose_weight_counter(raw_weights: Mapping[Irrep, int]) -> Dict[Irrep, int]:
    weights: Counter[Irrep] = Counter(
        {weight: int(value) for weight, value in raw_weights.items() if int(value)}
    )
    decomposition: Counter[Irrep] = Counter()
    while weights:
        dominant = [
            weight
            for weight, multiplicity in weights.items()
            if multiplicity and weight[0] >= 0 and weight[1] >= 0
        ]
        if not dominant:
            raise ValueError("failed to decompose projected SU(3) weight character")
        highest = max(
            dominant,
            key=lambda weight: (weight[0] + weight[1], weight[0], weight[1]),
        )
        multiplicity = weights[highest]
        decomposition[highest] += multiplicity
        for weight, weight_multiplicity in irrep_weights(*highest):
            remaining = weights[weight] - multiplicity * weight_multiplicity
            if remaining < 0:
                raise ValueError(
                    "negative projected weight multiplicity during SU(3) decomposition"
                )
            if remaining:
                weights[weight] = remaining
            else:
                weights.pop(weight, None)
    return dict(sorted(decomposition.items()))


def permutation_power_irreps(
    irreps: Mapping[Irrep, int], degree: int, symmetry: str
) -> Dict[Irrep, int]:
    """Decompose Sym^degree(R) or wedge^degree(R) from the weight character."""

    if degree < 1:
        return {(0, 0): 1}
    normalized = _normalize_symmetry(symmetry)
    if normalized not in {"symmetric", "antisymmetric"}:
        raise ValueError("identical-particle power requires symmetric or antisymmetric exchange")
    representation_weights: Counter[Irrep] = Counter()
    for irrep, outer_multiplicity in irreps.items():
        for weight, weight_multiplicity in irrep_weights(*irrep):
            representation_weights[weight] += outer_multiplicity * weight_multiplicity

    states: Dict[Tuple[int, Irrep], int] = {(0, (0, 0)): 1}
    for weight, multiplicity in sorted(representation_weights.items()):
        updated: Dict[Tuple[int, Irrep], int] = {}
        for (used, total_weight), state_multiplicity in states.items():
            maximum = degree - used
            if normalized == "antisymmetric":
                maximum = min(maximum, multiplicity)
            for count in range(maximum + 1):
                choices = (
                    comb(multiplicity + count - 1, count)
                    if normalized == "symmetric"
                    else comb(multiplicity, count)
                )
                key = (
                    used + count,
                    (
                        total_weight[0] + count * weight[0],
                        total_weight[1] + count * weight[1],
                    ),
                )
                updated[key] = updated.get(key, 0) + state_multiplicity * choices
        states = updated
    projected_weights = {
        weight: multiplicity
        for (used, weight), multiplicity in states.items()
        if used == degree and multiplicity
    }
    return _decompose_weight_counter(projected_weights)


def identical_projected_representation_product(
    tensors: Sequence[TensorDef], spec: Mapping[str, object]
) -> Dict[Irrep, int]:
    """Representation product after independently projecting identical factors."""

    raw_groups = _physical_statistics_groups(spec) or []
    if not raw_groups:
        return representation_product(tensors)
    if not isinstance(raw_groups, list):
        raise ValueError("physical_statistics_projections must be a list")
    tensor_map = {tensor.name: tensor for tensor in tensors}
    consumed: set[str] = set()
    factors: List[Dict[Irrep, int]] = []

    def irrep_counter(tensor: TensorDef) -> Counter[Irrep]:
        result: Counter[Irrep] = Counter()
        for irrep, multiplicity in tensor.irreps:
            result[irrep] += multiplicity
        return result

    for raw_group in raw_groups:
        if isinstance(raw_group, Mapping):
            names = [str(name) for name in raw_group.get("tensors", [])]
            symmetry = str(raw_group.get("symmetry", "symmetric"))
        else:
            names = [str(name) for name in raw_group]
            symmetry = "symmetric"
        if len(names) < 2 or any(name not in tensor_map for name in names):
            raise ValueError("invalid identical-particle representation group")
        if consumed.intersection(names):
            raise ValueError("a tensor cannot belong to multiple identical groups")
        base = irrep_counter(tensor_map[names[0]])
        if any(irrep_counter(tensor_map[name]) != base for name in names[1:]):
            raise ValueError("identical factors must carry the same SU(3) representation")
        factors.append(permutation_power_irreps(dict(base), len(names), symmetry))
        consumed.update(names)
    for tensor in tensors:
        if tensor.name not in consumed:
            factors.append(dict(irrep_counter(tensor)))
    product_decomposition: Dict[Irrep, int] = {(0, 0): 1}
    for factor in factors:
        product_decomposition = _multiply_irrep_decompositions(
            product_decomposition, factor
        )
    return product_decomposition


def slot_permutation_authority(
    tensors: Sequence[TensorDef], spec: Mapping[str, object]
) -> Dict[str, object]:
    """Seal the complete ordered-slot action without applying a projection."""

    raw_groups = spec.get("slot_permutation_groups", []) or []
    if not isinstance(raw_groups, list):
        raise ValueError("slot_permutation_groups must be a list")
    tensor_map = {tensor.name: tensor for tensor in tensors}
    group_records: List[Dict[str, object]] = []
    group_elements: List[List[Tuple[Tuple[int, ...], int]]] = []
    consumed: set[str] = set()
    for group_index, raw_group in enumerate(raw_groups):
        if not isinstance(raw_group, Mapping):
            raise ValueError(f"slot_permutation_groups[{group_index}] must be an object")
        names = [str(name) for name in raw_group.get("tensors", [])]
        symmetry = _normalize_symmetry(raw_group.get("symmetry", "symmetric"))
        if len(names) < 2 or any(name not in tensor_map for name in names):
            raise ValueError("invalid ordered slot-permutation group")
        if consumed.intersection(names):
            raise ValueError("one tensor cannot belong to multiple slot-permutation groups")
        reference = tensor_map[names[0]]
        reference_shape = (reference.upper_count, reference.lower_count)
        reference_irreps = reference.irreps
        if any(
            (tensor_map[name].upper_count, tensor_map[name].lower_count)
            != reference_shape
            or tensor_map[name].irreps != reference_irreps
            for name in names[1:]
        ):
            raise ValueError(
                "ordered slot-permutation groups require matching tensor shapes and irreps"
            )
        permutations_with_sign = [
            (
                tuple(permutation),
                _permutation_sign(permutation)
                if symmetry == "antisymmetric"
                else 1,
            )
            for permutation in permutations(range(len(names)))
        ]
        group_elements.append(permutations_with_sign)
        group_records.append(
            {
                "group_id": f"slot_group_{group_index}",
                "tensors": names,
                "symmetry": symmetry,
                "order": len(permutations_with_sign),
            }
        )
        consumed.update(names)
    combined = list(product(*group_elements)) if group_elements else [tuple()]
    elements: List[Dict[str, object]] = []
    for ordinal, choices in enumerate(combined):
        tensor_permutation: Dict[str, str] = {
            tensor.name: tensor.name for tensor in tensors
        }
        sign = 1
        for group, (permutation, factor_sign) in zip(group_records, choices):
            names = list(group["tensors"])
            for source_index, target_index in enumerate(permutation):
                tensor_permutation[names[source_index]] = names[target_index]
            sign *= factor_sign
        elements.append(
            {
                "element_id": f"slot_action_{ordinal:06d}",
                "tensor_permutation": [
                    {"source": source, "target": tensor_permutation[source]}
                    for source in sorted(tensor_permutation)
                ],
                "slot_exchange_sign": sign,
            }
        )
    payload: Dict[str, object] = {
        "schema": "su3-module2-slot-permutation-authority",
        "action_scope": "ordered_tensor_product_equivariance_not_statistics_projection",
        "groups": group_records,
        "group_order": len(elements),
        "elements": elements,
    }
    payload["fingerprint"] = sha256(
        json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode("ascii")
    ).hexdigest()
    return payload


def _slot_permutation_actions(tensor: TensorDef) -> List[Tuple[Dict[Endpoint, Endpoint], int]]:
    upper_perms = [tuple(range(tensor.upper_count))]
    lower_perms = [tuple(range(tensor.lower_count))]
    if tensor.upper_symmetry != "none" and tensor.upper_count > 1:
        upper_perms = list(permutations(range(tensor.upper_count)))
    if tensor.lower_symmetry != "none" and tensor.lower_count > 1:
        lower_perms = list(permutations(range(tensor.lower_count)))
    actions: List[Tuple[Dict[Endpoint, Endpoint], int]] = []
    for upper_perm, lower_perm in product(upper_perms, lower_perms):
        mapping: Dict[Endpoint, Endpoint] = {}
        sign = 1
        for old, new in enumerate(upper_perm):
            mapping[Endpoint(tensor.name, "upper", old)] = Endpoint(tensor.name, "upper", new)
        for old, new in enumerate(lower_perm):
            mapping[Endpoint(tensor.name, "lower", old)] = Endpoint(tensor.name, "lower", new)
        if tensor.upper_symmetry == "antisymmetric":
            sign *= _permutation_sign(upper_perm)
        if tensor.lower_symmetry == "antisymmetric":
            sign *= _permutation_sign(lower_perm)
        actions.append((mapping, sign))
    return actions


def _physical_statistics_projection_actions(
    spec: Mapping[str, object],
    tensors: Mapping[str, TensorDef],
) -> List[List[Tuple[Dict[Endpoint, Endpoint], int]]]:
    groups = _physical_statistics_groups(spec) or []
    if not isinstance(groups, list):
        raise ValueError("physical_statistics_projections must be a list")
    all_actions: List[List[Tuple[Dict[Endpoint, Endpoint], int]]] = []
    for raw_group in groups:
        if isinstance(raw_group, Mapping):
            names = raw_group.get("tensors", [])
            symmetry = _normalize_symmetry(raw_group.get("symmetry", "symmetric"))
        else:
            names = raw_group
            symmetry = "symmetric"
        if not isinstance(names, list) or len(names) < 2:
            raise ValueError("each identical group needs at least two tensor names")
        names = [str(name) for name in names]
        templates = [tensors[name] for name in names]
        shape = (templates[0].upper_count, templates[0].lower_count)
        if any((tensor.upper_count, tensor.lower_count) != shape for tensor in templates):
            raise ValueError("identical tensor factors must have matching index shapes")
        actions: List[Tuple[Dict[Endpoint, Endpoint], int]] = []
        for perm in permutations(range(len(names))):
            mapping: Dict[Endpoint, Endpoint] = {}
            for old_index, new_index in enumerate(perm):
                old_name, new_name = names[old_index], names[new_index]
                for position in range(shape[0]):
                    mapping[Endpoint(old_name, "upper", position)] = Endpoint(new_name, "upper", position)
                for position in range(shape[1]):
                    mapping[Endpoint(old_name, "lower", position)] = Endpoint(new_name, "lower", position)
            sign = _permutation_sign(perm) if symmetry == "antisymmetric" else 1
            actions.append((mapping, sign))
        all_actions.append(actions)
    return all_actions


def _compose_actions(
    left: Tuple[Dict[Endpoint, Endpoint], int], right: Tuple[Dict[Endpoint, Endpoint], int]
) -> Tuple[Dict[Endpoint, Endpoint], int]:
    left_map, left_sign = left
    right_map, right_sign = right
    keys = set(left_map) | set(right_map)
    mapping = {key: right_map.get(left_map.get(key, key), left_map.get(key, key)) for key in keys}
    return mapping, left_sign * right_sign


def symmetry_actions(spec: Mapping[str, object], tensors: Sequence[TensorDef]) -> List[Tuple[Dict[Endpoint, Endpoint], int]]:
    actions: List[Tuple[Dict[Endpoint, Endpoint], int]] = [({}, 1)]
    for tensor in tensors:
        options = _slot_permutation_actions(tensor)
        actions = [_compose_actions(base, option) for base, option in product(actions, options)]
    tensor_map = {tensor.name: tensor for tensor in tensors}
    for options in _physical_statistics_projection_actions(spec, tensor_map):
        actions = [_compose_actions(base, option) for base, option in product(actions, options)]
    return actions


PairSignature = Tuple[Tuple[Endpoint, Endpoint], ...]


class _PairingOrbits:
    """Canonical classes of every raw perfect pairing under symmetry actions.

    Raw pairing ``r`` joins ``upper_slots[j]`` to the ``j``-th endpoint of the
    ``r``-th tuple of ``permutations(lower_slots)``.  Each pairing is stored as
    ``sigma``: ``sigma[i]`` is the sorted-lower index joined to the ``i``-th
    sorted upper endpoint.  Because every action permutes upper and lower
    endpoints separately, a sorted endpoint signature is exactly the sequence
    ``((upper[i], lower[sigma[i]]))``; lexicographic order of signatures is the
    lexicographic order of ``sigma`` and hence of its base-``n`` integer code.
    """

    _CHUNK = 1 << 15

    def __init__(
        self,
        upper_slots: Sequence[Endpoint],
        lower_slots: Sequence[Endpoint],
        actions: Sequence[Tuple[Dict[Endpoint, Endpoint], int]],
    ) -> None:
        self.upper = sorted(upper_slots)
        self.lower = sorted(lower_slots)
        size = len(self.upper)
        if len(self.lower) != size:
            raise ValueError("pairing orbits require balanced index variance")
        upper_index = {endpoint: index for index, endpoint in enumerate(self.upper)}
        lower_index = {endpoint: index for index, endpoint in enumerate(self.lower)}
        upper_maps = np.asarray(
            [[upper_index[mapping.get(e, e)] for e in self.upper] for mapping, _sign in actions],
            dtype=np.int64,
        ).reshape(len(actions), size)
        lower_maps = np.asarray(
            [[lower_index[mapping.get(e, e)] for e in self.lower] for mapping, _sign in actions],
            dtype=np.int64,
        ).reshape(len(actions), size)
        identity = np.arange(size)
        if any(
            not np.array_equal(np.sort(row), identity)
            for row in chain(upper_maps, lower_maps)
        ):
            raise ValueError("symmetry action is not a permutation of contraction slots")
        signs = np.asarray([int(sign) for _mapping, sign in actions], dtype=np.int64)
        if not len(signs) or any(sign not in (-1, 1) for sign in signs.tolist()):
            raise ValueError("symmetry actions must carry signs +1 or -1")
        self.size = size
        self.count = factorial(size)
        upper_rank = [upper_index[endpoint] for endpoint in upper_slots]
        lower_rank = np.asarray(
            [lower_index[endpoint] for endpoint in lower_slots], dtype=np.int64
        )
        permutation_rows = np.fromiter(
            chain.from_iterable(permutations(range(size))),
            dtype=np.int64,
            count=self.count * size,
        ).reshape(self.count, size)
        self.sigma = np.empty((self.count, size), dtype=np.int64)
        self.sigma[:, upper_rank] = lower_rank[permutation_rows]
        weights = size ** np.arange(size - 1, -1, -1, dtype=np.int64)
        self.codes = np.empty(self.count, dtype=np.int64)
        self.signs = np.empty(self.count, dtype=np.int64)
        self.symmetry_zero = np.empty(self.count, dtype=bool)
        negative = (signs < 0).astype(np.int64)[:, None]
        for start in range(0, self.count, self._CHUNK):
            block = self.sigma[start : start + self._CHUNK]
            images = np.empty((len(signs), len(block)), dtype=np.int64)
            transformed = np.empty_like(block)
            for action in range(len(signs)):
                transformed[:, upper_maps[action]] = lower_maps[action][block]
                images[action] = transformed @ weights
            best = images.argmin(axis=0)
            columns = np.arange(len(block))
            self.codes[start : start + len(block)] = images[best, columns]
            self.signs[start : start + len(block)] = signs[best]
            keyed = np.sort(images * 2 + negative, axis=0)
            self.symmetry_zero[start : start + len(block)] = (
                ((keyed[1:] >> 1) == (keyed[:-1] >> 1))
                & ((keyed[1:] & 1) != (keyed[:-1] & 1))
            ).any(axis=0)
        self._weights = weights
        self._decoded: Dict[int, PairSignature] = {}

    def signature(self, code: int) -> PairSignature:
        """Return the sorted endpoint signature of one pairing code."""

        signature = self._decoded.get(code)
        if signature is None:
            digits = []
            remainder = int(code)
            for weight in self._weights.tolist():
                digits.append(remainder // weight)
                remainder %= weight
            signature = tuple(
                (self.upper[index], self.lower[digit])
                for index, digit in enumerate(digits)
            )
            self._decoded[code] = signature
        return signature

    def trace_reasons(self, tensors: Mapping[str, TensorDef]) -> List[str]:
        """Return ``_trace_reason`` of every raw pairing in raw order."""

        reasons = [
            [
                f"trace of traceless tensor {upper.tensor}"
                if upper.tensor == lower.tensor and tensors[upper.tensor].traceless
                else ""
                for lower in self.lower
            ]
            for upper in self.upper
        ]
        if not self.size:
            return [""] * self.count
        flags = np.asarray(
            [[bool(text) for text in row] for row in reasons], dtype=bool
        ).reshape(self.size, self.size)
        traced = flags[np.arange(self.size), self.sigma]
        first = traced.argmax(axis=1)
        return [
            reasons[index][self.sigma[raw_id, index]] if traced[raw_id, index] else ""
            for raw_id, index in enumerate(first.tolist())
        ]


def _edge_labels(count: int) -> List[str]:
    labels = list("ijklmnrstuvwxyzabcdefghopq")
    if count > len(labels):
        labels.extend(f"x{index}" for index in range(count - len(labels)))
    return labels[:count]


def render_signature(signature: PairSignature, tensors: Sequence[TensorDef]) -> str:
    endpoint_labels: Dict[Endpoint, str] = {}
    for label, (upper, lower) in zip(_edge_labels(len(signature)), signature):
        endpoint_labels[upper] = label
        endpoint_labels[lower] = label
    factors: List[str] = []
    for tensor in tensors:
        upper = "".join(endpoint_labels[Endpoint(tensor.name, "upper", pos)] for pos in range(tensor.upper_count))
        lower = "".join(endpoint_labels[Endpoint(tensor.name, "lower", pos)] for pos in range(tensor.lower_count))
        factor = tensor.latex
        if upper:
            factor += rf"^{{{upper}}}"
        if lower:
            factor += rf"_{{{lower}}}"
        factors.append(factor)
    return " ".join(factors)


def enumerate_candidates(
    spec: Mapping[str, object], tensors: Sequence[TensorDef], *, limit: int
) -> Dict[str, object]:
    upper_slots = [endpoint for tensor in tensors for endpoint in tensor.endpoints() if endpoint.variance == "upper"]
    lower_slots = [endpoint for tensor in tensors for endpoint in tensor.endpoints() if endpoint.variance == "lower"]
    if len(upper_slots) != len(lower_slots):
        return {
            "triality_valid": False,
            "reason": f"unbalanced after epsilon insertion: {len(upper_slots)} upper, {len(lower_slots)} lower",
            "candidates": [],
            "audit": [],
        }
    if len(upper_slots) > 9:
        raise ValueError("more than nine contraction edges requires a non-brute-force backend")
    tensor_map = {tensor.name: tensor for tensor in tensors}
    actions = symmetry_actions(spec, tensors)
    if factorial(len(lower_slots)) > limit:
        raise ValueError(f"pairing limit exceeded ({limit})")
    orbits = _PairingOrbits(upper_slots, lower_slots, actions)
    trace_reasons = orbits.trace_reasons(tensor_map)
    canonical_groups: Dict[int, Dict[str, object]] = {}
    canonical_pair_keys: Dict[int, Tuple[Tuple[str, str], ...]] = {}
    audit: List[Dict[str, object]] = []
    codes = orbits.codes.tolist()
    signs = orbits.signs.tolist()
    symmetry_zero = orbits.symmetry_zero.tolist()
    for raw_id in range(orbits.count):
        trace_reason = trace_reasons[raw_id]
        if trace_reason:
            audit.append({"raw_id": raw_id, "status": "zero", "reason": trace_reason})
            continue
        if symmetry_zero[raw_id]:
            audit.append({"raw_id": raw_id, "status": "zero", "reason": "antisymmetric self-identification"})
            continue
        canonical = codes[raw_id]
        sign = signs[raw_id]
        if canonical not in canonical_groups:
            canonical_groups[canonical] = {"raw_ids": [], "signs": []}
            canonical_pair_keys[canonical] = tuple(
                (upper.key, lower.key) for upper, lower in orbits.signature(canonical)
            )
        canonical_groups[canonical]["raw_ids"].append(raw_id)
        canonical_groups[canonical]["signs"].append(sign)
        audit.append(
            {
                "raw_id": raw_id,
                "status": "canonical" if len(canonical_groups[canonical]["raw_ids"]) == 1 else "duplicate",
                "canonical_signature": [list(pair) for pair in canonical_pair_keys[canonical]],
                "relative_sign": sign,
            }
        )
    candidates: List[Dict[str, object]] = []
    for candidate_id, code in enumerate(sorted(canonical_groups)):
        group = canonical_groups[code]
        signature = orbits.signature(code)
        candidates.append(
            {
                "id": candidate_id,
                "signature": signature,
                "pairs": [[upper.key, lower.key] for upper, lower in signature],
                "expression": render_signature(signature, tensors),
                "raw_ids": group["raw_ids"],
                "raw_signs": group["signs"],
            }
        )
    return {
        "triality_valid": True,
        "raw_count": len(audit),
        "canonical_count": len(candidates),
        "candidates": candidates,
        "audit": audit,
    }


def _flat_index(indices: Sequence[int]) -> int:
    value = 0
    for index in indices:
        value = value * 3 + index
    return value


def _all_indices(rank: int) -> Iterable[Tuple[int, ...]]:
    return product(range(3), repeat=rank)


def _rref_mod(matrix: Sequence[Sequence[int]], prime: int) -> Tuple[List[List[int]], List[int]]:
    rows = [[value % prime for value in row] for row in matrix if any(value % prime for value in row)]
    if not rows:
        return [], []
    width = len(rows[0])
    pivot_row = 0
    pivots: List[int] = []
    for column in range(width):
        pivot = next((row for row in range(pivot_row, len(rows)) if rows[row][column] % prime), None)
        if pivot is None:
            continue
        rows[pivot_row], rows[pivot] = rows[pivot], rows[pivot_row]
        inverse = pow(rows[pivot_row][column], prime - 2, prime)
        rows[pivot_row] = [(value * inverse) % prime for value in rows[pivot_row]]
        for row in range(len(rows)):
            if row == pivot_row or not rows[row][column]:
                continue
            factor = rows[row][column]
            rows[row] = [(a - factor * b) % prime for a, b in zip(rows[row], rows[pivot_row])]
        pivots.append(column)
        pivot_row += 1
        if pivot_row == len(rows):
            break
    return rows, pivots


def _nullspace_mod(matrix: Sequence[Sequence[int]], prime: int) -> Tuple[List[List[int]], List[int]]:
    if not matrix:
        return [], []
    reduced, pivots = _rref_mod(matrix, prime)
    width = len(matrix[0])
    free = [column for column in range(width) if column not in pivots]
    basis: List[List[int]] = []
    for free_column in free:
        vector = [0] * width
        vector[free_column] = 1
        for row_index, pivot_column in enumerate(pivots):
            vector[pivot_column] = (-reduced[row_index][free_column]) % prime
        basis.append(vector)
    return basis, pivots


@lru_cache(maxsize=None)
def _tensor_nullspace(tensor: TensorDef, prime: int) -> Tuple[Tuple[int, ...], ...]:
    if tensor.fixed:
        return tuple()
    rank = tensor.rank
    dimension = 3**rank
    constraints: List[List[int]] = []
    symmetry_specs = [
        (tensor.upper_symmetry, list(range(tensor.upper_count))),
        (tensor.lower_symmetry, list(range(tensor.upper_count, rank))),
    ]
    for symmetry, positions in symmetry_specs:
        if symmetry == "none" or len(positions) < 2:
            continue
        sign = 1 if symmetry == "symmetric" else -1
        for left, right in zip(positions, positions[1:]):
            for indices in _all_indices(rank):
                swapped = list(indices)
                swapped[left], swapped[right] = swapped[right], swapped[left]
                row = [0] * dimension
                row[_flat_index(indices)] = (row[_flat_index(indices)] + 1) % prime
                row[_flat_index(swapped)] = (row[_flat_index(swapped)] - sign) % prime
                if any(row):
                    constraints.append(row)
    if tensor.traceless and tensor.upper_count and tensor.lower_count:
        for upper_position in range(tensor.upper_count):
            for lower_position in range(tensor.upper_count, rank):
                remaining_positions = [pos for pos in range(rank) if pos not in {upper_position, lower_position}]
                for remaining_values in _all_indices(rank - 2):
                    row = [0] * dimension
                    for contracted in range(3):
                        indices = [0] * rank
                        indices[upper_position] = contracted
                        indices[lower_position] = contracted
                        for position, value in zip(remaining_positions, remaining_values):
                            indices[position] = value
                        row[_flat_index(indices)] = (row[_flat_index(indices)] + 1) % prime
                    constraints.append(row)
    if not constraints:
        return tuple(tuple(1 if row == column else 0 for row in range(dimension)) for column in range(dimension))
    basis, _ = _nullspace_mod(constraints, prime)
    return tuple(tuple(vector) for vector in basis)


def _levi(indices: Sequence[int]) -> int:
    if len(indices) != 3 or len(set(indices)) < 3:
        return 0
    return _permutation_sign(indices)


@lru_cache(maxsize=None)
def _tensor_nullspace_matrix(tensor: TensorDef, prime: int) -> np.ndarray:
    """Return the cached constraint-nullspace basis as a read-only matrix."""

    basis = _tensor_nullspace(tensor, prime)
    matrix = np.asarray(basis, dtype=np.int64).reshape(len(basis), 3**tensor.rank)
    matrix.setflags(write=False)
    return matrix


@lru_cache(maxsize=None)
def _levi_values(prime: int) -> np.ndarray:
    values = np.asarray(
        [_levi(indices) % prime for indices in _all_indices(3)], dtype=np.int64
    )
    values.setflags(write=False)
    return values


def _random_tensor(tensor: TensorDef, prime: int, rng: random.Random) -> np.ndarray:
    """Draw one constrained tensor; coefficients consume ``rng`` in basis order."""

    if tensor.fixed in {"epsilon_upper", "epsilon_lower"}:
        return _levi_values(prime)
    basis = _tensor_nullspace_matrix(tensor, prime)
    if not len(basis):
        raise ValueError(f"tensor {tensor.name} has no components after constraints")
    coefficients = [rng.randrange(prime) for _ in range(len(basis))]
    if not any(coefficients):
        coefficients[0] = 1
    if len(basis) * (prime - 1) ** 2 <= np.iinfo(np.int64).max:
        return (np.asarray(coefficients, dtype=np.int64) @ basis) % prime
    exact = (np.asarray(coefficients, dtype=object) @ basis.astype(object)) % prime
    return np.asarray(exact, dtype=np.int64)
