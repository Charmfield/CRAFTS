"""Joint flavor-wave quotient immediately after graph-local KPW reduction."""
from fractions import Fraction
import copy


def _rational_matrix(values):
    return [[{1: Fraction(x)} if Fraction(x) else {} for x in row] for row in values]


def _identity(size):
    return [[{1: Fraction(1)} if i == j else {} for j in range(size)] for i in range(size)]


def _product(left, right):
    from su3_amplitude_projection import _radical_add, _radical_mul
    result = [[{} for _ in right[0]] for _ in left]
    for i, row in enumerate(left):
        for k, value in enumerate(row):
            if value:
                for j, other in enumerate(right[k]):
                    if other:
                        result[i][j] = _radical_add(result[i][j], _radical_mul(value, other))
    return result


def _serialize(value):
    return [{'radicand': r, 'numerator': c.numerator, 'denominator': c.denominator}
            for r, c in sorted(value.items())]


def complete_post_kpw_physical_basis(report, handoff):
    """Project IRA/TDA separately and seal their equal quotient spaces.

    Selected pairs are preimages in the ordered KPW basis. Module 9 applies
    the physical permutation sum once; this step changes coordinates only.
    """
    from module9_flavor_spin import _generator_words, _finite_wave_action_matrix, _exact_expr
    from su3_amplitude_projection import _radical, _radical_add, _radical_mul, exact_column_basis
    authority = handoff['slot_permutation_authority']
    daughters = handoff['ordered_mode']['daughter_ids']
    waves = handoff['spin_basis']['waves']
    words = _generator_words(len(daughters), authority)
    wave_actions = {
        permutation: [[_radical(_exact_expr(x).serialize()) for x in row] for row in
                      _finite_wave_action_matrix(len(waves), word['generator_records'])]
        for permutation, word in words.items()}
    for case in report['structural_cases']:
        rank = len(case['ira']['minimal_basis'])
        basis = case['tda']['minimal_basis']
        priority = {'tree': 0, 'penguin': 1, 'self_energy': 2}
        pairs = sorted([(w, b) for w in range(len(waves)) for b in range(rank)],
                       key=lambda pair: (priority[basis[pair[1]]['diagram_class']], pair[0], pair[1]))
        column = {pair: i for i, pair in enumerate(pairs)}
        actions = {tuple(sorted(record['particle_swap'])): record for record in case['post_kpw_slot_actions']}
        projected = {}
        reductions = {}
        for side in ('ira', 'tda'):
            rows = [{} for _ in pairs]
            for permutation, word in words.items():
                flavor = _identity(rank)
                for generator in word['generator_records']:
                    if not rank:
                        break
                    swapped = tuple(sorted(daughters[i] for i, j in enumerate(generator['slot_permutation']) if i != j))
                    flavor = _product(flavor, _rational_matrix(actions[swapped][side + '_action']))
                spin = wave_actions[permutation]
                sign = word['statistics_sign']
                for wt, spin_row in enumerate(spin):
                    for ws, spin_value in enumerate(spin_row):
                        if not spin_value:
                            continue
                        for bt, flavor_row in enumerate(flavor):
                            row = rows[wt * rank + bt]
                            for bs, flavor_value in enumerate(flavor_row):
                                if flavor_value:
                                    j = column[ws, bs]
                                    updated = _radical_add(row.get(j, {}), _radical_mul(spin_value, flavor_value), sign)
                                    if updated:
                                        row[j] = updated
                                    else:
                                        row.pop(j, None)
            projected[side] = rows
            reductions[side] = exact_column_basis(rows)
        if projected['ira'] != projected['tda'] or reductions['ira'] != reductions['tda']:
            raise ValueError('post-KPW physical projection broke IRA/TDA equivalence')
        pivots, reduction = reductions['ira']
        def pair_record(pair):
            w, b = pair
            return {'basis_label': case['ira']['minimal_basis'][b]['basis_label'],
                    'tda_basis_label': basis[b]['basis_label'], 'wave_id': waves[w]['wave_id'],
                    'diagram_class': basis[b]['diagram_class']}
        case['physical_basis'] = {
            'stage': 'immediately_after_KPW',
            'wave_selection': handoff['spin_basis'].get('wave_selection', 'two_body_ls'),
            'ordered_pairs': [pair_record(pair) for pair in pairs],
            'independent_pairs': [pair_record(pairs[p]) for p in pivots],
            'source_to_physical_parameters': [
                [{'ordered_pair': j, 'coefficient': _serialize(c)} for j, c in sorted(row.items())]
                for row in reduction],
            'ira_rank': len(reductions['ira'][0]), 'tda_rank': len(reductions['tda'][0]),
            'joined_rank': len(pivots), 'equivalent': True,
            'ira_to_tda': 'identity_on_selected_projected_columns',
            'tda_to_ira': 'identity_on_selected_projected_columns',
            'normalization': 'ordered representatives; the physical permutation sum is applied once in Module 9',
        }
    report['physical_basis_equivalence_passed'] = all(c['physical_basis']['equivalent'] for c in report['structural_cases'])
    return report


def tda_basis_report(report):
    """Adapt independently constructed TDA tensors to the common contraction evaluator."""
    result = copy.deepcopy(report)
    for case in result['structural_cases']:
        case['contraction_basis_origin'] = 'tda'
        case['ira']['minimal_basis'] = [
            {'basis_label': ira['basis_label'], 'linear_combination': [
                {'coefficient_ast': {'op': 'rat', 'numerator': 1, 'denominator': 1},
                 'ira_basis_label': tda['basis_label'], 'contraction_ast': tda['contraction_ast']}]}
            for ira, tda in zip(case['ira']['minimal_basis'], case['tda']['minimal_basis'], strict=True)]
    return result


def complete_source_parameter_basis(ira_template, tda_template, handoff, spin_run, *, active_heavy, theory_choices):
    """Finish the physical-source quotient at Module 7, with separate IRA/TDA expansions.

    The IRA component expansion is retained for Module 9. The temporary TDA
    expansion proves the same full physical amplitude space independently.
    Wilson factors are absorbed into source coefficients. CKM monomials remain
    explicit rows; dependent retained source and spurion columns are combined.
    """
    import module9_flavor_spin as m9
    from su3_amplitude_projection import _radical, _radical_add, _radical_mul, _term_monomial, exact_column_basis
    from su3_hamiltonian_scope import retains_source, ckm_approximation
    prepared, matrices, columns = {}, {}, None
    for side, template in (('ira', ira_template), ('tda', tda_template)):
        boundary = m9._flavor_spin_identity_boundary_certificate(template, handoff)
        seed = m9._enumerate_component_census_seed(template)
        channel_map = m9._expand_physical_channels(template, census_seed=seed,
                                                   flavor_spin_boundary_certificate=boundary)
        lifted = m9._lift_channel_map_to_waves_same_run(channel_map, handoff, spin_run)
        physical = m9._symmetrize_full_amplitude(lifted)
        authority = physical['flavor_lift_authority']
        waves = authority['finite_wave_ids']
        source_metadata = {}
        for geometry in authority['flavor_geometries'].values():
            for term in geometry['terms']:
                source_metadata[term['reduced_coefficient_id']] = term['source_sector_key']
        source_columns = [
            {'base_id': base, 'wave_id': wave, 'sector': source_metadata[base],
             'topology_origin': authority['reduced_coefficient_origins'][base]}
            for base in sorted(source_metadata) for wave in waves
            if wave in authority['reduced_coefficient_wave_support'][base]
            and retains_source(theory_choices, source_metadata[base], authority['reduced_coefficient_origins'][base])]
        priority = {'tree': 0, 'penguin': 1, 'self_energy': 2}
        source_columns.sort(key=lambda c: (priority[c['topology_origin']['diagram_class']],
                                          c['sector'].get('breaking_order', 0), waves.index(c['wave_id']), c['base_id']))
        if columns is None:
            columns = source_columns
        elif columns != source_columns:
            raise ValueError('physical IRA/TDA source columns do not match')
        lookup = {(c['base_id'], c['wave_id']): i for i, c in enumerate(columns)}
        actions = {name: [[_radical(m9._exact_expr(x).serialize()) for x in row] for row in matrix]
                   for name, matrix in physical['wave_runtime_authority']['finite_action_matrices'].items()}
        rows = {}
        for channel in physical['channels']:
            for addend in channel['permutation_addends']:
                action = actions[addend['wave_action_id']]
                for term in authority['flavor_geometries'][addend['flavor_geometry_id']]['terms']:
                    base = term['reduced_coefficient_id']
                    coefficient = _radical(term['exact_flavor_coefficient'])
                    monomial = _term_monomial(term)[0]
                    for ws, source_wave in enumerate(waves):
                        j = lookup.get((base, source_wave))
                        if j is None:
                            continue
                        for wt, target_wave in enumerate(waves):
                            if not action[wt][ws]:
                                continue
                            key = (channel['physical_channel_id'], target_wave, monomial)
                            row = rows.setdefault(key, {})
                            updated = _radical_add(row.get(j, {}), _radical_mul(coefficient, action[wt][ws]), addend['statistics_sign'])
                            if updated:
                                row[j] = updated
                            else:
                                row.pop(j, None)
        matrices[side] = {key: row for key, row in rows.items() if row}
        if side == 'ira':
            prepared = {'boundary_certificate': boundary, 'census_seed': seed, 'channel_map': channel_map}
    if matrices['ira'] != matrices['tda']:
        raise ValueError('physical-source IRA/TDA amplitudes are not equivalent')
    ira = exact_column_basis(matrices['ira'].values())
    tda = exact_column_basis(matrices['tda'].values())
    if ira != tda:
        raise ValueError('physical-source IRA/TDA independent bases are not equivalent')
    pivots, reduction = ira
    basis = {'stage': 'immediately_after_KPW', 'coefficient_convention': 'Wilson-absorbed source coefficients',
             'columns': columns, 'pivots': pivots,
             'source_to_independent': [[{'column': j, 'coefficient': _serialize(c)} for j, c in sorted(row.items())]
                                       for row in reduction],
             # The exact superset amplitude matrix: Module 11 projects it onto each user option.
             'amplitude_rows': [{'key': list(key), 'entries': [[j, _serialize(c)] for j, c in sorted(row.items())]}
                                for key, row in sorted(matrices['ira'].items())],
             'ira_rank': len(pivots), 'tda_rank': len(pivots), 'joined_rank': len(pivots),
             'equivalent': True, 'ira_to_tda': 'identity_on_independent_columns',
             'tda_to_ira': 'identity_on_independent_columns'}
    basis['active_heavy'] = active_heavy
    basis['theory_choices'] = copy.deepcopy(theory_choices)
    basis['ckm_approximation'] = ckm_approximation(theory_choices)
    support = {}
    for p in pivots:
        support.setdefault(columns[p]['base_id'], []).append(columns[p]['wave_id'])
    basis['independent_wave_support'] = support
    channel_map = prepared['channel_map']
    channel_map['global_parameter_basis'] = basis
    prepared['global_parameter_basis'] = basis
    return prepared
