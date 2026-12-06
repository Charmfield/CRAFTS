"""Module 11 stage: numerical inputs, user choices, observable map and the theory sections of the run report."""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
from collections import Counter
from copy import deepcopy
from typing import Callable, Mapping, Sequence

from module11_pdg import branching_bound, retrieve_module11_pdg, review_request, validate_review_values
from module10_experimental_math import _tex_escape
from report_typography import number_tex, prose_tex
from run_report import write_run_report
from module11_spin_response import GramBuilder
from module11_theory_map import (
    _IRREP_TEX,
    _module8_definition,
    build_amplitude_tables,
    build_observable_map,
    component_tex,
    module11_census,
    option_comparison,
    prepare_theory,
)
from su3_hamiltonian_scope import validate_theory_choices
from user_questions import MANY_OPTIONS, OWN_VALUE_RULE, SEPARATE_QUESTIONS, UNICODE_FORMULAS

_SCOPE_MEANING = {
    "tree_level_lambda_b_zero": "T contributions only (loop-free topologies of O_pm^(1) = Q1-Q2), with lambda_b = 0",
    "tree_level": "T contributions only (loop-free topologies of O_pm^(1) = Q1-Q2), full CKM",
    "tree_and_loops": "every built contribution: Q1-Q10 sources, tree and loop topologies",
    "custom": "the operator sources and/or topology classes the user specifies, with a CKM approximation",
}

AskMain = Callable[[str, Mapping[str, object], Callable[[Mapping[str, object]], object]], object]

# Conversion into each canonical input unit.
_CONVERSION = {
    "GeV": {"GeV": 1.0, "MeV": 1e-3},
    "s": {"s": 1.0, "ps": 1e-12, "fs": 1e-15},
    "deg": {"deg": 1.0, "degrees": 1.0, "rad": 180.0 / math.pi},
    "rad": {"rad": 1.0, "deg": math.pi / 180.0, "degrees": math.pi / 180.0},
    "": {"": 1.0},
}
_CANONICAL_UNIT = {"mass": "GeV", "tau": "s", "ckm_delta": "rad", "theta_P": "deg", "theta_V": "deg",
                   "theta_S": "deg", "phi_S": "deg",
                   "epsilon_K_phase": "deg"}


def _canonical_unit(parameter_id: str) -> str:
    return _CANONICAL_UNIT.get(parameter_id.split(":", 1)[0], _CANONICAL_UNIT.get(parameter_id, ""))


def _scale(unit: str, target: str) -> float:
    try:
        return _CONVERSION[target][unit]
    except KeyError as error:
        raise ValueError(f"unit {unit!r} cannot express a {target or 'dimensionless'} input") from error


def _pdg_entry(value: Mapping[str, object] | None, unit: str) -> dict[str, object] | None:
    if value is None:
        return None
    scale = _scale(str(value.get("unit") or unit), unit)
    return {"value": value["value"] * scale,
            "error_plus": None if value.get("error_plus") is None else value["error_plus"] * scale,
            "error_minus": None if value.get("error_minus") is None else value["error_minus"] * scale,
            "unit": unit, "source": value["source"]}


def default_parameters(census, retrieval, review_values) -> list[dict[str, object]]:
    """Every numerical input with its PDG default (None when PDG has no value)."""

    rows = []
    for cid in census["mass_component_ids"]:
        rows.append({"parameter_id": f"mass:{cid}", "symbol_tex": rf"m_{{{component_tex(cid)}}}",
                     "meaning": "mass", "unit": "GeV",
                     "pdg_default": _pdg_entry(retrieval["masses"].get(cid), "GeV")})
    for cid in census["lifetime_component_ids"]:
        rows.append({"parameter_id": f"tau:{cid}", "symbol_tex": rf"\tau_{{{component_tex(cid)}}}",
                     "meaning": "parent mean life", "unit": "s",
                     "pdg_default": _pdg_entry(retrieval["lifetimes"].get(cid), "s")})
    for parameter_id, symbol, meaning in (
        ("ckm_sin_theta12", r"\sin\theta_{12}", "CKM, PDG standard parametrization"),
        ("ckm_sin_theta13", r"\sin\theta_{13}", "CKM, PDG standard parametrization"),
        ("ckm_sin_theta23", r"\sin\theta_{23}", "CKM, PDG standard parametrization"),
        ("ckm_delta", r"\delta", "CKM CP phase, PDG standard parametrization"),
    ):
        rows.append({"parameter_id": parameter_id, "symbol_tex": symbol, "meaning": meaning,
                     "unit": _canonical_unit(parameter_id), "pdg_default": review_values.get(parameter_id)})
    transforms = census["mixing_transforms"]
    if transforms.get("eta_eta_prime"):
        rows.append({"parameter_id": "theta_P", "symbol_tex": r"\theta_P", "unit": "deg",
                     "meaning": r"eta-eta' singlet-octet angle, \eta=\cos\theta_P\eta_8-\sin\theta_P\eta_1",
                     "pdg_default": review_values.get("theta_P_quad"),
                     "default_model": "PDG quark-model quadratic mass formula, singlet-octet convention",
                     "pdg_alternative": review_values.get("theta_P_lin")})
    if transforms.get("omega_phi"):
        rows.append({"parameter_id": "theta_V", "symbol_tex": r"\theta_V", "unit": "deg",
                     "meaning": r"omega-phi singlet-octet angle, \omega=\sin\theta_V\omega_8+\cos\theta_V V_1",
                     "pdg_default": review_values.get("theta_V_lin"),
                     "default_model": "PDG quark-model linear mass formula, singlet-octet convention",
                     "pdg_alternative": review_values.get("theta_V_quad")})
    for row in scalar_mixing_parameters(transforms):
        rows.append(row)
    if transforms.get("neutral_kaon"):
        rows.append({"parameter_id": "epsilon_K_abs", "symbol_tex": r"|\epsilon_K|", "unit": "",
                     "meaning": "K0-K0bar CP parameter; K_S=pK0+qK0bar, q/p=-(1-eps)/(1+eps)",
                     "pdg_default": _pdg_entry(retrieval["epsilon_K"].get("epsilon_K_abs"), "")})
        rows.append({"parameter_id": "epsilon_K_phase", "symbol_tex": r"\phi_{\epsilon}", "unit": "deg",
                     "meaning": "phase of epsilon_K", "pdg_default": _pdg_entry(retrieval["epsilon_K"].get("epsilon_K_phase"), "deg")})
    return rows


# Scalar-meson isoscalar mixing has no PDG value: the user picks a literature value or enters their own.
_SCALAR_ANGLE_OPTIONS = {
    "theta_S": [{"value": 156.7, "error_plus": 0.7, "error_minus": 0.7, "source": "Wang and Hsiao 2025 (arXiv:2505.21311), weighted average"},
                {"value": 30.0, "error_plus": None, "error_minus": None, "source": "Cheng, Chiang and Zhang 2022 (arXiv:2201.00460), saturating LHCb |theta| < 30 deg"}],
    "phi_S": [{"value": 174.6, "error_plus": 3.4, "error_minus": 3.2, "source": "Maiani, Piccinini, Polosa and Riquer 2004 (hep-ph/0407017)"},
              {"value": 180.0, "error_plus": None, "error_minus": None, "source": "no f0-sigma mixing (Cheng, Chiang and Zhang 2022)"}],
}
# Rows (f0(1370), f0(1500), f0(1710)) x columns (n nbar, s sbar) of a quark-glueball mixing matrix in the q qbar basis.
_HEAVY_SCALAR_MATRICES = (
    ("Cheng, Chua and Liu 2015 Model II (arXiv:1503.06827)",
     {"1370": ((0.78, 0.02), (0.52, 0.03)), "1500": ((-0.55, 0.03), (0.84, 0.02)), "1710": ((0.31, 0.01), (0.17, 0.01))}),
    ("Lee and Weingarten, as quoted in arXiv:1503.06827",
     {"1370": ((0.819, 0.089), (0.290, 0.091)), "1500": ((-0.399, 0.113), (0.908, 0.037)), "1710": ((0.413, 0.087), (0.302, 0.052))}),
)


def scalar_mixing_parameters(transforms) -> list[dict[str, object]]:
    """The scalar mixing inputs of the run's transforms; no PDG default, literature options where published."""

    rows = []
    if transforms.get("f0_sigma_qqbar"):
        rows.append({"parameter_id": "theta_S", "symbol_tex": r"\theta_S", "unit": "deg", "pdg_default": None,
                     "meaning": r"f0(980)-sigma mixing, q qbar structure: f_0=\cos\theta_S s\bar s+\sin\theta_S n\bar n",
                     "literature_options": _SCALAR_ANGLE_OPTIONS["theta_S"]})
    if transforms.get("f0_sigma_tetraquark"):
        rows.append({"parameter_id": "phi_S", "symbol_tex": r"\phi_S", "unit": "deg", "pdg_default": None,
                     "meaning": r"f0(980)-sigma mixing, [qq][qbar qbar] structure: "
                                r"f_0=\cos\phi_S|n\bar n s\bar s\rangle+\sin\phi_S|u\bar u d\bar d\rangle",
                     "literature_options": _SCALAR_ANGLE_OPTIONS["phi_S"]})
    for transform, prefix, basis in (("f0_heavy_qqbar", "U_q", (r"n\bar n", r"s\bar s")),
                                     ("f0_heavy_tetraquark", "U_t", (r"n\bar n s\bar s", r"u\bar u d\bar d"))):
        if not transforms.get(transform):
            continue
        for mass in ("1370", "1500", "1710"):
            for column, (slot, state) in enumerate(zip(("n", "3"), basis)):
                options = ([{"value": table[mass][column][0], "error_plus": table[mass][column][1],
                             "error_minus": table[mass][column][1], "source": source}
                            for source, table in _HEAVY_SCALAR_MATRICES] if prefix == "U_q" else [])
                rows.append({"parameter_id": f"{prefix}_{mass}_{slot}", "unit": "", "pdg_default": None,
                             "symbol_tex": rf"U^{{({prefix[-1]})}}_{{f_0({mass}),{slot}}}",
                             "meaning": rf"coefficient of {state} in f0({mass}) (quark-glueball mixing; "
                                        r"the glueball part is produced only through mixing)",
                             "literature_options": options})
    return rows


def validate_numerical_inputs(submission: Mapping[str, object], question: Mapping[str, object]) -> dict[str, object]:
    if set(submission) != {"parameter_overrides"}:
        raise ValueError("submit exactly {'parameter_overrides': {...}}")
    parameters = {row["parameter_id"]: row for row in question["questions"]["parameters"]}
    overrides = {}
    for parameter_id, raw in dict(submission["parameter_overrides"]).items():
        if parameter_id not in parameters or not isinstance(raw, Mapping) or "value" not in raw:
            raise ValueError(f"override {parameter_id!r} is not a listed parameter with a value")
        target = parameters[parameter_id]["unit"]
        unit = str(raw.get("unit", target))
        scale = _scale(unit, target)
        overrides[parameter_id] = {
            "value": float(raw["value"]) * scale,
            "error_plus": None if raw.get("error_plus") is None else float(raw["error_plus"]) * scale,
            "error_minus": None if raw.get("error_minus") is None else float(raw["error_minus"]) * scale,
            "unit": target, "source": ({"kind": "literature", "citation": str(raw["source"])} if raw.get("source")
                                       else {"kind": "user_provided", "submitted_unit": unit}),
        }
    # A parent without a mean life (it decays strongly or electromagnetically) leaves the numerical results.
    missing = [pid for pid, row in parameters.items()
               if row["pdg_default"] is None and pid not in overrides and not pid.startswith("tau:")]
    if missing:
        raise ValueError(f"PDG has no default for {missing}; the user must supply them")
    return {"parameter_overrides": overrides}


def assemble_inputs(parameters, choices) -> dict[str, object]:
    records = []
    without_lifetime = [row["parameter_id"].removeprefix("tau:") for row in parameters
                        if row["parameter_id"].startswith("tau:")
                        and (choices["parameter_overrides"].get(row["parameter_id"]) or row["pdg_default"]) is None]
    numerical = {f"{kind}:{parent}" for parent in without_lifetime for kind in ("tau", "mass")}
    for row in parameters:
        if row["parameter_id"] in numerical:
            continue
        chosen = choices["parameter_overrides"].get(row["parameter_id"]) or row["pdg_default"]
        others = [value for value in (row["pdg_default"], row.get("pdg_alternative"))
                  if value is not None and value is not chosen
                  and (float(value["value"]), value.get("unit")) != (float(chosen["value"]), chosen.get("unit"))]
        records.append({"parameter_id": row["parameter_id"], "symbol_tex": row["symbol_tex"],
                        "meaning": row["meaning"], **chosen,
                        **({key: row[key] for key in ("default_model", "pdg_alternative") if key in row}),
                        "alternatives": others})
    return {"values": {row["parameter_id"]: row["value"] for row in records}, "records": records,
            "parents_without_lifetime": without_lifetime}


def _parents_without_lifetime_tex(inputs) -> str:
    """The note after the numerical results for parents that have no mean life."""
    parents = inputs.get("parents_without_lifetime") or []
    if not parents:
        return ""
    names = [f"${component_tex(cid)}$" for cid in parents]
    listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    one = len(names) == 1
    return (rf"\par\smallskip {listed} {'has' if one else 'have'} no measured mean life: "
            rf"{'it decays' if one else 'they decay'} strongly or electromagnetically, so a weak decay has no usable "
            rf"branching fraction, and {'it is' if one else 'they are'} left out of the numerical results. "
            rf"The skill does not recommend {'it as a parent particle' if one else 'them as parent particles'} "
            r"of weak decays.\par")


_THEORY_FIELDS = ("amplitude_scope", "su3_breaking", "parameter_type", "operator_sources", "topology_classes",
                  "ckm_approximation")


_SELECTION_GUIDANCE = (
    "Before asking for an experimental choice, explain each candidate using its source_context: "
    "paper and exact original location, sample or combination, measured or derived role, and the "
    "source-established relation between the candidates. State why the existing selection rules "
    "leave the choice open and give a source-based recommendation when justified. A sample result "
    "and a combination containing it are not independent inputs or automatically a numerical conflict. "
    "Reuse saved evidence; if it does not establish a necessary distinction, read only the relevant "
    "original passage. Do not infer sample relations from equal errors or invent a missing covariance. "
    "Show saved source_conflicts, including author alternatives, inferences, locations and unknown roles. "
    "A single numerical option with unresolved source conclusions still requires an explicit choice. "
    "An inference without an uncertainty is not another fit-ready result; request the missing input "
    "if the user chooses it. Documentary conflicts in derived forms are not independent fit inputs."
)


def inputs_question(census, parameters, selection=None, preselected=None) -> dict[str, object]:
    """Module 11's single question set, asked after Module 10 delivers the superset result."""

    questions = {
        "amplitude_scope": [{"value": option, "meaning": _SCOPE_MEANING[option]}
                            for option in census["amplitude_scope_options"]],
        "su3_breaking": [{"value": "none", "meaning": "SU(3) limit; physical masses retained"},
                         {"value": "first_order", "meaning": "one spurion insertion, A = A0 + A1, full square"}],
        "parameter_type": [{"value": "complex", "meaning": "complex reduced amplitudes (relative strong phases); "
                                                           "2N-1 real parameters after the global phase"},
                           {"value": "real", "meaning": "real reduced amplitudes (no relative strong phases); "
                                                        "N real parameters"}],
        "parameters": parameters,
    }
    schema = {"amplitude_scope": "one listed value", "su3_breaking": "none or first_order",
              "parameter_type": "complex or real",
              "custom only": "operator_sources (built sources), topology_classes, ckm_approximation",
              "parameter_overrides": "{parameter_id: {value, unit, error_plus?, error_minus?, source?}}; empty means "
                                     "PDG defaults; source is the chosen literature option's source"}
    order = ["amplitude_scope", "su3_breaking", "parameter_type", "parameters"]
    if selection is not None:
        questions["experimental_selections"] = selection["units"]
        schema["experimental_selections"] = "{unit_id: option number}"
        questions["source_conflicts"] = selection.get("source_conflicts", [])
        order += [f"experimental_selections:{unit['unit_id']}" for unit in selection["units"]]
    return {
        "schema": "su3-module11-inputs-question",
        "questions": questions,
        "question_order": order,
        "built_operator_sources": census["operator_sources_built"],
        "built_topology_classes": census["topology_classes_built"],
        "preselected": dict(preselected or {}),
        "choices_schema": schema,
        "instruction": (SEPARATE_QUESTIONS + " " + MANY_OPTIONS + " " + UNICODE_FORMULAS + " The questions are: contributions, SU(3) breaking, real or complex SU(3) "
                        "parameters, PDG defaults or user values (show the needed mixing parameters, conventions and "
                        "nonet model alternatives; a parameter without a PDG default, such as a scalar-meson mixing "
                        "angle or quark-glueball coefficient, is its own question with its literature_options and the "
                        "own value; " + OWN_VALUE_RULE + ") and, when listed, which candidate each "
                        "experimental unit uses, one question per unit. " + _SELECTION_GUIDANCE +
                        " Submit all answers together once the last is given. Module 11 then applies the choice to "
                        "the Module 10 result and reports every option with the chosen one's tables and map."),
    }


def validate_inputs(submission, question, census) -> dict[str, object]:
    allowed = {*_THEORY_FIELDS, "parameter_overrides", *(("experimental_selections",)
                                                         if "experimental_selections" in question["questions"] else ())}
    if set(submission) - allowed:
        raise ValueError(f"unknown fields {sorted(set(submission) - allowed)}")
    choices = validate_theory_choices({k: submission[k] for k in _THEORY_FIELDS if k in submission},
                                      active_heavy=census["active_heavy"])
    built = {row["operator_source"] for row in census["operator_sources_built"]}
    if set(choices.get("operator_sources", [])) - built:
        raise ValueError("custom operator sources must be built sources of this mode")
    choices.update(validate_numerical_inputs({"parameter_overrides": submission.get("parameter_overrides", {})},
                                             {"questions": {"parameters": question["questions"]["parameters"]}}))
    if "experimental_selections" in question["questions"]:
        choices["experimental_selections"] = validate_selection(
            {"experimental_selections": submission.get("experimental_selections", {})},
            {"units": question["questions"]["experimental_selections"]})
    return choices


def observable_definitions_question(index, result, theory, inputs, tensor_tex=None) -> dict[str, object]:
    """Main's packet: every Module 10 observable in partial-wave and Numerical-input symbols."""
    from module11_theory_map import _module8_definition

    observables = {}
    for measurement in result["measurements"]:
        if measurement["observable_family"] == "branching_fraction":
            # Branching fractions are defined through the decay width; the width is what is written.
            observables.setdefault("decay_width", {"observable_id": "decay_width", "observable": "decay width"})
            continue
        definition = _module8_definition(measurement)
        if definition is not None:
            observables.setdefault(str(definition["definition_id"]), {
                "observable_id": str(definition["definition_id"]), "symbol_tex": definition["symbol_tex"],
                "module8_definition": {field: definition.get(field) for field in (
                    "definition_expression", "response_functional", "normalization", "convention")}})
    observables = dict(sorted(observables.items(), key=lambda item: item[0] != "decay_width"))
    records = theory["records"]
    waves = [{"letter": w["letter"], "wave_symbol": w["wave_symbol"], "wave_key": w["wave_key"],
              "barrier": records[w["wave_id"]]["barrier_factor"]} for w in theory["catalogue"]["waves"]]
    handoff = index["runtime_context"]["module8_handoff"]
    return {
        "schema": "su3-module11-observable-definitions-request",
        "observables": list(observables.values()),
        "partial_waves": waves,
        "kinematics": {"parent": handoff["particle_kinematics"]["parent"],
                       "daughters": handoff["particle_kinematics"]["daughters"],
                       "phase_space": {key: handoff["phase_space"][key] for key in
                                       ("chart_id", "jacobi_momenta", "internal_variables")}},
        "numerical_input_symbols": [{"symbol_tex": r["symbol_tex"], "meaning": r["meaning"], "unit": r["unit"]}
                                    for r in inputs["records"]],
        # The mode's particle multiplets in the report's own symbols (the title's), parent first.
        "particle_symbols": [{"slot": name.split(":", 1)[1], "stage": entry["stage"], "symbol_tex": entry["tex"]}
                             for name, entry in sorted((tensor_tex or {}).items(),
                                                       key=lambda item: (item[1]["stage"] != "initial", item[1]["order"]))],
        "submission_schema": {
            "symbols": ["LaTeX math without $: a short equation defining one auxiliary symbol the chains need"],
            "observables": [{"observable_id": "a listed observable_id",
                             "equation_tex": "LaTeX math without $: one chain, symbol = definition = representation "
                                             "in partial-wave and Numerical-input symbols (integrals allowed)"}]},
        "instruction": ("For every listed observable write one equation chain X = XX = XXX on one line: the symbol, "
                        "its definition, and its representation in the partial-wave symbols of the flavor tables "
                        "(integrals allowed), in natural units (hbar = c = 1). Write the decay width, not a branching "
                        "fraction. Define in symbols only what the chains need and the reader cannot find in the "
                        "Numerical inputs (numerical_input_symbols) or the flavor tables; do not restate inputs. "
                        "Write a particle multiplet only with its particle_symbols entry (for example m_{\\mathbf B_c}); "
                        "\\mathcal B is the branching fraction and never a particle. "
                        "Derive everything from the current Module 8 construction and definitions; nothing is "
                        "precomputed for you."),
    }


def _math_text(value, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or "$" in value:
        raise ValueError(f"{field} must be nonempty LaTeX math without $ delimiters")
    return value


def validate_observable_definitions(submission, question) -> dict[str, object]:
    if set(submission) != {"symbols", "observables"}:
        raise ValueError("submit exactly {'symbols': [...], 'observables': [...]}")
    texts = _math_text
    symbols = [texts(value, "symbols[]") for value in submission["symbols"]]
    rows = {}
    for row in submission["observables"]:
        if set(row) != {"observable_id", "equation_tex"}:
            raise ValueError("each observable has exactly observable_id and equation_tex")
        if row["observable_id"] in rows:
            raise ValueError(f"{row['observable_id']} is answered twice")
        rows[row["observable_id"]] = {"observable_id": row["observable_id"],
                                      "equation_tex": texts(row["equation_tex"], "equation_tex")}
    expected = [o["observable_id"] for o in question["observables"]]
    if set(rows) != set(expected):
        raise ValueError(f"answer every listed observable once: missing {sorted(set(expected) - set(rows))}, "
                         f"unknown {sorted(set(rows) - set(expected))}")
    return {"symbols": symbols, "observables": [rows[key] for key in expected]}


def excluded_value_notes(result, observable_map) -> dict[str, str]:
    """One Note per channel for its values whose observable vanishes in the chosen option.

    They remain experimental values; none is a preferred value or enters the calculation.
    """
    measurements = {m["measurement_id"]: m for m in result["measurements"]}
    symbols: dict[str, list[str]] = {}
    for row in observable_map["excluded_values"]:
        symbol = _module8_definition(measurements[row["measurement_ids"][0]])["symbol_tex"]
        listed = symbols.setdefault(row["channel_record_id"], [])
        if symbol not in listed:
            listed.append(symbol)
    notes = {}
    for row in observable_map["excluded_values"]:
        listed = symbols[row["channel_record_id"]]
        shown = ", ".join(f"${x}$" for x in listed[:-1]) + (" and " if len(listed) > 1 else "") + f"${listed[-1]}$"
        notes[row["unit_id"]] = (shown + (" is" if len(listed) == 1 else " are") + " not used: the chosen option gives $"
                                 + "=".join(listed) + r"=0$, weak phases neglected.\par")
    return notes


def observable_definitions_tex(answer, font: str = "normalsize") -> str:
    """Main's definitions as the opening block of the experimental section: one chain per observable."""
    if not answer["observables"]:
        return ""
    lines = [r"\subsection*{Observable definitions}", rf"{{\{font}",
             r"Natural units, $\hbar=c=1$. Each observable is written in the partial waves of its channel; every "
             r"other symbol is defined here or has its value in the Numerical inputs.\par\smallskip",
             r"{\raggedright\setlength{\parskip}{1.2mm}\setlength{\lineskip}{3pt}\setlength{\lineskiplimit}{3pt}"]
    if answer["symbols"]:
        lines.append(r",\qquad ".join(rf"$\displaystyle {equation}$" for equation in answer["symbols"]) + r".\par")
    lines += [rf"$\displaystyle {row['equation_tex']}$\par" for row in answer["observables"]]
    lines.append(r"\par}}")
    return "\n".join(lines) + "\n"


def prepare_module11(index, *, fetch, ask_main: AskMain, pdftotext, output_dir: Path) -> dict[str, object] | None:
    """Census, PDG search and main's review of the PDG reviews, while Module 10 retrieves."""

    census = module11_census(index)
    if not census.get("channel_count"):
        return None
    retrieval = retrieve_module11_pdg(census, fetch=fetch, pdftotext=pdftotext, output_dir=output_dir)
    request = review_request(retrieval, census)
    review_values = ask_main(
        "module11_pdg_review_required",
        {"schema": "su3-module11-pdg-review-request", "edition": retrieval["edition"],
         "documents": retrieval["reviews"], "requested_values": request,
         "submission_schema": {"values": [{"parameter_id": "str", "value": "decimal literal as printed",
                                            "error_plus": "decimal or null", "error_minus": "decimal or null",
                                            "page": "1-based page of pages_path",
                                            "location": "equation/table label; write its mathematics as inline LaTeX, e.g. Table 15.5, $1\\,{}^1S_0$ row, $\\theta_{\\rm quad}$"}]},
         "instruction": "Read each requested value from the cited review's current global fit or table and submit it. "
                        "The location stays with the value in the map (the report cites the review and page); "
                        "write every mathematical symbol in it as inline LaTeX ($...$)."},
        lambda submission: validate_review_values(submission, request=request, retrieval=retrieval),
    )
    return {"census": census, "retrieval": retrieval, "review_values": review_values,
            "parameters": default_parameters(census, retrieval, review_values)}


def selection_question(result, selection_view) -> dict[str, object] | None:
    measurements = {m["measurement_id"]: m for m in result["measurements"]}
    sources = {s["source_id"]: s for s in result["sources"]}
    units = []
    for channel in selection_view["channels"]:
        for unit in channel["units"]:
            if unit["status"] != "user_selection_required":
                continue
            options = []
            for position, group in enumerate(unit["candidate_groups"], start=1):
                item = group["presentation_item"] or {}
                options.append({"option": position, "measurement_ids": group["measurement_ids"],
                                "value": [measurements[mid]["exact_value"] for mid in group["measurement_ids"]][0],
                                "presentation": item,
                                "source_context": [
                                    {"measurement_id": mid,
                                     "source": {key: sources[measurements[mid]["source_id"]].get(key)
                                                for key in ("source_id", "title", "publication_year", "url")},
                                     **{key: deepcopy(measurements[mid].get(key)) for key in (
                                         "source_estimate_id", "representation_role", "source_or_derived",
                                         "source_references", "source_locator", "source_analysis_label",
                                         "source_observable_label", "derived_from_measurement_ids",
                                         "relative_denominator_provenance", "assumptions")}}
                                    for mid in group["measurement_ids"]],
                                "source_decisions": [d for mid in group["measurement_ids"]
                                                     for d in measurements[mid].get("source_decisions", [])]})
            units.append({"unit_id": unit["unit_id"], "channel_record_id": channel["channel_record_id"],
                          "options": options})
    conflicts = {}
    for measurement in measurements.values():
        for decision in measurement.get("source_decisions", []):
            key = (decision["source_id"], decision["decision_id"])
            conflicts.setdefault(key, {**deepcopy(decision), "measurement_ids": []})["measurement_ids"].append(measurement["measurement_id"])
    if not units and not conflicts:
        return None
    return {"schema": "su3-module11-experimental-selection-question", "units": units,
            "source_conflicts": list(conflicts.values()),
            "choices_schema": {"experimental_selections": "{unit_id: option number}"},
            "instruction": _SELECTION_GUIDANCE}


def validate_selection(submission, question) -> dict[str, int]:
    if set(submission) != {"experimental_selections"}:
        raise ValueError("submit exactly {'experimental_selections': {...}}")
    chosen = {str(k): int(v) for k, v in dict(submission["experimental_selections"]).items()}
    for unit in question["units"]:
        option = chosen.get(unit["unit_id"])
        if option is None or not 1 <= option <= len(unit["options"]):
            raise ValueError(f"{unit['unit_id']} needs one option number")
    return chosen


# ---------------------------------------------------------------- rendering
def _wave_note(tables) -> str:
    if tables.get("wave_mixing"):
        return (r"$a_i^{w}$ labels an independent source-wave parameter; each labelled row is the "
                r"target-wave amplitude after the complete exchange recoupling")
    letters = [w["letter"] for w in tables["waves"]]
    return ", ".join(rf"$a_i\to a_i^{{{letter}}}$ for the ${letter}$ wave" for letter in letters)


def _value_tex(record) -> str:
    """Value with two significant error digits and one shared power of ten.

    A value more than ten standard errors from zero shows its central value alone, at the precision of
    its error; a value without errors keeps its printed digits.
    """

    value = float(record["value"])
    plus, minus = record.get("error_plus"), record.get("error_minus")
    unit = {"GeV": r"\,\mathrm{GeV}", "s": r"\,\mathrm{s}", "deg": r"^\circ", "rad": r"\,\mathrm{rad}"}.get(record["unit"], "")
    if not plus and not minus and record.get("value_text"):
        return f"${record['value_text']}{unit}$"
    magnitude = abs(value) if value else 1.0
    exponent = math.floor(math.log10(magnitude)) if not 1e-3 <= magnitude < 1e4 else 0
    scale = 10.0 ** exponent
    errors = [e / scale for e in (plus, minus) if e]
    if errors:
        decimals = max(0, 1 - math.floor(math.log10(min(errors))))
        fmt = lambda x: f"{x / scale:.{decimals}f}"
    else:
        fmt = lambda x: f"{x / scale:.6g}"
    if not errors or abs(value) > 10 * max(e for e in (plus, minus) if e):
        body = fmt(value)
    else:
        body = (rf"{fmt(value)}\pm{fmt(plus)}" if fmt(plus) == fmt(minus)
                else rf"{fmt(value)}^{{+{fmt(plus)}}}_{{-{fmt(minus)}}}")
        body = f"({body})" if exponent else body  # parentheses only around a value with a power of ten
    power = rf"\times10^{{{exponent}}}" if exponent else ""
    return f"${body}{power}{unit}$"


def _source_label(record) -> str:
    """Plain source text: the PDG summary, or the review and its page (the location stays in the map)."""
    source = record["source"]
    if source["kind"] == "pdg_summary":
        return f"PDG {source['edition']} {source['pdgid']}"
    if source["kind"] == "pdg_review":
        return f"PDG {source['edition']} review, p. {source['page']}"
    if source["kind"] == "literature":
        return source["citation"]
    return "user provided"


def _source_tex(record) -> str:
    """The report's source cell; a review links to its PDF."""
    source, text = record["source"], prose_tex(_source_label(record))
    return rf"\href{{{source['url']}}}{{{text}}}" if source["kind"] == "pdg_review" and source.get("url") else text


_CLASS_WORD = {"tree": "tree", "penguin": "penguin", "self_energy": "self-energy"}
_SCOPE_TEX = {"tree_level_lambda_b_zero": r"tree, $\lambda_b=0$", "tree_level": "tree", "tree_and_loops": "tree + loops",
              "custom": "custom"}


def _comparison_rows(comparison):
    rows = []
    for row in comparison["rows"]:
        option = row["option"]
        by_kind = row["usable_by_kind"]
        rows.append({
            "chosen": row["chosen"],
            "contributions": _SCOPE_TEX[option["amplitude_scope"]],
            "breaking": option["su3_breaking"].replace("_", " "),
            "sources": str(row["operator_sources"]),
            "diagrams": f"{row['topological_diagrams']} (" + ", ".join(f"{n} {_CLASS_WORD.get(c, c)}" for c, n in
                                                                    row["topological_diagrams_by_class"].items()) + ")",
            "parameters": f"{row['independent_parameters']} / {row['real_parameters']}",
            "channels": f"{row['nonzero_channels']} / {row['channels']}",
            "values": f"{row['usable_values']} ({by_kind.get('absolute', 0)} BF, {by_kind.get('ratio', 0)} ratio, "
                      f"{by_kind.get('angular', 0)} angular)",
            "limits": str(row["usable_limits"]),
            "dof": str(row["degrees_of_freedom"]),
            "zero": str(row["measured_but_predicted_zero"]),
        })
    return rows


_SCOPE_PHRASE_TEX = {
    "tree_level_lambda_b_zero": r"tree ($T_i$) contributions only, with $\lambda_b=0$",
    "tree_level": r"tree ($T_i$) contributions only, full CKM",
    "tree_and_loops": r"every built tree and loop contribution of $Q_1$--$Q_{10}$",
    "custom": r"the user-specified contributions",
}
_BREAKING_PHRASE_TEX = {"none": r"none (SU(3) limit)",
                        "first_order": r"first order, $\mathcal A=\mathcal A^{(0)}+\mathcal A^{(1)}$"}
_PARAMETER_PHRASE_TEX = {"complex": r"complex ($2N-1$ real fit parameters)", "real": r"real ($N$ real fit parameters)"}
_SOURCE_PAIR = {"12": 1, "34": 2, "56": 3, "78": 4, "910": 5}


def _operator_source_id_tex(source_id: str) -> str:
    """A compiler operator ID such as O+12[c_to_q1_u_q2bar] as its color-definite source O_+^{(1)}."""
    sign, pair = re.match(r"O([+-])(\d+)", str(source_id)).groups()
    return rf"$O_{{{sign}}}^{{({_SOURCE_PAIR[pair]})}}$"


def _physical_state_examples(rows):
    """One channel for each mixed physical state kind, in table order, with all of its wave rows."""
    chosen, kinds = [], {}
    for row in rows:
        if row["experimental_target_id"] in chosen:
            continue
        if any(kind not in kinds for kind in row["mixed_component_ids"]):
            chosen.append(row["experimental_target_id"])
            for kind, tex in zip(row["mixed_component_ids"], row["mixed_component_tex"]):
                kinds.setdefault(kind, tex)
    others = len({row["experimental_target_id"] for row in rows}) - len(chosen)
    return [row for row in rows if row["experimental_target_id"] in chosen], list(kinds.values()), others


def _panel_tex(label: str) -> str:
    """An atlas label such as T5, P1 or Sigma2 as math."""
    prefix, number = re.fullmatch(r"([A-Za-z]+?)(\d+)", label).groups()
    return ("\\Sigma" if prefix == "Sigma" else prefix) + f"_{{{number}}}"


def _sector_rank_tex(chosen, tables) -> str:
    """Nonzero diagrams versus rank in each SU(3)-limit sector that gives the option's parameters."""
    representatives = {(row["representative_operator_source"], row["hamiltonian_irrep"])
                       for row in tables["flavor_parameters"] if not row["breaking_order"]}
    def used(sector):
        return any(source == own and (irrep == sector["hamiltonian_sector"]
                                      or (irrep == "3" and sector["hamiltonian_sector"].startswith("3")))
                   for own in sector["operator_sources"] for source, irrep in representatives)
    parts = []
    for sector in sorted((s for s in chosen["sector_ranks"] if used(s)),
                         key=lambda s: (s["operator_sources"], s["hamiltonian_sector"])):
        n = len(sector["diagrams"])
        sources = ", ".join(_operator_source_id_tex(s) for s in sector["operator_sources"])
        irrep = _IRREP_TEX.get(sector["hamiltonian_sector"], sector["hamiltonian_sector"])
        parts.append(rf"{sources} $H({irrep})$: {n} nonzero diagram{'s' if n != 1 else ''}"
                     + (" (KPW removes the others)" if sector["kpw_removed"] else "") + f", rank {sector['rank']}")
    if not parts:
        return ""
    dependent = chosen["dependent_topologies"]
    text = "In the SU(3) limit, " + "; ".join(parts) + ". "
    # A drawn diagram fixes which hadron each quark line ends in, not which flavor index of the baryon it fills;
    # independent index assignments of one diagram are separate parameters.
    per_sector = Counter((row["hamiltonian_irrep"], row["topology_origin"]["visual_panel"])
                         for row in tables["flavor_parameters"] if not row["breaking_order"])
    counts = {}
    for (_irrep, panel), n in per_sector.items():
        counts[panel] = max(counts.get(panel, 0), n)
    multiple = sorted((panel for panel, n in counts.items() if n > 1), key=lambda p: int(re.sub(r"\D", "", p) or 0))
    if multiple:
        names = [f"${_panel_tex(panel)}$" for panel in multiple]
        listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        sizes = {counts[panel] for panel in multiple}
        number = {2: "two", 3: "three", 4: "four"}.get(next(iter(sizes)), str(next(iter(sizes)))) if len(sizes) == 1 else "more than one"
        text += (listed + (" gives " if len(names) == 1 else " each give ") + number + " parameters: the quark lines "
                 "can be assigned to the flavor indices of the baryon in " + ("more than one" if number == "more than one"
                 else number) + " independent ways. ")
    text += ("The calculation uses one parameter per unit of rank, so "
             + ", ".join(f"${_panel_tex(name)}$" for name in dependent)
             + (" has no parameter of its own." if len(dependent) == 1 else " have no parameter of their own.")
             if dependent else
             "The calculation uses one parameter per unit of rank.")
    return text


def _parameter_counts_tex(tables) -> str:
    """How many parameters each Hamiltonian sector gives on its own, and the option's total rank."""
    parts = [f"$H({row['hamiltonian_irrep_tex']}" + (r"\otimes\mathcal S" if row["breaking_order"] else "")
             + f")$ gives {row['flavor_parameters']}" for row in tables["sector_parameter_counts"]]
    listed = ", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else parts[0]
    total = len(tables["flavor_parameters"])
    return (f"Flavor parameters: {listed}, while the total rank is {total}; the flavor tables use the {total} "
            f"independent parameters " + (f"$a_1$--$a_{{{total}}}$" if total > 1 else "$a_1$")
            + r". Each $a_i$ enters once per wave.")


def _listed(items) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _effective_hamiltonian_tex(heff) -> list[str]:
    """H_eff in the IRA after the diagrams: one coefficient b_n per independent parameter, then a_i in the b_n."""
    if not heff or not heff["blocks"]:
        return []
    count = heff["parameter_count"]
    lines = [r"\Needspace{8\baselineskip}", r"\subsection*{Effective Hamiltonian}",
             rf"$\mathcal H_{{\rm eff}}$ is written in the irreducible representation amplitudes, with one coefficient $b_n$ for each of the {count} "
             r"independent parameters: each $b_n$ multiplies a single SU(3) invariant, or the fixed combination of "
             r"invariants that KPW leaves. Expanding $\mathcal H_{\rm eff}$ over the components, summed over the orderings "
             r"of identical fields, and writing the flavor-table parameters $a_i$ in the $b_n$ as below gives the tables."]
    parts = heff["hamiltonian_parts"]
    notes = list(heff["definitions"]) + [_listed(parts) + (" is the irreducible part" if len(parts) == 1 else
                                                           " are the irreducible parts")
                                         + r" of the Hamiltonian, with the CKM factors of the chosen option"]
    if heff["spurion"]:
        notes.append(r"$\mathcal S^a{}_b=\frac{1}{\sqrt6}\,\mathrm{diag}(1,1,-2)$")
    notes[0] = notes[0][0].upper() + notes[0][1:]
    lines.append(" " + "; ".join(notes) + ".")
    if len(heff["blocks"]) > 1:
        lines.append(r" One block is written for each wave class; it multiplies the spin--orbital kernel of its waves.")
    for block in heff["blocks"]:
        # No line break right after the equals sign.
        lines.append(r"\par\smallskip{\raggedright\hangindent=2em\hangafter=1 $"
                     + block["equation_tex"].replace("=", r"=\nobreak ", 1) + r"$\par}")
        others = block["other_wave_letters"]
        low = block["wave_letter"]
        if others:
            target = others[0] if len(others) == 1 else "w"
            head = (rf"$\mathcal H_{{\rm eff}}^{{({others[0]})}}$" if len(others) == 1 else
                    rf"$\mathcal H_{{\rm eff}}^{{(w)}}$ for $w\in\{{{','.join(others)}\}}$")
            lines.append(r"\par\noindent " + head + rf" follows by $b_n^{{{low}}}\to b_n^{{{target}}}$.")
        waves = ",".join(block["class_wave_letters"])
        lines.append(r"\par\smallskip{\raggedright\noindent The flavor-table parameters, for each wave $w\in\{" + waves
                     + r"\}$ of this class: " + ", ".join(f"${r['relation_tex']}$" for r in block["relations"]) + r".\par}")
    lines.append(r"\par\smallskip\noindent These relations map the IRA coefficients $b_n$ exactly and invertibly onto "
                 r"the topological-diagram parameters $a_i$, with equal numbers on both sides; thus the IRA and TDA "
                 r"descriptions are equivalent.")
    lines.append(r"\par\medskip")
    return lines


def theory_header_tex(tables, observable_map) -> str:
    """The chosen option as a second header line of the run report."""
    scope, coverage = tables["scope"], observable_map["coverage"]
    items = (("Contributions", _SCOPE_PHRASE_TEX[scope["amplitude_scope"]]),
             ("SU(3) breaking", _BREAKING_PHRASE_TEX[scope["su3_breaking"]]),
             ("SU(3) parameters", _PARAMETER_PHRASE_TEX[scope["parameter_type"]]),
             ("Bound values", f"{coverage['mapped']} of {coverage['selected_values']}"),
             ("Numerical map", _tex_escape(observable_map["mapping_status"].replace("_", " "))))
    return (r"\par\vspace{1mm}{\small\raggedright " + r"\ReportSep ".join(
        rf"\mbox{{\textbf{{{label}}}\enspace {value}}}" for label, value in items) + r"\par}")


def _flavor_table_tex(rows, columns: int = 1) -> list[str]:
    """One parent's flavor table, its rows set down `columns` side-by-side blocks in reading order.

    A channel's CKM rows stay together in one block; blocks are balanced by line count.
    """

    groups = [[(row["channel_tex"], "", "0")] if not row["ckm_rows"] else
              [(row["channel_tex"] if position == 0 else "", ckm["ckm_tex"], ckm["amplitude_tex"])
               for position, ckm in enumerate(row["ckm_rows"])] for row in rows]
    columns = max(1, min(columns, len(groups)))
    target, blocks, block = -(-sum(map(len, groups)) // columns), [], []
    for index, group in enumerate(groups):
        remaining_groups, remaining_blocks = len(groups) - index, columns - len(blocks)
        if block and len(blocks) < columns - 1 and (len(block) + len(group) > target
                                                   or remaining_groups < remaining_blocks):
            blocks.append(block)
            block = []
        block += group
    blocks.append(block)
    blocks += [[]] * (columns - len(blocks))
    cell = r">{$}l<{$} >{$}l<{$} >{\raggedright\arraybackslash$}X<{$}"
    head = r"\text{Channel} & \text{CKM} & \text{Flavor amplitude}"
    lines = [r"{\renewcommand{\arraystretch}{1.25}",
             r"\begin{xltabular}{\linewidth}{@{}" + r" @{\hspace{5mm}} ".join([cell] * columns) + "@{}}",
             r"\toprule " + " & ".join([head] * columns) + r"\\ \midrule\endhead"]
    for line in range(max(map(len, blocks))):
        cells = [block[line] if line < len(block) else ("", "", "") for block in blocks]
        lines.append(" & ".join(" & ".join(triple) for triple in cells) + r"\\")
    return lines + [r"\bottomrule", r"\end{xltabular}}"]


def theory_sections_tex(tables, inputs, observable_map, comparison, diagrams_tex: str,
                        font: str = "footnotesize", inputs_columns: int = 1, flavor_columns: int = 1) -> str:
    """Module 11's part of the run report: diagrams, amplitudes, parameters, options and inputs, all in LaTeX."""
    scope, coverage = tables["scope"], observable_map["coverage"]
    chosen = next(row for row in comparison["rows"] if row["chosen"])
    lines = [r"\Needspace{18\baselineskip}", r"\section*{SU(3) amplitudes}", rf"{{\{font}",
             rf"Every preferred experimental value above is bound to the SU(3) reduced amplitudes of the chosen "
             rf"option: {_SCOPE_PHRASE_TEX[scope['amplitude_scope']]}; SU(3) breaking: "
             rf"{_BREAKING_PHRASE_TEX[scope['su3_breaking']]}. Each flavor table lists "
             rf"$\mathcal A=\sum_\lambda \lambda_{{\rm CKM}}\sum_i \mathcal C_i a_i$; {_wave_note(tables)}. "
             rf"Wilson coefficients and the common weak normalization are absorbed into the $a_i$. "
             rf"{coverage['mapped']} of {coverage['selected_values']} preferred values are bound; "
             rf"{coverage['zero_in_chosen_option']} lie on channels that vanish in this option."]
    if scope["amplitude_scope"] in ("tree_level", "tree_level_lambda_b_zero"):
        lines.append(r"Only the post-KPW image of loop-free $T_i$ topologies is retained; "
                     r"penguin $P_i$ and self-energy contractions are excluded, including those of $Q_1,Q_2$.")
    if scope["ckm_approximation"] == "lambda_b_zero":
        lines.append(r"In the charm Hamiltonian, $\lambda_b=0$ and $\lambda_s=-\lambda_d=\lambda_{sd}$, "
                     r"where $\lambda_{sd}=(\lambda_s-\lambda_d)/2$ is fixed by the numerical inputs.")
    if scope["su3_breaking"] == "first_order":
        lines.append(r"The amplitude includes one spurion insertion; observables use the full "
                     r"$|\mathcal A^{(0)}+\mathcal A^{(1)}|^2$, including $|\mathcal A^{(1)}|^2$.")
    if scope.get("operator_sources"):
        lines.append("User-selected sources: " + ", ".join(map(_operator_source_id_tex, scope["operator_sources"])) + ".")
    if tables.get("multibody_selection"):
        lines.append(r"\par\smallskip " + tables["multibody_selection"]["statement_tex"])
    by_class = ", ".join(f"{n} {_CLASS_WORD.get(c, c)}" for c, n in chosen["topological_diagrams_by_class"].items())
    lines += [r"\subsection*{Topological diagrams}",
              (rf"The chosen option contains {chosen['topological_diagrams']} nonzero topological diagrams ({by_class}). "
               r"Labels follow the graph atlas; the two crossed dots of each diagram mark the currents of the "
               r"local four-quark operator." if chosen["topological_diagrams"] else
               r"No topological diagram contributes in the chosen option."),
              _sector_rank_tex(chosen, tables),
              (r" First-order spurion sectors add the parameters listed below." if scope["su3_breaking"] == "first_order" else ""),
              r"\par\medskip", diagrams_tex]
    lines += _effective_hamiltonian_tex(tables.get("effective_hamiltonian"))
    for parent in tables["parents"]:
        lines += [r"\Needspace{10\baselineskip}", rf"\subsection*{{${parent['parent_tex']}$ decays}}"]
        lines += _flavor_table_tex(parent["rows"], flavor_columns)
    lines += [r"\subsection*{SU(3) parameters}", _parameter_counts_tex(tables)]
    if tables["physical_states"]:
        examples, kinds, others = _physical_state_examples(tables["physical_states"])
        # A short table stays on one page with its heading.
        lines += [rf"\Needspace{{{len(examples) + 9}\baselineskip}}", r"\subsection*{Physical final states}",
                  r"One example channel is shown for each physical mixed state (" + ", ".join(f"${k}$" for k in kinds)
                  + r"); " + (rf"the other {others} channels with mixed final states combine their basis amplitudes "
                              r"in the same way and are kept in the machine amplitude tables." if others else
                              r"no other channel has a mixed final state."),
                  r"\begin{xltabular}{\linewidth}{@{}>{$}l<{$} >{\raggedright\arraybackslash$}X<{$}@{}}",
                  r"\toprule \text{Channel} & \text{Amplitude}\\ \midrule\endhead"]
        for row in examples:
            lines.append(rf"{row['channel_tex']} & {row['combination_tex']}\\")
        lines += [r"\bottomrule", r"\end{xltabular}"]
    real = comparison["parameter_type"]
    lines += [rf"\Needspace{{{len(comparison['rows']) + 11}\baselineskip}}", r"\subsection*{All theory options on this build and data}",
              r"Computed after your answer from the same superset build and experimental values. Parameters are "
              r"independent complex amplitudes / real fit parameters (" + real + r" choice: "
              + (r"$2N-1$" if real == "complex" else r"$N$") + r"); physical channels (final states with $K_S^0$, $K_L^0$, "
              r"$\eta$, $\eta'$, \dots, as in the table above) are nonzero / all; usable "
              r"values are the preferred point values (branching fractions, their ratios and angular parameters) "
              r"whose channels are all nonzero in that option and whose observable does not vanish there (weak "
              r"phases neglected); d.o.f.\ is usable values minus real parameters. "
              r"Your choice is marked $\star$.",
              r"\begin{xltabular}{\linewidth}{@{}l l l >{\raggedright\arraybackslash}X c c c c@{}}",
              r"\toprule & Contributions & Breaking & Topological diagrams & Parameters & Physical channels & "
              r"Usable values & d.o.f.\\ \midrule\endhead"]
    for row, raw in zip(_comparison_rows(comparison), comparison["rows"]):
        lines.append((r"$\star$" if row["chosen"] else "") + " & " + row["contributions"] + " & " + " & ".join(
            _tex_escape(value) for value in (row["breaking"], row["diagrams"], row["parameters"], row["channels"],
                                             str(raw["usable_values"]))) + " & " + number_tex(row["dof"]) + r"\\")
    lines += [r"\bottomrule", r"\end{xltabular}"]
    lines += [r"\Needspace{10\baselineskip}", r"\subsection*{Numerical inputs}",
              r"For a quantity with several available values every value is listed, and $\star$ marks the one used "
              r"in the calculation; a value more than ten standard errors from zero is given by its central value.",
              ]
    rows = []
    for record in inputs["records"]:
        alternatives = record.get("alternatives", [])
        rows.append(rf"{r'$\star$' if alternatives else ''} & {record['symbol_tex']} & {_value_tex(record)} & "
                    rf"{_source_tex(record)}")
        rows += [rf" & {record['symbol_tex']} & {_value_tex(value)} & {_source_tex(value)}" for value in alternatives]
    block = r"c >{$}l<{$} l >{\raggedright\arraybackslash}X"
    head = r"& \text{Input} & Value & Source"
    if inputs_columns == 2:
        half = (len(rows) + 1) // 2
        left, right = rows[:half], rows[half:] + [" & & & "] * (2 * half - len(rows))
        lines += [rf"\begin{{xltabular}}{{\linewidth}}{{@{{}}{block} @{{\hspace{{6mm}}}} {block}@{{}}}}",
                  rf"\toprule {head} & {head}\\ \midrule\endhead"]
        lines += [rf"{a} & {b}\\" for a, b in zip(left, right)]
    else:
        lines += [rf"\begin{{xltabular}}{{\linewidth}}{{@{{}}{block}@{{}}}}", rf"\toprule {head}\\ \midrule\endhead"]
        lines += [rf"{row}\\" for row in rows]
    lines += [r"\bottomrule", r"\end{xltabular}", _parents_without_lifetime_tex(inputs), "}"]
    return "\n".join(lines) + "\n"


def produce_module11(index, result, selection_view, prepared, *, ask_main: AskMain, output_dir: Path,
                     latexmk: str | None, report_section: Mapping[str, object],
                     render_diagrams: Callable[[Sequence[str]], str], topologies,
                     preselected=None, tensor_tex: Mapping[str, Mapping[str, object]] | None = None,
                     module8_definitions: Mapping[str, object] | None = None,
                     question_parameters: Sequence[Mapping[str, object]] | None = None,
                     structure_tex: str = "") -> dict[str, object]:
    """Ask after Module 10, apply the choice to its superset result, save the map and supply the theory sections.

    ``question_parameters`` asks every scalar structure's inputs in one question (all structures share it);
    ``structure_tex`` names this run's scalar structure above its theory sections.
    """

    output_dir.mkdir(parents=True, exist_ok=True)
    census = prepared["census"]
    selection = selection_question(result, selection_view)
    question = inputs_question(census, list(question_parameters or prepared["parameters"]), selection, preselected)
    choices = ask_main("module11_inputs_required", question, lambda s: validate_inputs(s, question, census))
    inputs = assemble_inputs(prepared["parameters"], choices)
    theory = prepare_theory(index, census, choices)
    question = observable_definitions_question(index, result, theory, inputs, tensor_tex)
    definitions = ask_main("module11_observable_definitions_required", question,
                           lambda s: validate_observable_definitions(s, question))
    prepared.update(choices=choices, inputs=inputs, theory=theory, observable_definitions=definitions)
    module8 = tuple((module8_definitions or {}).get("definitions", ()))
    # One Gram builder for every sealed Module 8 definition: its Gram matrices depend on the waves, not the option.
    grams = GramBuilder(index, theory["catalogue"], theory["records"], definitions=module8)
    comparison = option_comparison(index, census, choices, result, selection_view, topologies, inputs, grams)
    tables = build_amplitude_tables(index, result, census, choices, prepared_theory=theory, tensor_tex=tensor_tex)
    observable_map = build_observable_map(index=index, result=result, selection_view=selection_view,
                                          inputs=inputs, choices=choices, census=census, grams=grams,
                                          prepared_theory=theory, module8_definitions=module8)
    observable_map["branching_bound"] = branching_bound(prepared["retrieval"], observable_map)
    # A value whose observable vanishes in the chosen option stays experimental but is no preferred value.
    excluded_units = excluded_value_notes(result, observable_map)
    map_path = output_dir / "module11_observable_map.json"
    map_path.write_text(json.dumps(observable_map, ensure_ascii=False), encoding="utf-8")
    tables_path = output_dir / "module11_amplitude_tables.json"
    tables_path.write_text(json.dumps(tables, ensure_ascii=False, indent=1), encoding="utf-8")
    comparison_path = output_dir / "module11_option_comparison.json"
    comparison_path.write_text(json.dumps(comparison, ensure_ascii=False, indent=1), encoding="utf-8")
    chosen = next(row for row in comparison["rows"] if row["chosen"])
    panels = chosen["topological_diagram_panel_ids"]
    diagrams_tex = render_diagrams(panels) if panels else ""
    # The structure heading keeps the SU(3) amplitudes section's space, so it never ends a page alone.
    heading = rf"\Needspace{{22\baselineskip}}\section*{{Scalar-meson structure: {structure_tex}}}" if structure_tex else ""

    def render_theory(layout):
        return heading + theory_sections_tex(tables, inputs, observable_map, comparison, diagrams_tex,
                                             layout["theory_font"], layout["inputs_columns"], layout["flavor_columns"])

    def render_report(layout, later_sections, report_dir):
        # The single run report, compiled and laid out once after the last module.
        return write_run_report(
            report_section, report_dir, latexmk,
            theory_header=theory_header_tex(tables, observable_map),
            theory_sections=render_theory(layout),
            observable_definitions=observable_definitions_tex(definitions, layout["definitions_font"]),
            selections=choices.get("experimental_selections"), layout=layout, excluded_units=excluded_units,
            later_sections=later_sections)

    return {
        "observable_map": observable_map,
        "tables": tables,
        "option_comparison": comparison,
        "paths": {"observable_map": str(map_path), "tables_json": str(tables_path),
                  "option_comparison": str(comparison_path)},
        "render_report": render_report,
        "render_theory": render_theory,
    }


__all__ = ["prepare_module11", "produce_module11", "inputs_question", "validate_inputs", "selection_question"]
