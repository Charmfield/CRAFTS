#!/usr/bin/env python
"""Universal operator-resolved Wick/TDA graph construction.

External valence slots and compiled operator fields are the only inputs.  The
engine does not branch on a decay name and does not contain a topology list.
It enumerates complete upper/lower flavor-endpoint matchings, applies declared
hadron wave-function symmetries, derives graph features, and only then assigns
traditional display families.
"""

from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
from functools import lru_cache
import hashlib
from itertools import permutations, product
import json
import re
from collections.abc import Mapping, Sequence
from typing import Dict, List, Tuple

from operator_wick_tda import (
    EndpointModel,
    _permutation_sign,
    enumerate_matching_orbits,
    signature_from_json,
    signature_to_json,
)
from su3_common import (
    _issue_runtime_authority,
    _process_input_authority,
    normalize_literature_reference,
)
from su3_particle_registry import (
    attach_component_registry,
    multiplet_alias_traits,
    resolve_component_registry_key,
)


Signature = Tuple[Tuple[str, str], ...]
CURRENT_CURRENT_OPERATOR_FAMILY = "current_current"
DIRECT_PENGUIN_OPERATOR_FAMILIES = frozenset(
    {"qcd_penguin", "electroweak_penguin"}
)
GRAPH_AUTHORITY_SCHEMA = "su3-universal-graph-authority"
NORMALIZED_PARTICLES_AUTHORITY_SCHEMA = "su3-normalized-particles-authority"
MACHINE_FACTOR_KEYS = {"tensor", "particle_id", "stage", "upper", "lower"}
# A first-order SU(3)-breaking spurion inserted on one light Wick line.
SPURION_STAGE = "spurion"
MACHINE_FACTOR_STAGES = frozenset({"initial", "hamiltonian", "final", SPURION_STAGE})


def _atom(value: object) -> str:
    text = str(value or "").strip()
    return text.split(":", 1)[-1] if ":" in text else text


def _slot_from_raw(raw: object, index: int) -> Dict[str, object]:
    if isinstance(raw, Mapping):
        item = dict(raw)
        if "kind" not in item:
            raise ValueError(f"external valence slot {index} requires kind")
        kind = str(item["kind"]).lower()
        if kind not in {"quark", "antiquark"}:
            raise ValueError(
                f"external valence slot {index} has unsupported kind {kind!r}; "
                "use quark or antiquark"
            )
        flavor = str(item.get("flavor", "q"))
        raw_heavy = item.get("heavy", flavor in {"c", "b", "t"})
        if not isinstance(raw_heavy, bool):
            raise ValueError(f"external valence slot {index}.heavy must be a boolean")
        is_heavy = raw_heavy
        item.update({"kind": kind, "flavor": flavor, "heavy": is_heavy, "slot": index})
        return item
    text = str(raw)
    role, value = (text.split(":", 1) + [""])[:2] if ":" in text else (text, "")
    role_lower = role.lower()
    flavor = value or ("q" if "anti" not in role_lower else "qbar")
    heavy = role_lower in {"heavy", "charm", "bottom", "antiheavy"} or flavor in {"c", "b", "t"}
    kind = "antiquark" if "anti" in role_lower or role_lower in {"pairbar"} else "quark"
    if role_lower in {"quark", "antiquark"}:
        kind = role_lower
    return {"kind": kind, "flavor": flavor, "heavy": heavy, "role": role_lower, "slot": index, "raw": text}


def _multiplet_key(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


# Display labels of registered multiplets.  A legacy family alias resolves to
# the same registry entry as its canonical key and therefore shares its label.
_REGISTRY_MULTIPLET_LATEX = {
    "B_c_bar3": r"\mathbf B_c",
    "B_b_bar3": r"\mathbf B_b",
    "B_c_6": r"\mathbf B_c^{(\mathbf6)}",
    "B_b_6": r"\mathbf B_b^{(\mathbf6)}",
    "D_meson_bar3": r"\mathbf D",
    "Bbar_meson_bar3": r"\overline{\mathbf B}",
    "B_n_octet": r"\mathbf B_n",
    "Bbar_n_octet": r"\overline{\mathbf B}_n",
    "B_D_decuplet": r"\mathbf B_D",
    "Bbar_D_decuplet": r"\overline{\mathbf B}_D",
    "P8": r"P_8",
    "P_nonet": "P",
    "V8": r"V_8",
    "V_nonet": "V",
}


def _latex_for_particle(
    multiplet: str,
    particle_id: str,
    slots: Sequence[Mapping[str, object]] | None = None,
) -> str:
    key = _multiplet_key(multiplet)
    slots = list(slots or [])
    heavy_slots = [slot for slot in slots if bool(slot.get("heavy"))]
    heavy_flavor = str(heavy_slots[0].get("flavor", "Q")) if heavy_slots else "Q"
    if particle_id.lower() == "psi":
        return r"\psi"
    if key.startswith("doublyheavybaryon") and len(heavy_slots) >= 2:
        heavy_subscript = "".join(
            str(slot.get("flavor", "Q")) for slot in heavy_slots
        )
        return rf"B_{{{heavy_subscript}}}"
    registry_key = resolve_component_registry_key(
        {"multiplet": multiplet, "slots": slots}
    )
    if registry_key in _REGISTRY_MULTIPLET_LATEX:
        return _REGISTRY_MULTIPLET_LATEX[registry_key]
    if key == "hmesonqbar3":
        if heavy_flavor == "b":
            return r"\mathbf B"
        if heavy_flavor == "c":
            return r"\mathbf D"
    if key in {"hbaryonqbar3", "bcbaryonbar3", "bbbaryonbar3"}:
        return r"\mathbf B_c" if heavy_flavor == "c" else r"\mathbf B_b"
    if key in {"hbaryonq6", "bcbaryon6", "bbbaryon6"}:
        return r"\mathbf B_c^{(\mathbf6)}" if heavy_flavor == "c" else r"\mathbf B_b^{(\mathbf6)}"
    aliases = {
        "hmesonqbar3": r"\mathbf H_Q^{(\bar{\mathbf3})}",
        "hbaryonqbar3": r"\mathbf B_Q^{(\bar{\mathbf3})}",
        "hbaryonq6": r"\mathbf B_Q^{(\mathbf6)}",
        "bc": r"\mathbf B_c",
        "bcbaryonbar3": r"\mathbf B_c",
        "bcbar3": r"\mathbf B_c",
        "bcbaryon6": r"\mathbf B_c^{(6)}",
        "bb": r"\mathbf B_b",
        "bbbaryonbar3": r"\mathbf B_b",
        "bbbaryon6": r"\mathbf B_b^{(6)}",
        "bn": r"\mathbf B_n",
        "lightbaryon8": r"\mathbf B_n",
        "bnoctet": r"\mathbf B_n",
        "bd": r"\mathbf B_D",
        "lightbaryon10": r"\mathbf B_D",
        "bddecuplet": r"\mathbf B_D",
        "p": "P",
        "p8": r"P_8",
        "pnonet": "P",
        "v": "V",
        "v8": r"V_8",
        "vnonet": "V",
    }
    return aliases.get(key, particle_id.replace("_", r"\_"))


def _dynkin_pair(value: object) -> Tuple[int, int] | None:
    if isinstance(value, Mapping):
        raw = (value.get("p"), value.get("q"))
    elif isinstance(value, (list, tuple)) and len(value) == 2:
        raw = (value[0], value[1])
    else:
        return None
    if any(isinstance(item, bool) or not isinstance(item, int) for item in raw):
        return None
    p, q = raw
    if p < 0 or q < 0:
        raise ValueError("SU(3) Dynkin labels must be nonnegative")
    return p, q


def _particle_symmetry(
    multiplet: str,
    light_slots: Sequence[Mapping[str, object]],
    representation: object = None,
) -> Dict[str, object]:
    dynkin = _dynkin_pair(representation)
    if representation is not None and dynkin is None:
        raise ValueError(
            f"particle {multiplet}: representation must be an SU(3) Dynkin pair"
        )
    if dynkin is not None:
        p, q = dynkin
        quarks = [
            index
            for index, slot in enumerate(light_slots)
            if str(slot.get("kind")) == "quark"
        ]
        antiquarks = [
            index
            for index, slot in enumerate(light_slots)
            if str(slot.get("kind")) == "antiquark"
        ]
        if dynkin == (0, 1) and len(quarks) == 2 and not antiquarks:
            return {
                "kind": "antisymmetric_pair",
                "positions": quarks,
                "origin": "epsilon-dual realization of an SU(3) antitriplet",
            }
        if dynkin == (1, 0) and len(antiquarks) == 2 and not quarks:
            return {
                "kind": "antisymmetric_pair",
                "positions": antiquarks,
                "origin": "epsilon-dual realization of an SU(3) triplet",
            }
        if dynkin == (1, 1) and len(quarks) == 3 and not antiquarks:
            return {
                "kind": "antisymmetric_pair",
                "positions": quarks[:2],
                "origin": "epsilon-dual rank-three realization of an SU(3) octet",
            }
        if dynkin == (1, 1) and len(antiquarks) == 3 and not quarks:
            return {
                "kind": "antisymmetric_pair",
                "positions": antiquarks[:2],
                "origin": "epsilon-dual rank-three realization of an SU(3) octet",
            }
        if dynkin == (1, 1) and len(quarks) == 2 and len(antiquarks) == 2:
            return _diquark_antidiquark_symmetry(quarks, antiquarks)
        groups: List[Dict[str, object]] = []
        for degree, positions in ((p, quarks), (q, antiquarks)):
            if degree >= 2 and len(positions) >= degree:
                groups.append(
                    {
                        "kind": "symmetric_pair" if degree == 2 else "fully_symmetric",
                        "positions": positions[:degree],
                        "origin": "SU(3) Dynkin-index symmetry",
                    }
                )
        if len(groups) == 1:
            return groups[0]
        if groups:
            return {"kind": "independent_groups", "groups": groups}
        return {
            "kind": "none",
            "positions": [],
            "origin": "explicit SU(3) Dynkin representation",
        }

    # Multiplet aliases are input conveniences only when no representation was
    # supplied.  They must never override an explicit (p,q) declaration.  The
    # registry alias table covers the canonical registry keys and every legacy
    # alias: heavy antitriplet baryons and (anti)baryon octets carry an
    # antisymmetric light pair, heavy sextets a symmetric pair, and the
    # (anti)decuplet a fully symmetric valence tensor.
    traits = multiplet_alias_traits(multiplet)
    kind = str(traits["valence_symmetry"]) if traits is not None else "none"
    count = len(light_slots)
    if traits is not None and tuple(traits["representation"]) == (1, 1) and traits["hadron_kind"] == "meson":
        kinds = [str(slot.get("kind")) for slot in light_slots]
        if sorted(kinds) == ["antiquark", "antiquark", "quark", "quark"]:
            return _diquark_antidiquark_symmetry([i for i, k in enumerate(kinds) if k == "quark"],
                                                 [i for i, k in enumerate(kinds) if k == "antiquark"])
    if kind in {"antisymmetric_pair", "symmetric_pair"} and count >= 2:
        return {"kind": kind, "positions": [0, 1]}
    if kind == "fully_symmetric" and count >= 3:
        return {"kind": "fully_symmetric", "positions": list(range(count))}
    return {"kind": "none", "positions": []}


def _diquark_antidiquark_symmetry(quarks: Sequence[int], antiquarks: Sequence[int]) -> Dict[str, object]:
    """The epsilon-dual [qq][qbar qbar] realization of a meson nonet: two antisymmetric pairs."""

    return {"kind": "independent_groups", "groups": [
        {"kind": "antisymmetric_pair", "positions": list(quarks), "origin": "epsilon-dual diquark (antitriplet)"},
        {"kind": "antisymmetric_pair", "positions": list(antiquarks), "origin": "epsilon-dual antidiquark (triplet)"}]}


def _particle_color_tensor(
    slots: Sequence[Mapping[str, object]],
    explicit: object,
    particle_id: str,
) -> Dict[str, object]:
    """Return the supported color-singlet tensor for one external hadron."""

    if explicit is not None:
        if not isinstance(explicit, Mapping):
            raise ValueError(f"particle {particle_id} color_tensor must be an object")
        kind = str(explicit.get("kind", "")).strip()
        if kind not in {"delta", "epsilon", "epsilon_bar", "diquark_antidiquark", "none"}:
            raise ValueError(
                f"particle {particle_id} has unsupported color_tensor kind {kind!r}"
            )
        positions = [int(item) for item in explicit.get("positions", [])]
        if len(set(positions)) != len(positions) or any(
            item < 0 or item >= len(slots) for item in positions
        ):
            raise ValueError(
                f"particle {particle_id} color_tensor positions are not valid distinct valence slots"
            )
        kinds = [str(slot.get("kind", "")) for slot in slots]
        if kind == "none":
            if slots or positions:
                raise ValueError(
                    f"particle {particle_id} may use color_tensor=none only for an empty fermion sector"
                )
        elif kind == "delta":
            if len(slots) != 2 or sorted(positions) != [0, 1] or sorted(kinds) != ["antiquark", "quark"]:
                raise ValueError(
                    f"particle {particle_id} delta color tensor must close exactly one quark-antiquark pair"
                )
        elif kind == "epsilon":
            if len(slots) != 3 or sorted(positions) != [0, 1, 2] or any(
                value != "quark" for value in kinds
            ):
                raise ValueError(
                    f"particle {particle_id} epsilon color tensor must close exactly three quarks"
                )
        elif kind == "diquark_antidiquark":
            if len(slots) != 4 or len(positions) != 4 or [kinds[i] for i in positions] != [
                "quark", "quark", "antiquark", "antiquark"
            ]:
                raise ValueError(
                    f"particle {particle_id} diquark_antidiquark color tensor must list two quarks then two antiquarks"
                )
        elif kind == "epsilon_bar":
            if len(slots) != 3 or sorted(positions) != [0, 1, 2] or any(
                value != "antiquark" for value in kinds
            ):
                raise ValueError(
                    f"particle {particle_id} epsilon_bar color tensor must close exactly three antiquarks"
                )
        return {"kind": kind, "positions": positions, "source": "explicit"}
    kinds = [str(slot.get("kind", "")) for slot in slots]
    if not slots:
        return {"kind": "none", "positions": [], "source": "empty_fermion_sector"}
    if len(slots) == 2 and sorted(kinds) == ["antiquark", "quark"]:
        return {"kind": "delta", "positions": [0, 1], "source": "meson_color_singlet"}
    if len(slots) == 3 and all(kind == "quark" for kind in kinds):
        return {"kind": "epsilon", "positions": [0, 1, 2], "source": "baryon_color_singlet"}
    if len(slots) == 4 and sorted(kinds) == ["antiquark", "antiquark", "quark", "quark"]:
        return {
            "kind": "diquark_antidiquark",
            "positions": [i for i, k in enumerate(kinds) if k == "quark"]
            + [i for i, k in enumerate(kinds) if k == "antiquark"],
            "source": "tetraquark_color_singlet",
        }
    if len(slots) == 3 and all(kind == "antiquark" for kind in kinds):
        return {
            "kind": "epsilon_bar",
            "positions": [0, 1, 2],
            "source": "antibaryon_color_singlet",
        }
    raise ValueError(
        f"particle {particle_id} valence content has no implemented color-singlet tensor; "
        "declare a supported color_tensor instead of allowing an unconstrained Fock state"
    )


def _external_baryon_number(particles: Sequence[Mapping[str, object]]) -> Fraction:
    number = Fraction(0, 1)
    for particle in particles:
        for slot in particle.get("slots", []):
            if not isinstance(slot, Mapping):
                continue
            number += Fraction(1 if slot.get("kind") == "quark" else -1, 3)
    return number


def _initial_particles(spec: Mapping[str, object]) -> List[Dict[str, object]]:
    process = spec.get("process", {})
    if not isinstance(process, Mapping):
        raise ValueError("process must be an object")
    raw_particles = process.get("initial_particles")
    particles: List[Dict[str, object]] = []
    if isinstance(raw_particles, list) and raw_particles:
        for pindex, raw in enumerate(raw_particles):
            if not isinstance(raw, Mapping):
                raise ValueError("initial_particles entries must be objects")
            item = dict(raw)
            valence = item.get("valence", [])
            if not isinstance(valence, list):
                raise ValueError("initial particle valence must be a list")
            slots = [_slot_from_raw(slot, index) for index, slot in enumerate(valence)]
            pid = str(item.get("id", f"I{pindex + 1}"))
            multiplet = str(item.get("multiplet", pid))
            light_slots = [slot for slot in slots if not slot["heavy"]]
            item.update(
                {
                    "id": pid,
                    "multiplet": multiplet,
                    "slots": slots,
                    "light_slots": light_slots,
                    "latex": str(item.get("latex", _latex_for_particle(multiplet, pid, slots))),
                    "symmetry": item.get(
                        "symmetry",
                        _particle_symmetry(
                            multiplet, light_slots, item.get("representation")
                        ),
                    ),
                    "color_tensor": _particle_color_tensor(
                        slots, item.get("color_tensor"), pid
                    ),
                }
            )
            particles.append(item)
        return particles
    raise ValueError("provide process.initial_particles with explicit valence")


def _final_particles(spec: Mapping[str, object]) -> List[Dict[str, object]]:
    process = spec.get("process", {})
    if not isinstance(process, Mapping):
        raise ValueError("process must be an object")
    raw_particles = process.get("final_particles", [])
    if not isinstance(raw_particles, list) or not raw_particles:
        raise ValueError("process.final_particles must be a non-empty list")
    particles: List[Dict[str, object]] = []
    for pindex, raw in enumerate(raw_particles):
        if not isinstance(raw, Mapping):
            raise ValueError("final_particles entries must be objects")
        item = dict(raw)
        valence = item.get("valence", [])
        if not isinstance(valence, list):
            raise ValueError("final particle valence must be a list")
        slots = [_slot_from_raw(slot, index) for index, slot in enumerate(valence)]
        pid = str(item.get("id", f"F{pindex + 1}"))
        multiplet = str(item.get("multiplet", pid))
        light_slots = [slot for slot in slots if not slot["heavy"]]
        composition_class = str(item.get("composition_class", "")).strip()
        representation = item.get("representation", item.get("irrep"))
        dynkin = _dynkin_pair(representation)
        if representation is not None and dynkin is None:
            raise ValueError(
                f"final particle {pid}: representation must be an SU(3) Dynkin pair"
            )
        declared_singlet = (
            _multiplet_key(multiplet) == "flavorsinglet"
            or dynkin == (0, 0)
            or bool(item.get("singlet_projection"))
            or composition_class
            in {
                "light_qqbar_singlet",
                "heavy_pair_singlet",
                "mixed_fock_singlet",
                "gluonic_singlet",
            }
        )
        if declared_singlet:
            if not composition_class:
                heavy_slots = [slot for slot in slots if slot["heavy"]]
                if light_slots and not heavy_slots:
                    composition_class = "light_qqbar_singlet"
                elif heavy_slots and not light_slots:
                    composition_class = "heavy_pair_singlet"
                elif not slots:
                    composition_class = "gluonic_singlet"
                else:
                    composition_class = "mixed_fock_singlet"
            if not slots:
                raise ValueError(
                    f"final flavor singlet {pid} has no fermionic valence slots; "
                    "the current Q1-Q10/minimal-pair engine has no explicit gluon-emission "
                    "half-edge and therefore cannot realize a pure gluonic singlet"
                )
            item["composition_class"] = composition_class
            item["singlet_projection"] = True
        item.update(
            {
                "id": pid,
                "multiplet": multiplet,
                "slots": slots,
                "light_slots": light_slots,
                "latex": str(item.get("latex", _latex_for_particle(multiplet, pid, slots))),
                "symmetry": item.get(
                    "symmetry",
                    _particle_symmetry(
                        multiplet, light_slots, item.get("representation")
                    ),
                ),
                "transpose": True,
                "color_tensor": _particle_color_tensor(
                    slots, item.get("color_tensor"), pid
                ),
            }
        )
        particles.append(item)
    return particles


def normalize_external_particles(
    spec: Mapping[str, object],
    *,
    input_authority: Mapping[str, object] | None = None,
) -> Dict[str, object]:
    """Normalize external states without compiling operators or building graphs."""

    if input_authority is None:
        input_authority = _process_input_authority(
            spec, context="external-particle normalization input"
        )
    process = spec.get("process", {})
    if not isinstance(process, Mapping):
        raise ValueError("process must be an object")
    # These are fixed internal boundary markers.  Spin and partial waves are
    # derived by Module 8 and are never accepted through the flavor input.
    lorentz = ["common_flavor_tensor"]
    partial = ["not_resolved_in_flavor_only"]
    initial = _initial_particles(spec)
    final = _final_particles(spec)
    component_registry = attach_component_registry(initial, final)
    initial_baryon_number = _external_baryon_number(initial)
    final_baryon_number = _external_baryon_number(final)
    if initial_baryon_number != final_baryon_number:
        raise ValueError(
            "external valence states violate baryon-number conservation: "
            f"initial {initial_baryon_number}, final {final_baryon_number}"
        )
    return {
        "initial": initial,
        "final": final,
        "final_state_transpose": True,
        "process_type": str(process.get("type", "unspecified")),
        "lorentz_sectors": [str(item) for item in lorentz],
        "partial_wave_sectors": [str(item) for item in partial],
        "component_registry": component_registry,
        "component_registry_fingerprint": component_registry["fingerprint"],
        "baryon_number_audit": {
            "initial": str(initial_baryon_number),
            "final": str(final_baryon_number),
            "conserved": True,
        },
    }


def _normalized_particles_authority(
    particle_data: Mapping[str, object],
) -> Dict[str, object]:
    """Issue a compact authority for one generated external-state payload."""

    return _issue_runtime_authority(
        particle_data,
        {
            "schema": NORMALIZED_PARTICLES_AUTHORITY_SCHEMA,
            "initial_particle_ids": [
                item.get("id") for item in particle_data["initial"]
            ],
            "final_particle_ids": [
                item.get("id") for item in particle_data["final"]
            ],
            "component_registry_fingerprint": particle_data.get(
                "component_registry_fingerprint"
            ),
        },
        kind="normalized_particles",
    )


def _endpoint_catalog(
    initial: Sequence[Mapping[str, object]],
    final: Sequence[Mapping[str, object]],
    h_signature: Mapping[str, object],
) -> Tuple[Dict[str, Dict[str, object]], List[str], List[str]]:
    endpoints: Dict[str, Dict[str, object]] = {}
    uppers: List[str] = []
    lowers: List[str] = []

    def add(endpoint_id: str, variance: str, **metadata: object) -> None:
        endpoints[endpoint_id] = {"id": endpoint_id, "variance": variance, **metadata}
        (uppers if variance == "upper" else lowers).append(endpoint_id)

    for particle in initial:
        for local, slot in enumerate(particle["light_slots"]):
            kind = str(slot["kind"])
            variance = "upper" if kind == "quark" else "lower"
            add(
                f"I:{particle['id']}:{local}",
                variance,
                owner="initial",
                particle_id=str(particle["id"]),
                multiplet=str(particle.get("multiplet", particle["id"])),
                slot=int(slot.get("slot", local)),
                kind=kind,
                flavor=str(slot.get("flavor", "q")),
            )
    for pos, field in enumerate(h_signature.get("upper_fields", [])):
        add(
            f"H:u:{pos}",
            "upper",
            owner="hamiltonian",
            slot=pos,
            kind="quark",
            field=dict(field),
        )
    for pos, field in enumerate(h_signature.get("lower_fields", [])):
        add(
            f"H:l:{pos}",
            "lower",
            owner="hamiltonian",
            slot=pos,
            kind="antiquark",
            field=dict(field),
        )
    for particle in final:
        light_kinds = [
            str(slot.get("kind", ""))
            for slot in particle.get("light_slots", [])
            if isinstance(slot, Mapping)
        ]
        explicit_dynkin = _dynkin_pair(
            particle.get("representation", particle.get("irrep"))
        )
        matrix_trace_allowed = bool(
            sorted(light_kinds) == ["antiquark", "quark"]
            and not bool(particle.get("octet_only"))
            and not bool(particle.get("traceless"))
            and _multiplet_key(particle.get("multiplet")) not in {"p8", "v8"}
            and (
                explicit_dynkin is None
                or explicit_dynkin == (0, 0)
                or bool(particle.get("nonet"))
            )
        )
        for local, slot in enumerate(particle["light_slots"]):
            kind = str(slot["kind"])
            # A final-state creation tensor has the dual index variance.
            variance = "lower" if kind == "quark" else "upper"
            add(
                f"F:{particle['id']}:{local}",
                variance,
                owner="final",
                particle_id=str(particle["id"]),
                multiplet=str(particle.get("multiplet", particle["id"])),
                composition_class=str(particle.get("composition_class", "")),
                singlet_projection=bool(particle.get("singlet_projection", False)),
                tda_embedding=str(particle.get("tda_embedding", "")),
                matrix_trace_allowed=matrix_trace_allowed,
                octet_only=bool(particle.get("octet_only")),
                traceless=bool(particle.get("traceless")),
                slot=int(slot.get("slot", local)),
                kind=kind,
                flavor=str(slot.get("flavor", "q")),
            )
    return endpoints, uppers, lowers


def _permutation_generators(
    particles: Sequence[Mapping[str, object]],
    endpoints: Mapping[str, Mapping[str, object]],
    stage: str,
) -> List[Tuple[Dict[str, str], Dict[str, str], int]]:
    generators: List[Tuple[Dict[str, str], Dict[str, str], int]] = []
    for particle in particles:
        ids = [
            endpoint_id
            for endpoint_id, endpoint in endpoints.items()
            if endpoint.get("owner") == stage and endpoint.get("particle_id") == particle["id"]
        ]
        ids.sort(key=lambda item: int(endpoints[item]["slot"]))
        symmetry = particle.get("symmetry", {})
        if isinstance(symmetry, str):
            symmetry = {"kind": symmetry, "positions": list(range(len(ids)))}
        if not isinstance(symmetry, Mapping):
            continue
        groups = (
            symmetry.get("groups", [])
            if str(symmetry.get("kind", "none")).lower() == "independent_groups"
            else [symmetry]
        )
        if not isinstance(groups, list):
            raise ValueError("particle symmetry groups must be a list")
        for group in groups:
            if not isinstance(group, Mapping):
                raise ValueError("particle symmetry group must be an object")
            kind = str(group.get("kind", "none")).lower()
            positions = [
                int(x)
                for x in group.get("positions", [])
                if 0 <= int(x) < len(ids)
            ]
            if kind in {"antisymmetric_pair", "symmetric_pair"} and len(positions) >= 2:
                left, right = ids[positions[0]], ids[positions[1]]
                mapping = {left: right, right: left}
                if endpoints[left]["variance"] == "upper":
                    generators.append((mapping, {}, -1 if kind.startswith("anti") else 1))
                else:
                    generators.append(({}, mapping, -1 if kind.startswith("anti") else 1))
            elif kind in {"fully_symmetric", "symmetric"} and len(positions) >= 2:
                for first, second in zip(positions, positions[1:]):
                    left, right = ids[first], ids[second]
                    mapping = {left: right, right: left}
                    if endpoints[left]["variance"] == "upper":
                        generators.append((mapping, {}, 1))
                    else:
                        generators.append(({}, mapping, 1))
    return generators


def _exchangeable_particle_drawing_generators(
    particles: Sequence[Mapping[str, object]],
    endpoints: Mapping[str, Mapping[str, object]],
    stage: str,
) -> List[Tuple[Dict[str, str], Dict[str, str]]]:
    groups: Dict[str, List[Mapping[str, object]]] = defaultdict(list)
    for particle in particles:
        group = str(particle.get("exchangeable_slot_group", "")).strip()
        if group:
            groups[group].append(particle)
    generators = []
    for group, members in groups.items():
        for left_particle, right_particle in zip(members, members[1:]):
            left_ids = sorted(
                (
                    endpoint_id
                    for endpoint_id, endpoint in endpoints.items()
                    if endpoint.get("owner") == stage
                    and endpoint.get("particle_id") == left_particle["id"]
                ),
                key=lambda item: int(endpoints[item]["slot"]),
            )
            right_ids = sorted(
                (
                    endpoint_id
                    for endpoint_id, endpoint in endpoints.items()
                    if endpoint.get("owner") == stage
                    and endpoint.get("particle_id") == right_particle["id"]
                ),
                key=lambda item: int(endpoints[item]["slot"]),
            )
            if len(left_ids) != len(right_ids):
                raise ValueError(
                    f"identical particle group {group} has unequal valence ranks"
                )
            upper_map: Dict[str, str] = {}
            lower_map: Dict[str, str] = {}
            for left_id, right_id in zip(left_ids, right_ids):
                if endpoints[left_id]["variance"] != endpoints[right_id]["variance"]:
                    raise ValueError(
                        f"identical particle group {group} has incompatible slot variance"
                    )
                mapping = upper_map if endpoints[left_id]["variance"] == "upper" else lower_map
                mapping[left_id] = right_id
                mapping[right_id] = left_id
            generators.append((upper_map, lower_map))
    return generators


def build_endpoint_model(
    initial: Sequence[Mapping[str, object]],
    final: Sequence[Mapping[str, object]],
    h_signature: Mapping[str, object],
) -> Tuple[EndpointModel, Dict[str, Dict[str, object]]]:
    endpoints, uppers, lowers = _endpoint_catalog(initial, final, h_signature)
    if len(uppers) != len(lowers):
        raise ValueError(
            "valence Wick endpoints are unbalanced: "
            f"{len(uppers)} upper versus {len(lowers)} lower. "
            "Declare the correct heavy/light valence slots; do not repair this with an expected topology fixture."
        )
    algebraic = _permutation_generators(initial, endpoints, "initial")
    algebraic.extend(_permutation_generators(final, endpoints, "final"))
    drawing = _exchangeable_particle_drawing_generators(
        initial, endpoints, "initial"
    )
    drawing.extend(
        _exchangeable_particle_drawing_generators(final, endpoints, "final")
    )
    labels = {endpoint_id: str(endpoint.get("flavor", endpoint_id)) for endpoint_id, endpoint in endpoints.items() if endpoint["variance"] == "upper"}
    admissible_pairs = []
    for upper_id in uppers:
        for lower_id in lowers:
            upper_owner = str(endpoints[upper_id].get("owner", ""))
            lower_owner = str(endpoints[lower_id].get("owner", ""))
            # Contracting two constituents of the same incoming asymptotic
            # state with one another is not a decay Wick contraction.  Every
            # other incidence is generated and then tested against flavor,
            # heavy-line, color and external-state constraints.
            if upper_owner == lower_owner == "initial":
                continue
            admissible_pairs.append((upper_id, lower_id))
    return (
        EndpointModel(
            uppers=tuple(uppers),
            lowers=tuple(lowers),
            upper_labels=labels,
            algebraic_generators=tuple(algebraic),
            drawing_generators=tuple(drawing),
            admissible_pairs=tuple(admissible_pairs),
        ),
        endpoints,
    )


def _current(endpoint: Mapping[str, object]) -> object:
    field = endpoint.get("field", {})
    return field.get("current") if isinstance(field, Mapping) else None


def _visual_particle(endpoint: Mapping[str, object]) -> str:
    owner = str(endpoint.get("owner", ""))
    if owner in {"initial", "final"}:
        # A topology records which physical final particle receives a line,
        # not which tensor slot happens to carry its dummy index.  Keep all
        # slot-resolved algebraic orientations in raw_orientations, but draw
        # them once and assign one coefficient to their common graph orbit.
        return f"{owner}:{endpoint.get('particle_id')}:{endpoint.get('kind')}"
    return owner


def _declared_flavor_singlet(endpoint: Mapping[str, object]) -> bool:
    return bool(endpoint.get("singlet_projection")) or _multiplet_key(
        endpoint.get("multiplet")
    ) == "flavorsinglet" or str(endpoint.get("tda_embedding", "")) == (
        "final_singlet_matrix_trace"
    )


def _features(signature: Signature, endpoints: Mapping[str, Mapping[str, object]]) -> Dict[str, object]:
    initial_participation = []
    internal = []
    final_pairs = []
    spectator_lines = []
    final_connections: Dict[str, List[Dict[str, object]]] = defaultdict(list)
    final_metadata: Dict[str, Mapping[str, object]] = {}
    for upper_id, lower_id in signature:
        upper, lower = endpoints[upper_id], endpoints[lower_id]
        owners = (upper["owner"], lower["owner"])
        for endpoint, partner in ((upper, lower), (lower, upper)):
            if endpoint.get("owner") != "final":
                continue
            particle_id = str(endpoint.get("particle_id"))
            final_metadata[particle_id] = endpoint
            final_connections[particle_id].append(
                {
                    "slot": endpoint.get("slot"),
                    "partner_owner": partner.get("owner"),
                    "partner_particle": partner.get("particle_id"),
                    "partner_slot": partner.get("slot"),
                }
            )
        if owners == ("hamiltonian", "hamiltonian"):
            geometry = "same_current_self_loop" if _current(upper) == _current(lower) else "inter_current_two_vertex"
            internal.append(
                {
                    "upper": upper_id,
                    "lower": lower_id,
                    "geometry": geometry,
                    "upper_current": _current(upper),
                    "lower_current": _current(lower),
                    "flavor": upper.get("field", {}).get("flavor")
                    if isinstance(upper.get("field"), Mapping)
                    else None,
                }
            )
        elif "hamiltonian" in owners and "initial" in owners:
            initial_endpoint = upper if upper["owner"] == "initial" else lower
            hamiltonian_endpoint = upper if upper["owner"] == "hamiltonian" else lower
            initial_participation.append(
                {
                    "particle": initial_endpoint.get("particle_id"),
                    "slot": initial_endpoint.get("slot"),
                    "current": _current(hamiltonian_endpoint),
                }
            )
        elif owners == ("final", "final"):
            final_pairs.append(
                {
                    "upper_particle": upper.get("particle_id"),
                    "lower_particle": lower.get("particle_id"),
                }
            )
        elif "initial" in owners and "final" in owners:
            initial_endpoint = upper if upper["owner"] == "initial" else lower
            final_endpoint = upper if upper["owner"] == "final" else lower
            spectator_lines.append(
                {
                    "initial_particle": initial_endpoint.get("particle_id"),
                    "initial_slot": initial_endpoint.get("slot"),
                    "final_particle": final_endpoint.get("particle_id"),
                    "final_slot": final_endpoint.get("slot"),
                }
            )
    if any(item["geometry"] == "inter_current_two_vertex" for item in internal):
        diagram_class = "penguin"
        mechanism = "penguin-contraction"
        operator_contraction_family = "penguin"
        contraction_geometry_class = "inter_current_arc"
    elif any(item["geometry"] == "same_current_self_loop" for item in internal):
        diagram_class = "self_energy"
        mechanism = "self-energy-contraction"
        operator_contraction_family = "penguin"
        contraction_geometry_class = "same_current_self_loop"
    elif initial_participation:
        initial_light_slots = {
            (str(endpoint.get("particle_id")), int(endpoint.get("slot", -1)))
            for endpoint in endpoints.values()
            if endpoint.get("owner") == "initial"
        }
        participating_slots = {
            (str(item.get("particle")), int(item.get("slot", -1)))
            for item in initial_participation
        }
        spectator_slots = {
            (str(item.get("initial_particle")), int(item.get("initial_slot", -1)))
            for item in spectator_lines
        }
        diagram_class = "tree"
        if participating_slots == initial_light_slots and not spectator_slots:
            mechanism = "W-annihilation"
        elif participating_slots and spectator_slots:
            mechanism = "W-exchange"
        else:
            mechanism = "initial-light-rerouting"
        operator_contraction_family = "tree"
        contraction_geometry_class = "external_routing"
    else:
        diagram_class = "tree"
        mechanism = "W-emission"
        operator_contraction_family = "tree"
        contraction_geometry_class = "external_routing"
    disconnected_particles = []
    singlet_realizations = []
    for particle_id, connections in sorted(final_connections.items()):
        endpoint = final_metadata[particle_id]
        directly_connected = any(
            item["partner_owner"] in {"hamiltonian", "initial"}
            for item in connections
        )
        only_final_pairs = bool(connections) and all(
            item["partner_owner"] == "final" for item in connections
        )
        self_pair = any(
            item["partner_owner"] == "final"
            and str(item.get("partner_particle")) == particle_id
            for item in connections
        )
        if only_final_pairs:
            disconnected_particles.append(
                {
                    "particle": particle_id,
                    "sector": "light_qqbar",
                    "connection": "fermion_disconnected",
                    "required_long_distance_connection": "gluons_or_photons",
                }
            )
        if (
            self_pair
            and bool(endpoint.get("matrix_trace_allowed"))
            and not _declared_flavor_singlet(endpoint)
        ):
            singlet_realizations.append(
                {
                    "particle": particle_id,
                    "realization": "nonet_trace_hairpin",
                    "connection": "fermion_disconnected",
                    "source": "derived_from_self-contracted_trace-allowed_matrix",
                }
            )
        if not _declared_flavor_singlet(endpoint):
            continue
        explicit_class = str(endpoint.get("composition_class", "")).strip()
        if explicit_class == "gluonic_singlet":
            realization = "gluonic_singlet"
        elif directly_connected:
            realization = "connected_light_qqbar_singlet"
        elif self_pair:
            realization = "light_quark_hairpin"
        else:
            realization = "fermion_disconnected_light_qqbar_singlet"
        singlet_realizations.append(
            {
                "particle": particle_id,
                "realization": realization,
                "connection": (
                    "fermion_connected"
                    if directly_connected
                    else "fermion_disconnected"
                ),
                "source": "derived_from_wick_incidence",
            }
        )
    return {
        "diagram_class": diagram_class,
        "derived_mechanism": mechanism,
        "operator_contraction_family": operator_contraction_family,
        "contraction_geometry_class": contraction_geometry_class,
        "initial_light_participation": initial_participation,
        "internal_operator_contractions": internal,
        "final_final_pairings": final_pairs,
        "direct_spectator_lines": spectator_lines,
        "strong_pair_count": len(final_pairs),
        "singlet_realizations": singlet_realizations,
        "fermion_disconnected_components": disconnected_particles,
        "singlet_or_disconnected": bool(
            singlet_realizations or disconnected_particles
        ),
    }


def _apply_operator_source_classification(
    features: Mapping[str, object],
    source_summary: Sequence[Mapping[str, object]],
    *,
    active_current: str,
) -> Dict[str, object]:
    """Classify display families from both Wick geometry and operator source.

    Explicit inter-current and same-current contractions remain penguin and
    self-energy geometries. For loop-free external routings, a genuine
    current-current source (O+-12 built from Q1, Q2) defines the tree family,
    including exchange and annihilation. A routing supported only by direct
    penguin sources (O+-34 ... O+-910 built from Q3--Q10) belongs to the
    penguin family even when the effective-operator drawing has no explicit
    loop. Mixed-source routings are drawn once in the tree family while their
    penguin source embeddings remain explicit metadata.  The classification
    reads the operator family, never the operator name.
    """

    result = dict(features)
    retained_families = sorted(
        {
            str(item.get("operator_family", ""))
            for item in source_summary
            if str(item.get("status", "")) != "rejected"
            and str(item.get("operator_family", ""))
        }
    )
    family_set = set(retained_families)
    has_current_current = CURRENT_CURRENT_OPERATOR_FAMILY in family_set
    has_direct_penguin = bool(family_set & DIRECT_PENGUIN_OPERATOR_FAMILIES)
    source_classes = []
    if has_current_current:
        source_classes.append("tree")
    if has_direct_penguin:
        source_classes.append("penguin")

    has_internal_contraction = bool(
        result.get("internal_operator_contractions")
        or result.get("internal_heavy_contractions")
    )
    participating_currents = {
        str(item.get("current", ""))
        for item in result.get("initial_light_participation", [])
        if isinstance(item, Mapping) and str(item.get("current", ""))
    }
    same_current_initial_absorption = bool(participating_currents) and (
        participating_currents == {str(active_current)}
    )
    mode = "wick_internal_contraction"
    if not has_internal_contraction:
        if has_current_current:
            result["diagram_class"] = "tree"
            result["operator_contraction_family"] = "tree"
            if has_direct_penguin:
                mode = (
                    "mixed_tree_penguin_same_current_external_annihilation"
                    if same_current_initial_absorption
                    else "mixed_tree_penguin_external_routing"
                )
            else:
                mode = (
                    "current_current_same_current_external_annihilation"
                    if same_current_initial_absorption
                    else "current_current_external_routing"
                )
        elif has_direct_penguin:
            result["diagram_class"] = "penguin"
            result["operator_contraction_family"] = "penguin"
            mechanism = str(result.get("derived_mechanism", ""))
            route = {
                "W-emission": "emission",
                "W-exchange": "exchange",
                "W-annihilation": "annihilation",
                "initial-light-rerouting": "rerouting",
            }.get(mechanism, "external-current-routing")
            result["derived_mechanism"] = f"direct-penguin-{route}"
            mode = (
                "direct_penguin_same_current_external_annihilation"
                if same_current_initial_absorption
                else "direct_penguin_external_routing"
            )
        else:
            mode = "unclassified_external_routing"

    diagram_class = str(result.get("diagram_class", ""))
    if has_internal_contraction:
        source_compatible = diagram_class in {"penguin", "self_energy"}
    elif has_current_current:
        source_compatible = diagram_class == "tree"
    elif has_direct_penguin:
        source_compatible = diagram_class == "penguin"
    else:
        source_compatible = False

    result["operator_source_families"] = retained_families
    result["operator_source_classes"] = source_classes
    result["source_classification_modes"] = [mode]
    result["operator_source_classification_passed"] = bool(
        retained_families and source_compatible
    )
    return result


def _visual_key(signature: Signature, endpoints: Mapping[str, Mapping[str, object]]) -> Tuple[object, ...]:
    features = _features(signature, endpoints)
    rows: List[Tuple[object, ...]] = []
    external_h_destinations: List[Tuple[str, str]] = []
    for upper_id, lower_id in signature:
        upper, lower = endpoints[upper_id], endpoints[lower_id]
        if upper["owner"] == "hamiltonian" and lower["owner"] == "hamiltonian":
            geometry = "same" if _current(upper) == _current(lower) else "inter"
            rows.append(("H-loop", geometry))
            continue
        if upper["owner"] == "hamiltonian":
            external_h_destinations.append(("upper", _visual_particle(lower)))
            continue
        if lower["owner"] == "hamiltonian":
            rows.append(("H-lower", _visual_particle(upper)))
            continue
        rows.append((_visual_particle(upper), _visual_particle(lower)))
    # Exchanging upper flavor labels of H changes no displayed topology.  Only
    # their unordered destinations are retained; loop current incidence was
    # already separated above.
    rows.extend(("H-upper", item[1]) for item in sorted(external_h_destinations))
    return (
        "four-fermion",
        features["diagram_class"],
        tuple(sorted(rows)),
    )


def _flavor_relation(left: str, right: str) -> Tuple[str, str]:
    fixed = {"u", "d", "s", "c", "b", "t"}
    if left == right:
        return "kept", "identical field flavors"
    if left in fixed and right in fixed:
        return "rejected", f"incompatible fixed flavors {left}!={right}"
    return "conditional", f"requires {left}={right}"


def _solve_flavor_equalities(
    equalities: Sequence[Tuple[str, str]],
    record: Mapping[str, object],
) -> Tuple[str, List[str]]:
    fixed = {"u", "d", "s", "c", "b", "t"}
    declared = record.get("flavor_domains", {})
    if not isinstance(declared, Mapping):
        declared = {}
    parent: Dict[str, str] = {}
    domains: Dict[str, set[str]] = {}

    def initial_domain(label: str) -> set[str]:
        if label in fixed:
            return {label}
        values = declared.get(label)
        if isinstance(values, Sequence) and not isinstance(values, (str, bytes)):
            return {str(item) for item in values}
        if label == "sum_light":
            return {"u", "d", "s"}
        return {"u", "d", "s"}

    def find(label: str) -> str:
        if label not in parent:
            parent[label] = label
            domains[label] = initial_domain(label)
        if parent[label] != label:
            parent[label] = find(parent[label])
        return parent[label]

    notes: List[str] = []
    conditional = False
    for left, right in equalities:
        left_root, right_root = find(left), find(right)
        if left != right:
            conditional = True
        if left_root == right_root:
            continue
        intersection = domains[left_root] & domains[right_root]
        parent[right_root] = left_root
        domains[left_root] = intersection
        if not intersection:
            notes.append(
                f"incompatible flavor domains for {left}={right}"
            )
            return "rejected", notes
    for label in list(parent):
        root = find(label)
        if not domains[root]:
            notes.append(f"empty flavor domain for {label}")
            return "rejected", notes
    return ("conditional" if conditional else "kept"), notes


def _source_compatibility(
    signature: Signature,
    endpoints: Mapping[str, Mapping[str, object]],
    record: Mapping[str, object],
) -> Dict[str, object]:
    fixed_flavors = {"u", "d", "s", "c", "b", "t"}

    def external_flavor(endpoint_id: str, endpoint: Mapping[str, object]) -> str:
        flavor = str(endpoint.get("flavor", "q"))
        if flavor in fixed_flavors:
            return flavor
        return f"@external:{endpoint_id}"

    constraints: List[str] = []
    status = "kept"
    hsig = record.get("hamiltonian_index_signature", {})
    upper_fields = hsig.get("upper_fields", []) if isinstance(hsig, Mapping) else []
    lower_fields = hsig.get("lower_fields", []) if isinstance(hsig, Mapping) else []
    equalities: List[Tuple[str, str]] = []
    for upper_id, lower_id in signature:
        upper, lower = endpoints[upper_id], endpoints[lower_id]
        left_flavor = None
        right_flavor = None
        if upper["owner"] == "hamiltonian":
            left_flavor = str(upper_fields[int(upper["slot"])]["flavor"])
        elif upper["owner"] in {"initial", "final"}:
            left_flavor = external_flavor(upper_id, upper)
        if lower["owner"] == "hamiltonian":
            right_flavor = str(lower_fields[int(lower["slot"])]["flavor"])
        elif lower["owner"] in {"initial", "final"}:
            right_flavor = external_flavor(lower_id, lower)
        if left_flavor is not None and right_flavor is not None:
            equalities.append((left_flavor, right_flavor))
            relation, note = _flavor_relation(left_flavor, right_flavor)
            constraints.append(note)
            if relation == "rejected":
                status = "rejected"
            elif relation == "conditional" and status == "kept":
                status = "conditional"
    solved_status, solver_notes = _solve_flavor_equalities(equalities, record)
    constraints.extend(solver_notes)
    if solved_status == "rejected":
        status = "rejected"
    elif solved_status == "conditional" and status == "kept":
        status = "conditional"
    return {
        "operator_id": record["id"],
        "operator_record_fingerprint": record["record_fingerprint"],
        "operator_family": record["family"],
        "status": status,
        "flavor_constraints": constraints,
        "color_embedding": record.get("color_embedding", ""),
        "chirality": record.get("chirality", []),
        "fierz_convention": record.get("fierz_convention", ""),
        "coefficient_source": f"{record.get('ckm', '')} {record.get('wilson', '')}".strip(),
    }


def _color_levi(first: int, second: int, third: int) -> int:
    if len({first, second, third}) < 3:
        return 0
    inversions = int(first > second) + int(first > third) + int(second > third)
    return -1 if inversions % 2 else 1


def _epsilon_network_sum(
    index_count: int, triples: Sequence[Tuple[int, int, int]]
) -> int:
    """Exact sum over all color assignments of a product of Levi-Civita symbols.

    The sum factorizes over connected components of the epsilon network; every
    index outside all epsilons contributes an independent factor 3.
    """

    parent = list(range(index_count))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for first, second, third in triples:
        for other in (second, third):
            left, right = find(first), find(other)
            if left != right:
                parent[right] = left
    components: Dict[int, List[Tuple[int, int, int]]] = defaultdict(list)
    for triple in triples:
        components[find(triple[0])].append(triple)
    used = {index for triple in triples for index in triple}
    total = 3 ** (index_count - len(used))
    for component_triples in components.values():
        indices = sorted({index for triple in component_triples for index in triple})
        position = {index: local for local, index in enumerate(indices)}
        total *= _epsilon_component_sum(
            len(indices),
            tuple(
                tuple(position[index] for index in triple)
                for triple in component_triples
            ),
        )
        if not total:
            break
    return total


@lru_cache(maxsize=None)
def _epsilon_component_sum(
    index_count: int, triples: Tuple[Tuple[int, ...], ...]
) -> int:
    component_sum = 0
    for assignment in product(range(3), repeat=index_count):
        value = 1
        for triple in triples:
            value *= _color_levi(*(assignment[index] for index in triple))
            if not value:
                break
        component_sum += value
    return component_sum


def _color_network_audit(
    light_signature: Signature,
    light_endpoints: Mapping[str, Mapping[str, object]],
    heavy_signature: Signature,
    heavy_endpoints: Mapping[str, Mapping[str, object]],
    initial: Sequence[Mapping[str, object]],
    final: Sequence[Mapping[str, object]],
    record: Mapping[str, object],
    active_heavy: str,
) -> Dict[str, object]:
    """Audit a color-definite source through its literal constituent labellings.

    O+- is realizable on a Wick graph iff at least one constituent color
    labelling closes to a nonzero network.  The color-symmetric/antisymmetric
    cancellations between constituents are graph-local KPW statements and are
    applied only in Module 7.
    """

    audits = []
    for constituent in record["constituents"]:
        labelled = {
            **record,
            "fields": [
                {**field, "color": color}
                for field, color in zip(
                    record["fields"], constituent["field_colors"]
                )
            ],
        }
        audits.append(
            (
                str(constituent["operator_source"]),
                _labelled_color_network_audit(
                    light_signature,
                    light_endpoints,
                    heavy_signature,
                    heavy_endpoints,
                    initial,
                    final,
                    labelled,
                    active_heavy,
                ),
            )
        )
    realizing = [
        source for source, audit in audits if audit["closed"] and audit["nonzero"]
    ]
    chosen = next(
        (audit for source, audit in audits if source in realizing), audits[0][1]
    )
    return {**chosen, "realizing_constituents": realizing}


def _labelled_color_network_audit(
    light_signature: Signature,
    light_endpoints: Mapping[str, Mapping[str, object]],
    heavy_signature: Signature,
    heavy_endpoints: Mapping[str, Mapping[str, object]],
    initial: Sequence[Mapping[str, object]],
    final: Sequence[Mapping[str, object]],
    record: Mapping[str, object],
    active_heavy: str,
) -> Dict[str, object]:
    """Contract the declared external and one operator color labelling exactly."""

    active_external_slot = _active_external_slot(initial, record)

    parent: Dict[str, str] = {}

    def add(node: str) -> None:
        parent.setdefault(node, node)

    def find(node: str) -> str:
        add(node)
        if parent[node] != node:
            parent[node] = find(parent[node])
        return parent[node]

    def union(left: str, right: str) -> None:
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parent[right_root] = left_root

    for endpoint_id in list(light_endpoints) + list(heavy_endpoints):
        add(endpoint_id)
    for upper_id, lower_id in list(light_signature) + list(heavy_signature):
        union(upper_id, lower_id)

    # Field flavor labels are not identities: an active heavy field and a
    # separately produced same-flavor field may legitimately share one label.
    # Key the color graph by ordered operator-field position instead.
    field_nodes: Dict[int, str] = {}
    upper_position = 0
    lower_position = 0
    active_field_position = -1
    for position, field in enumerate(record.get("fields", [])):
        if not isinstance(field, Mapping):
            continue
        endpoint = field.get("su3_endpoint")
        if isinstance(endpoint, Mapping):
            variance = str(endpoint.get("variance", ""))
            if variance == "upper":
                node = f"H:u:{upper_position}"
                upper_position += 1
            elif variance == "lower":
                node = f"H:l:{lower_position}"
                lower_position += 1
            else:
                node = ""
            if node and node in light_endpoints:
                field_nodes[position] = node
        if (
            field.get("flavor_space") == "heavy"
            and field.get("role") != "active_heavy"
            and f"HO:{position}" in heavy_endpoints
        ):
            field_nodes[position] = f"HO:{position}"
        if field.get("role") == "active_heavy":
            active_field_position = position

    active_field = next(
        (
            field
            for field in record.get("fields", [])
            if isinstance(field, Mapping) and field.get("role") == "active_heavy"
        ),
        None,
    )
    active_external_node = "COLOR:initial_active_heavy"
    active_operator_node = "COLOR:operator_active_heavy"
    if not isinstance(active_field, Mapping):
        return {
            "closed": False,
            "nonzero": False,
            "reason": "operator record has no active-heavy field",
        }
    add(active_external_node)
    add(active_operator_node)
    union(active_external_node, active_operator_node)
    if active_field_position < 0:
        return {
            "closed": False,
            "nonzero": False,
            "reason": "operator record has no active-heavy field position",
        }
    field_nodes[active_field_position] = active_operator_node

    external_nodes: Dict[Tuple[str, str, int], str] = {}
    active_assigned = False
    # External endpoints grouped by (stage, particle id); slots are compared
    # per query exactly as in a direct scan of the merged endpoint table.
    stage_owners = {
        "initial": "initial",
        "initial_heavy": "initial",
        "final": "final",
        "final_heavy": "final",
    }
    external_endpoints: Dict[Tuple[str, str], List[Tuple[str, Mapping[str, object]]]] = (
        defaultdict(list)
    )
    for endpoint_id, endpoint in {**light_endpoints, **heavy_endpoints}.items():
        stage = stage_owners.get(endpoint.get("owner"))
        if stage is not None:
            external_endpoints[(stage, str(endpoint.get("particle_id")))].append(
                (endpoint_id, endpoint)
            )

    def slot_candidates(stage: str, particle_id: str, slot_number: int) -> set[str]:
        return {
            endpoint_id
            for endpoint_id, endpoint in external_endpoints.get((stage, particle_id), ())
            if int(endpoint.get("slot", -1)) == slot_number
        }

    for particle in initial:
        for slot in particle.get("slots", []):
            if not isinstance(slot, Mapping):
                continue
            key = ("initial", str(particle.get("id")), int(slot.get("slot", 0)))
            if slot is active_external_slot:
                external_nodes[key] = active_external_node
                active_assigned = True
                continue
            candidates = slot_candidates(
                "initial", str(particle.get("id")), int(slot.get("slot", 0))
            )
            if len(candidates) == 1:
                external_nodes[key] = next(iter(candidates))
    for particle in final:
        for slot in particle.get("slots", []):
            if not isinstance(slot, Mapping):
                continue
            key = ("final", str(particle.get("id")), int(slot.get("slot", 0)))
            candidates = slot_candidates(
                "final", str(particle.get("id")), int(slot.get("slot", 0))
            )
            if len(candidates) == 1:
                external_nodes[key] = next(iter(candidates))

    missing_fields = []
    color_classes: Dict[str, List[str]] = defaultdict(list)
    for field_position, field in enumerate(record.get("fields", [])):
        if not isinstance(field, Mapping):
            continue
        field_id = str(field.get("id", ""))
        node = field_nodes.get(field_position)
        if not node:
            missing_fields.append(f"{field_id}@{field_position}")
            continue
        color = str(field.get("color", "")).strip()
        if not color:
            missing_fields.append(f"{field_id}@{field_position}")
            continue
        color_classes[color].append(node)
    for nodes in color_classes.values():
        for node in nodes[1:]:
            union(nodes[0], node)

    epsilon_nodes: List[Tuple[str, str, str]] = []
    missing_external = []
    for stage, particles in (("initial", initial), ("final", final)):
        for particle in particles:
            ordered = []
            for slot in sorted(
                (item for item in particle.get("slots", []) if isinstance(item, Mapping)),
                key=lambda item: int(item.get("slot", 0)),
            ):
                key = (stage, str(particle.get("id")), int(slot.get("slot", 0)))
                node = external_nodes.get(key)
                if node is None:
                    missing_external.append(":".join(map(str, key)))
                else:
                    ordered.append(node)
            color_tensor = particle.get("color_tensor", {})
            if not isinstance(color_tensor, Mapping):
                missing_external.append(f"{stage}:{particle.get('id')}:color_tensor")
                continue
            positions = [int(item) for item in color_tensor.get("positions", [])]
            kind = str(color_tensor.get("kind", ""))
            if kind == "delta" and len(positions) == 2 and len(ordered) > max(positions):
                union(ordered[positions[0]], ordered[positions[1]])
            elif kind in {"epsilon", "epsilon_bar"} and len(positions) == 3 and len(ordered) > max(positions):
                epsilon_nodes.append(tuple(ordered[index] for index in positions))
            elif kind == "diquark_antidiquark" and len(positions) == 4 and len(ordered) > max(positions):
                # epsilon_{abx} epsilon^{cdx}: the diquark's 3bar color contracts with the antidiquark's 3.
                shared = f"color_aux:{stage}:{particle.get('id')}"
                add(shared)
                epsilon_nodes.append((ordered[positions[0]], ordered[positions[1]], shared))
                epsilon_nodes.append((ordered[positions[2]], ordered[positions[3]], shared))
            elif kind == "none" and not ordered:
                pass
            elif kind == "none":
                missing_external.append(
                    f"{stage}:{particle.get('id')}:nonempty_color_tensor_none"
                )
            elif kind not in {"delta", "epsilon", "epsilon_bar", "diquark_antidiquark", "none"}:
                missing_external.append(f"{stage}:{particle.get('id')}:unsupported_color_tensor")

    closed = not missing_fields and not missing_external and active_assigned
    roots = sorted({find(node) for node in parent})
    exact_sum = 0
    if closed:
        root_index = {root: index for index, root in enumerate(roots)}
        reduced_epsilons = [tuple(root_index[find(node)] for node in triple) for triple in epsilon_nodes]
        exact_sum = _epsilon_network_sum(len(roots), reduced_epsilons)
    multiplicities = {color: len(nodes) for color, nodes in sorted(color_classes.items())}
    return {
        "closed": closed,
        "nonzero": closed and exact_sum != 0,
        "exact_color_sum": exact_sum,
        "color_equivalence_class_count": len(roots),
        "operator_color_label_multiplicities": multiplicities,
        "operator_color_labels_pairwise_closed": bool(multiplicities)
        and all(count == 2 for count in multiplicities.values()),
        "external_color_tensor_count": len(initial) + len(final),
        "missing_operator_fields": missing_fields,
        "missing_external_slots": missing_external,
        "active_heavy_color_line_closed": active_assigned,
        "method": "exact SU(3)_color delta/epsilon tensor-network sum",
    }


def _edge_labels(count: int) -> List[str]:
    labels = list("ijklmnoprstuvwxyzabcdefgh")
    if count > len(labels):
        labels.extend(f"x{index}" for index in range(count - len(labels)))
    return labels[:count]


def _tensor_factor(
    particle: Mapping[str, object],
    endpoint_ids: Sequence[str],
    endpoint_labels: Mapping[str, str],
    endpoints: Mapping[str, Mapping[str, object]],
    final: bool,
) -> str:
    upper = "".join(endpoint_labels[item] for item in endpoint_ids if endpoints[item]["variance"] == "upper")
    lower = "".join(endpoint_labels[item] for item in endpoint_ids if endpoints[item]["variance"] == "lower")
    symbol = str(particle["latex"])
    if final:
        symbol = rf"({symbol}^{{\rm T}})"
    else:
        symbol = rf"({symbol})"
    if upper:
        symbol += rf"^{{{upper}}}"
    if lower:
        symbol += rf"_{{{lower}}}"
    return symbol


def audit_machine_factor_closure(
    machine_factors: Sequence[Mapping[str, object]],
) -> Dict[str, object]:
    counts: Dict[str, Dict[str, int]] = {}
    malformed = []
    if not isinstance(machine_factors, Sequence) or isinstance(
        machine_factors, (str, bytes, bytearray)
    ) or not machine_factors:
        return {
            "index_closure": {},
            "closed": False,
            "malformed_factor_indices": [],
            "malformed_reason": "supported decay tensors require a non-empty machine_factors list",
            "audit_method": "independent recount of emitted machine_factors",
        }
    for factor_index, factor in enumerate(machine_factors):
        if not isinstance(factor, Mapping):
            malformed.append(factor_index)
            continue
        unknown = set(map(str, factor)) - MACHINE_FACTOR_KEYS
        if unknown:
            malformed.append(factor_index)
            continue
        if not isinstance(factor.get("tensor"), str) or not str(factor["tensor"]).strip():
            malformed.append(factor_index)
            continue
        if factor.get("stage") not in MACHINE_FACTOR_STAGES:
            malformed.append(factor_index)
            continue
        for variance in ("upper", "lower"):
            raw_labels = factor.get(variance, [])
            if not isinstance(raw_labels, list):
                malformed.append(factor_index)
                continue
            for raw_label in raw_labels:
                if not isinstance(raw_label, str) or not raw_label:
                    malformed.append(factor_index)
                    continue
                label = raw_label
                counts.setdefault(label, {"upper": 0, "lower": 0})[variance] += 1
    closed = not malformed and all(
        entry["upper"] == 1 and entry["lower"] == 1
        for entry in counts.values()
    )
    return {
        "index_closure": counts,
        "closed": closed,
        "malformed_factor_indices": sorted(set(malformed)),
        "audit_method": "independent recount of emitted machine_factors",
    }


def _graph_fingerprint(graph: Mapping[str, object]) -> str:
    payload = {key: value for key, value in graph.items() if key != "graph_fingerprint"}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _universal_graph_authority(
    graph: Mapping[str, object],
) -> Dict[str, object]:
    """Bind in-memory consumers to one generated graph."""

    return _issue_runtime_authority(
        graph,
        {
            "schema": GRAPH_AUTHORITY_SCHEMA,
            "graph_schema": graph.get("schema"),
            "graph_fingerprint": graph.get("graph_fingerprint"),
            "operator_record_refs": [
                {
                    "operator_source": record.get("id"),
                    "record_fingerprint": record.get("record_fingerprint"),
                }
                for record in graph["hamiltonian"]["operator_records"]
            ],
            "panel_count": len(graph["panels"]),
            "completeness_status": graph["completeness_certificate"].get("status"),
        },
        kind="universal_graph",
    )


def tensor_expression(
    signature: Signature,
    endpoints: Mapping[str, Mapping[str, object]],
    initial: Sequence[Mapping[str, object]],
    final: Sequence[Mapping[str, object]],
    h_symbol: str = "H",
) -> Dict[str, object]:
    endpoint_labels: Dict[str, str] = {}
    for label, (upper, lower) in zip(_edge_labels(len(signature)), signature):
        endpoint_labels[upper] = label
        endpoint_labels[lower] = label
    factors: List[str] = []
    tensor_factors: List[Dict[str, object]] = []
    machine_factors: List[Dict[str, object]] = []
    for particle in initial:
        ids = sorted(
            [item for item, meta in endpoints.items() if meta["owner"] == "initial" and meta["particle_id"] == particle["id"]],
            key=lambda item: int(endpoints[item]["slot"]),
        )
        factor = _tensor_factor(particle, ids, endpoint_labels, endpoints, False)
        factors.append(factor)
        tensor_factors.append({"owner": "initial", "particle_id": particle["id"], "factor": factor})
        machine_factors.append(
            {
                "tensor": f"I:{particle['id']}",
                "particle_id": particle["id"],
                "stage": "initial",
                "upper": [endpoint_labels[item] for item in ids if endpoints[item]["variance"] == "upper"],
                "lower": [endpoint_labels[item] for item in ids if endpoints[item]["variance"] == "lower"],
            }
        )
    h_uppers = sorted([item for item, meta in endpoints.items() if meta["owner"] == "hamiltonian" and meta["variance"] == "upper"], key=lambda item: int(endpoints[item]["slot"]))
    h_lowers = sorted([item for item, meta in endpoints.items() if meta["owner"] == "hamiltonian" and meta["variance"] == "lower"], key=lambda item: int(endpoints[item]["slot"]))
    h_factor = h_symbol
    if h_uppers:
        h_factor += rf"^{{{''.join(endpoint_labels[item] for item in h_uppers)}}}"
    if h_lowers:
        h_factor += rf"_{{{''.join(endpoint_labels[item] for item in h_lowers)}}}"
    factors.append(h_factor)
    tensor_factors.append({"owner": "hamiltonian", "factor": h_factor})
    machine_factors.append(
        {
            "tensor": "H",
            "stage": "hamiltonian",
            "upper": [endpoint_labels[item] for item in h_uppers],
            "lower": [endpoint_labels[item] for item in h_lowers],
        }
    )
    for particle in final:
        ids = sorted(
            [item for item, meta in endpoints.items() if meta["owner"] == "final" and meta["particle_id"] == particle["id"]],
            key=lambda item: int(endpoints[item]["slot"]),
        )
        factor = _tensor_factor(particle, ids, endpoint_labels, endpoints, True)
        factors.append(factor)
        tensor_factors.append({"owner": "final", "particle_id": particle["id"], "factor": factor})
        machine_factors.append(
            {
                "tensor": f"F:{particle['id']}",
                "particle_id": particle["id"],
                "stage": "final",
                "upper": [endpoint_labels[item] for item in ids if endpoints[item]["variance"] == "upper"],
                "lower": [endpoint_labels[item] for item in ids if endpoints[item]["variance"] == "lower"],
            }
        )
    closure_audit = audit_machine_factor_closure(machine_factors)
    return {
        "expression": " ".join(factors),
        "factors": tensor_factors,
        "machine_factors": machine_factors,
        "index_closure": closure_audit["index_closure"],
        "closed": closure_audit["closed"],
        "closure_audit": closure_audit,
    }


def _active_current(record: Mapping[str, object]) -> object:
    for field in record.get("fields", []):
        if isinstance(field, Mapping) and field.get("role") == "active_heavy":
            return field.get("current")
    raise ValueError(f"operator {record.get('id')}: no active-heavy field")


def _active_external_slot(
    initial: Sequence[Mapping[str, object]],
    record: Mapping[str, object],
) -> Mapping[str, object]:
    """Select the decaying external leg by role before using a canonical slot."""

    active_field = next(
        (
            field
            for field in record.get("fields", [])
            if isinstance(field, Mapping) and field.get("role") == "active_heavy"
        ),
        None,
    )
    if not isinstance(active_field, Mapping):
        raise ValueError(f"operator {record.get('id')}: no active-heavy field")
    active_flavor = str(active_field.get("flavor", ""))
    active_kind = "antiquark" if bool(active_field.get("barred")) else "quark"
    heavy_slots = [
        slot
        for particle in initial
        for slot in particle.get("slots", [])
        if isinstance(slot, Mapping) and bool(slot.get("heavy"))
    ]
    tagged = [
        slot
        for slot in heavy_slots
        if str(slot.get("role", "")).lower().replace("-", "_")
        == "active_heavy"
    ]
    if len(tagged) > 1:
        raise ValueError("initial valence state must mark exactly one slot as active_heavy")
    if tagged:
        selected = tagged[0]
        if str(selected.get("flavor", "")) != active_flavor or str(
            selected.get("kind", "quark")
        ) != active_kind:
            raise ValueError(
                "the tagged active_heavy external slot conflicts with the compiled operator"
            )
        return selected
    candidates = [
        slot
        for slot in heavy_slots
        if str(slot.get("flavor", "")) == active_flavor
        and str(slot.get("kind", "quark")) == active_kind
    ]
    if not candidates:
        raise ValueError(
            f"initial valence state has no {active_kind} active-heavy flavor {active_flavor}"
        )
    return candidates[0]


def _heavy_group_key(record: Mapping[str, object]) -> Tuple[object, ...]:
    fields = []
    for field in record.get("fields", []):
        if not isinstance(field, Mapping):
            continue
        if field.get("flavor_space") != "heavy" or field.get("role") == "active_heavy":
            continue
        fields.append(
            (
                bool(field.get("barred")),
                str(field.get("flavor")),
                str(field.get("current")),
                str(field.get("role")),
            )
        )
    return tuple(sorted(fields))


def _heavy_matchings(
    initial: Sequence[Mapping[str, object]],
    final: Sequence[Mapping[str, object]],
    record: Mapping[str, object],
    active_heavy: str,
) -> Dict[str, object]:
    """Enumerate heavy-flavor Wick lines that are SU(3)_F singlets."""

    endpoints: Dict[str, Dict[str, object]] = {}
    uppers: List[str] = []
    lowers: List[str] = []
    active_slot = _active_external_slot(initial, record)
    if str(active_slot.get("flavor", "")) != active_heavy:
        raise ValueError("compiled active-heavy flavor conflicts with the selected external slot")
    active_consumed = False

    def add(endpoint_id: str, variance: str, **metadata: object) -> None:
        endpoints[endpoint_id] = {"id": endpoint_id, "variance": variance, **metadata}
        (uppers if variance == "upper" else lowers).append(endpoint_id)

    for particle in initial:
        for slot in particle.get("slots", []):
            if not isinstance(slot, Mapping) or not slot.get("heavy"):
                continue
            flavor = str(slot.get("flavor", ""))
            kind = str(slot.get("kind", "quark"))
            if slot is active_slot:
                active_consumed = True
                continue
            variance = "upper" if kind == "quark" else "lower"
            add(
                f"HI:{particle['id']}:{slot['slot']}",
                variance,
                owner="initial_heavy",
                particle_id=particle["id"],
                slot=slot["slot"],
                kind=kind,
                flavor=flavor,
            )
    if not active_consumed:
        raise ValueError(f"initial valence state has no active heavy flavor {active_heavy}")
    for index, field in enumerate(record.get("fields", [])):
        if not isinstance(field, Mapping):
            continue
        if field.get("flavor_space") != "heavy" or field.get("role") == "active_heavy":
            continue
        variance = "upper" if bool(field.get("barred")) else "lower"
        add(
            f"HO:{index}",
            variance,
            owner="operator_heavy",
            slot=index,
            kind="quark" if variance == "upper" else "antiquark",
            flavor=str(field.get("flavor", "")),
            field=dict(field),
        )
    for particle in final:
        for slot in particle.get("slots", []):
            if not isinstance(slot, Mapping) or not slot.get("heavy"):
                continue
            kind = str(slot.get("kind", "quark"))
            variance = "lower" if kind == "quark" else "upper"
            add(
                f"HF:{particle['id']}:{slot['slot']}",
                variance,
                owner="final_heavy",
                particle_id=particle["id"],
                multiplet=str(particle.get("multiplet", particle["id"])),
                composition_class=str(particle.get("composition_class", "")),
                singlet_projection=bool(particle.get("singlet_projection", False)),
                tda_embedding=str(particle.get("tda_embedding", "")),
                slot=slot["slot"],
                kind=kind,
                flavor=str(slot.get("flavor", "")),
            )
    if len(uppers) != len(lowers):
        return {
            "status": "incompatible",
            "reason": f"heavy endpoints unbalanced: {len(uppers)} upper, {len(lowers)} lower",
            "endpoints": endpoints,
            "matchings": [],
            "explored": 0,
            "rejected": 0,
            "kept": 0,
            "accounting_passed": True,
            "raw_matching_metadata": [],
        }
    matchings = []
    rejected = 0
    rejected_rows = []
    explored = 0
    matching_metadata = []
    lower_position = {endpoint: index for index, endpoint in enumerate(lowers)}
    for lower_order in permutations(lowers):
        explored += 1
        signature = tuple(sorted(zip(uppers, lower_order)))
        parity = _permutation_sign([lower_position[item] for item in lower_order])
        matching_metadata.append(
            {
                "signature": signature_to_json(signature),
                "wick_permutation_sign": parity,
            }
        )
        compatible = True
        reasons = []
        for upper_id, lower_id in signature:
            if (
                endpoints[upper_id].get("owner") == "initial_heavy"
                and endpoints[lower_id].get("owner") == "initial_heavy"
            ):
                compatible = False
                reasons.append("forbidden initial-initial heavy Wick incidence")
            left = str(endpoints[upper_id].get("flavor", ""))
            right = str(endpoints[lower_id].get("flavor", ""))
            if left != right and left not in {"sum_heavy", "Q"} and right not in {"sum_heavy", "Q"}:
                compatible = False
                reasons.append(f"incompatible heavy flavors {left}!={right}")
                break
        if compatible:
            matchings.append(signature)
        else:
            rejected += 1
            rejected_rows.append(
                {
                    "signature": signature_to_json(signature),
                    "wick_permutation_sign": parity,
                    "reasons": reasons,
                }
            )
    return {
        "status": "complete" if matchings else "incompatible",
        "endpoints": endpoints,
        "matchings": matchings,
        "explored": explored,
        "rejected": rejected,
        "rejected_matchings": rejected_rows,
        "kept": len(matchings),
        "accounting_passed": explored == rejected + len(matchings),
        "raw_matching_metadata": matching_metadata,
    }


def _heavy_features(
    signature: Signature, endpoints: Mapping[str, Mapping[str, object]]
) -> Dict[str, object]:
    internal = []
    spectators = []
    final_pairs = []
    final_connections: Dict[str, List[Dict[str, object]]] = defaultdict(list)
    final_metadata: Dict[str, Mapping[str, object]] = {}
    for upper_id, lower_id in signature:
        upper, lower = endpoints[upper_id], endpoints[lower_id]
        for endpoint, partner in ((upper, lower), (lower, upper)):
            if endpoint.get("owner") != "final_heavy":
                continue
            particle_id = str(endpoint.get("particle_id"))
            final_metadata[particle_id] = endpoint
            final_connections[particle_id].append(
                {
                    "slot": endpoint.get("slot"),
                    "partner_owner": partner.get("owner"),
                    "partner_particle": partner.get("particle_id"),
                    "flavor": endpoint.get("flavor"),
                }
            )
        if upper["owner"] == "operator_heavy" and lower["owner"] == "operator_heavy":
            internal.append(
                {
                    "upper": upper_id,
                    "lower": lower_id,
                    "geometry": "same_current_self_loop"
                    if _current(upper) == _current(lower)
                    else "inter_current_two_vertex",
                    "flavor": upper.get("flavor"),
                    "upper_current": _current(upper),
                    "lower_current": _current(lower),
                }
            )
        elif {upper["owner"], lower["owner"]} == {"initial_heavy", "final_heavy"}:
            spectators.append(
                {
                    "flavor": upper.get("flavor"),
                    "initial_particle": (
                        upper if upper["owner"] == "initial_heavy" else lower
                    ).get("particle_id"),
                    "final_particle": (
                        upper if upper["owner"] == "final_heavy" else lower
                    ).get("particle_id"),
                }
            )
        elif upper["owner"] == "final_heavy" and lower["owner"] == "final_heavy":
            final_pairs.append(
                {
                    "upper_particle": upper.get("particle_id"),
                    "lower_particle": lower.get("particle_id"),
                    "flavor": upper.get("flavor"),
                }
            )
    singlet_realizations = []
    disconnected_particles = []
    for particle_id, connections in sorted(final_connections.items()):
        endpoint = final_metadata[particle_id]
        directly_connected = any(
            item["partner_owner"] in {"operator_heavy", "initial_heavy"}
            for item in connections
        )
        only_final_pairs = bool(connections) and all(
            item["partner_owner"] == "final_heavy" for item in connections
        )
        if only_final_pairs:
            disconnected_particles.append(
                {
                    "particle": particle_id,
                    "sector": "heavy_pair",
                    "connection": "fermion_disconnected",
                    "required_long_distance_connection": "gluons_or_photons",
                }
            )
        if not _declared_flavor_singlet(endpoint):
            continue
        singlet_realizations.append(
            {
                "particle": particle_id,
                "realization": "heavy_pair_singlet",
                "connection": (
                    "fermion_connected"
                    if directly_connected
                    else "fermion_disconnected"
                ),
                "pair_flavors": sorted(
                    {str(item.get("flavor")) for item in connections}
                ),
                "source": "derived_from_heavy_wick_incidence",
            }
        )
    return {
        "internal_heavy_contractions": internal,
        "heavy_spectator_lines": spectators,
        "heavy_final_final_pairings": final_pairs,
        "heavy_singlet_realizations": singlet_realizations,
        "heavy_fermion_disconnected_components": disconnected_particles,
    }


def _declared_nonfermionic_singlets(
    final: Sequence[Mapping[str, object]],
) -> List[Dict[str, object]]:
    realizations = []
    for particle in final:
        if _multiplet_key(particle.get("multiplet")) != "flavorsinglet":
            continue
        composition = str(particle.get("composition_class", ""))
        if composition != "gluonic_singlet":
            continue
        realizations.append(
            {
                "particle": str(particle.get("id")),
                "realization": "gluonic_singlet",
                "connection": "fermion_disconnected_by_definition",
                "source": "declared_external_fock_composition",
            }
        )
    return realizations


def _heavy_visual_key(
    signature: Signature, endpoints: Mapping[str, Mapping[str, object]]
) -> Tuple[object, ...]:
    rows = []
    for upper_id, lower_id in signature:
        upper, lower = endpoints[upper_id], endpoints[lower_id]
        if upper["owner"] == "operator_heavy" and lower["owner"] == "operator_heavy":
            rows.append(
                (
                    "heavy-loop",
                    str(upper.get("flavor")),
                    "same" if _current(upper) == _current(lower) else "inter",
                )
            )
        else:
            def external_descriptor(endpoint: Mapping[str, object]) -> tuple[str, ...]:
                owner = str(endpoint.get("owner", ""))
                if owner in {"initial_heavy", "final_heavy"}:
                    return (
                        owner,
                        str(endpoint.get("particle_id", "")),
                        str(endpoint.get("kind", "")),
                        str(endpoint.get("flavor", "")),
                    )
                return (
                    owner,
                    str(endpoint.get("current", _current(endpoint) or "")),
                    str(endpoint.get("kind", "")),
                    str(endpoint.get("flavor", "")),
                )
            upper_descriptor = external_descriptor(upper)
            lower_descriptor = external_descriptor(lower)
            rows.append(
                (
                    *upper_descriptor,
                    *lower_descriptor,
                )
            )
    return tuple(sorted(rows))


def _current_role(current: object, active_current: object) -> str:
    """Name an operator current by incidence, not by an arbitrary integer."""

    value = str(current or "")
    if not value:
        return ""
    return "active" if value == str(active_current or "") else "secondary"


def _final_particle_visual_maps(
    final: Sequence[Mapping[str, object]],
) -> List[Dict[str, str]]:
    """Enumerate canonical labels for exchangeable final-particle slots.

    Particle IDs are bookkeeping labels.  A declared exchangeable-slot orbit
    therefore acts on the visible incidence graph, while a particle outside
    such an orbit keeps a fixed label.  Slot ordering is handled separately
    because the drawing shows only a hadron brace, not an internal coupling.
    """

    fixed: Dict[str, str] = {}
    groups: Dict[Tuple[str, str, Tuple[str, ...]], List[str]] = defaultdict(list)
    for particle in final:
        particle_id = str(particle.get("id", ""))
        exchangeable_group = str(
            particle.get("exchangeable_slot_group", "")
        ).strip()
        if not exchangeable_group:
            fixed[particle_id] = f"particle:{particle_id}"
            continue
        slot_kinds = tuple(
            str(slot.get("kind", ""))
            for slot in particle.get("slots", [])
            if isinstance(slot, Mapping)
        )
        groups[
            (
                exchangeable_group,
                str(particle.get("multiplet", "")),
                slot_kinds,
            )
        ].append(particle_id)

    group_options: List[List[Dict[str, str]]] = []
    for (group, multiplet, _slot_kinds), members in sorted(groups.items()):
        tokens = [
            f"exchangeable:{group}:{multiplet}:{index}"
            for index in range(len(members))
        ]
        group_options.append(
            [
                dict(zip(members, candidate))
                for candidate in permutations(tokens)
            ]
        )
    if not group_options:
        return [fixed]
    return [
        fixed
        | {
            particle_id: token
            for mapping in combination
            for particle_id, token in mapping.items()
        }
        for combination in product(*group_options)
    ]


def _initial_visual_slot(
    line: Mapping[str, object],
    initial_by_id: Mapping[str, Mapping[str, object]],
) -> object:
    """Return only the initial-slot information not removed by symmetry."""

    origin = str(line.get("origin", ""))
    if not origin.startswith("initial:") or origin == "initial:active_heavy":
        return ""
    particle_id = origin.split(":", 1)[1]
    particle = initial_by_id.get(particle_id, {})
    light_slots = [
        slot
        for slot in particle.get("light_slots", [])
        if isinstance(slot, Mapping)
    ]
    raw_slot = line.get("initial_slot")
    if raw_slot is None:
        left_flavor = str(line.get("left", ""))
        raw_slot = next(
            (
                slot.get("slot")
                for slot in light_slots
                if str(slot.get("flavor", "")) == left_flavor
            ),
            None,
        )
    if raw_slot is None:
        return ""
    slot = int(raw_slot)
    symmetry = particle.get("symmetry", {})
    if isinstance(symmetry, str):
        symmetry = {"kind": symmetry, "positions": list(range(len(light_slots)))}
    if not isinstance(symmetry, Mapping):
        return f"slot:{slot}"
    groups = (
        symmetry.get("groups", [])
        if str(symmetry.get("kind", "none")).lower() == "independent_groups"
        else [symmetry]
    )
    for group_index, group in enumerate(groups):
        if not isinstance(group, Mapping):
            continue
        kind = str(group.get("kind", "none")).lower()
        if kind not in {
            "antisymmetric_pair",
            "symmetric_pair",
            "fully_symmetric",
            "symmetric",
        }:
            continue
        positions = [
            int(position)
            for position in group.get("positions", [])
            if 0 <= int(position) < len(light_slots)
        ]
        physical_slots = {
            int(light_slots[position].get("slot", position))
            for position in positions
        }
        if slot in physical_slots:
            return f"symmetry_orbit:{group_index}"
    return f"slot:{slot}"


def _render_topology_key(
    panel: Mapping[str, object],
    initial: Sequence[Mapping[str, object]],
    final: Sequence[Mapping[str, object]],
) -> Tuple[object, ...]:
    """Canonicalize the incidence data that is actually visible in a panel.

    Loop flavor, operator name, color embedding, and Hamiltonian index shape are
    source realizations of a topology.  They must not duplicate a quark-flow
    drawing when all visible incidences agree.
    """

    layout = panel.get("layout", {})
    features = panel.get("features", {})
    if not isinstance(layout, Mapping) or not isinstance(features, Mapping):
        raise ValueError("panel is missing graph-first layout/features data")
    active_current = layout.get("active_current", "")
    lines = [
        item for item in layout.get("lines", []) if isinstance(item, Mapping)
    ]
    external_weak_quarks = [
        index for index, line in enumerate(lines)
        if line.get("operator_current") is not None
        and line.get("kind") == "quark" and line.get("target_particle")
    ]
    pair_kinds = {
        str(vertex.get("id", "")): str(vertex.get("kind", ""))
        for vertex in layout.get("pair_vertices", [])
        if isinstance(vertex, Mapping)
    }
    initial_by_id = {
        str(particle.get("id", "")): particle for particle in initial
    }
    internal_descriptors = []
    for contraction in layout.get("internal_contractions", []):
        if not isinstance(contraction, Mapping):
            continue
        internal_descriptors.append(
            (
                str(contraction.get("geometry", "")),
                _current_role(contraction.get("upper_current", ""), active_current),
                _current_role(contraction.get("lower_current", ""), active_current),
            )
        )
    candidates: List[Tuple[object, ...]] = []
    # The external H-upper exchange is a visual quotient, including the
    # heavy-current outgoing leg. Preserve all current incidences for loops.
    exchanges = [None]
    if features.get("diagram_class") == "tree" and not internal_descriptors and len(external_weak_quarks) == 2:
        left, right = external_weak_quarks
        exchanges.append({left: right, right: left})
    for particle_map, exchange in product(_final_particle_visual_maps(final), exchanges):
        vacuum_groups: Dict[str, List[Tuple[object, ...]]] = defaultdict(list)
        visible_lines: List[Tuple[object, ...]] = []
        for line_index, line in enumerate(lines):
            pair_vertex = str(line.get("pair_vertex", ""))
            destination = lines[exchange[line_index]] if exchange and line_index in exchange else line
            target_particle = str(destination.get("target_particle", ""))
            line_descriptor = (
                str(line.get("kind", "")),
                particle_map.get(
                    target_particle, f"particle:{target_particle}"
                ),
            )
            if pair_kinds.get(pair_vertex) == "vacuum":
                vacuum_groups[pair_vertex].append(line_descriptor)
                continue
            origin = str(line.get("origin", ""))
            if origin.startswith("weak_current:"):
                origin = "weak_current:" + _current_role(
                    origin.split(":", 1)[1], active_current
                )
            elif origin == "initial:active_heavy":
                origin = "initial:active_heavy"
            current_role = _current_role(
                line.get("operator_current", ""), active_current
            )
            visible_lines.append(
                (
                    origin,
                    str(line.get("route_role", "")),
                    current_role,
                    bool(line.get("weak", False)),
                    *line_descriptor,
                    _initial_visual_slot(line, initial_by_id),
                )
            )

        # Strong-pair vertex IDs are dummy graph labels.  Their endpoint
        # incidence, not their numbering, distinguishes visible pair fans.
        pair_descriptors = tuple(
            sorted(tuple(sorted(group)) for group in vacuum_groups.values())
        )
        candidates.append(
            (
                "renderer-visible-incidence",
                str(features.get("diagram_class", "")),
                str(features.get("contraction_geometry_class", "")),
                tuple(sorted(visible_lines)),
                pair_descriptors,
                tuple(sorted(internal_descriptors)),
            )
        )
    if not candidates:
        raise ValueError("final-particle visual canonicalization produced no map")
    return min(candidates)


def _visual_realization(panel: Mapping[str, object]) -> Dict[str, object]:
    return {
        "graph_panel_id": panel.get("name"),
        "shape_group": panel.get("shape_group", {}),
        "algebraic_visual_key": panel.get("visual_key"),
        "signature": panel.get("signature", []),
        "heavy_signature": panel.get("heavy_signature", []),
        "algebraic_orbits": panel.get("algebraic_orbits", []),
        "derived_mechanism": panel.get("features", {}).get(
            "derived_mechanism", ""
        ),
        "operator_sources": sorted(
            {
                str(item.get("operator_id"))
                for item in panel.get("source_embeddings", [])
                if isinstance(item, Mapping) and item.get("operator_id")
            }
        ),
    }


def _merge_render_equivalent_panels(
    panels: Sequence[Mapping[str, object]],
    initial: Sequence[Mapping[str, object]],
    final: Sequence[Mapping[str, object]],
) -> List[Dict[str, object]]:
    """Keep one drawing per physical visible incidence graph."""

    groups: Dict[Tuple[object, ...], List[Mapping[str, object]]] = defaultdict(list)
    for panel in panels:
        groups[_render_topology_key(panel, initial, final)].append(panel)

    merged: List[Dict[str, object]] = []
    for render_key, rows in sorted(groups.items(), key=lambda item: repr(item[0])):
        ordered = sorted(
            rows,
            key=lambda item: (
                bool(item.get("vanishes_in_su3_limit")),
                str(item.get("name", "")),
            ),
        )
        representative = dict(ordered[0])
        if not all(row.get("vanishes_in_su3_limit") for row in ordered):
            representative.pop("vanishes_in_su3_limit", None)
        orientations: List[Dict[str, object]] = []
        source_embedding_by_id: Dict[str, Dict[str, object]] = {}
        algebraic_orbits = []
        for row in ordered:
            shape_group = dict(row.get("shape_group", {}))
            source_visual_key = str(row.get("visual_key", ""))
            for orientation in row.get("raw_orientations", []):
                if not isinstance(orientation, Mapping):
                    continue
                enriched = dict(orientation)
                enriched.setdefault("shape_group", shape_group)
                enriched.setdefault("source_visual_key", source_visual_key)
                enriched.setdefault("source_graph_panel_id", row.get("name"))
                orientations.append(enriched)
            for embedding in row.get("source_embeddings", []):
                if not isinstance(embedding, Mapping):
                    continue
                operator_id = str(embedding.get("operator_id", ""))
                if not operator_id:
                    continue
                existing = source_embedding_by_id.get(operator_id)
                if existing is None:
                    source_embedding_by_id[operator_id] = dict(embedding)
                    continue
                for key in (
                    "operator_record_fingerprint",
                    "operator_family",
                    "fierz_convention",
                ):
                    if existing.get(key) != embedding.get(key):
                        raise ValueError(
                            "render-equivalent panels disagree on source "
                            f"metadata for {operator_id}: {key}"
                        )
                statuses = [
                    str(status)
                    for status in (
                        list(existing.get("orientation_statuses", []))
                        + list(embedding.get("orientation_statuses", []))
                    )
                ]
                existing["orientation_statuses"] = statuses
                unique_statuses = set(statuses)
                existing["status"] = (
                    next(iter(unique_statuses))
                    if len(unique_statuses) == 1
                    else "partial"
                )
                existing["color_networks_closed"] = bool(
                    existing.get("color_networks_closed", False)
                    and embedding.get("color_networks_closed", False)
                )
                for key in (
                    "hamiltonian_irreps",
                    "projected_zero_hamiltonian_irreps",
                ):
                    if key in existing or key in embedding:
                        existing[key] = sorted(
                            {
                                str(item)
                                for item in (
                                    list(existing.get(key, []))
                                    + list(embedding.get(key, []))
                                )
                            }
                        )
            algebraic_orbits.extend(str(item) for item in row.get("algebraic_orbits", []))

        representative["raw_orientations"] = orientations
        representative["source_embeddings"] = [
            source_embedding_by_id[operator_id]
            for operator_id in sorted(source_embedding_by_id)
        ]
        representative["algebraic_orbits"] = sorted(set(algebraic_orbits))
        representative["visual_realizations"] = [
            _visual_realization(row) for row in ordered
        ]
        representative["merged_graph_panel_ids"] = [
            str(row.get("name", "")) for row in ordered
        ]
        representative["render_equivalence_key"] = repr(render_key)
        representative["visual_key"] = repr(render_key)
        representative["features"] = dict(representative.get("features", {}))
        representative["features"]["derived_mechanisms"] = sorted(
            {
                str(row.get("features", {}).get("derived_mechanism", ""))
                for row in ordered
                if str(row.get("features", {}).get("derived_mechanism", ""))
            }
        )
        for feature_key in (
            "operator_source_families",
            "operator_source_classes",
            "source_classification_modes",
        ):
            representative["features"][feature_key] = sorted(
                {
                    str(item)
                    for row in ordered
                    for item in row.get("features", {}).get(feature_key, [])
                    if str(item)
                }
            )
        representative["features"][
            "operator_source_classification_passed"
        ] = all(
            row.get("features", {}).get(
                "operator_source_classification_passed"
            )
            is True
            for row in ordered
        )
        representative["features"]["source_realization_count"] = len(ordered)
        merged.append(representative)
    return merged


def _routing(
    signature: Signature,
    endpoints: Mapping[str, Mapping[str, object]],
    initial: Sequence[Mapping[str, object]],
    final: Sequence[Mapping[str, object]],
    record: Mapping[str, object],
    heavy_signature: Signature = (),
    heavy_endpoints: Mapping[str, Mapping[str, object]] | None = None,
) -> Dict[str, object]:
    lines: List[Dict[str, object]] = []
    pair_vertices: List[Dict[str, object]] = []
    wick_edges: List[Dict[str, object]] = []
    active_slots = [_active_external_slot(initial, record)]
    active_flavor = str(active_slots[0].get("flavor", "Q"))
    active_label = (
        f"anti:{active_flavor}"
        if str(active_slots[0].get("kind", "quark")) == "antiquark"
        else active_flavor
    )
    active_current = _active_current(record)
    pair_index = 0
    for edge_index, (upper_id, lower_id) in enumerate(signature):
        upper, lower = endpoints[upper_id], endpoints[lower_id]
        wick_edges.append({"edge": edge_index, "upper": upper_id, "lower": lower_id})
        if upper["owner"] == "initial" and lower["owner"] == "final":
            lines.append(
                {
                    "source": str(upper.get("flavor", "q")),
                    "left": str(upper.get("flavor", "q")),
                    "origin": f"initial:{upper['particle_id']}",
                    "target_particle": lower["particle_id"],
                    "target_slot": lower["slot"],
                    "kind": "quark",
                    "weak": False,
                    "wick_edge": edge_index,
                }
            )
        elif upper["owner"] == "final" and lower["owner"] == "initial":
            anti_source = f"anti:{lower.get('flavor', 'q')}"
            lines.append(
                {
                    "source": anti_source,
                    "left": anti_source,
                    "origin": f"initial:{lower['particle_id']}",
                    "target_particle": upper["particle_id"],
                    "target_slot": upper["slot"],
                    "kind": "antiquark",
                    "weak": False,
                    "wick_edge": edge_index,
                }
            )
        elif upper["owner"] == "final" and lower["owner"] == "final":
            pair_index += 1
            pair_id = f"vacuum_pair_{pair_index}"
            pair_vertices.append(
                {"id": pair_id, "kind": "vacuum", "crossed_dot": False}
            )
            lines.extend(
                [
                    {
                        "source": f"q_{pair_index}",
                        "origin": pair_id,
                        "pair_vertex": pair_id,
                        "target_particle": lower["particle_id"],
                        "target_slot": lower["slot"],
                        "kind": "quark",
                        "wick_edge": edge_index,
                    },
                    {
                        "source": f"anti:q_{pair_index}",
                        "origin": pair_id,
                        "pair_vertex": pair_id,
                        "target_particle": upper["particle_id"],
                        "target_slot": upper["slot"],
                        "kind": "antiquark",
                        "wick_edge": edge_index,
                    },
                ]
            )
        elif upper["owner"] == "hamiltonian" and lower["owner"] == "final":
            field = upper.get("field", {})
            source = str(field.get("flavor", "q_H")) if isinstance(field, Mapping) else "q_H"
            lines.append(
                {
                    "source": source,
                    "left": active_label,
                    "origin": "initial:active_heavy" if _current(upper) == active_current else f"weak_current:{_current(upper)}",
                    "pair_vertex": f"weak_current_{_current(upper)}",
                    "operator_current": _current(upper),
                    "target_particle": lower["particle_id"],
                    "target_slot": lower["slot"],
                    "kind": "quark",
                    "weak": _current(upper) == active_current,
                    "wick_edge": edge_index,
                }
            )
        elif upper["owner"] == "final" and lower["owner"] == "hamiltonian":
            field = lower.get("field", {})
            source = f"anti:{field.get('flavor', 'q_H')}" if isinstance(field, Mapping) else "anti:q_H"
            lines.append(
                {
                    "source": source,
                    "origin": f"weak_current:{_current(lower)}",
                    "pair_vertex": f"weak_current_{_current(lower)}",
                    "operator_current": _current(lower),
                    "target_particle": upper["particle_id"],
                    "target_slot": upper["slot"],
                    "kind": "antiquark",
                    "wick_edge": edge_index,
                }
            )
        # Internal H-H and initial-H edges stay in wick_edges.  The renderer
        # uses operator current incidence to draw their loop/exchange geometry.
    heavy_endpoints = heavy_endpoints or {}
    for heavy_edge_index, (upper_id, lower_id) in enumerate(heavy_signature, start=len(signature)):
        upper, lower = heavy_endpoints[upper_id], heavy_endpoints[lower_id]
        wick_edges.append(
            {"edge": heavy_edge_index, "upper": upper_id, "lower": lower_id, "flavor_space": "heavy"}
        )
        if upper["owner"] == "initial_heavy" and lower["owner"] == "final_heavy":
            lines.append(
                {
                    "source": str(upper.get("flavor", "Q")),
                    "left": str(upper.get("flavor", "Q")),
                    "origin": f"initial:{upper['particle_id']}",
                    "target_particle": lower["particle_id"],
                    "target_slot": lower["slot"],
                    "kind": "quark",
                    "weak": False,
                    "wick_edge": heavy_edge_index,
                    "flavor_space": "heavy",
                }
            )
        elif upper["owner"] == "final_heavy" and lower["owner"] == "initial_heavy":
            anti_source = f"anti:{lower.get('flavor', 'Q')}"
            lines.append(
                {
                    "source": anti_source,
                    "left": anti_source,
                    "origin": f"initial:{lower['particle_id']}",
                    "target_particle": upper["particle_id"],
                    "target_slot": upper["slot"],
                    "kind": "antiquark",
                    "weak": False,
                    "wick_edge": heavy_edge_index,
                    "flavor_space": "heavy",
                }
            )
        elif upper["owner"] == "final_heavy" and lower["owner"] == "final_heavy":
            pair_index += 1
            pair_id = f"vacuum_pair_{pair_index}"
            pair_vertices.append(
                {
                    "id": pair_id,
                    "kind": "vacuum",
                    "crossed_dot": False,
                    "flavor_space": "heavy",
                }
            )
            quark_flavor = str(lower.get("flavor", "Q"))
            antiquark_flavor = str(upper.get("flavor", "Q"))
            lines.extend(
                [
                    {
                        "source": quark_flavor,
                        "origin": pair_id,
                        "pair_vertex": pair_id,
                        "target_particle": lower["particle_id"],
                        "target_slot": lower["slot"],
                        "kind": "quark",
                        "wick_edge": heavy_edge_index,
                        "flavor_space": "heavy",
                    },
                    {
                        "source": f"anti:{antiquark_flavor}",
                        "origin": pair_id,
                        "pair_vertex": pair_id,
                        "target_particle": upper["particle_id"],
                        "target_slot": upper["slot"],
                        "kind": "antiquark",
                        "wick_edge": heavy_edge_index,
                        "flavor_space": "heavy",
                    },
                ]
            )
        elif upper["owner"] == "operator_heavy" and lower["owner"] == "final_heavy":
            current = _current(upper)
            lines.append(
                {
                    "source": str(upper.get("flavor", "Q")),
                    "left": active_label,
                    "origin": "initial:active_heavy" if current == active_current else f"weak_current:{current}",
                    "pair_vertex": f"weak_current_{current}",
                    "operator_current": current,
                    "target_particle": lower["particle_id"],
                    "target_slot": lower["slot"],
                    "kind": "quark",
                    "weak": current == active_current,
                    "wick_edge": heavy_edge_index,
                    "flavor_space": "heavy",
                }
            )
        elif upper["owner"] == "final_heavy" and lower["owner"] == "operator_heavy":
            current = _current(lower)
            lines.append(
                {
                    "source": f"anti:{lower.get('flavor', 'Q')}",
                    "origin": f"weak_current:{current}",
                    "pair_vertex": f"weak_current_{current}",
                    "operator_current": current,
                    "target_particle": upper["particle_id"],
                    "target_slot": upper["slot"],
                    "kind": "antiquark",
                    "wick_edge": heavy_edge_index,
                    "flavor_space": "heavy",
                }
            )

    # Join an initial light participant to the external partner on the same
    # four-fermion current.  This is the graph-theoretic W-exchange/annihilation
    # through-line: the crossed dot lies between its initial and final ends.
    edge_number = {pair: index for index, pair in enumerate(signature)}

    def append_initial_stub(
        initial_endpoint: Mapping[str, object],
        *,
        current: object,
        wick_edge: int,
        flavor_space: str = "light",
    ) -> None:
        flavor = str(initial_endpoint.get("flavor", "q"))
        kind = str(initial_endpoint.get("kind", "quark"))
        source = f"anti:{flavor}" if kind == "antiquark" else flavor
        lines.append(
            {
                "source": source,
                "left": source,
                "origin": f"initial:{initial_endpoint.get('particle_id', 'I')}",
                "initial_slot": initial_endpoint.get("slot"),
                "target_particle": "",
                "target_slot": None,
                "terminal_vertex": f"weak_current_{current}",
                "route_role": "initial_to_weak",
                "kind": kind,
                "weak": True,
                "operator_current": current,
                "wick_edge": wick_edge,
                "flavor_space": flavor_space,
            }
        )

    for upper_id, lower_id in signature:
        upper, lower = endpoints[upper_id], endpoints[lower_id]
        if upper["owner"] == "initial" and lower["owner"] == "hamiltonian":
            current = _current(lower)
            partner = next(
                (
                    (other_upper, other_lower)
                    for other_upper, other_lower in signature
                    if endpoints[other_upper]["owner"] == "hamiltonian"
                    and endpoints[other_lower]["owner"] == "final"
                    and _current(endpoints[other_upper]) == current
                ),
                None,
            )
            linked_to_final = False
            if partner is not None:
                partner_edge = edge_number[partner]
                for line in lines:
                    if line.get("wick_edge") == partner_edge:
                        line.update(
                            {
                                "origin": f"initial:{upper['particle_id']}",
                                "initial_slot": upper.get("slot"),
                                "left": str(upper.get("flavor", "q")),
                                "weak": True,
                                "operator_current": current,
                                "initial_wick_edge": edge_number[(upper_id, lower_id)],
                            }
                        )
                        line.pop("pair_vertex", None)
                        linked_to_final = True
                        break
            if not linked_to_final:
                append_initial_stub(
                    upper,
                    current=current,
                    wick_edge=edge_number[(upper_id, lower_id)],
                )
        elif upper["owner"] == "hamiltonian" and lower["owner"] == "initial":
            current = _current(upper)
            partner = next(
                (
                    (other_upper, other_lower)
                    for other_upper, other_lower in signature
                    if endpoints[other_upper]["owner"] == "final"
                    and endpoints[other_lower]["owner"] == "hamiltonian"
                    and _current(endpoints[other_lower]) == current
                ),
                None,
            )
            linked_to_final = False
            if partner is not None:
                partner_edge = edge_number[partner]
                for line in lines:
                    if line.get("wick_edge") == partner_edge:
                        line.update(
                            {
                                "origin": f"initial:{lower['particle_id']}",
                                "initial_slot": lower.get("slot"),
                                "left": (
                                    f"anti:{lower.get('flavor', 'q')}"
                                    if str(lower.get("kind", "")) == "antiquark"
                                    else str(lower.get("flavor", "q"))
                                ),
                                "weak": True,
                                "operator_current": current,
                                "initial_wick_edge": edge_number[(upper_id, lower_id)],
                            }
                        )
                        line.pop("pair_vertex", None)
                        linked_to_final = True
                        break
            if not linked_to_final:
                append_initial_stub(
                    lower,
                    current=current,
                    wick_edge=edge_number[(upper_id, lower_id)],
                )

    heavy_edge_number = {
        pair: index for index, pair in enumerate(heavy_signature, start=len(signature))
    }
    for upper_id, lower_id in heavy_signature:
        upper, lower = heavy_endpoints[upper_id], heavy_endpoints[lower_id]
        if upper["owner"] == "initial_heavy" and lower["owner"] == "operator_heavy":
            current = _current(lower)
            partner = next(
                (
                    (other_upper, other_lower)
                    for other_upper, other_lower in heavy_signature
                    if heavy_endpoints[other_upper]["owner"] == "operator_heavy"
                    and heavy_endpoints[other_lower]["owner"] == "final_heavy"
                    and _current(heavy_endpoints[other_upper]) == current
                ),
                None,
            )
            linked_to_final = False
            if partner is not None:
                partner_edge = heavy_edge_number[partner]
                for line in lines:
                    if line.get("wick_edge") == partner_edge:
                        line.update(
                            {
                                "origin": f"initial:{upper.get('particle_id', 'I')}",
                                "initial_slot": upper.get("slot"),
                                "left": str(upper.get("flavor", "Q")),
                                "weak": True,
                                "operator_current": current,
                                "initial_wick_edge": heavy_edge_number[(upper_id, lower_id)],
                            }
                        )
                        line.pop("pair_vertex", None)
                        linked_to_final = True
                        break
            if not linked_to_final:
                append_initial_stub(
                    upper,
                    current=current,
                    wick_edge=heavy_edge_number[(upper_id, lower_id)],
                    flavor_space="heavy",
                )
        elif upper["owner"] == "operator_heavy" and lower["owner"] == "initial_heavy":
            current = _current(upper)
            partner = next(
                (
                    (other_upper, other_lower)
                    for other_upper, other_lower in heavy_signature
                    if heavy_endpoints[other_upper]["owner"] == "final_heavy"
                    and heavy_endpoints[other_lower]["owner"] == "operator_heavy"
                    and _current(heavy_endpoints[other_lower]) == current
                ),
                None,
            )
            linked_to_final = False
            if partner is not None:
                partner_edge = heavy_edge_number[partner]
                for line in lines:
                    if line.get("wick_edge") == partner_edge:
                        flavor = str(lower.get("flavor", "Q"))
                        kind = str(lower.get("kind", "quark"))
                        line.update(
                            {
                                "origin": f"initial:{lower.get('particle_id', 'I')}",
                                "initial_slot": lower.get("slot"),
                                "left": f"anti:{flavor}" if kind == "antiquark" else flavor,
                                "weak": True,
                                "operator_current": current,
                                "initial_wick_edge": heavy_edge_number[(upper_id, lower_id)],
                            }
                        )
                        line.pop("pair_vertex", None)
                        linked_to_final = True
                        break
            if not linked_to_final:
                append_initial_stub(
                    lower,
                    current=current,
                    wick_edge=heavy_edge_number[(upper_id, lower_id)],
                    flavor_space="heavy",
                )

    for current in sorted(
        {
            str(_current(meta))
            for meta in list(endpoints.values()) + list(heavy_endpoints.values())
            if meta["owner"] in {"hamiltonian", "operator_heavy"} and _current(meta) is not None
        }
    ):
        pair_vertices.append({"id": f"weak_current_{current}", "kind": "weak", "crossed_dot": True})

    if active_current is not None and not any(
        str(line.get("origin", "")) == "initial:active_heavy" for line in lines
    ):
        active_kind = "antiquark" if active_label.startswith("anti:") else "quark"
        lines.append(
            {
                "source": active_label,
                "left": active_label,
                "origin": "initial:active_heavy",
                "initial_slot": active_slots[0].get("slot") if active_slots else None,
                "target_particle": "",
                "target_slot": None,
                "terminal_vertex": f"weak_current_{active_current}",
                "route_role": "active_heavy_to_weak",
                "kind": active_kind,
                "weak": True,
                "operator_current": active_current,
                "wick_edge": None,
                "flavor_space": "heavy",
            }
        )
    return {
        "routing": lines,
        "wick_edges": wick_edges,
        "pair_vertices": pair_vertices,
        "active_heavy_label": active_label,
        "final_group_order": [str(item["id"]) for item in final],
    }


def _shape_key(record: Mapping[str, object]) -> Tuple[object, ...]:
    signature = record["hamiltonian_index_signature"]
    return (
        int(signature["upper_count"]),
        int(signature["lower_count"]),
        _heavy_group_key(record),
    )


def _derive_universal_operator_graph(
    spec: Mapping[str, object],
    *,
    compiled: Mapping[str, object],
    compiled_authority: Mapping[str, object],
    normalized_particles: Mapping[str, object],
    particle_authority: Mapping[str, object],
    input_authority: Mapping[str, object],
) -> Dict[str, object]:
    particle_data = normalized_particles
    particle_normalization_source = "shared_module0_authority"
    initial = particle_data["initial"]
    final = particle_data["final"]
    records = [item for item in compiled["operator_records"] if isinstance(item, Mapping)]
    grouped: Dict[Tuple[object, ...], List[Mapping[str, object]]] = defaultdict(list)
    for record in records:
        grouped[_shape_key(record)].append(record)

    panels: List[Dict[str, object]] = []
    rejected_visual_orbits: List[Dict[str, object]] = []
    matching_audit: Dict[str, object] = {}
    source_accounting: Dict[str, Dict[str, object]] = {
        str(record["id"]): {"explored": 0, "kept": 0, "conditional": 0, "rejected": 0}
        for record in records
    }
    internal_panel_id = 0
    for shape_index, (shape, shape_records) in enumerate(sorted(grouped.items()), start=1):
        upper_count, lower_count = int(shape[0]), int(shape[1])
        representative_record = shape_records[0]
        h_signature = representative_record["hamiltonian_index_signature"]
        active_heavy = str(compiled["theory_scope"]["active_heavy"])
        heavy = _heavy_matchings(initial, final, representative_record, active_heavy)
        audit_prefix = f"shape_{shape_index}_u{upper_count}_l{lower_count}"
        matching_audit[f"{audit_prefix}_heavy"] = heavy
        heavy_signatures = list(heavy.get("matchings", []))
        if not heavy_signatures:
            for record in shape_records:
                source_accounting[str(record["id"])]["rejected"] += 1
                source_accounting[str(record["id"])]["explored"] += 1
            continue
        model, endpoints = build_endpoint_model(initial, final, h_signature)
        enumerated = enumerate_matching_orbits(model)
        matching_audit[f"{audit_prefix}_light"] = enumerated
        algebraic_by_id = {str(row["id"]): row for row in enumerated["algebraic_orbits"]}
        visual_groups: Dict[Tuple[object, ...], List[Mapping[str, object]]] = defaultdict(list)
        for row in enumerated["algebraic_orbits"]:
            signature = signature_from_json(row["representative"])
            visual_groups[_visual_key(signature, endpoints)].append(row)
        for visual_key, rows in sorted(visual_groups.items(), key=lambda item: repr(item[0])):
            # Orientations that survive the SU(3) limit come first, so a panel
            # keeps its SU(3)-limit representative.
            ordered_rows = sorted(
                rows,
                key=lambda row: (
                    bool(row.get("vanishes_in_su3_limit")),
                    signature_from_json(row["representative"]),
                ),
            )
            su3_limit_zero_panel = all(
                row.get("vanishes_in_su3_limit") for row in ordered_rows
            )
            representative = signature_from_json(ordered_rows[0]["representative"])
            features = _features(representative, endpoints)
            orientation_templates = []
            for row in ordered_rows:
                orientation_signature = signature_from_json(row["representative"])
                expression = tensor_expression(orientation_signature, endpoints, initial, final)
                orientation_templates.append(
                    {
                        "signature_tuple": orientation_signature,
                        **(
                            {"vanishes_in_su3_limit": True}
                            if row.get("vanishes_in_su3_limit")
                            else {}
                        ),
                        "algebraic_orbit": row["id"],
                        "representative": row["representative"],
                        "orbit_size": row["orbit_size"],
                        "tensor_expression": expression["expression"],
                        "tensor_data": expression,
                    }
                )
            baryon_candidates = [
                particle
                for particle in final
                if sum(
                    1
                    for slot in particle.get("light_slots", [])
                    if isinstance(slot, Mapping) and slot.get("kind") == "quark"
                )
                >= 3
            ]
            baryon_id = str(baryon_candidates[0]["id"]) if baryon_candidates else ""
            non_baryons = [str(particle["id"]) for particle in final if str(particle["id"]) != baryon_id]
            for heavy_signature in heavy_signatures:
                raw_orientations = []
                panel_source_summary: Dict[str, List[str]] = defaultdict(list)
                for template in orientation_templates:
                    orientation_signature = template["signature_tuple"]
                    embeddings = []
                    for record in shape_records:
                        embedding = dict(
                            _source_compatibility(
                                orientation_signature, endpoints, record
                            )
                        )
                        color_audit = _color_network_audit(
                            orientation_signature,
                            endpoints,
                            heavy_signature,
                            heavy["endpoints"],
                            initial,
                            final,
                            record,
                            active_heavy,
                        )
                        embedding["color_audit"] = color_audit
                        embedding["flavor_status_before_color"] = embedding["status"]
                        if not color_audit.get("closed") or not color_audit.get("nonzero"):
                            embedding["status"] = "rejected"
                            embedding.setdefault("rejection_reasons", []).append(
                                "color tensor network is open or identically zero"
                            )
                        embeddings.append(embedding)
                        status = str(embedding["status"])
                        panel_source_summary[str(record["id"])].append(status)
                        weight = int(template["orbit_size"])
                        source_accounting[str(record["id"])]["explored"] += weight
                        source_accounting[str(record["id"])][status] += weight
                    raw_orientations.append(
                        {
                            key: value
                            for key, value in template.items()
                            if key != "signature_tuple"
                        }
                        | {"source_embeddings": embeddings}
                    )

                source_summary = []
                for record in shape_records:
                    statuses = set(panel_source_summary[str(record["id"])])
                    summary_status = (
                        next(iter(statuses)) if len(statuses) == 1 else "partial"
                    )
                    source_summary.append(
                        {
                            "operator_id": record["id"],
                            "operator_record_fingerprint": record[
                                "record_fingerprint"
                            ],
                            "operator_family": record["family"],
                            "fierz_convention": record.get("fierz_convention", ""),
                            "status": summary_status,
                            "orientation_statuses": panel_source_summary[
                                str(record["id"])
                            ],
                            "color_networks_closed": all(
                                embedding.get("color_audit", {}).get("closed")
                                for orientation in raw_orientations
                                for embedding in orientation.get("source_embeddings", [])
                                if embedding.get("operator_id") == record["id"]
                            ),
                        }
                    )

                combined_visual_key = (
                    visual_key,
                    _heavy_visual_key(heavy_signature, heavy["endpoints"]),
                )
                if source_summary and all(
                    item.get("status") == "rejected" for item in source_summary
                ):
                    rejected_visual_orbits.append(
                        {
                            "shape_group": {
                                "upper": upper_count,
                                "lower": lower_count,
                                "heavy_field_signature": list(shape[2]),
                            },
                            "visual_key": repr(combined_visual_key),
                            "algebraic_orbits": [row["id"] for row in ordered_rows],
                            "source_embeddings": source_summary,
                            "reason": (
                                "every compiled source embedding is flavor- or "
                                "color-incompatible"
                            ),
                            "disposition": "retained_in_rejection_audit_not_rendered",
                        }
                    )
                    continue
                heavy_features = _heavy_features(heavy_signature, heavy["endpoints"])
                base_panel_features = {**features, **heavy_features}
                heavy_pairs = heavy_features["heavy_final_final_pairings"]
                base_panel_features["strong_pair_count"] = (
                    int(features.get("strong_pair_count", 0)) + len(heavy_pairs)
                )
                combined_singlet_realizations = list(
                    features.get("singlet_realizations", [])
                ) + list(heavy_features.get("heavy_singlet_realizations", []))
                combined_singlet_realizations.extend(
                    _declared_nonfermionic_singlets(final)
                )
                combined_disconnected = list(
                    features.get("fermion_disconnected_components", [])
                ) + list(
                    heavy_features.get(
                        "heavy_fermion_disconnected_components", []
                    )
                )
                base_panel_features["singlet_realizations"] = (
                    combined_singlet_realizations
                )
                base_panel_features["fermion_disconnected_components"] = (
                    combined_disconnected
                )
                base_panel_features["singlet_or_disconnected"] = bool(
                    combined_singlet_realizations or combined_disconnected
                )
                if base_panel_features["diagram_class"] == "tree" and heavy_features["internal_heavy_contractions"]:
                    if any(
                        item["geometry"] == "inter_current_two_vertex"
                        for item in heavy_features["internal_heavy_contractions"]
                    ):
                        base_panel_features["diagram_class"] = "penguin"
                        base_panel_features["derived_mechanism"] = "heavy-penguin-contraction"
                    else:
                        base_panel_features["diagram_class"] = "self_energy"
                        base_panel_features["derived_mechanism"] = "heavy-self-energy-contraction"
                    base_panel_features["operator_contraction_family"] = "penguin"
                    base_panel_features["contraction_geometry_class"] = (
                        "inter_current_arc"
                        if base_panel_features["diagram_class"] == "penguin"
                        else "same_current_self_loop"
                    )
                base_panel_features = _apply_operator_source_classification(
                    base_panel_features,
                    source_summary,
                    active_current=_active_current(representative_record),
                )
                internal_panel_id += 1
                panel_features = dict(base_panel_features)
                routing = _routing(
                    representative,
                    endpoints,
                    initial,
                    final,
                    representative_record,
                    heavy_signature,
                    heavy["endpoints"],
                )
                vacuum_vertex_count = sum(
                    1
                    for vertex in routing["pair_vertices"]
                    if vertex.get("kind") == "vacuum"
                )
                panel_features["hadronization_scope_audit"] = {
                    "fock_sector": compiled["theory_scope"]["fock_sector"],
                    "hadronization_order": compiled["theory_scope"][
                        "hadronization_order"
                    ],
                    "derived_final_final_wick_edges": panel_features[
                        "strong_pair_count"
                    ],
                    "rendered_pair_vertices": vacuum_vertex_count,
                    "one_vertex_per_final_final_edge": vacuum_vertex_count
                    == panel_features["strong_pair_count"],
                    "unlisted_pair_insertions": 0,
                }
                panels.append(
                    {
                        "name": f"U{internal_panel_id}",
                        **(
                            {"vanishes_in_su3_limit": True}
                            if su3_limit_zero_panel
                            else {}
                        ),
                        "shape_group": {
                            "upper": upper_count,
                            "lower": lower_count,
                            "heavy_field_signature": list(shape[2]),
                        },
                        "operator_geometry": "local_four_fermion",
                        "signature": signature_to_json(representative),
                        "heavy_signature": signature_to_json(heavy_signature),
                        "visual_key": repr(combined_visual_key),
                        "algebraic_orbits": [row["id"] for row in ordered_rows],
                        "raw_orientations": raw_orientations,
                        "features": panel_features,
                        "source_embeddings": source_summary,
                        "endpoint_catalog": {
                            "light": endpoints,
                            "heavy": heavy["endpoints"],
                        },
                        "layout": {
                            "type": "universal_operator_wick",
                            "lines": routing["routing"],
                            "wick_edges": routing["wick_edges"],
                            "pair_vertices": routing["pair_vertices"],
                            "active_heavy_label": routing["active_heavy_label"],
                            "active_current": _active_current(representative_record),
                            "internal_contractions": (
                                panel_features.get("internal_operator_contractions", [])
                                + panel_features.get("internal_heavy_contractions", [])
                            ),
                            "final_group_order": routing["final_group_order"],
                            "baryon_id": baryon_id,
                            "meson_id": non_baryons[0] if non_baryons else "",
                            "initial_particle_label": (
                                str(initial[0]["latex"]) if initial else "I"
                            ),
                            "particle_labels": {
                                str(particle["id"]): str(particle["latex"])
                                for particle in final
                            },
                        },
                        "routing": routing["routing"],
                    }
                )

    # A topology that vanishes identically in the SU(3) limit is numbered
    # after every topology that survives it, so their panel IDs and display
    # names are those of the SU(3)-limit enumeration.
    for index, panel in enumerate(
        sorted(panels, key=lambda panel: bool(panel.get("vanishes_in_su3_limit"))),
        start=1,
    ):
        panel["name"] = f"U{index}"
    premerge_visual_realization_count = len(panels)
    panels = _merge_render_equivalent_panels(panels, initial, final)

    class_prefix = {"tree": "T", "penguin": "P", "self_energy": "Sigma"}
    counters: Dict[str, int] = defaultdict(int)
    class_order = {"tree": 0, "penguin": 1, "self_energy": 2}
    panels.sort(
        key=lambda panel: (
            bool(panel.get("vanishes_in_su3_limit")),
            class_order[str(panel["features"]["diagram_class"])],
            panel["shape_group"]["upper"],
            panel["shape_group"]["lower"],
            panel["visual_key"],
        )
    )
    for panel in panels:
        diagram_class = str(panel["features"]["diagram_class"])
        counters[diagram_class] += 1
        panel["display_name"] = f"{class_prefix[diagram_class]}{counters[diagram_class]}"

    for source, accounting in source_accounting.items():
        accounting["accounting_passed"] = accounting["explored"] == (
            accounting["kept"] + accounting["conditional"] + accounting["rejected"]
        )

    def signature_key(raw: Sequence[Mapping[str, object]]) -> Tuple[Tuple[str, str], ...]:
        return signature_from_json(raw)

    forbidden_initial_pairs_rejected = True
    for audit in matching_audit.values():
        if not isinstance(audit, Mapping):
            continue
        raw_rows = audit.get("raw_matchings", [])
        if "raw_matchings" in audit and isinstance(raw_rows, list):
            rejected_keys = {
                signature_key(item.get("signature", []))
                for item in audit.get("rejected", [])
                if isinstance(item, Mapping)
            }
            for raw_signature in raw_rows:
                if not isinstance(raw_signature, list):
                    continue
                signature = signature_key(raw_signature)
                has_initial_self_contraction = any(
                    upper.startswith("I:") and lower.startswith("I:")
                    for upper, lower in signature
                )
                if has_initial_self_contraction and signature not in rejected_keys:
                    forbidden_initial_pairs_rejected = False
        heavy_rows = audit.get("raw_matching_metadata", [])
        if isinstance(heavy_rows, list) and "raw_matchings" not in audit:
            rejected_keys = {
                signature_key(item.get("signature", []))
                for item in audit.get("rejected_matchings", [])
                if isinstance(item, Mapping)
            }
            for item in heavy_rows:
                if not isinstance(item, Mapping):
                    continue
                signature = signature_key(item.get("signature", []))
                has_initial_self_contraction = any(
                    upper.startswith("HI:") and lower.startswith("HI:")
                    for upper, lower in signature
                )
                if has_initial_self_contraction and signature not in rejected_keys:
                    forbidden_initial_pairs_rejected = False

    emitted_embeddings = [
        embedding
        for panel in panels
        for orientation in panel.get("raw_orientations", [])
        if isinstance(orientation, Mapping)
        for embedding in orientation.get("source_embeddings", [])
        if isinstance(embedding, Mapping)
    ]
    color_audits = [
        embedding.get("color_audit", {})
        for embedding in emitted_embeddings
        if isinstance(embedding.get("color_audit", {}), Mapping)
    ]
    color_networks_closed = all(
        audit.get("closed") is True for audit in color_audits
    )
    operator_color_incidence_closed = all(
        bool(constituent["field_colors"])
        and all(
            list(constituent["field_colors"]).count(color) == 2
            for color in constituent["field_colors"]
        )
        for record in records
        for constituent in record["constituents"]
    )
    hadronization_scope_enforced = all(
        panel.get("features", {})
        .get("hadronization_scope_audit", {})
        .get("one_vertex_per_final_final_edge")
        is True
        and panel.get("features", {})
        .get("hadronization_scope_audit", {})
        .get("unlisted_pair_insertions")
        == 0
        for panel in panels
    )
    rendered_keys = {str(panel.get("visual_key")) for panel in panels}
    rejected_keys = {
        str(panel.get("visual_key")) for panel in rejected_visual_orbits
    }
    rejected_orbits_not_rendered = rendered_keys.isdisjoint(rejected_keys)
    renderer_visible_incidence_unique = len(rendered_keys) == len(panels)
    visual_realization_accounting_passed = sum(
        len(panel.get("visual_realizations", []))
        for panel in panels
        if isinstance(panel, Mapping)
    ) == premerge_visual_realization_count
    operator_source_classification_passed = all(
        panel.get("features", {}).get(
            "operator_source_classification_passed"
        )
        is True
        for panel in panels
        if isinstance(panel, Mapping)
    )
    complete = {
        "operator_records_compiled": len(records),
        "index_shape_groups_derived": len(grouped),
        "forbidden_initial_initial_contractions_rejected": forbidden_initial_pairs_rejected,
        "color_networks_closed": color_networks_closed,
        "operator_color_incidence_pairwise_closed": operator_color_incidence_closed,
        "hadronization_scope_enforced": hadronization_scope_enforced,
        "renderer_visible_incidence_unique": renderer_visible_incidence_unique,
        "visual_realization_accounting_passed": visual_realization_accounting_passed,
        "operator_source_classification_passed": operator_source_classification_passed,
        "premerge_visual_realization_count": premerge_visual_realization_count,
        "rendered_panel_count": len(panels),
        "matching_orbit_accounting_passed": all(
            (
                bool(audit["completeness"]["orbit_accounting_passed"])
                if "completeness" in audit
                else bool(audit.get("accounting_passed", audit.get("status") == "incompatible"))
            )
            for audit in matching_audit.values()
        ),
        "operator_source_accounting": source_accounting,
        "all_source_rejected_visual_orbits": rejected_visual_orbits,
        "all_source_rejected_visual_orbit_count": len(rejected_visual_orbits),
        "all_source_rejected_visual_orbits_not_rendered": rejected_orbits_not_rendered,
        "source_accounting_passed": all(item["accounting_passed"] for item in source_accounting.values()),
        "status": "complete",
    }
    required_predicates = (
        "forbidden_initial_initial_contractions_rejected",
        "color_networks_closed",
        "operator_color_incidence_pairwise_closed",
        "hadronization_scope_enforced",
        "renderer_visible_incidence_unique",
        "visual_realization_accounting_passed",
        "operator_source_classification_passed",
        "matching_orbit_accounting_passed",
        "all_source_rejected_visual_orbits_not_rendered",
        "source_accounting_passed",
    )
    complete["required_runtime_predicates"] = list(required_predicates)
    complete["runtime_predicates_passed"] = all(
        complete.get(key) is True for key in required_predicates
    )
    if not complete["runtime_predicates_passed"]:
        raise ValueError("universal graph lacks a complete runtime certificate")
    graph = {
        "schema": "su3-universal-operator-wick-tda",
        "paper": normalize_literature_reference(spec.get("paper")),
        "process": spec.get("process", {}),
        "particles": particle_data,
        "normalization_audit": {
            "external_particles": particle_normalization_source,
            "single_normalized_object_consumed": True,
        },
        "theory_scope": compiled["theory_scope"],
        "hamiltonian": compiled,
        "panels": panels,
        "rejected_visual_orbits": rejected_visual_orbits,
        "matching_audit": matching_audit,
        "completeness_certificate": complete,
        "notes": [
            "Every panel is derived from external valence slots and compiled operator fields.",
            "Traditional display labels are assigned after graph generation and are not inputs.",
            "H-upper exchange is a visual quotient for external legs; same-current and inter-current internal incidences remain distinct.",
            "No expected topology count, amplitude, rank, coefficient map, or literature figure is stored.",
            "Optional literature metadata is retained only as an exact title and external link.",
        ],
    }
    graph["graph_fingerprint"] = _graph_fingerprint(graph)
    return graph
