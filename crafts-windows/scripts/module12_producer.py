"""Module 12: the least-squares fit, main's analysis of it, and the fit section of the single run report."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Callable, Mapping

import numpy as np

from module10_source_identity import COMPONENT_LATEX
from report_typography import number_tex
from module12_fit import DEFAULT_STARTS, PULL_LARGE, PULL_MEDIUM, SAME_FIT, fit_observable_map

AskMain = Callable[[str, Mapping[str, object], Callable[[Mapping[str, object]], object]], object]
CHI2_PER_DOF_ADVICE = 5.0
CORRELATION_MAX_COLUMNS = 20       # wider matrices do not fit the A4 text width; they stay in the JSON
FLAT_LIST_MAX_TERMS = 24           # longer flat-direction listings stay in the JSON
_ANALYSIS_GUIDANCE = (
    "Explain to the user where chi^2 comes from: use chi2_breakdown and largest_contributions to name the "
    "observable families, parents, channels and measurements that dominate it, and any tension between "
    "measurements of the same channel or with an upper limit. Report the flat directions, the best-fit "
    "uniqueness and how far above it the next minima lie (next_minima_delta_chi2) exactly as given. When suggestions_required is true, give reasonable and feasible next steps "
    "for this mode: the options listed with their parameters and d.o.f. (SU(3) breaking, loops, complex "
    "parameters), and checks of the specific measurements driving chi^2; never propose dropping data without a "
    "source-based reason. Write plain LaTeX prose with mathematics in $...$; no headings or lists.")


# ---------------------------------------------------------------- labels
def _parameter_labels(observable_map, parameter_type) -> list[str]:
    symbols = [p["symbol_tex"] for p in observable_map["parameters"]]
    if parameter_type != "complex":
        return symbols
    return [symbols[0]] + [label for s in symbols[1:] for label in (rf"\operatorname{{Re}}{s}", rf"\operatorname{{Im}}{s}")]


def _measurement(result, observable):
    measurements = {m["measurement_id"]: m for m in result["measurements"]}
    return measurements[observable["measurement_ids"][0]]


def _lhs_tex(result, observable) -> str:
    return _measurement(result, observable)["presentation_ast"]["lhs_tex_token"]["value"]


def _measured_tex(result, observable) -> str:
    value = _measurement(result, observable)["presentation_ast"]["value"]
    return value["reported_literal_token"]["value"]


def _literal_power(tex: str) -> int:
    """The power of ten a reported literal is printed with, so the fit is shown on the same scale."""
    value = re.sub(r"\([^()]*\\mathrm\{CL\}[^()]*\)|\([^()]*CL[^()]*\)", "", tex)   # a confidence level is no scale
    match = re.search(r"\\times\s*10\^\{?\s*(-?\d+)\s*\}?", value)
    return int(match.group(1)) if match else 0


def _nice_ticks(low: float, high: float, count: int = 6) -> list[float]:
    raw = (high - low) / max(count - 1, 1) or abs(high) or 1.0
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= raw)
    start = math.ceil(low / step - 1e-9) * step
    return [round(start + k * step, 10) for k in range(int((high - start) / step + 1e-9) + 1)]


def _power(value: float) -> int:
    magnitude = abs(value)
    return 0 if magnitude == 0 or 1e-2 <= magnitude < 1e3 else math.floor(math.log10(magnitude))


def _significant_tex(x: float) -> str:
    """Three significant digits as LaTeX, never in Python's e-notation."""
    text = f"{x:.3g}"
    if "e" not in text:
        return text
    mantissa, power = text.split("e")
    return rf"{mantissa}\times10^{{{int(power)}}}"


def _with_sigma(value: float, sigma: float | None, exponent: int, unit: str = "",
                resolution: float | None = None) -> str:
    """A value with its error; without one, at the decimals of ``resolution`` (a measured error) when given."""
    if sigma is not None and sigma > 0 and sigma / 10.0 ** exponent >= 1e3:
        exponent = _power(sigma)   # an error far above the value's scale is written in its own scale
    scale = 10.0 ** exponent
    if sigma is None or sigma <= 0:
        if resolution:
            decimals = max(0, 1 - math.floor(math.log10(resolution / scale)))
            body = f"{value / scale:.{decimals}f}"
            body = body[1:] if body.startswith("-") and not body.strip("-0.") else body   # no negative zero
        else:
            body = _significant_tex(value / scale)
    else:
        decimals = max(0, 1 - math.floor(math.log10(sigma / scale)))
        center = f"{value / scale:.{decimals}f}"
        center = center[1:] if center.startswith("-") and not center.strip("-0.") else center   # no negative zero
        body = rf"{center}\pm{sigma / scale:.{decimals}f}"
        body = f"({body})" if exponent else body  # parentheses only around a value with a power of ten
    return (body + (rf"\times10^{{{exponent}}}" if exponent else "") + unit
            + (r"\;(\text{undetermined})" if sigma is None else ""))


def _unit_tex(parameter) -> str:
    d = int(parameter.get("mass_dimension", 0))
    return "" if d == 0 else r"\,\mathrm{GeV}" if d == 1 else rf"\,\mathrm{{GeV}}^{{{d}}}"


def _component_tex(component_id: str) -> str:
    local = str(component_id).removeprefix("component:")
    return COMPONENT_LATEX.get(local, local)


# ---------------------------------------------------------------- main's analysis
def analysis_question(fit, observable_map, result, comparison) -> dict[str, object]:
    labels = _parameter_labels(observable_map, fit["parameter_type"])
    rows = [row for row in fit["observables"] if row["relation"] == "equality"]
    largest = sorted(rows, key=lambda row: -row["chi2"])[:15]
    observables = observable_map["observables"]
    sources = {s["source_id"]: s for s in result["sources"]}
    options = []
    for row in comparison["rows"]:
        n = row["independent_parameters"]
        options.append({"option": row["option"], "chosen": row["chosen"], "complex_parameters": n,
                        "usable_values": row["usable_values"],
                        "dof_real_parameters": row["usable_values"] - n,
                        "dof_complex_parameters": row["usable_values"] - (2 * n - 1)})
    return {
        "schema": "su3-module12-fit-analysis-question",
        "fit": {key: fit[key] for key in ("parameter_type", "complex_parameters", "real_fit_parameters",
                                          "fitted_values", "dof", "chi2", "chi2_per_dof", "p_value", "starts",
                                          "starts_reaching_best", "distinct_minima_count")}
               | {"same_fit_delta_chi2": SAME_FIT,
                  "next_minima_delta_chi2": [round(m - fit["chi2"], 3) for m in fit["distinct_minima"][1:4]],
                  "flat_directions": [{label: round(c, 3) for label, c in zip(labels, vector) if abs(c) > 0.05}
                                      for vector in fit["flat_directions"]]},
        "chi2_breakdown": {
            "observable_family": fit["chi2_breakdown"]["observable_family"],
            "parent": {_component_tex(k): v for k, v in fit["chi2_breakdown"]["parent"].items()},
            "source": {f"{sources[k].get('title', k)} ({sources[k].get('publication_year')})": v
                       for k, v in list(fit["chi2_breakdown"]["source"].items())[:12]},
        },
        "largest_contributions": [
            {"observable_tex": _lhs_tex(result, observables[row["index"]]),
             "measured_tex": _measured_tex(result, observables[row["index"]]),
             "fit": row["fit"], "pull": round(row["pull"], 2), "chi2": round(row["chi2"], 2),
             "sources": [sources[s].get("title") for s in observables[row["index"]]["source_ids"]]}
            for row in largest],
        "limit_violations": [{"observable_tex": _lhs_tex(result, observables[row["index"]]),
                              "limit": row["limit"], "fit": row["fit"]}
                             for row in fit["observables"] if row["relation"] != "equality" and row.get("flag")],
        "options": options,
        "suggestions_required": fit["chi2_per_dof"] > CHI2_PER_DOF_ADVICE,
        "submission_schema": {"chi2_sources": "LaTeX prose: where chi^2 comes from",
                              "suggestions": "LaTeX prose when suggestions_required, otherwise null"},
        "instruction": _ANALYSIS_GUIDANCE,
    }


def validate_analysis(submission, question) -> dict[str, object]:
    if set(submission) != {"chi2_sources", "suggestions"}:
        raise ValueError("submit exactly {'chi2_sources': ..., 'suggestions': ...}")
    sources = submission["chi2_sources"]
    if not isinstance(sources, str) or not sources.strip():
        raise ValueError("chi2_sources must explain where chi^2 comes from")
    suggestions = submission["suggestions"]
    if question["suggestions_required"]:
        if not isinstance(suggestions, str) or not suggestions.strip():
            raise ValueError("chi^2/d.o.f. exceeds 5: give reasonable and feasible suggestions")
    elif suggestions is not None:
        raise ValueError("suggestions are given only when chi^2/d.o.f. exceeds 5; submit null")
    for text in (sources, suggestions or ""):
        if text.count("$") % 2:
            raise ValueError("unbalanced $ in the submitted LaTeX")
    return {"chi2_sources": sources.strip(), "suggestions": suggestions.strip() if suggestions else None}


# ---------------------------------------------------------------- report section
def _histogram_tex(fit) -> str:
    """Starts per final chi^2/d.o.f., set in Times New Roman with explicit text tick labels."""
    values = np.asarray(fit["start_chi2"]) / fit["dof"]
    low, high = float(values.min()), float(values.max())
    logarithmic = high / max(low, 1e-300) > 20
    edges = (np.geomspace(low * 0.999, high * 1.001, 41) if logarithmic
             else np.linspace(low - 1e-9, high + 1e-9 + 1e-9 * abs(high), 41))
    counts, _ = np.histogram(values, bins=edges)
    log_y = counts.max() > 50 * max(1, counts[counts > 0].min())
    coordinates = " ".join(f"({edges[i]:.6g},{max(counts[i], 0.5 if log_y else 0)})" for i in range(len(counts)))
    coordinates += f" ({edges[-1]:.6g},{max(counts[-1], 0.5 if log_y else 0)})"
    if logarithmic:
        ticks = [t for k in range(math.floor(math.log10(low)), math.ceil(math.log10(high)) + 1)
                 for t in (10.0 ** k, 2 * 10.0 ** k, 5 * 10.0 ** k) if low * 0.99 <= t <= high * 1.01]
    else:
        ticks = [t for t in _nice_ticks(low, high) if low <= t <= high] or [round(low, 3)]
    x_labels = ",".join(f"{t:g}" for t in ticks)
    y_ticks = ([10 ** k for k in range(0, math.ceil(math.log10(counts.max())) + 1)] if log_y
               else [int(t) for t in _nice_ticks(0, float(counts.max()), 5)])
    # Explicit y limits: empty bins (0.5 on a log axis) fall below the axis, and the minimum line spans it.
    y_min, y_max = (0.8, 10 ** math.ceil(math.log10(counts.max() * 1.05))) if log_y else (0, 1.05 * max(y_ticks[-1], counts.max()))
    best = fit["chi2_per_dof"]
    # A small margin left of the lowest edge keeps the minimum line off the axis.
    x_min = low / (high / low) ** 0.02 if logarithmic else low - 0.02 * (high - low or 1.0)
    return "\n".join([
        r"\begin{center}\begin{tikzpicture}[font=\FitPlotFont]",
        r"\begin{axis}[width=0.86\linewidth,height=6.2cm,ybar interval,x tick label as interval=false,xmajorgrids=false,"
        + f"enlarge x limits=false,xmin={x_min:.6g},xmax={edges[-1]:.6g},ymin={y_min:g},ymax={y_max:g},"
        + ("xmode=log," if logarithmic else "") + ("ymode=log,log origin=infty," if log_y else "")
        + r"xlabel={χ\textsuperscript{2}/d.o.f. at the end of a start},ylabel={Number of starts},"
        r"label style={font=\FitPlotFont},tick label style={font=\FitPlotFont},"
        r"fill=ReportMuted!35,draw=ReportMuted,axis line style={draw=ReportRule},"
        + f"xtick={{{x_labels}}},xticklabels={{{x_labels}}},"
        + "ytick={" + ",".join(str(t) for t in y_ticks) + "},yticklabels={" + ",".join(str(t) for t in y_ticks) + "},"
        + r"tick align=outside,minor tick num=0]",
        rf"\addplot[fill=ReportMuted!35,draw=ReportMuted] coordinates {{{coordinates}}};",
        rf"\draw[FitLarge,dashed,thick] (axis cs:{best:.6g},{y_min:g}) -- (axis cs:{best:.6g},{y_max:g});",
        r"\end{axis}\end{tikzpicture}\end{center}",
        r"{\FitPlotFont\small Figure. Number of starts ending at each χ\textsuperscript{2}/d.o.f.; "
        rf"the dashed line marks the minimum {best:.3f}.}}\par",
    ])


def _parameter_table(fit, observable_map, columns: int = 1) -> list[str]:
    """The best-fit parameters, in ``columns`` side-by-side blocks of rows."""
    parameters = observable_map["parameters"]
    values, sigma = fit["best_parameters"], fit["parameter_sigma"]
    if fit["parameter_type"] == "complex":
        head, spec = [r"\text{Parameter}", r"\operatorname{Re}", r"\operatorname{Im}"], r">{$}l<{$} >{$}X<{$} >{$}X<{$}"
        rows = [[parameters[0]["symbol_tex"], _with_sigma(values[0], sigma[0], _power(values[0]), _unit_tex(parameters[0])),
                 r"0\;(\text{fixed})"]]
        for k, parameter in enumerate(parameters[1:], start=1):
            re, im = values[2 * k - 1], values[2 * k]
            rows.append([parameter["symbol_tex"], _with_sigma(re, sigma[2 * k - 1], _power(re), _unit_tex(parameter)),
                         _with_sigma(im, sigma[2 * k], _power(im), _unit_tex(parameter))])
    else:
        head, spec = [r"\text{Parameter}", r"\text{Best fit}"], r">{$}l<{$} >{$}X<{$}"
        rows = [[parameter["symbol_tex"], _with_sigma(values[k], sigma[k], _power(values[k]), _unit_tex(parameter))]
                for k, parameter in enumerate(parameters)]
    columns = max(1, min(int(columns), len(rows)))
    height = math.ceil(len(rows) / columns)
    blocks = [rows[i * height:(i + 1) * height] for i in range(columns)]
    lines = [r"{\renewcommand{\arraystretch}{1.35}",
             r"\begin{xltabular}{\linewidth}{@{}" + " ".join([spec] * columns) + "@{}}",
             r"\toprule " + " & ".join(head * columns) + r"\\ \midrule\endhead"]
    for position in range(height):
        cells = [cell for block in blocks for cell in (block[position] if position < len(block) else ["{}"] * len(head))]
        lines.append(" & ".join(cells) + r"\\")
    return lines + [r"\bottomrule", r"\end{xltabular}}"]


def _correlation_tex(fit, observable_map, json_path) -> list[str]:
    labels = _parameter_labels(observable_map, fit["parameter_type"])
    if len(labels) > CORRELATION_MAX_COLUMNS:
        return [rf"The correlation matrix of the {len(labels)} fit parameters is wider than the page; it is saved "
                rf"in full as \texttt{{correlation}} in \path{{{json_path}}}.\par"]
    head = " & ".join(["", *[f"${label}$" for label in labels]])
    rows = []
    for label, row in zip(labels, fit["correlation"]):
        rows.append(" & ".join([f"${label}$", *[r"\ReportEmptyCell" if v is None else number_tex(f"{v:.2f}") for v in row]]) + r"\\")
    return [r"\begin{center}{\scriptsize\setlength{\tabcolsep}{2pt}",
            r"\begin{tabular}{@{}l" + "r" * len(labels) + "@{}}", r"\toprule " + head + r"\\ \midrule",
            *rows, r"\bottomrule", r"\end{tabular}}\end{center}"]


def _flavor_amplitude_tex(observable, observable_map, tables) -> str:
    """The flavor amplitude of a branching fraction's channel (numerator / denominator for a ratio), without CKM."""

    amplitudes = {row["experimental_target_id"]: row["amplitude_tex"] for row in tables.get("target_amplitudes", ())}
    theory, targets = observable["theory"], observable_map["targets"]

    def of(position):
        return amplitudes.get(targets[position]["experimental_target_id"], "")
    if theory["kind"] == "branching_fraction":
        return of(theory["target"])
    if theory["kind"] == "branching_fraction_ratio":
        numerator, denominator = of(theory["numerator_target"]), of(theory["denominator_target"])
        if numerator and denominator:
            return (r"\bigl(" + numerator + r"\bigr)\big/\bigl(" + denominator + r"\bigr)")
    return ""


def _comparison_table(fit, observable_map, result, tables) -> list[str]:
    observables = observable_map["observables"]
    lines = [r"{\renewcommand{\arraystretch}{1.35}",
             r"\begin{xltabular}{\linewidth}{@{}r >{$}l<{$} >{\raggedright\arraybackslash$}X<{$} >{$}l<{$} >{$}l<{$} r@{}}",
             r"\toprule No. & \text{Observable} & \text{Flavor amplitude} & \text{Measured} & \text{Least-}\chi^2\text{ fit} & Pull\\ \midrule\endhead"]
    for number, row in enumerate(fit["observables"], start=1):
        observable = observables[row["index"]]
        color = {"medium": r"\color{FitMedium}", "large": r"\color{FitLarge}"}.get(row.get("flag"), "")
        measured = _measured_tex(result, observable)
        fit_cell = _with_sigma(row["fit"], row["fit_sigma"], _literal_power(measured), resolution=row.get("sigma_plus"))
        if row["relation"] == "equality":
            pull = number_tex(f"{round(row['pull'], 2) + 0.0:+.2f}")   # no negative zero
        else:
            pull = "limit exceeded" if row.get("flag") else "limit respected"
        # An empty cell of the paragraph column would open display math.
        cells = [str(number), _lhs_tex(result, observable),
                 _flavor_amplitude_tex(observable, observable_map, tables) or "{}", measured, fit_cell, pull]
        lines.append(" & ".join(f"{color}{cell}" if color else cell for cell in cells) + r"\\")
    return lines + [r"\bottomrule", r"\end{xltabular}}"]


def _prediction_cell(cell, column) -> str:
    if cell["status"] == "zero_in_chosen_option":
        return "0" if column["key"] == "branching_fraction" else r"\text{--}"
    if cell["status"] == "vanishes_in_chosen_option":
        return "0"
    if cell["value"] is None:
        return r"\text{--}"
    value = abs(cell["value"])
    exponent = math.floor(math.log10(value)) if column["key"] == "branching_fraction" and value > 0 else 0
    return _with_sigma(cell["value"], cell["sigma"], exponent)


def _prediction_tex(fit, json_path) -> list[str]:
    """Every physical channel's predicted branching fraction and angular parameters at the best fit."""
    predictions = fit.get("predictions") or {}
    columns, rows = predictions.get("columns", []), predictions.get("rows", [])
    if not rows:
        return []
    angular = [column for column in columns if column["key"] != "branching_fraction"]
    symbols = ", ".join(f"${column['symbol_tex']}$" for column in angular)
    lines = [*_heading("Predicted values", r"8\baselineskip"),
             r"The best-fit parameters predict every physical channel of the mode: its absolute branching fraction"
             + (rf" and the angular parameters {symbols}" if angular else "")
             + r", in the same definitions as the measured values. An angle of other parameters, such as a phase "
               r"$\operatorname{atan2}$ of two of them, is not repeated. Each error is $\sqrt{g^{\mathsf T}Cg}$ for the "
               r"value's gradient $g$ and the fit covariance $C$; a value along a flat direction is undetermined. A "
               r"channel that vanishes in the chosen option shows $0$; -- marks a value that is not defined there. An "
               r"observable that vanishes in every channel of the chosen option (weak phases neglected) is not listed. The "
               rf"values are also saved as \texttt{{predictions}} in \path{{{json_path}}}.\par",
             r"{\renewcommand{\arraystretch}{1.3}",
             r"\begin{xltabular}{\linewidth}{@{}>{$}l<{$} " + " ".join([r">{$}X<{$}"] * len(columns)) + "@{}}",
             r"\toprule \text{Channel} & " + " & ".join(column["symbol_tex"] for column in columns)
             + r"\\ \midrule\endhead"]
    parent = None
    for row in rows:
        if parent is not None and row["parent_component_id"] != parent:
            lines.append(r"\midrule")
        parent = row["parent_component_id"]
        lines.append(" & ".join([row["channel_tex"], *(_prediction_cell(cell, column)
                                                        for cell, column in zip(row["cells"], columns))]) + r"\\")
    return lines + [r"\bottomrule", r"\end{xltabular}}"]


def _flat_tex(fit, observable_map, json_path) -> str:
    labels = _parameter_labels(observable_map, fit["parameter_type"])
    if not fit["flat_directions"]:
        return r"The data fix every fit parameter: the $\chi^2$ surface has no flat direction at the minimum."
    count = len(fit["flat_directions"])
    terms = [[(c, label) for c, label in zip(vector, labels) if abs(c) > 0.05] for vector in fit["flat_directions"]]
    if sum(map(len, terms)) <= FLAT_LIST_MAX_TERMS:
        along = "; ".join("$" + "".join(f"{'+' if c >= 0 and i else ''}{c:.2f}\\,{label}" for i, (c, label) in enumerate(t)) + "$"
                          for t in terms)
        text = (rf"The $\chi^2$ surface has {count} flat direction{'s' if count > 1 else ''} at the minimum: moving along "
                + along + r" changes no fitted value, so the data do not determine "
                + ("this combination." if count == 1 else "these combinations."))
    else:
        text = (rf"The $\chi^2$ surface has {count} flat directions at the minimum: moving along any combination of "
                rf"them changes no fitted value. A basis of them is saved as \texttt{{flat\_directions}} in \path{{{json_path}}}.")
    determined = [label for label, d in zip(labels, fit["parameter_determined"]) if d]
    undetermined = [label for label, d in zip(labels, fit["parameter_determined"]) if not d]
    names = lambda group: ", ".join(f"${label}$" for label in group)
    if not determined:
        return text + r" Every fit parameter has a component along a flat direction and is undetermined."
    if len(undetermined) <= len(determined):
        return text + rf" Undetermined, with a component along a flat direction: {names(undetermined)}."
    return (text + rf" Only {names(determined)} {'is' if len(determined) == 1 else 'are'} determined; the other "
            rf"{len(undetermined)} parameters have a component along a flat direction and are undetermined.")


def _uniqueness_tex(fit) -> str:
    following = fit["distinct_minima"][1:2]
    gap = rf" The next-lowest minimum lies $\Delta\chi^2={following[0] - fit['chi2']:.2f}$ above." if following else ""
    return (rf"The best fit is unique: starts ending less than $\Delta\chi^2={SAME_FIT:g}$ above the minimum are the "
            r"same fit, as are points related by an exact symmetry of the observables, such as the overall sign"
            + (", or moved along the flat directions" if fit["flat_directions"] else "") + "." + gap)


def _bound_tex(fit, observable_map) -> str:
    """The branching-fraction estimate of every parent and the minima it excludes."""
    bound = fit.get("branching_bound") or {}
    totals = bound.get("totals") or {}
    if not totals:
        return ""
    parts = ", ".join(rf"${_component_tex(parent)}$: ${t['mode']:.3f}+{t['pdg']:.3f}={t['total']:.3f}$"
                      for parent, t in totals.items())
    text = (r"\textbf{Branching-fraction bound}\enspace A solution must keep $\mathcal B(\text{parent}\to\text{this mode})"
            r"+\mathcal B(\text{parent}\to\text{PDG decays outside it})\le1$. The PDG part is the sum of the parent's "
            r"measured two-body decays into stable particles and its semileptonic decays, which no resonant or "
            r"multibody channel reaches, the mode's own channels left out. At the solution, predicted $+$ PDG: "
            + parts + ".")
    excluded = bound.get("excluded_minima") or []
    if excluded:
        one = len(excluded) == 1
        text += (f" {len(excluded)} lower minim{'um' if one else 'a'} exceed{'s' if one else ''} 1 and "
                 f"{'is' if one else 'are'} excluded, the lowest at " + rf"$\chi^2={excluded[0]['chi2']:.2f}$.")
    if not bound.get("admissible", True):
        text += " Every minimum exceeds 1; the lowest is shown."
    return text + r"\par\smallskip"


def _p_value_tex(p: float) -> str:
    if p <= 0:
        return r"p<10^{-300}"
    if p >= 1e-3:
        return f"p={p:.3f}"
    exponent = math.floor(math.log10(p))
    return rf"p={p / 10 ** exponent:.1f}\times10^{{{exponent}}}"


def _heading(title: str, space: str) -> list[str]:
    """A subsection heading kept on one page with the first part of what follows it."""
    return [rf"\Needspace{{{space}}}", rf"\subsection*{{{title}}}"]


def fit_section_tex(fit, analysis, observable_map, result, json_path, font: str = "footnotesize",
                    parameter_columns: int = 1, tables=None) -> str:
    matrix_rows = fit["real_fit_parameters"] if fit["real_fit_parameters"] <= CORRELATION_MAX_COLUMNS else 0
    lines = [r"\Needspace{14\baselineskip}", r"\section*{Least-squares fit of the SU(3) parameters}", rf"{{\{font}",
             r"The SU(3) parameters $p$ minimize the weighted sum $\chi^2(p)=\sum_i w_i\bigl(T_i(p)-y_i\bigr)^2$, "
             rf"$w_i=1/\sigma_i^2$, over the {fit['fitted_values']} preferred measured values $y_i$, where $T_i$ is the "
             r"bound theory expression and $\sigma_i$ combines the quoted uncertainties in quadrature, taking the side "
             r"toward $T_i$ when they are asymmetric; angles are compared modulo $2\pi$. Parameter errors come from the "
             r"weighted $(J^{\mathsf T}WJ)^{-1}$, not rescaled by $\chi^2_{\min}/\mathrm{d.o.f.}$ "
             r"Upper limits stay outside $\chi^2$ and are checked after the fit. "
             rf"{fit['starts']:,} random starts were minimized (Levenberg--Marquardt); {fit['starts_reaching_best']:,} reach the "
             rf"minimum, and the starts end in {fit['distinct_minima_count']:,} distinct minima.\par\smallskip",
             rf"\textbf{{Result}}\enspace $\chi^2_{{\min}}/\mathrm{{d.o.f.}}={fit['chi2']:.2f}/{fit['dof']}={fit['chi2_per_dof']:.2f}$, "
             rf"${_p_value_tex(fit['p_value'])}$ ({fit['real_fit_parameters']} real fit parameters). {_uniqueness_tex(fit)}\par\smallskip",
             _bound_tex(fit, observable_map),
             _flat_tex(fit, observable_map, json_path) + r"\par\smallskip",
             *_heading("Best-fit parameters", r"6\baselineskip"), *_parameter_table(fit, observable_map, parameter_columns),
             *_heading("Correlation matrix", rf"{matrix_rows + 4}\baselineskip"), *_correlation_tex(fit, observable_map, json_path),
             *_heading("Convergence of the starts", "8.5cm"), _histogram_tex(fit),
             *_heading("Measured and fitted values", r"9\baselineskip"),
             rf"Pull $=(T_i-y_i)/\sigma_i$. \textcolor{{FitMedium}}{{Blue}}: ${PULL_MEDIUM:g}\le|\mathrm{{pull}}|<{PULL_LARGE:g}$; "
             rf"\textcolor{{FitLarge}}{{red}}: $|\mathrm{{pull}}|\ge{PULL_LARGE:g}$ or an exceeded upper limit. "
             r"Each branching fraction shows its channel's flavor amplitude from the flavor tables without the CKM factor "
             r"(numerator over denominator for a ratio; terms with different CKM factors keep them).\par",
             *_comparison_table(fit, observable_map, result, tables or {}),
             *_heading(r"Where $\chi^2$ comes from", r"5\baselineskip"), analysis["chi2_sources"] + r"\par"]
    if analysis.get("suggestions"):
        lines += [*_heading("Suggestions", r"5\baselineskip"), analysis["suggestions"] + r"\par"]
    lines += _prediction_tex(fit, json_path)
    return "\n".join(lines + ["}"])


def no_fit_tex(dof: int, values: int, parameters: int) -> str:
    return (r"\section*{Least-squares fit of the SU(3) parameters}"
            rf"No fit: the chosen option has {parameters} real parameters for {values} preferred measured values "
            rf"(d.o.f.\ $={dof}\le0$), so the data cannot determine the parameters.\par")


# ---------------------------------------------------------------- producer
def produce_module12(module11_output, result, *, ask_main: AskMain, output_dir: Path, jobs: int,
                     starts: int = DEFAULT_STARTS) -> dict[str, object]:
    """Fit when d.o.f. > 0 and ask main for the analysis; the fit section joins the run report after the last module."""
    observable_map = module11_output["observable_map"]
    parameter_type = observable_map["choices"]["parameter_type"]
    n = int(observable_map["parameter_count"])
    real = 2 * n - 1 if parameter_type == "complex" else n
    values = sum(1 for o in observable_map["observables"] if o["experimental_value"]["relation"] == "equality")
    output_dir.mkdir(parents=True, exist_ok=True)
    if values - real <= 0:
        return {"status": "no_fit", "dof": values - real, "paths": {},
                "render_section": lambda layout: no_fit_tex(values - real, values, real)}
    fit = fit_observable_map(observable_map, parameter_type, starts=starts, jobs=jobs)
    json_path = output_dir / "module12_fit.json"
    json_path.write_text(json.dumps(fit, ensure_ascii=False), encoding="utf-8")
    question = analysis_question(fit, observable_map, result, module11_output["option_comparison"])
    analysis = ask_main("module12_fit_analysis_required", question, lambda s: validate_analysis(s, question))
    return {"status": "fitted", "fit": fit, "analysis": analysis, "paths": {"fit_json": str(json_path)},
            "render_section": lambda layout: fit_section_tex(fit, analysis, observable_map, result, json_path,
                                                             layout["theory_font"], layout["parameter_columns"],
                                                             module11_output.get("tables"))}


__all__ = ["analysis_question", "fit_section_tex", "produce_module12", "validate_analysis"]
