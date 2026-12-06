# Module 11 — numerical theory binding and SU(3) amplitude tables

- [Boundary](#boundary)
- [Timing and main's packets](#timing-and-mains-packets)
- [PDG search](#pdg-search)
- [Theory choices](#theory-choices)
- [Parameters and waves](#parameters-and-waves)
- [Physical amplitudes](#physical-amplitudes)
- [Observables](#observables)
- [Observable definitions](#observable-definitions)
- [Observable map and evaluator](#observable-map-and-evaluator)
- [Amplitude tables](#amplitude-tables)
- [Continuation and outputs](#continuation-and-outputs)

## Boundary

Module 11 turns every preferred Module 10 value into an explicit function of the
SU(3) reduced amplitudes alone. It consumes the live Module 9 index, the sealed
passed Module 10 result with its experimental-selection view, the current PDG
inputs and the user's choices. It substitutes numbers into the existing
amplitudes and symbolic bindings; it reruns no Module 0–10 producer, re-derives
no amplitude or binding, and fits nothing. [Module 12](module12-least-squares-fit.md) fits its map.
Module 10 has already omitted measurements whose numerator or denominator is
an identically zero physical channel. Module 11 adds no exclusion table or
warning for them; its amplitude tables continue to display zero channels.

Code owners: [`module11_theory_map.py`](../scripts/module11_theory_map.py)
(census, flavor binding, map, evaluator, tables),
[`module11_spin_response.py`](../scripts/module11_spin_response.py)
(compiled spin kernels, integrated bilinears and phase space),
[`spin_observable_response.py`](../scripts/spin_observable_response.py)
(the executable Module 8 response contract), [`module11_pdg.py`](../scripts/module11_pdg.py)
(PDG search) and [`module11_producer.py`](../scripts/module11_producer.py)
(questions, assembly, TeX/PDF). The installed skill stores no PDG number; every
value is fetched for the current run.

## Timing and main's packets

Modules 0–9 build the superset (every Q1–Q10 source and topology class,
first-order breaking, full CKM); IRA = TDA is proved once on it, and Module 10 delivers
the superset result. Module 11 searches PDG concurrently with Module 10 and, after
Module 10, asks its questions, each decision as its own question. It applies the choice to the Module 10 result:
values whose numerator or denominator channel vanishes in the chosen option are set aside
and listed (`set_aside_values`), the rest are bound. An observable that vanishes for every parameter of
the chosen option, with weak phases neglected (CKM $\delta=0$, $\epsilon_K=0$), is used nowhere except the
experimental lists: its values leave the fourth column, the map (`excluded_values`) and the option counts,
with one Note per channel, and it is no predicted column. Each component of a vector is judged on its own:
a finite-wave polarimeter drops $\bar\alpha_x,\bar\alpha_y$ and keeps $\bar\alpha_z$; real parameters drop
$\bar\beta$. Module 11 decides it from the option's compiled forms on the weak-phase-free flavor vectors:
each observable is a ratio, phase or expression of Hermitian forms of the parameters, so three seeded random
points of the option's real or complex parameter space decide whether it vanishes identically. Another
answer reruns Module 11 only.
The `su3-module10-query-selection-required` result means specifically that
Module 9 contains no nonzero channel in the declared source domain. There is
then no experimental target to bind; this is not an additional selection gate
for ordinary Module 10 results or their selected values. When the run's mode is in
the experimental database with no measurement, Module 11 is skipped entirely (no PDG
search, packets or questions) and the run report states "No experimental measurement".

Main receives these entry events and answers each packet with
`_formal_runtime_support._submit_module11(packet_path, value=json.loads(Path(answer_json).read_text()))`,
writing the answer file with its file tool:

| Event | Main's action | Submitted value |
|---|---|---|
| `module11_pdg_review_required` | Read the listed review pages (`documents[*].pages_path`) and copy each requested value as printed, with its page and equation/table label. | `{"values": [{parameter_id, value, error_plus, error_minus, page, location}]}` |
| `module11_inputs_required` | After Module 10, ask the user each question below as its own question, in the packet's `question_order` (several may be asked together, up to four per AskUserQuestion call on Claude Code; none merged or skipped), including one question for each Module 10 unit still marked *User decision required*: which candidate the map uses. Submit once, after the last answer. | `{"amplitude_scope", "su3_breaking", "parameter_type", "parameter_overrides", "experimental_selections"?}` (+ custom fields) |
| `module11_observable_definitions_required` | After the answer, write the [observable definitions](#observable-definitions) for every listed observable. | `{"symbols": [equation], "observables": [{observable_id, equation_tex}]}` |
| `module11_input_invalid` | Correct the named field and resubmit on the same packet. | — |

Module 11 asks these four, then each experimental selection, as separate questions after Module 10;
never merge two into one question or option, or skip one. A run input's `theory_choices` is offered as the
recommended option of its question, still asked:

1. **Amplitude consideration**, in this order for charm:
   (1) T contributions with $\lambda_b=0$ (`tree_level_lambda_b_zero`);
   (2) T contributions with full CKM (`tree_level`);
   (3) all built tree and loop contributions (`tree_and_loops`);
   (4) contributions specified by the user (`custom`). Bottom exposes (2), (3), (4).
   For `custom`, show the built operator sources and topology classes. Submit
   the user's `operator_sources`, `topology_classes` and/or `ckm_approximation`;
   omitted source/topology fields mean all built contributions. Never choose it
   from the parent's heavy flavor. The listed sources are the built color-definite
   $O_\pm^{(n)}$ contributions. A request in a different literal-operator basis must
   first be translated with its Wilson combinations; do not silently equate a
   literal $Q_i$ with one $O_\pm$ or promise contributions absent upstream.
2. **SU(3) breaking:** do not consider, or consider first order (`none`, `first_order`).
3. **SU(3) parameters:** complex (`complex`; relative strong phases, $2N-1$ real fit
   parameters after the global phase) or real (`real`; no relative strong phases, $N$
   real parameters, overall sign unobservable). CKM phases stay complex either way.
4. **Numerical inputs:** the PDG defaults for every listed parameter, or "Enter my own value"
   for named parameters (value ± uncertainty with unit, typed in the answer box).
   `parameter_overrides` maps a listed `parameter_id` to `{value, unit, error_plus?, error_minus?, source?}`
   (`source`: the chosen literature option's source, shown as the input's source);
   an empty mapping keeps every PDG default. A parameter whose PDG default is null must be supplied.

Relay each packet in one line; the reasoning lives in the submitted files.

For every mode, an experimental-choice question must explain each candidate's paper,
exact original location, sample or combination, measured or derived role, and its
source-established relation to the other candidates. Use the packet's `source_context`
and saved evidence; read only a relevant original passage if a necessary distinction
is missing. Explain why selection remains open and give a source-based recommendation
when justified. Distinguish a numerical conflict from separate samples, a sample and
its combined result, or alternative forms of one measurement. A combined result and
its constituent samples are not independent fit inputs. Bare numbers and option IDs
are insufficient; equal errors alone establish no measurement relation. This changes
the information supplied for the decision, not the selection policy or database values.

## PDG search

One current-edition search, read from `https://pdgapi.lbl.gov/info`:

| Input | Needed for | Source |
|---|---|---|
| Listing IDs | every parent and physical daughter | the edition's `listings/contents_listings.html`, parsed by Module 10's directory parser |
| Mass $m$ | every parent and physical daughter of the nonzero channels | `/summaries/<id>`, property `<id>M<charge>` else `<id>M` |
| Mean life $\tau$ | every parent | property `<id>T<charge>` else `<id>T` |
| $\lvert\epsilon_K\rvert$, $\phi_\epsilon$ | modes with $K^0$ or $\bar K^0$ | $K_L^0$ listing S013: `S013EP`, `S013EPH` |
| $\sin\theta_{12},\sin\theta_{13},\sin\theta_{23},\delta$ | every mode | CKM review global fit, standard parametrization, read by main |
| $\theta_P$, $\theta_V$ | modes with $\eta_8/\eta_1$ or $\omega_8/V_1$ | quark-model review, singlet–octet table ($\theta_{\rm quad}$, $\theta_{\rm lin}$), read by main |
| $\theta_S$ ($q\bar q$), $\phi_S$ ($[qq][\bar q\bar q]$) | modes with the light scalar isoscalars | no PDG value: each is its own question with its `literature_options` and "Enter my own value" |
| $U^{(q)}_{f_0(m),n},U^{(q)}_{f_0(m),3}$; $U^{(t)}_{\ldots}$ | modes with $f_0(1370),f_0(1500),f_0(1710)$ | no PDG value: the quark parts of a quark–glueball mixing matrix; the $q\bar q$ rows offer Cheng–Chua–Liu Model II and Lee–Weingarten, the tetraquark rows only the own value |

Listing labels match registry components after removing $J^P$ suffixes and
expanding charge pairs (`pi+−`, `D+ −`); an antiparticle takes its particle's
listing (CPT); a family listing such as $\Sigma(1385)$ keys each charge state;
a mass eigenstate listed without a mass ($K_S^0$, $K_L^0$) takes its basis
listing ($K^0$). Values with `OUR FIT` are preferred, otherwise the first entry.
The PDG defaults for the angles are $\theta_P=\theta_{\rm quad}(0^{-+})$ and
$\theta_V=\theta_{\rm lin}(1^{--})$, as the quark-model review quotes them; the
packet shows the model, singlet–octet convention and other estimate. The report's
numerical-input table lists every value obtained for a quantity (the PDG default,
the other PDG estimate, a user override) in its own row with its source, and marks
with $\star$ the value used in the calculation; a quantity with one value has no mark.
A parent without a mean life, neither from PDG nor from the user (it decays strongly
or electromagnetically, e.g. $\Sigma_c$, $\Xi_c'$), does not block the run: its weak decays
have no usable branching fraction, so its mean-life and mass rows leave the numerical
inputs, values on its channels stay unbound in the numerical map
(`values_without_parent_lifetime`), and its symbolic flavor tables remain. A note after
the numerical-input table names these parents and says the skill does not recommend
them as parent particles of weak decays. Any other missing input still requires a user value.
A review value's source is only "PDG <edition> review, p. <page>", linked to the review;
its location stays in the map. A value more than ten standard errors from zero is shown by its
central value alone (at the precision of its error); a value without errors keeps its printed digits.
These are PDG-quoted model estimates, not unique PDG best-fit measurements.
Fetches use the run's system-HTTPS transport. Module 11 retries interrupted
transfers, timeouts, temporary service/rate-limit responses and empty responses
until access succeeds, with increasing delays up to 60 seconds and immediate
user cancellation. It sets no retry-count limit. A review PDF that ends before its
`%%EOF` trailer, or a JSON response that is not complete JSON, is an interrupted transfer and is retried like the others; a complete
PDF that does not convert is an unrecognized format. A completed error response
requiring a different source/access route, or a successfully fetched but
unrecognized format, is corrected by main before continuing; it is not treated
as a missing physical input or retried indefinitely at an incorrect URL.

## Theory choices

These are Module 11's answers; each option is an exact projection of the sealed
superset. Its independent basis is the exact rank of the superset amplitude matrix
restricted to its source columns (with the CKM projection applied to the sealed
monomials); the superset proof of IRA = TDA covers it, so nothing is proved again.

After the answers, the report shows every option (charm: 3 non-custom
contributions × 2 breaking choices, plus the user's custom option) on the same build
and data. The report table has contributions, breaking, topological diagrams by class,
independent complex parameters and real fit parameters, nonzero channels, usable
values and degrees of freedom (usable values minus real parameters); one sentence
before the table defines a usable value (a preferred point value whose every operand
is nonzero in the option and whose observable does not vanish there, weak phases neglected). `module11_option_comparison.json` additionally keeps the
operator-source count, the split of usable values into absolute BF, ratios and angular
values, limits, and measured channels the option predicts to vanish; the report omits these. The chosen
option is marked; its tables and map follow.

- `tree_level` keeps only the post-KPW image of loop-free $T$ topologies from
  $O_\pm^{(1)}$ (Q1–Q2). Exclude $P$, self-energy and other topology classes,
  including internal contractions of Q1–Q2. Selecting Q1–Q2 alone is insufficient.
- `tree_level_lambda_b_zero` additionally projects the complete charm
  Hamiltonian onto $\lambda_b=0$: write $\lambda_s=\lambda_{sd}-\lambda_b/2$,
  $\lambda_d=-\lambda_{sd}-\lambda_b/2$, then drop $\lambda_b$, keeping
  $\lambda_{sd}=(\lambda_s-\lambda_d)/2$ from the numerical inputs. CF/DCS
  monomials are unchanged. This applies to all irreps, including the 15;
  current-current triplets vanish as a consequence, not by an irrep-name veto.
- `tree_and_loops` keeps every built Q1–Q10 source. This is an operator inventory,
  not a calculation to all perturbative loop orders. In particular, Q1–Q2 still
  contain their long-distance penguin contractions.
- `custom` keeps exactly the user-specified source/topology domain and CKM projection.
- `none` drops every `breaking_order: 1` sector; `first_order` keeps them.
  Physical masses remain in either choice. With first order, truncate the
  amplitude as $A=A^{(0)}+A^{(1)}$ and use its full square, including
  $|A^{(1)}|^2$; do not describe observables as strictly linear in the spurion.

## Parameters and waves

Module 7 finishes the independent physical parameter basis immediately after
KPW, using the fixed wave projection and the actual Hamiltonian components.
IRA and TDA are contracted and reduced separately and must give the same space.
Its sealed exact map is $a_{\rm physical}=R\hat a_{\rm source}$, with each source
Wilson factor absorbed into $\hat a_{\sigma r}=C_\sigma(\mu)a_{\sigma r}$.
Module 11 reads this already selected map and numbers only the independent
combinations $a_1,a_2,\ldots$. It performs no new rank reduction. Do not retain
redundant source-separated coefficients as fitting parameters. Their exact
source relations remain internal derivation data. Each parameter records its
source-basis combination, representative tensor, wave and mass dimension.
Independent source-wave pairs need not form a rectangular flavor-by-wave list.
Parameters are complex; the global phase is unobservable. The fitting stage
still resolves ambiguities due to the available observables and phase convention.

The post-KPW basis carries its exact TDA origin through Module 9. Module 7
orders tree TDA columns first before choosing pivots and constructs each $K_r$
as exactly its selected TDA column. Consequently the tree-prefix pivots span
the complete tree-only subspace. Module 7 seals the superset quotient and its exact
amplitude matrix with these stored topology classes; Module 11 takes each option's
quotient from them. This removes no whole SU(3) irrep merely
because it is called a triplet. Visual merging preserves all algebraic orientations.

An SU(3) triplet is not a penguin-topology label. Distinguish operator family,
Hamiltonian irrep and Wick topology before combining parameters. Current-current
sources can have triplet traces as well as penguin sources; even the labels
`3_A` and `3_S` also occur for LL penguin operators. Tree-only means retain the
current-current T contributions, including their nonzero triplet projections,
and exclude P/self-energy contributions before taking the quotient. A CKM
monomial proportional to a heavy-flavor unitarity remainder does not by itself
make a term a loop contribution. `retained_contributions` records these three
classifications explicitly from the constructed source data.

The numerical coefficients multiply the invariant amplitude kernels directly;
the common weak normalization (including $G_F/\sqrt2$) is absorbed as well.
Do not multiply it into the rate a second time. Each parameter records its mass
dimension $3-n-\sum_r\ell_r$ in GeV units. Comparing to covariant or literature
coefficients requires their normalization and momentum-dependent basis conversion.

Waves: Module 11 keeps Module 8's fixed finite waves: complete two-body LS waves, and for every
multibody mode the `inner_jacobi_s_wave` basis (identical particles, then the other
mesons, in mutual relative S-wave; only the coupling with the last daughter carries
$L$). The report states this rule. Each physical wave is its constant reduced amplitude
times the centrifugal barrier, with no form factor or line shape. Waves sharing $L$ are
labelled ${}^{2S+1}L$. Waves whose exchange phases differ have different flavor
structures, and the tables give one row set per class. For non-diagonal exchanges,
every target wave has its own rows, with the contributing source-wave superscripts
kept on the parameters. The finite multibody waves and constant reduced amplitudes
are the chosen dynamical approximation, not a complete multibody expansion.
For four or more final-state particles Module 11 binds only absolute and relative
branching fractions, with the rate Gram alone, and the same statement adds the
[four-body scope](module8-spin-kinematics.md#four-body-scope).
State once in the report that this same effective model approximates every
selected experimental scope, including inclusive, nonresonant and specified
resonance exclusions. Do not add a warning to each row or reinterpret the
Module 10 selection. Keep its original numerator/denominator definitions internally.

## Physical amplitudes

For a Module 10 target $T$ and kept wave $w$,

$$
\mathcal A_T^{(w)}=\sum_{(c,t)}\overline{u_{c,t}(\theta)}\;
\sum_{v,r}\mathcal E_{ct,wv}\,\epsilon_t T_{vr}(t)
\sum_{\text{terms}}\mathcal C\,\lambda_{\rm CKM}\,\hat a^{r},
$$

over the binding's projection assignments $(c,t)$: $u_{c,t}$ is the registry
outgoing-state coefficient, $\epsilon_t$ the projection term's statistics sign
and $T_{wv}(t)$ is Module 9's complete, exactly composed coefficient-action
matrix. It satisfies $K_v(t\cdot x)=\sum_wK_w(x)T_{wv}(t)$ and includes the
spin/coordinate pullback; do not apply helicity exchange again. Its nonzero
entries preserve the retained barrier powers. The CKM matrix is the PDG standard
parametrization of $(\sin\theta_{12},\sin\theta_{13},\sin\theta_{23},\delta)$,
which is exactly unitary. Mixing follows the registry transforms,
$\eta=\cos\theta_P\,\eta_8-\sin\theta_P\,\eta_1$,
$\omega=\sin\theta_V\,\omega_8+\cos\theta_V\,V_1$ and
$K_S^0=p_KK^0+q_K\bar K^0$, $K_L^0=p_KK^0-q_K\bar K^0$, with

$$
p_K=\frac{1+\epsilon_K}{\sqrt{2(1+|\epsilon_K|^2)}},\qquad
q_K=-\frac{1-\epsilon_K}{\sqrt{2(1+|\epsilon_K|^2)}},
$$

because the meson matrix gives $CP\,|K^0\rangle=-|\bar K^0\rangle$. Outgoing kaons take the
production weights $1/(2p_K)$ and $\pm1/(2q_K)$ of the inverse matrix (see Module 10); the other
transforms take conjugated ket coefficients. Users may override any input.

$\mathcal E_{ct}$ is Module 10's canonical external-state transport, evaluated
from the same exact action matrices. It converts the source component orbit to
the target's physical slot frame, including source-orbit normalization and any
new physical-identical spin projection. An unchanged canonical state uses the
identity. Mixing can change identical-particle multiplicities, so multiplying
the old scalar mixing coefficients alone is insufficient. Masses are assigned
in `physical_slot_component_ids`, after this conversion. Combine equal signed
mixing monomials exactly before numerical CKM/mixing substitution.

This common procedure covers all registered transforms: $K^0,\bar K^0$ to
$K_S,K_L$, $\eta_8,\eta_1$ to $\eta,\eta'$, and $\omega_8,V_1$ to
$\omega,\phi$, including simultaneous transforms in different meson slots.
Identical physical pairs use their full Bose spin projection; distinguishable
mixed pairs keep their permitted symmetric and antisymmetric spin sectors.
There is no kaon-only multiplicity rule.

## Observables

Each target's rate is $\Gamma_T=\mathcal A_T^\dagger G_T\mathcal A_T$ over the
kept waves, with

$$
G_{T,ww'}=\frac{1}{2M S_{\rm id}}\int d\Phi_n\,B_wB_{w'}\,
\operatorname{Tr}\!\left[O\,K_{w'}\rho K_w^\dagger\right],
$$

$O=\mathbb 1$ for the rate. The kernels $K_w$ are Module 8's exact ASTs,
evaluated numerically (Condon–Shortley Clebsch–Gordan coefficients, active
$ZYZ$ Wigner $D$, standard $Y_{\ell m}$). An unpolarized parent makes the
integrand orientation independent, so it is evaluated at zero orientation
and zero spin-frame angles. For two bodies

$$
\Gamma=\frac{q}{8\pi M^2S_{\rm id}}\operatorname{Tr}[\rho\mathcal M\mathcal M^\dagger]_{\Omega=0},
$$

and for $n\ge3$ bodies, with cluster masses $s_k$ of the first $k$ coupled daughters
($s_1=m_1^2$, $s_n=M^2$) and $q_k$ the momentum of cluster $k$'s two-body split,

$$
d\Phi_n=\prod_{k=2}^{n-1}\frac{ds_k}{2\pi}\;\prod_{k=2}^{n}\frac{q_k}{16\pi^2\sqrt{s_k}}\;
d\Omega_2\cdots d\Omega_n .
$$

Inner links are S-wave, so the kernels depend only on the last Jacobi direction. It is
swept through the $xz$ plane by a Gauss–Legendre sum in $\cos\theta$, and the other
solid angles give $(4\pi)^{n-1}/2$. The nested $s_k$ integrals use the Källén limits,
one radial integral per target. $\mathcal B=\tau\Gamma/\hbar$ uses $\hbar$ from the exact SI
definitions of $h$ and $e$. A relative branching fraction is the ratio of its
two bound targets; derived absolute values are absolute branching fractions.
A closed channel ($M\le\sum m$) has zero Gram matrices.

Decay asymmetries are inherited, not defined here. Module 10 carries each angular
value with main's sealed Module 8 definition (`apply_module8_observable_definition`),
already in that definition's convention and checked against the original sources at
Module 8. Its `response_functional` names the response of Module 8's construction
it equals, $\text{definition}=f\times\text{response}$ with $f=\pm1$, and Module 11
evaluates exactly that. Every response is a ratio of integrated bilinears
$\int d\Phi\,\mathrm{Tr}[O_D\,\mathcal M\rho_P\mathcal M^\dagger]$, with $O_D$ acting
on the observed spin-½ daughter in its canonical frame and $\hat n$ its direction:

- `longitudinal_polarization`: $\langle\boldsymbol\sigma\cdot\hat n\rangle$ for the
  unpolarized parent.
- `normal_polarization`, `in_plane_polarization`: for a parent fully polarized along
  $\hat P\perp\hat n$, $\langle\boldsymbol\sigma\cdot(\hat P\times\hat n)\rangle$ and
  $\langle\boldsymbol\sigma\cdot\hat P\rangle$, normalized by that polarized rate.
- `transverse_polarization_angle`: $\operatorname{atan2}$ of the normal and in-plane
  polarizations.

A named polarization response uses the known direction of a two-body daughter or
the last coupled multibody daughter. Transverse responses require a spin-½ parent;
they are also valid in a generalized spin system without imposing Lee–Yang identities.
Other definitions use `functional: expression`: a real arithmetic AST whose leaves
are integrated bilinears in `physical_waves` or `spin_amplitude`. The latter uses
the declared parent-projection and helicity-row indices in the co-rotating body
frame. Sparse weights may depend on declared masses, Jacobi momenta and internal
coordinates. Real/imaginary parts, ratios, square roots, phases and wrapping are
evaluated after integration. Module 8 supplies this executable expression for every
admitted definition; `none` is not a numerical mapping.

The compiler folds fixed rotations and CG coefficients once. Pure angular matrices
and radial moments are shared; angular-dependent kinematic weights retain joint
integration. Only selected numerators and required ratio denominators receive
numerical integrals. Every channel still appears in the amplitude tables.

Statistics use the unnormalized complete slot sum and exactly one physical divisor
$S_{\rm id}=\prod_g n_g!$. For two identical scalar particles with equal exchanged
terms, the amplitude is $2A$ and the rate has $1/2!$. The general matrix action,
with fermion signs where applicable, extends this rule to all multiplicities and
spin couplings. No extra amplitude factor is inserted after that sum.

## Observable definitions

The report states what every Module 10 observable means in this calculation. Main writes it,
at `module11_observable_definitions_required`, as its own analysis of the current Module 8
construction and definitions; no formula is precomputed for it. The listed observables are the
decay width (whenever the Module 10 result holds branching fractions, which are not defined
separately) and each Module 8 angular definition in the Module 10 result. Write each as one
equation chain on one line, symbol = definition = representation, in natural units
($\hbar=c=1$), with the representation in the partial-wave symbols of the flavor tables
(integrals over phase space are allowed). Every other symbol must either be defined by a short
equation in `symbols` or have its value in the Numerical inputs table; define only what the chains
need and the reader cannot find in the inputs or the flavor tables, and do not restate inputs.
Write mathematics only, without `$` delimiters. A particle multiplet is written only with its symbol in the
packet's `particle_symbols` (Module 0's normalized particle LaTeX, the symbols of the report title, for
example $m_{\mathbf B_c}$, $m_{\mathbf B_D}$); $\mathcal B$ is the branching fraction and never a particle,
and the two are never mixed. The validator checks only that each listed
observable is answered once with these fields. The block opens the experimental section, before its table.

## Observable map and evaluator

`module11_observable_map.json` (`su3-module11-observable-map`) contains the
choices, every numerical input with its source, the parameter list, the
targets (sparse flavor vectors per wave, Gram matrices, mean life, barriers)
and one entry per bound value: unit, status (`selected`, `limit`,
`user_selected`), measurement and source IDs, observable family/form/component,
the Module 10 `exact_value` and its theory expression. Limits from
`only_limits_or_ranges` units keep their relation. Its `predictions` block binds, for every
physical channel of the mode, the absolute branching fraction and each sealed Module 8 definition
that is not an angle of others and does not vanish in every channel of the chosen option, for Module 12's
predicted values; a cell where a kept definition vanishes is the exact zero `vanishes`.
Its `branching_bound` block gives, per parent with a mean life, the PDG part of the loose estimate
$\mathcal B(\text{parent}\to\text{this mode})+\mathcal B(\text{parent}\to\text{PDG decays outside it})\le1$
(`module11_pdg.branching_bound`): the sum of the parent's measured two-body decays into stable particles and its
semileptonic decays (one entry per final state, neutral kaons as one state, no limits), the mode's own channels left
out. No resonant or multibody channel ends in fewer than three hadrons, so no overlap test is needed. It reads the
parent summary already fetched for the mean life: no new request.
`module11_theory_map.CompiledObservableMap(map)(x)` returns every theory value
for one complex parameter vector $x$ in map order; it computes each target amplitude
and requested bilinear once, followed by the sealed scalar response arithmetic.

## Amplitude tables

One table per parent: rows are the Module 9 nonzero channels and the sealed
census's in-source-domain theory-zero channels,
grouped by CKM class (charm: Cabibbo-favored, singly and doubly suppressed;
otherwise the Wolfenstein order), each with its exact flavor amplitude
$\sum_\lambda\lambda_{\rm CKM}\sum_i\mathcal C_i a_i$. Coefficients are exact
radicals, and every CKM monomial is kept rather than using
$V_{cs}V_{us}\simeq-V_{cd}V_{ud}$. A channel that vanishes in the chosen scope
shows 0. The physical final states are compact coherent combinations of these
canonical source amplitudes (with $\cos\theta_P$, $1/(2p_K)$, … and explicit source-wave
labels when spin waves mix); the report shows one example channel for each mixed physical
state ($K_S^0$, $K_L^0$, $\eta$, $\eta'$, $\omega$, $\phi$ as they occur) and keeps every
combination in `module11_amplitude_tables.json`, together with every physical channel's flavor
amplitude without its CKM factor (`target_amplitudes`, read by Module 12's measured-and-fitted
table). The amplitude table has Channel, CKM and
Flavor amplitude columns; omit the Class column. Internal CKM grouping may still determine
row order.

The run has one report, `report/run_report.tex`, compiled to `report/run_report.pdf` after the last module (one compile per layout draft):
Module 10's experimental section first, opened by main's observable definitions, then the chosen option's topological diagrams
(every graph-atlas panel with a nonzero post-KPW orientation in a sector the option keeps,
drawn by the Module 4 renderer, whether or not it supplies an independent basis column), the option's
effective Hamiltonian, the flavor amplitude tables, the SU(3)-parameter sentence, the physical-state examples, the option
comparison and the numerical inputs with sources, and finally the shared bibliography.
Every word is typeset by LaTeX: identifiers become words or mathematics (for example
$\lambda_b=0$, $O_+^{(1)}$, current--current). The report is one A4 portrait document laid out by
main after the last module ([report layout](integrated-pipeline.md#report-layout)); wide tables wrap within the line width. The machine amplitude tables hold every
physical-state combination.

A nonzero diagram outside the independent basis is drawn and named, never omitted. The report writes
no null-space relation; it states for each SU(3)-limit sector that gives parameters the number of
nonzero diagrams and their rank (for example "$O_-^{(1)}$ $H(\bar6)$: 5 nonzero diagrams, rank 4"),
that one parameter is used per unit of rank, and which drawn diagram therefore has no parameter of its
own. The rank is taken in the sealed physical parameter space, after the joint flavor--wave exchange
projection, so it equals the sector's count in the SU(3)-parameter sentence. A drawn diagram fixes
which hadron each quark line ends in, not which flavor index of the baryon it fills; when its quark lines
can be assigned to the baryon's indices in several independent ways, the diagram gives that many
parameters, and the report names those diagrams. The calculation is unchanged: parameters, amplitudes and the map use the independent basis only.
The option comparison counts the same nonzero diagrams.

The effective Hamiltonian follows the diagrams and precedes the flavor tables, for every mode. It is
written in the IRA with its own coefficients, one $b_n$ per independent parameter of the chosen option
($N$ in all, the same number as the $a_i$): $\mathcal H_{\rm eff}^{(w)}=\sum_n b_n^{w}\,\mathcal I_n$. It is
built on the superset: Module 7 seals every superset column $K_r$ as an exact combination of IRA invariants
(equal to its TDA column, since IRA $=$ TDA) and Module 9 carries them as `reduced_coefficient_contractions`.
Module 11 takes the option's columns, writes the trace triplets kept in the $H^{jk}_i$ shape with their
vectors $H(\mathbf 3)^k$ (the Module 1 reconstruction), and row-reduces the columns over the displayed
invariants: each $\mathcal I_n$ has one leading invariant, so it is a single invariant wherever KPW allows
one and otherwise the fixed combination KPW keeps. The same exact reduction gives the flavor-table
parameters, $a_i=\sum_nR_{ni}b_n$, which the report lists after the block; expanding $\mathcal H_{\rm eff}$ and
substituting them gives the flavor tables. One sentence then concludes that these relations map the $b_n$
exactly and invertibly onto the topological-diagram parameters $a_i$, with equal numbers on both sides, so the
IRA and TDA descriptions are equivalent. It is written in the particle-tensor conventions: each slot tensor
carries Module 0's normalized particle symbol, the one of the report title ($(\mathbf B_D^{\rm T})_{ijk}$,
$(\mathbf B_c)_n$), never its slot ID; outgoing fields
transposed; slots of one exchangeable group under their one physical label; the spurion as
$\mathcal S=\hat M$; and the Hamiltonian as the irreducible part of the parameter's own source sector
($H(\mathbf{15})^{jk}_i$, $\widehat H(\overline{\mathbf6})^{jk}_i=\varepsilon^{jk\ell}H(\overline{\mathbf6})_{i\ell}$,
$H(\mathbf 3)^i$, as in the Module 1 projectors), whose components carry the option's CKM factors. The block
is written once for the lowest wave $w_0$ of each wave class of the flavor tables (waves with equal exchange
phases and parameter support); the other waves of the class follow by $b_n^{w_0}\to b_n^{w}$, with the same
relations for every wave of the class, each $\mathcal H^{(w)}$ multiplying its wave's spin--orbital kernel.
Spinless identical particles in mutual S-wave, and every two-body mode, give one class; identical spinful
mesons split by the exchange phase $(-1)^{S_{12}}$ of their S-wave pair; a non-diagonal exchange recoupling
makes each source wave its own class. The statistics divisor belongs to the rate, never to
$\mathcal H_{\rm eff}$. `module11_amplitude_tables.json` keeps the invariants, coefficients and relations.

The SU(3)-parameter section is one sentence, not a table. It names each Hamiltonian sector
($H(\mathbf 3)$, $H(\bar6)$, $H(15)$ and, at first order, $H(\cdot\otimes\mathcal S)$; every
triplet is one $H(\mathbf 3)$) with the number of parameters it gives on its own (the rank of its
columns alone in the option), then the option's total rank, which is the number of flavor parameters
$a_1,\dots$ the tables and the map use, for example "$H(\bar6)$ gives 4, $H(15)$ gives 1,
$H(\bar6\otimes\mathcal S)$ gives 15 and $H(15\otimes\mathcal S)$ gives 5, while the total rank is 23".
Sectors may overlap, so the counts can add up to more than the rank; the report does not explain the
overlap and never attributes one sector's parameter to another sector.

## Continuation and outputs

Tables and numerical mapping share one parameter catalogue, sealed Module 8
wave kernels and complete Module 9 permutation-word catalogue. No channel-wave
materialization is needed just to recover those already constructed objects.

Main owns corrections to Module 11 rules, interfaces, implementation and runtime
configuration. Locate and fix the cause, then continue the affected calculation;
do not deliver an unsupported subset, an empty substitute map, or an unresolved
status as completion. Ask the user only for a genuinely undecided physical choice.
Existing exception types are internal diagnostics, not extra user approval gates.

The delivered map records `coverage`, `mapping_status` and `fit_ready` for the
complete selected-value binding. Each input is validated once at submission.
Runtime files stay in the run's `module11/` and `module11_main/` folders;
nothing is retained in the skill.
