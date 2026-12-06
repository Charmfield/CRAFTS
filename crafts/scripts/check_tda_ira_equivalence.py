#!/usr/bin/env python
"""Check explicit IRA/TDA maps or gate the comparison-space containment audit."""

from __future__ import annotations

from fractions import Fraction
from functools import lru_cache
from math import gcd, isqrt

import numpy as np

INDEPENDENT_EVALUATION_KEYS = {"prime", "matrix"}
CONTAINMENT_ROOT_KEYS = {"cases"}
CONTAINMENT_CASE_KEYS = {"label", "ira_columns", "tda_columns", "evaluations"}
CONTAINMENT_EVALUATION_KEYS = {"prime", "ira_matrix", "tda_matrix"}


def _strict_integer(value: object, context: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{context} must be an integer")
    return value


def _strict_labels(value: object, context: str) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{context} must be a list")
    if any(not isinstance(item, str) or not item.strip() for item in value):
        raise ValueError(f"{context} must contain non-empty strings")
    labels = [item.strip() for item in value]
    if len(set(labels)) != len(labels):
        raise ValueError(f"{context} must contain unique labels")
    return labels


def _strict_matrix(
    value: object, context: str, *, allow_zero_width: bool = False
) -> list[list[int]]:
    if not isinstance(value, list) or not value or any(
        not isinstance(row, list) for row in value
    ):
        raise ValueError(f"{context} must be a non-empty matrix")
    if all(type(item) is int for row in value for item in row):
        matrix = [list(row) for row in value]
    else:
        matrix = [
            [
                _strict_integer(item, f"{context}[{row_index}][{column_index}]")
                for column_index, item in enumerate(row)
            ]
            for row_index, row in enumerate(value)
        ]
    if (not matrix[0] and not allow_zero_width) or any(
        len(row) != len(matrix[0]) for row in matrix
    ):
        raise ValueError(f"{context} rows must have one common nonzero width")
    return matrix


def _is_prime(value: int) -> bool:
    if value < 2:
        return False
    if value % 2 == 0:
        return value == 2
    for divisor in range(3, isqrt(value) + 1, 2):
        if value % divisor == 0:
            return False
    return True


def _rref_mod_with_operations(
    matrix: list[list[int]], prime: int
) -> tuple[list[list[int]], list[int], list[tuple[object, ...]]]:
    """RREF plus the exact row-operation transcript used for batched RHS solves."""

    rows = [[int(value) % prime for value in row] for row in matrix]
    if not rows:
        return [], [], []
    width = len(rows[0])
    if any(len(row) != width for row in rows):
        raise ValueError("matrix rows must have equal width")
    reduced = _residue_array(rows, prime)
    pivot_row = 0
    pivots: list[int] = []
    operations: list[tuple[object, ...]] = []
    for column in range(width):
        candidates = np.flatnonzero(reduced[pivot_row:, column])
        if not len(candidates):
            continue
        pivot = pivot_row + int(candidates[0])
        if pivot != pivot_row:
            reduced[[pivot_row, pivot]] = reduced[[pivot, pivot_row]]
            operations.append(("swap", pivot_row, pivot))
        inverse = pow(int(reduced[pivot_row, column]), prime - 2, prime)
        reduced[pivot_row] = (reduced[pivot_row] * inverse) % prime
        operations.append(("scale", pivot_row, inverse))
        factors = reduced[:, column].copy()
        factors[pivot_row] = 0
        targets = np.flatnonzero(factors)
        if len(targets):
            # Every target row is updated from the fixed pivot row, so the
            # simultaneous update equals the row-by-row elimination.
            reduced[targets] = (
                reduced[targets]
                - factors[targets][:, None] * reduced[pivot_row][None, :]
            ) % prime
            operations.extend(
                ("subtract", int(row), pivot_row, int(factors[row]))
                for row in targets
            )
        pivots.append(column)
        pivot_row += 1
        if pivot_row == len(rows):
            break
    return reduced.tolist(), pivots, operations


def _residue_array(rows: list[list[int]], prime: int) -> np.ndarray:
    """Reduced residues as int64 when every product/difference fits, else exact objects."""

    exact_int64 = (prime - 1) * prime < np.iinfo(np.int64).max
    return np.array(
        rows, dtype=np.int64 if exact_int64 else object
    ).reshape(len(rows), len(rows[0]) if rows else 0)


def _select_columns(matrix: list[list[int]], columns: list[int]) -> list[list[int]]:
    return [[row[column] for column in columns] for row in matrix]


def _signed(value: int, prime: int) -> int:
    value %= prime
    return value - prime if value > prime // 2 else value


def _basis_report_from_reduction(
    matrix: list[list[int]],
    labels: list[str],
    prime: int,
    reduced: list[list[int]],
    pivots: list[int],
) -> dict[str, object]:
    width = len(matrix[0]) if matrix else 0
    free = [column for column in range(width) if column not in pivots]
    nullspace: list[list[int]] = []
    for free_column in free:
        vector = [0] * width
        vector[free_column] = 1
        for row_index, pivot_column in enumerate(pivots):
            vector[pivot_column] = (-reduced[row_index][free_column]) % prime
        nullspace.append(vector)

    # Row operations preserve all column relations.  In RREF the pivot
    # columns are the standard basis, so the entries in each pivot row are
    # already the unique coordinates of every original column in the selected
    # pivot-column basis.  Reusing this one elimination avoids solving the same
    # full-rank basis system separately for every column.
    expansion = (
        (_residue_array(reduced[: len(pivots)], prime) % prime).T.tolist()
        if pivots
        else [[] for _column in range(width)]
    )
    return {
        "rank": len(pivots),
        "nullity": len(labels) - len(pivots),
        "pivot_columns": pivots,
        "minimal_basis_labels": [labels[index] for index in pivots],
        "nullspace_relations": [
            [
                {"column": labels[index], "coefficient_mod_p": coefficient}
                for index, coefficient in enumerate(vector)
                if coefficient % prime
            ]
            for vector in nullspace
        ],
        "full_columns_in_minimal_basis_mod_p": expansion,
    }


def _basis_analysis(
    matrix: list[list[int]], labels: list[str], prime: int
) -> dict[str, object]:
    """Return one reusable elimination and its unchanged public basis report."""

    reduced, pivots, operations = _rref_mod_with_operations(matrix, prime)
    return {
        "reduced": reduced,
        "pivots": pivots,
        "row_operations": operations,
        "row_count": len(matrix),
        "width": len(matrix[0]) if matrix else 0,
        "report": _basis_report_from_reduction(
            matrix, labels, prime, reduced, pivots
        ),
    }


def _basis_report(matrix: list[list[int]], labels: list[str], prime: int) -> dict[str, object]:
    return dict(_basis_analysis(matrix, labels, prime)["report"])


def _apply_row_operations_many(
    right_hand_sides: list[list[int]],
    operations: list[tuple[object, ...]],
    prime: int,
) -> list[list[int]]:
    rows = [[int(value) % prime for value in row] for row in right_hand_sides]
    if rows and any(len(row) != len(rows[0]) for row in rows):
        raise ValueError("right-hand-side rows must have equal width")
    values = _residue_array(rows, prime)
    # Consecutive subtractions from one pivot row never target that row, so
    # each run is applied at once with the same exact residues.
    pending_rows: list[int] = []
    pending_factors: list[int] = []
    pending_pivot = -1

    def flush() -> None:
        if pending_rows:
            factors = np.array(pending_factors, dtype=values.dtype)
            values[pending_rows] = (
                values[pending_rows]
                - factors[:, None] * values[pending_pivot][None, :]
            ) % prime
            pending_rows.clear()
            pending_factors.clear()

    for operation in operations:
        kind = str(operation[0])
        if kind == "subtract":
            row, pivot_row, factor = (
                int(operation[1]),
                int(operation[2]),
                int(operation[3]),
            )
            if pivot_row != pending_pivot or row in pending_rows or row == pivot_row:
                flush()
                pending_pivot = pivot_row
            if row == pivot_row:
                values[row] = (values[row] - factor * values[pivot_row]) % prime
                continue
            pending_rows.append(row)
            pending_factors.append(factor)
            continue
        flush()
        if kind == "swap":
            left, right = int(operation[1]), int(operation[2])
            values[[left, right]] = values[[right, left]]
        elif kind == "scale":
            row, factor = int(operation[1]), int(operation[2])
            values[row] = (factor * values[row]) % prime
        else:
            raise ValueError("unknown row operation in finite-field transcript")
    flush()
    return values.tolist()


def _solve_many_from_basis_analysis(
    basis_analysis: dict[str, object],
    right_hand_sides: list[list[int]],
    prime: int,
) -> list[list[int] | None]:
    """Solve a full-column-rank basis against every RHS in one row pass."""

    row_count = int(basis_analysis["row_count"])
    pivots = [int(value) for value in basis_analysis["pivots"]]
    basis_width = len(pivots)
    if len(right_hand_sides) != row_count:
        raise ValueError("basis and right-hand sides must have the same row count")
    rhs_width = len(right_hand_sides[0]) if right_hand_sides else 0
    if any(len(row) != rhs_width for row in right_hand_sides):
        raise ValueError("right-hand-side rows must have equal width")
    if not right_hand_sides:
        return []
    transformed = _apply_row_operations_many(
        right_hand_sides,
        list(basis_analysis["row_operations"]),
        prime,
    )
    solutions: list[list[int] | None] = []
    for rhs_column in range(rhs_width):
        if any(
            transformed[row][rhs_column] % prime
            for row in range(len(pivots), row_count)
        ):
            solutions.append(None)
            continue
        solution = [
            transformed[row_index][rhs_column] % prime
            for row_index in range(basis_width)
        ]
        solutions.append(solution)
    return solutions


def _mapping_analysis(
    ira: list[list[int]],
    tda: list[list[int]],
    ira_labels: list[str],
    tda_labels: list[str],
    prime: int,
) -> tuple[dict[str, object], dict[str, int]]:
    """Build all maps from three shared eliminations over one finite field."""

    ira_analysis = _basis_analysis(ira, ira_labels, prime)
    tda_analysis = _basis_analysis(tda, tda_labels, prime)
    ira_basis = dict(ira_analysis["report"])
    tda_basis = dict(tda_analysis["report"])
    ira_pivots = list(ira_basis["pivot_columns"])
    tda_pivots = list(tda_basis["pivot_columns"])
    ira_min = _select_columns(ira, ira_pivots)
    tda_min = _select_columns(tda, tda_pivots)
    tda_to_ira = _solve_many_from_basis_analysis(
        ira_analysis, tda_min, prime
    )
    if not tda_pivots:
        tda_to_ira_matrix = [[] for _ in ira_pivots]
    else:
        tda_to_ira_matrix = (
            [list(row) for row in zip(*tda_to_ira)]
            if all(item is not None for item in tda_to_ira)
            else None
        )
    ira_to_tda = _solve_many_from_basis_analysis(
        tda_analysis, ira_min, prime
    )
    if not ira_pivots:
        ira_to_tda_matrix = [[] for _ in tda_pivots]
    else:
        ira_to_tda_matrix = (
            [list(row) for row in zip(*ira_to_tda)]
            if all(item is not None for item in ira_to_tda)
            else None
        )
    ordered_combined = [
        tda_row[:] + ira_row[:]
        for tda_row, ira_row in zip(tda_min, ira_min)
    ]
    _combined_reduced, ordered_combined_pivots, _combined_operations = (
        _rref_mod_with_operations(ordered_combined, prime)
    )
    tda_rank = int(tda_basis["rank"])
    ira_rank = int(ira_basis["rank"])
    combined_rank = len(ordered_combined_pivots)
    if ordered_combined_pivots[:tda_rank] != list(range(tda_rank)):
        raise ValueError("selected TDA basis columns are not independent")
    missing_ira_basis = []
    for pivot in ordered_combined_pivots:
        if pivot < tda_rank:
            continue
        local = pivot - tda_rank
        original = ira_pivots[local]
        coordinates = [0] * len(ira_pivots)
        coordinates[local] = 1
        missing_ira_basis.append(
            {
                "label": ira_labels[original],
                "ira_minimal_coordinates_mod_p": coordinates,
            }
        )
    report = {
        "ira_basis": ira_basis,
        "tda_basis": tda_basis,
        "tda_minimal_to_ira_minimal_mod_p": tda_to_ira_matrix,
        "ira_minimal_to_tda_minimal_mod_p": ira_to_tda_matrix,
        "missing_ira_quotient_labels": [item["label"] for item in missing_ira_basis],
        "missing_ira_quotient_basis": missing_ira_basis,
        "two_way_map_exists": tda_to_ira_matrix is not None and ira_to_tda_matrix is not None,
    }
    return report, {
        "ira_rank": ira_rank,
        "tda_rank": tda_rank,
        "combined_rank": combined_rank,
    }


def _small_window_fraction(value: int, prime: int) -> Fraction | None:
    """Return the unique ``n/d`` with ``n = value*d (mod p)``, ``|n| <= 512``,
    ``1 <= d <= 96`` and ``gcd(|n|, d) = 1``, or ``None`` if Euclid misses it.

    Two such reduced fractions would satisfy ``|n1*d2 - n2*d1| <= 2*512*96``,
    which is below every admissible prime, so the window holds at most one.
    The extended-Euclid remainder sequence finds it as the first remainder
    within the numerator bound (rational reconstruction); any miss is left to
    the exhaustive window scan.
    """

    if 2 * 512 * 96 >= prime:
        return None
    previous_remainder, remainder = prime, value
    previous_coefficient, coefficient = 0, 1
    while remainder > 512:
        quotient = previous_remainder // remainder
        previous_remainder, remainder = remainder, previous_remainder - quotient * remainder
        previous_coefficient, coefficient = (
            coefficient,
            previous_coefficient - quotient * coefficient,
        )
    if not remainder or not 1 <= abs(coefficient) <= 96:
        return None
    numerator = remainder if coefficient > 0 else -remainder
    denominator = abs(coefficient)
    if (
        (value * denominator - numerator) % prime
        or gcd(abs(numerator), denominator) != 1
    ):
        return None
    return Fraction(numerator, denominator)


@lru_cache(maxsize=None)
def _rational_text(value: int, prime: int) -> str:
    value %= prime
    if value == 0:
        return "0"
    fast = _small_window_fraction(value, prime)
    if fast is not None:
        return str(fast)
    candidates: list[Fraction] = []
    for denominator in range(1, 97):
        numerator = _signed(value * denominator, prime)
        if abs(numerator) <= 512 and gcd(abs(numerator), denominator) == 1:
            candidates.append(Fraction(numerator, denominator))
    # Tensor symmetrization and fixed EWP multiplicity embeddings can generate
    # moderately larger exact integers over small denominators.  Keep the
    # common fast window above, then widen only unresolved residues.
    if not candidates:
        for denominator in range(1, 257):
            numerator = _signed(value * denominator, prime)
            if abs(numerator) <= 4096 and gcd(abs(numerator), denominator) == 1:
                candidates.append(Fraction(numerator, denominator))
    if not candidates:
        return f"{value} (mod {prime})"
    best = min(candidates, key=lambda item: (abs(item.numerator) + item.denominator, item.denominator))
    return str(best)


def _rational_matrix(matrix: object, prime: int) -> list[list[str]] | None:
    if not isinstance(matrix, list):
        return None
    return [
        [_rational_text(int(value), prime) for value in row]
        for row in matrix
        if isinstance(row, list)
    ]


def _rational_relations(relations: object, prime: int) -> list[list[dict[str, str]]]:
    if not isinstance(relations, list):
        return []
    output = []
    for relation in relations:
        if not isinstance(relation, list):
            continue
        output.append(
            [
                {
                    "column": str(item.get("column")),
                    "coefficient": _rational_text(
                        int(item.get("coefficient_mod_p", 0)), prime
                    ),
                }
                for item in relation
                if isinstance(item, dict)
            ]
        )
    return output


# Joint reconstruction over all evaluation primes, used only when the
# per-prime small-window reconstructions disagree.  Two distinct reduced
# fractions within these bounds differ modulo the product M of the evaluation
# primes (2*N*D is far below it), so a reconstructed value is unique; a random
# residue tuple falls inside the window with probability below 2*N*D/M, about
# 4e-6 for the three current primes.  Four-body tensors reach 22-bit numerators
# and 14-bit denominators (e.g. n/2592), so the window keeps a margin above them.
_JOINT_NUMERATOR_BOUND = 1 << 24
_JOINT_DENOMINATOR_BOUND = 1 << 17


def _joint_fraction(residues: list[tuple[int, int]]) -> Fraction | None:
    """Return the bounded rational whose residues are ``residues``, if any."""

    modulus, value = 1, 0
    for residue, prime in residues:
        step = ((residue - value) * pow(modulus, -1, prime)) % prime
        value += modulus * step
        modulus *= prime
    numerator_bound = _JOINT_NUMERATOR_BOUND
    denominator_bound = _JOINT_DENOMINATOR_BOUND
    if 2 * numerator_bound * denominator_bound >= modulus:
        return None
    previous_remainder, remainder = modulus, value % modulus
    previous_coefficient, coefficient = 0, 1
    while remainder > numerator_bound:
        quotient = previous_remainder // remainder
        previous_remainder, remainder = (
            remainder,
            previous_remainder - quotient * remainder,
        )
        previous_coefficient, coefficient = (
            coefficient,
            previous_coefficient - quotient * coefficient,
        )
    if not 1 <= abs(coefficient) <= denominator_bound:
        return None
    candidate = Fraction(remainder if coefficient > 0 else -remainder, abs(coefficient))
    if any(
        (candidate.numerator - residue * candidate.denominator) % prime
        for residue, prime in residues
    ):
        return None
    return candidate


def _joint_rational_text(residues: list[tuple[int, int]]) -> str | None:
    """Exact text of one entry seen modulo several primes, or ``None``.

    Per-prime small-window reconstructions that agree are kept as before;
    a disagreement (a rational outside one prime's window) is resolved from
    all residues together.
    """

    texts = {_rational_text(value, prime) for value, prime in residues}
    if len(texts) == 1:
        return next(iter(texts))
    fraction = _joint_fraction(
        [(int(value) % prime, prime) for value, prime in residues]
    )
    return None if fraction is None else str(fraction)


def _joint_rational_matrix(
    matrices: list[tuple[object, int]],
) -> tuple[list[list[str]] | None, bool]:
    """Return the exact matrix shared by every prime and its stability."""

    first, first_prime = matrices[0]
    if not isinstance(first, list):
        return None, all(not isinstance(matrix, list) for matrix, _ in matrices)
    shape = [len(row) for row in first if isinstance(row, list)]
    if any(
        not isinstance(matrix, list)
        or [len(row) for row in matrix if isinstance(row, list)] != shape
        for matrix, _prime in matrices[1:]
    ):
        return _rational_matrix(first, first_prime), False
    stable = True
    output = []
    rows = [
        [row for row in matrix if isinstance(row, list)] for matrix, _ in matrices
    ]
    for row_index, width in enumerate(shape):
        exact_row = []
        for column in range(width):
            text = _joint_rational_text(
                [
                    (int(rows[index][row_index][column]), prime)
                    for index, (_matrix, prime) in enumerate(matrices)
                ]
            )
            if text is None:
                stable = False
                text = _rational_text(
                    int(rows[0][row_index][column]), first_prime
                )
            exact_row.append(text)
        output.append(exact_row)
    return output, stable


def _joint_rational_relations(
    relations: list[tuple[object, int]],
) -> tuple[list[list[dict[str, str]]], bool]:
    """Return exact nullspace relations shared by every prime and stability."""

    def rows(value: object) -> list[list[dict[str, object]]]:
        return [
            [item for item in relation if isinstance(item, dict)]
            for relation in (value if isinstance(value, list) else [])
            if isinstance(relation, list)
        ]

    tables = [(rows(value), prime) for value, prime in relations]
    first, first_prime = tables[0]
    columns = [[str(item.get("column")) for item in relation] for relation in first]
    if any(
        [[str(item.get("column")) for item in relation] for relation in table]
        != columns
        for table, _prime in tables[1:]
    ):
        return _rational_relations(relations[0][0], first_prime), False
    stable = True
    output = []
    for relation_index, relation in enumerate(first):
        exact_relation = []
        for item_index, item in enumerate(relation):
            residues = [
                (int(table[relation_index][item_index].get("coefficient_mod_p", 0)), prime)
                for table, prime in tables
            ]
            text = _joint_rational_text(residues)
            if text is None:
                stable = False
                text = _rational_text(residues[0][0], first_prime)
            exact_relation.append(
                {"column": str(item.get("column")), "coefficient": text}
            )
        output.append(exact_relation)
    return output, stable


def independent_basis_audit(
    evaluations: list[dict[str, object]], labels: list[str]
) -> dict[str, object]:
    """Rank one method without loading a second amplitude construction."""

    labels = _strict_labels(labels, "basis labels")
    if len(evaluations) < 2:
        raise ValueError("independent basis audit requires at least two finite fields")
    reports = []
    seen_primes: set[int] = set()
    for evaluation_index, evaluation in enumerate(evaluations):
        if not isinstance(evaluation, dict):
            raise ValueError("each basis evaluation must be an object")
        unknown = sorted(set(evaluation) - INDEPENDENT_EVALUATION_KEYS)
        if unknown:
            raise ValueError(f"basis evaluation contains unsupported keys: {unknown}")
        prime = _strict_integer(
            evaluation.get("prime"), f"evaluations[{evaluation_index}].prime"
        )
        matrix = _strict_matrix(
            evaluation.get("matrix"),
            f"evaluations[{evaluation_index}].matrix",
            allow_zero_width=not labels,
        )
        if not _is_prime(prime) or prime in seen_primes:
            raise ValueError("each basis evaluation requires a prime and nonempty matrix")
        seen_primes.add(prime)
        if any(len(row) != len(labels) for row in matrix):
            raise ValueError("basis labels must match matrix width")
        report = _basis_report(matrix, labels, prime)
        reports.append({"prime": prime, **report})
    stable = len(
        {
            (
                report["rank"],
                report["nullity"],
                tuple(report["pivot_columns"]),
            )
            for report in reports
        }
    ) == 1
    first = reports[0]
    expansion, expansion_stable = _joint_rational_matrix(
        [
            (report["full_columns_in_minimal_basis_mod_p"], report["prime"])
            for report in reports
        ]
    )
    nullspace, nullspace_stable = _joint_rational_relations(
        [(report["nullspace_relations"], report["prime"]) for report in reports]
    )
    exact_stable = expansion_stable and nullspace_stable
    return {
        "stable_across_primes": stable,
        "exact_relations_stable_across_primes": exact_stable,
        "rank": first["rank"],
        "nullity": first["nullity"],
        "pivot_columns": first["pivot_columns"],
        "minimal_basis_labels": first["minimal_basis_labels"],
        "nullspace_relations": nullspace,
        "full_columns_in_minimal_basis": expansion,
        "finite_field_validation": reports,
        "passed": stable and exact_stable,
    }


def containment_audit(spec: dict[str, object]) -> dict[str, object]:
    """Require every runtime TDA column to lie in the complete IRA span."""

    unknown_root = sorted(set(spec) - CONTAINMENT_ROOT_KEYS)
    if unknown_root:
        raise ValueError(f"containment spec contains unsupported keys: {unknown_root}")
    raw_cases = spec.get("cases", [])
    if not isinstance(raw_cases, list) or not raw_cases:
        raise ValueError("containment spec requires a nonempty cases list")
    case_reports = []
    seen_case_labels: set[str] = set()
    for case_index, raw_case in enumerate(raw_cases):
        if not isinstance(raw_case, dict):
            raise ValueError("each containment case must be an object")
        unknown = sorted(set(raw_case) - CONTAINMENT_CASE_KEYS)
        if unknown:
            raise ValueError(f"containment case contains unsupported keys: {unknown}")
        if not isinstance(raw_case.get("label"), str):
            raise ValueError("each containment case label must be a string")
        label = raw_case["label"].strip()
        if label in seen_case_labels:
            raise ValueError("containment case labels must be unique")
        seen_case_labels.add(label)
        ira_labels = _strict_labels(
            raw_case.get("ira_columns", []), f"cases[{case_index}].ira_columns"
        )
        tda_labels = _strict_labels(
            raw_case.get("tda_columns", []), f"cases[{case_index}].tda_columns"
        )
        evaluations = raw_case.get("evaluations", [])
        if not label or not isinstance(evaluations, list) or len(evaluations) < 2:
            raise ValueError("each case requires a label and at least two evaluations")
        prime_reports = []
        seen_primes: set[int] = set()
        for evaluation_index, evaluation in enumerate(evaluations):
            if not isinstance(evaluation, dict):
                raise ValueError("each evaluation must be an object")
            unknown_evaluation = sorted(set(evaluation) - CONTAINMENT_EVALUATION_KEYS)
            if unknown_evaluation:
                raise ValueError(
                    f"containment evaluation contains unsupported keys: {unknown_evaluation}"
                )
            prime = _strict_integer(
                evaluation.get("prime"),
                f"cases[{case_index}].evaluations[{evaluation_index}].prime",
            )
            if not _is_prime(prime) or prime in seen_primes:
                raise ValueError("evaluations require distinct finite-field primes")
            seen_primes.add(prime)
            ira = _strict_matrix(
                evaluation.get("ira_matrix"),
                f"cases[{case_index}].evaluations[{evaluation_index}].ira_matrix",
                allow_zero_width=not ira_labels,
            )
            tda = _strict_matrix(
                evaluation.get("tda_matrix"),
                f"cases[{case_index}].evaluations[{evaluation_index}].tda_matrix",
                allow_zero_width=True,
            )
            if len(ira) != len(tda):
                raise ValueError("IRA and TDA matrices must use the same samples")
            ira_matrix = ira
            tda_matrix = tda
            if any(len(row) != len(ira_matrix[0]) for row in ira_matrix):
                raise ValueError("IRA matrix rows must have equal width")
            if any(len(row) != len(tda_matrix[0]) for row in tda_matrix):
                raise ValueError("TDA matrix rows must have equal width")
            if not ira_labels:
                ira_labels = [f"I{index + 1}" for index in range(len(ira_matrix[0]))]
            if not tda_labels:
                tda_labels = [f"T{index + 1}" for index in range(len(tda_matrix[0]))]
            if len(ira_labels) != len(ira_matrix[0]) or len(tda_labels) != len(tda_matrix[0]):
                raise ValueError("column labels must match matrix widths")
            linear_algebra, ranks = _mapping_analysis(
                ira_matrix, tda_matrix, ira_labels, tda_labels, prime
            )
            ira_rank = int(ranks["ira_rank"])
            tda_rank = int(ranks["tda_rank"])
            combined_rank = int(ranks["combined_rank"])
            all_tda_columns_in_ira_span = combined_rank == ira_rank
            prime_reports.append(
                {
                    "prime": prime,
                    "ira_rank": ira_rank,
                    "tda_rank": tda_rank,
                    "combined_rank": combined_rank,
                    "all_tda_columns_in_ira_span": all_tda_columns_in_ira_span,
                    "passed": (
                        combined_rank == ira_rank
                        and all_tda_columns_in_ira_span
                    ),
                    "linear_algebra": linear_algebra,
                }
            )
        stable = len(
            {
                (
                    report["ira_rank"],
                    report["tda_rank"],
                    report["combined_rank"],
                    report["all_tda_columns_in_ira_span"],
                )
                for report in prime_reports
            }
        ) == 1
        basis_stable = len(
            {
                (
                    tuple(
                        report["linear_algebra"]["ira_basis"].get(
                            "pivot_columns", []
                        )
                    ),
                    tuple(
                        report["linear_algebra"]["tda_basis"].get(
                            "pivot_columns", []
                        )
                    ),
                )
                for report in prime_reports
            }
        ) == 1
        first_map = prime_reports[0]["linear_algebra"]

        def joint_matrix(*path: str) -> tuple[list[list[str]] | None, bool]:
            values = []
            for report in prime_reports:
                value: object = report["linear_algebra"]
                for key in path:
                    value = value.get(key) if isinstance(value, dict) else None
                values.append((value, report["prime"]))
            return _joint_rational_matrix(values)

        exact_tda_to_ira, tda_to_ira_stable = joint_matrix(
            "tda_minimal_to_ira_minimal_mod_p"
        )
        exact_ira_to_tda, ira_to_tda_stable = joint_matrix(
            "ira_minimal_to_tda_minimal_mod_p"
        )
        exact_ira_expansion, ira_expansion_stable = joint_matrix(
            "ira_basis", "full_columns_in_minimal_basis_mod_p"
        )
        exact_tda_expansion, tda_expansion_stable = joint_matrix(
            "tda_basis", "full_columns_in_minimal_basis_mod_p"
        )
        exact_ira_nullspace, ira_nullspace_stable = _joint_rational_relations(
            [
                (
                    report["linear_algebra"]["ira_basis"].get("nullspace_relations"),
                    report["prime"],
                )
                for report in prime_reports
            ]
        )
        exact_tda_nullspace, tda_nullspace_stable = _joint_rational_relations(
            [
                (
                    report["linear_algebra"]["tda_basis"].get("nullspace_relations"),
                    report["prime"],
                )
                for report in prime_reports
            ]
        )
        mapping_stable = bool(
            tda_to_ira_stable
            and ira_to_tda_stable
            and ira_expansion_stable
            and tda_expansion_stable
            and ira_nullspace_stable
            and tda_nullspace_stable
        )
        ira_basis_labels = list(first_map["ira_basis"]["minimal_basis_labels"])
        tda_basis_labels = list(first_map["tda_basis"]["minimal_basis_labels"])
        first_ranks = prime_reports[0]
        cross_prime_consistent = stable and basis_stable and mapping_stable
        if not cross_prime_consistent:
            space_classification = "containment_failure"
        elif (
            first_ranks["ira_rank"]
            == first_ranks["tda_rank"]
            == first_ranks["combined_rank"]
        ):
            space_classification = "equality"
        elif (
            first_ranks["tda_rank"] < first_ranks["ira_rank"]
            and first_ranks["combined_rank"] == first_ranks["ira_rank"]
        ):
            space_classification = "proper_inclusion_TDA_in_IRA"
        else:
            space_classification = "containment_failure"
        coefficient_relations = []
        if cross_prime_consistent and exact_tda_to_ira is not None:
            for row, ira_name in zip(exact_tda_to_ira, ira_basis_labels):
                terms = [
                    f"({coefficient})*t[{tda_name}]"
                    for coefficient, tda_name in zip(row, tda_basis_labels)
                    if coefficient != "0"
                ]
                coefficient_relations.append(
                    f"a[{ira_name}] = " + (" + ".join(terms) if terms else "0")
                )
        containment_passed = bool(
            stable
            and basis_stable
            and mapping_stable
            and all(report["passed"] for report in prime_reports)
        )
        case_reports.append(
            {
                "label": label,
                "stable_across_primes": stable,
                "minimal_basis_stable_across_primes": basis_stable,
                "mapping_stable_across_primes": mapping_stable,
                "passed": containment_passed,
                "containment_audit_passed": containment_passed,
                "equivalent": bool(
                    containment_passed and space_classification == "equality"
                ),
                "space_classification": space_classification,
                "ira_columns": ira_labels,
                "tda_columns": tda_labels,
                "ira_minimal_basis": ira_basis_labels,
                "tda_minimal_basis": tda_basis_labels,
                "tda_to_ira_matrix": (
                    exact_tda_to_ira if cross_prime_consistent else None
                ),
                "ira_to_tda_matrix": (
                    exact_ira_to_tda if cross_prime_consistent else None
                ),
                "coefficient_relations": coefficient_relations,
                "ira_full_columns_in_minimal_basis": exact_ira_expansion,
                "tda_full_columns_in_minimal_basis": exact_tda_expansion,
                "ira_nullspace_relations": exact_ira_nullspace,
                "tda_nullspace_relations": exact_tda_nullspace,
                "unique_two_way_coefficient_map": bool(
                    cross_prime_consistent
                    and
                    exact_tda_to_ira is not None
                    and exact_ira_to_tda is not None
                    and len(ira_basis_labels) == len(tda_basis_labels)
                    and space_classification == "equality"
                ),
                "missing_ira_quotient_labels": (
                    first_map["missing_ira_quotient_labels"]
                    if cross_prime_consistent
                    else []
                ),
                "missing_ira_quotient_basis": (
                    first_map["missing_ira_quotient_basis"]
                    if cross_prime_consistent
                    else []
                ),
                "ira_basis_report": first_map["ira_basis"],
                "tda_basis_report": first_map["tda_basis"],
                "evaluations": prime_reports,
            }
        )
    containment_passed = all(case["passed"] for case in case_reports)
    return {
        "mode": "ira_tda_containment_audit",
        "passed": containment_passed,
        "containment_audit_passed": containment_passed,
        "all_sectors_equivalent": bool(
            containment_passed and all(case["equivalent"] for case in case_reports)
        ),
        "cases": case_reports,
    }
