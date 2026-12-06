#!/usr/bin/env python
"""Same-process Module 8 and Module 9 producers for the integrated pipeline.

The helpers in this module continue from live authorities created by the
Module 0--7 stages of the integrated runner.  They deliberately do not reconstruct an
earlier stage, call the public ``run_module9`` wrapper, or materialize a wave.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Dict

import module9_flavor_spin as _module9
from module8_spin_kinematics import (
    _module8_observable_definitions_same_run,
    _module8_observable_interpreter,
)


def produce_module8(
    prepared_input: Mapping[str, object],
    spin_declaration: Mapping[str, object],
    *,
    exchangeable_declarations: Sequence[Mapping[str, object]],
    physical_declarations: Sequence[Mapping[str, object]],
    physical_groups: Sequence[Mapping[str, object]],
    interpret_observables,
) -> Dict[str, object]:
    """Run only Module 8 from the existing live Module 0 preparation.

    The construction is sealed and returned at once.  Main's observable
    interpretation is issued without waiting; its pending request is the
    separate ``module8_observable_definitions`` authority, which is joined
    before Module 10 reads any paper.  Module 9 never depends on it.
    """

    with _module8_observable_interpreter(interpret_observables):
        physical_groups, module8_handoff, module8_run = (
            _module9._run_integrated_module8_spin_run(
                prepared_input,
                spin_declaration,
                exchangeable_declarations=exchangeable_declarations,
                physical_declarations=physical_declarations,
                physical_groups=physical_groups,
            )
        )
    return {
        "physical_groups": physical_groups,
        "module8_handoff": module8_handoff,
        "module8_run": module8_run,
        "observable_definitions_request": (
            _module8_observable_definitions_same_run(module8_run)
        ),
    }


def _record_existing_authority(
    diagnostics: _module9._ProducerStageDiagnostics,
    stage: str,
    authority_ref: str,
) -> None:
    """Add an already-produced stage to the current-run diagnostics ledger."""

    diagnostics.begin(stage)
    diagnostics.complete(authority_ref=authority_ref)


def produce_module9(
    *,
    flavor_spec: Mapping[str, object],
    ordered_template: Mapping[str, object],
    module8_handoff: Mapping[str, object],
    module8_run: object,
    prepared_expansion: Mapping[str, object],
    jobs: object,
    run_kind: str,
) -> Dict[str, object]:
    """Continue a live Module 0--8 run through the sealed Module 9 index."""

    return _produce_module9_stages(
        flavor_spec=flavor_spec,
        ordered_template=ordered_template,
        module8_handoff=module8_handoff,
        module8_run=module8_run,
        prepared_expansion=prepared_expansion,
        jobs=jobs,
        run_kind=run_kind,
    )


def _produce_module9_stages(
    *,
    flavor_spec: Mapping[str, object],
    ordered_template: Mapping[str, object],
    module8_handoff: Mapping[str, object],
    module8_run: object,
    prepared_expansion: Mapping[str, object],
    jobs: object,
    run_kind: str,
) -> Dict[str, object]:
    """Run the Module 9 stages inside one canonical-JSON memo scope.

    The orchestration below is the successful, non-materializing tail of
    :func:`module9_flavor_spin.run_module9`.  Scientific producers and their
    one-time validation boundaries remain in ``module9_flavor_spin``.
    """

    if not isinstance(flavor_spec, Mapping):
        raise TypeError("flavor_spec must be a mapping")
    if not isinstance(ordered_template, Mapping):
        raise TypeError("ordered_template must be a mapping")
    if not isinstance(module8_handoff, Mapping):
        raise TypeError("module8_handoff must be a mapping")

    selected_jobs = _module9._normalize_jobs(jobs)
    if run_kind not in {"formal", "test"}:
        raise ValueError("run_kind must be 'formal' or 'test'")

    diagnostics = _module9._ProducerStageDiagnostics()
    upstream_certificate_refs: Dict[str, object] = {}
    flavor_spec_fingerprint = _module9._fingerprint(flavor_spec)
    module8_handoff_fingerprint = _module9._fingerprint(module8_handoff)
    ordered_template_fingerprint = str(ordered_template.get("fingerprint", ""))

    # These stages were completed by the runner's live Module 0--8 context.
    # Record their exact authority references without replaying any producer.
    _record_existing_authority(
        diagnostics,
        "input_validation",
        flavor_spec_fingerprint,
    )
    upstream_certificate_refs["module8_handoff_fingerprint"] = (
        module8_handoff_fingerprint
    )
    _record_existing_authority(
        diagnostics,
        "integrated_input_validation",
        module8_handoff_fingerprint,
    )

    diagnostics.begin("ordered_modules_0_7")
    private_digest = ordered_template.get(
        "integrated_private_stage_certificate_digest", {}
    )
    upstream_certificate_refs["ordered_template_fingerprint"] = (
        ordered_template_fingerprint
    )
    upstream_certificate_refs[
        "integrated_private_stage_certificate_digest"
    ] = str(private_digest.get("fingerprint", ""))
    diagnostics.complete(authority_ref=ordered_template_fingerprint)

    diagnostics.begin("flavor_spin_identity_boundary")
    boundary_certificate = prepared_expansion["boundary_certificate"]
    boundary_fingerprint = str(boundary_certificate["fingerprint"])
    upstream_certificate_refs[
        "flavor_spin_identity_boundary_certificate"
    ] = boundary_fingerprint
    diagnostics.complete(authority_ref=boundary_fingerprint)

    diagnostics.begin("physical_component_census")
    census_seed = prepared_expansion["census_seed"]
    census_seed_ref = _module9._fingerprint(census_seed)
    upstream_certificate_refs["component_census_seed_ref"] = census_seed_ref
    diagnostics.complete(authority_ref=census_seed_ref)

    diagnostics.begin("physical_channel_expansion")
    channel_map = prepared_expansion["channel_map"]
    channel_map_fingerprint = str(channel_map.get("fingerprint", ""))
    upstream_certificate_refs["ordered_channel_map_fingerprint"] = (
        channel_map_fingerprint
    )
    upstream_certificate_refs["physical_component_census_authority"] = str(
        channel_map.get("physical_component_census_authority", {}).get(
            "fingerprint", ""
        )
    )
    diagnostics.complete(authority_ref=channel_map_fingerprint)

    diagnostics.begin("partial_wave_lifting")
    lifted = _module9._lift_channel_map_to_waves_same_run(
        channel_map,
        module8_handoff,
        module8_run,
    )
    lifted_fingerprint = str(lifted.get("fingerprint", ""))
    upstream_certificate_refs["lifted_map_fingerprint"] = lifted_fingerprint
    diagnostics.complete(authority_ref=lifted_fingerprint)

    diagnostics.begin("identical_particle_symmetrization")
    physical = _module9._symmetrize_full_amplitude(lifted)
    physical_fingerprint = str(physical.get("fingerprint", ""))
    upstream_certificate_refs["physical_amplitude_fingerprint"] = (
        physical_fingerprint
    )
    upstream_certificate_refs["slot_permutation_authority"] = str(
        physical.get("slot_permutation_authority", {}).get("fingerprint", "")
    )
    diagnostics.complete(authority_ref=physical_fingerprint)

    diagnostics.begin("symbolic_channel_index")
    index = _module9._build_channel_observable_index(
        flavor_spec_fingerprint=flavor_spec_fingerprint,
        ordered_template=ordered_template,
        channel_map=channel_map,
        lifted=lifted,
        physical=physical,
        module8_handoff=module8_handoff,
        jobs=selected_jobs,
        run_kind=run_kind,
        module8_run=module8_run,
        producer_stage_diagnostics=diagnostics.snapshot(
            final_status="in_progress"
        ),
        diagnostics_ledger=diagnostics,
    )
    diagnostics.complete(authority_ref=str(index.get("fingerprint", "")))

    _module9._complete_module9_index(
        index,
        diagnostics=diagnostics,
        module8_run=module8_run,
    )

    return {
        "index": index,
        "boundary_certificate": boundary_certificate,
        "census_seed": census_seed,
        "channel_map": channel_map,
        "lifted": lifted,
        "physical": physical,
        "upstream_certificate_refs": upstream_certificate_refs,
    }


__all__ = ["produce_module8", "produce_module9"]
