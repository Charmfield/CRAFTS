# Particle Tensor Templates

Use these templates as the default convention unless a manuscript explicitly defines another convention.

## Heavy mesons and heavy baryons

For a heavy quark $Q=c,b$, use

```tex
(H_Q)_i\sim Q\bar q_i\in\overline{\mathbf3},\qquad
(H_{\bar Q})^i\sim\bar Q q^i\in\mathbf3.
```

A decaying parent contains the heavy quark \(Q\), never a heavy antiquark.  The
\(\bar Q\) tensors on this page describe charge-conjugate states only: their
decays are the charge conjugates of registered processes, which are never
targets, and Module 0 rejects such a parent.

The light pair in a ground-state heavy baryon is either antisymmetric or
symmetric:

```tex
(\mathbf B_Q)_i={1\over2}\varepsilon_{ijk}(\mathbf B_Q)^{jk}
\in\overline{\mathbf3},\qquad
(\mathbf B_Q^{(6)})^{ij}=(\mathbf B_Q^{(6)})^{ji}\in\mathbf6.
```

Their antiparticles carry the conjugate representations,

```tex
(\overline{\mathbf B}_Q)^i
={1\over2}\varepsilon^{ijk}(\overline{\mathbf B}_Q)_{jk}
\in\mathbf3,
```

```tex
(\overline{\mathbf B}_Q^{(\bar6)})_{ij}
=(\overline{\mathbf B}_Q^{(\bar6)})_{ji}\in\overline{\mathbf6}.
```

Use the same tensors for charm and bottom; only the heavy flavor and physical
component labels change. Outgoing fields use the production transpose/dual
convention from `core-conventions.md`.

The registered heavy mesons are, with light index order `1=u, 2=d, 3=s`,

```tex
(\mathbf D)_i=(D^0,\ D^+,\ D_s^+)\sim c\bar q_i,\qquad
(\overline{\mathbf B})_i=(B^-,\ \bar B^0,\ \bar B_s^0)\sim b\bar q_i ,
```

with registry keys `D_meson_bar3` and `Bbar_meson_bar3`.  The names follow the
physical states: the \(b\)-quark mesons \((B^-,\bar B^0,\bar B_s^0)\) form
\(\overline{\mathbf B}\).  Each component is the unit entry at its light index.
\(\bar D^0, D^-, D_s^-\) and \(B^+, B^0, B_s^0\) carry a heavy antiquark and are
not parents.

## Charmed antitriplet baryons

The antitriplet field may be written as a one-lower-index tensor,

```tex
(\mathbf B_c)_i=(\Xi_c^0,\ -\Xi_c^+,\ \Lambda_c^+) ,
```

or as an antisymmetric two-upper-index tensor for TDA quark-flow expressions,

```tex
(\mathbf B_c)^{ij}=
\begin{pmatrix}
0 & \Lambda_c^+ & \Xi_c^+\\
-\Lambda_c^+ & 0 & \Xi_c^0\\
-\Xi_c^+ & -\Xi_c^0 & 0
\end{pmatrix},\qquad
(\mathbf B_c)_i={1\over2}\varepsilon_{ijk}(\mathbf B_c)^{jk}.
```

The two indices in `(\mathbf B_c)^{ij}` are antisymmetric spectator-flavor labels.

## Bottom antitriplet baryons

`B_b_bar3` uses the same index, sign and epsilon-dual convention:

```tex
(\mathbf B_b)_i=(\Xi_b^-,\ -\Xi_b^0,\ \Lambda_b^0),\qquad
(\mathbf B_b)^{12}=\Lambda_b^0,\quad (\mathbf B_b)^{13}=\Xi_b^0,\quad
(\mathbf B_b)^{23}=\Xi_b^- ,
```

again with \((\mathbf B_b)_i={1\over2}\varepsilon_{ijk}(\mathbf B_b)^{jk}\).

## Heavy sextet baryons

The symmetric light pair gives

```tex
(\mathbf B_c^{(6)})^{ij}=
\begin{pmatrix}
\Sigma_c^{++} & {\Sigma_c^+\over\sqrt2} & {\Xi_c^{\prime+}\over\sqrt2}\\
{\Sigma_c^+\over\sqrt2} & \Sigma_c^0 & {\Xi_c^{\prime0}\over\sqrt2}\\
{\Xi_c^{\prime+}\over\sqrt2} & {\Xi_c^{\prime0}\over\sqrt2} & \Omega_c^0
\end{pmatrix},
```

and `B_b_6` is the same matrix with
\((\Sigma_b^+,\Sigma_b^0,\Sigma_b^-,\Xi_b^{\prime0},\Xi_b^{\prime-},\Omega_b^-)\)
in place of
\((\Sigma_c^{++},\Sigma_c^+,\Sigma_c^0,\Xi_c^{\prime+},\Xi_c^{\prime0},\Omega_c^0)\).
The registry stores only the canonical sorted coordinates; every permutation
carries the same coefficient.

## Light baryon octet

```tex
(\mathbf B_n)^i_j=
\begin{pmatrix}
{\Lambda\over\sqrt6}+{\Sigma^0\over\sqrt2} & \Sigma^+ & p\\
\Sigma^- & {\Lambda\over\sqrt6}-{\Sigma^0\over\sqrt2} & n\\
\Xi^- & \Xi^0 & -\sqrt{2\over3}\Lambda
\end{pmatrix}.
```

Outgoing baryons use `(\mathbf B_n^{\rm T})^i_j`.  For TDA:

```tex
(\mathbf B_n^{\rm T})_{ijk}
=\varepsilon_{ij\ell}(\mathbf B_n^{\rm T})^\ell_k .
```

The subscripts in a TDA drawing can label quark-flow content, but they must not be mistaken for the SU(3) tensor representation unless the Levi-Civita conversion above has been specified.

For an outgoing antibaryon octet, the conjugate valence realization is

```tex
(\overline{\mathbf B}_n^{\rm T})^{ijk}
=\varepsilon^{ij\ell}(\overline{\mathbf B}_n^{\rm T})^k_\ell.
```

It is the same self-conjugate octet irrep with reversed valence-line variance,
not a separate topology preset.

The registered antibaryon octet `Bbar_n_octet` is
\(\overline{\mathbf B}_n=\mathbf B_n^\dagger\):
\((\overline{\mathbf B}_n)^i_j\) holds the antiparticle of the baryon at
\((\mathbf B_n)^j_i\) with the same real coefficient, e.g.
\((\overline{\mathbf B}_n)^3_1=\bar p\) and
\((\overline{\mathbf B}_n)^2_1=\overline\Sigma{}^-\).  Outgoing antibaryons use
\((\overline{\mathbf B}_n^{\rm T})^i_j\) and the valence embedding above.

## Light baryon decuplet

The decuplet is a fully symmetric tensor:

```tex
(\mathbf B_D)^{ijk}=(\mathbf B_D)^{(ijk)} .
```

Standard component normalization:

```tex
(\mathbf B_D)^{111}=\Delta^{++},\quad
(\mathbf B_D)^{112}={\Delta^+\over\sqrt3},\quad
(\mathbf B_D)^{122}={\Delta^0\over\sqrt3},\quad
(\mathbf B_D)^{222}=\Delta^-,
```

```tex
(\mathbf B_D)^{113}={\Sigma^{*+}\over\sqrt3},\quad
(\mathbf B_D)^{123}={\Sigma^{*0}\over\sqrt6},\quad
(\mathbf B_D)^{223}={\Sigma^{*-}\over\sqrt3},
```

```tex
(\mathbf B_D)^{133}={\Xi^{*0}\over\sqrt3},\quad
(\mathbf B_D)^{233}={\Xi^{*-}\over\sqrt3},\quad
(\mathbf B_D)^{333}=\Omega^- .
```

For final decuplet production always use the transposed final-state field

```tex
(\mathbf B_D^{\rm T})_{ijk}=(\mathbf B_D^{\rm T})_{(ijk)} .
```

The antidecuplet `Bbar_D_decuplet` is the conjugate `(0,3)` field
\((\overline{\mathbf B}_D)_{ijk}\) with the same normalization, for example
\((\overline{\mathbf B}_D)_{111}=\overline\Delta{}^{--}\) and
\((\overline{\mathbf B}_D)_{123}=\overline\Sigma{}^{*0}/\sqrt6\); outgoing
antidecuplets use the fully symmetric \((\overline{\mathbf B}_D^{\rm T})^{ijk}\).

Thus a `\mathbf B_c -> \mathbf B_D P` IRA construction starts from

```tex
(\mathbf B_c)_i,\qquad
(\mathbf B_D^{\rm T})_{abc},\qquad
(P^{\rm T})^m_n,\qquad
H_\ell^{pq},
```

and all upper/lower indices must be closed with Kronecker contractions and, when
required by index balance, the invariant tensor \(\varepsilon^{ijk}\).  Do not
write an outgoing decuplet as an untransposed upper-index tensor in amplitudes.

## Pseudoscalar and vector mesons

Use the octet component

```tex
P_8{}^i_j=
\begin{pmatrix}
{\pi^0\over\sqrt2}+{\eta_8\over\sqrt6} & \pi^+ & K^+\\
\pi^- & -{\pi^0\over\sqrt2}+{\eta_8\over\sqrt6} & K^0\\
K^- & \bar K^0 & -\sqrt{2\over3}\eta_8
\end{pmatrix},
```

inside the full light pseudoscalar nonet matrix

```tex
P^i_j=P_8{}^i_j+{P_1\over\sqrt3}\delta^i_j .
```

Use outgoing `(P^{\rm T})^i_j`.  The default vector field is likewise

```tex
V^i_j=V_8{}^i_j+{V_1\over\sqrt3}\delta^i_j .
```

Thus the canonical `P_nonet` and `V_nonet` fields transform as
\(\mathbf8\oplus\mathbf1\), and their traces select the singlet pieces:

```tex
P^i_i=\sqrt3 P_1,\qquad V^i_i=\sqrt3 V_1 .
```

Retain both traces in the SU(3) amplitude enumeration.  The physical
\(\eta,\eta'\) and \(\omega,\phi\) states are obtained by the manuscript's
declared singlet--octet mixing convention after constructing the flavor
amplitudes.  Do not create an additional `FlavorSinglet` final particle or a
separate decay mode for \(P_1\), \(V_1\), \(\eta_1\), or \(\omega_1\); doing so
double counts a component already present in the nonet matrix.

The vector convention is
\[
\begin{pmatrix}\omega\\\phi\end{pmatrix}
=U_V(\theta_V)\begin{pmatrix}\omega_8\\V_1\end{pmatrix},\qquad
U_V(\theta_V)=\begin{pmatrix}\sin\theta_V&\cos\theta_V\\
-\cos\theta_V&\sin\theta_V\end{pmatrix}.
\]
Keep $\theta_V$ symbolic through Modules 8--10; Module 11 supplies its
user-approved numerical value. Outgoing amplitudes use conjugated matrix
coefficients before the coherent sum, with the existing spin response.

Use an octet-only vector matrix \(V_8{}^i_j\) with \(\rho\), \(K^*\), and
\(\omega_8\) only when the process spec or manuscript explicitly sets
`multiplet: V8`, `octet_only: true`, or `traceless: true`.  Then use outgoing
`(V_8^{\rm T})^i_j` and delete its trace.
The analogous `multiplet: P8` alias selects the traceless pseudoscalar octet.
Both aliases are representation inputs, not display-only names.

A standalone `(0,0)` external field remains valid only for a genuinely
distinct species outside the declared light pseudoscalar/vector nonet, such as
heavy quarkonium or another explicitly typed spin/composition sector.  A bare
label `S` does not by itself mean a scalar meson; scalar mesons require their
own declared scalar multiplet.

## Scalar mesons

Two scalar nonets ($J^P=0^+$) are separate multiplets with no SU(3) relation between them:
the light nonet `S_nonet` ($f_0(500)/\sigma$, $K_0^*(700)/\kappa$, $a_0(980)$, $f_0(980)$) and the
heavy nonet `Sh_nonet` ($K_0^*(1430)$, $a_0(1450)$, $f_0(1370)$, $f_0(1500)$, $f_0(1710)$).  Both use
the matrix $S^i_j$ of $P^i_j$ with both traces kept.  The skill decides no internal structure:
every run builds each scalar nonet as $q\bar q$ and as diquark--antidiquark $[qq][\bar q\bar q]$
(the [integrated pipeline](integrated-pipeline.md#scalar-structures) runs every combination).
The valence fixes the structure: two light slots resolve `S_nonet`/`Sh_nonet`, four resolve
`S_nonet_4q`/`Sh_nonet_4q`.  A diquark is a $\bar{\mathbf 3}$, so the tetraquark is the same
$(1,1)$ tensor,
\[
(S^{\rm T})_{ab}{}^{cd}=\varepsilon_{abx}\,\varepsilon^{cdy}\,(S^{\rm T})^x{}_y ,
\]
with the color singlet $\varepsilon_{abz}\varepsilon^{cdz}$ (`diquark_antidiquark`); the IRA is
identical in both structures.  The $a_0$ and $K_0^*$ entries are those of $P^i_j$; the isoscalar
slots are $S_n=(S^1_1+S^2_2)/\sqrt2$ and $S_3=S^3_3$, which hold $n\bar n$ and $s\bar s$ for
$q\bar q$ but $n\bar n s\bar s$ and $u\bar u d\bar d$ for $[qq][\bar q\bar q]$.  The physical states are
\[
\begin{aligned}
q\bar q:&\quad f_0(980)=\cos\theta_S\,S_3+\sin\theta_S\,S_n,\quad f_0(500)=-\sin\theta_S\,S_3+\cos\theta_S\,S_n,\\
[qq][\bar q\bar q]:&\quad f_0(980)=\cos\phi_S\,S_n+\sin\phi_S\,S_3,\quad f_0(500)=-\sin\phi_S\,S_n+\cos\phi_S\,S_3 .
\end{aligned}
\]
The three heavy isoscalars fill two slots through quark--glueball mixing,
$f_0(m)=U_{m,n}S'_n+U_{m,3}S'_3+U_{m,G}G$ for $m=1370,1500,1710$.  The Wick engine has no gluonic
external line, so a glueball is produced only through this mixing: the transform keeps
$U_{m,n}$ and $U_{m,3}$.  Both structures share the slots $S_n$, $S_3$, so the mixing of a run is the transform
its own registry entry declares (`run_external_state_transforms`), never the first one listing a slot.
Angles and coefficients stay symbolic through Module 10; Module 11 asks for them.

## Two pseudoscalar final states

For `\mathbf B_c -> \mathbf B_n P P`, the internal graph slots may distinguish
the two outgoing pseudoscalar matrices,

```tex
(P_1^{\rm T})^i_j,\qquad (P_2^{\rm T})^k_l ,
```

but displayed amplitudes should use the physical multiplet label \(P\), not
slot names \(P_1,P_2,\ldots\), unless the user explicitly requests
slot-resolved notation.  First build the ordered tensor product and its full
slot-permutation representation.  Two slots belonging to (P_8) does not
prove that their selected physical components are identical and does not
authorize a global \({\rm Sym}^2(P_8)\) replacement.  Apply a Bose projection
only when the input or the resolved physical component channel proves
`P_1=P_2`.  The full slot action remains available independently of that
projection, while the rate divisor is the order of the resolved physical
stabilizer and appears exactly once.
Do not delete \((P_1^{\rm T})^i_i\) or \((P_2^{\rm T})^i_i\) in the default
workflow.

For three (P_8) slots, store all six elements of (S_3).  Canonical
component IDs, rather than LaTeX or display strings, determine whether the
physical stabilizer has order one, two, or six.  Registry entries therefore
bind every physical component to a display-independent canonical ID,
particle/antiparticle assignment, charge, baryon number, strangeness, charm,
bottomness, and exact net-flavor metadata.

## Canonical component identity registry

Use the registry keys themselves as the canonical public `multiplet` values.
Initial (decaying) states contain the decaying heavy quark and no heavy
antiquark: `B_c_bar3`, `B_c_6`, `B_b_bar3`, `B_b_6`, `D_meson_bar3` and
`Bbar_meson_bar3`.  Final states contain no heavy quark or antiquark: `B_n_octet`, `B_D_decuplet`,
`Bbar_n_octet`, `Bbar_D_decuplet`, `P8`, `P_nonet`, `V8`, `V_nonet`, and the scalar nonets
`S_nonet`, `S_nonet_4q`, `Sh_nonet`, `Sh_nonet_4q`.
Every external particle record must also declare a non-empty `valence` list.
The registry derives tensor embeddings and component identities from that
declaration; it never infers valence content from a particle name or
multiplet label.

Documented aliases (compared case- and punctuation-insensitively) are input
conveniences only and never override an explicit `(p,q)`.  A heavy-flavored
alias names a family and is completed by the flavor of the unique typed heavy
valence quark: `H_meson_Qbar3` (\(Q\bar q\)) resolves to `D_meson_bar3` or
`Bbar_meson_bar3`, `H_baryon_Qbar3` to `B_c_bar3` or `B_b_bar3`, and
`H_baryon_Q6` to `B_c_6` or `B_b_6`.  The short aliases
`B_c`/`B_b` denote the antitriplet baryons only, `B_n`, `B_D`, `Bbar_n`, `P`
and `V` the light multiplets.  A family alias whose heavy slot does not match
resolves to no registry entry.  The same table supplies the default valence
symmetry: an antisymmetric light pair for heavy antitriplet baryons and for the
first two slots of (anti)baryon octets, a symmetric pair for heavy sextets,
and a fully symmetric tensor for the (anti)decuplet.

`su3-particle-component-registry-entry` adds a closed
`canonical_identity` to every sparse tensor component.  The identity schema is
`su3-particle-component-identity` and contains a display-independent
`canonical_component_id`, the multiplet `component_id`, conjugate-component
reference, particle/antiparticle assignment, integral charge, baryon number,
strangeness, charm, bottomness, and exact net (u,d,s,c,b) flavor.  Its
quantum numbers must reconstruct from that net-flavor vector.  Conjugate links
are mutual and carry opposite net flavor; they exist for the light mesons,
light baryons and antibaryons and the heavy mesons.  The conjugate of a
heavy-meson parent (for example `Dbar_zero` or `B_zero`) is an identity only,
used to recognize a charge-conjugate PDG listing; it is not a registered
multiplet.  Component IDs use the
state's own charge suffix (`_pp`, `_plus`, `_zero`, `_minus`, and `_mm` for
\(-2\)): `anti_Sigma_minus` is \(\overline\Sigma{}^-\), the antiparticle of
`Sigma_plus`, exactly as `D_minus` is the antiparticle of `D_plus`.

The process bundle `su3-particle-component-registry-bundle` binds each
initial/final ordered slot and slot position to the registry entry.  A binding
either names a resolved component and its complete identity, or uses
`deferred_to_component_expansion` with all component-level quantum numbers
null.  Display LaTeX never participates in particle equality, conjugation, or
statistics decisions.

## Generic `(p,q)` particles

When a particle is outside the named templates, require its Dynkin labels and
valence slots. The annihilation tensor has `p` upper and `q` lower indices; the
outgoing production tensor has `q` upper and `p` lower indices. Symmetrize each
same-variance index group and impose every upper-lower trace. If the valence
rank differs from `p+q`, derive one of the epsilon-dual embeddings above from
the valence index variance or require an explicit embedding. Never infer it
from a channel name.
