"""Declared amplitude scopes and exact CKM projection of charm Hamiltonians."""
import re
import copy
from fractions import Fraction

SCOPE_OPTIONS = ('tree_level_lambda_b_zero', 'tree_level', 'tree_and_loops', 'custom')
BREAKING_OPTIONS = ('none', 'first_order')
PARAMETER_TYPES = ('complex', 'real')
# Modules 0-9 build every contribution once; Module 11 asks the user's choice and projects onto it.
SUPERSET_CHOICES = {'amplitude_scope': 'tree_and_loops', 'su3_breaking': 'first_order'}
_CUSTOM = {'operator_sources', 'topology_classes', 'ckm_approximation'}


def scope_options(active_heavy):
    return SCOPE_OPTIONS if active_heavy == 'c' else SCOPE_OPTIONS[1:]


def validate_theory_choices(value, *, active_heavy=None, partial=False):
    """The user's Module 11 theory answers: contributions, SU(3) breaking and parameter type."""
    if not isinstance(value, dict):
        raise ValueError('theory choices are a mapping')
    required = {'amplitude_scope', 'su3_breaking', 'parameter_type'}
    allowed = required | (_CUSTOM if value.get('amplitude_scope') == 'custom' else set())
    if set(value) - allowed or (not partial and not required <= value.keys()):
        raise ValueError('theory choices need amplitude_scope, su3_breaking and parameter_type '
                         '(plus custom fields only for custom)')
    options = SCOPE_OPTIONS if active_heavy is None else scope_options(active_heavy)
    if 'amplitude_scope' in value and value['amplitude_scope'] not in options:
        raise ValueError(f'amplitude_scope must be one of {list(options)}')
    if 'su3_breaking' in value and value['su3_breaking'] not in BREAKING_OPTIONS:
        raise ValueError(f'su3_breaking must be one of {list(BREAKING_OPTIONS)}')
    if 'parameter_type' in value and value['parameter_type'] not in PARAMETER_TYPES:
        raise ValueError(f'parameter_type must be one of {list(PARAMETER_TYPES)}')
    if value.get('amplitude_scope') == 'custom':
        if not set(value).intersection(_CUSTOM):
            raise ValueError('custom requires the user-specified operator or contribution choice')
        for field in ('operator_sources', 'topology_classes'):
            if field in value and (not isinstance(value[field], list) or not value[field]):
                raise ValueError(f'{field} must be a nonempty list')
        if set(value.get('topology_classes', [])) - {'tree', 'penguin', 'self_energy'}:
            raise ValueError('unknown topology class')
        if value.get('ckm_approximation', 'full') not in ('full', 'lambda_b_zero'):
            raise ValueError('unknown CKM approximation')
        if value.get('ckm_approximation') == 'lambda_b_zero' and active_heavy not in (None, 'c'):
            raise ValueError('lambda_b=0 is a charm-Hamiltonian approximation')
    return copy.deepcopy(value)


def ckm_approximation(choices):
    return ('lambda_b_zero' if choices['amplitude_scope'] == 'tree_level_lambda_b_zero'
            else choices.get('ckm_approximation', 'full') if choices['amplitude_scope'] == 'custom' else 'full')


def validate_compiled_choices(choices, records):
    active_heavy = next(f['flavor'] for record in records for f in record['fields']
                        if f.get('role') == 'active_heavy')
    if choices['amplitude_scope'] not in scope_options(active_heavy) or (
            ckm_approximation(choices) == 'lambda_b_zero' and active_heavy != 'c'):
        raise ValueError('lambda_b=0 is a charm-Hamiltonian approximation')
    if set(choices.get('operator_sources', [])) - {r['id'] for r in records}:
        raise ValueError('custom operator sources must belong to the compiled inventory')
    return active_heavy


def resolved_run_input(spec):
    """Modules 0-9 always build the superset: Q1-Q10, every topology class, first-order breaking, full CKM.

    A spec's own theory_choices are kept as pre-answers to Module 11's theory question.
    """
    result = copy.deepcopy(dict(spec))
    given = result.pop('theory_choices', None) or {}
    # Re-resolving an already resolved input keeps its pre-answers.
    preselected = given['user_preselected'] if 'user_preselected' in given else (
        validate_theory_choices(dict(given), partial=True) if given else None)
    flavor = result['flavor_spec']
    hamiltonian = flavor.get('hamiltonian', {})
    if 'theory_scope' in flavor:
        scope = flavor['theory_scope']
    elif 'theory_scope' in hamiltonian:
        scope = hamiltonian['theory_scope']
    else:
        scope = flavor.setdefault('theory_scope', {})
    scope['su3_breaking'] = SUPERSET_CHOICES['su3_breaking']
    scope['operator_families'] = ['current_current', 'qcd_penguin', 'electroweak_penguin']
    result['theory_choices'] = {**SUPERSET_CHOICES, 'user_preselected': preselected}
    return result


def retains_source(choices, sector, origin):
    scope = choices['amplitude_scope']
    if scope in ('tree_level', 'tree_level_lambda_b_zero'):
        return sector['operator_family'] == 'current_current' and origin['diagram_class'] == 'tree'
    if scope == 'custom':
        return (('operator_sources' not in choices or sector['operator_source'] in choices['operator_sources'])
                and ('topology_classes' not in choices or origin['diagram_class'] in choices['topology_classes']))
    return True


def project_ckm_terms(expression, approximation='full'):
    """Use exact charm unitarity, optionally dropping the lambda_b remainder.

    lambda_sd = (lambda_s-lambda_d)/2. CF and DCS monomials are unchanged.
    This acts on every Hamiltonian irrep, not only on its triplet trace.
    """
    if approximation not in ('full', 'lambda_b_zero'):
        raise ValueError(f'unknown CKM approximation: {approximation}')
    sign = 1
    tokens = []
    for raw in str(expression).split():
        while raw.startswith('-'):
            sign, raw = -sign, raw[1:]
        if raw:
            tokens.append(raw)
    monomial = ' '.join(tokens)
    if monomial.startswith('lambda_sd^(c)'):
        return [(Fraction(sign), monomial)]
    matched = re.fullmatch(r'lambda_([dsb])\^\(c\)(\^\*)?', monomial)
    conjugated = bool(matched and matched[2])
    flavor = matched[1] if matched else None
    if flavor is None and len(tokens) == 2:
        for q in 'dsb':
            if set(tokens) == {f'V_c{q}^*', f'V_u{q}'}:
                flavor = q
                break
            if set(tokens) == {f'V_c{q}', f'V_u{q}^*'}:
                flavor, conjugated = q, True
                break
    if flavor == 'b':
        return [] if approximation == 'lambda_b_zero' else [(Fraction(sign), 'lambda_b^(c)' + ('^*' if conjugated else ''))]
    if flavor in ('d', 's'):
        star = '^*' if conjugated else ''
        terms = [(Fraction(sign * (-1 if flavor == 'd' else 1)), 'lambda_sd^(c)' + star)]
        if approximation == 'full':
            terms.append((-Fraction(sign, 2), 'lambda_b^(c)' + star))
        return terms
    return [(Fraction(1), expression)]



def retains_column(choices, column):
    """Whether one superset source column belongs to the chosen contributions and breaking order."""
    if choices['su3_breaking'] == 'none' and int(column['sector'].get('breaking_order', 0)):
        return False
    return retains_source(choices, column['sector'], column['topology_origin'])


def _option_rows(global_basis, choices):
    """The option's kept superset columns and its CKM-projected amplitude rows."""
    columns = global_basis['columns']
    kept = {j for j, column in enumerate(columns) if retains_column(choices, column)}
    approximation = ckm_approximation(choices)
    rows = {}
    for row in global_basis['amplitude_rows']:
        entries = {j: {c['radicand']: Fraction(c['numerator'], c['denominator']) for c in value}
                   for j, value in row['entries'] if j in kept}
        if not entries:
            continue
        channel, wave, monomial = row['key']
        for factor, projected in project_ckm_terms(monomial, approximation):
            target = rows.setdefault((channel, wave, projected), {})
            for j, value in entries.items():
                merged = dict(target.get(j, {}))
                for radicand, coefficient in value.items():
                    merged[radicand] = merged.get(radicand, Fraction(0)) + factor * coefficient
                merged = {r: c for r, c in merged.items() if c}
                if merged:
                    target[j] = merged
                else:
                    target.pop(j, None)
    return kept, approximation, [row for row in rows.values() if row]


def option_basis(global_basis, choices):
    """Independent physical parameters of one option: the exact rank of its projected superset columns.

    The superset proof of IRA = TDA covers every option, so no projection is proved again.
    """
    from su3_amplitude_projection import exact_column_basis
    columns = global_basis['columns']
    kept, approximation, rows = _option_rows(global_basis, choices)
    pivots, reduction = exact_column_basis(rows)
    return {'columns': columns, 'pivots': pivots,
            'source_to_independent': [[{'column': j, 'coefficient': [
                {'radicand': r, 'numerator': c.numerator, 'denominator': c.denominator}
                for r, c in sorted(value.items())]} for j, value in sorted(row.items())] for row in reduction],
            'kept_columns': sorted(kept), 'ckm_approximation': approximation,
            'theory_choices': copy.deepcopy(choices), 'active_heavy': global_basis['active_heavy']}


def sector_parameter_counts(global_basis, choices):
    """Each Hamiltonian sector's own independent flavor parameters in one option: the rank of its columns alone.

    A sector is one irrep (every triplet is one H(3)) at one breaking order. Sectors may overlap, so their
    counts can add up to more than the option's total rank.
    """
    from su3_amplitude_projection import exact_column_basis
    columns = global_basis['columns']
    kept, _, rows = _option_rows(global_basis, choices)
    groups = {}
    for j in kept:
        sector = columns[j]['sector']
        irrep = str(sector['hamiltonian_irrep'])
        groups.setdefault(('3' if irrep.startswith('3') else irrep, int(sector.get('breaking_order', 0))), set()).add(j)
    counts = []
    for (irrep, order), subset in groups.items():
        restricted = [kept_row for kept_row in ({j: v for j, v in row.items() if j in subset} for row in rows) if kept_row]
        pivots = exact_column_basis(restricted)[0] if restricted else []
        flavors = len({columns[j]['base_id'] for j in pivots})
        if flavors:
            counts.append({'hamiltonian_irrep': irrep, 'breaking_order': order, 'flavor_parameters': flavors})
    return sorted(counts, key=lambda row: (row['breaking_order'], ('3', 'bar6', '15').index(row['hamiltonian_irrep'])
                                           if row['hamiltonian_irrep'] in ('3', 'bar6', '15') else 9))

