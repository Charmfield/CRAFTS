#!/usr/bin/env python
"""Compile the supported symbolic SM four-quark Q1-Q10 operator sector.

The compiler stores field content and operator metadata, never a topology or an
amplitude answer.  SU(3)_F Hamiltonian endpoints are derived from the light
fields: a barred light field supplies an upper spurion index and an unbarred
light field supplies a lower one.  Heavy fields are flavor singlets under the
light SU(3)_F used by this skill.  The literal Q1-Q10 records are retained for
provenance; the downstream sources are their color-definite combinations
O+-^{(n)}=(Q_{2n} +- Q_{2n-1})/2 with Wilson coefficients C_{2n} +- C_{2n-1}.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from typing import Dict, List, Mapping, MutableMapping, Sequence

from su3_common import (
    _issue_runtime_authority,
    _process_input_authority,
)


LIGHT_FLAVORS = ("u", "d", "s")

THEORY_SCOPE_INPUT_KEYS = {
    "theory",
    "interaction",
    "active_heavy",
    "flavor_transition",
    "operator_basis",
    "operator_families",
    "light_flavors",
    "wilson_coefficients",
    "ckm",
    "renormalization_scale",
    "renormalization_scheme",
    "ckm_phase_convention",
    "fierz_convention",
    "fock_sector",
    "hadronization_order",
    "transition_class",
    "down_flavor",
    "tree_transitions",
    "penguin_daughter",
    "penguin_active_flavors",
    "su3_breaking",
}

# "none" is the default and is not recorded; "first_order" adds one traceless
# spurion insertion to every physical source sector downstream.
SU3_BREAKING_MODES = ("none", "first_order")

HAMILTONIAN_INPUT_KEYS = {
    "theory_scope",
    "operator_basis",
    "active_heavy",
    "operator_families",
    "renormalization_scale",
    "renormalization_scheme",
    "fierz_convention",
    "fock_sector",
    "hadronization_order",
    "produced",
    "antiquarks",
    "tree_transitions",
    "transition",
    "ckm_factor",
    "ckm_sector",
    "flavor_domains",
    "transition_class",
    "down_flavor",
    "penguin_daughter",
    "penguin_active_flavors",
}

TREE_TRANSITION_INPUT_KEYS = {
    "id",
    "produced_quarks",
    "produced_antiquarks",
    "ckm",
    "flavor_domains",
}

COMPILED_OPERATOR_AUTHORITY_SCHEMA = "su3-compiled-operator-authority"

# Color-definite downstream sources O+-^{(n)}=(Q_{2n} +- Q_{2n-1})/2 carry
# the literal constituents, their color labellings and C_+-=C_{2n} +- C_{2n-1}.
COLOR_DEFINITE_PAIRS = ((1, 2), (3, 4), (5, 6), (7, 8), (9, 10))


def _reject_unknown_keys(
    value: Mapping[str, object], allowed: set[str], context: str
) -> None:
    unknown = sorted(str(key) for key in value if str(key) not in allowed)
    if unknown:
        raise ValueError(
            f"{context} contains unsupported keys: {unknown}; "
            "operator extensions outside the declared local four-quark basis are out of scope"
        )


def _normalize_tree_transitions(value: object, context: str) -> List[Dict[str, object]]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{context} must be a non-empty list")
    normalized: List[Dict[str, object]] = []
    for index, raw in enumerate(value):
        if not isinstance(raw, Mapping):
            raise ValueError(f"{context}[{index}] must be an object")
        _reject_unknown_keys(
            raw, TREE_TRANSITION_INPUT_KEYS, f"{context}[{index}]"
        )
        item = dict(raw)
        produced = item.get("produced_quarks")
        antiquarks = item.get("produced_antiquarks")
        if not isinstance(produced, list) or len(produced) != 2:
            raise ValueError(
                f"{context}[{index}].produced_quarks must contain exactly two entries"
            )
        if not isinstance(antiquarks, list) or len(antiquarks) != 1:
            raise ValueError(
                f"{context}[{index}].produced_antiquarks must contain exactly one entry"
            )
        for field_name, entries in (
            ("produced_quarks", produced),
            ("produced_antiquarks", antiquarks),
        ):
            if any(not isinstance(entry, str) or not entry.strip() for entry in entries):
                raise ValueError(f"{context}[{index}].{field_name} entries must be non-empty strings")
        produced_labels = [_atom(entry) for entry in produced]
        antiquark_labels = [_atom(entry) for entry in antiquarks]
        domains = item.get("flavor_domains", {})
        if not isinstance(domains, Mapping):
            raise ValueError(f"{context}[{index}].flavor_domains must be an object")
        normalized_domains: Dict[str, List[str]] = {}
        for label, domain in domains.items():
            if not isinstance(domain, list) or not domain:
                raise ValueError(
                    f"{context}[{index}].flavor_domains[{label!r}] must be a non-empty list"
                )
            if not isinstance(label, str) or not label.strip():
                raise ValueError(f"{context}[{index}].flavor_domains keys must be non-empty strings")
            label_text = _atom(label)
            values = [_atom(entry) for entry in domain]
            if any(entry not in LIGHT_FLAVORS for entry in values):
                raise ValueError(
                    f"{context}[{index}].flavor_domains[{label!r}] must contain "
                    "only u, d, or s"
                )
            normalized_domains[label_text] = values
        field_labels = produced_labels + antiquark_labels
        unused_domains = sorted(set(normalized_domains) - set(field_labels))
        if unused_domains:
            raise ValueError(
                f"{context}[{index}].flavor_domains contains unused symbols: "
                f"{unused_domains}"
            )
        for label in field_labels:
            if label in {*LIGHT_FLAVORS, "c", "b"}:
                if label in normalized_domains:
                    raise ValueError(
                        f"{context}[{index}].flavor_domains must not attach an inert "
                        f"symbolic domain to fixed flavor {label!r}"
                    )
                continue
            if re.fullmatch(r"q(?:[A-Za-z0-9_]*)", label) is None:
                raise ValueError(
                    f"{context}[{index}] symbolic quark flavor {label!r} must use a "
                    "typed q-like token such as q, q1, or q_k"
                )
            if label not in normalized_domains:
                raise ValueError(
                    f"{context}[{index}] symbolic quark flavor {label!r} requires "
                    "an explicit u,d,s flavor domain"
                )
        item["produced_quarks"] = produced_labels
        item["produced_antiquarks"] = antiquark_labels
        item["flavor_domains"] = normalized_domains
        normalized.append(item)
    return normalized
FULL_Q1_Q10_FAMILIES = (
    "current_current",
    "qcd_penguin",
    "electroweak_penguin",
)


class AmbiguousActiveHeavyError(ValueError):
    """Raised when process-only input contains more than one decaying candidate."""


def _atom(value: object) -> str:
    text = str(value or "").strip()
    if ":" in text:
        text = text.split(":", 1)[1]
    return text.replace("anti_", "").replace("bar_", "")


def _initial_valence_slots(spec: Mapping[str, object]) -> List[object]:
    """Return one authoritative description of the initial valence legs."""

    process = spec.get("process", {})
    if not isinstance(process, Mapping):
        return []
    particle_slots: List[object] = []
    initial = process.get("initial_particles", []) or []
    if isinstance(initial, list):
        for particle in initial:
            if not isinstance(particle, Mapping):
                continue
            slots = particle.get("valence", []) or []
            if isinstance(slots, list):
                particle_slots.extend(slots)
    return particle_slots


def _find_active_heavy(spec: Mapping[str, object], scope: Mapping[str, object]) -> str:
    explicit = _atom(scope.get("active_heavy", ""))
    candidates: List[str] = []
    tagged: List[str] = []

    def observe(raw: object) -> None:
        if isinstance(raw, Mapping):
            flavor = _atom(raw.get("flavor", ""))
            role = str(raw.get("role", "")).strip().lower().replace("-", "_")
        else:
            text = str(raw or "").strip()
            flavor = _atom(text)
            role = text.split(":", 1)[0].strip().lower().replace("-", "_") if ":" in text else ""
        if flavor not in {"c", "b"}:
            return
        candidates.append(flavor)
        if role == "active_heavy":
            tagged.append(flavor)

    for raw in _initial_valence_slots(spec):
        observe(raw)

    candidate_set = set(candidates)
    tagged_set = set(tagged)
    if len(tagged) > 1:
        raise AmbiguousActiveHeavyError(
            "initial valence state must mark exactly one slot as active_heavy"
        )
    if explicit in {"c", "b"}:
        if candidate_set and explicit not in candidate_set:
            raise ValueError(
                f"theory_scope.active_heavy={explicit} is absent from the initial valence state"
            )
        if tagged_set and explicit not in tagged_set:
            raise ValueError(
                "theory_scope.active_heavy conflicts with the initial active_heavy valence role"
            )
        return explicit
    if tagged_set:
        return next(iter(tagged_set))
    if len(candidate_set) == 1:
        return next(iter(candidate_set))
    if len(candidate_set) > 1:
        raise AmbiguousActiveHeavyError(
            "initial valence state contains multiple distinct heavy flavors; specify "
            "theory_scope.active_heavy or mark exactly one valence slot with role=active_heavy"
        )
    raise ValueError("theory_scope.active_heavy must be c or b, or be inferable from the initial valence state")


def normalize_theory_scope(
    spec: Mapping[str, object],
    *,
    input_authority: Mapping[str, object] | None = None,
) -> Dict[str, object] | None:
    """Return a normalized theory request, or None for a deliberately partial input.

    A process with an identifiable decaying ``c`` or ``b`` quark defaults to the
    complete supported local four-quark ``Q1-Q10`` sector of the SM. A
    structured explicit transition narrows that default to its declared
    current-current source.
    Neither route dispatches on a process name or final state.
    """

    if input_authority is None:
        input_authority = _process_input_authority(
            spec, context="theory-scope normalization input"
        )
    raw = spec.get("theory_scope")
    hamiltonian = spec.get("hamiltonian", {})
    if isinstance(hamiltonian, Mapping):
        _reject_unknown_keys(
            hamiltonian, HAMILTONIAN_INPUT_KEYS, "hamiltonian input"
        )
    if raw is None and isinstance(hamiltonian, Mapping):
        raw = hamiltonian.get("theory_scope")
    explicit_transition = bool(
        isinstance(hamiltonian, Mapping)
        and (
            hamiltonian.get("produced")
            or hamiltonian.get("antiquarks")
            or hamiltonian.get("tree_transitions")
        )
    )
    if raw is None and not explicit_transition:
        try:
            _find_active_heavy(spec, {})
        except AmbiguousActiveHeavyError:
            raise
        except ValueError:
            return None
    if raw is None:
        raw = {}
    if not isinstance(raw, Mapping):
        raise ValueError("theory_scope must be an object")
    _reject_unknown_keys(raw, THEORY_SCOPE_INPUT_KEYS, "theory_scope input")
    scope: Dict[str, object] = dict(raw)
    breaking = scope.pop("su3_breaking", "none")
    if breaking not in SU3_BREAKING_MODES:
        raise ValueError(
            f"theory_scope.su3_breaking must be one of {list(SU3_BREAKING_MODES)}"
        )
    if breaking != "none":
        scope["su3_breaking"] = breaking
    if "tree_transitions" in scope:
        scope["tree_transitions"] = _normalize_tree_transitions(
            scope["tree_transitions"], "theory_scope.tree_transitions"
        )
    if "operator_basis" in scope:
        operator_basis = str(scope.get("operator_basis", "")).strip()
        if operator_basis != "SM_Q1-Q10":
            raise ValueError("theory_scope.operator_basis must be SM_Q1-Q10")
    if isinstance(hamiltonian, Mapping):
        operator_basis = str(hamiltonian.get("operator_basis", "")).strip()
        if operator_basis and operator_basis != "SM_Q1-Q10":
            raise ValueError(
                "hamiltonian.operator_basis must be SM_Q1-Q10; use "
                "theory_scope plus active-heavy/transition fields instead of a "
                "decay-specific basis token"
            )
        for key in (
            "active_heavy",
            "operator_families",
            "renormalization_scale",
            "renormalization_scheme",
            "fierz_convention",
            "fock_sector",
            "hadronization_order",
            "transition_class",
            "down_flavor",
            "penguin_daughter",
            "penguin_active_flavors",
        ):
            if key in hamiltonian:
                scope.setdefault(key, hamiltonian[key])
    if explicit_transition and isinstance(hamiltonian, Mapping):
        scope.setdefault("operator_families", ["current_current"])
        explicit_records = hamiltonian.get("tree_transitions")
        if explicit_records is None:
            produced = [_atom(item) for item in hamiltonian.get("produced", []) or []]
            antiquarks = [_atom(item) for item in hamiltonian.get("antiquarks", []) or []]
            if len(produced) != 2 or len(antiquarks) != 1:
                raise ValueError(
                    "an explicit four-quark Hamiltonian requires two produced quarks "
                    "and one produced antiquark"
                )
            explicit_records = [
                {
                    "id": str(hamiltonian.get("transition", "explicit_tree_transition"))
                    .replace(" ", "_"),
                    "produced_quarks": produced,
                    "produced_antiquarks": antiquarks,
                    "ckm": str(
                        hamiltonian.get(
                            "ckm_factor", hamiltonian.get("ckm_sector", "symbolic CKM")
                        )
                    ),
                    "flavor_domains": dict(
                        hamiltonian.get(
                            "flavor_domains",
                            {
                                flavor: list(LIGHT_FLAVORS)
                                for flavor in produced + antiquarks
                                if flavor not in {*LIGHT_FLAVORS, "c", "b"}
                            },
                        )
                    ),
                }
            ]
        explicit_records = _normalize_tree_transitions(
            explicit_records, "hamiltonian.tree_transitions"
        )
        scope.setdefault(
            "tree_transitions",
            explicit_records,
        )
    active = _find_active_heavy(spec, scope)
    scope.setdefault("theory", "SM")
    scope.setdefault("interaction", "nonleptonic")
    scope["active_heavy"] = active
    scope.setdefault("flavor_transition", "DeltaC=1" if active == "c" else "DeltaB=1")
    scope.setdefault("operator_families", list(FULL_Q1_Q10_FAMILIES))
    families = scope.get("operator_families")
    if not isinstance(families, list) or not families:
        raise ValueError("theory_scope.operator_families must be a non-empty list")
    unknown = sorted(set(map(str, families)) - set(FULL_Q1_Q10_FAMILIES))
    if unknown:
        raise ValueError(f"unsupported operator families: {unknown}")
    scope["operator_families"] = [
        name for name in FULL_Q1_Q10_FAMILIES if name in families
    ]
    scope.setdefault("light_flavors", list(LIGHT_FLAVORS))
    scope.setdefault("wilson_coefficients", "symbolic")
    scope.setdefault("ckm", "symbolic")
    for key in ("wilson_coefficients", "ckm"):
        if str(scope.get(key, "")).strip().lower() != "symbolic":
            raise ValueError(
                f"the current contract supports only theory_scope.{key}=symbolic; "
                "perform numerical CKM/Wilson substitution downstream"
            )
    scope.setdefault("renormalization_scale", "symbolic mu")
    scope.setdefault("renormalization_scheme", "symbolic")
    scope.setdefault(
        "ckm_phase_convention",
        (
            "decaying-c convention: V_cq1^* V_uq2 and "
            "lambda_b^(c)=V_cb^* V_ub"
            if active == "c"
            else "decaying-b convention: V_pb V_rq^* for b -> p rbar q"
        ),
    )
    scope.setdefault(
        "fierz_convention",
        "ordered-current basis; no Fierz transformation before Wick enumeration",
    )
    raw_fock = str(scope.get("fock_sector", "declared_external_valence")).strip()
    raw_order = str(scope.get("hadronization_order", "minimal_required")).strip()
    if raw_fock != "declared_external_valence":
        raise ValueError(
            "the current contract supports only fock_sector=declared_external_valence; "
            "higher/exotic Fock sectors require explicit valence slots and a future "
            "pair-insertion extension"
        )
    if raw_order != "minimal_required":
        raise ValueError(
            "the current contract supports only hadronization_order=minimal_required; "
            "additional unlisted strong pair insertions are not enumerated"
        )
    scope["fock_sector"] = raw_fock
    scope["hadronization_order"] = raw_order
    scope["fock_sector_semantics"] = (
        "the initial and final valence slots in process input are the complete "
        "fermionic external Fock realization"
    )
    scope["hadronization_order_semantics"] = (
        "one color-singlet pair vertex for each derived final-final Wick edge; "
        "no additional unlisted pair insertions"
    )
    if str(scope["theory"]) != "SM" or str(scope["interaction"]) != "nonleptonic":
        raise ValueError("the current operator compiler supports SM nonleptonic scopes")
    transition_class = str(scope.get("transition_class", ""))
    allowed_transition_classes = (
        {"", "c_to_q1_u_q2bar"}
        if active == "c"
        else {
            "",
            "b_to_u_ubar_q",
            "b_to_c_cbar_q",
            "b_to_c_ubar_q",
            "b_to_u_cbar_q",
        }
    )
    if transition_class not in allowed_transition_classes:
        raise ValueError(
            f"unsupported SM transition_class {transition_class!r} for active {active}"
        )
    if active == "b" and str(scope.get("down_flavor", "q")) not in {"q", "d", "s"}:
        raise ValueError("bottom nonleptonic down_flavor must be q, d, or s")
    if not str(scope.get("fierz_convention", "")).strip():
        raise ValueError("theory_scope.fierz_convention must be a non-empty string")
    return scope


def _flavor_space(flavor: str) -> str:
    if flavor in LIGHT_FLAVORS or flavor.startswith("q") or flavor == "sum_light":
        return "light"
    if flavor in {"c", "b", "t"}:
        return "heavy"
    return "symbolic_light"


def _field(
    field_id: str,
    *,
    barred: bool,
    flavor: str,
    color: str,
    current: int | str,
    role: str,
) -> Dict[str, object]:
    space = _flavor_space(flavor)
    item: Dict[str, object] = {
        "id": field_id,
        "barred": barred,
        "flavor": flavor,
        "flavor_space": space,
        "color": color,
        "current": current,
        "role": role,
    }
    if space in {"light", "symbolic_light"}:
        item["su3_endpoint"] = {
            "variance": "upper" if barred else "lower",
            "physical_role": "produced_quark" if barred else "produced_antiquark",
        }
    return item


def _transition_defaults(scope: Mapping[str, object]) -> List[Dict[str, object]]:
    active = str(scope["active_heavy"])
    explicit = scope.get("tree_transitions")
    if explicit is not None:
        if not isinstance(explicit, list) or not explicit:
            raise ValueError("tree_transitions must be a non-empty list when supplied")
        return [dict(item) for item in explicit if isinstance(item, Mapping)]
    transition_class = str(scope.get("transition_class", ""))
    if active == "c":
        return [
            {
                "id": "c_to_q1_u_q2bar",
                "produced_quarks": ["q1", "u"],
                "produced_antiquarks": ["q2"],
                "ckm": "V_cq1^* V_uq2",
                "flavor_domains": {"q1": ["d", "s"], "q2": ["d", "s"]},
            }
        ]
    down = str(scope.get("down_flavor", "q"))
    down_domains = {"q": ["d", "s"]} if down == "q" else {}

    def bottom_transition(transition_id: str, up: str, anti_up: str) -> Dict[str, object]:
        # b -> p rbar q with CKM factor V_pb V_rq^*, q the declared down flavor.
        return {
            "id": transition_id,
            "produced_quarks": [up, down],
            "produced_antiquarks": [anti_up],
            "ckm": f"V_{up}b V_{anti_up}{down}^*",
            "flavor_domains": dict(down_domains),
        }

    bottom_transitions = {
        "b_to_u_ubar_q": ("u", "u"),
        "b_to_c_cbar_q": ("c", "c"),
        "b_to_c_ubar_q": ("c", "u"),
        "b_to_u_cbar_q": ("u", "c"),
    }
    if transition_class in bottom_transitions:
        return [bottom_transition(transition_class, *bottom_transitions[transition_class])]
    # The standard DeltaB=1 basis has one current-current source for each
    # up-type flavor p.  Keeping p symbolic/heavy here lets field content,
    # rather than a process branch, decide the light SU(3) index shape.
    return [
        bottom_transition(transition_id, *flavors)
        for transition_id, flavors in bottom_transitions.items()
    ]


def _current_current_records(scope: Mapping[str, object]) -> List[Dict[str, object]]:
    active = str(scope["active_heavy"])
    records: List[Dict[str, object]] = []
    for transition in _transition_defaults(scope):
        produced = [str(x) for x in transition.get("produced_quarks", [])]
        antis = [str(x) for x in transition.get("produced_antiquarks", [])]
        if len(produced) != 2 or len(antis) != 1:
            raise ValueError("each tree transition must contain two produced quarks and one produced antiquark")
        for number, crossed in ((1, True), (2, False)):
            first_color = "beta" if crossed else "alpha"
            second_bar_color = "beta"
            second_color = "alpha" if crossed else "beta"
            fields = [
                _field(f"bar_{produced[0]}", barred=True, flavor=produced[0], color="alpha", current=1, role="produced_quark"),
                _field(active, barred=False, flavor=active, color=first_color, current=1, role="active_heavy"),
                _field(f"bar_{produced[1]}", barred=True, flavor=produced[1], color=second_bar_color, current=2, role="produced_quark"),
                _field(antis[0], barred=False, flavor=antis[0], color=second_color, current=2, role="produced_antiquark"),
            ]
            suffix = str(transition.get("id", "tree"))
            record = {
                "id": f"Q{number}[{suffix}]",
                "operator": f"Q{number}",
                "family": "current_current",
                "transition_id": suffix,
                "wilson": f"C_{number}(mu)",
                "ckm": str(transition.get("ckm", "symbolic CKM")),
                "chirality": ["L", "L"],
                "color_embedding": "crossed" if crossed else "current_singlet",
                "fields": fields,
                "internal_loop_rules": "derive by field-flavor unification for every barred/unbarred pair",
                "flavor_domains": dict(transition.get("flavor_domains", {})),
            }
            records.append(_attach_index_signature(record))
    return records


def _penguin_records(scope: Mapping[str, object]) -> List[Dict[str, object]]:
    active = str(scope["active_heavy"])
    daughter = str(scope.get("penguin_daughter", "u" if active == "c" else scope.get("down_flavor", "q")))
    if (active == "c" and daughter != "u") or (
        active == "b" and daughter not in {"q", "d", "s"}
    ):
        raise ValueError(
            f"unsupported SM {active}-penguin daughter flavor {daughter!r}"
        )
    ckm = "-lambda_b^(c)" if active == "c" else f"-V_tb V_t{daughter}^*"
    ckm_definition = "lambda_b^(c)=V_cb^* V_ub" if active == "c" else ""
    daughter_domains = {"q": ["d", "s"]} if daughter == "q" else {}
    requested_sum = scope.get("penguin_active_flavors")
    if requested_sum is None:
        active_flavors = ["u", "d", "s"] + (["c", "b"] if active == "b" else [])
    elif isinstance(requested_sum, list) and requested_sum:
        active_flavors = list(dict.fromkeys(str(item) for item in requested_sum))
    else:
        raise ValueError("penguin_active_flavors must be a non-empty list when supplied")
    unsupported = [flavor for flavor in active_flavors if flavor not in {"u", "d", "s", "c", "b"}]
    if unsupported:
        raise ValueError(f"unsupported penguin active flavors: {unsupported}")
    light_sum = [flavor for flavor in active_flavors if flavor in LIGHT_FLAVORS]
    heavy_pairs = [flavor for flavor in active_flavors if flavor not in LIGHT_FLAVORS]
    records: List[Dict[str, object]] = []
    for number in range(3, 11):
        family = "qcd_penguin" if number <= 6 else "electroweak_penguin"
        if family not in scope["operator_families"]:
            continue
        crossed = number in {4, 6, 8, 10}
        right_second = number in {5, 6, 7, 8}
        common = {
            "operator": f"Q{number}",
            "family": family,
            "wilson": f"C_{number}(mu)",
            "ckm": ckm,
            "chirality": ["L", "R" if right_second else "L"],
            "color_embedding": "crossed" if crossed else "current_singlet",
            "internal_loop_rules": "derive both same-current and inter-current contractions by field-flavor unification",
            "active_flavor_sum": list(active_flavors),
            "ckm_definition": ckm_definition,
        }
        if light_sum:
            light_record = {
                **common,
                "id": f"Q{number}",
                "sum_component": "light_flavor_sum",
                "flavor_weight": (
                    "1"
                    if family == "qcd_penguin"
                    else "(3/2)e_sum_light"
                ),
                "flavor_domains": {
                    **daughter_domains,
                    "sum_light": list(light_sum),
                },
                "heavy_pair_terms": [],
                "fields": [
                    _field(f"bar_{daughter}", barred=True, flavor=daughter, color="alpha", current=1, role="produced_quark"),
                    _field(active, barred=False, flavor=active, color="beta" if crossed else "alpha", current=1, role="active_heavy"),
                    _field("bar_f", barred=True, flavor="sum_light", color="beta", current=2, role="summed_pair_quark"),
                    _field("f", barred=False, flavor="sum_light", color="alpha" if crossed else "beta", current=2, role="summed_pair_antiquark"),
                ],
            }
            records.append(_attach_index_signature(light_record))
        for pair_flavor in heavy_pairs:
            heavy_record = {
                **common,
                "id": f"Q{number}[pair_{pair_flavor}]",
                "sum_component": "heavy_pair_singlet",
                "pair_flavor": pair_flavor,
                "flavor_weight": (
                    "1" if family == "qcd_penguin" else f"(3/2)e_{pair_flavor}"
                ),
                "flavor_domains": dict(daughter_domains),
                "heavy_pair_terms": [
                    {
                        "pair_flavor": pair_flavor,
                        "flavor_weight": (
                            "1"
                            if family == "qcd_penguin"
                            else f"(3/2)e_{pair_flavor}"
                        ),
                    }
                ],
                "fields": [
                    _field(f"bar_{daughter}", barred=True, flavor=daughter, color="alpha", current=1, role="produced_quark"),
                    _field(active, barred=False, flavor=active, color="beta" if crossed else "alpha", current=1, role="active_heavy"),
                    _field(f"bar_{pair_flavor}", barred=True, flavor=pair_flavor, color="beta", current=2, role="summed_pair_quark"),
                    _field(pair_flavor, barred=False, flavor=pair_flavor, color="alpha" if crossed else "beta", current=2, role="summed_pair_antiquark"),
                ],
            }
            records.append(_attach_index_signature(heavy_record))
    return records


def _attach_index_signature(record: MutableMapping[str, object]) -> Dict[str, object]:
    uppers = []
    lowers = []
    for field_position, field in enumerate(record.get("fields", [])):
        if not isinstance(field, Mapping) or "su3_endpoint" not in field:
            continue
        endpoint = field["su3_endpoint"]
        if not isinstance(endpoint, Mapping):
            continue
        item = {
            "field_id": str(field["id"]),
            "field_position": field_position,
            "flavor": str(field["flavor"]),
            "current": field.get("current"),
            "color": field.get("color"),
        }
        if endpoint.get("variance") == "upper":
            uppers.append(item)
        else:
            lowers.append(item)
    record["hamiltonian_index_signature"] = {
        "upper_count": len(uppers),
        "lower_count": len(lowers),
        "upper_fields": uppers,
        "lower_fields": lowers,
    }
    return dict(record)


_COLOR_LABEL_KEYS = {
    "id",
    "operator",
    "wilson",
    "color_embedding",
    "fields",
    "hamiltonian_index_signature",
    "record_fingerprint",
}


def _color_free_content(record: Mapping[str, object]) -> Dict[str, object]:
    """Return the record content that must agree between the two color partners."""

    content = {
        key: copy.deepcopy(value)
        for key, value in record.items()
        if key not in _COLOR_LABEL_KEYS
    }
    content["fields"] = [
        {key: value for key, value in field.items() if key != "color"}
        for field in record.get("fields", [])
        if isinstance(field, Mapping)
    ]
    return content


def _color_definite_records(
    literal_records: Sequence[Mapping[str, object]],
) -> List[Dict[str, object]]:
    """Build O+-^{(n)}=(Q_{2n} +- Q_{2n-1})/2 from literal color partners.

    The two literal operators of a pair have identical flavor content and
    differ only in their color labels.  Their sum and difference have color
    tensors symmetric and antisymmetric, respectively, under exchange of the
    two produced-quark colors (equivalently of the two incoming fields), and
    C_{2n-1}Q_{2n-1}+C_{2n}Q_{2n}=C_+O_+ + C_-O_- with C_+-=C_{2n} +- C_{2n-1}.
    The CKM monomial and flavor fields are unchanged.
    """

    by_id = {str(record["id"]): record for record in literal_records}
    pair_index = {odd: index + 1 for index, (odd, _even) in enumerate(COLOR_DEFINITE_PAIRS)}
    output: List[Dict[str, object]] = []
    for odd in literal_records:
        operator = str(odd.get("operator", ""))
        match = re.fullmatch(r"Q(10|[1-9])", operator)
        if match is None:
            raise ValueError(f"{odd.get('id')}: literal record outside Q1-Q10")
        number = int(match.group(1))
        if number not in pair_index:
            continue
        suffix = str(odd["id"])[len(operator):]
        even = by_id.get(f"Q{number + 1}{suffix}")
        if even is None or _color_free_content(even) != _color_free_content(odd):
            raise ValueError(
                f"{odd['id']}: no color partner Q{number + 1}{suffix} with "
                "identical flavor content"
            )
        n = pair_index[number]
        for sign, symmetry in (("+", "symmetric"), ("-", "antisymmetric")):
            label = f"O{sign}{number}{number + 1}"
            record = {
                key: copy.deepcopy(value)
                for key, value in even.items()
                if key != "record_fingerprint"
            }
            record.update(
                {
                    "id": f"{label}{suffix}",
                    "operator": label,
                    "wilson": f"C_{sign}^({n})(mu)",
                    "wilson_definition": (
                        f"C_{sign}^({n})(mu)=C_{number + 1}(mu){sign}C_{number}(mu)"
                    ),
                    "operator_definition": (
                        f"{label}{suffix}=({even['id']}{sign}{odd['id']})/2"
                    ),
                    "color_embedding": "color_definite_constituent_sum",
                    "color_symmetry": symmetry,
                    "constituents": [
                        {
                            "operator_source": str(constituent["id"]),
                            "record_fingerprint": str(
                                constituent["record_fingerprint"]
                            ),
                            "relative_sign": relative_sign,
                            "color_embedding": str(
                                constituent["color_embedding"]
                            ),
                            "field_colors": [
                                str(field["color"])
                                for field in constituent["fields"]
                            ],
                        }
                        for constituent, relative_sign in (
                            (even, 1),
                            (odd, 1 if sign == "+" else -1),
                        )
                    ],
                }
            )
            record["record_fingerprint"] = _record_fingerprint(record)
            output.append(record)
    return output


def fierz_produced_pair(record: Mapping[str, object]) -> Dict[str, object] | None:
    """Return the flavor pair fixed by the (V-A)x(V-A) Fierz identity, if any.

    For LL chirality Q_{2n-1}(H)=Q_{2n}(H^T), where H^T exchanges the two
    produced-quark flavor indices.  Hence <O+(H)> depends only on the
    symmetric and <O-(H)> only on the antisymmetric part of that index pair.
    The rule needs both produced quarks to be light, so that they form one
    same-variance SU(3)_F index pair; LR operators keep every sector.
    """

    symmetry = record.get("color_symmetry")
    if symmetry not in {"symmetric", "antisymmetric"}:
        return None
    if list(record.get("chirality", [])) != ["L", "L"]:
        return None
    fields = record.get("fields", [])
    produced = [
        position
        for position, field in enumerate(fields)
        if isinstance(field, Mapping)
        and field.get("role") in {"produced_quark", "summed_pair_quark"}
    ]
    endpoints = [fields[position].get("su3_endpoint") for position in produced]
    if len(produced) != 2 or not all(
        isinstance(endpoint, Mapping) for endpoint in endpoints
    ):
        return None
    variance = str(endpoints[0]["variance"])
    signature = record.get("hamiltonian_index_signature", {})
    ordered = [
        int(item["field_position"])
        for item in signature.get(f"{variance}_fields", [])
    ]
    return {
        "variance": variance,
        "positions": sorted(ordered.index(position) for position in produced),
        "symmetry": str(symmetry),
        "rule": "(V-A)x(V-A) Fierz: Q_{2n-1}(H)=Q_{2n}(H^T)",
    }


def _record_fingerprint(record: Mapping[str, object]) -> str:
    payload = {key: value for key, value in record.items() if key != "record_fingerprint"}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _compiled_operator_authority(
    compiled: Mapping[str, object],
) -> Dict[str, object]:
    """Issue a compact authority for one compiler payload."""

    return _issue_runtime_authority(
        compiled,
        {
            "schema": COMPILED_OPERATOR_AUTHORITY_SCHEMA,
            "payload_schema": compiled.get("schema"),
            "operator_record_refs": [
                {
                    "operator_source": record.get("id"),
                    "record_fingerprint": record.get("record_fingerprint"),
                }
                for record in compiled["operator_records"]
            ],
            "source_count": compiled.get("source_count"),
        },
        kind="compiled_operator",
    )


def _canonical_records_from_normalized_scope(
    scope: Mapping[str, object],
) -> List[Dict[str, object]]:
    records: List[Dict[str, object]] = []
    families = set(map(str, scope["operator_families"]))
    if "current_current" in families:
        records.extend(_current_current_records(scope))
    if families & {"qcd_penguin", "electroweak_penguin"}:
        records.extend(_penguin_records(scope))
    for record in records:
        record.setdefault("renormalization_scale", scope["renormalization_scale"])
        record.setdefault("renormalization_scheme", scope["renormalization_scheme"])
        record.setdefault("fierz_convention", scope["fierz_convention"])
    for record in records:
        record["record_fingerprint"] = _record_fingerprint(record)
    return records


def compile_q1_q10_operator_records(
    spec: Mapping[str, object],
    *,
    input_authority: Mapping[str, object] | None = None,
) -> Dict[str, object]:
    if input_authority is None:
        input_authority = _process_input_authority(
            spec, context="operator-compiler input"
        )
    answer_audit = input_authority["no_answer_preload_audit"]
    scope = normalize_theory_scope(spec, input_authority=input_authority)
    if scope is None:
        raise ValueError("a theory_scope is required for complete operator compilation")
    literal_records = _canonical_records_from_normalized_scope(scope)
    records = _color_definite_records(literal_records)
    groups: Dict[str, List[str]] = {}
    for record in records:
        signature = record["hamiltonian_index_signature"]
        key = f"u{signature['upper_count']}_l{signature['lower_count']}"
        groups.setdefault(key, []).append(str(record["id"]))
    payload = {
        "schema": "su3-weak-operator-records",
        "theory_scope": scope,
        "literal_operator_records": literal_records,
        "operator_records": records,
        "index_shape_groups": groups,
        "source_count": len(records),
        "no_answer_preload_audit": answer_audit,
        "principle": "operator fields determine SU(3)_F endpoints; no process name, topology list, amplitude, rank, or coefficient map is an input",
    }
    return payload
