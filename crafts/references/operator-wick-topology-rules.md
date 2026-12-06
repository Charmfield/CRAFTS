# Operator-Wick Topology Rules

## Contents

1. Scope and finite enumeration domain
2. Required input records
3. Wick-graph construction
4. Derived mechanism features
5. Operator-family rules
6. Heavy-hadron and final-state rules
7. Singlet, disconnected, and rescattering rules
8. Canonicalization and topology identity
9. Completeness certificate and output
10. Literature basis

## 1. Scope and finite enumeration domain

Module 3 covers active-heavy nonleptonic decays of charmed and bottom hadrons.
The parent's active `c` or `b` valence quark must contract with the weak
operator. Module 0 rejects a parent with a heavy antiquark: its decay is the
charge-conjugate process, which is never a target. A light-quark decay with the heavy quark acting only as spectator is
outside this workflow.

The word "universal" in script/schema names means process-name independent
inside the finite scope below. It is not a claim of unrestricted all-orders
QCD completeness or of dynamics beyond flavor/Wick structure.

Implement this section with `weak_operator_compiler.py` followed by
`universal_wick_tda.py`. The dispatch key is the normalized theory scope and
operator field content, never a process name or a charm-only basis token.

Topology enumeration is finite only after fixing:

- the effective local four-quark operator order (the declared `Q1-Q10` basis);
- the initial valence Fock sector;
- one valence/Fock realization for every final particle;
- the allowed strong hadronization order.

Baryon number is a global incidence constraint, not a process-shape selector.
The external state may contain zero, one, or several baryons and antibaryons.
In particular, a heavy meson decaying to a light baryon--antibaryon pair is
handled by the same endpoint matching and color contraction as mesonic and
heavy-baryon final states. Never dispatch on the number or name of baryonic
particles; derive the required additional vacuum pairs from endpoint balance.

The implemented typed controls are `fock_sector=declared_external_valence` and
`hadronization_order=minimal_required`; reject unsupported values. The first
uses exactly the listed fermionic external slots. The second creates one
color-singlet pair vertex for every derived final-final Wick edge and no
unlisted pair insertion. Do not silently sum over unlimited extra vacuum pairs
or higher Fock states. If a final singlet admits `q qbar`, heavy-pair, and gluonic
realizations, enumerate them as separately tagged sectors.

## 2. Required input records

Consume the full Module 1 operator record, not only its SU(3) spurion. Write a
four-fermion operator as

$$
Q_a=(\bar\psi_1\Gamma_a\psi_2)
    (\bar\psi_3\Gamma'_a\psi_4).
$$

For every field half-edge retain:

$$
\{\text{field ID},\text{flavor or flavor sum},\text{barred/unbarred},
\text{color slot},\text{current slot},\text{chirality}\}.
$$

Also retain operator ID/family, CKM and Wilson source, scale and scheme,
and Fierz convention. Describe each initial and final
hadron by explicit valence slots carrying particle ID, quark/antiquark kind,
heavy/light flavor, tensor-slot symmetry, and identical-particle group.

## 3. Wick-graph construction

Construct a typed half-edge multigraph. Its vertices are the initial hadron,
the local weak operator, final hadrons, optional flavor-singlet strong
pair-creation vertices.

For a heavy-particle decay, enumerate all compatible contractions:

- an initial quark contracts an unbarred operator field;
- an initial antiquark contracts a barred operator field;
- a final quark contracts a barred operator field;
- a final antiquark contracts an unbarred operator field;
- a direct initial-to-final line is a spectator;
- a compatible barred/unbarred operator-field pair may contract internally and
  forms a tagged quark loop;
- an added strong `q qbar` vertex supplies one final quark and one final
  antiquark with a flavor-singlet weight, but is not a Hamiltonian leg.

Implement these contractions as two coupled finite matchers. The light matcher
uses upper/lower SU(3) endpoints. The heavy matcher contains no SU(3) indices,
but must consume the active heavy field and enumerate produced-heavy lines,
heavy spectators, final-heavy slots, and internal heavy-flavor loops. Cross the
two matching sets before graph isomorphism. This prevents a bottom decay from
losing a physical $c\bar c$ line merely because it is an SU(3)$_F$ singlet.

Require the active heavy quark to enter its designated operator field. Generate all remaining matchings before
applying traditional mechanism names.

For each tentative matching, require:

1. every operator field is used exactly once, externally or internally;
2. every initial valence leg is either active/annihilated or reaches one final
   slot as a spectator;
3. every final valence slot is filled exactly once;
4. quark/antiquark direction, flavor compatibility, baryon number, and heavy
   flavor are conserved;
5. color indices close according to the stored operator and strong-vertex
   incidence;
6. the number and type of added strong vertices agree with the selected
   hadronization/Fock sector.

In addition, an incoming external state may not contract two of its own
constituents with each other. Enumerate that raw permutation for accounting,
then reject it with an explicit incidence reason. Record the parity of every
fermionic matching permutation as diagnostic data; do not turn it into a
flavor-tensor sign without an ordered external-state convention.

Evaluate item 5 as a finite tensor contraction. Wick edges and meson/strong-pair
vertices supply color deltas, while baryons and antibaryons supply ordered color
epsilons. Include the active-heavy line and the operator's named color slots,
sum every color assignment, and reject an open or identically zero network.
A color-definite source $O_\pm^{(n)}=(Q_{2n}\pm Q_{2n-1})/2$ passes when at
least one constituent labelling closes to a nonzero network; the cancellation
between its constituents is decided only by graph-local KPW in Module 7.
Keep chirality and current/color embedding in the source identity even when
they produce the same flavor geometry.

Use the ordered operator-field position as the identity of every color node.
Never key a node by flavor or a reusable display ID: two independent fields of
the same flavor, including an active heavy field and a produced heavy-pair
field, must remain two contraction variables.

Reject a partial matching immediately when no completion can satisfy these
conditions. Record the exact rejection reason.

Flavor compatibility is graph-wide rather than edge-local shorthand. Build
the equality components induced by all Wick edges, including fixed final-state
slots, and intersect the domains of every symbolic flavor sum. A component
containing two different fixed flavors or an empty domain is rejected. Final
slots declared as $u,d,s,c,$ or $b$ must never be treated as generic `q`.
Give every nonfixed external valence endpoint its own dummy-flavor identity;
the repeated display token `q` does not make different endpoints equal.
Retain Hamiltonian flavor symbols as source-scoped identities and impose an
external-external equality only through the Wick edge that connects them.

The active-heavy incoming segment is also mandatory graph data. If its current
continues to an outgoing heavy field, represent the transition as one
through-line with the initial heavy label on the left and the produced-heavy
label on the right. Otherwise retain a separate half-line ending at that
current's crossed dot. The second form is an `active_heavy_to_weak` route; it
does not create an additional topology when the first form already exists.
The active external leg is an identity, not only a flavor. Resolve it once from
an optional exact `role: active_heavy` tag plus the compiled operator and pass
that same slot through heavy matching, routing, and color closure. Multiple
tags are invalid. If indistinguishable same-flavor copies have no tag, use one
canonical external-state orbit representative and test invariance by tagging
each copy independently; never let a later audit fall back to the first slot.

## 4. Derived mechanism features

Do not begin with a list of `T`, `C`, `E`, `A`, or `P` diagrams. For each
completed graph derive the feature record

$$
\Phi(G)=
\{n_{\rm init},n_{\rm loop},n_{\rm comp},\Pi_H,
n_{q\bar q},s_{\rm singlet},o_{\rm source}\},
$$

where:

- $n_{\rm init}$ counts non-heavy initial valence legs entering the operator;
- $n_{\rm loop}$ records internal operator contractions and their flavors;
- $n_{\rm comp}$ counts fermion-line components after soft gauge connectors
  are removed;
- $\Pi_H$ is the partition of external operator legs among final particles;
- $n_{q\bar q}$ records strong pair vertices and their origins;
- $s_{\rm singlet}$ records traced-quark, heavy-pair, hairpin, or gluonic
  singlet attachment;
- $o_{\rm source}$ retains operator family, color/current embedding,
  chirality, CKM/Wilson source, and perturbative order.

Traditional names are derived from current incidence, while operator family
remains independent metadata:

- no internal loop and $n_{\rm init}=0$: `W-emission`-type tree routing;
- no internal loop and $0<n_{\rm init}<n_{\rm light}^{\rm initial}$:
  `W-exchange` when the participating light legs enter a current distinct from
  the active-heavy current;
- no internal loop and
  $n_{\rm init}=n_{\rm light}^{\rm initial}$ with no surviving light spectator:
  `W-annihilation` when the participating light legs enter a current distinct
  from the active-heavy current;
- a loop-free external emission, exchange, or annihilation supported by a
  current-current source ($O_\pm^{(1)}$ from `Q1-Q2`): tree display family,
  even when the same visible graph also has a direct-penguin source;
- a loop-free external routing supported only by penguin sources
  ($O_\pm^{(2..5)}$ from `Q3-Q10`): direct-penguin
  display family; use penguin-emission, penguin-exchange, or
  penguin-annihilation metadata according to initial-valence incidence;
- a current-current internal loop: penguin contraction of `Q1-Q2`;
- a direct `Q3-Q10` insertion: direct QCD- or electroweak-penguin source, with
  its external routing still determined by the graph;
- an explicit penguin loop together with initial-valence participation:
  penguin-exchange or penguin-annihilation type;
- multiple fermion components connected only through gauge interactions:
  disconnected/Zweig-suppressed type;
- a disconnected flavor-singlet final attachment: singlet/hairpin type.

These annotations do not seed generation. Topology identity remains the visible
incidence graph, so a routing with both `Q1-Q2` and `Q3-Q10` support is drawn
once. Its display label is $T_i$ because it has a genuine current-current tree
realization, while all compatible source records remain separate. A
loop-free external routing with only `Q3-Q10` support is labeled $P_i$ even
though the short-distance penguin loop has already been absorbed into its
Wilson coefficient. Keep source family, current incidence, contraction
geometry, and display family as separate records.

## 5. Operator-family rules

### 5.1 Current-current operators `Q1-Q2`

Enumerate both external contractions and every flavor-compatible internal
contraction. External contractions generate emission and initial-valence
participation graphs. Internal contractions remain `Q1-Q2` penguin
contractions with their loop flavor; do not relabel them as `Q3-Q10`.

The color/current embedding of `Q1` and `Q2` is retained in the constituents of
$O_\pm^{(1)}$ even when their flavor graph is the same. Scale- and
scheme-independent reduced parameters may combine
Wilson coefficients with connected/disconnected matrix elements only after the
source-resolved graph list exists.

### 5.2 QCD penguins `Q3-Q6`

Expand each active-flavor sum into tagged light and heavy sectors before graph
enumeration. A light unweighted sum carries the flavor-singlet pair weight
$\delta^i_j$. A heavy pair is an SU(3)_F singlet but keeps its physical flavor.
Enumerate external emission, initial-valence participation, internal-loop, and
disconnected contractions permitted by the actual fields. Preserve the
different color and chirality records of `Q3-Q6`.

### 5.3 Electroweak penguins `Q7-Q10`

Use the same Wick rules as for four-quark QCD penguins, but keep the
charge-weighted flavor tensor and EWP source. Identical graph geometry does not
merge QCD-penguin and EWP coefficient families.

### 5.4 No double counting

Keep separate:

1. explicit `Q3-Q10` operator insertions;
2. RG mixing already encoded in Wilson coefficients;
3. penguin Wick contractions of `Q1-Q2`;
4. long-distance rescattering projected onto a topology.

Never create a second graph merely because the same physical contribution can
be described in two of these languages.

## 6. Heavy-hadron and final-state rules

The graph algorithm is valence-list driven rather than hadron-name driven.

- For a heavy meson $Q\bar q$ or $\bar Qq$, the light partner may be a direct
  spectator or enter the weak operator. The latter is classified from the Wick
  graph and then annotated as exchange/annihilation according to convention.
- For a singly heavy baryon $Qq_iq_j$, zero participating light legs gives an
  emission-type graph; one participating light leg gives a weak-exchange-type
  graph for a local four-fermion operator. Spectator permutations carry the
  symmetry/sign of the initial tensor.
- For a hadron with additional heavy spectators, heavy lines remain explicit
  graph edges although they are SU(3)_F singlets.
- Final heavy hadrons likewise retain heavy-line routing while only light
  indices enter SU(3)_F tensors.
- For two- and multi-body final states, assign every available quark or
  antiquark to every compatible final-particle slot. An antiquark from the weak
  or vacuum vertex may pair with any available final quark; it
  is not tied to the quark produced at the same vertex.

## 7. Singlet, disconnected, and rescattering rules

A nonet trace does not by itself imply a hairpin. Distinguish:

- a flavor-singlet $q\bar q$ component connected to the rest by fermion flow;
- a heavy-pair or intrinsic-heavy singlet component;
- a quark hairpin connected only by gluons/photons;
- a genuinely gluonic singlet component, only when explicit gauge-boson routing
  is part of the declared engine scope.

Derive a `nonet_trace_hairpin` only when the quark and antiquark of the same
trace-allowed nonet matrix are Wick-contracted into that disconnected pair. An
octet-only or explicitly traceless matrix cannot produce this realization.

Keep fermion-disconnected contractions. They can be Zweig suppressed, but a
dynamical suppression is not an algebraic zero; such contractions are also
needed in complete scale/scheme-independent Wick parameterizations.

Encode these distinctions in each graph AST panel with structured fields:

- `singlet_realizations`: one record per singlet final component, with
  `realization` equal to `connected_light_qqbar_singlet`,
  `heavy_pair_singlet`, `light_quark_hairpin`,
  `fermion_disconnected_light_qqbar_singlet`, or `gluonic_singlet`;
- `fermion_disconnected_components`: final particles whose valence lines have
  no fermion-flow connection to the initial hadron or weak operator;
- `connection`: `fermion_connected`, `fermion_disconnected`, or
  `fermion_disconnected_by_definition`.

Infer the first four records from Wick incidence and the external valence
composition. The current Q1-Q10/minimal-pair grammar has no gluon-emission
half-edge, so a slotless `composition_class=gluonic_singlet` is rejected as
unsupported. Merely declaring it does not supply the missing physical routing.
Do not collapse these fields back into a lone
`singlet_or_disconnected` flag, although that flag may remain as a summary.

Topological reduced amplitudes may contain final-state interactions and are
complex. A hadronic triangle or bubble rescattering graph is not automatically
a new flavor topology. When rescattering is studied, expand its quark content
and project it back onto the same canonical Wick graphs; one hadronic loop may
contain several tree and penguin flavor topologies.

## 8. Canonicalization and topology identity

Define a topology by the typed graph and source embedding, not by its label.
Canonical graph isomorphisms may quotient:

- dummy flavor relabeling;
- exchange of the two Hamiltonian upper flavor labels: external-leg
  destinations are compared as an unordered multiset, while any independently
  derived internal arc/self-loop incidence is held fixed;
- spectator permutations allowed by the initial tensor symmetry;
- permutations of quark slots inside one displayed final-particle group when
  the graph does not draw an internal spin/flavor coupling for those slots;
- declared identical-final-particle permutations;
- relabeling of otherwise identical strong pair vertices.

An exchangeable same-multiplet particle-slot group is a visual and ordered-slot
action, not an algebraic quotient. Retain every ordered algebraic orientation;
apply a Sym/Wedge projection only for a resolved physical-identical group.

An exchange of the two upper flavor labels of $H_k^{ij}$ changes
$H_k^{ij}$ to $H_k^{ji}$ and never creates a second panel. For external legs,
canonicalize the two final-particle destinations as an unordered multiset;
this is the check that removes exchange-related duplicates. Keep physical
half-edge incidence metadata separate from the dummy SU(3) flavor labels.
Apply this quotient again at the final renderer-visible key: for a loop-free
tree with two outgoing weak quarks, minimize over their destination exchange,
including the outgoing continuation of the active heavy line. Retaining that
line's current-role label must not split the same external exchange orbit into
two panels. Keep both algebraic orientations and their original source IDs.

This rule does not identify different Wick contractions. An inter-current
two-vertex contraction and a same-current self-contraction are generated by
different choices of internally contracted physical fields; the former has
two crossed dots joined by an exterior $270^\circ$ fermion loop and the latter
has a loop tangent to one crossed dot. Build the inter-current loop from three
continuous $90^\circ$ cubic Bezier segments with
$\kappa=4(\sqrt2-1)/3$; derive upper and lower candidates from coordinates and
first try the relevant weak host row or rows at the outer boundary. Render the
self-energy loop as a side circle of radius at least $0.44\,\mathrm{cm}$,
preferring the right side when both sides have clearance and requiring at least
$0.14\,\mathrm{cm}$ to every unrelated quark line. If its direct omitted weak
connection would cross a line, open an adjacent interior corridor without
changing the radius; exterior placement is only preferred. Both incidence graphs must
be retained, while $i\leftrightarrow j$
within either fixed graph is represented by its $H_S/H_A$ algebraic column.
Attach the inter-current path to the right side of the left crossed dot and the
left side of the right crossed dot, with at least $0.90\,\mathrm{cm}$ horizontal
center span. If both dots are fed from the left by distinct initial valence
legs, place those legs on adjacent outer lanes; for an upper exterior the left
dot is above the right dot. A visible initial stub may not pass through the
other crossed dot or share its lane. Sample the complete loop, retain its three
control-point pairs and bounding box, and reject a collision rather than
falling back to a small central arc.
The loop envelope is bounded by the brace column with its clearance, not by the
final quark endpoint column. If exterior weak-host placement makes a
pair-created branch cross a spectator for every contiguous final-particle
ordering, keep every graph edge straight and relax only the exterior-host
preference. Shift complete rows to open an interior corridor for the same loop
radius. Any final-side detour is a layout failure and must not alter a tree
graph or its routing.

An omitted weak connection in a pure tree graph is treated separately from
visible fermion routing. First require a straight noncrossing connection. If a
multi-hadron adjacency cycle prevents that for every contiguous group order,
allow a certified undrawn exterior weak route while retaining straight,
crossing-free visible quark edges. This exception does not apply when the graph
contains an inter-current contraction or a same-current self-loop; those weak
vertices must instead be repositioned into a clear corridor with the loop size
unchanged.

Do not quotient differences in:

- operator ID/family, color/current contraction, chirality, or perturbative
  source;
- loop flavor, especially a heavy loop versus the light SU(3) sum;
- weak-current incidence of every internally contracted field;
- which final particle receives each source line;
- connected versus gauge-only-connected components;
- quark, heavy-pair, hairpin, or gluonic singlet realization;

Use one drawn `panel` for a geometric orbit. Store every member in
`raw_orientations`, including its source embedding and relative sign. Merging
the picture does not by itself merge or split algebraic coefficients.

Do not sum the members with a fixed plus sign. Project and rank them separately
for each source/irrep. Select one deterministic representative when the orbit is
one-dimensional; a fixed mixed triplet multiplicity embedding instead uses its
ordered-current representative and retains the remaining orientations as
audit. For any other higher-rank orientation set inside the same
already-identified physical graph, retain every independent pivot tensor and
give each one a coefficient tied to the same panel ID. The graph is still drawn
once. Independently rank the unquotiented source-compatible orientations and
require the panel-attached components to preserve that rank. Reject a rank
loss, prime-dependent rank, or canonical-pivot ambiguity.

After the graphs are derived, assign a separate public display label from the
derived geometry: $T_i$ for no internal contraction, $P_i$ for an inter-current
two-vertex contraction, and $\Sigma_i$ for a same-current self-contraction. Number each family in
canonical graph order. Keep the internal graph ID unchanged, print no class
heading, and never use these labels as generation seeds or topology answers.
Here $\Sigma_i$ names the self-loop drawing grammar, not a separate weak-
operator family: both inter-current and same-current internal contractions are
penguin contractions in operator/tensor nomenclature. Record the operator
family and geometry class in separate AST fields.

Do not use the visual quotient as the algebraic quotient. On every fixed
physical incidence graph, retain the upper-flavor-label exchange orbit and
construct

$$
I_S=I[H]+I[H^{k\leftrightarrow j}],\qquad
I_A=I[H]-I[H^{k\leftrightarrow j}].
$$

After normalization these are the contractions with $H_S$ and $H_A$. This is
one visual-topology family, not two drawings; its independent symmetric and
antisymmetric tensor components may carry separate coefficients. A singleton algebraic
exchange column keeps only the sector allowed by its relative tensor sign.
Test operator/flavor compatibility separately for every algebraic member. A
visual panel may contain several tensor-slot orientations; neither visual
merging nor $H$-label exchange authorizes deleting an algebraic contribution.
Likewise, a light-loop realization and a heavy-loop realization with the same
visible current incidence are one topology drawing. Their flavors, operator
records, Hamiltonian shapes, and tensor orientations remain separate source
realizations under that panel. Canonicalize by visible incidence, not by source
metadata, and fail validation if two emitted panels have identical unlabeled
TikZ-Feynman bodies.

## 9. Completeness certificate and output

For each operator and chosen Fock sector output:

1. the number of raw half-edge matchings explored;
2. every canonical graph panel and its full feature record $\Phi(G)$;
3. all merged raw orientations and graph-isomorphism reasons;
4. all rejected partial/full matchings and conservation-law reasons;
5. the color-incidence closure check;
6. the orbit accounting identity

$$
N_{\rm explored}=N_{\rm rejected}
+\sum_{G\in\text{panels}}|\operatorname{Orb}(G)|;
$$

Field and slot use, Wick signs and baryon number hold by construction of the
matching and are not re-checked. Also record that rejected-only visual keys are
disjoint from rendered keys.

Also report the identity separately for every operator record. Weight a
kept/rejected algebraic orientation by its raw tensor-symmetry orbit size; a
panel-level `partial` status is not itself an accounting unit. The rank report
must be produced in the same run and compare each projected source space with
its independently computed Littlewood--Richardson singlet multiplicity.

No expected graph count, topology list, tensor amplitude, or literature name
is allowed in an input spec. Failure of orbit accounting means the enumeration
is incomplete and must stop before rendering.

## 10. Literature links

- [Non-Leptonic Two-Body B Decays Beyond Factorization](https://arxiv.org/abs/hep-ph/9812392)
- [A self-consistent framework of topological amplitude and its \(SU(N)\) decomposition](https://arxiv.org/abs/2001.09460)
- [Topological amplitudes of charmed baryon decays in the \(SU(3)_F\) limit](https://arxiv.org/abs/2406.14061)
- [Topological amplitudes of bottom baryon decays in the \(SU(3)_F\) limit](https://arxiv.org/abs/2503.22170)
- [CP Violation in Hadronic Weak Decays of Charmed Baryons in the Topological Diagrammatic Approach](https://arxiv.org/abs/2505.07150)
- [Flavor-Singlet B-Decay Amplitudes in QCD Factorization](https://arxiv.org/abs/hep-ph/0210085)

All scientific rules in this file are independent derivations. Literature
labels, counts, figures, and coefficient maps must be reproduced from the
rules rather than stored as answers.
