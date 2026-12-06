# Process-Independent Operator/Wick Engine

## Scope

Use this contract for nonleptonic decays of charmed or bottom hadrons within a
declared local `Q1-Q10` four-quark basis, external valence/Fock realization,
and finite strong hadronization order. A process name is never a dispatch key.
The physics inputs are the theory scope, ordered operator fields, initial
valence slots, final valence slots, particle SU(3) representations, and the
selected Fock/hadronization order. Here "process independent" means that the
same compiler, projector, IRA constructor, Wick matcher, and rank gate operate
on every such input. It does not mean an unrestricted all-orders QCD expansion,
Dalitz/resonance dynamics, or coverage of operators outside the declared basis.

The implementation is split into five independent data layers:

1. `weak_operator_compiler.py` compiles symbolic `Q1-Q10` field records and
   their color-definite sources $O_\pm^{(n)}=(Q_{2n}\pm Q_{2n-1})/2$;
2. `universal_wick_tda.py` derives light-flavor and heavy-singlet Wick graphs;
3. `project_hamiltonian.py` projects every compiled source and proves its
   symmetry, trace constraints, and exact raw-tensor reconstruction;
4. `run_su3_pipeline.py` constructs IRA and TDA independently, performs the
   Module 6 finite-field containment audit, and returns the sealed state in
   memory;
5. `render_tda_tikz.py` renders only the generated graph AST.

## Theory-scope input

A process with a declared initial valence state containing one active $c$ or
$b$ quark is sufficient to infer the complete supported local four-quark
`Q1-Q10` sector of the SM. Supply `theory_scope` only to narrow or refine that
default, for example

```json
{
  "theory": "SM",
  "interaction": "nonleptonic",
  "active_heavy": "c",
  "flavor_transition": "DeltaC=1",
  "operator_families": [
    "current_current",
    "qcd_penguin",
    "electroweak_penguin"
  ],
  "wilson_coefficients": "symbolic",
  "ckm": "symbolic",
  "fierz_convention": "ordered-current basis; no Fierz transformation before Wick enumeration",
  "fock_sector": "declared_external_valence",
  "hadronization_order": "minimal_required"
}
```

For a state with several copies of the same heavy flavor, that unique flavor is
still inferred, but flavor inference is not external-leg identification. A
single `role: active_heavy` tag selects the exact decaying slot; two tags are
invalid even when their flavors agree. The tagged slot is a heavy quark: a
parent with a heavy antiquark is rejected in Module 0. Without a tag, identical
same-flavor copies use one canonical orbit representative, and boundary
validation must prove that tagging each copy only exchanges active/spectator
routes. For a
mixed-heavy state such as $bcq$, slot order must never select the weakly
decaying quark. Supply `active_heavy` in the theory scope or tag exactly one
initial valence slot with `role: active_heavy`; otherwise the compiler rejects
the process as ambiguous. The compiler, external normalizer, Wick matcher,
routing builder, and exact color contraction must all consume the same selected
slot object.

The current compiler accepts only the literal `"symbolic"` for the two CKM/Wilson
scope fields. It rejects numeric values or mappings instead of silently
ignoring them; numerical substitution is outside this flavor-tensor layer.

For bottom decays also give `down_flavor` or an explicit
`transition_class/tree_transitions` when the desired net-charm sector is not
the full local four-quark `Q1-Q10` set supported by the current compiler. This is theory input,
not an amplitude answer.
The symbolic bottom `down_flavor: q` always means the down-type domain
`[d,s]`, never the generic light domain `[u,d,s]`.
The two scope controls above are typed execution modes, not labels. The current
engine rejects every other value. `declared_external_valence` means that the
listed initial/final slots are the complete external fermionic Fock
realization. `minimal_required` creates exactly one color-singlet pair vertex
for each derived final-final Wick edge and permits no extra unlisted pair
insertions.

A deliberately restricted tree calculation may instead provide a structured
Hamiltonian containing two `produced` quark legs and one `antiquark` leg.  The
compiler converts those fields to a current-current-only normalized scope and
builds `Q1,Q2` records with the same ordered-field machinery.  This conversion
does not invoke a baryon-plus-meson fallback and cannot stand in for a complete
SM request containing `Q3-Q10`.

Never place expected panels, amplitudes, ranks, surviving structures, or
coefficient maps in this object. `validate_process_spec` recursively rejects
all `expected_*` and known/golden-answer keys. The runtime report contains the
actual scanned-key count and rejected paths; it never substitutes constant
`false` values for this check.

Every normalizer runs the recursive no-answer check before returning
data. If `theory_scope.operator_basis` is supplied, it must be the exact
implemented local four-quark basis identifier rather than an inert extension
string. The `theory_scope` and `hamiltonian` objects use closed schemas:
reject every unknown key before compilation. This prevents an unsupported
operator extension or execution switch from being accepted but silently
ignored.

Apply the same closed-schema rule recursively to the process-spec root and the
public process, particle, valence-slot, color-tensor, symmetry-group,
representation, IRA-tensor, and structured tree-transition objects. Canonicalize punctuation and case before checking
prohibited answer keys; spaces, hyphens, underscores, and mixed punctuation do
not create distinct safe spellings.
Scalar typing is exact. Boolean fields accept only JSON booleans, Dynkin labels
and tensor positions accept non-boolean integers, and particle IDs are unique
within each initial/final collection. Explicit final-state tensors cannot set
`transpose: false`. An explicit IRA tensor must agree with the stage-dualized
particle representation before any IRA enumeration runs.

`run_su3_pipeline.py` owns the single Module 0 external-state normalization and
Module 1 operator compilation. The private graph builder takes those live
payloads and consumes the same normalized particle object as Module 2. It never recompiles,
renormalizes, or compares against a second reconstruction.

## Operator compilation

For each local operator retain ordered fields, barred/unbarred status, flavor,
color, current incidence, chirality, CKM factor, Wilson coefficient, scale, and
scheme, plus the Fierz convention. Do not Fierz-transform before graph
generation. Derive light SU(3) endpoints field by field:

$$
\bar q_i\quad\longrightarrow\quad H\text{ upper endpoint},
\qquad
q^i\quad\longrightarrow\quad H\text{ lower endpoint}.
$$

Active and produced heavy fields are SU(3)$_F$ singlets but remain physical
Wick half-edges.  Consequently the same compiler derives different light
spurion shapes without a process branch.  Typical bottom current-current
sectors yield $H_i^{jk}$, $H^i_j$, $H^{ij}$, or $H^i$ according to which
outgoing fields are light.

The Module 1 producer builds the compiled inventory, normalized theory scope,
every source record, ordered field and endpoint, full index signature,
heavy-pair terms, source grouping, and audit object once. The Module 3 graph
builder and the projector consume that live payload without re-checking it.
Each canonical record carries a hash of all ordered physics fields as its
record fingerprint.

For a structured tree transition, accept only fixed `u,d,s,c,b` quark flavors
or an explicitly declared q-like symbolic light label (`q`, `q1`, `q_k`, ...)
whose nonempty domain is a subset of `u,d,s`. A fixed flavor cannot carry an
inert symbolic domain. Reject undeclared symbols and non-quark, gauge, scalar,
or composite labels instead of mapping every unknown token to a symbolic light
endpoint.

Project every compiled source before final-state compatibility filtering. The
projector audit expands fixed and summed flavor components, lists all nonzero
projected tensors, verifies irrep symmetry and traces, and reconstructs the raw
tensor exactly over rational numbers. This certificate remains present even
when heavy-endpoint conservation later excludes that source from a particular
decay. The complete runner performs compilation and projection first, then
passes that same immutable compiled inventory into graph generation.

Build the sparse raw support from exact symbolic CKM/Wilson monomials and
declared flavor domains, not arbitrary numerical source probes. Projectors
must preserve those domains exactly. The active heavy field is the parent's
heavy quark, so no Hermitian-conjugate record is compiled; charge-conjugate
processes are never targets.
Use dual projectors for tensors of dual variance: `(1,2)` decomposes into
`bar15 + 6 + bar3_S + bar3_A`, and `(0,2)` into `bar6 + 3`. Downstream case
inventories contain only nonzero projected source/irrep sectors; zero sectors
remain explicit in the projector audit and the sector-accounting certificate.
Every source additionally carries a dimension certificate whose irrep sum is
$3^{N_u+N_l}$.

Keep equivalent-irrep projector coordinates distinct in the reconstruction
audit, then apply each physical source's derived multiplicity embedding before
assigning reduced coefficients. For a complete unweighted `{u,d,s}` pair sum,
QCD penguins use one `3_P`
sector. The runtime derives its $(\mathbf3_S,\mathbf3_A)$ coordinates by
applying the same trace projectors to
$H_k^{ij}=h^i\delta_k^j$, obtaining $(2,-1)$; this pair is not a process fixture.
EWP sources
use one `3_EW` direction plus their nonzero traceless irreps. Do not expose the
two coordinates as independent source sectors.

Those reductions require the complete light-flavor sum. A restricted domain
such as `{u,d}` is not proportional to the identity: its diagonal flavor
tensor contains singlet and octet pieces. Project it without a shortcut and
pass every nonzero traceless irrep plus both triplet-multiplicity sectors into
the source-by-irrep inventories. Module 3 starts from those nonzero projector
results but finalizes each panel's active/projected-zero irrep annotation only
after Module 5 resolves its algebraic orientations. Its labels must match those
used independently by Modules 2, 5, and 6.

At a bottom scale, obtain the active penguin-flavor set from `theory_scope`.
Compile its light part as a `sum_light` record and each nonlight flavor as an
explicit `pair_flavor` record with both heavy half-edges. Project the light and
heavy records separately: the heavy pair is an SU(3)$_F$ scalar, so only the
remaining light operator legs enter its spurion. This is operator compilation,
not final-state filtering, and therefore cannot depend on a process name.

## External particle contract

Describe each particle with valence slots.  A slot records `kind` (`quark` or
`antiquark`), flavor when fixed, and whether it is heavy.  The engine derives
TDA endpoint variance from creation/annihilation:

| slot | initial annihilation | final production |
|---|---|---|
| light quark | upper | lower |
| light antiquark | lower | upper |

The canonical IRA tensor is derived independently from the particle's
$(p,q)$ representation.  For a final state, transpose the representation:
$(p,q)\mapsto(q,p)$.  Valence tensors that are dual to the canonical tensor use
the declared epsilon embedding.  In particular,

$$
(\mathbf B_Q)^{ij}=\varepsilon^{ijk}(\mathbf B_Q)_k,
\qquad
(\mathbf B_n^{\rm T})_{abc}
=\varepsilon_{abx}(\mathbf B_n^{\rm T})^x_c.
$$

When an explicit `(p,q)` and a multiplet alias are both present, `(p,q)` is
authoritative. Aliases supply defaults only when the representation is absent.
The same rule applies to singlets: explicit `(0,0)` declares a singlet even if
the particle has been renamed.

## Two coupled Wick matchers

The light matcher enumerates every perfect matching between light upper and
lower endpoints and quotients only declared within-hadron wave-function
symmetries. An exchangeable external-particle slot group acts only on the
ordered-slot and visual authorities; it never quotients the algebraic matching
space.
The heavy matcher independently consumes the active heavy leg and enumerates
produced-heavy, heavy-spectator, final-heavy, and internal-heavy contractions.
Cross the two matching sets before graph canonicalization.  This is essential
for bottom decays such as $b\to c\bar c q$: the $c\bar c$ pair carries no
light-flavor index but may enter final heavy hadrons or form an internal loop.
If a final heavy quark and antiquark are supplied by a strong pair-creation
vertex, record that vertex and both heavy routing lines in the same
AST grammar used for a light pair; a heavy perfect matching without visible
routing is incomplete.

Before quotienting, reject any edge joining two constituents of the same
incoming asymptotic state. Record the permutation parity of every raw matching
as provenance until a complete ordered external-state phase convention is
supplied; topology coefficients absorb a representative graph phase, whereas
explicit tensor symmetries determine algebraic relative signs.
Every raw signature must use every operator and external endpoint once.

For every crossed light/heavy routing construct the color tensor network from
the operator's stored color labels, meson deltas, baryon/antibaryon epsilons,
Wick-line deltas, and the active-heavy line. Sum this finite SU(3) color network
exactly. An $O_\pm$ source is realizable on an orientation iff at least one
constituent color labelling closes to a nonzero network; otherwise the
source-orientation is rejected. The cancellation between constituents is a
graph-local KPW statement and belongs to Module 7, not to this audit.
Chirality remains operator-source metadata; it is not converted into a second
flavor picture.

Key operator color variables by ordered field position, not by flavor value,
field display label, or source nickname. Distinct fields remain distinct even
when their flavors coincide. This is essential when the active heavy field and
a separately produced heavy-pair field carry the same flavor.

This implementation supports one primitive color-singlet tensor per external
valence object: `delta` for exactly one quark and one antiquark, `epsilon` for
exactly three quarks, and `epsilon_bar` for exactly three antiquarks. A
nonempty valence object may not declare `color_tensor=none`. Explicit flavor
Dynkin labels remain valid representation input, but a multiquark state that
requires products or linear combinations of color invariants is outside the current scope and
must be rejected rather than falsely certified as color closed.

For each crossed matching, solve all light-flavor equalities as one constraint
system. Include fixed and symbolic labels from the Hamiltonian, initial slots,
and final slots; intersect each connected component's declared domains. An
empty intersection rejects the orientation. A fixed final flavor is never an
unconstrained placeholder. Treat every nonfixed external valence slot as its
own endpoint-local dummy flavor; identify two such dummies only when an actual
Wick edge or a declared tensor symmetry relates their endpoints. Hamiltonian
symbols such as `q1`, `q2`, and `sum_light` remain source-scoped variables.

For every completed graph derive, rather than input:

- direct spectators and initial-light participation;
- external emission, exchange, or annihilation geometry;
- inter-current and same-current internal contractions;
- vacuum pair, singlet/hairpin, and disconnected incidence;
- final-particle assignment and traditional display family.

The traditional display family is derived after Wick enumeration from both
graph geometry and retained source support. A loop-free external routing with
a current-current realization ($O_\pm^{(1)}$, from `Q1-Q2`) belongs to the tree
family, including exchange and annihilation; if direct penguin sources
($O_\pm^{(2..5)}$, from `Q3-Q10`) share that visible routing, draw it once and
retain every source embedding. A loop-free external routing supported only by
penguin sources belongs to the penguin family. The family is read from the
operator family, never from a source name. Explicit inter-current internal
contractions are also penguins, while same-current internal contractions are
self-energy graphs. Retain operator source, color, chirality, contraction
geometry, and display class as separate records.

Distinguish exchange from annihilation by spectator incidence: exchange retains
at least one initial light spectator, while annihilation consumes every initial
light valence leg and leaves none.

The singlet item is a structured list, not a boolean. Record connected light
$q\bar q$, heavy-pair, light-hairpin or other fermion-disconnected, and
future explicitly routed gluonic-singlet Fock realizations separately. Infer
fermion connectivity from Wick incidence. The current Q1-Q10/minimal-pair
engine has no gluon-emission half-edge, so it rejects a slotless
`composition_class=gluonic_singlet` final state rather than emitting an
invisible particle or treating the missing gauge routing as a physical zero.
A trace-allowed nonet whose own $q\bar q$ pair self-contracts is tagged
`nonet_trace_hairpin`; octet-only or explicitly traceless matrices cannot carry
that realization.

The graph quotient and tensor quotient remain separate. Hamiltonian upper
label exchange gives one visual graph only after physical current incidence is
fixed.  Inter-current and same-current loops are never merged.  A visual orbit
retains every ordered-field orientation. Loop flavor, operator source, color
embedding, chirality, and Hamiltonian index shape are realizations attached to
that visual graph, not additional panels, when the visible line/current/pair
incidence and final-particle assignment agree. Retain all realization-specific
raw tensors and source embeddings in the merged panel. Require unique unlabeled
TikZ bodies across the emitted panel list. Never fixed-sum those orientations.
Project and rank them for each source/irrep: choose one representative of a
one-dimensional orbit; for a fixed mixed QCD/EWP triplet embedding use the
ordered-current representative and retain the rest as audit. For every other
higher-rank set inside one physical graph, retain all independent pivot
directions and attach each coefficient to the same visual panel ID. Draw the
panel once, but do not use the visual quotient to reduce the algebraic span.
Reject prime-dependent rank/pivot ambiguity. Independently rank all raw graph
orientations and require the selected panel-attached components to reproduce
that rank.

Routing is edge-complete. A through-line that joins an initial constituent to
a final field through one current records both Wick-edge identities. If an
initial-Hamiltonian edge has no external continuation on that current, the AST
contains an `initial_to_weak` half-line ending at the crossed dot. The renderer
may not infer either case from a process name or omit the incoming segment. The
active heavy quark or antiquark remains physical even though it carries no
SU(3)$_F$ index: use one labeled through-line when that current has an outgoing
heavy partner, otherwise emit an `active_heavy_to_weak` half-line.

First-order SU(3) breaking adds no topology mechanism. A matching fixed by an
odd external-tensor symmetry vanishes identically in the SU(3) limit; it is
kept as an orbit flagged `vanishes_in_su3_limit` and numbered after every
orbit that survives the limit. A panel made only of such orbits is flagged,
numbered after every surviving panel, and drawn with a superscript \((1)\),
so the surviving panels keep their IDs and display names. SU(3)-limit
sectors read the graph without the flagged items. The spurion is inserted
downstream on one light Wick line of a machine-factor orientation: the lower
occurrence of the line label \(x\) becomes \(x'\) and the factor
\(\mathcal S^{x'}{}_x\) (stage `spurion`) is appended; heavy lines receive
none. See [First-order SU(3) breaking](ira-tda-kpw-workflow.md#first-order-su3-breaking).

If every compiled source embedding of a visual orbit is rejected, retain the
orbit only in `rejected_visual_orbits` with its source-resolved reason. Do not
render it or include it in TDA amplitudes or IRA/TDA comparison.
The completeness certificate records the checks that can fail on the runtime
graph: orbit accounting, color closure, source accounting, hadronization scope,
visible-incidence uniqueness, and rejected/rendered-key disjointness. Properties
guaranteed by construction (each endpoint used once, Wick signs recorded,
baryon number) are not re-checked.

Graph generation builds every panel/orientation source embedding, the typed
tensor factors and the completeness certificate once. It then emits one
immutable graph plus a compact authority containing the graph fingerprint,
canonical operator references, panel count, and completeness status. Module 4,
tensor conversion, and Module 5 consume that same graph without re-checking it.
Module 3's source--irrep inventory remains a separate boundary payload so it
cannot mutate the graph.

## IRA/TDA boundary comparison

For every operator source and projected Hamiltonian irrep:

1. build the complete IRA space from canonical particle tensors and LR rules;
2. build TDA columns from generated Wick graphs;
3. expand every valence baryon tensor with its epsilon embedding;
4. sample the same generic constrained tensors over two finite fields;
5. require the IRA rank to equal the LR singlet multiplicity;
6. require every TDA column to lie in the IRA span;
7. compute deterministic pivot bases and null spaces for IRA and TDA;
8. solve the TDA-to-IRA map, its inverse when it exists, induced coefficient
   relations, and missing quotient directions;
9. report equality or proper inclusion from the computed ranks and maps;
   reserve `equivalent=true` for equality, while proper inclusion is only a
   successful one-way containment audit.

Seal Module 2 and Module 5 as separate internal payloads before running Module
6. Module 2 never reads topology data and covers every source/irrep. Module 5
never reads an IRA basis, resolves visual-orbit orientations, and emits a
zero-dimensional case when no compatible graph exists. Finalize the Module 3
source-by-irrep panel inventory from that activity before Module 6. Module 6
compares only after both prerequisite case inventories are complete and always
records an explicit space classification.
It first checks that both prerequisite payloads carry the same operator source,
operator family, Hamiltonian irrep, projector, and multiplicity embedding as
the requested comparison sector. A same-rank case from another operator is not
an interchangeable prerequisite. Internal basis/containment payloads have
closed schemas, unique labels, distinct prime fields, and strictly typed integer
matrices.
Zero-dimensional matrices and empty coefficient-relation lists are explicit
linear-algebra results, not missing reports.
After Module 2 finds the generic minimal irrep basis, attach the selected sparse
physical projected components and CKM/Wilson metadata to its source-resolved
amplitude. Module 6 must reject prime-dependent pivot bases even when ranks and
a first-prime coefficient map happen to agree.

For declared identical particles, compute the Module 2 reference multiplicity
independently by decomposing the weight character of ${\rm Sym}^nR$ or
$\wedge^nR$ before multiplying the remaining representations. The sampled
contraction rank is compared with this character result; it may not define it.

Automatic success seals the internal state for its normal Module 9 consumer.
It never creates a separate artifact or constitutes literature acceptance.

## Independent generality constraints

The following are engine rules, not stored decay answers:

1. Compile the literal ordered fields, color pairing, chirality, CKM atom,
   Wilson coefficient, scale, and scheme of each $Q_1$--$Q_{10}$ source. An
   operator number alone is never enough to determine a topology.
2. Enumerate Wick contractions before assigning traditional names. Current-
   current sources can have external, exchange/annihilation, and internal-loop
   contractions; direct QCD-penguin and electroweak-penguin sources can share
   the same flavor-flow geometry without sharing a coefficient. Treat both
   inter-current and same-current internal contractions as operator-level
   penguin contractions; `P` versus `Sigma` distinguishes only their rendered
   incidence geometry.
3. Keep three identities distinct: an ordered-field `wick_id`, a quark-flow
   `flow_id` after declared graph isomorphisms, and a linear-algebra `basis_id`
   after rank/null-space reduction. Visual similarity never proves algebraic
   equality, and equal flavor flow never erases source metadata.
4. Preserve the original CKM monomial on an internal contraction of $Q_1$ or
   $Q_2$. A loop does not by itself turn that source into a different CKM
   penguin operator.
5. Keep meson trace, Hamiltonian trace, fermion-disconnected, color-
   disconnected, singlet, and hairpin attributes separate. Only an explicit
   tensor constraint may set one of them to zero.
6. Bind every reduced amplitude to its external multiplets, spin/Lorentz or
   partial-wave sector, CKM sector, source family, and flow topology. A label
   reused for $PP$, $PV$, $VV$, baryon $S/P/D$ waves, or a three-body subchannel
   does not imply a shared numerical parameter.
7. Define completeness relative to the declared four-quark operator basis,
   external valence/Fock sectors, and strong pair-creation order. Do not claim
   completeness for an unrestricted all-orders QCD expansion. External
   literature comparisons do not prove physical completeness beyond this
   finite domain.
8. For three-body states, the flavor tensor basis and identical-particle
   projector are part of this engine. Dalitz variables, resonance line shapes,
   finite widths, and subchannel interference are separate dynamics and must
   not be inferred from a flavor-flow graph.

## Literature retention and links

The installed skill and its runtime state may retain only an exact paper title
paired with an external link. Do not retain authors, abstracts, summaries,
quotations, copied equations, tables, figures, bibliographic records, PDFs,
screenshots, crops, or local reference-library paths. Consult source content
only transiently for external validation or notation calibration; it never
supplies a runtime graph, amplitude, rank, map, or expected answer.

The retained flavor index is:

- [Analysis of Two-Body Decays of Charmed Baryons Using the Quark-Diagram Scheme](https://arxiv.org/abs/hep-ph/9508382)
- [Quark-Diagram Analysis of Two-Body Charm Decays](https://doi.org/10.1103/PhysRevLett.56.1655)
- [Two-body hadronic charmed meson decays](https://arxiv.org/abs/1001.0987)
- [Flavor SU(3) symmetry and QCD factorization in $B \to PP$ and $PV$ decays](https://arxiv.org/abs/1104.4144)
- [Non-Leptonic Two-Body B Decays Beyond Factorization](https://arxiv.org/abs/hep-ph/9812392)
- [Flavor SU(3) Topological Diagram and Irreducible Representation Amplitudes for Heavy Meson Charmless Hadronic Decays: Mismatch and Equivalence](https://arxiv.org/abs/1803.04227)
- [Unification of Flavor SU(3) Analyses of Heavy Hadron Weak Decays](https://arxiv.org/abs/1811.03480)
- [A self-consistent framework of topological amplitude and its $SU(N)$ decomposition](https://arxiv.org/abs/2001.09460)
- [Topological tensor invariants and the current algebra approach: Analysis of 196 nonleptonic two-body decays of single and double charm baryons -- a review](https://arxiv.org/abs/2112.14599)
- [Topological amplitudes of charmed baryon decays in the $SU(3)_F$ limit](https://arxiv.org/abs/2406.14061)
- [Analysis of Hadronic Weak Decays of Charmed Baryons in the Topological Diagrammatic Approach](https://arxiv.org/abs/2404.01350)
- [Hadronic Weak Decays of Charmed Baryons in the Topological Diagrammatic Approach: An Update](https://arxiv.org/abs/2410.04675)
- [CP Violation in Hadronic Weak Decays of Charmed Baryons in the Topological Diagrammatic Approach](https://arxiv.org/abs/2505.07150)
- [Topological Diagram Analysis of Charmed Baryon Decays with Vector Mesons](https://arxiv.org/abs/2605.28410)
