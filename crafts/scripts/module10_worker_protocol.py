"""Executable worker inputs and their generated guides; scientific schemas are supplied by the compiler."""
from copy import deepcopy


DOCUMENT_ACQUISITION_SCHEMA = "su3-module10-document-acquisition"

CANDIDATE_SCREENING_SCHEMA = "su3-module10-candidate-screening"

ROLE_ACTIONS = {"paper": ("screen", "acquire", "read", "pages", "transfer"),
                "interface": ("submit", "pdg", "transfer")}


ACTION_OPERATIONS = {"screen": "screen_candidates", "acquire": "acquire_original", "read": None, "transfer": "transfer",
                     "submit": "publish_claim", "pdg": "interpret_pdg", "pages": "pages"}

# The single per-host worker model table: pool preparation, adapter readiness and
# activation acknowledgements all read it. Claude Code subagents inherit effort.
WORKER_MODELS = {
    "codex": {"interface": {"model": "gpt-6-astra", "reasoning_effort": "xhigh"},
              "paper": {"model": "gpt-6.1-sol", "reasoning_effort": "max"}},
    "claude": {"interface": {"model": "opus", "reasoning_effort": None},
               "paper": {"model": "sonnet", "reasoning_effort": "xhigh"}},
}


def obj(fields, optional=()):
    return {"type": "object", "properties": fields, "required": [k for k in fields if k not in optional], "additionalProperties": False}


def array(item, minimum=0):
    return {"type": "array", "items": item, "minItems": minimum}


def project(schema, *, drop=(), rename=None, optional=()):
    rename = rename or {}
    return obj({rename.get(k, k): deepcopy(v) for k, v in schema["properties"].items() if k not in drop},
               [rename.get(k, k) for k in schema["properties"] if k not in schema["required"] or k in optional])


def pointer(*parts):
    return "/" + "/".join(str(part).replace("~", "~0").replace("/", "~1") for part in parts)


def pointer_parts(path):
    return [part.replace("~1", "/").replace("~0", "~") for part in path[1:].split("/")]


SOURCE_LOCATOR_SCHEMA = obj({"kind": {"enum": ["arxiv", "doi", "pdf_url"]},
                             "locator": {"type": "string", "minLength": 1}})
PUBLICATION_ID_SCHEMA = obj({"kind": {"enum": ["arxiv", "doi"]},
                             "locator": {"type": "string", "minLength": 1}})
ORIGIN_SOURCE_REFS_SCHEMA = array({"type": "integer", "minimum": 1}, 1)
RESOLVED_MEASUREMENT_ORIGIN_SCHEMA = {"oneOf": [
    obj({"kind": {"const": "original"}, "source_refs": ORIGIN_SOURCE_REFS_SCHEMA}),
    obj({"kind": {"const": "restatement"}, "publication": PUBLICATION_ID_SCHEMA,
         "source_refs": ORIGIN_SOURCE_REFS_SCHEMA}),
]}
MEASUREMENT_ORIGIN_SCHEMA = {"oneOf": [*deepcopy(RESOLVED_MEASUREMENT_ORIGIN_SCHEMA["oneOf"]),
    obj({"kind": {"const": "unresolved"}, "reading_issue": {"type": "integer", "minimum": 1}}),
]}
ACQUISITION_SEARCHES_SCHEMA = obj({key: {"type": "string", "minLength": 1}
    for key in ("publisher", "repositories", "author_conference")})
USER_REPLY_WAIT_SECONDS = 360


def build_worker_protocol(science):
    ref = {"type": "integer", "minimum": 1}
    text = science["text"]
    source_ref = {"anyOf":[ref,{"type":"string", "pattern":r"^/issue_decisions/[0-9]+/finding(?:/source_rows/[0-9]+)?$"}]}
    source = project(science["source_row"], drop=("row",))
    source["properties"]["source_ref"]["description"] = (
        "Original segment containing this phrase/formula or table cell, using its delivered source_ref.")
    source["properties"]["line"]["description"] = (
        "Delivered line number where this reported expression or table entry begins. This source segment and line identify the occurrence; reuse the saved row for the same position.")
    source["properties"]["location"]["description"] = (
        "Specific occurrence in that original segment; distinct prose/table locations are separate source rows.")
    source["properties"]["reported"]["description"] = (
        "Local original phrase/formula with this occurrence's value, errors and scale/CL. Supporting yield/efficiency evidence belongs in analysis.")
    source["properties"]["definition"]["description"] = (
        "Original defining phrase/equation only; scientific interpretation belongs in the final analysis.")
    source["properties"] = {key: source["properties"][key]
                            for key in ("reported", "source_ref", "line", "section", "location", "definition")}
    particle = {"anyOf": [science["registered_component"], project(science["source_particle"], optional=("subscript", "excitation", "starred", "prime"))]}
    identity = obj({"parent": particle, "daughters": array(particle,1)})
    finding = project(science["reading_result"], drop=("finding",))
    finding["properties"]["source_lhs"]["properties"].update({"decay":identity, "denominator":identity, "secondary_decays":array(identity,2)})
    finding["properties"]["source_lhs"]["description"] = (
        "Interpreted identity and source-reported numerical forms of this retained estimate; relative forms require denominator. Source ambiguity uses unresolved.")
    finding["properties"]["observable"]["description"] = (
        "Source-reported LHS and explicit defining conventions; retain a source sample label when needed to distinguish measurements.")
    occurrences = {**array(source, 1), "description":
        "Distinct admitted textual locations of this retained measurement. Necessary symbolic expressions remain source evidence and do not create numeric_forms."}
    finding["properties"]["source_rows"] = occurrences
    issue = deepcopy(science["reading_issue"])
    # IDs belong to the draft; the scientific schemas stay unchanged.
    row_input = project(source, optional=tuple(source["properties"]))
    row_input["properties"]["row"] = ref
    finding_input = project(finding, optional=tuple(finding["properties"]))
    finding_input["properties"].update({"finding": ref, "source_rows": array(row_input)})
    additions = {"findings": {**array(finding_input), "description":
        "One finding per author-reported measurement and sample, with its reported forms. Omit finding for a new draft; reuse finding/row IDs for corrections or added locations. Omitted fields retain their values."},
        "delete": {**obj({"findings": array(ref), "rows": array(ref)}, optional=("findings", "rows")),
            "description": "Deleting a finding also deletes its source rows. Use rows to delete individual remaining positions."}}
    analysis = deepcopy(science["reading_analysis"])
    analysis["minItems"] = 0
    analysis["items"]["properties"]["findings"]["items"] = {"anyOf": [ref,
        {"type":"string", "pattern":r"^/findings/(0|[1-9][0-9]*)$"}]}
    analysis["description"] = (
        "Link analysis to saved findings or /findings/0 etc. for new findings. basis cites the original lines needed to explain retained results; do not audit production or reconstruction methods. Explain each inference once. Shared reasoning stays together; unresolved-only analysis may use findings: [].")
    definition_request = obj({
        "finding": ref, "operand": {"enum": ["decay", "observable_definition"]},
        "citation": text, "needed_definition": text,
        "source": deepcopy(SOURCE_LOCATOR_SCHEMA),
        "basis": deepcopy(science["reading_analysis"]["items"]["properties"]["basis"]),
    })
    definition_requests = {**array(definition_request, 1), "description":
        "Request an essential cited decay/angular definition in this assignment; retain saved IDs and incomplete facts/issues. No external relative-BF denominator definition or numerical extraction."}
    reading_definitions = deepcopy(definition_requests)
    reading_definitions["items"]["properties"]["finding"] = deepcopy(analysis["items"]["properties"]["findings"]["items"])
    reading_input = obj({
        "outcome": {"enum": ["no_current_occurrence", "no_relevant_occurrence"],
                    "description": "Required only when no findings or unresolved items remain; the program derives claims_present from saved claims."},
        "summary": {**text, "description": "Brief final conclusions from analysis; no second scientific explanation."},
        **additions, "unresolved": array(issue), "analysis": analysis,
        "definition_requests": reading_definitions},
        optional=("outcome", "summary", "findings", "delete", "analysis", "unresolved", "definition_requests"))
    error = deepcopy(science["numeric_uncertainty"])
    values = [obj(deepcopy(branch["properties"]), optional=branch["defaulted_fields"])
              for branch in science["numeric_input_forms"]]
    value = {"oneOf": values}
    exclusion = obj({"excluded": array(particle, 1)})
    decay = obj({"parent": particle, "daughters": array(particle,1), "dynamics": {"anyOf": [
        {"enum": ["inclusive", "nonresonant"]}, exclusion]}})
    representation_decay = {**decay, "required": ["dynamics"]}
    kaon_operand = obj({"physical_state": {"enum": ["K_S_zero", "K_L_zero"]},
        "stated_fraction": {"type": "string", "pattern": r"^(?:0?\.[0-9]*[1-9][0-9]*|1(?:\.0*)?)$"},
        "daughter_indices": {"type": "array", "minItems": 1, "uniqueItems": True,
            "items": {"type": "integer", "minimum": 0},
            "description": "Zero-based slots in this operand's ordered daughters. Required when more than one flavor kaon is present. stated_fraction is the source-supported JOINT fraction for the selected slots, applied once; never infer independence or square a single-kaon fraction."},
        "basis": deepcopy(science["reading_analysis"]["items"]["properties"]["basis"])}, optional=("daughter_indices",))
    kaon_conversion = obj({"decay": kaon_operand, "denominator": kaon_operand},
                          optional=("decay", "denominator"))
    kaon_conversion["anyOf"] = [{"required": ["decay"]}, {"required": ["denominator"]}]
    representation = obj({"finding": {**source_ref, "description":"Saved finding whose determined identity_bindings are reused. For a null decay/denominator binding, supply its parent and daughters from your interpretation of the original evidence; otherwise supply them only for a correction. Form may differ for a source-reported equivalent expression."}, "form": science["observable_form"],
        "component": {"anyOf": [text, {"type":"null"}], "description":
            "Observable component identifier from your interpretation of the original evidence. If the finding has component_requires_interpretation, submit this field explicitly: the identifier, or null when the observable has none. Signal population and interference explanations belong in scope_description and analysis."},
        "decay": representation_decay, "denominator": representation_decay,
        "secondary_decays": {**array(decay,2), "description": "For a product with multiple scalar-daughter decays, list ALL factors, including repeated daughter occurrences. Omit denominator. Supply each complete identity and dynamics."},
        "definition": science["angular_definition"],
        "role": science["statement_role"],
        "sample": science["sample_role"], "relation": science["estimate_relation"],
        "scope_description": {"anyOf": [text, {"type":"null"}]},
        "kaon_flavor_conversion": {**kaon_conversion,
            "description": "Only source-stated flavor-to-physical-kaon fractions. Declare decay and/or denominator separately with the original lines. Supply source numbers unchanged; the compiler applies numerator fraction / denominator fraction, retaining the original result and conversion note."},
        "source_rows": {**array(source_ref,1), "description":"All saved occurrence rows for this representation, including equivalent source expressions."},
        "numeric_forms": {**array(obj({
            "source_rows": {**array(source_ref,1), "description":"Rows reporting this exact value and errors; generate the value once."},
            "value": value}),1), "description":"Retained numerical results, each encoded once for its exact source rows. Other occurrences and unevaluated symbolic expressions remain source_rows or analysis.basis."}},
        optional=("component", "denominator", "secondary_decays", "definition", "relation", "scope_description", "kaon_flavor_conversion"))
    representation_fields = representation["properties"]
    representation_fields["role"] = {**representation_fields["role"], "description":
        "current_result: author-adopted concluding measurement; cross_check/systematic_variant/intermediate_quantity classify an already saved non-final statement; formation inputs stay in analysis.basis."}
    representation_fields["sample"] = {**representation_fields["sample"], "description":
        "Analysis use only; does not determine final-result status or admission."}
    representation_fields["relation"]["description"] = (
        "A source-supported relation when declared. The group already identifies one estimate; omission does not declare independence.")
    branching = project(representation, drop=("definition",))
    branching["properties"]["form"] = {"enum": ["absolute_branching_fraction", "relative_branching_fraction",
                                                "branching_fraction_product"],
        "description": "branching_fraction_product: primary BF times every reported direct scalar-daughter decay. One factor uses denominator; multiple factors use the complete secondary_decays list, including multiplicity."}
    angular = deepcopy(representation)
    angular["properties"]["form"] = {"enum": ["angular_distribution", "spin_density_response"]}
    unrelated_lhs = deepcopy(finding["properties"]["source_lhs"])
    unrelated_lhs["properties"]["forms"] = array({"enum": [*science["observable_form"]["enum"], "other_reported_function"]}, 1)
    unrelated = obj({"finding": ref, "disposition": {"const": "unrelated"},
        "source_lhs": {**unrelated_lhs, "description": "Interpreted source identity and actual form. other_reported_function denotes a composite or other non-requested quantity, never a BF factor inside it."},
        "outside_research_scope": {"const": True, "description": "Declare only when the source-defined measured population is outside the skill's research scope, even if its decay name matches a target."},
        "reason": {**text, "description": "Your source-based conclusion that this identity/form or measured population is outside the research targets and has no retained form of the same estimate. Reuse saved evidence; do not copy values or pages."}}, optional=("outside_research_scope",))
    representation = {"oneOf": [branching, angular, unrelated]}
    query = {"oneOf": [
        obj({"form": branching["properties"]["form"], "component": text, "decay": decay, "denominator": decay, "secondary_decays": array(decay,2)}, optional=("component", "denominator", "secondary_decays")),
        obj({"form": angular["properties"]["form"], "component": text,
             "decay": decay}, optional=("component",))]}
    issue_meaning = {"reading_issue":ref, "resolution":{"const":"unresolved"},
                     "family":science["observable_family"], "queries":array(query,1),
                     "findings": {**array(ref,1), "description":
                         "Saved findings whose interpretation remains unresolved. Retain their original facts; these are not normalized target measurements. Omit for a numerical candidate dispute or an issue without saved findings."},
                     "source_rows": {**array(ref,1), "description":
                         "For a genuine numerical disagreement within one measurement: the complete set of its saved numerical source rows. This explicitly delegates that issue to the candidate decision; a distinct semantic problem omits this relation."}}
    basis = deepcopy(science["reading_analysis"]["items"]["properties"]["basis"])
    issue_decision = {"oneOf":[obj(issue_meaning, optional=("source_rows", "findings")),
        obj({"reading_issue":ref, "resolution":{"const":"unrelated"},
             "source_lhs":unrelated_lhs, "outside_research_scope":{"const":True}, "reason":text, "basis":basis}, optional=("outside_research_scope",)),
        obj({"reading_issue":ref, "resolution":{"const":"resolved"},
             "finding":{"anyOf":[ref, finding]}, "reason":text, "basis":basis})]}
    issue_decision["description"] = (
        "One explicit decision per reader issue. Retain a genuine target-linked ambiguity, "
        "or explain its source-supported correction with basis. "
        "Resolved associates known facts with an existing finding or supplies missing source facts; it does not choose a numeric candidate. "
        "its representations use /issue_decisions/0/finding and /issue_decisions/0/finding/source_rows/0 references. "
        "The program supplies IDs. Empty arrays do not declare a negative conclusion.")
    estimate = obj({"representations": array(representation,1),
        "sample_identity": obj({"label": text, "basis": basis}),
        "origin": {**deepcopy(MEASUREMENT_ORIGIN_SCHEMA), "description":
            "Required for retained numerical groups. original: this publication reports the measurement, citing saved source_refs; restatement: the same measurement belongs to the identified publication, citing saved source_refs; unresolved: link its existing ownership reading_issue. Publication type and absent citations do not decide origin. Reuse the Reader's saved analysis; do not repeat it."}},
        optional=("origin", "sample_identity"))
    source_definition = obj({"row": ref, "definition": text,
        "basis": deepcopy(science["reading_analysis"]["items"]["properties"]["basis"])})
    batch = obj({"source_estimate_groups": array(estimate), "issue_decisions": array(issue_decision),
        "source_definitions": {**array(source_definition), "description": "For an explicit angular definition, reuse its signed expression on a cited numeric-form row, or supply it here in the same submit with the defining page/lines as basis. One existing row per numeric form suffices; retain row facts, positions and the original definition."},
        "summary": {**text, "description":"When changing the reader's scientific interpretation, explain the changed conclusion and the original-source basis once. Otherwise retain the reader's analysis without rewriting it."}},
        optional=("issue_decisions", "summary", "source_definitions"))
    batch["anyOf"] = [
        {"properties":{"source_estimate_groups":{"minItems":1}}},
        {"required":["issue_decisions"],"properties":{"issue_decisions":{"minItems":1}}},
    ]
    interface = {"batch": batch, "estimate": estimate, "representation": representation,
        "unrelated": unrelated,
        "numeric_form": representation_fields["numeric_forms"]["items"], "decay": decay,
        "exclusion": exclusion, "value": value, "error": error,
        "query": query, "issue_decision": issue_decision, "source_definition": source_definition}
    submit_input = deepcopy(batch)
    submit_input["properties"]["definition_requests"] = definition_requests
    submit_input["required"] = []
    submit_input.pop("anyOf", None)
    group_input = submit_input["properties"]["source_estimate_groups"]["items"]
    group_input["properties"]["group"] = {**ref, "description": "Saved group only; omit to create a new estimate group."}
    for branch in group_input["properties"]["representations"]["items"]["oneOf"]:
        branch["properties"]["representation"] = {**ref, "description": "Saved assignment-wide representation ID; omit for a new representation."}
    group_input["properties"]["representations"]["items"]["oneOf"].append(obj({"representation": ref}))
    submit_input["properties"]["delete"] = obj({"representations": array(ref)})
    submit_input["description"] = (
        "Omit group/representation to create; explicit IDs must already be saved. Representation IDs are unique within this assignment. "
        "Put a saved representation in another group to move it: a bare representation ID preserves its scientific object; "
        "a correction supplies its complete original scientific type. Delete only named mistaken representations through delete.representations. "
        "Other saved objects and IDs remain unchanged; one ID appears at most once per input.")
    actions = {
        "screen": {"schema": obj({"decisions": array(obj({
            "candidate_id": text, "decision": {"enum": ["read_full_text", "exclude"]},
            "reason": text}, optional=("reason",)), 1)}),
            "purpose": "Judge each supplied candidate once from its original metadata and current target catalog. Exclude only clearly unrelated or clearly non-current experimental sources, with a brief source-based reason. Otherwise read_full_text; no measurements or numerical choices belong here."},
        "pdg": {"schema": obj({"interpretation":{"oneOf": [
            obj({"outcome":{"const":"defined"}, "decay":decay, "denominator":decay, "secondary_decays":array(decay,2),
                 "reason":text}, optional=("denominator", "secondary_decays")),
            obj({"outcome":{"const":"needs_rule_update"}, "reason":text})]}}),
            "purpose": "Interpret the supplied official PDG quantity definition and its qualifications. Declare each operand's identity and full scientific scope; a local subsystem qualification does not establish a scope for the whole decay. Use needs_rule_update if the actual definition cannot be represented by the supplied target scope vocabulary. Do not extract, calculate or choose numerical values."},
        "read": {"schema": reading_input,
            "purpose": "Complete the delivered paper. Retained findings/issues go to the interface; an explicit no-result outcome completes the paper directly. Summary is required; saved claims require analysis. Correct only affected facts using their saved references."},
        "submit": {"schema": submit_input,
            "purpose": "Settle the measurement relationships from the original evidence and linked reader analysis, then encode them once. Declare numerical representations and unrelated dispositions; the compiler binds identities and estimate groups. Group the same estimate and reuse its saved locations. For an established angular relation the contract cannot express, submit definition_match_state=needs_rule_update and its rule_update_reason with the saved representation; the main handles this technical gap."},
        "transfer": {"schema": obj({"reason": text}),
            "purpose": "Report why this paper cannot be continued in this reader context. Transfer is an intermediate operation; one other reader, or else the main agent, independently analyzes the original paper."},
        "pages": {"schema": obj({"source_refs": array(ref,1)}),
            "purpose": "Request needed visuals together by the delivered source_ref (one request per paper); inspect the images, then continue the current reading."},
    }
    actions["acquire"] = {"schema": {"oneOf": [
        obj({"action": {"const": "fetch"}, "url": text, "format": {"enum": ["pdf", "html", "xml"]},
             "body_xpath": text}, optional=("body_xpath",)),
        obj({"action": {"const": "user_help_required"}, "reason": text,
             "searches": {**deepcopy(ACQUISITION_SEARCHES_SCHEMA), "description":
                 "Completed effective searches in each independent source class: the actual query/entry and outcome, reusing previous attempts. Three URLs or formats at one publisher are one class."}})]},
        "purpose": "Find the exact original without format priority; first usable PDF, complete HTML or article XML ends acquisition. Request user help only after all three independent source classes have been effectively searched without full text."}
    for name, action in actions.items():
        action["operation"] = ACTION_OPERATIONS[name]
        action["type"] = "Reading" if name == "read" else name.title()
    actions["read"]["unit_schemas"] = {"findings": finding, "source_row": source}
    return {"actions": actions, "interface_types": interface, "definition_requests": definition_requests}


OPERATION_PAYLOADS = {
    "publish_claim": {"submission": "object", "draft_references": "array", "definition_requests": "array"},
    "transfer": {"reason": "text"},
    "input_error": {"origin": "object", "message": "text", "field_errors": "array", "saved": "array", "reading_draft": "object|null"},
}


def request_origin(operation, payload, *, phase, interface_active):
    """Capture the originating action and stage at the request boundary."""
    if operation == "input_error" and isinstance(payload, dict) and isinstance(payload.get("origin"), dict):
        return dict(payload["origin"])
    if not isinstance(operation, str) or operation not in {"acquire_original", "screen_candidates", "finish_reading", "publish_claim", "pages", "transfer"}:
        return {"action": "submit" if interface_active else "read",
                "stage": "interface" if interface_active else phase}
    action = {"acquire_original": "acquire", "screen_candidates": "screen", "finish_reading": "read", "publish_claim": "submit"}.get(operation, operation)
    return {"action": action, "stage": "final" if operation == "finish_reading"
            else "interface" if interface_active else phase}


def available_operations(phase, *, interface_active, pages_requested):
    return {"acquire_original": phase == "acquisition", "screen_candidates": phase == "screening",
        "pages": not interface_active and phase == "reading" and not pages_requested,
        "finish_reading": not interface_active and phase in {"reading", "claim"},
        "publish_claim": interface_active and phase in {"reading", "claim"},
        "input_error": phase != "terminal", "transfer": phase != "terminal"}
