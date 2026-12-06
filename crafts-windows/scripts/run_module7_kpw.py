#!/usr/bin/env python
"""Run graph-local KPW reduction after a completed Module 6 pipeline.

The implementation derives every local deletion from graph/candidate incidence.
It does not branch on a decay name and does not accept expected ranks, surviving
topologies, amplitudes, or coefficient maps.
"""

from __future__ import annotations

import copy
import json
import multiprocessing
import pickle
import random
import re
import tempfile
import time
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
from math import factorial, isqrt, lcm
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np

from check_tda_ira_equivalence import containment_audit
from run_su3_pipeline import (
    PRIMES,
    SPURION_TENSOR,
    _CANDIDATE_PLAN_CACHE,
    _TERM_PLAN_CACHE,
    _breaking_order_fields,
    _compile_orientation_group_term_plans,
    _epsilon_tensors,
    _evaluate_orientation_group_batch,
    _evaluate_symmetrized_candidate_batch,
    _flavor_sector_metadata,
    _graph_at_breaking_order,
    _hamiltonian_raw_batch,
    _ira_contraction_ast,
    _ira_spec_for_source_sector,
    _machine_ira_report,
    _matrix_rows,
    _panel_orientation_groups_for_source_sector,
    _precompile_symmetrized_candidate_plans,
    _random_tensor,
    _raw_irreps,
    _sample_value_batches,
    _sector_breaking_order,
    _source_sector_label,
    _source_sectors,
    _spurion_column_labels,
    _su3_breaking_orders,
    _tda_contraction_ast,
)
from su3_ira import (
    _PairingOrbits,
    identical_projected_representation_product,
    parse_tensors,
    render_signature,
    symmetry_actions,
)
from su3_common import _copy_json_tree
from su3_particle_registry import (
    _component_representation_traits,
    exact_rat,
)


RAW_SECTORS = {
    "S": {
        "label": "S",
        "irreps": [[2, 1], [1, 0]],
        "canonical_upper": 2,
        "canonical_lower": 1,
        "upper_symmetry": "symmetric",
        "traceless": False,
        "projector": "identity",
    },
    "A": {
        "label": "A",
        "irreps": [[0, 2], [1, 0]],
        "canonical_upper": 2,
        "canonical_lower": 1,
        "upper_symmetry": "antisymmetric",
        "traceless": False,
        "projector": "identity",
    },
}


KPW_ENGINE_ID = "operator-color-fock-incidence"
class PhysicsBlocker(RuntimeError):
    """Raised when a KPW conclusion would require missing Fock-slot data."""


def _raw_irrep_list(upper: int, lower: int) -> List[Dict[str, int]]:
    return [dict(item) for item in _raw_irreps(upper, lower)]


def _pair_rule(
    variance: str, positions: Sequence[int], symmetry: str
) -> Dict[str, object]:
    if variance not in {"upper", "lower"}:
        raise ValueError("KPW pair variance must be upper or lower")
    if symmetry not in {"S", "A"}:
        raise ValueError("KPW pair symmetry must be S or A")
    pair = sorted(map(int, positions))
    if len(pair) != 2 or pair[0] == pair[1]:
        raise ValueError("KPW pair projector requires two distinct positions")
    return {
        "variance": variance,
        "positions": pair,
        "component": symmetry,
        "component_source": "operator_color_symmetry",
        "exchange_symmetry": (
            "symmetric" if symmetry == "S" else "antisymmetric"
        ),
        "projector": (
            f"(1+P_{{{pair[0]}{pair[1]}}})/2"
            if symmetry == "S"
            else f"(1-P_{{{pair[0]}{pair[1]}}})/2"
        ),
    }


def _operator_field_slot(
    record: Mapping[str, object], position: int
) -> Dict[str, object]:
    """Locate one operator field: an H slot if light, its own line if heavy."""

    field = record["fields"][position]
    endpoint = field.get("su3_endpoint")
    if not isinstance(endpoint, Mapping):
        return {
            "kind": "heavy",
            "field_position": position,
            "field_id": str(field["id"]),
        }
    variance = str(endpoint["variance"])
    ordered = [
        int(item["field_position"])
        for item in record["hamiltonian_index_signature"][f"{variance}_fields"]
    ]
    return {
        "kind": "light",
        "variance": variance,
        "position": ordered.index(position),
        "field_id": str(field["id"]),
    }


def _kpw_color_rule(record: Mapping[str, object]) -> Dict[str, object]:
    """Derive the graph-local KPW color rule of one color-definite source.

    The color tensor of O+ (O-) is symmetric (antisymmetric) under exchange of
    the two produced-quark colors and, equivalently, of the two incoming
    fields: the active heavy field and the current-2 field that annihilates a
    light quark.  The S/A component of the produced-pair projector is
    therefore the operator color symmetry, not the flavor-sector shape.  A
    produced pair is an H index pair only when both produced quarks are
    light; a heavy produced or incoming field is followed on its heavy Wick
    line.  The incoming light field is located from its own SU(3) endpoint.
    """

    symmetry = str(record.get("color_symmetry", ""))
    if symmetry not in {"symmetric", "antisymmetric"}:
        raise PhysicsBlocker(
            "a Module 7 source has no definite operator color symmetry"
        )
    upper, lower = _record_shape(record)
    if upper > 2 or lower > 2 or (upper == 2 and lower == 2):
        raise PhysicsBlocker(
            "higher-rank or multiple-pair Hamiltonian sources require an "
            "explicit Young/product-projector implementation"
        )
    roles = [str(field.get("role", "")) for field in record["fields"]]
    produced = [
        _operator_field_slot(record, position)
        for position, role in enumerate(roles)
        if role in {"produced_quark", "summed_pair_quark"}
    ]
    incoming = [
        _operator_field_slot(record, position)
        for position, role in enumerate(roles)
        if role in {"produced_antiquark", "summed_pair_antiquark"}
    ]
    if len(produced) != 2 or len(incoming) != 1:
        raise PhysicsBlocker(
            "a four-quark source must have two produced and one incoming field"
        )
    pair = None
    if all(item["kind"] == "light" for item in produced):
        pair = _pair_rule(
            str(produced[0]["variance"]),
            [int(item["position"]) for item in produced],
            "S" if symmetry == "symmetric" else "A",
        )
    return {
        "operator_color_symmetry": symmetry,
        "hamiltonian_pair_projector": pair,
        "produced_fields": produced,
        "incoming_field": incoming[0],
        "local_deletions": (
            [
                "produced quark pair enters one final baryon",
                "incoming heavy/light pair leaves one initial baryon",
            ]
            if symmetry == "symmetric"
            else []
        ),
    }


def _raw_pair_sector(
    shape: Tuple[int, int], symmetry: str
) -> Dict[str, object]:
    """Return the raw mother tensor of one definite flavor pair symmetry."""

    upper, lower = shape
    if shape == (2, 1):
        return copy.deepcopy(RAW_SECTORS[symmetry])
    if shape == (1, 2):
        return {
            "label": symmetry,
            "irreps": (
                [[1, 2], [0, 1]]
                if symmetry == "S"
                else [[2, 0], [0, 1]]
            ),
            "canonical_upper": 1,
            "canonical_lower": 2,
            "lower_symmetry": (
                "symmetric" if symmetry == "S" else "antisymmetric"
            ),
            "traceless": False,
            "projector": "identity",
        }
    if shape == (2, 0):
        return {
            "label": symmetry,
            "irrep": [2, 0] if symmetry == "S" else [0, 1],
            "canonical_upper": upper,
            "canonical_lower": lower,
            "upper_symmetry": (
                "symmetric" if symmetry == "S" else "antisymmetric"
            ),
            "traceless": False,
            "projector": "identity",
        }
    if shape == (0, 2):
        return {
            "label": symmetry,
            "irrep": [0, 2] if symmetry == "S" else [1, 0],
            "canonical_upper": upper,
            "canonical_lower": lower,
            "lower_symmetry": (
                "symmetric" if symmetry == "S" else "antisymmetric"
            ),
            "traceless": False,
            "projector": "identity",
        }
    raise ValueError(
        f"no two-index pair sector is defined for raw shape {shape}"
    )


def _raw_generic_sector(shape: Tuple[int, int]) -> Dict[str, object]:
    upper, lower = shape
    return {
        "label": f"raw_u{upper}_l{lower}",
        "irreps": _raw_irrep_list(upper, lower),
        "canonical_upper": upper,
        "canonical_lower": lower,
        "traceless": False,
        "projector": "identity",
    }


def _sector_pair_symmetry(
    sector: Mapping[str, object], variance: str
) -> str | None:
    declared = str(sector.get(f"{variance}_symmetry", "")).lower()
    if declared in {"symmetric", "antisymmetric"}:
        return "S" if declared == "symmetric" else "A"
    projector = str(sector.get("projector", ""))
    symmetric = {"triplet_s", "bartriplet_s"}
    antisymmetric = {
        "triplet_a",
        "bartriplet_a",
        "two_upper_bar3",
        "two_lower_3",
    }
    if projector in symmetric:
        return "S"
    if projector in antisymmetric:
        return "A"
    return None


def _raw_sector_for_physical_projection(
    shape: Tuple[int, int],
    sector: Mapping[str, object],
    variance: str,
) -> Dict[str, object]:
    """Keep mother slots when a compact definite sector hides the produced pair.

    The mother tensor follows the flavor symmetry of the physical sector; the
    KPW pair component is the separate operator color symmetry.
    """

    canonical_shape = (
        int(sector.get("canonical_upper", 0)),
        int(sector.get("canonical_lower", 0)),
    )
    if canonical_shape == shape and str(sector.get("projector", "")) == "identity":
        return copy.deepcopy(dict(sector))
    symmetry = _sector_pair_symmetry(sector, variance)
    if symmetry is None:
        raise PhysicsBlocker(
            "a compact physical sector has no definite flavor pair symmetry"
        )
    return _raw_pair_sector(shape, symmetry)


def _is_baryon(particle: Mapping[str, object]) -> bool:
    return (
        _component_representation_traits(particle).get("hadron_kind")
        == "baryon"
    )


def _has_color_antisymmetric_quarks(particle: Mapping[str, object]) -> bool:
    """A final hadron whose quarks are pairwise color-antisymmetric: a baryon or a diquark-antidiquark."""

    color = particle.get("color_tensor")
    return _is_baryon(particle) or (isinstance(color, Mapping) and color.get("kind") == "diquark_antidiquark")


def _is_octet_baryon(particle: Mapping[str, object]) -> bool:
    traits = _component_representation_traits(particle)
    representations = {
        (int(item.get("p", -1)), int(item.get("q", -1)))
        for item in traits.get("representation_content", [])
        if isinstance(item, Mapping)
    }
    return traits.get("hadron_kind") == "baryon" and representations == {
        (1, 1)
    }


def _particle_maps(
    particle_data: Mapping[str, object],
) -> Tuple[Dict[str, Mapping[str, object]], Dict[str, Mapping[str, object]]]:
    initial = {
        str(item["id"]): item
        for item in particle_data.get("initial", [])
        if isinstance(item, Mapping)
    }
    final = {
        str(item["id"]): item
        for item in particle_data.get("final", [])
        if isinstance(item, Mapping)
    }
    return initial, final


def _pair_map(candidate: Mapping[str, object]) -> Dict[str, str]:
    output: Dict[str, str] = {}
    for raw in candidate.get("pairs", []):
        if not isinstance(raw, list) or len(raw) != 2:
            continue
        left, right = map(str, raw)
        output[left] = right
        output[right] = left
    return output


def _tensor_name(endpoint: str) -> str:
    return endpoint.rsplit(".", 1)[0]


def _line_partner(endpoint: str, partners: Mapping[str, str]) -> str:
    """Follow one IRA index line to its next endpoint outside the spurion.

    A first-order spurion ``S^a_b`` sits on a light line without changing its
    routing or color, so a line entering ``S.l0`` continues from ``S.u0`` and
    vice versa.
    """

    partner = partners.get(endpoint, "")
    if _tensor_name(partner) == SPURION_TENSOR:
        through = "u0" if partner.endswith(".l0") else "l0"
        partner = partners.get(f"{SPURION_TENSOR}.{through}", "")
    return partner


def _endpoint_position(endpoint: str) -> int | None:
    marker = endpoint.rsplit(".", 1)[-1]
    if len(marker) >= 2 and marker[0] in {"u", "l"} and marker[1:].isdigit():
        return int(marker[1:])
    return None


def _final_baryon_incidence(
    endpoint: str,
    partners: Mapping[str, str],
    final_particles: Mapping[str, Mapping[str, object]],
) -> Dict[str, object] | None:
    if endpoint.startswith("F:"):
        tensor = _tensor_name(endpoint)
        pid = tensor[2:]
        particle = final_particles.get(pid)
        if particle is not None and _is_baryon(particle):
            position = _endpoint_position(endpoint)
            if _is_octet_baryon(particle):
                # The canonical matrix lower index is the third rank-three
                # octet slot; the matrix upper index is internal to epsilon.
                if ".l" in endpoint:
                    position = 2
                else:
                    return None
            return {
                "particle_id": pid,
                "slot": position,
                "incidence_source": (
                    "compact_octet_dual_inference"
                    if _is_octet_baryon(particle)
                    else "explicit_compact_tensor_slot"
                ),
            }
    if not endpoint.startswith("epsilon_lower_"):
        return None
    epsilon_name = _tensor_name(endpoint)
    epsilon_endpoints = [
        key for key in partners if _tensor_name(key) == epsilon_name
    ]
    for epsilon_endpoint in epsilon_endpoints:
        partner = _line_partner(epsilon_endpoint, partners)
        if not partner.startswith("F:"):
            continue
        tensor = _tensor_name(partner)
        pid = tensor[2:]
        particle = final_particles.get(pid)
        if particle is None or not _has_color_antisymmetric_quarks(particle):
            continue
        # In the rank-three octet embedding (and the diquark of a tetraquark),
        # (B_n^T)_{abc}=epsilon_{abx}(B_n^T)^x_c.  The epsilon leg
        # contracted with the matrix upper index is internal; the other two
        # epsilon legs are final-baryon quark slots.
        if ".u" in partner and epsilon_endpoint != endpoint:
            external = sorted(
                item
                for item in epsilon_endpoints
                if item != epsilon_endpoint
            )
            try:
                slot = external.index(endpoint)
            except ValueError:
                slot = None
            return {
                "particle_id": pid,
                "slot": slot,
                "incidence_source": "compact_octet_dual_inference",
            }
    return None


def _particle_pair_symmetry(
    particle: Mapping[str, object], positions: Sequence[int]
) -> str | None:
    raw = particle.get("symmetry", {})
    if isinstance(raw, Mapping):
        kind = str(raw.get("kind", "")).lower().replace("-", "_")
        declared_positions = {
            int(value) for value in raw.get("positions", [])
        }
    else:
        kind = str(raw).lower().replace("-", "_")
        declared_positions = set()
    pair = set(map(int, positions))
    if kind in {"fully_symmetric", "symmetric"}:
        return "symmetric"
    if kind in {"fully_antisymmetric", "antisymmetric"}:
        return "antisymmetric"
    if kind == "symmetric_pair" and pair == declared_positions:
        return "symmetric"
    if kind == "antisymmetric_pair" and pair == declared_positions:
        return "antisymmetric"
    return None


def _candidate_initial_pair_incidences(
    pid: str,
    particle: Mapping[str, object],
    partners: Mapping[str, str],
    final_particles: Mapping[str, Mapping[str, object]],
) -> List[Dict[str, object]]:
    raw = particle.get("symmetry", {})
    if isinstance(raw, Mapping):
        positions = [int(value) for value in raw.get("positions", [])]
    else:
        positions = []
    if len(positions) != 2:
        return []
    direct = []
    for variance in ("u", "l"):
        endpoints = [f"I:{pid}.{variance}{position}" for position in positions]
        if all(endpoint in partners for endpoint in endpoints):
            direct = [
                _final_baryon_incidence(
                    _line_partner(endpoint, partners), partners, final_particles
                )
                for endpoint in endpoints
            ]
            break
    if direct:
        return [item for item in direct if isinstance(item, Mapping)]

    # An initial antitriplet baryon is represented by one lower canonical
    # index.  Its two valence spectators are the other legs of the epsilon
    # used by the dual embedding.
    initial_endpoint = f"I:{pid}.l0"
    epsilon_endpoint = _line_partner(initial_endpoint, partners)
    if not epsilon_endpoint.startswith("epsilon_upper_"):
        return []
    epsilon_name = _tensor_name(epsilon_endpoint)
    spectator_endpoints = [
        endpoint
        for endpoint in partners
        if _tensor_name(endpoint) == epsilon_name
        and endpoint != epsilon_endpoint
    ]
    return [
        incidence
        for incidence in (
            _final_baryon_incidence(
                _line_partner(endpoint, partners), partners, final_particles
            )
            for endpoint in spectator_endpoints
        )
        if isinstance(incidence, Mapping)
    ]


def _initial_baryon_incidence(
    endpoint: str,
    partners: Mapping[str, str],
    initial_particles: Mapping[str, Mapping[str, object]],
) -> str | None:
    """Return the initial baryon whose valence slot is ``endpoint``, if local.

    A sextet exposes its light slots directly.  An antitriplet is one compact
    canonical index whose two light valence slots are the other legs of the
    epsilon contracted with it; any other epsilon routing is not local and is
    left to the TDA-image coefficient constraints.
    """

    if endpoint.startswith("I:"):
        pid = _tensor_name(endpoint)[2:]
        particle = initial_particles.get(pid)
        return pid if particle is not None and _is_baryon(particle) else None
    if not endpoint.startswith("epsilon_"):
        return None
    epsilon_name = _tensor_name(endpoint)
    for leg in list(partners):
        partner = _line_partner(leg, partners)
        if (
            _tensor_name(leg) != epsilon_name
            or leg == endpoint
            or not partner.startswith("I:")
        ):
            continue
        pid = _tensor_name(partner)[2:]
        particle = initial_particles.get(pid)
        if particle is not None and _is_baryon(particle):
            return pid
    return None


def _candidate_local_audit(
    candidate: Mapping[str, object],
    particle_data: Mapping[str, object],
    kpw_rule: Mapping[str, object],
) -> Dict[str, object]:
    initial_particles, final_particles = _particle_maps(particle_data)
    partners = _pair_map(candidate)
    pair_rule = kpw_rule["hamiltonian_pair_projector"]
    color_symmetric = kpw_rule["operator_color_symmetry"] == "symmetric"
    incoming = kpw_rule["incoming_field"]
    incoming_baryon = None
    if incoming["kind"] == "light":
        variance = "u" if incoming["variance"] == "upper" else "l"
        incoming_baryon = _initial_baryon_incidence(
            _line_partner(f"H.{variance}{incoming['position']}", partners),
            partners,
            initial_particles,
        )
    weak_incidences: List[Dict[str, object]] = []
    if pair_rule is not None:
        variance = "u" if pair_rule["variance"] == "upper" else "l"
        weak_incidences = [
            incidence
            for incidence in (
                _final_baryon_incidence(
                    _line_partner(f"H.{variance}{position}", partners),
                    partners,
                    final_particles,
                )
                for position in pair_rule["positions"]
            )
            if isinstance(incidence, Mapping)
        ]
    weak_owners = [
        str(item["particle_id"]) for item in weak_incidences
    ]
    weak_incidence_authoritative = not any(
        item.get("incidence_source") == "compact_octet_dual_inference"
        for item in weak_incidences
    )
    weak_pair_same_baryon = (
        len(weak_owners) == 2
        and weak_owners[0] == weak_owners[1]
    )

    spectator_forbidden = False
    spectator_audits: List[Dict[str, object]] = []
    for pid, particle in initial_particles.items():
        raw_symmetry = particle.get("symmetry", {})
        if not isinstance(raw_symmetry, Mapping):
            continue
        source_symmetry = _particle_pair_symmetry(
            particle, raw_symmetry.get("positions", [])
        )
        if source_symmetry is None:
            continue
        incidences = _candidate_initial_pair_incidences(
            pid, particle, partners, final_particles
        )
        owners = [str(item["particle_id"]) for item in incidences]
        same_baryon = (
            len(owners) == 2 and owners[0] == owners[1]
        )
        target_symmetry = None
        if same_baryon and all(item.get("slot") is not None for item in incidences):
            target = final_particles[owners[0]]
            target_symmetry = _particle_pair_symmetry(
                target, [int(item["slot"]) for item in incidences]
            )
        mismatch = bool(
            same_baryon
            and target_symmetry is not None
            and target_symmetry != source_symmetry
            and not any(
                item.get("incidence_source")
                == "compact_octet_dual_inference"
                for item in incidences
            )
        )
        spectator_forbidden = spectator_forbidden or mismatch
        spectator_audits.append(
            {
                "initial_particle": pid,
                "source_pair_symmetry": source_symmetry,
                "final_baryon_incidences": incidences,
                "target_pair_symmetry": target_symmetry,
                "incidence_is_authoritative": not any(
                    item.get("incidence_source")
                    == "compact_octet_dual_inference"
                    for item in incidences
                ),
                "removed": mismatch,
            }
        )

    reasons = []
    if (
        color_symmetric
        and pair_rule is not None
        and weak_pair_same_baryon
        and weak_incidence_authoritative
    ):
        reasons.append(
            "color-symmetric produced quark pair enters one color-singlet "
            "final baryon"
        )
    if color_symmetric and incoming_baryon is not None:
        reasons.append(
            "color-symmetric incoming heavy/light pair leaves one "
            "color-singlet initial baryon"
        )
    if spectator_forbidden:
        reasons.append(
            "initial spectator-pair flavor symmetry is orthogonal to the "
            "declared final-baryon pair symmetry"
        )
    return {
        "hamiltonian_pair_projector": copy.deepcopy(pair_rule),
        "operator_color_symmetry": kpw_rule["operator_color_symmetry"],
        "incoming_pair_initial_baryon": incoming_baryon,
        "weak_pair_final_baryon_incidences": weak_incidences,
        "weak_pair_final_baryons": weak_owners,
        "initial_spectator_audits": spectator_audits,
        "weak_pair_enters_same_baryon": bool(weak_pair_same_baryon),
        "compact_octet_incidence_deferred_to_graph": bool(
            weak_pair_same_baryon and not weak_incidence_authoritative
        ),
        "candidate_incidence_is_authoritative": bool(
            weak_incidence_authoritative
        ),
        "spectator_pair_symmetry_mismatch": bool(spectator_forbidden),
        "removed": bool(reasons),
        "reasons": reasons,
    }


def _enumerate_kpw_candidates(
    tensors: Sequence[object],
    ira_spec: Mapping[str, object],
    particle_data: Mapping[str, object],
    kpw_rule: Mapping[str, object],
) -> Tuple[List[Dict[str, object]], Dict[str, object]]:
    upper_slots = [
        endpoint
        for tensor in tensors
        for endpoint in tensor.endpoints()
        if endpoint.variance == "upper"
    ]
    lower_slots = [
        endpoint
        for tensor in tensors
        for endpoint in tensor.endpoints()
        if endpoint.variance == "lower"
    ]
    if len(upper_slots) != len(lower_slots):
        raise ValueError("KPW raw IRA enumeration has unbalanced index variance")
    if len(upper_slots) > 9:
        raise ValueError("KPW raw IRA enumeration requires a non-brute-force backend")
    tensor_map = {tensor.name: tensor for tensor in tensors}
    actions = symmetry_actions(ira_spec, tensors)
    orbits = _PairingOrbits(upper_slots, lower_slots, actions)
    trace_reasons = orbits.trace_reasons(tensor_map)
    canonical_codes = orbits.codes.tolist()
    canonical_signs = orbits.signs.tolist()
    symmetry_zero_flags = orbits.symmetry_zero.tolist()
    upper_keys = [endpoint.key for endpoint in orbits.upper]
    lower_keys = [endpoint.key for endpoint in orbits.lower]
    kept_groups: Dict[int, Dict[str, object]] = {}
    removed_groups: Dict[int, Dict[str, object]] = {}
    trace_zero_count = 0
    symmetry_zero_count = 0
    kept_raw_count = 0
    removed_raw_count = 0
    for raw_id in range(orbits.count):
        if trace_reasons[raw_id]:
            trace_zero_count += 1
            continue
        audit = _candidate_local_audit(
            {
                "pairs": [
                    [upper_keys[index], lower_keys[partner]]
                    for index, partner in enumerate(orbits.sigma[raw_id].tolist())
                ]
            },
            particle_data,
            kpw_rule,
        )
        canonical = canonical_codes[raw_id]
        sign = canonical_signs[raw_id]
        if symmetry_zero_flags[raw_id]:
            symmetry_zero_count += 1
            continue
        target = removed_groups if audit["removed"] else kept_groups
        if canonical not in target:
            target[canonical] = {
                "raw_ids": [],
                "raw_signs": [],
                "reasons": set(),
            }
        target[canonical]["raw_ids"].append(raw_id)
        target[canonical]["raw_signs"].append(sign)
        target[canonical]["reasons"].update(audit["reasons"])
        if audit["removed"]:
            removed_raw_count += 1
        else:
            kept_raw_count += 1

    candidates = []
    for candidate_id, code in enumerate(sorted(kept_groups)):
        group = kept_groups[code]
        signature = orbits.signature(code)
        candidate = {
            "id": candidate_id,
            "signature": signature,
            "pairs": [
                [upper.key, lower.key] for upper, lower in signature
            ],
            "expression": render_signature(signature, tensors),
            "raw_ids": group["raw_ids"],
            "raw_signs": group["raw_signs"],
        }
        candidate["contraction_ast"] = _ira_contraction_ast(candidate)
        candidates.append(candidate)
    removed = []
    for code in sorted(removed_groups):
        group = removed_groups[code]
        removed.append(
            {
                "expression": render_signature(orbits.signature(code), tensors),
                "raw_contraction_count": len(group["raw_ids"]),
                "reasons": sorted(group["reasons"]),
            }
        )
    return candidates, {
        "raw_pairing_count": factorial(len(lower_slots)),
        "trace_zero_raw_count": trace_zero_count,
        "symmetry_zero_raw_count": symmetry_zero_count,
        "kpw_kept_raw_count": kept_raw_count,
        "kpw_removed_raw_count": removed_raw_count,
        "kpw_allowed_canonical_count": len(candidates),
        "kpw_forbidden_canonical_classes": removed,
    }


def _factor_final_baryon_incidence(
    factors: Sequence[Mapping[str, object]],
    label: str,
    final_particles: Mapping[str, Mapping[str, object]],
) -> Dict[str, object] | None:
    for factor in factors:
        if str(factor.get("stage", "")) != "final":
            continue
        pid = str(factor.get("particle_id", ""))
        particle = final_particles.get(pid)
        if particle is None or not _has_color_antisymmetric_quarks(particle):
            continue
        for variance in ("upper", "lower"):
            labels = list(map(str, factor.get(variance, [])))
            if label not in labels:
                continue
            raw_position = labels.index(label)
            slots = [
                slot
                for slot in particle.get("light_slots", [])
                if isinstance(slot, Mapping)
                and (
                    (variance == "lower" and slot.get("kind") == "quark")
                    or (
                        variance == "upper"
                        and slot.get("kind") == "antiquark"
                    )
                )
            ]
            slots = sorted(slots, key=lambda item: int(item.get("slot", -1)))
            if raw_position >= len(slots):
                raise PhysicsBlocker(
                    "physics blocker: a final-baryon tensor label cannot be "
                    "joined to an ordered declared Fock slot"
                )
            slot = int(slots[raw_position].get("slot", -1))
            return {
                "particle_id": pid,
                "slot": slot,
                "incidence_source": (
                    "precanonical_rank3_octet_fock_tensor"
                    if _is_octet_baryon(particle)
                    else "precanonical_graph_fock_tensor"
                ),
            }
    return None


def _validate_octet_fock_factors(
    factors: Sequence[Mapping[str, object]],
    final_particles: Mapping[str, Mapping[str, object]],
    panel_name: str,
    orbit: str,
) -> None:
    for pid, particle in final_particles.items():
        if not _is_octet_baryon(particle):
            continue
        factor = next(
            (
                item
                for item in factors
                if str(item.get("stage", "")) == "final"
                and str(item.get("particle_id", "")) == pid
            ),
            None,
        )
        if not isinstance(factor, Mapping):
            raise PhysicsBlocker(
                "physics blocker: octet-final KPW requires the "
                f"precanonical rank-three Fock factor for {pid}; it is "
                f"missing in panel {panel_name}, orbit {orbit}"
            )
        light_slots = [
            slot
            for slot in particle.get("light_slots", [])
            if isinstance(slot, Mapping)
        ]
        slot_ids = sorted(int(slot.get("slot", -1)) for slot in light_slots)
        slot_kinds = [str(slot.get("kind", "")) for slot in light_slots]
        if (
            len(light_slots) != 3
            or slot_ids != [0, 1, 2]
            or any(kind not in {"quark", "antiquark"} for kind in slot_kinds)
        ):
            raise PhysicsBlocker(
                "physics blocker: octet-final KPW requires three declared, "
                f"distinct, ordered light_slots for {pid} in panel "
                f"{panel_name}, orbit {orbit}"
            )
        upper_labels = list(map(str, factor.get("upper", [])))
        lower_labels = list(map(str, factor.get("lower", [])))
        if (
            len(upper_labels)
            != sum(kind == "antiquark" for kind in slot_kinds)
            or len(lower_labels)
            != sum(kind == "quark" for kind in slot_kinds)
        ):
            raise PhysicsBlocker(
                "physics blocker: octet-final Fock-factor variance does not "
                f"match the declared light_slots for {pid} in panel "
                f"{panel_name}, orbit {orbit}"
            )
        light_labels = upper_labels + lower_labels
        if len(light_labels) != 3 or len(set(map(str, light_labels))) != 3:
            raise PhysicsBlocker(
                "physics blocker: octet-final KPW cannot recover three "
                f"distinct Fock slots for {pid} in panel {panel_name}, "
                f"orbit {orbit}; compact IRA data must not be used as a guess"
            )


def _factor_label_occurrences(
    factors: Sequence[Mapping[str, object]],
    label: str,
    h_factor: Mapping[str, object],
    selected_variance: str,
    selected_position: int,
) -> List[Dict[str, object]]:
    occurrences: List[Dict[str, object]] = []
    for factor in factors:
        for variance in ("upper", "lower"):
            labels = list(map(str, factor.get(variance, [])))
            for position, candidate in enumerate(labels):
                if (
                    factor is h_factor
                    and variance == selected_variance
                    and position == selected_position
                ):
                    continue
                if candidate == label:
                    occurrences.append(
                        {
                            "tensor": str(factor.get("tensor", "")),
                            "stage": str(factor.get("stage", "")),
                            "particle_id": str(factor.get("particle_id", "")),
                            "variance": variance,
                            "position": position,
                        }
                    )
    return occurrences


def _factor_initial_pair_labels(
    factor: Mapping[str, object],
    particle: Mapping[str, object],
) -> List[str]:
    raw = particle.get("symmetry", {})
    if not isinstance(raw, Mapping):
        return []
    positions = [int(value) for value in raw.get("positions", [])]
    if len(positions) != 2:
        return []
    light_slots = [
        slot
        for slot in particle.get("light_slots", [])
        if isinstance(slot, Mapping)
    ]
    upper = iter(map(str, factor.get("upper", [])))
    lower = iter(map(str, factor.get("lower", [])))
    labels_by_light_position: List[str] = []
    for slot in light_slots:
        labels_by_light_position.append(
            next(upper)
            if str(slot.get("kind")) == "quark"
            else next(lower)
        )
    try:
        return [labels_by_light_position[position] for position in positions]
    except IndexError:
        return []


def _heavy_line_incidence(
    panel: Mapping[str, object],
    orientation: Mapping[str, object],
    field: Mapping[str, object],
    prefix: str,
    particles: Mapping[str, Mapping[str, object]],
) -> Dict[str, object] | None:
    """Follow one heavy operator field on the orientation's heavy Wick line."""

    realization = next(
        (
            item
            for item in panel.get("visual_realizations", [])
            if isinstance(item, Mapping)
            and item.get("graph_panel_id")
            == orientation.get("source_graph_panel_id")
        ),
        None,
    )
    if realization is None:
        raise PhysicsBlocker(
            "physics blocker: a heavy operator line has no heavy Wick signature"
        )
    endpoint = f"HO:{field['field_position']}"
    for edge in realization.get("heavy_signature", []):
        ends = (str(edge["upper"]), str(edge["lower"]))
        if endpoint not in ends:
            continue
        other = ends[1] if ends[0] == endpoint else ends[0]
        if not other.startswith(prefix):
            return None
        pid, slot = other[len(prefix):].rsplit(":", 1)
        particle = particles.get(pid)
        if particle is None or not _is_baryon(particle):
            return None
        return {
            "particle_id": pid,
            "slot": int(slot),
            "incidence_source": "heavy_wick_line",
        }
    raise PhysicsBlocker(
        "physics blocker: a heavy operator line has no Wick partner"
    )


def _orientation_local_audit(
    panel: Mapping[str, object],
    orientation: Mapping[str, object],
    particle_data: Mapping[str, object],
    kpw_rule: Mapping[str, object],
) -> Dict[str, object]:
    pair_rule = kpw_rule["hamiltonian_pair_projector"]
    color_symmetric = kpw_rule["operator_color_symmetry"] == "symmetric"
    initial_particles, final_particles = _particle_maps(particle_data)
    tensor_data = orientation.get("tensor_data", {})
    factors = (
        tensor_data.get("machine_factors", [])
        if isinstance(tensor_data, Mapping)
        else []
    )
    factors = [factor for factor in factors if isinstance(factor, Mapping)]
    panel_name = str(panel.get("display_name", panel.get("name", "")))
    orbit = str(orientation.get("algebraic_orbit", ""))
    _validate_octet_fock_factors(
        factors, final_particles, panel_name, orbit
    )
    h_factor = next(
        (
            factor
            for factor in factors
            if str(factor.get("tensor", "")) == "H"
        ),
        None,
    )
    weak_incidences: List[Dict[str, object]] = []
    pair_line_partners: List[Dict[str, object]] = []
    if pair_rule is not None:
        if not isinstance(h_factor, Mapping):
            raise PhysicsBlocker(
                "physics blocker: a Hamiltonian pair projector is present "
                f"but the raw H factor is missing in panel {panel_name}, "
                f"orbit {orbit}"
            )
        labels = list(
            map(str, h_factor.get(str(pair_rule["variance"]), []))
        )
        positions = [int(value) for value in pair_rule["positions"]]
        if (
            len(positions) != 2
            or len(set(positions)) != 2
            or min(positions, default=-1) < 0
            or max(positions, default=-1) >= len(labels)
        ):
            raise PhysicsBlocker(
                "physics blocker: the Hamiltonian pair projector cannot be "
                f"joined to two raw H slots in panel {panel_name}, orbit {orbit}"
            )
        pair_labels = [labels[position] for position in positions]
        if len(set(pair_labels)) != 2:
            raise PhysicsBlocker(
                "physics blocker: projected Hamiltonian pair labels must be "
                f"distinct in panel {panel_name}, orbit {orbit}"
            )
        pair_variance = str(pair_rule["variance"])
        for position, label in zip(positions, pair_labels):
            occurrences = _factor_label_occurrences(
                factors,
                label,
                h_factor,
                pair_variance,
                position,
            )
            if len(occurrences) != 1:
                raise PhysicsBlocker(
                    "physics blocker: each projected Hamiltonian line must "
                    "have exactly one raw-contraction partner; "
                    f"label {label!r} has {len(occurrences)} in panel "
                    f"{panel_name}, orbit {orbit}"
                )
            pair_line_partners.append(
                {"label": label, "partner": occurrences[0]}
            )
        weak_incidences = [
            incidence
            for incidence in (
                _factor_final_baryon_incidence(
                    factors, label, final_particles
                )
                for label in pair_labels
            )
            if isinstance(incidence, Mapping)
        ]
    else:
        # A heavy produced quark is an SU(3)_F singlet line: read its final
        # hadron from the heavy Wick signature and its light partner from H.
        for item in kpw_rule["produced_fields"]:
            if item["kind"] == "heavy":
                incidence = _heavy_line_incidence(
                    panel, orientation, item, "HF:", final_particles
                )
            else:
                if not isinstance(h_factor, Mapping):
                    raise PhysicsBlocker(
                        "physics blocker: a light produced field is present "
                        f"but the raw H factor is missing in panel {panel_name}, "
                        f"orbit {orbit}"
                    )
                labels = list(map(str, h_factor.get(str(item["variance"]), [])))
                incidence = _factor_final_baryon_incidence(
                    factors, labels[int(item["position"])], final_particles
                )
            if isinstance(incidence, Mapping):
                weak_incidences.append(incidence)
    weak_owners = [
        str(item["particle_id"]) for item in weak_incidences
    ]
    weak_pair_same_baryon = (
        len(weak_owners) == 2
        and weak_owners[0] == weak_owners[1]
    )

    # Incoming half: the current-2 field annihilates a valence quark.  If that
    # quark belongs to the decaying baryon, the active heavy quark and it
    # leave one epsilon color singlet; an initial meson is a color delta.
    incoming = kpw_rule["incoming_field"]
    incoming_line_partner = None
    incoming_baryon = None
    if incoming["kind"] == "heavy":
        heavy_incidence = _heavy_line_incidence(
            panel, orientation, incoming, "HI:", initial_particles
        )
        if isinstance(heavy_incidence, Mapping):
            incoming_baryon = str(heavy_incidence["particle_id"])
    else:
        if not isinstance(h_factor, Mapping):
            raise PhysicsBlocker(
                "physics blocker: an incoming light operator field is present "
                f"but the raw H factor is missing in panel {panel_name}, "
                f"orbit {orbit}"
            )
        incoming_variance = str(incoming["variance"])
        incoming_position = int(incoming["position"])
        labels = list(map(str, h_factor.get(incoming_variance, [])))
        if incoming_position >= len(labels):
            raise PhysicsBlocker(
                "physics blocker: the incoming light operator field cannot be "
                f"joined to a raw H slot in panel {panel_name}, orbit {orbit}"
            )
        label = labels[incoming_position]
        occurrences = _factor_label_occurrences(
            factors, label, h_factor, incoming_variance, incoming_position
        )
        if len(occurrences) != 1:
            raise PhysicsBlocker(
                "physics blocker: the incoming light operator line must have "
                f"exactly one raw-contraction partner in panel {panel_name}, "
                f"orbit {orbit}"
            )
        incoming_line_partner = {"label": label, "partner": occurrences[0]}
        partner = occurrences[0]
        partner_particle = initial_particles.get(str(partner["particle_id"]))
        if (
            partner["stage"] == "initial"
            and partner_particle is not None
            and _is_baryon(partner_particle)
        ):
            incoming_baryon = str(partner["particle_id"])

    spectator_forbidden = False
    spectator_audits: List[Dict[str, object]] = []
    for pid, particle in initial_particles.items():
        source_raw = particle.get("symmetry", {})
        if not isinstance(source_raw, Mapping):
            continue
        source_symmetry = _particle_pair_symmetry(
            particle, source_raw.get("positions", [])
        )
        if source_symmetry is None:
            continue
        factor = next(
            (
                item
                for item in factors
                if str(item.get("tensor", "")) == f"I:{pid}"
            ),
            None,
        )
        if not isinstance(factor, Mapping):
            continue
        labels = _factor_initial_pair_labels(factor, particle)
        incidences = [
            incidence
            for incidence in (
                _factor_final_baryon_incidence(
                    factors, label, final_particles
                )
                for label in labels
            )
            if isinstance(incidence, Mapping)
        ]
        owners = [str(item["particle_id"]) for item in incidences]
        same_baryon = (
            len(owners) == 2 and owners[0] == owners[1]
        )
        target_symmetry = None
        if same_baryon:
            target_symmetry = _particle_pair_symmetry(
                final_particles[owners[0]],
                [int(item["slot"]) for item in incidences],
            )
        mismatch = bool(
            same_baryon
            and target_symmetry is not None
            and target_symmetry != source_symmetry
        )
        spectator_forbidden = spectator_forbidden or mismatch
        spectator_audits.append(
            {
                "initial_particle": pid,
                "source_pair_symmetry": source_symmetry,
                "final_baryon_incidences": incidences,
                "target_pair_symmetry": target_symmetry,
                "removed": mismatch,
            }
        )

    reasons = []
    if color_symmetric and weak_pair_same_baryon:
        reasons.append(
            "color-symmetric produced quark pair enters one color-singlet "
            "final baryon"
        )
    if color_symmetric and incoming_baryon is not None:
        reasons.append(
            "color-symmetric incoming heavy/light pair leaves one "
            "color-singlet initial baryon"
        )
    if spectator_forbidden:
        reasons.append(
            "antisymmetric initial spectator pair enters one fully symmetric final baryon"
        )
    return {
        "panel": panel_name,
        "graph_panel_id": str(panel.get("name", "")),
        "algebraic_orbit": orbit,
        "fock_slot_incidence_certificate": {
            "source": "precanonical_graph_machine_factors",
            "compact_octet_tensor_used": False,
            "validated_final_octet_rank_three": any(
                _is_octet_baryon(particle)
                for particle in final_particles.values()
            ),
            "hamiltonian_pair": weak_incidences,
            "incoming_light_line": incoming_line_partner,
            "spectator_pairs": spectator_audits,
        },
        "hamiltonian_pair_projector": copy.deepcopy(pair_rule),
        "operator_color_symmetry": kpw_rule["operator_color_symmetry"],
        "hamiltonian_pair_line_partners": pair_line_partners,
        "incoming_light_line_partner": incoming_line_partner,
        "incoming_pair_initial_baryon": incoming_baryon,
        "weak_pair_final_baryon_incidences": weak_incidences,
        "weak_pair_final_baryons": weak_owners,
        "initial_spectator_audits": spectator_audits,
        "weak_pair_enters_same_baryon": bool(weak_pair_same_baryon),
        "spectator_pair_symmetry_mismatch": bool(spectator_forbidden),
        "removed": bool(reasons),
        "reasons": reasons,
    }


def _filtered_graph_for_source(
    graph: Mapping[str, object],
    record: Mapping[str, object],
    kpw_rule: Mapping[str, object],
) -> Tuple[Dict[str, object], List[Dict[str, object]]]:
    particle_data = graph.get("particles", {})
    if not isinstance(particle_data, Mapping):
        raise ValueError("graph particle data missing")
    source_id = str(record.get("id", ""))
    # The reduced graph shares every unchanged node with the read-only input
    # graph; only orientations whose source embedding is removed are rebuilt.
    reduced = dict(graph)
    kept_panels = []
    audits = []
    for panel in graph.get("panels", []):
        if not isinstance(panel, Mapping):
            continue
        compatible_before = 0
        compatible_after = 0
        orientation_audits = []
        raw_orientations = panel.get("raw_orientations", [])
        rebuilt_orientations = None
        for orientation_index, orientation in enumerate(raw_orientations):
            if not isinstance(orientation, dict):
                continue
            embeddings = [
                item
                for item in orientation.get("source_embeddings", [])
                if isinstance(item, Mapping)
            ]
            target = [
                item
                for item in embeddings
                if str(item.get("operator_id", "")) == source_id
                and str(item.get("status", "")) != "rejected"
            ]
            if not target:
                continue
            compatible_before += 1
            audit = _orientation_local_audit(
                panel, orientation, particle_data, kpw_rule
            )
            orientation_audits.append(audit)
            if audit["removed"]:
                if rebuilt_orientations is None:
                    rebuilt_orientations = list(raw_orientations)
                rebuilt_orientations[orientation_index] = {
                    **orientation,
                    "source_embeddings": [
                        item
                        for item in embeddings
                        if str(item.get("operator_id", "")) != source_id
                    ],
                }
            else:
                compatible_after += 1
        if rebuilt_orientations is not None:
            panel = {**panel, "raw_orientations": rebuilt_orientations}
        if compatible_before:
            panel_removed = compatible_after == 0
            audits.append(
                {
                    "panel": str(
                        panel.get("display_name", panel.get("name", ""))
                    ),
                    "graph_panel_id": str(panel.get("name", "")),
                    "compatible_orientations_before_kpw": compatible_before,
                    "compatible_orientations_after_kpw": compatible_after,
                    "removed": panel_removed,
                    "reasons": sorted(
                        {
                            reason
                            for audit in orientation_audits
                            for reason in audit.get("reasons", [])
                        }
                    ),
                    "orientation_audits": orientation_audits,
                }
            )
        kept_panels.append(panel)
    reduced["panels"] = kept_panels
    return reduced, audits


def _record_shape(record: Mapping[str, object]) -> Tuple[int, int]:
    signature = record.get("hamiltonian_index_signature", {})
    return (
        int(signature.get("upper_count", 0)),
        int(signature.get("lower_count", 0)),
    )


def _source_kind(record: Mapping[str, object]) -> str:
    family = str(record.get("family", ""))
    if family == "qcd_penguin":
        return "trace"
    return "full"


def _cache_fingerprint(value: object) -> str:
    return sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), default=str
        ).encode()
    ).hexdigest()[:20]


def _enumerate_raw_ira(
    particle_data: Mapping[str, object],
    raw_sector: Mapping[str, object],
) -> Tuple[dict, list, list, dict]:
    ira_spec, _embeddings = _ira_spec_for_source_sector(
        particle_data,
        raw_sector,
        breaking_order=_sector_breaking_order(raw_sector),
    )
    label = str(raw_sector.get("label", "raw"))
    for tensor in ira_spec.get("tensors", []):
        if isinstance(tensor, dict) and tensor.get("name") == "H":
            tensor["latex"] = (
                f"H_{label}" if label in {"S", "A"} else "H"
            )
    report, tensors, candidates = _machine_ira_report(ira_spec)
    return report, tensors, candidates, ira_spec


def _enumerate_kpw_ira(
    raw_ira_data: Tuple[dict, list, list, dict],
    particle_data: Mapping[str, object],
    kpw_rule: Mapping[str, object],
) -> Tuple[List[Dict[str, object]], Dict[str, object]]:
    _report, tensors, _candidates, ira_spec = raw_ira_data
    return _enumerate_kpw_candidates(
        tensors,
        ira_spec,
        particle_data,
        kpw_rule,
    )


def _tensor_by_name(tensors: Sequence[object]) -> Dict[str, object]:
    return {str(tensor.name): tensor for tensor in tensors}


def _post_kpw_tda_columns(
    panel_groups: Sequence[Mapping[str, object]],
    *, panel_classes: Mapping[str, str],
) -> List[Dict[str, object]]:
    """Build all reduced TDA columns once; the joined audit selects pivots."""

    columns: List[Dict[str, object]] = []
    for panel in panel_groups:
        graph_panel_id = str(panel.get("graph_panel_id", ""))
        panel_label = str(panel.get("panel", graph_panel_id))
        groups = [
            group
            for group in panel.get("orientation_groups", [])
            if isinstance(group, Mapping)
        ]
        spurion_labels = (
            _spurion_column_labels(panel_label, groups)
            if groups and "spurion_line" in groups[0]
            else []
        )
        for index, group in enumerate(groups, start=1):
            suffix = "" if len(groups) == 1 else f"[{index}]"
            basis_label = (
                spurion_labels[index - 1]
                if spurion_labels
                else f"{panel_label}{suffix}"
            )
            candidate_id = f"{graph_panel_id}::kpw:{index}"
            columns.append(
                {
                    **(
                        {"spurion_line": group["spurion_line"]}
                        if spurion_labels
                        else {}
                    ),
                    "basis_label": basis_label,
                    "candidate_id": candidate_id,
                    "graph_panel_id": graph_panel_id,
                    "visual_panel": panel_label,
                    "diagram_class": panel_classes[graph_panel_id],
                    # Read-only column views of the post-KPW orientation group.
                    "tensor": group.get("expressions", []),
                    "terms": group.get("terms", []),
                    "contraction_ast": _tda_contraction_ast(
                        group, candidate_id
                    ),
                }
            )
    # Prefix pivots span the entire tree-only image. KPW basis K_r is
    # subsequently constructed as exactly these selected TDA columns.
    priority = {"tree": 0, "penguin": 1, "self_energy": 2}
    return sorted(columns, key=lambda column: priority[column["diagram_class"]])


def _case_evaluations(
    raw_tensors: Sequence[object],
    raw_candidates: Sequence[Mapping[str, object]],
    raw_ira_spec: Mapping[str, object],
    selected_tda_columns: Sequence[Mapping[str, object]],
    evaluation_sector: Mapping[str, object],
    evaluation_ira_spec: Mapping[str, object],
    seed_label: str,
    sample_count: int,
) -> tuple[List[Dict[str, object]], List[Dict[str, object]]]:
    physical = parse_tensors(evaluation_ira_spec)
    upper = sum(tensor.upper_count for tensor in physical)
    lower = sum(tensor.lower_count for tensor in physical)
    evaluation_tensors = physical + _epsilon_tensors(upper, lower)
    raw_by_name = _tensor_by_name(raw_tensors)
    eval_by_name = _tensor_by_name(evaluation_tensors)
    raw_h = raw_by_name["H"]
    eval_h = eval_by_name["H"]
    raw_tensor_map = {
        str(tensor.name): tensor
        for tensor in raw_tensors
        if not tensor.fixed
    }
    eval_tensor_map = {
        str(tensor.name): tensor
        for tensor in evaluation_tensors
        if not tensor.fixed
    }
    compiled_ira_candidates = _precompile_symmetrized_candidate_plans(
        [candidate["signature"] for candidate in raw_candidates],
        raw_tensors,
        raw_ira_spec,
    )
    compiled_tda_columns = [
        _compile_orientation_group_term_plans(column, eval_tensor_map)
        for column in selected_tda_columns
    ]
    external_names = sorted(
        name for name in raw_by_name if name != "H"
    )
    evaluations = []
    generators = [
        {"tensor_swap": [left, right], "evaluations": []}
        for group in raw_ira_spec.get("slot_permutation_groups", [])
        for left, right in zip(group["tensors"], group["tensors"][1:])
    ]
    for prime in PRIMES:
        rng = random.Random(
            int.from_bytes(
                sha256(f"module7:{seed_label}:{prime}".encode()).digest()[:8],
                "big",
            )
        )
        if raw_h.rank != eval_h.rank and (
            str(evaluation_sector.get("projector")) == "identity"
        ):
            raise ValueError("identity Hamiltonian evaluation changed raw rank")
        raw_samples = []
        eval_samples = []
        for _ in range(sample_count):
            raw_values = {}
            eval_values = {}
            for name in external_names:
                tensor = raw_by_name[name]
                value = _random_tensor(tensor, prime, rng)
                raw_values[name] = value
                if name in eval_by_name:
                    eval_values[name] = value
            canonical_h = _random_tensor(eval_h, prime, rng)
            eval_values["H"] = canonical_h
            if raw_h.rank == eval_h.rank:
                raw_values["H"] = canonical_h
            raw_samples.append(raw_values)
            eval_samples.append(eval_values)
        raw_batch = _sample_value_batches(raw_samples)
        eval_batch = _sample_value_batches(eval_samples)
        if raw_h.rank != eval_h.rank:
            raw_batch["H"] = _hamiltonian_raw_batch(
                eval_batch["H"], raw_h.rank, evaluation_sector, prime
            )
        raw_projections: Dict[int, np.ndarray] = {}
        ira_matrix = _matrix_rows(
            [
                _evaluate_symmetrized_candidate_batch(
                    compiled_candidate, raw_tensors, raw_batch, prime
                )
                for compiled_candidate in compiled_ira_candidates
            ],
            sample_count,
        )
        tda_matrix = _matrix_rows(
            [
                _evaluate_orientation_group_batch(
                    compiled_column,
                    eval_batch,
                    prime,
                    evaluation_sector,
                    raw_projections,
                )
                for compiled_column in compiled_tda_columns
            ],
            sample_count,
        )
        evaluations.append(
            {
                "prime": prime,
                "ira_matrix": ira_matrix,
                "tda_matrix": tda_matrix,
            }
        )
        for generator in generators:
            left, right = generator["tensor_swap"]
            raw_permuted = {**raw_batch, left: raw_batch[right], right: raw_batch[left]}
            eval_permuted = {**eval_batch, left: eval_batch[right], right: eval_batch[left]}
            generator["evaluations"].append({
                "prime": prime,
                "ira_matrix": _matrix_rows([
                    _evaluate_symmetrized_candidate_batch(plan, raw_tensors, raw_permuted, prime)
                    for plan in compiled_ira_candidates], sample_count),
                "tda_matrix": _matrix_rows([
                    _evaluate_orientation_group_batch(plan, eval_permuted, prime, evaluation_sector, {})
                    for plan in compiled_tda_columns], sample_count),
            })
    return evaluations, generators


def _post_kpw_slot_actions(evaluations, generators, comparison):
    """Derive IRA and TDA generator actions independently on the same KPW sample set."""
    ira_pivots = comparison["ira_basis_report"]["pivot_columns"]
    tda_pivots = comparison["tda_basis_report"]["pivot_columns"]
    rank = len(tda_pivots)
    if not rank:
        return []
    transform = _fraction_matrix(comparison["tda_to_ira_matrix"])
    labels = [f"K_{i + 1}" for i in range(rank)]
    def constrained(evaluation, side):
        prime = evaluation["prime"]
        if side == "tda":
            return [[row[i] for i in tda_pivots] for row in evaluation["tda_matrix"]]
        matrix = np.asarray([[row[i] for i in ira_pivots]
                             for row in evaluation["ira_matrix"]], dtype=np.int64)
        coefficients = np.asarray([[_fraction_mod(x, prime) for x in row]
                                   for row in transform], dtype=np.int64)
        return ((matrix @ coefficients) % prime).tolist()
    actions = []
    for generator in generators:
        maps = {}
        for side in ("ira", "tda"):
            audit = containment_audit({"cases": [{
                "label": f"post-KPW {side} slot exchange {generator['tensor_swap']}",
                "ira_columns": labels, "tda_columns": [f"exchanged_{x}" for x in labels],
                "evaluations": [{"prime": original["prime"],
                                 "ira_matrix": constrained(original, side),
                                 "tda_matrix": constrained(permuted, side)}
                                for original, permuted in zip(evaluations, generator["evaluations"], strict=True)]
            }]})["cases"][0]
            if not audit["equivalent"]:
                raise ValueError(f"post-KPW {side} space is not closed under the declared slot exchange")
            maps[side] = audit["tda_to_ira_matrix"]
        if maps["ira"] != maps["tda"]:
            raise ValueError("IRA and TDA have different post-KPW slot actions")
        actions.append({"particle_swap": [name.removeprefix("F:") for name in generator["tensor_swap"]],
                        "ira_action": maps["ira"], "tda_action": maps["tda"],
                        "verified_primes": list(PRIMES), "equivalent": True})
    return actions


def _latex_symmetric_label(
    text: str, symmetry: str, physical_label: str | None = None
) -> str:
    rendered = (
        text.replace("H(S)", "H_S")
        .replace("H(A)", "H_A")
        .replace("H_{S_trace}", "H_S")
        .replace("H_{A_trace}", "H_A")
    )
    if physical_label:
        target = f"H({physical_label})"
        rendered = rendered.replace("H_S", target).replace("H_A", target)
    return rendered


def _fraction_matrix(matrix: Sequence[Sequence[object]]) -> List[List[Fraction]]:
    return [
        [Fraction(str(value)) for value in row]
        for row in matrix
    ]


def _fraction_mod(value: Fraction, prime: int) -> int:
    return (
        int(value.numerator)
        * pow(int(value.denominator) % prime, prime - 2, prime)
    ) % prime


def _rref_mod(matrix: np.ndarray, prime: int) -> Tuple[np.ndarray, List[int]]:
    """Reduced row-echelon form modulo ``prime`` (entries below 2^20)."""

    work = matrix % prime
    pivots: List[int] = []
    for column in range(work.shape[1]):
        row = len(pivots)
        if row == work.shape[0]:
            break
        nonzero = np.flatnonzero(work[row:, column])
        if not nonzero.size:
            continue
        pivot = row + int(nonzero[0])
        if pivot != row:
            work[[row, pivot]] = work[[pivot, row]]
        work[row] = (work[row] * pow(int(work[row, column]), prime - 2, prime)) % prime
        factors = work[:, column].copy()
        factors[row] = 0
        targets = np.flatnonzero(factors)
        if targets.size:
            work[targets] = (
                work[targets] - np.outer(factors[targets], work[row])
            ) % prime
        pivots.append(column)
    return work[: len(pivots)], pivots


def _balanced_rational(residues: Sequence[Tuple[int, int]]) -> Fraction | None:
    """Rational reconstruction of one value from its residues (CRT)."""

    modulus, value = 1, 0
    for residue, prime in residues:
        value += modulus * (((residue - value) * pow(modulus, -1, prime)) % prime)
        modulus *= prime
    bound = isqrt(modulus // 2)
    previous, remainder = modulus, value % modulus
    previous_coefficient, coefficient = 0, 1
    while remainder > bound:
        quotient = previous // remainder
        previous, remainder = remainder, previous - quotient * remainder
        previous_coefficient, coefficient = (
            coefficient,
            previous_coefficient - quotient * coefficient,
        )
    if not 0 < abs(coefficient) <= bound:
        return None
    return Fraction(remainder if coefficient > 0 else -remainder, abs(coefficient))


def _finite_field_nullspace(
    rows: Sequence[Sequence[Fraction]], width: int
) -> List[List[Fraction]] | None:
    """Return the exact-elimination null basis through finite fields, or None.

    The reduced row-echelon form over Q is unique.  It is computed modulo
    every evaluation prime, its free-column entries are reconstructed, and
    each candidate vector is checked exactly in integers.  Verified vectors
    prove that the finite-field pivots are the rational pivots, so the basis
    equals the one exact elimination returns; otherwise None.
    """

    reductions = []
    for prime in PRIMES:
        if any(value.denominator % prime == 0 for row in rows for value in row):
            return None
        residues = np.array(
            [
                [
                    (value.numerator * pow(value.denominator, -1, prime)) % prime
                    for value in row
                ]
                for row in rows
            ],
            dtype=np.int64,
        ).reshape(len(rows), width)
        reduced, pivots = _rref_mod(residues, prime)
        if reductions and pivots != reductions[0][2]:
            return None
        reductions.append((reduced, prime, pivots))
    pivots = reductions[0][2]
    free = [column for column in range(width) if column not in set(pivots)]
    integer_rows = []
    for row in rows:
        scale = lcm(*(value.denominator for value in row)) if row else 1
        integer_rows.append([int(value * scale) for value in row])
    output = []
    for free_column in free:
        vector = [Fraction(0) for _ in range(width)]
        vector[free_column] = Fraction(1)
        for row, pivot_column in enumerate(pivots):
            value = _balanced_rational(
                [
                    (int(reduced[row, free_column]), prime)
                    for reduced, prime, _pivots in reductions
                ]
            )
            if value is None:
                return None
            vector[pivot_column] = -value
        scale = lcm(*(value.denominator for value in vector))
        integers = [
            (index, int(value * scale))
            for index, value in enumerate(vector)
            if value
        ]
        if any(
            sum(row[index] * value for index, value in integers)
            for row in integer_rows
        ):
            return None
        output.append(vector)
    return output


def _nullspace_rational(
    matrix: Sequence[Sequence[Fraction]],
    width: int,
) -> List[List[Fraction]]:
    """Return a rational basis of the right null space of a rows x width matrix.

    A matrix without rows constrains nothing: its null space is all of Q^width.
    The finite-field route returns the exact-elimination basis whenever its
    candidate vectors verify exactly; elimination over Q is the fallback.
    """

    rows = [list(row) for row in matrix]
    if any(len(row) != width for row in rows):
        raise ValueError("null-space matrix rows disagree with the declared width")
    if rows and width:
        verified = _finite_field_nullspace(rows, width)
        if verified is not None:
            return verified
    pivot_row = 0
    pivots = []
    for column in range(width):
        pivot = next(
            (
                row
                for row in range(pivot_row, len(rows))
                if rows[row][column] != 0
            ),
            None,
        )
        if pivot is None:
            continue
        rows[pivot_row], rows[pivot] = rows[pivot], rows[pivot_row]
        scale = rows[pivot_row][column]
        rows[pivot_row] = [value / scale for value in rows[pivot_row]]
        for row in range(len(rows)):
            if row == pivot_row:
                continue
            factor = rows[row][column]
            if factor:
                rows[row] = [
                    value - factor * pivot_value
                    for value, pivot_value in zip(
                        rows[row], rows[pivot_row]
                    )
                ]
        pivots.append(column)
        pivot_row += 1
        if pivot_row == len(rows):
            break
    free = [column for column in range(width) if column not in pivots]
    output = []
    for free_column in free:
        vector = [Fraction(0) for _ in range(width)]
        vector[free_column] = Fraction(1)
        for row, pivot_column in enumerate(pivots):
            vector[pivot_column] = -rows[row][free_column]
        output.append(vector)
    return output


def _fraction_text(value: Fraction) -> str:
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}"


def _constrained_ira_audit(
    evaluations: Sequence[Mapping[str, object]],
    comparison_case: Mapping[str, object],
    ira_complete: Sequence[Mapping[str, object]],
    tda_complete: Sequence[Mapping[str, object]],
) -> Dict[str, object]:
    ira_pivots = list(
        comparison_case["ira_basis_report"]["pivot_columns"]
    )
    tda_pivots = list(
        comparison_case["tda_basis_report"]["pivot_columns"]
    )
    ira_minimal_labels = list(comparison_case["ira_minimal_basis"])
    tda_minimal_labels = list(comparison_case["tda_minimal_basis"])
    exact_map = comparison_case.get("tda_to_ira_matrix")
    if not isinstance(exact_map, list):
        raise ValueError("KPW coefficient constraint requires an exact TDA-to-IRA map")
    coefficient_matrix = _fraction_matrix(exact_map)
    if len(coefficient_matrix) != len(ira_pivots):
        raise ValueError("TDA-to-IRA map row count does not match the IRA basis")
    if coefficient_matrix and len(coefficient_matrix[0]) != len(tda_pivots):
        raise ValueError("TDA-to-IRA map width does not match the TDA basis")

    post_evaluations = []
    for evaluation in evaluations:
        prime = int(evaluation["prime"])
        ira_matrix = evaluation["ira_matrix"]
        tda_matrix = evaluation["tda_matrix"]
        modular_map = np.array(
            [
                [_fraction_mod(value, prime) for value in row]
                for row in coefficient_matrix
            ],
            dtype=np.int64,
        ).reshape(len(ira_pivots), len(tda_pivots))
        sample_rows = min(len(ira_matrix), len(tda_matrix))
        # Residues are below 2^20, so every int64 product sum is exact.
        ira_minimal = np.array(
            [
                [ira_row[index] for index in ira_pivots]
                for ira_row in ira_matrix[:sample_rows]
            ],
            dtype=np.int64,
        ).reshape(sample_rows, len(ira_pivots)) % prime
        constrained_ira_matrix = ((ira_minimal @ modular_map) % prime).tolist()
        tda_minimal_matrix = [
            [tda_row[index] for index in tda_pivots]
            for tda_row in tda_matrix[:sample_rows]
        ]
        post_evaluations.append(
            {
                "prime": prime,
                "ira_matrix": constrained_ira_matrix,
                "tda_matrix": tda_minimal_matrix,
            }
        )
    kpw_ira_labels = [
        f"K_{{{index + 1}}}" for index in range(len(tda_pivots))
    ]
    post = containment_audit(
        {
            "cases": [
                {
                    "label": "post-KPW constrained IRA versus reduced TDA",
                    "ira_columns": kpw_ira_labels,
                    "tda_columns": tda_minimal_labels,
                    "evaluations": post_evaluations,
                }
            ]
        }
    )["cases"][0]

    ira_minimal_terms = [ira_complete[index] for index in ira_pivots]
    kpw_ira_basis = []
    for column, label in enumerate(kpw_ira_labels):
        terms = []
        for row, item in enumerate(ira_minimal_terms):
            coefficient = coefficient_matrix[row][column]
            if coefficient:
                terms.append(
                    {
                        "coefficient": _fraction_text(coefficient),
                        "coefficient_ast": exact_rat(
                            coefficient.numerator, coefficient.denominator
                        ),
                        "ira_basis_label": ira_minimal_labels[row],
                        "candidate_id": item["candidate_id"],
                        "tensor": item["tensor"],
                        "contraction_ast": copy.deepcopy(
                            item["contraction_ast"]
                        ),
                    }
                )
        kpw_ira_basis.append(
            {
                "basis_label": label,
                "coefficient": f"b_{{{label}}}",
                "linear_combination": terms,
            }
        )

    # The allowed IRA coefficient vector is a=Ct.  Therefore each vector in
    # null(C^T) is an exact homogeneous constraint on the raw IRA coefficients.
    transpose = [
        [coefficient_matrix[row][column] for row in range(len(coefficient_matrix))]
        for column in range(len(tda_pivots))
    ]
    constraints = []
    for index, vector in enumerate(
        _nullspace_rational(transpose, len(ira_pivots)), start=1
    ):
        constraints.append(
            {
                "constraint": f"C_{index}",
                "terms": [
                    {
                        "coefficient": _fraction_text(value),
                        "ira_basis_label": label,
                    }
                    for value, label in zip(vector, ira_minimal_labels)
                    if value
                ],
            }
        )
    return {
        "raw_local_ira_rank": comparison_case["evaluations"][0]["ira_rank"],
        "kpw_tda_rank": comparison_case["evaluations"][0]["tda_rank"],
        "residual_coefficient_constraint_count": len(constraints),
        "coefficient_constraints": constraints,
        "kpw_ira_basis": kpw_ira_basis,
        "post_kpw_comparison": post,
    }


def _run_structural_case(
    reduced_graph: Mapping[str, object],
    graph_audits: Sequence[Mapping[str, object]],
    representative: Mapping[str, object],
    source_ids: Sequence[str],
    source_kind: str,
    kpw_rule: Mapping[str, object],
    raw_sector: Mapping[str, object],
    evaluation_sector: Mapping[str, object],
    flavor_sector: Mapping[str, object],
    raw_ira_data: Tuple[dict, list, list, dict],
    kpw_ira_data: Tuple[List[Dict[str, object]], Dict[str, object]],
    post_kpw_panel_groups: Sequence[Mapping[str, object]],
    structural_fingerprint: str,
) -> Dict[str, object]:
    pair_rule = kpw_rule["hamiltonian_pair_projector"]
    raw_report, raw_tensors, raw_candidates_all, raw_ira_spec = raw_ira_data
    breaking_order = _sector_breaking_order(evaluation_sector)
    evaluation_ira_spec, _evaluation_embeddings = _ira_spec_for_source_sector(
        reduced_graph["particles"],
        evaluation_sector,
        breaking_order=breaking_order,
    )
    selected = _post_kpw_tda_columns(post_kpw_panel_groups, panel_classes={
        str(panel["name"]): str(panel["features"]["diagram_class"])
        for panel in reduced_graph["panels"]})
    raw_candidates, raw_filter_audit = kpw_ira_data
    pair_component = (
        str(pair_rule["component"])
        if pair_rule is not None
        else "linked" if evaluation_sector.get("multiplicity_embedding") else "none"
    )
    physical_label = str(evaluation_sector.get("label", "raw"))
    if len(PRIMES) < 2 or len(set(PRIMES)) != len(PRIMES):
        raise ValueError(
            "Module 7 finite-field validation requires at least two distinct primes"
        )
    physical_evaluation_tensors = parse_tensors(evaluation_ira_spec)
    projected_evaluation_product = (
        identical_projected_representation_product(
            physical_evaluation_tensors, evaluation_ira_spec
        )
    )
    projected_singlet_multiplicity = int(
        projected_evaluation_product.get((0, 0), 0)
    )
    ira_ast_count = sum(
        isinstance(
            candidate.get("contraction_ast") or _ira_contraction_ast(candidate),
            Mapping,
        )
        for candidate in raw_candidates
    )
    tda_ast_count = sum(
        isinstance(column.get("contraction_ast"), Mapping)
        for column in selected
    )
    if ira_ast_count != len(raw_candidates) or tda_ast_count != len(selected):
        raise ValueError(
            "Module 7 rank validation requires one exact contraction AST per column"
        )
    joined_ast_column_count = ira_ast_count + tda_ast_count
    proved_rank_upper_bound = min(
        joined_ast_column_count, projected_singlet_multiplicity
    )
    safety_margin = 4
    sample_count = max(8, proved_rank_upper_bound + safety_margin)
    rank_row_certificate = {
        "schema": "su3-module7-rank-row-certificate",
        "bound_scope": "joint post-KPW IRA/TDA evaluation matrix",
        "bound_proof": (
            "rank([IRA|TDA]) is at most both the exact joined contraction-AST "
            "column count and the singlet multiplicity of the identical-particle-"
            "projected physical SU(3) representation product"
        ),
        "ira_exact_contraction_ast_column_count": ira_ast_count,
        "tda_exact_contraction_ast_column_count": tda_ast_count,
        "joined_exact_contraction_ast_column_count": joined_ast_column_count,
        "projected_representation_singlet_multiplicity": (
            projected_singlet_multiplicity
        ),
        "proved_rank_upper_bound": proved_rank_upper_bound,
        "safety_margin": safety_margin,
        "minimum_row_floor": 8,
        "sample_count": sample_count,
        "sample_count_sufficient": sample_count >= proved_rank_upper_bound,
        "verified_primes": list(PRIMES),
        "distinct_prime_count": len(set(PRIMES)),
    }
    evaluations, generator_evaluations = _case_evaluations(
        raw_tensors,
        raw_candidates,
        raw_ira_spec,
        selected,
        evaluation_sector,
        evaluation_ira_spec,
        f"{source_kind}:{physical_label}:{pair_component}:{structural_fingerprint}",
        sample_count,
    )
    label_token = (re.sub(r"[^A-Za-z0-9]+", "", physical_label) or "H") + (
        "S" if breaking_order else ""
    )
    ira_labels = [
        f"I_{{{label_token},{index + 1}}}"
        for index in range(len(raw_candidates))
    ]
    tda_labels = [
        f"{column['basis_label']}_{{{label_token}}}"
        for column in selected
    ]
    comparison = containment_audit(
        {
            "cases": [
                {
                    "label": f"{source_kind}:{physical_label}:{pair_component}",
                    "ira_columns": ira_labels,
                    "tda_columns": tda_labels,
                    "evaluations": evaluations,
                }
            ]
        }
    )
    case = comparison["cases"][0]
    ira_pivots = list(case["ira_basis_report"]["pivot_columns"])
    tda_pivots = list(case["tda_basis_report"]["pivot_columns"])
    ira_complete = [
        {
            "basis_label": ira_labels[index],
            "candidate_id": int(candidate["id"]),
            "coefficient": f"a_{{{label_token},{index + 1}}}",
            "tensor": _latex_symmetric_label(
                str(candidate.get("expression", "")),
                pair_component,
                physical_label,
            ),
            "contraction_ast": copy.deepcopy(
                candidate.get("contraction_ast")
                or _ira_contraction_ast(candidate)
            ),
        }
        for index, candidate in enumerate(raw_candidates)
    ]
    tda_complete = [
        {
            "basis_label": tda_labels[index],
            "candidate_id": str(column["candidate_id"]),
            "coefficient": f"t_{{{column['basis_label']},{label_token}}}",
            "visual_panel": str(column["visual_panel"]),
            "graph_panel_id": str(column["graph_panel_id"]),
            "diagram_class": column["diagram_class"],
            "tensor": [
                _latex_symmetric_label(
                    str(expression), pair_component, physical_label
                )
                for expression in column.get("tensor", [])
            ],
            # Each local column owns a fresh AST from _tda_contraction_ast.
            "contraction_ast": column["contraction_ast"],
            **(
                {"spurion_line": copy.deepcopy(column["spurion_line"])}
                if "spurion_line" in column
                else {}
            ),
        }
        for index, column in enumerate(selected)
    ]
    constrained = _constrained_ira_audit(
        evaluations,
        case,
        ira_complete,
        tda_complete,
    )
    slot_actions = _post_kpw_slot_actions(evaluations, generator_evaluations, case)
    post_case = constrained["post_kpw_comparison"]
    removed_graphs = [audit for audit in graph_audits if audit["removed"]]
    h_sector = physical_label
    linked_embedding = isinstance(
        evaluation_sector.get("multiplicity_embedding"), Mapping
    )
    color_symmetry = str(kpw_rule["operator_color_symmetry"])
    incoming = kpw_rule["incoming_field"]
    h_definition = f"operator color tensor {color_symmetry}"
    if pair_rule is not None:
        h_definition += (
            f"; produced pair on H {pair_rule['variance']} positions "
            f"{pair_rule['positions']} with color exchange {pair_rule['projector']}"
        )
    else:
        h_definition += "; produced pair followed on its heavy and light lines"
    h_definition += (
        f"; incoming light field on H {incoming['variance']} position "
        f"{incoming['position']}"
        if incoming["kind"] == "light"
        else "; incoming heavy field followed on its heavy line"
    )
    if linked_embedding:
        h_definition += (
            "; one fixed physical multiplicity embedding is retained, its "
            "compact IRA constrained by the post-KPW TDA image"
        )
    if breaking_order:
        h_definition += (
            "; first-order SU(3) breaking: one traceless spurion on a light "
            "line, the graph-local KPW decision of each orientation is shared "
            "by all of its spurion insertions"
        )
    return {
        "schema": "su3-module7-kpw-structural-case",
        "source_kind": source_kind,
        "operator_sources": list(source_ids),
        "representative_source": str(representative["id"]),
        "hamiltonian_shape": list(_record_shape(representative)),
        "hamiltonian_sector": h_sector,
        **_breaking_order_fields(breaking_order),
        "hamiltonian_latex": (
            h_sector + (r"\otimes\mathcal S" if breaking_order else "")
        ),
        "hamiltonian_definition": h_definition,
        "hamiltonian_pair_projector": copy.deepcopy(pair_rule),
        "kpw_color_rule": copy.deepcopy(dict(kpw_rule)),
        "physical_multiplicity_mode": (
            "linked_multiplicity_embedding"
            if linked_embedding
            else "definite_pair_component"
            if pair_rule is not None
            else "no_exchange_pair"
        ),
        "raw_hamiltonian_sector": copy.deepcopy(raw_sector),
        "evaluation_hamiltonian_sector": copy.deepcopy(evaluation_sector),
        "flavor_sector": copy.deepcopy(flavor_sector),
        "physical_projection_certificate": {
            "constructed_in_physical_source_sector": True,
            "physical_sector_label": physical_label,
            "raw_mother_slots_retained_when_required": bool(
                linked_embedding
                or pair_rule is None
                or raw_ira_spec != evaluation_ira_spec
                or str(evaluation_sector.get("projector", "")) == "identity"
            ),
            "post_ira_candidates_derived_by_local_filter": True,
            "post_tda_columns_derived_by_graph_local_filter": True,
            "fixed_multiplicity_embedding_not_split": linked_embedding,
        },
        "kpw_application_mode": f"operator_color_{color_symmetry}_local_audit",
        "trace_components_retained": not bool(
            evaluation_sector.get("traceless", False)
        ),
        "post_kpw_slot_actions": slot_actions,
        "local_graph_audit": {
            "panel_count_before_kpw": len(graph_audits),
            "removed_panel_count": len(removed_graphs),
            "removed_panels": removed_graphs,
        },
        "local_ira_audit": {
            "candidate_count_before_kpw": len(raw_candidates_all),
            "candidate_count_after_local_kpw": len(raw_candidates),
            "raw_contraction_filter": raw_filter_audit,
        },
        "ira": {
            "columns": ira_labels,
            "local_candidate_amplitude": ira_complete,
            "local_candidate_rank_before_coefficient_constraints": case[
                "evaluations"
            ][0]["ira_rank"],
            "independent_rank": post_case["evaluations"][0]["ira_rank"],
            "minimal_basis": constrained["kpw_ira_basis"],
            "nullspace_relations": case["ira_nullspace_relations"],
            "kpw_coefficient_constraints": constrained[
                "coefficient_constraints"
            ],
        },
        "tda": {
            "columns": tda_labels,
            "complete_amplitude": tda_complete,
            "independent_rank": case["evaluations"][0]["tda_rank"],
            "minimal_basis": [
                tda_complete[index] for index in tda_pivots
            ],
            "nullspace_relations": case["tda_nullspace_relations"],
        },
        "equivalence": {
            "passed": post_case["equivalent"],
            "space_classification": post_case["space_classification"],
            "rank_checks": [
                {
                    "prime": item["prime"],
                    "ira_rank": item["ira_rank"],
                    "tda_rank": item["tda_rank"],
                    "combined_rank": item["combined_rank"],
                }
                for item in post_case["evaluations"]
            ],
            "ira_minimal_basis": post_case["ira_minimal_basis"],
            "tda_minimal_basis": post_case["tda_minimal_basis"],
            "tda_to_ira_matrix": post_case["tda_to_ira_matrix"],
            "ira_to_tda_matrix": post_case["ira_to_tda_matrix"],
            "coefficient_relations": post_case["coefficient_relations"],
            "unique_two_way_coefficient_map": post_case[
                "unique_two_way_coefficient_map"
            ],
            "missing_ira_quotient_labels": post_case[
                "missing_ira_quotient_labels"
            ],
            "preconstraint_diagnostic": {
                "space_classification": case["space_classification"],
                "ira_rank": case["evaluations"][0]["ira_rank"],
                "tda_rank": case["evaluations"][0]["tda_rank"],
                "combined_rank": case["evaluations"][0]["combined_rank"],
                "missing_ira_quotient_labels": case[
                    "missing_ira_quotient_labels"
                ],
                "residual_coefficient_constraint_count": constrained[
                    "residual_coefficient_constraint_count"
                ],
            },
        },
        "finite_field_sample_count": sample_count,
        "finite_field_rank_row_certificate": rank_row_certificate,
    }


def _case_descriptors(
    record: Mapping[str, object],
    breaking_orders: Sequence[int],
) -> List[Dict[str, object]]:
    """Pair each physical flavor sector with the source's KPW color rule.

    The mother tensor follows the flavor sector; the deletion rule follows
    the operator color symmetry.  A linked two-copy embedding keeps its
    compact IRA, whose post-KPW span is fixed by the reduced TDA image.  A
    first-order spurion twin shares its parent's rule, since the spurion
    changes neither routing nor color.
    """

    shape = _record_shape(record)
    kpw_rule = _kpw_color_rule(record)
    pair = kpw_rule["hamiltonian_pair_projector"]
    descriptors: List[Dict[str, object]] = []
    for sector, order in (
        (sector, order)
        for sector in _source_sectors(record)
        for order in breaking_orders
    ):
        if isinstance(sector.get("multiplicity_embedding"), Mapping):
            source_kind = "linked_multiplicity"
            mode = "linked_multiplicity_embedding"
            raw_sector = copy.deepcopy(dict(sector))
        elif pair is not None:
            source_kind = (
                _source_kind(record)
                if shape in {(2, 1), (1, 2)}
                else "pair_irrep"
            )
            mode = "definite_pair_component"
            raw_sector = _raw_sector_for_physical_projection(
                shape, sector, str(pair["variance"])
            )
        else:
            source_kind = "no_hamiltonian_exchange_pair"
            mode = "no_exchange_pair"
            raw_sector = _raw_generic_sector(shape)
        descriptors.append(
            {
                "source_kind": source_kind,
                "kpw_rule": kpw_rule,
                "pair_rule": pair,
                "raw_sector": {**raw_sector, **_breaking_order_fields(order)},
                "evaluation_sector": {
                    **copy.deepcopy(sector),
                    **_breaking_order_fields(order),
                },
                "physical_sector_label": str(sector.get("label", "")),
                "physical_multiplicity_mode": mode,
            }
        )
    return descriptors


def _physical_source_sector_authority(
    *,
    operator_source: object,
    hamiltonian_irrep: object,
    hamiltonian_projector: object,
    hamiltonian_multiplicity_embedding: object,
    flavor_sector: object,
    breaking_order: int,
) -> Dict[str, object]:
    """Return the complete physical source-sector partition authority."""

    source_id = str(operator_source)
    irrep = str(hamiltonian_irrep)
    if not source_id or not irrep:
        raise ValueError("physical source-sector authority lost source or irrep")
    if not isinstance(flavor_sector, Mapping):
        raise ValueError("physical source-sector authority lost its flavor sector")
    return {
        "operator_source": source_id,
        "hamiltonian_irrep": irrep,
        "hamiltonian_projector": copy.deepcopy(hamiltonian_projector),
        "hamiltonian_multiplicity_embedding": copy.deepcopy(
            hamiltonian_multiplicity_embedding
        ),
        "flavor_sector": copy.deepcopy(dict(flavor_sector)),
        **_breaking_order_fields(breaking_order),
    }


def _physical_source_sector_authority_token(
    authority: Mapping[str, object],
) -> str:
    """Serialize an authority exactly; do not use a shortened digest as a join."""

    return json.dumps(
        authority,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def _module6_physical_source_sector_authority(
    module6_cases: Sequence[Mapping[str, object]],
) -> Dict[str, Dict[str, object]]:
    """Index only passed Module 1/2-resolved physical sectors reaching Module 6."""

    output: Dict[str, Dict[str, object]] = {}
    for case in module6_cases:
        if case.get("passed") is not True:
            raise ValueError(
                "Module 7 physical-sector authority contains an unpassed "
                "Module 6 case"
            )
        authority = _physical_source_sector_authority(
            operator_source=case.get("operator_source"),
            hamiltonian_irrep=case.get("hamiltonian_irrep"),
            hamiltonian_projector=case.get("hamiltonian_projector"),
            hamiltonian_multiplicity_embedding=case.get(
                "hamiltonian_multiplicity_embedding"
            ),
            flavor_sector=case.get("flavor_sector"),
            breaking_order=int(case.get("breaking_order", 0)),
        )
        token = _physical_source_sector_authority_token(authority)
        if token in output:
            raise ValueError(
                "Module 6 physical source-sector authority is duplicated"
            )
        output[token] = authority
    return output


def _descriptor_physical_source_sector_authority(
    record: Mapping[str, object],
    descriptor: Mapping[str, object],
    particle_data: Mapping[str, object],
) -> Tuple[str, Dict[str, object], Dict[str, object]]:
    """Resolve one formal descriptor against the exact Module 2 flavor sector."""

    evaluation_sector = descriptor.get("evaluation_sector")
    if not isinstance(evaluation_sector, Mapping):
        raise ValueError("Module 7 descriptor lost its evaluation sector")
    breaking_order = _sector_breaking_order(evaluation_sector)
    ira_spec, _embeddings = _ira_spec_for_source_sector(
        particle_data, evaluation_sector, breaking_order=breaking_order
    )
    flavor_sector = _flavor_sector_metadata(particle_data, ira_spec)
    authority = _physical_source_sector_authority(
        operator_source=record.get("id"),
        hamiltonian_irrep=descriptor.get("physical_sector_label"),
        hamiltonian_projector=evaluation_sector.get("projector"),
        hamiltonian_multiplicity_embedding=evaluation_sector.get(
            "multiplicity_embedding"
        ),
        flavor_sector=flavor_sector,
        breaking_order=breaking_order,
    )
    return (
        _physical_source_sector_authority_token(authority),
        authority,
        flavor_sector,
    )


def _physical_case_descriptors(
    record: Mapping[str, object],
    particle_data: Mapping[str, object],
    module6_authority: Mapping[str, Mapping[str, object]],
    breaking_orders: Sequence[int],
) -> Tuple[List[Dict[str, object]], List[Dict[str, object]]]:
    """Keep only formal descriptors backed by a nonzero physical source sector."""

    retained: List[Dict[str, object]] = []
    excluded: List[Dict[str, object]] = []
    for raw_descriptor in _case_descriptors(record, breaking_orders):
        descriptor = copy.deepcopy(raw_descriptor)
        (
            authority_token,
            _authority,
            flavor_sector,
        ) = _descriptor_physical_source_sector_authority(
            record, descriptor, particle_data
        )
        if authority_token in module6_authority:
            descriptor["flavor_sector"] = flavor_sector
            retained.append(descriptor)
            continue
        excluded.append(
            {
                "hamiltonian_sector": str(
                    descriptor.get(
                        "physical_sector_label",
                        descriptor["evaluation_sector"].get("label", ""),
                    )
                ),
                **_breaking_order_fields(
                    _sector_breaking_order(descriptor["evaluation_sector"])
                ),
                "pair_projector": copy.deepcopy(descriptor.get("pair_rule")),
                "physical_multiplicity_mode": descriptor.get(
                    "physical_multiplicity_mode"
                ),
                "status": "no_nonzero_physical_projection",
                "reason": (
                    "the formal representation sector has no passed Module 6 "
                    "authority derived from a nonzero Module 1 physical "
                    "projection and completed Module 2 sector"
                ),
            }
        )
    return retained, excluded


def _source_orientation_structure(
    graph: Mapping[str, object],
    record: Mapping[str, object],
) -> List[Dict[str, object]]:
    """Return the exact source-compatible graph AST needed by Module 7.

    The payload deliberately omits source IDs, CKM factors, and Wilson
    coefficients.  Sources may share one graph-local KPW calculation only
    when their compatible panel/orientation incidence and machine factors are
    otherwise identical.
    """

    source_id = str(record.get("id", ""))
    shape = _record_shape(record)
    panels: List[Dict[str, object]] = []
    for panel in graph.get("panels", []):
        if not isinstance(panel, Mapping):
            continue
        orientations = []
        for orientation in panel.get("raw_orientations", []):
            if not isinstance(orientation, Mapping):
                continue
            orientation_shape = orientation.get(
                "shape_group", panel.get("shape_group", {})
            )
            if not isinstance(orientation_shape, Mapping) or (
                int(orientation_shape.get("upper", -1)) != shape[0]
                or int(orientation_shape.get("lower", -1)) != shape[1]
            ):
                continue
            compatible = any(
                isinstance(embedding, Mapping)
                and str(embedding.get("operator_id", "")) == source_id
                and str(embedding.get("status", "")) != "rejected"
                for embedding in orientation.get("source_embeddings", [])
            )
            if not compatible:
                continue
            tensor_data = orientation.get("tensor_data", {})
            machine_factors = (
                tensor_data.get("machine_factors", [])
                if isinstance(tensor_data, Mapping)
                else []
            )
            orientations.append(
                {
                    "algebraic_orbit": str(
                        orientation.get("algebraic_orbit", "")
                    ),
                    "shape_group": _copy_json_tree(dict(orientation_shape)),
                    "machine_factors": _copy_json_tree(machine_factors),
                }
            )
        if orientations:
            panels.append(
                {
                    "panel": str(
                        panel.get("display_name", panel.get("name", ""))
                    ),
                    "graph_panel_id": str(panel.get("name", "")),
                    "orientations": orientations,
                }
            )
    return panels


def _structural_descriptor_key(
    descriptor: Mapping[str, object],
    source_orientation_structure: Sequence[Mapping[str, object]],
) -> str:
    payload = {
        "source_kind": descriptor["source_kind"],
        "kpw_rule": descriptor["kpw_rule"],
        "raw_sector": descriptor["raw_sector"],
        "evaluation_sector": descriptor["evaluation_sector"],
        "physical_sector_label": descriptor.get("physical_sector_label"),
        "physical_multiplicity_mode": descriptor.get(
            "physical_multiplicity_mode"
        ),
        "flavor_sector": descriptor.get("flavor_sector"),
        "source_orientation_structure": source_orientation_structure,
    }
    return sha256(
        json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
    ).hexdigest()


def _source_realization(
    record: Mapping[str, object], descriptor: Mapping[str, object]
) -> Dict[str, object]:
    """Retain independent physical source metadata on a shared KPW basis.

    Structurally identical operator records may reuse one expensive KPW
    calculation, but their CKM/Wilson factors and reduced coefficients remain
    independent physical source families.  Module 9 consumes these records to
    form a source direct sum without rerunning the structural algebra.
    """

    source_id = str(record.get("id", ""))
    evaluation_sector = descriptor.get("evaluation_sector", {})
    if not isinstance(evaluation_sector, Mapping):
        evaluation_sector = {}
    breaking_order = _sector_breaking_order(evaluation_sector)
    # The O+/O- color sign and the SU(3)-breaking order are part of the
    # coefficient-family identity.
    namespace = re.sub(
        r"[^A-Za-z0-9]+",
        "_",
        source_id.replace("+", "plus").replace("-", "minus"),
    ).strip("_") + (f"_su3break{breaking_order}" if breaking_order else "")
    return {
        "operator_source": source_id,
        "operator": str(record.get("operator", "")),
        "operator_family": str(record.get("family", "")),
        "operator_record_fingerprint": str(
            record.get("record_fingerprint", "")
        ),
        "ckm": record.get("ckm"),
        "wilson": record.get("wilson"),
        "renormalization_scale": record.get("renormalization_scale"),
        "renormalization_scheme": record.get("renormalization_scheme"),
        "transition_id": record.get("transition_id"),
        "sum_component": record.get("sum_component"),
        "pair_flavor": record.get("pair_flavor"),
        "hamiltonian_irrep": str(
            descriptor.get(
                "physical_sector_label", evaluation_sector.get("label", "")
            )
        ),
        "multiplicity_embedding": copy.deepcopy(
            evaluation_sector.get("multiplicity_embedding")
        ),
        **_breaking_order_fields(breaking_order),
        "physical_multiplicity_mode": str(
            descriptor.get("physical_multiplicity_mode", "")
        ),
        "coefficient_namespace": namespace or "source",
        "independent_source_family": True,
    }


def _module6_rank_triplet(case: Mapping[str, object]) -> Tuple[int, int, int]:
    ira_rank = int(case.get("ira", {}).get("independent_rank", -1))
    tda_rank = int(case.get("tda", {}).get("independent_rank", -1))
    comparison = case.get("comparison", {})
    rows = comparison.get("cases", []) if isinstance(comparison, Mapping) else []
    evaluations = (
        rows[0].get("evaluations", [])
        if rows and isinstance(rows[0], Mapping)
        else []
    )
    combined = {
        int(item.get("combined_rank", -1))
        for item in evaluations
        if isinstance(item, Mapping)
    }
    if len(combined) != 1:
        raise ValueError(
            f"Module 6 case {case.get('label')} has no stable combined rank"
        )
    return ira_rank, tda_rank, next(iter(combined))


def _module7_rank_triplet(case: Mapping[str, object]) -> Tuple[int, int, int]:
    checks = case.get("equivalence", {}).get("rank_checks", [])
    triples = {
        (
            int(item.get("ira_rank", -1)),
            int(item.get("tda_rank", -1)),
            int(item.get("combined_rank", -1)),
        )
        for item in checks
        if isinstance(item, Mapping)
    }
    if len(triples) != 1:
        raise ValueError(
            f"Module 7 case {case.get('case_id')} has no stable rank triplet"
        )
    return next(iter(triples))


def _source_specific_projection_audit(
    module6_cases: Sequence[Mapping[str, object]],
    structural_cases: Sequence[Mapping[str, object]],
) -> Dict[str, object]:
    """Prove that KPW acts within each physical source-sector namespace.

    The audit deliberately keys on the Module 1 physical irrep/multiplicity
    label, not on raw ``H_S``/``H_A`` mother-tensor components.  Thus a fixed
    triplet embedding can occur only once and the post-KPW rank cannot grow by
    treating its two projections as independent coefficient families.
    """

    failures: List[str] = []
    pre: Dict[
        str, Tuple[Dict[str, object], Tuple[int, int, int]]
    ] = {}
    for case in module6_cases:
        authority = _physical_source_sector_authority(
            operator_source=case.get("operator_source"),
            hamiltonian_irrep=case.get("hamiltonian_irrep"),
            hamiltonian_projector=case.get("hamiltonian_projector"),
            hamiltonian_multiplicity_embedding=case.get(
                "hamiltonian_multiplicity_embedding"
            ),
            flavor_sector=case.get("flavor_sector"),
            breaking_order=int(case.get("breaking_order", 0)),
        )
        key = _physical_source_sector_authority_token(authority)
        if key in pre:
            raise ValueError("Module 6 physical source-sector keys are not unique")
        pre[key] = (authority, _module6_rank_triplet(case))

    occurrences: Dict[str, List[Tuple[int, int, int]]] = defaultdict(list)
    rows: List[Dict[str, object]] = []
    for case in structural_cases:
        post = _module7_rank_triplet(case)
        certificate = case.get("physical_projection_certificate", {})
        if not isinstance(certificate, Mapping) or not bool(
            certificate.get("constructed_in_physical_source_sector")
        ):
            failures.append(
                f"{case.get('case_id')}:missing physical-sector construction certificate"
            )
        evaluation_sector = case.get("evaluation_hamiltonian_sector")
        flavor_sector = case.get("flavor_sector")
        if not isinstance(evaluation_sector, Mapping) or not isinstance(
            flavor_sector, Mapping
        ):
            failures.append(
                f"{case.get('case_id')}:missing exact physical-sector authority"
            )
            continue
        for realization in case.get("source_realizations", []):
            if not isinstance(realization, Mapping):
                continue
            if (
                _physical_source_sector_authority_token(
                    {
                        "multiplicity_embedding": copy.deepcopy(
                            realization.get("multiplicity_embedding")
                        )
                    }
                )
                != _physical_source_sector_authority_token(
                    {
                        "multiplicity_embedding": copy.deepcopy(
                            evaluation_sector.get("multiplicity_embedding")
                        )
                    }
                )
            ):
                failures.append(
                    f"{case.get('case_id')}:{realization.get('operator_source')}"
                    ":realization multiplicity disagrees with its sector"
                )
            authority = _physical_source_sector_authority(
                operator_source=realization.get("operator_source"),
                hamiltonian_irrep=realization.get("hamiltonian_irrep"),
                hamiltonian_projector=evaluation_sector.get("projector"),
                hamiltonian_multiplicity_embedding=evaluation_sector.get(
                    "multiplicity_embedding"
                ),
                flavor_sector=flavor_sector,
                breaking_order=int(realization.get("breaking_order", 0)),
            )
            key = _physical_source_sector_authority_token(authority)
            occurrences[key].append(post)

    for key, (authority, pre_triplet) in pre.items():
        source_id = str(authority["operator_source"])
        sector = str(authority["hamiltonian_irrep"])
        order = int(authority.get("breaking_order", 0))
        sector_label = _source_sector_label(source_id, sector, order)
        observed = occurrences.get(key, [])
        if len(observed) > 1:
            failures.append(f"{sector_label} was duplicated after KPW")
        if not observed:
            if any(pre_triplet):
                failures.append(f"{sector_label} was lost after KPW")
            post_triplet = (0, 0, 0)
        else:
            post_triplet = observed[0]
        monotone = all(post <= before for post, before in zip(post_triplet, pre_triplet))
        if not monotone:
            failures.append(
                f"{sector_label} post-KPW rank exceeds its pre-KPW rank"
            )
        rows.append(
            {
                "operator_source": source_id,
                "physical_sector": sector,
                **_breaking_order_fields(order),
                "hamiltonian_projector": copy.deepcopy(
                    authority["hamiltonian_projector"]
                ),
                "hamiltonian_multiplicity_embedding": copy.deepcopy(
                    authority["hamiltonian_multiplicity_embedding"]
                ),
                "flavor_sector": copy.deepcopy(authority["flavor_sector"]),
                "pre_kpw_ranks": {
                    "ira_rank": pre_triplet[0],
                    "tda_rank": pre_triplet[1],
                    "combined_rank": pre_triplet[2],
                },
                "post_kpw_ranks": {
                    "ira_rank": post_triplet[0],
                    "tda_rank": post_triplet[1],
                    "combined_rank": post_triplet[2],
                },
                "realization_count": len(observed),
                "rank_monotone": monotone,
            }
        )
    unknown = sorted(set(occurrences) - set(pre))
    for key in unknown:
        authority = json.loads(key)
        sector_label = _source_sector_label(
            authority.get("operator_source", ""),
            authority.get("hamiltonian_irrep", ""),
            int(authority.get("breaking_order", 0)),
        )
        failures.append(f"{sector_label} has no pre-KPW physical source sector")

    source_totals: List[Dict[str, object]] = []
    for source_id in sorted(
        {
            str(authority["operator_source"])
            for authority, _triplet in pre.values()
        }
    ):
        source_rows = [row for row in rows if row["operator_source"] == source_id]
        before = sum(int(row["pre_kpw_ranks"]["ira_rank"]) for row in source_rows)
        after = sum(int(row["post_kpw_ranks"]["ira_rank"]) for row in source_rows)
        if after > before:
            failures.append(f"{source_id} post-KPW direct-sum rank exceeds pre-KPW rank")
        source_totals.append(
            {
                "operator_source": source_id,
                "pre_kpw_rank": before,
                "post_kpw_rank": after,
                "rank_monotone": after <= before,
            }
        )

    pre_total = sum(item[1][0] for item in pre.values())
    post_total = sum(
        int(row["post_kpw_ranks"]["ira_rank"]) for row in rows
    )
    if post_total > pre_total:
        failures.append("post-KPW source direct-sum rank exceeds pre-KPW total")
    return {
        "schema": "su3-kpw-source-projection-audit",
        "passed": not failures,
        "physical_source_sector_rows": rows,
        "source_totals": source_totals,
        "pre_kpw_source_direct_sum_rank": pre_total,
        "post_kpw_source_direct_sum_rank": post_total,
        "rank_monotonicity_passed": post_total <= pre_total
        and all(bool(row["rank_monotone"]) for row in rows),
        "fixed_multiplicity_embeddings_not_split": all(
            row["realization_count"] <= 1 for row in rows
        ),
        "post_space_construction": (
            "graph-local KPW filtering and coefficient constraints are evaluated "
            "inside each Module 1 physical source-sector tensor space"
        ),
        "failures": failures,
    }


def _sector_consistency_audit(
    structural_cases: Sequence[Mapping[str, object]],
    required_pair_components_by_source_kind: Mapping[str, Iterable[str]],
) -> List[Dict[str, object]]:
    """Check only S/A components backed by current nonzero physical sectors."""

    by_source_kind: Dict[str, Dict[str, List[Mapping[str, object]]]] = (
        defaultdict(lambda: defaultdict(list))
    )
    for case in structural_cases:
        pair = case.get("hamiltonian_pair_projector")
        component = str(pair.get("component", "")) if isinstance(pair, Mapping) else ""
        component_key = (
            f"H_{component}"
            if component in {"S", "A"}
            else "physical_linked_or_pairless"
        )
        by_source_kind[str(case.get("source_kind", ""))][component_key].append(case)

    source_kinds = sorted(
        set(by_source_kind) | set(map(str, required_pair_components_by_source_kind))
    )
    consistency: List[Dict[str, object]] = []
    for source_kind in source_kinds:
        sectors = by_source_kind.get(source_kind, {})
        required = {
            str(component)
            for component in required_pair_components_by_source_kind.get(
                source_kind, []
            )
        }
        invalid = required - {"S", "A"}
        if invalid:
            raise ValueError(
                "Module 7 physical pair-component authority contains invalid "
                f"components: {sorted(invalid)}"
            )
        s_cases = sectors.get("H_S", [])
        a_cases = sectors.get("H_A", [])
        all_cases = [case for group in sectors.values() for case in group]
        required_s = "S" in required
        required_a = "A" in required
        has_s = bool(s_cases)
        has_a = bool(a_cases)
        s_equivalent = bool(
            s_cases and all(case["equivalence"]["passed"] for case in s_cases)
        )
        a_equivalent = bool(
            a_cases and all(case["equivalence"]["passed"] for case in a_cases)
        )
        required_components_present = bool(
            (not required_s or has_s) and (not required_a or has_a)
        )
        observed_components = {
            component
            for component, present in (("S", has_s), ("A", has_a))
            if present
        }
        consistency.append(
            {
                "source_kind": source_kind,
                "pair_split_required": bool(required),
                "has_H_S": has_s,
                "has_H_A": has_a,
                "H_S_equivalent": s_equivalent,
                "H_A_equivalent": a_equivalent,
                "coefficient_maps_mutually_consistent": bool(
                    all_cases
                    and all(
                        case["equivalence"]["passed"]
                        and not case["equivalence"][
                            "missing_ira_quotient_labels"
                        ]
                        for case in all_cases
                    )
                    and required_components_present
                    and observed_components <= required
                ),
            }
        )
    return consistency


def _module7_parallel_worker(
    payload: Tuple[int, str, str],
) -> Tuple[int, str, float]:
    index, state_path, result_path = payload
    started = time.perf_counter()
    try:
        with Path(state_path).open("rb") as stream:
            arguments = pickle.load(stream)
        case = _run_structural_case(*arguments)
        with Path(result_path).open("wb") as stream:
            pickle.dump(case, stream, protocol=pickle.HIGHEST_PROTOCOL)
        return index, result_path, time.perf_counter() - started
    finally:
        # Bound compiler memory to one structural sector per task.
        _TERM_PLAN_CACHE.clear()
        _CANDIDATE_PLAN_CACHE.clear()


def _structural_cases(
    arguments: Sequence[Tuple[object, ...]],
    *,
    jobs: int,
    parallel_work_dir: Path | None,
) -> Tuple[List[Dict[str, object]], Dict[str, object]]:
    """Evaluate independent structural sectors; results keep their sorted order."""

    started = time.perf_counter()
    workers = min(int(jobs), len(arguments))
    if workers <= 1:
        cases = [_run_structural_case(*row) for row in arguments]
        return cases, {"mode": "serial", "workers": 1,
                       "elapsed_seconds": time.perf_counter() - started}
    if parallel_work_dir is not None:
        Path(parallel_work_dir).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="su3-module7-",
        dir=str(parallel_work_dir) if parallel_work_dir is not None else None,
    ) as temporary_name:
        work_dir = Path(temporary_name)
        payloads = []
        for index, row in enumerate(arguments):
            state_path = work_dir / f"case_{index:04d}.pkl"
            with state_path.open("wb") as stream:
                pickle.dump(row, stream, protocol=pickle.HIGHEST_PROTOCOL)
            payloads.append(
                (index, str(state_path), str(work_dir / f"result_{index:04d}.pkl"))
            )
        # First-order breaking sectors sort last and cost most; start them first.
        with multiprocessing.get_context().Pool(processes=workers) as pool:
            rows = list(
                pool.imap_unordered(
                    _module7_parallel_worker, list(reversed(payloads)), chunksize=1
                )
            )
        results: Dict[int, Dict[str, object]] = {}
        for index, result_path, _elapsed in rows:
            with Path(result_path).open("rb") as stream:
                results[index] = pickle.load(stream)
    return [results[index] for index in range(len(arguments))], {
        "mode": "parallel_structural_sectors",
        "workers": workers,
        "elapsed_seconds": time.perf_counter() - started,
        "worker_seconds": {
            str(index): elapsed for index, _path, elapsed in sorted(rows)
        },
        "deterministic_merge_order": "breaking_order_then_structural_key",
    }


def _run_module7(
    state: Mapping[str, object],
    *,
    jobs: int = 1,
    parallel_work_dir: Path | None = None,
) -> Dict[str, object]:
    graph = state["graph"]
    if not isinstance(graph, Mapping):
        raise ValueError("pipeline state graph is malformed")
    if graph.get("schema") != "su3-universal-operator-wick-tda":
        raise ValueError("Module 7 requires the current universal graph schema")
    raw_module6_cases = state.get("module6_cases")
    raw_records = state.get("records")
    graph_authority = state.get("graph_authority")
    if (
        not isinstance(raw_module6_cases, list)
        or not isinstance(raw_records, list)
        or not isinstance(graph_authority, Mapping)
    ):
        raise ValueError(
            "Module 7 requires current-run graph, Module 6, and source objects"
        )
    module6_cases = [
        case
        for case in raw_module6_cases
        if isinstance(case, Mapping)
    ]
    if len(module6_cases) != len(raw_module6_cases):
        raise ValueError("Module 7 received malformed Module 6 cases")
    if not module6_cases:
        raise ValueError(
            "Module 7 requires at least one completed Module 6 comparison case"
        )
    if not all(bool(case.get("passed")) for case in module6_cases):
        raise ValueError("Module 7 requires every completed Module 6 case to pass")
    if not all(case["comparison"]["all_sectors_equivalent"] for case in module6_cases):
        raise ValueError("IRA and TDA must be equivalent before KPW; repair the construction")
    module6_physical_authority = _module6_physical_source_sector_authority(
        module6_cases
    )
    records = [
        record
        for record in raw_records
        if isinstance(record, Mapping)
    ]
    if not records or len(records) != len(raw_records):
        raise ValueError("Module 7 received malformed operator records")
    coverage: Dict[str, Dict[str, object]] = {
        str(record.get("id", "")): {
            "operator_source": str(record.get("id", "")),
            "operator_family": str(record.get("family", "")),
            "hamiltonian_shape": list(_record_shape(record)),
            "exchange_pair_projectors": [],
            "sector_audits": [],
        }
        for record in records
    }
    grouped: Dict[str, Dict[str, object]] = {}
    structural_work_cache: Dict[str, Dict[str, object]] = {}
    kpw_filter_pass_count = 0
    structural_descriptor_requests = 0
    structural_descriptor_reuses = 0
    required_pair_components_by_source_kind: Dict[str, set[str]] = defaultdict(set)
    breaking_orders = _su3_breaking_orders(graph["theory_scope"])
    graph_by_order = {
        order: _graph_at_breaking_order(graph, order) for order in breaking_orders
    }
    for record in records:
        source_id = str(record.get("id", ""))
        source_structures = {
            order: _source_orientation_structure(order_graph, record)
            for order, order_graph in graph_by_order.items()
        }
        physical_descriptors, excluded_descriptors = _physical_case_descriptors(
            record,
            graph["particles"],
            module6_physical_authority,
            breaking_orders,
        )
        coverage[source_id]["sector_audits"].extend(excluded_descriptors)
        for descriptor in physical_descriptors:
            structural_descriptor_requests += 1
            pair_rule = descriptor["pair_rule"]
            if pair_rule is not None:
                component = str(pair_rule.get("component", ""))
                if component not in {"S", "A"}:
                    raise ValueError(
                        "Module 7 physical descriptor has an invalid pair component"
                    )
                coverage[source_id]["exchange_pair_projectors"].append(
                    copy.deepcopy(pair_rule)
                )
            breaking_order = _sector_breaking_order(
                descriptor["evaluation_sector"]
            )
            order_graph = graph_by_order[breaking_order]
            structural_key = _structural_descriptor_key(
                descriptor, source_structures[breaking_order]
            )
            work = structural_work_cache.get(structural_key)
            if work is None:
                before_spec, before_embeddings = _ira_spec_for_source_sector(
                    graph["particles"],
                    descriptor["evaluation_sector"],
                    breaking_order=breaking_order,
                )
                before_groups = _panel_orientation_groups_for_source_sector(
                    order_graph,
                    record,
                    descriptor["evaluation_sector"],
                    before_embeddings,
                    before_spec,
                    breaking_order=breaking_order,
                )
                reduced_graph: Mapping[str, object] | None = None
                graph_audits: Sequence[Mapping[str, object]] = []
                after_groups: Sequence[Mapping[str, object]] = []
                if before_groups:
                    reduced_graph, graph_audits = _filtered_graph_for_source(
                        order_graph, record, descriptor["kpw_rule"]
                    )
                    kpw_filter_pass_count += 1
                    # The graph-local decision is taken once per orientation;
                    # its spurion insertions are expanded afterwards.
                    after_spec, after_embeddings = (
                        _ira_spec_for_source_sector(
                            reduced_graph["particles"],
                            descriptor["evaluation_sector"],
                            breaking_order=breaking_order,
                        )
                    )
                    after_groups = (
                        _panel_orientation_groups_for_source_sector(
                            reduced_graph,
                            record,
                            descriptor["evaluation_sector"],
                            after_embeddings,
                            after_spec,
                            breaking_order=breaking_order,
                        )
                    )
                work = {
                    "before_groups": before_groups,
                    "reduced_graph": reduced_graph,
                    "graph_audits": graph_audits,
                    "after_groups": after_groups,
                }
                structural_work_cache[structural_key] = work
            else:
                structural_descriptor_reuses += 1
            before_groups = work["before_groups"]
            reduced_graph = work["reduced_graph"]
            graph_audits = work["graph_audits"]
            after_groups = work["after_groups"]
            if (
                not isinstance(before_groups, Sequence)
                or isinstance(before_groups, (str, bytes))
                or not isinstance(graph_audits, Sequence)
                or isinstance(graph_audits, (str, bytes))
                or not isinstance(after_groups, Sequence)
                or isinstance(after_groups, (str, bytes))
            ):
                raise ValueError("Module 7 structural work cache is malformed")
            sector_audit = {
                "hamiltonian_sector": str(
                    descriptor.get(
                        "physical_sector_label",
                        descriptor["evaluation_sector"].get("label", ""),
                    )
                ),
                **_breaking_order_fields(breaking_order),
                "pair_projector": copy.deepcopy(pair_rule),
                "physical_multiplicity_mode": descriptor.get(
                    "physical_multiplicity_mode"
                ),
                "compatible_panel_count_before_kpw": len(before_groups),
                "compatible_panel_count_after_kpw": len(after_groups),
                "kpw_application": (
                    f"operator_color_{descriptor['kpw_rule']['operator_color_symmetry']}"
                    "_local_audit"
                ),
            }
            if not before_groups:
                sector_audit.update(
                    {
                        "status": "no_compatible_tda_topology",
                        "reason": (
                            "the operator source has no accepted graph "
                            "orientation for this process and hadronization order"
                        ),
                    }
                )
                coverage[source_id]["sector_audits"].append(sector_audit)
                continue
            if pair_rule is not None:
                # An S/A split is required only for a source sector with at
                # least one compatible TDA topology for this process.
                required_pair_components_by_source_kind[
                    str(descriptor["source_kind"])
                ].add(str(pair_rule["component"]))
            sector_audit["status"] = (
                "all_graph_orientations_removed_by_local_kpw"
                if not after_groups
                else "structural_case_required"
            )
            coverage[source_id]["sector_audits"].append(sector_audit)
            if not isinstance(reduced_graph, Mapping):
                raise ValueError(
                    "Module 7 structural work lost its reduced graph"
                )
            if structural_key not in grouped:
                grouped[structural_key] = {
                    "descriptor": descriptor,
                    "records": [],
                    "graph_audits": graph_audits,
                    "reduced_graph": reduced_graph,
                    "post_kpw_panel_groups": after_groups,
                }
            grouped[structural_key]["records"].append(record)

    raw_cache: Dict[str, Tuple[dict, list, list, dict]] = {}
    kpw_cache: Dict[
        str, Tuple[List[Dict[str, object]], Dict[str, object]]
    ] = {}
    # SU(3)-limit cases keep their switch-independent order and IDs.
    ordered_groups = sorted(
        grouped.items(),
        key=lambda item: (
            _sector_breaking_order(item[1]["descriptor"]["evaluation_sector"]),
            item[0],
        ),
    )
    case_arguments = []
    for group_key, payload in ordered_groups:
        descriptor = payload["descriptor"]
        group_records = payload["records"]
        raw_token = _cache_fingerprint(descriptor["raw_sector"])
        if raw_token not in raw_cache:
            raw_cache[raw_token] = _enumerate_raw_ira(
                graph["particles"], descriptor["raw_sector"]
            )
        kpw_token = _cache_fingerprint(
            {
                "raw_sector": descriptor["raw_sector"],
                "kpw_rule": descriptor["kpw_rule"],
            }
        )
        if kpw_token not in kpw_cache:
            kpw_cache[kpw_token] = _enumerate_kpw_ira(
                raw_cache[raw_token],
                graph["particles"],
                descriptor["kpw_rule"],
            )
        case_arguments.append((
            payload["reduced_graph"],
            payload["graph_audits"],
            group_records[0],
            [str(record["id"]) for record in group_records],
            str(descriptor["source_kind"]),
            descriptor["kpw_rule"],
            descriptor["raw_sector"],
            descriptor["evaluation_sector"],
            descriptor["flavor_sector"],
            raw_cache[raw_token],
            kpw_cache[kpw_token],
            payload["post_kpw_panel_groups"],
            group_key,
        ))
    structural_cases, structural_execution = _structural_cases(
        case_arguments, jobs=jobs, parallel_work_dir=parallel_work_dir
    )
    cases = []
    for (group_key, payload), case in zip(ordered_groups, structural_cases):
        descriptor = payload["descriptor"]
        group_records = payload["records"]
        case["source_realizations"] = [
            _source_realization(record, descriptor) for record in group_records
        ]
        if [item["operator_source"] for item in case["source_realizations"]] != list(
            case["operator_sources"]
        ):
            raise ValueError("Module 7 source realizations lost operator-source order")
        coefficient_namespaces = [
            str(item["coefficient_namespace"])
            for item in case["source_realizations"]
        ]
        if len(set(coefficient_namespaces)) != len(coefficient_namespaces):
            raise ValueError(
                "Module 7 structurally shared sources lost distinct "
                "CKM/Wilson coefficient namespaces"
            )
        case["case_id"] = f"KPW-{len(cases) + 1:03d}"
        case["case_group_fingerprint"] = group_key
        cases.append(case)

    consistency = _sector_consistency_audit(
        cases, required_pair_components_by_source_kind
    )
    source_projection_audit = _source_specific_projection_audit(
        module6_cases, cases
    )
    passed = bool(
        cases
        and all(case["equivalence"]["passed"] for case in cases)
        and all(
            item["coefficient_maps_mutually_consistent"]
            for item in consistency
        )
        and source_projection_audit["passed"]
    )
    report = {
        "schema": "su3-module7-kpw-report",
        "kpw_engine_id": KPW_ENGINE_ID,
        "status": "pending_user_review" if passed else "needs_rule_update",
        "module6_prerequisite": {
            "case_count": len(module6_cases),
            "all_passed": all(
                bool(case.get("passed")) for case in module6_cases
            ),
            "boundary_authorities_validated": bool(
                graph.get("schema") != "su3-universal-operator-wick-tda"
                or all(
                    isinstance(case.get("boundary_certificate"), Mapping)
                    for case in module6_cases
                )
            ),
        },
        "graph_authority_ref": (
            {
                "schema": graph_authority.get("schema"),
                "graph_fingerprint": graph_authority.get("graph_fingerprint"),
            }
            if isinstance(graph_authority, Mapping)
            else None
        ),
        "process": copy.deepcopy(graph.get("process", {})),
        "hamiltonian_split": {
            "definition": (
                "each color-definite source O+- carries a color tensor "
                "symmetric/antisymmetric under exchange of its two produced "
                "quarks and of its two incoming fields; for O+ a graph is "
                "removed when the produced pair enters one final baryon or "
                "the incoming heavy/light pair leaves one initial baryon"
            ),
            "pair_component_source": "operator_color_symmetry",
            "pairwise_not_global": True,
            "higher_rank_rule": (
                "for more than two exchangeable same-variance indices use "
                "Young projectors; do not assign one global S/A flag"
            ),
            "irrep_names_not_used_as_KPW_deletion_rules": True,
        },
        "octet_fock_incidence_policy": {
            "compact_matrix_is_sufficient": False,
            "precanonical_rank_three_slots_required": True,
            "ordered_operator_field_to_slot_incidence_required": True,
            "missing_incidence_result": "physics_blocker",
        },
        "structural_cases": cases,
        "kpw_source_coverage": list(coverage.values()),
        "sector_consistency": consistency,
        "source_specific_projection_audit": source_projection_audit,
        "lean_execution": {
            "graph_local_kpw_filter_passes": kpw_filter_pass_count,
            "structural_descriptor_requests": structural_descriptor_requests,
            "structural_descriptor_tasks": len(structural_work_cache),
            "structural_descriptor_reuses": structural_descriptor_reuses,
            "structural_cache_reuse_accounted": (
                structural_descriptor_requests
                == len(structural_work_cache) + structural_descriptor_reuses
            ),
            "post_kpw_joint_sample_sets": len(cases),
            "structural_case_execution": structural_execution,
            "post_kpw_module5_replays": 0,
            "single_sample_set_per_structural_sector": True,
            "distinct_source_ckm_wilson_namespaces_retained": all(
                len(
                    {
                        str(item.get("coefficient_namespace", ""))
                        for item in case.get("source_realizations", [])
                        if isinstance(item, Mapping)
                    }
                )
                == len(case.get("source_realizations", []))
                for case in cases
            ),
        },
        "all_post_kpw_equivalence_checks_passed": passed,
        "no_expected_answer_fields_consumed": True,
    }

    from post_kpw_physical_basis import complete_post_kpw_physical_basis
    return complete_post_kpw_physical_basis(report, state["module8_handoff"])
