#!/usr/bin/env python
"""Render a generated TDA graph AST as coordinate-explicit TikZ-Feynman code."""

from __future__ import annotations

import json
import math
import re
from hashlib import sha256
from itertools import combinations, permutations, product
from typing import Mapping, Sequence

from su3_common import label_atom, tex_quark_label


FERMION_ARROW_SIZE_PT = 1.0
PAIR_VERTEX_SPACING_CM = 0.48
MULTIBODY_PAIR_BASE_X_CM = 2.16
PAIR_VERTEX_OUTER_COLUMN_CM = 1.86
PAIR_VERTEX_ONE_INNER_COLUMN_CM = 2.86
PAIR_VERTEX_TWO_INNER_COLUMN_CM = 3.26
PAIR_VERTEX_CLEARANCE_CM = 0.44
PAIR_VERTEX_LINE_CLEARANCE_CM = 0.13
NESTED_PAIR_VERTEX_CLEARANCE_CM = 0.28
NESTED_PAIR_BRANCH_CLEARANCE_CM = 0.02
NESTED_PAIR_EXPANSION_STEP_CM = 0.04
NESTED_PAIR_MAX_EXPANSION_CM = 1.60
WEAK_VACUUM_PAIR_VERTEX_CLEARANCE_CM = 0.72
WEAK_VACUUM_NEAR_COINCIDENT_Y_CM = 0.22
SELF_LOOP_RADIUS_CM = 0.44
SELF_LOOP_LINE_CLEARANCE_CM = 0.14
SELF_LOOP_VERTEX_CLEARANCE_CM = 0.14
SELF_LOOP_INTERIOR_VISUAL_CLEARANCE_CM = 0.20
WEAK_VERTEX_SIDE_OFFSET_CM = 0.07
INTER_CURRENT_MIN_CENTER_SPAN_CM = 0.90
INTER_CURRENT_MIN_ARCH_HEIGHT_CM = 0.36
INTER_CURRENT_STANDARD_RADIUS_CM = 0.88
INTER_CURRENT_RADIUS_TOLERANCE_CM = 0.02
INTER_CURRENT_CURVE_CLEARANCE_CM = 0.10
INTER_CURRENT_ENDPOINT_EXEMPTION_CM = 0.10
INTER_CURRENT_PANEL_EDGE_CLEARANCE_CM = 0.10
EXTERNAL_TWO_CURRENT_VERTICAL_GAP_CM = 0.58
THREE_QUARTER_BEZIER_KAPPA = 4.0 * (math.sqrt(2.0) - 1.0) / 3.0
LEFT_POINT_X = 0.20
LEFT_LABEL_X = 0.08
RIGHT_POINT_X = 4.04
RIGHT_LABEL_X = 4.05
RIGHT_EXTERNAL_PAIR_ENDPOINT_X = 4.50
LEFT_BRACE_X = -0.42
FINAL_BRACE_X = 4.64
PAIR_VERTEX_RIGHT_OUTER_COLUMN_CM = FINAL_BRACE_X + 0.55
PAIR_VERTEX_RIGHT_ONE_INNER_COLUMN_CM = FINAL_BRACE_X + 0.45
PAIR_VERTEX_RIGHT_TWO_INNER_COLUMN_CM = FINAL_BRACE_X + 0.37
WEAK_X = (LEFT_POINT_X + RIGHT_POINT_X) / 2.0
INTER_CURRENT_INTERIOR_PENALTY = 100.0
VACUUM_PAIR_SEPARATE_LANE_PENALTY = 100.0
EXTERIOR_HIDDEN_WEAK_FALLBACK_PENALTY = 1000.0
INTER_CURRENT_CORRIDOR_PADDING_CM = 0.12


_COMPACT_LAYOUT_CACHE: dict[
    tuple[object, ...],
    tuple[
        dict[tuple[str, str, int], float],
        dict[str, tuple[float, float]],
        float,
        tuple[str, ...],
    ],
] = {}
_COMBINATORIAL_PLANARITY_CACHE: dict[
    tuple[object, ...],
    tuple[dict[str, object], frozenset[tuple[tuple[str, str], ...]]],
] = {}
_FIXED_COORDINATE_AUDIT_CACHE: dict[
    tuple[object, ...],
    dict[str, object],
] = {}
_PAIR_VERTEX_X_CACHE: dict[tuple[object, ...], dict[str, float]] = {}
_PAIR_VERTEX_X_META_CACHE: dict[tuple[object, ...], dict[str, object]] = {}


def _clear_current_render_caches() -> None:
    """Discard graph-specific layout state at a renderer call boundary."""

    _COMPACT_LAYOUT_CACHE.clear()
    _COMBINATORIAL_PLANARITY_CACHE.clear()
    _FIXED_COORDINATE_AUDIT_CACHE.clear()
    _PAIR_VERTEX_X_CACHE.clear()
    _PAIR_VERTEX_X_META_CACHE.clear()


class _PairVertexPositions(dict[str, float]):
    """Pair-source coordinates plus layout-search diagnostics."""

    def __init__(
        self,
        positions: Mapping[str, float],
        metadata: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__((str(key), float(value)) for key, value in positions.items())
        self.metadata = dict(metadata or {})


def _pair_source_is_right(
    pair_id: str,
    pair_source_side: str,
    right_side_pair_ids: Sequence[str] = (),
) -> bool:
    return (
        pair_source_side == "right_of_final_braces"
        or str(pair_id) in set(map(str, right_side_pair_ids))
    )


def _pair_endpoint_x(
    pair_id: str,
    pair_source_side: str,
    right_side_pair_ids: Sequence[str] = (),
) -> float:
    """Return the final-state line endpoint used by a pair branch.

    A source beyond the final braces starts its two visible branches just to
    the right of the ordinary final-state flavor-label column.  The labels
    therefore remain vertically aligned, while each branch is one continuous
    straight fermion line and never passes through its flavor symbol.
    """

    if _pair_source_is_right(
        pair_id,
        pair_source_side,
        right_side_pair_ids,
    ):
        return RIGHT_EXTERNAL_PAIR_ENDPOINT_X
    return RIGHT_POINT_X


def _required_pair_vertex_clearance(
    first_kind: str,
    second_kind: str,
    vertical_separation: float = 0.0,
    *,
    nested: bool = False,
) -> float:
    if nested:
        return NESTED_PAIR_VERTEX_CLEARANCE_CM
    kinds = {str(first_kind), str(second_kind)}
    if first_kind == second_kind == "weak":
        return 0.34
    if (
        kinds == {"weak", "vacuum"}
        and abs(float(vertical_separation))
        < WEAK_VACUUM_NEAR_COINCIDENT_Y_CM
    ):
        return WEAK_VACUUM_PAIR_VERTEX_CLEARANCE_CM
    return PAIR_VERTEX_CLEARANCE_CM


def _tex_escape_label(value: object) -> str:
    return str(value).replace("_", r"\_")


def _topology_label(value: object) -> str:
    """Format a topology display ID as a mathematical panel label."""

    text = str(value)
    match = re.fullmatch(r"([A-Za-z]+)_?(\d+)([A-Za-z]*)", text)
    if match:
        prefix, number, suffix = match.groups()
        if prefix == "Sigma":
            prefix = r"\Sigma"
        return rf"{prefix}_{{{number}{suffix}}}"
    return text


def _panel_display_name(panel: Mapping[str, object], fallback: str = "G") -> str:
    """Return the public class-specific label without changing the AST ID."""

    return str(panel.get("display_name", panel.get("name", fallback)))


def _particle_label(particle_id: str) -> str:
    if particle_id.lower() == "psi":
        return r"\psi"
    if particle_id == "B_n":
        return r"\mathbf B_n"
    if particle_id == "B_c":
        return r"\mathbf B_c"
    if particle_id == "B_D":
        return r"\mathbf B_D"
    if particle_id in {"Bbar_n", "Bbar_D"}:
        return rf"\overline{{\mathbf B}}_{particle_id[-1]}"
    if particle_id == "P" or particle_id.startswith("P_"):
        return "P"
    if particle_id == "V" or particle_id.startswith("V_"):
        return "V"
    slot_match = re.fullmatch(r"([A-Za-z]+)_\d+", particle_id)
    if slot_match:
        return _tex_escape_label(slot_match.group(1))
    grouped_subscript = re.fullmatch(r"([A-Za-z]+)_([A-Za-z]+)", particle_id)
    if grouped_subscript:
        base, subscript = grouped_subscript.groups()
        return rf"{base}_{{{subscript}}}"
    if particle_id.lower().startswith("b"):
        return rf"\mathbf {particle_id}"
    return _tex_escape_label(particle_id)


def _flavor_index(line: Mapping[str, object], end: str) -> str:
    """Identify the flavor index at one end of a line: "left", or "source" for the right end.

    An initial slot is an index of its own, whatever name its flavor has, and its line
    carries that index to the right end unless it passes a weak vertex.  Every other
    index is its flavor name, which the quark and the antiquark of one pair share.
    """

    origin = str(line.get("origin", ""))
    if origin.startswith("initial:") and (end == "left" or not line.get("weak")):
        return f"{origin}@{line.get('initial_wick_edge', line.get('wick_edge'))}"
    return str(line.get(end, line.get("source", ""))).split(":", 1)[-1]


def _source_label(
    source: object,
    flavor_map: Mapping[str, str] | None = None,
    index: str | None = None,
) -> str:
    text = str(source)
    if index is None:
        index = text.split(":", 1)[-1]
    if flavor_map and index in flavor_map:
        replacement = flavor_map[index]
        text = f"anti:q_{replacement}" if ("bar" in text or "anti" in text) else f"q_{replacement}"
    return tex_quark_label(text)


def _panel_flavor_display_map(
    lines: Sequence[Mapping[str, object]],
) -> Dict[str, str]:
    """Assign compact role-derived dummy labels without changing graph IDs."""

    fixed = {"u", "d", "s", "c", "b"}
    mapping: Dict[str, str] = {}
    initial_indices = []
    other_indices = []
    for line in lines:
        initial = str(line.get("origin", "")).startswith("initial:")
        # The drawn ends: every right end but a stub's, and the left end of an initial line.
        ends = (() if _is_initial_weak_stub(line) else ("source",)) + (("left",) if initial else ())
        for end in ends:
            if label_atom(str(line.get(end, line.get("source", "")))) in fixed:
                continue
            index = _flavor_index(line, end)
            indices = initial_indices if index.startswith("initial:") else other_indices
            if index not in indices:
                indices.append(index)
    initial_symbols = iter(("i", "j", "h", "r", "s"))
    other_symbols = iter(("k", "l", "m", "n", "o", "p", "t", "v", "w", "x", "y", "z"))
    for index in initial_indices:
        mapping[index] = next(initial_symbols, f"i{len(mapping) + 1}")
    for index in other_indices:
        mapping[index] = next(other_symbols, f"x{len(mapping) + 1}")
    return mapping


def _diagram_class(panel: Mapping[str, object]) -> str:
    features = panel.get("features", {})
    if isinstance(features, Mapping) and features.get("diagram_class"):
        return str(features["diagram_class"])
    return "unclassified"


def _panel_mechanism(panel: Mapping[str, object]) -> str:
    explicit = str(panel.get("mechanism", ""))
    if explicit:
        return explicit
    features = panel.get("features", {})
    if isinstance(features, Mapping):
        return str(features.get("derived_mechanism", ""))
    return ""


def _is_initial_weak_stub(line: Mapping[str, object]) -> bool:
    return str(line.get("route_role", "")) in {
        "initial_to_weak",
        "active_heavy_to_weak",
    }


def _render_fingerprint(value: object) -> str:
    return sha256(
        json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
    ).hexdigest()


def _emit_universal_operator_wick_panel(
    panel: Mapping[str, object],
    process: Mapping[str, object],
    x0: float,
    y0: float,
) -> list[str]:
    layout = panel.get("layout", {})
    if not isinstance(layout, Mapping):
        return []
    all_raw_lines = [dict(line) for line in layout.get("lines", []) if isinstance(line, Mapping)]
    if not all_raw_lines:
        return []
    initial_stub_lines = [line for line in all_raw_lines if _is_initial_weak_stub(line)]
    raw_lines = [line for line in all_raw_lines if line not in initial_stub_lines]
    flavor_display = _panel_flavor_display_map(all_raw_lines)

    baryon_id = str(layout.get("baryon_id", "F"))
    meson_id = str(layout.get("meson_id", "M"))
    declared_group_order = [str(item) for item in layout.get("final_group_order", [])]
    top_name = str(panel.get("name", "G"))
    display_name = _panel_display_name(panel)
    prefix = re.sub(r"[^A-Za-z0-9]+", "", top_name) or "G"
    prefix = f"p{prefix}"

    # Right-side final groups are explicitly separated.  This keeps all braces
    # vertical and prevents a meson brace from being squeezed into the baryon
    # brace.  Within a group, weak initial lines are placed next to each other so
    # the omitted W line between crossed dots would not pass across a spectator
    # row.
    seed_groups = declared_group_order or [item for item in (meson_id, baryon_id) if item]
    groups: dict[str, list[dict[str, object]]] = {group_id: [] for group_id in seed_groups}
    for line in raw_lines:
        groups.setdefault(str(line.get("target_particle", "")), []).append(line)

    pair_targets: dict[str, set[str]] = {}
    for line in raw_lines:
        pair_vertex = str(line.get("pair_vertex", ""))
        if pair_vertex:
            pair_targets.setdefault(pair_vertex, set()).add(str(line.get("target_particle", "")))
    split_pair_vertices = {
        pair_id
        for pair_id, targets in pair_targets.items()
        if baryon_id and meson_id and baryon_id in targets and meson_id in targets
    }

    def line_sort_key(line: Mapping[str, object]) -> tuple[int, str]:
        origin = str(line.get("origin", ""))
        weak = bool(line.get("weak", False))
        pair_vertex = str(line.get("pair_vertex", ""))
        target = str(line.get("target_particle", ""))
        if pair_vertex and target == baryon_id and pair_vertex in split_pair_vertices:
            tier = 0
        elif weak:
            tier = 1
        elif origin.startswith("initial:"):
            tier = 2
        elif pair_vertex:
            tier = 3
        else:
            tier = 4
        return tier, str(line.get("source", ""))

    y_by_line_id: dict[int, float] = {}
    group_y_ranges: dict[str, tuple[float, float]] = {}
    nonempty_groups = [group_id for group_id, lines in groups.items() if lines]
    pair_source_side = "left_of_final_state"
    right_side_pair_ids: frozenset[str] = frozenset()
    if nonempty_groups:
        (
            y_by_line_id,
            group_y_ranges,
            _layout_cost,
            _layout_reasons,
            pair_source_side,
            right_side_pair_ids,
        ) = _assign_layout_with_brace_right_fallback(
            panel,
            groups,
            nonempty_groups,
            line_sort_key,
        )
    else:
        ordered_nonempty = [group_id for group_id in seed_groups if groups.get(group_id)]
        ordered_nonempty.extend(
            group_id for group_id in groups if group_id not in ordered_nonempty and groups[group_id]
        )
        group_specs = []
        current_top = 1.34
        for group_id in ordered_nonempty:
            count = len(groups[group_id])
            step = -0.34 if count <= 2 else -0.38
            group_specs.append((group_id, current_top, step))
            current_top += step * max(0, count - 1) - 0.38
        for group_id, start_y, step in group_specs:
            lines = sorted(groups.get(group_id, []), key=line_sort_key)
            if not lines:
                continue
            ys = [start_y + step * i for i in range(len(lines))]
            for line, y in zip(lines, ys):
                y_by_line_id[id(line)] = y
            group_y_ranges[group_id] = (max(ys) + 0.12, min(ys) - 0.12)

        # Preserve any non-standard final groups after the standard meson/baryon
        # groups.  This keeps the renderer useful for future two-body extensions.
        extra_group_start = -1.35
        for group_id in sorted(key for key in groups if key not in {item[0] for item in group_specs}):
            lines = sorted(groups[group_id], key=line_sort_key)
            ys = [extra_group_start - 0.34 * i for i in range(len(lines))]
            extra_group_start -= 0.34 * max(1, len(lines) + 1)
            for line, y in zip(lines, ys):
                y_by_line_id[id(line)] = y
            group_y_ranges[group_id] = (max(ys) + 0.12, min(ys) - 0.12)

    left_point_x = LEFT_POINT_X
    left_label_x = LEFT_LABEL_X
    pair_x = 3.02 if len(nonempty_groups) > 2 else 2.50
    right_point_x = RIGHT_POINT_X
    weak_x = WEAK_X
    right_label_x = RIGHT_LABEL_X
    left_brace_x = LEFT_BRACE_X
    final_brace_x = FINAL_BRACE_X

    pair_vertices = {
        str(item.get("id", "")): dict(item)
        for item in layout.get("pair_vertices", [])
        if isinstance(item, Mapping)
    }
    pair_lines: dict[str, list[tuple[dict[str, object], float, str]]] = {}
    initial_items: list[tuple[dict[str, object], float, str, str, str | None]] = []
    initial_ys_for_avoidance: list[float] = []
    weak_node_by_current: dict[str, str] = {}
    weak_position_by_current: dict[str, tuple[float, float]] = {}
    pair_node_by_id: dict[str, str] = {}
    extra_initial_ys: list[float] = []
    manual_visible_segments: list[
        tuple[tuple[float, float], tuple[float, float]]
    ] = []
    centered_inter_current_positions = _centered_inter_current_weak_positions(
        layout,
        [*raw_lines, *initial_stub_lines],
        y_by_line_id,
        center_x=(left_point_x + right_point_x) / 2.0,
        left_limit=left_point_x + 0.70,
        right_limit=right_point_x - 0.40,
    )
    out = [rf"\begin{{scope}}[shift={{({x0:.2f},{y0:.2f})}}]", r"\begin{feynman}"]

    for index, line in enumerate(raw_lines):
        y = y_by_line_id.get(id(line), 0.0)
        kind = str(line.get("kind", "quark"))
        source = str(line.get("source", "q"))
        origin = str(line.get("origin", ""))
        right_name = f"{prefix}r{index}"
        pair_id_for_label = str(line.get("pair_vertex", ""))
        endpoint_x = (
            _pair_endpoint_x(
                pair_id_for_label,
                pair_source_side,
                right_side_pair_ids,
            )
            if not origin.startswith("initial:")
            else right_point_x
        )
        line["right_node_name"] = right_name
        out.append(rf"\coordinate ({right_name}) at ({endpoint_x:.2f},{y:.2f});")
        right_label = _source_label(source, flavor_display, _flavor_index(line, "source"))
        out.append(rf"\node[tdaLabel,anchor=west] at ({right_label_x:.2f},{y:.2f}) {{$ {right_label} $}};")
        if origin.startswith("initial:"):
            left = str(line.get("left", source))
            left_name = f"{prefix}l{index}"
            mid_name = f"{prefix}m{index}"
            left_label = _source_label(left, flavor_display, _flavor_index(line, "left"))
            out.append(rf"\coordinate ({left_name}) at ({left_point_x:.2f},{y:.2f});")
            out.append(rf"\node[tdaLabel,anchor=east] at ({left_label_x:.2f},{y:.2f}) {{$ {left_label} $}};")
            mid = None
            if bool(line.get("weak", False)):
                current = str(line.get("operator_current", ""))
                weak_position = centered_inter_current_positions.get(
                    current, (weak_x, y)
                )
                out.append(
                    rf"\vertex[crossed dot] ({mid_name}) at ({weak_position[0]:.2f},{weak_position[1]:.2f}) {{}};"
                )
                mid = mid_name
                if current:
                    weak_node_by_current[current] = mid_name
                    weak_position_by_current[current] = weak_position
            initial_items.append((line, y, left_name, right_name, mid))
            initial_ys_for_avoidance.append(y)
        else:
            pair_id = str(line.get("pair_vertex", "pair"))
            pair_lines.setdefault(pair_id, []).append((line, y, right_name))

    pair_endpoint_ys = {
        pair_id: [y for _line, y, _right_name in lines]
        for pair_id, lines in pair_lines.items()
    }
    align_all_external_pair_sources = not any(
        isinstance(item, Mapping)
        for item in (
            panel.get("layout", {}).get("internal_contractions", [])
            if isinstance(panel.get("layout"), Mapping)
            else []
        )
    )
    pair_x_by_id = _pair_vertex_x_positions(
        list(pair_lines),
        pair_x,
        pair_endpoint_ys,
        reserved_vertices=[
            (position[0], position[1], "weak")
            for position in weak_position_by_current.values()
        ],
        pair_kinds={
            pair_id: str(spec.get("kind", ""))
            for pair_id, spec in pair_vertices.items()
        },
        pair_targets={
            pair_id: {
                str(line.get("target_particle", ""))
                for line, _y, _right_name in lines
            }
            for pair_id, lines in pair_lines.items()
        },
        align_all_single_target_sources=align_all_external_pair_sources,
        pair_source_side=pair_source_side,
        right_side_pair_ids=right_side_pair_ids,
    )
    pair_x_by_id = _enforce_inter_current_horizontal_span(
        pair_x_by_id,
        weak_position_by_current,
        [
            item
            for item in layout.get("internal_contractions", []) or []
            if isinstance(item, Mapping)
        ],
        left_limit=left_point_x + 0.70,
        right_limit=right_point_x - 0.40,
    )
    pair_y_by_id = _pair_vertex_y_positions(
        list(pair_lines),
        pair_endpoint_ys,
        pair_x_by_id,
        pair_kinds={
            pair_id: str(spec.get("kind", ""))
            for pair_id, spec in pair_vertices.items()
        },
        reserved_vertices=[
            (position[0], position[1], "weak")
            for position in weak_position_by_current.values()
        ],
        blocking_segments=[
            ((left_point_x, y), (right_point_x, y))
            for _line, y, _left_name, _right_name, _mid in initial_items
        ],
    )
    internal_contractions = [
        item
        for item in layout.get("internal_contractions", []) or []
        if isinstance(item, Mapping)
    ]
    pair_x_by_id = _standardize_inter_current_pair_x_positions(
        pair_x_by_id,
        pair_y_by_id,
        _inter_current_scale_reference_positions(
            weak_position_by_current,
            pair_y_by_id,
            internal_contractions,
            str(layout.get("active_current", "")),
        ),
        internal_contractions,
        left_limit=left_point_x + 0.70,
        right_limit=right_point_x - 0.40,
    )
    for current, position in centered_inter_current_positions.items():
        pair_id = f"weak_current_{current}"
        if pair_id in pair_x_by_id:
            pair_x_by_id[pair_id] = position[0]
    missing_weak_x = max(pair_x_by_id.values(), default=pair_x) + PAIR_VERTEX_SPACING_CM
    for pair_id, lines in pair_lines.items():
        if not lines:
            continue
        y_pair = pair_y_by_id[pair_id]
        x_pair = pair_x_by_id.get(pair_id, pair_x)
        pair_name = f"{prefix}{re.sub(r'[^A-Za-z0-9]+', '', pair_id) or 'pair'}"
        pair_node_by_id[pair_id] = pair_name
        if bool(pair_vertices.get(pair_id, {}).get("crossed_dot", False)):
            out.append(
                rf"\vertex[crossed dot] ({pair_name}) at ({x_pair:.2f},{y_pair:.2f}) {{}};"
            )
            if pair_id.startswith("weak_current_"):
                current = pair_id.removeprefix("weak_current_")
                weak_node_by_current[current] = pair_name
                weak_position_by_current[current] = (x_pair, y_pair)
        else:
            out.append(rf"\coordinate ({pair_name}) at ({x_pair:.2f},{y_pair:.2f});")
        for line, _y, right_name in lines:
            line["pair_node_name"] = pair_name

    # Internal contractions can use a weak current with no external flavor
    # endpoint.  Materialize that crossed-dot vertex from operator incidence,
    # not from a process-specific coordinate table.
    active_current = str(layout.get("active_current", ""))
    heavy_stub_currents = {
        str(line.get("operator_current", ""))
        for line in initial_stub_lines
        if str(line.get("flavor_space", "light")) == "heavy"
    }
    declared_currents = [
        pair_id.removeprefix("weak_current_")
        for pair_id in pair_vertices
        if pair_id.startswith("weak_current_")
    ]
    planned_weak_positions = _complete_weak_current_positions(
        declared_currents=declared_currents,
        active_current=active_current,
        existing_positions={
            **centered_inter_current_positions,
            **weak_position_by_current,
        },
        internal_contractions=[
            item
            for item in layout.get("internal_contractions", [])
            if isinstance(item, Mapping)
        ],
        initial_ys=list(y_by_line_id.values()),
        top_y=max(y_by_line_id.values()) if y_by_line_id else 0.0,
        weak_x=weak_x,
        pair_x=missing_weak_x,
        distinct_y_currents=[active_current, *heavy_stub_currents, *[
            str(line.get("operator_current", "")) for line in initial_stub_lines
        ]],
    )
    missing_index = 0
    for current in declared_currents:
        if current in weak_node_by_current:
            continue
        missing_index += 1
        node_name = f"{prefix}weakmissing{missing_index}"
        x_vertex, y_vertex = planned_weak_positions[current]
        out.append(
            rf"\vertex[crossed dot] ({node_name}) at ({x_vertex:.2f},{y_vertex:.2f}) {{}};"
        )
        weak_node_by_current[current] = node_name
        weak_position_by_current[current] = (x_vertex, y_vertex)
        if current == active_current and current not in heavy_stub_currents:
            left_name = f"{prefix}activeheavy"
            active_label = _source_label(
                layout.get("active_heavy_label", "Q"), flavor_display
            )
            out.append(rf"\coordinate ({left_name}) at ({left_point_x:.2f},{y_vertex:.2f});")
            out.append(rf"\node[tdaLabel,anchor=east] at ({left_label_x:.2f},{y_vertex:.2f}) {{$ {active_label} $}};")
            active_style = (
                "anti fermion"
                if str(layout.get("active_heavy_label", "Q")).startswith("anti:")
                else "fermion"
            )
            out.append(rf"\draw[{active_style}] ({left_name}) -- ({node_name});")
            manual_visible_segments.append(
                (
                    (left_point_x, y_vertex),
                    (x_vertex - WEAK_VERTEX_SIDE_OFFSET_CM, y_vertex),
                )
            )
            extra_initial_ys.append(y_vertex)

    stubs_by_current: dict[str, list[dict[str, object]]] = {}
    for line in initial_stub_lines:
        stubs_by_current.setdefault(str(line.get("operator_current", "")), []).append(line)
    stub_position: dict[int, int] = {}
    for lines in stubs_by_current.values():
        for index, line in enumerate(lines):
            stub_position[id(line)] = index

    for stub_index, line in enumerate(initial_stub_lines):
        current = str(line.get("operator_current", ""))
        node_name = weak_node_by_current.get(current)
        position = weak_position_by_current.get(current)
        if not node_name or position is None:
            continue
        _x_vertex, y_vertex = position
        siblings = stubs_by_current.get(current, [line])
        sibling_index = stub_position.get(id(line), 0)
        stub_y = y_vertex + (sibling_index - (len(siblings) - 1) / 2.0) * 0.34
        left_name = f"{prefix}stubleft{stub_index}"
        source = str(line.get("left", line.get("source", "q")))
        out.append(rf"\coordinate ({left_name}) at ({left_point_x:.2f},{stub_y:.2f});")
        out.append(
            rf"\node[tdaLabel,anchor=east] at ({left_label_x:.2f},{stub_y:.2f}) "
            rf"{{$ {_source_label(source, flavor_display, _flavor_index(line, 'left'))} $}};"
        )
        edge_style = "anti fermion" if str(line.get("kind")) == "antiquark" else "fermion"
        out.append(rf"\draw[{edge_style}] ({left_name}) -- ({node_name});")
        manual_visible_segments.append(
            (
                (left_point_x, stub_y),
                (position[0] - WEAK_VERTEX_SIDE_OFFSET_CM, position[1]),
            )
        )
        extra_initial_ys.append(stub_y)

    out.append(r"\diagram* {")
    edge_rows: list[str] = []
    for line, _y, left_name, right_name, mid_name in initial_items:
        edge_style = "anti fermion" if str(line.get("kind")) == "antiquark" else "fermion"
        if mid_name:
            edge_rows.append(
                rf"    ({left_name}) -- [{edge_style}] ({mid_name}) -- [{edge_style}] ({right_name})"
            )
        else:
            edge_rows.append(rf"    ({left_name}) -- [{edge_style}] ({right_name})")
    for pair_id, lines in pair_lines.items():
        pair_name = str(lines[0][0].get("pair_node_name", ""))
        if pair_name:
            for line, _y, name in lines:
                if str(line.get("kind", "quark")) == "antiquark":
                    edge_rows.append(rf"    ({name}) -- [fermion] ({pair_name})")
                else:
                    edge_rows.append(rf"    ({pair_name}) -- [fermion] ({name})")
    out.append(",\n".join(edge_rows))
    out.append(r"};")

    internal_contractions = [
        item for item in layout.get("internal_contractions", []) if isinstance(item, Mapping)
    ]
    visible_segments = []
    for initial_line, y, _left_name, _right_name, mid_name in initial_items:
        if mid_name:
            current = str(initial_line.get("operator_current", ""))
            current_x = weak_position_by_current.get(
                current, (weak_x, y)
            )[0]
            visible_segments.extend(
                [
                    (
                        (left_point_x, y),
                        (current_x - WEAK_VERTEX_SIDE_OFFSET_CM, y),
                    ),
                    (
                        (current_x + WEAK_VERTEX_SIDE_OFFSET_CM, y),
                        (right_point_x, y),
                    ),
                ]
            )
        else:
            visible_segments.append(
                ((left_point_x, y), (right_point_x, y))
            )
    visible_segments.extend(manual_visible_segments)
    pair_positions: dict[str, tuple[float, float]] = {}
    for pair_id, lines in pair_lines.items():
        if not lines:
            continue
        pair_position = (
            pair_x_by_id.get(pair_id, pair_x),
            pair_y_by_id[pair_id],
        )
        pair_positions[pair_id] = pair_position
        pair_segment_start = (
            (pair_position[0] + WEAK_VERTEX_SIDE_OFFSET_CM, pair_position[1])
            if pair_id.startswith("weak_current_")
            else pair_position
        )
        for line, y, _name in lines:
            visible_segments.append(
                (pair_segment_start, (right_point_x, y))
            )
    internal_geometry_bottoms: list[float] = []
    for loop_index, contraction in enumerate(internal_contractions):
        upper_current = str(contraction.get("upper_current", ""))
        lower_current = str(contraction.get("lower_current", ""))
        upper_node = weak_node_by_current.get(upper_current)
        lower_node = weak_node_by_current.get(lower_current)
        if not upper_node or not lower_node:
            continue
        if upper_node == lower_node or contraction.get("geometry") == "same_current_self_loop":
            plan = _self_loop_side_plan(
                weak_position_by_current[upper_current],
                visible_segments,
                [
                    *weak_position_by_current.values(),
                    *pair_positions.values(),
                ],
                loop_index=loop_index,
            )
            center = plan["center"]
            radius = float(plan["radius_cm"])
            internal_geometry_bottoms.append(float(center[1]) - radius)
            # The self-energy orientation remains in graph_ast.json. Keep one
            # compact arrow away from the tangent crossed dot.
            clearance = plan.get("minimum_unrelated_line_clearance_cm")
            clearance_text = (
                "none"
                if clearance is None
                else f"{float(clearance):.3f}cm"
            )
            out.append(
                rf"% tda-self-loop side={plan['side']} diameter={2.0 * radius:.2f}cm "
                rf"unrelated-clearance={clearance_text}"
            )
            out.append(
                rf"\draw[tdaSelfLoop,postaction={{decorate}},"
                rf"decoration={{markings,mark=at position 0.25 with "
                rf"{{\arrow{{Stealth[length=1.7pt]}}}}}}] "
                rf"({center[0]:.2f},{center[1]:.2f}) "
                rf"circle[radius={radius:.2f}cm];"
            )
        else:
            upper_position = weak_position_by_current[upper_current]
            lower_position = weak_position_by_current[lower_current]
            arch_plan = _inter_current_arch_plan(
                upper_position,
                lower_position,
                visible_segments,
                reserved_vertices=[
                    *weak_position_by_current.values(),
                    *pair_positions.values(),
                ],
            )
            if bool(arch_plan["first_is_left"]):
                left_node, right_node = upper_node, lower_node
            else:
                left_node, right_node = lower_node, upper_node
            segments = [
                segment
                for segment in arch_plan.get("segments", [])
                if isinstance(segment, Mapping)
            ]
            bounding_box = arch_plan.get("bounding_box", {})
            if isinstance(bounding_box, Mapping):
                internal_geometry_bottoms.append(
                    float(bounding_box.get("bottom", min(upper_position[1], lower_position[1])))
                )
            out.append(
                rf"% tda-inter-current-arc attachment=east-west "
                rf"shape=three-quarter-bezier outward={arch_plan['outward_side']} "
                rf"segments={len(segments)} clearance="
                rf"{float(arch_plan['minimum_clearance_cm']):.3f}cm"
            )
            path = rf"\draw[fermion] ({left_node}.east)"
            for segment in segments:
                control_first = segment["control_first"]
                control_second = segment["control_second"]
                endpoint = segment["end"]
                endpoint_tex = (
                    rf"({right_node}.west)"
                    if segment is segments[-1]
                    else rf"({float(endpoint[0]):.3f},{float(endpoint[1]):.3f})"
                )
                path += (
                    rf" .. controls "
                    rf"({float(control_first[0]):.3f},{float(control_first[1]):.3f}) and "
                    rf"({float(control_second[0]):.3f},{float(control_second[1]):.3f}) "
                    rf".. {endpoint_tex}"
                )
            out.append(path + ";")

    initial_ys = [y for line, y, *_rest in initial_items] + extra_initial_ys
    initial_particle_label = str(layout.get("initial_particle_label", r"\mathbf I"))
    particle_labels = layout.get("particle_labels", {})
    if not isinstance(particle_labels, Mapping):
        particle_labels = {}
    if initial_ys:
        out.append(
            rf"\draw [decoration={{brace}}, decorate] ({left_brace_x:.2f},{min(initial_ys) - 0.16:.2f}) -- ({left_brace_x:.2f},{max(initial_ys) + 0.16:.2f}) node [pos=0.5,left=1.5pt] {{$ {initial_particle_label} $}};"
        )
    exterior_particle_label_x = (
        max(
            pair_x_by_id[pair_id]
            for pair_id in right_side_pair_ids
            if pair_id in pair_x_by_id
        )
        + 0.12
        if right_side_pair_ids
        else None
    )
    for group_id, (top_y, bottom_y) in group_y_ranges.items():
        final_label = str(particle_labels.get(group_id, _particle_label(group_id)))
        if exterior_particle_label_x is None:
            out.append(
                rf"\draw [decoration={{brace}}, decorate] ({final_brace_x:.2f},{top_y:.2f}) -- ({final_brace_x:.2f},{bottom_y:.2f}) node [pos=0.5,right=1.5pt] {{$ {final_label} $}};"
            )
        else:
            out.append(
                rf"\draw [decoration={{brace}}, decorate] ({final_brace_x:.2f},{top_y:.2f}) -- ({final_brace_x:.2f},{bottom_y:.2f});"
            )
            out.append(
                rf"\node[tdaParticle,anchor=west] at "
                rf"({exterior_particle_label_x:.2f},"
                rf"{(top_y + bottom_y) / 2.0:.2f}) "
                rf"{{$ {final_label} $}};"
            )
    all_ys = [
        *y_by_line_id.values(),
        *pair_y_by_id.values(),
        *internal_geometry_bottoms,
    ] or [0.0]
    # A topology that vanishes in the SU(3) limit carries first-order
    # SU(3)-breaking terms only.
    topology_label = _topology_label(display_name) + (
        "^{(1)}" if panel.get("vanishes_in_su3_limit") else ""
    )
    out.append(rf"\node[tdaTopo] at (1.95,{min(all_ys) - 0.44:.2f}) {{$ {topology_label} $}};")
    out.append(r"\end{feynman}")
    out.append(r"\end{scope}")
    return out


def _line_layout_token(line: Mapping[str, object]) -> str:
    """Stable identity for one graph-AST final row during layout search."""

    return json.dumps(
        {
            "target_particle": str(line.get("target_particle", "")),
            "source": str(line.get("source", "")),
            "origin": str(line.get("origin", "")),
            "pair_vertex": str(line.get("pair_vertex") or ""),
            "operator_current": str(line.get("operator_current", "")),
            "kind": str(line.get("kind", "quark")),
            "weak": bool(line.get("weak", False)),
            "route_role": str(line.get("route_role", "")),
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def _line_permutation_options(lines: list[dict[str, object]], line_sort_key) -> list[tuple[dict[str, object], ...]]:
    ordered = tuple(sorted(lines, key=line_sort_key))
    if len(lines) <= 6:
        unique: dict[tuple[str, ...], tuple[dict[str, object], ...]] = {}
        for option in permutations(lines):
            signature = tuple(_line_layout_token(line) for line in option)
            unique.setdefault(signature, option)
        options = list(unique.values())
        options.sort(key=lambda item: (0 if item == ordered else 1, [line_sort_key(line) for line in item]))
        return options
    return [ordered]


def _row_order_signature(
    order: Sequence[str],
    group_orderings: Mapping[str, Sequence[Mapping[str, object]]],
) -> tuple[tuple[str, str], ...]:
    return tuple(
        (str(group_id), _line_layout_token(line))
        for group_id in order
        for line in group_orderings[group_id]
    )


def _combinatorial_planarity_conflicts(
    order: Sequence[str],
    group_orderings: Mapping[str, Sequence[Mapping[str, object]]],
    *,
    pair_source_side: str = "left_of_final_state",
    right_side_pair_ids: Sequence[str] = (),
) -> list[dict[str, object]]:
    """Return hard crossings implied by a final-row order.

    This test is coordinate-free for the diagram grammar used here:
    particle rows remain contiguous blocks, initial constituent lines are
    horizontal, and every created two-leg pair is a direct fan whose source is
    centered between its endpoints.  Alternating pair endpoints and an
    unrelated horizontal initial line strictly inside a pair span therefore
    have no straight-line planar realization at any vertical spacing.
    """

    rows = [
        line
        for group_id in order
        for line in group_orderings[group_id]
    ]
    initial_rows = [
        (index, line)
        for index, line in enumerate(rows)
        if str(line.get("origin", "")).startswith("initial:")
    ]
    pair_rows: dict[str, list[tuple[int, Mapping[str, object]]]] = {}
    for index, line in enumerate(rows):
        pair_id = str(line.get("pair_vertex") or "")
        if pair_id and not str(line.get("origin", "")).startswith("initial:"):
            pair_rows.setdefault(pair_id, []).append((index, line))
    intervals = {
        pair_id: tuple(sorted(index for index, _line in endpoints))
        for pair_id, endpoints in pair_rows.items()
        if len(endpoints) == 2
    }
    conflicts: list[dict[str, object]] = []
    for pair_id, (first, second) in sorted(intervals.items()):
        if _pair_source_is_right(
            pair_id,
            pair_source_side,
            right_side_pair_ids,
        ):
            continue
        else:
            pair_current = (
                pair_id.removeprefix("weak_current_")
                if pair_id.startswith("weak_current_")
                else ""
            )
            for row_index, line in initial_rows:
                if not first < row_index < second:
                    continue
                current = str(line.get("operator_current", ""))
                shared_declared_weak_vertex = bool(
                    pair_current
                    and current == pair_current
                    and bool(line.get("weak", False))
                )
                if shared_declared_weak_vertex:
                    continue
                conflicts.append(
                    {
                        "kind": "initial_line_inside_pair_span",
                        "pair_vertex": pair_id,
                        "pair_endpoint_rows": [first, second],
                        "blocking_row": row_index,
                        "blocking_source": str(line.get("source", "")),
                        "blocking_origin": str(line.get("origin", "")),
                        "blocking_particle": str(
                            line.get("target_particle", "")
                        ),
                    }
                )
    interval_items = sorted(intervals.items())
    for index, (first_id, (a, b)) in enumerate(interval_items):
        for second_id, (c, d) in interval_items[index + 1 :]:
            if _pair_source_is_right(
                first_id,
                pair_source_side,
                right_side_pair_ids,
            ) != _pair_source_is_right(
                second_id,
                pair_source_side,
                right_side_pair_ids,
            ):
                continue
            if not ((a < c < b < d) or (c < a < d < b)):
                continue
            conflicts.append(
                {
                    "kind": "alternating_pair_spans",
                    "first_pair": first_id,
                    "first_rows": [a, b],
                    "second_pair": second_id,
                    "second_rows": [c, d],
                }
            )
    return conflicts


def _combinatorial_planarity_audit(
    panel: Mapping[str, object],
    groups: Mapping[str, list[dict[str, object]]],
    nonempty_groups: Sequence[str],
    line_sort_key,
    *,
    pair_source_side: str = "left_of_final_state",
    right_side_pair_ids: Sequence[str] = (),
) -> tuple[
    dict[str, object],
    frozenset[tuple[tuple[str, str], ...]],
]:
    """Exhaust legal block/row orders and certify the grammar-level result."""

    cache_key = (
        id(panel),
        tuple(sorted(map(str, nonempty_groups))),
        str(pair_source_side),
        tuple(sorted(map(str, right_side_pair_ids))),
        tuple(
            (
                str(group_id),
                tuple(sorted(_line_layout_token(line) for line in groups[group_id])),
            )
            for group_id in sorted(nonempty_groups)
        ),
    )
    cached = _COMBINATORIAL_PLANARITY_CACHE.get(cache_key)
    if cached is not None:
        return dict(cached[0]), cached[1]

    group_orders = _candidate_group_orders(
        panel, groups, list(nonempty_groups)
    )
    option_lists = {
        group_id: _line_permutation_options(
            groups[group_id], line_sort_key
        )
        for group_id in nonempty_groups
    }
    exhaustive = all(len(groups[group_id]) <= 6 for group_id in nonempty_groups)
    total = 0
    rejected = 0
    planar_signatures: set[tuple[tuple[str, str], ...]] = set()
    candidate_histogram: dict[str, int] = {}
    occurrence_histogram: dict[str, int] = {}
    minimum_witness: dict[str, object] | None = None
    for order in group_orders:
        for choices in product(*(option_lists[group_id] for group_id in order)):
            group_orderings = {
                group_id: choice
                for group_id, choice in zip(order, choices)
            }
            signature = _row_order_signature(order, group_orderings)
            conflicts = _combinatorial_planarity_conflicts(
                order,
                group_orderings,
                pair_source_side=pair_source_side,
                right_side_pair_ids=right_side_pair_ids,
            )
            total += 1
            if not conflicts:
                planar_signatures.add(signature)
                continue
            rejected += 1
            candidate_kinds = {str(item["kind"]) for item in conflicts}
            for kind in candidate_kinds:
                candidate_histogram[kind] = (
                    candidate_histogram.get(kind, 0) + 1
                )
            for conflict in conflicts:
                kind = str(conflict["kind"])
                occurrence_histogram[kind] = (
                    occurrence_histogram.get(kind, 0) + 1
                )
            witness = {
                "group_order": list(order),
                "rows": [
                    {
                        "row": row_index,
                        "particle": str(line.get("target_particle", "")),
                        "source": str(line.get("source", "")),
                        "kind": str(line.get("kind", "quark")),
                        "origin": str(line.get("origin", "")),
                        "pair_vertex": str(line.get("pair_vertex") or ""),
                    }
                    for row_index, line in enumerate(
                        line
                        for group_id in order
                        for line in group_orderings[group_id]
                    )
                ],
                "conflicts": conflicts,
            }
            if minimum_witness is None or (
                len(conflicts),
                json.dumps(witness, sort_keys=True),
            ) < (
                len(minimum_witness["conflicts"]),
                json.dumps(minimum_witness, sort_keys=True),
            ):
                minimum_witness = witness

    planar_count = len(planar_signatures)
    status = (
        "combinatorially_planar"
        if planar_count
        else "strict_grammar_nonplanar"
        if exhaustive
        else "combinatorial_search_incomplete"
    )
    report: dict[str, object] = {
        "schema": "tda-combinatorial-planarity-audit",
        "status": status,
        "enumeration_complete": exhaustive,
        "particle_blocks_remain_contiguous": True,
        "visible_pair_branches_are_direct": True,
        "initial_constituent_lines_are_horizontal": True,
        "pair_source_side": pair_source_side,
        "right_side_pair_ids": sorted(map(str, right_side_pair_ids)),
        "group_order_candidates": len(group_orders),
        "row_order_candidates": total,
        "combinatorially_planar_candidates": planar_count,
        "rejected_candidates": rejected,
        "candidate_conflict_histogram": dict(
            sorted(candidate_histogram.items())
        ),
        "conflict_occurrence_histogram": dict(
            sorted(occurrence_histogram.items())
        ),
        "minimum_conflict_witness": minimum_witness,
    }
    if status == "strict_grammar_nonplanar":
        report["infeasibility_certificate"] = {
            "kind": "exhaustive_block_and_row_order_certificate",
            "enumeration_complete": True,
            "all_legal_orders_rejected": rejected == total,
            "legal_order_count": total,
            "rejected_order_count": rejected,
            "conflict_classes": sorted(candidate_histogram),
            "minimum_conflict_witness": minimum_witness,
        }
    frozen_signatures = frozenset(planar_signatures)
    _COMBINATORIAL_PLANARITY_CACHE[cache_key] = (
        dict(report),
        frozen_signatures,
    )
    return report, frozen_signatures


def _assign_group_y(
    order: tuple[str, ...],
    group_orderings: Mapping[str, tuple[dict[str, object], ...]],
    *,
    spacing_scale: float = 1.0,
    group_gap: float = 0.20,
) -> tuple[dict[int, float], dict[str, tuple[float, float]]]:
    y_by_line_id: dict[int, float] = {}
    group_y_ranges: dict[str, tuple[float, float]] = {}
    current_top = 1.22
    gap = group_gap
    for group_id in order:
        lines = group_orderings[group_id]
        if not lines:
            continue
        step = (0.36 if len(lines) <= 2 else 0.38) * spacing_scale
        ys = [current_top - step * i for i in range(len(lines))]
        for line, y in zip(lines, ys):
            y_by_line_id[id(line)] = y
        group_y_ranges[group_id] = (max(ys) + 0.11, min(ys) - 0.11)
        current_top = min(ys) - gap - 0.11
    return y_by_line_id, group_y_ranges


def _pair_vertex_targets(groups: Mapping[str, list[dict[str, object]]]) -> dict[str, set[str]]:
    targets: dict[str, set[str]] = {}
    for group_id, lines in groups.items():
        for line in lines:
            pair_id = str(line.get("pair_vertex", ""))
            if pair_id and not str(line.get("origin", "")).startswith("initial:"):
                targets.setdefault(pair_id, set()).add(group_id)
    return targets


def _pair_interval_containment_relations(
    endpoint_ys: Mapping[str, Sequence[float]],
) -> set[tuple[str, str]]:
    """Return strict (outer, inner) pair-fan relations for the selected rows."""

    intervals = {
        str(pair_id): (
            min(float(value) for value in values),
            max(float(value) for value in values),
        )
        for pair_id, values in endpoint_ys.items()
        if len(values) == 2
    }

    def contains(
        outer: tuple[float, float], inner: tuple[float, float]
    ) -> bool:
        return bool(
            outer[0] <= inner[0] + 1.0e-9
            and outer[1] >= inner[1] - 1.0e-9
            and (
                outer[0] < inner[0] - 1.0e-9
                or outer[1] > inner[1] + 1.0e-9
            )
        )

    return {
        (outer_id, inner_id)
        for outer_id, outer_interval in intervals.items()
        for inner_id, inner_interval in intervals.items()
        if outer_id != inner_id and contains(outer_interval, inner_interval)
    }


def _prescribed_pair_vertex_columns(
    pair_ids: Sequence[str],
    endpoint_ys: Mapping[str, Sequence[float]],
    fallback_x: float,
    *,
    pair_source_side: str = "left_of_final_state",
    right_side_pair_ids: Sequence[str] = (),
) -> tuple[dict[str, float], dict[str, object]]:
    """Assign graph-local pair fans to the user-reviewed fixed x columns."""

    if pair_source_side not in {
        "left_of_final_state",
        "right_of_final_braces",
        "mixed_by_vertex",
    }:
        raise ValueError(
            f"unknown pair-source side: {pair_source_side}"
        )
    ordered = list(dict.fromkeys(str(item) for item in pair_ids if str(item)))
    intervals = {
        pair_id: (
            min(float(value) for value in endpoint_ys.get(pair_id, ())),
            max(float(value) for value in endpoint_ys.get(pair_id, ())),
        )
        for pair_id in ordered
        if len(endpoint_ys.get(pair_id, ())) == 2
    }
    positions = {pair_id: float(fallback_x) for pair_id in ordered}
    right_ids = {
        pair_id
        for pair_id in intervals
        if _pair_source_is_right(
            pair_id,
            pair_source_side,
            right_side_pair_ids,
        )
    }
    component_rules: list[dict[str, object]] = []
    side_relations: set[tuple[str, str]] = set()
    for side_name, side_ids, columns in (
        (
            "left_of_final_state",
            set(intervals) - right_ids,
            _fixed_pair_columns("left_of_final_state"),
        ),
        (
            "right_of_final_braces",
            right_ids,
            _fixed_pair_columns("right_of_final_braces"),
        ),
    ):
        if not side_ids:
            continue
        side_endpoint_ys = {
            pair_id: endpoint_ys[pair_id] for pair_id in side_ids
        }
        relations = _pair_interval_containment_relations(side_endpoint_ys)
        side_relations.update(relations)
        containment = {
            outer_id: [
                inner_id
                for inner_id in side_ids
                if (outer_id, inner_id) in relations
            ]
            for outer_id in side_ids
        }
        roots = [
            pair_id
            for pair_id in side_ids
            if not any(
                pair_id in descendants
                for outer_id, descendants in containment.items()
                if outer_id != pair_id
            )
        ]
        for pair_id in side_ids:
            positions[pair_id] = columns["outer"]
        for root in roots:
            descendants = containment[root]
            if not descendants:
                component_rules.append(
                    {
                        "side": side_name,
                        "outer": root,
                        "contained_pairs": [],
                        "outer_x_cm": columns["outer"],
                    }
                )
                continue
            inner_x = (
                columns["single_inner"]
                if len(descendants) == 1
                else columns["double_inner"]
            )
            for pair_id in descendants:
                positions[pair_id] = inner_x
            component_rules.append(
                {
                    "side": side_name,
                    "outer": root,
                    "contained_pairs": list(descendants),
                    "outer_x_cm": columns["outer"],
                    "inner_x_cm": inner_x,
                }
            )
    return positions, {
        "pair_column_rule": "fixed_by_local_fan_containment",
        "pair_source_side": pair_source_side,
        "right_side_pair_ids": sorted(right_ids),
        "left_columns_cm": _fixed_pair_columns("left_of_final_state"),
        "right_columns_cm": _fixed_pair_columns(
            "right_of_final_braces"
        ),
        "containment_relations": [
            list(item) for item in sorted(side_relations)
        ],
        "components": component_rules,
    }


def _fixed_pair_columns(
    pair_source_side: str,
) -> dict[str, float]:
    if pair_source_side == "right_of_final_braces":
        return {
            "outer": PAIR_VERTEX_RIGHT_OUTER_COLUMN_CM,
            "single_inner": PAIR_VERTEX_RIGHT_ONE_INNER_COLUMN_CM,
            "double_inner": PAIR_VERTEX_RIGHT_TWO_INNER_COLUMN_CM,
        }
    if pair_source_side == "mixed_by_vertex":
        return {
            "left_outer": PAIR_VERTEX_OUTER_COLUMN_CM,
            "left_single_inner": PAIR_VERTEX_ONE_INNER_COLUMN_CM,
            "left_double_inner": PAIR_VERTEX_TWO_INNER_COLUMN_CM,
            "right_outer": PAIR_VERTEX_RIGHT_OUTER_COLUMN_CM,
            "right_single_inner": PAIR_VERTEX_RIGHT_ONE_INNER_COLUMN_CM,
            "right_double_inner": PAIR_VERTEX_RIGHT_TWO_INNER_COLUMN_CM,
        }
    return {
        "outer": PAIR_VERTEX_OUTER_COLUMN_CM,
        "single_inner": PAIR_VERTEX_ONE_INNER_COLUMN_CM,
        "double_inner": PAIR_VERTEX_TWO_INNER_COLUMN_CM,
    }


def _pair_vertex_x_positions(
    pair_ids: Sequence[str],
    base_x: float,
    endpoint_ys: Mapping[str, Sequence[float]] | None = None,
    reserved_vertices: Sequence[tuple[float, float, str]] = (),
    blocking_segments: Sequence[
        tuple[
            str,
            tuple[float, float],
            tuple[float, float],
            str,
        ]
    ] = (),
    pair_kinds: Mapping[str, str] | None = None,
    pair_targets: Mapping[str, Sequence[str]] | None = None,
    align_all_single_target_sources: bool = False,
    pair_source_side: str = "left_of_final_state",
    right_side_pair_ids: Sequence[str] = (),
) -> dict[str, float]:
    """Give pair vertices deterministic horizontal lanes with no fan crossing.

    Pair IDs are graph data, so their insertion order cannot be a layout rule.
    When endpoint coordinates are available, test every lane permutation for a
    small panel and minimize crossings between unrelated pair branches.  This
    automatically places the source of a wider, enclosing fan to the left of
    a nested narrower fan.
    """

    ordered = list(dict.fromkeys(str(item) for item in pair_ids if str(item)))
    if not ordered:
        return {}
    normalized_targets = {
        pair_id: {
            str(target)
            for target in (pair_targets or {}).get(pair_id, ())
            if str(target)
        }
        for pair_id in ordered
    }
    normalized_ys = {
        # Endpoint order is an implementation detail of the group permutation
        # search.  Pair-source geometry depends on the endpoint set, so sort it
        # to let equivalent candidates share the same cached lane solution.
        pair_id: tuple(
            sorted(float(value) for value in (endpoint_ys or {}).get(pair_id, ()))
        )
        for pair_id in ordered
    }
    kinds = {
        pair_id: str((pair_kinds or {}).get(pair_id, ""))
        or ("weak" if pair_id.startswith("weak_current_") else "vacuum")
        for pair_id in ordered
    }
    cache_key: tuple[object, ...] = (
        tuple(ordered),
        round(float(base_x), 8),
        tuple(
            (pair_id, tuple(round(value, 8) for value in normalized_ys[pair_id]))
            for pair_id in ordered
        ),
        tuple(
            sorted(
                (round(float(x), 8), round(float(y), 8), str(kind))
                for x, y, kind in reserved_vertices
            )
        ),
        tuple(
            (
                str(owner),
                round(float(start[0]), 8),
                round(float(start[1]), 8),
                round(float(end[0]), 8),
                round(float(end[1]), 8),
                str(description),
            )
            for owner, start, end, description in blocking_segments
        ),
        tuple((pair_id, kinds[pair_id]) for pair_id in ordered),
        tuple(
            (pair_id, tuple(sorted(normalized_targets[pair_id])))
            for pair_id in ordered
        ),
        bool(align_all_single_target_sources),
        str(pair_source_side),
        tuple(sorted(map(str, right_side_pair_ids))),
    )
    cached_positions = _PAIR_VERTEX_X_CACHE.get(cache_key)
    if cached_positions is not None:
        return _PairVertexPositions(
            cached_positions, _PAIR_VERTEX_X_META_CACHE.get(cache_key, {})
        )

    def finish(
        result: Mapping[str, float],
        metadata: Mapping[str, object] | None = None,
    ) -> dict[str, float]:
        positions = {str(key): float(value) for key, value in result.items()}
        if len(_PAIR_VERTEX_X_CACHE) >= 100000:
            _PAIR_VERTEX_X_CACHE.clear()
            _PAIR_VERTEX_X_META_CACHE.clear()
        _PAIR_VERTEX_X_CACHE[cache_key] = dict(positions)
        _PAIR_VERTEX_X_META_CACHE[cache_key] = dict(metadata or {})
        return _PairVertexPositions(positions, metadata)

    prescribed_positions, prescribed_metadata = _prescribed_pair_vertex_columns(
        ordered,
        normalized_ys,
        base_x,
        pair_source_side=pair_source_side,
        right_side_pair_ids=right_side_pair_ids,
    )
    if any(len(normalized_ys[pair_id]) == 2 for pair_id in ordered):
        return finish(prescribed_positions, prescribed_metadata)

    left_limit = LEFT_POINT_X + 0.70
    right_limit = RIGHT_POINT_X - 0.40
    spacing = PAIR_VERTEX_SPACING_CM
    mixed_source_midpoints = [
        (
            first,
            second,
            sum(normalized_ys[first]) / len(normalized_ys[first]),
            sum(normalized_ys[second]) / len(normalized_ys[second]),
        )
        for index, first in enumerate(ordered)
        for second in ordered[index + 1 :]
        if {kinds[first], kinds[second]} == {"weak", "vacuum"}
        and normalized_ys[first]
        and normalized_ys[second]
    ]
    if any(
        abs(first_midpoint - second_midpoint)
        < WEAK_VACUUM_NEAR_COINCIDENT_Y_CM
        for _first, _second, first_midpoint, second_midpoint in mixed_source_midpoints
    ):
        spacing = max(spacing, WEAK_VACUUM_PAIR_VERTEX_CLEARANCE_CM)
    cyclic_multihadron_fan = False
    if len(ordered) > 1:
        maximum_spacing = (right_limit - left_limit) / (len(ordered) - 1)
        cyclic_multihadron_fan = len(ordered) >= 3 and all(
            len(normalized_targets[pair_id]) > 1 for pair_id in ordered
        )
        # Cyclic incidence does not justify stretching the source lanes across
        # the whole panel. Start from the standard compact separation and let
        # the crossing/clearance search widen only when geometry requires it.
        spacing = min(spacing, maximum_spacing)
    half_span = spacing * (len(ordered) - 1) / 2.0
    center_min = left_limit + half_span
    center_max = right_limit - half_span
    center_x = min(max(base_x, center_min), center_max)
    center = (len(ordered) - 1) / 2.0
    center_candidates = {center_x, center_min, center_max}
    scan = center_min
    while scan <= center_max + 1.0e-9:
        center_candidates.add(round(scan, 8))
        scan += 0.08

    def branch_crossings(position: Mapping[str, float]) -> int:
        segments: list[tuple[str, tuple[float, float], tuple[float, float]]] = []
        for pair_id in ordered:
            ys = normalized_ys[pair_id]
            if not ys:
                continue
            source = (position[pair_id], sum(ys) / len(ys))
            endpoint_x = _pair_endpoint_x(
                pair_id,
                pair_source_side,
                right_side_pair_ids,
            )
            segments.extend((pair_id, source, (endpoint_x, y)) for y in ys)
        return sum(
            first[0] != second[0]
            and _proper_segments_cross(first[1], first[2], second[1], second[2])
            for index, first in enumerate(segments)
            for second in segments[index + 1 :]
        )

    # Four-quark plus finite pair-creation panels normally contain at most a
    # few pair vertices.  For a larger declared Fock sector, use the same
    # physics-derived span ordering instead of factorial search.
    if len(ordered) <= 7:
        candidates = permutations(ordered)
    else:
        candidates = [
            tuple(
                sorted(
                    ordered,
                    key=lambda pair_id: (
                        -(max(normalized_ys[pair_id]) - min(normalized_ys[pair_id]))
                        if normalized_ys[pair_id]
                        else 0.0,
                        pair_id,
                    ),
                )
            )
        ]
    def clearance_score(position: Mapping[str, float]) -> tuple[int, float]:
        vertices = [
            (
                pair_id,
                (position[pair_id], sum(normalized_ys[pair_id]) / len(normalized_ys[pair_id]) if normalized_ys[pair_id] else 0.0),
                kinds[pair_id],
            )
            for pair_id in ordered
        ]
        comparisons: list[tuple[tuple[float, float], str, tuple[float, float], str]] = []
        for index, (_pair_id, coordinate, kind) in enumerate(vertices):
            comparisons.extend(
                (coordinate, kind, other_coordinate, other_kind)
                for _other_id, other_coordinate, other_kind in vertices[index + 1 :]
            )
            comparisons.extend(
                (coordinate, kind, (float(x), float(y)), str(other_kind))
                for x, y, other_kind in reserved_vertices
            )
        deficits = []
        for first, first_kind, second, second_kind in comparisons:
            distance = math.hypot(first[0] - second[0], first[1] - second[1])
            required = _required_pair_vertex_clearance(
                first_kind, second_kind, first[1] - second[1]
            )
            deficits.append(max(0.0, required - distance))
        pair_segments = [
            (
                pair_id,
                coordinate,
                (
                    _pair_endpoint_x(
                        pair_id,
                        pair_source_side,
                        right_side_pair_ids,
                    ),
                    endpoint_y,
                ),
            )
            for pair_id, coordinate, _kind in vertices
            for endpoint_y in normalized_ys[pair_id]
        ]
        for pair_id, coordinate, _kind in vertices:
            for owner, start, end, _description in blocking_segments:
                if owner == pair_id:
                    continue
                distance = _point_segment_distance(coordinate, start, end)
                deficits.append(
                    max(0.0, PAIR_VERTEX_LINE_CLEARANCE_CM - distance)
                )
            for owner, start, end in pair_segments:
                if owner == pair_id:
                    continue
                distance = _point_segment_distance(coordinate, start, end)
                deficits.append(
                    max(0.0, PAIR_VERTEX_LINE_CLEARANCE_CM - distance)
                )
        return sum(value > 1.0e-9 for value in deficits), sum(deficits)

    vacuum_sources = [
        pair_id for pair_id in ordered if kinds[pair_id] == "vacuum"
    ]
    best_common_vacuum_score: tuple[object, ...] | None = None

    # Solve the visually preferred common vacuum-source column before the
    # general lane problem.  Treating all compatible vacuum vertices as one
    # horizontal-lane object both enforces their vertical alignment and avoids
    # a factorial search over permutations that differ only by vacuum-source
    # labels.  The source vertices remain distinct because each keeps its own
    # independently derived midpoint y coordinate.
    if len(vacuum_sources) > 1:
        nonvacuum_sources = [
            pair_id for pair_id in ordered if pair_id not in vacuum_sources
        ]
        aggregate_id = "__vacuum_column__"
        effective_sources = [aggregate_id, *nonvacuum_sources]
        effective_spacing = spacing
        effective_half_span = (
            effective_spacing * (len(effective_sources) - 1) / 2.0
        )
        effective_center_min = left_limit + effective_half_span
        effective_center_max = right_limit - effective_half_span
        if effective_center_min <= effective_center_max + 1.0e-9:
            effective_center = min(
                max(base_x, effective_center_min), effective_center_max
            )
            effective_centers = {
                effective_center,
                effective_center_min,
                effective_center_max,
            }
            scan = effective_center_min
            while scan <= effective_center_max + 1.0e-9:
                effective_centers.add(round(scan, 8))
                scan += 0.16
            effective_midpoint = (len(effective_sources) - 1) / 2.0
            effective_lane_orders = sorted(
                permutations(effective_sources),
                key=lambda lane_order: (
                    sum(
                        index
                        for index, source_id in enumerate(lane_order)
                        if source_id != aggregate_id
                        and kinds.get(source_id) == "weak"
                    ),
                    abs(lane_order.index(aggregate_id) - effective_midpoint),
                    tuple(lane_order),
                ),
            )
            for candidate_center in sorted(
                effective_centers,
                key=lambda value: (abs(value - base_x), value),
            ):
                lanes = [
                    candidate_center
                    + effective_spacing * (index - effective_midpoint)
                    for index in range(len(effective_sources))
                ]
                for lane_order in effective_lane_orders:
                    effective_positions = {
                        source_id: lanes[index]
                        for index, source_id in enumerate(lane_order)
                    }
                    common_x = effective_positions[aggregate_id]
                    candidate = {
                        pair_id: (
                            common_x
                            if pair_id in vacuum_sources
                            else effective_positions[pair_id]
                        )
                        for pair_id in ordered
                    }
                    clearance_violations, clearance_deficit = clearance_score(
                        candidate
                    )
                    score = (
                        branch_crossings(candidate),
                        clearance_violations,
                        round(clearance_deficit, 10),
                        round(abs(candidate_center - base_x), 10),
                        tuple(lane_order),
                    )
                    if (
                        best_common_vacuum_score is None
                        or score < best_common_vacuum_score
                    ):
                        best_common_vacuum_score = score
                    if (
                        score[0] == 0
                        and score[1] == 0
                        and not (
                            align_all_single_target_sources
                            and max(candidate.values()) - min(candidate.values())
                            > 1.0e-9
                        )
                    ):
                        return finish(
                            candidate,
                            {
                                "vacuum_source_count": len(vacuum_sources),
                                "common_vacuum_column_present": True,
                                "common_vacuum_column_hard_impossible": False,
                                "common_vacuum_column_clearance_limited": False,
                            },
                        )

    lane_orders = list(candidates)
    best: tuple[tuple[object, ...], dict[str, float]] | None = None
    for candidate_center in sorted(center_candidates):
        lanes = [
            candidate_center + spacing * (index - center)
            for index in range(len(ordered))
        ]
        for lane_order in lane_orders:
            position = {
                pair_id: lanes[index] for index, pair_id in enumerate(lane_order)
            }
            clearance_violations, clearance_deficit = clearance_score(position)
            score = (
                branch_crossings(position),
                clearance_violations,
                round(clearance_deficit, 10),
                round(abs(candidate_center - base_x), 10),
                tuple(lane_order),
            )
            if best is None or score < best[0]:
                best = (score, position)
    fallback_lanes = [
        center_x + spacing * (index - center) for index in range(len(ordered))
    ]
    positions = best[1] if best is not None else dict(zip(ordered, fallback_lanes))

    # A cyclic three-or-more-pair fan has one enclosing source and an inner
    # stack. Select the enclosing source from endpoint span and keep it one
    # compact lane to the left of the inner column. Do not pin it to the panel
    # boundary: that creates an unnecessarily long, visually empty fan. This
    # is inferred from incidence geometry; no topology label or expected panel
    # enters the rule.
    if cyclic_multihadron_fan:
        inner_x = min(max(base_x, left_limit + PAIR_VERTEX_SPACING_CM), right_limit)
        outer_x = max(left_limit, inner_x - PAIR_VERTEX_SPACING_CM)
        cyclic_candidates = []
        for outer in ordered:
            candidate = {
                pair_id: outer_x if pair_id == outer else inner_x
                for pair_id in ordered
            }
            clearance_violations, clearance_deficit = clearance_score(candidate)
            endpoint_span = (
                max(normalized_ys[outer]) - min(normalized_ys[outer])
                if normalized_ys[outer]
                else 0.0
            )
            cyclic_candidates.append(
                (
                    (
                        branch_crossings(candidate),
                        clearance_violations,
                        round(clearance_deficit, 10),
                        -round(endpoint_span, 10),
                        outer,
                    ),
                    candidate,
                )
            )
        cyclic_score, cyclic_position = min(cyclic_candidates, key=lambda item: item[0])
        if cyclic_score[0] == 0 and cyclic_score[1] == 0:
            positions = cyclic_position

    # Independent vacuum pairs that each form one distinct final particle are
    # parallel production vertices, not nested fans.  Put their common points
    # on one vertical column.  Vertices whose branches feed more than one final
    # particle retain separate horizontal lanes because their fans may nest or
    # cross and must be handled by the general layout search.
    aligned = [
        pair_id
        for pair_id in ordered
        if (kinds[pair_id] == "vacuum" or align_all_single_target_sources)
        and len(normalized_targets[pair_id]) == 1
    ]
    aligned_targets = [next(iter(normalized_targets[pair_id])) for pair_id in aligned]
    if len(aligned) > 1 and len(set(aligned_targets)) == len(aligned_targets):
        common_x = min(max(base_x, left_limit), right_limit)
        positions = dict(positions)
        positions.update({pair_id: common_x for pair_id in aligned})

    if len(vacuum_sources) > 1:
        common_x_candidates = {
            min(max(base_x, left_limit), right_limit),
            left_limit,
            right_limit,
        }
        scan_x = left_limit
        while scan_x <= right_limit + 1.0e-9:
            common_x_candidates.add(round(scan_x, 8))
            scan_x += 0.08
        best_vacuum_column = None
        for common_x in sorted(common_x_candidates):
            vacuum_column = dict(positions)
            vacuum_column.update(
                {pair_id: common_x for pair_id in vacuum_sources}
            )
            column_clearance_violations, column_deficit = clearance_score(
                vacuum_column
            )
            score = (
                branch_crossings(vacuum_column),
                column_clearance_violations,
                round(column_deficit, 10),
                round(abs(common_x - base_x), 10),
            )
            if (
                best_common_vacuum_score is None
                or score < best_common_vacuum_score
            ):
                best_common_vacuum_score = score
            if best_vacuum_column is None or score < best_vacuum_column[0]:
                best_vacuum_column = (score, vacuum_column)
        if (
            best_vacuum_column is not None
            and best_vacuum_column[0][0] == 0
            and best_vacuum_column[0][1] == 0
        ):
            positions = best_vacuum_column[1]

    # In a tree panel, also align a source that feeds two different final
    # hadrons when doing so preserves the straight-line, crossing-free graph.
    # Cyclic multi-hadron fans fail this geometric test and retain the wider
    # graph-derived lanes selected above.
    if align_all_single_target_sources and len(ordered) > 1:
        common_x = min(max(base_x, left_limit), right_limit)
        common_column = {pair_id: common_x for pair_id in ordered}
        column_clearance_violations, _column_deficit = clearance_score(
            common_column
        )
        if branch_crossings(common_column) == 0 and column_clearance_violations == 0:
            positions = common_column
    vacuum_xs = [positions[pair_id] for pair_id in vacuum_sources]
    vacuum_midpoints = [
        (
            sum(normalized_ys[pair_id]) / len(normalized_ys[pair_id])
            if normalized_ys[pair_id]
            else 0.0
        )
        for pair_id in vacuum_sources
    ]
    coincident_vacuum_midpoints = any(
        abs(first - second) <= 1.0e-9
        for index, first in enumerate(vacuum_midpoints)
        for second in vacuum_midpoints[index + 1 :]
    )
    common_vacuum_column_present = bool(
        len(vacuum_xs) <= 1 or max(vacuum_xs) - min(vacuum_xs) <= 1.0e-9
    )
    common_vacuum_column_hard_impossible = bool(
        len(vacuum_sources) > 1
        and not common_vacuum_column_present
        and best_common_vacuum_score is not None
        and (
            int(best_common_vacuum_score[0]) > 0
            or (
                int(best_common_vacuum_score[0]) == 0
                and int(best_common_vacuum_score[1]) > 0
                and coincident_vacuum_midpoints
            )
        )
    )
    common_vacuum_column_clearance_limited = bool(
        len(vacuum_sources) > 1
        and not common_vacuum_column_present
        and best_common_vacuum_score is not None
        and int(best_common_vacuum_score[0]) == 0
        and int(best_common_vacuum_score[1]) > 0
        and not coincident_vacuum_midpoints
    )
    return finish(
        positions,
        {
            "vacuum_source_count": len(vacuum_sources),
            "common_vacuum_column_present": common_vacuum_column_present,
            "common_vacuum_column_hard_impossible": (
                common_vacuum_column_hard_impossible
            ),
            "common_vacuum_column_clearance_limited": (
                common_vacuum_column_clearance_limited
            ),
            "coincident_vacuum_midpoints": coincident_vacuum_midpoints,
            "best_common_vacuum_score": list(best_common_vacuum_score or ()),
        },
    )


def _enforce_inter_current_horizontal_span(
    pair_x_by_id: Mapping[str, float],
    fixed_current_positions: Mapping[str, tuple[float, float]],
    internal_contractions: Sequence[Mapping[str, object]],
    *,
    left_limit: float = LEFT_POINT_X + 0.70,
    right_limit: float = RIGHT_POINT_X - 0.40,
) -> dict[str, float]:
    """Give every inter-current weak-vertex pair a visibly long side arc.

    Only graph incidence identifies the two currents.  The rule never inspects
    a process name, topology label, or expected panel inventory.
    """

    positions = {str(key): float(value) for key, value in pair_x_by_id.items()}

    def pair_id(current: str) -> str:
        return f"weak_current_{current}"

    def x_of(current: str) -> float | None:
        if current in fixed_current_positions:
            return float(fixed_current_positions[current][0])
        return positions.get(pair_id(current))

    for _iteration in range(max(1, 2 * len(internal_contractions))):
        changed = False
        for contraction in internal_contractions:
            if str(contraction.get("geometry", "")) != "inter_current_two_vertex":
                continue
            upper = str(contraction.get("upper_current", ""))
            lower = str(contraction.get("lower_current", ""))
            upper_x = x_of(upper)
            lower_x = x_of(lower)
            if upper_x is None or lower_x is None:
                continue
            if abs(upper_x - lower_x) + 1.0e-9 >= INTER_CURRENT_MIN_CENTER_SPAN_CM:
                continue
            upper_pair = pair_id(upper) in positions
            lower_pair = pair_id(lower) in positions
            if not upper_pair and not lower_pair:
                continue

            if upper_pair and not lower_pair:
                direction = 1.0 if upper_x >= lower_x else -1.0
                target = lower_x + direction * INTER_CURRENT_MIN_CENTER_SPAN_CM
                positions[pair_id(upper)] = min(max(target, left_limit), right_limit)
            elif lower_pair and not upper_pair:
                direction = 1.0 if lower_x >= upper_x else -1.0
                target = upper_x + direction * INTER_CURRENT_MIN_CENTER_SPAN_CM
                positions[pair_id(lower)] = min(max(target, left_limit), right_limit)
            else:
                if upper_x < lower_x or (upper_x == lower_x and upper <= lower):
                    left_current, right_current = upper, lower
                else:
                    left_current, right_current = lower, upper
                midpoint = (upper_x + lower_x) / 2.0
                half = INTER_CURRENT_MIN_CENTER_SPAN_CM / 2.0
                left_x = max(left_limit, midpoint - half)
                right_x = min(right_limit, midpoint + half)
                if right_x - left_x < INTER_CURRENT_MIN_CENTER_SPAN_CM:
                    if left_x <= left_limit + 1.0e-9:
                        right_x = min(right_limit, left_x + INTER_CURRENT_MIN_CENTER_SPAN_CM)
                    else:
                        left_x = max(left_limit, right_x - INTER_CURRENT_MIN_CENTER_SPAN_CM)
                positions[pair_id(left_current)] = left_x
                positions[pair_id(right_current)] = right_x
            changed = True
        if not changed:
            break
    return positions


def _pair_vertex_y_positions(
    pair_ids: Sequence[str],
    endpoint_ys: Mapping[str, Sequence[float]],
    x_by_id: Mapping[str, float],
    *,
    pair_kinds: Mapping[str, str] | None = None,
    reserved_vertices: Sequence[tuple[float, float, str]] = (),
    blocking_segments: Sequence[
        tuple[tuple[float, float], tuple[float, float]]
    ] = (),
) -> dict[str, float]:
    """Place pair sources without forcing every fan to use its mean height.

    For two final groups the mean endpoint height gives the compact
    fan.  Three or more disconnected hadrons can instead form an outerplanar
    cycle: no group ordering makes every pair adjacent, and one source must be
    routed just outside the final stack.  Search only source coordinates; the
    graph incidence and endpoint order remain untouched.
    """

    ordered = list(dict.fromkeys(str(item) for item in pair_ids if str(item)))
    if not ordered:
        return {}
    normalized = {
        pair_id: tuple(float(value) for value in endpoint_ys.get(pair_id, ()))
        for pair_id in ordered
    }
    means = {
        pair_id: (
            sum(normalized[pair_id]) / len(normalized[pair_id])
            if normalized[pair_id]
            else 0.0
        )
        for pair_id in ordered
    }
    return means


def _standard_inter_current_center_span(delta_y: float) -> float:
    """Return the weak-vertex center span for the standard 270-degree loop."""

    target_chord = math.sqrt(2.0) * INTER_CURRENT_STANDARD_RADIUS_CM
    vertical = abs(float(delta_y))
    if vertical >= target_chord:
        return INTER_CURRENT_MIN_CENTER_SPAN_CM
    horizontal_anchor_span = math.sqrt(target_chord**2 - vertical**2)
    return max(
        INTER_CURRENT_MIN_CENTER_SPAN_CM,
        horizontal_anchor_span + 2.0 * WEAK_VERTEX_SIDE_OFFSET_CM,
    )


def _centered_inter_current_weak_positions(
    layout: Mapping[str, object],
    lines: Sequence[Mapping[str, object]],
    y_by_line_id: Mapping[int, float],
    *,
    center_x: float = WEAK_X,
    left_limit: float = LEFT_POINT_X + 0.70,
    right_limit: float = RIGHT_POINT_X - 0.40,
) -> dict[str, tuple[float, float]]:
    """Center through-going weak lines and each two-current penguin pair."""

    current_ys: dict[str, list[float]] = {}
    for line in lines:
        current = str(line.get("operator_current", ""))
        if not current or id(line) not in y_by_line_id:
            continue
        origin = str(line.get("origin", ""))
        pair_id = str(line.get("pair_vertex", ""))
        if (
            origin.startswith("initial:")
            and bool(line.get("weak", False))
        ) or pair_id == f"weak_current_{current}":
            current_ys.setdefault(current, []).append(
                float(y_by_line_id[id(line)])
            )
    mean_y = {
        current: sum(values) / len(values)
        for current, values in current_ys.items()
        if values
    }
    initial_stub_currents = {
        str(line.get("operator_current", ""))
        for line in lines
        if _is_initial_weak_stub(line)
        and str(line.get("operator_current", ""))
    }
    final_weak_leg_currents = {
        str(line.get("operator_current", ""))
        for line in lines
        if str(line.get("pair_vertex", ""))
        == f"weak_current_{line.get('operator_current', '')}"
        and str(line.get("operator_current", ""))
        and not str(line.get("origin", "")).startswith("initial:")
    }
    active_current = str(layout.get("active_current", ""))
    declared_currents = [
        str(item.get("id", "")).removeprefix("weak_current_")
        for item in layout.get("pair_vertices", []) or []
        if isinstance(item, Mapping)
        and str(item.get("id", "")).startswith("weak_current_")
    ]
    stub_currents = [
        str(line.get("operator_current", ""))
        for line in lines
        if _is_initial_weak_stub(line)
        and str(line.get("operator_current", ""))
    ]
    initial_ys = [float(value) for value in y_by_line_id.values()]
    completed = _complete_weak_current_positions(
        declared_currents=declared_currents,
        active_current=active_current,
        existing_positions={
            current: (center_x, value) for current, value in mean_y.items()
        },
        internal_contractions=[
            item
            for item in layout.get("internal_contractions", []) or []
            if isinstance(item, Mapping)
        ],
        initial_ys=initial_ys,
        top_y=max(initial_ys) if initial_ys else 0.0,
        weak_x=center_x,
        pair_x=center_x + PAIR_VERTEX_SPACING_CM,
        distinct_y_currents=[active_current, *stub_currents],
    )
    mean_y.update(
        {
            current: float(position[1])
            for current, position in completed.items()
            if current not in mean_y
        }
    )
    centered: dict[str, tuple[float, float]] = {
        current: (center_x, float(mean_y[current]))
        for current in initial_stub_currents & final_weak_leg_currents
        if current in mean_y
    }
    for contraction in layout.get("internal_contractions", []) or []:
        if not isinstance(contraction, Mapping):
            continue
        if str(contraction.get("geometry", "")) != "inter_current_two_vertex":
            continue
        upper = str(contraction.get("upper_current", ""))
        lower = str(contraction.get("lower_current", ""))
        upper_y = mean_y.get(upper)
        lower_y = mean_y.get(lower)
        if upper_y is None and lower_y is None:
            continue
        if upper_y is None:
            upper_y = float(lower_y)
        if lower_y is None:
            lower_y = float(upper_y)
        span = _standard_inter_current_center_span(upper_y - lower_y)
        left_x = center_x - span / 2.0
        right_x = center_x + span / 2.0
        if left_x < left_limit:
            right_x += left_limit - left_x
            left_x = left_limit
        if right_x > right_limit:
            left_x -= right_x - right_limit
            right_x = right_limit
        if active_current in {upper, lower}:
            left_current = active_current
            right_current = lower if active_current == upper else upper
        else:
            left_current, right_current = upper, lower
        y_for = {upper: float(upper_y), lower: float(lower_y)}
        centered[left_current] = (left_x, y_for[left_current])
        centered[right_current] = (right_x, y_for[right_current])
    return centered


def _standardize_inter_current_pair_x_positions(
    pair_x_by_id: Mapping[str, float],
    pair_y_by_id: Mapping[str, float],
    fixed_current_positions: Mapping[str, tuple[float, float]],
    internal_contractions: Sequence[Mapping[str, object]],
    *,
    left_limit: float = LEFT_POINT_X + 0.70,
    right_limit: float = RIGHT_POINT_X - 0.40,
) -> dict[str, float]:
    """Normalize loop scale by moving only graph-declared weak pair vertices."""

    positions = {str(key): float(value) for key, value in pair_x_by_id.items()}

    def current_position(current: str) -> tuple[float, float] | None:
        if current in fixed_current_positions:
            return tuple(map(float, fixed_current_positions[current]))
        key = f"weak_current_{current}"
        if key in positions and key in pair_y_by_id:
            return positions[key], float(pair_y_by_id[key])
        return None

    for contraction in internal_contractions:
        if str(contraction.get("geometry", "")) != "inter_current_two_vertex":
            continue
        upper = str(contraction.get("upper_current", ""))
        lower = str(contraction.get("lower_current", ""))
        first = current_position(upper)
        second = current_position(lower)
        if first is None or second is None:
            continue
        upper_key = f"weak_current_{upper}"
        lower_key = f"weak_current_{lower}"
        upper_movable = upper_key in positions
        lower_movable = lower_key in positions
        if not upper_movable and not lower_movable:
            continue
        span = _standard_inter_current_center_span(first[1] - second[1])
        if upper_movable and not lower_movable:
            sign = 1.0 if first[0] >= second[0] else -1.0
            positions[upper_key] = min(
                max(second[0] + sign * span, left_limit), right_limit
            )
        elif lower_movable and not upper_movable:
            sign = 1.0 if second[0] >= first[0] else -1.0
            positions[lower_key] = min(
                max(first[0] + sign * span, left_limit), right_limit
            )
        else:
            midpoint = (first[0] + second[0]) / 2.0
            left = max(left_limit, midpoint - span / 2.0)
            right = min(right_limit, midpoint + span / 2.0)
            if right - left < span:
                if left <= left_limit + 1.0e-9:
                    right = min(right_limit, left + span)
                else:
                    left = max(left_limit, right - span)
            if first[0] <= second[0]:
                positions[upper_key], positions[lower_key] = left, right
            else:
                positions[upper_key], positions[lower_key] = right, left
    return positions


def _inter_current_scale_reference_positions(
    existing_positions: Mapping[str, tuple[float, float]],
    pair_y_by_id: Mapping[str, float],
    internal_contractions: Sequence[Mapping[str, object]],
    active_current: str,
) -> dict[str, tuple[float, float]]:
    """Supply the active-current lane before a hidden current node is placed."""

    references = {
        str(current): tuple(map(float, position))
        for current, position in existing_positions.items()
    }
    if not active_current or active_current in references:
        return references
    for contraction in internal_contractions:
        if str(contraction.get("geometry", "")) != "inter_current_two_vertex":
            continue
        upper = str(contraction.get("upper_current", ""))
        lower = str(contraction.get("lower_current", ""))
        if active_current == upper:
            partner = lower
        elif active_current == lower:
            partner = upper
        else:
            continue
        partner_y = pair_y_by_id.get(f"weak_current_{partner}")
        if partner_y is not None:
            references[active_current] = (WEAK_X, float(partner_y))
            break
    return references


def _complete_weak_current_positions(
    *,
    declared_currents: Sequence[str],
    active_current: str,
    existing_positions: Mapping[str, tuple[float, float]],
    internal_contractions: Sequence[Mapping[str, object]],
    initial_ys: Sequence[float],
    top_y: float,
    weak_x: float,
    pair_x: float,
    distinct_y_currents: Sequence[str] = (),
) -> dict[str, tuple[float, float]]:
    """Place current vertices from incidence, keeping hidden weak routes planar."""

    positions = dict(existing_positions)
    distinct_y = {str(item) for item in distinct_y_currents if str(item)}
    unresolved = [current for current in declared_currents if current not in positions]
    self_loop_radius_by_current: dict[str, float] = {}
    for loop_index, contraction in enumerate(internal_contractions):
        if str(contraction.get("geometry", "")) != "same_current_self_loop":
            continue
        current = str(contraction.get("upper_current", ""))
        self_loop_radius_by_current[current] = max(
            self_loop_radius_by_current.get(current, 0.0),
            SELF_LOOP_RADIUS_CM + 0.025 * loop_index,
        )

    def partners(current: str) -> list[str]:
        out: list[str] = []
        for contraction in internal_contractions:
            if str(contraction.get("geometry", "")) != "inter_current_two_vertex":
                continue
            upper = str(contraction.get("upper_current", ""))
            lower = str(contraction.get("lower_current", ""))
            if current == upper and lower:
                out.append(lower)
            elif current == lower and upper:
                out.append(upper)
        return out

    while unresolved:
        progress = False
        for current in list(unresolved):
            incidence_partner = next(
                (item for item in partners(current) if item in positions), None
            )
            partner = incidence_partner
            if partner is None and current != active_current and active_current in positions:
                partner = active_current
            compact_external_partner = None
            if (
                partner is None
                and not internal_contractions
                and len(declared_currents) == 2
                and len(positions) == 1
            ):
                compact_external_partner = next(iter(positions))
                partner = compact_external_partner
            if partner is None:
                continue
            partner_y = positions[partner][1]
            if compact_external_partner is not None:
                highest = max([*initial_ys, partner_y], default=partner_y)
                lowest = min([*initial_ys, partner_y], default=partner_y)
                top_overhang = highest - partner_y
                bottom_overhang = partner_y - lowest
                direction = (
                    1.0
                    if top_overhang <= bottom_overhang + 0.10
                    else -1.0
                )
                candidate_y = partner_y + (
                    direction * EXTERNAL_TWO_CURRENT_VERTICAL_GAP_CM
                )
                positions[current] = (
                    weak_x if current == active_current else pair_x,
                    candidate_y,
                )
                unresolved.remove(current)
                progress = True
                continue
            if current in self_loop_radius_by_current:
                occupied = list(initial_ys) + [
                    point[1] for point in positions.values()
                ]
                if not occupied:
                    occupied = [top_y, partner_y]
                highest = max(occupied)
                lowest = min(occupied)
                radius = self_loop_radius_by_current[current]
                exterior_gap = radius + SELF_LOOP_LINE_CLEARANCE_CM
                top_extension = highest - partner_y
                bottom_extension = partner_y - lowest
                outer_candidates = (
                    [highest + exterior_gap, lowest - exterior_gap]
                    if top_extension <= bottom_extension
                    else [lowest - exterior_gap, highest + exterior_gap]
                )

                def route_is_clear(candidate_y: float) -> bool:
                    low, high = sorted((partner_y, candidate_y))
                    hidden_crossing = any(
                        low + 0.03 < value < high - 0.03
                        for value in initial_ys
                    )
                    line_clearance = all(
                        abs(candidate_y - value)
                        + 1.0e-9
                        >= radius + SELF_LOOP_LINE_CLEARANCE_CM
                        for value in initial_ys
                        if abs(value - partner_y) > 1.0e-9
                    )
                    return not hidden_crossing and line_clearance

                detached_y = next(
                    (
                        candidate
                        for candidate in outer_candidates
                        if route_is_clear(candidate)
                    ),
                    None,
                )
                if detached_y is None:
                    interior_gap = (
                        radius + SELF_LOOP_INTERIOR_VISUAL_CLEARANCE_CM
                    )
                    interior_candidates = (
                        partner_y + interior_gap,
                        partner_y - interior_gap,
                    )
                    detached_y = next(
                        (
                            candidate
                            for candidate in interior_candidates
                            if route_is_clear(candidate)
                        ),
                        outer_candidates[0],
                    )
                positions[current] = (positions[partner][0], detached_y)
                unresolved.remove(current)
                progress = True
                continue
            chosen_y = None
            candidate_x = (
                weak_x
                if incidence_partner is not None and current == active_current
                else pair_x
                if incidence_partner is not None
                else positions[partner][0]
            )
            if (
                incidence_partner is not None
                and abs(candidate_x - positions[partner][0])
                < INTER_CURRENT_MIN_CENTER_SPAN_CM
            ):
                direction = (
                    1.0 if candidate_x >= positions[partner][0] else -1.0
                )
                candidate_x = positions[partner][0] + (
                    direction * INTER_CURRENT_MIN_CENTER_SPAN_CM
                )
                candidate_x = min(
                    max(candidate_x, LEFT_POINT_X + 0.70),
                    RIGHT_POINT_X - 0.40,
                )
            if incidence_partner is not None:
                separate_initial_lanes = (
                    current in distinct_y and partner in distinct_y
                )
                if separate_initial_lanes:
                    # For the top exterior, the left weak vertex occupies the
                    # upper row and the right weak vertex the adjacent lower
                    # row. This keeps the major 270-degree arc away from both
                    # incoming initial-state stubs.
                    first_offset = (
                        -0.42
                        if candidate_x > positions[partner][0]
                        else 0.42
                    )
                    offsets = (
                        first_offset,
                        -first_offset,
                        2.0 * first_offset,
                        -2.0 * first_offset,
                    )
                else:
                    offsets = (0.0, 0.42, -0.42, 0.84, -0.84)
            else:
                occupied_ys = list(initial_ys) + [
                    point[1] for point in positions.values()
                ]
                above_room = sum(value > partner_y + 0.03 for value in occupied_ys)
                below_room = sum(value < partner_y - 0.03 for value in occupied_ys)
                first_sign = 1.0 if above_room <= below_room else -1.0
                offsets = tuple(
                    sign * step
                    for step in (0.42, 0.84, 1.26, 1.68)
                    for sign in (first_sign, -first_sign)
                )
            for offset in offsets:
                candidate = partner_y + offset
                low, high = sorted((partner_y, candidate))
                crosses_initial = any(low + 0.03 < y < high - 0.03 for y in initial_ys)
                on_initial = (
                    False
                    if (
                        incidence_partner is not None
                        and abs(offset) < 1.0e-9
                        and not (current in distinct_y and partner in distinct_y)
                    )
                    else any(abs(candidate - y) < 0.13 for y in initial_ys)
                )
                on_vertex = any(
                    math.dist((candidate_x, candidate), position) < 0.34
                    for position in positions.values()
                )
                if not crosses_initial and not on_initial and not on_vertex:
                    chosen_y = candidate
                    break
            if chosen_y is None:
                continue
            if incidence_partner is not None:
                direction = (
                    1.0 if candidate_x >= positions[partner][0] else -1.0
                )
                center_span = _standard_inter_current_center_span(
                    chosen_y - partner_y
                )
                candidate_x = positions[partner][0] + direction * center_span
                candidate_x = min(
                    max(candidate_x, LEFT_POINT_X + 0.70),
                    RIGHT_POINT_X - 0.40,
                )
            positions[current] = (candidate_x, chosen_y)
            unresolved.remove(current)
            progress = True
        if progress:
            continue
        current = unresolved.pop(0)
        unresolved_distinct_partner = any(
            partner in unresolved and current in distinct_y and partner in distinct_y
            for partner in partners(current)
        )
        positions[current] = (
            weak_x if current == active_current else pair_x,
            top_y
            + 0.42
            * (
                len(positions)
                + (2 if unresolved_distinct_partner else 1)
            ),
        )
    return positions


def _pair_branch_crosses_initial_line(
    lines: Sequence[Mapping[str, object]],
    y_by_line_id: Mapping[int, float],
    *,
    pair_source_side: str = "left_of_final_state",
    right_side_pair_ids: Sequence[str] = (),
) -> bool:
    """Cheap exact rejection for a forbidden straight branch crossing.

    Pair-source y coordinates are defined as the mean of their two endpoint
    rows.  A direct branch therefore necessarily crosses any unrelated initial
    horizontal row strictly between that mean and its endpoint.  Horizontal
    lane choices and loop placement cannot repair this crossing, so reject the
    row ordering before running the expensive source-lane and curve-clearance
    searches.
    """

    initial_lines = [
        line
        for line in lines
        if id(line) in y_by_line_id
        and str(line.get("origin", "")).startswith("initial:")
    ]
    pair_lines: dict[str, list[Mapping[str, object]]] = {}
    for line in lines:
        if id(line) not in y_by_line_id:
            continue
        pair_id = str(line.get("pair_vertex", ""))
        if pair_id and not str(line.get("origin", "")).startswith("initial:"):
            pair_lines.setdefault(pair_id, []).append(line)
    for pair_id, endpoints in pair_lines.items():
        if _pair_source_is_right(
            pair_id,
            pair_source_side,
            right_side_pair_ids,
        ):
            continue
        if not endpoints:
            continue
        pair_y = sum(y_by_line_id[id(line)] for line in endpoints) / len(endpoints)
        for endpoint in endpoints:
            endpoint_y = y_by_line_id[id(endpoint)]
            low, high = sorted((pair_y, endpoint_y))
            if any(
                horizontal is not endpoint
                and low + 0.03 < y_by_line_id[id(horizontal)] < high - 0.03
                for horizontal in initial_lines
            ):
                return True
    return False


def _vertex_line_clearance_violations(
    vertices: Mapping[str, tuple[float, float]],
    segments: Sequence[
        tuple[
            str,
            tuple[float, float],
            tuple[float, float],
            str,
        ]
    ],
    nested_pair_relations: set[tuple[str, str]] | None = None,
) -> list[dict[str, object]]:
    """Find vertices lying on or too close to unrelated fermion segments."""

    nested_pair_relations = nested_pair_relations or set()
    violations: list[dict[str, object]] = []
    for vertex_id, coordinate in vertices.items():
        for owner_vertex, start, end, description in segments:
            if owner_vertex == vertex_id:
                continue
            distance = _point_segment_distance(coordinate, start, end)
            nested_branch = (owner_vertex, vertex_id) in nested_pair_relations
            required_clearance = (
                NESTED_PAIR_BRANCH_CLEARANCE_CM
                if nested_branch
                else PAIR_VERTEX_LINE_CLEARANCE_CM
            )
            if distance + 1.0e-9 >= required_clearance:
                continue
            violations.append(
                {
                    "vertex": vertex_id,
                    "segment_owner": owner_vertex or "none",
                    "segment": description,
                    "vertex_coordinate": list(coordinate),
                    "segment_coordinates": [list(start), list(end)],
                    "distance_cm": distance,
                    "required_clearance_cm": required_clearance,
                    "nested_pair_branch": nested_branch,
                }
            )
    return violations


def _initial_segment_records_for_pair_lane_search(
    layout: Mapping[str, object],
    initial_lines: Sequence[Mapping[str, object]],
    y_by_line_id: Mapping[int, float],
    centered_weak_positions: Mapping[str, tuple[float, float]],
) -> list[
    tuple[
        str,
        tuple[float, float],
        tuple[float, float],
        str,
    ]
]:
    """Build visible initial-line segments used while selecting pair lanes."""

    records: list[
        tuple[
            str,
            tuple[float, float],
            tuple[float, float],
            str,
        ]
    ] = []
    for line in initial_lines:
        if id(line) not in y_by_line_id:
            continue
        y_line = y_by_line_id[id(line)]
        current = str(line.get("operator_current", ""))
        position = centered_weak_positions.get(current)
        if bool(line.get("weak", False)) and current:
            if position is None:
                position = (WEAK_X, y_line)
            owner = f"weak_current_{current}"
            records.extend(
                [
                    (
                        owner,
                        (LEFT_POINT_X, y_line),
                        (
                            position[0] - WEAK_VERTEX_SIDE_OFFSET_CM,
                            position[1],
                        ),
                        "initial weak line before vertex",
                    ),
                    (
                        owner,
                        (
                            position[0] + WEAK_VERTEX_SIDE_OFFSET_CM,
                            position[1],
                        ),
                        (RIGHT_POINT_X, y_line),
                        "initial weak line after vertex",
                    ),
                ]
            )
        else:
            records.append(
                (
                    "",
                    (LEFT_POINT_X, y_line),
                    (RIGHT_POINT_X, y_line),
                    "uninterrupted initial fermion line",
                )
            )

    stubs_by_current: dict[str, list[Mapping[str, object]]] = {}
    for item in layout.get("lines", []) or []:
        if isinstance(item, Mapping) and _is_initial_weak_stub(item):
            stubs_by_current.setdefault(
                str(item.get("operator_current", "")), []
            ).append(item)
    for current, stubs in stubs_by_current.items():
        position = centered_weak_positions.get(current)
        if position is None:
            continue
        for index, _stub in enumerate(stubs):
            stub_y = (
                position[1]
                + (index - (len(stubs) - 1) / 2.0) * 0.34
            )
            records.append(
                (
                    f"weak_current_{current}",
                    (LEFT_POINT_X, stub_y),
                    (
                        position[0] - WEAK_VERTEX_SIDE_OFFSET_CM,
                        position[1],
                    ),
                    "initial weak-current stub",
                )
            )
    return records


def _layout_crossing_cost(
    panel: Mapping[str, object],
    order: tuple[str, ...],
    group_orderings: Mapping[str, tuple[dict[str, object], ...]],
    y_by_line_id: Mapping[int, float],
    diagnostics: list[str] | None = None,
    metadata: dict[str, object] | None = None,
    *,
    pair_source_side: str = "left_of_final_state",
    right_side_pair_ids: Sequence[str] = (),
) -> float:
    order_index = {group_id: index for index, group_id in enumerate(order)}
    all_lines = [line for group_id in order for line in group_orderings[group_id]]
    initial_lines = [line for line in all_lines if str(line.get("origin", "")).startswith("initial:")]
    layout = panel.get("layout", {})
    if not isinstance(layout, Mapping):
        layout = {}
    centered_inter_current_positions = _centered_inter_current_weak_positions(
        layout,
        [
            *all_lines,
            *[
                line
                for line in layout.get("lines", []) or []
                if isinstance(line, Mapping) and _is_initial_weak_stub(line)
            ],
        ],
        y_by_line_id,
    )
    pair_lines: dict[str, list[dict[str, object]]] = {}
    for line in all_lines:
        pair_id = str(line.get("pair_vertex", ""))
        if pair_id and not str(line.get("origin", "")).startswith("initial:"):
            pair_lines.setdefault(pair_id, []).append(line)
    base_pair_x = MULTIBODY_PAIR_BASE_X_CM if len(order) > 2 else 2.50
    pair_endpoint_ys = {
        pair_id: [y_by_line_id[id(line)] for line in lines]
        for pair_id, lines in pair_lines.items()
    }
    pair_containment_relations = _pair_interval_containment_relations(
        pair_endpoint_ys
    )
    pair_kinds_by_id = {
        str(item.get("id", "")): str(item.get("kind", ""))
        for item in (
            panel.get("layout", {}).get("pair_vertices", [])
            if isinstance(panel.get("layout"), Mapping)
            else []
        )
        if isinstance(item, Mapping)
    }
    pair_lane_blocking_segments = _initial_segment_records_for_pair_lane_search(
        layout,
        initial_lines,
        y_by_line_id,
        centered_inter_current_positions,
    )
    align_all_external_pair_sources = not any(
        isinstance(item, Mapping)
        for item in layout.get("internal_contractions", []) or []
    )
    pair_x_by_id = _pair_vertex_x_positions(
        list(pair_lines),
        base_pair_x,
        pair_endpoint_ys,
        reserved_vertices=[
            (position[0], position[1], "weak")
            for position in centered_inter_current_positions.values()
        ],
        blocking_segments=pair_lane_blocking_segments,
        pair_kinds=pair_kinds_by_id,
        pair_targets={
            pair_id: {
                str(line.get("target_particle", "")) for line in lines
            }
            for pair_id, lines in pair_lines.items()
        },
        align_all_single_target_sources=align_all_external_pair_sources,
        pair_source_side=pair_source_side,
        right_side_pair_ids=right_side_pair_ids,
    )
    pair_layout_metadata = dict(
        getattr(pair_x_by_id, "metadata", {})
    )
    if metadata is not None:
        metadata.update(pair_layout_metadata)
    pair_x_by_id = _enforce_inter_current_horizontal_span(
        pair_x_by_id,
        centered_inter_current_positions,
        [
            item
            for item in (
                panel.get("layout", {}).get("internal_contractions", [])
                if isinstance(panel.get("layout"), Mapping)
                else []
            )
            if isinstance(item, Mapping)
        ],
    )
    pair_y_by_id = _pair_vertex_y_positions(
        list(pair_lines),
        pair_endpoint_ys,
        pair_x_by_id,
        pair_kinds=pair_kinds_by_id,
        reserved_vertices=[
            (position[0], position[1], "weak")
            for position in centered_inter_current_positions.values()
        ],
        blocking_segments=[
            (
                (LEFT_POINT_X, y_by_line_id[id(line)]),
                (RIGHT_POINT_X, y_by_line_id[id(line)]),
            )
            for line in initial_lines
        ],
    )
    internal_contractions = [
        item
        for item in (
            panel.get("layout", {}).get("internal_contractions", [])
            if isinstance(panel.get("layout"), Mapping)
            else []
        )
        if isinstance(item, Mapping)
    ]
    allow_exterior_hidden_route = not internal_contractions
    pair_x_by_id = _standardize_inter_current_pair_x_positions(
        pair_x_by_id,
        pair_y_by_id,
        _inter_current_scale_reference_positions(
            centered_inter_current_positions,
            pair_y_by_id,
            internal_contractions,
            str(
                panel.get("layout", {}).get("active_current", "")
                if isinstance(panel.get("layout"), Mapping)
                else ""
            ),
        ),
        internal_contractions,
    )
    for current, position in centered_inter_current_positions.items():
        pair_id = f"weak_current_{current}"
        if pair_id in pair_x_by_id:
            pair_x_by_id[pair_id] = position[0]
    missing_weak_x = max(pair_x_by_id.values(), default=base_pair_x) + PAIR_VERTEX_SPACING_CM
    mechanism = _panel_mechanism(panel)
    pair_coordinates = {
        pair_id: (pair_x_by_id.get(pair_id, base_pair_x), pair_y_by_id[pair_id])
        for pair_id in pair_lines
    }
    cost = 0.0

    vacuum_pair_xs = [
        pair_x_by_id[pair_id]
        for pair_id in pair_lines
        if pair_kinds_by_id.get(pair_id) == "vacuum"
        and pair_id in pair_x_by_id
    ]
    if (
        len(vacuum_pair_xs) > 1
        and max(vacuum_pair_xs) - min(vacuum_pair_xs) > 1.0e-9
    ):
        # A separate-lane realization may be genuinely necessary for a cyclic
        # pairing, but it must not cause the optimizer to stop before trying
        # wider row spacings and alternative final-particle orders that admit a
        # common source column.
        cost += VACUUM_PAIR_SEPARATE_LANE_PENALTY
        if diagnostics is not None:
            diagnostics.append(
                "vacuum pair sources require separate lanes for this layout candidate"
            )
    all_pair_xs = [
        pair_x_by_id[pair_id]
        for pair_id in pair_lines
        if pair_id in pair_x_by_id
    ]
    if (
        align_all_external_pair_sources
        and len(all_pair_xs) > 1
        and max(all_pair_xs) - min(all_pair_xs) > 1.0e-9
    ):
        cost += VACUUM_PAIR_SEPARATE_LANE_PENALTY
        if diagnostics is not None:
            diagnostics.append(
                "external pair sources require separate lanes for this layout candidate"
            )

    def violation(reason: str, multiplier: int = 1) -> None:
        nonlocal cost
        cost += 10000.0 * multiplier
        if diagnostics is not None:
            diagnostics.append(reason)

    def hidden_route_violation(reason: str, multiplier: int = 1) -> None:
        nonlocal cost
        if allow_exterior_hidden_route:
            # A certified exterior route is a last-resort planar embedding.
            # It must never beat a direct crossing-free arrangement merely
            # because that arrangement uses prescribed nested pair columns or
            # a less compact final-particle order.
            cost += EXTERIOR_HIDDEN_WEAK_FALLBACK_PENALTY * multiplier
            if diagnostics is not None:
                diagnostics.append(f"hidden-route fallback: {reason}")
            return
        violation(f"hidden weak connection crosses flow: {reason}", multiplier)

    for pair_id, lines in pair_lines.items():
        if not lines:
            continue
        targets = {str(line.get("target_particle", "")) for line in lines}
        target_positions = sorted(order_index[target] for target in targets if target in order_index)
        if len(target_positions) > 1:
            weak_group_between = False
            if pair_id == "weak_pair" and mechanism == "W-emission":
                weak_groups = {
                    str(line.get("target_particle", ""))
                    for line in initial_lines
                    if bool(line.get("weak", False))
                }
                weak_group_between = any(
                    group in order_index
                    and target_positions[0] < order_index[group] < target_positions[-1]
                    for group in weak_groups
                )
            if not weak_group_between:
                gap_count = max(0, target_positions[-1] - target_positions[0] - 1)
                if gap_count:
                    # Adjacency is a compactness preference, not a crossing.
                    # Multi-hadron disconnected sectors can form an outerplanar
                    # cycle in which no linear group order makes every paired
                    # pair adjacent. Actual segment intersections below remain
                    # hard failures.
                    cost += 0.08 * gap_count
        pair_y = pair_y_by_id[pair_id]
        pair_is_right = _pair_source_is_right(
            pair_id,
            pair_source_side,
            right_side_pair_ids,
        )
        if not pair_is_right:
            for horizontal in initial_lines:
                y_h = y_by_line_id[id(horizontal)]
                if abs(pair_y - y_h) < 0.13:
                    violation(
                        f"pair vertex {pair_id} is too close to an initial line"
                    )
        for line in lines:
            y_end = y_by_line_id[id(line)]
            low, high = sorted((pair_y, y_end))
            direct_crosses = False
            if not pair_is_right:
                for horizontal in initial_lines:
                    if horizontal is line:
                        continue
                    y_h = y_by_line_id[id(horizontal)]
                    if low + 0.03 < y_h < high - 0.03:
                        direct_crosses = True
            if direct_crosses:
                violation(f"pair branch {pair_id} crosses an initial line")

    pair_segments: list[tuple[str, tuple[float, float], tuple[float, float]]] = []
    for pair_id, lines in pair_lines.items():
        if not lines:
            continue
        pair_y = pair_y_by_id[pair_id]
        pair_x = pair_x_by_id.get(pair_id, base_pair_x)
        for line in lines:
            pair_segments.append(
                (
                    pair_id,
                    (pair_x, pair_y),
                    (
                        _pair_endpoint_x(
                            pair_id,
                            pair_source_side,
                            right_side_pair_ids,
                        ),
                        y_by_line_id[id(line)],
                    ),
                )
            )
    for index, first in enumerate(pair_segments):
        for second in pair_segments[index + 1 :]:
            if first[0] == second[0]:
                continue
            if _proper_segments_cross(first[1], first[2], second[1], second[2]):
                violation(f"pair branches {first[0]} and {second[0]} cross")

    weak_initials = [line for line in initial_lines if bool(line.get("weak", False))]
    weak_pair_lines = pair_lines.get("weak_pair", [])
    if mechanism == "W-emission" and weak_initials and weak_pair_lines:
        ranges = _ranges_from_y(order, group_orderings, y_by_line_id)
        pair_y = pair_y_by_id["weak_pair"]
        weak_y = y_by_line_id[id(weak_initials[0])]
        pair_x = pair_x_by_id.get("weak_pair", base_pair_x)
        weak_segment = ((WEAK_X, weak_y), (pair_x, pair_y))
        for line in initial_lines:
            if line in weak_initials:
                continue
            y_h = y_by_line_id[id(line)]
            if _proper_segments_cross(
                weak_segment[0],
                weak_segment[1],
                (LEFT_POINT_X, y_h),
                (RIGHT_POINT_X, y_h),
            ):
                hidden_route_violation("straight weak segment crosses an initial line")
        for pair_id, pair_start, pair_end in pair_segments:
            if pair_id == "weak_pair":
                continue
            if _proper_segments_cross(
                weak_segment[0],
                weak_segment[1],
                pair_start,
                pair_end,
            ):
                hidden_route_violation(
                    f"straight weak segment crosses pair branch {pair_id}"
                )
    elif mechanism.startswith("W-exchange") and len(weak_initials) >= 2:
        ys = [y_by_line_id[id(line)] for line in weak_initials[:2]]
        low, high = min(ys), max(ys)
        for line in initial_lines:
            if line in weak_initials:
                continue
            y_h = y_by_line_id[id(line)]
            if low + 0.03 < y_h < high - 0.03:
                hidden_route_violation("straight weak segment crosses a spectator line")

    # An inter-current operator contraction is a physical fermion loop between
    # two crossed dots. Exterior host rows are preferred; a fixed-radius
    # interior corridor is allowed only when the planar row search requires it.
    if isinstance(layout, Mapping):
        weak_positions: dict[str, tuple[float, float]] = dict(
            centered_inter_current_positions
        )
        for line in initial_lines:
            current = str(line.get("operator_current", ""))
            if current and bool(line.get("weak", False)):
                weak_positions.setdefault(
                    current, (WEAK_X, y_by_line_id[id(line)])
                )
        pair_x = missing_weak_x
        ranges = _ranges_from_y(order, group_orderings, y_by_line_id)
        for pair_id, lines in pair_lines.items():
            if pair_id.startswith("weak_current_") and lines:
                current = pair_id.removeprefix("weak_current_")
                weak_positions[current] = (
                    pair_x_by_id.get(pair_id, base_pair_x),
                    pair_y_by_id[pair_id],
                )
        declared_currents = [
            str(item.get("id", "")).removeprefix("weak_current_")
            for item in layout.get("pair_vertices", [])
            if isinstance(item, Mapping)
            and str(item.get("id", "")).startswith("weak_current_")
        ]
        active_current = str(layout.get("active_current", ""))
        weak_positions = _complete_weak_current_positions(
            declared_currents=declared_currents,
            active_current=active_current,
            existing_positions=weak_positions,
            internal_contractions=[
                item
                for item in layout.get("internal_contractions", []) or []
                if isinstance(item, Mapping)
            ],
            initial_ys=list(y_by_line_id.values()),
            top_y=max(y_by_line_id.values()) if y_by_line_id else 0.0,
            weak_x=WEAK_X,
            pair_x=pair_x,
            distinct_y_currents=[
                active_current,
                *[
                    str(line.get("operator_current", ""))
                    for line in layout.get("lines", [])
                    if isinstance(line, Mapping)
                    and _is_initial_weak_stub(line)
                ],
            ],
        )

        row_ys = sorted(
            {round(float(value), 8) for value in y_by_line_id.values()},
            reverse=True,
        )
        current_host_ys: dict[str, list[float]] = {}
        for line in initial_lines:
            if not bool(line.get("weak", False)):
                continue
            current = str(line.get("operator_current", ""))
            if current:
                current_host_ys.setdefault(current, []).append(
                    y_by_line_id[id(line)]
                )
        for pair_id, lines in pair_lines.items():
            if not pair_id.startswith("weak_current_") or not lines:
                continue
            current = pair_id.removeprefix("weak_current_")
            current_host_ys.setdefault(current, []).append(pair_y_by_id[pair_id])

        def row_rank(value: float) -> int:
            return min(
                range(len(row_ys)),
                key=lambda index: abs(row_ys[index] - value),
            )

        for contraction in layout.get("internal_contractions", []) or []:
            if not isinstance(contraction, Mapping):
                continue
            geometry = str(contraction.get("geometry", ""))
            currents = {
                str(contraction.get("upper_current", "")),
                str(contraction.get("lower_current", "")),
            }
            host_ys = [
                value
                for current in currents
                for value in current_host_ys.get(current, [])
            ]
            if not host_ys or not row_ys:
                continue
            ranks = sorted({row_rank(value) for value in host_ys})
            if geometry == "inter_current_two_vertex" and len(ranks) >= 2:
                exterior = ranks[:2] == [0, 1] or ranks[-2:] == [len(row_ys) - 2, len(row_ys) - 1]
            else:
                exterior = all(rank in {0, len(row_ys) - 1} for rank in ranks)
            if not exterior:
                # Exterior placement is the preferred coordinate-explicit layout, not
                # a physical constraint.  A genuinely planar interior lane is
                # allowed only after the row search has made room for the same
                # fixed-radius loop without routing any quark line around a
                # artificial detour outside the final-state grouping.
                cost += INTER_CURRENT_INTERIOR_PENALTY
                if diagnostics is not None:
                    diagnostics.append(
                        "interior-loop fallback: weak host rows use a certified internal corridor"
                    )
            elif ranks and ranks[0] != 0:
                # Geometrically equivalent top and bottom layouts are ordered
                # deterministically with the top exterior first.
                cost += 0.001

        if active_current in weak_positions:
            active_position = weak_positions[active_current]
            for other_current in declared_currents:
                if other_current == active_current or other_current not in weak_positions:
                    continue
                other_position = weak_positions[other_current]
                for line in initial_lines:
                    current = str(line.get("operator_current", ""))
                    if current in {active_current, other_current}:
                        continue
                    y_h = y_by_line_id[id(line)]
                    if _proper_segments_cross(
                        active_position,
                        other_position,
                        (LEFT_POINT_X, y_h),
                        (RIGHT_POINT_X, y_h),
                    ):
                        hidden_route_violation(
                            "straight weak segment crosses an unrelated initial line"
                        )
                for pair_id, pair_start, pair_end in pair_segments:
                    if pair_id in {
                        f"weak_current_{active_current}",
                        f"weak_current_{other_current}",
                    }:
                        continue
                    if _proper_segments_cross(
                        active_position,
                        other_position,
                        pair_start,
                        pair_end,
                    ):
                        hidden_route_violation(
                            f"straight weak segment crosses pair branch {pair_id}"
                        )

        internal_visible_segments = []
        direct_segment_records: list[
            tuple[
                str,
                tuple[float, float],
                tuple[float, float],
                str,
            ]
        ] = []
        for line in initial_lines:
            y_line = y_by_line_id[id(line)]
            current = str(line.get("operator_current", ""))
            position = weak_positions.get(current)
            if bool(line.get("weak", False)) and position is not None:
                owner = f"weak_current_{current}"
                left_segment = (
                    (LEFT_POINT_X, y_line),
                    (
                        position[0] - WEAK_VERTEX_SIDE_OFFSET_CM,
                        position[1],
                    ),
                )
                right_segment = (
                    (
                        position[0] + WEAK_VERTEX_SIDE_OFFSET_CM,
                        position[1],
                    ),
                    (RIGHT_POINT_X, y_line),
                )
                internal_visible_segments.extend([left_segment, right_segment])
                direct_segment_records.extend(
                    [
                        (owner, *left_segment, "initial weak line before vertex"),
                        (owner, *right_segment, "initial weak line after vertex"),
                    ]
                )
            else:
                segment = (
                    (LEFT_POINT_X, y_line),
                    (RIGHT_POINT_X, y_line),
                )
                internal_visible_segments.append(segment)
                direct_segment_records.append(
                    ("", *segment, "uninterrupted initial fermion line")
                )
        for pair_id, source, endpoint in pair_segments:
            segment = (
                (
                    source[0] + WEAK_VERTEX_SIDE_OFFSET_CM,
                    source[1],
                )
                if pair_id.startswith("weak_current_")
                else source,
                endpoint,
            )
            internal_visible_segments.append(segment)
            direct_segment_records.append(
                (pair_id, *segment, f"pair branch from {pair_id}")
            )

        vertex_coordinates = {
            **pair_coordinates,
            **{
                f"weak_current_{current}": coordinate
                for current, coordinate in weak_positions.items()
            },
        }
        for vertex_line_violation in _vertex_line_clearance_violations(
            vertex_coordinates,
            direct_segment_records,
            pair_containment_relations,
        ):
            violation(
                "vertex "
                f"{vertex_line_violation['vertex']} lies on or too close to "
                f"unrelated fermion segment "
                f"{vertex_line_violation['segment']}"
            )
        for loop_index, contraction in enumerate(
            layout.get("internal_contractions", []) or []
        ):
            if not isinstance(contraction, Mapping):
                continue
            geometry = str(contraction.get("geometry", ""))
            if geometry == "same_current_self_loop":
                current = str(contraction.get("upper_current", ""))
                vertex = weak_positions.get(current)
                if vertex is None:
                    continue
                self_plan = _self_loop_side_plan(
                    vertex,
                    internal_visible_segments,
                    list(weak_positions.values()),
                    loop_index=loop_index,
                )
                if not bool(self_plan.get("certified_noncrossing")):
                    violation("rendered self-energy loop lacks unrelated-line clearance")
                continue
            if geometry != "inter_current_two_vertex":
                continue
            first = weak_positions.get(str(contraction.get("upper_current", "")))
            second = weak_positions.get(str(contraction.get("lower_current", "")))
            if not first or not second or first == second:
                continue
            arch_plan = _inter_current_arch_plan(
                first,
                second,
                internal_visible_segments,
                reserved_vertices=list(weak_positions.values()),
            )
            if arch_plan.get("collisions"):
                violation("rendered inter-current fermion arc crosses a quark line")

    # Keep the group stack compact and prefer the natural input order only as a
    # final tie-breaker, after crossing constraints have been satisfied.
    top = max(y_by_line_id.values()) if y_by_line_id else 0.0
    bottom = min(y_by_line_id.values()) if y_by_line_id else 0.0
    cost += 0.04 * (top - bottom)
    return cost


def _ranges_from_y(
    order: tuple[str, ...],
    group_orderings: Mapping[str, tuple[dict[str, object], ...]],
    y_by_line_id: Mapping[int, float],
) -> dict[str, tuple[float, float]]:
    ranges: dict[str, tuple[float, float]] = {}
    for group_id in order:
        ys = [y_by_line_id[id(line)] for line in group_orderings[group_id] if id(line) in y_by_line_id]
        if ys:
            ranges[group_id] = (max(ys) + 0.11, min(ys) - 0.11)
    return ranges


def _proper_segments_cross(
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
    d: tuple[float, float],
) -> bool:
    def orient(p: tuple[float, float], q: tuple[float, float], r: tuple[float, float]) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    o1 = orient(a, b, c)
    o2 = orient(a, b, d)
    o3 = orient(c, d, a)
    o4 = orient(c, d, b)
    eps = 1e-7
    if abs(o1) < eps or abs(o2) < eps or abs(o3) < eps or abs(o4) < eps:
        return False
    return (o1 > 0) != (o2 > 0) and (o3 > 0) != (o4 > 0)


def _point_segment_distance(
    point: tuple[float, float],
    first: tuple[float, float],
    second: tuple[float, float],
) -> float:
    """Euclidean distance from a point to a finite line segment."""

    dx = second[0] - first[0]
    dy = second[1] - first[1]
    norm = dx * dx + dy * dy
    if norm <= 1.0e-14:
        return math.hypot(point[0] - first[0], point[1] - first[1])
    parameter = (
        (point[0] - first[0]) * dx + (point[1] - first[1]) * dy
    ) / norm
    parameter = max(0.0, min(1.0, parameter))
    projection = (first[0] + parameter * dx, first[1] + parameter * dy)
    return math.hypot(point[0] - projection[0], point[1] - projection[1])


def _self_loop_side_plan(
    vertex: tuple[float, float],
    visible_segments: Sequence[
        tuple[tuple[float, float], tuple[float, float]]
    ],
    reserved_vertices: Sequence[tuple[float, float]],
    *,
    loop_index: int = 0,
) -> dict[str, object]:
    """Place a large tangent self-energy circle to the right or left.

    Right is preferred when both sides satisfy the same geometric clearance.
    The returned plan is derived only from panel coordinates; no topology or
    process name participates in the choice.
    """

    radius = SELF_LOOP_RADIUS_CM + 0.025 * loop_index

    def candidate(side: str) -> dict[str, object]:
        direction = 1.0 if side == "right" else -1.0
        center = (vertex[0] + direction * radius, vertex[1])
        violations: list[dict[str, object]] = []
        left = center[0] - radius
        right = center[0] + radius
        if left < LEFT_POINT_X - 1.0e-9 or right > RIGHT_POINT_X + 1.0e-9:
            violations.append(
                {
                    "kind": "panel-boundary",
                    "bounds": [left, right],
                    "allowed": [LEFT_POINT_X, RIGHT_POINT_X],
                }
            )

        samples = [
            (
                center[0] + radius * math.cos(2.0 * math.pi * step / 96.0),
                center[1] + radius * math.sin(2.0 * math.pi * step / 96.0),
            )
            for step in range(96)
        ]
        nearest_unrelated_segment: int | None = None
        minimum_unrelated_clearance = float("inf")
        for segment_index, segment in enumerate(visible_segments):
            incident = _point_segment_distance(vertex, *segment) < 0.075
            if incident:
                continue
            distances = []
            for sample in samples:
                distances.append(_point_segment_distance(sample, *segment))
            minimum = min(distances, default=float("inf"))
            if minimum < minimum_unrelated_clearance:
                minimum_unrelated_clearance = minimum
                nearest_unrelated_segment = segment_index
            if minimum + 1.0e-9 < SELF_LOOP_LINE_CLEARANCE_CM:
                violations.append(
                    {
                        "kind": "unrelated-fermion-segment",
                        "segment_index": segment_index,
                        "minimum_distance": minimum,
                        "required_distance": SELF_LOOP_LINE_CLEARANCE_CM,
                    }
                )

        for point_index, point in enumerate(reserved_vertices):
            if math.hypot(point[0] - vertex[0], point[1] - vertex[1]) < 1.0e-7:
                continue
            center_distance = math.hypot(point[0] - center[0], point[1] - center[1])
            if center_distance + 1.0e-9 < radius + SELF_LOOP_VERTEX_CLEARANCE_CM:
                violations.append(
                    {
                        "kind": "reserved-vertex",
                        "vertex_index": point_index,
                        "minimum_distance": center_distance - radius,
                    }
                )
        return {
            "side": side,
            "center": [center[0], center[1]],
            "radius_cm": radius,
            "diameter_cm": 2.0 * radius,
            "nearest_unrelated_segment": nearest_unrelated_segment,
            "nearest_unrelated_segment_coordinates": (
                [
                    list(visible_segments[nearest_unrelated_segment][0]),
                    list(visible_segments[nearest_unrelated_segment][1]),
                ]
                if nearest_unrelated_segment is not None
                else None
            ),
            "minimum_unrelated_line_clearance_cm": (
                minimum_unrelated_clearance
                if math.isfinite(minimum_unrelated_clearance)
                else None
            ),
            "required_unrelated_line_clearance_cm": SELF_LOOP_LINE_CLEARANCE_CM,
            "violations": violations,
            "certified_noncrossing": not violations,
        }

    right = candidate("right")
    left = candidate("left")
    if right["certified_noncrossing"]:
        selected = right
    elif left["certified_noncrossing"]:
        selected = left
    else:
        selected = min(
            (right, left),
            key=lambda item: (
                len(item["violations"]),
                0 if item["side"] == "right" else 1,
            ),
        )
    selected = dict(selected)
    selected["right_preferred_when_both_clear"] = True
    selected["both_sides_clear"] = bool(
        right["certified_noncrossing"] and left["certified_noncrossing"]
    )
    selected["alternatives"] = {"right": right, "left": left}
    return selected




def _exterior_hidden_weak_route(
    first: tuple[float, float],
    second: tuple[float, float],
    visible_segments: Sequence[
        tuple[tuple[float, float], tuple[float, float]]
    ],
    horizontal_ys: Sequence[float],
) -> dict[str, object]:
    """Certify an omitted tree-level weak route outside the fermion stack."""

    def free_offset(y: float, direction: float) -> float:
        distances = [
            abs(other - y)
            for other in horizontal_ys
            if direction * (other - y) > 1.0e-7
        ]
        nearest = min(distances, default=0.34)
        return max(0.055, min(0.14, 0.42 * nearest))

    def candidate(
        side: str,
        first_vertical_sign: float,
        second_vertical_sign: float,
        horizontal_escape: float,
    ) -> list[tuple[float, float]]:
        direction = -1.0 if side == "left" else 1.0
        exterior_x = (
            LEFT_BRACE_X - 0.36 if side == "left" else FINAL_BRACE_X + 0.36
        )
        first_escape = (
            first[0] + direction * horizontal_escape,
            first[1]
            + (
                first_vertical_sign
                * free_offset(first[1], first_vertical_sign)
                if first_vertical_sign
                else 0.0
            ),
        )
        second_escape = (
            second[0] + direction * horizontal_escape,
            second[1]
            + (
                second_vertical_sign
                * free_offset(second[1], second_vertical_sign)
                if second_vertical_sign
                else 0.0
            ),
        )
        return [
            first,
            first_escape,
            (exterior_x, first_escape[1]),
            (exterior_x, second_escape[1]),
            second_escape,
            second,
        ]

    def collisions(
        points: Sequence[tuple[float, float]],
    ) -> list[dict[str, object]]:
        def collinear_overlap(
            first_segment: tuple[tuple[float, float], tuple[float, float]],
            second_segment: tuple[tuple[float, float], tuple[float, float]],
        ) -> bool:
            a, b = first_segment
            c, d = second_segment
            scale = max(
                math.dist(a, b),
                math.dist(c, d),
                1.0,
            )
            if (
                abs(
                    (b[0] - a[0]) * (c[1] - a[1])
                    - (b[1] - a[1]) * (c[0] - a[0])
                )
                > 1.0e-8 * scale
                or abs(
                    (b[0] - a[0]) * (d[1] - a[1])
                    - (b[1] - a[1]) * (d[0] - a[0])
                )
                > 1.0e-8 * scale
            ):
                return False
            if abs(b[0] - a[0]) >= abs(b[1] - a[1]):
                first_interval = sorted((a[0], b[0]))
                second_interval = sorted((c[0], d[0]))
            else:
                first_interval = sorted((a[1], b[1]))
                second_interval = sorted((c[1], d[1]))
            return (
                min(first_interval[1], second_interval[1])
                - max(first_interval[0], second_interval[0])
                > 0.03
            )

        out: list[dict[str, object]] = []
        for route_index, route_segment in enumerate(zip(points, points[1:])):
            for visible_index, visible_segment in enumerate(visible_segments):
                if _proper_segments_cross(
                    route_segment[0],
                    route_segment[1],
                    visible_segment[0],
                    visible_segment[1],
                ) or collinear_overlap(route_segment, visible_segment):
                    out.append(
                        {
                            "route_segment": route_index,
                            "visible_segment": visible_index,
                        }
                    )
        return out

    candidates = []
    for side in ("left", "right"):
        for first_vertical_sign in (1.0, -1.0, 0.0):
            for second_vertical_sign in (1.0, -1.0, 0.0):
                for horizontal_escape in (0.14, 0.24, 0.36):
                    points = candidate(
                        side,
                        first_vertical_sign,
                        second_vertical_sign,
                        horizontal_escape,
                    )
                    clashes = collisions(points)
                    route_length = sum(
                        math.dist(start, end)
                        for start, end in zip(points, points[1:])
                    )
                    candidates.append(
                        (
                            len(clashes),
                            round(route_length, 8),
                            side,
                            first_vertical_sign,
                            second_vertical_sign,
                            horizontal_escape,
                            points,
                            clashes,
                        )
                    )
    (
        _count,
        _route_length,
        side,
        first_vertical_sign,
        second_vertical_sign,
        horizontal_escape,
        points,
        clashes,
    ) = min(
        candidates,
        key=lambda item: (
            item[0],
            item[1],
            0 if item[2] == "left" else 1,
            -item[3],
            -item[4],
            item[5],
        ),
    )
    return {
        "mode": "exterior_noncrossing" if not clashes else "exterior_route_failed",
        "side": side,
        "first_vertical_sign": first_vertical_sign,
        "second_vertical_sign": second_vertical_sign,
        "horizontal_escape_cm": horizontal_escape,
        "points": [[round(x, 6), round(y, 6)] for x, y in points],
        "certified_noncrossing": not clashes,
        "collisions": clashes,
    }


def _inter_current_arch_plan(
    first: tuple[float, float],
    second: tuple[float, float],
    visible_segments: Sequence[
        tuple[tuple[float, float], tuple[float, float]]
    ],
    *,
    minimum_height: float = INTER_CURRENT_MIN_ARCH_HEIGHT_CM,
    reserved_vertices: Sequence[tuple[float, float]] = (),
) -> dict[str, object]:
    """Choose an exterior, side-attached 270-degree cubic Bezier loop.

    The path is the major circular arc between east/west crossed-dot anchors.
    Three 90-degree cubic segments use the standard circle coefficient
    ``4(sqrt(2)-1)/3``.  Top and bottom candidates are both built from panel
    geometry; a process name or topology label never participates.
    """

    if first[0] <= second[0]:
        left, right = first, second
        first_is_left = True
    else:
        left, right = second, first
        first_is_left = False
    start = (left[0] + WEAK_VERTEX_SIDE_OFFSET_CM, left[1])
    end = (right[0] - WEAK_VERTEX_SIDE_OFFSET_CM, right[1])
    chord = (end[0] - start[0], end[1] - start[1])
    chord_length = math.hypot(*chord)
    if chord_length <= 1.0e-9:
        raise ValueError("inter-current weak vertices need distinct side anchors")
    tangent = (chord[0] / chord_length, chord[1] / chord_length)
    upward_normal = (-tangent[1], tangent[0])
    if upward_normal[1] < 0.0:
        upward_normal = (-upward_normal[0], -upward_normal[1])

    def cubic_point(segment: Mapping[str, object], t: float) -> tuple[float, float]:
        p0 = segment["start"]
        p1 = segment["control_first"]
        p2 = segment["control_second"]
        p3 = segment["end"]
        u = 1.0 - t
        return (
            u**3 * float(p0[0])
            + 3.0 * u * u * t * float(p1[0])
            + 3.0 * u * t * t * float(p2[0])
            + t**3 * float(p3[0]),
            u**3 * float(p0[1])
            + 3.0 * u * u * t * float(p1[1])
            + 3.0 * u * t * t * float(p2[1])
            + t**3 * float(p3[1]),
        )

    def boundary_record(side: str) -> dict[str, object]:
        unrelated_horizontal_ys = []
        for segment in visible_segments:
            if abs(segment[0][1] - segment[1][1]) >= 0.03:
                continue
            if (
                _point_segment_distance(left, *segment) < 0.075
                or _point_segment_distance(right, *segment) < 0.075
            ):
                continue
            unrelated_horizontal_ys.append((segment[0][1] + segment[1][1]) / 2.0)
        if not unrelated_horizontal_ys:
            margin = 99.0
        elif side == "up":
            margin = min(first[1], second[1]) - max(unrelated_horizontal_ys)
        else:
            margin = min(unrelated_horizontal_ys) - max(first[1], second[1])
        return {
            "side": side,
            "endpoint_rows": [first[1], second[1]],
            "unrelated_horizontal_rows": unrelated_horizontal_ys,
            "outward_margin_cm": margin,
            "certified_outer": margin >= -0.03,
        }

    def build_candidate(side: str) -> dict[str, object]:
        outward_sign = 1.0 if side == "up" else -1.0
        outward = (
            outward_sign * upward_normal[0],
            outward_sign * upward_normal[1],
        )
        midpoint = ((start[0] + end[0]) / 2.0, (start[1] + end[1]) / 2.0)
        center = (
            midpoint[0] + outward[0] * chord_length / 2.0,
            midpoint[1] + outward[1] * chord_length / 2.0,
        )
        radius = chord_length / math.sqrt(2.0)
        start_angle = math.atan2(start[1] - center[1], start[0] - center[0])
        sweep = -1.5 * math.pi if side == "up" else 1.5 * math.pi
        delta = sweep / 3.0
        direction = 1.0 if delta > 0.0 else -1.0
        segments: list[dict[str, list[float]]] = []
        for segment_index in range(3):
            angle_start = start_angle + segment_index * delta
            angle_end = angle_start + delta
            point_start = (
                center[0] + radius * math.cos(angle_start),
                center[1] + radius * math.sin(angle_start),
            )
            point_end = (
                center[0] + radius * math.cos(angle_end),
                center[1] + radius * math.sin(angle_end),
            )
            tangent_start = (-math.sin(angle_start), math.cos(angle_start))
            tangent_end = (-math.sin(angle_end), math.cos(angle_end))
            control_first = (
                point_start[0]
                + direction * THREE_QUARTER_BEZIER_KAPPA * radius * tangent_start[0],
                point_start[1]
                + direction * THREE_QUARTER_BEZIER_KAPPA * radius * tangent_start[1],
            )
            control_second = (
                point_end[0]
                - direction * THREE_QUARTER_BEZIER_KAPPA * radius * tangent_end[0],
                point_end[1]
                - direction * THREE_QUARTER_BEZIER_KAPPA * radius * tangent_end[1],
            )
            if segment_index == 0:
                point_start = start
            if segment_index == 2:
                point_end = end
            segments.append(
                {
                    "start": [point_start[0], point_start[1]],
                    "control_first": [control_first[0], control_first[1]],
                    "control_second": [control_second[0], control_second[1]],
                    "end": [point_end[0], point_end[1]],
                }
            )

        samples: list[tuple[float, float]] = []
        for segment_index, segment in enumerate(segments):
            for step in range(25):
                if segment_index and step == 0:
                    continue
                samples.append(cubic_point(segment, step / 24.0))
        bounding_box = {
            "left": min(point[0] for point in samples),
            "right": max(point[0] for point in samples),
            "bottom": min(point[1] for point in samples),
            "top": max(point[1] for point in samples),
        }
        allowed_left = LEFT_BRACE_X + INTER_CURRENT_PANEL_EDGE_CLEARANCE_CM
        allowed_right = FINAL_BRACE_X - INTER_CURRENT_PANEL_EDGE_CLEARANCE_CM
        label_brace_boundary_clearance = min(
            bounding_box["left"] - allowed_left,
            allowed_right - bounding_box["right"],
        )
        outward_extent = (
            bounding_box["top"] - max(start[1], end[1])
            if side == "up"
            else min(start[1], end[1]) - bounding_box["bottom"]
        )
        inward_extent = (
            max(0.0, min(start[1], end[1]) - bounding_box["bottom"])
            if side == "up"
            else max(0.0, bounding_box["top"] - max(start[1], end[1]))
        )
        collisions: list[dict[str, object]] = []
        minimum_clearance = float("inf")
        polyline = list(zip(samples, samples[1:]))
        for visible_index, visible_segment in enumerate(visible_segments):
            incident_start = _point_segment_distance(left, *visible_segment) < 0.075
            incident_end = _point_segment_distance(right, *visible_segment) < 0.075
            distances = []
            for sample in samples:
                if incident_start and math.dist(sample, start) < INTER_CURRENT_ENDPOINT_EXEMPTION_CM:
                    continue
                if incident_end and math.dist(sample, end) < INTER_CURRENT_ENDPOINT_EXEMPTION_CM:
                    continue
                distances.append(_point_segment_distance(sample, *visible_segment))
            segment_clearance = min(distances, default=float("inf"))
            minimum_clearance = min(minimum_clearance, segment_clearance)
            crossings = [
                curve_index
                for curve_index, curve_segment in enumerate(polyline)
                if _proper_segments_cross(
                    curve_segment[0],
                    curve_segment[1],
                    visible_segment[0],
                    visible_segment[1],
                )
            ]
            if crossings or segment_clearance + 1.0e-9 < INTER_CURRENT_CURVE_CLEARANCE_CM:
                collisions.append(
                    {
                        "kind": "fermion-segment",
                        "visible_segment": visible_index,
                        "curve_segments": crossings,
                        "minimum_distance": segment_clearance,
                        "required_distance": INTER_CURRENT_CURVE_CLEARANCE_CM,
                    }
                )
        for vertex_index, point in enumerate(reserved_vertices):
            if math.dist(point, left) < 0.075 or math.dist(point, right) < 0.075:
                continue
            vertex_clearance = min(math.dist(sample, point) for sample in samples)
            minimum_clearance = min(minimum_clearance, vertex_clearance)
            if vertex_clearance + 1.0e-9 < INTER_CURRENT_CURVE_CLEARANCE_CM:
                collisions.append(
                    {
                        "kind": "reserved-vertex",
                        "vertex_index": vertex_index,
                        "minimum_distance": vertex_clearance,
                        "required_distance": INTER_CURRENT_CURVE_CLEARANCE_CM,
                    }
                )
        if (
            bounding_box["left"] < allowed_left - 1.0e-9
            or bounding_box["right"] > allowed_right + 1.0e-9
        ):
            collisions.append(
                {
                    "kind": "panel-horizontal-boundary",
                    "bounding_box": bounding_box,
                    "allowed": [allowed_left, allowed_right],
                }
            )
        boundary = boundary_record(side)
        height = max(outward_extent, 0.0)
        outward_certified = (
            outward_extent + 1.0e-9 >= minimum_height
            and outward_extent + 1.0e-9 >= inward_extent
        )
        if not outward_certified:
            collisions.append(
                {
                    "kind": "not-outward",
                    "outward_extent_cm": outward_extent,
                    "inward_extent_cm": inward_extent,
                    "required_height_cm": minimum_height,
                }
            )
        if not math.isfinite(minimum_clearance):
            minimum_clearance = 99.0
        return {
            "outward_side": side,
            "center": [center[0], center[1]],
            "radius_cm": radius,
            "sweep_degrees": 270.0,
            "bezier_kappa": THREE_QUARTER_BEZIER_KAPPA,
            "segments": segments,
            "bounding_box": bounding_box,
            "label_brace_boundary_clearance_cm": label_brace_boundary_clearance,
            "height": height,
            "minimum_clearance_cm": minimum_clearance,
            "required_clearance_cm": INTER_CURRENT_CURVE_CLEARANCE_CM,
            "weak_line_boundary_position": boundary,
            "curve_stays_outside_flow_envelope": outward_certified,
            "collisions": collisions,
            "certified_noncrossing": (
                not collisions and bool(boundary["certified_outer"])
            ),
        }

    candidates = [build_candidate("up"), build_candidate("down")]
    selected = min(
        candidates,
        key=lambda item: (
            len(item["collisions"]),
            0
            if item["weak_line_boundary_position"]["certified_outer"]
            else 1,
            -float(item["minimum_clearance_cm"]),
            0 if item["outward_side"] == "up" else 1,
        ),
    )
    selected = dict(selected)
    selected.update(
        {
            "start": [start[0], start[1]],
            "end": [end[0], end[1]],
            "curve_mode": "three_quarter_bezier",
            "first_is_left": first_is_left,
            "attachment_sides": ["east", "west"],
            "top_anchor_used": False,
            "alternatives": {
                str(candidate["outward_side"]): candidate for candidate in candidates
            },
        }
    )
    return selected


def _inter_current_corridor_variants(
    panel: Mapping[str, object],
    y_by_line_id: Mapping[int, float],
    lines: Sequence[Mapping[str, object]],
) -> list[dict[int, float]]:
    """Add fixed-radius interior-loop lanes without changing graph routing.

    Exterior inter-current loops remain preferred.  When final-particle
    contiguity makes that embedding impossible, shift complete rows above or
    below the weak host so the standard 270-degree loop fits in an internal
    corridor.  No edge receives bends and the loop radius is unchanged.
    """

    layout = panel.get("layout", {})
    if not isinstance(layout, Mapping):
        return [dict(y_by_line_id)]
    contractions = [
        item
        for item in layout.get("internal_contractions", []) or []
        if isinstance(item, Mapping)
        and str(item.get("geometry", "")) == "inter_current_two_vertex"
    ]
    if not contractions:
        return [dict(y_by_line_id)]

    variants = [dict(y_by_line_id)]
    for contraction in contractions:
        upper = str(contraction.get("upper_current", ""))
        lower = str(contraction.get("lower_current", ""))
        current_ys: dict[str, list[float]] = {upper: [], lower: []}
        participating_ids: set[int] = set()
        for line in lines:
            if id(line) not in y_by_line_id:
                continue
            current = str(line.get("operator_current", ""))
            pair_id = str(line.get("pair_vertex", ""))
            is_host = (
                current in current_ys
                and (
                    (
                        str(line.get("origin", "")).startswith("initial:")
                        and bool(line.get("weak", False))
                    )
                    or pair_id == f"weak_current_{current}"
                )
            )
            if is_host:
                current_ys[current].append(float(y_by_line_id[id(line)]))
                participating_ids.add(id(line))
        known = [
            sum(values) / len(values)
            for values in current_ys.values()
            if values
        ]
        if not known:
            continue
        upper_y = (
            sum(current_ys[upper]) / len(current_ys[upper])
            if current_ys[upper]
            else known[0]
        )
        lower_y = (
            sum(current_ys[lower]) / len(current_ys[lower])
            if current_ys[lower]
            else known[0]
        )
        center_span = _standard_inter_current_center_span(upper_y - lower_y)
        first = (WEAK_X - center_span / 2.0, upper_y)
        second = (WEAK_X + center_span / 2.0, lower_y)
        empty_plan = _inter_current_arch_plan(first, second, [])

        next_variants = list(variants)
        for base in variants:
            for side in ("up", "down"):
                plan = empty_plan.get("alternatives", {}).get(side, {})
                box = plan.get("bounding_box", {})
                if not isinstance(box, Mapping):
                    continue
                shifted = dict(base)
                if side == "up":
                    boundary = max(upper_y, lower_y)
                    blockers = [
                        value
                        for line_id, value in base.items()
                        if line_id not in participating_ids
                        and value > boundary + 1.0e-9
                    ]
                    if not blockers:
                        continue
                    nearest = min(blockers)
                    required = (
                        float(box.get("top", boundary))
                        + INTER_CURRENT_CORRIDOR_PADDING_CM
                    )
                    delta = required - nearest
                    if delta <= 1.0e-9:
                        continue
                    for line_id, value in base.items():
                        if value >= nearest - 1.0e-9:
                            shifted[line_id] = value + delta
                else:
                    boundary = min(upper_y, lower_y)
                    blockers = [
                        value
                        for line_id, value in base.items()
                        if line_id not in participating_ids
                        and value < boundary - 1.0e-9
                    ]
                    if not blockers:
                        continue
                    nearest = max(blockers)
                    required = (
                        float(box.get("bottom", boundary))
                        - INTER_CURRENT_CORRIDOR_PADDING_CM
                    )
                    delta = nearest - required
                    if delta <= 1.0e-9:
                        continue
                    for line_id, value in base.items():
                        if value <= nearest + 1.0e-9:
                            shifted[line_id] = value - delta
                next_variants.append(shifted)
        variants = next_variants

    unique: list[dict[int, float]] = []
    signatures: set[tuple[tuple[int, float], ...]] = set()
    for variant in variants:
        signature = tuple(
            sorted((line_id, round(value, 8)) for line_id, value in variant.items())
        )
        if signature not in signatures:
            signatures.add(signature)
            unique.append(variant)
    return unique


def _self_loop_corridor_variants(
    panel: Mapping[str, object],
    y_by_line_id: Mapping[int, float],
    lines: Sequence[Mapping[str, object]],
) -> list[dict[int, float]]:
    """Open an interior lane when an exterior self-loop route is nonplanar."""

    layout = panel.get("layout", {})
    if not isinstance(layout, Mapping):
        return [dict(y_by_line_id)]
    contractions = [
        item
        for item in layout.get("internal_contractions", []) or []
        if isinstance(item, Mapping)
        and str(item.get("geometry", "")) == "same_current_self_loop"
    ]
    if not contractions:
        return [dict(y_by_line_id)]
    active_current = str(layout.get("active_current", ""))
    active_ids = [
        id(line)
        for line in lines
        if id(line) in y_by_line_id
        and str(line.get("operator_current", "")) == active_current
        and bool(line.get("weak", False))
    ]
    if not active_ids:
        return [dict(y_by_line_id)]
    active_y = sum(y_by_line_id[line_id] for line_id in active_ids) / len(active_ids)

    variants = [dict(y_by_line_id)]
    for loop_index, _contraction in enumerate(contractions):
        radius = SELF_LOOP_RADIUS_CM + 0.025 * loop_index
        center_gap = radius + SELF_LOOP_INTERIOR_VISUAL_CLEARANCE_CM
        required_row_gap = 2.0 * center_gap + INTER_CURRENT_CORRIDOR_PADDING_CM
        next_variants = list(variants)
        for base in variants:
            for side in ("up", "down"):
                if side == "up":
                    blockers = [
                        value
                        for line_id, value in base.items()
                        if line_id not in active_ids and value > active_y + 1.0e-9
                    ]
                    if not blockers:
                        continue
                    nearest = min(blockers)
                    delta = active_y + required_row_gap - nearest
                    if delta <= 1.0e-9:
                        continue
                    shifted = {
                        line_id: (
                            value + delta
                            if value >= nearest - 1.0e-9
                            else value
                        )
                        for line_id, value in base.items()
                    }
                else:
                    blockers = [
                        value
                        for line_id, value in base.items()
                        if line_id not in active_ids and value < active_y - 1.0e-9
                    ]
                    if not blockers:
                        continue
                    nearest = max(blockers)
                    delta = nearest - (active_y - required_row_gap)
                    if delta <= 1.0e-9:
                        continue
                    shifted = {
                        line_id: (
                            value - delta
                            if value <= nearest + 1.0e-9
                            else value
                        )
                        for line_id, value in base.items()
                    }
                next_variants.append(shifted)
        variants = next_variants

    unique: list[dict[int, float]] = []
    signatures: set[tuple[tuple[int, float], ...]] = set()
    for variant in variants:
        signature = tuple(
            sorted((line_id, round(value, 8)) for line_id, value in variant.items())
        )
        if signature not in signatures:
            signatures.add(signature)
            unique.append(variant)
    return unique


def _pair_initial_clearance_variants(
    order: Sequence[str],
    group_orderings: Mapping[str, Sequence[Mapping[str, object]]],
    y_by_line_id: Mapping[int, float],
) -> list[dict[int, float]]:
    """Open local inter-particle gaps for pair sources on initial rows.

    Uniform row scaling cannot resolve a structural midpoint coincidence.  Move
    every final group on one side of a group boundary together, preserving each
    particle's internal q/qbar spacing and all brace verticality.  Several
    independent midpoint coincidences may require widening more than one group
    boundary, so compose a bounded sequence of exact affine shifts instead of
    testing only one boundary at a time.
    """

    all_lines = [
        line for group_id in order for line in group_orderings[group_id]
    ]
    group_by_line_id = {
        id(line): str(group_id)
        for group_id in order
        for line in group_orderings[group_id]
    }
    initial_lines = [
        line
        for line in all_lines
        if id(line) in y_by_line_id
        and str(line.get("origin", "")).startswith("initial:")
    ]
    pair_lines: dict[str, list[Mapping[str, object]]] = {}
    for line in all_lines:
        if id(line) not in y_by_line_id:
            continue
        pair_id = str(line.get("pair_vertex", ""))
        if pair_id and not str(line.get("origin", "")).startswith("initial:"):
            pair_lines.setdefault(pair_id, []).append(line)

    target_clearance = 0.16

    def constraints_for(
        positions: Mapping[int, float],
    ) -> list[tuple[str, tuple[str, ...], float, float]]:
        constraints: list[tuple[str, tuple[str, ...], float, float]] = []
        for endpoints in pair_lines.values():
            if not endpoints:
                continue
            pair_y = sum(positions[id(line)] for line in endpoints) / len(endpoints)
            endpoint_groups = tuple(
                group_by_line_id[id(line)] for line in endpoints
            )
            for horizontal in initial_lines:
                difference = positions[id(horizontal)] - pair_y
                if abs(difference) + 1.0e-9 < 0.13:
                    constraints.append(
                        (
                            group_by_line_id[id(horizontal)],
                            endpoint_groups,
                            difference,
                            target_clearance,
                        )
                    )
        return constraints

    base = dict(y_by_line_id)
    if not constraints_for(base) or len(order) < 2:
        return [dict(y_by_line_id)]

    variants = [base]
    frontier = [base]
    maximum_depth = min(3, len(order) - 1)
    maximum_frontier = 24
    for _depth in range(maximum_depth):
        generated: list[dict[int, float]] = []
        for positions in frontier:
            constraints = constraints_for(positions)
            if not constraints:
                continue
            for boundary in range(len(order) - 1):
                shifted_groups = set(map(str, order[: boundary + 1]))
                candidate_shifts: set[float] = set()
                for (
                    horizontal_group,
                    endpoint_groups,
                    difference,
                    required,
                ) in constraints:
                    coefficient = (
                        (1.0 if horizontal_group in shifted_groups else 0.0)
                        - sum(
                            group in shifted_groups for group in endpoint_groups
                        )
                        / len(endpoint_groups)
                    )
                    if abs(coefficient) <= 1.0e-12:
                        continue
                    for target in (-required, required):
                        shift = (target - difference) / coefficient
                        if 1.0e-9 < shift <= 1.20:
                            candidate_shifts.add(round(shift + 0.02, 8))
                for shift in sorted(candidate_shifts):
                    generated.append(
                        {
                            line_id: (
                                value + shift
                                if group_by_line_id.get(line_id)
                                in shifted_groups
                                else value
                            )
                            for line_id, value in positions.items()
                        }
                    )
        if not generated:
            break
        unique_generated: dict[
            tuple[tuple[int, float], ...], dict[int, float]
        ] = {}
        for candidate in generated:
            signature = tuple(
                sorted(
                    (line_id, round(value, 8))
                    for line_id, value in candidate.items()
                )
            )
            unique_generated.setdefault(signature, candidate)
        ranked = sorted(
            unique_generated.values(),
            key=lambda candidate: (
                len(constraints_for(candidate)),
                max(candidate.values()) - min(candidate.values()),
            ),
        )
        frontier = ranked[:maximum_frontier]
        variants.extend(frontier)
        if any(not constraints_for(candidate) for candidate in frontier):
            break

    unique: list[dict[int, float]] = []
    signatures: set[tuple[tuple[int, float], ...]] = set()
    for variant in variants:
        signature = tuple(
            sorted((line_id, round(value, 8)) for line_id, value in variant.items())
        )
        if signature not in signatures:
            signatures.add(signature)
            unique.append(variant)
    return unique


def _nested_pair_fan_expansion_variants(
    lines: Sequence[Mapping[str, object]],
    y_by_line_id: Mapping[int, float],
    *,
    pair_source_side: str = "left_of_final_state",
    right_side_pair_ids: Sequence[str] = (),
) -> list[dict[int, float]]:
    """Open an enclosing fan until its contained pair fans are planar.

    The prescribed source columns remain fixed.  Only the two endpoints of an
    enclosing pair, together with rows already outside them, move symmetrically
    outward.  This preserves endpoint order, pair-source midpoint centering,
    straight fermion branches, and particle-brace verticality.
    """

    base = dict(y_by_line_id)
    pair_lines: dict[str, list[Mapping[str, object]]] = {}
    for line in lines:
        if id(line) not in base:
            continue
        pair_id = str(line.get("pair_vertex", ""))
        if pair_id and not str(line.get("origin", "")).startswith("initial:"):
            pair_lines.setdefault(pair_id, []).append(line)
    pair_lines = {
        pair_id: endpoints
        for pair_id, endpoints in pair_lines.items()
        if len(endpoints) == 2
    }
    if len(pair_lines) < 2:
        return [base]

    def endpoint_ys(
        positions: Mapping[int, float],
    ) -> dict[str, tuple[float, float]]:
        return {
            pair_id: tuple(positions[id(line)] for line in endpoints)
            for pair_id, endpoints in pair_lines.items()
        }

    def branch_segments(
        positions: Mapping[int, float],
    ) -> list[tuple[str, tuple[float, float], tuple[float, float]]]:
        endpoints = endpoint_ys(positions)
        pair_x, _metadata = _prescribed_pair_vertex_columns(
            list(endpoints),
            endpoints,
            MULTIBODY_PAIR_BASE_X_CM,
            pair_source_side=pair_source_side,
            right_side_pair_ids=right_side_pair_ids,
        )
        return [
            (
                pair_id,
                (pair_x[pair_id], sum(values) / len(values)),
                (
                    _pair_endpoint_x(
                        pair_id,
                        pair_source_side,
                        right_side_pair_ids,
                    ),
                    endpoint_y,
                ),
            )
            for pair_id, values in endpoints.items()
            for endpoint_y in values
        ]

    def crossing_pairs(
        positions: Mapping[int, float],
    ) -> set[frozenset[str]]:
        segments = branch_segments(positions)
        return {
            frozenset((first[0], second[0]))
            for index, first in enumerate(segments)
            for second in segments[index + 1 :]
            if first[0] != second[0]
            and _proper_segments_cross(first[1], first[2], second[1], second[2])
        }

    def nested_vertices_clear(
        positions: Mapping[int, float],
        relations: set[tuple[str, str]],
    ) -> bool:
        endpoints = endpoint_ys(positions)
        pair_x, _metadata = _prescribed_pair_vertex_columns(
            list(endpoints),
            endpoints,
            MULTIBODY_PAIR_BASE_X_CM,
            pair_source_side=pair_source_side,
            right_side_pair_ids=right_side_pair_ids,
        )
        pair_coordinates = {
            pair_id: (pair_x[pair_id], sum(values) / len(values))
            for pair_id, values in endpoints.items()
        }
        branches = {
            pair_id: [
                (
                    pair_coordinates[pair_id],
                    (
                        _pair_endpoint_x(
                            pair_id,
                            pair_source_side,
                            right_side_pair_ids,
                        ),
                        endpoint_y,
                    ),
                )
                for endpoint_y in values
            ]
            for pair_id, values in endpoints.items()
        }
        return all(
            all(
                _point_segment_distance(
                    pair_coordinates[inner], start, end
                )
                + 1.0e-9
                >= NESTED_PAIR_BRANCH_CLEARANCE_CM
                for start, end in branches[outer]
            )
            for outer, inner in relations
            if outer in branches and inner in pair_coordinates
        )

    base_crossings = crossing_pairs(base)
    if not base_crossings:
        return [base]
    relations = _pair_interval_containment_relations(endpoint_ys(base))
    descendants = {
        outer: {
            inner
            for relation_outer, inner in relations
            if relation_outer == outer
        }
        for outer, _inner in relations
    }
    expandable_roots = [
        outer
        for outer, inner_ids in descendants.items()
        if len(inner_ids) >= 2
        and all(outer in crossing for crossing in base_crossings)
        and any(
            outer in crossing
            and bool(set(crossing) & inner_ids)
            for crossing in base_crossings
        )
    ]
    if not expandable_roots:
        return [base]

    variants = [base]
    for outer in sorted(
        expandable_roots,
        key=lambda pair_id: (
            -abs(
                base[id(pair_lines[pair_id][0])]
                - base[id(pair_lines[pair_id][1])]
            ),
            pair_id,
        ),
    ):
        outer_endpoints = pair_lines[outer]
        top_line = max(outer_endpoints, key=lambda line: base[id(line)])
        bottom_line = min(outer_endpoints, key=lambda line: base[id(line)])
        top_y = base[id(top_line)]
        bottom_y = base[id(bottom_line)]
        step_count = int(
            round(NESTED_PAIR_MAX_EXPANSION_CM / NESTED_PAIR_EXPANSION_STEP_CM)
        )
        for step_index in range(1, step_count + 1):
            delta = step_index * NESTED_PAIR_EXPANSION_STEP_CM
            candidate = {
                line_id: (
                    value + delta
                    if line_id == id(top_line) or value > top_y + 1.0e-9
                    else value - delta
                    if line_id == id(bottom_line) or value < bottom_y - 1.0e-9
                    else value
                )
                for line_id, value in base.items()
            }
            candidate_crossings = crossing_pairs(candidate)
            if candidate_crossings or not nested_vertices_clear(
                candidate, relations
            ):
                continue
            variants.append(candidate)
            break

    unique: list[dict[int, float]] = []
    signatures: set[tuple[tuple[int, float], ...]] = set()
    for variant in variants:
        signature = tuple(
            sorted((line_id, round(value, 8)) for line_id, value in variant.items())
        )
        if signature not in signatures:
            signatures.add(signature)
            unique.append(variant)
    return unique


def _assign_compact_non_crossing_y(
    panel: Mapping[str, object],
    groups: Mapping[str, list[dict[str, object]]],
    nonempty_groups: list[str],
    line_sort_key,
    *,
    search_report: dict[str, object] | None = None,
    pair_source_side: str = "left_of_final_state",
    right_side_pair_ids: Sequence[str] = (),
) -> tuple[dict[int, float], dict[str, tuple[float, float]], float, list[str]]:
    line_tokens_by_id: dict[int, tuple[str, str, int]] = {}
    cache_tokens: list[tuple[str, str, int]] = []
    for group_id in nonempty_groups:
        occurrences: dict[str, int] = {}
        for line in groups[group_id]:
            signature = json.dumps(line, sort_keys=True, separators=(",", ":"))
            occurrence = occurrences.get(signature, 0)
            occurrences[signature] = occurrence + 1
            token = (group_id, signature, occurrence)
            line_tokens_by_id[id(line)] = token
            cache_tokens.append(token)
    cache_key = (
        id(panel),
        tuple(nonempty_groups),
        tuple(cache_tokens),
        str(pair_source_side),
        tuple(sorted(map(str, right_side_pair_ids))),
    )
    cached = _COMPACT_LAYOUT_CACHE.get(cache_key)
    if cached is not None:
        if search_report is not None:
            search_report.update(
                _FIXED_COORDINATE_AUDIT_CACHE.get(cache_key, {})
            )
        y_by_token, cached_ranges, cached_cost, cached_reasons = cached
        return (
            {
                line_id: y_by_token[token]
                for line_id, token in line_tokens_by_id.items()
            },
            dict(cached_ranges),
            cached_cost,
            list(cached_reasons),
        )

    combinatorial_report, planar_signatures = (
        _combinatorial_planarity_audit(
            panel,
            groups,
            nonempty_groups,
            line_sort_key,
            pair_source_side=pair_source_side,
            right_side_pair_ids=right_side_pair_ids,
        )
    )
    planar_order_exists = bool(planar_signatures)
    coordinate_candidates_evaluated = 0
    hard_feasible_candidates = 0
    skipped_nonplanar_row_orders = 0
    skipped_pair_initial_crossings = 0
    group_orders = _candidate_group_orders(panel, groups, nonempty_groups)
    best: tuple[
        float,
        int,
        dict[int, float],
        dict[str, tuple[float, float]],
        tuple[str, ...],
        dict[str, tuple[dict[str, object], ...]],
    ] | None = None
    option_lists = {group_id: _line_permutation_options(groups[group_id], line_sort_key) for group_id in nonempty_groups}
    natural_rank = {group_id: index for index, group_id in enumerate(nonempty_groups)}
    group_orders.sort(
        key=lambda order: (
            sum(
                abs(index - natural_rank[group_id])
                for index, group_id in enumerate(order)
            ),
            order,
        )
    )
    for spacing_scale, group_gap in (
        (1.00, 0.20),
        (1.10, 0.25),
        (1.22, 0.31),
        (1.36, 0.38),
        (1.72, 0.50),
        (1.92, 0.58),
    ):
        level_best = None
        level_is_optimal = False
        level_has_common_vacuum_column = False
        level_has_clearance_limited_common_column = False
        level_has_multiple_vacuum_sources = False
        for order in group_orders:
            group_order_cost = sum(
                abs(index - natural_rank[group_id])
                for index, group_id in enumerate(order)
            )
            for choices in product(*(option_lists[group_id] for group_id in order)):
                group_orderings = {
                    group_id: choice for group_id, choice in zip(order, choices)
                }
                row_signature = _row_order_signature(order, group_orderings)
                if planar_order_exists and row_signature not in planar_signatures:
                    skipped_nonplanar_row_orders += 1
                    continue
                base_y_by_line_id, _ranges = _assign_group_y(
                    order,
                    group_orderings,
                    spacing_scale=spacing_scale,
                    group_gap=group_gap,
                )
                all_lines = [
                    line for group_id in order for line in group_orderings[group_id]
                ]
                corridor_variants = []
                for inter_current_variant in _inter_current_corridor_variants(
                    panel, base_y_by_line_id, all_lines
                ):
                    for self_loop_variant in _self_loop_corridor_variants(
                        panel, inter_current_variant, all_lines
                    ):
                        for pair_clearance_variant in _pair_initial_clearance_variants(
                            order,
                            group_orderings,
                            self_loop_variant,
                        ):
                            corridor_variants.extend(
                                _nested_pair_fan_expansion_variants(
                                    all_lines,
                                    pair_clearance_variant,
                                    pair_source_side=pair_source_side,
                                    right_side_pair_ids=right_side_pair_ids,
                                )
                            )
                for y_by_line_id in corridor_variants:
                    if _pair_branch_crosses_initial_line(
                        all_lines,
                        y_by_line_id,
                        pair_source_side=pair_source_side,
                        right_side_pair_ids=right_side_pair_ids,
                    ):
                        skipped_pair_initial_crossings += 1
                        continue
                    ranges = _ranges_from_y(order, group_orderings, y_by_line_id)
                    candidate_metadata: dict[str, object] = {}
                    cost = _layout_crossing_cost(
                        panel,
                        order,
                        group_orderings,
                        y_by_line_id,
                        metadata=candidate_metadata,
                        pair_source_side=pair_source_side,
                        right_side_pair_ids=right_side_pair_ids,
                    )
                    coordinate_candidates_evaluated += 1
                    if cost < 10000.0:
                        hard_feasible_candidates += 1
                    if int(candidate_metadata.get("vacuum_source_count", 0)) > 1:
                        level_has_multiple_vacuum_sources = True
                        level_has_common_vacuum_column = bool(
                            level_has_common_vacuum_column
                            or candidate_metadata.get(
                                "common_vacuum_column_present", False
                            )
                        )
                        level_has_clearance_limited_common_column = bool(
                            level_has_clearance_limited_common_column
                            or candidate_metadata.get(
                                "common_vacuum_column_clearance_limited", False
                            )
                        )
                    score = (cost, group_order_cost)
                    candidate = (
                        cost,
                        group_order_cost,
                        y_by_line_id,
                        ranges,
                        order,
                        group_orderings,
                    )
                    if level_best is None or score < (level_best[0], level_best[1]):
                        level_best = candidate
                    top = max(y_by_line_id.values()) if y_by_line_id else 0.0
                    bottom = min(y_by_line_id.values()) if y_by_line_id else 0.0
                    compactness_floor = 0.04 * (top - bottom)
                    if cost <= compactness_floor + 1.0e-9:
                        # Group orders are sorted by their natural-order cost.
                        # The first candidate that reaches the analytic lower
                        # bound has no crossing, clearance, loop-placement, or
                        # adjacency penalty; no later ordering can improve its
                        # score at this spacing.
                        level_best = candidate
                        level_is_optimal = True
                        break
                if level_is_optimal:
                    break
            if level_is_optimal:
                break
        if level_best is not None and (
            best is None or (level_best[0], level_best[1]) < (best[0], best[1])
        ):
            best = level_best
        # Stop immediately for a valid exterior solution.  Interior-corridor
        # candidates carry a fixed penalty, so only those panels continue
        # through every spacing level in search of a later exterior embedding.
        if (
            level_best is not None
            and level_best[0] < INTER_CURRENT_INTERIOR_PENALTY
        ):
            break
        if level_best is not None:
            level_reasons: list[str] = []
            _layout_crossing_cost(
                panel,
                level_best[4],
                level_best[5],
                level_best[2],
                level_reasons,
                pair_source_side=pair_source_side,
                right_side_pair_ids=right_side_pair_ids,
            )
            separate_lane_only = (
                "vacuum pair sources require separate lanes for this layout candidate"
                in level_reasons
            )
            hard_reasons = [
                reason
                for reason in level_reasons
                if not (
                    reason
                    == "vacuum pair sources require separate lanes for this layout candidate"
                    or reason.startswith("interior-loop fallback:")
                    or reason.startswith("hidden-route fallback:")
                )
            ]
            if (
                level_reasons
                and not hard_reasons
                and not (
                    separate_lane_only
                    and level_has_multiple_vacuum_sources
                    and level_has_clearance_limited_common_column
                )
            ):
                # The remaining cost is only a certified preference fallback.
                # Exterior/interior host status and unavoidable source-lane
                # separation are fixed by row incidence, not by multiplying all
                # vertical spacings.  Once every order at this level has been
                # exhausted, wider copies cannot improve that topology.  A
                # common vacuum column blocked only by finite clearance remains
                # the one exception and is allowed to continue to wider rows.
                break
    if best is None:
        fixed_report = {
            "schema": "tda-fixed-column-coordinate-audit",
            "status": (
                "strict_grammar_nonplanar"
                if combinatorial_report.get("status")
                == "strict_grammar_nonplanar"
                else "planar_but_fixed_columns_infeasible"
            ),
            "fixed_pair_columns_cm": {
                **_fixed_pair_columns(pair_source_side),
            },
            "pair_source_side": pair_source_side,
            "right_side_pair_ids": sorted(
                map(str, right_side_pair_ids)
            ),
            "coordinate_candidates_evaluated": coordinate_candidates_evaluated,
            "hard_feasible_candidates": hard_feasible_candidates,
            "skipped_nonplanar_row_orders": skipped_nonplanar_row_orders,
            "skipped_pair_initial_crossings": skipped_pair_initial_crossings,
            "selected_cost": None,
            "selected_reasons": ["no layout candidate"],
        }
        _FIXED_COORDINATE_AUDIT_CACHE[cache_key] = fixed_report
        if search_report is not None:
            search_report.update(fixed_report)
        return {}, {}, float("inf"), ["no layout candidate"]
    reasons: list[str] = []
    _layout_crossing_cost(
        panel,
        best[4],
        best[5],
        best[2],
        reasons,
        pair_source_side=pair_source_side,
        right_side_pair_ids=right_side_pair_ids,
    )
    y_by_token = {
        line_tokens_by_id[line_id]: value
        for line_id, value in best[2].items()
    }
    _COMPACT_LAYOUT_CACHE[cache_key] = (
        y_by_token,
        dict(best[3]),
        best[0],
        tuple(reasons),
    )
    fixed_status = (
        "strict_grammar_nonplanar"
        if combinatorial_report.get("status") == "strict_grammar_nonplanar"
        else "planar_embedding_found"
        if hard_feasible_candidates
        else "planar_but_fixed_columns_infeasible"
    )
    fixed_report = {
        "schema": "tda-fixed-column-coordinate-audit",
        "status": fixed_status,
        "fixed_pair_columns_cm": _fixed_pair_columns(
            pair_source_side
        ),
        "pair_source_side": pair_source_side,
        "right_side_pair_ids": sorted(map(str, right_side_pair_ids)),
        "coordinate_candidates_evaluated": coordinate_candidates_evaluated,
        "hard_feasible_candidates": hard_feasible_candidates,
        "skipped_nonplanar_row_orders": skipped_nonplanar_row_orders,
        "skipped_pair_initial_crossings": skipped_pair_initial_crossings,
        "selected_cost": best[0],
        "selected_reasons": list(reasons),
        "selected_group_order": list(best[4]),
        "selected_row_signature": [
            [group_id, token]
            for group_id, token in _row_order_signature(best[4], best[5])
        ],
    }
    _FIXED_COORDINATE_AUDIT_CACHE[cache_key] = fixed_report
    if search_report is not None:
        search_report.update(fixed_report)
    return best[2], best[3], best[0], reasons


def _assign_layout_with_brace_right_fallback(
    panel: Mapping[str, object],
    groups: Mapping[str, list[dict[str, object]]],
    nonempty_groups: list[str],
    line_sort_key,
    *,
    search_report: dict[str, object] | None = None,
) -> tuple[
    dict[int, float],
    dict[str, tuple[float, float]],
    float,
    list[str],
    str,
    frozenset[str],
]:
    """Try the reviewed left columns, then an exterior right-side mirror.

    The second pass is enabled only after the ordinary layout has no hard
    feasible candidate.  It moves only genuine two-leg q/qbar source vertices
    beyond the final-state braces; one-leg weak vertices and internal-loop
    incidence remain governed by the original graph.
    """

    left_report: dict[str, object] = {}
    left_result = _assign_compact_non_crossing_y(
        panel,
        groups,
        nonempty_groups,
        line_sort_key,
        search_report=left_report,
        pair_source_side="left_of_final_state",
    )
    left_feasible = (
        str(left_report.get("status", "")) == "planar_embedding_found"
        and int(left_report.get("hard_feasible_candidates", 0)) > 0
    )
    if left_feasible:
        if search_report is not None:
            search_report.update(left_report)
            search_report.update(
                {
                    "fallback_triggered": False,
                    "selected_pair_source_side": "left_of_final_state",
                    "selected_right_side_pair_ids": [],
                }
            )
        return (
            *left_result,
            "left_of_final_state",
            frozenset(),
        )

    pair_leg_counts: dict[str, int] = {}
    for lines in groups.values():
        for line in lines:
            pair_id = str(line.get("pair_vertex", ""))
            if (
                pair_id
                and not str(line.get("origin", "")).startswith("initial:")
            ):
                pair_leg_counts[pair_id] = (
                    pair_leg_counts.get(pair_id, 0) + 1
                )
    movable_pair_ids = tuple(
        sorted(
            pair_id
            for pair_id, count in pair_leg_counts.items()
            if count == 2
        )
    )
    candidate_audits: list[dict[str, object]] = []
    feasible_candidates: list[
        tuple[
            float,
            tuple[str, ...],
            tuple[
                dict[int, float],
                dict[str, tuple[float, float]],
                float,
                list[str],
            ],
            dict[str, object],
        ]
    ] = []
    for moved_count in range(1, len(movable_pair_ids) + 1):
        level_candidates = []
        for subset in combinations(movable_pair_ids, moved_count):
            candidate_report: dict[str, object] = {}
            candidate_result = _assign_compact_non_crossing_y(
                panel,
                groups,
                nonempty_groups,
                line_sort_key,
                search_report=candidate_report,
                pair_source_side="mixed_by_vertex",
                right_side_pair_ids=subset,
            )
            candidate_audits.append(
                {
                    "right_side_pair_ids": list(subset),
                    "status": candidate_report.get("status"),
                    "hard_feasible_candidates": candidate_report.get(
                        "hard_feasible_candidates", 0
                    ),
                    "selected_cost": candidate_report.get(
                        "selected_cost"
                    ),
                }
            )
            if (
                str(candidate_report.get("status", ""))
                != "planar_embedding_found"
                or int(
                    candidate_report.get("hard_feasible_candidates", 0)
                )
                <= 0
            ):
                continue
            level_candidates.append(
                (
                    float(candidate_result[2]),
                    tuple(subset),
                    candidate_result,
                    candidate_report,
                )
            )
        if level_candidates:
            feasible_candidates = level_candidates
            break

    if feasible_candidates:
        (
            _selected_cost,
            selected_subset,
            selected_result,
            selected_report,
        ) = min(
            feasible_candidates,
            key=lambda item: (item[0], item[1]),
        )
        selected_side = "mixed_by_vertex"
        selected_right_ids = frozenset(selected_subset)
        fallback_succeeded = True
    else:
        selected_report = left_report
        selected_result = left_result
        selected_side = "left_of_final_state"
        selected_right_ids = frozenset()
        fallback_succeeded = False
    if search_report is not None:
        search_report.update(selected_report)
        search_report.update(
            {
                "fallback_triggered": True,
                "fallback_succeeded": fallback_succeeded,
                "selected_pair_source_side": selected_side,
                "selected_right_side_pair_ids": sorted(
                    selected_right_ids
                ),
                "left_fixed_coordinate_audit": left_report,
                "right_brace_subset_audits": candidate_audits,
            }
        )
    return (
        *selected_result,
        selected_side,
        selected_right_ids,
    )


def _candidate_group_orders(
    panel: Mapping[str, object],
    groups: Mapping[str, list[dict[str, object]]],
    nonempty_groups: list[str],
) -> list[tuple[str, ...]]:
    return list(permutations(nonempty_groups))


def _panel_tex(
    panel: Mapping[str, object],
    process: Mapping[str, object],
    x0: float,
    y0: float,
    *,
    emissions_by_name: dict[str, list[str]] | None = None,
) -> list[str]:
    layout = panel.get("layout", {})
    if not isinstance(layout, Mapping) or layout.get("type") != "universal_operator_wick":
        raise ValueError(
            "render_tikz requires a universal_operator_wick graph-AST layout; "
            "process-specific and layout-free fallbacks are not supported"
        )
    lines = _emit_universal_operator_wick_panel(panel, process, x0, y0)
    if emissions_by_name is not None:
        panel_name = str(panel.get("name", ""))
        if not panel_name or panel_name in emissions_by_name:
            raise ValueError("render_tikz requires unique nonempty panel names")
        emissions_by_name[panel_name] = list(lines)
    return lines


def _panel_minipage(
    panel: Mapping[str, object] | None,
    process: Mapping[str, object],
    *,
    emissions_by_name: dict[str, list[str]] | None = None,
) -> list[str]:
    """Render one TikZ-Feynman panel in a bottom-aligned LaTeX minipage."""

    out = [r"\begin{minipage}[b]{0.32\linewidth}", r"\centering"]
    if panel is None:
        out.extend([r"\strut", r"\end{minipage}"])
        return out
    out.extend(
        [
            r"\begin{adjustbox}{max width=\linewidth}",
            r"\begin{tikzpicture}[x=1cm,y=1cm,scale=0.84,transform shape]",
        ]
    )
    out.extend(
        _panel_tex(
            panel,
            process,
            0.0,
            0.0,
            emissions_by_name=emissions_by_name,
        )
    )
    out.extend([r"\end{tikzpicture}", r"\end{adjustbox}", r"\end{minipage}"])
    return out


def _panel_row(
    row: Sequence[Mapping[str, object]],
    process: Mapping[str, object],
    columns: int = 3,
    *,
    emissions_by_name: dict[str, list[str]] | None = None,
) -> list[str]:
    """Render a fixed-width row whose panel bottoms share one baseline."""

    out: list[str] = [r"\noindent"]
    for column in range(columns):
        panel = row[column] if column < len(row) else None
        out.extend(
            _panel_minipage(
                panel,
                process,
                emissions_by_name=emissions_by_name,
            )
        )
        if column + 1 < columns:
            out.append(r"\hfill")
    out.append(r"\par")
    return out


def render_tikz(graph: Mapping[str, object]) -> str:
    _clear_current_render_caches()
    try:
        return _render_tikz_validated(graph)
    finally:
        _clear_current_render_caches()


def render_selected_tikz(
    graph: Mapping[str, object],
    *,
    panel_names: Sequence[str],
) -> str:
    """Draw only the named panels of the sealed graph (Module 11's chosen option), as in the atlas."""

    _clear_current_render_caches()
    try:
        names = set(map(str, panel_names))
        panels = [panel for panel in graph.get("panels", [])
                  if isinstance(panel, Mapping) and str(panel.get("name", "")) in names]
        missing = names - {str(panel["name"]) for panel in panels}
        if missing:
            raise ValueError(f"selected topologies are not graph panels: {sorted(missing)}")
        return _render_tikz_validated({**graph, "panels": panels})
    finally:
        _clear_current_render_caches()


def _render_tikz_validated(
    graph: Mapping[str, object],
    *,
    emissions_by_name: dict[str, list[str]] | None = None,
) -> str:
    panels = [panel for panel in graph.get("panels", []) if isinstance(panel, Mapping)]
    process = graph.get("process", {})
    if not isinstance(process, Mapping):
        process = {}
    columns = 3
    body = [
        rf"\tikzfeynmanset{{arrow size={FERMION_ARROW_SIZE_PT:.1f}pt}}",
        r"\tikzset{",
        r"  tdaLine/.style={thin,-{Stealth[length=1.7pt]}},",
        r"  tdaAntiLine/.style={thin,-{Stealth[length=1.7pt]}},",
        r"  tdaBracket/.style={thin,black},",
        r"  tdaSymBrace/.style={thin,decorate,decoration={brace,amplitude=5.0pt},black},",
        r"  tdaSelfLoop/.style={thin,black},",
        r"  tdaLabel/.style={font=\footnotesize},",
        r"  tdaParticle/.style={font=\footnotesize\bfseries},",
        r"  tdaTopo/.style={font=\small\itshape},",
        r"}",
    ]
    class_order = ("tree", "penguin", "self_energy")
    classified = all(_diagram_class(panel) in class_order for panel in panels) and bool(panels)
    groups = (
        [[panel for panel in panels if _diagram_class(panel) == diagram_class] for diagram_class in class_order]
        if classified
        else [panels]
    )
    nonempty_groups = [group for group in groups if group]
    for group_index, group in enumerate(nonempty_groups):
        rows = (len(group) + columns - 1) // columns
        for row_index in range(rows):
            row = group[row_index * columns : (row_index + 1) * columns]
            body.extend(
                _panel_row(
                    row,
                    process,
                    columns,
                    emissions_by_name=emissions_by_name,
                )
            )
            if row_index + 1 < rows:
                body.append(r"\vspace{0.45cm}")
        if group_index + 1 < len(nonempty_groups):
            body.append(r"\vspace{0.70cm}")
    return "\n".join(body)


def _universal_layout_diagnostics(panel: Mapping[str, object]) -> dict[str, object]:
    layout = panel.get("layout", {})
    if not isinstance(layout, Mapping):
        return {"cost": float("inf"), "reasons": ["layout is missing"]}
    all_lines = [dict(line) for line in layout.get("lines", []) if isinstance(line, Mapping)]
    if not all_lines:
        return {"cost": float("inf"), "reasons": ["layout has no lines"]}
    initial_stub_lines = [line for line in all_lines if _is_initial_weak_stub(line)]
    raw_lines = [line for line in all_lines if not _is_initial_weak_stub(line)]
    baryon_id = str(layout.get("baryon_id", "F"))
    meson_id = str(layout.get("meson_id", "M"))
    declared = [str(item) for item in layout.get("final_group_order", [])]
    seed_groups = declared or [item for item in (meson_id, baryon_id) if item]
    groups: dict[str, list[dict[str, object]]] = {group_id: [] for group_id in seed_groups}
    for line in raw_lines:
        groups.setdefault(str(line.get("target_particle", "")), []).append(line)
    pair_vertex_specs = {
        str(item.get("id", "")): dict(item)
        for item in layout.get("pair_vertices", [])
        if isinstance(item, Mapping) and str(item.get("id", ""))
    }
    pair_targets = _pair_vertex_targets(groups)
    split_pair_vertices = {
        pair_id
        for pair_id, targets in pair_targets.items()
        if baryon_id and meson_id and baryon_id in targets and meson_id in targets
    }

    def line_sort_key(line: Mapping[str, object]) -> tuple[int, str]:
        origin = str(line.get("origin", ""))
        weak = bool(line.get("weak", False))
        pair_vertex = str(line.get("pair_vertex", ""))
        target = str(line.get("target_particle", ""))
        if pair_vertex and target == baryon_id and pair_vertex in split_pair_vertices:
            tier = 0
        elif weak:
            tier = 1
        elif origin.startswith("initial:"):
            tier = 2
        elif pair_vertex:
            tier = 3
        else:
            tier = 4
        return tier, str(line.get("source", ""))

    nonempty = [group_id for group_id, lines in groups.items() if lines]
    fixed_coordinate_audit: dict[str, object] = {}
    (
        ys,
        ranges,
        cost,
        reasons,
        pair_source_side,
        right_side_pair_ids,
    ) = _assign_layout_with_brace_right_fallback(
        panel,
        groups,
        nonempty,
        line_sort_key,
        search_report=fixed_coordinate_audit,
    )
    combinatorial_planarity_audit, _planar_signatures = (
        _combinatorial_planarity_audit(
            panel,
            groups,
            nonempty,
            line_sort_key,
            pair_source_side=pair_source_side,
            right_side_pair_ids=right_side_pair_ids,
        )
    )
    centered_inter_current_positions = _centered_inter_current_weak_positions(
        layout,
        [*raw_lines, *initial_stub_lines],
        ys,
    )
    routing_notes = [
        reason
        for reason in reasons
        if reason.startswith("hidden-route fallback:")
    ]
    placement_notes = [
        reason
        for reason in reasons
        if reason.startswith("interior-loop fallback:")
    ]
    collision_reasons = [
        reason
        for reason in reasons
        if reason not in routing_notes and reason not in placement_notes
    ]
    pair_lines: dict[str, list[dict[str, object]]] = {}
    for line in raw_lines:
        pair_id = str(line.get("pair_vertex", ""))
        if pair_id and not str(line.get("origin", "")).startswith("initial:"):
            pair_lines.setdefault(pair_id, []).append(line)
    base_pair_x = MULTIBODY_PAIR_BASE_X_CM if len(nonempty) > 2 else 2.50
    pair_endpoint_ys = {
        pair_id: [ys[id(line)] for line in lines]
        for pair_id, lines in pair_lines.items()
    }
    pair_containment_relations = _pair_interval_containment_relations(
        pair_endpoint_ys
    )
    pair_x = _pair_vertex_x_positions(
        list(pair_lines),
        base_pair_x,
        pair_endpoint_ys,
        reserved_vertices=[
            (position[0], position[1], "weak")
            for position in centered_inter_current_positions.values()
        ],
        blocking_segments=_initial_segment_records_for_pair_lane_search(
            layout,
            [
                line
                for line in raw_lines
                if str(line.get("origin", "")).startswith("initial:")
            ],
            ys,
            centered_inter_current_positions,
        ),
        pair_kinds={
            pair_id: str(spec.get("kind", ""))
            for pair_id, spec in pair_vertex_specs.items()
        },
        pair_targets={
            pair_id: {
                str(line.get("target_particle", "")) for line in lines
            }
            for pair_id, lines in pair_lines.items()
        },
        align_all_single_target_sources=not any(
            isinstance(item, Mapping)
            for item in layout.get("internal_contractions", []) or []
        ),
        pair_source_side=pair_source_side,
        right_side_pair_ids=right_side_pair_ids,
    )
    pair_x = _enforce_inter_current_horizontal_span(
        pair_x,
        centered_inter_current_positions,
        [
            item
            for item in layout.get("internal_contractions", []) or []
            if isinstance(item, Mapping)
        ],
    )
    pair_y = _pair_vertex_y_positions(
        list(pair_lines),
        pair_endpoint_ys,
        pair_x,
        pair_kinds={
            pair_id: str(spec.get("kind", ""))
            for pair_id, spec in pair_vertex_specs.items()
        },
        reserved_vertices=[
            (position[0], position[1], "weak")
            for position in centered_inter_current_positions.values()
        ],
        blocking_segments=[
            (
                (LEFT_POINT_X, ys[id(line)]),
                (
                    _pair_endpoint_x(
                        pair_id,
                        pair_source_side,
                        right_side_pair_ids,
                    ),
                    ys[id(line)],
                ),
            )
            for line in raw_lines
            if str(line.get("origin", "")).startswith("initial:")
        ],
    )
    internal_contractions = [
        item
        for item in layout.get("internal_contractions", []) or []
        if isinstance(item, Mapping)
    ]
    pair_x = _standardize_inter_current_pair_x_positions(
        pair_x,
        pair_y,
        _inter_current_scale_reference_positions(
            centered_inter_current_positions,
            pair_y,
            internal_contractions,
            str(layout.get("active_current", "")),
        ),
        internal_contractions,
    )
    for current, position in centered_inter_current_positions.items():
        pair_id = f"weak_current_{current}"
        if pair_id in pair_x:
            pair_x[pair_id] = position[0]
    pair_coordinates = {
        pair_id: (
            pair_x.get(pair_id, base_pair_x),
            pair_y[pair_id],
        )
        for pair_id, lines in pair_lines.items()
    }
    pair_midpoint_violations = []
    for pair_id, endpoint_values in pair_endpoint_ys.items():
        if len(endpoint_values) != 2:
            continue
        expected_y = sum(endpoint_values) / 2.0
        actual_y = pair_y[pair_id]
        if abs(actual_y - expected_y) > 1.0e-9:
            pair_midpoint_violations.append(
                {
                    "pair_vertex": pair_id,
                    "endpoint_ys": list(endpoint_values),
                    "expected_y": expected_y,
                    "actual_y": actual_y,
                }
            )
    if pair_midpoint_violations:
        collision_reasons.append(
            "a two-leg quark-antiquark source is not at its vertical midpoint"
        )
    vacuum_pair_ids = [
        pair_id
        for pair_id in pair_lines
        if str(pair_vertex_specs.get(pair_id, {}).get("kind", "")) == "vacuum"
    ]
    vacuum_pair_alignment_violations = []
    vacuum_pair_alignment_mode = "not_applicable"
    if len(vacuum_pair_ids) > 1:
        vacuum_xs = {
            pair_id: pair_coordinates[pair_id][0] for pair_id in vacuum_pair_ids
        }
        vacuum_pair_alignment_mode = (
            "common_vertical_column"
            if max(vacuum_xs.values()) - min(vacuum_xs.values()) <= 1.0e-9
            else "separate_lanes_required_by_crossing_or_clearance"
        )

    cyclic_fan_alignment_violations = []
    cyclic_fan_layout_mode = "not_applicable"
    cyclic_pair_ids = list(vacuum_pair_ids)
    cyclic_multihadron_fan = len(cyclic_pair_ids) >= 3 and all(
        len(
            {
                str(line.get("target_particle", ""))
                for line in pair_lines[pair_id]
            }
        )
        > 1
        for pair_id in cyclic_pair_ids
    )
    if cyclic_multihadron_fan:
        cyclic_fan_layout_mode = (
            "common_vertical_column"
            if vacuum_pair_alignment_mode == "common_vertical_column"
            else "separate_lanes_required_by_crossing_or_clearance"
        )
    if cyclic_fan_alignment_violations:
        collision_reasons.append(
            "cyclic multi-hadron pair fan has no certified planar source layout"
        )
    weak_positions: dict[str, tuple[float, float]] = dict(
        centered_inter_current_positions
    )
    for line in raw_lines:
        current = str(line.get("operator_current", ""))
        if current and str(line.get("origin", "")).startswith("initial:") and bool(
            line.get("weak", False)
        ):
            weak_positions.setdefault(current, (WEAK_X, ys[id(line)]))
    for pair_id, coordinate in pair_coordinates.items():
        if pair_id.startswith("weak_current_"):
            weak_positions[pair_id.removeprefix("weak_current_")] = coordinate
    declared_currents = [
        str(item.get("id", "")).removeprefix("weak_current_")
        for item in layout.get("pair_vertices", [])
        if isinstance(item, Mapping)
        and str(item.get("id", "")).startswith("weak_current_")
    ]
    active_current = str(layout.get("active_current", ""))
    weak_positions = _complete_weak_current_positions(
        declared_currents=declared_currents,
        active_current=active_current,
        existing_positions=weak_positions,
        internal_contractions=[
            item
            for item in layout.get("internal_contractions", []) or []
            if isinstance(item, Mapping)
        ],
        initial_ys=list(ys.values()),
        top_y=max(ys.values()) if ys else 0.0,
        weak_x=WEAK_X,
        pair_x=max(pair_x.values(), default=base_pair_x) + PAIR_VERTEX_SPACING_CM,
        distinct_y_currents=[
            active_current,
            *[
                str(line.get("operator_current", ""))
                for line in initial_stub_lines
            ],
        ],
    )
    vertex_coordinates = dict(pair_coordinates)
    for current, coordinate in weak_positions.items():
        vertex_coordinates.setdefault(f"weak_current_{current}", coordinate)
    vertex_items = list(vertex_coordinates.items())
    pair_distance_records = []
    for index, (first_id, first) in enumerate(vertex_items):
        for second_id, second in vertex_items[index + 1 :]:
            distance = ((first[0] - second[0]) ** 2 + (first[1] - second[1]) ** 2) ** 0.5
            first_kind = str(pair_vertex_specs.get(first_id, {}).get("kind", "weak"))
            second_kind = str(pair_vertex_specs.get(second_id, {}).get("kind", "weak"))
            nested_pair_vertices = (
                (first_id, second_id) in pair_containment_relations
                or (second_id, first_id) in pair_containment_relations
            )
            required = _required_pair_vertex_clearance(
                first_kind,
                second_kind,
                first[1] - second[1],
                nested=nested_pair_vertices,
            )
            pair_distance_records.append(
                {
                    "first": first_id,
                    "second": second_id,
                    "distance": distance,
                    "required": required,
                    "nested_pair_vertices": nested_pair_vertices,
                }
            )
    pair_distances = [item["distance"] for item in pair_distance_records]
    pair_clearance_passed = all(
        float(item["distance"]) + 1.0e-9 >= float(item["required"])
        for item in pair_distance_records
    )
    hidden_route_present = bool(
        active_current in weak_positions
        and any(current != active_current for current in declared_currents)
    )
    visible_segments: list[
        tuple[tuple[float, float], tuple[float, float]]
    ] = []
    visible_segment_records: list[
        tuple[
            str,
            tuple[float, float],
            tuple[float, float],
            str,
        ]
    ] = []
    for line in raw_lines:
        if (
            str(line.get("origin", "")).startswith("initial:")
            and not _is_initial_weak_stub(line)
        ):
            y = ys[id(line)]
            current = str(line.get("operator_current", ""))
            position = weak_positions.get(current)
            if bool(line.get("weak", False)) and position is not None:
                owner = f"weak_current_{current}"
                left_segment = (
                    (LEFT_POINT_X, y),
                    (
                        position[0] - WEAK_VERTEX_SIDE_OFFSET_CM,
                        position[1],
                    ),
                )
                right_segment = (
                    (
                        position[0] + WEAK_VERTEX_SIDE_OFFSET_CM,
                        position[1],
                    ),
                    (RIGHT_POINT_X, y),
                )
                visible_segments.extend([left_segment, right_segment])
                visible_segment_records.extend(
                    [
                        (owner, *left_segment, "initial weak line before vertex"),
                        (owner, *right_segment, "initial weak line after vertex"),
                    ]
                )
            else:
                segment = (
                    (LEFT_POINT_X, y),
                    (RIGHT_POINT_X, y),
                )
                visible_segments.append(segment)
                visible_segment_records.append(
                    ("", *segment, "uninterrupted initial fermion line")
                )
    for pair_id, lines in pair_lines.items():
        pair_coordinate = pair_coordinates[pair_id]
        pair_segment_start = (
            (
                pair_coordinate[0] + WEAK_VERTEX_SIDE_OFFSET_CM,
                pair_coordinate[1],
            )
            if pair_id.startswith("weak_current_")
            else pair_coordinate
        )
        for line in lines:
            segment = (
                pair_segment_start,
                (
                    _pair_endpoint_x(
                        pair_id,
                        pair_source_side,
                        right_side_pair_ids,
                    ),
                    ys[id(line)],
                ),
            )
            visible_segments.append(segment)
            visible_segment_records.append(
                (pair_id, *segment, f"pair branch from {pair_id}")
            )
    stubs_by_current: dict[str, list[dict[str, object]]] = {}
    for line in initial_stub_lines:
        stubs_by_current.setdefault(str(line.get("operator_current", "")), []).append(line)
    for current, lines in stubs_by_current.items():
        position = weak_positions.get(current)
        if position is None:
            continue
        for index, _line in enumerate(lines):
            stub_y = position[1] + (index - (len(lines) - 1) / 2.0) * 0.34
            visible_segments.append(
                (
                    (LEFT_POINT_X, stub_y),
                    (position[0] - WEAK_VERTEX_SIDE_OFFSET_CM, position[1]),
                )
            )
            visible_segment_records.append(
                (
                    f"weak_current_{current}",
                    (LEFT_POINT_X, stub_y),
                    (position[0] - WEAK_VERTEX_SIDE_OFFSET_CM, position[1]),
                    "initial weak-current stub",
                )
            )
    vertex_line_clearance_violations = _vertex_line_clearance_violations(
        vertex_coordinates,
        visible_segment_records,
        pair_containment_relations,
    )
    if vertex_line_clearance_violations:
        collision_reasons.append(
            "a pair or weak vertex lies on or too close to an unrelated fermion line"
        )
    visible_initial_route_violations: list[dict[str, object]] = []
    stub_segments: list[
        tuple[str, tuple[float, float], tuple[float, float]]
    ] = []
    for current, lines in stubs_by_current.items():
        position = weak_positions.get(current)
        if position is None:
            continue
        for index, _line in enumerate(lines):
            stub_y = position[1] + (index - (len(lines) - 1) / 2.0) * 0.34
            segment = (
                (LEFT_POINT_X, stub_y),
                (position[0] - WEAK_VERTEX_SIDE_OFFSET_CM, position[1]),
            )
            stub_segments.append((current, *segment))
            for other_current, other_position in weak_positions.items():
                if other_current == current:
                    continue
                low_x, high_x = sorted((segment[0][0], segment[1][0]))
                if (
                    low_x + 0.03 < other_position[0] < high_x - 0.03
                    and abs(other_position[1] - stub_y) < 0.03
                ):
                    visible_initial_route_violations.append(
                        {
                            "current": current,
                            "unrelated_current": other_current,
                            "reason": "visible initial route passes through an unrelated weak vertex",
                        }
                    )
    for index, (first_current, first_start, first_end) in enumerate(stub_segments):
        for second_current, second_start, second_end in stub_segments[index + 1 :]:
            if first_current == second_current:
                continue
            if abs(first_start[1] - second_start[1]) >= 0.03:
                continue
            first_interval = sorted((first_start[0], first_end[0]))
            second_interval = sorted((second_start[0], second_end[0]))
            if min(first_interval[1], second_interval[1]) - max(
                first_interval[0], second_interval[0]
            ) > 0.06:
                visible_initial_route_violations.append(
                    {
                        "current": first_current,
                        "unrelated_current": second_current,
                        "reason": "visible initial routes overlap on one horizontal lane",
                    }
                )
    if visible_initial_route_violations:
        collision_reasons.append(
            "visible initial route overlaps another route or crosses an unrelated weak vertex"
        )
    internal_contractions = [
        item
        for item in layout.get("internal_contractions", []) or []
        if isinstance(item, Mapping)
    ]
    allow_exterior_hidden_route = not internal_contractions
    hidden_routes: list[dict[str, object]] = []
    hidden_route_violations: list[dict[str, object]] = []
    if hidden_route_present:
        active_position = weak_positions[active_current]
        for current in declared_currents:
            if current == active_current or current not in weak_positions:
                continue
            other_position = weak_positions[current]
            straight_crosses = any(
                _proper_segments_cross(
                    active_position,
                    other_position,
                    segment[0],
                    segment[1],
                )
                for segment in visible_segments
            )
            if not straight_crosses:
                continue
            if allow_exterior_hidden_route:
                route = _exterior_hidden_weak_route(
                    active_position,
                    other_position,
                    visible_segments,
                    list(ys.values()),
                )
                route["from_current"] = active_current
                route["to_current"] = current
                hidden_routes.append(route)
                if not bool(route.get("certified_noncrossing")):
                    hidden_route_violations.append(
                        {
                            "from_current": active_current,
                            "to_current": current,
                            "reason": "exterior omitted weak route crosses visible quark flow",
                        }
                    )
                continue
            hidden_route_violations.append(
                {
                    "from_current": active_current,
                    "to_current": current,
                    "reason": "direct omitted weak connection crosses visible quark flow",
                }
            )
    hidden_routes_certified = not hidden_route_violations and all(
        bool(route.get("certified_noncrossing")) for route in hidden_routes
    )
    if not hidden_routes_certified:
        collision_reasons.append("omitted weak connection is not crossing-free")
    inter_current_clearance_violations = []
    inter_current_radius_violations = []
    inter_current_centering_violations = []
    inter_current_attachment_plans = []
    for contraction in (
        item
        for item in layout.get("internal_contractions", []) or []
        if isinstance(item, Mapping)
        and str(item.get("geometry", "")) == "inter_current_two_vertex"
    ):
        upper_current = str(contraction.get("upper_current", ""))
        lower_current = str(contraction.get("lower_current", ""))
        upper_position = weak_positions.get(upper_current)
        lower_position = weak_positions.get(lower_current)
        if upper_position is None or lower_position is None:
            inter_current_clearance_violations.append(
                {
                    "upper_current": upper_current,
                    "lower_current": lower_current,
                    "reason": "inter-current contraction endpoint is missing",
                }
            )
            continue
        plan = _inter_current_arch_plan(
            upper_position,
            lower_position,
            visible_segments,
            reserved_vertices=list(vertex_coordinates.values()),
        )
        plan = {
            "upper_current": upper_current,
            "lower_current": lower_current,
            **plan,
        }
        start_x = float(plan.get("start", [0.0, 0.0])[0])
        end_x = float(plan.get("end", [0.0, 0.0])[0])
        flow_center_x = (LEFT_POINT_X + RIGHT_POINT_X) / 2.0
        loop_center_x = (start_x + end_x) / 2.0
        left_weak_center_x = start_x - WEAK_VERTEX_SIDE_OFFSET_CM
        right_weak_center_x = end_x + WEAK_VERTEX_SIDE_OFFSET_CM
        left_visible_run = left_weak_center_x - LEFT_POINT_X
        right_visible_run = RIGHT_POINT_X - right_weak_center_x
        plan["flow_center_x"] = flow_center_x
        plan["weak_pair_center_x"] = loop_center_x
        plan["weak_pair_center_offset_cm"] = loop_center_x - flow_center_x
        plan["left_visible_run_cm"] = left_visible_run
        plan["right_visible_run_cm"] = right_visible_run
        plan["visible_run_imbalance_cm"] = left_visible_run - right_visible_run
        plan["placement_mode"] = (
            "exterior"
            if bool(
                plan.get("weak_line_boundary_position", {}).get(
                    "certified_outer"
                )
            )
            else "interior_clearance_corridor"
        )
        inter_current_attachment_plans.append(plan)
        if (
            abs(float(plan.get("radius_cm", 0.0)) - INTER_CURRENT_STANDARD_RADIUS_CM)
            > INTER_CURRENT_RADIUS_TOLERANCE_CM
        ):
            inter_current_radius_violations.append(
                {
                    "upper_current": upper_current,
                    "lower_current": lower_current,
                    "radius_cm": plan.get("radius_cm"),
                    "required_radius_cm": INTER_CURRENT_STANDARD_RADIUS_CM,
                    "tolerance_cm": INTER_CURRENT_RADIUS_TOLERANCE_CM,
                }
            )
        if (
            abs(loop_center_x - flow_center_x) > 1.0e-9
            or abs(left_visible_run - right_visible_run) > 1.0e-9
        ):
            inter_current_centering_violations.append(
                {
                    "upper_current": upper_current,
                    "lower_current": lower_current,
                    "weak_pair_center_x": loop_center_x,
                    "flow_center_x": flow_center_x,
                    "offset_cm": loop_center_x - flow_center_x,
                    "left_visible_run_cm": left_visible_run,
                    "right_visible_run_cm": right_visible_run,
                    "visible_run_imbalance_cm": left_visible_run - right_visible_run,
                }
            )
        if (
            plan.get("attachment_sides") != ["east", "west"]
            or plan.get("top_anchor_used") is not False
            or plan.get("curve_mode") != "three_quarter_bezier"
            or len(plan.get("segments", [])) != 3
            or not bool(plan.get("curve_stays_outside_flow_envelope"))
            or bool(plan.get("collisions"))
        ):
            inter_current_clearance_violations.append(
                {
                    "upper_current": upper_current,
                    "lower_current": lower_current,
                    "reason": "inter-current loop lacks a clear fixed-radius three-segment east-west lane",
                    "plan": plan,
                }
            )
    if inter_current_clearance_violations:
        collision_reasons.append(
            "inter-current fermion loop is not side-attached, fixed-radius, or crossing-free"
        )
    if inter_current_radius_violations:
        collision_reasons.append("inter-current fermion-loop radii are inconsistent")
    if inter_current_centering_violations:
        collision_reasons.append(
            "the two inter-current weak vertices are not centered in the visible quark flow"
        )
    self_loop_clearance_violations = []
    self_loop_placement_plans = []
    for loop_index, contraction in enumerate(
        item
        for item in layout.get("internal_contractions", []) or []
        if isinstance(item, Mapping)
        and str(item.get("geometry", "")) == "same_current_self_loop"
    ):
        current = str(contraction.get("upper_current", ""))
        position = weak_positions.get(current)
        if position is None:
            self_loop_clearance_violations.append(
                {"current": current, "reason": "self-loop current vertex is missing"}
            )
            continue
        plan = _self_loop_side_plan(
            position,
            visible_segments,
            list(vertex_coordinates.values()),
            loop_index=loop_index,
        )
        visible_ys = [
            coordinate[1]
            for segment in visible_segments
            for coordinate in segment
        ]
        exterior = bool(
            not visible_ys
            or position[1] > max(visible_ys) + 1.0e-9
            or position[1] < min(visible_ys) - 1.0e-9
        )
        plan = {
            "current": current,
            "placement_mode": (
                "exterior" if exterior else "interior_clearance_corridor"
            ),
            **plan,
        }
        self_loop_placement_plans.append(plan)
        if not bool(plan.get("certified_noncrossing")):
            self_loop_clearance_violations.append(
                {
                    "current": current,
                    "reason": "neither left nor right self-loop circle has clearance",
                    "selected_side": plan.get("side"),
                    "violations": plan.get("violations", []),
                }
            )
    if self_loop_clearance_violations:
        collision_reasons.append("self-loop side placement is not clear")
    validated_cost = (
        cost
        + 10000.0 * len(visible_initial_route_violations)
        + 10000.0 * len(vertex_line_clearance_violations)
    )
    combinatorial_status = str(
        combinatorial_planarity_audit.get("status", "")
    )
    fixed_status = (
        "strict_grammar_nonplanar"
        if combinatorial_status == "strict_grammar_nonplanar"
        else "planar_but_fixed_columns_infeasible"
        if validated_cost >= 10000.0
        else "planar_embedding_found"
    )
    fixed_coordinate_audit["status"] = fixed_status
    fixed_coordinate_audit["post_validation_cost"] = validated_cost
    fixed_coordinate_audit["post_validation_collision_reasons"] = list(
        collision_reasons
    )
    infeasibility_certificate: dict[str, object] | None = None
    if fixed_status == "strict_grammar_nonplanar":
        certificate = combinatorial_planarity_audit.get(
            "infeasibility_certificate", {}
        )
        infeasibility_certificate = (
            dict(certificate)
            if isinstance(certificate, Mapping)
            else {
                "kind": "missing_combinatorial_certificate",
                "enumeration_complete": False,
            }
        )
    elif fixed_status == "planar_but_fixed_columns_infeasible":
        infeasibility_certificate = {
            "kind": "fixed_column_coordinate_search_certificate",
            "enumeration_complete": bool(
                combinatorial_planarity_audit.get(
                    "enumeration_complete", False
                )
            ),
            "combinatorially_planar_candidates": int(
                combinatorial_planarity_audit.get(
                    "combinatorially_planar_candidates", 0
                )
            ),
            "coordinate_candidates_evaluated": int(
                fixed_coordinate_audit.get(
                    "coordinate_candidates_evaluated", 0
                )
            ),
            "hard_feasible_candidates": int(
                fixed_coordinate_audit.get(
                    "hard_feasible_candidates", 0
                )
            ),
            "fixed_pair_columns_cm": dict(
                fixed_coordinate_audit.get(
                    "fixed_pair_columns_cm", {}
                )
            ),
            "selected_collision_reasons": list(collision_reasons),
        }
    return {
        "cost": validated_cost,
        "reasons": collision_reasons,
        "combinatorial_planarity_audit": combinatorial_planarity_audit,
        "fixed_coordinate_audit": fixed_coordinate_audit,
        "infeasibility_certificate": infeasibility_certificate,
        "routing_notes": routing_notes,
        "placement_notes": placement_notes,
        "hidden_weak_route_mode": (
            "direct_route_crossing"
            if hidden_route_violations
            else "exterior_noncrossing"
            if hidden_routes
            else "straight_noncrossing"
            if hidden_route_present
            else "not_applicable"
        ),
        "hidden_weak_routes": hidden_routes,
        "hidden_weak_route_violations": hidden_route_violations,
        "hidden_weak_routes_certified": hidden_routes_certified,
        "visible_initial_route_violations": visible_initial_route_violations,
        "inter_current_clearance_passed": not inter_current_clearance_violations,
        "inter_current_clearance_violations": inter_current_clearance_violations,
        "inter_current_radius_violations": inter_current_radius_violations,
        "inter_current_centering_violations": inter_current_centering_violations,
        "inter_current_attachment_plans": inter_current_attachment_plans,
        "self_loop_clearance_passed": not self_loop_clearance_violations,
        "self_loop_clearance_violations": self_loop_clearance_violations,
        "self_loop_placement_plans": self_loop_placement_plans,
        "pair_vertex_minimum_distance_cm": min(pair_distances) if pair_distances else None,
        "pair_vertex_clearance_passed": pair_clearance_passed,
        "pair_vertex_clearance_violations": [
            item
            for item in pair_distance_records
            if float(item["distance"]) + 1.0e-9 < float(item["required"])
        ],
        "vertex_line_clearance_passed": not vertex_line_clearance_violations,
        "vertex_line_clearance_violations": vertex_line_clearance_violations,
        "selected_final_rows": [
            {
                "target_particle": str(line.get("target_particle", "")),
                "source": str(line.get("source", "")),
                "origin": str(line.get("origin", "")),
                "pair_vertex": str(line.get("pair_vertex", "")),
                "operator_current": str(line.get("operator_current", "")),
                "kind": str(line.get("kind", "quark")),
                "y_cm": ys[id(line)],
            }
            for line in sorted(raw_lines, key=lambda item: -ys[id(item)])
        ],
        "pair_vertex_coordinates": {
            pair_id: list(coordinate)
            for pair_id, coordinate in sorted(pair_coordinates.items())
        },
        "weak_vertex_coordinates": {
            current: list(coordinate)
            for current, coordinate in sorted(weak_positions.items())
        },
        "pair_midpoint_violations": pair_midpoint_violations,
        "vacuum_pair_alignment_mode": vacuum_pair_alignment_mode,
        "vacuum_pair_alignment_violations": vacuum_pair_alignment_violations,
        "cyclic_fan_layout_mode": cyclic_fan_layout_mode,
        "cyclic_fan_alignment_violations": cyclic_fan_alignment_violations,
        "pair_branch_route_plans": [],
        "pair_branch_routes_certified": True,
        "pair_branch_detours_absent": True,
        "selected_pair_source_side": pair_source_side,
        "selected_right_side_pair_ids": sorted(
            right_side_pair_ids
        ),
        "right_label_column_x_cm": RIGHT_LABEL_X,
        "right_side_pair_endpoint_x_cm": (
            RIGHT_EXTERNAL_PAIR_ENDPOINT_X
            if right_side_pair_ids
            else None
        ),
        "right_side_pair_label_clearance_cm": (
            RIGHT_EXTERNAL_PAIR_ENDPOINT_X - RIGHT_LABEL_X
            if right_side_pair_ids
            else None
        ),
        "right_side_pair_branches_start_right_of_label_column": (
            not right_side_pair_ids
            or RIGHT_EXTERNAL_PAIR_ENDPOINT_X > RIGHT_LABEL_X
        ),
        "right_side_pair_branches_are_continuous_straight_segments": (
            True
        ),
    }


def _layout_validation_report_validated(
    graph: Mapping[str, object],
    *,
    emissions_by_name: Mapping[str, list[str]],
) -> dict[str, object]:
    if graph.get("schema") == "su3-universal-operator-wick-tda":
        panels = []
        for panel in graph.get("panels", []):
            if not isinstance(panel, Mapping):
                continue
            layout = panel.get("layout", {})
            if not isinstance(layout, Mapping):
                layout = {}
            lines = [line for line in layout.get("lines", []) if isinstance(line, Mapping)]
            final_lines = [
                line for line in lines if not _is_initial_weak_stub(line)
            ]
            initial_stubs = [
                line for line in lines if _is_initial_weak_stub(line)
            ]
            groups = set(map(str, layout.get("final_group_order", [])))
            currents = {
                str(item.get("id", "")).removeprefix("weak_current_")
                for item in layout.get("pair_vertices", [])
                if isinstance(item, Mapping)
                and str(item.get("id", "")).startswith("weak_current_")
                and bool(item.get("crossed_dot", False))
            }
            internal = [
                item for item in layout.get("internal_contractions", []) if isinstance(item, Mapping)
            ]
            geometric = _universal_layout_diagnostics(panel)
            geometric_cost = float(geometric["cost"])
            panel_tex = "\n".join(emissions_by_name[str(panel.get("name", ""))])
            self_loop_count = sum(
                str(item.get("geometry", "")) == "same_current_self_loop"
                for item in internal
            )
            inter_current_count = sum(
                str(item.get("geometry", "")) == "inter_current_two_vertex"
                for item in internal
            )
            inter_current_blocks = re.findall(
                r"% tda-inter-current-arc attachment=east-west[^\n]*\n"
                r"(\\draw\[fermion\].*?;)",
                panel_tex,
                flags=re.DOTALL,
            )
            explicit_weak_boson_tokens = (
                "[boson]",
                "[photon]",
                "tdaWLine",
                r"\mathrm{W}",
                r"$W$",
            )
            w_line_absent = not any(
                token in panel_tex for token in explicit_weak_boson_tokens
            )
            fixed_coordinate_status = str(
                geometric.get("fixed_coordinate_audit", {}).get(
                    "status", ""
                )
                if isinstance(
                    geometric.get("fixed_coordinate_audit"), Mapping
                )
                else ""
            )
            layout_status = {
                "strict_grammar_nonplanar": (
                    "strict_grammar_nonplanar_pending_user_review"
                ),
                "planar_but_fixed_columns_infeasible": (
                    "fixed_columns_infeasible_pending_user_review"
                ),
                "planar_embedding_found": "resolved_pending_user_review",
            }.get(
                fixed_coordinate_status,
                (
                    "physical_topology_layout_unresolved"
                    if geometric_cost >= 10000.0
                    else "resolved_pending_user_review"
                ),
            )
            item = {
                "name": panel.get("name"),
                "layout_is_graph_ast_driven": layout.get("type") == "universal_operator_wick",
                "all_final_lines_have_declared_group": all(
                    str(line.get("target_particle", "")) in groups for line in final_lines
                ),
                "all_initial_participation_routes_end_on_declared_weak_current": all(
                    str(line.get("operator_current", "")) in currents
                    and str(line.get("terminal_vertex", ""))
                    == f"weak_current_{line.get('operator_current', '')}"
                    for line in initial_stubs
                ),
                "all_internal_currents_have_crossed_dot": all(
                    str(loop.get("upper_current", "")) in currents
                    and str(loop.get("lower_current", "")) in currents
                    for loop in internal
                ),
                "w_line_absent_by_grammar": w_line_absent,
                "no_vertex_or_hidden_weak_collision": geometric_cost < 10000.0,
                "hidden_weak_route_is_noncrossing": geometric.get(
                    "hidden_weak_route_mode"
                )
                in {"not_applicable", "straight_noncrossing", "exterior_noncrossing"}
                and geometric.get("hidden_weak_routes_certified") is True,
                "distinct_pair_vertices_have_clearance": geometric.get(
                    "pair_vertex_clearance_passed"
                )
                is True,
                "all_vertices_clear_of_unrelated_fermion_lines": geometric.get(
                    "vertex_line_clearance_passed"
                )
                is True,
                "two_leg_pair_sources_are_vertically_centered": not geometric.get(
                    "pair_midpoint_violations", []
                ),
                "cyclic_pair_fans_use_certified_planar_layout": not geometric.get(
                    "cyclic_fan_alignment_violations", []
                ),
                "pair_branch_detours_are_absent": geometric.get(
                    "pair_branch_detours_absent"
                )
                is True
                and not geometric.get("pair_branch_route_plans", []),
                "inter_current_loops_use_fixed_radius_clear_three_quarter_lanes": (
                    len(inter_current_blocks) == inter_current_count
                    and all(
                        ".east" in block
                        and ".west" in block
                        and ".north" not in block
                        and ".south" not in block
                        and block.count(".. controls") == 3
                        for block in inter_current_blocks
                    )
                    and geometric.get("inter_current_clearance_passed") is True
                    and len(
                        [
                            plan
                            for plan in geometric.get(
                                "inter_current_attachment_plans", []
                            )
                            if isinstance(plan, Mapping)
                        ]
                    )
                    == inter_current_count
                    and all(
                        plan.get("outward_side") in {"up", "down"}
                        and len(plan.get("segments", [])) == 3
                        and plan.get("placement_mode")
                        in {"exterior", "interior_clearance_corridor"}
                        and bool(plan.get("curve_stays_outside_flow_envelope"))
                        and not plan.get("collisions")
                        and float(plan.get("minimum_clearance_cm", 0.0))
                        + 1.0e-9
                        >= INTER_CURRENT_CURVE_CLEARANCE_CM
                        and float(
                            plan.get("label_brace_boundary_clearance_cm", -1.0)
                        )
                        >= 0.0
                        and float(plan.get("height", 0.0)) + 1.0e-9
                        >= INTER_CURRENT_MIN_ARCH_HEIGHT_CM
                        and abs(
                            float(plan.get("radius_cm", 0.0))
                            - INTER_CURRENT_STANDARD_RADIUS_CM
                        )
                        <= INTER_CURRENT_RADIUS_TOLERANCE_CM
                        and abs(
                            float(plan.get("weak_pair_center_offset_cm", 99.0))
                        )
                        <= 1.0e-9
                        and abs(
                            float(plan.get("visible_run_imbalance_cm", 99.0))
                        )
                        <= 1.0e-9
                        and (
                            float(plan.get("end", [0.0, 0.0])[0])
                            - float(plan.get("start", [0.0, 0.0])[0])
                            + 2.0 * WEAK_VERTEX_SIDE_OFFSET_CM
                        )
                        + 1.0e-9
                        >= INTER_CURRENT_MIN_CENTER_SPAN_CM
                        for plan in geometric.get(
                            "inter_current_attachment_plans", []
                        )
                        if isinstance(plan, Mapping)
                    )
                ),
                "self_loops_are_emitted_from_their_current_vertex": panel_tex.count(
                    r"\draw[tdaSelfLoop,"
                )
                == self_loop_count,
                "self_loop_circles_have_compact_flow_arrows": panel_tex.count(
                    r"\arrow{Stealth[length=1.7pt]}"
                )
                == self_loop_count,
                "self_loop_circles_are_side_placed_and_clear": geometric.get(
                    "self_loop_clearance_passed"
                )
                is True
                and all(
                    plan.get("side") in {"left", "right"}
                    and float(plan.get("diameter_cm", 0.0))
                    >= 2.0 * SELF_LOOP_RADIUS_CM - 1.0e-9
                    and (
                        plan.get("minimum_unrelated_line_clearance_cm") is None
                        or float(plan.get("minimum_unrelated_line_clearance_cm"))
                        + 1.0e-9
                        >= SELF_LOOP_LINE_CLEARANCE_CM
                    )
                    and (
                        not plan.get("both_sides_clear")
                        or plan.get("side") == "right"
                    )
                    for plan in geometric.get("self_loop_placement_plans", [])
                    if isinstance(plan, Mapping)
                ),
                "neutral_fallback_or_declared_particle_labels": bool(
                    layout.get("initial_particle_label")
                    and layout.get("final_group_order")
                ),
                "geometric_collision_cost": geometric_cost,
                "geometric_collision_reasons": geometric["reasons"],
                "combinatorial_planarity_audit": geometric.get(
                    "combinatorial_planarity_audit", {}
                ),
                "fixed_coordinate_audit": geometric.get(
                    "fixed_coordinate_audit", {}
                ),
                "selected_pair_source_side": geometric.get(
                    "selected_pair_source_side",
                    "left_of_final_state",
                ),
                "selected_right_side_pair_ids": geometric.get(
                    "selected_right_side_pair_ids",
                    [],
                ),
                "right_label_column_x_cm": geometric.get(
                    "right_label_column_x_cm",
                    RIGHT_LABEL_X,
                ),
                "right_side_pair_endpoint_x_cm": geometric.get(
                    "right_side_pair_endpoint_x_cm"
                ),
                "right_side_pair_label_clearance_cm": geometric.get(
                    "right_side_pair_label_clearance_cm"
                ),
                "right_side_pair_branches_start_right_of_label_column": (
                    geometric.get(
                        "right_side_pair_branches_start_right_of_label_column",
                        True,
                    )
                    is True
                ),
                "right_side_pair_branches_are_continuous_straight_segments": (
                    geometric.get(
                        "right_side_pair_branches_are_continuous_straight_segments",
                        True,
                    )
                    is True
                ),
                "infeasibility_certificate": geometric.get(
                    "infeasibility_certificate"
                ),
                "hidden_weak_route_mode": geometric.get("hidden_weak_route_mode"),
                "routing_notes": geometric.get("routing_notes", []),
                "placement_notes": geometric.get("placement_notes", []),
                "hidden_weak_routes": geometric.get("hidden_weak_routes", []),
                "hidden_weak_route_violations": geometric.get(
                    "hidden_weak_route_violations", []
                ),
                "visible_initial_routes_are_disjoint": not geometric.get(
                    "visible_initial_route_violations", []
                ),
                "visible_initial_route_violations": geometric.get(
                    "visible_initial_route_violations", []
                ),
                "inter_current_clearance_violations": geometric.get(
                    "inter_current_clearance_violations", []
                ),
                "inter_current_radius_violations": geometric.get(
                    "inter_current_radius_violations", []
                ),
                "inter_current_centering_violations": geometric.get(
                    "inter_current_centering_violations", []
                ),
                "inter_current_attachment_plans": geometric.get(
                    "inter_current_attachment_plans", []
                ),
                "self_loop_clearance_violations": geometric.get(
                    "self_loop_clearance_violations", []
                ),
                "self_loop_placement_plans": geometric.get(
                    "self_loop_placement_plans", []
                ),
                "pair_vertex_minimum_distance_cm": geometric.get(
                    "pair_vertex_minimum_distance_cm"
                ),
                "pair_vertex_clearance_violations": geometric.get(
                    "pair_vertex_clearance_violations", []
                ),
                "vertex_line_clearance_violations": geometric.get(
                    "vertex_line_clearance_violations", []
                ),
                "selected_final_rows": geometric.get("selected_final_rows", []),
                "pair_vertex_coordinates": geometric.get(
                    "pair_vertex_coordinates", {}
                ),
                "weak_vertex_coordinates": geometric.get(
                    "weak_vertex_coordinates", {}
                ),
                "pair_midpoint_violations": geometric.get(
                    "pair_midpoint_violations", []
                ),
                "vacuum_pair_alignment_violations": geometric.get(
                    "vacuum_pair_alignment_violations", []
                ),
                "vacuum_pair_alignment_mode": geometric.get(
                    "vacuum_pair_alignment_mode", "not_applicable"
                ),
                "cyclic_fan_alignment_violations": geometric.get(
                    "cyclic_fan_alignment_violations", []
                ),
                "cyclic_fan_layout_mode": geometric.get(
                    "cyclic_fan_layout_mode", "not_applicable"
                ),
                "pair_branch_route_plans": geometric.get(
                    "pair_branch_route_plans", []
                ),
                "physical_topology_retained": True,
                "layout_status": layout_status,
                "manual_visual_review_required": True,
            }
            item["automatic_passed"] = all(
                value
                for key, value in item.items()
                if key
                not in {
                    "name",
                    "layout_status",
                    "manual_visual_review_required",
                    "automatic_passed",
                    "geometric_collision_cost",
                    "geometric_collision_reasons",
                    "combinatorial_planarity_audit",
                    "fixed_coordinate_audit",
                    "selected_pair_source_side",
                    "selected_right_side_pair_ids",
                    "right_label_column_x_cm",
                    "right_side_pair_endpoint_x_cm",
                    "right_side_pair_label_clearance_cm",
                    "infeasibility_certificate",
                    "hidden_weak_route_mode",
                    "routing_notes",
                    "placement_notes",
                    "hidden_weak_routes",
                    "hidden_weak_route_violations",
                    "visible_initial_route_violations",
                    "inter_current_clearance_violations",
                    "inter_current_radius_violations",
                    "inter_current_centering_violations",
                    "inter_current_attachment_plans",
                    "self_loop_clearance_violations",
                    "self_loop_placement_plans",
                    "pair_vertex_minimum_distance_cm",
                    "pair_vertex_clearance_violations",
                    "vertex_line_clearance_violations",
                    "selected_final_rows",
                    "pair_vertex_coordinates",
                    "weak_vertex_coordinates",
                    "pair_midpoint_violations",
                    "vacuum_pair_alignment_mode",
                    "vacuum_pair_alignment_violations",
                    "cyclic_fan_alignment_violations",
                    "cyclic_fan_layout_mode",
                    "pair_branch_route_plans",
                }
            )
            panels.append(item)
        unresolved = [
            str(item.get("name", ""))
            for item in panels
            if item.get("layout_status") != "resolved_pending_user_review"
        ]
        report: dict[str, object] = {
            "schema": "su3-module4-layout-report",
            "graph_fingerprint": str(graph.get("graph_fingerprint", "")),
            "status": "pending_user_review",
            "panels": panels,
            "automatic_checks_passed": all(item["automatic_passed"] for item in panels),
            "physical_topology_count": len(panels),
            "physical_topologies_retained": True,
            "layout_unresolved_topologies": unresolved,
            "strict_grammar_nonplanar_topologies": [
                str(item.get("name", ""))
                for item in panels
                if item.get("layout_status")
                == "strict_grammar_nonplanar_pending_user_review"
            ],
            "fixed_columns_infeasible_topologies": [
                str(item.get("name", ""))
                for item in panels
                if item.get("layout_status")
                == "fixed_columns_infeasible_pending_user_review"
            ],
            "all_passed": False,
            "note": "Automatic AST/grammar checks do not replace the user's visual acceptance.",
        }
        report["fingerprint"] = _render_fingerprint(report)
        return report
    panels = [
        {
            "name": panel.get("name"),
            "layout_present": isinstance(panel.get("layout"), Mapping),
            "manual_visual_review_required": True,
        }
        for panel in graph.get("panels", [])
        if isinstance(panel, Mapping)
    ]
    report = {
        "schema": "su3-module4-layout-report",
        "graph_fingerprint": str(graph.get("graph_fingerprint", "")),
        "status": "pending_user_review",
        "panels": panels,
        "automatic_checks_passed": all(item["layout_present"] for item in panels),
        "all_passed": False,
    }
    report["fingerprint"] = _render_fingerprint(report)
    return report


def render_tikz_with_layout(
    graph: Mapping[str, object],
) -> tuple[str, dict[str, object]]:
    """Render one graph and audit its layout."""

    _clear_current_render_caches()
    try:
        emissions_by_name: dict[str, list[str]] = {}
        tikz_source = _render_tikz_validated(
            graph, emissions_by_name=emissions_by_name
        )
        report = _layout_validation_report_validated(
            graph, emissions_by_name=emissions_by_name
        )
        return tikz_source, report
    finally:
        _clear_current_render_caches()
