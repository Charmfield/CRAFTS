"""Module 12: least-squares (chi^2) fit of the SU(3) parameters to the sealed Module 11 observable map.

Every mapped observable is a quadratic form in the complex parameter vector x, a ratio of two
such forms, atan2 of two of them, or a general response expression of a few forms, so the model and
its exact analytic gradient are generic for every mode. The fit runs many seeded Levenberg-Marquardt starts in a process pool; the result is
independent of the worker count. Main's analysis and the report section live in module12_producer.
"""
from __future__ import annotations

import json
import math
import multiprocessing
from collections import defaultdict
from collections.abc import Mapping

import numpy as np

from module11_theory_map import evaluate_response

MODULE12_SCHEMA = "su3-module12-fit"
DEFAULT_STARTS = 10_000
PULL_MEDIUM, PULL_LARGE = 2.0, 3.0
_FLAT_RELATIVE = 1e-8          # singular value / largest one below which a direction is flat
SAME_FIT = 0.01                # minima less than this Delta chi^2 apart are the same fit
_RATE_KINDS = {"branching_fraction", "branching_fraction_ratio"}


def _hermitian(matrix: np.ndarray) -> np.ndarray:
    return (matrix + matrix.conj().T) / 2


# ---------------------------------------------------------------- general response expressions
# Every response expression is a function of a few forms B = x^dagger F x of the parameters. Its gradient is
# exact: an expression whose structure is a ratio or an atan2 of two real-linear combinations of form parts
# is reduced to the vectorized kinds below; any other one is differentiated by the chain rule through its
# closed grammar (module11_spin_response._elementary), once per evaluation.
def _constant(node):
    """The value of a subexpression without forms, else None."""
    if not isinstance(node, Mapping):
        return float(node)
    if node["op"] == "gram":
        return None

    def form(name):
        raise LookupError(name)
    try:
        value = evaluate_response(node, form)
    except LookupError:
        return None
    return float(value.real) if abs(complex(value).imag) == 0.0 else None


def _linear(node) -> dict[tuple[str, str], float] | None:
    """A real-linear combination of Re/Im form parts, as {(form, part): coefficient}, else None."""
    if not isinstance(node, Mapping):
        return None
    op = node["op"]
    if op in {"real", "imag"} and isinstance(node["arg"], Mapping) and node["arg"]["op"] == "gram":
        return {(node["arg"]["name"], "re" if op == "real" else "im"): 1.0}
    if op == "neg":
        inner = _linear(node["arg"])
        return None if inner is None else {k: -c for k, c in inner.items()}
    if op == "add":
        total: dict[tuple[str, str], float] = defaultdict(float)
        for child in node["args"]:
            inner = _linear(child)
            if inner is None:
                return None
            for k, c in inner.items():
                total[k] += c
        return dict(total)
    if op == "mul":
        scale, inner = 1.0, None
        for child in node["args"]:
            value = _constant(child)
            if value is not None:
                scale *= value
            elif inner is None:
                inner = _linear(child)
                if inner is None:
                    return None
            else:
                return None
        return None if inner is None else {k: scale * c for k, c in inner.items()}
    return None


def _reduce_expression(node):
    """(``"ratio"`` or ``"phase"``, sign, first, second) when the expression has a vectorized shape."""
    sign = 1.0
    while isinstance(node, Mapping) and node["op"] == "neg":
        sign, node = -sign, node["arg"]
    if not isinstance(node, Mapping) or node["op"] not in {"div", "atan2"}:
        return None
    first, second = ((node["numerator"], node["denominator"]) if node["op"] == "div" else (node["y"], node["x"]))
    first, second = _linear(first), _linear(second)
    if first is None or second is None:
        return None
    return ("ratio" if node["op"] == "div" else "phase", sign,
            tuple(sorted(first.items())), tuple(sorted(second.items())))


def _is_angle(theory) -> bool:
    if theory["kind"] == "gram_phase":
        return True
    if theory["kind"] != "response_expression":
        return False
    node = theory["expression"]
    while isinstance(node, Mapping) and node["op"] == "neg":
        node = node["arg"]
    return isinstance(node, Mapping) and node["op"] in {"atan2", "wrap"}


def _forward(node, leaf):
    """Value and complex derivative in the fit parameters (None when constant) of a response expression."""
    if not isinstance(node, Mapping):
        return node, None
    op = node["op"]
    if op == "gram":
        return leaf(node["name"])
    if op == "rat":
        return node["numerator"] / node["denominator"], None
    if op == "pi":
        return math.pi, None
    if op == "imaginary_unit":
        return 1j, None

    def scaled(d, factor):
        return None if d is None else factor * d

    def plus(a, b):
        return b if a is None else a if b is None else a + b

    if op in {"neg", "conj", "real", "imag", "abs", "sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "exp", "log"}:
        v, d = _forward(node["arg"], leaf)
        if op == "neg":
            return -v, scaled(d, -1)
        if op == "conj":
            return np.conj(v), None if d is None else np.conj(d)
        if op == "real":
            return np.real(v), None if d is None else np.real(d)
        if op == "imag":
            return np.imag(v), None if d is None else np.imag(d)
        if op == "abs":
            a = np.abs(v)
            return a, None if d is None else np.real(np.conj(v) * d) / a
        value = {"sqrt": np.lib.scimath.sqrt, "sin": np.sin, "cos": np.cos, "tan": np.tan, "asin": np.arcsin,
                 "acos": np.arccos, "atan": np.arctan, "exp": np.exp, "log": np.log}[op](v)
        if d is None:
            return value, None
        slope = {"sqrt": lambda: 1 / (2 * value), "sin": lambda: np.cos(v), "cos": lambda: -np.sin(v),
                 "tan": lambda: 1 / np.cos(v) ** 2, "asin": lambda: 1 / np.lib.scimath.sqrt(1 - v * v),
                 "acos": lambda: -1 / np.lib.scimath.sqrt(1 - v * v), "atan": lambda: 1 / (1 + v * v),
                 "exp": lambda: value, "log": lambda: 1 / v}[op]()
        return value, slope * d
    if op == "add":
        value, grad = 0, None
        for child in node["args"]:
            v, d = _forward(child, leaf)
            value, grad = value + v, plus(grad, d)
        return value, grad
    if op == "mul":
        value, grad = 1, None
        for child in node["args"]:
            v, d = _forward(child, leaf)
            grad = plus(scaled(grad, v), scaled(d, value))
            value = value * v
        return value, grad
    if op == "div":
        a, da = _forward(node["numerator"], leaf)
        b, db = _forward(node["denominator"], leaf)
        return np.divide(a, b), plus(scaled(da, 1 / b), scaled(db, -a / b ** 2))
    if op == "pow":
        b, db = _forward(node["base"], leaf)
        e, de = _forward(node["exponent"], leaf)
        value = np.power(b, e)
        return value, plus(scaled(db, e * np.power(b, e - 1)), scaled(de, value * np.log(b)))
    if op == "atan2":
        y, dy = _forward(node["y"], leaf)
        x, dx = _forward(node["x"], leaf)
        y, x = np.real(y), np.real(x)
        norm = x * x + y * y
        return np.arctan2(y, x), plus(scaled(None if dy is None else np.real(dy), x / norm),
                                      scaled(None if dx is None else np.real(dx), -y / norm))
    if op == "wrap":
        lower, _ = _forward(node["lower"], leaf)
        upper, _ = _forward(node["upper"], leaf)
        v, d = _forward(node["value"], leaf)
        return lower + np.mod(np.real(v) - lower, upper - lower), None if d is None else np.real(d)
    raise ValueError(f"unsupported scalar operation {op!r}")


class FitModel:
    """Theory values and their gradients for one observable map and parameter type."""

    def __init__(self, observable_map: Mapping[str, object], parameter_type: str):
        self.map = observable_map
        self.n = int(observable_map["parameter_count"])
        self.complex = parameter_type == "complex"
        self.dim = 2 * self.n - 1 if self.complex else self.n
        hbar = float(observable_map["hbar_GeV_s"])
        self.forms, self.rate_scale, hermitian = [], [], []
        for target in observable_map["targets"]:
            matrix = np.zeros((len(target["flavor_vectors"]), self.n), complex)
            for w, row in enumerate(target["flavor_vectors"]):
                for k, re, im in row:
                    matrix[w, k] = re + 1j * im
            self.forms.append({name: matrix.conj().T @ (np.array(g["re"]) + 1j * np.array(g["im"])) @ matrix
                               for name, g in target["grams"].items()})
            hermitian.append({name: _hermitian(form) for name, form in self.forms[-1].items()})
            self.rate_scale.append(float(target["lifetime_s"]) / hbar)
        self.observables = list(observable_map["observables"])
        self.rows = []
        for index, observable in enumerate(self.observables):
            value = observable["experimental_value"]
            relation = value["relation"]
            row = {"index": index, "relation": relation, "angle": _is_angle(observable["theory"])}
            if relation == "equality":
                components = value["uncertainty_components"]
                row.update(y=float(value["central_decimal"]),
                           plus=math.sqrt(sum(float(c["plus_decimal"]) ** 2 for c in components)),
                           minus=math.sqrt(sum(float(c["minus_decimal"]) ** 2 for c in components)))
            elif relation in {"upper_limit", "lower_limit"}:
                row.update(limit=float(value["central_decimal"]), cl=value.get("confidence_level_decimal"))
            else:
                row.update(lower=value.get("interval_lower_decimal"), upper=value.get("interval_upper_decimal"))
            self.rows.append(row)
        self.fitted = [row for row in self.rows if row["relation"] == "equality"]

        # The Hermitian forms the vectorized kinds use, stacked so one batched product evaluates them all;
        # real parameters need only their real parts, since x^T H x = x^T Re(H) x for real x. A form is
        # identified by its target and a real-linear combination of Re/Im parts of the target's forms.
        keys: dict[tuple[int, tuple], int] = {}
        kinds: dict[str, list[tuple]] = {kind: [] for kind in ("branching_fraction", "branching_fraction_ratio",
                                                               "gram_ratio", "gram_phase")}
        def key(target, name):
            combination = name if isinstance(name, tuple) else (((name, "re"), 1.0),)
            return keys.setdefault((target, combination), len(keys))
        responses = []
        for i, observable in enumerate(self.observables):
            theory, kind = observable["theory"], observable["theory"]["kind"]
            if kind == "branching_fraction":
                t = theory["target"]
                kinds[kind].append((i, key(t, "rate"), 0, self.rate_scale[t], 0.0))
            elif kind == "branching_fraction_ratio":
                tn, td = theory["numerator_target"], theory["denominator_target"]
                kinds[kind].append((i, key(tn, "rate"), key(td, "rate"), self.rate_scale[tn], self.rate_scale[td]))
            elif kind == "gram_ratio":
                t = theory["target"]
                kinds[kind].append((i, key(t, theory["numerator_gram"]), key(t, theory["denominator_gram"]),
                                    float(theory["factor"]), 0.0))
            elif kind == "gram_phase":
                t = theory["target"]
                kinds[kind].append((i, key(t, theory["sine_gram"]), key(t, theory["cosine_gram"]),
                                    float(theory["factor"]), 0.0))
            elif kind == "response_expression":
                reduced = _reduce_expression(theory["expression"])
                if reduced is None:
                    responses.append(i)               # differentiated by the chain rule
                    continue
                shape, sign, first, second = reduced
                t = theory["target"]
                kinds["gram_ratio" if shape == "ratio" else "gram_phase"].append(
                    (i, key(t, first), key(t, second), sign * float(theory["factor"]), 0.0))
            else:
                raise ValueError(f"unsupported theory kind {kind!r} in the observable map")

        def part(t, name, which):
            form = self.forms[t][name]
            return hermitian[t][name] if which == "re" else (form - form.conj().T) / 2j
        stacked = np.array([sum(c * part(t, name, which) for (name, which), c in combination)
                            for t, combination in keys], complex).reshape(len(keys), self.n, self.n)
        self._stacked = stacked if self.complex else np.ascontiguousarray(stacked.real)
        self._kinds = {kind: (np.array([r[0] for r in rows], int), np.array([r[1] for r in rows], int),
                              np.array([r[2] for r in rows], int), np.array([r[3] for r in rows], float),
                              np.array([r[4] for r in rows], float)) for kind, rows in kinds.items() if rows}
        self._responses = responses
        self._fit_index = np.array([row["index"] for row in self.fitted], int)
        self._fit_y = np.array([row["y"] for row in self.fitted], float)
        self._fit_plus = np.array([row["plus"] for row in self.fitted], float)
        self._fit_minus = np.array([row["minus"] for row in self.fitted], float)
        self._fit_angle = np.array([row["angle"] for row in self.fitted], bool)

    # ---------------------------------------------------------------- parameters
    def amplitudes(self, p: np.ndarray) -> np.ndarray:
        if not self.complex:
            return np.asarray(p, float).astype(complex)
        x = np.empty(self.n, complex)
        x[0] = p[0]                                   # the reference parameter is real: global phase fixed
        x[1:] = p[1::2] + 1j * p[2::2]
        return x

    def _parameter_gradients(self, c: np.ndarray) -> np.ndarray:
        """Map d f = Re(conj(c) . dx) onto the fit parameters, one row per observable."""
        if not self.complex:
            return c
        out = np.empty((len(c), self.dim))
        out[:, 0] = c[:, 0].real
        out[:, 1::2] = c[:, 1:].real
        out[:, 2::2] = c[:, 1:].imag
        return out

    def _form_gradient(self, u: np.ndarray, w: np.ndarray) -> np.ndarray:
        """Complex derivative of B = x^dagger F x in the fit parameters, from u = F x and w = conj(F^dagger x)."""
        if not self.complex:
            return u + w
        out = np.empty(self.dim, complex)
        out[0] = u[0] + w[0]
        out[1::2] = u[1:] + w[1:]
        out[2::2] = 1j * (w[1:] - u[1:])
        return out

    # ---------------------------------------------------------------- theory
    def evaluate(self, p: np.ndarray, gradients: bool = True):
        """Theory value of every map observable and, optionally, its gradient in the fit parameters."""
        x = self.amplitudes(p) if self.complex else np.asarray(p, float)
        hx = self._stacked @ x                                        # every form applied to x at once
        q = (hx @ x.conj()).real if self.complex else hx @ x          # x^dagger H x
        c = 2 * hx                                                    # its gradient vectors
        values = np.empty(len(self.observables))
        grads = np.zeros((len(self.observables), self.dim)) if gradients else None
        if "branching_fraction" in self._kinds:
            i, k, _, scale, _ = self._kinds["branching_fraction"]
            values[i] = scale * q[k]
            if gradients:
                grads[i] = self._parameter_gradients(scale[:, None] * c[k])
        if "branching_fraction_ratio" in self._kinds:
            i, kn, kd, sn, sd = self._kinds["branching_fraction_ratio"]
            bn, bd = sn * q[kn], sd * q[kd]
            values[i] = bn / bd
            if gradients:
                grads[i] = self._parameter_gradients(
                    (sn[:, None] * c[kn] * bd[:, None] - (bn * sd)[:, None] * c[kd]) / (bd ** 2)[:, None])
        if "gram_ratio" in self._kinds:
            i, kn, kd, f, _ = self._kinds["gram_ratio"]
            values[i] = f * q[kn] / q[kd]
            if gradients:
                grads[i] = self._parameter_gradients(
                    f[:, None] * (c[kn] * q[kd][:, None] - q[kn][:, None] * c[kd]) / (q[kd] ** 2)[:, None])
        if "gram_phase" in self._kinds:
            i, ks, kc, f, _ = self._kinds["gram_phase"]
            sine, cosine = q[ks], q[kc]
            values[i] = f * np.arctan2(sine, cosine)
            if gradients:
                grads[i] = self._parameter_gradients(
                    f[:, None] * (cosine[:, None] * c[ks] - sine[:, None] * c[kc]) / (sine ** 2 + cosine ** 2)[:, None])
        for i in self._responses:                 # any other response expression: the chain rule
            theory = self.observables[i]["theory"]
            t, local = theory["target"], {}

            def leaf(name, t=t, local=local):
                if name not in local:
                    form = self.forms[t][name]
                    u = form @ x
                    local[name] = (complex(np.vdot(x, u)),
                                   self._form_gradient(u, np.conj(form.conj().T @ x)) if gradients else None)
                return local[name]

            value, gradient = _forward(theory["expression"], leaf)
            values[i] = theory["factor"] * float(np.real(value))
            if gradients and gradient is not None:
                grads[i] = theory["factor"] * np.real(gradient)
        return values, grads

    # ---------------------------------------------------------------- chi^2
    def residuals(self, p: np.ndarray, gradients: bool = True):
        values, grads = self.evaluate(p, gradients)
        d = values[self._fit_index] - self._fit_y
        d = np.where(self._fit_angle, (d + math.pi) % (2 * math.pi) - math.pi, d)
        sigma = np.where(d > 0, self._fit_plus, self._fit_minus)
        return d / sigma, (grads[self._fit_index] / sigma[:, None] if gradients else None)

    def start(self, rng: np.random.Generator) -> np.ndarray:
        """A random direction scaled so its rates match the data's typical size (rates scale as |x|^2)."""
        p = rng.normal(size=self.dim)
        values, _ = self.evaluate(p, gradients=False)
        pairs = [(values[row["index"]], row["y"]) for row in self.fitted
                 if self.observables[row["index"]]["theory"]["kind"] == "branching_fraction" and values[row["index"]] > 0]
        if pairs:
            p *= math.sqrt(np.median([y for _, y in pairs]) / np.median([v for v, _ in pairs]))
        return p

    def minimize(self, p: np.ndarray, iterations: int = 1000) -> tuple[np.ndarray, float]:
        """Levenberg-Marquardt with analytic Jacobian."""
        r, J = self.residuals(p)
        chi2, lam = float(r @ r), 1e-3
        for _ in range(iterations):
            A, g = J.T @ J, J.T @ r
            diagonal = np.diag(A).copy() + 1e-12
            for _ in range(30):
                try:
                    step = np.linalg.solve(A + lam * np.diag(diagonal), -g)
                except np.linalg.LinAlgError:
                    lam *= 10; continue
                trial = p + step
                rt, Jt = self.residuals(trial)
                ct = float(rt @ rt)
                if ct < chi2:
                    break
                lam *= 4
            else:
                return p, chi2
            converged = chi2 - ct <= 1e-12 * max(1.0, chi2)
            p, r, J, chi2 = trial, rt, Jt, ct
            lam = max(lam / 3, 1e-15)
            if converged:
                break
        return p, chi2


# ---------------------------------------------------------------- parallel starts
_WORKER_MODEL: FitModel | None = None


def _worker_init(observable_map, parameter_type):
    global _WORKER_MODEL
    _WORKER_MODEL = FitModel(observable_map, parameter_type)


def _worker_starts(task):
    seed, indices = task
    out = []
    for index in indices:
        rng = np.random.default_rng([seed, index])
        p, chi2 = _WORKER_MODEL.minimize(_WORKER_MODEL.start(rng))
        out.append((index, chi2, p))
    return out


def run_starts(observable_map, parameter_type, *, starts=DEFAULT_STARTS, seed=20261103, jobs=1, chunk=50):
    """Every start's final chi^2 and parameters, in start order."""
    tasks = [(seed, range(begin, min(begin + chunk, starts))) for begin in range(0, starts, chunk)]
    # Workers get the map as the plain data Module 11 writes: its sealed authorities cannot be rebuilt in a worker.
    observable_map = json.loads(json.dumps(observable_map))
    if jobs <= 1:
        _worker_init(observable_map, parameter_type)
        rows = [row for task in tasks for row in _worker_starts(task)]
    else:
        with multiprocessing.get_context().Pool(jobs, initializer=_worker_init,
                                                initargs=(observable_map, parameter_type)) as pool:
            rows = [row for part in pool.imap_unordered(_worker_starts, tasks) for row in part]
    rows.sort(key=lambda row: row[0])
    return np.array([row[1] for row in rows]), np.array([row[2] for row in rows])


# ---------------------------------------------------------------- analysis
def chi2_survival(chi2: float, dof: int) -> float:
    """P(chi^2_dof >= chi2): the regularized upper incomplete gamma function Q(dof/2, chi2/2)."""
    a, x = dof / 2.0, chi2 / 2.0
    if x <= 0:
        return 1.0
    log_prefactor = -x + a * math.log(x) - math.lgamma(a)
    if x < a + 1:
        term = total = 1.0 / a
        for n in range(1, 10_000):
            term *= x / (a + n); total += term
            if term < total * 1e-16:
                break
        return max(0.0, 1.0 - total * math.exp(log_prefactor))
    b, c, d = x + 1 - a, 1e300, 1.0 / (x + 1 - a)
    h = d
    for n in range(1, 10_000):
        an = -n * (n - a); b += 2
        d = an * d + b; d = 1.0 / (d if abs(d) > 1e-300 else 1e-300)
        c = b + an / c; c = c if abs(c) > 1e-300 else 1e-300
        h *= d * c
        if abs(d * c - 1) < 1e-16:
            break
    return math.exp(log_prefactor) * h


def _local_fit(model: FitModel, best: np.ndarray):
    """Residuals, Jacobian, singular values, flat directions and covariance at a minimum.

    A flat direction changes no fitted value, whatever the size of a row's gradient. The singular values are those
    of the Jacobian with every row brought down to at most the median row size, so that one steep row (a ratio
    whose denominator vanishes at the minimum) cannot hide the other rows. The covariance is (J^T J)^+ of the
    Jacobian itself on the determined subspace.
    """
    r, J = model.residuals(best)
    size = np.linalg.norm(J, axis=1)
    typical = np.median(size[size > 0]) if np.any(size > 0) else 1.0
    _, s, vt = np.linalg.svd(J * np.minimum(1.0, typical / np.where(size > 0, size, 1.0))[:, None], full_matrices=True)
    s_full = np.zeros(model.dim); s_full[:len(s)] = s
    flat_mask = s_full <= _FLAT_RELATIVE * (s_full[0] if s_full[0] > 0 else 1.0)
    kept = vt[~flat_mask]
    covariance = np.zeros((model.dim,) * 2)
    if len(kept):
        _, s_kept, w = np.linalg.svd(J @ kept.T, full_matrices=False)
        covariance = kept.T @ w.T @ np.diag(1.0 / s_kept ** 2) @ w @ kept
    return r, J, s_full, vt[flat_mask], covariance


def branching_totals(model: FitModel, p: np.ndarray) -> dict[str, dict[str, float]]:
    """Per parent of the map's branching_bound: the estimate B(parent -> this mode) + B(parent -> PDG decays outside it)."""
    bound, block = model.map.get("branching_bound") or {}, model.map.get("predictions") or {}
    columns = [c["key"] for c in block.get("columns", [])]
    if not bound or "branching_fraction" not in columns:
        return {}
    column = columns.index("branching_fraction")
    predicted = FitModel({"parameter_count": model.n, "hbar_GeV_s": model.map["hbar_GeV_s"],
                          "targets": model.map["targets"], "observables": block["observables"]},
                         "complex" if model.complex else "real")
    with np.errstate(divide="ignore", invalid="ignore"):
        values, _ = predicted.evaluate(p, gradients=False)
    totals = {}
    for parent, pdg in bound.items():
        mode = float(sum(values[row["cells"][column]] for row in block["rows"] if row["parent_component_id"] == parent
                         and isinstance(row["cells"][column], int) and math.isfinite(values[row["cells"][column]])))
        totals[parent] = {"mode": mode, "pdg": pdg["pdg_sum"], "total": mode + pdg["pdg_sum"]}
    return totals


def analyse(model: FitModel, chi2s: np.ndarray, params: np.ndarray) -> dict[str, object]:
    """Best fit, uniqueness, flat directions, covariance, pulls, limit checks and the chi^2 breakdown."""
    order = np.argsort(chi2s)
    dof = len(model.fitted) - model.dim
    # Solution: the lowest minimum whose estimate B(parent -> this mode) + B(parent -> PDG decays outside it) stays
    # at most 1 for every parent; a minimum that exceeds 1 is excluded. If every minimum exceeds, the lowest is kept.
    excluded, tried, chosen = [], [], None
    for index in order:
        if any(abs(chi2s[index] - value) < SAME_FIT for value in tried):
            continue
        tried.append(float(chi2s[index]))
        totals = branching_totals(model, params[index])
        if all(t["total"] <= 1.0 for t in totals.values()):
            chosen = int(index)
            break
        excluded.append({"chi2": float(chi2s[index]), "totals": totals})
    selected = int(order[0]) if chosen is None else chosen
    best, best_chi2 = model.minimize(params[selected], iterations=2000)
    totals = branching_totals(model, best)
    r, J, s_full, flat_vectors, covariance = _local_fit(model, best)
    # Uniqueness refers to the selected minimum: a start that ends in a lower, excluded minimum does not reach it.
    reaching = [int(i) for i in order if chi2s[i] - best_chi2 < SAME_FIT and chi2s[selected] - chi2s[i] < SAME_FIT]
    determined = np.array([not np.any(np.abs(flat_vectors[:, k]) > 1e-6) for k in range(model.dim)]) \
        if len(flat_vectors) else np.ones(model.dim, bool)
    sigma = np.sqrt(np.clip(np.diag(covariance), 0, None))
    correlation = np.full((model.dim, model.dim), np.nan)
    for a in range(model.dim):
        for b in range(model.dim):
            if determined[a] and determined[b] and sigma[a] > 0 and sigma[b] > 0:
                correlation[a, b] = covariance[a, b] / (sigma[a] * sigma[b])

    values, grads = model.evaluate(best)
    observables = []
    contributions = {row["index"]: float(res * res) for row, res in zip(model.fitted, r)}
    for row in model.rows:
        i = row["index"]
        g = grads[i]
        along_flat = bool(len(flat_vectors) and np.any(np.abs(flat_vectors @ g) > 1e-9 * (np.linalg.norm(g) + 1e-300)))
        entry = {"index": i, "relation": row["relation"], "fit": float(values[i]),
                 "fit_sigma": None if along_flat else float(math.sqrt(max(g @ covariance @ g, 0.0)))}
        if row["relation"] == "equality":
            d = values[i] - row["y"]
            if row["angle"]:
                d = (d + math.pi) % (2 * math.pi) - math.pi
            pull = d / (row["plus"] if d > 0 else row["minus"])
            entry.update(measured=row["y"], sigma_plus=row["plus"], sigma_minus=row["minus"], pull=float(pull),
                         chi2=contributions[i],
                         flag="large" if abs(pull) >= PULL_LARGE else "medium" if abs(pull) >= PULL_MEDIUM else None)
        elif row["relation"] in {"upper_limit", "lower_limit"}:
            violated = values[i] > row["limit"] if row["relation"] == "upper_limit" else values[i] < row["limit"]
            entry.update(limit=row["limit"], confidence_level=row["cl"], flag="large" if violated else None)
        observables.append(entry)

    breakdown = defaultdict(lambda: defaultdict(float))
    for row in model.fitted:
        observable = model.observables[row["index"]]
        theory = observable["theory"]
        target = theory.get("target", theory.get("numerator_target"))
        parent = model.map["targets"][target]["parent_component_id"]
        chi2 = contributions[row["index"]]
        breakdown["observable_family"][observable["observable_family"]] += chi2
        breakdown["parent"][parent] += chi2
        for source in observable["source_ids"]:
            breakdown["source"][source] += chi2 / len(observable["source_ids"])

    distinct = []
    for value in np.sort(chi2s):
        if not distinct or value - distinct[-1] >= SAME_FIT:
            distinct.append(float(value))

    return {
        "schema": MODULE12_SCHEMA,
        "predictions": predict(model, best, covariance, flat_vectors),
        "parameter_type": "complex" if model.complex else "real",
        "complex_parameters": model.n, "real_fit_parameters": model.dim,
        "fitted_values": len(model.fitted), "dof": dof,
        "chi2": best_chi2, "chi2_per_dof": best_chi2 / dof, "p_value": chi2_survival(best_chi2, dof),
        "best_parameters": best.tolist(),
        "best_amplitudes": [[float(z.real), float(z.imag)] for z in model.amplitudes(best)],
        "parameter_sigma": [float(v) if determined[k] else None for k, v in enumerate(sigma)],
        "parameter_determined": determined.tolist(),
        "correlation": [[None if math.isnan(v) else float(v) for v in row] for row in correlation],
        "flat_directions": [vector.tolist() for vector in flat_vectors],
        "singular_values": s_full.tolist(),
        "starts": int(len(chi2s)), "starts_reaching_best": len(reaching),
        "distinct_minima": distinct[:50], "distinct_minima_count": len(distinct),
        "next_minima": [value for value in distinct if value - chi2s[selected] >= SAME_FIT][:3],   # above the selected one
        "branching_bound": {"totals": totals, "excluded_minima": excluded, "admissible": chosen is not None},
        "start_chi2": chi2s.tolist(),
        "observables": observables,
        "chi2_breakdown": {key: dict(sorted(value.items(), key=lambda item: -item[1])) for key, value in breakdown.items()},
    }


def predict(model: FitModel, best: np.ndarray, covariance: np.ndarray, flat_vectors: np.ndarray) -> dict[str, object]:
    """Every physical channel's predicted values at the best fit, with errors from the fit covariance.

    The error is sqrt(g C g) for the gradient g; a value with a component along a flat direction is undetermined.
    """
    block = model.map.get("predictions")
    if not block:
        return {"columns": [], "rows": []}
    predicted = FitModel({"parameter_count": model.n, "hbar_GeV_s": model.map["hbar_GeV_s"],
                          "targets": model.map["targets"], "observables": block["observables"]},
                         "complex" if model.complex else "real")
    with np.errstate(divide="ignore", invalid="ignore"):
        values, grads = predicted.evaluate(best)
    rows = []
    for row in block["rows"]:
        cells = []
        for column, position in zip(block["columns"], row["cells"]):
            if position is None:
                cells.append({"value": 0.0 if row["status"] == "zero_in_chosen_option" else None, "sigma": None,
                              "status": row["status"]})
                continue
            if position == "vanishes":           # the observable vanishes in this channel: the exact model zero
                cells.append({"value": 0.0, "sigma": None, "status": "vanishes_in_chosen_option"})
                continue
            value, g = float(values[position]), grads[position]
            if not math.isfinite(value):        # a closed channel or a vanishing rate: no normalized response
                cells.append({"value": None, "sigma": None, "status": "undefined"})
                continue
            along_flat = bool(len(flat_vectors) and np.any(np.abs(flat_vectors @ g) > 1e-9 * (np.linalg.norm(g) + 1e-300)))
            cells.append({"value": value, "sigma": None if along_flat else float(math.sqrt(max(g @ covariance @ g, 0.0))),
                          "status": "undetermined" if along_flat else "predicted"})
        rows.append({key: row[key] for key in ("channel_record_id", "channel_tex", "parent_component_id", "status")}
                    | {"cells": cells})
    return {"columns": block["columns"], "rows": rows}


def fit_observable_map(observable_map, parameter_type, *, starts=DEFAULT_STARTS, jobs=1, seed=20261103):
    """Run the multistart least-squares fit and analyse it. Requires d.o.f. > 0."""
    model = FitModel(observable_map, parameter_type)
    if len(model.fitted) - model.dim <= 0:
        raise ValueError("the fit needs more fitted values than real parameters (d.o.f. > 0)")
    chi2s, params = run_starts(observable_map, parameter_type, starts=starts, seed=seed, jobs=jobs)
    return analyse(model, chi2s, params)


__all__ = ["DEFAULT_STARTS", "FitModel", "MODULE12_SCHEMA", "PULL_LARGE", "PULL_MEDIUM",
           "chi2_survival", "fit_observable_map"]
