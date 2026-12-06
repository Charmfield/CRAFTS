"""Module 11: numerical theory binding of the Module 10 preferred values.

Module 11 substitutes the current-run numerical inputs (masses, parent lives,
CKM, nonet and neutral-kaon mixing) into the sealed Module 9 amplitudes and the
Module 10 symbolic bindings.  Every preferred experimental value becomes an
explicit function of the SU(3) reduced amplitudes alone; the module also builds
the flavor-amplitude tables.  It reruns no earlier module.
"""

from __future__ import annotations

import cmath
import itertools
from collections import Counter, defaultdict
from fractions import Fraction
import json
import math
import re
from typing import Mapping, Sequence

import numpy as np

from module10_source_identity import COMPONENT_LATEX
from su3_amplitude_projection import (
    ExactAmplitudeProjection, _canonical, _radical, _radical_add, _radical_inverse, _radical_mul, _term_monomial,
    assignment_mixing_coefficient, exact_column_basis,
)
from module9_flavor_spin import _exact_expr
from su3_hamiltonian_scope import SCOPE_OPTIONS, scope_options
from module11_spin_response import evaluate_response
from spin_observable_response import FOUR_BODY_SCOPE, angular_observables_in_scope
from su3_particle_registry import PHYSICAL_EXTERNAL_STATE_TRANSFORMS, run_external_state_transforms

CENSUS_SCHEMA = "su3-module11-parameter-census"
MAP_SCHEMA = "su3-module11-observable-map"
TABLES_SCHEMA = "su3-module11-amplitude-tables"
BREAKING_OPTIONS = ("none", "first_order")
_FAMILY_ORDER = ("current_current", "qcd_penguin", "electroweak_penguin")
_IRREP_ORDER = ("bar6", "15", "3_A", "3_S", "3_P", "3_EW")
_IRREP_TEX = {"bar6": r"\overline{\mathbf 6}", "15": r"\mathbf{15}", "3_A": r"\mathbf 3_A",
              "3_S": r"\mathbf 3_S", "3_P": r"\mathbf 3_P", "3_EW": r"\mathbf 3_{\rm EW}"}
_WAVE_LETTERS = "SPDFGHIK"
# hbar from the exact SI definitions of h and e, in GeV s.
HBAR_GEV_S = 6.62607015e-34 / (2.0 * math.pi) / 1.602176634e-19 * 1e-9
# Wolfenstein order of |V_ij|; it only labels table columns.
_CKM_LAMBDA_POWER = {"ud": 0, "us": 1, "ub": 3, "cd": 1, "cs": 0, "cb": 2, "td": 3, "ts": 2, "tb": 0}
_CHARM_CLASS = {0: "Cabibbo-favored", 1: "Singly Cabibbo-suppressed", 2: "Doubly Cabibbo-suppressed"}
_SELECTION_STATEMENTS = {
    "inner_jacobi_s_wave": (
        "Finite multibody approximation: exchangeable final-state slots are coupled first, then the other "
        "mesons, and all of them are kept in mutual relative S-wave; only their coupling with the "
        "last daughter carries orbital angular momentum, every allowed value kept (that link is S-wave "
        "too when the last daughter has an identical partner). The wave basis is finite and the reduced "
        "amplitudes are constant over phase space. This is a chosen dynamical model, not a complete "
        "multibody partial-wave expansion. The same effective model approximates all selected experimental "
        "scopes (inclusive, nonresonant and specified resonance exclusions); it contains no resonance subtraction."),
}
_SELECTION_STATEMENTS_TEX = {
    "inner_jacobi_s_wave": (
        r"Finite multibody approximation: exchangeable final-state slots are coupled first, then the other "
        r"mesons, and all of them are kept in mutual relative $S$-wave; only their coupling with the last "
        r"daughter carries orbital angular momentum $L$, every allowed value kept (that link is $S$-wave too "
        r"when the last daughter has an identical partner). The wave basis is finite and the reduced amplitudes "
        r"are constant over phase space. This is a chosen dynamical model, not a complete multibody partial-wave "
        r"expansion. The same effective model approximates all selected experimental scopes (inclusive, "
        r"nonresonant and specified resonance exclusions); it contains no resonance subtraction."),
}


class Module11Error(ValueError):
    """Typed Module 11 failure."""

    def __init__(self, code: str, message: str, **details: object) -> None:
        super().__init__(message)
        self.code = code
        self.details = details


# ---------------------------------------------------------------- registry
def _local(component_id: object) -> str:
    return str(component_id).removeprefix("component:")


def component_tex(component_id: object) -> str:
    local = _local(component_id)
    return COMPONENT_LATEX.get(local, local.replace("_", r"\_"))


def _transform_of_basis(component_id: str, transforms) -> str | None:
    for transform_id, transform in transforms.items():
        if any(row["component_id"] == component_id for row in transform["basis_states"]):
            return transform_id
    return None


# ---------------------------------------------------------------- exact radicals


def _radical_float(value: Mapping[int, Fraction]) -> float:
    return float(sum(float(c) * math.sqrt(n) for n, c in value.items()))


def _radical_tex(value: Mapping[int, Fraction], symbol: str) -> str:
    """One signed term c*symbol with an exact radical coefficient."""

    parts = []
    for index, (n, c) in enumerate(sorted(value.items())):
        sign = "-" if c < 0 else ("+" if index else "")
        c = abs(c)
        root = "" if n == 1 else rf"\sqrt{{{n}}}"
        num = c.numerator
        numerator = (root if num == 1 and root else f"{num}{root}") if (num != 1 or root) else ""
        if c.denominator == 1:
            body = numerator
        else:
            body = rf"\frac{{{numerator or '1'}}}{{{c.denominator}}}"
        parts.append(f"{sign}{body}")
    if len(parts) == 1:
        return parts[0] + symbol
    joined = "".join(parts)
    return rf"\left({joined}\right){symbol}"


# ---------------------------------------------------------------- CKM
_CKM_ELEMENT = re.compile(r"^V_([uct])([dsb])(\^\*)?$")
_CKM_LAMBDA = re.compile(r"^lambda_([dsb])\^\(c\)(\^\*)?$")


def ckm_factors(expression: str) -> tuple[int, tuple[tuple[str, str, bool], ...]]:
    """Parse a Module 1 CKM monomial into (sign, ((up, down, conjugated), ...))."""

    sign, factors = 1, []
    for token in str(expression).split():
        while token.startswith("-"):
            sign, token = -sign, token[1:]
        if not token:
            continue
        if match := _CKM_ELEMENT.match(token):
            factors.append((match[1], match[2], bool(match[3])))
        elif match := _CKM_LAMBDA.match(token):
            # decaying-c convention: lambda_q^(c) = V_cq^* V_uq
            factors += [("c", match[1], not bool(match[2])), ("u", match[1], bool(match[2]))]
        else:
            raise Module11Error("needs_rule_update", f"unsupported CKM monomial token {token!r}")
    return sign, tuple(factors)


def ckm_tex(expression: str) -> str:
    if expression.startswith('lambda_sd^(c)'):
        return r'\lambda_{sd}^{(c)}' + ('^{*}' if expression.endswith('^*') else '')
    sign, factors = ckm_factors(expression)
    body = "".join(rf"V_{{{u}{d}}}" + (r"^{*}" if conj else "") for u, d, conj in factors)
    return ("-" if sign < 0 else "") + body


def ckm_lambda_power(expression: str) -> int:
    if expression.startswith('lambda_sd^(c)'):
        return 1
    return sum(_CKM_LAMBDA_POWER[u + d] for u, d, _ in ckm_factors(expression)[1])


def ckm_matrix(s12: float, s13: float, s23: float, delta: float) -> dict[str, complex]:
    """PDG standard parametrization; rows u,c,t and columns d,s,b."""

    c12, c13, c23 = (math.sqrt(1.0 - x * x) for x in (s12, s13, s23))
    e = cmath.exp(1j * delta)
    v = [[c12 * c13, s12 * c13, s13 / e],
         [-s12 * c23 - c12 * s23 * s13 * e, c12 * c23 - s12 * s23 * s13 * e, s23 * c13],
         [s12 * s23 - c12 * c23 * s13 * e, -c12 * s23 - s12 * c23 * s13 * e, c23 * c13]]
    return {u + d: v[i][j] for i, u in enumerate("uct") for j, d in enumerate("dsb")}


def ckm_value(expression: str, matrix: Mapping[str, complex]) -> complex:
    if expression.startswith('lambda_sd^(c)'):
        value = (matrix['cs'].conjugate()*matrix['us'] - matrix['cd'].conjugate()*matrix['ud']) / 2
        return value.conjugate() if expression.endswith('^*') else value
    sign, factors = ckm_factors(expression)
    value = complex(sign)
    for u, d, conj in factors:
        element = matrix[u + d]
        value *= element.conjugate() if conj else element
    return value


# ---------------------------------------------------------------- angular numerics
# ---------------------------------------------------------------- census
def _sector_terms(index: Mapping[str, object]):
    # The ordered flavor geometry is independent of wave and permutation multiplicities.
    geometries = index["runtime_context"]["flavor_lift_authority"]["flavor_geometries"]
    for geometry_id in sorted(geometries):
        for term in geometries[geometry_id]["terms"]:
            yield geometry_id, term


def module11_census(index: Mapping[str, object]) -> dict[str, object]:
    """Name every numerical input and theory option the sealed Module 9 index needs."""

    channels = list(index["channels"])
    handoff = index["runtime_context"]["module8_handoff"]
    if not channels:
        return {"schema": CENSUS_SCHEMA, "channel_count": 0}
    parents = sorted({_local(row["initial"][0]["canonical_component_id"]) for row in channels})
    basis = sorted({_local(row["canonical_component_id"]) for channel in channels for row in channel["final_canonical"]})
    transforms: dict[str, bool] = {}
    physical: set[str] = set()
    run_transforms = run_external_state_transforms(
        [str(row["registry_key"]) for row in handoff["particle_identity_authority"]["daughters"]])
    for component in basis:
        transform_id = _transform_of_basis(component, run_transforms)
        if transform_id is None:
            physical.add(component)
        else:
            transforms[transform_id] = True
            physical |= set(PHYSICAL_EXTERNAL_STATE_TRANSFORMS[transform_id]["physical_component_ids"])
    families, orders, ckm, wilson = set(), set(), set(), set()
    sources = {}
    for _channel, term in _sector_terms(index):
        key = term["source_sector_key"]
        families.add(str(key["operator_family"]))
        orders.add(int(key.get("breaking_order", 0)))
        c, w = _term_monomial(term)
        ckm.add(c)
        wilson.add(w)
        source_id = str(key["operator_source"])
        sources.setdefault(source_id, {"operator_source": source_id,
                                      "symbol_tex": _operator_source_tex(key),
                                      "operator_family": key["operator_family"]})
    elements = sorted({element for expression in ckm for element in (
        {"cd", "ud", "cs", "us"} if expression.startswith("lambda_sd^(c)") else
        {u + d for u, d, _ in ckm_factors(expression)[1]})})
    active = index['runtime_context']['flavor_lift_authority']['global_parameter_basis']['active_heavy']
    daughters = handoff["particle_kinematics"]["daughters"]
    selection = handoff["spin_basis"].get("wave_selection")
    scope = "" if angular_observables_in_scope(len(daughters)) else " " + FOUR_BODY_SCOPE
    return {
        "schema": CENSUS_SCHEMA,
        "mode_id": handoff["ordered_mode"]["mode_id"],
        "channel_count": len(channels),
        "parent_component_ids": parents,
        "physical_daughter_component_ids": sorted(physical),
        "mass_component_ids": parents + sorted(physical),
        "lifetime_component_ids": parents,
        "mixing_transforms": dict(sorted(transforms.items())),
        "ckm_elements": [f"V_{e}" for e in elements],
        "ckm_monomials": sorted(ckm),
        "absorbed_wilson_coefficients": sorted(wilson),
        "operator_families_built": [f for f in _FAMILY_ORDER if f in families],
        "operator_sources_built": [sources[key] for key in sorted(sources)],
        "breaking_orders_built": sorted(orders),
        "active_heavy": active,
        "amplitude_scope_options": list(scope_options(active)),
        "topology_classes_built": sorted({r['diagram_class'] for r in index['runtime_context']['flavor_lift_authority']['reduced_coefficient_origins'].values()}),
        "daughter_count": len(daughters),
        "multibody_selection": None if selection is None else {
            "rule": selection,
            "statement": _SELECTION_STATEMENTS[selection] + scope,
            "statement_tex": _SELECTION_STATEMENTS_TEX[selection] + scope,
            "wave_symbols": [row["wave_symbol"] for row in handoff["spin_basis"]["waves"]],
        },
    }


# ---------------------------------------------------------------- parameters
def _wave_letter(wave_key: Mapping[str, object]) -> str:
    orbital = int(wave_key["orbital_l"]) if wave_key["kind"] == "two_body_ls" else int(wave_key["orbital_coupling_path"][-1])
    return _WAVE_LETTERS[orbital] if orbital < len(_WAVE_LETTERS) else f"L{orbital}"


def _kept_waves(index: Mapping[str, object]) -> list[dict[str, object]]:
    """Module 8's finite waves (two-body LS, or multibody with inner Jacobi links in S-wave)."""

    rows = index["runtime_context"]["module8_handoff"]["spin_basis"]["waves"]
    letters = [_wave_letter(row["wave_key"]) for row in rows]
    # Waves sharing L are told apart by their channel spin, ^{2S+1}L, and then by position.
    spectroscopic = [letter if letters.count(letter) == 1 else f"{{}}^{{{_channel_spin_twice(row['wave_key']) + 1}}}{letter}"
                     for row, letter in zip(rows, letters)]
    return [{"wave_id": row["wave_id"], "wave_key": row["wave_key"], "wave_symbol": row["wave_symbol"],
             "letter": label if spectroscopic.count(label) == 1 else f"{label}_{{{position + 1}}}"}
            for position, (row, label) in enumerate(zip(rows, spectroscopic))]


def _channel_spin_twice(wave_key: Mapping[str, object]) -> int:
    if wave_key["kind"] == "two_body_ls":
        return int(wave_key["coupled_spin_twice"])
    return int(wave_key["spin_coupling_path_twice"][-1])


def _sector_sort_key(key: Mapping[str, object], basis_label: str) -> tuple:
    namespace = str(key["coefficient_namespace"])
    return (
        _FAMILY_ORDER.index(str(key["operator_family"])),
        int(re.search(r"(\d+)", namespace.replace("Oplus", "").replace("Ominus", "")).group(1))
        if re.search(r"\d", namespace) else 0,
        0 if namespace.startswith("Ominus") else 1,
        _IRREP_ORDER.index(str(key["hamiltonian_irrep"])) if key["hamiltonian_irrep"] in _IRREP_ORDER else 99,
        int(key.get("breaking_order", 0)),
        int(re.search(r"K_\{(\d+)\}", basis_label).group(1)),
    )


def wilson_tex(expression: str) -> str:
    match = re.fullmatch(r"C_([+-])\^\((\d+)\)\(mu\)", str(expression).strip())
    return rf"C_{{{match[1]}}}^{{({match[2]})}}(\mu)" if match else str(expression)


def _operator_source_tex(key: Mapping[str, object]) -> str:
    namespace = str(key["coefficient_namespace"])
    sign = "-" if namespace.startswith("Ominus") else "+"
    digits = re.match(r"O(?:minus|plus)(\d+)", namespace).group(1)
    pair = (digits[0], digits[1:]) if len(digits) in (2, 3) else (digits, "")
    number = {("1", "2"): 1, ("3", "4"): 2, ("5", "6"): 3, ("7", "8"): 4, ("9", "10"): 5}.get(pair, digits)
    return rf"O_{{{sign}}}^{{({number})}}"


def build_parameter_catalogue(
    index: Mapping[str, object], *, families: Sequence[str], orders: Sequence[int],
    operator_sources: Sequence[str] | None = None,
    topology_classes: Sequence[str] | None = None,
    ckm_approximation: str = 'full',
    basis: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Wilson-absorbed SU(3) reduced amplitudes kept by the user's scope."""

    sectors: dict[str, dict[str, object]] = {}
    origins = index["runtime_context"]["flavor_lift_authority"]["reduced_coefficient_origins"]
    wave_support = index["runtime_context"]["flavor_lift_authority"]["reduced_coefficient_wave_support"]
    reductions = index["runtime_context"]["flavor_lift_authority"]["physical_parameter_reductions"]
    for _channel, term in _sector_terms(index):
        key = term["source_sector_key"]
        if key["operator_family"] not in families or int(key.get("breaking_order", 0)) not in orders:
            continue
        if operator_sources is not None and key["operator_source"] not in operator_sources:
            continue
        base = str(term.get("base_reduced_coefficient_id") or term["reduced_coefficient_id"])
        if not wave_support[base]:
            continue
        if topology_classes is not None and origins[base]["diagram_class"] not in topology_classes:
            continue
        if base not in sectors:
            label = base.rsplit(":basis:", 1)[1]
            sectors[base] = {"base_id": base, "basis_label": label, "sector_key": key,
                             "wilson": _term_monomial(term)[1]}
    ordered = sorted(sectors.values(), key=lambda row: _sector_sort_key(row["sector_key"], row["basis_label"]))
    waves = _kept_waves(index)
    flavor_rows = []
    for position, row in enumerate(ordered, start=1):
        key = row["sector_key"]
        flavor_rows.append({
            "flavor_index": position,
            "symbol_tex": f"a_{{{position}}}",
            "module9_base_reduced_coefficient_id": row["base_id"],
            "operator_family": key["operator_family"],
            "operator_source": key["operator_source"],
            "operator_source_tex": _operator_source_tex(key),
            "hamiltonian_irrep": key["hamiltonian_irrep"],
            "hamiltonian_irrep_tex": _IRREP_TEX.get(str(key["hamiltonian_irrep"]), str(key["hamiltonian_irrep"])),
            "multiplicity_embedding": key.get("multiplicity_embedding"),
            "basis_label": row["basis_label"],
            "breaking_order": int(key.get("breaking_order", 0)),
            "absorbed_wilson": row["wilson"],
            "absorbed_wilson_tex": wilson_tex(row["wilson"]),
            "topology_origin": origins[row["base_id"]],
        })
    parameters = []
    daughter_count = len(index["runtime_context"]["module8_handoff"]["particle_kinematics"]["daughters"])
    for wave_position, wave in enumerate(waves):
        key = wave["wave_key"]
        barrier_degree = key["orbital_l"] if key["kind"] == "two_body_ls" else sum(key["orbital_ells"])
        for flavor in flavor_rows:
            if wave["wave_id"] not in wave_support[flavor["module9_base_reduced_coefficient_id"]]:
                continue
            base = flavor["module9_base_reduced_coefficient_id"]
            sector_id = base.split(":sector:", 1)[1].split(":basis:", 1)[0]
            reduction = reductions[sector_id]
            selected_pair = next(i for i, pair in enumerate(reduction["independent_pairs"])
                                 if pair["basis_label"] == flavor["basis_label"] and pair["wave_id"] == wave["wave_id"])
            source_combination = []
            for term in reduction["source_to_physical_parameters"][selected_pair]:
                original = reduction["ordered_pairs"][term["ordered_pair"]]
                if topology_classes is not None and original["diagram_class"] not in topology_classes:
                    continue
                source_combination.append({"ordered_basis_label": original["basis_label"],
                                           "wave_id": original["wave_id"], "coefficient": term["coefficient"]})
            parameters.append({
                "index": len(parameters),
                "symbol_tex": f"a_{{{flavor['flavor_index']}}}^{{{wave['letter']}}}",
                "flavor_index": flavor["flavor_index"],
                "wave_id": wave["wave_id"],
                "wave_letter": wave["letter"],
                "module9_base_reduced_coefficient_id": flavor["module9_base_reduced_coefficient_id"],
                "mass_dimension": 3 - daughter_count - barrier_degree,
                "source_basis_combination": source_combination,
                "basis_reduction_stage": "immediately_after_KPW",
            })
    return _select_independent_parameters(index, flavor_rows, waves, parameters, ckm_approximation, basis)


def _select_independent_parameters(index, flavors, waves, candidates, ckm_approximation, basis=None):
    """The chosen option's exact quotient of the sealed superset (Module 7's basis when none is given)."""
    basis = basis or index['runtime_context']['flavor_lift_authority']['global_parameter_basis']
    columns = {(c['base_id'], c['wave_id']): j for j, c in enumerate(basis['columns'])}
    selected = {columns[p['module9_base_reduced_coefficient_id'], p['wave_id']]: p['index']
                for p in candidates}
    def unpack(value):
        return {c['radicand']: Fraction(c['numerator'], c['denominator']) for c in value}
    def pack(value):
        return [{'radicand': r, 'numerator': c.numerator, 'denominator': c.denominator}
                for r, c in sorted(value.items())]
    rows = [{selected[t['column']]: unpack(t['coefficient']) for t in row}
            for row in basis['source_to_independent']]
    pivots, reduction = [selected[j] for j in basis['pivots']], rows
    source_flavors = {p['flavor_index']: p for p in flavors}
    kept_bases = {candidates[j]['module9_base_reduced_coefficient_id'] for j in pivots}
    flavor_rows = [dict(row) for row in flavors if row['module9_base_reduced_coefficient_id'] in kept_bases]
    flavor_lookup = {}
    for i, row in enumerate(flavor_rows, 1):
        row['flavor_index'], row['symbol_tex'] = i, f'a_{{{i}}}'
        flavor_lookup[row['module9_base_reduced_coefficient_id']] = row
    parameters = []
    contributors = defaultdict(dict)
    for i, (pivot, row) in enumerate(zip(pivots, reduction, strict=True)):
        representative = candidates[pivot]
        flavor = flavor_lookup[representative['module9_base_reduced_coefficient_id']]
        combined = {}
        for j, weight in row.items():
            source = candidates[j]
            source_flavor = source_flavors[source['flavor_index']]
            contributor_key = (source_flavor['operator_source'], source_flavor['hamiltonian_irrep'], source_flavor['breaking_order'],
                               source_flavor['topology_origin']['diagram_class'])
            contributors[flavor['flavor_index']][contributor_key] = source_flavor
            prefix = source['module9_base_reduced_coefficient_id'].rsplit(':basis:', 1)[0]
            for term in source['source_basis_combination']:
                key = (prefix + ':basis:' + term['ordered_basis_label'], term['wave_id'])
                combined[key] = _radical_add(combined.get(key, {}), _radical_mul(weight, unpack(term['coefficient'])))
        parameters.append({**representative, 'index': i, 'flavor_index': flavor['flavor_index'],
            'symbol_tex': f"a_{{{flavor['flavor_index']}}}^{{{representative['wave_letter']}}}",
            'source_basis_combination': [
                {'module9_base_reduced_coefficient_id': base, 'wave_id': wave, 'coefficient': pack(value)}
                for (base, wave), value in sorted(combined.items()) if value]})
    for row in flavor_rows:
        sources = list(contributors[row['flavor_index']].values())
        row['representative_operator_source'] = row['operator_source']
        row['contributing_operator_sources'] = list(dict.fromkeys(s['operator_source'] for s in sources))
        row['operator_source'] = ' + '.join(row['contributing_operator_sources'])
        row['contributing_operator_families'] = list(dict.fromkeys(s['operator_family'] for s in sources))
        row['operator_family'] = ' + '.join(row['contributing_operator_families'])
        row['contributing_breaking_orders'] = sorted({s['breaking_order'] for s in sources})
        row['breaking_order_display'] = ', '.join(map(str, row['contributing_breaking_orders']))
        row['contributing_topology_classes'] = list(dict.fromkeys(s['topology_origin']['diagram_class'] for s in sources))
        for field in ('operator_source_tex', 'absorbed_wilson_tex'):
            row[field] = ', '.join(dict.fromkeys(s[field] for s in sources))
        irreps = list(dict.fromkeys(s['hamiltonian_irrep'] for s in sources))
        if len(irreps) > 1 and all(r.startswith('3') for r in irreps):
            row['hamiltonian_irrep'], row['hamiltonian_irrep_tex'] = '3', r'\mathbf 3'
    inventory = list({(r['operator_source'], r['hamiltonian_irrep'], r['topology_origin']['diagram_class']):
                      {'operator_source': r['operator_source'], 'operator_family': r['operator_family'],
                       'hamiltonian_irrep': r['hamiltonian_irrep'], 'topology_class': r['topology_origin']['diagram_class']}
                      for group in contributors.values() for r in group.values()}.values())
    return {'flavor_parameters': flavor_rows, 'waves': waves, 'parameters': parameters,
            'lookup': {(p['module9_base_reduced_coefficient_id'], p['wave_id']): p['index'] for p in parameters},
            'flavor_lookup': flavor_lookup, 'retained_contributions': inventory,
            'ckm_approximation': ckm_approximation}


# ---------------------------------------------------------------- flavor amplitudes


def prepare_theory(index, census, choices):
    """The user's option: its exact independent basis, sealed wave kernels and complete slot actions."""
    from su3_hamiltonian_scope import option_basis

    scope = choices["amplitude_scope"]
    tree_only = scope in ('tree_level', 'tree_level_lambda_b_zero')
    families = ["current_current"] if tree_only else list(census["operator_families_built"])
    sources = choices.get("operator_sources") if scope == "custom" else None
    orders = [0] if choices["su3_breaking"] == "none" else [0, 1]
    topology_classes = ["tree"] if tree_only else choices.get('topology_classes') if scope == 'custom' else None
    ckm_approximation = ('lambda_b_zero' if scope == 'tree_level_lambda_b_zero' else
                         choices.get('ckm_approximation', 'full') if scope == 'custom' else 'full')
    basis = option_basis(index["runtime_context"]["flavor_lift_authority"]["global_parameter_basis"], choices)
    catalogue = build_parameter_catalogue(index, families=families, orders=orders, operator_sources=sources,
                                          topology_classes=topology_classes, ckm_approximation=ckm_approximation,
                                          basis=basis)
    handoff = index["runtime_context"]["module8_handoff"]
    records = {row["wave_id"]: row for row in handoff["spin_basis"]["waves"]}
    flavor = FlavorAmplitudes(index, catalogue)
    return {"catalogue": catalogue, "records": records, "flavor": flavor,
            "scope": {"amplitude_scope": scope, "resolved_scope": scope,
                      "su3_breaking": choices["su3_breaking"], "parameter_type": choices["parameter_type"],
                      "operator_sources": sources,
                      "operator_families": families, "breaking_orders": orders,
                      "topology_classes": topology_classes, "ckm_approximation": ckm_approximation}}


class FlavorAmplitudes(ExactAmplitudeProjection):
    """Numerical CKM/mixing substitution into the shared exact projection."""

    def numeric(self, channel_id, projection_term_id, matrix, *, physical_slot_transport=None):
        fragment = (self._fragment(channel_id, projection_term_id) if physical_slot_transport is None else
                    self.projected(channel_id, projection_term_id, physical_slot_transport))
        ckm_values = {ckm: ckm_value(ckm, matrix) for rows in fragment.values() for ckm in rows}
        output = {}
        for wave_id, rows in fragment.items():
            row = defaultdict(complex)
            for ckm, parameters in rows.items():
                for parameter, coefficient in parameters.items():
                    row[parameter] += _radical_float(coefficient) * ckm_values[ckm]
            output[wave_id] = dict(row)
        return output

    def physical_numeric(self, binding, matrix, mixing_values):
        grouped, coefficients = self.physical_symbolic(binding)
        factors = {}
        output = {wave: defaultdict(complex) for wave in self.wave_ids}
        for wave, terms in grouped.items():
            for (mixing_id, ckm, parameter), coefficient in terms.items():
                if not coefficient:
                    continue
                key = (mixing_id, ckm)
                if key not in factors:
                    factors[key] = mixing_value(coefficients[mixing_id], mixing_values) * ckm_value(ckm, matrix)
                output[wave][parameter] += factors[key] * _radical_float(coefficient)
        return output


# ---------------------------------------------------------------- mixing


def mixing_value(node: Mapping[str, object], values: Mapping[str, complex]) -> complex:
    op = node["op"]
    if op == "integer":
        return complex(int(node["value"]))
    if op == "complex_conjugate":
        return mixing_value(node["argument"], values).conjugate()
    if op == "reciprocal":
        return 1 / mixing_value(node["argument"], values)
    if op == "mul":
        result = complex(1)
        for factor in node["factors"]:
            result *= mixing_value(factor, values)
        return result
    if op == "negate":
        argument = node["argument"]
        return -(values[argument] if isinstance(argument, str) else mixing_value(argument, values))
    if op in {"cos", "sin"}:
        argument = node["argument"]
        angle = values[argument] if isinstance(argument, str) else mixing_value(argument, values)
        return complex((math.cos if op == "cos" else math.sin)(angle.real))
    if op == "symbol":
        return complex(values[node["name"]])
    raise Module11Error("needs_rule_update", f"unsupported mixing coefficient op {op!r}")


def mixing_tex(node: Mapping[str, object], conjugate: bool = False) -> str:
    """Display one outgoing-state coefficient; conjugation marks the complex symbols."""

    op = node["op"]
    star = "^{*}" if conjugate else ""
    if op == "integer":
        return str(node["value"])
    if op == "complex_conjugate":
        return mixing_tex(node["argument"], not conjugate)
    if op == "reciprocal":
        return r"\frac{1}{" + mixing_tex(node["argument"], conjugate).replace(r"\,", "") + "}"
    if op == "mul":
        return r"\,".join(mixing_tex(factor, conjugate) for factor in node["factors"])
    if op == "negate":
        argument = node["argument"]
        return "-" + (_starred(_mixing_symbol_tex(argument), star) if isinstance(argument, str) else mixing_tex(argument, conjugate))
    if op in {"cos", "sin"}:  # real angles: conjugation is trivial
        return rf"\{op}{_mixing_symbol_tex(node['argument'])}"
    if op == "symbol":
        return _starred(_mixing_symbol_tex(node["name"]), star)
    return op


def _starred(symbol_tex: str, star: str) -> str:
    # A symbol that already carries a superscript, such as U^{(q)}_{f_0(1370),3}, is braced before ^{*}.
    return "{" + symbol_tex + "}" + star if star and "^" in symbol_tex else symbol_tex + star


def _mixing_symbol_tex(name: str) -> str:
    if name.startswith(("U_q_", "U_t_")):  # U_q_1370_n: the f0(1370) coefficient of the n (or 3) slot
        _, structure, mass, slot = name.split("_")
        return rf"U^{{({structure})}}_{{f_0({mass}),{slot}}}"
    return {"theta_P": r"\theta_P", "theta_V": r"\theta_V", "theta_S": r"\theta_S", "phi_S": r"\phi_S",
            "p_K": "p_K", "q_K": "q_K"}.get(name, name)


def neutral_kaon_pq(epsilon_abs: float, epsilon_phase: float) -> tuple[complex, complex]:
    """K_S = p K0 + q K0bar with the skill's meson-matrix CP phase CP|K0> = -|K0bar>."""

    epsilon = epsilon_abs * cmath.exp(1j * epsilon_phase)
    norm = math.sqrt(2.0 * (1.0 + epsilon_abs ** 2))
    return (1.0 + epsilon) / norm, -(1.0 - epsilon) / norm


# ---------------------------------------------------------------- kinematics and Gram matrices
# Module 8's response functionals (module8_spin_kinematics.RESPONSE_FUNCTIONALS) as Gram forms.
_FUNCTIONAL_GRAMS = {
    "longitudinal_polarization": {"kind": "gram_ratio", "numerator_gram": "alpha", "denominator_gram": "rate"},
    "normal_polarization": {"kind": "gram_ratio", "numerator_gram": "beta", "denominator_gram": "rate_pol"},
    "in_plane_polarization": {"kind": "gram_ratio", "numerator_gram": "gamma", "denominator_gram": "rate_pol"},
    "transverse_polarization_angle": {"kind": "gram_phase", "sine_gram": "beta", "cosine_gram": "gamma"},
}


def _module8_definition(measurement) -> Mapping[str, object] | None:
    expression = (measurement.get("symbolic_lhs_binding") or {}).get("observable_expression") or {}
    return expression.get("definition")


# ---------------------------------------------------------------- the observable map
def _exact_value(measurement: Mapping[str, object]) -> dict[str, object]:
    exact = measurement["exact_value"]
    keys = ("relation", "central_decimal", "interval_lower_decimal", "interval_upper_decimal",
            "lower_boundary", "upper_boundary", "confidence_level_decimal", "uncertainty_components", "unit_literal")
    return {key: exact.get(key) for key in keys}


def _target_tex(channel: Mapping[str, object]) -> str:
    identity = channel["canonical_query_identity"]
    return (component_tex(identity["parent_component_id"]) + r"\to "
            + r"\,".join(component_tex(c) for c in identity["ordered_visible_component_ids"]))


def _mixing_values(values) -> dict[str, complex]:
    mixing: dict[str, complex] = {}
    if "theta_P" in values:
        mixing["theta_P"] = complex(math.radians(values["theta_P"]))
    if "theta_V" in values:
        mixing["theta_V"] = complex(math.radians(values["theta_V"]))
    if "epsilon_K_abs" in values:
        mixing["p_K"], mixing["q_K"] = neutral_kaon_pq(values["epsilon_K_abs"], math.radians(values["epsilon_K_phase"]))
    for name, value in values.items():  # scalar isoscalar mixing: angles in degrees, quark-glueball entries as numbers
        if name in ("theta_S", "phi_S"):
            mixing[name] = complex(math.radians(value))
        elif name.startswith(("U_q_", "U_t_")):
            mixing[name] = complex(value)
    return mixing


def _without_weak_phases(values) -> tuple[dict[str, complex], dict[str, complex]]:
    """CKM and mixing with every weak phase removed (delta = 0, epsilon_K = 0): the vanishing test's inputs."""
    matrix = ckm_matrix(values["ckm_sin_theta12"], values["ckm_sin_theta13"], values["ckm_sin_theta23"], 0.0)
    mixing = _mixing_values(values)
    if "p_K" in mixing:
        mixing["p_K"], mixing["q_K"] = neutral_kaon_pq(0.0, 0.0)
    return matrix, mixing


def _flavor_rows(vectors, wave_ids) -> list[list[list[float]]]:
    return [[[int(k), v.real, v.imag] for k, v in sorted(vectors[w].items()) if abs(v) > 0.0] for w in wave_ids]


def _target_grams(channel, values, grams):
    """The target's Gram matrices at its physical masses and whether it is open; None without parent inputs."""
    parent = _local(channel["canonical_query_identity"]["parent_component_id"])
    if f"tau:{parent}" not in values:
        return None
    binding = channel["symbolic_theory_binding"]
    slot_masses = [values[f"mass:{_local(c)}"] for c in binding["physical_slot_component_ids"]]
    stabilizer = int(binding["physical_identical_stabilizer"]["stabilizer_order"])
    return grams.target_grams(values[f"mass:{parent}"], slot_masses, stabilizer)


def _vanishing(theories, targets, parameter_count, parameter_type) -> list[bool]:
    """Which angular theory expressions vanish for every parameter of the option, weak phases neglected.

    ``targets`` hold the weak-phase-free flavor vectors. Each expression is a ratio, phase or expression of
    Hermitian forms of the parameters, so it vanishes identically exactly when it vanishes at generic points:
    three seeded random points of the option's real or complex parameter space decide it. A closed channel
    has no normalized response and does not vanish.
    """
    tested = [i for i, theory in enumerate(theories) if targets[theory["target"]]["kinematically_open"]]
    zero = [False] * len(theories)
    if not tested:
        return zero
    compiled = CompiledObservableMap({"parameter_count": parameter_count, "hbar_GeV_s": HBAR_GEV_S,
                                      "targets": targets, "observables": [{"theory": theories[i]} for i in tested]})
    rng = np.random.default_rng(20261104)
    vanishes = np.ones(len(tested), bool)
    with np.errstate(divide="ignore", invalid="ignore"):
        for _ in range(3):
            x = rng.normal(size=parameter_count) + (1j * rng.normal(size=parameter_count)
                                                    if parameter_type == "complex" else 0.0)
            vanishes &= np.abs(compiled(x)) <= 1e-12
    for i, value in zip(tested, vanishes):
        zero[i] = bool(value)
    return zero


def _selected_units(selection_view, choices):
    selections = choices.get("experimental_selections", {})
    for channel in selection_view["channels"]:
        for unit in channel["units"]:
            if unit["status"] == "selected":
                groups = [("selected", list(unit["measurement_ids"]))]
            elif unit["status"] == "only_limits_or_ranges":
                groups = [("limit", [mid]) for mid in unit["measurement_ids"]]
            else:
                option = selections.get(unit["unit_id"])
                if option is None:
                    raise Module11Error("contract_validation_blocker", f"{unit['unit_id']} still needs the user's experimental selection")
                groups = [("user_selected", list(unit["candidate_groups"][int(option)-1]["measurement_ids"]))]
            for kind, ids in groups:
                yield channel, unit, kind, ids


def build_observable_map(
    *,
    index: Mapping[str, object],
    result: Mapping[str, object],
    selection_view: Mapping[str, object],
    inputs: Mapping[str, object],
    choices: Mapping[str, object],
    census: Mapping[str, object],
    grams,
    prepared_theory=None,
    module8_definitions=(),
) -> dict[str, object]:
    """Bind every preferred Module 10 value to an explicit function of the SU(3) parameters.

    A value whose observable vanishes for every parameter of the chosen option, weak phases neglected, is no
    preferred value: it is listed as excluded and not bound. ``predictions`` binds, for every physical channel
    of the mode, its absolute branching fraction and each sealed Module 8 definition that is not an angle of
    others and does not vanish in every channel, for Module 12's predicted values. ``grams`` is the
    GramBuilder of every sealed Module 8 definition.
    """

    prepared = prepared_theory if prepared_theory is not None else prepare_theory(index, census, choices)
    catalogue, flavor = prepared["catalogue"], prepared["flavor"]
    values = inputs["values"]
    matrix = ckm_matrix(values["ckm_sin_theta12"], values["ckm_sin_theta13"], values["ckm_sin_theta23"], values["ckm_delta"])
    mixing_values = _mixing_values(values)
    free_matrix, free_mixing = _without_weak_phases(values)
    measurements = {str(m["measurement_id"]): m for m in result["measurements"]}
    channel_by_target = {str(c["experimental_target_id"]): c for c in result["channels"]}

    def operands(ids):
        binding = measurements[ids[0]]["symbolic_lhs_binding"]
        targets = [str(binding["numerator"]["bound_experimental_target_id"])]
        if binding.get("denominator"):
            targets.append(str(binding["denominator"]["bound_experimental_target_id"]))
        return targets

    # Module 10 is the superset result; values on channels that vanish in the chosen option are set aside.
    zero = {target for target, channel in channel_by_target.items()
            if flavor.is_identically_zero(channel["symbolic_theory_binding"])}
    # A parent without a mean life (strong or electromagnetic decay) has no branching fraction to bind.
    no_lifetime = {target for target, channel in channel_by_target.items()
                   if _local(channel["canonical_query_identity"]["parent_component_id"])
                   in set(inputs.get("parents_without_lifetime", ()))}
    selected, set_aside, excluded, without_lifetime = [], [], [], []
    for row in _selected_units(selection_view, choices):
        if set(operands(row[3])) & no_lifetime:
            without_lifetime.append(row)
        else:
            (selected if not set(operands(row[3])) & zero else set_aside).append(row)
    # The prediction columns: every sealed Module 8 definition except an angle of others (a phase such as Delta).
    prediction_definitions = [d for d in module8_definitions if not _is_angle_definition(d)]
    n_params = len(catalogue["parameters"])
    wave_ids = [w["wave_id"] for w in catalogue["waves"]]

    # One target per physical channel of the mode: the bound values and the predictions both index them.
    # ``free_targets`` carry the same channels without weak phases, only for the vanishing test.
    targets_out, free_targets = [], []
    target_position: dict[str, int] = {}
    for channel in result["channels"]:
        identity = channel["canonical_query_identity"]
        parent = _local(identity["parent_component_id"])
        kinematics = _target_grams(channel, values, grams)
        if kinematics is None:
            continue  # a parent without a mean life has no mass or lifetime input: nothing to bind or predict
        gram_values, open_ = kinematics
        binding = channel["symbolic_theory_binding"]
        vectors = flavor.physical_numeric(binding, matrix, mixing_values)
        target_grams = {kind: {"re": g.real.tolist(), "im": g.imag.tolist()} for kind, g in gram_values.items()}
        target_position[str(channel["experimental_target_id"])] = len(targets_out)
        targets_out.append({
            "experimental_target_id": channel["experimental_target_id"],
            "channel_record_id": channel["channel_record_id"],
            "channel_tex": _target_tex(channel),
            "parent_component_id": parent,
            "daughter_component_ids": [_local(c) for c in identity["ordered_visible_component_ids"]],
            "kinematically_open": open_,
            "stabilizer_order": int(binding["physical_identical_stabilizer"]["stabilizer_order"]),
            "lifetime_s": values[f"tau:{parent}"],
            "flavor_vectors": _flavor_rows(vectors, wave_ids),
            "grams": target_grams,
        })
        free_targets.append({"kinematically_open": open_, "lifetime_s": 1.0, "grams": target_grams,
                             "flavor_vectors": _flavor_rows(flavor.physical_numeric(binding, free_matrix, free_mixing),
                                                            wave_ids)})

    # A value whose observable vanishes in the chosen option (weak phases neglected) is no preferred value.
    theories = [_theory_expression(measurements[ids[0]], target_position, grams) for _c, _u, _k, ids in selected]
    angular = [i for i, (_c, _u, _k, ids) in enumerate(selected)
               if measurements[ids[0]]["observable_family"] == "angular_distribution_parameter"]
    vanishing = _vanishing([theories[i] for i in angular], free_targets, n_params, choices["parameter_type"])
    dropped = {i for i, zero_value in zip(angular, vanishing) if zero_value}
    excluded = [row for i, row in enumerate(selected) if i in dropped]
    kept = [(row, theories[i]) for i, row in enumerate(selected) if i not in dropped]

    channel_by_record = {str(c["channel_record_id"]): c for c in result["channels"]}
    observables = []
    for (channel_row, unit, kind, ids), theory in kept:
        measurement = measurements[ids[0]]
        entry = {
            "observable_id": f"module11-observable:{len(observables) + 1}",
            "unit_id": unit["unit_id"],
            "status": kind,
            "channel_record_id": channel_row["channel_record_id"],
            "channel_tex": _target_tex(channel_by_record[channel_row["channel_record_id"]]),
            "measurement_ids": ids,
            "source_ids": list(dict.fromkeys(s for mid in ids for s in measurements[mid]["source_ids"])),
            "observable_family": measurement["observable_family"],
            "observable_form": measurement["observable_form"],
            "observable_component": measurement["observable_component"],
            "dynamical_scope": measurement["dynamical_content"],
            "numerator_signature": measurement.get("numerator_signature"),
            "denominator_signature": measurement.get("denominator_signature"),
            "experimental_value": _exact_value(measurement),
            "theory": theory,
        }
        observables.append(entry)

    # Predictions: every physical channel of the mode, in Module 10's channel order. An angular column that
    # vanishes in every channel of the chosen option (weak phases neglected) is not predicted; a vanishing
    # value in a kept column is the exact model zero.
    computed = [str(c["experimental_target_id"]) for c in result["channels"]
                if str(c["experimental_target_id"]) in target_position and str(c["experimental_target_id"]) not in zero
                and targets_out[target_position[str(c["experimental_target_id"])]]["kinematically_open"]]
    angular_cells = [(definition, target) for definition in prediction_definitions for target in computed]
    zero_cells = {(str(d["definition_id"]), t) for (d, t), zero_value in zip(angular_cells, _vanishing(
        [_definition_theory(d, target_position[t], grams) for d, t in angular_cells], free_targets, n_params,
        choices["parameter_type"])) if zero_value}
    columns = [{"key": "branching_fraction", "symbol_tex": r"\mathcal B"}] + [
        {"key": str(d["definition_id"]), "symbol_tex": d["symbol_tex"], "module8_definition_id": str(d["definition_id"])}
        for d in prediction_definitions if any((str(d["definition_id"]), t) not in zero_cells for t in computed)]
    definitions = {str(d["definition_id"]): d for d in prediction_definitions}
    prediction_rows, prediction_observables = [], []
    for channel in result["channels"]:
        target_id = str(channel["experimental_target_id"])
        position = target_position.get(target_id)
        vanishes = target_id in zero
        cells = []
        for column in columns:
            if vanishes or position is None:
                cells.append(None)
                continue
            if (column["key"], target_id) in zero_cells:
                cells.append("vanishes")
                continue
            theory = ({"kind": "branching_fraction", "target": position} if column["key"] == "branching_fraction"
                      else _definition_theory(definitions[column["key"]], position, grams))
            cells.append(len(prediction_observables))
            prediction_observables.append({"column": column["key"], "theory": theory,
                                           "experimental_value": {"relation": "prediction"}})
        prediction_rows.append({"channel_record_id": channel["channel_record_id"], "channel_tex": _target_tex(channel),
                                "parent_component_id": _local(channel["canonical_query_identity"]["parent_component_id"]),
                                "status": "no_parent_lifetime" if position is None else
                                          "zero_in_chosen_option" if vanishes else "computed",
                                "cells": cells})
    predictions = {"columns": columns, "rows": prediction_rows, "observables": prediction_observables}

    return {
        "schema": MAP_SCHEMA,
        "mode_id": census["mode_id"],
        "choices": prepared["scope"],
        "mapping_status": "complete",
        "fit_ready": True,
        "coverage": {"selected_values": len(observables) + len(set_aside), "mapped": len(observables),
                     "zero_in_chosen_option": len(set_aside), "unsupported": 0,
                     "parent_without_lifetime": len(without_lifetime)},
        "values_without_parent_lifetime": [
            {"unit_id": unit["unit_id"], "channel_record_id": channel_row["channel_record_id"], "measurement_ids": ids,
             "reason": "the parent has no mean life: it decays strongly or electromagnetically"}
            for channel_row, unit, _kind, ids in without_lifetime],
        "set_aside_values": [{"unit_id": unit["unit_id"], "channel_record_id": channel_row["channel_record_id"],
                              "measurement_ids": ids, "reason": "an operand channel vanishes in the chosen option"}
                             for channel_row, unit, _kind, ids in set_aside],
        "excluded_values": [{"unit_id": unit["unit_id"], "channel_record_id": channel_row["channel_record_id"],
                             "measurement_ids": ids,
                             "reason": "the observable vanishes in the chosen option, weak phases neglected"}
                            for channel_row, unit, _kind, ids in excluded],
        "inputs": inputs,
        "hbar_GeV_s": HBAR_GEV_S,
        "waves": catalogue["waves"],
        "flavor_parameters": catalogue["flavor_parameters"],
        "parameters": catalogue["parameters"],
        "retained_contributions": catalogue["retained_contributions"],
        "parameter_convention": {
            "kind": f"independent {choices['parameter_type']} physical-amplitude combinations from the post-KPW quotient",
            "parameter_type": choices["parameter_type"],
            "real_parameter_count": (2 * n_params - 1 if choices["parameter_type"] == "complex" else n_params),
            "wilson_coefficients": "absorbed: each C_pm^(n)(mu) multiplies only its own namespace",
            "weak_normalization": "common weak prefactors, including G_F/sqrt(2), are absorbed into the fitted amplitude coefficients; no additional factor is applied to the rate",
            "global_phase": ("unobservable; fix one phase when fitting" if choices["parameter_type"] == "complex"
                             else "real parameters: no relative strong phases; the overall sign is unobservable"),
            "identifiability": "a unique forward map does not imply uniquely fitted parameters",
            "breaking": "first-order amplitude, full squared amplitude including |A^(1)|^2"
                        if choices["su3_breaking"] == "first_order" else "no spurion amplitudes; physical masses retained",
            "multibody": None if census.get("multibody_selection") is None else
            census["multibody_selection"]["statement"],
        },
        "parameter_count": n_params,
        "targets": targets_out,
        "observables": observables,
        "unsupported_observables": [],
        "predictions": predictions,
    }


def _theory_expression(measurement, target_position, grams) -> dict[str, object]:
    binding = measurement["symbolic_lhs_binding"]
    numerator = binding["numerator"]["bound_experimental_target_id"]
    family, form = measurement["observable_family"], measurement["observable_form"]
    component = (measurement["observable_component"] or "").strip()
    if family == "branching_fraction":
        if form == "relative_branching_fraction":
            denominator = binding["denominator"]["bound_experimental_target_id"]
            return {"kind": "branching_fraction_ratio", "numerator_target": target_position[numerator],
                    "denominator_target": target_position[denominator]}
        return {"kind": "branching_fraction", "target": target_position[numerator]}
    if family == "angular_distribution_parameter":
        # Module 10 carries main's sealed Module 8 definition; it names the construction response it equals.
        definition = _module8_definition(measurement)
        if definition is None:
            raise Module11Error("contract_validation_blocker", "the value lacks its sealed Module 8 definition")
        return _definition_theory(definition, target_position[numerator], grams)
    raise Module11Error("needs_rule_update",
                        f"no Module 11 evaluation rule for {family}/{form}/{component or '-'}")


def _definition_theory(definition, target: int, grams) -> dict[str, object]:
    """The theory expression of one sealed Module 8 definition on one target."""
    response = definition["response_functional"]
    if response["functional"] == "expression":
        return {"kind": "response_expression", "target": target,
                "expression": grams.expressions[definition["definition_id"]],
                "factor": response["factor"], "module8_definition_id": str(definition["definition_id"])}
    if not grams.available[response["functional"]]:
        raise Module11Error("physics_blocker", f"{response['functional']} needs the observed spin-1/2 "
                            "daughter coupled last (its direction is then known)")
    return {**_FUNCTIONAL_GRAMS[response["functional"]], "target": target,
            "factor": response["factor"], "module8_definition_id": str(definition["definition_id"])}


def _is_angle_definition(definition) -> bool:
    """An angle of other responses (atan2, e.g. Delta) rather than a normalized response of its own."""
    response = definition["response_functional"]
    if response["functional"] == "transverse_polarization_angle":
        return True
    if response["functional"] != "expression":
        return False
    node = response["expression"]
    while isinstance(node, Mapping) and node.get("op") in {"wrap", "neg"}:
        node = node["value"] if node["op"] == "wrap" else node["arg"]
    return isinstance(node, Mapping) and node.get("op") == "atan2"


# ---------------------------------------------------------------- option comparison
def topology_support(structural_cases, panels) -> dict[str, object]:
    """Every nonzero post-KPW topology of each Module 7 case.

    A panel is nonzero in a case when one of its surviving orientation columns, written in the minimal
    basis through Module 7's exact null-space relations, is not identically zero. The report shows every
    such diagram; ranks are taken in the sealed physical parameter space by ``_option_topologies``.
    """
    names = {panel["name"]: str(panel.get("display_name") or panel["name"]) for panel in panels}
    classes = {panel["name"]: panel["features"]["diagram_class"] for panel in panels}
    rows = []
    for case in structural_cases:
        tda = case["tda"]
        basis = [column["basis_label"] for column in tda["minimal_basis"]]
        vectors = {label: {label: "1"} for label in basis}
        for relation in tda["nullspace_relations"]:
            free = [term for term in relation if term["column"] not in basis]
            if len(free) != 1:
                continue
            scale = -Fraction(free[0]["coefficient"])
            vectors[free[0]["column"]] = {term["column"]: str(Fraction(term["coefficient"]) / scale)
                                          for term in relation if term is not free[0]}
        columns = defaultdict(list)
        for column in tda["complete_amplitude"]:
            vector = vectors[column["basis_label"]]
            if any(Fraction(value) for value in vector.values()):
                columns[column["graph_panel_id"]].append(vector)
        rows.append({
            "case_id": case["case_id"], "hamiltonian_sector": case["hamiltonian_sector"],
            "breaking_order": int(case.get("breaking_order", 0)),
            "sources": [{"operator_source": row["operator_source"], "operator_family": row["operator_family"]}
                        for row in case["source_realizations"]],
            "panels": sorted(columns),
            "kpw_removed_panels": sorted({row["graph_panel_id"] for row in case["local_graph_audit"]["removed_panels"]}),
        })
    return {"panel_names": names, "panel_classes": classes, "cases": rows}


def _option_topologies(support, option, global_basis, flavor_parameters):
    """The option's nonzero topologies, the ones without a parameter, and each SU(3)-limit sector's rank.

    Ranks and parameters are counted in the sealed physical parameter space (after the joint
    flavor-wave exchange projection), the space of the option's flavor parameters a_1, a_2, ...
    """
    from su3_hamiltonian_scope import _option_rows, retains_source

    classes = support["panel_classes"]
    columns = global_basis["columns"]
    kept_columns, _, rows = _option_rows(global_basis, option)
    nonzero, sectors = set(), []
    for case in support["cases"]:
        if option["su3_breaking"] == "none" and case["breaking_order"]:
            continue
        def kept(panel):
            return any(retains_source(option, source, {"diagram_class": classes[panel]}) for source in case["sources"])
        panels = [panel for panel in case["panels"] if kept(panel)]
        nonzero |= set(panels)
        if panels and not case["breaking_order"]:
            sources = [s["operator_source"] for s in case["sources"]]
            sector = case["hamiltonian_sector"]
            own = {j for j in kept_columns
                   if columns[j]["sector"]["operator_source"] in sources
                   and not int(columns[j]["sector"].get("breaking_order", 0))
                   and (str(columns[j]["sector"]["hamiltonian_irrep"]) == sector
                        or str(columns[j]["sector"]["hamiltonian_irrep"]).startswith("3") and sector.startswith("3"))}
            restricted = [r for r in ({j: v for j, v in row.items() if j in own} for row in rows) if r]
            pivots = exact_column_basis(restricted)[0] if restricted else []
            sectors.append({"operator_sources": sources, "hamiltonian_sector": sector, "diagrams": panels,
                            "rank": len({columns[j]["base_id"] for j in pivots}),
                            "kpw_removed": any(kept(panel) for panel in case["kpw_removed_panels"])})
    basis = {row["topology_origin"]["graph_panel_id"] for row in flavor_parameters}
    order = {"tree": 0, "penguin": 1, "self_energy": 2}
    def atlas_order(panel):
        label = support["panel_names"][panel]
        number = re.search(r"\d+", label)
        return order.get(classes[panel], 3), label.rstrip("0123456789"), int(number.group()) if number else 0
    return {"panel_ids": sorted(nonzero), "by_class": dict(sorted(Counter(classes[p] for p in nonzero).items())),
            "dependent": [support["panel_names"][p] for p in sorted(nonzero - basis, key=atlas_order)],
            "sector_ranks": sectors}


def option_comparison(index, census, chosen, result, view, topologies, inputs, grams) -> dict[str, object]:
    """Shown after the user's answer: what every option keeps, on the same superset build and Module 10 result.

    ``topologies`` is ``topology_support`` of Module 7's post-KPW cases: an option's topological diagrams are
    all its nonzero topologies, including those outside the independent basis.

    Each option is an exact projection of the sealed superset; a Module 10 unit is usable in an option
    when every operand channel is nonzero there and its observable does not vanish there (weak phases
    neglected). ``grams`` is the GramBuilder of every sealed Module 8 definition.
    """
    from su3_hamiltonian_scope import BREAKING_OPTIONS, retains_column, scope_options

    basis = index["runtime_context"]["flavor_lift_authority"]["global_parameter_basis"]
    measurements = {m["measurement_id"]: m for m in result["measurements"]}
    targets = {c["experimental_target_id"]: c for c in result["channels"]}
    numbers = inputs["values"]
    free_matrix, free_mixing = _without_weak_phases(numbers)
    kinematics = {}
    units = []
    for channel in view["channels"]:
        for unit in channel["units"]:
            measurement = measurements[unit["measurement_ids"][0]] if unit["measurement_ids"] else \
                measurements[unit["candidate_groups"][0]["measurement_ids"][0]]
            binding = measurement["symbolic_lhs_binding"]
            operands = [binding["numerator"]["bound_experimental_target_id"]]
            if binding.get("denominator"):
                operands.append(binding["denominator"]["bound_experimental_target_id"])
            angular = measurement["observable_family"] == "angular_distribution_parameter"
            if angular and operands[0] not in kinematics:
                kinematics[operands[0]] = _target_grams(targets[operands[0]], numbers, grams)
            units.append({"status": unit["status"], "operands": operands,
                          "definition": _module8_definition(measurement) if angular else None,
                          "kind": ("angular" if angular
                                   else "ratio" if measurement["observable_form"] == "relative_branching_fraction"
                                   else "absolute")})
    options = [{"amplitude_scope": scope, "su3_breaking": breaking, "parameter_type": chosen["parameter_type"]}
               for scope in scope_options(census["active_heavy"]) if scope != "custom" for breaking in BREAKING_OPTIONS]
    if chosen["amplitude_scope"] == "custom":
        options.append(dict(chosen))
    rows = []
    for option in options:
        theory = prepare_theory(index, census, option)
        kept = [column for column in basis["columns"] if retains_column(option, column)]
        diagrams = _option_topologies(topologies, option, basis, theory["catalogue"]["flavor_parameters"])
        nonzero = {target_id for target_id, channel in targets.items()
                   if not theory["flavor"].is_identically_zero(channel["symbolic_theory_binding"])}
        usable = [u for u in units if all(t in nonzero for t in u["operands"])]
        n = len(theory["catalogue"]["parameters"])
        # An angular value whose observable vanishes in this option (weak phases neglected) is not usable.
        tested = [u for u in usable if u["definition"] is not None and kinematics[u["operands"][0]] is not None]
        wave_ids = [w["wave_id"] for w in theory["catalogue"]["waves"]]
        free_targets, theories = [], []
        for u in tested:
            gram_values, open_ = kinematics[u["operands"][0]]
            vectors = theory["flavor"].physical_numeric(targets[u["operands"][0]]["symbolic_theory_binding"],
                                                        free_matrix, free_mixing)
            free_targets.append({"kinematically_open": open_, "lifetime_s": 1.0,
                                 "grams": {kind: {"re": g.real, "im": g.imag} for kind, g in gram_values.items()},
                                 "flavor_vectors": _flavor_rows(vectors, wave_ids)})
            theories.append(_definition_theory(u["definition"], len(free_targets) - 1, grams))
        vanishing = [id(u) for u, zero_value in zip(tested, _vanishing(theories, free_targets, n,
                                                                         option["parameter_type"])) if zero_value]
        usable = [u for u in usable if id(u) not in vanishing]
        values = [u for u in usable if u["status"] != "only_limits_or_ranges"]
        real = 2 * n - 1 if option["parameter_type"] == "complex" else n
        rows.append({
            "option": option,
            "chosen": all(option.get(k) == chosen.get(k) for k in ("amplitude_scope", "su3_breaking")),
            "operator_sources": len({column["sector"]["operator_source"] for column in kept}),
            "topological_diagrams": len(diagrams["panel_ids"]),
            "topological_diagrams_by_class": diagrams["by_class"],
            "topological_diagram_panel_ids": diagrams["panel_ids"],
            "dependent_topologies": diagrams["dependent"],
            "sector_ranks": diagrams["sector_ranks"],
            "independent_parameters": n, "real_parameters": real,
            "nonzero_channels": len(nonzero), "channels": len(targets),
            "usable_values": len(values), "usable_limits": len(usable) - len(values),
            "usable_by_kind": dict(sorted(Counter(u["kind"] for u in values).items())),
            "degrees_of_freedom": len(values) - real,
            "measured_but_predicted_zero": sum(1 for u in units if any(t not in nonzero for t in u["operands"]))
                                           + len(vanishing),
        })
    return {"schema": "su3-module11-option-comparison", "parameter_type": chosen["parameter_type"], "rows": rows}


# ---------------------------------------------------------------- evaluator
class CompiledObservableMap:
    """Fast evaluation of every mapped observable for one complex parameter vector."""

    def __init__(self, observable_map: Mapping[str, object]):
        if observable_map.get("blocker") or observable_map.get("unsupported_observables"):
            raise Module11Error("needs_rule_update", "repair the unresolved numerical mapping before fitting")
        n = int(observable_map["parameter_count"])
        self.map = observable_map
        self.hbar = float(observable_map["hbar_GeV_s"])
        self.vectors, self.grams, self.lives = [], [], []
        for target in observable_map["targets"]:
            matrix = np.zeros((len(target["flavor_vectors"]), n), complex)
            for w, row in enumerate(target["flavor_vectors"]):
                for k, re, im in row:
                    matrix[w, k] = re + 1j * im
            self.vectors.append(matrix)
            self.grams.append({kind: np.array(g["re"]) + 1j * np.array(g["im"]) for kind, g in target["grams"].items()})
            self.lives.append(float(target["lifetime_s"]))

    @staticmethod
    def _form(gram, u):
        return float(np.real(np.conj(u) @ gram @ u))

    def branching_fraction(self, target: int, x: np.ndarray) -> float:
        u = self.vectors[target] @ x
        return self.lives[target] / self.hbar * self._form(self.grams[target]["rate"], u)

    def __call__(self, parameters: Sequence[complex]) -> np.ndarray:
        x = np.asarray(parameters, complex)
        amplitudes = [matrix @ x for matrix in self.vectors]
        forms = {}

        def form(target, name):
            key = (target, name)
            if key not in forms:
                u = amplitudes[target]
                forms[key] = np.conj(u) @ self.grams[target][name] @ u
            return forms[key]

        def branching(target):
            return self.lives[target] / self.hbar * float(np.real(form(target, "rate")))

        out = []
        for observable in self.map["observables"]:
            theory = observable["theory"]
            kind = theory["kind"]
            if kind == "branching_fraction":
                value = branching(theory["target"])
            elif kind == "branching_fraction_ratio":
                value = np.divide(branching(theory["numerator_target"]), branching(theory["denominator_target"]))
            elif kind == "response_expression":
                value = theory["factor"] * evaluate_response(theory["expression"], lambda name: form(theory["target"], name))
                value = float(np.real_if_close(value))
            elif kind == "gram_ratio":
                value = theory["factor"] * np.divide(np.real(form(theory["target"], theory["numerator_gram"])),
                                                    np.real(form(theory["target"], theory["denominator_gram"])))
            else:
                value = theory["factor"] * math.atan2(np.real(form(theory["target"], theory["sine_gram"])),
                                                      np.real(form(theory["target"], theory["cosine_gram"])))
            out.append(value)
        return np.asarray(out, float)


def evaluate_observable_map(observable_map: Mapping[str, object], parameters: Sequence[complex]) -> np.ndarray:
    """Theory values of every mapped observable, in map order."""

    return CompiledObservableMap(observable_map)(parameters)


# ---------------------------------------------------------------- tables
# ---------------------------------------------------------------- effective Hamiltonian
_INDEX_LETTERS = "ijklmnpqrstuvwxyz"
_EPSILONS = ("epsilon_upper", "epsilon_lower")
# bar6 is sealed as its embedding in H^{jk}_i (Module 1 projectors); the report states it once.
_EMBEDDED_HAMILTONIAN_TEX = {
    "bar6": r"\widehat H(\overline{\mathbf 6})^{jk}_i=\varepsilon^{jk\ell}H(\overline{\mathbf 6})_{i\ell}",
}
# Trace triplets sealed in the H^{jk}_i shape: H^{jk}_i = c (delta^j_i h^k + s delta^k_i h^j), h = H(3)^k.
_TRIPLET_PROJECTIONS = {"3_S": (Fraction(1, 4), 1), "3_A": (Fraction(1, 2), -1)}


def _contract_deltas(factors):
    """Eliminate Kronecker deltas; a closed delta is 3."""
    out = [{"tensor": f["tensor"], "upper": list(f["upper"]), "lower": list(f["lower"])} for f in factors]
    scalar = 1
    for delta in [f for f in out if f["tensor"] == "delta"]:
        out.remove(delta)
        upper, lower = delta["upper"][0], delta["lower"][0]
        if upper == lower:
            scalar *= 3
            continue
        for factor in out:
            factor["upper"] = [upper if label == lower else label for label in factor["upper"]]
    return scalar, out


def _project_triplet(factors, irrep):
    """A trace-triplet invariant written with its vector H(3)^k (the Module 1 reconstruction)."""
    coefficient, sign = _TRIPLET_PROJECTIONS[irrep]
    h = next(f for f in factors if f["tensor"] == "H")
    rest = [f for f in factors if f is not h]
    (j, k), (i,) = h["upper"], h["lower"]
    return [(coefficient, rest + [{"tensor": "delta", "upper": [j], "lower": [i]},
                                  {"tensor": "H", "upper": [k], "lower": []}]),
            (coefficient * sign, rest + [{"tensor": "delta", "upper": [k], "lower": [i]},
                                         {"tensor": "H", "upper": [j], "lower": []}])]


def _contraction_tex(factors, symbol):
    """One contraction in its display order, dummy indices named by first appearance."""
    names = {}
    for factor in factors:
        for label in factor["upper"] + factor["lower"]:
            names.setdefault(label, _INDEX_LETTERS[len(names)] if len(names) < len(_INDEX_LETTERS) else f"i_{{{len(names)}}}")
    pieces = []
    for factor in factors:
        upper = "".join(names[label] for label in factor["upper"])
        lower = "".join(names[label] for label in factor["lower"])
        pieces.append(symbol(factor["tensor"]) + (f"^{{{upper}}}" if upper else "") + (f"_{{{lower}}}" if lower else ""))
    return "".join(pieces)


def _canonical_contraction(factors, symbol, rank):
    """Display order (outgoing fields, H, spurion, incoming fields); equal symbols take their first order in text."""
    ordered = sorted(factors, key=lambda f: (rank(f["tensor"]), symbol(f["tensor"])))
    groups = [list(group) for _, group in itertools.groupby(ordered, key=lambda f: (rank(f["tensor"]), symbol(f["tensor"])))]
    best = None
    for arrangement in itertools.product(*(itertools.permutations(group) for group in groups)):
        chosen = [f for group in arrangement for f in group]
        text = _contraction_tex(chosen, symbol)
        if best is None or text < best[0]:
            best = (text, chosen)
    return best


def _row_reduce(vectors, keys):
    """Exact reduced row-echelon basis of the vectors over `keys`, with B = R V."""
    count = len(vectors)
    rows = [[vector.get(key, {}) for key in keys] + [{1: Fraction(1)} if j == i else {} for j in range(count)]
            for i, vector in enumerate(vectors)]
    rank = 0
    for column in range(len(keys)):
        pivot = next((i for i in range(rank, count) if rows[i][column]), None)
        if pivot is None:
            continue
        rows[rank], rows[pivot] = rows[pivot], rows[rank]
        inverse = _radical_inverse(rows[rank][column])
        rows[rank] = [_radical_mul(value, inverse) for value in rows[rank]]
        for i in range(count):
            if i != rank and rows[i][column]:
                factor = rows[i][column]
                rows[i] = [_radical_add(a, _radical_mul(factor, b), -1) for a, b in zip(rows[i], rows[rank])]
        rank += 1
    if rank != count:
        raise Module11Error("the IRA invariants of the effective Hamiltonian lost the option's rank")
    return [row[:len(keys)] for row in rows], [row[len(keys):] for row in rows]


def _linear_tex(pairs):
    """Signed sum of exact coefficient times symbol; zero is 0."""
    text = "".join((piece if piece.startswith("-") else "+" + piece)
                   for piece in (_radical_tex(value, symbol) for value, symbol in pairs if value)).lstrip("+")
    return text or "0"


def effective_hamiltonian(index, catalogue, flavor, tensor_tex) -> dict[str, object] | None:
    """The chosen option's H_eff in the IRA: one coefficient b_n per independent parameter, per wave class.

    The table parameters' columns are sealed as exact IRA combinations (Module 7 makes each equal to its TDA
    column). Their reduced row-echelon basis over the displayed invariants gives one leading invariant per b_n:
    a single invariant wherever KPW allows it, otherwise the fixed combination KPW keeps. The same reduction gives
    a_i = sum_n R_ni b_n. `tensor_tex` maps slot tensors (I:<id>, F:<id>) to {"tex", "order", "stage"}.
    """
    contractions = index["runtime_context"]["flavor_lift_authority"]["reduced_coefficient_contractions"]
    sector_keys = {}
    for _channel, term in _sector_terms(index):
        sector_keys.setdefault(str(term.get("base_reduced_coefficient_id") or term["reduced_coefficient_id"]),
                               term["source_sector_key"])
    by_wave = defaultdict(list)
    for parameter in catalogue["parameters"]:
        by_wave[parameter["wave_id"]].append(parameter)

    def written_wave(waves):
        def degree(wave):
            key = wave["wave_key"]
            return key["orbital_l"] if key["kind"] == "two_body_ls" else sum(key["orbital_ells"])
        return min(waves, key=lambda wave: (degree(wave), waves.index(wave)))
    classes = [(written_wave(waves), waves) for waves in flavor.wave_classes()]
    shown = [p for lowest, _waves in classes for p in by_wave[lowest["wave_id"]]]
    if not shown:
        return None
    sources_by_irrep = defaultdict(set)
    for parameter in shown:
        key = sector_keys[parameter["module9_base_reduced_coefficient_id"]]
        sources_by_irrep[str(key["hamiltonian_irrep"])].add(str(key["operator_source"]))
    used_irreps, spurion = {}, False

    def column(parameter):
        """The parameter's column as exact coefficients over displayed IRA invariants."""
        nonlocal spurion
        base = parameter["module9_base_reduced_coefficient_id"]
        key, record = sector_keys[base], contractions[base]
        irrep = str(key["hamiltonian_irrep"])
        raw = record["hamiltonian_ast_shape"] == {"upper": 2, "lower": 1}
        triplet = raw and irrep in _TRIPLET_PROJECTIONS
        embedded = raw and irrep in _EMBEDDED_HAMILTONIAN_TEX
        source = _operator_source_tex(key) if len(sources_by_irrep[irrep]) > 1 else ""
        h_tex = ((r"\widehat H" if embedded else "H") + f"({_IRREP_TEX.get(irrep, irrep)}"
                 + (f",{source}" if source else "") + ")")
        used_irreps[irrep] = (embedded, {"upper": 1, "lower": 0} if triplet else record["hamiltonian_ast_shape"])

        def symbol(name):
            if name == "H":
                return h_tex
            if name == "S":
                return r"\mathcal S"
            if name in _EPSILONS:
                return r"\varepsilon"
            if name == "delta":
                return r"\delta"
            entry = tensor_tex[name]
            return f"({entry['tex']}^{{\\rm T}})" if entry["stage"] == "final" else f"({entry['tex']})"

        def rank(name):
            if name in tensor_tex:
                entry = tensor_tex[name]
                return (0 if entry["stage"] == "final" else 3, entry["order"])
            return {"H": (1, 0), "S": (2, 0)}.get(name, (4, 0))

        vector, shapes = {}, {}
        for combination in record["linear_combination"]:
            scalar = _radical(_exact_expr(combination["exact_scalar"]).serialize())
            for term in combination["contraction_ast"]["terms"]:
                pieces = _project_triplet(term["factors"], irrep) if triplet else [(Fraction(1), term["factors"])]
                for weight, factors in pieces:
                    trace, factors = _contract_deltas(factors)
                    spurion = spurion or any(f["tensor"] == "S" for f in factors)
                    tex, ordered = _canonical_contraction(factors, symbol, rank)
                    value = _radical_mul(scalar, {1: Fraction(int(term["sign"])) * weight * trace})
                    vector[tex] = _radical_add(vector.get(tex, {}), value)
                    shapes[tex] = [{"tensor": f["tensor"], "symbol": symbol(f["tensor"]),
                                    "upper": f["upper"], "lower": f["lower"]} for f in ordered]
        return {tex: value for tex, value in vector.items() if value}, shapes, h_tex

    blocks = []
    for lowest, waves in classes:
        parameters = sorted(by_wave[lowest["wave_id"]], key=lambda p: p["flavor_index"])
        if not parameters:
            continue
        columns = [column(parameter) for parameter in parameters]
        keys = list(dict.fromkeys(tex for vector, _shapes, _h in columns for tex in vector))
        shapes = {tex: shape for _vector, table, _h in columns for tex, shape in table.items()}
        basis, transform = _row_reduce([vector for vector, _shapes, _h in columns], keys)
        letter = lowest["letter"]
        terms, pieces = [], []
        for n, row in enumerate(basis, start=1):
            invariants = [(value, key) for value, key in zip(row, keys) if value]
            symbol = f"b_{{{n}}}^{{{letter}}}"
            body = (rf"{symbol}\,{invariants[0][1]}" if len(invariants) == 1 and invariants[0][0] == {1: Fraction(1)}
                    else rf"{symbol}\big({_linear_tex(invariants)}\big)")
            pieces.append(body)
            terms.append({"symbol_tex": symbol, "term_tex": body,
                          "invariants": [{"tex": key, "coefficient": [[r, str(c)] for r, c in sorted(value.items())],
                                          "factors": shapes[key]} for value, key in invariants]})
        relations = []
        for i, parameter in enumerate(parameters):
            text = _linear_tex([(transform[n][i], f"b_{{{n + 1}}}") for n in range(len(parameters))])
            relations.append({"flavor_index": parameter["flavor_index"],
                              "module9_base_reduced_coefficient_id": parameter["module9_base_reduced_coefficient_id"],
                              "relation_tex": f"a_{{{parameter['flavor_index']}}}={text}",
                              "hamiltonian_tex": columns[i][2],
                              "coefficients": [[[r, str(c)] for r, c in sorted(transform[n][i].items())]
                                               for n in range(len(parameters))]})
        blocks.append({"wave_letter": letter, "class_wave_letters": [w["letter"] for w in waves],
                       "other_wave_letters": [w["letter"] for w in waves if w["wave_id"] != lowest["wave_id"]],
                       "equation_tex": rf"\mathcal H_{{\rm eff}}^{{({letter})}}=" + "+".join(pieces),
                       "terms": terms, "relations": relations})
    definitions = ["outgoing fields are transposed"] if any(e["stage"] == "final" for e in tensor_tex.values()) else []
    named = []
    for irrep, (embedded, shape) in sorted(used_irreps.items(), key=lambda item: _IRREP_ORDER.index(item[0])
                                           if item[0] in _IRREP_ORDER else 99):
        if embedded:
            named.append("$" + _EMBEDDED_HAMILTONIAN_TEX[irrep] + "$")
            continue
        letters = iter(_INDEX_LETTERS)
        lower = "".join(next(letters) for _ in range(shape["lower"]))
        upper = "".join(next(letters) for _ in range(shape["upper"]))
        named.append(f"$H({_IRREP_TEX.get(irrep, irrep)})" + (f"^{{{upper}}}" if upper else "")
                     + (f"_{{{lower}}}" if lower else "") + "$")
    return {"blocks": blocks, "definitions": definitions, "hamiltonian_parts": named, "spurion": spurion,
            "parameter_count": sum(len(block["terms"]) for block in blocks)}


def _ckm_free_tex(terms) -> str:
    """A physical channel's flavor amplitude with its CKM factor omitted.

    ``terms`` are (CKM factor, mixing factor, exact coefficient, flavor amplitude) of its flavor-table rows.
    One common CKM factor is dropped; terms with different CKM factors keep theirs, since their sum has none.
    """

    if not terms:
        return "0"
    keep_ckm = len({ckm for ckm, _mixing, _value, _text in terms}) > 1
    out = []
    for ckm, mixing, value, text in terms:
        single = "+" not in text and "-" not in text[1:]
        negative = single and text.startswith("-")
        core = text[1:] if negative else text if single else r"\bigl(" + text + r"\bigr)"
        term = _radical_tex(value, (ckm + r"\," if keep_ckm else "") + core)
        if term.startswith("-") != negative:
            out.append("-" + mixing + term.lstrip("-"))
        else:
            out.append(("+" if out else "") + mixing + term.lstrip("-"))
    return "".join(out)


def _class_join(class_texts) -> str:
    """One text when the waves form one class; otherwise each class's text under its wave letters."""

    if len(class_texts) == 1:
        return class_texts[0][1]
    return r";\ ".join("(" + ",".join(w["letter"] for w in waves) + r")\;" + text for waves, text in class_texts)


def build_amplitude_tables(index, result, census, choices, *, prepared_theory=None, tensor_tex=None) -> dict[str, object]:
    """Flavor-amplitude tables grouped by parent and CKM class."""

    prepared = prepared_theory if prepared_theory is not None else prepare_theory(index, census, choices)
    catalogue, flavor = prepared["catalogue"], prepared["flavor"]
    channels = list(index["channels"])
    classes = flavor.wave_classes()
    labelled = len(classes) > 1
    symbol = {row["index"]: (row["symbol_tex"] if flavor.wave_mixing else f"a_{{{row['flavor_index']}}}")
              for row in catalogue["parameters"]}
    def ckm_terms(amplitude):
        """[(CKM factor, flavor amplitude)] of one channel amplitude, in the tables' order."""
        out = []
        for ckm in sorted(amplitude, key=lambda c: (ckm_lambda_power(c), c)):
            terms = amplitude[ckm]
            pieces = [_radical_tex(terms[i], symbol[i]) for i in sorted(terms)]
            out.append((ckm_tex(ckm), pieces[0] + "".join(p if p.startswith("-") else "+" + p for p in pieces[1:])))
        return out

    parents: dict[str, list[dict[str, object]]] = defaultdict(list)
    for channel in channels:
        parent = _local(channel["initial"][0]["canonical_component_id"])
        daughters = [_local(row["canonical_component_id"]) for row in sorted(channel["final_canonical"], key=lambda r: r["position"])]
        structures = [(waves, flavor.symbolic(channel["channel_id"], waves[0]["wave_id"])) for waves in classes]
        tree_powers = [ckm_lambda_power(ckm) for _waves, amplitude in structures for ckm in amplitude]
        power = min(tree_powers) if tree_powers else None
        if census["active_heavy"] == "c" and power in _CHARM_CLASS:
            class_label = _CHARM_CLASS[power]
        else:
            class_label = "Zero in the chosen scope" if power is None else f"CKM order lambda^{power}"
        rows = []
        for waves, amplitude in structures:
            prefix = r"(" + ",".join(w["letter"] for w in waves) + r")\;" if labelled else ""
            rows += [{"ckm_tex": prefix + ckm, "amplitude_tex": text} for ckm, text in ckm_terms(amplitude)]
        parents[parent].append({
            "channel_id": channel["channel_id"],
            "channel_tex": component_tex(parent) + r"\to " + r"\,".join(component_tex(d) for d in daughters),
            "class_order": 99 if power is None else power,
            "class_label": class_label,
            "ckm_rows": rows,
        })
    for row in index["physical_component_census_authority"]["normalized_physical_channels"]:
        if row["classification"] != "in_source_domain_theory_zero":
            continue
        identity = row["canonical_query_identity"]
        parent = _local(identity["parent_component_id"])
        parents[parent].append({"channel_id": row["physical_channel_id"],
                                "channel_tex": _target_tex(row), "class_order": 99,
                                "class_label": "Zero in the built source domain", "ckm_rows": []})
    for rows in parents.values():
        rows.sort(key=lambda row: (row["class_order"], row["channel_id"]))
    physical = []
    by_channel = {c["channel_id"]: c for c in channels}
    slot_actions = {row["action_id"]: row["slot_permutation"] for row in index["slot_permutation_authority"]["elements"]}
    target_amplitudes = []
    for channel in result["channels"]:
        assignments = channel["symbolic_theory_binding"]["basis_assignments"]
        if all(a["coefficient_ast"] == {"op": "integer", "value": "1"}
               and a["physical_slot_transport"]["kind"] == "identity" for a in assignments):
            # An unmixed physical channel is its flavor-table row.
            basis = list(dict.fromkeys(a["module9_channel_id"] for a in assignments))
            target_amplitudes.append({"experimental_target_id": channel["experimental_target_id"], "amplitude_tex": _class_join(
                [(waves, _ckm_free_tex([(ckm, "", {1: Fraction(1)}, text) for channel_id in basis
                                        for ckm, text in ckm_terms(flavor.symbolic(channel_id, waves[0]["wave_id"]))]))
                 for waves in classes])})
            continue
        class_texts = []
        basis_ids = {_local(c) for a in assignments for c in a["basis_visible_component_ids"]}
        mixed = list(dict.fromkeys(_local(c) for a in assignments for c in a["physical_visible_component_ids"]
                                   if _local(c) not in basis_ids))
        choices_by_basis = {}
        for assignment in assignments:
            permutation = slot_actions[assignment["external_projection_term_ref"]["slot_action_id"]]
            inverse = [permutation.index(i) for i in range(len(permutation))]
            physical_choice = tuple(assignment["physical_visible_component_ids"][i] for i in inverse)
            choices_by_basis.setdefault((assignment["module9_channel_id"], physical_choice), assignment)
        for waves in classes:
            target_index = flavor.wave_ids.index(waves[0]["wave_id"])
            grouped = {}
            for (channel_id, _), assignment in choices_by_basis.items():
                sign, coefficient = assignment_mixing_coefficient(assignment, flavor.transforms)
                row = flavor.external_matrix(assignment["physical_slot_transport"])[target_index]
                for source_index, value in enumerate(row):
                    if not value:
                        continue
                    key = (channel_id, source_index if flavor.wave_mixing else -1, _canonical(coefficient))
                    grouped[key] = _radical_add(grouped.get(key, {}), value, sign)
            pieces, free = [], []
            for (channel_id, source_index, coefficient), value in sorted(grouped.items()):
                if not value:
                    continue
                source_wave = flavor.wave_ids[source_index] if source_index >= 0 else waves[0]["wave_id"]
                mixing = mixing_tex(json.loads(coefficient))
                free += [(ckm, "" if mixing == "1" else mixing + r"\,", value, text)
                         for ckm, text in ckm_terms(flavor.symbolic(channel_id, source_wave))]
                basis = by_channel[channel_id]
                basis_tex = (component_tex(basis["initial"][0]["canonical_component_id"]) + r"\to "
                             + r"\,".join(component_tex(r["canonical_component_id"])
                                           for r in sorted(basis["final_canonical"], key=lambda r: r["position"])))
                wave_label = catalogue["waves"][source_index]["letter"] if source_index >= 0 else "w"
                amplitude = rf"\mathcal A^{{{wave_label}}}({basis_tex})"
                factor = mixing_tex(json.loads(coefficient))
                term = _radical_tex(value, amplitude)
                prefix = "" if factor == "1" else factor + r"\,"
                pieces.append("-" + prefix + term[1:] if term.startswith("-") else prefix + term)
            label = r"\quad[w\in\{" + ",".join(w["letter"] for w in waves) + r"\}]"
            physical.append({"experimental_target_id": channel["experimental_target_id"],
                             "mixed_component_ids": mixed, "mixed_component_tex": [component_tex(c) for c in mixed],
                             "channel_tex": _target_tex(channel) + label,
                             "combination_tex": " + ".join(pieces).replace("+ -", "- ") or "0"})
            class_texts.append((waves, _ckm_free_tex(free)))
        target_amplitudes.append({"experimental_target_id": channel["experimental_target_id"],
                                  "amplitude_tex": _class_join(class_texts)})
    from su3_hamiltonian_scope import sector_parameter_counts
    sectors = sector_parameter_counts(index["runtime_context"]["flavor_lift_authority"]["global_parameter_basis"], choices)
    return {
        "schema": TABLES_SCHEMA,
        "scope": prepared["scope"],
        "waves": catalogue["waves"],
        "flavor_parameters": catalogue["flavor_parameters"],
        "sector_parameter_counts": [{**row, "hamiltonian_irrep_tex": _IRREP_TEX.get(row["hamiltonian_irrep"], r"\mathbf 3")}
                                    for row in sectors],
        "parents": [{"parent_component_id": p, "parent_tex": component_tex(p), "rows": rows}
                    for p, rows in sorted(parents.items())],
        "physical_states": physical,
        "target_amplitudes": target_amplitudes,
        "wave_mixing": flavor.wave_mixing,
        "multibody_selection": census.get("multibody_selection"),
        "effective_hamiltonian": (effective_hamiltonian(index, catalogue, flavor, tensor_tex)
                                  if tensor_tex is not None else None),
    }


__all__ = [
    "BREAKING_OPTIONS",
    "CompiledObservableMap",
    "HBAR_GEV_S",
    "MAP_SCHEMA",
    "Module11Error",
    "SCOPE_OPTIONS",
    "build_amplitude_tables",
    "build_observable_map",
    "build_parameter_catalogue",
    "ckm_matrix",
    "effective_hamiltonian",
    "evaluate_observable_map",
    "module11_census",
    "neutral_kaon_pq",
    "option_comparison",
    "prepare_theory",
    "topology_support",
]
