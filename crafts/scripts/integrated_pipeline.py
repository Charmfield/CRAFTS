#!/usr/bin/env python
"""The integrated Module 0--12 pipeline: one pass in one live Python process.

The runner calls the existing producers in order and keeps their live
authorities in this process.  It does not copy, serialize, reconstruct, or
independently revalidate a certified scientific construction.  Every stage
prints one English progress line.
"""

from __future__ import annotations

import copy
import itertools
import os
import pickle
import shutil
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Dict

from su3_resource_policy import (
    ResourcePolicy,
    configure_single_thread_numeric_kernels,
)
from _formal_runtime_support import SystemHttpsTransport
from module10_subagent_bridge import SubagentSemanticCancelled

configure_single_thread_numeric_kernels()

from module9_flavor_spin import (
    _build_ordered_flavor_template,
    _declared_operator_source_domain,
    _integrated_private_stage_certificate_digest,
    _prepare_integrated_module0_flavor_run,
    _prepare_integrated_module8_group_declarations,
    _resolve_run_input,
)
from spin_observable_response import FOUR_BODY_SCOPE, angular_observables_in_scope
from module10_producer import produce_module10
from module11_producer import prepare_module11, produce_module11
from render_module10_report import report_channel_rows
from run_report import lay_out_run_report, write_run_report
from module12_producer import produce_module12
from module11_theory_map import topology_support
from operational_timing import OperationalTimingJournal
from module8_9_producer import produce_module8, produce_module9
from project_hamiltonian import flavor_breaking_spurion, project_operator_records
from run_module7_kpw import _run_module7
from run_su3_pipeline import (
    _build_module2_cases,
    _build_module5_cases,
    _build_module6_cases,
    _clear_current_run_scientific_caches,
    _content_fingerprint,
    _module3_source_irrep_inventory,
    _case_label,
    _sector_has_nonzero_projection,
    _source_sectors,
    _su3_breaking_orders,
    _with_breaking_sectors,
)
from universal_wick_tda import (
    _derive_universal_operator_graph,
    _universal_graph_authority,
)
from weak_operator_compiler import (
    _compiled_operator_authority,
    compile_q1_q10_operator_records,
)


LIVE_OUTPUT_SCHEMA = "su3-live-stage-output"


def _print_progress(module: int, status: str, message: str) -> None:
    """One English progress line; the host relays every line to the user."""

    print(f"[Module {module}] {status}: {message}", flush=True)


class _Module8DefinitionsJoin:
    """Module 10's handle on the pending Module 8 observable-definitions authority.

    ``done`` never blocks.  ``join`` returns the sealed authority through the
    runner, which records it once.
    """

    __slots__ = ("_runner",)

    def __init__(self, runner: "_StageRunner") -> None:
        self._runner = runner

    def done(self) -> bool:
        return self._runner._module8_definitions_done()

    def join(
        self, check_cancelled: Callable[[], None] | None = None
    ) -> Mapping[str, object]:
        return self._runner.join_module8_observable_definitions(
            check_cancelled=check_cancelled
        )


# Scalar mesons are built in both structures, q qbar and [qq][qbar qbar], in every run: one structure
# variant per combination over the scalar nonets of the mode.  The variants share Module 10 and every answer.
_SCALAR_STRUCTURES = (("qqbar", r"$q\bar q$", ({"kind": "quark"}, {"kind": "antiquark"})),
                      ("tetraquark", r"$[qq][\bar q\bar q]$",
                       ({"kind": "quark"}, {"kind": "quark"}, {"kind": "antiquark"}, {"kind": "antiquark"})))


def scalar_structure_variants(run_input: Mapping[str, object]) -> list[tuple[str, str, dict]]:
    """(slug, display, run input) for each structure combination; one plain variant without scalar mesons."""

    from su3_particle_registry import MULTIPLET_ALIASES, _multiplet_key

    finals = run_input["flavor_spec"]["process"]["final_particles"]
    families: Dict[str, list[int]] = {}
    for position, particle in enumerate(finals):
        family = MULTIPLET_ALIASES.get(_multiplet_key(particle.get("multiplet")), ("",))[0]
        if family in ("light_scalar_meson", "heavy_scalar_meson"):
            families.setdefault(family, []).append(position)  # one nonet has one structure in all its slots
    if not families:
        return [("", "", dict(run_input))]
    variants = []
    for combination in itertools.product(_SCALAR_STRUCTURES, repeat=len(families)):
        variant = copy.deepcopy(dict(run_input))
        particles = variant["flavor_spec"]["process"]["final_particles"]
        names = []
        for positions, (slug, display, valence) in zip(families.values(), combination):
            for position in positions:
                particles[position]["valence"] = [dict(slot) for slot in valence]
            names.append((particles[positions[0]].get("latex") or particles[positions[0]]["id"], slug, display))
        variants.append(("_".join(f"{name}-{slug}" for name, slug, _ in names),
                         ", ".join(f"${name}$ as {display}" for name, _, display in names), variant))
    return variants


class _SharedAnswers:
    """The first structure's answers; another structure takes the same packet's answer instead of asking again."""

    def __init__(self) -> None:
        self.raw: Dict[str, object] = {}
        self.module8_ready = threading.Event()
        self.module8_raw: object = None
        self.question_parameters: list = []

    def keep(self, ask):
        def asked(name, payload, validate):
            def check(submission):
                value = validate(submission)
                self.raw[name] = submission
                return value
            return ask(name, payload, check)
        return asked

    def reuse(self, ask, slug: str):
        def asked(name, payload, validate):
            if name in self.raw:
                try:
                    return validate(self.raw[name])
                except ValueError:
                    pass  # this structure's packet differs: ask it under its own name
            return ask(f"{name}_{slug}", payload, validate)
        return asked


class _StageRunner:
    """Run Modules 0--12 once, in order, in one live Python process.

    A live output may contain non-copyable, non-serializable authorities and
    stays in this process.
    """

    _STAGE_MESSAGES = {
        0: "The answer-free process input and one shared external-state object are sealed for this live run.",
        1: "The ordered operator inventory is compiled and every source has passed exact Hamiltonian "
           "projection and reconstruction.",
        2: "The topology-independent IRA bases are complete and stable across the producer's finite fields.",
        3: "The global light/heavy Wick graph is sealed before any traditional topology display labels "
           "are consumed downstream.",
        4: "The graph atlas is rendered with its automatic layout checks recorded and is ready for user review.",
        5: "Every physical source-irrep sector has an independently derived graph-to-tensor TDA basis, and "
           "the deferred Module 3 activity inventory is now finalized.",
        6: "Every ordered source-irrep IRA/TDA comparison passed, and the exact current-run objects required "
           "by Module 7 are now bound.",
        7: "Graph-local KPW reduction passed in every structural sector, followed by the joint physical-wave "
           "quotient with IRA = TDA.",
        8: "The spin, measurement, and phase-space authority is bound to the same Module 0 registry, with a "
           "finite wave basis.",
        9: "The post-KPW flavor template is expanded over the complete component census and lifted into the "
           "same-run spin authority.",
        10: "Current experimental evidence and preferred physical-observable values form the four-column "
            "section of the single run report.",
        11: "Every preferred experimental value is an explicit function of the SU(3) reduced amplitudes; the "
            "theory sections are ready for the run report.",
    }

    def __init__(
        self,
        spec: Mapping[str, object],
        *,
        transport: SystemHttpsTransport,
        jobs: int,
        module10_output_dir: Path,
        as_of_date: str,
        latexmk: Path,
        timing_journal: OperationalTimingJournal,
        experimental_database_dir: str | Path | None = None,
        checkpoints: Path | None = None,
        structure: tuple[str, str, dict] | None = None,
        shared_answers: _SharedAnswers | None = None,
    ) -> None:
        self._checkpoints = checkpoints
        # Match the integrated producer's current-run boundary.  Caches remain
        # live for later stages in this same Module 0--12 sequence.
        _clear_current_run_scientific_caches()

        from su3_hamiltonian_scope import resolved_run_input
        variants = [structure] if structure is not None else scalar_structure_variants(resolved_run_input(spec))
        self._structure_slug, self._structure_tex, self._run_input = variants[0]
        self._other_structures = variants[1:]
        self._children: list[_StageRunner] = []
        self._shared_answers = shared_answers if shared_answers is not None else _SharedAnswers()
        self._is_child = structure is not None
        self._spec = spec
        self._jobs = jobs
        self._module10_output_dir = Path(module10_output_dir).resolve()
        self._as_of_date = as_of_date
        self._latexmk = Path(latexmk).resolve()
        from shared_database_location import resolve_experimental_database
        self._experimental_database_dir = resolve_experimental_database(experimental_database_dir, required=False)
        self._transport = transport
        self._timing_journal = timing_journal
        self._outputs: Dict[int, Mapping[str, object]] = {}
        # The Module 8 observable definitions are a separate authority sealed
        # after main's interpretation; Modules 9--10 discovery do not wait.
        self._module8_definitions: Mapping[str, object] | None = None
        self._module8_definitions_failure: BaseException | None = None
        # Module 11 retrieves PDG inputs and asks the numerical-input question while Module 10 runs.
        self._module11_output_dir = (self._module10_output_dir.parent / "structures" / self._structure_slug / "module11"
                                     if self._is_child else self._module10_output_dir.parent / "module11")
        self._report_output_dir = self._module10_output_dir.parent / "report"
        self._module11_thread: threading.Thread | None = None
        self._database_mode: Mapping[str, object] | None = None
        self._database_without_measurement = False
        self._report: Mapping[str, object] = {}
        self._module11_prepared: Mapping[str, object] | None = None
        self._module11_failure: BaseException | None = None

    # Runner state a resumed run needs besides the module outputs.
    _CHECKPOINT_ATTRIBUTES = ("_module8_definitions", "_database_mode", "_database_without_measurement",
                              "_experimental_database_dir")

    def save_checkpoint(self) -> None:
        """Save every finished module's live output and the runner state, so a changed choice resumes here."""

        if self._checkpoints is None:
            return
        self._checkpoints.mkdir(parents=True, exist_ok=True)
        state = {"outputs": {module: {key: value for key, value in output.items()
                                      if not callable(value) and key != "observable_definitions_request"}
                             for module, output in self._outputs.items()},
                 "attributes": {name: getattr(self, name) for name in self._CHECKPOINT_ATTRIBUTES},
                 "module8_answer": self._shared_answers.module8_raw}
        path = self._checkpoints / "state.pkl"
        path.with_suffix(".tmp").write_bytes(pickle.dumps(state, protocol=pickle.HIGHEST_PROTOCOL))
        path.with_suffix(".tmp").replace(path)

    def restore(self, checkpoints: Path, start: int) -> None:
        """Take Modules 0..start-1 from a run's checkpoint; nothing before ``start`` reruns."""

        state = pickle.loads((checkpoints / "state.pkl").read_bytes())
        self._outputs = {module: output for module, output in state["outputs"].items() if module < start}
        for name, value in state["attributes"].items():
            setattr(self, name, value)
        if state.get("module8_answer") is not None:  # another scalar structure rebuilds Module 8 from it
            self._shared_answers.module8_raw = state["module8_answer"]
            self._shared_answers.module8_ready.set()
        if 8 in self._outputs and self._module8_definitions is None:
            # Saved after Module 9 while main's interpretation was still open: issue it again, as Module 8 does.
            from module8_spin_kinematics import (_module8_handoff_same_run, _module8_observable_interpreter,
                                                 _request_observable_definitions)
            with _module8_observable_interpreter(self._interpret_module8):
                request = _request_observable_definitions(*_module8_handoff_same_run(self._outputs[8]["module8_run"]))
            self._outputs[8] = {**self._outputs[8], "observable_definitions_request": request}
        for module in range(start):
            _print_progress(module, "restored", f"Module {module} restored from {checkpoints.parent.parent.name}.")

    def run(self, start: int = 0) -> None:
        """Run Modules ``start``--12 once, in order, then lay out the single run report."""

        if start > 9:
            self._build_other_structures()
            self._start_module11_preparation()
            if start > 10:
                self._share_module10()
        for module in range(start, 13):
            if module == 9:
                from shared_database_location import resolve_experimental_database
                self._experimental_database_dir = resolve_experimental_database(self._experimental_database_dir)
            self._execute_stage(module)
            if module == 9:
                if self._experimental_database_dir is not None:
                    # Found once: Module 10 takes this mode file whole, and Module 11 is skipped when it has no measurement.
                    from module10_database import database_mode_measurement_count, find_database_mode, run_mode_identity
                    self._database_mode = find_database_mode(self._experimental_database_dir,
                                                             run_mode_identity(self.live_output(9)["index"]))
                    self._database_without_measurement = (self._database_mode is not None
                                                          and database_mode_measurement_count(self._database_mode) == 0)
                self._build_other_structures()
                self._start_module11_preparation()
            if module >= 10:
                if module == 10:
                    self._share_module10()
                else:
                    for child in self._children:  # each structure binds and fits on its own
                        child._execute_stage(module)
            if module in (9, 10):
                self.save_checkpoint()
        self._lay_out_report()

    def _build_other_structures(self) -> None:
        """Modules 0--9 of every other scalar structure; they share this run's Module 10 and answers."""

        for structure in self._other_structures:
            child = _StageRunner(
                self._spec, transport=self._transport, jobs=self._jobs,
                module10_output_dir=self._module10_output_dir, as_of_date=self._as_of_date,
                latexmk=self._latexmk, timing_journal=self._timing_journal,
                experimental_database_dir=self._experimental_database_dir, checkpoints=None,
                structure=structure, shared_answers=self._shared_answers)
            child._database_mode = self._database_mode
            child._database_without_measurement = self._database_without_measurement
            for module in range(10):
                child._execute_stage(module)
            self._children.append(child)

    def _share_module10(self) -> None:
        """Module 10 is shared; each other structure binds its targets with its own Module 9 amplitudes."""

        from module10_experimental_math import rebind_structure_result
        for child in self._children:
            child._outputs[10] = {**self._outputs[10], "result": rebind_structure_result(
                self._outputs[10]["result"], child.live_output(9)["index"])}

    def _lay_out_report(self) -> None:
        """Main lays out the single run report once, after the last module has contributed its section."""

        render = self.live_output(11).get("render_report")
        if render is None:
            return  # a query-selection result has no report
        sections = [output["render_section"] for _module, output in sorted(self._outputs.items())
                    if output.get("render_section")]
        for child in self._children:
            theory = child.live_output(11).get("render_theory")
            fit = child.live_output(12).get("render_section")
            if theory is not None:
                sections.append(lambda layout, theory=theory, fit=fit: theory(layout) + (fit(layout) if fit else ""))
        print("[Report] started: The single run report is compiled for main's layout review.", flush=True)
        started = time.perf_counter()
        self._report = lay_out_run_report(
            lambda layout: render(layout, [section(layout) for section in sections], self._report_output_dir),
            ask_main=lambda name, payload, validate: self._transport.ask_main_packet(
                name, payload, validate, folder="report_main"),
            channels=report_channel_rows(self.live_output(10)["report_section"]))
        self._timing_journal.record("report", status="completed", elapsed_seconds=time.perf_counter() - started,
                                    operation="lay_out_run_report")
        print(f"[Report] completed: The single run report is laid out and compiled "
              f"({len(self._report['review_paths'])} pages).", flush=True)

    def _execute_stage(self, module: int) -> None:
        tag = f" (scalar structure: {self._structure_slug})" if self._structure_slug else ""
        _print_progress(module, "started", f"Module {module} producer started{tag}.")
        started = time.perf_counter()
        try:
            output = getattr(self, f"_produce_module{module}")()
            message = self._completion_message(module, output)
        except Exception as error:
            status = "cancelled" if isinstance(error, SubagentSemanticCancelled) else "failed"
            self._timing_journal.record("module", status=status, elapsed_seconds=time.perf_counter() - started,
                                        module=module, operation="produce")
            _print_progress(module, status, str(error))
            raise
        self._timing_journal.record("module", status="completed", elapsed_seconds=time.perf_counter() - started,
                                    module=module, operation="produce")
        self._outputs[module] = output
        _print_progress(module, "completed", message + tag)

    def _completion_message(self, module: int, output: Mapping[str, object]) -> str:
        if module == 0:
            final = output["prepared_input"]["particle_data"].get("final", [])
            return self._STAGE_MESSAGES[0] + ("" if angular_observables_in_scope(len(final)) else " " + FOUR_BODY_SCOPE)
        if module == 10 and output["result"].get("schema") == "su3-module10-query-selection-required":
            return ("The sealed Module 9 census contains no in-source-domain nonzero channel, so Module 10 "
                    "issued no retrieval request.")
        if module in (11, 12) and output["status"] == "not_applicable":
            return str(output["reason"])
        if module == 12:
            if output["status"] == "no_fit":
                return f"No fit: d.o.f. = {output['dof']} <= 0; the run report says so."
            fit = output["fit"]
            return (f"Least-squares fit: chi^2_min/d.o.f. = {fit['chi2']:.2f}/{fit['dof']} = {fit['chi2_per_dof']:.2f}, "
                    f"p = {fit['p_value']:.3g}; the fit section is ready for the run report.")
        return self._STAGE_MESSAGES[module]

    @property
    def report(self) -> Mapping[str, object]:
        return self._report

    def live_output(self, module: int) -> Mapping[str, object]:
        """Return one same-process stage payload without copying it."""

        return self._outputs[module]

    def _check_transport_cancelled(self) -> None:
        if getattr(self._transport, "_aborted", False):
            self._transport.raise_if_aborted()

    def _module8_definitions_done(self) -> bool:
        if (
            self._module8_definitions is not None
            or self._module8_definitions_failure is not None
        ):
            return True
        return bool(self.live_output(8)["observable_definitions_request"].done())

    def join_module8_observable_definitions(
        self, *, check_cancelled: Callable[[], None] | None = None
    ) -> Mapping[str, object]:
        """Join the separate Module 8 observable-definitions authority once.

        Blocks until main's interpretation is sealed (cancellation still
        aborts the wait) and records it.  A
        missing or invalid interpretation re-raises its typed failure.
        """

        if self._module8_definitions is not None:
            return self._module8_definitions
        if self._module8_definitions_failure is not None:
            raise self._module8_definitions_failure
        request = self.live_output(8)["observable_definitions_request"]
        started = time.perf_counter()
        try:
            authority = request.join(
                check_cancelled or self._check_transport_cancelled
            )
        except BaseException as error:
            self._module8_definitions_failure = error
            status = (
                "cancelled"
                if isinstance(error, SubagentSemanticCancelled)
                else "failed"
            )
            self._finish_module8_definitions_join(
                status, time.perf_counter() - started, str(error)
            )
            raise
        self._module8_definitions = authority
        self.save_checkpoint()  # a resume at Module 10 needs the sealed definitions
        self._finish_module8_definitions_join(
            "sealed",
            time.perf_counter() - started,
            "The separate observable-definitions authority is sealed ("
            f"{len(authority['definitions'])} definition{'s' if len(authority['definitions']) != 1 else ''}).",
        )
        return authority

    def _finish_module8_definitions_join(
        self, status: str, waited_seconds: float, message: str
    ) -> None:
        self._timing_journal.record(
            "module8_definitions",
            status=status,
            elapsed_seconds=waited_seconds,
            module=8,
            operation="join_observable_definitions",
        )
        _print_progress(8, f"observable_definitions_{status}", message)

    def _start_module11_preparation(self) -> None:
        """Census, PDG search and the user's choices, concurrent with Module 10."""

        if self._database_without_measurement:
            return

        def prepare() -> None:
            for runner in (self, *self._children):
                try:
                    runner._module11_prepared = prepare_module11(
                        runner.live_output(9)["index"],
                        fetch=self._transport.fetch_https,
                        ask_main=runner._ask_module11,
                        pdftotext=shutil.which("pdftotext"),
                        output_dir=runner._module11_output_dir,
                    )
                except BaseException as error:  # re-raised at the Module 11 join
                    runner._module11_failure = error

        self._module11_thread = threading.Thread(
            target=prepare, name="module11-preparation", daemon=True
        )
        for child in self._children:
            child._module11_thread = self._module11_thread
        self._module11_thread.start()

    def _ask_module11(self, name, payload, validate):
        """Ask main once for all scalar structures: the first keeps its answers, the others take them."""

        if self._is_child:
            return self._shared_answers.reuse(self._transport.ask_main_module11, self._structure_slug)(
                name, payload, validate)
        return self._shared_answers.keep(self._transport.ask_main_module11)(name, payload, validate)

    def _produce_module0(self) -> Mapping[str, object]:
        flavor_spec, spin_declaration = _resolve_run_input(self._run_input)
        (
            ordered_spec,
            permutation_groups,
            authoritative_fingerprint,
            output,
        ) = _prepare_integrated_module0_flavor_run(
            flavor_spec, spin_declaration
        )
        (
            exchangeable_declarations,
            physical_declarations,
            physical_groups,
        ) = _prepare_integrated_module8_group_declarations(
            output,
            permutation_groups,
            spin_declaration,
        )
        return {
            "schema": LIVE_OUTPUT_SCHEMA,
            "module": 0,
            "prepared_input": output,
            "flavor_spec": flavor_spec,
            "spin_declaration": spin_declaration,
            "ordered_flavor_spec": ordered_spec,
            "permutation_groups": permutation_groups,
            "exchangeable_declarations": exchangeable_declarations,
            "physical_declarations": physical_declarations,
            "physical_identical_groups": physical_groups,
            "authoritative_spec_fingerprint": authoritative_fingerprint,
            "theory_choices": self._run_input['theory_choices'],
        }

    def _produce_module1(self) -> Mapping[str, object]:
        module0 = self.live_output(0)
        prepared = module0["prepared_input"]
        if not isinstance(prepared, Mapping):
            raise TypeError("Module 0 live output is malformed")
        compiled = compile_q1_q10_operator_records(
            module0["ordered_flavor_spec"],
            input_authority=prepared["input_authority"],
        )
        compiled_authority = _compiled_operator_authority(compiled)
        records = [
            record
            for record in compiled.get("operator_records", [])
            if isinstance(record, Mapping)
        ]
        from su3_hamiltonian_scope import ckm_approximation, validate_compiled_choices
        choices = module0['theory_choices']
        validate_compiled_choices(choices, records)
        projector_report = project_operator_records(records, ckm_approximation=ckm_approximation(choices))
        if projector_report.get("status") != "complete":
            raise ValueError(
                "Hamiltonian projection/reconstruction failed before Module 2"
            )
        projection_by_source = {
            str(item.get("operator_source")): item
            for item in projector_report.get("sources", [])
            if isinstance(item, Mapping)
        }
        record_ids = [str(record["id"]) for record in records]
        if set(projection_by_source) != set(record_ids):
            raise ValueError("Module 1 projector source inventory is incomplete")
        potential_sector_inputs = [
            (record, sector)
            for record in records
            for sector in _source_sectors(record)
        ]
        sector_inputs = _with_breaking_sectors(
            [
                (record, sector)
                for record, sector in potential_sector_inputs
                if _sector_has_nonzero_projection(
                    sector, projection_by_source[str(record["id"])]
                )
            ],
            compiled["theory_scope"],
        )
        zero_projected_sector_audit = [
            {
                "operator_source": str(record["id"]),
                "hamiltonian_irrep": str(sector.get("label")),
                "reason": (
                    "physical symbolic Module 1 projection is identically zero"
                ),
            }
            for record, sector in potential_sector_inputs
            if not _sector_has_nonzero_projection(
                sector, projection_by_source[str(record["id"])]
            )
        ]
        output = {
            "schema": LIVE_OUTPUT_SCHEMA,
            "module": 1,
            "compiled": compiled,
            "compiled_authority": compiled_authority,
            "records": records,
            "projector_report": projector_report,
            "projection_by_source": projection_by_source,
            "potential_sector_inputs": potential_sector_inputs,
            "sector_inputs": sector_inputs,
            "zero_projected_sector_audit": zero_projected_sector_audit,
        }
        if len(_su3_breaking_orders(compiled["theory_scope"])) > 1:
            # The physical spurion is recorded once; every order-1 sector
            # twin shares it.
            output["su3_breaking"] = compiled["theory_scope"]["su3_breaking"]
            output["spurion"] = flavor_breaking_spurion()
        return output

    def _produce_module2(self) -> Mapping[str, object]:
        module0 = self.live_output(0)
        module1 = self.live_output(1)
        prepared = module0["prepared_input"]
        if not isinstance(prepared, Mapping):
            raise TypeError("Module 0 live output is malformed")
        cases, parallel = _build_module2_cases(
            prepared["particle_data"],
            module1["sector_inputs"],
            module1["projection_by_source"],
            jobs=self._jobs,
        )
        expected_count = len(module1["sector_inputs"])
        if len(cases) != expected_count or any(
            case.get("status") != "complete" for case in cases
        ):
            raise ValueError(
                "Module 2 did not complete every nonzero source-irrep sector"
            )
        return {
            "schema": LIVE_OUTPUT_SCHEMA,
            "module": 2,
            "cases": cases,
            "parallel_execution": parallel,
        }

    def _produce_module3(self) -> Mapping[str, object]:
        module0 = self.live_output(0)
        module1 = self.live_output(1)
        prepared = module0["prepared_input"]
        if not isinstance(prepared, Mapping):
            raise TypeError("Module 0 live output is malformed")
        graph = _derive_universal_operator_graph(
            module0["ordered_flavor_spec"],
            compiled=module1["compiled"],
            compiled_authority=module1["compiled_authority"],
            normalized_particles=prepared["particle_data"],
            particle_authority=prepared["particle_authority"],
            input_authority=prepared["input_authority"],
        )
        if graph.get("schema") != "su3-universal-operator-wick-tda":
            raise ValueError("Module 3 graph producer returned the wrong schema")
        if graph.get("particles") is not prepared["particle_data"]:
            raise ValueError(
                "Module 3 did not consume the shared Module 0 particle object"
            )
        graph_authority = _universal_graph_authority(graph)
        return {
            "schema": LIVE_OUTPUT_SCHEMA,
            "module": 3,
            "graph": graph,
            "graph_authority": graph_authority,
            "source_irrep_inventory": None,
            "source_irrep_inventory_stage": "deferred_until_after_module5",
        }

    def _produce_module4(self) -> Mapping[str, object]:
        graph = self.live_output(3)["graph"]
        from render_tda_tikz import render_tikz_with_layout

        tikz_source, layout_certificate = render_tikz_with_layout(graph)
        return {
            "schema": LIVE_OUTPUT_SCHEMA,
            "module": 4,
            "renderer_status": "rendered_pending_user_review",
            "tikz_source": tikz_source,
            "tikz_source_fingerprint": _content_fingerprint(tikz_source),
            "layout_certificate": layout_certificate,
            "passed": True,
        }

    def _module4_private_status(self) -> Dict[str, object]:
        """Consume the already-issued Module 4 result without replaying it."""

        output = self.live_output(4)
        return {
            "renderer_status": output["renderer_status"],
            "tikz_source_fingerprint": output["tikz_source_fingerprint"],
            "layout_certificate": output["layout_certificate"],
        }

    def _produce_module5(self) -> Mapping[str, object]:
        module1 = self.live_output(1)
        module3 = self.live_output(3)
        module4_status = self._module4_private_status()
        graph = module3["graph"]
        graph_authority = module3["graph_authority"]
        cases, parallel = _build_module5_cases(
            graph,
            module1["sector_inputs"],
            graph_authority=graph_authority,
            jobs=self._jobs,
            parallel_work_dir=None,
        )
        inventory = _module3_source_irrep_inventory(
            graph, module1["sector_inputs"], cases
        )
        expected_count = len(module1["sector_inputs"])
        if (
            len(cases) != expected_count
            or any(case.get("status") != "complete" for case in cases)
            or len(inventory) != expected_count
            or any(row.get("status") != "complete" for row in inventory)
        ):
            raise ValueError(
                "Module 5 did not complete every source-irrep TDA case and inventory row"
            )
        return {
            "schema": LIVE_OUTPUT_SCHEMA,
            "module": 5,
            "cases": cases,
            "parallel_execution": parallel,
            "source_irrep_inventory": inventory,
            "module4_private_status": module4_status,
        }

    def _produce_module6(self) -> Mapping[str, object]:
        module1 = self.live_output(1)
        module2 = self.live_output(2)
        module3 = self.live_output(3)
        module5 = self.live_output(5)
        graph = module3["graph"]
        graph_authority = module3["graph_authority"]
        cases, parallel = _build_module6_cases(
            graph,
            module1["sector_inputs"],
            module2["cases"],
            module5["cases"],
            jobs=self._jobs,
            parallel_work_dir=None,
        )
        compiled = module1["compiled"]
        records = compiled.get("operator_records")
        if not isinstance(records, list):
            raise ValueError("Module 6 lost the compiled operator-record object")
        module2_by_label = {_case_label(case): case for case in module2["cases"]}
        module5_by_label = {_case_label(case): case for case in module5["cases"]}
        for case in cases:
            label = str(case["label"])
            case["module2_prerequisite"] = label
            case["module5_prerequisite"] = label
            case["prerequisites_completed_before_comparison"] = bool(
                label in module2_by_label
                and label in module5_by_label
                and module2_by_label[label].get("status") == "complete"
                and module5_by_label[label].get("status") == "complete"
            )
        expected_count = len(module1["sector_inputs"])
        if (
            len(cases) != expected_count
            or any(case.get("passed") is not True for case in cases)
            or any(
                case.get("prerequisites_completed_before_comparison") is not True
                for case in cases
            )
        ):
            raise ValueError(
                "Module 6 did not pass every ordered source-irrep comparison"
            )
        provisional = {
            "schema": LIVE_OUTPUT_SCHEMA,
            "module": 6,
            "cases": cases,
            "parallel_execution": parallel,
            "module7_records": records,
        }
        provisional["pipeline"] = self._assemble_pipeline_through_module6(
            provisional
        )
        return provisional

    def _assemble_pipeline_through_module6(
        self, module6: Mapping[str, object]
    ) -> Dict[str, object]:
        """Assemble the exact private mapping consumed by Module 7/9 helpers."""

        module0 = self.live_output(0)
        module1 = self.live_output(1)
        module2 = self.live_output(2)
        module3 = self.live_output(3)
        module5 = self.live_output(5)
        prepared = module0["prepared_input"]
        graph = module3["graph"]
        projector = module1["projector_report"]
        certificate = graph.get("completeness_certificate", {})
        answer_audit = prepared["input_authority"]["no_answer_preload_audit"]
        module4_status = module5["module4_private_status"]
        module4_policy_satisfied = (
            module4_status.get("renderer_status") == "rendered_pending_user_review"
        )
        automatic = {
            "operator_compilation_complete": bool(
                isinstance(certificate, Mapping)
                and certificate.get("status") == "complete"
            ),
            "all_operator_sources_projected": (
                projector.get("status") == "complete"
            ),
            "all_projector_reconstructions_exact": (
                projector.get("all_exact_reconstructions_pass") is True
            ),
            "all_projector_irrep_dimensions_match_raw_tensor": (
                projector.get("all_irrep_dimension_checks_pass") is True
            ),
            "single_external_normalization_shared_by_ira_and_tda": (
                graph.get("particles") is prepared["particle_data"]
            ),
            "module2_covers_every_source_irrep": (
                len(module2["cases"]) == len(module1["sector_inputs"])
                and all(
                    case.get("status") == "complete"
                    for case in module2["cases"]
                )
            ),
            "module5_covers_every_source_irrep": (
                len(module5["cases"]) == len(module1["sector_inputs"])
                and all(
                    case.get("status") == "complete"
                    for case in module5["cases"]
                )
            ),
            "module3_inventory_finalized": (
                len(module5["source_irrep_inventory"])
                == len(module1["sector_inputs"])
                and all(
                    row.get("status") == "complete"
                    for row in module5["source_irrep_inventory"]
                )
            ),
            "all_module6_comparison_cases_pass": (
                len(module6["cases"]) == len(module1["sector_inputs"])
                and all(
                    case.get("passed") is True
                    and case.get("prerequisites_completed_before_comparison")
                    is True
                    for case in module6["cases"]
                )
            ),
            "answer_preload_audit_passes": answer_audit.get("passed") is True,
            "module4_policy_satisfied": module4_policy_satisfied,
        }
        execution_order = [
            "recursive_no_answer_audit",
            "external_particle_normalization",
            "operator_compilation",
            "hamiltonian_projection_and_reconstruction",
            "module2_independent_ira",
            "universal_graph_generation_and_source_compatibility",
            "module4_graph_rendering_layout_and_readback",
            "module5_graph_tensor_rank",
            "module3_source_irrep_inventory_finalization",
            "module6_ira_tda_comparison",
        ]
        return {
            "schema": "su3-universal-pipeline",
            "status": (
                "pending_user_review"
                if all(automatic.values())
                else "needs_rule_update"
            ),
            "private_stage_statuses": {
                "schema": "su3-private-stage-statuses",
                "module4": module4_status,
            },
            "operator_report": graph["hamiltonian"],
            "hamiltonian_projector_report": projector,
            "zero_projected_sector_audit": module1[
                "zero_projected_sector_audit"
            ],
            "execution_order": execution_order,
            "parallel_execution": {
                "requested_workers": self._jobs,
                "graph_wick_enumeration": (
                    "single global enumeration; T/P/Sigma are derived "
                    "classifications and are not independently re-enumerated"
                ),
                "module2": module2["parallel_execution"],
                "module5": module5["parallel_execution"],
                "module6": module6["parallel_execution"],
            },
            "graph_ast": graph,
            "graph_authority": module3["graph_authority"],
            "module3_source_irrep_inventory": module5[
                "source_irrep_inventory"
            ],
            "module2_ira_cases": module2["cases"],
            "module5_tda_cases": module5["cases"],
            "module6_comparison_cases": module6["cases"],
            "automatic_checks": automatic,
            "no_answer_preload_audit": answer_audit,
        }

    def _produce_module7(self) -> Mapping[str, object]:
        module0 = self.live_output(0)
        module6 = self.live_output(6)
        pipeline = module6["pipeline"]
        if not isinstance(pipeline, Mapping):
            raise TypeError("Module 6 pipeline mapping is malformed")
        if pipeline.get("status") != "pending_user_review":
            raise ValueError("Modules 0--6 did not pass the ordered pipeline gate")
        records = module6["module7_records"]
        # The declared spin construction is independent of flavor/KPW. Build it
        # once here so the joint physical quotient immediately follows KPW.
        if not hasattr(self, "_prepared_module8"):
            self._prepared_module8 = produce_module8(
                module0["prepared_input"], module0["spin_declaration"],
                exchangeable_declarations=module0["exchangeable_declarations"],
                physical_declarations=module0["physical_declarations"],
                physical_groups=module0["physical_identical_groups"],
                interpret_observables=self._interpret_module8)
        module7_report = _run_module7(
            {
                "graph": pipeline["graph_ast"],
                "graph_authority": pipeline["graph_authority"],
                "module6_cases": pipeline["module6_comparison_cases"],
                "records": records,
                "module8_handoff": self._prepared_module8["module8_handoff"],
            },
            jobs=self._jobs,
        )
        if module7_report.get("status") != "pending_user_review":
            raise ValueError("Module 7 KPW report did not pass its boundary gate")
        source_domain = _declared_operator_source_domain(records)
        private_digest = _integrated_private_stage_certificate_digest(
            pipeline, module7_report
        )
        narrow_pipeline = {
            "status": pipeline.get("status"),
            "graph_ast": {
                "particles": pipeline.get("graph_ast", {}).get("particles", {})
            },
            "module2_ira_cases": pipeline.get("module2_ira_cases", []),
            "hamiltonian_projector_report": pipeline.get(
                "hamiltonian_projector_report", {}
            ),
            "declared_operator_source_domain": source_domain,
            "integrated_private_stage_certificate_digest": private_digest,
        }
        narrow_module7 = {
            "status": module7_report.get("status"),
            "structural_cases": module7_report.get("structural_cases", []),
        }
        flavor_template = _build_ordered_flavor_template(
            module0["ordered_flavor_spec"],
            narrow_pipeline,
            narrow_module7,
            permutation_groups=module0["permutation_groups"],
            physical_identical_groups=module0["physical_identical_groups"],
            authoritative_spec_fingerprint=module0[
                "authoritative_spec_fingerprint"
            ],
        )
        from post_kpw_physical_basis import tda_basis_report, complete_source_parameter_basis
        tda_template = _build_ordered_flavor_template(
            module0["ordered_flavor_spec"], narrow_pipeline, tda_basis_report(narrow_module7),
            permutation_groups=module0["permutation_groups"],
            physical_identical_groups=module0["physical_identical_groups"],
            authoritative_spec_fingerprint=module0["authoritative_spec_fingerprint"])
        prepared_expansion = complete_source_parameter_basis(
            flavor_template, tda_template, self._prepared_module8["module8_handoff"],
            self._prepared_module8["module8_run"], active_heavy=next(
                field["flavor"] for record in records for field in record["fields"]
                if field["role"] == "active_heavy"), theory_choices=module0['theory_choices'])
        _clear_current_run_scientific_caches()
        return {
            "schema": LIVE_OUTPUT_SCHEMA,
            "module": 7,
            "pipeline": pipeline,
            "module7_report": module7_report,
            "declared_operator_source_domain": source_domain,
            "integrated_private_stage_certificate_digest": private_digest,
            "ordered_flavor_template": flavor_template,
            "prepared_expansion": prepared_expansion,
        }

    def _interpret_module8(self, construction, validate):
        """Main interprets once; another scalar structure has the same spin construction and takes that answer."""

        shared = self._shared_answers
        if self._is_child:
            while not shared.module8_ready.wait(0.5):
                self._check_transport_cancelled()
            return validate(shared.module8_raw)

        def check(submission):
            value = validate(submission)
            shared.module8_raw = submission
            shared.module8_ready.set()
            return value
        return self._transport.interpret_module8_observables(construction, check)

    def _produce_module8(self) -> Mapping[str, object]:
        produced = self._prepared_module8
        return {"schema": LIVE_OUTPUT_SCHEMA, "module": 8, **produced}

    def _produce_module9(self) -> Mapping[str, object]:
        module0 = self.live_output(0)
        module7 = self.live_output(7)
        module8 = self.live_output(8)
        produced = produce_module9(
            flavor_spec=module0["flavor_spec"],
            ordered_template=module7["ordered_flavor_template"],
            module8_handoff=module8["module8_handoff"],
            module8_run=module8["module8_run"],
            prepared_expansion=module7["prepared_expansion"],
            jobs=self._jobs,
            run_kind="formal",
        )
        return {"schema": LIVE_OUTPUT_SCHEMA, "module": 9, **produced}

    def _produce_module10(self) -> Mapping[str, object]:
        module9 = self.live_output(9)
        def emit_module10_aggregate(event: Mapping[str, object]) -> None:
            snapshot = event.get("snapshot")
            if not isinstance(snapshot, Mapping):
                return
            operational_metrics = event.get("operational_metrics")
            operational_metrics = (
                dict(operational_metrics)
                if isinstance(operational_metrics, Mapping)
                else {}
            )
            elapsed_wall_ms = snapshot.get("elapsed_wall_ms", 0.0)
            elapsed_seconds = (
                float(elapsed_wall_ms) / 1000.0
                if isinstance(elapsed_wall_ms, (int, float))
                and not isinstance(elapsed_wall_ms, bool)
                else 0.0
            )
            self._timing_journal.record(
                "module10_aggregate",
                status=str(event.get("status") or "in_progress"),
                elapsed_seconds=elapsed_seconds,
                module=10,
                operation="retrieval_progress",
                metrics={
                    "snapshot": copy.deepcopy(dict(snapshot)),
                    "transport": copy.deepcopy(operational_metrics),
                },
            )
            if event.get("status") != "in_progress":
                return
            _print_progress(
                10,
                "in_progress",
                f"Papers retained: {snapshot['canonical_paper_count']}; "
                f"Papers processed: {snapshot['semantic_processed_paper_count']}; "
                f"access prevented: {snapshot['source_access_prevented_paper_count']}; "
                f"unclosed: {snapshot['unclosed_paper_count']}; "
                f"elapsed: {snapshot['elapsed_wall_ms'] / 1000:.1f} s.",
            )

        produced = produce_module10(
            module9["index"],
            mode_math_tex=self._mode_math_tex(),
            as_of_date=self._as_of_date,
            output_dir=self._module10_output_dir,
            transport=self._transport,
            progress_callback=emit_module10_aggregate,
            observable_definitions=_Module8DefinitionsJoin(self),
            experimental_database=self._database_mode,
        )
        # A query-selection result needs no definitions, but the separate
        # authority still closes (or fails) before Module 10 completes.
        self.join_module8_observable_definitions()
        return {"schema": LIVE_OUTPUT_SCHEMA, "module": 10, **produced}

    def _mode_math_tex(self) -> str:
        mode_particles = self.live_output(0)["prepared_input"]["particle_data"]
        return r"\to ".join(
            r"\,".join(str(particle["latex"]) for particle in mode_particles[role])
            for role in ("initial", "final")
        )

    def _produce_module11(self) -> Mapping[str, object]:
        result = self.live_output(10)["result"]
        if isinstance(result, Mapping) and result.get("schema") == "su3-module10-query-selection-required":
            return {"schema": LIVE_OUTPUT_SCHEMA, "module": 11, "status": "not_applicable",
                    "reason": ("Every channel is below threshold at nominal masses, so there is no experimental target to bind."
                               if result.get("reason") == "all_channels_below_threshold_at_nominal_masses" else
                               "Module 9 contains no nonzero channel in the declared source domain; there is no experimental target to bind.")}
        latexmk = str(self._latexmk)
        if self._database_without_measurement:
            return {"schema": LIVE_OUTPUT_SCHEMA, "module": 11, "status": "not_applicable",
                    "reason": "No experimental measurement: the experimental database records none for this mode, "
                              "so there is no experimental value to bind.",
                    "render_report": self._experimental_report(latexmk)}
        waited = time.perf_counter()
        while self._module11_thread.is_alive():
            self._check_transport_cancelled()
            self._module11_thread.join(0.5)
        self._timing_journal.record(
            "module11_preparation", status="joined",
            elapsed_seconds=time.perf_counter() - waited, module=11,
            operation="join_pdg_inputs_and_user_choices",
        )
        if self._module11_failure is not None:
            raise self._module11_failure
        report_section = self.live_output(10)["report_section"]
        if self._module11_prepared is None:
            # The run report then holds the experimental section alone.
            return {"schema": LIVE_OUTPUT_SCHEMA, "module": 11, "status": "not_applicable",
                    "reason": "The Module 11 census contains no amplitude channel.",
                    "render_report": self._experimental_report(latexmk)}
        module3 = self.live_output(3)
        # Every nonzero post-KPW topology, basis or not, for the report's diagrams and option counts.
        topologies = topology_support(self.live_output(7)["module7_report"]["structural_cases"],
                                      module3["graph"]["panels"])

        def render_diagrams(panel_names):
            # The Module 4 renderer, restricted to the chosen option's topologies.
            from render_tda_tikz import render_selected_tikz
            return render_selected_tikz(module3["graph"], panel_names=panel_names)

        # Display names of the slot tensors in H_eff: Module 0's normalized particle LaTeX (the symbols of the
        # report title, such as \mathbf B_c), one name per exchangeable group; a slot ID is never a symbol.
        process = self.live_output(0)["flavor_spec"]["process"]
        particle_data = self.live_output(0)["prepared_input"]["particle_data"]
        normalized = {(stage, str(particle["id"])): str(particle["latex"])
                      for stage in ("initial", "final") for particle in particle_data[stage]}
        tensor_tex, group_tex = {}, {}
        for stage, key, prefix in (("initial", "initial_particles", "I:"), ("final", "final_particles", "F:")):
            for order, particle in enumerate(process.get(key, [])):
                tex = normalized[(stage, str(particle["id"]))]
                group = particle.get("exchangeable_slot_group")
                tensor_tex[prefix + str(particle["id"])] = {
                    "tex": group_tex.setdefault((stage, group), tex) if group else tex,
                    "order": order, "stage": stage}

        if self._is_child:
            self.join_module8_observable_definitions()
        else:
            union: Dict[str, object] = {}
            for runner in (self, *self._children):
                for row in (runner._module11_prepared or {}).get("parameters", []):
                    union.setdefault(row["parameter_id"], row)
            self._shared_answers.question_parameters = list(union.values())
        produced = produce_module11(
            self.live_output(9)["index"],
            result,
            self.live_output(10)["experimental_selection_view"],
            self._module11_prepared,
            ask_main=self._ask_module11,
            output_dir=self._module11_output_dir,
            latexmk=latexmk,
            report_section=report_section,
            render_diagrams=render_diagrams,
            topologies=topologies,
            preselected=self._run_input["theory_choices"]["user_preselected"],
            tensor_tex=tensor_tex,
            module8_definitions=self._module8_definitions,
            question_parameters=self._shared_answers.question_parameters or None,
            structure_tex=self._structure_tex,
        )
        return {"schema": LIVE_OUTPUT_SCHEMA, "module": 11,
                "status": produced["observable_map"]["mapping_status"],
                "prepared": self._module11_prepared, **produced}

    def _experimental_report(self, latexmk: str):
        """The run report with the experimental section alone, for a Module 11 that binds nothing."""

        def render(layout, later_sections, report_dir):
            return write_run_report(self.live_output(10)["report_section"], report_dir, latexmk,
                                    layout=layout, later_sections=later_sections)
        return render

    def _produce_module12(self) -> Mapping[str, object]:
        module11 = self.live_output(11)
        if "observable_map" not in module11:
            return {"schema": LIVE_OUTPUT_SCHEMA, "module": 12, "status": "not_applicable",
                    "reason": "Module 11 bound no experimental value, so there is nothing to fit."}
        if not module11["observable_map"].get("fit_ready"):
            return {"schema": LIVE_OUTPUT_SCHEMA, "module": 12, "status": "not_applicable",
                    "reason": "The Module 11 observable map is not fit-ready: "
                              + str(module11["observable_map"].get("mapping_status"))}
        suffix = f"_{self._structure_slug}" if self._is_child else ""
        produced = produce_module12(
            module11, self.live_output(10)["result"],
            ask_main=lambda name, payload, validate: self._transport.ask_main_packet(
                name + suffix, payload, validate, folder="module12_main"),
            output_dir=self._module11_output_dir.parent / "module12",
            jobs=self._jobs,
        )
        return {"schema": LIVE_OUTPUT_SCHEMA, "module": 12, **produced}


def run_integrated_pipeline(
    spec: Mapping[str, object],
    *,
    output_dir: str | Path,
    as_of_date: str,
    latexmk: str | Path,
    poppler_bin: str | Path,
    transport: SystemHttpsTransport,
    max_workers: object = "all",
    memory_fraction: float = 0.75,
    experimental_database_dir: str | Path | None = None,
    resume: Mapping[str, object] | None = None,
) -> Dict[str, object]:
    """Run Modules 0--12 once in one live Python interpreter and return the run result.

    ``resume`` (``from_run``, ``module``, ``change``) continues a finished run from Module 10 (reference
    values) or Module 11 (theory and selection choices): the earlier modules come from its checkpoint, an
    unchanged packet reuses its saved answer, and the packets named in ``change`` are asked again.
    """

    driver_started = time.perf_counter()
    configure_single_thread_numeric_kernels()
    policy = ResourcePolicy.local(memory_fraction=memory_fraction)
    if max_workers == "all":
        requested_workers = policy.logical_cores
    elif isinstance(max_workers, bool):
        raise ValueError("max_workers must be 'all' or a positive integer")
    else:
        requested_workers = int(max_workers)
        if requested_workers < 1:
            raise ValueError("max_workers must be positive")
    selected_workers = policy.workers_for(requested_workers)

    if not isinstance(transport, SystemHttpsTransport):
        raise TypeError("formal pipeline requires a SystemHttpsTransport")
    # The shared initialization resolves and checks these tools before worker creation.
    latexmk_path = Path(latexmk)
    path_prefixes = [str(Path(poppler_bin)), str(latexmk_path.parent)]
    os.environ["PATH"] = os.pathsep.join(
        [*path_prefixes, os.environ.get("PATH", "")]
    )

    output_root = Path(output_dir).resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    timing_journal = OperationalTimingJournal(
        output_root / "operational_timing.jsonl",
        driver_started=driver_started,
    )
    transport.bind_timing_journal(timing_journal)
    timing_journal.record(
        "driver",
        status="started",
        elapsed_seconds=0.0,
        operation="run_integrated_pipeline",
    )
    runner = _StageRunner(
        spec,
        transport=transport,
        jobs=selected_workers,
        module10_output_dir=output_root / "module10",
        as_of_date=as_of_date,
        latexmk=latexmk_path,
        timing_journal=timing_journal,
        experimental_database_dir=experimental_database_dir,
        checkpoints=output_root / "checkpoints",
    )
    transport.checkpoints = output_root / "checkpoints"
    start = 0
    if resume:
        start = int(resume["module"])
        if start not in (10, 11):
            raise ValueError("a run resumes at Module 10 (reference values) or Module 11 (theory and selection choices)")
        prior = Path(str(resume["from_run"])).resolve()
        transport.prior_checkpoints = prior / "checkpoints"
        transport.reuse_answers(prior / "answers", tuple(resume.get("change") or ()))
        runner.restore(prior / "checkpoints", start)
    print(
        "SU(3) integrated pipeline: "
        f"{selected_workers}/{policy.logical_cores} workers, "
        f"memory budget {policy.memory_limit_bytes / (1024 ** 3):.1f} GiB.",
        flush=True,
    )
    timing_journal.record(
        "bootstrap",
        status="completed",
        elapsed_seconds=time.perf_counter() - driver_started,
        operation="pipeline_setup",
    )
    try:
        runner.run(start)
    except Exception as error:
        timing_journal.record(
            "driver",
            status="cancelled" if isinstance(error, SubagentSemanticCancelled) else "failed",
            elapsed_seconds=time.perf_counter() - driver_started,
            operation="run_integrated_pipeline",
        )
        raise
    module10 = runner.live_output(10)
    module10_result = module10["result"]
    selection_required = bool(
        isinstance(module10_result, Mapping)
        and module10_result.get("schema")
        == "su3-module10-query-selection-required"
    )
    result = {
        "schema": "su3-integrated-pipeline-result",
        "status": (
            "needs_user_query_selection" if selection_required else "complete"
        ),
        "resource_policy": {
            **policy.as_dict(),
            "selected_workers": selected_workers,
            "memory_fraction": memory_fraction,
        },
        "module10_result": module10_result,
        "module10_experimental_selection_view": (
            None
            if selection_required
            else module10["experimental_selection_view"]
        ),
        "module10_machine_bundle": (
            None if selection_required else str(module10["export"]["bundle_path"])
        ),
        "report_paths": {**runner.live_output(11).get("paths", {}), **runner.live_output(12).get("paths", {}),
                         **{key: value for key, value in runner.report.items() if key != "layout"}},
        "module11_mapping_status": runner.live_output(11)["status"],
        "module12_fit_status": runner.live_output(12)["status"],
    }
    timing_journal.record(
        "driver",
        status="completed",
        elapsed_seconds=time.perf_counter() - driver_started,
        operation="run_integrated_pipeline",
    )
    return result


__all__ = ["run_integrated_pipeline"]
