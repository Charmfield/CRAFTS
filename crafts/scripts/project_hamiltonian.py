#!/usr/bin/env python
"""Derive SU(3)_F weak-spurion projectors from operator index content."""

from __future__ import annotations

import copy
from fractions import Fraction
from hashlib import sha256
from itertools import product
import json
import re
from typing import Dict, List, Mapping, Sequence, Tuple

from su3_particle_registry import exact_mul, exact_rat, exact_sqrt
from weak_operator_compiler import fierz_produced_pair


SHORT_DISTANCE_MONOMIAL_SCHEMA = "su3-short-distance-monomial"


def _canonical_json(value: object) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def _fingerprint(value: object) -> str:
    return sha256(_canonical_json(value).encode("utf-8")).hexdigest()


LIGHT_INDEX = {"u": 0, "d": 1, "s": 2}
INDEX_FLAVOR = {value: key for key, value in LIGHT_INDEX.items()}
IRREP_DYNKIN = {
    "15": (2, 1),
    "bar15": (1, 2),
    "6": (2, 0),
    "bar6": (0, 2),
    "3": (1, 0),
    "3_s": (1, 0),
    "3_a": (1, 0),
    "3_S": (1, 0),
    "3_A": (1, 0),
    "bar3": (0, 1),
    "bar3_s": (0, 1),
    "bar3_a": (0, 1),
    "bar3_S": (0, 1),
    "bar3_A": (0, 1),
    "8": (1, 1),
    "1": (0, 0),
}


def _dimension_certificate(
    decomposition: Sequence[object], upper: int, lower: int
) -> Dict[str, object]:
    terms = []
    for raw_label in decomposition:
        label = str(raw_label)
        if label not in IRREP_DYNKIN:
            raise ValueError(f"no dimension rule for irrep {label}")
        p, q = IRREP_DYNKIN[label]
        terms.append(
            {
                "label": label,
                "dynkin": [p, q],
                "dimension": (p + 1) * (q + 1) * (p + q + 2) // 2,
            }
        )
    raw_dimension = 3 ** (upper + lower)
    dimension_sum = sum(int(item["dimension"]) for item in terms)
    return {
        "raw_tensor_dimension": raw_dimension,
        "irreducible_terms": terms,
        "irreducible_dimension_sum": dimension_sum,
        "dimension_sum_matches_raw_tensor": dimension_sum == raw_dimension,
    }


class LinearExpr:
    """Sparse exact linear combination of symbolic CKM/Wilson monomials."""

    def __init__(self, terms: Mapping[str, Fraction] | None = None):
        self.terms = {
            str(symbol): Fraction(coefficient)
            for symbol, coefficient in (terms or {}).items()
            if coefficient
        }

    @classmethod
    def symbol(cls, value: str, coefficient: Fraction = Fraction(1)) -> "LinearExpr":
        return cls({value: coefficient})

    @staticmethod
    def _coerce(value: object) -> "LinearExpr":
        if isinstance(value, LinearExpr):
            return value
        if isinstance(value, (int, Fraction)):
            return LinearExpr({"1": Fraction(value)}) if value else LinearExpr()
        return NotImplemented

    def __add__(self, other: object) -> "LinearExpr":
        right = self._coerce(other)
        if right is NotImplemented:
            return NotImplemented
        terms = dict(self.terms)
        for symbol, coefficient in right.terms.items():
            terms[symbol] = terms.get(symbol, Fraction(0)) + coefficient
        return LinearExpr(terms)

    __radd__ = __add__

    def __neg__(self) -> "LinearExpr":
        return LinearExpr({symbol: -coefficient for symbol, coefficient in self.terms.items()})

    def __sub__(self, other: object) -> "LinearExpr":
        right = self._coerce(other)
        if right is NotImplemented:
            return NotImplemented
        return self + (-right)

    def __rsub__(self, other: object) -> "LinearExpr":
        left = self._coerce(other)
        if left is NotImplemented:
            return NotImplemented
        return left + (-self)

    def __mul__(self, scalar: object) -> "LinearExpr":
        if not isinstance(scalar, (int, Fraction)):
            return NotImplemented
        coefficient = Fraction(scalar)
        return LinearExpr(
            {symbol: coefficient * value for symbol, value in self.terms.items()}
        )

    __rmul__ = __mul__

    def __truediv__(self, scalar: object) -> "LinearExpr":
        if not isinstance(scalar, (int, Fraction)) or not scalar:
            return NotImplemented
        return self * (Fraction(1) / Fraction(scalar))

    def __bool__(self) -> bool:
        return bool(self.terms)

    def __eq__(self, other: object) -> bool:
        right = self._coerce(other)
        if right is NotImplemented:
            return False
        return self.terms == right.terms

    def text(self) -> str:
        pieces = []
        for symbol, coefficient in sorted(self.terms.items()):
            if symbol == "1":
                pieces.append(_fraction_text(coefficient))
            elif coefficient == 1:
                pieces.append(symbol)
            elif coefficient == -1:
                pieces.append(f"-({symbol})")
            else:
                pieces.append(f"({_fraction_text(coefficient)})*({symbol})")
        return " + ".join(pieces).replace("+ -", "- ") if pieces else "0"


def decompose_two_upper_one_lower() -> dict:
    return {
        "input_tensor": "H_i^{jk}",
        "index_content": {"upper_fundamental": 2, "lower_antifundamental": 1},
        "tensor_product": "3 x 3 x bar3",
        "decomposition": ["15", "bar6", "3_s", "3_a"],
        "derivation": [
            "split the two upper fundamentals into symmetric 6 and antisymmetric bar3 pieces",
            "6 x bar3 = 15 + 3_s after trace removal",
            "bar3 x bar3 = bar6 + 3_a after antisymmetric projection and trace extraction",
        ],
        "projectors": {
            "symmetric": "H_S_i^{jk} = (H_i^{jk}+H_i^{kj})/2",
            "antisymmetric": "H_A_i^{jk} = (H_i^{jk}-H_i^{kj})/2",
            "15": "H(15)_i^{jk}=H_S_i^{jk}-(delta_i^j H_S_r^{rk}+delta_i^k H_S_r^{rj})/4",
            "3_s": "H(3_s)^k=H_S_r^{rk}",
            "bar6_tracefree": "Hhat(bar6)_i^{jk}=H_A_i^{jk}-(delta_i^j H(3_a)^k-delta_i^k H(3_a)^j)/2",
            "bar6": "H(bar6)_{il}=epsilon_{ljk} Hhat(bar6)_i^{jk}/2; Hhat(bar6)_i^{jk}=epsilon^{jkl}H(bar6)_{il}",
            "3_a": "H(3_a)^k=H_A_r^{rk}",
        },
        "reconstruction": "H_i^{jk}=H(15)_i^{jk}+Hhat(bar6)_i^{jk}+(delta_i^j H(3_s)^k+delta_i^k H(3_s)^j)/4+(delta_i^j H(3_a)^k-delta_i^k H(3_a)^j)/2",
        "trace_constraints": [
            "H(15)_i^{jk}=H(15)_i^{kj}",
            "sum_r H(15)_r^{jr}=sum_r H(15)_r^{rj}=0",
            "Hhat(bar6)_i^{jk}=-Hhat(bar6)_i^{kj}",
            "sum_r Hhat(bar6)_r^{jr}=sum_r Hhat(bar6)_r^{rj}=0",
            "H(bar6)_{ij}=H(bar6)_{ji}",
        ],
    }


def decompose_one_upper_one_lower() -> dict:
    return {
        "input_tensor": "H^i_j",
        "index_content": {"upper_fundamental": 1, "lower_antifundamental": 1},
        "tensor_product": "3 x bar3",
        "decomposition": ["8", "1"],
        "projectors": {
            "1": "H(1)=H^r_r",
            "8": "H(8)^i_j=H^i_j-delta^i_j H(1)/3",
        },
        "reconstruction": "H^i_j=H(8)^i_j+delta^i_j H(1)/3",
        "trace_constraints": ["H(8)^i_i=0"],
    }


def decompose_two_upper() -> dict:
    return {
        "input_tensor": "H^{ij}",
        "index_content": {"upper_fundamental": 2, "lower_antifundamental": 0},
        "tensor_product": "3 x 3",
        "decomposition": ["6", "bar3"],
        "projectors": {
            "6": "H(6)^{ij}=(H^{ij}+H^{ji})/2",
            "bar3": "H(bar3)_k=epsilon_{kij}(H^{ij}-H^{ji})/4",
        },
        "reconstruction": "H^{ij}=H(6)^{ij}+epsilon^{ijk}H(bar3)_k",
        "trace_constraints": ["H(6)^{ij}=H(6)^{ji}"],
    }


def decompose_one_upper_two_lower() -> dict:
    return {
        "input_tensor": "H^i_{jk}",
        "index_content": {"upper_fundamental": 1, "lower_antifundamental": 2},
        "tensor_product": "3 x bar3 x bar3",
        "decomposition": ["bar15", "6", "bar3_s", "bar3_a"],
        "projectors": {
            "lower_symmetric": "H_S^i_{jk}=(H^i_{jk}+H^i_{kj})/2",
            "lower_antisymmetric": "H_A^i_{jk}=(H^i_{jk}-H^i_{kj})/2",
            "bar15": "H(bar15)^i_{jk}=H_S^i_{jk}-(delta^i_j H_S^r_{rk}+delta^i_k H_S^r_{rj})/4",
            "bar3_s": "H(bar3_s)_k=H_S^r_{rk}",
            "6_tracefree": "Hhat(6)^i_{jk}=H_A^i_{jk}-(delta^i_j H(bar3_a)_k-delta^i_k H(bar3_a)_j)/2",
            "6": "H(6)^{il}=epsilon^{ljk}Hhat(6)^i_{jk}/2",
            "bar3_a": "H(bar3_a)_k=H_A^r_{rk}",
        },
        "reconstruction": "H^i_{jk}=H(bar15)^i_{jk}+Hhat(6)^i_{jk}+(delta^i_j H(bar3_s)_k+delta^i_k H(bar3_s)_j)/4+(delta^i_j H(bar3_a)_k-delta^i_k H(bar3_a)_j)/2",
        "trace_constraints": [
            "H(bar15)^i_{jk}=H(bar15)^i_{kj}",
            "sum_r H(bar15)^r_{rk}=sum_r H(bar15)^r_{kr}=0",
            "Hhat(6)^i_{jk}=-Hhat(6)^i_{kj}",
            "sum_r Hhat(6)^r_{rk}=sum_r Hhat(6)^r_{kr}=0",
            "H(6)^{ij}=H(6)^{ji}",
        ],
    }


def decompose_two_lower() -> dict:
    return {
        "input_tensor": "H_{ij}",
        "index_content": {"upper_fundamental": 0, "lower_antifundamental": 2},
        "tensor_product": "bar3 x bar3",
        "decomposition": ["bar6", "3"],
        "projectors": {
            "bar6": "H(bar6)_{ij}=(H_{ij}+H_{ji})/2",
            "3": "H(3)^k=epsilon^{kij}(H_{ij}-H_{ji})/4",
        },
        "reconstruction": "H_{ij}=H(bar6)_{ij}+epsilon_{ijk}H(3)^k",
        "trace_constraints": ["H(bar6)_{ij}=H(bar6)_{ji}"],
    }


def decompose_fundamental() -> dict:
    return {
        "input_tensor": "H^i",
        "index_content": {"upper_fundamental": 1, "lower_antifundamental": 0},
        "tensor_product": "3",
        "decomposition": ["3"],
        "projectors": {"3": "H(3)^i=H^i"},
        "reconstruction": "H^i=H(3)^i",
        "trace_constraints": [],
    }


def decompose_antifundamental() -> dict:
    return {
        "input_tensor": "H_i",
        "index_content": {"upper_fundamental": 0, "lower_antifundamental": 1},
        "tensor_product": "bar3",
        "decomposition": ["bar3"],
        "projectors": {"bar3": "H(bar3)_i=H_i"},
        "reconstruction": "H_i=H(bar3)_i",
        "trace_constraints": [],
    }


_DISPLAY_PROJECTOR_DATA: Dict[Tuple[int, int], Dict[str, object]] = {
    (2, 1): {
        "raw_tensor_latex": r"H_{i}^{jk}",
        "projectors_latex": {
            "symmetric": (
                r"S_{i}^{jk}=\frac{1}{2}\left(H_{i}^{jk}+H_{i}^{kj}\right)"
            ),
            "antisymmetric": (
                r"A_{i}^{jk}=\frac{1}{2}\left(H_{i}^{jk}-H_{i}^{kj}\right)"
            ),
            "15": (
                r"H(\mathbf{15})_{i}^{jk}=S_{i}^{jk}"
                r"-\frac{1}{4}\left(\delta_{i}^{j}S_{r}^{rk}"
                r"+\delta_{i}^{k}S_{r}^{rj}\right)"
            ),
            "3_s": r"H(\mathbf{3}_{S})^{k}=S_{r}^{rk}",
            "bar6_tracefree": (
                r"\widehat{H}(\overline{\mathbf{6}})_{i}^{jk}=A_{i}^{jk}"
                r"-\frac{1}{2}\left(\delta_{i}^{j}A_{r}^{rk}"
                r"-\delta_{i}^{k}A_{r}^{rj}\right)"
            ),
            "bar6": (
                r"H(\overline{\mathbf{6}})_{i\ell}="
                r"\frac{1}{2}\varepsilon_{\ell jk}"
                r"\widehat{H}(\overline{\mathbf{6}})_{i}^{jk},\qquad "
                r"\widehat{H}(\overline{\mathbf{6}})_{i}^{jk}="
                r"\varepsilon^{jk\ell}H(\overline{\mathbf{6}})_{i\ell}"
            ),
            "3_a": r"H(\mathbf{3}_{A})^{k}=A_{r}^{rk}",
        },
        "reconstruction_latex": (
            r"H_{i}^{jk}=H(\mathbf{15})_{i}^{jk}"
            r"+\widehat{H}(\overline{\mathbf{6}})_{i}^{jk}"
            r"+\frac{1}{4}\left(\delta_{i}^{j}H(\mathbf{3}_{S})^{k}"
            r"+\delta_{i}^{k}H(\mathbf{3}_{S})^{j}\right)"
            r"+\frac{1}{2}\left(\delta_{i}^{j}H(\mathbf{3}_{A})^{k}"
            r"-\delta_{i}^{k}H(\mathbf{3}_{A})^{j}\right)"
        ),
    },
    (1, 2): {
        "raw_tensor_latex": r"H^{i}_{jk}",
        "projectors_latex": {
            "lower_symmetric": (
                r"S^{i}_{jk}=\frac{1}{2}\left(H^{i}_{jk}+H^{i}_{kj}\right)"
            ),
            "lower_antisymmetric": (
                r"A^{i}_{jk}=\frac{1}{2}\left(H^{i}_{jk}-H^{i}_{kj}\right)"
            ),
            "bar15": (
                r"H(\overline{\mathbf{15}})^{i}_{jk}=S^{i}_{jk}"
                r"-\frac{1}{4}\left(\delta^{i}_{j}S^{r}_{rk}"
                r"+\delta^{i}_{k}S^{r}_{rj}\right)"
            ),
            "bar3_s": r"H(\overline{\mathbf{3}}_{S})_{k}=S^{r}_{rk}",
            "6_tracefree": (
                r"\widehat{H}(\mathbf{6})^{i}_{jk}=A^{i}_{jk}"
                r"-\frac{1}{2}\left(\delta^{i}_{j}A^{r}_{rk}"
                r"-\delta^{i}_{k}A^{r}_{rj}\right)"
            ),
            "6": (
                r"H(\mathbf{6})^{i\ell}=\frac{1}{2}\varepsilon^{\ell jk}"
                r"\widehat{H}(\mathbf{6})^{i}_{jk}"
            ),
            "bar3_a": r"H(\overline{\mathbf{3}}_{A})_{k}=A^{r}_{rk}",
        },
        "reconstruction_latex": (
            r"H^{i}_{jk}=H(\overline{\mathbf{15}})^{i}_{jk}"
            r"+\widehat{H}(\mathbf{6})^{i}_{jk}"
            r"+\frac{1}{4}\left(\delta^{i}_{j}H(\overline{\mathbf{3}}_{S})_{k}"
            r"+\delta^{i}_{k}H(\overline{\mathbf{3}}_{S})_{j}\right)"
            r"+\frac{1}{2}\left(\delta^{i}_{j}H(\overline{\mathbf{3}}_{A})_{k}"
            r"-\delta^{i}_{k}H(\overline{\mathbf{3}}_{A})_{j}\right)"
        ),
    },
    (1, 1): {
        "raw_tensor_latex": r"H^{i}_{j}",
        "projectors_latex": {
            "1": r"H(\mathbf{1})=H^{r}_{r}",
            "8": (
                r"H(\mathbf{8})^{i}_{j}=H^{i}_{j}"
                r"-\frac{1}{3}\delta^{i}_{j}H(\mathbf{1})"
            ),
        },
        "reconstruction_latex": (
            r"H^{i}_{j}=H(\mathbf{8})^{i}_{j}"
            r"+\frac{1}{3}\delta^{i}_{j}H(\mathbf{1})"
        ),
    },
    (2, 0): {
        "raw_tensor_latex": r"H^{ij}",
        "projectors_latex": {
            "6": (
                r"H(\mathbf{6})^{ij}=\frac{1}{2}"
                r"\left(H^{ij}+H^{ji}\right)"
            ),
            "bar3": (
                r"H(\overline{\mathbf{3}})_{k}=\frac{1}{4}"
                r"\varepsilon_{kij}\left(H^{ij}-H^{ji}\right)"
            ),
        },
        "reconstruction_latex": (
            r"H^{ij}=H(\mathbf{6})^{ij}"
            r"+\varepsilon^{ijk}H(\overline{\mathbf{3}})_{k}"
        ),
    },
    (0, 2): {
        "raw_tensor_latex": r"H_{ij}",
        "projectors_latex": {
            "bar6": (
                r"H(\overline{\mathbf{6}})_{ij}=\frac{1}{2}"
                r"\left(H_{ij}+H_{ji}\right)"
            ),
            "3": (
                r"H(\mathbf{3})^{k}=\frac{1}{4}"
                r"\varepsilon^{kij}\left(H_{ij}-H_{ji}\right)"
            ),
        },
        "reconstruction_latex": (
            r"H_{ij}=H(\overline{\mathbf{6}})_{ij}"
            r"+\varepsilon_{ijk}H(\mathbf{3})^{k}"
        ),
    },
    (1, 0): {
        "raw_tensor_latex": r"H^{i}",
        "projectors_latex": {"3": r"H(\mathbf{3})^{i}=H^{i}"},
        "reconstruction_latex": r"H^{i}=H(\mathbf{3})^{i}",
    },
    (0, 1): {
        "raw_tensor_latex": r"H_{i}",
        "projectors_latex": {
            "bar3": r"H(\overline{\mathbf{3}})_{i}=H_{i}"
        },
        "reconstruction_latex": r"H_{i}=H(\overline{\mathbf{3}})_{i}",
    },
    (0, 0): {
        "raw_tensor_latex": r"H",
        "projectors_latex": {"1": r"H(\mathbf{1})=H"},
        "reconstruction_latex": r"H=H(\mathbf{1})",
    },
}


def _normalized_irrep_label(label: object) -> str:
    return str(label).replace("_s", "_S").replace("_a", "_A")


def _irrep_latex(label: object) -> str:
    normalized = _normalized_irrep_label(label)
    if normalized not in IRREP_DYNKIN:
        raise ValueError(f"no display rule for irrep {label}")
    match = re.fullmatch(r"(bar)?([0-9]+)(?:_([SA]))?", normalized)
    if match is None:
        raise ValueError(f"invalid normalized irrep label {normalized}")
    barred, dimension, multiplicity = match.groups()
    result = rf"\mathbf{{{dimension}}}"
    if barred:
        result = rf"\overline{{{result}}}"
    if multiplicity:
        result += rf"_{{{multiplicity}}}"
    return result


def _representation_product_latex(upper: int, lower: int) -> str:
    factors = [r"\mathbf{3}"] * upper + [r"\overline{\mathbf{3}}"] * lower
    return r"\otimes".join(factors) if factors else r"\mathbf{1}"


def _generic_raw_tensor_latex(upper: int, lower: int) -> str:
    result = "H"
    if upper == 1:
        result += r"^{i}"
    elif upper > 1:
        result += rf"^{{i_{{1}}\cdots i_{{{upper}}}}}"
    if lower == 1:
        result += r"_{j}"
    elif lower > 1:
        result += rf"_{{j_{{1}}\cdots j_{{{lower}}}}}"
    return result


def _decomposition_description(upper: int, lower: int) -> Dict[str, object] | None:
    builders = {
        (2, 1): decompose_two_upper_one_lower,
        (1, 2): decompose_one_upper_two_lower,
        (1, 1): decompose_one_upper_one_lower,
        (2, 0): decompose_two_upper,
        (0, 2): decompose_two_lower,
        (1, 0): decompose_fundamental,
        (0, 1): decompose_antifundamental,
    }
    if (upper, lower) == (0, 0):
        return {
            "input_tensor": "H",
            "index_content": {
                "upper_fundamental": 0,
                "lower_antifundamental": 0,
            },
            "tensor_product": "1",
            "decomposition": ["1"],
            "projectors": {"1": "H(1)=H"},
            "reconstruction": "H=H(1)",
            "trace_constraints": [],
        }
    builder = builders.get((upper, lower))
    return builder() if builder is not None else None


def _build_display_decomposition(
    upper: int, lower: int, decomposition: Sequence[object]
) -> Dict[str, object]:
    """Normalize the implemented projector data into report-ready LaTeX."""

    shape = (upper, lower)
    definition = _decomposition_description(upper, lower)
    display_rule = _DISPLAY_PROJECTOR_DATA.get(shape)
    irreducible_sum = (
        r"\oplus".join(_irrep_latex(label) for label in decomposition)
        if decomposition
        else r"\text{No implemented irreducible decomposition}"
    )
    if definition is None or display_rule is None:
        return {
            "raw_tensor_latex": _generic_raw_tensor_latex(upper, lower),
            "representation_product_latex": _representation_product_latex(
                upper, lower
            ),
            "irreducible_sum_latex": irreducible_sum,
            "projector_equations_latex": [],
            "reconstruction_latex": r"\text{No implemented reconstruction}",
        }

    index_content = definition.get("index_content", {})
    if (
        int(index_content.get("upper_fundamental", -1)) != upper
        or int(index_content.get("lower_antifundamental", -1)) != lower
    ):
        raise ValueError(f"projector definition disagrees with raw index shape {shape}")

    expected_irreps = [
        _normalized_irrep_label(label)
        for label in definition.get("decomposition", [])
    ]
    actual_irreps = [_normalized_irrep_label(label) for label in decomposition]
    if actual_irreps != expected_irreps:
        raise ValueError(
            f"projected decomposition {actual_irreps} disagrees with "
            f"the projector definition {expected_irreps}"
        )

    projectors = definition.get("projectors", {})
    latex_by_projector = display_rule.get("projectors_latex", {})
    if not isinstance(projectors, Mapping) or not isinstance(
        latex_by_projector, Mapping
    ):
        raise ValueError(f"malformed projector display data for shape {shape}")
    if list(projectors) != list(latex_by_projector):
        raise ValueError(
            f"projector display equations are out of sync for raw index shape {shape}"
        )
    if not definition.get("reconstruction"):
        raise ValueError(f"missing reconstruction data for raw index shape {shape}")

    return {
        "raw_tensor_latex": str(display_rule["raw_tensor_latex"]),
        "representation_product_latex": _representation_product_latex(
            upper, lower
        ),
        "irreducible_sum_latex": irreducible_sum,
        "projector_equations_latex": [
            str(latex_by_projector[name]) for name in projectors
        ],
        "reconstruction_latex": str(display_rule["reconstruction_latex"]),
    }


def _levi(i: int, j: int, k: int) -> int:
    if len({i, j, k}) < 3:
        return 0
    return 1 if (i, j, k) in {(0, 1, 2), (1, 2, 0), (2, 0, 1)} else -1


def _fraction_text(value: Fraction | LinearExpr) -> str:
    if isinstance(value, LinearExpr):
        return value.text()
    return str(value.numerator) if value.denominator == 1 else f"{value.numerator}/{value.denominator}"


def _entries(tensor: Mapping[Tuple[int, ...], object]) -> List[Dict[str, object]]:
    def machine_terms(value: object) -> List[Dict[str, object]]:
        if isinstance(value, LinearExpr):
            terms = value.terms
        elif isinstance(value, (int, Fraction)):
            terms = {"1": Fraction(value)}
        else:
            raise ValueError("Hamiltonian component has no exact machine value")
        return [
            {
                "symbol": str(symbol),
                "coefficient": {
                    "numerator": coefficient.numerator,
                    "denominator": coefficient.denominator,
                },
            }
            for symbol, coefficient in sorted(terms.items())
            if coefficient
        ]

    return [
        {
            "indices": [index + 1 for index in indices],
            "value": _fraction_text(value),
            "value_terms": machine_terms(value),
        }
        for indices, value in sorted(tensor.items())
        if value
    ]


def _attach_short_distance_monomials(
    entries: Sequence[Mapping[str, object]],
    catalog: Mapping[str, object],
) -> List[Dict[str, object]]:
    """Attach the typed CKM/Wilson AST to every exact symbolic value term."""

    output: List[Dict[str, object]] = []
    for raw_entry in entries:
        entry = copy.deepcopy(dict(raw_entry))
        value_terms = entry.get("value_terms")
        if not isinstance(value_terms, list) or not value_terms:
            raise ValueError("Hamiltonian component has no exact value_terms")
        for value_term in value_terms:
            if not isinstance(value_term, dict):
                raise ValueError("Hamiltonian value term is malformed")
            symbol = str(value_term.get("symbol", "")).strip()
            monomial = catalog.get(symbol)
            if not isinstance(monomial, Mapping):
                raise ValueError(
                    "Hamiltonian value term has no typed CKM/Wilson monomial"
                )
            value_term["short_distance_monomial"] = copy.deepcopy(
                dict(monomial)
            )
        output.append(entry)
    return output


def _all_components(rank: int) -> Sequence[Tuple[int, ...]]:
    return list(product(range(3), repeat=rank))


_EWP_CHARGE_WEIGHT = {
    "u": Fraction(1),
    "c": Fraction(1),
    "t": Fraction(1),
    "d": Fraction(-1, 2),
    "s": Fraction(-1, 2),
    "b": Fraction(-1, 2),
}


def _ewp_flavor_weight(
    weight: str, assignment: Mapping[str, int]
) -> Fraction:
    """Return the complete ``(3/2)e_f`` factor for fixed or summed flavors."""

    normalized = weight.replace(" ", "")
    if normalized in {"", "1"}:
        return Fraction(1)
    match = re.fullmatch(r"\(3/2\)e_([A-Za-z][A-Za-z0-9_]*)", normalized)
    if match is None:
        raise ValueError(f"unsupported symbolic flavor weight {weight!r}")
    flavor = match.group(1)
    if flavor == "sum_light":
        loop_value = assignment.get("sum_light")
        if loop_value is None:
            raise ValueError(
                "electroweak flavor weight has no summed flavor assignment"
            )
        flavor = INDEX_FLAVOR[loop_value]
    if flavor not in _EWP_CHARGE_WEIGHT:
        raise ValueError(f"unsupported electroweak-penguin flavor {flavor!r}")
    return _EWP_CHARGE_WEIGHT[flavor]


def _substitute_flavor_token(expression: str, variable: str, flavor: str) -> str:
    """Substitute a symbolic flavor label without rewriting ordinary words.

    Accepted operator records use labels either as standalone tokens, after an
    underscore (``lambda_a``), or as the final flavor label of a CKM subscript
    (``V_cq1``).  Replacing raw characters would corrupt words such as
    ``lambda`` when the symbolic label is one letter.
    """

    escaped = re.escape(variable)
    expression = expression.replace("{" + variable + "}", flavor)
    patterns = (
        rf"(?<=_){escaped}(?=$|[^A-Za-z0-9])",
        rf"(?<=V_[A-Za-z]){escaped}(?=$|[^A-Za-z0-9])",
        rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])",
    )
    for pattern in patterns:
        expression = re.sub(pattern, flavor, expression)
    return expression


def _source_raw_tensor(
    record: Mapping[str, object], *, ckm_approximation: str = "full",
) -> Tuple[Dict[Tuple[int, ...], LinearExpr], Dict[str, object]]:
    """Construct the physical symbolic light-flavor tensor from ordered fields."""

    from su3_hamiltonian_scope import project_ckm_terms

    signature = record.get("hamiltonian_index_signature", {})
    fields = list(signature.get("upper_fields", [])) + list(
        signature.get("lower_fields", [])
    )
    flavors = [
        str(item.get("flavor", "q"))
        for item in fields
        if isinstance(item, Mapping)
    ]
    variables = sorted({flavor for flavor in flavors if flavor not in LIGHT_INDEX})
    declared_domains = record.get("flavor_domains", {})
    if not isinstance(declared_domains, Mapping):
        raise ValueError(f"{record.get('id')}: flavor_domains must be an object")
    domains: Dict[str, List[int]] = {}
    for variable in variables:
        raw_domain = declared_domains.get(variable, list(LIGHT_INDEX))
        if not isinstance(raw_domain, list) or not raw_domain:
            raise ValueError(
                f"{record.get('id')}: flavor domain for {variable} must be non-empty"
            )
        try:
            domains[variable] = [LIGHT_INDEX[str(item)] for item in raw_domain]
        except KeyError as error:
            raise ValueError(
                f"{record.get('id')}: unsupported light flavor {error.args[0]}"
            ) from error

    raw: Dict[Tuple[int, ...], LinearExpr] = {}
    short_distance_monomials: Dict[str, Dict[str, object]] = {}
    assignment_space = (
        product(*(domains[name] for name in variables)) if variables else [()]
    )
    for values in assignment_space:
        assignment = dict(zip(variables, values))
        indices = tuple(
            LIGHT_INDEX[flavor] if flavor in LIGHT_INDEX else assignment[flavor]
            for flavor in flavors
        )
        coefficient = _ewp_flavor_weight(
            str(record.get("flavor_weight", "1")), assignment
        )

        ckm = str(record.get("ckm", "")).strip()
        wilson = str(record.get("wilson", "")).strip()
        for variable, index in assignment.items():
            if variable != "sum_light":
                ckm = _substitute_flavor_token(
                    ckm, variable, INDEX_FLAVOR[index]
                )
        for ckm_weight, ckm in project_ckm_terms(ckm, ckm_approximation):
            coefficient_symbol = " ".join(item for item in (ckm, wilson) if item)
            if not coefficient_symbol:
                coefficient_symbol = str(record.get("id", "operator coefficient"))
            if not ckm or not wilson:
                raise ValueError(
                    f"{record.get('id')}: explicit symbolic CKM and Wilson factors "
                    "are required"
                )
            monomial: Dict[str, object] = {
                "schema": SHORT_DISTANCE_MONOMIAL_SCHEMA,
                "operator_source": str(record.get("id", "")),
                "operator_record_fingerprint": str(
                    record.get("record_fingerprint", "")
                ),
                "ckm": ckm,
                "wilson": wilson,
                "renormalization_scale": copy.deepcopy(
                    record.get("renormalization_scale")
                ),
                "renormalization_scheme": copy.deepcopy(
                    record.get("renormalization_scheme")
                ),
                "monomial_ast": {
                    "op": "mul",
                    "factors": [
                        {"kind": "ckm", "expression": ckm},
                        {"kind": "wilson", "expression": wilson},
                    ],
                },
                "display": coefficient_symbol,
            }
            monomial["fingerprint"] = _fingerprint(monomial)
            previous = short_distance_monomials.get(coefficient_symbol)
            if previous is not None and _canonical_json(previous) != _canonical_json(
                monomial
            ):
                raise ValueError(
                    f"{record.get('id')}: one short-distance symbol has "
                    "inconsistent typed provenance"
                )
            short_distance_monomials[coefficient_symbol] = monomial
            raw[indices] = raw.get(indices, LinearExpr()) + LinearExpr.symbol(
                coefficient_symbol, coefficient * ckm_weight
            )
    return raw, {
        "ordered_flavors": flavors,
        "summed_labels": [
            name for name in variables if name == "sum_light"
        ],
        "symbolic_transition_labels": [
            name for name in variables if name != "sum_light"
        ],
        "flavor_domains": {
            name: [INDEX_FLAVOR[index] for index in domains[name]]
            for name in variables
        },
        "flavor_weight": str(record.get("flavor_weight", "1")),
        "short_distance_monomials": short_distance_monomials,
        "ckm_approximation": ckm_approximation,
        "component_coefficients_are_physical_symbolic_weights": True,
        "projector_probe_weights_used": False,
    }


def _project_two_upper_one_lower(raw: Mapping[Tuple[int, ...], Fraction]) -> Dict[str, object]:
    half = Fraction(1, 2)
    quarter = Fraction(1, 4)
    symmetric = {}
    antisymmetric = {}
    for j, k, i in _all_components(3):
        value = raw.get((j, k, i), Fraction(0))
        swapped = raw.get((k, j, i), Fraction(0))
        symmetric[j, k, i] = half * (value + swapped)
        antisymmetric[j, k, i] = half * (value - swapped)
    trace_s = {
        k: sum((symmetric[r, k, r] for r in range(3)), Fraction(0))
        for k in range(3)
    }
    trace_a = {
        k: sum((antisymmetric[r, k, r] for r in range(3)), Fraction(0))
        for k in range(3)
    }
    h15 = {}
    hhat6 = {}
    reconstructed = {}
    for j, k, i in _all_components(3):
        ds = (trace_s[k] if i == j else 0) + (trace_s[j] if i == k else 0)
        da = (trace_a[k] if i == j else 0) - (trace_a[j] if i == k else 0)
        h15[j, k, i] = symmetric[j, k, i] - quarter * ds
        hhat6[j, k, i] = antisymmetric[j, k, i] - half * da
        reconstructed[j, k, i] = h15[j, k, i] + hhat6[j, k, i] + quarter * ds + half * da
    hbar6 = {
        (i, ell): half
        * sum(
            (_levi(ell, j, k) * hhat6[j, k, i] for j in range(3) for k in range(3)),
            Fraction(0),
        )
        for i in range(3)
        for ell in range(3)
    }
    checks = {
        "H15_upper_symmetric": all(h15[j, k, i] == h15[k, j, i] for j, k, i in _all_components(3)),
        "H15_traceless": all(sum((h15[r, k, r] for r in range(3)), Fraction(0)) == 0 for k in range(3)),
        "Hhat_bar6_upper_antisymmetric": all(hhat6[j, k, i] == -hhat6[k, j, i] for j, k, i in _all_components(3)),
        "Hhat_bar6_traceless": all(sum((hhat6[r, k, r] for r in range(3)), Fraction(0)) == 0 for k in range(3)),
        "Hbar6_lower_symmetric": all(hbar6[i, j] == hbar6[j, i] for i in range(3) for j in range(3)),
        "exact_reconstruction": all(reconstructed[key] == raw.get(key, Fraction(0)) for key in _all_components(3)),
    }
    return {
        "decomposition": ["15", "bar6", "3_S", "3_A"],
        "projected_components": {
            "H(15)_i^{jk}": _entries(h15),
            "Hhat(bar6)_i^{jk}": _entries(hhat6),
            "H(bar6)_{ij}": _entries(hbar6),
            "H(3_S)^i": _entries({(i,): value for i, value in trace_s.items()}),
            "H(3_A)^i": _entries({(i,): value for i, value in trace_a.items()}),
        },
        "checks": checks,
    }


def _project_one_upper_one_lower(raw: Mapping[Tuple[int, ...], Fraction]) -> Dict[str, object]:
    trace = sum((raw.get((r, r), Fraction(0)) for r in range(3)), Fraction(0))
    octet = {
        (j, i): raw.get((j, i), Fraction(0)) - (trace / 3 if i == j else 0)
        for j, i in _all_components(2)
    }
    reconstructed = {
        (j, i): octet[j, i] + (trace / 3 if i == j else 0)
        for j, i in _all_components(2)
    }
    return {
        "decomposition": ["8", "1"],
        "projected_components": {
            "H(8)^i_j": _entries(octet),
            "H(1)": _entries({(): trace}),
        },
        "checks": {
            "H8_traceless": sum((octet[r, r] for r in range(3)), Fraction(0)) == 0,
            "exact_reconstruction": all(reconstructed[key] == raw.get(key, Fraction(0)) for key in _all_components(2)),
        },
    }


def _project_two_upper(raw: Mapping[Tuple[int, ...], Fraction]) -> Dict[str, object]:
    symmetric = {}
    antisymmetric = {}
    for i, j in _all_components(2):
        symmetric[i, j] = Fraction(1, 2) * (
            raw.get((i, j), Fraction(0)) + raw.get((j, i), Fraction(0))
        )
        antisymmetric[i, j] = Fraction(1, 2) * (
            raw.get((i, j), Fraction(0)) - raw.get((j, i), Fraction(0))
        )
    bar3 = {
        k: Fraction(1, 2)
        * sum(
            (_levi(k, i, j) * antisymmetric[i, j] for i in range(3) for j in range(3)),
            Fraction(0),
        )
        for k in range(3)
    }
    reconstructed = {
        (i, j): symmetric[i, j]
        + sum(
            (_levi(i, j, k) * bar3[k] for k in range(3)),
            LinearExpr(),
        )
        for i, j in _all_components(2)
    }
    return {
        "decomposition": ["6", "bar3"],
        "projected_components": {
            "H(6)^{ij}": _entries(symmetric),
            "H(bar3)_i": _entries({(i,): value for i, value in bar3.items()}),
        },
        "checks": {
            "H6_upper_symmetric": all(
                symmetric[i, j] == symmetric[j, i]
                for i, j in _all_components(2)
            ),
            "exact_reconstruction": all(
                reconstructed[key] == raw.get(key, LinearExpr())
                for key in _all_components(2)
            ),
        },
    }


def _project_one_upper_two_lower(
    raw: Mapping[Tuple[int, ...], object]
) -> Dict[str, object]:
    half = Fraction(1, 2)
    quarter = Fraction(1, 4)
    symmetric = {}
    antisymmetric = {}
    for i, j, k in _all_components(3):
        value = raw.get((i, j, k), LinearExpr())
        swapped = raw.get((i, k, j), LinearExpr())
        symmetric[i, j, k] = half * (value + swapped)
        antisymmetric[i, j, k] = half * (value - swapped)
    trace_s = {
        k: sum((symmetric[r, r, k] for r in range(3)), LinearExpr())
        for k in range(3)
    }
    trace_a = {
        k: sum((antisymmetric[r, r, k] for r in range(3)), LinearExpr())
        for k in range(3)
    }
    hbar15 = {}
    hhat6 = {}
    reconstructed = {}
    for i, j, k in _all_components(3):
        ds = (trace_s[k] if i == j else 0) + (trace_s[j] if i == k else 0)
        da = (trace_a[k] if i == j else 0) - (trace_a[j] if i == k else 0)
        hbar15[i, j, k] = symmetric[i, j, k] - quarter * ds
        hhat6[i, j, k] = antisymmetric[i, j, k] - half * da
        reconstructed[i, j, k] = (
            hbar15[i, j, k] + hhat6[i, j, k] + quarter * ds + half * da
        )
    h6 = {
        (i, ell): half
        * sum(
            (
                _levi(ell, j, k) * hhat6[i, j, k]
                for j in range(3)
                for k in range(3)
            ),
            LinearExpr(),
        )
        for i in range(3)
        for ell in range(3)
    }
    checks = {
        "Hbar15_lower_symmetric": all(
            hbar15[i, j, k] == hbar15[i, k, j]
            for i, j, k in _all_components(3)
        ),
        "Hbar15_traceless": all(
            sum((hbar15[r, r, k] for r in range(3)), LinearExpr()) == 0
            for k in range(3)
        ),
        "Hhat6_lower_antisymmetric": all(
            hhat6[i, j, k] == -hhat6[i, k, j]
            for i, j, k in _all_components(3)
        ),
        "Hhat6_traceless": all(
            sum((hhat6[r, r, k] for r in range(3)), LinearExpr()) == 0
            for k in range(3)
        ),
        "H6_upper_symmetric": all(
            h6[i, j] == h6[j, i] for i in range(3) for j in range(3)
        ),
        "exact_reconstruction": all(
            reconstructed[key] == raw.get(key, LinearExpr())
            for key in _all_components(3)
        ),
    }
    return {
        "decomposition": ["bar15", "6", "bar3_S", "bar3_A"],
        "projected_components": {
            "H(bar15)^i_{jk}": _entries(hbar15),
            "Hhat(6)^i_{jk}": _entries(hhat6),
            "H(6)^{ij}": _entries(h6),
            "H(bar3_S)_i": _entries({(i,): value for i, value in trace_s.items()}),
            "H(bar3_A)_i": _entries({(i,): value for i, value in trace_a.items()}),
        },
        "checks": checks,
    }


def _project_two_lower(raw: Mapping[Tuple[int, ...], object]) -> Dict[str, object]:
    symmetric = {}
    antisymmetric = {}
    for i, j in _all_components(2):
        symmetric[i, j] = Fraction(1, 2) * (
            raw.get((i, j), LinearExpr()) + raw.get((j, i), LinearExpr())
        )
        antisymmetric[i, j] = Fraction(1, 2) * (
            raw.get((i, j), LinearExpr()) - raw.get((j, i), LinearExpr())
        )
    triplet = {
        k: Fraction(1, 2)
        * sum(
            (
                _levi(k, i, j) * antisymmetric[i, j]
                for i in range(3)
                for j in range(3)
            ),
            LinearExpr(),
        )
        for k in range(3)
    }
    reconstructed = {
        (i, j): symmetric[i, j]
        + sum(
            (_levi(i, j, k) * triplet[k] for k in range(3)),
            LinearExpr(),
        )
        for i, j in _all_components(2)
    }
    return {
        "decomposition": ["bar6", "3"],
        "projected_components": {
            "H(bar6)_{ij}": _entries(symmetric),
            "H(3)^i": _entries({(i,): value for i, value in triplet.items()}),
        },
        "checks": {
            "Hbar6_lower_symmetric": all(
                symmetric[i, j] == symmetric[j, i]
                for i, j in _all_components(2)
            ),
            "exact_reconstruction": all(
                reconstructed[key] == raw.get(key, LinearExpr())
                for key in _all_components(2)
            ),
        },
    }
def _fierz_effective_tensor(
    raw: Mapping[Tuple[int, ...], LinearExpr],
    pair: Mapping[str, object],
    upper: int,
) -> Dict[Tuple[int, ...], LinearExpr]:
    """Apply (1 +- P)/2 to the produced-quark index pair of a raw tensor."""

    offset = 0 if pair["variance"] == "upper" else upper
    first, second = (offset + int(position) for position in pair["positions"])
    sign = 1 if pair["symmetry"] == "symmetric" else -1
    output: Dict[Tuple[int, ...], LinearExpr] = {}
    for indices in set(raw) | {
        tuple(
            key[second] if slot == first else key[first] if slot == second else value
            for slot, value in enumerate(key)
        )
        for key in raw
    }:
        swapped = list(indices)
        swapped[first], swapped[second] = swapped[second], swapped[first]
        value = (
            raw.get(indices, LinearExpr()) + sign * raw.get(tuple(swapped), LinearExpr())
        ) * Fraction(1, 2)
        if value:
            output[indices] = value
    return output


def project_operator_record(record: Mapping[str, object], *, ckm_approximation: str = "full") -> Dict[str, object]:
    """Project one compiled operator record and prove exact reconstruction.

    For a color-definite LL source with two light produced quarks the Fierz
    identity fixes the produced-pair symmetry, so the projected tensor is the
    (1 +- P)/2 part of the literal field tensor.
    """

    signature = record.get("hamiltonian_index_signature", {})
    upper = int(signature.get("upper_count", 0))
    lower = int(signature.get("lower_count", 0))
    literal_raw, component_rule = _source_raw_tensor(record, ckm_approximation=ckm_approximation)
    fierz_pair = fierz_produced_pair(record)
    raw = (
        literal_raw
        if fierz_pair is None
        else _fierz_effective_tensor(literal_raw, fierz_pair, upper)
    )
    if (upper, lower) == (2, 1):
        projected = _project_two_upper_one_lower(raw)
    elif (upper, lower) == (1, 2):
        projected = _project_one_upper_two_lower(raw)
    elif (upper, lower) == (1, 1):
        projected = _project_one_upper_one_lower(raw)
    elif (upper, lower) == (2, 0):
        projected = _project_two_upper(raw)
    elif (upper, lower) == (0, 2):
        projected = _project_two_lower(raw)
    elif (upper, lower) in {(1, 0), (0, 1), (0, 0)}:
        label = {(1, 0): "3", (0, 1): "bar3", (0, 0): "1"}[(upper, lower)]
        reconstructed = {key: value for key, value in raw.items()}
        projected = {
            "decomposition": [label],
            "projected_components": {f"H({label})": _entries(raw)},
            "checks": {
                "exact_reconstruction": len(reconstructed) == len(raw)
                and all(
                    reconstructed.get(key) == value for key, value in raw.items()
                )
            },
        }
    else:
        projected = {
            "status": "unsupported",
            "decomposition": [],
            "projected_components": {},
            "checks": {"exact_reconstruction": False},
        }
    decomposition = [str(item) for item in projected.get("decomposition", [])]
    dimension_certificate = _dimension_certificate(decomposition, upper, lower)
    projected = dict(projected)
    checks = dict(projected.get("checks", {}))
    checks["irrep_dimension_sum_matches_raw_tensor"] = dimension_certificate[
        "dimension_sum_matches_raw_tensor"
    ]
    projected["checks"] = checks
    projected_components = projected.get("projected_components", {})
    short_distance_catalog = component_rule.get(
        "short_distance_monomials", {}
    )
    if not isinstance(short_distance_catalog, Mapping) or not short_distance_catalog:
        raise ValueError("operator projection lost its short-distance catalog")
    decorated_projected_components = {
        str(name): _attach_short_distance_monomials(entries, short_distance_catalog)
        for name, entries in projected_components.items()
        if isinstance(entries, list)
    }
    projected["projected_components"] = decorated_projected_components
    projected_components = decorated_projected_components
    raw_components = _attach_short_distance_monomials(
        _entries(literal_raw), short_distance_catalog
    )
    display_decomposition = _build_display_decomposition(
        upper, lower, decomposition
    )
    return {
        "operator_source": str(record.get("id", "operator")),
        "operator_family": str(record.get("family", "")),
        "raw_index_shape": {"upper": upper, "lower": lower},
        "display_decomposition": display_decomposition,
        "component_rule": component_rule,
        "irrep_dimension_certificate": dimension_certificate,
        "raw_components": raw_components,
        "fierz_produced_pair_projection": (
            None
            if fierz_pair is None
            else {
                **copy.deepcopy(fierz_pair),
                "effective_components": _attach_short_distance_monomials(
                    _entries(raw), short_distance_catalog
                ),
            }
        ),
        "physical_coefficient_metadata": {
            "ckm": record.get("ckm"),
            "wilson": record.get("wilson"),
            "wilson_definition": record.get("wilson_definition"),
            "operator_definition": record.get("operator_definition"),
            "color_symmetry": record.get("color_symmetry"),
            "renormalization_scale": record.get("renormalization_scale"),
            "renormalization_scheme": record.get("renormalization_scheme"),
            "fierz_convention": record.get("fierz_convention"),
            "ordered_fields": record.get("fields", []),
        },
        **projected,
        "nonzero_projected_tensors": [
            name
            for name, entries in projected_components.items()
            if isinstance(entries, list) and entries
        ],
        "status": "complete" if checks and all(bool(value) for value in checks.values()) else "failed",
    }


def project_operator_records(records: Sequence[Mapping[str, object]], *, ckm_approximation: str = "full") -> Dict[str, object]:
    """Return a source-resolved Module 1 projector and reconstruction audit."""

    reports = [project_operator_record(record, ckm_approximation=ckm_approximation) for record in records]
    return {
        "schema": "su3-hamiltonian-projector-audit",
        "source_count": len(reports),
        "sources": reports,
        "all_sources_projected": len(reports) == len(records),
        "all_symmetry_trace_checks_pass": all(
            report.get("status") == "complete" for report in reports
        ),
        "all_exact_reconstructions_pass": all(
            bool(report.get("checks", {}).get("exact_reconstruction")) for report in reports
        ),
        "all_irrep_dimension_checks_pass": all(
            bool(
                report.get("irrep_dimension_certificate", {}).get(
                    "dimension_sum_matches_raw_tensor"
                )
            )
            for report in reports
        ),
        "status": "complete" if reports and all(report.get("status") == "complete" for report in reports) else "failed",
    }


FLAVOR_BREAKING_SPURION_SCHEMA = "su3-flavor-breaking-spurion"


def flavor_breaking_spurion() -> Dict[str, object]:
    """Return the physical first-order SU(3)-breaking spurion.

    ``S^a_b = diag(1, 1, -2)^a_b / sqrt(6)`` is the traceless (octet) part of
    the light-quark mass matrix along the strange direction, normalized to
    ``Tr S^2 = 1``.  Ranks are evaluated with a generic traceless ``S``; this
    exact record is substituted only when physical channels are expanded.
    """

    sixth = exact_sqrt(exact_rat(1, 6))
    record: Dict[str, object] = {
        "schema": FLAVOR_BREAKING_SPURION_SCHEMA,
        "name": "S",
        "latex": r"\mathcal S",
        "irrep": [1, 1],
        "traceless": True,
        "index_shape": {"upper": 1, "lower": 1},
        "definition": r"\mathcal S^a{}_b=\frac{1}{\sqrt6}\,\mathrm{diag}(1,1,-2)",
        "index_base": 1,
        "components": [
            {"indices": [1, 1], "coefficient": sixth},
            {"indices": [2, 2], "coefficient": sixth},
            {"indices": [3, 3], "coefficient": exact_mul(-2, sixth)},
        ],
    }
    record["fingerprint"] = _fingerprint(record)
    return record
