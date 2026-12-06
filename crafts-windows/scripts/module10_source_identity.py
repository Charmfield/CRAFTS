"""Source-particle notation, independent of a run's SU(3) target census.

Known components keep their registry IDs. A particle absent from that registry
has a structured, reader-declared notation identity; it carries no theory or
measurement authority. The same fields own its canonical key and presentation.
"""
from __future__ import annotations

from collections.abc import Mapping
import html
import json
import re
import string

from su3_particle_registry import (REGISTRY, COMPONENT_FORMAL_NAMES, charge_conjugate_component_id,
                                  registered_component_ids)


_GREEK = frozenset("alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau upsilon phi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega".split())
SOURCE_PARTICLE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "symbol": {"enum": sorted(_GREEK | set(string.ascii_letters))},
        "subscript": {"anyOf": [{"type": "null"}, {"type": "string", "pattern": r"[A-Za-z0-9]+"}]},
        "excitation": {"anyOf": [{"type": "null"}, {"type": "string", "pattern": r"[A-Za-z0-9.+-]+"}]},
        "starred": {"type": "boolean"}, "prime": {"type": "boolean"},
        "charge": {"type": "integer"}, "antiparticle": {"type": "boolean"},
    },
}
SOURCE_PARTICLE_SCHEMA["required"] = list(SOURCE_PARTICLE_SCHEMA["properties"])
_FIELDS = tuple(SOURCE_PARTICLE_SCHEMA["properties"])
_PREFIX = "source-particle:"


def _notation_tex(value: Mapping[str, object], *, neutral_charge: bool = True) -> str:
    symbol = str(value["symbol"])
    token = "\\" + symbol if symbol in _GREEK else symbol
    if value["subscript"] is not None:
        token += "_{" + str(value["subscript"]) + "}"
    if value["antiparticle"]:
        token = r"\overline{" + token + "}"
    charge = int(value["charge"])
    superscript = ("*" if value["starred"] else "") + (r"\prime" if value["prime"] else "")
    superscript += ((str(abs(charge)) if abs(charge) > 1 else "") + ("+" if charge > 0 else "-")) if charge else ("0" if neutral_charge else "")
    if superscript:
        token += "^{" + superscript + "}"
    if value["excitation"] is not None:
        token += "(" + str(value["excitation"]) + ")"
    return token


COMPONENT_LATEX = {
    str(row["component_id"]): str(row["latex"])
    for registry in REGISTRY.values() for row in registry.get("components", ())
}
COMPONENT_LATEX.update({"eta": r"\eta", "eta_prime": r"\eta^\prime",
                       "omega": r"\omega", "phi": r"\phi",
                       "K_S_zero": r"K_S^0", "K_L_zero": r"K_L^0",
                       "f0_500": r"f_0(500)", "f0_980": r"f_0(980)", "f0_1370": r"f_0(1370)",
                       "f0_1500": r"f_0(1500)", "f0_1710": r"f_0(1710)"})


def _conjugate_latex(tex: str) -> str:
    """A conjugate's notation: a charged state flips its charge, a neutral one toggles its bar."""
    if re.search(r"[+-]", tex):
        return tex.translate(str.maketrans("+-", "-+"))
    if barred := re.fullmatch(r"\\(?:bar|overline)\s*\{?\s*(\\?[A-Za-z]+)\s*\}?(.*)", tex):
        return barred[1] + barred[2]
    stem = re.fullmatch(r"(\\?[A-Za-z]+)(.*)", tex)
    return r"\bar{" + stem[1] + "}" + stem[2] if stem else tex


# Registered conjugates outside any multiplet (D̄⁰, D⁻, B⁰, B_s⁰ ...) take their partner's notation.
for _component_id in registered_component_ids():
    _partner = charge_conjugate_component_id(_component_id)
    _partner = _partner.removeprefix("component:") if _partner else None
    if _component_id not in COMPONENT_LATEX and _partner in COMPONENT_LATEX:
        COMPONENT_LATEX[_component_id] = _conjugate_latex(COMPONENT_LATEX[_partner])



def particle_spellings(value: object) -> tuple[str, ...]:
    """Finite typographic equivalences of one complete particle notation."""
    tex = str(value or "").strip().strip("$")
    if not tex:
        return ()
    text = re.sub(r"\\(?:bar|overline)\s*\{([^{}]*)\}", r"\1bar", tex)
    text = re.sub(r"\\(?:bar|overline)\s+(\\?[A-Za-z]+)", r"\1bar", text)
    text = re.sub(r"\\(?:mathrm|text|rm)\s*\{([^{}]*)\}", r"\1", text)
    text = re.sub(r"\\([A-Za-z]+)", r"\1", text.replace(r"\prime", "'"))
    text = text.replace("{", "").replace("}", "")
    text = re.sub(r"\^([*']+)\(([^()]+)\)\^?([+\-0-9]+)$", r"(\2)^\1\3", text)
    # Decorations belong to this name, including mass/excitation and anti-name.
    match = re.fullmatch(r"(?P<stem>[A-Za-z]+)(?:_(?P<sub>[A-Za-z0-9]+))?(?:\((?P<mass>[^()]+)\))?(?:\^(?P<sup>[^()_]+))?(?:\((?P<tailmass>[^()]+)\))?", text)
    variants = [text]
    if match:
        stem, sub, mass, sup, tail = match.groups()
        mass = mass or tail
        mass_tokens = ["(" + mass + ")"] if mass else [""]
        subs = ["",] if sub is None else ["_" + sub, "_{" + sub + "}", "(" + sub + ")"]
        superscripts = [] if not sup else [sup]
        if sup and (charge := re.search(r"([+-])\1+$", sup)):
            superscripts.append(sup[:charge.start()] + str(len(charge[0])) + charge[1])
        supers = [""] if not sup else [token for spelling in superscripts
                                       for token in ("^" + spelling, "^{" + spelling + "}")]

        variants = []
        for subtoken in subs:
            for suptoken in supers:
                for mt in mass_tokens:
                    variants.extend((stem + subtoken + mt + suptoken, stem + suptoken + subtoken + mt))
                    if decorated := re.fullmatch(r"\^([*']+)([+\-0-9]+)", suptoken):
                        if mt:
                            variants.append(stem + subtoken + "^" + decorated[1] + mt + "^" + decorated[2])
                        # The prime or star may stand on the stem itself (Xi'_c^+, PDG Xi'(c)+).
                        variants.append(stem + decorated[1] + subtoken + mt + "^" + decorated[2])
    values = [tex]
    for variant in dict.fromkeys(variants):
        values.extend((variant, variant.replace("{", "").replace("}", "")))
    # Compact and spaced source renderings are exact-name aliases, never bases.
    for variant in tuple(values):
        plain = variant.replace("\\", "").replace("{", "").replace("}", "")
        values.extend((plain.replace("_", "").replace("^", "").replace(" ", ""),
                       plain.replace("_", " ").replace("^", " ")))
    return tuple(dict.fromkeys(v for v in values if v))


def _local_component(value: object) -> str:
    return str(value).removeprefix("component:")


def charge_pair_names(label: object) -> tuple[str, ...]:
    """A listing label written with ± or ∓ names both members of its charge-conjugate pair.

    Notation only: ``D±`` or ``D_s^{\\pm}`` expands to its ``+`` and ``-`` names; any
    other label names itself.
    """
    text = re.sub(r"\\mp(?![A-Za-z])", "∓", re.sub(r"\\pm(?![A-Za-z])", "±", html.unescape(str(label))))
    # PDG's directory also writes the pair as a trailing "+−" or "+ −" (D+ −, D(s)+−, B+−).
    text = re.sub(r"\+\s*[−-](?![\w(])", "±", text)
    if "±" not in text and "∓" not in text:
        return (text,)
    return tuple(dict.fromkeys((text.replace("±", "+").replace("∓", "-"),
                                text.replace("±", "-").replace("∓", "+"))))

_PHYSICAL_COMPONENT_ALIASES = {
    "eta": ("eta", r"\eta"),
    "eta_prime": ("eta'", "eta prime", r"\eta'", r"\eta^\prime"),
    # Physical external states are distinct from unmixed SU(3) basis components.
    "omega": ("omega", r"\omega"),
    "phi": ("phi", r"\phi", r"\varphi"),
    "K_S_zero": ("K_S0", "KS0", "K0S", r"K_S^0", r"K^0_S"),
    # Scalar mesons and their older names.
    "f0_500": ("sigma", r"\sigma", "sigma(500)", "sigma(600)", "f0(600)", r"f_0(600)"),
    "K0star_700_plus": ("kappa+", r"\kappa^+", "K0*(800)+", r"K_0^*(800)^+"),
    "K0star_700_zero": ("kappa0", r"\kappa^0", "K0*(800)0", r"K_0^*(800)^0"),
    "K0star_700_minus": ("kappa-", r"\kappa^-", "K0*(800)-", r"K_0^*(800)^-"),
    "K0star_700bar_zero": ("kappabar0", r"\bar\kappa^0", r"\overline{\kappa}^0", "K0*bar(800)0", r"\bar K_0^*(800)^0"),
    "K_L_zero": ("K_L0", "KL0", "K0L", r"K_L^0", r"K^0_L"),
}

def _generated_aliases(component_id: object) -> tuple[str, ...]:
    local = _local_component(component_id)
    values = [local, local.replace("_", " ")]
    for suffix, charge, word in (
        ("_pp", "++", "double plus"),
        ("_plus", "+", "plus"),
        ("_zero", "0", "zero"),
        ("_minus", "-", "minus"),
    ):
        if local.endswith(suffix):
            stem = local[: -len(suffix)]
            values.extend(
                (
                    f"{stem}{charge}",
                    f"{stem}^{charge}",
                    f"{stem.replace('_', '')}{charge}",
                    f"{stem.replace('_', ' ')} {word}",
                )
            )
            break
    return tuple(dict.fromkeys(value for value in values if value))

_COUNTED_TOKEN_RE = re.compile(
    r"\b([2-9])\s+([a-z][a-z0-9+\-]*(?:\s+prime)?)(?=\s|$)"
)


def normalize_particle_text(value: object) -> str:
    text = html.unescape(str(value))
    text = (
        text.replace("η", " eta ")
        .replace("ϕ", " phi ")
        .replace("φ", " phi ")
        .replace("π", " pi ")
        .replace("Λ", " Lambda ")
        .replace("Σ", " Sigma ")
        .replace("Δ", " Delta ")
        .replace("Ω", " Omega ")
        .replace("ρ", " rho ")
        .replace("ω", " omega ")
        .replace("σ", " sigma ")
        .replace("κ", " kappa ")
        .replace("Ξ", " Xi ")
        .replace("′", " prime ")
        .replace("−", "-")
        .replace("⁺", "+")
        .replace("⁻", "-")
        .replace("⁰", "0")
        .replace("'", " prime ")
        .replace(r"\prime", " prime ")
    )
    text = re.sub(r"\\(?:bar|overline)\s*\{([^{}]*)\}", r"\1bar", text)
    text = re.sub(r"\\(?:mathrm|text|rm)\s*\{([^{}]*)\}", r"\1", text)
    text = (
        text.replace("\\longrightarrow", " to ")
        .replace("\\rightarrow", " to ")
        .replace("\\to", " to ")
    )
    text = text.replace("→", " to ").replace("-->", " to ").replace("->", " to ")
    text = re.sub(r"[()\[\]]", " ", text)
    text = re.sub(r"\\(?=[A-Za-z])", " ", text)
    text = re.sub(r"[{}$\\_^]", "", text)
    text = text.casefold()
    text = re.sub(r"[^a-z0-9*+\-]+", " ", text)
    text = " ".join(text.split())
    text = re.sub(r"\b([a-z0-9]+)\s+([+\-])(?=\s|$)", r"\1\2", text)
    text = re.sub(
        r"\b(lambda|sigma|xi|omega)([+\-0]{1,2})\s+(c)\b",
        r"\1\3\2",
        text,
    )
    text = re.sub(r"(?<![a-z0-9])([2-9])(?=[a-z])", r"\1 ", text)
    text = _COUNTED_TOKEN_RE.sub(
        lambda match: " ".join([match.group(2)] * int(match.group(1))), text
    )
    return " ".join(text.split())



def _component_names() -> dict[str, tuple[str, ...]]:
    names = {}
    for component, tex in COMPONENT_LATEX.items():
        values = list(_generated_aliases(component))
        for notation in (tex, *COMPONENT_FORMAL_NAMES.get(component, ())):
            values.extend(particle_spellings(notation))
        values.extend(_PHYSICAL_COMPONENT_ALIASES.get(component, ()))
        names[component] = tuple(dict.fromkeys(values))
    return names


COMPONENT_ALIASES = _component_names()
REGISTERED_COMPONENT_SCHEMA = {"type": "string", "enum": sorted(COMPONENT_LATEX)}
_KNOWN_NOTATIONS = {}
for _component, _names in COMPONENT_ALIASES.items():
    for _name in _names:
        _key = normalize_particle_text(_name).replace(" ", "")
        _KNOWN_NOTATIONS.setdefault(_key, set()).add(_component)


def particle_aliases(component_id: object) -> tuple[str, ...]:
    local = _local_component(component_id)
    if local in COMPONENT_ALIASES:
        return COMPONENT_ALIASES[local]
    tex = source_component_tex(local)
    return particle_spellings(tex) if tex else _generated_aliases(local)


def particle_search_base(component_id: object) -> str:
    """Charge-free query grouping key; never an exact identity alias."""
    tex = source_component_tex(str(component_id))
    if tex is None:
        raise ValueError(f"particle has no complete notation: {component_id}")
    return re.sub(r"\^\{?([*']*)[+\-0]+\}?", lambda m: "^" + m[1] if m[1] else "", tex)


def particle_search_spellings(component_id: object, *, include_base: bool = False) -> tuple[str, ...]:
    local = _local_component(component_id)
    tex = source_component_tex(local)
    if tex is None:
        raise ValueError(f"particle has no complete notation: {component_id}")
    notations = (tex, *COMPONENT_FORMAL_NAMES.get(local, ()))
    if include_base:
        notations = (particle_search_base(local), *notations)
    return tuple(dict.fromkeys(
        spelling.replace("\\", "") for notation in notations
        for spelling in particle_spellings(notation) if " " not in spelling
    ))


# INSPIRE matches a title phrase by word tokens: it splits at spaces, $, \, braces, ^, parentheses,
# / and signs, keeps "_" inside a word, drops a lone "_", gives + and - no token, and indexes MathML
# tag names as words. A charged spelling is therefore the charge-free one, so one stem and flavour is
# searched once, as space-separated token phrases. The joins below are the ones found for charm and
# bottom hadrons in 34,557 experimental titles of heavy-flavour collaborations (INSPIRE, 2026-10-20).
_UNICODE_GREEK = {"Lambda": "Λ", "Xi": "Ξ", "Sigma": "Σ", "Omega": "Ω", "Delta": "Δ", "Gamma": "Γ",
                  "Theta": "Θ", "Pi": "Π", "Phi": "Φ", "Psi": "Ψ", "Upsilon": "Υ"}
_TITLE_NOTATION = re.compile(r"(?P<anti>\\(?:bar|overline)\s*\{?\s*)?\\?(?P<stem>[A-Za-z]+)\s*\}?'?"
                             r"(?:_\{?(?P<sub>[A-Za-z0-9]+)\}?)?")


# A bare one-letter parent (D, B) alone is a word in thousands of titles ("D meson", "B-factory");
# it is searched only when the next word is a decay word or one of the mode's final-state particles.
_DECAY_CONTEXT_WORDS = ("to", "rightarrow", "decay", "decays", "meson", "mesons", "hadronic", "branching")
_LOWER_GREEK = {"pi": "π", "eta": "η", "rho": "ρ", "omega": "ω", "phi": "φ", "psi": "ψ", "chi": "χ"}


def daughter_context_words(component_ids) -> tuple[str, ...]:
    """Words a final-state particle starts with in titles: K, K0, K_S, KS, K0S, pi, π, eta, η, anti ..."""
    words: dict[str, str] = {}
    for component_id in component_ids:
        tex = source_component_tex(_local_component(component_id))
        parts = _TITLE_NOTATION.match(str(tex or "").strip().strip("$").replace(" ", "")
                                      .replace("\\bar", "\\bar ").replace("\\overline", "\\overline "))
        if not parts:
            continue
        stem, x = parts["stem"], parts["sub"] or ""
        forms = [stem, *filter(None, (_UNICODE_GREEK.get(stem), _LOWER_GREEK.get(stem)))]
        neutral = bool(re.search(r"\^\{?[^{}]*0\}?$", str(tex)))
        for form in forms:
            candidates = [form] + ([form + "0"] if neutral else [])
            if x:
                candidates += [f"{form}_{x}", form + x] + ([f"{form}0{x}"] if neutral else [])
            if parts["anti"]:
                candidates += ["anti", "bar", "overline", form + "bar"]
            for word in candidates:
                words.setdefault(word.casefold(), word)
    return tuple(words.values())


def particle_title_phrases(component_id: object, *, context_words=()) -> tuple[str, ...]:
    """INSPIRE title phrases of one exact particle; charge siblings share all but fused-zero words."""
    local = _local_component(component_id)
    tex = source_component_tex(local)
    if tex is None:
        raise ValueError(f"particle has no complete notation: {component_id}")
    text = tex.strip().strip("$").replace(r"\prime", "'")
    parts = _TITLE_NOTATION.match(text.replace(" ", "").replace("\\bar", "\\bar ").replace("\\overline", "\\overline "))
    if not parts:
        return particle_search_spellings(local)
    stem, x, anti = parts["stem"], parts["sub"] or "", bool(parts["anti"])
    prime = "'" in text
    zero = bool(re.search(r"\^\{?[^{}]*0\}?$", text))
    charged = bool(re.search(r"\^\{?[^{}]*[+-]\}?$", text))
    letter = _UNICODE_GREEK.get(stem)
    if anti:
        forms = {"bar": ["bar", stem], "overline": ["overline", stem], "anti": ["anti", stem], "suffix": [stem + "bar"]}
    elif letter:
        forms = {"name": [stem], "var": ["var" + stem], "unicode": [letter], "it": ["it" + letter]}
    else:
        forms = {"name": [stem]}
    commands = {"name": ("mathrm", "rm", "text", "textrm", "it"), "unicode": ("rm", "it")}
    phrases: list[list[str]] = []
    bare = not anti and not letter and not x and len(stem) == 1
    for form, words in forms.items():
        *head, last = words
        if bare:
            for word in dict.fromkeys((*_DECAY_CONTEXT_WORDS, *context_words)):
                phrases.append(words + [word])
                if zero:
                    phrases += [words + ["0", word], head + [last + "0", word]]
            if charged:
                # A charged state written as a charge pair before its arrow: B^\pm \to.
                phrases += [words + [sign, arrow] for sign in ("pm", "mp") for arrow in ("to", "rightarrow")]
            continue
        if not x:
            phrases.append(words)
            if zero:
                phrases.append(head + [last + "0"])
            continue
        joined = [head + [f"{last}_{x}"], words + [x], words + [f"_{x}"], head + [f"{last}_", x], head + [last + x]]
        phrases += joined[2:4] if form == "it" else joined[:4] if form == "var" else joined
        for command in commands.get(form, ()):
            phrases += [head + [f"{last}_", command, x], words + [command, x]]
        if form == "name":
            if charged:
                phrases += [words + extra for sign in ("pm", "mp") for extra in ([sign, f"_{x}"], [f"{sign}_{x}"])]
                phrases.append(words + ["pm_", "mathrm", x])
            if prime:
                phrases.append(words + ["prime", x])
        if zero and form != "it":
            # The 0 fuses into a word (Lambda_b0, Omega0(c), Xi/c0) or stands between stem and flavour (Lambda^0_b).
            # A digit joins a following _x into one word: \Lambda^0_b is "Lambda 0_b".
            if form != "var":
                phrases += [head + [f"{last}_{x}0"], head + [f"{last}{x}0"], head + [last + "0", x], head + [last, f"{x}0"]]
            phrases += [words + [f"0_{x}"], words + ["0_", x], words + ["0", x]]
            phrases += [words + [zero_word, command, x] for zero_word in ("0", "0_")
                        for command in {"name": ("rm", "mathrm"), "unicode": ("rm",)}.get(form, ())]
    # APS MathML: <mi>Ξ</mi><mi>b</mi> is "Ξ mi mi b"; with <mrow> wrappers "Ξ mi mrow mrow mi b".
    base = letter or stem
    if anti:
        phrases.append([base, "mi", "mo", "stretchy", "false", "mo", "mover"] + (["mi", x] if x else []))
    elif x:
        phrases += [[base, "mi", "mi", x], [base, "mi", "mrow", "mrow", "mi", x],
                    [base, "mi", "mi", "mathvariant", "normal", x]]
    return _reduced_phrases(" ".join(words) for words in phrases)


def _reduced_phrases(phrases) -> tuple[str, ...]:
    """One copy of each phrase; a phrase containing another kept phrase can add no record."""
    keys = {tuple(phrase.casefold().split()): phrase for phrase in phrases}
    kept: list[tuple[str, ...]] = []
    for key in sorted(keys, key=lambda k: (len(k), k)):
        if not any(key[i:i + len(k)] == k for k in kept for i in range(len(key) - len(k) + 1)):
            kept.append(key)
    order = {key: index for index, key in enumerate(keys)}
    return tuple(keys[key] for key in sorted(kept, key=order.__getitem__))


def title_search_key(component_id: object) -> tuple[object, ...]:
    """Parents with one stem, flavour, prime and bar share one charge-free title search."""
    tex = source_component_tex(_local_component(component_id)) or str(component_id)
    text = tex.strip().strip("$").replace(r"\prime", "'")
    parts = _TITLE_NOTATION.match(text.replace(" ", "").replace("\\bar", "\\bar ").replace("\\overline", "\\overline "))
    if not parts:
        return (str(component_id),)
    return (bool(parts["anti"]), parts["stem"], parts["sub"] or "", "'" in text)


def title_phrase_union(component_ids, *, context_words=()) -> tuple[str, ...]:
    """The phrases of several exact parents that share one search; charge siblings coincide."""
    return _reduced_phrases(phrase for component_id in component_ids
                            for phrase in particle_title_phrases(component_id, context_words=context_words))


def canonical_source_component(value: object, registered_ids: frozenset[str]) -> str:
    """Compile one schema-validated source identity; never accept unknown names."""
    if isinstance(value, str):
        if value not in registered_ids:
            raise ValueError(f"unknown component {value!r}; supply its structured source-particle identity")
        return value
    # The producer already owns the closed shape. Match registered notation
    # before creating a source-only identity, including implicit neutral charge.
    for neutral in (True, False) if value["charge"] == 0 else (True,):
        known = _KNOWN_NOTATIONS.get(normalize_particle_text(_notation_tex(value, neutral_charge=neutral)).replace(" ", ""), set())
        if len(known) == 1:
            return next(iter(known))
    return _PREFIX + json.dumps([value[key] for key in _FIELDS], ensure_ascii=False, separators=(",", ":"))


def source_component_tex(component_id: str) -> str | None:
    """Present a compiled identity without interpreting a source expression."""
    local = component_id.removeprefix("component:")
    if local in COMPONENT_LATEX:
        return COMPONENT_LATEX[local]
    if local.startswith(_PREFIX):
        return _notation_tex(dict(zip(_FIELDS, json.loads(local[len(_PREFIX):]), strict=True)))
    return None


def source_component_label(component_id: str) -> str | None:
    tex = source_component_tex(component_id)
    if tex is None:
        return None
    return tex.replace(r"\overline", "anti").replace(r"\prime", "'").replace("\\", "").replace("{", "").replace("}", "")
