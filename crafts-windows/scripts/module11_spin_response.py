"""Numerical spin bilinears and phase-space moments for the finite Module 8 model."""
from __future__ import annotations
import cmath
from fractions import Fraction
from functools import lru_cache
from itertools import product
import math
from collections.abc import Mapping
import numpy as np
from spin_observable_response import canonical_expression, replace_bilinears

@lru_cache(maxsize=None)
def _clebsch(j1: int, m1: int, j2: int, m2: int, j: int, m: int) -> float:
    """Condon-Shortley <j1 m1 j2 m2|j m>; arguments are twice the quantum numbers."""

    if m1 + m2 != m or any(abs(mm) > jj or (jj + mm) % 2 for jj, mm in ((j1, m1), (j2, m2), (j, m))):
        return 0.0
    if not abs(j1 - j2) <= j <= j1 + j2 or (j1 + j2 + j) % 2:
        return 0.0
    f = math.factorial
    a, b, c = (j1 + j2 - j) // 2, (j1 - j2 + j) // 2, (-j1 + j2 + j) // 2
    pref = Fraction((j + 1) * f(a) * f(b) * f(c), f((j1 + j2 + j) // 2 + 1))
    pref *= f((j1 + m1) // 2) * f((j1 - m1) // 2) * f((j2 + m2) // 2) * f((j2 - m2) // 2) * f((j + m) // 2) * f((j - m) // 2)
    total = Fraction(0)
    for k in range(0, a + 1):
        args = (k, a - k, (j1 - m1) // 2 - k, (j2 + m2) // 2 - k, (j - j2 + m1) // 2 + k, (j - j1 - m2) // 2 + k)
        if min(args) < 0:
            continue
        den = 1
        for value in args:
            den *= f(value)
        total += Fraction((-1) ** k, den)
    return float(total) * math.sqrt(pref)


def _small_d(j: int, mp: int, m: int, beta: float) -> float:
    """Wigner d^j_{m'm}(beta) = <j m'|exp(-i beta J_y)|j m>; twice-valued labels."""

    f = math.factorial
    jp, jm, mpp, mpm = (j + m) // 2, (j - m) // 2, (j + mp) // 2, (j - mp) // 2
    total = 0.0
    c, s = math.cos(beta / 2.0), math.sin(beta / 2.0)
    for k in range(0, j + 1):
        args = (jp - k, k, mpm - k, k - (m - mp) // 2)
        if min(args) < 0:
            continue
        num = math.sqrt(f(jp) * f(jm) * f(mpp) * f(mpm))
        den = f(jp - k) * f(k) * f(mpm - k) * f(k - (m - mp) // 2)
        total += (-1) ** (k - (m - mp) // 2) * num / den * c ** (j - 2 * k + (m - mp) // 2) * s ** (2 * k - (m - mp) // 2)
    return total


def _wigner_d(j: int, mp: int, m: int, alpha: float, beta: float, gamma: float) -> complex:
    return cmath.exp(-0.5j * mp * alpha) * _small_d(j, mp, m, beta) * cmath.exp(-0.5j * m * gamma)


def _ylm(ell: int, m: int, theta: float, phi: float) -> complex:
    am = abs(m)
    x = math.cos(theta)
    pmm = 1.0
    if am:
        somx2 = math.sqrt(max(0.0, 1.0 - x * x))
        fact = 1.0
        for _ in range(am):
            pmm *= -fact * somx2
            fact += 2.0
    if ell == am:
        plm = pmm
    else:
        pmmp1 = x * (2 * am + 1) * pmm
        if ell == am + 1:
            plm = pmmp1
        else:
            for ll in range(am + 2, ell + 1):
                pll = (x * (2 * ll - 1) * pmmp1 - (ll + am - 1) * pmm) / (ll - am)
                pmm, pmmp1 = pmmp1, pll
            plm = pmmp1
    norm = math.sqrt((2 * ell + 1) / (4.0 * math.pi) * math.factorial(ell - am) / math.factorial(ell + am))
    value = norm * plm * cmath.exp(1j * am * phi)
    return value if m >= 0 else (-1) ** am * value.conjugate()


def evaluate_ast(node: object, env: Mapping[str, complex]) -> complex:
    """Numerically evaluate one Module 8 scalar/angular AST (args form)."""

    if isinstance(node, bool):
        raise ValueError("boolean in a scalar AST")
    if isinstance(node, (int, float)):
        return node
    op = node["op"]
    if op == "rat":
        return int(node["numerator"]) / int(node["denominator"])
    if op == "symbol":
        return env[node["name"]]
    if op == "sqrt":
        value = evaluate_ast(node["arg"], env)
        return cmath.sqrt(value) if isinstance(value, complex) or value < 0 else math.sqrt(value)
    if op == "neg":
        return -evaluate_ast(node["arg"], env)
    if op == "conj":
        return complex(evaluate_ast(node["arg"], env)).conjugate()
    if op == "mul":
        value: complex = 1.0
        for arg in node["args"]:
            value *= evaluate_ast(arg, env)
        return value
    if op == "add":
        return sum(evaluate_ast(arg, env) for arg in node["args"])
    if op == "pow":
        return evaluate_ast(node["base"], env) ** evaluate_ast(node["exponent"], env)
    if op == "clebsch_gordan":
        return _clebsch(node["j1_twice"], node["m1_twice"], node["j2_twice"], node["m2_twice"],
                        node["j_twice"], node["m_twice"])
    if op in {"wigner_D", "helicity_transport"}:
        angles = [complex(evaluate_ast(node[key], env)).real for key in ("alpha", "beta", "gamma")]
        labels = ("j_twice", "m_twice", "mp_twice") if op == "wigner_D" else ("spin_twice", "row_twice", "column_twice")
        return _wigner_d(*(int(node[key]) for key in labels), *angles)
    if op == "spherical_harmonic":
        return _ylm(int(node["ell"]), int(node["m"]), float(evaluate_ast(node["theta"], env)),
                    float(evaluate_ast(node["phi"], env)))
    return _elementary(op, node, lambda child: evaluate_ast(child, env))


def _observed_half(handoff) -> int | None:
    """Slot of the one observed spin-1/2 daughter whose direction is known (two-body, or coupled last)."""

    kinematics = handoff["particle_kinematics"]
    daughters = kinematics["daughters"]
    spins = [int(row["spin_twice"]) for row in daughters]
    observed = [int(row["slot_position"]) for row in handoff["measurement_kernel_authority"]["daughter_spin_roles"]
                if row["role"] == "observed" and spins[int(row["slot_position"])] == 1]
    if len(observed) != 1:
        return None
    order = list(kinematics.get("jacobi_coupling_order", range(len(daughters))))
    return observed[0] if len(daughters) == 2 or observed[0] == order[-1] else None  # else: inner-cluster boosts


def response_availability(handoff) -> dict[str, bool]:
    half = _observed_half(handoff) is not None
    projections = sorted(int(label.removeprefix("m_twice_")) for label in handoff["spin_basis"]["parent_projection_order"])
    lee_yang = half and projections == [-1, 1] 
    return {"longitudinal_polarization": half, "normal_polarization": lee_yang,
            "in_plane_polarization": lee_yang, "transverse_polarization_angle": lee_yang}


def _elementary(op, node, evaluate):
    if op == "pi":
        return math.pi
    if op == "imaginary_unit":
        return 1j
    unary = {"neg": np.negative, "sqrt": np.lib.scimath.sqrt, "conj": np.conj,
             "real": np.real, "imag": np.imag, "abs": np.abs, "sin": np.sin, "cos": np.cos,
             "tan": np.tan, "asin": np.arcsin, "acos": np.arccos, "atan": np.arctan,
             "exp": np.exp, "log": np.log}
    if op in unary:
        return unary[op](evaluate(node["arg"]))
    if op == "add":
        return sum(evaluate(value) for value in node["args"])
    if op == "mul":
        value = 1
        for child in node["args"]:
            value = value * evaluate(child)
        return value
    if op == "div":
        return np.divide(evaluate(node["numerator"]), evaluate(node["denominator"]))
    if op == "pow":
        return np.power(evaluate(node["base"]), evaluate(node["exponent"]))
    if op == "atan2":
        return np.arctan2(np.real(evaluate(node["y"])), np.real(evaluate(node["x"])))
    if op == "wrap":
        lower, upper = evaluate(node["lower"]), evaluate(node["upper"])
        return lower + np.mod(np.real(evaluate(node["value"])) - lower, upper - lower)
    raise ValueError(f"unsupported scalar operation {op!r}")


def evaluate_response(expression, grams):
    if not isinstance(expression, Mapping):
        return expression
    op = expression["op"]
    if op == "gram":
        return grams(expression["name"])
    if op == "rat":
        return expression["numerator"] / expression["denominator"]
    return _elementary(op, expression, lambda child: evaluate_response(child, grams))


class _ScalarProgram:
    __slots__ = ("symbols", "value", "function")

    def __init__(self, value=None, *, symbols=(), function=None):
        self.symbols = frozenset(symbols)
        self.value = value
        self.function = function

    def __call__(self, env):
        return self.function(env) if self.symbols else self.value


def _compile_scalar(node, fixed):
    """Fold exact angular labels, fixed frames and zero factors before numerical sampling."""
    if not isinstance(node, Mapping):
        return _ScalarProgram(node)
    op = node["op"]
    if op == "symbol":
        name = node["name"]
        return (_ScalarProgram(fixed[name]) if name in fixed else
                _ScalarProgram(symbols=(name,), function=lambda env: env[name]))
    if op in {"rat", "pi", "imaginary_unit", "clebsch_gordan"}:
        return _ScalarProgram(evaluate_ast(node, fixed))
    if op == "spherical_harmonic" and node["ell"] == 0:
        return _ScalarProgram(1 / math.sqrt(4 * math.pi))
    children = {}
    for key, value in node.items():
        if isinstance(value, Mapping):
            children[key] = _compile_scalar(value, fixed)
        elif isinstance(value, list):
            programs = []
            for child in value:
                program = _compile_scalar(child, fixed)
                if op == "mul" and not program.symbols and program.value == 0:
                    return _ScalarProgram(0.)
                programs.append(program)
            children[key] = programs
    symbols = frozenset().union(*(p.symbols for child in children.values()
                                 for p in (child if isinstance(child, list) else [child])))

    def run(env):
        evaluated = {key: [p(env) for p in child] if isinstance(child, list) else child(env)
                     for key, child in children.items()}
        values = {**node, **evaluated}
        if op in {"wigner_D", "helicity_transport"}:
            labels = ("j_twice", "m_twice", "mp_twice") if op == "wigner_D" else ("spin_twice", "row_twice", "column_twice")
            return _wigner_d(*(int(node[key]) for key in labels), *(float(np.real(values[key])) for key in ("alpha", "beta", "gamma")))
        if op == "spherical_harmonic":
            return _ylm(node["ell"], node["m"], values["theta"], values["phi"])
        return _elementary(op, values, lambda value: value)

    return _ScalarProgram(symbols=symbols, function=run) if symbols else _ScalarProgram(run({}))


def _kallen(x, y, z):
    return x*x + y*y + z*z - 2*(x*y + x*z + y*z)


class GramBuilder:
    """Compile only the requested responses, then integrate shared radial moments per target."""

    def __init__(self, index, catalogue, records, *, definitions=(), nodes_theta=16, nodes_s=48):
        self.handoff = handoff = index["runtime_context"]["module8_handoff"]
        basis = handoff["spin_basis"]
        particles = handoff["particle_kinematics"]
        daughters = particles["daughters"]
        self.waves = catalogue["waves"]
        self.size = (len(self.waves),) * 2
        self.two_body = len(daughters) == 2
        self.parent_count = len(basis["parent_projection_order"])
        self.rows = [tuple(int(v) for v in label.removeprefix("lambda_twice_(").rstrip(")").split(","))
                     for label in basis["helicity_row_order"]]
        self.mass_symbols = [row["mass_symbol"] for row in daughters]
        self.parent_symbol = particles["parent"]["mass_symbol"]
        self.coupling_order = list(particles.get("jacobi_coupling_order", range(len(daughters))))
        self.observed_half = _observed_half(handoff)
        self.available = response_availability(handoff)
        self.angles = [v["id"] for v in handoff["phase_space"]["internal_variables"] if v["kind"] == "body_frame_angle"]
        self.clusters = [v["id"] for v in handoff["phase_space"]["internal_variables"] if v["kind"] == "cluster_mass_squared"]
        self.momenta = list(handoff["phase_space"]["jacobi_momenta"])
        self.radial_symbols = {self.parent_symbol, *self.mass_symbols, *self.clusters, *self.momenta}
        self.outer_theta = None if self.two_body else self.angles[0] if len(daughters) == 3 else self.angles[-2]
        self.powers = np.array([[int(w["wave_key"]["orbital_l"])] if self.two_body else w["wave_key"]["orbital_ells"]
                               for w in self.waves], int)
        fixed = {name: 0. for name in handoff["phase_space"]["overall_orientation"]}
        fixed.update({f"spin_frame_{axis}_{slot+1}": 0. for slot in range(len(daughters)) for axis in ("alpha", "beta", "gamma")})
        self.kernel_constants = np.zeros((len(self.waves), self.parent_count, len(self.rows)), complex)
        self.kernel_programs = []
        self.kernel_symbols = set()
        for w, wave in enumerate(self.waves):
            for m, row in enumerate(records[wave["wave_id"]]["spin_angular_kernel"]["entries"]):
                for h, entry in enumerate(row):
                    program = _compile_scalar(entry, fixed)
                    if program.symbols:
                        self.kernel_programs.append((w, m, h, program))
                        self.kernel_symbols.update(program.symbols)
                    else:
                        self.kernel_constants[w, m, h] = program.value
        self.kernel_cache = {}
        self.polar_nodes = np.polynomial.legendre.leggauss(nodes_theta)
        self.azimuth_nodes = np.linspace(-math.pi, math.pi, 2*nodes_theta, endpoint=False)
        self.s_nodes = np.polynomial.legendre.leggauss(max(12, nodes_s >> max(len(self.clusters)-1, 0)))
        self.fixed = {}
        self.weighted = {}
        self.joint = []
        self.bilinear_names = {}
        self.expressions = {}
        requested = {d["response_functional"]["functional"] for d in definitions}
        names = {"rate"}
        if "longitudinal_polarization" in requested:
            names.add("alpha")
        if requested & {"normal_polarization", "in_plane_polarization", "transverse_polarization_angle"}:
            names.update(("rate_pol", "beta", "gamma"))
        for name in names:
            self.fixed[name] = np.zeros(self.size, complex)
        rho = np.eye(self.parent_count) / self.parent_count
        projections = [int(label.removeprefix("m_twice_")) for label in basis["parent_projection_order"]]
        if "rate_pol" in names:
            order = [0 if m == 1 else 1 for m in projections]
            rho_pol = rho + .5*np.array([[0, -1j], [1j, 0]])[np.ix_(order, order)]
        angular_symbols = {self.outer_theta} if self.outer_theta else set()
        for env, weight in self._angular_points(angular_symbols):
            k = self._kernel(env)
            theta = env.get(self.outer_theta, 0.)
            for name in names:
                direction = (self._direction(theta) if name == "alpha" else (0., 1., 0.) if name == "gamma"
                             else tuple(np.cross((0., 1., 0.), self._direction(theta))) if name == "beta" else None)
                operator = np.eye(len(self.rows)) if direction is None else self._spin_operator(direction)
                density = rho_pol if name in {"rate_pol", "beta", "gamma"} else rho
                self.fixed[name] += weight*np.einsum("ajs,sr,bir,ij->ab", k.conj(), operator, k, density)
        for definition in definitions:
            response = definition["response_functional"]
            if response["functional"] == "expression":
                self.expressions[definition["definition_id"]] = replace_bilinears(response["expression"], self._register_bilinear)
        self.gram_cache = {}

    def _kernel(self, env):
        key = tuple((name, env.get(name, 0.)) for name in sorted(self.kernel_symbols))
        if key not in self.kernel_cache:
            point = dict(key)
            value = self.kernel_constants.copy()
            for w, m, h, program in self.kernel_programs:
                value[w, m, h] = program(point)
            self.kernel_cache[key] = value
        return self.kernel_cache[key]

    def _angular_points(self, symbols):
        variables, domains = [], []
        for i, name in enumerate(self.angles):
            if name not in symbols:
                continue
            variables.append(name)
            domains.append([(float(math.acos(x)), float(w)/2) for x, w in zip(*self.polar_nodes)]
                           if i == 0 or i % 2 == 1 else [(float(phi), 1/len(self.azimuth_nodes)) for phi in self.azimuth_nodes])
        for point in product(*domains):
            yield dict(zip(variables, (x[0] for x in point))), math.prod(x[1] for x in point)

    def _direction(self, theta):
        if self.two_body:
            return (0., 0., 1. if self.observed_half == 0 else -1.)
        return (-math.sin(theta), 0., -math.cos(theta))

    def _spin_operator(self, vector):
        vx, vy, vz = vector
        sigma = {(1, 1): vz, (1, -1): vx-1j*vy, (-1, 1): vx+1j*vy, (-1, -1): -vz}
        slot = self.observed_half
        out = np.zeros((len(self.rows), len(self.rows)), complex)
        sign = -1 if self.two_body and slot == 1 else 1
        for i, a in enumerate(self.rows):
            for j, b in enumerate(self.rows):
                if all(a[k] == b[k] for k in range(len(a)) if k != slot):
                    out[i, j] = sigma[(sign*a[slot], sign*b[slot])]
        return out

    def _register_bilinear(self, bilinear):
        identity = canonical_expression(bilinear)
        if identity in self.bilinear_names:
            return self.bilinear_names[identity]
        name = f"bilinear:{len(self.bilinear_names)+1}"
        self.bilinear_names[identity] = name
        self.fixed[name] = np.zeros(self.size, complex)
        for term in bilinear["terms"]:
            program = _compile_scalar(term.get("weight", 1), {})
            spin = bilinear["basis"] == "spin_amplitude"
            angular_symbols = (program.symbols | self.kernel_symbols if spin else program.symbols) - self.radial_symbols
            points = list(self._angular_points(angular_symbols))
            weights = np.array([w for _, w in points])
            left, right = [], []
            for env, _ in points:
                if spin:
                    k = self._kernel(env)
                    left.append(k[:, term["bra"][0], term["bra"][1]])
                    right.append(k[:, term["ket"][0], term["ket"][1]])
                else:
                    left.append(np.eye(len(self.waves))[term["bra"]])
                    right.append(np.eye(len(self.waves))[term["ket"]])
            left, right = np.array(left), np.array(right)
            radial = bool(program.symbols & self.radial_symbols)
            angular = bool(program.symbols - self.radial_symbols)
            if not radial:
                multipliers = np.array([program(env) for env, _ in points])
                self.fixed[name] += np.einsum("p,pa,pb->ab", weights*multipliers, left.conj(), right)
            elif not angular:
                key = (name, canonical_expression(term.get("weight", 1)))
                gram = np.einsum("p,pa,pb->ab", weights, left.conj(), right)
                if key in self.weighted:
                    self.weighted[key][1][:] += gram
                else:
                    self.weighted[key] = (program, gram)
            else:
                angular_env = {symbol: np.array([env.get(symbol, 0.) for env, _ in points]) for symbol in angular_symbols}
                self.joint.append((name, program, angular_env, weights, left, right))
        return name

    def target_grams(self, parent_mass, daughter_masses, stabilizer):
        key = (parent_mass, tuple(daughter_masses), stabilizer)
        if key in self.gram_cache:
            return self.gram_cache[key]
        out = {name: np.zeros(self.size, complex) for name in self.fixed}
        if parent_mass <= sum(daughter_masses):
            self.gram_cache[key] = (out, False)
            return out, False
        env = {self.parent_symbol: parent_mass, **dict(zip(self.mass_symbols, daughter_masses))}
        masses = [daughter_masses[i] for i in self.coupling_order]
        total_radial = np.zeros(self.size)
        volume = (4*math.pi)**(len(masses)-1) / (2*parent_mass*stabilizer)
        nodes = [(math.pi*(x+1)/2, w) for x, w in zip(*self.s_nodes)]

        def integrate(k, inner_mass, local, momenta, weight):
            if k == len(self.clusters):
                q = math.sqrt(max(_kallen(parent_mass**2, inner_mass**2, masses[-1]**2), 0.))/(2*parent_mass)
                qs = np.array([*momenta, q])
                barrier = np.prod(np.power(qs[None, :], self.powers), axis=1)
                radial = weight*q/(16*math.pi**2*parent_mass)*volume*np.outer(barrier, barrier)
                total_radial[:] += radial
                point = {**local, **dict(zip(self.momenta, qs))}
                for (name, _), (program, angular) in self.weighted.items():
                    out[name][:] += radial*program(point)*angular
                for name, program, angles, weights, left, right in self.joint:
                    multiplier = program({**point, **angles})
                    out[name][:] += radial*np.einsum("p,pa,pb->ab", weights*multiplier, left.conj(), right)
                return
            lo = (inner_mass+masses[k+1])**2
            hi = (parent_mass-sum(masses[k+2:]))**2
            for angle, node_weight in nodes:
                s = lo+(hi-lo)*.5*(1-math.cos(angle))
                ds = (hi-lo)*.5*math.sin(angle)*math.pi*.5*node_weight
                q = math.sqrt(max(_kallen(s, inner_mass**2, masses[k+1]**2), 0.))/(2*math.sqrt(s))
                integrate(k+1, math.sqrt(s), {**local, self.clusters[k]: s}, [*momenta, q],
                          weight*ds/(2*math.pi)*q/(16*math.pi**2*math.sqrt(s)))

        integrate(0, masses[0], env, [], 1.)
        for name, angular in self.fixed.items():
            out[name] += total_radial*angular
        self.gram_cache[key] = (out, True)
        return out, True


