#!/usr/bin/env python
"""Run the operator -> IRA/TDA -> comparison pipeline from one input spec.

All amplitudes, ranks, graph counts, and maps are runtime outputs.  The process
spec contains only theory scope, external states, and tensor conventions.
"""

from __future__ import annotations

import copy
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from itertools import permutations, product
import json
import multiprocessing
import pickle
import random
import re
import tempfile
import time
from pathlib import Path
from collections.abc import Mapping, Sequence
from typing import Dict, List, Tuple

from su3_resource_policy import configure_single_thread_numeric_kernels

# Process parallelism owns the available cores; numerical kernels stay
# single-threaded so a worker pool cannot multiply itself into oversubscription.
configure_single_thread_numeric_kernels()

import numpy as np

from check_tda_ira_equivalence import _basis_report, containment_audit, independent_basis_audit
from project_hamiltonian import flavor_breaking_spurion, project_operator_records
from su3_common import (
    _copy_json_tree,
    _process_input_authority,
)
from su3_particle_registry import resolve_component_registry_key
from universal_wick_tda import (
    SPURION_STAGE,
    _derive_universal_operator_graph,
    _normalized_particles_authority,
    _universal_graph_authority,
    normalize_external_particles,
)
from weak_operator_compiler import (
    _compiled_operator_authority,
    compile_q1_q10_operator_records,
    fierz_produced_pair,
)
from su3_ira import (
    Endpoint,
    TensorDef,
    _all_indices,
    _epsilon_tensors,
    _flat_index,
    _levi,
    _random_tensor,
    _tensor_nullspace,
    _tensor_nullspace_matrix,
    enumerate_candidates,
    identical_projected_representation_product,
    parse_tensors,
    representation_product,
    slot_permutation_authority,
    tensor_product_irreps,
)


PRIMES = (1000003, 1000033, 1000037)
CONTRACTION_AST_SCHEMA = "su3-contraction-ast"
MODULE_BOUNDARY_CERTIFICATE_SCHEMA = "su3-module-boundary-certificate"
MODULE5_WORK_UNIT_SCHEMA = "su3-module5-work-unit-authority"


def _content_fingerprint(value: object) -> str:
    return sha256(
        json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
    ).hexdigest()


SPURION_TENSOR = "S"
SPURION_LATEX = r"\mathcal S"


def _su3_breaking_orders(theory_scope: Mapping[str, object]) -> Tuple[int, ...]:
    """Return the SU(3)-breaking orders requested by the normalized scope."""

    return (0, 1) if theory_scope.get("su3_breaking") == "first_order" else (0,)


def _without_default_su3_breaking(
    flavor_spec: Mapping[str, object],
) -> Mapping[str, object]:
    """Return the input without an explicit default ``su3_breaking="none"``.

    The default is the absent switch, so both spellings are one input; a
    theory scope that held only the default is removed with it.  An input
    that does not state the default is returned as the same object.
    """

    def states_default(owner: object) -> bool:
        scope = owner.get("theory_scope") if isinstance(owner, Mapping) else None
        return isinstance(scope, Mapping) and scope.get("su3_breaking") == "none"

    if not any(
        map(states_default, (flavor_spec, flavor_spec.get("hamiltonian")))
    ):
        return flavor_spec
    canonical = copy.deepcopy(dict(flavor_spec))
    for owner in (canonical, canonical.get("hamiltonian")):
        if states_default(owner):
            scope = {
                key: value
                for key, value in owner["theory_scope"].items()
                if key != "su3_breaking"
            }
            if scope:
                owner["theory_scope"] = scope
            else:
                del owner["theory_scope"]
    return canonical


def _sector_breaking_order(sector: Mapping[str, object]) -> int:
    return int(sector.get("breaking_order", 0))


def _breaking_order_fields(order: int) -> Dict[str, int]:
    """Tag order-1 reports; SU(3)-limit reports keep their schema unchanged."""

    return {"breaking_order": int(order)} if int(order) else {}


def _hamiltonian_sector_label(irrep: object, order: int) -> str:
    return f"H({irrep})" + (rf"\otimes{SPURION_LATEX}" if int(order) else "")


def _source_sector_label(source: object, irrep: object, order: int) -> str:
    return f"{source}:{_hamiltonian_sector_label(irrep, order)}"


def _sector_input_label(
    record: Mapping[str, object], sector: Mapping[str, object]
) -> str:
    return _source_sector_label(
        record["id"], sector["label"], _sector_breaking_order(sector)
    )


def _case_label(case: Mapping[str, object]) -> str:
    return _source_sector_label(
        case.get("operator_source"),
        case.get("hamiltonian_irrep"),
        int(case.get("breaking_order", 0)),
    )


def _graph_at_breaking_order(
    graph: Mapping[str, object], breaking_order: int
) -> Mapping[str, object]:
    """Return the graph seen by one SU(3)-breaking order.

    Orientations and topologies that vanish identically in the SU(3) limit
    are drawn but contribute only at first order; an SU(3)-limit sector sees
    exactly the graph of the orientations that survive the limit.
    """

    def vanishes(item: object) -> bool:
        return isinstance(item, Mapping) and bool(item.get("vanishes_in_su3_limit"))

    panels = [panel for panel in graph.get("panels", []) if isinstance(panel, Mapping)]
    if breaking_order or not any(
        vanishes(panel) or any(map(vanishes, panel.get("raw_orientations", [])))
        for panel in panels
    ):
        return graph
    return {
        **graph,
        "panels": [
            {
                **panel,
                "raw_orientations": [
                    orientation
                    for orientation in panel.get("raw_orientations", [])
                    if not vanishes(orientation)
                ],
            }
            for panel in panels
            if not vanishes(panel)
        ],
    }


def _with_breaking_sectors(
    sector_inputs: Sequence[Tuple[Mapping[str, object], Mapping[str, object]]],
    theory_scope: Mapping[str, object],
) -> List[Tuple[Mapping[str, object], Mapping[str, object]]]:
    """Give every physical source sector its first-order spurion twin.

    The twin keeps the Hamiltonian irrep, projector and physical projection of
    its parent; only one traceless spurion is added to the tensor product.
    """

    return [
        (record, {**sector, "breaking_order": order} if order else sector)
        for record, sector in sector_inputs
        for order in _su3_breaking_orders(theory_scope)
    ]


def _source_sector_ref(
    operator_source: object,
    hamiltonian_irrep: object,
    hamiltonian_projector: object,
    hamiltonian_multiplicity_embedding: object,
    *,
    breaking_order: int,
) -> Dict[str, object]:
    source = str(operator_source)
    irrep = str(hamiltonian_irrep)
    if not source or not irrep:
        raise ValueError("module boundary lost its physical source-sector identity")
    return {
        "operator_source": source,
        "hamiltonian_irrep": irrep,
        "hamiltonian_projector": copy.deepcopy(hamiltonian_projector),
        "hamiltonian_multiplicity_embedding": copy.deepcopy(
            hamiltonian_multiplicity_embedding
        ),
        **_breaking_order_fields(breaking_order),
    }


def _attach_module_boundary(
    report: Dict[str, object],
    *,
    module: int,
    authority: Mapping[str, object],
) -> Dict[str, object]:
    authority_schema = authority.get("schema")
    if not isinstance(authority_schema, str) or not authority_schema:
        raise ValueError(f"Module {module} boundary authority has no schema")
    report["evaluation_authority"] = _copy_json_tree(dict(authority))
    report["boundary_certificate"] = {
        "schema": MODULE_BOUNDARY_CERTIFICATE_SCHEMA,
        "module": module,
        "authority_schema": authority_schema,
        "authority_fingerprint": _content_fingerprint(authority),
        "source_sector_ref": _source_sector_ref(
            report.get("operator_source"),
            report.get("hamiltonian_irrep"),
            report.get("hamiltonian_projector"),
            report.get("hamiltonian_multiplicity_embedding"),
            breaking_order=int(report.get("breaking_order", 0)),
        ),
    }
    return report


def _ira_contraction_ast(candidate: Mapping[str, object]) -> Dict[str, object]:
    """Serialize one IRA endpoint pairing without parsing display LaTeX."""

    candidate_id = candidate.get("id")
    if isinstance(candidate_id, bool) or not isinstance(candidate_id, int):
        raise ValueError("IRA candidate id must be an integer")
    raw_pairs = candidate.get("pairs")
    if not isinstance(raw_pairs, list):
        raise ValueError(f"IRA candidate {candidate_id} has no machine pairs")
    pairs = []
    upper_endpoints = set()
    lower_endpoints = set()
    for index, raw_pair in enumerate(raw_pairs):
        if (
            not isinstance(raw_pair, (list, tuple))
            or len(raw_pair) != 2
            or not all(isinstance(endpoint, str) and endpoint for endpoint in raw_pair)
        ):
            raise ValueError(
                f"IRA candidate {candidate_id} pair {index} is malformed"
            )
        upper, lower = str(raw_pair[0]), str(raw_pair[1])
        if not re.fullmatch(r".+\.u[0-9]+", upper):
            raise ValueError(
                f"IRA candidate {candidate_id} upper endpoint {upper!r} is malformed"
            )
        if not re.fullmatch(r".+\.l[0-9]+", lower):
            raise ValueError(
                f"IRA candidate {candidate_id} lower endpoint {lower!r} is malformed"
            )
        if upper in upper_endpoints or lower in lower_endpoints:
            raise ValueError(
                f"IRA candidate {candidate_id} does not close each endpoint once"
            )
        upper_endpoints.add(upper)
        lower_endpoints.add(lower)
        pairs.append({"upper": upper, "lower": lower})
    return {
        "schema": CONTRACTION_AST_SCHEMA,
        "kind": "ira_pairing",
        "candidate_id": candidate_id,
        "pairs": pairs,
    }


def _tda_contraction_ast(
    group: Mapping[str, object], candidate_id: str
) -> Dict[str, object]:
    """Serialize a graph-derived signed sum of exact machine tensor factors."""

    if not isinstance(candidate_id, str) or not candidate_id:
        raise ValueError("TDA candidate id must be a non-empty string")
    raw_terms = group.get("terms")
    if not isinstance(raw_terms, list) or not raw_terms:
        raise ValueError(f"TDA candidate {candidate_id} has no machine terms")
    terms = []
    for term_index, raw_term in enumerate(raw_terms):
        if not isinstance(raw_term, Mapping):
            raise ValueError(
                f"TDA candidate {candidate_id} term {term_index} is malformed"
            )
        sign = raw_term.get("sign")
        if isinstance(sign, bool) or not isinstance(sign, int) or sign == 0:
            raise ValueError(
                f"TDA candidate {candidate_id} term {term_index} has invalid sign"
            )
        raw_factors = raw_term.get("factors")
        if not isinstance(raw_factors, list) or not raw_factors:
            raise ValueError(
                f"TDA candidate {candidate_id} term {term_index} has no factors"
            )
        factors = []
        upper_count: Counter[str] = Counter()
        lower_count: Counter[str] = Counter()
        for factor_index, raw_factor in enumerate(raw_factors):
            if not isinstance(raw_factor, Mapping):
                raise ValueError(
                    f"TDA candidate {candidate_id} factor {factor_index} is malformed"
                )
            tensor = raw_factor.get("tensor")
            upper = raw_factor.get("upper")
            lower = raw_factor.get("lower")
            if (
                not isinstance(tensor, str)
                or not tensor
                or not isinstance(upper, list)
                or not isinstance(lower, list)
                or not all(isinstance(label, str) and label for label in upper + lower)
            ):
                raise ValueError(
                    f"TDA candidate {candidate_id} factor {factor_index} is malformed"
                )
            upper_count.update(upper)
            lower_count.update(lower)
            factors.append(copy.deepcopy(dict(raw_factor)))
        labels = set(upper_count) | set(lower_count)
        if any(
            upper_count[label] != 1 or lower_count[label] != 1 for label in labels
        ):
            raise ValueError(
                f"TDA candidate {candidate_id} term {term_index} has open indices"
            )
        terms.append({"sign": sign, "factors": factors})
    raw_machine_factors = group.get("raw_machine_factors", [])
    if not isinstance(raw_machine_factors, list):
        raise ValueError(
            f"TDA candidate {candidate_id} raw machine factors are malformed"
        )
    return {
        "schema": CONTRACTION_AST_SCHEMA,
        "kind": "tda_linear_combination",
        "candidate_id": candidate_id,
        "terms": terms,
        "raw_machine_factors": copy.deepcopy(raw_machine_factors),
    }


def _multiplet_key(value: object) -> str:
    return "".join(ch for ch in str(value or "").lower() if ch.isalnum())


def _raw_irreps(upper: int, lower: int) -> List[Dict[str, int]]:
    decomposition: Counter[Tuple[int, int]] = Counter({(0, 0): 1})
    for factor in [(1, 0)] * upper + [(0, 1)] * lower:
        next_decomposition: Counter[Tuple[int, int]] = Counter()
        for left, left_mult in decomposition.items():
            for result, product_mult in tensor_product_irreps(left, factor):
                next_decomposition[result] += left_mult * product_mult
        decomposition = next_decomposition
    return [
        {"p": irrep[0], "q": irrep[1], "multiplicity": multiplicity}
        for irrep, multiplicity in sorted(decomposition.items())
    ]


def _is_fixed_light_flavor(value: object) -> bool:
    return str(value) in {"u", "d", "s"}


def _delta_embedded_triplet_coordinates(dimension: int = 3) -> List[int]:
    """Derive the trace coordinates of H_k^{ij}=h^i delta_k^j."""

    if dimension != 3:
        raise ValueError("the current flavor engine is SU(3)")
    probe = 0
    symmetric_trace = Fraction(0)
    antisymmetric_trace = Fraction(0)
    for contracted in range(dimension):
        direct = int(contracted == probe)
        exchanged = 1
        symmetric_trace += Fraction(direct + exchanged, 2)
        antisymmetric_trace += Fraction(direct - exchanged, 2)
    if symmetric_trace.denominator != 1 or antisymmetric_trace.denominator != 1:
        raise ValueError("triplet multiplicity coordinates are not integral")
    return [int(symmetric_trace), int(antisymmetric_trace)]


def _record_has_complete_light_penguin_sum(record: Mapping[str, object]) -> bool:
    """Whether the pair current spans the complete light SU(3) triplet."""

    domains = record.get("flavor_domains", {})
    return bool(
        record.get("sum_component") == "light_flavor_sum"
        and isinstance(domains, Mapping)
        and set(map(str, domains.get("sum_light", []))) == {"u", "d", "s"}
    )


def _source_sectors(record: Mapping[str, object]) -> List[Dict[str, object]]:
    """Derive Hamiltonian irrep sectors from one operator field record.

    A Fierz-fixed produced pair (LL color-definite source) has a definite
    pair symmetry, so a complete light-sum penguin triplet is the definite
    3_S or 3_A copy rather than a linked two-copy embedding.
    """

    signature = record.get("hamiltonian_index_signature", {})
    upper = int(signature.get("upper_count", 0))
    lower = int(signature.get("lower_count", 0))
    family = str(record.get("family", ""))
    linked_light_sum = (
        fierz_produced_pair(record) is None
        and _record_has_complete_light_penguin_sum(record)
    )
    if (upper, lower) == (2, 1):
        traceless = [
            {
                "label": "15",
                "irrep": [2, 1],
                "canonical_upper": 2,
                "canonical_lower": 1,
                "upper_symmetry": "symmetric",
                "traceless": True,
                "projector": "identity",
            },
            {
                "label": "bar6",
                "irrep": [0, 2],
                "canonical_upper": 2,
                "canonical_lower": 1,
                "upper_symmetry": "antisymmetric",
                "traceless": True,
                "projector": "identity",
            },
        ]
        generic_triplets = [
            {
                "label": "3_S",
                "irrep": [1, 0],
                "canonical_upper": 1,
                "canonical_lower": 0,
                "projector": "triplet_s",
            },
            {
                "label": "3_A",
                "irrep": [1, 0],
                "canonical_upper": 1,
                "canonical_lower": 0,
                "projector": "triplet_a",
            },
        ]
        if family == "qcd_penguin" and linked_light_sum:
            return [
                {
                    "label": "3_P",
                    "irrep": [1, 0],
                    "canonical_upper": 1,
                    "canonical_lower": 0,
                    "projector": "qcd_triplet",
                    "multiplicity_embedding": {
                        "basis": ["3_S", "3_A"],
                        "coordinates": _delta_embedded_triplet_coordinates(),
                        "status": "fixed_by_operator_field_tensor",
                        "derivation": (
                            "project H_k^{ij}=h^i delta_k^j with the Module 1 "
                            "symmetric/antisymmetric trace projectors"
                        ),
                    },
                }
            ]
        if family == "electroweak_penguin" and linked_light_sum:
            return traceless + [
                {
                    "label": "3_EW",
                    "irrep": [1, 0],
                    "canonical_upper": 1,
                    "canonical_lower": 0,
                    "projector": "ew_triplet",
                    "multiplicity_embedding": {
                        "basis": ["3_S", "3_A"],
                        "status": "fixed_by_charge_octet_operator_tensor",
                    },
                }
            ]
        return traceless + generic_triplets
    if (upper, lower) == (1, 2):
        traceless = [
            {
                "label": "bar15",
                "irrep": [1, 2],
                "canonical_upper": 1,
                "canonical_lower": 2,
                "lower_symmetry": "symmetric",
                "traceless": True,
                "projector": "identity",
            },
            {
                "label": "6",
                "irrep": [2, 0],
                "canonical_upper": 1,
                "canonical_lower": 2,
                "lower_symmetry": "antisymmetric",
                "traceless": True,
                "projector": "identity",
            },
        ]
        generic_triplets = [
            {
                "label": "bar3_S",
                "irrep": [0, 1],
                "canonical_upper": 0,
                "canonical_lower": 1,
                "projector": "bartriplet_s",
            },
            {
                "label": "bar3_A",
                "irrep": [0, 1],
                "canonical_upper": 0,
                "canonical_lower": 1,
                "projector": "bartriplet_a",
            },
        ]
        if family == "qcd_penguin" and linked_light_sum:
            return [
                {
                    "label": "bar3_P",
                    "irrep": [0, 1],
                    "canonical_upper": 0,
                    "canonical_lower": 1,
                    "projector": "barqcd_triplet",
                    "multiplicity_embedding": {
                        "basis": ["bar3_S", "bar3_A"],
                        "coordinates": _delta_embedded_triplet_coordinates(),
                        "status": "fixed_by_operator_field_tensor",
                        "derivation": (
                            "evaluate the conjugate delta embedding with the dual "
                            "symmetric/antisymmetric trace projectors"
                        ),
                    },
                }
            ]
        if family == "electroweak_penguin" and linked_light_sum:
            return traceless + [
                {
                    "label": "bar3_EW",
                    "irrep": [0, 1],
                    "canonical_upper": 0,
                    "canonical_lower": 1,
                    "projector": "barew_triplet",
                    "multiplicity_embedding": {
                        "basis": ["bar3_S", "bar3_A"],
                        "status": "fixed_by_charge_octet_operator_tensor",
                    },
                }
            ]
        return traceless + generic_triplets
    if (upper, lower) == (1, 1):
        upper_fields = signature.get("upper_fields", [])
        lower_fields = signature.get("lower_fields", [])
        upper_flavor = upper_fields[0].get("flavor") if upper_fields else None
        lower_flavor = lower_fields[0].get("flavor") if lower_fields else None
        sectors = [
            {
                "label": "8",
                "irrep": [1, 1],
                "canonical_upper": 1,
                "canonical_lower": 1,
                "traceless": True,
                "projector": "identity",
            }
        ]
        if not (
            _is_fixed_light_flavor(upper_flavor)
            and _is_fixed_light_flavor(lower_flavor)
            and upper_flavor != lower_flavor
        ):
            sectors.append(
                {
                    "label": "1",
                    "irrep": [0, 0],
                    "canonical_upper": 0,
                    "canonical_lower": 0,
                    "projector": "matrix_singlet",
                }
            )
        return sectors
    if (upper, lower) == (2, 0):
        return [
            {
                "label": "6",
                "irrep": [2, 0],
                "canonical_upper": 2,
                "canonical_lower": 0,
                "upper_symmetry": "symmetric",
                "projector": "identity",
            },
            {
                "label": "bar3",
                "irrep": [0, 1],
                "canonical_upper": 0,
                "canonical_lower": 1,
                "projector": "two_upper_bar3",
            },
        ]
    if (upper, lower) == (0, 2):
        return [
            {
                "label": "bar6",
                "irrep": [0, 2],
                "canonical_upper": 0,
                "canonical_lower": 2,
                "lower_symmetry": "symmetric",
                "projector": "identity",
            },
            {
                "label": "3",
                "irrep": [1, 0],
                "canonical_upper": 1,
                "canonical_lower": 0,
                "projector": "two_lower_3",
            },
        ]
    if (upper, lower) == (1, 0):
        return [
            {
                "label": "3",
                "irrep": [1, 0],
                "canonical_upper": 1,
                "canonical_lower": 0,
                "projector": "identity",
            }
        ]
    if (upper, lower) == (0, 1):
        return [
            {
                "label": "bar3",
                "irrep": [0, 1],
                "canonical_upper": 0,
                "canonical_lower": 1,
                "projector": "identity",
            }
        ]
    return [
        {
            "label": f"raw_u{upper}_l{lower}",
            "irreps": _raw_irreps(upper, lower),
            "canonical_upper": upper,
            "canonical_lower": lower,
            "projector": "identity",
        }
    ]


def _projection_prefixes(label: str) -> Tuple[str, ...] | None:
    patterns = {
        "15": ("H(15)",),
        "bar15": ("H(bar15)",),
        "bar6": ("Hhat(bar6)", "H(bar6)"),
        "6": ("Hhat(6)", "H(6)"),
        "3_S": ("H(3_S)",),
        "3_A": ("H(3_A)",),
        "bar3_S": ("H(bar3_S)",),
        "bar3_A": ("H(bar3_A)",),
        "3_P": ("H(3_S)", "H(3_A)"),
        "3_EW": ("H(3_S)", "H(3_A)"),
        "bar3_P": ("H(bar3_S)", "H(bar3_A)"),
        "bar3_EW": ("H(bar3_S)", "H(bar3_A)"),
        "8": ("H(8)",),
        "1": ("H(1)",),
        "3": ("H(3)",),
        "bar3": ("H(bar3)",),
    }
    return patterns.get(label)


def _sector_has_nonzero_projection(
    sector: Mapping[str, object], projection: Mapping[str, object]
) -> bool:
    label = str(sector.get("label", ""))
    nonzero = {
        str(item) for item in projection.get("nonzero_projected_tensors", [])
    }
    expected = _projection_prefixes(label)
    if expected is None:
        return bool(nonzero)
    return any(any(name.startswith(prefix) for prefix in expected) for name in nonzero)


def _physical_projection_for_sector(
    record: Mapping[str, object],
    sector: Mapping[str, object],
    projection: Mapping[str, object],
) -> Dict[str, object]:
    label = str(sector.get("label", ""))
    prefixes = _projection_prefixes(label)
    all_components = projection.get("projected_components", {})
    if not isinstance(all_components, Mapping):
        all_components = {}
    selected = {
        str(name): copy.deepcopy(entries)
        for name, entries in all_components.items()
        if isinstance(entries, list)
        and entries
        and (
            prefixes is None
            or any(str(name).startswith(prefix) for prefix in prefixes)
        )
    }
    return {
        "operator_source": str(record.get("id", "operator")),
        "operator_family": str(record.get("family", "")),
        "operator_record_fingerprint": str(
            record.get("record_fingerprint", "")
        ),
        "hamiltonian_irrep": label,
        "ckm": record.get("ckm"),
        "wilson": record.get("wilson"),
        "renormalization_scale": record.get("renormalization_scale"),
        "renormalization_scheme": record.get("renormalization_scheme"),
        "fierz_convention": record.get("fierz_convention"),
        "multiplicity_embedding": copy.deepcopy(
            sector.get("multiplicity_embedding")
        ),
        "hamiltonian_projector": str(
            sector.get("projector", "identity")
        ),
        "raw_hamiltonian_shape": {
            "upper": int(
                record.get("hamiltonian_index_signature", {}).get(
                    "upper_count", 0
                )
            ),
            "lower": int(
                record.get("hamiltonian_index_signature", {}).get(
                    "lower_count", 0
                )
            ),
        },
        "canonical_hamiltonian_shape": {
            "upper": int(sector.get("canonical_upper", 0)),
            "lower": int(sector.get("canonical_lower", 0)),
        },
        "component_rule": copy.deepcopy(projection.get("component_rule", {})),
        "projected_components": selected,
        "nonzero_projected_tensors": list(selected),
        "substitution_stage": "after generic minimal IRA basis construction",
        "substitution_complete": bool(selected),
    }


def _particle_ira_entry(
    particle: Mapping[str, object], stage: str
) -> Tuple[Dict[str, object], Dict[str, object]]:
    pid = str(particle["id"])
    name = f"I:{pid}" if stage == "initial" else f"F:{pid}"
    registry_key = resolve_component_registry_key(particle)
    key = _multiplet_key(registry_key or particle.get("multiplet", pid))
    latex = str(particle.get("latex", pid))
    if stage == "final":
        latex = rf"({latex}^{{\rm T}})"
    explicit = particle.get("ira_tensor")
    if isinstance(explicit, Mapping):
        entry = dict(explicit)
        entry.update({"name": name, "latex": str(entry.get("latex", latex))})
        return entry, {"kind": str(particle.get("tda_embedding", "identity"))}

    representation = particle.get("representation", particle.get("irrep"))
    has_explicit_representation = representation is not None

    # Registry keys (normalized) first; the legacy aliases remain for
    # particles that no registry entry resolves.
    antitriplet_baryons = {
        "bcbar3",
        "bbbar3",
        "bb",
        "bbbaryonbar3",
        "hbaryonqbar3",
    }
    sextet_baryons = {"bc6", "bb6", "bcbaryon6", "bbbaryon6", "hbaryonq6"}
    octet_baryons = {"bnoctet"}
    decuplet_baryons = {"bddecuplet"}
    octet_antibaryons = {"bbarnoctet"}
    decuplet_antibaryons = {"bbarddecuplet"}
    meson_matrices = {"p8", "pnonet", "v8", "vnonet", "snonet", "shnonet"}
    tetraquark_matrices = {"snonet4q", "shnonet4q"}
    if not has_explicit_representation and key == "flavorsinglet":
        if stage != "final":
            raise ValueError(
                "initial flavor singlets require an explicit ira_tensor in the current contract"
            )
        composition = str(particle.get("composition_class", ""))
        light_slots = particle.get("light_slots", [])
        embedding = (
            "final_singlet_matrix_trace"
            if composition in {"", "light_qqbar_singlet"} and light_slots
            else "identity"
        )
        return (
            {
                "name": name,
                "upper": [],
                "lower": [],
                "irrep": [0, 0],
                "latex": latex,
                "traceless": False,
            },
            {"kind": embedding},
        )
    if not has_explicit_representation and key in antitriplet_baryons:
        if stage == "initial":
            return (
                {"name": name, "upper": [], "lower": ["i"], "irrep": [0, 1], "latex": latex, "traceless": False},
                {"kind": "initial_antitriplet_baryon_dual"},
            )
        return (
            {"name": name, "upper": ["i"], "lower": [], "irrep": [1, 0], "latex": latex, "traceless": False},
            {"kind": "final_antitriplet_baryon_dual"},
        )
    if not has_explicit_representation and key in sextet_baryons:
        if stage == "initial":
            return (
                {"name": name, "upper": ["i", "j"], "lower": [], "irrep": [2, 0], "upper_symmetry": "symmetric", "latex": latex},
                {"kind": "identity"},
            )
        return (
            {"name": name, "upper": [], "lower": ["i", "j"], "irrep": [0, 2], "lower_symmetry": "symmetric", "latex": latex},
            {"kind": "identity"},
        )
    if not has_explicit_representation and key in octet_baryons:
        if stage != "final":
            raise ValueError("initial light-octet baryons require an explicit ira_tensor/tda_embedding in the current contract")
        return (
            {"name": name, "upper": ["i"], "lower": ["j"], "irrep": [1, 1], "traceless": True, "latex": latex},
            {"kind": "final_octet_rank3"},
        )
    if not has_explicit_representation and key in decuplet_baryons:
        if stage != "final":
            raise ValueError("initial light-decuplet baryons require an explicit ira_tensor in the current contract")
        return (
            {"name": name, "upper": [], "lower": ["i", "j", "k"], "irrep": [0, 3], "lower_symmetry": "symmetric", "latex": latex},
            {"kind": "identity"},
        )
    if not has_explicit_representation and key in octet_antibaryons:
        if stage != "final":
            raise ValueError("initial light-octet antibaryons require an explicit ira_tensor/tda_embedding in the current contract")
        # Outgoing antibaryon octet: three produced antiquarks carry upper
        # valence indices, Xbar^{abc} = epsilon^{abm} Xbar^c_m.
        return (
            {"name": name, "upper": ["i"], "lower": ["j"], "irrep": [1, 1], "traceless": True, "latex": latex},
            {"kind": "three_upper_to_matrix"},
        )
    if not has_explicit_representation and key in decuplet_antibaryons:
        if stage != "final":
            raise ValueError("initial light-antidecuplet baryons require an explicit ira_tensor in the current contract")
        return (
            {"name": name, "upper": ["i", "j", "k"], "lower": [], "irrep": [3, 0], "upper_symmetry": "symmetric", "latex": latex},
            {"kind": "identity"},
        )
    if not has_explicit_representation and key in tetraquark_matrices:
        if stage != "final":
            raise ValueError("initial tetraquark nonets require an explicit ira_tensor in the current contract")
        # Outgoing diquark-antidiquark nonet: two produced quarks (lower) and two antiquarks (upper),
        # T_{ab}^{cd} = epsilon_{abx} epsilon^{cdy} T^x_y, the same (1,1) matrix as q qbar.
        return (
            {"name": name, "upper": ["i"], "lower": ["j"], "irreps": [[1, 1], [0, 0]], "traceless": False, "latex": latex},
            {"kind": "two_lower_two_upper_to_matrix"},
        )
    if not has_explicit_representation and key in meson_matrices:
        traceless = key in {"p8", "v8"}
        irreps = [[1, 1]] if traceless else [[1, 1], [0, 0]]
        return (
            {"name": name, "upper": ["i"], "lower": ["j"], "irreps": irreps, "traceless": traceless, "latex": latex},
            {"kind": "identity"},
        )

    if isinstance(representation, Mapping):
        p, q = int(representation.get("p", 0)), int(representation.get("q", 0))
    elif isinstance(representation, Sequence) and not isinstance(representation, (str, bytes)) and len(representation) == 2:
        p, q = int(representation[0]), int(representation[1])
    else:
        light_slots = particle.get("light_slots", [])
        if isinstance(light_slots, list) and len(light_slots) == 1:
            kind = str(light_slots[0].get("kind", "quark")) if isinstance(light_slots[0], Mapping) else "quark"
            p, q = ((1, 0) if kind == "quark" else (0, 1))
        else:
            raise ValueError(
                f"particle {pid}: provide a recognized multiplet or explicit representation/ira_tensor"
            )
    upper, lower = (p, q) if stage == "initial" else (q, p)
    entry = {
        "name": name,
        "upper": [f"u{i}" for i in range(upper)],
        "lower": [f"l{i}" for i in range(lower)],
        "irrep": [upper, lower],
        "upper_symmetry": "symmetric" if upper > 1 else "none",
        "lower_symmetry": "symmetric" if lower > 1 else "none",
        "traceless": bool(upper and lower),
        "latex": latex,
    }
    light_slots = [
        slot
        for slot in particle.get("light_slots", [])
        if isinstance(slot, Mapping)
    ]
    if stage == "initial":
        raw_upper = sum(str(slot.get("kind")) == "quark" for slot in light_slots)
        raw_lower = sum(str(slot.get("kind")) == "antiquark" for slot in light_slots)
    else:
        raw_upper = sum(str(slot.get("kind")) == "antiquark" for slot in light_slots)
        raw_lower = sum(str(slot.get("kind")) == "quark" for slot in light_slots)
    explicit_embedding = str(particle.get("tda_embedding", "")).strip()
    if explicit_embedding:
        embedding = explicit_embedding
    elif (raw_upper, raw_lower) == (upper, lower):
        embedding = "identity"
    elif (raw_upper, raw_lower) == (2, 0) and (upper, lower) == (0, 1):
        embedding = "two_upper_to_one_lower"
    elif (raw_upper, raw_lower) == (0, 2) and (upper, lower) == (1, 0):
        embedding = "two_lower_to_one_upper"
    elif (raw_upper, raw_lower) == (0, 3) and (upper, lower) == (1, 1):
        embedding = "three_lower_to_matrix"
    elif (raw_upper, raw_lower) == (3, 0) and (upper, lower) == (1, 1):
        embedding = "three_upper_to_matrix"
    elif (raw_upper, raw_lower) == (1, 1) and (upper, lower) == (0, 0):
        embedding = (
            "initial_singlet_matrix_trace"
            if stage == "initial"
            else "final_singlet_matrix_trace"
        )
    else:
        embedding = ""
    if not embedding:
        raise ValueError(
            f"particle {pid}: valence TDA variance ({raw_upper},{raw_lower}) "
            f"cannot be converted to canonical ({upper},{lower}); provide tda_embedding"
        )
    return entry, {
        "kind": embedding,
        "source": "explicit" if explicit_embedding else "derived from valence variance and Dynkin representation",
        "raw_valence_variance": [raw_upper, raw_lower],
        "canonical_variance": [upper, lower],
    }


def _particle_exchange_groups(
    particle_data: Mapping[str, object], *, physical_projection: bool
) -> List[Dict[str, object]]:
    """Derive slot actions or explicit physical projections, never both.

    ``exchangeable_slot_group`` denotes exchangeable ordered slots.  A physical
    Sym/wedge projection requires the separate ``physical_identical_group``
    declaration and is therefore never inferred merely from equal multiplets.
    """

    grouped: Dict[str, List[Mapping[str, object]]] = {}
    field = (
        "physical_identical_group"
        if physical_projection
        else "exchangeable_slot_group"
    )
    final_particles = [
        particle
        for particle in particle_data.get("final", [])
        if isinstance(particle, Mapping)
    ]
    explicitly_grouped_ids: set[int] = set()
    for particle in final_particles:
        raw_group = particle.get(field)
        group = str(raw_group or "").strip()
        if group:
            grouped.setdefault(group, []).append(particle)
            explicitly_grouped_ids.add(id(particle))
    if not physical_projection:
        automatic: Dict[str, List[Mapping[str, object]]] = {}
        for particle in final_particles:
            if id(particle) in explicitly_grouped_ids:
                continue
            registry_key = resolve_component_registry_key(particle)
            if registry_key is not None:
                type_key = f"registry:{registry_key}"
            else:
                multiplet = re.sub(
                    r"[^a-z0-9]+", "", str(particle.get("multiplet", "")).lower()
                )
                representation = particle.get(
                    "representation", particle.get("irrep")
                )
                if not multiplet or representation is None:
                    continue
                type_key = "declared:" + _stable_payload_key(
                    {"multiplet": multiplet, "representation": representation}
                )
            automatic.setdefault(type_key, []).append(particle)
        for automatic_index, (_key, particles) in enumerate(
            sorted(automatic.items())
        ):
            if len(particles) >= 2:
                grouped[f"automatic_same_field_{automatic_index}"] = particles
    output = []
    for group, particles in grouped.items():
        if len(particles) < 2:
            continue
        signs = {int(particle.get("exchange_sign", 1)) for particle in particles}
        if len(signs) != 1 or not signs.issubset({-1, 1}):
            raise ValueError(
                f"identical particle group {group} has inconsistent exchange signs"
            )
        output.append(
            {
                "tensors": [f"F:{particle['id']}" for particle in particles],
                "symmetry": "symmetric" if next(iter(signs)) == 1 else "antisymmetric",
            }
        )
    return output


def _spurion_ira_entry() -> Dict[str, object]:
    return {
        "name": SPURION_TENSOR,
        "upper": ["a"],
        "lower": ["b"],
        "irrep": [1, 1],
        "traceless": True,
        "latex": SPURION_LATEX,
    }


def _ira_spec_for_source_sector(
    particle_data: Mapping[str, object],
    sector: Mapping[str, object],
    *,
    breaking_order: int,
) -> Tuple[Dict[str, object], Dict[str, Dict[str, object]]]:
    """Return the sector tensor product; order 1 adds one traceless spurion.

    With exactly one spurion every invariant is linear in it, so the
    enumerated basis is the complete set of first-order breaking terms.
    """

    tensors: List[Dict[str, object]] = []
    embeddings: Dict[str, Dict[str, object]] = {}
    for stage in ("initial", "final"):
        raw = particle_data.get(stage, [])
        if not isinstance(raw, list):
            raise ValueError(f"graph particles.{stage} must be a list")
        for particle in raw:
            if not isinstance(particle, Mapping):
                continue
            entry, embedding = _particle_ira_entry(particle, stage)
            tensors.append(entry)
            embeddings[str(entry["name"])] = embedding
    upper = int(sector.get("canonical_upper", 0))
    lower = int(sector.get("canonical_lower", 0))
    h_entry: Dict[str, object] = {
        "name": "H",
        "upper": [f"u{i}" for i in range(upper)],
        "lower": [f"l{i}" for i in range(lower)],
        "upper_symmetry": str(sector.get("upper_symmetry", "none")),
        "lower_symmetry": str(sector.get("lower_symmetry", "none")),
        "traceless": bool(sector.get("traceless", False)),
        "latex": f"H({sector.get('label')})",
    }
    if "irrep" in sector:
        h_entry["irrep"] = list(sector["irrep"])
    else:
        h_entry["irreps"] = list(sector.get("irreps", []))
    tensors.insert(len(particle_data.get("initial", [])), h_entry)
    if breaking_order:
        tensors.append(_spurion_ira_entry())
    return {
        "tensors": tensors,
        "slot_permutation_groups": _particle_exchange_groups(
            particle_data, physical_projection=False
        ),
        "physical_statistics_projections": _particle_exchange_groups(
            particle_data, physical_projection=True
        ),
    }, embeddings


def _flavor_sector_metadata(
    particle_data: Mapping[str, object], ira_spec: Mapping[str, object]
) -> Dict[str, object]:
    tensor_entries = {
        str(item.get("name")): item
        for item in ira_spec.get("tensors", [])
        if isinstance(item, Mapping)
    }
    final_sectors = []
    for particle in particle_data.get("final", []):
        if not isinstance(particle, Mapping):
            continue
        name = f"F:{particle.get('id')}"
        entry = tensor_entries.get(name, {})
        raw_irreps = entry.get("irreps")
        if raw_irreps is None and entry.get("irrep") is not None:
            raw_irreps = [entry.get("irrep")]
        irreps = [list(map(int, item)) for item in (raw_irreps or [])]
        if irreps == [[0, 0]]:
            trace_sector = "flavor_singlet"
        elif [0, 0] in irreps and [1, 1] in irreps:
            trace_sector = "octet_plus_singlet_matrix"
        elif bool(entry.get("traceless", False)):
            trace_sector = "traceless"
        else:
            trace_sector = "irreducible_or_declared"
        final_sectors.append(
            {
                "particle_id": str(particle.get("id")),
                "tensor": name,
                "irreps": irreps,
                "trace_sector": trace_sector,
                "transpose": True,
            }
        )
    metadata: Dict[str, object] = {
        "final_state_trace_singlet_sectors": final_sectors,
        "slot_permutation_sectors": list(
            ira_spec.get("slot_permutation_groups", [])
        ),
        "physical_statistics_projection_sectors": list(
            ira_spec.get("physical_statistics_projections", [])
        ),
        "lorentz_sectors": list(
            particle_data.get("lorentz_sectors", ["common_flavor_tensor"])
        ),
        "partial_wave_sectors": list(
            particle_data.get(
                "partial_wave_sectors", ["not_resolved_in_flavor_only"]
            )
        ),
        "process_type": str(particle_data.get("process_type", "unspecified")),
    }
    metadata["sector_id"] = sha256(
        json.dumps(metadata, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()[:16]
    return metadata


def _machine_ira_report(ira_spec: Mapping[str, object]) -> Tuple[Dict[str, object], List[TensorDef], List[Mapping[str, object]]]:
    physical = parse_tensors(ira_spec)
    upper = sum(tensor.upper_count for tensor in physical)
    lower = sum(tensor.lower_count for tensor in physical)
    epsilons = _epsilon_tensors(upper, lower)
    all_tensors = physical + epsilons
    enumeration = enumerate_candidates(ira_spec, all_tensors, limit=50000)
    candidates = enumeration["candidates"]
    decomposition = representation_product(physical)
    projected_decomposition = identical_projected_representation_product(
        physical, ira_spec
    )
    ordered_slot_authority = slot_permutation_authority(physical, ira_spec)
    return (
        {
            "expanded_tensor_product": " x ".join(
                f"{tensor.name}:{'+'.join(f'({p},{q})x{m}' for (p,q),m in tensor.irreps)}"
                for tensor in physical
            ),
            "singlet_multiplicity": decomposition.get((0, 0), 0),
            "ordered_tensor_product_decomposition": {
                f"({p},{q})": multiplicity
                for (p, q), multiplicity in decomposition.items()
            },
            "slot_permutation_authority": ordered_slot_authority,
            "identical_projected_representation_decomposition": {
                f"({p},{q})": multiplicity
                for (p, q), multiplicity in projected_decomposition.items()
            },
            "identical_projected_singlet_multiplicity": projected_decomposition.get(
                (0, 0), 0
            ),
            "candidate_count": len(candidates),
            "candidates": [
                {
                    **{
                        key: value
                        for key, value in item.items()
                        if key != "signature"
                    },
                    "contraction_ast": _ira_contraction_ast(item),
                }
                for item in candidates
            ],
            "candidate_audit": enumeration["audit"],
        },
        all_tensors,
        candidates,
    )


def _fresh_aux(used: set[str], stem: str) -> str:
    candidate = stem
    index = 0
    while candidate in used:
        index += 1
        candidate = f"{stem}{index}"
    used.add(candidate)
    return candidate


def _expand_tda_machine_factors(
    raw: Sequence[Mapping[str, object]], embeddings: Mapping[str, Mapping[str, object]]
) -> List[Dict[str, object]]:
    used = {
        str(label)
        for factor in raw
        for key in ("upper", "lower")
        for label in factor.get(key, [])
    }
    output: List[Dict[str, object]] = []
    for factor in raw:
        name = str(factor["tensor"])
        upper = [str(x) for x in factor.get("upper", [])]
        lower = [str(x) for x in factor.get("lower", [])]
        kind = str(embeddings.get(name, {}).get("kind", "identity"))
        if name == "H" or kind == "identity":
            output.append({"tensor": name, "upper": upper, "lower": lower})
        elif kind in {
            "initial_antitriplet_baryon_dual",
            "two_upper_to_one_lower",
        }:
            if len(upper) != 2 or lower:
                raise ValueError("initial antitriplet valence embedding expects two upper indices")
            aux = _fresh_aux(used, f"aux_{name}")
            output.append({"tensor": name, "upper": [], "lower": [aux]})
            output.append({"tensor": "epsilon_upper", "upper": [upper[0], upper[1], aux], "lower": []})
        elif kind in {
            "final_antitriplet_baryon_dual",
            "two_lower_to_one_upper",
        }:
            if len(lower) != 2 or upper:
                raise ValueError("final antitriplet valence embedding expects two lower indices")
            aux = _fresh_aux(used, f"aux_{name}")
            output.append({"tensor": name, "upper": [aux], "lower": []})
            output.append({"tensor": "epsilon_lower", "upper": [], "lower": [lower[0], lower[1], aux]})
        elif kind in {"final_octet_rank3", "three_lower_to_matrix"}:
            if len(lower) != 3 or upper:
                raise ValueError("final octet rank-three embedding expects three lower indices")
            aux = _fresh_aux(used, f"aux_{name}")
            output.append({"tensor": name, "upper": [aux], "lower": [lower[2]]})
            output.append({"tensor": "epsilon_lower", "upper": [], "lower": [lower[0], lower[1], aux]})
        elif kind == "two_lower_two_upper_to_matrix":
            if len(lower) != 2 or len(upper) != 2:
                raise ValueError("diquark-antidiquark embedding expects two lower and two upper indices")
            aux_upper = _fresh_aux(used, f"aux_{name}_u")
            used.add(aux_upper)
            aux_lower = _fresh_aux(used, f"aux_{name}_l")
            output.append({"tensor": name, "upper": [aux_upper], "lower": [aux_lower]})
            output.append({"tensor": "epsilon_lower", "upper": [], "lower": [lower[0], lower[1], aux_upper]})
            output.append({"tensor": "epsilon_upper", "upper": [upper[0], upper[1], aux_lower], "lower": []})
        elif kind == "three_upper_to_matrix":
            if len(upper) != 3 or lower:
                raise ValueError("rank-three anti-baryon embedding expects three upper indices")
            aux = _fresh_aux(used, f"aux_{name}")
            output.append({"tensor": name, "upper": [upper[2]], "lower": [aux]})
            output.append({"tensor": "epsilon_upper", "upper": [upper[0], upper[1], aux], "lower": []})
        elif kind in {"final_singlet_matrix_trace", "initial_singlet_matrix_trace"}:
            if len(upper) != 1 or len(lower) != 1:
                raise ValueError(
                    f"{kind} expects one upper and one lower valence index"
                )
            output.append({"tensor": name, "upper": [], "lower": []})
            output.append(
                {
                    "tensor": "delta",
                    "upper": [upper[0]],
                    "lower": [lower[0]],
                }
            )
        else:
            raise ValueError(f"unsupported TDA embedding {kind} for {name}")
    return output


def _machine_term_latex(
    factors: Sequence[Mapping[str, object]],
    symbols: Mapping[str, str],
    sector_label: str,
) -> str:
    pieces = []
    for factor in factors:
        name = str(factor["tensor"])
        upper = [str(item) for item in factor.get("upper", [])]
        lower = [str(item) for item in factor.get("lower", [])]
        if name == "H":
            symbol = f"H({sector_label})"
        elif name == "epsilon_upper":
            symbol = r"\varepsilon"
        elif name == "epsilon_lower":
            symbol = r"\varepsilon"
        elif name == "delta":
            symbol = r"\delta"
        else:
            symbol = symbols.get(name, name.replace("_", r"\_"))
        if upper:
            symbol += "^{" + "".join(upper) + "}"
        if lower:
            symbol += "_{" + "".join(lower) + "}"
        pieces.append(symbol)
    return " ".join(pieces)


_TERM_PLAN_CACHE: Dict[str, Dict[str, object]] = {}
_CANDIDATE_PLAN_CACHE: Dict[
    Tuple[Tuple[Tuple[Endpoint, Endpoint], ...], Tuple[Tuple[str, int, int], ...]],
    Dict[str, object],
] = {}
_HAMILTONIAN_RAW_MAP_CACHE: Dict[Tuple[str, int, int, int], np.ndarray] = {}
_INT64_MAX = int(np.iinfo(np.int64).max)


def _compile_candidate_plan(
    signature: Sequence[Tuple[Endpoint, Endpoint]],
    tensors: Sequence[TensorDef],
) -> Mapping[str, object]:
    """Compile one IRA contraction signature into transient array indices.

    Column ``k`` of every index array is the ``k``-th dummy-index assignment
    in ``itertools.product(range(3), repeat=edge_count)`` order.
    """

    key = (
        tuple((upper, lower) for upper, lower in signature),
        tuple(
            (str(tensor.name), int(tensor.upper_count), int(tensor.lower_count))
            for tensor in tensors
        ),
    )
    plan = _CANDIDATE_PLAN_CACHE.get(key)
    if plan is None:
        edge_map: Dict[Endpoint, int] = {}
        for edge_index, (upper, lower) in enumerate(signature):
            edge_map[upper] = edge_index
            edge_map[lower] = edge_index
        edge_count = len(signature)
        assignments = np.indices((3,) * edge_count, dtype=np.int64).reshape(
            edge_count, 3**edge_count
        )
        tensor_indices = {}
        for tensor in tensors:
            flat = np.zeros(3**edge_count, dtype=np.int64)
            for endpoint in tensor.endpoints():
                flat = flat * 3 + assignments[edge_map[endpoint]]
            tensor_indices[tensor.name] = flat
        plan = {
            "sample_size": 3**edge_count,
            "tensor_indices": tensor_indices,
        }
        _CANDIDATE_PLAN_CACHE[key] = plan
    return plan


def _evaluate_candidate_plan_batch(
    plan: Mapping[str, object],
    tensors: Sequence[TensorDef],
    values: Mapping[str, np.ndarray],
    prime: int,
) -> np.ndarray:
    """Evaluate one compiled candidate on every sample row at once.

    ``values[name]`` holds one reduced tensor per row; the sample axis is never
    summed, so each row reproduces the single-sample finite-field value.
    """

    sample_count = len(next(iter(values.values())))
    products = np.ones((sample_count, int(plan["sample_size"])), dtype=np.int64)
    for tensor in tensors:
        factor_values = values[tensor.name][:, plan["tensor_indices"][tensor.name]]
        products = (products * factor_values) % prime
    return products.sum(axis=1, dtype=np.int64) % prime


def _identical_name_actions(
    ira_spec: Mapping[str, object]
) -> List[Tuple[Dict[str, str], int]]:
    actions: List[Tuple[Dict[str, str], int]] = [({}, 1)]
    for raw_group in ira_spec.get("physical_statistics_projections", []) or []:
        if not isinstance(raw_group, Mapping):
            continue
        names = [str(name) for name in raw_group.get("tensors", [])]
        antisymmetric = str(raw_group.get("symmetry", "symmetric")) == "antisymmetric"
        options = []
        for perm in permutations(range(len(names))):
            mapping = {names[old]: names[new] for old, new in enumerate(perm)}
            inversions = sum(
                perm[left] > perm[right]
                for left in range(len(perm))
                for right in range(left + 1, len(perm))
            )
            sign = -1 if antisymmetric and inversions % 2 else 1
            options.append((mapping, sign))
        combined = []
        for base_map, base_sign in actions:
            for option_map, option_sign in options:
                keys = set(base_map) | set(option_map)
                mapping = {
                    key: option_map.get(base_map.get(key, key), base_map.get(key, key))
                    for key in keys
                }
                combined.append((mapping, base_sign * option_sign))
        actions = combined
    return actions


def _compile_symmetrized_candidate_images(
    signature: Sequence[Tuple[Endpoint, Endpoint]],
    tensors: Sequence[TensorDef],
    ira_spec: Mapping[str, object],
    *,
    identical_name_actions: Sequence[Tuple[Mapping[str, str], int]] | None = None,
) -> Tuple[Tuple[int, Mapping[str, object]], ...]:
    """Compile all unique weighted permutation images of one IRA candidate."""

    images: Dict[Tuple[Tuple[Endpoint, Endpoint], ...], int] = {}
    actions = (
        list(identical_name_actions)
        if identical_name_actions is not None
        else _identical_name_actions(ira_spec)
    )
    for mapping, sign in actions:
        transformed = tuple(
            sorted(
                (
                    Endpoint(mapping.get(upper.tensor, upper.tensor), upper.variance, upper.position),
                    Endpoint(mapping.get(lower.tensor, lower.tensor), lower.variance, lower.position),
                )
                for upper, lower in signature
            )
        )
        images[transformed] = images.get(transformed, 0) + sign
    return tuple(
        (weight, _compile_candidate_plan(transformed, tensors))
        for transformed, weight in images.items()
    )


def _precompile_symmetrized_candidate_plans(
    signatures: Sequence[Sequence[Tuple[Endpoint, Endpoint]]],
    tensors: Sequence[TensorDef],
    ira_spec: Mapping[str, object],
) -> Tuple[Tuple[Tuple[int, Mapping[str, object]], ...], ...]:
    """Compile one work unit's candidates while sharing its name actions."""

    actions = _identical_name_actions(ira_spec)
    return tuple(
        _compile_symmetrized_candidate_images(
            signature,
            tensors,
            ira_spec,
            identical_name_actions=actions,
        )
        for signature in signatures
    )


def _evaluate_symmetrized_candidate_batch(
    compiled_images: Sequence[Tuple[int, Mapping[str, object]]],
    tensors: Sequence[TensorDef],
    values: Mapping[str, np.ndarray],
    prime: int,
) -> np.ndarray:
    """Evaluate precompiled weighted images on every sample row."""

    sample_count = len(next(iter(values.values())))
    total = np.zeros(sample_count, dtype=np.int64)
    for weight, plan in compiled_images:
        total = (
            total
            + int(weight) * _evaluate_candidate_plan_batch(plan, tensors, values, prime)
        ) % prime
    return total


def _sample_value_batches(
    samples: Sequence[Mapping[str, np.ndarray]],
) -> Dict[str, np.ndarray]:
    """Stack per-sample tensor values into one ``(samples, 3**rank)`` row block."""

    return {
        name: np.stack([np.asarray(sample[name], dtype=np.int64) for sample in samples])
        for name in samples[0]
    }


def _matrix_rows(columns: Sequence[np.ndarray], sample_count: int) -> List[List[int]]:
    """Return sample-major Python integer rows from per-column sample vectors."""

    if not columns:
        return [[] for _ in range(sample_count)]
    return np.stack(columns, axis=1).tolist()


def _symmetrized_tda_terms(
    factors: Sequence[Mapping[str, object]],
    ira_spec: Mapping[str, object],
) -> List[Dict[str, object]]:
    images: Dict[str, Dict[str, object]] = {}
    for mapping, sign in _identical_name_actions(ira_spec):
        transformed = [
            {
                **dict(factor),
                "tensor": mapping.get(str(factor["tensor"]), str(factor["tensor"])),
            }
            for factor in factors
        ]
        key = json.dumps(transformed, sort_keys=True, separators=(",", ":"))
        if key not in images:
            images[key] = {"factors": transformed, "sign": 0}
        images[key]["sign"] = int(images[key]["sign"]) + sign
    return [item for item in images.values() if int(item["sign"]) != 0]


def _compile_term_plan(
    factors: Sequence[Mapping[str, object]],
    tensor_map: Mapping[str, TensorDef],
) -> Dict[str, object]:
    key = json.dumps(
        {
            "factors": list(factors),
            "tensor_ranks": {
                str(factor["tensor"]): tensor_map[str(factor["tensor"])].rank
                for factor in factors
                if str(factor["tensor"])
                not in {"H", "epsilon_upper", "epsilon_lower", "delta"}
            },
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    cached = _TERM_PLAN_CACHE.get(key)
    if cached is not None:
        return cached
    labels = sorted(
        {
            str(label)
            for factor in factors
            for variance in ("upper", "lower")
            for label in factor.get(variance, [])
        }
    )
    label_ids = {label: index for index, label in enumerate(labels)}
    compiled: List[Dict[str, object]] = []
    for factor in factors:
        name = str(factor["tensor"])
        ordered_labels = [str(label) for label in factor.get("upper", [])]
        ordered_labels.extend(str(label) for label in factor.get("lower", []))
        if name not in {"H", "epsilon_upper", "epsilon_lower", "delta"}:
            tensor = tensor_map[name]
            if len(ordered_labels) != tensor.rank:
                raise ValueError(
                    f"factor {name}: expected rank {tensor.rank}, got {len(ordered_labels)}"
                )
        item: Dict[str, object] = {
            "name": name,
            "rank": len(ordered_labels),
            "labels": tuple(label_ids[label] for label in ordered_labels),
        }
        if name in {"epsilon_upper", "epsilon_lower"}:
            item["static"] = np.asarray(
                [_levi(indices) for indices in _all_indices(len(ordered_labels))],
                dtype=np.int64,
            ).reshape((3,) * len(ordered_labels))
        elif name == "delta":
            item["static"] = np.asarray(
                [
                    1 if len(indices) == 2 and indices[0] == indices[1] else 0
                    for indices in _all_indices(len(ordered_labels))
                ],
                dtype=np.int64,
            ).reshape((3,) * len(ordered_labels))
        compiled.append(item)

    # Build a compact tensor-network contraction tree.  Every intermediate is
    # reduced modulo the finite-field prime, so large multiparticle invariants
    # do not require a dense array over all dummy-index assignments.
    nodes: Dict[int, Tuple[int, ...]] = {}
    for node_id, factor in enumerate(compiled):
        ordered = tuple(int(label) for label in factor["labels"])
        nodes[node_id] = tuple(dict.fromkeys(ordered))
    active = list(nodes)
    contractions: List[Dict[str, object]] = []
    next_node = len(active)
    while len(active) > 1:
        candidates = []
        for left_pos in range(len(active)):
            for right_pos in range(left_pos + 1, len(active)):
                left_id = active[left_pos]
                right_id = active[right_pos]
                left_labels = nodes[left_id]
                right_labels = nodes[right_id]
                common = set(left_labels) & set(right_labels)
                output_labels = tuple(
                    [label for label in left_labels if label not in common]
                    + [label for label in right_labels if label not in common]
                )
                candidates.append(
                    (
                        len(output_labels),
                        -len(common),
                        left_pos,
                        right_pos,
                        left_id,
                        right_id,
                        tuple(label for label in left_labels if label in common),
                        output_labels,
                    )
                )
        (
            _output_rank,
            _negative_contracted_rank,
            left_pos,
            right_pos,
            left_id,
            right_id,
            common_labels,
            output_labels,
        ) = min(candidates)
        contractions.append(
            {
                "left": left_id,
                "right": right_id,
                "common": common_labels,
                "output_labels": output_labels,
                "result": next_node,
            }
        )
        nodes[next_node] = output_labels
        active = [
            node_id
            for position, node_id in enumerate(active)
            if position not in {left_pos, right_pos}
        ]
        active.append(next_node)
        next_node += 1
    # Sample-batched layout: every node array carries a leading sample axis
    # that is never contracted.  Repeated labels inside one factor become a
    # diagonal gather, and each pairwise contraction becomes one batched
    # (free_left x common) @ (common x free_right) integer product.
    for node_id, item in enumerate(compiled):
        ordered = tuple(int(label) for label in item["labels"])
        unique = nodes[node_id]
        item["unique_labels"] = unique
        if unique != ordered:
            unique_values = np.indices((3,) * len(unique), dtype=np.int64).reshape(
                len(unique), 3 ** len(unique)
            )
            gather = np.zeros(3 ** len(unique), dtype=np.int64)
            for label in ordered:
                gather = gather * 3 + unique_values[unique.index(label)]
            item["diagonal_gather"] = gather
    for contraction in contractions:
        left_labels = nodes[int(contraction["left"])]
        right_labels = nodes[int(contraction["right"])]
        common = tuple(int(label) for label in contraction["common"])
        left_free = [label for label in left_labels if label not in common]
        right_free = [label for label in right_labels if label not in common]
        contraction["left_axes"] = (0,) + tuple(
            1 + left_labels.index(label) for label in left_free + list(common)
        )
        contraction["right_axes"] = (0,) + tuple(
            1 + right_labels.index(label) for label in list(common) + right_free
        )
        contraction["matmul_shape"] = (
            3 ** len(left_free),
            3 ** len(common),
            3 ** len(right_free),
        )
    plan = {
        "factors": compiled,
        "contractions": contractions,
        "result_node": active[0] if active else None,
        "result_labels": nodes[active[0]] if active else (),
    }
    _TERM_PLAN_CACHE[key] = plan
    return plan


def _hamiltonian_raw_values(
    canonical: Sequence[int],
    raw_rank: int,
    sector: Mapping[str, object],
    prime: int,
) -> np.ndarray:
    projector = str(sector.get("projector", "identity"))
    output = []
    for indices in _all_indices(raw_rank):
        if projector == "identity":
            value = canonical[_flat_index(indices)]
        elif projector == "matrix_singlet":
            value = (
                canonical[0] * pow(3, prime - 2, prime)
                if len(indices) == 2 and indices[0] == indices[1]
                else 0
            )
        elif projector == "two_upper_bar3":
            if len(indices) != 2:
                raise ValueError("two_upper_bar3 projector requires raw H^{ij}")
            value = sum(
                _levi((indices[0], indices[1], k)) * canonical[k]
                for k in range(3)
            )
        elif projector == "two_lower_3":
            if len(indices) != 2:
                raise ValueError("two_lower_3 projector requires raw H_{ij}")
            value = sum(
                _levi((indices[0], indices[1], k)) * canonical[k]
                for k in range(3)
            )
        elif projector in {"triplet_s", "triplet_a", "qcd_triplet", "ew_triplet"}:
            if len(indices) != 3:
                raise ValueError(f"{projector} requires raw H_i^{{jk}}")
            j, k, i = indices
            hj, hk = canonical[j], canonical[k]
            delta_ij = 1 if i == j else 0
            delta_ik = 1 if i == k else 0
            if projector == "triplet_s":
                value = (delta_ij * hk + delta_ik * hj) * pow(4, prime - 2, prime)
            elif projector == "triplet_a":
                value = (delta_ij * hk - delta_ik * hj) * pow(2, prime - 2, prime)
            elif projector == "qcd_triplet":
                value = hj * delta_ik
            else:
                value = (3 * delta_ij * hk - delta_ik * hj) * pow(4, prime - 2, prime)
        elif projector in {
            "bartriplet_s",
            "bartriplet_a",
            "barqcd_triplet",
            "barew_triplet",
        }:
            if len(indices) != 3:
                raise ValueError(f"{projector} requires raw H^i_{{jk}}")
            i, j, k = indices
            hj, hk = canonical[j], canonical[k]
            delta_ij = 1 if i == j else 0
            delta_ik = 1 if i == k else 0
            if projector == "bartriplet_s":
                value = (delta_ij * hk + delta_ik * hj) * pow(4, prime - 2, prime)
            elif projector == "bartriplet_a":
                value = (delta_ij * hk - delta_ik * hj) * pow(2, prime - 2, prime)
            elif projector == "barqcd_triplet":
                value = hj * delta_ik
            else:
                value = (3 * delta_ij * hk - delta_ik * hj) * pow(4, prime - 2, prime)
        else:
            raise ValueError(f"unsupported Hamiltonian projector: {projector}")
        output.append(int(value) % prime)
    return np.asarray(output, dtype=np.int64)


def _hamiltonian_raw_batch(
    canonical: np.ndarray,
    raw_rank: int,
    sector: Mapping[str, object],
    prime: int,
) -> np.ndarray:
    """Apply ``_hamiltonian_raw_values`` to every canonical sample row.

    Each projector is linear over the finite field, so its exact image of the
    canonical unit vectors defines one reduced integer matrix.
    """

    canonical = np.asarray(canonical, dtype=np.int64)
    width = int(canonical.shape[1])
    key = (str(sector.get("projector", "identity")), int(raw_rank), width, int(prime))
    matrix = _HAMILTONIAN_RAW_MAP_CACHE.get(key)
    if matrix is None:
        matrix = np.stack(
            [
                _hamiltonian_raw_values(
                    [1 if column == row else 0 for column in range(width)],
                    raw_rank,
                    sector,
                    prime,
                )
                for row in range(width)
            ]
        ).reshape(width, 3 ** int(raw_rank))
        matrix.setflags(write=False)
        _HAMILTONIAN_RAW_MAP_CACHE[key] = matrix
    return (canonical @ matrix) % prime


def _evaluate_term_plan_batch(
    plan: Mapping[str, object],
    values: Mapping[str, np.ndarray],
    prime: int,
    h_sector: Mapping[str, object],
    raw_h: Dict[int, np.ndarray],
) -> np.ndarray:
    """Evaluate one compiled contraction plan on every sample row.

    ``values[name]`` holds one reduced tensor per row and ``raw_h`` caches the
    projected Hamiltonian rows per raw rank for the same sample block.  The
    plan is transient runtime state and is never attached to a report.
    """

    sample_count = len(values["H"])
    arrays: Dict[int, np.ndarray] = {}
    for node_id, factor in enumerate(plan["factors"]):
        name = str(factor["name"])
        rank = int(factor["rank"])
        if "static" in factor:
            factor_values = (
                np.asarray(factor["static"], dtype=np.int64).reshape(1, 3**rank)
                % prime
            )
        elif name == "H":
            factor_values = raw_h.get(rank)
            if factor_values is None:
                factor_values = _hamiltonian_raw_batch(
                    values["H"], rank, h_sector, prime
                )
                raw_h[rank] = factor_values
        else:
            factor_values = values[name].reshape(sample_count, 3**rank)
        gather = factor.get("diagonal_gather")
        if gather is not None:
            factor_values = factor_values[:, gather]
        arrays[node_id] = factor_values.reshape(
            (len(factor_values),) + (3,) * len(factor["unique_labels"])
        )

    for contraction in plan["contractions"]:
        left = arrays.pop(int(contraction["left"]))
        right = arrays.pop(int(contraction["right"]))
        free_left, common, free_right = contraction["matmul_shape"]
        left_matrix = left.transpose(contraction["left_axes"]).reshape(
            len(left), free_left, common
        )
        right_matrix = right.transpose(contraction["right_axes"]).reshape(
            len(right), common, free_right
        )
        if (prime - 1) ** 2 * common <= _INT64_MAX:
            result = np.matmul(left_matrix, right_matrix) % prime
        else:
            result = np.asarray(
                np.matmul(left_matrix.astype(object), right_matrix.astype(object))
                % prime,
                dtype=np.int64,
            )
        arrays[int(contraction["result"])] = result.reshape(
            (len(result),) + (3,) * len(contraction["output_labels"])
        )

    result_node = plan["result_node"]
    if result_node is None:
        return np.ones(sample_count, dtype=np.int64)
    result = arrays[int(result_node)]
    totals = result.reshape(len(result), -1).sum(axis=1, dtype=np.int64) % prime
    return np.broadcast_to(totals, (sample_count,))


def _machine_slot(factor: Mapping[str, object], variance: str, position: int) -> str:
    return f"{factor['tensor']}.{'u' if variance == 'upper' else 'l'}{position}"


def _spurion_insertions(
    factors: Sequence[Mapping[str, object]], breaking_order: int
) -> List[Tuple[List[Mapping[str, object]], Dict[str, str] | None]]:
    """Return the orientation factors, or one copy per light line carrying S.

    A light Wick line joins one upper and one lower slot of the machine
    factors.  At first breaking order the spurion sits on exactly one such
    line: its lower end is renamed ``x'`` and ``S^{x'}_x`` is appended.  Heavy
    lines carry no SU(3) index and receive no insertion.
    """

    if not breaking_order:
        return [(list(factors), None)]
    labels = list(
        dict.fromkeys(
            str(label)
            for factor in factors
            for variance in ("upper", "lower")
            for label in factor.get(variance, [])
        )
    )
    used = set(labels)
    output: List[Tuple[List[Mapping[str, object]], Dict[str, str] | None]] = []
    for label in labels:
        ends = {
            variance: next(
                (index, position)
                for index, factor in enumerate(factors)
                for position, item in enumerate(factor.get(variance, []))
                if str(item) == label
            )
            for variance in ("upper", "lower")
        }
        renamed = _fresh_aux(used, f"{label}'")
        lower_index, lower_position = ends["lower"]
        inserted = [dict(factor) for factor in factors]
        lowered = list(map(str, inserted[lower_index]["lower"]))
        lowered[lower_position] = renamed
        inserted[lower_index]["lower"] = lowered
        inserted.append(
            {
                "tensor": SPURION_TENSOR,
                "stage": SPURION_STAGE,
                "upper": [renamed],
                "lower": [label],
            }
        )
        upper_slot = _machine_slot(factors[ends["upper"][0]], "upper", ends["upper"][1])
        lower_slot = _machine_slot(factors[lower_index], "lower", lower_position)
        output.append(
            (
                inserted,
                {
                    "line_label": label,
                    "upper_slot": upper_slot,
                    "lower_slot": lower_slot,
                    "description": f"{upper_slot}-{lower_slot}",
                },
            )
        )
    return output


def _panel_orientation_groups_for_source_sector(
    graph: Mapping[str, object],
    record: Mapping[str, object],
    sector: Mapping[str, object],
    embeddings: Mapping[str, Mapping[str, object]],
    ira_spec: Mapping[str, object],
    *,
    breaking_order: int,
) -> List[Dict[str, object]]:
    """Return every algebraic orientation while retaining one visual panel.

    At first breaking order each orientation expands into one group per light
    line with the spurion on that line; the panel set is unchanged.
    """

    graph = _graph_at_breaking_order(graph, breaking_order)
    source_id = str(record["id"])
    signature = record["hamiltonian_index_signature"]
    upper = int(signature["upper_count"])
    lower = int(signature["lower_count"])
    sector_label = str(sector["label"])
    latex_symbols = {
        str(item.get("name")): str(item.get("latex", item.get("name")))
        for item in ira_spec.get("tensors", [])
        if isinstance(item, Mapping)
    }
    panel_groups: List[Dict[str, object]] = []
    for panel in graph.get("panels", []):
        if not isinstance(panel, Mapping):
            continue
        orientation_groups = []
        for orientation in panel.get("raw_orientations", []):
            if not isinstance(orientation, Mapping):
                continue
            shape = orientation.get("shape_group", panel.get("shape_group", {}))
            if not isinstance(shape, Mapping) or (
                int(shape.get("upper", -1)) != upper
                or int(shape.get("lower", -1)) != lower
            ):
                continue
            tensor_data = orientation.get("tensor_data", {})
            if not isinstance(tensor_data, Mapping):
                continue
            embedding = next(
                (
                    item
                    for item in orientation.get("source_embeddings", [])
                    if isinstance(item, Mapping)
                    and str(item.get("operator_id")) == source_id
                ),
                None,
            )
            if embedding is None or embedding.get("status") == "rejected":
                continue
            orientation_factors = tensor_data.get("machine_factors", [])
            if not isinstance(orientation_factors, list):
                continue
            for raw_factors, spurion_line in _spurion_insertions(
                orientation_factors, breaking_order
            ):
                expanded = _expand_tda_machine_factors(raw_factors, embeddings)
                symmetrized = _symmetrized_tda_terms(expanded, ira_spec)
                expressions = [
                    (
                        ("-" if int(item["sign"]) == -1 else "")
                        + _machine_term_latex(
                            item["factors"], latex_symbols, sector_label
                        )
                    )
                    for item in symmetrized
                ]
                if not symmetrized:
                    continue
                group: Dict[str, object] = {
                    "algebraic_orbit": str(
                        orientation.get("algebraic_orbit", "")
                    ),
                    "raw_machine_factors": _copy_json_tree(raw_factors),
                    "terms": symmetrized,
                    "expressions": expressions,
                }
                if spurion_line is not None:
                    group["spurion_line"] = spurion_line
                orientation_groups.append(group)
        if orientation_groups:
            panel_name = str(panel.get("display_name", panel.get("name")))
            panel_groups.append(
                {
                    "panel": panel_name,
                    "graph_panel_id": str(panel.get("name", "")),
                    "orientation_groups": orientation_groups,
                }
            )
    return panel_groups


def _orientation_group_label(
    group: Mapping[str, object], index: int
) -> str:
    orbit = str(group.get("algebraic_orbit", "")).strip()
    line = group.get("spurion_line")
    return (
        f"O{index + 1}"
        + (f":{orbit}" if orbit else "")
        + (f"[{line['description']}]" if isinstance(line, Mapping) else "")
    )


def _spurion_column_labels(
    panel_label: str, groups: Sequence[Mapping[str, object]]
) -> List[str]:
    """Name order-1 columns by panel and the light line carrying the spurion."""

    lines = [str(group["spurion_line"]["description"]) for group in groups]
    counts = Counter(lines)
    seen: Counter[str] = Counter()
    labels = []
    for line in lines:
        seen[line] += 1
        suffix = f"[{seen[line]}]" if counts[line] > 1 else ""
        labels.append(f"{panel_label}^{{(1)}}[{line}]{suffix}")
    return labels


def _compile_orientation_group_term_plans(
    group: Mapping[str, object],
    tensor_map: Mapping[str, TensorDef],
) -> Tuple[Tuple[int, Mapping[str, object]], ...]:
    """Compile every term in one group once for repeated sample evaluation."""

    return tuple(
        (
            int(term["sign"]),
            _compile_term_plan(term["factors"], tensor_map),
        )
        for term in group.get("terms", [])
        if isinstance(term, Mapping)
    )


def _precompile_module5_work_unit_term_plans(
    panel_groups: Sequence[Mapping[str, object]],
    tensor_map: Mapping[str, TensorDef],
) -> Dict[Tuple[int, int], Tuple[Tuple[int, Mapping[str, object]], ...]]:
    """Build transient term plans once per Module 5 work-unit orientation.

    Integer coordinates deliberately refer to the immutable work-unit ordering.
    The returned object contains numpy-backed runtime plans and must remain local
    to evaluation; it is not part of any closed schema or fingerprint.
    """

    compiled: Dict[
        Tuple[int, int], Tuple[Tuple[int, Mapping[str, object]], ...]
    ] = {}
    for panel_index, panel in enumerate(panel_groups):
        if not isinstance(panel, Mapping):
            continue
        raw_groups = panel.get("orientation_groups", [])
        if not isinstance(raw_groups, list):
            continue
        for group_index, group in enumerate(raw_groups):
            if isinstance(group, Mapping):
                compiled[(panel_index, group_index)] = (
                    _compile_orientation_group_term_plans(group, tensor_map)
                )
    return compiled


def _evaluate_orientation_group_batch(
    compiled_terms: Sequence[Tuple[int, Mapping[str, object]]],
    values: Mapping[str, np.ndarray],
    prime: int,
    sector: Mapping[str, object],
    raw_h: Dict[int, np.ndarray],
) -> np.ndarray:
    """Evaluate a precompiled orientation group on every sample row."""

    total = np.zeros(len(values["H"]), dtype=np.int64)
    for sign, plan in compiled_terms:
        total = (
            total
            + int(sign) * _evaluate_term_plan_batch(plan, values, prime, sector, raw_h)
        ) % prime
    return total


def _attach_module2_physical_source(
    report: Dict[str, object],
    record: Mapping[str, object],
    sector: Mapping[str, object],
    projection: Mapping[str, object],
    *,
    cache_reused: bool,
) -> Dict[str, object]:
    physical_source = _physical_projection_for_sector(record, sector, projection)
    if not physical_source["substitution_complete"]:
        raise ValueError(
            f"{_sector_input_label(record, sector)}: nonzero sector has no physical projected components"
        )
    # Every non-particle tensor of the basis receives its physical value: the
    # projected Hamiltonian and, at first breaking order, the spurion.
    physical_tensors: Dict[str, object] = {
        "physical_hamiltonian_source": physical_source
    }
    if _sector_breaking_order(sector):
        physical_tensors["physical_spurion_source"] = flavor_breaking_spurion()
    report.update(
        {
            "operator_source": str(record["id"]),
            "operator_family": record.get("family"),
            "hamiltonian_irrep": str(sector["label"]),
            "hamiltonian_projector": sector.get("projector"),
            "hamiltonian_multiplicity_embedding": copy.deepcopy(
                sector.get("multiplicity_embedding")
            ),
            **physical_tensors,
            "physical_source_substitution_complete": True,
            "derived_basis_cache_reused": cache_reused,
        }
    )
    for key in ("complete_amplitude", "minimal_amplitude"):
        amplitudes = []
        for raw_amplitude in report.get(key, []):
            if not isinstance(raw_amplitude, Mapping):
                continue
            amplitude = _copy_json_tree(dict(raw_amplitude))
            amplitude.update(_copy_json_tree(physical_tensors))
            amplitudes.append(amplitude)
        report[key] = amplitudes
    report["physical_source_resolved_amplitude"] = _copy_json_tree(
        report.get("minimal_amplitude", [])
    )
    return report


def _stable_payload_key(payload: object) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _module2_case_key(
    particle_data: Mapping[str, object], sector: Mapping[str, object]
) -> str:
    ira_spec, _embeddings = _ira_spec_for_source_sector(
        particle_data,
        sector,
        breaking_order=_sector_breaking_order(sector),
    )
    return _stable_payload_key(ira_spec)


def _module2_evaluation_authority(
    ira_spec: Mapping[str, object],
    candidates: Sequence[Mapping[str, object]],
    labels: Sequence[str],
    pivots: Sequence[int],
) -> Dict[str, object]:
    physical_tensors = parse_tensors(ira_spec)
    ordered_product = representation_product(physical_tensors)
    ordered_tensor_product_authority: Dict[str, object] = {
        "schema": "su3-module2-ordered-tensor-product-authority",
        "factor_order": [tensor.name for tensor in physical_tensors],
        "decomposition": {
            f"({p},{q})": multiplicity
            for (p, q), multiplicity in ordered_product.items()
        },
        "construction": "ordered_tensor_product_before_any_statistics_projection",
    }
    ordered_tensor_product_authority["fingerprint"] = _content_fingerprint(
        ordered_tensor_product_authority
    )
    slot_authority = slot_permutation_authority(physical_tensors, ira_spec)
    physical_projection_authority: Dict[str, object] = {
        "schema": "su3-module2-physical-statistics-projection-authority",
        "action_scope": "explicit_physical_identical_particle_projection_only",
        "groups": copy.deepcopy(
            list(ira_spec.get("physical_statistics_projections", []))
        ),
        "applied": bool(ira_spec.get("physical_statistics_projections")),
    }
    physical_projection_authority["fingerprint"] = _content_fingerprint(
        physical_projection_authority
    )
    if slot_authority["fingerprint"] == physical_projection_authority["fingerprint"]:
        raise ValueError(
            "slot action and physical statistics projection fingerprints must differ"
        )
    columns = []
    for pivot in pivots:
        candidate = candidates[int(pivot)]
        columns.append(
            {
                "basis_label": str(labels[int(pivot)]),
                "candidate_id": int(candidate["id"]),
                "signature": [
                    [
                        {
                            "tensor": str(upper.tensor),
                            "variance": str(upper.variance),
                            "position": int(upper.position),
                        },
                        {
                            "tensor": str(lower.tensor),
                            "variance": str(lower.variance),
                            "position": int(lower.position),
                        },
                    ]
                    for upper, lower in candidate["signature"]
                ],
                "contraction_ast": copy.deepcopy(
                    candidate.get("contraction_ast")
                    or _ira_contraction_ast(candidate)
                ),
            }
        )
    return {
        "schema": "su3-module2-evaluation-authority",
        "ira_spec": copy.deepcopy(dict(ira_spec)),
        "ordered_tensor_product_authority": ordered_tensor_product_authority,
        "slot_permutation_authority": slot_authority,
        "physical_statistics_projection_authority": physical_projection_authority,
        "minimal_columns": columns,
    }


def _module2_ira_case(
    particle_data: Mapping[str, object],
    record: Mapping[str, object],
    sector: Mapping[str, object],
    projection: Mapping[str, object],
    cache: Dict[str, Dict[str, object]] | None = None,
) -> Dict[str, object]:
    source_id = str(record["id"])
    sector_label = str(sector["label"])
    breaking_order = _sector_breaking_order(sector)
    ira_spec, _embeddings = _ira_spec_for_source_sector(
        particle_data, sector, breaking_order=breaking_order
    )
    flavor_sector = _flavor_sector_metadata(particle_data, ira_spec)
    external_tensor_spec = [
        dict(item)
        for item in ira_spec.get("tensors", [])
        if isinstance(item, Mapping)
        and str(item.get("name")) not in {"H", SPURION_TENSOR}
    ]
    cache_key = _stable_payload_key(ira_spec)
    if cache is not None and cache_key in cache:
        report = _copy_json_tree(cache[cache_key])
        report.update(
            {
                "operator_source": source_id,
                "operator_family": record.get("family"),
                "hamiltonian_irrep": sector_label,
                "hamiltonian_projector": sector.get("projector"),
                "hamiltonian_multiplicity_embedding": copy.deepcopy(
                    sector.get("multiplicity_embedding")
                ),
                "flavor_sector": flavor_sector,
                "external_tensor_spec": external_tensor_spec,
                **_breaking_order_fields(breaking_order),
            }
        )
        report = _attach_module2_physical_source(
            report, record, sector, projection, cache_reused=True
        )
        authority = report.get("evaluation_authority")
        if not isinstance(authority, Mapping):
            raise ValueError("cached Module 2 basis lost its evaluation authority")
        return _attach_module_boundary(
            report, module=2, authority=authority
        )
    report, tensors, candidates = _machine_ira_report(ira_spec)
    labels = [f"I{index + 1}" for index in range(len(candidates))]
    if len(PRIMES) < 2 or len(set(PRIMES)) != len(PRIMES):
        raise ValueError(
            "Module 2 finite-field validation requires at least two distinct primes"
        )
    candidate_ast_count = sum(
        isinstance(_ira_contraction_ast(candidate), Mapping)
        for candidate in candidates
    )
    if candidate_ast_count != len(candidates):
        raise ValueError(
            "Module 2 rank validation requires one exact contraction AST per column"
        )
    identical_projection = bool(
        ira_spec.get("physical_statistics_projections")
    )
    full_singlet_multiplicity = int(report["singlet_multiplicity"])
    projected_singlet_multiplicity = int(
        report["identical_projected_singlet_multiplicity"]
    )
    proved_rank_upper_bound = min(
        candidate_ast_count, projected_singlet_multiplicity
    )
    safety_margin = 4
    sample_count = max(8, proved_rank_upper_bound + safety_margin)
    rank_row_certificate = {
        "schema": "su3-module2-rank-row-certificate",
        "bound_scope": "Module 2 IRA evaluation matrix",
        "bound_proof": (
            "the matrix rank is at most both its exact contraction-AST column "
            "count and the singlet multiplicity of the identical-particle-"
            "projected physical SU(3) representation product"
        ),
        "exact_contraction_ast_column_count": candidate_ast_count,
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
    compiled_symmetrized_candidates = _precompile_symmetrized_candidate_plans(
        [candidate["signature"] for candidate in candidates], tensors, ira_spec
    )
    evaluations = []
    for prime in PRIMES:
        seed = int.from_bytes(
            sha256(f"module2:{cache_key}:{prime}".encode()).digest()[:8], "big"
        )
        rng = random.Random(seed)
        values = _sample_value_batches(
            [
                {
                    tensor.name: _random_tensor(tensor, prime, rng)
                    for tensor in tensors
                }
                for _ in range(sample_count)
            ]
        )
        matrix = _matrix_rows(
            [
                _evaluate_symmetrized_candidate_batch(
                    compiled_images, tensors, values, prime
                )
                for compiled_images in compiled_symmetrized_candidates
            ],
            sample_count,
        )
        evaluations.append({"prime": prime, "matrix": matrix})
    basis = independent_basis_audit(evaluations, labels)
    amplitude = [
        {
            "basis_label": labels[index],
            "candidate_id": int(candidate["id"]),
            "coefficient": f"a_{{{labels[index]}}}",
            "tensor": str(candidate.get("expression", "")),
            "contraction_ast": copy.deepcopy(candidate["contraction_ast"]),
        }
        for index, candidate in enumerate(report["candidates"])
    ]
    pivots = list(basis["pivot_columns"])
    report.update(
        {
            "operator_source": source_id,
            "operator_family": record.get("family"),
            "hamiltonian_irrep": sector_label,
            "hamiltonian_projector": sector.get("projector"),
            "hamiltonian_multiplicity_embedding": copy.deepcopy(
                sector.get("multiplicity_embedding")
            ),
            "flavor_sector": flavor_sector,
            "external_tensor_spec": external_tensor_spec,
            "topology_loaded": False,
            "independent_rank": basis["rank"],
            "nullity": basis["nullity"],
            "deterministic_pivot_columns": pivots,
            "minimal_basis": [amplitude[index] for index in pivots],
            "nullspace_relations": basis["nullspace_relations"],
            "full_columns_in_minimal_basis": basis[
                "full_columns_in_minimal_basis"
            ],
            "complete_amplitude": amplitude,
            "minimal_amplitude": [amplitude[index] for index in pivots],
            "finite_field_validation": basis["finite_field_validation"],
            "finite_field_sample_count": sample_count,
            "finite_field_rank_row_certificate": rank_row_certificate,
            "identical_particle_projection_applied": identical_projection,
            "singlet_multiplicity_before_identical_projection": full_singlet_multiplicity,
            "projected_singlet_multiplicity": projected_singlet_multiplicity,
            "projected_multiplicity_method": (
                "independent SU(3) weight-character decomposition of the declared Sym/wedge power"
                if identical_projection
                else "ordinary SU(3) representation product"
            ),
            "rank_matches_singlet_multiplicity": basis["rank"]
            == projected_singlet_multiplicity,
            "status": "complete"
            if basis["passed"]
            and basis["rank"] == projected_singlet_multiplicity
            else "failed",
            "derived_basis_cache_reused": False,
            **_breaking_order_fields(breaking_order),
        }
    )
    authority = _module2_evaluation_authority(
        ira_spec, candidates, labels, pivots
    )
    report = _attach_module2_physical_source(
        report, record, sector, projection, cache_reused=False
    )
    report = _attach_module_boundary(
        report, module=2, authority=authority
    )
    if cache is not None:
        cache[cache_key] = _copy_json_tree(report)
    return report


def _module2_parallel_worker(
    payload: Tuple[
        int,
        Mapping[str, object],
        Mapping[str, object],
        Mapping[str, object],
        Mapping[str, object],
    ]
) -> Tuple[int, str, Dict[str, object], float]:
    index, particle_data, record, sector, projection = payload
    started = time.perf_counter()
    report = _module2_ira_case(
        particle_data, record, sector, projection, None
    )
    return (
        index,
        _module2_case_key(particle_data, sector),
        report,
        time.perf_counter() - started,
    )


def _build_module2_cases(
    particle_data: Mapping[str, object],
    sector_inputs: Sequence[
        Tuple[Mapping[str, object], Mapping[str, object]]
    ],
    projection_by_source: Mapping[str, Mapping[str, object]],
    *,
    jobs: int,
) -> Tuple[List[Dict[str, object]], Dict[str, object]]:
    if jobs <= 1:
        cache: Dict[str, Dict[str, object]] = {}
        started = time.perf_counter()
        cases = [
            _module2_ira_case(
                particle_data,
                record,
                sector,
                projection_by_source[str(record["id"])],
                cache,
            )
            for record, sector in sector_inputs
        ]
        return cases, {
            "mode": "serial",
            "workers": 1,
            "unique_basis_tasks": len(cache),
            "source_irrep_cases": len(cases),
            "elapsed_seconds": time.perf_counter() - started,
        }

    first_by_key: Dict[str, int] = {}
    keys: List[str] = []
    for index, (_record, sector) in enumerate(sector_inputs):
        key = _module2_case_key(particle_data, sector)
        keys.append(key)
        first_by_key.setdefault(key, index)
    representative_indices = sorted(first_by_key.values())
    payloads = []
    for index in representative_indices:
        record, sector = sector_inputs[index]
        payloads.append(
            (
                index,
                particle_data,
                record,
                sector,
                projection_by_source[str(record["id"])],
            )
        )
    workers = min(jobs, len(payloads)) if payloads else 1
    started = time.perf_counter()
    with multiprocessing.get_context().Pool(processes=workers) as pool:
        rows = list(pool.map(_module2_parallel_worker, payloads))
    representative_reports = {index: report for index, _key, report, _ in rows}
    cache = {key: _copy_json_tree(report) for _index, key, report, _ in rows}
    cases: List[Dict[str, object]] = []
    for index, (record, sector) in enumerate(sector_inputs):
        if index in representative_reports:
            cases.append(representative_reports[index])
        else:
            cases.append(
                _module2_ira_case(
                    particle_data,
                    record,
                    sector,
                    projection_by_source[str(record["id"])],
                    cache,
                )
            )
    return cases, {
        "mode": "parallel_unique_basis",
        "workers": workers,
        "unique_basis_tasks": len(payloads),
        "source_irrep_cases": len(cases),
        "elapsed_seconds": time.perf_counter() - started,
        "worker_seconds": {
            str(index): elapsed for index, _key, _report, elapsed in rows
        },
        "deterministic_merge_order": "original_source_irrep_order",
    }


def _module5_work_unit(
    graph: Mapping[str, object],
    record: Mapping[str, object],
    sector: Mapping[str, object],
) -> Dict[str, object]:
    particle_data = graph.get("particles", {})
    if not isinstance(particle_data, Mapping):
        raise ValueError("graph particle data missing")
    breaking_order = _sector_breaking_order(sector)
    ira_spec, embeddings = _ira_spec_for_source_sector(
        particle_data, sector, breaking_order=breaking_order
    )
    panel_groups = _panel_orientation_groups_for_source_sector(
        graph,
        record,
        sector,
        embeddings,
        ira_spec,
        breaking_order=breaking_order,
    )
    work_unit: Dict[str, object] = {
        "schema": MODULE5_WORK_UNIT_SCHEMA,
        "ira_spec": ira_spec,
        "panel_groups": panel_groups,
        "flavor_sector": _flavor_sector_metadata(particle_data, ira_spec),
    }
    work_unit["fingerprint"] = _stable_payload_key(work_unit)
    return work_unit


def _module5_evaluation_authority(
    ira_spec: Mapping[str, object],
    active_components: Sequence[
        Tuple[Mapping[str, object], Mapping[str, object]]
    ],
    pivots: Sequence[int],
) -> Dict[str, object]:
    columns = []
    for pivot in pivots:
        panel, selection = active_components[int(pivot)]
        terms = selection.get("selected_terms")
        if not isinstance(terms, list) or not terms:
            raise ValueError(
                f"Module 5 basis {selection.get('basis_label')} lost its tensor terms"
            )
        columns.append(
            {
                "basis_label": str(selection["basis_label"]),
                "candidate_id": str(selection["candidate_id"]),
                "graph_panel_id": str(panel["graph_panel_id"]),
                "visual_panel": str(panel["panel"]),
                "algebraic_component": int(selection["algebraic_component"]),
                "tensor": copy.deepcopy(
                    selection["representative_expressions"]
                ),
                "terms": copy.deepcopy(terms),
                "contraction_ast": copy.deepcopy(selection["contraction_ast"]),
                **(
                    {"spurion_line": copy.deepcopy(selection["spurion_line"])}
                    if "spurion_line" in selection
                    else {}
                ),
            }
        )
    return {
        "schema": "su3-module5-evaluation-authority",
        "ira_spec": copy.deepcopy(dict(ira_spec)),
        "minimal_columns": columns,
    }


def _module5_tda_case(
    record: Mapping[str, object],
    sector: Mapping[str, object],
    work_unit: Mapping[str, object],
    cache: Dict[str, Dict[str, object]] | None = None,
) -> Dict[str, object]:
    cache_key = str(work_unit["fingerprint"])
    source_id = str(record["id"])
    sector_label = str(sector["label"])
    breaking_order = _sector_breaking_order(sector)
    label = _sector_input_label(record, sector)
    ira_spec = work_unit["ira_spec"]
    panel_groups = work_unit["panel_groups"]
    flavor_sector = work_unit["flavor_sector"]
    if cache is not None and cache_key in cache:
        cached = cache[cache_key]
        report = _report_copy_except(cached, _BOUNDARY_FIELDS)
        report.update(
            {
                "operator_source": source_id,
                "operator_family": record.get("family"),
                "hamiltonian_irrep": sector_label,
                "hamiltonian_projector": sector.get("projector"),
                "hamiltonian_multiplicity_embedding": copy.deepcopy(
                    sector.get("multiplicity_embedding")
                ),
                "flavor_sector": copy.deepcopy(dict(flavor_sector)),
                "derived_basis_cache_reused": True,
                **_breaking_order_fields(breaking_order),
            }
        )
        # _attach_module_boundary copies the cached authority into the report.
        authority = cached.get("evaluation_authority")
        if not isinstance(authority, Mapping):
            raise ValueError("cached Module 5 basis lost its evaluation authority")
        return _attach_module_boundary(
            report, module=5, authority=authority
        )
    physical = parse_tensors(ira_spec)
    upper = sum(tensor.upper_count for tensor in physical)
    lower = sum(tensor.lower_count for tensor in physical)
    tensors = physical + _epsilon_tensors(upper, lower)
    tensor_map = {tensor.name: tensor for tensor in tensors if not tensor.fixed}
    compiled_work_unit_term_plans = _precompile_module5_work_unit_term_plans(
        panel_groups, tensor_map
    )
    singlet_upper_bound = representation_product(physical).get((0, 0), 0)
    orientation_column_count = sum(
        len(panel.get("orientation_groups", []))
        for panel in panel_groups
        if isinstance(panel, Mapping)
    )
    proved_rank_upper_bound = min(
        orientation_column_count, singlet_upper_bound
    )
    sample_count = max(8, proved_rank_upper_bound + 4)
    if sample_count < proved_rank_upper_bound:
        raise ValueError(
            "Module 5 evaluation rows are fewer than the proved projected-rank bound"
        )
    if len(PRIMES) < 2 or len(set(PRIMES)) != len(PRIMES):
        raise ValueError("Module 5 requires at least two distinct finite-field primes")
    panel_matrices_by_prime: Dict[int, Dict[str, List[List[int]]]] = {}
    for prime in PRIMES:
        seed = int.from_bytes(
            sha256(f"module5:{label}:{prime}".encode()).digest()[:8], "big"
        )
        rng = random.Random(seed)
        values = _sample_value_batches(
            [
                {
                    tensor.name: _random_tensor(tensor, prime, rng)
                    for tensor in tensors
                }
                for _ in range(sample_count)
            ]
        )
        raw_h: Dict[int, np.ndarray] = {}
        orientation_matrices: Dict[str, List[List[int]]] = {
            str(panel["graph_panel_id"]): [] for panel in panel_groups
        }
        for panel_index, panel in enumerate(panel_groups):
            graph_panel_id = str(panel["graph_panel_id"])
            orientation_matrices[graph_panel_id].extend(
                _matrix_rows(
                    [
                        _evaluate_orientation_group_batch(
                            compiled_work_unit_term_plans[
                                (panel_index, group_index)
                            ],
                            values,
                            prime,
                            sector,
                            raw_h,
                        )
                        for group_index, group in enumerate(
                            panel["orientation_groups"]
                        )
                        if isinstance(group, Mapping)
                    ],
                    sample_count,
                )
            )
        panel_matrices_by_prime[prime] = orientation_matrices

    selected_orientations: List[Dict[str, object]] = []
    projected_zero_panels: List[Dict[str, object]] = []
    invalid_visual_merges: List[Dict[str, object]] = []
    visual_orbit_reports: List[Dict[str, object]] = []
    for panel in panel_groups:
        graph_panel_id = str(panel["graph_panel_id"])
        panel_name = str(panel["panel"])
        groups = [
            group
            for group in panel["orientation_groups"]
            if isinstance(group, Mapping)
        ]
        group_labels = [
            _orientation_group_label(group, index)
            for index, group in enumerate(groups)
        ]
        orbit_audit = independent_basis_audit(
            [
                {
                    "prime": prime,
                    "matrix": panel_matrices_by_prime[prime][graph_panel_id],
                }
                for prime in PRIMES
            ],
            group_labels,
        )
        orbit_report = {
            "panel": panel_name,
            "graph_panel_id": graph_panel_id,
            "orientation_count": len(groups),
            "orientation_labels": group_labels,
            "algebraic_orbits": [
                str(group.get("algebraic_orbit", "")) for group in groups
            ],
            "orientation_rank": orbit_audit["rank"],
            "orientation_nullity": orbit_audit["nullity"],
            "orientation_relations": orbit_audit["nullspace_relations"],
            "finite_field_validation": orbit_audit[
                "finite_field_validation"
            ],
            "stable_across_primes": orbit_audit["passed"],
        }
        if not orbit_audit["passed"]:
            failure = {
                **orbit_report,
                "reason": "orientation rank or canonical pivot is prime dependent",
            }
            invalid_visual_merges.append(failure)
            orbit_report["resolution"] = "invalid_visual_merge"
        elif int(orbit_audit["rank"]) == 0:
            projected_zero_panels.append(
                {
                    "panel": panel_name,
                    "graph_panel_id": graph_panel_id,
                    "reason": "all algebraic orientations project to zero in this irrep",
                }
            )
            orbit_report["resolution"] = "projected_zero"
        else:
            selected_indices = [int(item) for item in orbit_audit["pivot_columns"]]
            component_count = len(selected_indices)
            spurion_labels = (
                _spurion_column_labels(
                    panel_name, [groups[index] for index in selected_indices]
                )
                if breaking_order
                else []
            )
            for component_index, selected_index in enumerate(selected_indices, start=1):
                selected_group = groups[selected_index]
                candidate_id = (
                    f"{graph_panel_id}::{group_labels[selected_index]}"
                )
                basis_label = (
                    spurion_labels[component_index - 1]
                    if breaking_order
                    else panel_name
                    if component_count == 1
                    else f"{panel_name}[{component_index}]"
                )
                spurion_line = (
                    {"spurion_line": copy.deepcopy(selected_group["spurion_line"])}
                    if breaking_order
                    else {}
                )
                selected_orientations.append(
                    {
                        **spurion_line,
                        "panel": panel_name,
                        "basis_label": basis_label,
                        "graph_panel_id": graph_panel_id,
                        "candidate_id": candidate_id,
                        "algebraic_component": component_index,
                        "algebraic_component_count": component_count,
                        "selected_orientation_index": selected_index,
                        "selected_orientation_label": group_labels[selected_index],
                        "algebraic_orbit": str(
                            selected_group.get("algebraic_orbit", "")
                        ),
                        "representative_expressions": list(
                            selected_group.get("expressions", [])
                        ),
                        "selected_terms": copy.deepcopy(
                            selected_group.get("terms", [])
                        ),
                        "contraction_ast": _tda_contraction_ast(
                            selected_group, candidate_id
                        ),
                        "all_orientation_expressions": [
                            list(group.get("expressions", [])) for group in groups
                        ],
                    }
                )
            orbit_report.update(
                {
                    "resolution": (
                        "independent_algebraic_components_under_one_visual_panel"
                        if component_count > 1
                        else "one_coefficient_with_proportional_representative"
                    ),
                    "selected_orientation_indices": selected_indices,
                    "selected_orientation_labels": [
                        group_labels[index] for index in selected_indices
                    ],
                    "algebraic_component_count": component_count,
                    "representative_selection_reason": (
                        "every stable pivot is retained because a visual quotient may "
                        "not lower the graph-derived tensor span"
                        if component_count > 1
                        else "all nonzero orientations are proportional in this irrep"
                    ),
                }
            )
        visual_orbit_reports.append(orbit_report)

    panel_by_graph_id = {
        str(panel["graph_panel_id"]): panel for panel in panel_groups
    }
    active_components = [
        (panel_by_graph_id[str(selection["graph_panel_id"])], selection)
        for selection in selected_orientations
        if str(selection["graph_panel_id"]) in panel_by_graph_id
    ]
    labels = [str(selection["basis_label"]) for _panel, selection in active_components]
    evaluations = []
    for prime in PRIMES:
        matrix = []
        for sample_index in range(sample_count):
            row = []
            for panel, selection in active_components:
                graph_panel_id = str(panel["graph_panel_id"])
                selected_index = int(selection["selected_orientation_index"])
                row.append(
                    panel_matrices_by_prime[prime][graph_panel_id][sample_index][
                        selected_index
                    ]
                )
            matrix.append(row)
        evaluations.append({"prime": prime, "matrix": matrix})
    basis = independent_basis_audit(evaluations, labels)
    amplitude = [
        {
            "basis_label": str(selection["basis_label"]),
            "candidate_id": str(selection["candidate_id"]),
            "visual_panel": str(panel["panel"]),
            "graph_panel_id": str(panel["graph_panel_id"]),
            "algebraic_component": int(selection["algebraic_component"]),
            "coefficient": f"t_{{{selection['basis_label']}}}",
            "tensor": selection["representative_expressions"],
            "contraction_ast": copy.deepcopy(selection["contraction_ast"]),
            **(
                {"spurion_line": copy.deepcopy(selection["spurion_line"])}
                if "spurion_line" in selection
                else {}
            ),
        }
        for panel, selection in active_components
    ]
    all_orientation_labels = []
    all_orientation_evaluations = []
    for panel in panel_groups:
        graph_panel_id = str(panel["graph_panel_id"])
        for index, group in enumerate(panel["orientation_groups"]):
            all_orientation_labels.append(
                f"{panel['panel']}:{_orientation_group_label(group, index)}"
            )
    for prime in PRIMES:
        matrix = []
        for sample_index in range(sample_count):
            row = []
            for panel in panel_groups:
                graph_panel_id = str(panel["graph_panel_id"])
                row.extend(
                    panel_matrices_by_prime[prime][graph_panel_id][sample_index]
                )
            matrix.append(row)
        all_orientation_evaluations.append({"prime": prime, "matrix": matrix})
    # One coefficient per visual panel must keep the full orientation rank; only that
    # rank is compared, so the orientation matrix needs no exact rational relations.
    all_orientation_ranks = [
        _basis_report(row["matrix"], all_orientation_labels, row["prime"])["rank"]
        for row in all_orientation_evaluations
    ]
    algebraic_multiplicity_preserved = bool(
        basis["passed"] and set(all_orientation_ranks) == {basis["rank"]}
    )
    pivots = list(basis["pivot_columns"])
    report = {
        "operator_source": source_id,
        "operator_family": record.get("family"),
        "hamiltonian_irrep": sector_label,
        "hamiltonian_projector": sector.get("projector"),
        "hamiltonian_multiplicity_embedding": copy.deepcopy(
            sector.get("multiplicity_embedding")
        ),
        "flavor_sector": copy.deepcopy(dict(flavor_sector)),
        "identical_particle_projection_applied": bool(
            ira_spec.get("physical_statistics_projections")
        ),
        "ira_basis_loaded": False,
        "panel_columns": labels,
        "active_panel_columns": labels,
        "active_graph_panel_ids": sorted(
            {str(panel["graph_panel_id"]) for panel, _selection in active_components}
        ),
        "projected_zero_panels": projected_zero_panels,
        "projected_zero_graph_panel_ids": [
            str(item["graph_panel_id"]) for item in projected_zero_panels
        ],
        "invalid_visual_merges": invalid_visual_merges,
        "selected_orientation_by_panel": selected_orientations,
        "visual_orbit_combination": visual_orbit_reports,
        "one_coefficient_per_panel_and_source": all(
            int(report.get("orientation_rank", 0)) <= 1
            for report in visual_orbit_reports
        ),
        "one_coefficient_per_independent_graph_tensor": True,
        "full_graph_orientation_rank": all_orientation_ranks[0],
        "algebraic_multiplicity_preserved": algebraic_multiplicity_preserved,
        "visual_deduplication_preserves_irrep_direction": (
            not invalid_visual_merges and algebraic_multiplicity_preserved
        ),
        "independent_rank": basis["rank"],
        "nullity": basis["nullity"],
        "deterministic_pivot_columns": pivots,
        "minimal_basis": [amplitude[index] for index in pivots],
        "nullspace_relations": basis["nullspace_relations"],
        "full_columns_in_minimal_basis": basis[
            "full_columns_in_minimal_basis"
        ],
        "complete_amplitude": amplitude,
        "minimal_amplitude": [amplitude[index] for index in pivots],
        "finite_field_validation": basis["finite_field_validation"],
        "rank_sample_upper_bound": singlet_upper_bound,
        "rank_raw_orientation_column_count": orientation_column_count,
        "rank_proved_upper_bound": proved_rank_upper_bound,
        "rank_sample_count": sample_count,
        "rank_sample_sufficient_for_proved_upper_bound": (
            sample_count >= proved_rank_upper_bound
        ),
        "finite_field_primes": list(PRIMES),
        **_breaking_order_fields(breaking_order),
        "source_compatibility": "compatible"
        if labels
        else "no_compatible_tda_topology",
        "status": (
            "complete"
            if basis["passed"]
            and not invalid_visual_merges
            and algebraic_multiplicity_preserved
            else "failed"
        ),
        "derived_basis_cache_reused": False,
    }
    authority = _module5_evaluation_authority(
        ira_spec, active_components, pivots
    )
    report = _attach_module_boundary(
        report, module=5, authority=authority
    )
    if cache is not None:
        cache[cache_key] = _copy_json_tree(report)
    return report


def _module5_parallel_worker(
    payload: Tuple[int, str, str],
) -> Tuple[int, str, str, float]:
    index, state_path, result_path = payload
    started = time.perf_counter()
    try:
        with Path(state_path).open("rb") as stream:
            state = pickle.load(stream)
        if not isinstance(state, Mapping):
            raise ValueError("Module 5 parallel case state is malformed")
        record = state["record"]
        sector = state["sector"]
        work_unit = state["work_unit"]
        if (
            not isinstance(record, Mapping)
            or not isinstance(sector, Mapping)
            or not isinstance(work_unit, Mapping)
        ):
            raise ValueError("Module 5 parallel case state lost its inputs")
        report = _module5_tda_case(record, sector, work_unit, None)
        with Path(result_path).open("wb") as stream:
            pickle.dump(report, stream, protocol=pickle.HIGHEST_PROTOCOL)
        return (
            index,
            str(state["cache_key"]),
            result_path,
            time.perf_counter() - started,
        )
    finally:
        # A worker may process several unique sectors.  Bound compiler memory to
        # one task instead of retaining every tensor plan until Pool shutdown.
        _TERM_PLAN_CACHE.clear()
        _CANDIDATE_PLAN_CACHE.clear()


def _build_module5_cases(
    graph: Mapping[str, object],
    sector_inputs: Sequence[
        Tuple[Mapping[str, object], Mapping[str, object]]
    ],
    *,
    graph_authority: Mapping[str, object],
    jobs: int,
    parallel_work_dir: Path | None = None,
) -> Tuple[List[Dict[str, object]], Dict[str, object]]:
    graph_authority_ref = {
        "schema": graph_authority.get("schema"),
        "graph_fingerprint": graph_authority.get("graph_fingerprint"),
    }
    case_keys: List[str] = []
    first_by_key: Dict[str, int] = {}
    work_unit_by_key: Dict[str, Dict[str, object]] = {}
    for index, (record, sector) in enumerate(sector_inputs):
        work_unit = _module5_work_unit(graph, record, sector)
        cache_key = str(work_unit["fingerprint"])
        case_keys.append(cache_key)
        first_by_key.setdefault(cache_key, index)
        work_unit_by_key.setdefault(cache_key, work_unit)
    work_unit = None  # Drop the last generated duplicate before worker startup.
    if jobs <= 1:
        cache: Dict[str, Dict[str, object]] = {}
        started = time.perf_counter()
        cases = [
            _module5_tda_case(
                record,
                sector,
                work_unit_by_key[case_keys[index]],
                cache,
            )
            for index, (record, sector) in enumerate(sector_inputs)
        ]
        return cases, {
            "mode": "serial",
            "workers": 1,
            "unique_basis_tasks": len(cache),
            "source_irrep_cases": len(cases),
            "orientation_work_units_generated": len(case_keys),
            "elapsed_seconds": time.perf_counter() - started,
            "graph_authority_ref": graph_authority_ref,
        }

    representative_indices = sorted(first_by_key.values())
    workers = (
        min(jobs, len(representative_indices)) if representative_indices else 1
    )
    temporary_parent = (
        Path(parallel_work_dir) if parallel_work_dir is not None else None
    )
    if temporary_parent is not None:
        temporary_parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(
        prefix="su3-module5-",
        dir=str(temporary_parent) if temporary_parent is not None else None,
    ) as temporary_name:
        work_dir = Path(temporary_name)
        input_dir = work_dir / "inputs"
        result_dir = work_dir / "results"
        input_dir.mkdir()
        result_dir.mkdir()
        payloads = []
        for index in representative_indices:
            cache_key = case_keys[index]
            state_path = input_dir / f"case_{index:04d}.pkl"
            result_path = result_dir / f"case_{index:04d}.pkl"
            with state_path.open("wb") as stream:
                pickle.dump(
                    {
                        "record": sector_inputs[index][0],
                        "sector": sector_inputs[index][1],
                        "work_unit": work_unit_by_key[cache_key],
                        "cache_key": cache_key,
                    },
                    stream,
                    protocol=pickle.HIGHEST_PROTOCOL,
                )
            payloads.append((index, str(state_path), str(result_path)))
        with multiprocessing.get_context().Pool(processes=workers) as pool:
            rows = list(pool.map(_module5_parallel_worker, payloads))
        representative_reports: Dict[int, Dict[str, object]] = {}
        cache: Dict[str, Dict[str, object]] = {}
        for index, cache_key, result_path, _elapsed in rows:
            with Path(result_path).open("rb") as stream:
                report = pickle.load(stream)
            representative_reports[index] = report
            cache[cache_key] = report
        cases: List[Dict[str, object]] = []
        for index, (record, sector) in enumerate(sector_inputs):
            if index in representative_reports:
                cases.append(representative_reports[index])
            else:
                cases.append(
                    _module5_tda_case(
                        record,
                        sector,
                        work_unit_by_key[case_keys[index]],
                        cache,
                    )
                )
    return cases, {
        "mode": "parallel_unique_basis",
        "workers": workers,
        "unique_basis_tasks": len(payloads),
        "source_irrep_cases": len(cases),
        "orientation_work_units_generated": len(case_keys),
        "elapsed_seconds": time.perf_counter() - started,
        "worker_seconds": {
            str(index): elapsed for index, _key, _path, elapsed in rows
        },
        "deterministic_merge_order": "original_source_irrep_order",
        "graph_authority_ref": graph_authority_ref,
    }


def _comparison_preparation(
    module2_case: Mapping[str, object],
    module5_case: Mapping[str, object],
) -> Tuple[
    Mapping[str, object],
    Sequence[Mapping[str, object]],
    Sequence[Mapping[str, object]],
    str,
]:
    module2_authority = module2_case["evaluation_authority"]
    module5_authority = module5_case["evaluation_authority"]
    ira_spec = module2_authority["ira_spec"]
    if ira_spec != module5_authority["ira_spec"]:
        raise ValueError(
            "Module 2 and Module 5 boundary authorities disagree on sector tensors"
        )
    ira_columns = [
        item
        for item in module2_authority["minimal_columns"]
        if isinstance(item, Mapping)
    ]
    tda_columns = [
        item
        for item in module5_authority["minimal_columns"]
        if isinstance(item, Mapping)
    ]
    if len(ira_columns) != int(module2_case.get("independent_rank", -1)):
        raise ValueError("Module 2 minimal-column authority disagrees with its rank")
    if len(tda_columns) != int(module5_case.get("independent_rank", -1)):
        raise ValueError("Module 5 minimal-column authority disagrees with its rank")
    cache_key = _stable_payload_key(
        {
            "module2_authority": module2_case["boundary_certificate"][
                "authority_fingerprint"
            ],
            "module5_authority": module5_case["boundary_certificate"][
                "authority_fingerprint"
            ],
        }
    )
    return ira_spec, ira_columns, tda_columns, cache_key


def _signature_from_boundary_column(
    column: Mapping[str, object],
) -> Tuple[Tuple[Endpoint, Endpoint], ...]:
    raw_signature = column.get("signature")
    if not isinstance(raw_signature, list):
        raise ValueError("Module 2 boundary column lost its endpoint signature")
    signature = []
    for pair in raw_signature:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("Module 2 boundary signature contains a malformed pair")
        endpoints = []
        for item in pair:
            if not isinstance(item, Mapping):
                raise ValueError("Module 2 boundary endpoint is malformed")
            tensor = item.get("tensor")
            variance = item.get("variance")
            position = item.get("position")
            if (
                not isinstance(tensor, str)
                or not tensor
                or variance not in {"upper", "lower"}
                or isinstance(position, bool)
                or not isinstance(position, int)
                or position < 0
            ):
                raise ValueError("Module 2 boundary endpoint is malformed")
            endpoints.append(Endpoint(tensor, str(variance), position))
        if endpoints[0].variance != "upper" or endpoints[1].variance != "lower":
            raise ValueError("Module 2 boundary pairing reversed index variance")
        signature.append((endpoints[0], endpoints[1]))
    return tuple(signature)


def _comparison_case(
    graph: Mapping[str, object],
    record: Mapping[str, object],
    sector: Mapping[str, object],
    module2_case: Mapping[str, object],
    module5_case: Mapping[str, object],
    cache: Dict[str, Dict[str, object]] | None = None,
) -> Dict[str, object]:
    del graph  # Module 6 consumes Module 2/5 boundary authorities, not raw graphs.
    source_id = str(record["id"])
    h_signature = record["hamiltonian_index_signature"]
    upper = int(h_signature["upper_count"])
    lower = int(h_signature["lower_count"])
    sector_label = str(sector["label"])
    breaking_order = _sector_breaking_order(sector)
    case_label = _sector_input_label(record, sector)
    expected_prerequisite = {
        "operator_source": source_id,
        "operator_family": record.get("family"),
        "hamiltonian_irrep": sector_label,
        "hamiltonian_projector": sector.get("projector"),
        "hamiltonian_multiplicity_embedding": sector.get(
            "multiplicity_embedding"
        ),
        "breaking_order": breaking_order,
    }
    for module_name, prerequisite in (
        ("Module 2", module2_case),
        ("Module 5", module5_case),
    ):
        if prerequisite.get("status") != "complete":
            raise ValueError(f"{case_label}: {module_name} prerequisite is incomplete")
        for key, expected in expected_prerequisite.items():
            observed = (
                int(prerequisite.get(key, 0))
                if key == "breaking_order"
                else prerequisite.get(key)
            )
            if observed != expected:
                raise ValueError(
                    f"{case_label}: {module_name} prerequisite {key} does not "
                    "match the requested operator source and Hamiltonian sector"
                )
    (
        ira_spec,
        ira_columns,
        tda_columns,
        cache_key,
    ) = _comparison_preparation(module2_case, module5_case)
    flavor_sector = copy.deepcopy(module2_case.get("flavor_sector", {}))
    if flavor_sector != module5_case.get("flavor_sector", {}):
        raise ValueError(
            f"{case_label}: Module 2 and Module 5 flavor sectors disagree"
        )
    if cache is not None and cache_key in cache:
        result = _report_copy_except(
            cache[cache_key], _COMPARISON_FIELDS_REBUILT_ON_REUSE
        )
        result.update(
            {
                "label": case_label,
                "operator_source": source_id,
                "operator_family": record.get("family"),
                "flavor_sector": flavor_sector,
                "derived_comparison_cache_reused": True,
                **_breaking_order_fields(breaking_order),
            }
        )
        result["ira"] = _copy_json_tree(dict(module2_case))
        result["tda"] = _copy_json_tree(dict(module5_case))
        if result.get("comparison", {}).get("cases"):
            result["comparison"]["cases"][0]["label"] = case_label
        authority = {
            "schema": "su3-module6-comparison-authority",
            "module2_authority_fingerprint": module2_case[
                "boundary_certificate"
            ]["authority_fingerprint"],
            "module5_authority_fingerprint": module5_case[
                "boundary_certificate"
            ]["authority_fingerprint"],
            "comparison": result["comparison"],
        }
        return _attach_module_boundary(
            result, module=6, authority=authority
        )

    physical = parse_tensors(ira_spec)
    total_upper = sum(tensor.upper_count for tensor in physical)
    total_lower = sum(tensor.lower_count for tensor in physical)
    tensors = physical + _epsilon_tensors(total_upper, total_lower)
    tensor_map = {tensor.name: tensor for tensor in tensors if not tensor.fixed}
    ira_signatures = [
        _signature_from_boundary_column(column) for column in ira_columns
    ]
    compiled_symmetrized_candidates = _precompile_symmetrized_candidate_plans(
        ira_signatures, tensors, ira_spec
    )
    compiled_tda_columns = [
        _compile_orientation_group_term_plans(column, tensor_map)
        for column in tda_columns
    ]

    evaluations = []
    for prime in PRIMES:
        seed = int.from_bytes(
            sha256(f"{case_label}:{prime}".encode()).digest()[:8], "big"
        )
        rng = random.Random(seed)
        sample_count = max(
            8,
            int(module2_case.get("independent_rank", 0)) + 4,
            int(module5_case.get("independent_rank", 0)) + 4,
        )
        values = _sample_value_batches(
            [
                {tensor.name: _random_tensor(tensor, prime, rng) for tensor in tensors}
                for _ in range(sample_count)
            ]
        )
        raw_h: Dict[int, np.ndarray] = {}
        ira_matrix = _matrix_rows(
            [
                _evaluate_symmetrized_candidate_batch(
                    compiled_images, tensors, values, prime
                )
                for compiled_images in compiled_symmetrized_candidates
            ],
            sample_count,
        )
        tda_matrix = _matrix_rows(
            [
                _evaluate_orientation_group_batch(
                    compiled_terms, values, prime, sector, raw_h
                )
                for compiled_terms in compiled_tda_columns
            ],
            sample_count,
        )
        evaluations.append(
            {"prime": prime, "ira_matrix": ira_matrix, "tda_matrix": tda_matrix}
        )
    ira_labels = [str(column["basis_label"]) for column in ira_columns]
    tda_labels = [str(column["basis_label"]) for column in tda_columns]
    containment = containment_audit(
        {
            "cases": [
                {
                    "label": case_label,
                    "ira_columns": ira_labels,
                    "tda_columns": tda_labels,
                    "evaluations": evaluations,
                }
            ]
        }
    )
    comparison_case = containment["cases"][0]
    visual_merge_audit_passed = not module5_case.get(
        "invalid_visual_merges", []
    )
    comparison_case["visual_merge_audit_passed"] = (
        visual_merge_audit_passed
    )
    # Both constructions describe the same declared theory space at every order.
    equality_passed = comparison_case.get("equivalent") is True
    comparison_case["equality_required"] = True
    comparison_case["proper_inclusion_scope_reason"] = ""
    comparison_case["missing_directions_reported"] = bool(
        equality_passed or comparison_case.get("missing_ira_quotient_basis"))
    first_eval = comparison_case["evaluations"][0]
    ira_report = _copy_json_tree(dict(module2_case))
    tda_report = _copy_json_tree(dict(module5_case))
    ira_report["rank_matches_module2_prerequisite"] = (
        first_eval["ira_rank"] == module2_case.get("independent_rank")
    )
    tda_report["rank_matches_module5_prerequisite"] = (
        first_eval["tda_rank"] == module5_case.get("independent_rank")
    )
    result = {
        "label": case_label,
        "operator_source": source_id,
        "operator_family": record.get("family"),
        "raw_hamiltonian_shape": {"upper": upper, "lower": lower},
        "hamiltonian_irrep": sector_label,
        "hamiltonian_projector": sector.get("projector"),
        "hamiltonian_multiplicity_embedding": copy.deepcopy(
            sector.get("multiplicity_embedding")
        ),
        **_breaking_order_fields(breaking_order),
        "flavor_sector": flavor_sector,
        "source_compatibility": module5_case.get("source_compatibility"),
        "ira": ira_report,
        "tda": tda_report,
        "comparison": containment,
        "module2_prerequisite_rank": module2_case.get("independent_rank"),
        "module5_prerequisite_rank": module5_case.get("independent_rank"),
        "comparison_ranks_match_prerequisites": (
            first_eval["ira_rank"] == module2_case.get("independent_rank")
            and first_eval["tda_rank"] == module5_case.get("independent_rank")
        ),
        "passed": bool(
            first_eval["ira_rank"] == module2_case.get("independent_rank")
            and first_eval["tda_rank"] == module5_case.get("independent_rank")
            and containment["passed"]
            and equality_passed
            and visual_merge_audit_passed
        ),
        "derived_comparison_cache_reused": False,
    }
    authority = {
        "schema": "su3-module6-comparison-authority",
        "module2_authority_fingerprint": module2_case[
            "boundary_certificate"
        ]["authority_fingerprint"],
        "module5_authority_fingerprint": module5_case[
            "boundary_certificate"
        ]["authority_fingerprint"],
        "comparison": containment,
    }
    result = _attach_module_boundary(
        result, module=6, authority=authority
    )
    if cache is not None:
        cache[cache_key] = _report_copy_except(
            result, _COMPARISON_FIELDS_REBUILT_ON_REUSE
        )
    return result


_BOUNDARY_FIELDS = frozenset({"evaluation_authority", "boundary_certificate"})
_COMPARISON_FIELDS_REBUILT_ON_REUSE = _BOUNDARY_FIELDS | {"ira", "tda"}


def _report_copy_except(
    report: Mapping[str, object], rebuilt: frozenset
) -> Dict[str, object]:
    """Deep-copy a derived report except the fields every reuse rebuilds.

    Key order is preserved; the rebuilt fields hold placeholders until the
    reusing case attaches its own values.
    """

    return {
        key: None if key in rebuilt else _copy_json_tree(value)
        for key, value in report.items()
    }


def _module6_compact_prerequisite(
    case: Mapping[str, object], *, module: int
) -> Dict[str, object]:
    """Retain only the fields consumed by one Module 6 comparison task."""

    compact = {
        "status": case.get("status"),
        "operator_source": case.get("operator_source"),
        "operator_family": case.get("operator_family"),
        "hamiltonian_irrep": case.get("hamiltonian_irrep"),
        "hamiltonian_projector": copy.deepcopy(
            case.get("hamiltonian_projector")
        ),
        "hamiltonian_multiplicity_embedding": copy.deepcopy(
            case.get("hamiltonian_multiplicity_embedding")
        ),
        "flavor_sector": copy.deepcopy(case.get("flavor_sector", {})),
        "independent_rank": case.get("independent_rank"),
        **_breaking_order_fields(int(case.get("breaking_order", 0))),
        "boundary_certificate": copy.deepcopy(
            case.get("boundary_certificate")
        ),
        "evaluation_authority": copy.deepcopy(
            case.get("evaluation_authority")
        ),
    }
    if module == 5:
        compact["source_compatibility"] = copy.deepcopy(
            case.get("source_compatibility")
        )
        compact["invalid_visual_merges"] = copy.deepcopy(
            case.get("invalid_visual_merges", [])
        )
    elif module != 2:
        raise ValueError("Module 6 compact prerequisite must come from Module 2 or 5")
    return compact


def _restore_module6_prerequisite_reports(
    report: Dict[str, object],
    module2_case: Mapping[str, object],
    module5_case: Mapping[str, object],
) -> Dict[str, object]:
    """Replace worker-local compact prerequisites with the sealed full reports."""

    compact_ira = report.get("ira")
    compact_tda = report.get("tda")
    if not isinstance(compact_ira, Mapping) or not isinstance(
        compact_tda, Mapping
    ):
        raise ValueError("Module 6 worker result lost its prerequisite rank checks")
    ira_report = _copy_json_tree(dict(module2_case))
    tda_report = _copy_json_tree(dict(module5_case))
    ira_report["rank_matches_module2_prerequisite"] = bool(
        compact_ira.get("rank_matches_module2_prerequisite")
    )
    tda_report["rank_matches_module5_prerequisite"] = bool(
        compact_tda.get("rank_matches_module5_prerequisite")
    )
    report["ira"] = ira_report
    report["tda"] = tda_report
    return report


def _module6_parallel_worker(
    payload: Tuple[int, str, str],
) -> Tuple[int, str, str, float]:
    index, state_path, result_path = payload
    started = time.perf_counter()
    try:
        with Path(state_path).open("rb") as stream:
            state = pickle.load(stream)
        if not isinstance(state, Mapping):
            raise ValueError("Module 6 parallel case state is malformed")
        record = state["record"]
        sector = state["sector"]
        module2_case = state["module2_case"]
        module5_case = state["module5_case"]
        if not all(
            isinstance(item, Mapping)
            for item in (record, sector, module2_case, module5_case)
        ):
            raise ValueError("Module 6 parallel case state lost its inputs")
        report = _comparison_case(
            {},
            record,
            sector,
            module2_case,
            module5_case,
            None,
        )
        with Path(result_path).open("wb") as stream:
            pickle.dump(report, stream, protocol=pickle.HIGHEST_PROTOCOL)
        return (
            index,
            str(state["cache_key"]),
            result_path,
            time.perf_counter() - started,
        )
    finally:
        _TERM_PLAN_CACHE.clear()
        _CANDIDATE_PLAN_CACHE.clear()


def _build_module6_cases(
    graph: Mapping[str, object],
    sector_inputs: Sequence[
        Tuple[Mapping[str, object], Mapping[str, object]]
    ],
    module2_cases: Sequence[Mapping[str, object]],
    module5_cases: Sequence[Mapping[str, object]],
    *,
    jobs: int,
    parallel_work_dir: Path | None,
) -> Tuple[List[Dict[str, object]], Dict[str, object]]:
    module2_by_label = {_case_label(case): case for case in module2_cases}
    module5_by_label = {_case_label(case): case for case in module5_cases}
    if jobs <= 1:
        cache: Dict[str, Dict[str, object]] = {}
        started = time.perf_counter()
        cases = [
            _comparison_case(
                graph,
                record,
                sector,
                module2_by_label[_sector_input_label(record, sector)],
                module5_by_label[_sector_input_label(record, sector)],
                cache,
            )
            for record, sector in sector_inputs
        ]
        return cases, {
            "mode": "serial",
            "workers": 1,
            "unique_basis_tasks": len(cache),
            "source_irrep_cases": len(cases),
            "elapsed_seconds": time.perf_counter() - started,
        }

    case_keys: List[str] = []
    first_by_key: Dict[str, int] = {}
    for index, (record, sector) in enumerate(sector_inputs):
        label = _sector_input_label(record, sector)
        cache_key = _comparison_preparation(
            module2_by_label[label],
            module5_by_label[label],
        )[3]
        case_keys.append(cache_key)
        first_by_key.setdefault(cache_key, index)
    representative_indices = sorted(first_by_key.values())
    workers = (
        min(jobs, len(representative_indices)) if representative_indices else 1
    )
    temporary_parent = (
        Path(parallel_work_dir) if parallel_work_dir is not None else None
    )
    if temporary_parent is not None:
        temporary_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="su3-module6-",
        dir=str(temporary_parent) if temporary_parent is not None else None,
    ) as temporary_name:
        work_dir = Path(temporary_name)
        input_dir = work_dir / "inputs"
        result_dir = work_dir / "results"
        input_dir.mkdir()
        result_dir.mkdir()
        payloads = []
        for index in representative_indices:
            record, sector = sector_inputs[index]
            label = _sector_input_label(record, sector)
            state_path = input_dir / f"case_{index:04d}.pkl"
            result_path = result_dir / f"case_{index:04d}.pkl"
            with state_path.open("wb") as stream:
                pickle.dump(
                    {
                        "record": record,
                        "sector": sector,
                        "module2_case": _module6_compact_prerequisite(
                            module2_by_label[label], module=2
                        ),
                        "module5_case": _module6_compact_prerequisite(
                            module5_by_label[label], module=5
                        ),
                        "cache_key": case_keys[index],
                    },
                    stream,
                    protocol=pickle.HIGHEST_PROTOCOL,
                )
            payloads.append((index, str(state_path), str(result_path)))
        started = time.perf_counter()
        with multiprocessing.get_context().Pool(
            processes=workers,
        ) as pool:
            rows = list(pool.map(_module6_parallel_worker, payloads))
        representative_reports: Dict[int, Dict[str, object]] = {}
        cache: Dict[str, Dict[str, object]] = {}
        for index, cache_key, result_path, _elapsed in rows:
            with Path(result_path).open("rb") as stream:
                report = pickle.load(stream)
            record, sector = sector_inputs[index]
            label = _sector_input_label(record, sector)
            report = _restore_module6_prerequisite_reports(
                report,
                module2_by_label[label],
                module5_by_label[label],
            )
            representative_reports[index] = report
            cache[cache_key] = report
        cases: List[Dict[str, object]] = []
        for index, (record, sector) in enumerate(sector_inputs):
            label = _sector_input_label(record, sector)
            if index in representative_reports:
                case = representative_reports[index]
            else:
                case = _comparison_case(
                    graph,
                    record,
                    sector,
                    module2_by_label[label],
                    module5_by_label[label],
                    cache,
                )
            cases.append(case)
        elapsed_seconds = time.perf_counter() - started
        worker_seconds = {
            str(index): elapsed for index, _key, _path, elapsed in rows
        }
    return cases, {
        "mode": "parallel_unique_basis",
        "workers": workers,
        "unique_basis_tasks": len(representative_indices),
        "source_irrep_cases": len(cases),
        "elapsed_seconds": elapsed_seconds,
        "worker_seconds": worker_seconds,
        "deterministic_merge_order": "original_source_irrep_order",
        "temporary_artifacts_cleaned": True,
    }


def _module3_source_irrep_inventory(
    graph: Mapping[str, object],
    sector_inputs: Sequence[Tuple[Mapping[str, object], Mapping[str, object]]],
    module5_cases: Sequence[Mapping[str, object]],
) -> List[Dict[str, object]]:
    """Finalize source x irrep inventory after irrep-resolved TDA projection."""

    module5_by_label = {
        _case_label(case): case
        for case in module5_cases
        if isinstance(case, Mapping)
    }

    compiled_sources = {
        str(record.get("id"))
        for record in graph.get("hamiltonian", {}).get("operator_records", [])
        if isinstance(record, Mapping)
    }
    rows: List[Dict[str, object]] = []
    for record, sector in sector_inputs:
        source = str(record["id"])
        label = str(sector["label"])
        case_label = _sector_input_label(record, sector)
        module5 = module5_by_label.get(case_label, {})
        compatible_panels = sorted(
            set(map(str, module5.get("active_graph_panel_ids", [])))
        )
        projected_zero_panels = sorted(
            set(map(str, module5.get("projected_zero_graph_panel_ids", [])))
        )
        invalid_visual_merges = copy.deepcopy(
            module5.get("invalid_visual_merges", [])
        )
        rows.append(
            {
                "label": case_label,
                "operator_source": source,
                "operator_family": str(record.get("family", "")),
                "hamiltonian_irrep": label,
                **_breaking_order_fields(_sector_breaking_order(sector)),
                "compatible_panels": compatible_panels,
                "compatible_panel_count": len(compatible_panels),
                "projected_zero_panels": projected_zero_panels,
                "projected_zero_panel_count": len(projected_zero_panels),
                "invalid_visual_merges": invalid_visual_merges,
                "zero_dimensional_tda_allowed": bool(
                    not compatible_panels and not invalid_visual_merges
                ),
                "orientation_rank_resolved_before_inventory": True,
                "source_record_present": source in compiled_sources,
                "status": (
                    "complete"
                    if source in compiled_sources
                    and module5.get("status") == "complete"
                    and not invalid_visual_merges
                    else "failed"
                ),
            }
        )

    return rows


def _module3_panels_are_irrep_annotated(
    graph: Mapping[str, object], inventory: Sequence[Mapping[str, object]]
) -> bool:
    """Every source-compatible panel is active or projected-zero in each sector.

    Each SU(3)-breaking order is audited on the graph that order sees.
    """

    for order in sorted({int(item.get("breaking_order", 0)) for item in inventory}):
        rows = [item for item in inventory if int(item.get("breaking_order", 0)) == order]
        for panel in _graph_at_breaking_order(graph, order).get("panels", []):
            panel_id = str(panel.get("name", ""))
            sources = {
                str(embedding.get("operator_id", ""))
                for orientation in panel.get("raw_orientations", [])
                if isinstance(orientation, Mapping)
                for embedding in orientation.get("source_embeddings", [])
                if isinstance(embedding, Mapping)
                and str(embedding.get("status", "")) != "rejected"
            }
            if any(
                item["operator_source"] in sources
                and panel_id not in item.get("compatible_panels", [])
                and panel_id not in item.get("projected_zero_panels", [])
                for item in rows
            ):
                return False
    return True


def _prepare_pipeline_input(
    spec: Mapping[str, object],
) -> Dict[str, object]:
    """Produce Module 0 once for same-run Module 8 and Modules 1--7 use.

    An explicit default SU(3)-breaking switch is removed before the input is
    fingerprinted, so it is the same input as an absent switch.
    """

    spec = _without_default_su3_breaking(spec)
    input_authority = _process_input_authority(
        spec, context="integrated Module 0 input"
    )
    particle_data = normalize_external_particles(
        spec, input_authority=input_authority
    )
    binding_count = len(particle_data["component_registry"]["bindings"])
    external_slot_count = len(particle_data["initial"]) + len(
        particle_data["final"]
    )
    if binding_count != external_slot_count:
        raise ValueError(
            "Module 0 requires one component-registry binding for every "
            "ordered external particle; use a canonical registry multiplet "
            "and explicit non-empty valence"
        )
    return {
        "spec": spec,
        "input_authority": input_authority,
        "particle_data": particle_data,
        "particle_authority": _normalized_particles_authority(particle_data),
    }


def _run_pipeline_impl(
    spec: Mapping[str, object],
    *,
    jobs: int = 1,
    run_kind: str = "formal",
    parallel_work_dir: Path | None = None,
    prepared_input: Mapping[str, object] | None = None,
    theory_choices: Mapping[str, object],
) -> Dict[str, object]:
    if jobs < 1:
        raise ValueError("jobs must be at least 1")
    if run_kind not in {"formal", "test"}:
        raise ValueError("run_kind must be 'formal' or 'test'")
    execution_events: List[str] = []
    parallel_execution: Dict[str, object] = {
        "requested_workers": jobs,
        "graph_wick_enumeration": (
            "single global enumeration; T/P/Sigma are derived classifications "
            "and are not independently re-enumerated"
        ),
    }
    if prepared_input is None:
        prepared_input = _prepare_pipeline_input(spec)
        spec = prepared_input["spec"]
    elif set(prepared_input) != {
        "spec",
        "input_authority",
        "particle_data",
        "particle_authority",
    }:
        raise ValueError("prepared Module 0 input is not closed")
    if prepared_input["spec"] is not spec:
        raise ValueError("prepared Module 0 input belongs to another spec object")
    input_authority = prepared_input["input_authority"]
    particle_data = prepared_input["particle_data"]
    particle_authority = prepared_input["particle_authority"]
    answer_audit = input_authority["no_answer_preload_audit"]
    execution_events.append("recursive_no_answer_audit")
    execution_events.append("external_particle_normalization")
    compiled = compile_q1_q10_operator_records(
        spec, input_authority=input_authority
    )
    operator_authority = _compiled_operator_authority(compiled)
    execution_events.append("operator_compilation")
    records = [
        record
        for record in compiled.get("operator_records", [])
        if isinstance(record, Mapping)
    ]
    from su3_hamiltonian_scope import ckm_approximation, validate_compiled_choices
    validate_compiled_choices(theory_choices, records)
    projector_report = project_operator_records(records, ckm_approximation=ckm_approximation(theory_choices))
    execution_events.append("hamiltonian_projection_and_reconstruction")
    if projector_report.get("status") != "complete":
        raise ValueError("Hamiltonian projection/reconstruction failed before graph generation")
    projection_by_source = {
        str(item.get("operator_source")): item
        for item in projector_report.get("sources", [])
        if isinstance(item, Mapping)
    }
    potential_sector_inputs = [
        (record, sector)
        for record in records
        for sector in _source_sectors(record)
    ]
    physical_sector_inputs = [
        (record, sector)
        for record, sector in potential_sector_inputs
        if _sector_has_nonzero_projection(
            sector, projection_by_source[str(record["id"])]
        )
    ]
    sector_inputs = _with_breaking_sectors(
        physical_sector_inputs, compiled["theory_scope"]
    )
    zero_projected_sector_audit = [
        {
            "operator_source": str(record["id"]),
            "hamiltonian_irrep": str(sector.get("label")),
            "reason": "physical symbolic Module 1 projection is identically zero",
        }
        for record, sector in potential_sector_inputs
        if not _sector_has_nonzero_projection(
            sector, projection_by_source[str(record["id"])]
        )
    ]
    module2_cases, module2_parallel = _build_module2_cases(
        particle_data,
        sector_inputs,
        projection_by_source,
        jobs=jobs,
    )
    parallel_execution["module2"] = module2_parallel
    execution_events.append("module2_independent_ira")
    graph = _derive_universal_operator_graph(
        spec,
        compiled=compiled,
        compiled_authority=operator_authority,
        normalized_particles=particle_data,
        particle_authority=particle_authority,
        input_authority=input_authority,
    )
    execution_events.append("universal_graph_generation_and_source_compatibility")
    if graph.get("schema") != "su3-universal-operator-wick-tda":
        raise ValueError("universal operator-Wick graph construction failed")
    external_normalization_shared = graph.get("particles") is particle_data
    if not external_normalization_shared:
        raise ValueError(
            "IRA and graph/TDA did not consume the same normalized external-state object"
        )
    graph_authority = _universal_graph_authority(graph)
    if run_kind == "formal":
        try:
            from render_tda_tikz import render_tikz_with_layout

            tikz_source, layout_certificate = render_tikz_with_layout(graph)
            module4_passed = True
            module4_status = {
                "renderer_status": "rendered_pending_user_review",
                "tikz_source_fingerprint": _content_fingerprint(tikz_source),
                "layout_certificate": layout_certificate,
            }
            execution_events.append(
                "module4_graph_rendering_layout_and_readback"
            )
        except Exception as error:
            module4_passed = False
            failure_certificate: Dict[str, object] = {
                "schema": "su3-module4-renderer-failure",
                "graph_fingerprint": str(
                    graph_authority.get("graph_fingerprint", "")
                ),
                "exception_type": type(error).__name__,
                "message": str(error),
            }
            failure_certificate["fingerprint"] = _content_fingerprint(
                failure_certificate
            )
            module4_status = {
                "renderer_status": "needs_rule_update",
                "tikz_source_fingerprint": None,
                "layout_certificate": failure_certificate,
            }
            execution_events.append("module4_graph_rendering_failed")
    else:
        module4_passed = True
        module4_status = {
            "renderer_status": "not_requested",
            "layout_certificate": None,
        }
    module5_cases, module5_parallel = _build_module5_cases(
        graph,
        sector_inputs,
        graph_authority=graph_authority,
        jobs=jobs,
        parallel_work_dir=parallel_work_dir,
    )
    parallel_execution["module5"] = module5_parallel
    execution_events.append("module5_graph_tensor_rank")
    module3_inventory = _module3_source_irrep_inventory(
        graph, sector_inputs, module5_cases
    )
    execution_events.append("module3_source_irrep_inventory_finalization")
    module5_by_label = {_case_label(case): case for case in module5_cases}
    module2_by_label = {_case_label(case): case for case in module2_cases}
    cases, module6_parallel = _build_module6_cases(
        graph,
        sector_inputs,
        module2_cases,
        module5_cases,
        jobs=jobs,
        parallel_work_dir=parallel_work_dir,
    )
    parallel_execution["module6"] = module6_parallel
    for case in cases:
        case["module2_prerequisite"] = case["label"]
        case["module5_prerequisite"] = case["label"]
        case["prerequisites_completed_before_comparison"] = bool(
            case["label"] in module2_by_label
            and case["label"] in module5_by_label
            and module2_by_label[case["label"]].get("status") == "complete"
            and module5_by_label[case["label"]].get("status") == "complete"
        )
    execution_events.append("module6_ira_tda_comparison")
    expected_sector_labels = {
        _sector_input_label(record, sector) for record, sector in sector_inputs
    }
    module3_labels = {str(item.get("label")) for item in module3_inventory}
    projection_index = execution_events.index(
        "hamiltonian_projection_and_reconstruction"
    )
    graph_index = execution_events.index(
        "universal_graph_generation_and_source_compatibility"
    )
    automatic: Dict[str, bool] = {
        "operator_compilation_complete": graph["completeness_certificate"]["status"] == "complete",
        "all_operator_sources_projected": projector_report["status"] == "complete",
        "all_projector_reconstructions_exact": projector_report["all_exact_reconstructions_pass"] is True,
        "all_projector_irrep_dimensions_match_raw_tensor": projector_report[
            "all_irrep_dimension_checks_pass"
        ]
        is True,
        "projection_completed_before_graph_generation": projection_index
        < graph_index,
        "single_external_normalization_shared_by_ira_and_tda": (
            external_normalization_shared
            and graph.get("normalization_audit", {}).get("external_particles")
            == "shared_module0_authority"
        ),
        "module2_covers_every_source_irrep": len(module2_cases)
        == len(sector_inputs)
        and all(case.get("status") == "complete" for case in module2_cases),
        "module2_is_topology_independent": all(
            case.get("topology_loaded") is False for case in module2_cases
        ),
        "module2_substitutes_physical_projected_sources_after_basis": all(
            case.get("physical_source_substitution_complete") is True
            and case.get("physical_hamiltonian_source", {}).get(
                "substitution_complete"
            )
            is True
            and case.get("physical_source_resolved_amplitude")
            == case.get("minimal_amplitude")
            for case in module2_cases
        ),
        "module5_covers_every_source_irrep": len(module5_cases)
        == len(sector_inputs)
        and all(case.get("status") == "complete" for case in module5_cases),
        "module5_does_not_load_ira_basis": all(
            case.get("ira_basis_loaded") is False for case in module5_cases
        ),
        "module3_covers_every_source_irrep": module3_labels
        == expected_sector_labels
        and len(module3_inventory) == len(sector_inputs)
        and all(item.get("status") == "complete" for item in module3_inventory),
        "module3_panel_embeddings_are_irrep_annotated": (
            _module3_panels_are_irrep_annotated(graph, module3_inventory)
        ),
        "module3_uses_irrep_resolved_tda_activity": all(
            not item.get("invalid_visual_merges")
            and item.get("orientation_rank_resolved_before_inventory") is True
            for item in module3_inventory
        ),
        "all_emitted_sectors_have_nonzero_module1_projection": all(
            _sector_has_nonzero_projection(
                sector, projection_by_source[str(record["id"])]
            )
            for record, sector in sector_inputs
        )
        and len(physical_sector_inputs) + len(zero_projected_sector_audit)
        == len(potential_sector_inputs),
        "answer_preload_audit_passes": answer_audit["passed"] is True,
        "module4_policy_satisfied": module4_passed,
    }
    automatic.update(
        {
            "module6_covers_every_source_irrep_including_zero_tda": (
                len(cases) == len(sector_inputs)
            ),
            "all_module6_comparison_cases_pass": (
                len(cases) == len(sector_inputs)
                and all(
                    case["passed"]
                    and case.get("prerequisites_completed_before_comparison")
                    is True
                    for case in cases
                )
            ),
        }
    )
    return {
        "schema": "su3-universal-pipeline",
        "status": "pending_user_review" if all(automatic.values()) else "needs_rule_update",
        "private_stage_statuses": {
            "schema": "su3-private-stage-statuses",
            "module4": module4_status,
        },
        "operator_report": graph["hamiltonian"],
        "hamiltonian_projector_report": projector_report,
        "zero_projected_sector_audit": zero_projected_sector_audit,
        "execution_order": execution_events,
        "parallel_execution": parallel_execution,
        "graph_ast": graph,
        "graph_authority": graph_authority,
        "module3_source_irrep_inventory": module3_inventory,
        "module2_ira_cases": module2_cases,
        "module5_tda_cases": module5_cases,
        "module6_comparison_cases": cases,
        "automatic_checks": automatic,
        "no_answer_preload_audit": answer_audit,
    }


def _clear_current_run_scientific_caches() -> None:
    """Release process-derived compiler state at a current-run boundary.

    The two plan caches accelerate repeated contractions *within* one run, but
    they may contain process-specific tensor layouts and therefore must not
    become an implicit cross-run authority.  The tensor-nullspace cache is
    likewise bounded to the run even though its result is deterministic.
    Universal irrep-weight and tensor-product caches are intentionally kept:
    they contain process-independent SU(3) representation theory only.
    """

    _TERM_PLAN_CACHE.clear()
    _CANDIDATE_PLAN_CACHE.clear()
    _HAMILTONIAN_RAW_MAP_CACHE.clear()
    _tensor_nullspace_matrix.cache_clear()
    _tensor_nullspace.cache_clear()


def _run_pipeline(
    spec: Mapping[str, object],
    *,
    jobs: int = 1,
    run_kind: str = "formal",
    parallel_work_dir: Path | None = None,
    prepared_input: Mapping[str, object] | None = None,
    theory_choices: Mapping[str, object],
) -> Dict[str, object]:
    """Run Modules 0--7 with strictly current-run process-derived caches."""

    _clear_current_run_scientific_caches()
    try:
        return _run_pipeline_impl(
            spec,
            jobs=jobs,
            run_kind=run_kind,
            parallel_work_dir=parallel_work_dir,
            prepared_input=prepared_input,
            theory_choices=theory_choices,
        )
    finally:
        _clear_current_run_scientific_caches()
