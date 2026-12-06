"""Module 11 PDG retrieval: one current-edition search for the numerical inputs.

Masses, mean lives and the neutral-kaon CP parameter come from the PDG REST
summaries of the exact listings; the CKM global fit and the nonet mixing angles
come from the current reviews, read once by the initiating main.  Nothing here
stores a PDG number; every value is fetched for the current run.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import html
import json
from pathlib import Path
import re
from typing import Callable, Mapping, Sequence

from module10_documentary import _parse_pdg_directory, _pdf_page_texts
from module10_source_identity import COMPONENT_LATEX
from su3_particle_registry import COMPONENT_FORMAL_NAMES, PHYSICAL_EXTERNAL_STATE_TRANSFORMS, REGISTRY

PDG_API = "https://pdgapi.lbl.gov"
PDG_SITE = "https://pdg.lbl.gov"
# Reviews read by main: the CKM global fit and the quark-model nonet mixing angles.
REVIEW_DOCUMENTS = (
    ("ckm_matrix", "CKM quark-mixing matrix", "rpp{edition}-rev-ckm-matrix.pdf"),
    ("quark_model", "Quark model", "rpp{edition}-rev-quark-model.pdf"),
)
# Values main extracts from those reviews (unit: "" dimensionless, "rad", "deg").
REVIEW_VALUES = (
    ("ckm_sin_theta12", "ckm_matrix", r"\sin\theta_{12}", "", "standard-parametrization global fit"),
    ("ckm_sin_theta13", "ckm_matrix", r"\sin\theta_{13}", "", "standard-parametrization global fit"),
    ("ckm_sin_theta23", "ckm_matrix", r"\sin\theta_{23}", "", "standard-parametrization global fit"),
    ("ckm_delta", "ckm_matrix", r"\delta", "rad", "standard-parametrization global fit (CP phase)"),
    ("theta_P_quad", "quark_model", r"\theta_P^{\rm quad}", "deg", "0^{-+} nonet singlet-octet angle, quadratic mass formula"),
    ("theta_P_lin", "quark_model", r"\theta_P^{\rm lin}", "deg", "0^{-+} nonet singlet-octet angle, linear mass formula"),
    ("theta_V_quad", "quark_model", r"\theta_V^{\rm quad}", "deg", "1^{--} nonet singlet-octet angle, quadratic mass formula"),
    ("theta_V_lin", "quark_model", r"\theta_V^{\rm lin}", "deg", "1^{--} nonet singlet-octet angle, linear mass formula"),
)
_EPSILON_K_PROPERTIES = (("epsilon_K_abs", "S013EP"), ("epsilon_K_phase", "S013EPH"))


class Module11PDGError(RuntimeError):
    """A PDG source could not supply a required current-run input."""


@dataclass(frozen=True)
class _ComponentKey:
    stem: str
    prime: int
    charges: frozenset[str] | None


_JP_SUFFIX = re.compile(r"\s+\d+/\d+\s*[+\-]$")
_CHARGE_TAIL = re.compile(r"(\+\+|--|\+-|-\+|\+|-|0)$")


def _label_text(value: str) -> str:
    text = html.unescape(str(value)).replace("\u2212", "-").replace("±", "+-").replace("∓", "-+")
    return _JP_SUFFIX.sub("", text.strip())


def _key(text: str) -> _ComponentKey:
    text = re.sub(r"\\(?:bar|overline)\s*", "", text)
    text = text.replace(r"\prime", "'").replace("\\", "")
    text = re.sub(r"[{}_^\s]", "", text)
    prime = text.count("'")
    text = text.replace("'", "")
    # A label ending in a parenthesized mass, e.g. rho(770), carries no charge.
    match = None if text.endswith(")") else _CHARGE_TAIL.search(text)
    charges = None
    if match and match.start() > 0:
        tail = match.group(1)
        charges = frozenset({"+", "-"}) if tail in {"+-", "-+"} else frozenset({tail})
        text = text[: match.start()]
    return _ComponentKey(re.sub(r"[()]", "", text), prime, charges)


def _mass_stripped(label: str) -> str:
    return re.sub(r"\(\d{3,4}\)", "", label)


def _component_records() -> dict[str, Mapping[str, object]]:
    records: dict[str, Mapping[str, object]] = {}
    for entry in REGISTRY.values():
        for row in entry["components"]:
            records.setdefault(str(row["component_id"]), row)
    return records


_COMPONENTS = _component_records()


def _listing_component(component_id: str) -> str:
    """CPT: an antiparticle takes the mass and life of its particle's listing."""
    record = _COMPONENTS.get(component_id)
    identity = record["canonical_identity"] if record else None
    if identity and identity["particle_assignment"] == "antiparticle":
        conjugate = identity.get("conjugate_component_id")
        if conjugate in COMPONENT_LATEX:
            return str(conjugate)
    return component_id


def _charge_token(component_id: str) -> str:
    record = _COMPONENTS.get(_listing_component(component_id))
    if record is None:
        return ""
    charge = int(record["canonical_identity"]["charge"])
    return {2: "++", 1: "+", 0: "0", -1: "-", -2: "--"}.get(charge, "")


def _component_keys(component_id: str) -> list[_ComponentKey]:
    source = _listing_component(component_id)
    texts = [*COMPONENT_FORMAL_NAMES.get(source, ()), COMPONENT_LATEX.get(source, "")]
    return [_key(text) for text in texts if text]


def match_pdg_listing(entries: Sequence[object], component_id: str) -> object | None:
    """Return the unique current listing for a registered physical component."""

    keys = _component_keys(component_id)

    def matches(label: str, key: _ComponentKey) -> bool:
        listing = _key(label)
        if (listing.stem, listing.prime) != (key.stem, key.prime):
            return False
        return listing.charges is None or key.charges is None or bool(key.charges & listing.charges)

    for strip in (False, True):
        found = []
        for entry in entries:
            label = _label_text(entry.label)
            label = _mass_stripped(label) if strip else label
            if any(matches(label, key) for key in keys):
                found.append(entry)
        unique = {entry.pdgid: entry for entry in found}
        if len(unique) == 1:
            return next(iter(unique.values()))
        if len(unique) > 1:
            return None
    return None


def _value_record(property_record: Mapping[str, object], pdgid: str, edition: str) -> dict[str, object] | None:
    values = [row for row in property_record.get("pdg_values") or () if isinstance(row, Mapping)
              and isinstance(row.get("value"), (int, float))]
    if not values:
        return None
    chosen = next((row for row in values if str(row.get("type", "")).upper() == "OUR FIT"), values[0])
    return {
        "value": float(chosen["value"]),
        "error_plus": float(chosen.get("error_positive") or 0.0),
        "error_minus": float(chosen.get("error_negative") or 0.0),
        "unit": str(chosen.get("unit") or ""),
        "value_text": str(chosen.get("value_text") or ""),
        "source": {"kind": "pdg_summary", "pdgid": pdgid, "edition": edition,
                   "url": f"{PDG_API}/summaries/{pdgid}",
                   "description": str(property_record.get("description") or "")},
    }


def _properties(summary: Mapping[str, object]) -> dict[str, Mapping[str, object]]:
    found: dict[str, Mapping[str, object]] = {}

    def walk(node: object) -> None:
        if isinstance(node, Mapping):
            if "pdgid" in node and "pdg_values" in node:
                found[str(node["pdgid"])] = node
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(summary)
    return found


def _pdg_current(fetch: Callable[[str, str], bytes]):
    """The current PDG edition, its /info record and its listing directory."""
    info = json.loads(fetch(f"{PDG_API}/info", "json"))
    edition = str(info.get("edition") or "")
    if not re.fullmatch(r"\d{4}", edition):
        raise Module11PDGError("PDG /info returned no edition")
    directory = _parse_pdg_directory(fetch(f"{PDG_SITE}/{edition}/listings/contents_listings.html", "html"))
    return info, edition, directory.entries


def _pdg_properties(pdgids, fetch) -> dict[str, dict[str, Mapping[str, object]]]:
    pdgids = sorted(pdgids)
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(pdgids)))) as pool:
        summaries = dict(zip(pdgids, pool.map(lambda pid: json.loads(fetch(f"{PDG_API}/summaries/{pid}", "json")), pdgids)))
    return {pid: _properties(body) for pid, body in summaries.items()}


def _property_value(properties, edition, pdgid: str, suffix: str, charge: str = "") -> dict[str, object] | None:
    # A family listing such as Sigma(1385) keys each charge state as <id>M+, <id>M0, ...
    for key in dict.fromkeys((pdgid + suffix + charge, pdgid + suffix)):
        record = properties.get(pdgid, {}).get(key)
        if record:
            return _value_record(record, key, edition)
    return None


def _mass_records(mass_ids, entries, listing_by_component, properties, fetch, edition) -> dict[str, object]:
    """Each component's PDG mass record (None without one)."""

    def matching(pdgid: str, accept) -> dict[str, object] | None:
        for key, record in sorted(properties.get(pdgid, {}).items()):
            if key.startswith(pdgid + "M") and accept(str(record.get("description") or "").upper()):
                value = _value_record(record, key, edition)
                if value is not None:
                    return value
        return None

    masses: dict[str, object] = {}
    for cid in mass_ids:
        entry = listing_by_component[cid]
        charge = _charge_token(cid)
        # Resonance listings key masses by charge description ("CHARGED ONLY, ...", "NEUTRAL ONLY"); a listing
        # may key its one mass with a suffix: a_0(980) M036MX, f_0(980) M003M1.
        label = "NEUTRAL ONLY" if charge == "0" else "CHARGED ONLY"
        value = (_property_value(properties, edition, entry.pdgid, "M", charge)
                 or matching(entry.pdgid, lambda text: label in text)
                 or matching(entry.pdgid, lambda text: text.endswith("MASS"))) if entry else None
        if value is None:
            # A mass eigenstate listed without its own mass (K_S, K_L) takes its basis listing.
            for transform in PHYSICAL_EXTERNAL_STATE_TRANSFORMS.values():
                if cid in transform["physical_component_ids"]:
                    for row in transform["basis_states"]:
                        basis = match_pdg_listing(entries, str(row["component_id"]))
                        if basis is not None:
                            body = json.loads(fetch(f"{PDG_API}/summaries/{basis.pdgid}", "json"))
                            properties[basis.pdgid] = _properties(body)
                            value = _property_value(properties, edition, basis.pdgid, "M")
                            if value is not None:
                                break
        masses[cid] = value
    return masses


_GEV_PER_UNIT = {"GeV": 1.0, "MeV": 1e-3, "keV": 1e-6}


def pdg_nominal_masses(component_ids, fetch: Callable[[str, str], bytes]) -> dict[str, float | None]:
    """Each component's current PDG central mass in GeV (None without a PDG mass)."""

    _info, edition, entries = _pdg_current(fetch)
    ids = list(dict.fromkeys(component_ids))
    listing = {cid: match_pdg_listing(entries, cid) for cid in ids}
    properties = _pdg_properties({entry.pdgid for entry in listing.values() if entry is not None}, fetch)
    records = _mass_records(ids, entries, listing, properties, fetch, edition)
    return {cid: (None if record is None or (record["unit"] or "MeV") not in _GEV_PER_UNIT
                  else record["value"] * _GEV_PER_UNIT[record["unit"] or "MeV"]) for cid, record in records.items()}


def retrieve_module11_pdg(
    census: Mapping[str, object],
    *,
    fetch: Callable[[str, str], bytes],
    pdftotext: str | None,
    output_dir: Path,
) -> dict[str, object]:
    """Run the current-edition PDG search for every input the census names."""

    info, edition, entries = _pdg_current(fetch)
    mass_ids = list(census["mass_component_ids"])
    life_ids = list(census["lifetime_component_ids"])
    listing_by_component = {cid: match_pdg_listing(entries, cid) for cid in dict.fromkeys(mass_ids + life_ids)}
    pdgids = {entry.pdgid for entry in listing_by_component.values() if entry is not None}
    if census["mixing_transforms"].get("neutral_kaon"):
        pdgids.add("S013")  # K_L listing: |epsilon| and phi(epsilon)
    properties = _pdg_properties(pdgids, fetch)

    def property_value(pdgid: str, suffix: str, charge: str = "") -> dict[str, object] | None:
        return _property_value(properties, edition, pdgid, suffix, charge)

    masses = _mass_records(mass_ids, entries, listing_by_component, properties, fetch, edition)
    lifetimes = {}
    for cid in life_ids:
        entry = listing_by_component[cid]
        lifetimes[cid] = property_value(entry.pdgid, "T", _charge_token(cid)) if entry else None
    epsilon = {}
    if census["mixing_transforms"].get("neutral_kaon"):
        for name, pid in _EPSILON_K_PROPERTIES:
            record = properties.get("S013", {}).get(pid)
            epsilon[name] = _value_record(record, pid, edition) if record else None

    reviews = []
    transforms = census["mixing_transforms"]
    needed = {"ckm_matrix"} | ({"quark_model"} if transforms.get("eta_eta_prime") or transforms.get("omega_phi") else set())
    output_dir.mkdir(parents=True, exist_ok=True)
    for review_id, title, pattern in REVIEW_DOCUMENTS:
        if review_id not in needed:
            continue
        url = f"{PDG_SITE}/{edition}/reviews/{pattern.format(edition=edition)}"
        conversion = _pdf_page_texts(fetch(url, "pdf"), pdftotext)
        if not conversion.pages:
            raise Module11PDGError(f"PDG review {url} could not be converted: {conversion.outcome}")
        pages_path = output_dir / f"pdg_review_{review_id}.pages.json"
        pages_path.write_text(json.dumps([{"page_number": number, "text": text}
                                          for number, text in enumerate(conversion.pages, 1)],
                                         ensure_ascii=False), encoding="utf-8")
        reviews.append({"review_id": review_id, "title": title, "url": url, "pages_path": str(pages_path)})
    return {
        "schema": "su3-module11-pdg-retrieval",
        "edition": edition,
        "citation": str(info.get("citation") or ""),
        "listings": {cid: (None if entry is None else {"pdgid": entry.pdgid, "label": entry.label})
                     for cid, entry in listing_by_component.items()},
        "masses": masses,
        "lifetimes": lifetimes,
        "epsilon_K": epsilon,
        "outside_modes": {cid: (outside_modes(properties.get(entry.pdgid, {})) if entry else [])
                          for cid in life_ids for entry in [listing_by_component[cid]]},
        "reviews": reviews,
    }


def review_request(retrieval: Mapping[str, object], census: Mapping[str, object]) -> list[dict[str, object]]:
    """The review values main extracts for this run."""

    reviews = {row["review_id"] for row in retrieval["reviews"]}
    transforms = census["mixing_transforms"]
    wanted = []
    for parameter_id, review_id, symbol, unit, meaning in REVIEW_VALUES:
        if review_id not in reviews:
            continue
        if parameter_id.startswith("theta_P") and not transforms.get("eta_eta_prime"):
            continue
        if parameter_id.startswith("theta_V") and not transforms.get("omega_phi"):
            continue
        wanted.append({"parameter_id": parameter_id, "review_id": review_id, "symbol_tex": symbol,
                       "unit": unit, "meaning": meaning})
    return wanted


def _decimal(value: object, field: str) -> Decimal:
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as error:
        raise ValueError(f"{field} must be a decimal number") from error


def validate_review_values(
    submission: Mapping[str, object],
    *,
    request: Sequence[Mapping[str, object]],
    retrieval: Mapping[str, object],
) -> dict[str, dict[str, object]]:
    """Bind main's review readings to their cited page; main owns the reading."""

    if set(submission) != {"values"}:
        raise ValueError("submit exactly {'values': [...]}")
    wanted = {row["parameter_id"]: row for row in request}
    pages = {row["review_id"]: json.loads(Path(row["pages_path"]).read_text(encoding="utf-8"))
             for row in retrieval["reviews"]}
    urls = {row["review_id"]: row["url"] for row in retrieval["reviews"]}
    values: dict[str, dict[str, object]] = {}
    for row in submission["values"]:
        keys = {"parameter_id", "value", "error_plus", "error_minus", "page", "location"}
        if not isinstance(row, Mapping) or set(row) != keys:
            raise ValueError(f"each value has exactly {sorted(keys)}")
        spec = wanted.get(row["parameter_id"])
        if spec is None or row["parameter_id"] in values:
            raise ValueError(f"unexpected or repeated parameter {row['parameter_id']!r}")
        document = pages[spec["review_id"]]
        page = int(row["page"])
        if not 1 <= page <= len(document):
            raise ValueError(f"{row['parameter_id']}: page {page} is outside the review")
        value = _decimal(row["value"], "value")
        literal = str(row["value"]).strip().lstrip("+")
        text = document[page - 1]["text"].replace("\u2212", "-")
        if literal.lstrip("-") not in text:
            raise ValueError(f"{row['parameter_id']}: {literal} does not occur on page {page}")
        errors = []
        for side in ("error_plus", "error_minus"):
            errors.append(None if row[side] in (None, "") else float(_decimal(row[side], side)))
        values[row["parameter_id"]] = {
            "value": float(value), "error_plus": errors[0], "error_minus": errors[1],
            "unit": spec["unit"], "value_text": literal,
            "source": {"kind": "pdg_review", "review_id": spec["review_id"], "url": urls[spec["review_id"]],
                       "page": page, "location": str(row["location"]), "edition": retrieval["edition"]},
        }
    missing = sorted(set(wanted) - set(values))
    if missing:
        raise ValueError(f"missing review values: {missing}")
    return values


# Branching-fraction bound: the parent's measured decays that no channel of a mode can reach, found by a loose
# test with no resonance bookkeeping. They are the two-body decays into stable particles and the semileptonic
# decays; a resonant or multibody channel always ends in three or more hadrons, so it never reaches them.
_PDG_STABLE = {"p", "n", "Lambda", "Sigma+", "Sigma0", "Sigma-", "Xi0", "Xi-", "Omega-", "pi+", "pi-", "pi0",
               "K+", "K-", "K0", "eta", "eta'", "gamma", "e+", "e-", "mu+", "mu-", "nu"}
_PDG_ALIAS = {"Lambda()": "Lambda", "eta^'": "eta'", "K0S": "K0", "K0L": "K0", "Kbar0": "K0", "Kbar^0": "K0",
              "K^0": "K0", "K_S^0": "K0", "K_L^0": "K0"}
_LEPTONS = {"e+", "e-", "mu+", "mu-"}
# component id of a stable daughter -> PDG name (neutral kaons are one state, as in _PDG_ALIAS)
_DAUGHTER_PDG = {"proton": "p", "neutron": "n", "Lambda": "Lambda", "Sigma_plus": "Sigma+", "Sigma_zero": "Sigma0",
                 "Sigma_minus": "Sigma-", "Xi_zero": "Xi0", "Xi_minus": "Xi-", "Omega_minus": "Omega-",
                 "pi_plus": "pi+", "pi_minus": "pi-", "pi_zero": "pi0", "K_plus": "K+", "K_minus": "K-",
                 "K_zero": "K0", "Kbar_zero": "K0", "K_S_zero": "K0", "K_L_zero": "K0", "eta": "eta", "eta8": "eta",
                 "eta_prime": "eta'"}


def _pdg_final_state(description: str) -> tuple[str, ...] | None:
    """Sorted PDG names of an exclusive final state, or None (sub-mode, inclusive or qualified mode)."""
    if "-->" not in description:
        return None
    names = []
    for token in description.split("-->", 1)[1].split():
        count = 1
        if token[0].isdigit():
            count, token = int(token[0]), token[1:]
        token = "nu" if token.startswith("nu") else _PDG_ALIAS.get(token, token)
        if token not in _PDG_STABLE:
            return None
        names += [token] * count
    return tuple(sorted(names)) or None


def outside_modes(properties: Mapping[str, Mapping[str, object]]) -> list[dict[str, object]]:
    """The parent's measured two-body decays into stable particles and its semileptonic decays, one per final state."""
    best: dict[tuple[str, ...], dict[str, object]] = {}
    for pdgid, node in properties.items():
        state = _pdg_final_state(str(node.get("description") or "")) if "mode_number" in node else None
        if state is None or not (len(state) == 2 or _LEPTONS & set(state)):
            continue
        value = next((v for v in node.get("pdg_values") or () if isinstance(v, Mapping) and not v.get("is_limit")
                      and isinstance(v.get("value"), (int, float))), None)
        if value is None or (state in best and best[state]["value"] >= value["value"]):
            continue
        plus = float(value.get("error_positive") or 0.0)
        best[state] = {"pdgid": pdgid, "description": str(node["description"]), "final_state": list(state),
                       "value": float(value["value"]), "error": 0.5 * (plus + float(value.get("error_negative") or plus))}
    return sorted(best.values(), key=lambda row: -row["value"])


def branching_bound(retrieval: Mapping[str, object], observable_map: Mapping[str, object]) -> dict[str, object]:
    """Per parent with a mean life: the PDG part of the estimate B(parent -> this mode + outside) <= 1, the mode's own
    channels left out. No new request: the parent's summary is the one already read for its mean life."""
    own = {(t["parent_component_id"], tuple(sorted(_DAUGHTER_PDG.get(d, d) for d in t["daughter_component_ids"])))
           for t in observable_map["targets"]}
    bound = {}
    for parent, modes in (retrieval.get("outside_modes") or {}).items():
        if not any(t["parent_component_id"] == parent for t in observable_map["targets"]):
            continue
        kept = [m for m in modes if (parent, tuple(m["final_state"])) not in own]
        bound[parent] = {"pdg_sum": sum(m["value"] for m in kept), "pdg_modes": kept}
    return bound


__all__ = [
    "Module11PDGError",
    "branching_bound",
    "match_pdg_listing",
    "retrieve_module11_pdg",
    "review_request",
    "validate_review_values",
]
