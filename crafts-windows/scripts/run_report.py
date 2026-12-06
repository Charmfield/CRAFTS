"""The single run report: its writer, its layout settings and main's layout review after the last module.

Module 10 supplies the experimental section, Module 11 its theory sections, and every later module may
contribute one more section. The report is compiled and laid out once, after the last module, so a new
module needs no layout step of its own.
"""

from __future__ import annotations

import os
import _portable_os
from pathlib import Path
import subprocess
import tempfile
from typing import Callable, Mapping, Sequence

from render_module10_report import (DEFAULT_EXPERIMENTAL_TABLE_LAYOUT, module10_section_replacements,
                                    populate_report_template)

AskMain = Callable[[str, Mapping[str, object], Callable[[Mapping[str, object]], object]], object]


# ---------------------------------------------------------------- report layout (main's per-mode choice)
_FONTS = ("scriptsize", "footnotesize", "small", "normalsize")
DEFAULT_REPORT_LAYOUT = {"margin_mm": 12.0, "definitions_font": "normalsize", "theory_font": "footnotesize",
                         "inputs_columns": 1, "flavor_columns": 1, "parameter_columns": 1,
                         "experimental_table": dict(DEFAULT_EXPERIMENTAL_TABLE_LAYOUT)}
_LAYOUT_SCHEMA = {
    "margin_mm": "page margin, 10-25",
    "definitions_font": "type size of the observable definitions: " + ", ".join(_FONTS),
    "theory_font": "type size of the SU(3) and later sections and their tables: " + ", ".join(_FONTS),
    "inputs_columns": "1, or 2 to set the Numerical inputs rows side by side in two halves",
    "flavor_columns": "1, 2 or 3 side-by-side blocks for each flavor amplitude table (short amplitudes)",
    "parameter_columns": "1, 2 or 3 side-by-side blocks for the best-fit parameter table",
    "experimental_table": {"font": "type size of the experimental table: " + ", ".join(_FONTS),
                           "colsep_mm": "space on each side of a column, 0.5-4",
                           "number_mm": "width of the No. column, 4-15",
                           "channel": "\"natural\" (content width) or a relative width 0.3-3",
                           "experimental": "relative width of Experimental values, 0.3-4",
                           "preferred": "relative width of Preferred experimental value, 0.3-4",
                           "math_spacing": "normal, or compact (tighter space around binary operators and relations)",
                           "order": "null, or every listed channel_record_id once, in the display order"},
}


def _number(value, low, high, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= float(value) <= high:
        raise ValueError(f"{field} must be a number in [{low}, {high}]")
    return float(value)


def validate_report_layout(submission, current, channel_ids: Sequence[str]) -> dict[str, object] | None:
    """{'accept': true} keeps the compiled report; {'layout': {...}} merges changed settings and recompiles."""
    if submission == {"accept": True}:
        return None
    if set(submission) != {"layout"} or not isinstance(submission["layout"], Mapping):
        raise ValueError("submit {'accept': true} or {'layout': {changed settings}}")
    change = dict(submission["layout"])
    if set(change) - set(DEFAULT_REPORT_LAYOUT):
        raise ValueError(f"unknown layout settings {sorted(set(change) - set(DEFAULT_REPORT_LAYOUT))}")
    table_change = dict(change.pop("experimental_table", {}) or {})
    if set(table_change) - set(DEFAULT_EXPERIMENTAL_TABLE_LAYOUT):
        raise ValueError(f"unknown table settings {sorted(set(table_change) - set(DEFAULT_EXPERIMENTAL_TABLE_LAYOUT))}")
    layout = {**current, **change, "experimental_table": {**current["experimental_table"], **table_change}}
    table = layout["experimental_table"]
    layout["margin_mm"] = _number(layout["margin_mm"], 10, 25, "margin_mm")
    for field in ("definitions_font", "theory_font"):
        if layout[field] not in _FONTS:
            raise ValueError(f"{field} must be one of {_FONTS}")
    if table["font"] not in _FONTS:
        raise ValueError(f"experimental_table.font must be one of {_FONTS}")
    if table["math_spacing"] not in ("normal", "compact"):
        raise ValueError("experimental_table.math_spacing must be normal or compact")
    if layout["inputs_columns"] not in (1, 2):
        raise ValueError("inputs_columns must be 1 or 2")
    for field in ("flavor_columns", "parameter_columns"):
        if layout[field] not in (1, 2, 3):
            raise ValueError(f"{field} must be 1, 2 or 3")
    if table["order"] is not None and sorted(table["order"]) != sorted(channel_ids):
        raise ValueError("experimental_table.order must list every channel_record_id once")
    table["colsep_mm"] = _number(table["colsep_mm"], 0.5, 4, "experimental_table.colsep_mm")
    table["number_mm"] = _number(table["number_mm"], 4, 15, "experimental_table.number_mm")
    if table["channel"] != "natural":
        table["channel"] = _number(table["channel"], 0.3, 3, "experimental_table.channel")
    table["experimental"] = _number(table["experimental"], 0.3, 4, "experimental_table.experimental")
    table["preferred"] = _number(table["preferred"], 0.3, 4, "experimental_table.preferred")
    return layout


def layout_question(report, layout, draft: int, channels: Sequence[Mapping[str, object]]) -> dict[str, object]:
    return {"schema": "su3-run-report-layout-review", "draft": draft,
            "report_pdf": report["report_pdf"], "pages": report["review_paths"], "layout": layout,
            "layout_schema": _LAYOUT_SCHEMA, "channels": list(channels),
            "instruction": ("Read every page image and make this mode's report elegant to read: keep each value and "
                            "equation on one line where the width allows, leave no line holding a lone short "
                            "fragment, no near-empty page and no large blank block (a table whose rows fill only part "
                            "of the line width is one: use inputs_columns, flavor_columns and parameter_columns). "
                            "Where a tall channel block leaves space at a page bottom, move a short channel from a few "
                            "rows ahead into it with experimental_table.order (channels lists each block's ID and "
                            "rows). Keep type readable and columns balanced. Submit {'layout': {changed settings}} for "
                            "another draft, or {'accept': true} when the pages read well. Layout settings change "
                            "presentation only.")}


def lay_out_run_report(render: Callable[[Mapping[str, object]], dict[str, object]], *, ask_main: AskMain,
                       channels: Sequence[Mapping[str, object]]) -> dict[str, object]:
    """Compile drafts until main accepts the layout; the accepted draft is the delivered report."""

    channel_ids = [str(row["channel_record_id"]) for row in channels]
    layout, draft = {**DEFAULT_REPORT_LAYOUT, "experimental_table": dict(DEFAULT_REPORT_LAYOUT["experimental_table"])}, 1
    while True:
        report = render(layout)
        name = "report_layout_required" + ("" if draft == 1 else f"_draft{draft}")
        changed = ask_main(name, layout_question(report, layout, draft, channels),
                           lambda s, current=layout: validate_report_layout(s, current, channel_ids))
        if changed is None:
            return {**report, "layout": layout}
        layout, draft = changed, draft + 1


# ---------------------------------------------------------------- writer
class RunReportError(RuntimeError):
    """The single run report did not compile; its TeX and log tail remain."""


def _render_report_pages(pdf_path: Path, review_dir: Path) -> list[str]:
    """Render the compiled PDF once using its embedded fonts."""
    import pypdfium2 as pdfium

    review_dir.mkdir(parents=True, exist_ok=True)
    for stale in review_dir.glob("page-*.png"):
        stale.unlink()
    paths = []
    document = pdfium.PdfDocument(pdf_path)
    try:
        for index in range(len(document)):
            page = document[index]
            try:
                bitmap = page.render(scale=120 / 72)
                try:
                    path = review_dir / f"page-{index + 1}.png"
                    bitmap.to_pil().save(path)
                    paths.append(str(path))
                finally:
                    bitmap.close()
            finally:
                page.close()
    finally:
        document.close()
    return paths


def write_run_report(report_section: Mapping[str, object], output_dir: Path, latexmk: str | None, *,
                     theory_header: str = "", theory_sections: str = "", observable_definitions: str = "",
                     selections: Mapping[str, int] | None = None,
                     layout: Mapping[str, object] | None = None,
                     excluded_units: Mapping[str, str] | None = None,
                     later_sections: Sequence[str] = ()) -> dict[str, object]:
    """Module 10's experimental section, Module 11's theory and every later module's section, compiled once."""

    if not latexmk or not Path(latexmk).is_absolute():
        raise RunReportError("the run report needs an absolute latexmk path")
    template = (Path(__file__).resolve().parent.parent / "assets" / "run_report.tex").read_text(encoding="utf-8")
    layout = layout or DEFAULT_REPORT_LAYOUT
    tex = populate_report_template(template, {**module10_section_replacements(report_section, selections,
                                                                              observable_definitions,
                                                                              layout["experimental_table"],
                                                                              excluded_units),
                                              "@@PAGE_MARGIN@@": f"{float(layout['margin_mm']):g}",
                                              "@@THEORY_HEADER@@": theory_header,
                                              "@@THEORY_SECTIONS@@": theory_sections,
                                              "@@LATER_SECTIONS@@": "\n".join(later_sections)})
    output_dir.mkdir(parents=True, exist_ok=True)
    tex_path, pdf_path = output_dir / "run_report.tex", output_dir / "run_report.pdf"
    log_path = output_dir / "run_report.log"
    tex_path.write_text(tex, encoding="utf-8", newline="\n")
    with tempfile.TemporaryDirectory(prefix=".run-report-build-", dir=output_dir.parent) as build:
        completed = subprocess.run([str(latexmk), "-xelatex", "-interaction=nonstopmode", "-halt-on-error",
                                    "-file-line-error", f"-outdir={build}", str(tex_path)],
                                   cwd=build, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                   encoding="utf-8", errors="replace", check=False, timeout=900)
        produced = Path(build) / pdf_path.name
        if completed.returncode != 0 or not produced.is_file():
            tail = "\n".join(completed.stdout.splitlines()[-80:])
            log_path.write_text(tail + "\n", encoding="utf-8")
            raise RunReportError("XeLaTeX failed to compile the run report:\n" + tail)
        log_path.write_text("XeLaTeX compilation completed.\n", encoding="utf-8")
        _portable_os.replace(produced, pdf_path)
    review_paths = _render_report_pages(pdf_path, output_dir / "run_report_review")
    with log_path.open("a", encoding="utf-8") as log:
        log.write(f"PDFium rendered {len(review_paths)} review pages.\n")
    return {"report_tex": str(tex_path), "report_pdf": str(pdf_path), "report_log": str(log_path),
            "review_paths": review_paths}


__all__ = ["DEFAULT_REPORT_LAYOUT", "RunReportError", "lay_out_run_report", "layout_question",
           "validate_report_layout", "write_run_report"]
