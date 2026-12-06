"""Closed executable spin-response expressions shared by Modules 8, 10 and 11.

Each bilinear is integrated before the surrounding real arithmetic is evaluated.
Spin-amplitude indices refer to Module 8's body frame (overall orientation zero).
No decay-specific observable or numerical result is stored here.
"""
from __future__ import annotations

import json
import math
from collections.abc import Mapping

# Decays into four or more final-state particles keep only their SU(3) partial waves,
# bound to absolute and relative branching fractions (user decision 2026-10-26).
ANGULAR_MAX_DAUGHTERS = 3
FOUR_BODY_SCOPE = (
    "Decays into four or more final-state particles have a spin structure far richer than the "
    "finite partial-wave model can describe reliably. For them only the SU(3) partial-wave "
    "amplitudes are built and bound to absolute and relative branching fractions; no angular "
    "distribution or spin observable is constructed.")


def angular_observables_in_scope(daughter_count: int) -> bool:
    """Angular and spin observables are built only for two- and three-body decays."""
    return daughter_count <= ANGULAR_MAX_DAUGHTERS


RESPONSE_FUNCTIONALS = {
    "longitudinal_polarization": "unpolarized parent: <sigma_D . n>, normalized after integration",
    "normal_polarization": "spin-1/2 parent polarized along P perpendicular to n: <sigma_D . (P x n)>, normalized after integration",
    "in_plane_polarization": "the same polarized parent: <sigma_D . P>, normalized after integration",
    "transverse_polarization_angle": "atan2(normal_polarization, in_plane_polarization)",
}
RESPONSE_SCHEMA = {
    "named": {"functional": list(RESPONSE_FUNCTIONALS), "factor": [1, -1]},
    "general": {"functional": "expression", "factor": [1, -1], "expression": "real expression of integrated bilinears"},
    "bilinear": {"op": "bilinear", "basis": ["physical_waves", "spin_amplitude"],
                 "terms": [{"bra": "wave index, or [parent projection index, helicity row index]",
                            "ket": "same index format as bra", "weight": "scalar AST, default 1"}]},
    "arithmetic": ["rat", "pi", "imaginary_unit", "neg", "add", "mul", "div", "pow", "sqrt",
                   "conj", "real", "imag", "abs", "sin", "cos", "tan", "asin", "acos", "atan",
                   "exp", "log", "atan2", "wrap"],
    "weight_symbols": "declared masses, Jacobi momenta and internal phase-space coordinates only",
    "integration": "integrate each bilinear over the declared internal phase space in the co-rotating body frame; then normalize",
}
_UNARY = {"neg", "sqrt", "conj", "real", "imag", "abs", "sin", "cos", "tan", "asin", "acos", "atan", "exp", "log"}


def canonical_expression(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def validate_response(response, *, available=None, wave_count=None, parent_count=None, helicity_count=None, symbols=None):
    """Check the response at its declaration boundary; omitted dimensions give structural export checks."""
    if not isinstance(response, Mapping):
        raise ValueError("response_functional must be a mapping")
    general = response.get("functional") == "expression"
    if set(response) != ({"functional", "factor", "expression"} if general else {"functional", "factor"}):
        raise ValueError("response_functional has undeclared or missing fields")
    if response["factor"] not in (1, -1) or isinstance(response["factor"], bool):
        raise ValueError("response_functional.factor is 1 or -1")
    if not general:
        if response["functional"] not in (RESPONSE_FUNCTIONALS if available is None else available):
            raise ValueError("supply the applicable named response or its executable bilinear expression; none is not a mapping")
        return

    def closed(node, keys):
        if set(node) != {"op", *keys}:
            raise ValueError(f"{node.get('op')}: expected fields {sorted({'op', *keys})}")

    def index(value, count):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0 or count is not None and value >= count:
            raise ValueError("bilinear index is outside its Module 8 basis")

    def visit(node, weight=False):
        if isinstance(node, (int, float)) and not isinstance(node, bool):
            if not math.isfinite(node):
                raise ValueError("response constants must be finite")
            return
        if not isinstance(node, Mapping):
            raise ValueError("response expressions use scalar AST nodes, not formula strings")
        op = node.get("op")
        if op == "bilinear" and not weight:
            closed(node, {"basis", "terms"})
            if node["basis"] not in {"physical_waves", "spin_amplitude"} or not isinstance(node["terms"], list) or not node["terms"]:
                raise ValueError("a bilinear names a basis and nonempty sparse terms")
            for term in node["terms"]:
                if not isinstance(term, Mapping) or set(term) not in ({"bra", "ket"}, {"bra", "ket", "weight"}):
                    raise ValueError("bilinear terms contain bra, ket and an optional scalar weight")
                for side in ("bra", "ket"):
                    if node["basis"] == "physical_waves":
                        index(term[side], wave_count)
                    else:
                        if not isinstance(term[side], list) or len(term[side]) != 2:
                            raise ValueError("spin-amplitude indices are [parent projection, helicity row]")
                        index(term[side][0], parent_count)
                        index(term[side][1], helicity_count)
                visit(term.get("weight", 1), True)
            return
        if op == "symbol" and weight:
            closed(node, {"name"})
            if not isinstance(node["name"], str) or symbols is not None and node["name"] not in symbols:
                raise ValueError(f"unbound response-weight symbol {node['name']!r}")
            return
        if op == "rat":
            closed(node, {"numerator", "denominator"})
            if any(isinstance(node[key], bool) or not isinstance(node[key], int) for key in ("numerator", "denominator")) or node["denominator"] <= 0:
                raise ValueError("rat requires an integer numerator and positive integer denominator")
            return
        if op in {"pi", "imaginary_unit"}:
            closed(node, set())
            return
        if op in _UNARY:
            closed(node, {"arg"}); visit(node["arg"], weight); return
        if op in {"add", "mul"}:
            closed(node, {"args"})
            if not isinstance(node["args"], list) or not node["args"]:
                raise ValueError(f"{op} requires nonempty args")
            for item in node["args"]:
                visit(item, weight)
            return
        keys = {"div": ("numerator", "denominator"), "pow": ("base", "exponent"),
                "atan2": ("y", "x"), "wrap": ("value", "lower", "upper")}.get(op)
        if keys:
            closed(node, set(keys))
            for key in keys:
                visit(node[key], weight)
            return
        raise ValueError(f"unsupported response expression node {op!r}")

    visit(response["expression"])


def expression_symbols(node):
    if not isinstance(node, Mapping):
        return set()
    if node.get("op") == "symbol":
        return {node["name"]}
    return set().union(*(expression_symbols(x) for value in node.values()
                         for x in (value if isinstance(value, list) else [value]) if isinstance(x, Mapping)))


def replace_bilinears(expression, register):
    if not isinstance(expression, Mapping):
        return expression
    if expression["op"] == "bilinear":
        return {"op": "gram", "name": register(expression)}
    return {key: [replace_bilinears(x, register) for x in value] if isinstance(value, list)
            else replace_bilinears(value, register) if isinstance(value, Mapping) else value
            for key, value in expression.items()}


def response_label(response):
    return ("integrated bilinear expression" if response["functional"] == "expression"
            else f"{response['factor']} x {response['functional']}")
