"""Complete scalar-daughter products, including repeated decay factors."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal, localcontext
import json

from su3_particle_registry import SCALAR_COMPONENT_IDS

PRODUCT = 'branching_fraction_product'


def product_decay_factors(record):
    """One legacy secondary operand or the complete multi-secondary list."""
    if record.get('observable_form') != PRODUCT:
        return []
    if 'secondary_decay_signatures' in record:
        return record['secondary_decay_signatures']
    secondary = record.get('denominator_signature')
    return [secondary] if secondary is not None else []


def decay_key(signature):
    return (str(signature['parent_component_id']).removeprefix('component:'),
            tuple(sorted(str(c).removeprefix('component:')
                         for c in signature['daughter_component_multiset'])),
            signature['dynamical_scope'],
            json.dumps(signature.get('dynamical_qualifier'), sort_keys=True))


def product_factor_key(record):
    return tuple(sorted(decay_key(s) for s in product_decay_factors(record)))


def valid_scalar_factors(numerator, factors):
    available = Counter(str(c).removeprefix('component:')
                        for c in numerator['daughter_component_multiset'])
    used = Counter(str(s.get('parent_component_id', '')).removeprefix('component:') for s in factors)
    return bool(factors) and all(c in SCALAR_COMPONENT_IDS and n <= available[c]
        for c, n in used.items()) and all(s.get('daughter_component_multiset')
        and s.get('dynamical_scope') for s in factors)


def scalar_product(record):
    if record.get('observable_form') != PRODUCT:
        return False
    factors = product_decay_factors(record)
    if 'secondary_decay_signatures' in record and (
            record.get('denominator_signature') is not None or len(factors) < 2):
        return False
    return valid_scalar_factors(record['numerator_signature'], factors)


def product_origin(record, measurement_id):
    result = {'measurement_id': measurement_id, 'observable_form': PRODUCT,
        'denominator_signature': deepcopy(record.get('denominator_signature')),
        'relation': record['numeric_result']['relation'],
        'confidence_level_decimal': record['numeric_result'].get('confidence_level_decimal')}
    if 'secondary_decay_signatures' in record:
        result['secondary_decay_signatures'] = deepcopy(record['secondary_decay_signatures'])
    return {'product_representation': result}


def scalar_product_quotient_exact(product, factors):
    """Divide by every supplied factor once; repeated references share one input.

    Each item is {signature, exact}. Distinct references are propagated as
    independent inputs, retaining the existing component-wise error convention.
    """
    from module10_experimental_math import _relative_denominator_product_exact
    from module10_precision import (DECIMAL_WORK_PRECISION, decimal_operand,
        product_operand, quantized_physical_text, quantized_uncertainty_text)
    if len(factors) == 1:
        return _relative_denominator_product_exact(product, factors[0]['exact'], divide=True)
    inputs = [product, *(f['exact'] for f in factors)]
    if not factors or any(x.get('relation') != 'equality' or x.get('central_decimal') is None for x in inputs):
        return None
    with localcontext() as context:
        context.prec = DECIMAL_WORK_PRECISION
        central = Decimal(product['central_decimal'])
        values = [Decimal(f['exact']['central_decimal']) for f in factors]
        if any(x <= 0 for x in values):
            return None
        operands = [decimal_operand(central)]
        denominator = Decimal(1)
        for value in values:
            original = decimal_operand(value)
            operands.append(type(original)(Decimal(1) / value, original.significant_digits, original.last_place))
            denominator *= value
        result = product_operand(operands)
        groups = {}
        for factor in factors:
            key = decay_key(factor['signature'])
            if key in groups and groups[key][0] != factor['exact']:
                raise ValueError('Repeated scalar factor has inconsistent reference values')
            exact, power = groups.get(key, (factor['exact'], 0))
            groups[key] = (exact, power + 1)
        derivatives = [(product, Decimal(1) / denominator, False)]
        derivatives += [(exact, abs(result.value * power / Decimal(exact['central_decimal'])), True)
                        for exact, power in groups.values()]
        components = []
        # Match the established single-factor rule: do not invent absent errors.
        if all(x.get('uncertainty_components') for x, _, _ in derivatives):
            for exact, derivative, external in derivatives:
                for component in exact['uncertainty_components']:
                    if any(component.get(k) is None for k in ('minus_decimal', 'plus_decimal')):
                        return None
                    minus = abs(derivative * Decimal(component['minus_decimal']))
                    plus = abs(derivative * Decimal(component['plus_decimal']))
                    if external:  # a larger divisor lowers the quotient
                        minus, plus = plus, minus
                    components.append({'kind': 'symmetric' if minus == plus else 'asymmetric',
                        'label': 'external_input' if external else component.get('label') or 'unlabelled',
                        'minus_decimal': quantized_uncertainty_text(minus, result.last_place),
                        'plus_decimal': quantized_uncertainty_text(plus, result.last_place),
                        'minus_relation': '=', 'plus_relation': '='})
        text = quantized_physical_text(result.value, result.last_place)
        scale = Decimal(1).scaleb(Decimal(text).adjusted()) if Decimal(text) else Decimal(1)
        output = deepcopy(product)
        output.update(central_decimal=text, uncertainty_components=components,
            approximation='approximate' if any(x.get('approximation') == 'approximate' for x in inputs) else 'exact',
            scale_decimal=format(scale, 'f'), normalization_kind='power_of_ten' if scale != 1 else 'identity')
        return output
