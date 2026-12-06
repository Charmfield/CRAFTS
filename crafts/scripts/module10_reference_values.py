"""Reference branching fractions: the values that turn measured ratios into absolute branching fractions.

Before selection, every reference channel whose value a selectable value needs is asked once, roots first, and
its chosen value is then used unchanged everywhere in the run: in the skill's own normalizations, in place of the
reference value an author used for a derived absolute value, and as that channel's preferred value when it is a
channel of the mode.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from typing import Callable, Mapping, Sequence

from module11_pdg import PDG_API, PDG_SITE
from user_questions import (MANY_OPTIONS, OWN_VALUE_HINT, OWN_VALUE_LABEL, SEPARATE_QUESTIONS,
                            UNICODE_FORMULAS)

REFERENCE_EVENT = "module10_reference_value_required"


def _local(component_id: object) -> str:
    return str(component_id).removeprefix("component:")


def signature_key(signature: Mapping[str, object]) -> tuple:
    """Parent, daughter multiset, scope and qualifier: the identity of one reference decay."""
    return (_local(signature["parent_component_id"]),
            tuple(sorted(_local(c) for c in signature["daughter_component_multiset"])),
            str(signature["dynamical_scope"]),
            json.dumps(signature["dynamical_qualifier"], sort_keys=True))


def normalization_channels(database_modes: Mapping[str, object], rows: Sequence[Mapping[str, object]],
                           parents: set[str]) -> list[dict[str, object]]:
    """Each parent's normalization channel: the decay most of its ratios are measured against.

    Counted over the whole experimental database (every mode of the parent) and this run's collected ratios, so
    one mode's few ratios cannot hide it. A tie keeps every tied decay. These are always asked.
    """
    from collections import Counter, defaultdict
    counts, signatures = defaultdict(Counter), {}
    def count(signature):
        key = signature_key(signature)
        if key[0] in parents:
            counts[key[0]][key] += 1
            signatures.setdefault(key, deepcopy(dict(signature)))
    for mode in database_modes.values():
        for channel in mode.get("channels", ()):
            for measurement in channel["measurements"]:
                for representation in measurement["representations"]:
                    if (representation["observable_form"] == "relative_branching_fraction"
                            and representation["numeric_result"]["relation"] == "equality"):
                        count(representation["denominator_signature"])
    for row in rows:
        if row["observable_form"] == "relative_branching_fraction" and row["numeric_result"]["relation"] == "equality":
            count(row["denominator_signature"])
    return [signatures[key] for counter in counts.values() for key, n in sorted(counter.items())
            if n == max(counter.values())]


# ---------------------------------------------------------------- exact values
def exact_value(central: Decimal, plus: Decimal, minus: Decimal, label: str) -> dict[str, object]:
    """One equality value with one uncertainty component, in the sealed exact-value shape."""
    scale = Decimal(1).scaleb(central.adjusted()) if central else Decimal(1)
    return {"relation": "equality", "approximation": "exact", "central_decimal": format(central, "f"),
            "interval_lower_decimal": None, "interval_upper_decimal": None,
            "lower_boundary": "not_applicable", "upper_boundary": "not_applicable",
            "uncertainty_components": [{"kind": "symmetric" if plus == minus else "asymmetric", "label": label,
                                        "minus_decimal": format(minus, "f"), "plus_decimal": format(plus, "f"),
                                        "minus_relation": "=", "plus_relation": "="}],
            "scale_decimal": format(scale, "f"), "normalization_kind": "power_of_ten" if scale != 1 else "identity",
            "unit_kind": "dimensionless", "unit_literal": "", "confidence_level_decimal": None}


_PDG_VALUE = re.compile(r"^\(?\s*(?P<c>[0-9.]+)\s*(?:\+-\s*(?P<s>[0-9.]+)|\+\s*(?P<p>[0-9.]+)\s*-\s*(?P<m>[0-9.]+))"
                        r"\s*\)?\s*(?:E(?P<e>[+-]?\d+))?\s*$")


def _pdg_exact(record: Mapping[str, object]) -> dict[str, object] | None:
    """A PDG summary value as printed, e.g. (6.37+-0.21)E-2 or (1.6+0.6-0.4)E-3; limits are no value."""
    match = _PDG_VALUE.match(str(record.get("value_text") or "").replace(" ", ""))
    if match is None:
        return None
    power = Decimal(1).scaleb(int(match["e"] or 0))
    plus, minus = (match["s"], match["s"]) if match["s"] else (match["p"], match["m"])
    return exact_value(Decimal(match["c"]) * power, Decimal(plus) * power, Decimal(minus) * power, "total")


def pdg_branching_fraction(fetch: Callable[[str, str], bytes], signature: Mapping[str, object],
                           cache: dict) -> dict[str, object] | None:
    """The current PDG value of one reference decay, read from its parent's summary (one request per parent)."""
    from module10_documentary import (_parse_pdg_directory, _pdg_parent_entry, _pdg_quantity_definition,
                                      _plain_text)

    if "entries" not in cache:
        info = json.loads(fetch(f"{PDG_API}/info", "json"))
        cache["edition"], cache["citation"] = str(info.get("edition") or ""), str(info.get("citation") or "")
        cache["entries"] = _parse_pdg_directory(
            fetch(f"{PDG_SITE}/{cache['edition']}/listings/contents_listings.html", "html")).entries
    entry = _pdg_parent_entry(cache["entries"], _local(signature["parent_component_id"]))
    if entry is None:
        return None
    if entry.pdgid not in cache:
        cache[entry.pdgid] = json.loads(fetch(f"{PDG_API}/summaries/{entry.pdgid}", "json"))
    quantities = ((cache[entry.pdgid].get("summaries") or {}).get("branching_fractions")) or []
    wanted, section = signature_key(signature), None
    for raw in sorted((q for q in quantities if isinstance(q, Mapping)),
                      key=lambda q: q.get("mode_number") if isinstance(q.get("mode_number"), int) else 0):
        # A section header stands on the first mode of its group; "relative to X" sections quote ratios.
        section = _plain_text(raw.get("section") or "") or section
        description = _plain_text(raw.get("description") or "")
        definition = _pdg_quantity_definition(description, section)
        # A scalar product B(X -> S Y) B(S -> a b) is never a value of the reference decay itself.
        if definition is None or definition.get("relation") == "product":
            continue
        keys = {name: signature_key({"parent_component_id": operand["identity"]["parent_component_id"],
                                     "daughter_component_multiset": operand["identity"]["daughter_component_ids"],
                                     "dynamical_scope": operand["scope"], "dynamical_qualifier": operand["qualifier"]})
                for name, operand in definition.items()}
        # A "relative to X" section quotes X itself absolutely; every other mode there is a ratio.
        if keys["decay"] != wanted or keys.get("denominator", wanted) != wanted:
            continue
        values = raw.get("pdg_values") or []
        record = next((v for v in values if v.get("type") == "OUR FIT"), values[0] if values else None)
        value = _pdg_exact(record) if record else None
        if value is None:
            return None
        return {"exact_value": value, "pdgid": str(raw.get("pdgid")), "edition": cache["edition"],
                "citation": cache["citation"], "description": description,
                "url": f"{PDG_API}/summaries/{raw.get('pdgid')}"}
    return None


# ---------------------------------------------------------------- scalar-meson decays
# A product B(X -> S Y) B(S -> a b) becomes B(X -> S Y) with one value of B(S -> a b): an experimental value (PDG's own
# fraction, or an exact isospin factor times PDG's charge-summed fraction or, for the only listed hadronic mode, 1),
# the user's own value, or none.  The skill makes no other assumption.
_ISOSPIN = {  # component -> (multiplet, I, I3) of the light mesons a scalar decays into
    "pi_plus": ("pi", 1, 1), "pi_zero": ("pi", 1, 0), "pi_minus": ("pi", 1, -1),
    "K_plus": ("K", Fraction(1, 2), Fraction(1, 2)), "K_zero": ("K", Fraction(1, 2), Fraction(-1, 2)),
    "Kbar_zero": ("Kbar", Fraction(1, 2), Fraction(1, 2)), "K_minus": ("Kbar", Fraction(1, 2), Fraction(-1, 2)),
    "eta": ("eta", 0, 0), "eta_prime": ("eta'", 0, 0)}
_PDG_TOKENS = {"pi": "pi", "K": "K", "Kbar": "K", "eta": "eta", "eta'": "eta'"}


def _scalar_isospin(component: str) -> tuple[Fraction, Fraction] | None:
    from su3_particle_registry import SCALAR_COMPONENT_IDS, _COMPONENT_IDENTITIES
    if component not in SCALAR_COMPONENT_IDS:
        return None
    flavor = _COMPONENT_IDENTITIES[component]["net_flavor"] if component in _COMPONENT_IDENTITIES else None
    if flavor is None or (flavor["u"], flavor["d"], flavor["s"]) == (0, 0, 0):
        return (Fraction(1), Fraction(0)) if component.startswith("a0_") else (Fraction(0), Fraction(0))
    third = Fraction(flavor["u"] - flavor["d"], 2)
    return (Fraction(1, 2) if flavor["s"] else Fraction(1)), third


def _cg_squared(j1, m1, j2, m2, j, m) -> Fraction:
    """|<j1 m1 j2 m2 | j m>|^2 exactly (Racah)."""
    from math import factorial as f
    if m1 + m2 != m or not (abs(j1 - j2) <= j <= j1 + j2) or abs(m) > j:
        return Fraction(0)
    n = lambda x: int(x)  # every argument below is a non-negative integer
    total = Fraction(0)
    for k in range(n(j1 + j2 - j) + 1):
        args = (k, j1 + j2 - j - k, j1 - m1 - k, j2 + m2 - k, j - j2 + m1 + k, j - j1 - m2 + k)
        if any(a < 0 for a in args):
            continue
        term = Fraction(1)
        for a in args:
            term /= f(n(a))
        total += -term if k % 2 else term
    pre = Fraction((2 * n(2 * j) // 2 + 1) * f(n(j + j1 - j2)) * f(n(j - j1 + j2)) * f(n(j1 + j2 - j)),
                   f(n(j1 + j2 + j + 1)))
    pre *= f(n(j + m)) * f(n(j - m)) * f(n(j1 - m1)) * f(n(j1 + m1)) * f(n(j2 - m2)) * f(n(j2 + m2))
    return pre * total * total


def scalar_isospin_factor(signature: Mapping[str, object]) -> tuple[Fraction, tuple[str, ...]] | None:
    """The exact share of S -> a b in its charge-summed mode, and that mode's PDG tokens; None when not two light mesons."""
    parent = _scalar_isospin(_local(signature["parent_component_id"]))
    daughters = [_ISOSPIN.get(_local(c)) for c in signature["daughter_component_multiset"]]
    if parent is None or len(daughters) != 2 or None in daughters:
        return None
    (ma, ia, za), (mb, ib, zb) = daughters
    i, z = parent
    share = _cg_squared(ia, za, ib, zb, i, z)
    if ma == mb and za != zb:  # two members of one multiplet: both orderings
        share += _cg_squared(ib, zb, ia, za, i, z)
    return (share, tuple(sorted((_PDG_TOKENS[ma], _PDG_TOKENS[mb])))) if share else None


def scalar_decay_options(fetch: Callable[[str, str], bytes], signature: Mapping[str, object],
                         cache: dict) -> list[dict[str, object]]:
    """Experimental values of B(S -> a b): PDG's own fraction, else isospin times PDG's charge-summed fraction."""
    from module10_documentary import _parse_pdg_directory, _pdg_parent_entry, _plain_text

    exact = pdg_branching_fraction(fetch, signature, cache)
    if exact is not None:
        return [{"kind": "pdg", "exact": exact["exact_value"], "pdg": exact,
                 "how": f"current PDG value of {exact['description']}"}]
    from su3_particle_registry import charge_conjugate_component_id
    isospin = scalar_isospin_factor(signature)
    parent = _local(signature["parent_component_id"])
    entry = _pdg_parent_entry(cache["entries"], parent) if "entries" in cache else None
    if entry is None and "entries" in cache:  # an antiparticle takes its particle's listing (CPT)
        conjugate = charge_conjugate_component_id(parent)
        entry = _pdg_parent_entry(cache["entries"], _local(conjugate)) if conjugate else None
    if isospin is None or entry is None:
        return []
    if entry.pdgid not in cache:
        cache[entry.pdgid] = json.loads(fetch(f"{PDG_API}/summaries/{entry.pdgid}", "json"))
    share, tokens = isospin
    quantities = ((cache[entry.pdgid].get("summaries") or {}).get("branching_fractions")) or []
    hadronic, matched = [], None
    for raw in quantities:
        products = _plain_text(raw.get("description") or "").partition("-->")[2]
        names = [t for t in re.sub(r"\^'\(958\)|\^'", "'", products).split() if t]
        if any(name in {"gamma", "e+", "e-"} for name in names):
            continue
        hadronic.append(raw)
        if tuple(sorted(_PDG_TOKENS.get(n.replace("bar", ""), n) for n in names)) == tokens:
            matched = raw
    if matched is None:
        return []
    values = matched.get("pdg_values") or []
    record = next((v for v in values if isinstance(v, Mapping) and v.get("type") == "OUR FIT"),
                  values[0] if values and isinstance(values[0], Mapping) else None)
    total = _pdg_exact(record) if record else None
    description = _plain_text(matched.get("description") or "")
    only = total is None and len(hadronic) == 1
    if only:  # the only listed hadronic decay carries the whole width
        total, basis = exact_value(Decimal(1), Decimal(0), Decimal(0), "total"), f"{description}, its only listed hadronic decay (1)"
    elif total is None:
        return []
    else:
        basis = f"PDG {description}"
    scale = Decimal(share.numerator) / Decimal(share.denominator)
    component = total["uncertainty_components"][0]
    # The PDG value's last place sets the result's; an exact total keeps four significant digits.
    quantum = (Decimal(1).scaleb((Decimal(total["central_decimal"]) * scale).adjusted() - 3) if only
               else Decimal(1).scaleb(Decimal(total["central_decimal"]).as_tuple().exponent))
    central = (Decimal(total["central_decimal"]) * scale).quantize(quantum)
    central = central.normalize() if only else central
    plus = (Decimal(component["plus_decimal"]) * scale).quantize(quantum)
    minus = (Decimal(component["minus_decimal"]) * scale).quantize(quantum)
    pdg = {"exact_value": exact_value(central, plus, minus, "total"), "pdgid": str(matched.get("pdgid")),
           "edition": cache["edition"], "citation": cache["citation"], "description": description,
           "url": f"{PDG_API}/summaries/{matched.get('pdgid')}"}
    return [{"kind": "pdg", "exact": pdg["exact_value"], "pdg": pdg,
             "how": f"exact isospin factor {share.numerator}/{share.denominator} times {basis}"}]


# ---------------------------------------------------------------- the questions
def reference_question(*, reference_tex: str, used_by_tex: Sequence[str], options: Sequence[Mapping[str, object]],
                       recommended: int | None, normalization_channel: bool) -> dict[str, object]:
    """One reference channel: each candidate value, the current PDG value, and the user's own value."""
    return {"reference_tex": reference_tex, "used_by_tex": list(used_by_tex),
            "normalization_channel": normalization_channel,
            "options": [{key: option[key] for key in ("option", "kind", "label", "value_tex", "how", "source")}
                        for option in options],
            "recommended_option": recommended,
            "own_value": {"label": OWN_VALUE_LABEL, "hint": OWN_VALUE_HINT}}


def reference_round(*, number: int, count: int, questions: Sequence[Mapping[str, object]]) -> dict[str, object]:
    """One round: every reference whose options are known now, each its own question."""
    return {
        "schema": "su3-module10-reference-value-round",
        "round_number": number, "round_count": count,
        "questions": list(questions),
        "submission_schema": {"answers": [{"option": "a listed option number", "own_value": {
            "central": "decimal, as a plain fraction (not percent)", "error_plus": "decimal >= 0",
            "error_minus": "decimal >= 0"}, "rule": "exactly one of option or own_value"}],
            "rule": "one answer per question, in question order"},
        "instruction": (
            f"Round {number} of {count}. Ask the user each listed question as its own question: which value of the "
            "reference branching fraction reference_tex the run uses. Say in one sentence which values need it "
            "(used_by_tex); a normalization_channel is its parent's normalization channel, the decay most of the "
            "parent's ratios are measured against, always asked because every absolute value tied to it depends on "
            "it. A scalar_decay question asks B(S -> a b) of a scalar meson: its value turns each product "
            "B(X -> S Y) B(S -> a b) listed in used_by_tex into B(X -> S Y) for channels with no measured two-body value; "
            "its options are experimental only (an exact isospin factor counts), and 'No value' leaves those products "
            "without a calculated value. " + SEPARATE_QUESTIONS + " Offer each question's options in order, each with its "
            "source, value and how it was obtained (how), mark recommended_option as recommended, and offer last '"
            + OWN_VALUE_LABEL + "' with the hint '" + OWN_VALUE_HINT + "'. " + MANY_OPTIONS + " " + UNICODE_FORMULAS
            + " reference_tex, used_by_tex and value_tex are LaTeX for the report; render them in Unicode. The chosen value "
            "is used unchanged for every value that depends on this reference, and as its own value when it is a "
            "channel of the mode. Submit {'answers': [{'option': n} or {'own_value': {central, error_plus, "
            "error_minus}}, ...]} in question order."),
    }


def validate_reference_round(submission: Mapping[str, object], packet: Mapping[str, object]) -> list[dict[str, object]]:
    answers = submission.get("answers") if set(submission) == {"answers"} else None
    if not isinstance(answers, list) or len(answers) != len(packet["questions"]):
        raise ValueError(f"submit {{'answers': [...]}} with one answer per question ({len(packet['questions'])})")
    return [validate_reference_answer(answer, question) for answer, question in zip(answers, packet["questions"])]


def validate_reference_answer(submission: Mapping[str, object], question: Mapping[str, object]) -> dict[str, object]:
    if set(submission) == {"option"}:
        numbers = {option["option"] for option in question["options"]}
        if submission["option"] not in numbers:
            raise ValueError(f"option must be one of {sorted(numbers)}")
        return {"option": int(submission["option"])}
    if set(submission) == {"own_value"} and isinstance(submission["own_value"], Mapping):
        own = submission["own_value"]
        try:
            central, plus, minus = (Decimal(str(own[key])) for key in ("central", "error_plus", "error_minus"))
        except (KeyError, InvalidOperation) as error:
            raise ValueError("own_value needs decimal central, error_plus and error_minus") from error
        if central <= 0 or plus < 0 or minus < 0:
            raise ValueError("own_value needs a positive central value and nonnegative errors")
        return {"own_value": exact_value(central, plus, minus, "total")}
    raise ValueError("each answer is exactly {'option': n} or {'own_value': {central, error_plus, error_minus}}")


__all__ = ["REFERENCE_EVENT", "exact_value", "normalization_channels", "pdg_branching_fraction",
           "reference_question", "reference_round",
           "signature_key", "validate_reference_round"]
