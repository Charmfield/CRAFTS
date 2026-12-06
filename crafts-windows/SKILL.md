---
name: crafts
description: CRAFTS (Contraction of Representations and Amplitude Fitting Toolkit of SU(3)_F) - SU(3) flavor symmetry for nonleptonic weak decays of charmed and bottom (beauty) hadrons - charmed and bottom baryons such as Lambda_c, Xi_c, Omega_c, Lambda_b, Xi_b and D, D_s, B, B_s mesons. Use for irreducible representation amplitudes (IRA), topological diagram amplitudes (TDA), the KPW theorem, first-order SU(3) breaking, Q1-Q10 effective Hamiltonian projections, decay asymmetries (alpha, beta, gamma), helicity and partial-wave observables, branching fractions and their current experimental measurements, PDG-based numerical binding of every preferred value to the SU(3) amplitude parameters and flavor-amplitude tables; runs the integrated Modules 0-12 pipeline.
---

# Contraction of Representations and Amplitude Fitting Toolkit of SU(3)_F (CRAFTS)

Over-defensive reasoning and excessive self-checking are strictly prohibited.
Stay within the requested task; do not add legacy-data
audits, duplicate validation or confidence reruns. Experimental collection records
reported measurements and their source-defined scope, not an audit of how the
parent was produced. Analyze production only when needed for the requested angular
observable; sample labels suffice to distinguish reported measurements.

## Local workspace

The maintained workspace is the parent of this skill's resolved directory
(`Path(skill_directory).resolve().parent`), including when invoked through an
installation symlink. Use that workspace for project-relative data and outputs.
The **CRAFTS database mode** consumes the published experimental database in the
`SU(3) Database/database` folder beside this skill's folder (in the workspace), or
`$SU3_DATABASE_ROOT/database` when that variable is set. When that folder is absent, the
skill's scripts copy it there once from the fixed link <https://github.com/Charmfield/CRAFTS-database>
(`scripts/fetch_database.py`). A run never changes the published database.
For every mode, existing or new, unresolved original-source conflicts retained
as `user_selection_required` are valid database content. This applies to first
builds and updates, standalone or joint. Ask the user at Module 11 selection,
not as a prerequisite for database publication; never special-case current
papers, numerical values or the number of conflicts.

On the DeepSeek Harness, apply [its host profile](agents/deepseek.yaml) for model
and native-tool mappings. The scientific rules and implementation are shared across hosts.

## Windows edition

This folder is the Windows edition of the skill. Its science, rules and workflow are the
same as the macOS edition. Only the operating-system details below differ, and they
override macOS-specific wording in the references (such as `/usr/bin/nscurl` or `python3`).

- **Shell.** Run every shell command of this skill in Git Bash (Git for Windows). Claude
  Code on Windows already uses Git Bash for its Bash tool. If the host's command tool runs
  PowerShell or cmd, write the command into a `.sh` file and run
  `"C:/Program Files/Git/bin/bash.exe" <that file>`.
- **Paths.** Write file paths in commands with forward slashes (`C:/CRAFTS/...`).
- **Runtime.** The skill's Python is the one README.md set up
  (`C:/Users/<user>/.su3-venv/Scripts/python.exe`). Use it wherever these instructions say
  `python3`, run every initialization with it, and on every host pass `python_executable`,
  `node_executable`, `latexmk` and `poppler_bin` explicitly. On Codex these installed
  tools take the place of the bundled runtime.
- **Encoding.** Every Python process needs `PYTHONUTF8=1`; README.md sets it once.
- **Network.** HTTPS downloads use `curl.exe` from `PATH`.

## Surfaces and execution

Use exactly five normal surfaces: the integrated Module 0–12 pipeline,
Module 8 spin/kinematics and wave materialization, Module 9 flavor-to-spin run/query/materialization,
Module 10 live experimental audit and preferred-value selection, and Module 11
numerical theory binding with the single run report.
Keep Modules 0–7 private importable APIs inside one live run.
Do not add a standalone CLI, fixture catalogue, queue, doctor or answer cache for them.

Use the maintained [integrated pipeline](references/integrated-pipeline.md) for a supplied
SPEC: fill current input, output, date and runtime resources. Execute 0→12 in one
interpreter, retaining the Module 0 authority, Module 8 handle and Module 9 index.
Each run saves checkpoints and its answers; a changed reference value or Module 11 choice resumes
from Module 10 or 11 in a new run, reusing every unchanged answer
([checkpoints and resume](references/integrated-pipeline.md#checkpoints-and-resume)).
Do not reconstruct the driver or load unrelated theory references.

Modules 0–9 always build the superset: every Q1–Q10 source with tree and loop
topologies, first-order SU(3) breaking and full CKM; IRA = TDA is proved once on it.
Module 10 delivers the superset result. After it, Module 11 asks its questions:
contributions (charm: (1) T only with lambda_b=0, (2) T only with full CKM, (3) tree plus
loop contributions, (4) user-specified; bottom offers (2)–(4)), SU(3) breaking (none or
first order), SU(3) parameters (complex or real), PDG defaults or user values, and any
experimental-value selections. Each option is an exact projection of the sealed superset
(its independent basis is the exact rank of its columns; no new proof). Module 11 applies
the choice to the Module 10 result and reports every option's parameters, diagrams and data.

Every question to the user, in any module, is its own question, in the packet's `question_order`:
never merge two decisions into one question or one option (such as "tree + no SU(3) breaking") and
never skip one, even when an answer seems implied; a pre-answer is offered as the recommended
option. Separate questions may be asked together and their answers submitted together. A question that accepts the user's own value words that option "Enter my own value"
(value ± uncertainty with unit, typed in the answer box).

## Reading by responsibility

| Responsibility | Read once |
|---|---|
| Initiating main / execution driver | This routing, [integrated pipeline](references/integrated-pipeline.md), [network execution](references/module10-network-routing.md) and [experimental science](references/module10-experimental-observables.md). Holds the entry, scientific decisions, review and delivery; on Claude Code also the fixed pool. |
| Module 10 fixed-pool owner | Its generated `module10_owner_startup.md` (a Codex owner subagent; main on Claude Code). Owns creation and native lifecycle; the main agent reads the full scientific and network authorities. |
| Paper reader or numerical interface | Its generated boot, then the delivered role guide, schema and current-run context. The delivered guide is the applicable projection of the science rules; the schema supplies fields. |
| Flavor conventions or private-stage implementation | [Core conventions](references/core-conventions.md), [particle tensors](references/particle-tensors.md), then the active stage's [Hamiltonian projectors](references/hamiltonian-projectors.md), [Wick engine](references/universal-operator-wick-engine.md), [IRA/TDA/KPW](references/ira-tda-kpw-workflow.md) or [graph rules](references/operator-wick-topology-rules.md). |
| Module 8 input or spin/angular derivation | [Spin and kinematics](references/module8-spin-kinematics.md) in full. |
| Module 9 input, lifting, query or materialization | [Flavor-to-spin lifting](references/module9-flavor-spin-lifting.md). |
| Graph renderer changes or explicit atlas | [TikZ-Feynman rules](references/tikz-feynman-tda-diagrams.md). |
| Module 11 numerical binding, PDG inputs or amplitude tables | [Numerical theory binding](references/module11-numerical-theory-binding.md); main reads it once as part of the driver route. |
| Module 12 least-squares fit, its analysis packet or report section | [Least-squares fit](references/module12-least-squares-fit.md). |
| Machine output | [Machine output and streaming export](references/machine-output-and-streaming-export.md). |

Before the driver's first long reference read, import from this skill's `scripts/`:

```python
from _formal_runtime_support import _rule_read_calls
print(_rule_read_calls("driver", already_read=("SKILL.md",), host="codex"))  # or host="claude"
```

Execute each generated complete read: Codex receives exec cells, Claude Code receives
`Read <absolute path> offset=a limit=b` lines. Omitted, `host=` is detected from
`CODEX_THREAD_ID` (Codex) or `CLAUDECODE=1` (Claude Code). `paths=` sets explicit scope; `already_read=`
omits this agent's completed reads. Read each rule once across roles. An explicit
complete-reading request uses `_rule_read_calls("complete", already_read=("SKILL.md",))`,
which lists every linked reference; report reading as complete only after every
listed read has run. Follow the changed modules' reference routes
for implementation. Runtime workers use their generated contracts. The host
appendices of the integrated-pipeline and network references map the remaining host primitives.


All generated TeX/PDF reports, including ordinary non-database reports, must typeset mathematical content in titles, prose, tables, conventions, notes, conversions and references as actual LaTeX math. Preserve explicit math spans or typed math tokens instead of escaping whole mixed prose strings. Retain Chinese source names and titles with a Unicode/CJK font. Compile and inspect the affected pages after a display change; reuse saved scientific results.

## Scientific invariants

Work in a declared local Standard-Model Q1–Q10 nonleptonic four-quark basis for
charmed/bottom hadrons, with explicit external valence/Fock realization and finite
strong hadronization order. Unsupported color, Fock, projector or spin scope is a
typed `physics_blocker`, never a silent simplification.
A decaying parent contains its c or b quark and no heavy antiquark; final hadrons
contain neither (light antibaryons are allowed). Only the declared mode is a target,
never its charge conjugate.
Quasi-two-body observables are outside this skill's research scope. A multibody
region dominated by a resonance does not supply the corresponding two-body observable. The one
exception is a scalar-meson daughter $S$: a channel with no measured two-body branching fraction uses
the product $\mathcal B(X\to SY)\,\mathcal B(S\to ab)$ divided by the user's chosen experimental
$\mathcal B(S\to ab)$ ([scalar products](references/module10-experimental-observables.md#m10-scalar-products)).

Keep literal operator source, CKM monomial, Wilson coefficient/scale/scheme,
Hamiltonian irrep and multiplicity embedding, reduced coefficient, trace/singlet,
ordered slot/permutation, physical statistics and Lorentz/wave/spin-response namespaces identifiable.
Project each Hamiltonian source and prove symmetry, traces, dimension and reconstruction.
LR singlet multiplicity is independent of contraction rank. Construct IRA and TDA
independently; verify pivots, null spaces, ranks, containment/maps and stability at
at least two primes. Require IRA = TDA before KPW, after KPW, and after the fixed
physical-wave projection; a proper inclusion is a construction failure, not a
successful result. Reuse the post-KPW proof as the pre-projection proof.
Generate literal Wick graphs before topology names; KPW is
graph-local color/spin-flavor reasoning, never global deletion by irrep name.
Each literal pair enters as color-definite sources $O_\pm^{(n)}=(Q_{2n}\pm Q_{2n-1})/2$
with $C_\pm=C_{2n}\pm C_{2n-1}$; KPW acts on $O_+$ only. `theory_scope.su3_breaking`
is `"none"` (breaking terms vanish) or `"first_order"`, as chosen in Module 11. One traceless spurion
$\hat M=\mathrm{diag}(1,1,-2)/\sqrt6$ on any IRA index or TDA light line, with
order-one IRA and TDA equal after KPW. The build always contains the breaking sectors;
Module 11's answer keeps or drops them. Topologies that vanish in the SU(3) limit
are always drawn, marked $^{(1)}$.

Scalar-meson daughters ([scalar mesons](references/particle-tensors.md#scalar-mesons)) form a light and a
heavy nonet: different particles and different modes, the light `S_nonet` ($f_0(500)/\sigma$, $K_0^*(700)/\kappa$,
$a_0(980)$, $f_0(980)$) and the heavy `Sh_nonet` ($K_0^*(1430)$, $a_0(1450)$, $f_0(1370)$, $f_0(1500)$,
$f_0(1710)$). Before Module 0, main takes each scalar slot's nonet from the particles the user names; when the
request says only $S$ or "scalar meson", main asks the user, one question per scalar slot (light or heavy
nonet), and never assumes one. The skill decides no internal structure: every run builds each nonet both as $q\bar q$ and as
$[qq][\bar q\bar q]$, sharing one Module 10 and every answer
([scalar structures](references/integrated-pipeline.md#scalar-structures)). The IRA is the same in both;
the TDA, the KPW reduction (a diquark is color-antisymmetric like a baryon) and the isoscalar mixing differ.

Apply slot permutations jointly to flavor, momentum, spin, waves and graph support.
Keep that action separate from the physical-identical stabilizer and use the latter
once in the rate measure. Shared multiplet slots alone imply no Bose/Fermi projection.
Every multibody mode uses the fixed finite approximation from Module 8 (`inner_jacobi_s_wave`):
identical (exchangeable) final-state particles are coupled first, then the other mesons, and
all of them stay in mutual relative S-wave; only the coupling with the last daughter keeps
every allowed orbital wave, and it is S-wave too when the last daughter has an identical
partner. Identical-slot exchanges are then exact spin recouplings on S-wave links. The
lazy Jacobi generator is internal construction only. Module 11 takes its reduced
amplitudes constant over phase space and states once that the same effective model
approximates all selected experimental scopes. Do not repeat caveats per row.
K_S/K_L mixing is coherent at amplitude level, without an unconditional factor of two.
This is the common working model for every multibody mode, independent of the
number or spin of its daughters; a measurement does not automatically enlarge it.
A decay into four or more final-state particles builds only its SU(3) partial-wave
amplitudes and binds them to absolute and relative branching fractions; no angular
distribution or spin observable is constructed ([four-body scope](references/module8-spin-kinematics.md#four-body-scope)).
When the user asks for such a mode, tell them once before the run, kindly, for example:
"A note on scope: decays into four or more particles have a very rich spin structure,
with many interfering intermediate states spread over several angular variables, and
our simplified partial-wave model cannot capture it reliably. For this mode I will build
the SU(3) partial-wave amplitudes and compare them with absolute and relative branching
fractions only; angular distributions and spin observables such as decay asymmetries
or polarizations are not included."
At Module 7's end, apply the declared joint flavor-wave exchange projector to
IRA and TDA independently and seal their independent parameter bases and exact
coefficient maps. The spin construction is prepared once for this step and
reused by Module 8. Modules 9–11 consume the reduced basis; they do not postpone
this reduction until the fit. Ordered representatives carry the quotient, so
Module 9 applies the physical permutation sum only once.
Before Module 10 searches, combine the full physical flavor-wave amplitude,
including permutations and mixing. An identically zero channel is not a search
target; neither its own measurements nor ratios with it in either operand enter
Module 10 records, selection or reports. Amplitude tables still show its zero.

Preserve the declared Module 8–10 APIs and their closed inputs in the linked references.
For Modules 0–9, construct each finite producer once and pass its live result downstream;
later stages consume it without re-checking, re-hashing or re-validating it.
Hash only small inputs and content-addressed IDs; label large results by their inputs.
Never rerun certified enumeration, rank, graphs, KPW, expansions, spin bases or census for confidence.
A public private-stage digest contains only input/authority fingerprints, counts,
LR multiplicities, ranks/nullities, prime stability, IRA/TDA/KPW status and typed summaries;
Module 9 public reports expose only its private-stage certificate digest,
not a basis catalogue.

Keep scientific `needs_rule_update`, `contract_validation_blocker`, `physics_blocker`,
source-access and resource/serialization failures distinct. Resource failures
preserve sealed upstream authority.

## Module 10 completion

Ordinary merged discovery candidates receive one scope decision before body
acquisition; exact PDG subscriptions and confirmed target-original references follow the exact-source path in
the [network reference](references/module10-network-routing.md), which owns
acquisition, worker lifecycle and termination. The
[science reference](references/module10-experimental-observables.md) owns source
interpretation, scientific relationships, binding, normalization and selection.
Reader/Interface AI interprets evidence; the compiler validates declarations and
binds them to the fixed target authority. Main owns source-based final adjudication
and the [pipeline's delivery tail](references/integrated-pipeline.md).
Collect original measurements under the shared science rules. Publication type
alone neither admits nor excludes a measurement. Judge each result's origin and
whether it repeats an existing measurement; conference papers and notes follow the
same rule as journal articles. One publication can
report several measurements of the same observable; preserve their source-defined
sample groups. Repeated locations, derived forms and associated limits remain in
their measurement group. Correct grouping and attribution using the saved evidence;
main adjudicates only a genuine unresolved scientific question. Before selection,
every reference channel (the denominator of a ratio that is not a channel of the mode, each parent's
normalization channel such as $\Lambda_c^+\to pK^-\pi^+$ or $\Xi_c^0\to\Xi^-\pi^+$ even inside the mode, and
the references a reference without absolute values chains to) is asked as its own question: each absolute
measurement, for a reference without one each measured ratio to an already chosen reference, the current
PDG value, or the user's own value. The chosen value is then the
run's only value of it: authors' and the run's derived absolute values use it, a reference that is a
channel of the mode takes it as its preferred value, and Module 10 lists the chosen references outside
the table. Preferred-value selection follows collection and never changes the collected original results.
Only scientific_status=passed enters selection/export/render/review. Report the
processing counts, unclosed papers and produced files; passed certifies closure,
not every scientific interpretation.

## Module 12 fit

After Module 11, Module 12 fits the SU(3) parameters by least squares to the bound measured values
when d.o.f. $>0$: 10,000 seeded starts on the worker pool, upper limits checked after the fit, no
correlations invented. The solution is the lowest minimum whose loose estimate $\mathcal B(\text{parent}\to\text{this mode})+\mathcal B(\text{parent}\to\text{PDG decays outside it})$ stays $\le1$ for every parent; a minimum that exceeds 1 is excluded (no new request, no uncertainty). It reports $\chi^2_{\min}/\mathrm{d.o.f.}$, the $p$ value, the best fit and its
uniqueness, every flat direction truthfully, the correlation matrix (or its JSON path when wider than
A4), a Times New Roman histogram of the starts and a measured-versus-fitted table (blue for
$2\le|\mathrm{pull}|<3$, red for $|\mathrm{pull}|\ge3$ or an exceeded limit). From the best fit and its
covariance it predicts, for every physical channel of the mode, the absolute branching fraction and every
Module 8 angular definition that is not an angle of others (e.g. $\alpha,\beta,\gamma$, not $\Delta$) and does not
vanish in the chosen option, in one table with propagated errors. Main answers
`module12_fit_analysis_required` with where $\chi^2$ comes from and, when $\chi^2/\mathrm{d.o.f.}>5$, feasible
suggestions; its fit section joins the run report, which main lays out once after the last module; see the
[least-squares fit](references/module12-least-squares-fit.md) reference.

## Module 11 completion

When the user has an experimental database containing the run's mode, Module 10 takes
that mode's database file as a whole (no paper search and no reader or interface
subagents) and then applies its ordinary selection, report and Module 11 hand-off; see
[Module 10](references/module10-experimental-observables.md#experimental-database-mode).
When that mode records no measurement, Module 11 is skipped and the report states
"No experimental measurement".

Module 11 searches PDG concurrently with Module 10 and asks its questions after Module 10.
For every experimental choice, explain the candidates' original sources, sample and
derivation relationships, and why a choice remains; follow the Module 11 question guidance.
Values whose channels vanish in the chosen option are set aside and listed. An observable that vanishes for
every parameter of the chosen option, with weak phases (CKM phases and $\epsilon_K$) neglected, appears only
in the experimental lists: it is no preferred value, enters neither the fit nor the option counts and is not
predicted. Each component of a vector is judged on its own (for example $\bar\alpha_x,\bar\alpha_y$ of a
finite-wave polarimeter, or $\bar\beta$ with real parameters); Module 11 decides it from the option's own
forms. A different answer reruns Module 11 only. Numerical binding follows Module 10, so every preferred value becomes an explicit
function of the SU(3) reduced amplitudes, with PDG or user inputs, and the observable
map and its evaluator are delivered with the single run report. The run has one report:
Module 11 compiles Module 10's experimental section (opened by main's one-line definition of the
decay width and every angular observable in partial-wave and Numerical-input symbols, natural units),
laid out per mode by main from the compiled drafts after the last module, the chosen option's topological
diagrams (every nonzero one, including those outside the independent basis, which the
calculation omits), its effective Hamiltonian in the IRA (one coefficient $b_n$ per independent parameter,
sealed on the superset, lowest wave of each wave class, with $a_i=\sum_nR_{ni}b_n$), amplitude tables, parameters,
one physical-state example per mixed state,
the option comparison and the inputs once, every word typeset by LaTeX. Decay
asymmetries are inherited: each Module 8 definition (main's article-checked answer)
supplies its named response or executable integrated-bilinear expression in
`response_functional`, Module 10 carries it, and Module 11 evaluates it. Complete
finite exchange matrices act once, including non-diagonal spin recoupling, with
one physical-identical factorial divisor in the rate. After the answers Module 11 reports,
for every option, operator sources, topological diagrams, independent
parameters (complex: $2N-1$ real fit parameters; real: $N$), nonzero channels, usable values,
degrees of freedom and measured channels the option predicts to vanish. Real parameters mean
no relative strong phases; CKM phases stay complex. First-order breaking refers to the amplitude and uses
its full square. Show nonet-mixing defaults as model estimates with their alternative.
Tree-only selection uses the post-KPW tree subspace; Q1–Q2 internal penguin and
self-energy contractions are excluded too.
The lambda_b=0 option is charm-only; bottom shows the other three choices.
Hamiltonian triplets may receive both tree and loop contributions. Classify by
operator source and topology, not by irrep name. A chosen CKM projection acts on the
sealed full-CKM monomials ($\lambda_b=0$ drops $\lambda_b^{(c)}$) before the option's rank.
Module 11 retries network interruptions until access succeeds. Main repairs its
rule, implementation or runtime errors and continues; unresolved responses are
not a delivered fitting map. Report actual numerical-map coverage. It reruns no
earlier module and stores no PDG number or literature definition.

## Inputs, retention and presentation

Normalize case/punctuation and recursively reject `expected_*`, `known_*`, `golden_*`,
`reviewed_*`, `accepted_*` answer families and supplied amplitude, rank, channel/coefficient
map, wave list, topology count, observable or free-form notes. Scripts/references encode
universal theory, algebra, graph grammar, spin kinematics, schemas and gates; never
branch on a mode or particle name to return a stored result.

Modules 0–9 may retain exact paper-title/link notation aids only. Module 10 retains the
minimum current-run identifiers, dates, locators, numerical records, definitions,
response IDs and one-sentence paper summary needed for audit, with no scientific-result
hashes or certificates. Keep process-specific results, source snapshots, papers, HTML,
screenshots, fixtures, caches, examples and test conclusions outside the installed skill.
Every test input/output/log/cache/export/safety copy stays in the project through its
explicit user-review boundary, then goes to recoverable Trash without emptying it.
Never retain a prior round for comparison or remove source/installed skill as test artifacts.
Replace superseded private code, interfaces and paths without compatibility aliases.

Chat mathematics: every formula, symbol, particle and decay is LaTeX in `\(...\)` inline or `\[...\]` on its
own lines; never `$`, Unicode math (Ξc0 → Ξ−π+) or code fences. An inline formula never starts with a digit,
which does not render: write `\(c=0.0358\)`, or a lone number as plain text (0.0358). Question widgets
(AskUserQuestion) render neither LaTeX nor Markdown, so formulas there are Unicode: Λc⁺ → pK⁻π⁺, Kₛ⁰, η′,
(6.61 ± 0.11)×10⁻², θₚ = −11.3°. Everywhere a value is parenthesized only when ×10ⁿ or % follows it:
`\(\mathcal B=(3.26\pm0.36)\times10^{-3}\)`, but `\(\alpha=-0.22\pm0.12\)`.
