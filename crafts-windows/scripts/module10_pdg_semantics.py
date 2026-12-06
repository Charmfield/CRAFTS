"""Complex official PDG definitions through the existing numerical interface."""
from dataclasses import dataclass
from uuid import uuid4

from module10_semantic_reader import (
    _WORKER_PROTOCOL, _validate_schema_node, _compile_identity, _compile_dynamics,
    SemanticSubmissionShapeError, _ClaimNonAdmission,
)


@dataclass(frozen=True)
class PdgDefinitionOutcome:
    request_id: str
    source_id: str
    definition: dict | None
    reason: str


def compile_pdg_definition(payload, component_ids):
    """Validate AI declarations; do not reinterpret the source description."""
    _validate_schema_node(payload, _WORKER_PROTOCOL['actions']['pdg']['schema'], '')
    value = payload['interpretation']
    if value['outcome'] == 'needs_rule_update':
        return None, value['reason']
    definition = {}
    for operand in ('decay', 'denominator'):
        if operand not in value:
            continue
        raw = value[operand]
        identity = _compile_identity(raw, component_ids=frozenset(component_ids), pointer=f'/interpretation/{operand}')
        scope, qualifier = _compile_dynamics(raw['dynamics'], component_ids=frozenset(component_ids), pointer=f'/interpretation/{operand}/dynamics')
        if qualifier is not None:
            qualifier = {**qualifier, 'resonance_component_ids':[f'component:{component}' for component in qualifier['resonance_component_ids']]}
        definition[operand] = {'identity':identity, 'scope':scope, 'qualifier':qualifier}
    if 'secondary_decays' in value:
        if 'denominator' in value:
            raise SemanticSubmissionShapeError('use all secondary_decays without denominator', pointer='/interpretation')
        definition['secondary_decays'] = []
        for raw in value['secondary_decays']:
            identity = _compile_identity(raw, component_ids=frozenset(component_ids), pointer='/interpretation/secondary_decays')
            scope, qualifier = _compile_dynamics(raw['dynamics'], component_ids=frozenset(component_ids),
                pointer='/interpretation/secondary_decays/dynamics')
            if qualifier is not None:
                qualifier = {**qualifier, 'resonance_component_ids': [f'component:{c}' for c in qualifier['resonance_component_ids']]}
            definition['secondary_decays'].append({'identity': identity, 'scope': scope, 'qualifier': qualifier})
        definition['relation'] = 'product'
    from scalar_branching_products import valid_scalar_factors
    def signature(operand):
        return {'parent_component_id': operand['identity']['parent_component_id'],
            'daughter_component_multiset': operand['identity']['daughter_component_ids'],
            'dynamical_scope': operand['scope'], 'dynamical_qualifier': operand['qualifier']}
    if 'secondary_decays' in definition:
        if not valid_scalar_factors(signature(definition['decay']), list(map(signature, definition['secondary_decays']))):
            raise SemanticSubmissionShapeError('product factors must match direct scalar-daughter multiplicities', pointer='/interpretation/secondary_decays')
    elif 'denominator' in definition and valid_scalar_factors(signature(definition['decay']), [signature(definition['denominator'])]):
        definition['relation'] = 'product'
    return definition, value['reason']


def interpret_pdg(bridge, inputs):
    from module10_interface_worker_tool import _interface_paths, exchange_interface_job
    from module10_subagent_bridge import _atomic_json, SubagentSemanticCancelled, PaperTransferred
    queue = _interface_paths(bridge._run_id)
    authority = inputs['target_authority']
    context = queue / f"context-{authority['authority_sha256']}.json"
    if not context.exists():
        _atomic_json(context, {'mode_context':authority['mode_context'],
                              'component_id_vocabulary':list(authority.component_ids)})
    assignment_id = f'pdg-{uuid4().hex}'
    packet = {'context_path':str(context), 'pdgid':inputs['pdgid'],
              'source':inputs['source'], 'requested_targets':inputs['requested_targets']}
    errors = []
    path = bridge._spool_dir / f'{assignment_id}.json'

    def require_open():
        if bridge._run_completed or bridge._run_cancelled.is_set():
            raise SubagentSemanticCancelled('PDG interpretation run cancelled')

    def handle(request):
        require_open()
        if request['assignment_id'] != assignment_id:
            raise RuntimeError('PDG operation belongs to another assignment')
        response = {'event':'result', 'assignment_id':assignment_id, 'operation_id':request['operation_id']}
        try:
            if request['operation'] != 'interpret_pdg':
                raise SemanticSubmissionShapeError(request['payload'].get('message', 'Expected the current PDG interpretation action'))
            definition, reason = compile_pdg_definition(request['payload'], authority.component_ids)
            outcome = PdgDefinitionOutcome(inputs['request_id'], inputs['source_id'], definition, reason)
        except (SemanticSubmissionShapeError, _ClaimNonAdmission) as error:
            issues = getattr(error, 'issues', ((error.pointer, error.reason),))
            detail = {'field_errors':[{'json_pointer':p,'machine_reason':r} for p,r in issues]}
            errors.append({'attempt':len(errors)+1, 'submission':request['payload'], **detail})
            _atomic_json(path, {'request_id':inputs['request_id'], 'source_id':inputs['source_id'],
                'pdgid':inputs['pdgid'], 'source':inputs['source'], 'errors':errors})
            response['result'] = {'status':'correction_required',
                'origin':{'action':'pdg','stage':'interface'},
                'error_feedback':{'failure_phase':'interface','detail':detail}}
            return response, None
        # Keep the original input and interpretation until controller consumption.
        _atomic_json(path, {'request_id':inputs['request_id'], 'source_id':inputs['source_id'],
            'pdgid':inputs['pdgid'], 'source':inputs['source'], 'submission':request['payload'],
            'definition':outcome.definition, 'reason':outcome.reason, 'errors':errors})
        with bridge._lock:
            bridge._interface_publications[inputs['request_id']] = path
        response['result'] = {'status':'published',
                              'interface_job_complete':True, 'terminal_written':False}
        return response, outcome

    while True:
        try:
            return exchange_interface_job(queue, {'assignment_id':assignment_id,'pdg_packet':packet},handle,require_open)
        except PaperTransferred:
            require_open()
