# Module 8 Spin--Kinematics, Partial Waves, and Angular Distributions

Module 8 is the standalone spin--kinematics branch of this skill. It derives
amplitudes within the declared wave model, angular distributions, spin-density matrices, and the
applicable Lee--Yang or generalized polarization observables from the declared
external spins, intrinsic parities, masses, particle ordering, and phase-space
coordinates.

Module 8 is independent of Modules 0--7. It does not consume an SU(3)-flavor
Hamiltonian, amplitude, IRA basis, TDA graph, or KPW relation. It may carry a
registry-bound particle/component identity solely for later boundary checks;
that identity is not a flavor expansion. If a user
requests both flavor and spin analyses, run the two branches independently and
state explicitly which coefficients belong to flavor and which belong to a
Lorentz, helicity, or partial-wave amplitude.

The public run/query surface remains:

```python
module8_run = run_module8(spin_input)
machine_result = query_module8(module8_run)
materialize_jacobi_wave(module8_run, wave_key)
```

The initiating main binds the private [current-run interpretation](#current-run-main-interpretation)
around the run entry; the run seals its construction, issues that interpretation without
waiting, and returns the handle. The definitions are sealed later as a separate authority.

`module8_run` is an opaque live handle. Reject mappings, serialized or copied
handles, and caller-provided handoffs. `query_module8` looks up the same
live handle and returns a detached `su3-module8-machine-result`; that result is
an informational copy whose mutation has no effect, cannot be replayed as
input, and is never a persistent handoff. It contains the complete finite machine
result: the two-body LS waves, or the multibody `inner_jacobi_s_wave` waves.
The multibody waves are constructed internally from the Jacobi generator once.
The integrated pipeline prepares this construction at Module 7's end for the
joint IRA/TDA physical-wave quotient; Module 8 reuses the same live handle.
`materialize_jacobi_wave` reads a retained key from the live finite basis and
returns a detached `su3-module8-materialized-jacobi-wave` record. Its finite
`permutation_recoupling` gives `wave_id_order` and the already sealed generator
matrices. It does not rebuild a kernel or expand a new wave outside this model.

## Contents

1. Scope and required input
2. Fixed conventions
3. Exact kinematics
4. LS-first derivation workflow
5. Two-body amplitudes and observables
6. Direct three-body and multibody amplitudes
7. Notation selection and literature index
8. No-conclusion retention and validation

## 1. Scope and required input

Require the following physics input before deriving a mode:

- the ordered decay mode and whether the process is direct or includes a
  separately requested analyzer decay;
- the parent and daughter spins \(J_i,s_a\), intrinsic parities
  \(\eta_i,\eta_a\), and symbolic masses \(M,m_a\);
- canonical registry bindings for the parent and every ordered daughter,
  including particle/antiparticle assignment and component identity when it is
  already resolved;
- every exchangeable same-field slot group and its Bose or Fermi convention,
  separately from any physical-identical group already proved by canonical
  component IDs;
- the parent density matrix or polarization state, with the unpolarized state
  used only when no preparation is specified;
- which daughter spins are observed, traced over, or analyzed by a secondary
  decay;
- for a multibody mode, any user-selected internal phase-space coordinates
  and ranges; when none are supplied, choose and declare a deterministic
  complete Jacobi chart, its ranges, and its body-frame convention.

Use the current `su3-module8-spin-kinematics-input` schema for exchangeable
multiplet slots.
It contains `exchangeable_slot_groups`, `physical_identical_groups`,
`identical_particle_resolution`, and the closed
`su3-module8-particle-identity-bindings-input`.  Resolution is either
`resolved_in_spin_input` or `deferred_to_component_expansion`.  In the latter
case the physical-identical list is empty and Module 9 determines each channel
stabilizer after component expansion.  Reject every former versioned input and
the obsolete `identical_groups` field; no compatibility reader is retained.
All daughter slots bound to the same canonical registry multiplet form one
complete exchangeable group; omitting only some of those slots is a contract
failure.  Thus three (P_8) slots necessarily produce the complete (S_3)
authority.

For a standalone Module 8 run, declare each exchangeable or
physical-identical group by `group_id` and slot IDs and pass it through the
installed private `_build_spin_kinematics_input` producer.  That producer
converts slot IDs to ordered integer positions and derives the closed
`boson`/`fermion` value from the parity of `spin_twice`.  The caller must not
supply a free-form statistics label.  In an integrated Module 9 run, the
harness supplies only the closed spin declaration; Module 9 invokes this
producer itself from the single Module 0 registry and flavor slot authorities.

The closed current input uses `parent_density` plus one ordered
`daughter_spin_roles` entry for every daughter. A role is exactly `observed`,
`traced`, or `analyzed`. An analyzed role must carry one closed secondary-decay
contract: analyzer and decay IDs, a right-handed frame with explicit (x,y,z)
axes, and named helicity amplitudes with
`integrate_bilinears_then_normalize`. An analyzer on any other role is an
error. The runtime converts this declaration into the sealed
`su3-module8-measurement-kernel-authority`: a parent density-matrix AST,
ordered daughter operations, secondary-decay analyzer Gram-matrix ASTs, the
phase-space region, one statistics-divisor reference, and a fingerprint. A
string label is never accepted as a measurement kernel.

The measurement portion of the current input has this closed shape (repeat the
role record in physical daughter order):

```yaml
parent_density:
  kind: unpolarized | symbolic_general
  density_id: <optional symbolic namespace; deterministic default rho_parent>
daughter_spin_roles:
  - slot_id: <ordered daughter slot ID>
    role: observed | traced | analyzed
    analyzer:                         # required only for analyzed
      analyzer_id: <current-run ID>
      secondary_decay_id: <declared secondary process ID>
      axes:
        frame_id: <frame ID>
        z_axis: <axis definition>
        x_axis: <axis definition>
        y_axis: <axis definition>
        handedness: right_handed
      amplitude_contract:
        kind: secondary_decay_helicity_amplitudes
        amplitude_symbols: [<one or more unique symbols>]
        normalization: integrate_bilinears_then_normalize
```

For a standalone Module 8 run, when Module 0 supplies the normalized component registry, construct
`particle_identity_bindings` with
`_build_particle_identity_bindings_input(...)`. Do not copy registry binding
records directly: the registry's entry-level `fingerprint` is projected to the
closed Module 8 field `registry_fingerprint`, while wrapper fields such as
`stage` are not part of a particle binding. For `observed` and `traced` roles,
omit the `analyzer` key entirely; JSON `null` still means that the forbidden key
is present.

For a standalone run, use the lower-freedom
`_build_spin_kinematics_input(...)` producer. Declare exchangeable and physical
groups by slot ID; it converts them to the integer daughter positions required
by the closed schema, derives statistics from `spin_twice`, builds the identity
bindings, and constructs the complete current input once.  Supply one explicit
role per ordered daughter.  The producer rejects unknown keys and an analyzer
on any non-analyzed role; it does not silently repair either.  Do not hand
assemble the Module 8 JSON.  An integrated Module 9 driver instead supplies
the smaller spin declaration and never sees these derived fields.

`phase_space_chart.kind` is either the applicable deterministic default or
`user_selected_complete`. The user-selected branch must give the complete
(3n-7) internal-coordinate list (zero for two-body), the two- or three-angle
overall orientation, an ordered range record for every coordinate, a body
frame, and the Jacobi coupling order. Range records state a fixed, periodic,
or nested-kinematic interval and endpoint policy. Default charts generate and
seal these same records deterministically; defaults are declared output, not
hidden conventions.

A user-selected range record contains exactly `coordinate_id`, `range_kind`
(`fixed_interval`, `periodic_interval`, or `kinematic_nested`), `lower`,
`upper`, and `endpoint_policy` (`closed`, `left_closed_right_open`, or
`kinematic_boundary`). Its ordered IDs must equal the internal-coordinate IDs
followed by the overall-orientation IDs.

The supported primary-decay scope is a direct amplitude without explicit resonances:
complete LS waves for two bodies, and the declared `inner_jacobi_s_wave`
approximation below for more bodies. Module 11 takes the reduced amplitudes
constant over phase space. This is a finite dynamical model, not a completeness
claim for a general multibody decay. An explicitly declared daughter analyzer decay is
allowed only as a separate normalized density-matrix measurement kernel, with
its own axes and amplitudes; it does not alter the primary amplitude basis and
does not introduce a propagator or line shape there. A physical cascade,
resonance or isobar model inside the primary amplitude, a propagator, a line
shape, or a different truncation model is outside the reviewed Module 8
contract. If one is requested, return `unsupported_scope` with a
`physics_blocker` and wait for a separately reviewed extension.

Do not infer a numerical momentum, energy, invariant mass, helicity, or
dynamical amplitude from particle names. A fixed two-body mass set determines
the daughter energies and momentum magnitude, but not a decay direction or
spin state. For \(1\to n\), \(n\geq3\), the external masses do not determine a
phase-space point. Require \(3n-7\) internal variables in addition to the three
Euler angles specifying the overall orientation.

If the requested spins, parities, or particle assignment are insufficient to
define the amplitude, stop with `physics_blocker` and name the missing input.
Choose the deterministic standard Jacobi chart when coordinates are omitted.
Ask for an ordering or analyzer choice only when inequivalent choices
materially change the requested physics. Do not repair a genuine ambiguity by
copying a formula for a nominally similar decay.

## 2. Fixed conventions

Use natural units and declare

\[
g_{\mu\nu}=\operatorname{diag}(1,-1,-1,-1),\qquad
\epsilon_{0123}=+1.
\]

Use the Jacob--Wick helicity convention, Condon--Shortley
Clebsch--Gordan coefficients, and active \(ZYZ\) rotations

\[
R(\alpha,\beta,\gamma)=R_z(\alpha)R_y(\beta)R_z(\gamma).
\]

Define every daughter helicity along that daughter's own momentum. For a
two-body aligned amplitude, put ordered particle 1 along \(+\hat{\boldsymbol
z}\) and particle 2 along \(-\hat{\boldsymbol z}\), and define

\[
\lambda=\lambda_1-\lambda_2,\qquad |\lambda|\leq J_i.
\]

State the phases of spinors and massive-vector polarization vectors before
evaluating a covariant amplitude. A one-particle helicity rephasing may change
individual rows of a basis transformation, but it may not change its rank,
rates, density-matrix spectra, or fully contracted observables.

For a spin-\(3/2\) daughter use a Rarita--Schwinger vector--spinor

\[
u^\mu(p,\lambda)=
\sum_{\lambda_v,\lambda_s}
\langle 1\lambda_v,\tfrac12\lambda_s\mid\tfrac32\lambda\rangle
\epsilon^\mu(p,\lambda_v)u(p,\lambda_s)
\]

and verify

\[
(\slashed p-m)u^\mu=0,\qquad
p_\mu u^\mu=0,\qquad
\gamma_\mu u^\mu=0.
\]

With the declared metric, verify the spin sum

\[
\sum_{\lambda=-3/2}^{3/2}
u_\mu(p,\lambda)\bar u_\nu(p,\lambda)
=-(\slashed p+m)
\left[
g_{\mu\nu}
-\frac13\gamma_\mu\gamma_\nu
-\frac{2p_\mu p_\nu}{3m^2}
+\frac{p_\mu\gamma_\nu-p_\nu\gamma_\mu}{3m}
\right].
\]

Use the corresponding symmetric tensor--spinor construction for a requested
higher spin. If that representation and all subsidiary constraints cannot be
constructed, return `physics_blocker`.

## 3. Exact kinematics

For every two-body decay \(X(M)\to1(m_1)+2(m_2)\), define the Källén function
only by

\[
\lambda_{\mathrm K}(x,y,z)
=x^2+y^2+z^2-2xy-2xz-2yz
\]

and give the substitution-ready mass formulas

\[
q=\frac{\sqrt{\lambda_{\mathrm K}(M^2,m_1^2,m_2^2)}}{2M},
\qquad
E_1=\frac{M^2+m_1^2-m_2^2}{2M},
\qquad
E_2=\frac{M^2+m_2^2-m_1^2}{2M}.
\]

Write the parent-rest-frame four-vectors explicitly. Define every derived
velocity, boost, scalar product, polarization vector, and threshold factor in
terms of these quantities and then in terms of masses.

When useful, define

\[
Q_\pm=(M\pm m_1)^2-m_2^2=2M(E_1\pm m_1),
\qquad
\beta_a=\frac{q}{E_a},
\qquad
\gamma_a=\frac{E_a}{m_a}.
\]

Keep the Lee--Yang symbol \(\beta_{\mathrm{LY}}\) distinct from every
kinematic velocity \(\beta_a\). Helicity labels \(\lambda_a\) are discrete
spin quantum numbers and are never mass-derived quantities.

For a direct multibody decay, select one explicit Jacobi coupling tree only as
a complete coordinate and angular-momentum basis. It is not a physical decay
chain. Define all cluster invariant masses, helicity or Jacobi angles, signed
azimuths, physical ranges, boost directions, and rotation matrices. Reconstruct
every final four-vector and verify

\[
p_i^2=m_i^2,\qquad p_X=\sum_i p_i.
\]

If the user does not select a chart, use the ordered left-associated tree
\(K_r=p_1+\cdots+p_r\), \(r=2,\ldots,n-1\), with recursive two-body splittings
\(K_{r+1}\to K_r+p_{r+1}\), with the exchangeable (identical-particle) groups first (largest first), then the other
mesons, then the remaining daughters, each in declared slot order (`_default_coupling_order`). Use the \(n-2\) cluster masses
\(s_r=K_r^2\) and a deterministic set of \(2n-5\) body-frame angles after
factoring out the three overall Euler angles. Fix the first decay direction as
the body \(z\) axis and the first non-collinear subsequent decay plane as the
positive \(xz\) half-plane. Declare invariant-mass boundaries from the nested
two-body Källén inequalities, polar ranges \(0\leq\theta\leq\pi\), and signed
azimuth ranges \(-\pi<\phi\leq\pi\). This gives exactly \(3n-7\) internal
variables at generic phase-space points. Treat collinear frame singularities
as coordinate endpoints, not as lost physical amplitudes.

State which quantities are not mass determined. These include phase-space
coordinates, parent polarization, complex amplitudes, relative phases, and
Lee--Yang or generalized polarization parameters.

## 4. LS-first derivation workflow

Always derive in the order

\[
J_i^{P_i},\ \{s_a^{\eta_a}\}
\longrightarrow
\text{allowed coupled-spin and orbital channels}
\longrightarrow
H_{\boldsymbol\lambda}
\longrightarrow
\text{covariant coefficients}
\longrightarrow
\text{angular observables}.
\]

For two bodies:

1. Couple \(s_1\) and \(s_2\) to every allowed total spin \(S\).
2. Retain every orbital momentum \(L\) satisfying
   \(\lvert L-S\rvert\leq J_i\leq L+S\).
3. Assign threshold behavior \(q^L\).
4. Classify a channel as parity conserving when

   \[
   \eta_i=\eta_1\eta_2(-1)^L
   \]

   and parity violating otherwise. Weak decay retains both classes.
5. Construct every aligned helicity amplitude from the physical partial waves:

   \[
   H_{\lambda_1\lambda_2}
   =
   \sum_{L,S}
   \sqrt{\frac{2L+1}{2J_i+1}}\,
   \langle L0,S\lambda\mid J_i\lambda\rangle
   \langle s_1\lambda_1,s_2(-\lambda_2)\mid S\lambda\rangle
   A_{LS}.
   \]

   This \(A_{LS}\) notation is permitted only in this master identity. In every
   mode-specific displayed result replace it by the physical wave names
   \(S,P,D,F,\ldots\), with spectroscopic labels when multiplicity requires
   them.
6. Print the complete analytic \(LS\leftrightarrow H\) matrix and inverse.
   Prove its rank at a generic physical kinematic point.
7. Enumerate a complete on-shell covariant basis. Substitute explicit
   spinors, vector polarizations, or Rarita--Schwinger tensor--spinors to obtain
   \(H\), and then project to the pure \(LS\) basis. Do not infer a wave or a
   parity sector from a coefficient letter, the position of \(\gamma_5\), or
   an analogy with another spin assignment.

At \(q=0\), higher-\(L\) amplitudes vanish through their angular-momentum
barriers. Treat that endpoint behavior separately from the generic basis
dimension and generic full-rank proof.

Keep the reduced coefficient and the physical partial wave as distinct
objects:

\[
A_w^{\rm physical}(\xi)=B_w(\xi)\,\widehat A_w(\xi).
\]

Here \(B_w=q^L\) for two bodies and
\(B_w=\prod_{r=1}^{n-1}q_r^{\ell_r}\) for a declared Jacobi tree. This is only
the angular-momentum threshold factor; it is not a Blatt--Weisskopf factor,
form factor, or line shape. The \(LS\leftrightarrow H\) relation uses the
physical waves. Attach the barrier exactly once, so it may not also occur as
an explicit factor inside the spin-angular kernel.

Give each wave a machine identity derived from its complete coupling key,
independent of its display symbol. A two-body key contains \(J,L,S\) and the
coupling multiplicity. A direct-multibody key contains the Jacobi-tree
identifier, every \(\ell_r\), the complete orbital- and spin-coupling paths,
\(J\), permutation sector, and multiplicity. Encode half-integer quantum
numbers as twice-integers in machine records. Symbols such as \(S,P,D,\ldots\)
remain display labels and never determine identity.

## 5. Two-body amplitudes and observables

For a parent density matrix \(\rho_{mm'}\), write the complete rotated
two-body amplitude

\[
\mathcal M_{m;\lambda_1\lambda_2}(\phi,\theta)
=D^{J_i*}_{m,\lambda_1-\lambda_2}(\phi,\theta,0)
H_{\lambda_1\lambda_2}.
\]

Use

\[
\frac{d\Gamma}{d\Omega}
=\frac{q}{32\pi^2M^2S_{\rm id}}
\sum_{m,m',\lambda_1,\lambda_2}
\rho_{mm'}\,
\mathcal M_{m;\lambda_1\lambda_2}
\mathcal M^*_{m';\lambda_1\lambda_2}
\]

with the normalization convention declared for the current derivation. Derive the total
width, the unpolarized limit, every requested reduced daughter density matrix,
and the distribution for any explicitly declared analyzer decay.

Use a standard Lee--Yang triple only for a two-complex-amplitude system that
is equivalent, in the declared phase convention, to

\[
H_+=S+P,\qquad H_-=S-P.
\]

Then define

\[
\alpha=\frac{2\operatorname{Re}(S^*P)}{|S|^2+|P|^2},
\qquad
\beta_{\mathrm{LY}}
=\frac{2\operatorname{Im}(S^*P)}{|S|^2+|P|^2},
\qquad
\gamma=\frac{|S|^2-|P|^2}{|S|^2+|P|^2},
\]

and verify
\(\alpha^2+\beta_{\mathrm{LY}}^2+\gamma^2=1\). If a literature convention
calls the same observable simply \(\beta\), state that dictionary. If it
changes a sign or exchanges \(H_+\) and \(H_-\), give the explicit dictionary.

Do not force \((\alpha,\beta_{\mathrm{LY}},\gamma)\) on a system with more
independent amplitudes. Use instead the complete normalized helicity Gram
matrix, joint and reduced spin-density matrices, helicity fractions and
relative phases, or the real Mueller response appropriate to the mode. A
two-amplitude subsystem embedded in a larger daughter-spin space may use an
embedded Lee--Yang triple only when the current derivation also supplies the full daughter
density matrix and states that the triple is not the complete spin
information.

## 6. Direct three-body and multibody amplitudes

For a direct \(1\to n\) decay, separate overall orientation from the internal
configuration:

\[
\mathcal M_{m,\boldsymbol\lambda}(\Omega,\kappa)
=\sum_{\nu=-J_i}^{J_i}
D^{J_i*}_{m\nu}(\Omega)
H_{\boldsymbol\lambda,\nu}(\kappa),
\]

where \(\Omega=(\alpha,\beta,\gamma)\) and \(\kappa\) is the complete set of
internal variables. Regard \(H\) as a matrix whose rows are ordered final-state
helicity tuples \(\boldsymbol\lambda\) and whose columns are parent body-frame
spin projections \(\nu\). With this ordering a reduced daughter density matrix
has the form \(H\rho_iH^\dagger\), followed by any required trace over
unobserved daughter labels.

Using \(n-1\) Jacobi momenta, the general expansion is built from

\[
\left[
[Y_{\ell_1}\otimes\cdots\otimes Y_{\ell_{n-1}}]_{L,\beta_L}
\otimes
[\chi_{s_1}\otimes\cdots\otimes\chi_{s_n}]_{S,\beta_S}
\right]_{J_i m}.
\]

For the default ordered left-associated chart, let \(C_r\) contain the first
\(r\) slots in the declared Jacobi coupling order. Define \(\boldsymbol q_r\) as the momentum of \(C_r\)
in the rest frame of \(C_{r+1}\), so the added daughter has momentum
\(-\boldsymbol q_r\). Reconstruct the earlier daughters recursively with the
rotationless boost of velocity \(\boldsymbol v_r=\boldsymbol q_r/E_{C_r}\):

\[
B(\boldsymbol v)(E,\boldsymbol p)=
\left(\gamma(E+\boldsymbol v\cdot\boldsymbol p),\;
\boldsymbol p+\left[\frac{\gamma-1}{v^2}
(\boldsymbol v\cdot\boldsymbol p)+\gamma E\right]\boldsymbol v\right).
\]

Use the transported axes with the first Jacobi direction along positive \(z\)
and the first noncollinear direction in the positive-\(x\) half of the \(xz\)
plane. This fixes the signed coordinate meaning for any ordered multiplicity;
literature comparisons still derive their relation to it from the current input.

In a mode-specific result, name every derived wave family by its total orbital
angular momentum and distinguish repeated couplings with explicit
spectroscopic or Jacobi labels. Retain every individual orbital label,
coupling multiplicity, and internal-variable dependence. Do not hide a final
result behind \(F_\alpha\) or an index-only coefficient. The finite selection
below must be stated as a model approximation.

For a same-run machine handoff, store the ordered internal coordinates,
Jacobi-momentum symbols, parent-spin order, and final-helicity order. Every sealed
handoff stores its nonempty finite wave records explicitly. The multibody
construction first builds a transient lazy-generator handoff: a closed universal
contract that enumerates complete Jacobi coupling keys in finite
total-\(\sum_r\ell_r\) shells. The finite `waves` and lazy `wave_generator`
branches are mutually exclusive; the lazy branch is internal and only supplies the
materialized records of the finite basis below.

Every multibody mode is sealed with the fixed working approximation (`_s_wave_handoff`,
`wave_selection: inner_jacobi_s_wave`). In the default coupling order every inner
Jacobi link has $\ell=0$: identical particles, then the other mesons, are in mutual
relative S-wave. The last link, between that cluster and the last daughter, keeps every
$L$ with $|J-S|\le L\le J+S$ for each spin path $S$; it is $\ell=0$ as well when the
last daughter has an identical partner, because identical partners stay in relative
S-wave. Spin paths and $L$ are bounded by triangle rules, so the set is finite and
bounded, and the handoff carries it as `spin_basis.waves`. The waves are materialized
from the lazy construction, which stays internal. An exchange of the first two coupled
slots is the exact diagonal phase $(-1)^{\ell_1+s_1+s_2-S_{12}}$; an exchange of
coupled positions $(k,k+1)$, $k\ge1$, touches only S-wave links and is the exact spin
recoupling
$$
\langle((A\,b)S'\,c)J|((A\,c)S\,b)J\rangle=(-1)^{b+c+S+S'}\sqrt{(2S+1)(2S'+1)}
\begin{Bmatrix}b&A&S'\\ c&J&S\end{Bmatrix},
$$
evaluated exactly with the Racah formula; these give each generator's `wave_matrix`.
A spinless identical group gives the identity. A chart whose identical-slot exchange
leaves this basis is `needs_rule_update`. A spin-½ last daughter recoiling against a
spinless cluster with exactly the $S$ and $P$ waves is a `standard_lee_yang` response.
$\mathbf B_c\to\mathbf B_nPP$ keeps ${}^2S_{1/2}$ and ${}^2P_{1/2}$;
$\mathbf B_c\to\mathbf B_nVP$ keeps ${}^2S$, ${}^2P$, ${}^4P$ and ${}^4D$.
The same rule applies to every number and spin of final-state particles, including
three- and higher-body modes. Modules 9–11 inherit it unchanged; a vanishing
channel or an experimental measurement does not trigger a larger wave basis.
With four or more final-state particles the construction serves the rate only: no
angular observable is defined ([four-body scope](#four-body-scope)).

The internal `su3-lazy-jacobi-generator-ast` records the general legal-key
predicate, deterministic iteration and materialization rules, the reference to
the full slot action, and exactly one barrier insertion.  Its fingerprint must
determine every legal wave key. Its unbounded counts are not the counts of the
public finite model, whose retained wave list is explicit.

Build the transient handoff once at its generation boundary and bind it to
the opaque handle. Internal construction derives each selected kernel and its
recoupling once. The public materializer looks up that handle, selects an
existing complete wave key, and returns a detached view of the sealed wave and
finite exchange matrices. The private Module 9 accessor follows the same rule.
Neither accessor reconstructs a selected wave or revalidates the producer.

Represent scalar dependence in every emitted record by a closed symbolic AST
with operations `symbol`, `rat`, `sqrt`, `neg`, `mul`, `add`, `pow`, and
`conj`; represent angular objects only by declared typed nodes such as
`clebsch_gordan`, `wigner_D`, `spherical_harmonic`, and
`helicity_transport`. Require every referenced symbol to be declared and
write every exact rational only as
`{"op":"rat","numerator":p,"denominator":q}` with positive reduced
denominator; no `num`/`den` reader exists. Reconstruct each matrix element
exactly as

\[
\mathcal M_{m,\boldsymbol\lambda}
=\sum_w K^{(w)}_{m,\boldsymbol\lambda}(\xi)\,
B_w(\xi)\,\widehat A_w(\xi).
\]

The final parity of a Jacobi component is

\[
\eta_f=\left(\prod_a\eta_a\right)
(-1)^{\sum_r\ell_r}.
\]

Use this quantity, rather than the leading total \(S/P/D\) family name alone,
to classify the parity-conserving and parity-violating subspaces. For parity
eigenstates a component is parity conserving exactly when
\(\eta_i=\eta_f\), and parity violating exactly when
\(\eta_i=-\eta_f\). Retain both subspaces in a weak decay.

Store a complete `slot_permutation_authority` for every exchangeable same-field
group.  For three pseudoscalar-octet slots this authority contains all six
elements of (S_3), even when the eventual physical components are all
different.  Its generators act synchronously on component assignment,
momenta/Jacobi coordinates, helicities, spin frames, wave keys, flavor terms,
and graph-local KPW support.  It is an ordered-slot equivariance authority, not
a statistics projector and not a phase-space divisor.

Determine physical identical particles from canonical component IDs.  When the
Module 8 input is component-resolved, its declared physical groups must equal
the complete repeated-component partition derived from those IDs; missing or
extra groups fail before handoff.  Otherwise defer the partition to Module 9
component expansion.  For each resolved physical channel Module 9 constructs
`physical_identical_stabilizer`; only its order (S_{\rm id}) appears as the
single (1/S_{\rm id}) phase-space divisor.  Keep the full unnormalized slot
sum and the channel-local divisor separate.  Validate the complete slot group,
all generator actions, and the orbit--stabilizer relation; never infer identity
from a display string or common multiplet name.

Use the Lorentz-invariant phase-space convention

\[
d\Phi_n
=(2\pi)^4
\delta^{(4)}\!\left(p_X-\sum_{a=1}^{n}p_a\right)
\prod_{a=1}^{n}
\frac{d^3\boldsymbol p_a}{(2\pi)^3\,2E_a}.
\]

The general distribution is

\[
d\Gamma
=\frac{1}{2MS_{\rm id}}
\sum_{m,m',\boldsymbol\lambda}
\rho_{mm'}\,
\mathcal M_{m,\boldsymbol\lambda}
\mathcal M^*_{m',\boldsymbol\lambda}\,
d\Phi_n.
\]

At each internal phase-space point, organize the body-frame amplitudes as
linear maps from the parent spin space to the declared observed daughter-spin
space. When companion helicities are unobserved, use the completely positive
sum

\[
\rho_f(\kappa)\propto
\sum_{\xi}H^{(\xi)}(\kappa)\rho_iH^{(\xi)\dagger}(\kappa),
\]

where \(\xi\) runs over every traced daughter-spin label. Derive the full
helicity Gram matrix or completely positive spin response in the dimensions
fixed by the current input. Any local generalized polarization quantity is a
function of \(\kappa\), not a universal constant. When integrating a region of
phase space, integrate unnormalized bilinears first and normalize only
afterward.

For a standard two-wave Lee--Yang system, the pointwise quantities obey
\(\alpha^2+\beta^2+\gamma^2=1\) whenever the local intensity is nonzero. Over
a finite region \(R\), first form

\[
I_S=\int_R d\Phi\,|S|^2,\qquad
I_P=\int_R d\Phi\,|P|^2,\qquad
Z=\int_R d\Phi\,S^*P,
\]

then normalize

\[
\bar\alpha=\frac{2\operatorname{Re}Z}{I_S+I_P},\qquad
\bar\beta=\frac{2\operatorname{Im}Z}{I_S+I_P},\qquad
\bar\gamma=\frac{I_S-I_P}{I_S+I_P}.
\]

Thus

\[
\bar\alpha^2+\bar\beta^2+\bar\gamma^2
=1-\frac{4(I_SI_P-|Z|^2)}{(I_S+I_P)^2}\leq1.
\]

Equality holds exactly when the two physical amplitude functions are
collinear on the integration region, equivalently when their Gram matrix has
rank one. Constant reduced coefficients do not imply saturation when their
barrier factors have different kinematic dependence. Never average normalized
pointwise Lee--Yang parameters to obtain the integrated result.

Do not introduce a propagator, Breit--Wigner function, isobar, line shape, or
sequential-decay interpretation inside the primary amplitude. A separately
declared analyzer decay may appear only as the density-matrix measurement
kernel defined in Section 1. A request for any other cascade dynamics, or for
a truncation different from the declared finite model, is `unsupported_scope` under the current
Module 8 contract and requires a separately reviewed extension. A Jacobi
coupling tree alone is never evidence for an intermediate physical state.

## 7. Notation selection and literature index

Derive the amplitude basis independently before consulting a paper's result.
Then synthesize every source relevant to the exact decay class and use the
literature to calibrate notation and observable conventions. Literature is a
cross-check and naming authority, not a stored answer fixture.

Apply this naming priority:

1. If a mode-relevant paper defines the same physical amplitude or observable
   with the same normalization, daughter ordering, helicity axes, phase
   convention, and angular definition, retain that established symbol.
2. If sources conflict, select one canonical convention using, in order:
   exact match to the decay class, completeness of the spin analysis,
   unambiguous normalization and phase definitions, and current experimental
   usage.
3. State the selected source and give explicit dictionaries for alternative
   conventions. Never mix definitions within one formula.
4. If no relevant source names the required object, introduce a short,
   unambiguous local symbol and define it at first use.
5. Display physical partial-wave amplitudes directly using the letter
   corresponding to their derived orbital angular momentum. When multiplicity
   requires it, append explicit spectroscopic or Jacobi coupling labels.
6. Different decay modes may reuse \(S,P,D\); every mode has its own
   coefficient namespace.
7. Never assume that a source coefficient is a normalized pure \(LS\)
   eigenamplitude from its name. Project it explicitly before relating it to
   spectroscopic waves.

Never ingest a literature amplitude, expected amplitude count, angular
distribution, or Lee--Yang value as a runtime answer fixture.

### Current-run main interpretation

After constructing waves, barriers, CG/Wigner kernels and the declared density
response once, the producer asks the initiating main to complete Sections 5–7.
The private `_module8_observable_interpreter` context binds this interpretation
around `run_module8` or `run_module9`; the integrated pipeline supplies it through the existing
host transport. The handoff is sealed first; `run_module8` then issues the interpretation
on one background thread and returns at once. A missing interpreter still returns
`module8_observable_interpretation_required` from Module 8 itself.

<a id="four-body-scope"></a>
Decays into four or more final-state particles are the one exception. Their spin
structure is far richer than the finite wave model can describe reliably, so Module 8
asks main nothing and seals `module8_observable_definitions` at once with an empty
`definitions` list (`spin_observable_response.angular_observables_in_scope`). The
waves, barriers and kernels stay: they are the partial-wave construction of the rate.
Module 9 then builds only rate references, Module 10 only absolute and relative
branching-fraction targets, and Module 11 binds only those. Module 0's progress line
and the report state this scope once (`FOUR_BODY_SCOPE`).

Main's answer is validated and sealed once as the separate authority
`module8_observable_definitions` (`su3-module8-observable-definitions`: `definitions`,
`construction_fingerprint` = the handoff fingerprint, `fingerprint`). The handoff
and every Module 9 fingerprint exclude it; Module 9 names it as
`authority:module8_observable_definitions`. Module 10 joins it before its first reading;
the join returns that sealed object or re-raises the original typed failure, and
cancellation aborts the wait. An answer the validator rejects is returned to main as
`module8_definitions_invalid` for correction on the same packet. No default replaces a
missing answer.

Each definition supplies an executable `response_functional`. A named response
uses `{"functional", "factor"}` with factor $\pm1$. A general response uses
`{"functional": "expression", "factor", "expression"}` and the closed grammar
from `spin_observable_response.py`. Its leaves are integrated bilinears of the
physical waves or indexed body-frame spin-amplitude entries; sparse scalar weights
use only the listed masses, Jacobi momenta and internal coordinates. Outside those
leaves, real arithmetic, ratios, square roots and phases act after integration.
This represents helicity fractions, interference and general density responses
without restricting admission to a short list of names. `none` is not an executable
definition. The packet lists applicable named `response_functionals`: the observed
spin-½ daughter's `longitudinal_polarization` $\langle\boldsymbol\sigma\cdot\hat n\rangle$
for an unpolarized parent, and, for a spin-½ parent, the
`normal_polarization` $\langle\boldsymbol\sigma\cdot(\hat P\times\hat n)\rangle$,
`in_plane_polarization` $\langle\boldsymbol\sigma\cdot\hat P\rangle$ ($\hat P\perp\hat n$) and
their `transverse_polarization_angle`. The validator admits only responses this
construction has. In a generalized system these retain their polarization meaning
without asserting a Lee–Yang triple. Main derives the named factor or full expression
from the same angular distribution it
compares with the sources; Module 10 carries the definition unchanged and Module 11
evaluates that response, so no later stage interprets the definition again.

The sole current-run observable-definitions authority contains compact definitions,
references to the existing construction, normalization, conventions and literature
dictionaries, without duplicating Module 10 source-admission rules. It contains only parameters that directly define an angular
distribution or spin-density response. For equivalent parameterizations of the same
response from the same data, prefer a nonredundant set of dimensionless normalized
distribution coefficients. Keep alternative coordinates as defining evidence,
not additional experimental entries for the same information. Necessary angular
parameters remain admissible; a unit label alone does not decide admission.
Sensitivity, precision and other
measurement-performance summaries are outside this list, even when calculable
from the same amplitude; do not relabel them as angular coefficients.
Use the established symbol of a matching literature definition in `symbol_tex`,
independently of its internal component ID. Keep descriptive `eff` upright and
other subscripts as defined by the source. `module8_spin_kinematics.py` owns its closed fields and checks them at
this producer boundary. Main owns the physics and source comparison. The report shows the
definitions and original sources; the full spin response remains intact.
Derive the source-to-project relation from the current angular distribution:
an executable same-component relation, including angle-origin changes, or a
genuinely different complete observable. Keep the internal construction basis and complete
the convention relation needed for this comparison; an instruction to rotate later
is not that relation. Reuse established relations and handle only actual differences.

When the run's mode is in the user's experimental database, the packet's
`experimental_database_definitions` lists the angular definitions its mode file uses,
with their sources. It is a coverage check, not a source of definitions: main first
completes the ordinary derivation and literature comparison above, which the list
neither replaces nor limits. The definitions seal before Module 10, whose convention
step can only map a database definition onto one of them or declare it unrelated, so
main then adds any listed parameter this construction admits that the derivation left
out; such a parameter is necessary even when it re-parameterizes another.

Use the current `module8_observable_definitions_required.packet_path` and its
source fields/routes (`arxiv_pdf` for arXiv PDFs). Register each original PDF in
the acquisition command after it has actually been obtained; HTTP/download
success alone may instead have returned an HTML access page:

```python
_submit_module8_observables(packet_path, documents=[document])
```

Independent acquisitions may run concurrently; each registers its completed PDF.
Register originals already returned complete by a source tool directly. Read the
page files returned by `module8_original_definitions_ready`, complete the current
definitions, write their list as a JSON file with the file tool, then submit it:

```python
_submit_module8_observables(packet_path, definitions=json.loads(Path(definitions_json).read_text()))
```

The helper adds `{"definitions": definitions}`; that envelope is the interpreter's
return value, not the helper argument. Module 10 reuses exact same-run originals
and conversions. No extra scientific worker, repeated construction or installed
mode answer is needed. The existing undeclared-convention rule remains applicable.

Literature index:

- [Nonleptonic three-body charmed baryon weak decays with H(15)](https://arxiv.org/abs/2403.06469)
- [$\Lambda_c^+$ polarimetry using the dominant hadronic mode](https://doi.org/10.1007/JHEP07(2023)228)
- [Partial wave analysis of the charmed baryon hadronic decay \(\Lambda_c^+\to\Lambda\pi^+\pi^0\)](https://doi.org/10.1007/JHEP12(2022)033)
- [Amplitude analysis of the \(\Lambda_c^+\to pK^-\pi^+\) decay and \(\Lambda_c^+\) baryon polarization measurement in semileptonic beauty hadron decays](https://doi.org/10.1103/PhysRevD.108.012023)
- [On the general theory of collisions for particles with spin](https://doi.org/10.1016/0003-4916(59)90051-X)
- [Parity violation and flavor selection rules in charmed-baryon decays](https://doi.org/10.1103/PhysRevD.42.3746)
- [Charmed baryon weak decays with vector mesons](https://doi.org/10.1103/PhysRevD.101.053002)
- [Charmed baryon weak decays with decuplet baryon and SU(3) flavor symmetry](https://doi.org/10.1103/PhysRevD.99.114022)
- [Exclusive nonleptonic charm baryon decays](https://doi.org/10.1007/BF01561305)
- [Systematics of angular and polarization distributions in three-body decays](https://doi.org/10.1103/PhysRev.139.B1023)
- [General relativistic theory of multi-particle reactions](https://doi.org/10.1016/0029-5582(63)90056-7)
- [Dalitz-plot decomposition for three-body decays](https://doi.org/10.1103/PhysRevD.101.034033)
- [Helicity and partial wave amplitude analysis of \(D\to K^*\rho\) decay](https://doi.org/10.1103/PhysRevD.59.114013)
- [Measurements of the branching fractions and helicity amplitudes in \(B\to D^*\rho\) decays](https://doi.org/10.1103/PhysRevD.67.112002)

## 8. No-conclusion retention and validation

Module 8 stores only universal definitions, conventions, derivation
algorithms, input rules, validation gates, and the title--link literature
index. It never stores a result obtained by applying those rules to a
particular decay mode or external-spin class.

Do not add any derived allowed-wave list, amplitude count, helicity set,
covariant basis, basis transformation, rank, threshold conclusion, notation
dictionary, angular distribution, density matrix, Lee--Yang applicability
decision or value, transversity relation, benchmark answer, or accepted result
to this file, `SKILL.md`, a script, fixture, cache, example, or generated skill
asset. Recompute every such object from the current physics input. A completed
derivation never updates the skill.

A validated same-run exception may let Module 9 access the closed transient
schema `su3-module8-transient-handoff` through the exact opaque handle. Its
retention value is exactly `in_memory_current_run_only`: do not write it to a
file, cache, fixture, example, or generated asset; the run's own checkpoint (for a resume of that run)
is the one exception. It contains only current
phase-space ordering,
spin-basis ordering, the finite two-body or selected multibody wave records,
complete `slot_permutation_authority`,
`physical_identity_policy`, registry-bound `particle_identity_authority`, and
spin-response metadata, plus the structured
`measurement_kernel_authority`; the observable definitions are the separate authority above. The identity authority contains canonical IDs and
external conserved-quantum-number metadata but no flavor amplitude,
IRA/TDA/KPW object, CKM, Wilson coefficient, or SU(3) tensor. Module 8 still
neither reads nor modifies Modules 0--7. A downstream numerical
coefficient binds to the
reduced-amplitude slot; the physical wave remains the product of that slot and
the single declared barrier.

Require all of the following before returning a current result:

- for every two-body spin problem, the finite allowed \(LS\), helicity, and
  on-shell covariant basis dimensions agree at a generic physical point, and
  every displayed transformation and inverse has the claimed analytic rank
  away from declared endpoints;
- for every direct multibody problem, the retained basis obeys the declared
  finite model, the helicity matrix has the correct shape at fixed internal
  configuration, and reconstructed amplitudes and density matrices agree
  under every displayed basis change;
- all reconstructed four-vectors satisfy on-shell conditions and momentum
  conservation;
- all angular distributions and analyzer distributions have the stated
  normalization;
- the unpolarized parent distribution obeys rotational invariance;
- every density matrix is Hermitian, positive semidefinite, and has the stated
  trace;
- every Rarita--Schwinger construction satisfies the Dirac, transversality,
  gamma-trace, and spin-sum completeness identities, with no residual
  spin-\(1/2\) component;
- every standard Lee--Yang triple satisfies its pointwise unit-sphere identity,
  every integrated triple satisfies the unit-ball inequality with rank-one
  saturation, and a generalized system is not mislabeled as a standard triple;
- the full slot action is complete and synchronized, while each physical
  channel uses its separately fingerprinted canonical-ID stabilizer order as
  the phase-space divisor exactly once;
- threshold powers agree with the orbital angular momenta;
- every transient handoff has the closed schema and retention value, canonical
  wave identities independent of display symbols, declared AST dependencies,
  exactly one barrier insertion, dimensionally valid permutation matrices, and
  no flavor or persistence payload; handoff semantics are validated once at
  generation and each requested lazy wave key, kernel, and permutation record
  is constructed and checked once;
- literature notation is accompanied by the same normalization, ordering,
  helicity axes, phases, and angular definitions, or by an explicit
  conversion dictionary;
- no primary direct-multibody amplitude contains a propagator, resonance,
  isobar, line shape, physical cascade, or undeclared extra truncation; a
  separately declared analyzer appears only as a measurement kernel;
- every stored literature entry consists only of an exact title and one
  external link.

Use symbolic algebra, exact Clebsch--Gordan coefficients, analytic matrix
inversion, and numerical generic-point probes as mutually supporting checks.
Never use a numerical probe as the definition of a basis or observable.

If a failure changes the allowed spin basis, number of independent amplitudes,
angular variables, or observable definitions, do not present a partial
affected result. Return `needs_rule_update`, explain the missing or incorrect
universal rule, and keep process-specific diagnostics transient; never persist
the failed calculation or its conclusions in the skill.
