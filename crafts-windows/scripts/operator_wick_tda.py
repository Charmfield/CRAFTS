#!/usr/bin/env python
"""Process-independent endpoint matching and symmetry quotients for TDA."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from itertools import permutations
from typing import Dict, List, Mapping, Sequence, Tuple


Signature = Tuple[Tuple[str, str], ...]


@dataclass(frozen=True)
class EndpointModel:
    uppers: Tuple[str, ...]
    lowers: Tuple[str, ...]
    upper_labels: Mapping[str, str]
    algebraic_generators: Tuple[
        Tuple[Mapping[str, str], Mapping[str, str], int], ...
    ]
    drawing_generators: Tuple[
        Tuple[Mapping[str, str], Mapping[str, str]], ...
    ] = ()
    admissible_pairs: Tuple[Tuple[str, str], ...] = ()


def _compose_map(left: Mapping[str, str], right: Mapping[str, str]) -> Dict[str, str]:
    keys = set(left) | set(right)
    return {
        key: right.get(left.get(key, key), left.get(key, key)) for key in keys
    }


def _group_actions(
    generators: Sequence[Tuple[Mapping[str, str], Mapping[str, str], int]],
) -> List[Tuple[Dict[str, str], Dict[str, str], int]]:
    actions: Dict[
        Tuple[Tuple[Tuple[str, str], ...], Tuple[Tuple[str, str], ...]], int
    ] = {((), ()): 1}
    changed = True
    while changed:
        changed = False
        for (upper_key, lower_key), sign in list(actions.items()):
            upper_map = dict(upper_key)
            lower_map = dict(lower_key)
            for generator_upper, generator_lower, generator_sign in generators:
                new_upper = _compose_map(upper_map, generator_upper)
                new_lower = _compose_map(lower_map, generator_lower)
                key = (
                    tuple(sorted(new_upper.items())),
                    tuple(sorted(new_lower.items())),
                )
                new_sign = sign * generator_sign
                if key not in actions:
                    actions[key] = new_sign
                    changed = True
                elif actions[key] != new_sign:
                    actions[key] = 0
    return [
        (dict(upper_key), dict(lower_key), sign)
        for (upper_key, lower_key), sign in actions.items()
    ]


def transform_signature(
    signature: Signature,
    upper_map: Mapping[str, str],
    lower_map: Mapping[str, str],
) -> Signature:
    return tuple(
        sorted(
            (
                upper_map.get(upper, upper),
                lower_map.get(lower, lower),
            )
            for upper, lower in signature
        )
    )


def canonical_algebraic(
    signature: Signature,
    actions: Sequence[Tuple[Mapping[str, str], Mapping[str, str], int]],
) -> Tuple[Signature, int, bool]:
    images: Dict[Signature, set[int]] = defaultdict(set)
    for upper_map, lower_map, sign in actions:
        if sign:
            images[transform_signature(signature, upper_map, lower_map)].add(sign)
    zero = any(values == {-1, 1} for values in images.values())
    key = min(images)
    signs = images[key]
    sign = next(iter(signs)) if len(signs) == 1 else 0
    return key, sign, zero


def canonical_drawing(
    signature: Signature,
    algebraic_actions: Sequence[
        Tuple[Mapping[str, str], Mapping[str, str], int]
    ],
    drawing_generators: Sequence[
        Tuple[Mapping[str, str], Mapping[str, str]]
    ],
) -> Signature:
    drawing_actions = _group_actions(
        [(upper, lower, 1) for upper, lower in drawing_generators]
    )
    images: List[Signature] = []
    for algebraic_upper, algebraic_lower, _sign in algebraic_actions:
        algebraic_image = transform_signature(
            signature, algebraic_upper, algebraic_lower
        )
        for drawing_upper, drawing_lower, _ in drawing_actions:
            images.append(
                transform_signature(
                    algebraic_image, drawing_upper, drawing_lower
                )
            )
    return min(images)


def _permutation_sign(indices: Sequence[int]) -> int:
    inversions = sum(
        1
        for left in range(len(indices))
        for right in range(left + 1, len(indices))
        if indices[left] > indices[right]
    )
    return -1 if inversions % 2 else 1


def enumerate_matching_orbits(model: EndpointModel) -> Dict[str, object]:
    """Enumerate every delta-type upper/lower matching from a runtime model.

    A matching fixed by an odd external-tensor symmetry vanishes identically
    in the SU(3) limit, but a first-order SU(3)-breaking spurion on one of its
    lines lifts that cancellation.  Such an orbit is kept, marked
    ``vanishes_in_su3_limit`` and numbered after every orbit that survives
    the SU(3) limit.
    """

    if len(model.uppers) != len(model.lowers):
        raise ValueError(
            "upper/lower endpoint counts must agree for delta-only Wick matchings"
        )
    algebraic_actions = _group_actions(model.algebraic_generators)
    lower_position = {endpoint: index for index, endpoint in enumerate(model.lowers)}
    raw_with_parity = []
    for lower_order in permutations(model.lowers):
        signature = tuple(sorted(zip(model.uppers, lower_order)))
        raw_with_parity.append(
            (
                signature,
                _permutation_sign([lower_position[item] for item in lower_order]),
            )
        )
    raw = [item[0] for item in raw_with_parity]
    wick_parity = {signature: sign for signature, sign in raw_with_parity}
    admissible = set(model.admissible_pairs)
    rejected: List[Dict[str, object]] = []
    algebraic: Dict[Signature, List[Tuple[Signature, int]]] = defaultdict(list)
    su3_limit_zero: set[Signature] = set()
    for signature in raw:
        forbidden = [pair for pair in signature if admissible and pair not in admissible]
        if forbidden:
            rejected.append(
                {
                    "signature": signature_to_json(signature),
                    "wick_permutation_sign": wick_parity[signature],
                    "reason": "forbidden Wick incidence",
                    "forbidden_pairs": signature_to_json(tuple(forbidden)),
                }
            )
            continue
        key, sign, zero = canonical_algebraic(signature, algebraic_actions)
        if zero:
            su3_limit_zero.add(key)
        algebraic[key].append((signature, sign))

    drawing: Dict[Signature, set[Signature]] = defaultdict(set)
    for key in algebraic:
        drawing[
            canonical_drawing(
                key, algebraic_actions, model.drawing_generators
            )
        ].add(key)

    def limit_first(key: Signature) -> Tuple[bool, Signature]:
        return key in su3_limit_zero, key

    algebraic_rows = []
    algebraic_ids: Dict[Signature, str] = {}
    for index, key in enumerate(sorted(algebraic, key=limit_first), start=1):
        orbit_id = f"A{index}"
        algebraic_ids[key] = orbit_id
        algebraic_rows.append(
            {
                "id": orbit_id,
                **({"vanishes_in_su3_limit": True} if key in su3_limit_zero else {}),
                "representative": signature_to_json(key),
                "orbit_size": len(algebraic[key]),
                "members": [
                    {
                        "signature": signature_to_json(member),
                        "relative_sign": sign,
                        "wick_permutation_sign": wick_parity[member],
                    }
                    for member, sign in sorted(algebraic[key])
                ],
            }
        )

    drawing_rows = []
    for index, drawing_key in enumerate(
        sorted(
            drawing,
            key=lambda item: (drawing[item] <= su3_limit_zero, item),
        ),
        start=1,
    ):
        members = sorted(drawing[drawing_key], key=limit_first)
        drawing_rows.append(
            {
                "id": f"G{index}",
                "representative": signature_to_json(members[0]),
                "algebraic_orbits": [algebraic_ids[item] for item in members],
                "algebraic_representatives": [
                    signature_to_json(item) for item in members
                ],
            }
        )

    accounted = len(rejected) + sum(len(items) for items in algebraic.values())
    expected_uppers = sorted(model.uppers)
    expected_lowers = sorted(model.lowers)
    endpoint_use_checks = [
        sorted(upper for upper, _lower in signature) == expected_uppers
        and sorted(lower for _upper, lower in signature) == expected_lowers
        and len({upper for upper, _lower in signature}) == len(model.uppers)
        and len({lower for _upper, lower in signature}) == len(model.lowers)
        for signature in raw
    ]
    return {
        "raw_matching_count": len(raw),
        "raw_matchings": [signature_to_json(item) for item in raw],
        "raw_matching_metadata": [
            {
                "signature": signature_to_json(signature),
                "wick_permutation_sign": sign,
            }
            for signature, sign in raw_with_parity
        ],
        "rejected": rejected,
        "algebraic_orbits": algebraic_rows,
        "drawing_orbits": drawing_rows,
        "completeness": {
            "explored": len(raw),
            "rejected": len(rejected),
            "kept_raw_orientations": sum(
                len(items) for items in algebraic.values()
            ),
            "orbit_accounting_lhs": len(raw),
            "orbit_accounting_rhs": accounted,
            "orbit_accounting_passed": accounted == len(raw),
            "endpoint_inventory": {
                "uppers": list(model.uppers),
                "lowers": list(model.lowers),
            },
            "every_raw_matching_uses_every_endpoint_once": all(endpoint_use_checks),
            "admissible_pair_filter_active": bool(admissible),
            "admissibility_rejected": sum(
                1 for item in rejected if item.get("reason") == "forbidden Wick incidence"
            ),
            "wick_permutation_sign_recorded": len(wick_parity) == len(raw),
            **(
                {"su3_limit_zero_orbits_kept": len(su3_limit_zero)}
                if su3_limit_zero
                else {}
            ),
        },
    }


def signature_to_json(signature: Signature) -> List[Dict[str, str]]:
    return [
        {"upper": upper, "lower": lower} for upper, lower in signature
    ]


def signature_from_json(
    raw: Sequence[Mapping[str, object]],
) -> Signature:
    return tuple(
        sorted((str(item["upper"]), str(item["lower"])) for item in raw)
    )


def lower_owner(signature: Signature) -> Dict[str, str]:
    return {lower: upper for upper, lower in signature}
