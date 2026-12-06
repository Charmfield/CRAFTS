"""Physical-decimal precision rules for derived Module 10 values.

Source-reported values are inputs to this module, never outputs from it.  A
``DecimalOperand`` retains both the exact physical value and the precision
declared by its decimal representation.  Producers may combine operands at
high precision and quantize only the final derived value with
``ROUND_HALF_UP``.

All values handled here are already in physical units.  In particular,
percentages and explicit powers of ten must be scaled before an operand is
constructed; callers restore the source display scale only after sealing the
derived physical value.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, localcontext
from typing import Iterable, Sequence


DECIMAL_WORK_PRECISION = 80


class Module10PrecisionError(ValueError):
    """Raised when a derived value has no finite physical precision."""


@dataclass(frozen=True)
class DecimalOperand:
    """One physical value together with its declared decimal precision."""

    value: Decimal
    significant_digits: int
    last_place: Decimal


def physical_decimal_text(value: Decimal) -> str:
    """Serialize a sealed physical value in the public plain-decimal form."""

    if not value.is_finite():
        raise Module10PrecisionError("cannot serialize a non-finite decimal")
    # The sealed Module 10 exact-value contract uses plain decimal strings.
    # Precision is applied once by the owning producer before serialization;
    # downstream consumers must not infer it by reparsing scientific notation.
    text = format(value, "f")
    if value.is_zero() and text.startswith("-"):
        return text[1:]
    return text


def decimal_operand(value: Decimal) -> DecimalOperand:
    """Read significant digits and physical last place from a ``Decimal``."""

    if not value.is_finite():
        raise Module10PrecisionError("precision operand must be finite")
    exponent = value.as_tuple().exponent
    last_place = Decimal(1).scaleb(exponent)
    if value.is_zero():
        # For zero, the exponent is the only source of declared precision.
        significant_digits = max(1, -exponent)
    else:
        significant_digits = len(value.as_tuple().digits)
    return DecimalOperand(
        value=value,
        significant_digits=significant_digits,
        last_place=last_place,
    )


def _power_of_ten_quantum(value: Decimal, significant_digits: int) -> Decimal:
    if value.is_zero():
        raise Module10PrecisionError(
            "a nonzero reference is required to set significant digits for zero"
        )
    return Decimal(1).scaleb(value.copy_abs().adjusted() - significant_digits + 1)


def product_operand(operands: Sequence[DecimalOperand]) -> DecimalOperand:
    """Form a raw product and its least-input-significant-digit precision.

    The returned value is deliberately not quantized.  Its ``last_place`` is
    the quantum the producer uses when sealing the completed normalization.
    """

    if not operands:
        raise Module10PrecisionError("a product requires at least one operand")
    significant_digits = min(item.significant_digits for item in operands)
    with localcontext() as context:
        context.prec = DECIMAL_WORK_PRECISION
        raw = Decimal(1)
        zero_reference = Decimal(1)
        for item in operands:
            raw *= item.value
            zero_reference *= (
                item.value.copy_abs() if not item.value.is_zero() else item.last_place
            )
    if raw.is_zero() and not zero_reference.is_zero():
        # Significant-figure notation is undefined for an exact zero.  Carry
        # the physical resolution of the zero operand through the product and
        # use its containing power-of-ten place without inventing extra zeros.
        quantum = Decimal(1).scaleb(zero_reference.copy_abs().adjusted())
    elif raw.is_zero():
        quantum = max(item.last_place for item in operands)
    else:
        quantum = _power_of_ten_quantum(raw, significant_digits)
    return DecimalOperand(raw, significant_digits, quantum)


def round_half_up(value: Decimal, quantum: Decimal) -> Decimal:
    """Quantize one final physical value exactly once with ``ROUND_HALF_UP``."""

    if not value.is_finite() or not quantum.is_finite() or quantum <= 0:
        raise Module10PrecisionError("value and quantum must be finite and positive")
    digits = len(value.as_tuple().digits)
    required = max(
        DECIMAL_WORK_PRECISION,
        digits + abs(value.adjusted()) + abs(quantum.as_tuple().exponent) + 16,
    )
    with localcontext() as context:
        context.prec = required
        return value.quantize(quantum, rounding=ROUND_HALF_UP)


def quantized_physical_text(value: Decimal, quantum: Decimal) -> str:
    """Seal a derived physical value with its declared output quantum."""

    return physical_decimal_text(round_half_up(value, quantum))


def quantized_uncertainty_text(value: Decimal, central_quantum: Decimal) -> str:
    """Seal one propagated uncertainty at the central value's last place."""

    return quantized_physical_text(abs(value), central_quantum)


def independent_quadrature(terms: Iterable[Decimal]) -> Decimal:
    """Combine independent physical uncertainties at high decimal precision."""

    values = [abs(item) for item in terms]
    if any(not item.is_finite() for item in values):
        raise Module10PrecisionError("uncertainty terms must be finite")
    with localcontext() as context:
        context.prec = DECIMAL_WORK_PRECISION
        return sum((item * item for item in values), Decimal(0)).sqrt()
