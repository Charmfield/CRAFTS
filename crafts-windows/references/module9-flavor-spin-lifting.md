# Module 9 Flavor-to-Spin Lifting

Module 9 combines two independently derived objects:

1. the ordered, post-KPW flavor template produced privately from Modules
   0--7; and
2. the current-run, in-memory spin--kinematics handoff produced by Module 8.

It does not identify one SU(3) reduced coefficient with one partial-wave
coefficient. It validates each flavor linear map once, stores one shared
geometry authority, and gives every allowed partial wave a bijective view
into an independent reduced-coefficient namespace. It never copies the
flavor terms per wave.
Module 9 contains no literature index and never uses a paper, decay
name, stored channel table, expected rank, or fitted parameter as a runtime
input.

## 0. Current-run boundary

Use the [SPEC input navigation](integrated-pipeline.md#spec-input) for the closed
input and its defining code. [`module9_flavor_spin.py`](../scripts/module9_flavor_spin.py)
owns the public calls, input/output schemas, typed failures, `run_kind` and
standalone worker policy; the integrated run follows the
[pipeline resource policy](integrated-pipeline.md#3-resource-and-worker-policy).
Module 9 derives both branches inside one call from the
same Module 0 normalization and keeps every derived authority
`in_memory_current_run_only` (saved only into the run's own checkpoint for a resume). It accepts no
caller-built Module 8 handoff,
derived wave, amplitude, channel map, rank, observable, cached answer, or
legacy schema.

The spin declaration uses slot IDs. Its registry bindings, exchange groups and
physical identity derive from the same normalized flavor registry through the
integrated producers linked at the SPEC entry.
The run then builds a fresh opaque Module 8 handle and the private ordered
Modules 0--7 handoff, and admits them only after the identity-bound same-run
check.

The successful `su3-module9-channel-observable-index` contains every and only
the sealed census's `in_source_domain_nonzero` channels. An empty channel map
is valid only when that census contains no such row; it does not expose a
theory-zero row as a query. Module 8 seals a finite basis for every mode
(multibody: `inner_jacobi_s_wave`), so every wave family is finite and reports its
total rank. The lazy-family fields below apply only to a lazy handoff
(`finite_total_rank_reported` false, finite-wave/rank fields null).
No failure returns a partial index, and a resource blocker preserves all
already sealed upstream certificate references.

At each channel producer boundary, construct the complete source-resolved
amplitude AST once, freeze it, and store one
`su3-module9-channel-amplitude-authority` in the runtime fragment catalog. A
compact channel row stores only the ordered assignment, finite/lazy skeleton,
RFC 6901 pointer, term count, authority label, lazy-generator fingerprint,
and observable-reference ASTs. Rates, branching
fractions, neutral-kaon combinations, ratios, and repeated measurements all
refer to this authority. Each rate or spin-response reference additionally
binds the current Module 8 handoff, spin-response authority, kinematic
dictionary, and channel-local physical stabilizer.

Build an immutable channel-ID lookup when the index closes. Without a
`wave_key`, `query_channel(...)` performs a constant-time lookup of the compact
row and returns its
pointers, counts, fingerprints, and observable reference ASTs. It does not
read or reconstruct the amplitude fragment, rescan unrelated catalogs, or
materialize observables. Its closed query envelope contains only commitments
and references, never the channel object or amplitude AST. A query carrying a
`wave_key` delegates directly to `materialize_wave(...)`.

Wave materialization validates one canonical key and returns one deterministic,
transient `su3-module9-materialized-channel-wave` containing the authority
fingerprints, barrier-dressed physical partial-wave AST, and full
kernel-times-wave amplitude AST. A finite request reads its sealed fragment; a
lazy request reads only that fragment and invokes the same-run Module 8
materializer for the selected legal key. Neither path mutates the index.

The compact channel row deliberately stores only the lazy skeleton and
generator fingerprint. It has no `wave_family.wave_generator` field. In a live
current run, the immutable key-grammar authority is available at
`index["runtime_context"]["module8_handoff"]["spin_basis"]["wave_generator"]`.
A caller that needs one arbitrary legal lazy wave reads that generator header,
constructs a complete `jacobi_ls` key satisfying its daughter-count, Jacobi
tree, orbital/spin triangle, total-J, multiplicity, and source-permutation
rules, and calls `materialize_wave(index, channel_id, wave_key)`. This is an
authority read, not Module 8 re-execution. Never infer an inline generator from
the compact channel skeleton, and never rerun Modules 0--8 merely to recover a
key grammar already sealed in the same-run index.

Explicit `{channel_id, wave_key}` requests may populate only the immutable,
content-addressed current-run `runtime_context.materialization_cache`; it is
independent of every channel `wave_family`, never writes back to a channel,
and never changes the scientific index fingerprint. Reject a bare wave key
instead of broadcasting it across channels.

## 1. Inputs and separation of responsibilities

Use only the validated `flavor_spec` and `spin_kinematics` from the closed
envelope. Construct both handoffs internally and keep them
`in_memory_current_run_only`.

The flavor handoff must contain:

- ordered external slots and component-registry fingerprints;
- source-sector keys, including the canonical operator-record fingerprint,
  operator source, CKM/Wilson provenance, Hamiltonian irrep and multiplicity,
  trace/nonet sector, and coefficient namespace;
- exact post-KPW contraction ASTs;
- physical Hamiltonian components;
- graph-local KPW support and its validation certificate; and
- identical-particle groups before a physical permutation projection.

The Module 8 handoff must contain:

- canonical wave IDs and human-facing wave symbols;
- reduced-amplitude slots;
- exact spin-angular kernel ASTs;
- separate threshold/barrier-factor ASTs;
- declared internal-variable dependencies; and
- the complete permutation action on coordinates, helicities, and the wave
  basis.

Reject caller-supplied `lorentz_sectors` or `partial_wave_sectors` in the
flavor input; Module 8 derives the spin and wave information independently.
Reject any internally constructed Module 8 object containing IRA,
TDA, KPW, Hamiltonian, CKM/Wilson, channel-map, report-path, or
persisted-answer fields.

### 1.1 Slot action, physical identity, and the flavor--spin boundary

Keep two authorities disjoint:

- `slot_permutation_authority` is the complete action on exchangeable ordered
  field slots. For three `P8` slots it contains all six elements of (S_3),
  irrespective of whether a selected component channel contains zero, two, or
  three equal physical particles. It acts synchronously on flavor component
  assignments, momenta, Jacobi coordinates, helicities, spin frames, wave
  keys, flavor terms, and KPW support. It is stored once and channels refer to
  action IDs; it is neither a statistics projector nor a rate divisor.
- `physical_identical_stabilizer` is derived separately for every normalized
  physical component channel from canonical registry component IDs. Its order
  is (1,2,6) for three all-distinct, two-equal, and three-equal components,
  respectively. The rate divisor is this stabilizer order and is applied once
  in the rate prefactor, never in the amplitude or phase-space measure.

Before enumerating a component channel, compare the flavor and Module 8
branches field by field: parent ID, parent component-resolution state, ordered
daughter IDs, list/slot positions, particle versus antiparticle assignment,
charge, baryon number, strangeness, charm/bottomness, net flavor, registry
keys/fingerprints, exchangeable-slot membership, and the complete physical-
identical group ID/component/statistics/ordered-slot partition. Deferred
component bindings are non-comparable sentinels, not guessed particles. Any
mismatch returns a typed `contract_validation_blocker`; a physical-identical
partition mismatch uses `physical_identical_membership_mismatch`. Seal the successful check as
`su3-module9-flavor-spin-identity-boundary-certificate`; downstream stages
validate only its schema, fingerprint, and authority references.

## 2. Ordered flavor template

Derive a private ordered-slot branch from the authoritative process
specification. Preserve the original final-particle order, but temporarily
remove the identical-particle quotient while running the ordinary IRA, TDA,
rank, and graph-local KPW machinery. Record the removed permutation groups and
the authoritative-spec fingerprint. Never replace or mutate the public
flavor input or the private Module 8 run.

Carry exact contraction data forward. A basis term is valid only when every
factor refers to a declared tensor, every endpoint occurs exactly once, and
each dummy label appears once upstairs and once downstairs. LaTeX is a
rendering of this AST and is never parsed back into physics data.

For every source sector, bind the post-KPW IRA basis to that source's physical
Hamiltonian components and independent coefficient namespace. Structural
basis reuse across operator sources is a cache optimization only; it must not
merge CKM/Wilson factors or reduced coefficients.
Carry each basis element's exact post-KPW TDA origin (topology class, graph
panel and TDA basis label) into `reduced_coefficient_origins` of the shared flavor
authority. Module 7's tree-first pivot ordering makes its tree-origin prefix
the complete tree-only image used by Module 11.
The final physical-source quotient is already sealed at Module 7. Its
`global_parameter_basis` contains the independent columns and exact coefficient
relations for the superset, and the exact superset amplitude matrix from which
Module 11 takes each option's quotient. `reduced_coefficient_wave_support` and
`physical_parameter_reductions` are intermediate derivation authorities;
they are not extra fitting parameters. Materialization and finite-rank counts
use `global_parameter_basis.independent_wave_support`. Reuse Module 7's
component census and channel expansion instead of repeating contractions.

## 3. Physical-channel expansion

Substitute the machine component registry into each exact contraction AST.
Perform all Kronecker and Levi-Civita contractions exactly. Retain rational and
radical coefficients without floating-point conversion. Enumerate every
nonzero ordered physical channel and collect equal terms into the
source-resolved amplitude

$$
A_c
=
\sum_{\sigma,h,r}
\mathcal C_{c;\sigma h r}\,
\Xi_{\sigma h}(\mu)\,
a_{\sigma r},
\qquad
\Xi_{\sigma h}(\mu)
=
\lambda_{\sigma h}^{\rm CKM}C_\sigma(\mu).
$$

Each source \(\sigma\) is a color-definite Module 1 record
\(O_\pm^{(n)}=(Q_{2n}\pm Q_{2n-1})/2\), so \(C_\sigma=C_\pm^{(n)}=
C_{2n}\pm C_{2n-1}\), its CKM monomial is that of the literal pair, and its
reduced-coefficient namespace is derived from the \(O_\pm\) source ID with the
color sign retained. Its short-distance source authority is validated against
the Module 1 projection of that \(O_\pm\) record; the literal constituents are
provenance only.

With first-order SU(3) breaking an order-1 sector's AST also contains one
spurion factor `S`. Substitute its exact rows
\(\mathcal S^1{}_1=\mathcal S^2{}_2=1/\sqrt6\),
\(\mathcal S^3{}_3=-2/\sqrt6\) (`_spurion_rows`, the Module 1 spurion record,
fingerprint-checked per sector). Every AST term has exactly one `H` factor and
exactly as many `S` factors as its breaking order (at most one). The sector
key carries `breaking_order: 1` and a separate coefficient namespace, and the
channel amplitude is the sum \(A_c=A_c^{(0)}+A_c^{(1)}\) of both orders.

A repeated dummy label inside one tensor is an equality constraint on its
component indices; never implement it by overwriting a dictionary key. Apply
the exact Module 1 reconstruction projector when a canonical vector trace
irrep must fill the raw Hamiltonian slots retained by the AST. Match the
complete Hamiltonian variance signature, not only total tensor rank. For a
fixed triplet multiplicity direction, verify its exact symmetric/antisymmetric
component relation and reconstruct one canonical vector; never count the two
projector coordinates as independent physical sources. In particular, the
matrix singlet convention \(H(1)=\operatorname{Tr}H\) reconstructs as
\(H^i{}_j|_{\mathbf1}=\delta^i_jH(1)/3\).

Keep the following layers separate:

- the exact numerical SU(3) coefficient
  \(\mathcal C_{c;\sigma h r}\);
- the physical Hamiltonian component;
- the exact component-level CKM--Wilson monomial
  \(\Xi_{\sigma h}\);
- source-level CKM and Wilson provenance;
- the source-sector key; and
- the reduced coefficient ID.

Module 1 `value_terms` are authoritative for
\(\Xi_{\sigma h}\). A symbolic source can produce different CKM matrix
elements after its physical flavor components are substituted, so source-level
metadata alone is not the physical multiplier. Store each exact component
monomial as one machine factor and construct a closed multiplication AST

$$
\mathcal C_{c;\sigma h r}
\times
\Xi_{\sigma h}
\times
a_{\sigma r}.
$$

The CKM and Wilson provenance fields explain that monomial; they are not
additional multipliers. Never multiply both the component monomial and the
provenance strings. Factor one monomial outside a source-sector sum only after
exact equality has been proved for every term in that sum.

Re-derive the finite catalog of legal component CKM specializations from the
source CKM template, its declared symbolic transition labels, and their flavor
domains. Every Module 1 monomial must match exactly one entry, including its
operator-record fingerprint, Wilson coefficient, scale, scheme, and
executable AST. Source-global catalog membership alone cannot authorize a
specific component: compare Module 2 against the independent canonical
Module 1 projector and certify every projected tensor name, index tuple, and
exact value term. Carry this entry-specific projection authority with the
independently fingerprinted source catalog through ordered channel expansion,
wave lifting, and full permutation symmetrization. Validate the heavy source
records once when the generation authority is created; downstream stages
validate only the closed schema, fingerprint, and selected references. The
source-resolved multiplication AST contains the executable CKM--Wilson node
itself; its provenance object is retained alongside that AST and is never
interpreted as a second multiplier.

A declared flavor-domain label is allowed to leave the CKM template unchanged;
for example, more than one tensor component can carry the same short-distance
monomial.  In that case the legal catalog is the deduplicated exact set emitted
by Module 1.  Module 9 must still reconstruct that set and validate every typed
entry, but it must not add a stronger requirement that every domain label occur
textually in the CKM string.

Internal penguin or self-energy geometry does not define a CKM sector.
Penguin contractions of current-current operators retain those operators'
short-distance factors, whereas direct QCD- or electroweak-penguin insertions
retain their own operator-source factors. Visually identical graphs may
therefore contribute different \(\Xi_{\sigma h}\) and must remain separate.

Channel IDs must contain the ordered initial and final component assignments.
Do not discard a zero-dimensional source sector; retain it with an explicit
empty support record.

### 3.1 Once-only physical component census

Before zero filtering, enumerate the ordered external component universe once
and seal `su3-module9-physical-component-census-authority`. Its four
ordered partitions are mutually exclusive and exhaustive:

```text
external_quantum_numbers_not_closed
outside_declared_operator_source_domain
in_source_domain_theory_zero
in_source_domain_nonzero
```

The authority records the declared Q1--Q10 source-domain reference, registry
fingerprints, every ordered `component_ref`, and a partition certificate. It also normalizes permutation-related representatives
to one row containing a unique `physical_component_ref` and the complete
`member_ordered_component_refs` list.

Each normalized row also contains one producer-derived
`canonical_query_identity`.  It binds the canonical parent particle/component
and parent slot, plus the ordered visible daughter particle/component IDs and
daughter slot positions.  Module 9 derives this projection from the sealed
flavor--spin identity boundary, component registry, and the same slot orbit
used to form the normalized row; it never parses `physical_channel_id` or a
display string.  The projection is part of `physical_component_ref` and is
present for every classification, including theory-zero and outside-domain
rows.  Human-readable particle names remain derived rendering only.

Module 10 uses `physical_component_ref` as the network-query/disposition unit
and accounts for its ordered members through those references. When at least
one normalized row is `in_source_domain_nonzero`, only those rows are automatic
query targets; theory-zero rows remain audit records. When no nonzero row
exists, Module 10 pauses before transport and asks the user for the next search
scope, which must be sealed by a new Module 9 run before retrieval; it never
promotes a theory-zero row to an executable query. It must not rerun flavor
expansion or issue
duplicate searches for permutation-equivalent ordered representatives. The
ordered four-way partition remains sealed for theoretical coverage and
exact-zero auditing.

The compact Module 9 reference catalog supplied to Module 10 is issued from the
same live, deeply frozen channel index and its exact census object; Module 10
consumes it without re-checking or re-hashing it.

## 4. Partial-wave lifting

Validate the source-resolved flavor map once. For each Module 8 wave \(w\),
introduce a fresh reduced-coefficient namespace as a bijective namespace view:

$$
A_c^{(w)}(\xi)
=
\sum_{\sigma,h,r}
\mathcal C_{c;\sigma h r}\,
\Xi_{\sigma h}(\mu)\,
a_{\sigma r}^{(w)}(\xi).
$$

The corresponding physical wave is

$$
A_{c,w}^{\rm physical}(\xi)
=B_w(\xi)A_c^{(w)}(\xi),
$$

where \(B_w\) is the separately validated barrier factor. Assemble

$$
\mathcal M_c(\Omega,\xi)
=\sum_w K_w(\Omega,\xi)B_w(\xi)A_c^{(w)}(\xi).
$$

The spin-angular kernel \(K_w\) must not contain the barrier factor or a free
flavor coefficient.

Two waves may share a `shared_flavor_map_id` only when all of the following
are identical:

```text
source-sector key
ordered flavor-template fingerprint
KPW-support fingerprint
total identical-particle permutation action
```

Equal ranks, equal displayed wave letters, or equal numbers of coefficients
are not sufficient. Shared flavor geometry never creates a numerical,
phase, normalization, or proportionality relation between the two
partial-wave coefficient namespaces.

Store finite Module 8 wave metadata once in one global wave catalog. A
channel-wave row stores only its wave ID, flavor-geometry reference, and
namespace-view IDs; do not put Module 8 metadata or source-resolved flavor terms
into every channel-wave row. Validate the structural namespace substitution
rule once per compatibility block, not once per wave. Expand and seal each
complete channel expression once at the channel-amplitude producer boundary;
ordinary query returns only its reference. Finite materialization reads that
sealed expression. Build each finite permutation piece once and share it between
the channel-wave sum and the ordered external-state projection fragments, keeping
the original addend order. Do not reconstruct it for the second view.

Store each permutation action once in a global wave-action authority. A
symmetrization addend retains only the ordered-channel ID, statistics sign,
slot/frame pullbacks, selected flavor-geometry ID, and action ID. Never copy
finite wave records, lazy generators, or complete action records into each
channel-by-permutation addend.

For the declared finite multibody model, lift the sealed Module 8 waves and
report their finite rank within that approximation. A general Jacobi tower is
an internal construction, not the public model's completeness claim.

During internal Jacobi construction, materialize a requested key, then derive and
validate:

```text
wave_id and standard partial-wave symbol
complete Jacobi coupling key and parity
threshold/barrier AST
spin-angular kernel AST
internal-variable dependency AST
full permutation and spin-frame action
independent reduced-coefficient namespace
lifted flavor-amplitude AST
physical-wave AST
complete amplitude-term AST
```

Require the materialized term to have the exact form

$$
\mathcal M_{c,w}
=
K_w(\Omega,\xi)B_w(\xi)
\sum_{\sigma,h,r}
\mathcal C_{c;\sigma h r}
\Xi_{\sigma h}(\mu)
a_{\sigma r}^{(w)}(\xi).
$$

For a lazy handoff, keep the complete amplitude as a lazy formal sum over the
generator; a materialized subset is a query result, not a truncation and not
evidence for a finite total rank.

## 5. Identical-particle projection

Apply statistics only after flavor and spin data have been combined:

$$
\mathcal M_{\rm phys}
=\sum_{\pi\in G_{\rm slot}}\epsilon_{\rm stat}(\pi)
\mathcal M(\pi\!\cdot p,\pi\!\cdot\lambda,\pi\!\cdot f).
$$

Transport every term to the common spin frame defined by Module 8 before
addition. The default convention is the unnormalized permutation sum and
exactly one channel-specific physical-stabilizer divisor in the rate. The
complete slot group and the physical stabilizer coincide only when every slot
component is identical. Never use the full slot-group order as the divisor for
an all-distinct or partly identical channel, and never apply a normalized
projector and the same divisor again.

For the finite basis, compose Module 8's exact recouplings once per full slot
action into $T_{vw}(\pi)$, defined by
$K_w(\pi\cdot x)=\sum_vK_v(x)T_{vw}(\pi)$.
Use the target wave's unchanged common-frame kernel with the source wave's
coefficient namespace. This matrix already includes the slot pullback: applying
the helicity transport again would count the exchange twice. Store these exact
matrices in the current-run wave authority for Module 11, including non-diagonal
mixing and noncommuting generator words. Freeze the common kernel subtrees once
and reuse a geometry's lifted source terms within each channel.
The target-to-source slot composition is $(p\circ q)_i=p_{q_i}$, and
$T(p\circ q)=T(p)T(q)$; append generators on the right in the same word order.

Before projecting, build one typed equivariant-action certificate. Graph-local
KPW mutates source-internal support, but its deletion predicate also reads the
incidence relation that says which line enters which final hadron. The
identical-particle action must therefore be a complete whole-particle
relabeling: member slots and tensor bindings form a bijection, identical-group
component dictionaries agree, and the induced incidence relation is
bijective. Under these conditions the KPW deletion predicate is equivariant
under the external relabeling.

Bind every source-sector support fingerprint to its current
`kpw_application_mode`, case-group fingerprint, Hamiltonian-pair projector,
and local graph audit. Treat each removed-panel record as a closed panel
aggregate and bind the complete closed list of its orientation-local deletion
predicates; require its before count to equal that list length, its after count
to vanish, and both the panel and every listed orientation to be removed. Bind
every identical group to its member IDs, final
positions, tensor registry, complete permutation count, statistics, and
exchange sign. Store one closed
`su3-module9-kpw-generator-covariance-certificate` certificate with a
current-policy typed proof for every adjacent permutation generator and every
source sector at ordered-template generation. Reject unknown policy,
graph-audit, predicate, or removed-panel fields. Downstream stages reuse only
its fingerprint and authority references. Never rerun Module 7/KPW or construct
a second full channel map for this certificate. Any failure returns
`needs_rule_update`.

## 6. Angular and polarization observables

Angular and density-response references name the separate Module 8 authority
`authority:module8_observable_definitions`, bound to the same handoff fingerprint;
Module 9 neither waits for nor fingerprints it. Module 9 does not derive or
rename them again; Module 10 projects their experimental definitions separately
from the channel amplitude references. A mode with four or more final-state particles
has no angular or density-response reference, only the rate, total-rate and
branching-fraction references ([four-body scope](module8-spin-kinematics.md#four-body-scope)).

Construct symbolic rates and density matrices from the complete physical
amplitude, not from the reduced flavor map alone. Preserve the parent density
matrix and trace only the explicitly unobserved daughter-spin labels. Validate
Hermiticity, positive semidefiniteness, and trace normalization.

Define the invariant phase-space measure and channel rate by

$$
d\Phi_n
=
(2\pi)^4\delta^{(4)}\!\left(p_i-\sum_{a=1}^{n}p_a\right)
\prod_{a=1}^{n}\frac{d^3\mathbf p_a}{(2\pi)^3\,2E_a},
\qquad
E_a=\sqrt{m_a^2+\lvert\mathbf p_a\rvert^2},
$$

$$
d\Gamma_c
=
\frac{1}{2M_iS_{\rm id}}
\operatorname{Tr}\!\left[
\rho_i\mathcal M_c\mathcal M_c^\dagger
\right]d\Phi_n,
\qquad
\Gamma_c=\int d\Gamma_c,
\qquad
\mathcal B_c=\frac{\Gamma_c}{\Gamma_{\rm total}}=\tau_i\Gamma_c.
$$

Use one statistics divisor
\(S_{\rm id}=|\operatorname{Stab}(c)|=\prod_g n_g!\), where the groups
contain only actually identical canonical physical components in channel
\(c\). Represent it by one explicit stabilizer-reference node in each rate
AST. The amplitude and invariant phase-space measure contain zero such nodes.
For two bodies,

$$
d\Phi_2=\frac{q}{16\pi^2M_i}\,d\Omega,
\qquad
\frac{d\Gamma_c}{d\Omega}
=
\frac{q}{32\pi^2M_i^2S_{\rm id}}
\operatorname{Tr}\!\left[
\rho_i\mathcal M_c\mathcal M_c^\dagger
\right].
$$

For a declared complete chart \((\Omega,\kappa)\), return the angular
distribution as the symbolic density

$$
W_c(\Omega,\kappa)
=
\frac{d\Gamma_c}{d\Omega\,d\kappa},
$$

including its exact phase-space Jacobian and all retained spin labels.
Do not integrate out any declared \(\Omega\) or \(\kappa\) variable in the
default channel index.

Express every event-dependent momentum and energy through external masses and
the declared internal invariants. For each binary Jacobi cluster
\(X\to A+B\), use

$$
q_X
=
\frac{\lambda^{1/2}(s_X,s_A,s_B)}{2\sqrt{s_X}},
\qquad
E_A^{(X)}
=
\frac{s_X+s_A-s_B}{2\sqrt{s_X}},
\qquad
E_B^{(X)}
=
\frac{s_X+s_B-s_A}{2\sqrt{s_X}},
$$

with \(s_i=m_i^2\) for an external particle, \(s_{\rm root}=M_i^2\), and
\(\lambda(x,y,z)=x^2+y^2+z^2-2xy-2xz-2yz\). Construct four-momenta by the
declared rotations and boosts along the Jacobi tree. External masses alone do
not determine a multibody event; never replace the internal invariants by
unspecified numerical momenta.

Store both the direct exact AST above and the exact recursive factorization

$$
d\Phi_n
=
\left[\prod_{r=2}^{n-1}\frac{ds_r}{2\pi}\right]
\left[\prod_{\text{Jacobi vertices }X}d\Phi_2(X\to A+B)\right],
$$

with the coupling-order-dependent nested ranges

$$
\left(\sum_{a=1}^{r}m_a\right)^2
\le s_r\le
\left(\sqrt{s_{r+1}}-m_{r+1}\right)^2.
$$

Here the \(m_a\) ordering is the declared Jacobi coupling order, not
necessarily the public daughter-slot order.
Retain every binary rest frame, active-\(ZYZ\) rotation, Jacobi direction,
and the left/right Lorentz boosts needed to reconstruct the physical
four-momenta.

Use a standard Lee--Yang triple only for a genuine two-physical-amplitude
system. The \(S\) and \(P\) entering it are the channel-specific,
barrier-dressed physical partial waves reconstructed from
`channel_physical_partial_wave_ast`, not the bare reduced coefficients. At a
fixed internal point with nonzero intensity, require

$$
\alpha^2+\beta_{\rm LY}^2+\gamma^2=1.
$$

For a phase-space region, first integrate the unnormalized bilinears

$$
A=\int d\mu\,|S|^2,\qquad
B=\int d\mu\,|P|^2,\qquad
Z=\int d\mu\,S^*P,
$$

and only then normalize. Require

$$
\bar\alpha^2+\bar\beta_{\rm LY}^2+\bar\gamma^2\leq1.
$$

Equality after integration is a rank-one special case, not a default. A
system with more independent amplitudes must return its full Gram matrix,
density matrices, helicity fractions, phases, or completely positive spin
response rather than a mislabeled Lee--Yang triple.

For every channel return the parent density, unnormalized and normalized
joint daughter-spin density, each requested reduced density matrix, the
final-helicity Gram matrix
\(\mathcal M\rho_i\mathcal M^\dagger\), and the distinct parent-space response
\(\mathcal M^\dagger\mathcal M\), together with normalized helicity fractions
and relative phases.

## 7. Validation, transient optimization, and failure gates

Template construction, channel expansion, same-run wave lifting,
symmetrization, and observable assembly remain private current-run stages.
Each scientific object is built once at its producer boundary. Small inputs
and content-addressed IDs (component refs, compatibility blocks, wave keys) keep
their deterministic fingerprints. Large outputs (channel map, flavor-lift
authority, lifted map, physical amplitudes, channel amplitude authorities and
their terms) are not hashed: each carries a label derived from its inputs
(template, channel ID, lifted map), and per-term or whole-object seals that
nothing reads are not computed. Downstream stages consume each object without
re-validating, re-hashing or authenticating it, and never run serial and
parallel copies for comparison. An observable reference reads the amplitude
authority's label and pointer.

Construct every source-resolved channel amplitude once. Ordinary queries never
scan unrelated channels or rerun flavor expansion, spin lifting, observables, or
validation. Wave materialization reads only the selected channel and key.

Stage diagnostics, worker count, and monotonic timing checkpoints are
operational and excluded from scientific fingerprints. Ordered pool results
are merged once in input order. Export uses the immutable runtime snapshot; it
does not replay Modules 0--8 or deep-copy the opaque Module 8 handle.

Within one run, implementations may precompile immutable contraction-term
plans, weighted permutation images, row-operation transcripts, label sets,
compatible-join indexes, and complete join orders, and may reuse them across
the already-declared samples and finite fields. They may apply one exact
finite-field elimination to a matrix of right-hand sides instead of equivalent
scalar solves, share immutable authority subtrees until the final freeze, and
reuse already-issued fingerprints instead of canonicalizing the same sealed
tree again. A run-local cache key must contain every scientific compatibility
input used by the original construction.

These are transient structural plans, never scientific-result caches. They
must not remove or reorder a prime, sample, panel, orientation, source, graph,
component, wave, or term; change a public field, exact value, authority,
fingerprint, or merge order; or survive the current run. Compare the optimized
primitive once with its unbatched exact construction on generic,
answer-independent cases that include dependent columns, zero rank, and failed
containment. Do not repeat a full scientific run as a confidence pass.

Withhold the index and return the public typed failure when:

- an exact contraction AST is missing, malformed, or inconsistent with its
  rendered tensor;
- a component registry is unavailable or violates trace, symmetry,
  normalization, transpose, or mixing rules;
- a source-sector key, CKM/Wilson factor, multiplicity embedding, or KPW
  support is lost;
- a wave lacks an independent reduced namespace or a complete permutation
  action;
- KPW and the identical-particle action do not commute;
- a density matrix or observable fails its algebraic checks; or
- a direct multibody result changes or fails to declare its chosen finite model.

Module 9 stores no process-specific conclusion. Serialize a current result
only on an explicit machine-output request, and never into the skill, a
fixture, a cache, or an example.
