"""Exact physical flavor projection shared by Modules 10 and 11.

Consumes the sealed Module 9 fragments and wave actions once; contains no
numerical inputs, mode-specific selection rule, or precomputed amplitude.
"""
from __future__ import annotations
from collections import defaultdict
from fractions import Fraction
import json
import math
from typing import Mapping
from module9_flavor_spin import _exact_expr
from su3_hamiltonian_scope import project_ckm_terms
from su3_particle_registry import run_external_state_transforms


def _radical(value: Mapping[str, object]) -> dict[int, Fraction]:
    """Sum c*sqrt(r) as {squarefree integer: rational coefficient}."""

    out: dict[int, Fraction] = defaultdict(Fraction)
    for term in value["terms"]:
        c = Fraction(int(term["coefficient"]["numerator"]), int(term["coefficient"]["denominator"]))
        r = Fraction(int(term["radicand"]["numerator"]), int(term["radicand"]["denominator"]))
        n = r.numerator * r.denominator
        c /= r.denominator
        k = 2
        while k * k <= n:
            while n % (k * k) == 0:
                n //= k * k
                c *= k
            k += 1
        out[n] += c
    return {key: value for key, value in out.items() if value}


def _radical_add(a: Mapping[int, Fraction], b: Mapping[int, Fraction], sign: int = 1) -> dict[int, Fraction]:
    out = defaultdict(Fraction, a)
    for key, value in b.items():
        out[key] += sign * value
    return {key: value for key, value in out.items() if value}


def _radical_mul(left, right):
    if not left or not right:
        return {}
    if len(left) == 1 and 1 in left:
        return {r: left[1] * c for r, c in right.items()}
    if len(right) == 1 and 1 in right:
        return {r: right[1] * c for r, c in left.items()}
    out = defaultdict(Fraction)
    for a, x in left.items():
        for b, y in right.items():
            common = math.gcd(a, b)
            out[a * b // (common * common)] += x * y * common
    return {radicand: coefficient for radicand, coefficient in out.items() if coefficient}


def _radical_inverse(value):
    """Exact inversion in the real multiquadratic coefficient field."""
    if len(value) == 1:
        radicand, coefficient = next(iter(value.items()))
        return {radicand: 1 / (coefficient * radicand)}
    radical = next(r for r in value if r != 1)
    prime = 2
    while radical % prime:
        prime += 1
    conjugate = {r: -c if r % prime == 0 else c for r, c in value.items()}
    norm = _radical_mul(value, conjugate)
    return _radical_mul(conjugate, _radical_inverse(norm))


def exact_column_basis(rows):
    """Exact sparse RREF over radical coefficients; return pivot columns and R."""
    rows = list(rows)
    rational = []
    for row in rows:
        roots = {r for value in row.values() for r in value}
        if len(roots) > 1 or any(len(value) != 1 for value in row.values()):
            break
        rational.append({j: next(iter(value.values())) for j, value in row.items()})
    else:
        # A common radical in a row is an invertible scalar. Most scalar-meson
        # channels take this rational path, avoiding extension-field arithmetic.
        echelon = {}
        for source in rational:
            row = dict(source)
            while row:
                pivot = min(row)
                value = row[pivot]
                if pivot not in echelon:
                    echelon[pivot] = {j: c/value for j, c in row.items()}
                    break
                for j, c in echelon[pivot].items():
                    updated = row.get(j, Fraction()) - value*c
                    if updated:
                        row[j] = updated
                    else:
                        row.pop(j, None)
        pivots = sorted(echelon)
        for pivot in reversed(pivots):
            row = echelon[pivot]
            for later in [j for j in sorted(row) if j > pivot and j in echelon]:
                value = row[later]
                for j, c in echelon[later].items():
                    updated = row.get(j, Fraction()) - value*c
                    if updated:
                        row[j] = updated
                    else:
                        row.pop(j, None)
        return pivots, [{j: {1: c} for j, c in echelon[p].items()} for p in pivots]
    echelon = {}
    for terms in rows:
        row = dict(terms)
        while row:
            pivot = min(row)
            value = row[pivot]
            if pivot not in echelon:
                inverse = _radical_inverse(value)
                echelon[pivot] = {j: _radical_mul(c, inverse) for j, c in row.items()}
                break
            for j, c in echelon[pivot].items():
                updated = _radical_add(row.get(j, {}), _radical_mul(value, c), -1)
                if updated:
                    row[j] = updated
                else:
                    row.pop(j, None)
    pivots = sorted(echelon)
    for pivot in reversed(pivots):
        row = echelon[pivot]
        for later in [j for j in sorted(row) if j > pivot and j in echelon]:
            value = row[later]
            for j, c in echelon[later].items():
                updated = _radical_add(row.get(j, {}), _radical_mul(value, c), -1)
                if updated:
                    row[j] = updated
                else:
                    row.pop(j, None)
    return pivots, [echelon[p] for p in pivots]


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _term_monomial(term: Mapping[str, object]) -> tuple[str, str]:
    factors = term["source_resolved_amplitude_term"]["factors"][1]["monomial_ast"]["factors"]
    ckm = next(str(row["expression"]) for row in factors if row["kind"] == "ckm")
    wilson = next(str(row["expression"]) for row in factors if row["kind"] == "wilson")
    return ckm, wilson


def canonical_mixing_coefficient(node, conjugate=False):
    """Separate exact signs and canonicalize commuting outgoing-state factors."""
    op = node["op"]
    if op == "integer":
        return int(node["value"]), {"op": "integer", "value": "1"}
    if op == "complex_conjugate":
        return canonical_mixing_coefficient(node["argument"], not conjugate)
    if op == "negate":
        child = node["argument"]
        sign, value = canonical_mixing_coefficient({"op": "symbol", "name": child} if isinstance(child, str) else child, conjugate)
        return -sign, value
    if op == "mul":
        sign, factors = 1, []
        for child in node["factors"]:
            child_sign, value = canonical_mixing_coefficient(child, conjugate)
            sign *= child_sign
            factors.extend(value["factors"] if value["op"] == "mul" else [] if value == {"op": "integer", "value": "1"} else [value])
        factors.sort(key=_canonical)
        return sign, ({"op": "integer", "value": "1"} if not factors else factors[0] if len(factors) == 1 else {"op": "mul", "factors": factors})
    return 1, ({"op": "complex_conjugate", "argument": node} if conjugate and op == "symbol" else node)


def assignment_mixing_coefficient(assignment, transforms):
    """The registry's outgoing coefficient of one slot-aligned basis assignment, as (sign, canonical AST).

    Rebuilt from the recorded basis and physical states with the run's own transforms, so a saved Module 10 binding
    follows the current rule."""
    from module10_documentary import _assignment_coefficient_ast  # deferred: Module 10 imports this module
    return canonical_mixing_coefficient(_assignment_coefficient_ast(
        assignment["basis_visible_component_ids"], assignment["physical_visible_component_ids"], transforms))


class ExactAmplitudeProjection:
    """One exact flavor-to-wave map using Module 9's complete coefficient actions."""

    def __init__(self, index, catalogue):
        self.catalogue = catalogue
        runtime = index["runtime_context"]
        self.geometries = runtime["flavor_lift_authority"]["flavor_geometries"]
        self.daughter_count = len(runtime["module8_handoff"]["particle_kinematics"]["daughters"])
        self.transforms = run_external_state_transforms(
            [str(row["registry_key"]) for row in runtime["module8_handoff"]["particle_identity_authority"]["daughters"]])
        self.wave_ids = [w["wave_id"] for w in catalogue["waves"]]
        self.ckm_approximation = catalogue.get("ckm_approximation", "full")
        self.actions = {key: [[_radical(_exact_expr(x).serialize()) for x in row] for row in matrix]
                        for key, matrix in runtime["wave_runtime_authority"]["finite_action_matrices"].items()}
        self.wave_mixing = any(value for matrix in self.actions.values()
                               for i, row in enumerate(matrix) for j, value in enumerate(row) if i != j)
        self.projections, self.addends = {}, {}
        for channel_id, authority in runtime["channel_amplitude_authorities"].items():
            self.projections[channel_id] = {row["projection_term_id"]: row
                                            for row in authority["external_state_projection_terms"]}
            self.addends[channel_id] = {
                str(row["wave_action_id"]): row
                for row in runtime["physical_channels"][channel_id]["permutation_addends"]}
        self.fragments = {}
        self.external_actions = {}
        self.projected_fragments = {}

    def wave_classes(self):
        if self.wave_mixing:
            return [[wave] for wave in self.catalogue["waves"]]
        classes = {}
        for i, wave in enumerate(self.catalogue["waves"]):
            signature = (tuple(tuple(sorted(self.actions[key][i][i].items())) for key in sorted(self.actions)),
                         tuple(base for base, wid in self.catalogue['lookup'] if wid == wave['wave_id']))
            classes.setdefault(signature, []).append(wave)
        return list(classes.values())

    def _fragment(self, channel_id, projection_term_id):
        key = (channel_id, projection_term_id)
        if key in self.fragments:
            return self.fragments[key]
        projection = self.projections[channel_id][projection_term_id]
        addend = self.addends[channel_id][str(projection["slot_action_id"])]
        action = self.actions[addend["wave_action_id"]]
        terms = self.geometries[addend["flavor_geometry_id"]]["terms"]
        sign = int(projection["statistics_sign"])
        out = {wave: defaultdict(dict) for wave in self.wave_ids}
        for term in terms:
            base = str(term["reduced_coefficient_id"])
            if base not in self.catalogue["flavor_lookup"]:
                continue
            # The user's CKM approximation acts on the sealed full-CKM monomials (lambda_b=0 drops lambda_b).
            for factor, ckm in project_ckm_terms(_term_monomial(term)[0], self.ckm_approximation):
                coefficient = {r: c * factor for r, c in _radical(term["exact_flavor_coefficient"]).items()}
                for target, target_wave in enumerate(self.wave_ids):
                    for source, source_wave in enumerate(self.wave_ids):
                        if not action[target][source]:
                            continue
                        parameter = self.catalogue["lookup"].get((base, source_wave))
                        if parameter is None:
                            continue
                        row = out[target_wave][ckm]
                        row[parameter] = _radical_add(row.get(parameter, {}),
                                                      _radical_mul(coefficient, action[target][source]), sign)
        self.fragments[key] = {w: {c: {p: v for p, v in row.items() if v}
                                  for c, row in by_ckm.items() if any(row.values())}
                               for w, by_ckm in out.items()}
        return self.fragments[key]

    def symbolic(self, channel_id, wave_id, projection_term_id=None):
        out = defaultdict(dict)
        for term_id in self.projections[channel_id]:
            if projection_term_id is not None and term_id != projection_term_id:
                continue
            for ckm, row in self._fragment(channel_id, term_id)[wave_id].items():
                for parameter, coefficient in row.items():
                    out[ckm][parameter] = _radical_add(out[ckm].get(parameter, {}), coefficient)
        return {ckm: {p: v for p, v in row.items() if v} for ckm, row in out.items() if any(row.values())}

    def external_matrix(self, transport):
        if transport["kind"] == "identity":
            return [[{1: Fraction(int(i == j))} if i == j else {} for j in range(len(self.wave_ids))]
                    for i in range(len(self.wave_ids))]
        transport_key = _canonical(transport)
        if transport_key not in self.external_actions:
            action = [[{} for _ in self.wave_ids] for _ in self.wave_ids]
            divisor = int(transport["source_stabilizer_order"])
            for term in transport["terms"]:
                source = self.actions[term["slot_action_id"]]
                for i, row in enumerate(source):
                    for j, coefficient in enumerate(row):
                        action[i][j] = _radical_add(action[i][j], coefficient,
                                                  Fraction(int(term["statistics_sign"]), divisor))
            self.external_actions[transport_key] = action
        return self.external_actions[transport_key]

    def projected(self, channel_id, projection_term_id, transport):
        fragment = self._fragment(channel_id, projection_term_id)
        if transport["kind"] == "identity":
            return fragment
        transport_key = _canonical(transport)
        key = (channel_id, projection_term_id, transport_key)
        if key in self.projected_fragments:
            return self.projected_fragments[key]
        self.external_matrix(transport)
        action = self.external_actions[transport_key]
        out = {wave: defaultdict(dict) for wave in self.wave_ids}
        for i, target in enumerate(self.wave_ids):
            for j, source in enumerate(self.wave_ids):
                if not action[i][j]:
                    continue
                for ckm, parameters in fragment[source].items():
                    for parameter, coefficient in parameters.items():
                        row = out[target][ckm]
                        row[parameter] = _radical_add(row.get(parameter, {}), _radical_mul(action[i][j], coefficient))
        self.projected_fragments[key] = {wave: {ckm: {p: v for p, v in row.items() if v}
                                               for ckm, row in by_ckm.items() if any(row.values())}
                                        for wave, by_ckm in out.items()}
        return self.projected_fragments[key]

    @classmethod
    def all_built(cls, index):
        authority = index["runtime_context"]["flavor_lift_authority"]
        bases = sorted({str(term["reduced_coefficient_id"])
                        for geometry in authority["flavor_geometries"].values()
                        for term in geometry["terms"]})
        waves = [{"wave_id": wave} for wave in authority["finite_wave_ids"]]
        lookup = {(base, wave["wave_id"]): i * len(bases) + j
                  for i, wave in enumerate(waves) for j, base in enumerate(bases)
                  if wave["wave_id"] in authority["global_parameter_basis"]["independent_wave_support"].get(base, [])}
        return cls(index, {"waves": waves, "lookup": lookup,
                           "flavor_lookup": dict.fromkeys(bases)})

    def physical_symbolic(self, binding):
        """Combine the physical amplitude before substituting CKM or mixing values."""
        grouped = {wave: {} for wave in self.wave_ids}
        coefficients = {}
        for assignment in binding["basis_assignments"]:
            sign, coefficient = assignment_mixing_coefficient(assignment, self.transforms)
            mixing_id = _canonical(coefficient)
            coefficients[mixing_id] = coefficient
            fragment = self.projected(assignment["module9_channel_id"], assignment["projection_term_id"],
                                      assignment["physical_slot_transport"])
            for wave, by_ckm in fragment.items():
                for ckm, parameters in by_ckm.items():
                    for parameter, value in parameters.items():
                        key = (mixing_id, ckm, parameter)
                        grouped[wave][key] = _radical_add(grouped[wave].get(key, {}), value, sign)
        return ({wave: {key: value for key, value in terms.items() if value}
                 for wave, terms in grouped.items()}, coefficients)

    def is_identically_zero(self, binding):
        grouped, _ = self.physical_symbolic(binding)
        return not any(grouped.values())
