# Integrated Module 0--12 Pipeline

## Contents

1. Execution surface and authority
2. Stage order and live state
3. Resource and worker policy
4. Progress and report statements
5. Formal Module 10 artifacts
6. Host appendix: Codex | Claude Code

## 1. Execution surface and authority

Run Modules 0–12 only through `run_integrated_pipeline(...)`, which the generated
`module10_run.py` entry calls. It runs each module's producer once, in order, in one
live Python process; the scientific implementations are importable Python modules,
so process workers run top-level functions.

For a supplied SPEC, use this maintained call directly; fill the current input,
output directory, date and resolved runtime resources. Do not reconstruct the
driver, write temporary protocol tools, probe imports repeatedly, or read all
private-module theory references. Scientific changes follow SKILL's module
reading route; the main agent reads Module 10 science once, and workers reuse
their generated warm context.

### SPEC input

Pass this closed envelope as `spec`:

```python
spec = {
    "schema": "su3-module9-run-input",
    "flavor_spec": flavor_spec,
    "spin_kinematics": spin_declaration,
    "theory_choices": theory_choices,
}
```

Modules 0–9 build the superset and Module 10 delivers its superset result; all questions
belong to Module 11 (`module11_inputs_required`, after Module 10). A run input's optional
`theory_choices` is shown there as a pre-answer. The four charm contribution options are:
(1) `tree_level_lambda_b_zero`, (2) `tree_level`, (3) `tree_and_loops`, (4) `custom`.
Bottom offers (2), (3), (4). The breaking choice is `none` or `first_order`; the
parameter type is `complex` or `real`. For custom, the user specifies `operator_sources`,
`topology_classes` and/or `ckm_approximation`; do not choose these for them.
`operator_sources` uses the compiler's operator IDs, for example
`O-12[c_to_q1_u_q2bar]`, not coefficient namespace identifiers.
The numerical-input question remains in Module 11. The answers are model
inputs, not supplied amplitudes or expected results.

Use these existing definitions when constructing the input. Field admission and
normalization remain in their implementations, invoked by the maintained entry
at the existing producer boundaries.

| Input | Definition |
|---|---|
| Envelope and `spin_kinematics` declaration | [`module9_flavor_spin.py`](../scripts/module9_flavor_spin.py): `_resolve_run_input`. The spin schema is `su3-module9-spin-kinematics-declaration`; required fields and the optional `parent_density` / `phase_space_chart` are defined there. |
| `theory_choices` | [`su3_hamiltonian_scope.py`](../scripts/su3_hamiltonian_scope.py): `validate_theory_choices` and `resolved_run_input`. Required: `amplitude_scope`, `su3_breaking`. Custom fields: `operator_sources`, `topology_classes`, `ckm_approximation`. These choices are fixed before Hamiltonian projection and inherited downstream. |
| `flavor_spec` root and `process` | [`su3_common.py`](../scripts/su3_common.py): `PROCESS_SPEC_ROOT_KEYS`, `PROCESS_INPUT_KEYS`, `validate_process_external_schema`. |
| Ordered `process.initial_particles` / `final_particles` and their `valence` | [`su3_common.py`](../scripts/su3_common.py): `PARTICLE_INPUT_KEYS`, `VALENCE_SLOT_INPUT_KEYS`, `validate_process_external_schema`; [`universal_wick_tda.py`](../scripts/universal_wick_tda.py): `normalize_external_particles`, `_initial_particles`, `_final_particles`, `_slot_from_raw`. A parent contains its decaying heavy quark and no heavy antiquark, final particles contain neither; only the declared mode is a target, never its charge conjugate. |
| `hamiltonian` / `theory_scope` | [`weak_operator_compiler.py`](../scripts/weak_operator_compiler.py): `HAMILTONIAN_INPUT_KEYS`, `THEORY_SCOPE_INPUT_KEYS`, `normalize_theory_scope`. |
| `theory_scope.su3_breaking` | Resolved from `theory_choices.su3_breaking`; `"none"` has the same normalized lower-level representation as omission, and `"first_order"` builds one spurion sector. Module 11 does not change this choice. |
| Spin `parent`, ordered `daughters`, density, daughter roles and chart | [`module8_spin_kinematics.py`](../scripts/module8_spin_kinematics.py): `_PARTICLE_RECORD_KEYS`, `_PHASE_SPACE_CHART_INPUT_KEYS`, `_normalize_parent_density_input`, `_normalize_daughter_spin_roles`, `_derive_spin_handoff_from_input`; physical meanings follow [Module 8 input](module8-spin-kinematics.md#1-scope-and-required-input). |

Construct each complete external-slot declaration together with its explicit
ordered exchange-group membership. For a declared exchangeable PP pair, both P
slots carry the same `exchangeable_slot_group`; a shared multiplet name alone
does not supply that declaration or a physical Bose projection. The existing
Module 8 input authority rejects incomplete declarations during the normal run.
The integrated path derives registry bindings, integer positions and statistics
through `module9_flavor_spin._prepare_integrated_module8_group_declarations`
and `_run_integrated_module8_spin_run`, which calls the existing
`module8_spin_kinematics._build_spin_kinematics_input` producer.

### Run entry

The integrated call accepts this SPEC, an output directory, an explicit
Module 10 as-of date, `max_workers="all"`, and the
default `memory_fraction=0.75`. Preserve the declared current Module 8, 9, and
10 Python APIs. Do not retain aliases or readers for superseded surfaces.

```python
from _formal_runtime_support import (
    _initialize_module10_run,
    _prepare_module10_workers,
    _build_formal_owner_initialization,
)

startup = _initialize_module10_run(
    spec,
    output_dir=run_directory,
    as_of_date="YYYY-MM-DD",
    run_id=run_id,
    host=host,  # "codex" or "claude"; omitted, it is detected from the environment
    # Required on Codex (bundled runtime); optional on Claude Code (PATH tools, "/root").
    python_executable="/absolute/path/to/python",
    node_executable="/absolute/path/to/node",
    latexmk="/absolute/path/to/latexmk",
    poppler_bin="/absolute/path/to/poppler/bin",
    scheduler_task_path=current_canonical_task_path,
    experimental_database_dir=None,  # defaults to the shared jointly accepted database
)
_prepare_module10_workers(startup, available_worker_slots=worker_budget)
owner_args = _build_formal_owner_initialization(startup)
```

The host is the explicit `host=`, otherwise `codex` when `CODEX_THREAD_ID` is set and
`claude` when `CLAUDECODE=1`; anything else is an initialization error. Initialization
checks the resolved runtime tools, records `startup["host"]`, and generates
`module10_run.py` and the fixed-pool guide `module10_owner_startup.md`, addressed to
the pool owner. Main declares the worker budget once and prepares the pool once; the
host appendix gives the defaults and native primitives. When the run input's mode is in
the experimental database (decided at initialization from its declared registry keys,
spins and parities), no paper is read: `_prepare_module10_workers` declares no worker,
no pool guide, owner or `module10_pool_creation_required` exists, and main only starts
the entry and answers its packets. Main starts the entry with
the configured Python and host system-network permission, keeps consuming its events
and dispatches `owner_args` as the appendix states. The entry constructs the
bridge/transport once and runs the single integrated pipeline with all local compute
workers and memory_fraction=0.75, concurrently with native creation. Live Module 0--10
authorities are serialized only into the run's own [checkpoint](#checkpoints-and-resume). Initialization reads the actual host task-start event once
where the host exposes it; unavailable metadata stays null.

Each main-directed event is one JSON line on the entry's stdout and an immutable
file `module10_main_outbox/<sequence>-<event>.json`; consume each sequence once and
resume after the last handled sequence after a context loss.
`_print_module10_main_events(output_dir, after=N)` prints the events after N.
Main writes each submitted value (definitions, choices, reasons) as a JSON file with its
file tool and passes the loaded file, so source text never enters a quoted shell or
Python literal.

At `module8_observable_definitions_required`, main completes the existing Module 8
derivation and original-literature dictionary through the private handoff described
in [Module 8](module8-spin-kinematics.md#current-run-main-interpretation). Answer it
exactly as before. Module 8 seals its construction and returns without waiting, so
Module 9 and Module 10 discovery (searches, PDG coverage, original downloads) run while
main interprets. Module 10 joins the separately sealed definitions before any reading
(screening, PDG interpretation and Reader acquisition wait for the join), and the
`[Module 8] observable_definitions_sealed` progress line follows. The packet
carries the closed `definition_schema` and `available_refs`; an invalid submission
returns `module8_definitions_invalid` with the single validator's message, and main
corrects and resubmits on the same packet. A cancelled interpretation remains a typed
terminal failure, raised at the join. The spin construction is never rerun.
A mode with four or more final-state particles issues no such packet: its definitions
seal empty at once ([four-body scope](module8-spin-kinematics.md#four-body-scope)).
Main receives module10_source_decision directly, examines the supplied candidates
and source basis, and submits choices with
_formal_runtime_support._submit_module10_source_choices(packet_path, choices=...).
Read each packet separately: `ambiguity_issues` supplies the candidates and
`source_refs` supplies their original evidence. Read `choices_schema` once for
submission. The repeated machine representations in `candidate_sources` need not
be printed again. If the source pages exceed one output, split them by their
existing page references while preserving complete text and coordinates.
It selects the one author-adopted result per observable of a paper, and leaves
user_selection_required only when the paper's evidence cannot decide. Main also receives
module10_paper_fallback directly and uses its supplied reader call.
At `module10_pool_creation_required`, main itself creates the listed workers with the
host's native agent tool and their unchanged spawn_args, all calls in one message, registers each under its
declared worker_id with `_register_module10_worker`, records each declared worker it
could not create with `_record_module10_worker_not_created`, and owns their native
lifecycle and release from then on. Creation trouble is never a run stop: an owner that cannot
create delegates the remainder, and an actually created subset is reduced throughput.
`module10_worker_resume_required` names its recipient: main forwards it to a Codex owner
that still owns the pool, otherwise main resumes the worker itself.
At `module10_document_acquisition_required`, main internally finds and submits the
cited original awaited by a Reader, using the network reference's full-text handoff.
At each `module10_reference_value_required_<n>`, ask the user that one reference question (its options,
the recommended one marked, "Enter my own value" last) and submit `{"option": n}` or
`{"own_value": {central, error_plus, error_minus}}` with `_submit_module11(packet_path, value=...)`.
At `module10_document_access_required`, follow the network reference's
[Formal full text](module10-network-routing.md#formal-full-text) user-help procedure,
including registration of the six-minute reply wait and immediate reply receipt.
Keep consuming the retained entry and processing other independent work while it waits.
In database mode the Module 8 packet also lists the mode file's angular definitions
(`experimental_database_definitions`) as a coverage check after main's ordinary
derivation, and Module 10 issues
`module10_database_convention_required` when the mode file holds angular values: main derives the current Module 8 definitions, compares
each listed database definition (order, axes, normalization, phase, unit) and submits
`{"mappings": [{database_definition_id, project_definition_id, transform, reason}]}`
with `_formal_runtime_support._submit_module11(packet_path, value=...)`.
With four or more final-state particles neither packet is issued; the mode file's
angular values are omitted as `angular_outside_four_body_scope`.
After Module 9 seals, Module 11 issues `module11_pdg_review_required` (main's work,
concurrent with Module 10); after Module 10 it issues `module11_inputs_required`, whose
questions main asks the user as separate questions, in `question_order` (several may be asked
together; none merged or skipped): contributions, SU(3) breaking, real or complex parameters, PDG defaults
or user values and each experimental-value selection. After the last answer,
`module11_observable_definitions_required` asks main to write every Module 10 observable in
partial-wave and Numerical-input symbols. Main answers each through
`_formal_runtime_support._submit_module11(packet_path, value=...)` as the
[Module 11 reference](module11-numerical-theory-binding.md#timing-and-mains-packets)
states; `module11_input_invalid` returns the validator's message for a resubmission
on the same packet. Keep consuming Module 10 events while these wait.
After Module 11, Module 12 issues `module12_fit_analysis_required` (main's analysis of the fit) in
`module12_main/`, answered the same way; see the [least-squares fit](module12-least-squares-fit.md#mains-analysis).
After the last module, the report stage issues `report_layout_required` (`…_draft<n>`) in `report_main/`
until main accepts the layout of the whole report ([report layout](#report-layout)).
At module10_result_ready (published after the report layout), notify the pool owner (or, as pool owner, publish the final
owner_released with the actual created_count; the pages were reviewed in the layout packet),
call `_finish_module10_review(output_dir)` and deliver its
compact summary. A needs_user_query_selection result instead carries its existing
query-selection packet. Delivery waits for neither owner completion nor native
exits. The same entry retains the event receiver until the pool owner has registered
the actually created workers and sent its final owner_released event. A failed receiver
instead ends after main has applied cancellation and closed session waits. On entry
failure or user stop, have the pool owner close its creation branch through the existing
cancel path (`_stop_module10_run`, then native interruption), then consume the original
entry terminal and interruption report.
Runtime files contain only current input, startup parameters and current-run records.
Use the resolved runtime paths in initialization. Host-event/startup output covers
creation; operational_timing.jsonl becomes available when the maintained driver starts.

Detailed Module 10 responsibilities have one owner:

- [`module10-network-routing.md`](module10-network-routing.md) owns transport,
  host-capacity discovery, READY/ACTIVE/LEASED lifecycle, assignment/claim,
  adapter protocol, progress, timing, cancellation, and cleanup.
- [`module10-experimental-observables.md`](module10-experimental-observables.md)
  owns whole-paper interpretation, target querying, source-page provenance,
  scientific correction, observable binding, preferred-value selection, and
  paper scientific no-measurement and genuine-unresolved semantics.
- [`machine-output-and-streaming-export.md`](machine-output-and-streaming-export.md)
  owns export schemas, streaming output, validation, and rendering boundaries.

This file does not restate those protocols. Their rules remain mandatory.

Every invocation, including one restarted after bootstrap failure, creates a
fresh opaque `run_id`, output directory,
network-response state, bridge, and spool namespace. It imports no prior scientific or evidentiary state. The
separate `workflow_protocol_revision` permits warm reuse of already-loaded rule
context only. A revision mismatch causes one full rule reload; reuse never
turns prior scientific or evidentiary state into current-run input.

Append operational events to `output_dir/operational_timing.jsonl` and return
that path with the event list. Record driver/bootstrap, module, worker-state, PDF, and the four Module 10 phase latencies defined by the
network-routing authority. Operational timing is not part of the scientific
result or export bundle.

Place bridge/transport construction and the pipeline call under
`if __name__ == "__main__":` so multiprocessing bootstrap cannot re-enter the
scientific driver.

## 2. Stage order and live state

Execute exactly:

```text
Module 0 -> 1 -> 2 -> 3 -> 4 -> 5 -> 6 -> 7 -> 8 -> 9 -> 10 -> 11 -> 12
```

Use one Python interpreter for the full sequence. Keep the Module 0 authority,
Module 8 handle, Module 9 index, and Module 10 controller live. Do not
serialize, copy, reload, or reconstruct them between modules. Finish each
producer once and pass only its existing live result or boundary authority to
the next stage.

The Module 10 execution protocol changes no Module 4 rule, implementation, render,
or failure boundary.

The graph core belongs to Module 3. The source-irrep inventory needs Module 5
orientation ranks, so finalize and display it in Module 5 without reopening
Module 3.

Stop at the first typed scientific or control-plane failure: its module prints
the blocker as a `failed` progress line and no later module runs. A
source-only Module 10 diagnostic does not itself stop unrelated retrieval.
A technical obstacle remains unclosed until corrected or independently transferred;
it is not a discarded scientific publication. Paper closure follows the three
states in the network correction authority.
This forbids probing another executor or repeating a successful producer; it
does not alter the declared Module 10 network transport policy.

### Scalar structures

A mode with scalar-meson daughters runs once per structure combination: each scalar nonet
in the mode is $q\bar q$ (two valence slots) or $[qq][\bar q\bar q]$ (four), and all slots of one
nonet share it. The declared input is the first combination (all $q\bar q$). After its Module 9 the
runner builds Modules 0--9 of every other combination (`scalar_structure_variants`); their
progress lines name the structure. They share this run's Module 8 interpretation, Module 10
and every answer: main answers each Module 11 packet once, and its single
`module11_inputs_required` lists every structure's inputs (for example $\theta_S$ and $\phi_S$).
Only a packet whose answer cannot apply to another structure is asked again, under the
same name with the structure slug appended; each structure's `module12_fit_analysis_required` is its own.
Module 10's targets and measurements are shared, but each structure rebuilds every target's symbolic theory
binding from its own Module 9 index and mixing (`rebind_structure_result`); a target that vanishes in one
structure binds no amplitude there, so Module 11 sets its values aside.
Each structure binds and fits on its own (`structures/<slug>/module11`, `.../module12`), and the one run report
shows each structure's theory and fit sections under its own heading. A mode
without scalar mesons has one structure and runs as before.

### Checkpoints and resume

Every run keeps what a later change needs, so a changed choice never reruns the modules before it.
After Modules 9 and 10 the runner saves `checkpoints/state.pkl`: every finished module's live output
(the Module 8 handle and the sealed Module 9 index restore themselves), the Module 8 definitions and main's
Module 8 answer (from which a resumed run rebuilds every other scalar structure); a
live run also saves its Module 10 collection and each reference-search round. Every answered packet is
saved as `answers/<packet>.json` with the packet it answered.

To change a choice, start a new run (fresh `run_id` and folder) with
`_initialize_module10_run(..., resume={"from_run": <earlier run folder>, "module": m, "change": [packets]})`:
`m=10` for a reference value (`module10_reference_value_required_<n>`), `m=11` for the theory, numerical-input
or experimental-selection choices (`module11_inputs_required`). Modules before `m` are restored, not rerun,
and print `restored` progress lines; no paper is read and no worker pool is created. Each later packet whose
content is unchanged takes its saved answer (`[Answer] reused` line); a packet named in `change` or with
changed content is asked again, carrying its `previous_answer`, and main asks the user only the questions
being changed. The report layout is always reviewed again.

## 3. Resource and worker policy

### Scientific producers

Never overlap scientific module producers. Within one producer, dispatch only
independent work units and merge them in original canonical order.

- Set every BLAS/OpenMP thread count to one before importing NumPy.
- `max_workers="all"` means the detected logical-core count.
- Limit the whole process family to the selected memory fraction, normally
  75 percent of physical memory.
- Use the minimum of logical cores, independent task count, and the
  memory-derived worker count.
- Close each scientific process pool and release temporary matrices, work
  units, result files, and process-derived caches before the next module.

The current bounded parallel regions remain Module 2 unique IRA bases, Module
5 unique streamed TDA work units, Module 6 compact comparison cases, and Module 7
structural (sector) cases.
Module 5 large inputs and results stay file-backed. Module 6 workers receive
only the current case's compact Module 2/5 authorities. A Module 7 worker
receives one structural sector's file-backed inputs (its KPW-reduced graph, the
shared raw/KPW IRA enumeration and post-KPW panel groups) and evaluates that
sector's KPW case; first-order breaking sectors start first. Graph quotient,
atlas assembly, KPW structural grouping and merge (case IDs, source
realizations, sector consistency), component census, runtime seal, and
cross-stage commits remain serial because they own global identity or
deterministic merge order. Do not copy a large authority merely to occupy an
idle core.

### Paper-worker startup and capacity

Apply the sole startup, actual-capacity and worker-lifecycle instructions in
[`module10-network-routing.md`](module10-network-routing.md#run-and-worker-allocation).
They also own error-only messages, responsible-role correction and independent transfer. This execution
entry point adds no worker instructions or separate capacity policy.

Module 10 retains its existing bounded concurrent system-HTTPS transport and
may pipeline independent main-body acquisition with semantic reading. No
paper-worker scheduling change modifies network access, source eligibility,
PDF admission, or the exactly-once text-extraction rule.

## 4. Progress and report statements

Each module prints one English progress line, `[Module N] <status>: <message>`,
when it starts and when it completes or fails; the host relays every line to the
user. Module 10 adds `in_progress` paper counts and Module 8 the
observable-definitions join. The deliverables are the single run report and the
machine files; the pipeline writes no per-module view.

For a multibody mode the report states the `inner_jacobi_s_wave` approximation
(exchangeable slots, then the other mesons, in mutual relative S-wave; only the
last link carries $L$). The finite model is not the general multibody expansion.
Never print an invented wave count. For four or more final-state particles,
Module 0's progress line and the report's multibody statement add the four-body
scope once.

Run-specific inputs, outputs, logs, timings and conclusions are current-run
artifacts. Do not install them with the skill.

### Report layout

The report is laid out once, after the last module, by the report stage
([`run_report.py`](../scripts/run_report.py)) in the run's own `report/` folder; it prints `[Report] started`
and `[Report] completed` progress lines. Module 11 supplies the render of its theory sections and every later module supplies
its own section as `render_section`, a function of the layout; a new module therefore needs no layout
step of its own and is laid out together with the rest.

The layout is main's per-mode judgment. The stage compiles a draft and issues
`report_layout_required` in `report_main/` with the page images, the current settings and `channels`
(each experimental channel block's `channel_record_id`, mathematics and row count): page margin,
the type sizes of the observable definitions and of the SU(3) and later sections, one or two side-by-side
halves for the Numerical inputs, one to three side-by-side blocks for each flavor amplitude table
(a channel's CKM rows stay together) and for the best-fit parameter table, and the experimental table's
type size, column spacing, `No.` width, relative column widths (`Physical channel` may take its content
width), math spacing (normal or compact) and the channel order. The channel order carries no meaning:
where a tall channel block leaves space at a page bottom, main moves a short channel from a few rows
ahead into it; display numbers and Notes follow the shown order. Main reads every page and makes the
report elegant for this mode: each value and equation on one line where the width allows, no line
holding a lone short fragment, no near-empty page or large blank block (fill it by reordering channels),
readable type and balanced columns. A table whose rows fill only part of the line width also leaves a
large blank block: set the Numerical inputs in two halves, a flavor table with short amplitudes and a long
parameter table in two or three blocks. It submits changed settings for another draft (`…_draft<n>`) or
accepts. Settings change presentation only; the accepted draft is the delivered report, with no further edits.

## 5. Formal Module 10 artifacts

Run Module 10 in the same interpreter as Module 9 and with the configured
Python (bundled on Codex). Put the configured Poppler directory containing executable
`pdftotext` and `pdftoppm` on `PATH` before retrieval; a partial wrapper
directory is a startup error. Preserve the configured system-HTTPS access and
all routing rules from `module10-network-routing.md`.

If the sealed Module 9 census has no `in_source_domain_nonzero` row, retain the
existing four-key `su3-module10-query-selection-required` result inside the
minimal typed tail containing only `schema`, `retrieval`, and
`result`, then stop. Do not construct an experimental-selection view, export,
validate, or render that branch.

Build the report's mathematical mode title from Module 0's normalized particle
LaTeX metadata. Pass it to the maintained report producer with no mode-ID parsing.
The maintained runtime first closes experimental discovery. The selected workflow
then searches every reference channel selection needs, asks main the
`module10_reference_value_required_<n>` round packets (main asks the user each reference as its own question, a
round's questions together, roots first; see
[reference values](module10-experimental-observables.md#m10-reference-values)) and completes the
normalization product with the chosen values before sealing the ten-key result. The pipeline
passes that result to the single selection-view projection and two artifact boundaries.  Do not revalidate its paper census,
AI analyses, channel coverage, or scientific records in the pipeline driver.
The export and report boundaries each require
`status.scientific_status=passed`, no public blockers and no unclosed paper.
Source-only access or semantic-publication diagnostics may coexist with this closed
state; they require neither an `ai_analysis` nor an admitted PDF. An actual full-paper
analysis or measurement still requires its admitted main-body original, and measurements
retain their source-analysis and citation requirements. Artifact boundaries validate
those records without introducing a second scientific completion policy.
Deferred numerical mixing inputs do not block closure when the symbolic theory
binding is complete. A target-linked blocker may coexist with continued
retrieval of unrelated papers, but it prevents
`status.scientific_status=passed`; never export or render that partial result.

Call the scientific authority's `select_experimental_values(result)` once and
return its transient view as `module10_experimental_selection_view`.

The report boundary consumes the sealed ten-key result and terminal selection
view exactly once to make one prevalidated render view. The pure renderer then consumes only
that prepared view: it must not retrieve, select, deduplicate, bind theory,
recompute science, repeat schema checks, or reparse decay, token, selection,
and citation structures. Module 10 returns that view as the experimental section of
the run report and writes no TeX/PDF of its own. The run has one report: after the last module the
report stage places the experimental section first, then Module 11's theory sections and every later
module's section (Module 12's fit), and compiles the populated `report/run_report.tex` with
XeLaTeX/latexmk, one compile per layout draft; compile failure keeps that TeX and the short report log
and stops the run for repair.
Main inspects each draft's PDFium page images in the layout packet; the accepted draft's PDF is
the delivery artifact, with no further edits. Editing standalone TeX
uses the editor compilation flow when requested. Then call `_formal_runtime_support._finish_module10_review(output_dir)`
to record actual review completion, write the timing report, and return the
compact completion summary. Return it once to the scheduler for presentation;
the summary includes paths, processed/access-prevented/discarded paper counts,
known technical losses, unclosed papers, actual failure stage, decision counts and timings. Request completion does not
assert correct analysis of every paper. Present this summary and end the task.
Normal progress uses the existing compact lines; do not print the run object. Main
relays each progress line to the user as it arrives and reports each handled event in
one line; the reasoning behind definitions and source decisions lives only in the
submitted files.
No second validation or render pass is part of this tail.

The scientific artifacts are:

```text
module10/machine_bundle/manifest.json
module10/machine_bundle/records.jsonl
report/run_report.tex
report/run_report.pdf
module11/module11_amplitude_tables.json
module11/module11_observable_map.json
module11/module11_option_comparison.json
module12/module12_fit.json
```

The report's compilation log and PDFium page images remain beside the TeX/PDF as
operational output; the accepted layout draft is main's page review, and
`_finish_module10_review` follows it; its summary lists the report. When the run's mode is in the experimental database with no
measurement, Module 11 is skipped (no PDG search or questions) and the report holds
the experimental section's "No experimental measurement" statement alone.

Module 11's numerical map reports its actual `coverage` and `mapping_status`.
Correct Module 11 rule or implementation errors before delivering its complete
map.

The scientific reference owns the four-column experimental table, the machine
statuses and the channel count. The output reference owns artifact shapes and validation.

## 6. Host appendix: Codex | Claude Code

The same skill folder runs under both hosts; only these primitives differ. The
[network appendix](module10-network-routing.md#m10-network-host-appendix)
maps the worker-side primitives.

| Step | Codex | Claude Code |
|---|---|---|
| Rule reads | `_rule_read_calls(..., host="codex")` prints exec cells; run each | `host="claude"` prints `Read <absolute path> offset=a limit=b` lines (≤24 KB, ≤2000 lines); run each with Read |
| Runtime | explicit bundled Python, Node, latexmk and Poppler; `scheduler_task_path` is main's canonical task path | defaults from `PATH` (`python3` with `numpy`, `lxml` and `pypdfium2`, `node`, `latexmk`, the `pdftotext` directory); `scheduler_task_path="/root"` |
| Worker budget | remaining slots after main, the owner and retained reservations | the maximum the host allows after main's other agents; recommended and default 18 (five interfaces, thirteen readers), which fits the default limit of 20 concurrent subagents |
| Entry | start `module10_run.py` and retain its exec session; read events from stdout | Bash with `run_in_background: true` and network access: `<python> module10_run.py > module10_entry.log 2>&1`; one Monitor (re-armed at expiry) on `tail -F module10_entry.log` filtered to `[Module` progress lines, event JSON lines and errors streams progress and events live; `_print_module10_main_events(output_dir, after=N)` catches up after a context loss |
| Pool owner | after run_events_ready, dispatch `owner_args` with native spawn_agent; the owner creates, registers, records events, resumes and releases, or delegates the uncreated remainder to main | main itself: `owner_args` names `module10_owner_startup.md`; `module10_pool_creation_required` follows run_events_ready |
| Physics questions | each decision its own question, in `question_order`; several may be asked together | AskUserQuestion with up to four separate questions per call; a question's free-text answer is its "Enter my own value" box; with more than four options, every option is numbered in the question text, the recommended ones are the buttons, and a typed number is accepted; question text renders neither LaTeX nor Markdown, so its formulas are Unicode (Λc⁺ → pK⁻π⁺, (6.61 ± 0.11)×10⁻²), while chat formulas are LaTeX in `\(...\)` or `\[...\]`, never `$`, and never start with a digit |
| Stop | owner: `_stop_module10_run`, one native snapshot, interrupt active descendants | main: `_stop_module10_run`, then TaskStop for each still-running worker |

On Claude Code, allow the generated worker command
(`<node> <skill>/scripts/module10_worker_cli.mjs`) and main's Python helper calls in the
permission settings so background workers do not stop at permission prompts.
