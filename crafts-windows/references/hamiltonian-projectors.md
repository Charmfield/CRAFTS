# Hamiltonian Construction and Projectors

## Contents

1. Step boundary and operator records
2. Ordered fields and raw tensors
3. Irreducible projectors
4. Local Standard-Model four-quark operator inventory
5. Charm component generation
6. Bottom component generation
7. Penguin distinctions
8. Validation and output

## 1. Step boundary and operator records

Module 1 converts a normalized heavy-hadron process and weak-operator basis
into operator-resolved SU(3)_F spurions. It ends after projection and exact
reconstruction. Do not enumerate IRA contractions, TDA topologies, or apply
KPW in this module.

The build is the superset with full CKM. For charm, express the SCS factors
in the exact unitary basis $\lambda_{sd}=(\lambda_s-\lambda_d)/2$ and
$\lambda_b=-\lambda_d-\lambda_s$. Module 11's first amplitude option drops the
$\lambda_b$ monomials from these sealed full-CKM amplitudes, which equals dropping
the $\lambda_b$ term before constructing the raw tensor and its irreducible
projections. It therefore removes that term from the 15 as well as making the
current-current triplet traces vanish. CF/DCS factors are unchanged. The full
CKM options keep both symbols. Reconstruct the raw tensor in the chosen model;
do not remove an irrep by name after projection. Bottom has no charm
`lambda_b_zero` option.

For every operator retain

$$
\{\text{operator ID},C_a(\mu),\text{CKM factor},\mu,\text{scheme},
\text{ordered fields},\text{color},\text{current pairing},\text{chirality},
\text{Fierz convention}\}.
$$

Use the ordered-current basis as the default Fierz convention and do not
Fierz-transform an operator before Wick enumeration. A deliberately changed
convention is an explicit theory input and must propagate with every record.

Do not merge records merely because their flavor tensors are equal. In
particular, Q3-Q6 differ in color or chirality, as do Q7-Q10. Module 1 keeps
every literal record for provenance and sends the color-definite combinations
of Section 4.1 downstream.

## 2. Ordered fields and raw tensors

Use

$$
u=1,\qquad d=2,\qquad s=3,
$$

$$
e_f^i=\delta_f^i,\qquad \bar e_{f,i}=\delta_{if}.
$$

The active `c`, `b`, and their antiparticles are SU(3)_F
singlets. Strip them from the flavor tensor but retain them as operator tags.
A produced light quark carries an upper index; a produced light antiquark
carries a lower index. Keep the ordered leg assignment until a projector is
applied.

Common heavy-decay tensors are

$$
q^i q^j\bar q_k:H_k^{ij},\qquad
q^i\bar q_j:H^i_j,\qquad
q^i q^j:H^{ij},\qquad
q^i:H^i.
$$

The active heavy field is always the parent's heavy quark. Module 0 rejects a
parent with a heavy antiquark: its decay is the charge conjugate of a
registered process, and charge-conjugate processes are never targets. There
is no conjugate operator record and no `conjugate` input key.

## 3. Irreducible projectors

For a generic $H_i^{jk}$, define

$$
S_i^{jk}=\frac12(H_i^{jk}+H_i^{kj}),\qquad
A_i^{jk}=\frac12(H_i^{jk}-H_i^{kj}),
$$

$$
s^k=S_r^{rk},\qquad a^k=A_r^{rk}.
$$

Then

$$
H(\mathbf{15})_i^{jk}
=S_i^{jk}-\frac14\left(\delta_i^j s^k+\delta_i^k s^j\right),
$$

$$
\widehat H(\overline{\mathbf6})_i^{jk}
=A_i^{jk}-\frac12\left(\delta_i^j a^k-\delta_i^k a^j\right),
$$

$$
H(\overline{\mathbf6})_{i\ell}
=\frac12\varepsilon_{\ell jk}
\widehat H(\overline{\mathbf6})_i^{jk},\qquad
\widehat H(\overline{\mathbf6})_i^{jk}
=\varepsilon^{jk\ell}H(\overline{\mathbf6})_{i\ell},
$$

$$
H(\mathbf3_S)^i=s^i,\qquad H(\mathbf3_A)^i=a^i.
$$

The exact reconstruction is

$$
\begin{aligned}
H_i^{jk}={}&H(\mathbf{15})_i^{jk}
+\widehat H(\overline{\mathbf6})_i^{jk}
+\frac14\left(\delta_i^jH(\mathbf3_S)^k
+\delta_i^kH(\mathbf3_S)^j\right)\\
&+\frac12\left(\delta_i^jH(\mathbf3_A)^k
-\delta_i^kH(\mathbf3_A)^j\right).
\end{aligned}
$$

Therefore

$$
\mathbf3\otimes\mathbf3\otimes\overline{\mathbf3}
=\mathbf{15}\oplus\overline{\mathbf6}
\oplus\mathbf3_S\oplus\mathbf3_A.
$$

The projected tensors satisfy

$$
H(\mathbf{15})_i^{jk}=H(\mathbf{15})_i^{kj},\qquad
H(\mathbf{15})_r^{rk}=H(\mathbf{15})_r^{kr}=0,
$$

$$
\widehat H(\overline{\mathbf6})_i^{jk}
=-\widehat H(\overline{\mathbf6})_i^{kj},\qquad
\widehat H(\overline{\mathbf6})_r^{rk}
=\widehat H(\overline{\mathbf6})_r^{kr}=0,
$$

$$
H(\overline{\mathbf6})_{i\ell}
=H(\overline{\mathbf6})_{\ell i}.
$$

Check the dimensions explicitly:

$$
27=15+6+3+3.
$$

The irreducible 15 and embedded bar6 are trace-free. Never impose those trace
conditions on the reducible raw tensor; doing so deletes the triplets.

For a tensor of dual variance $\bar H^i_{jk}$, project the lower pair directly. With
$\bar S^i_{jk}=\bar H^i_{(jk)}$, $\bar A^i_{jk}=\bar H^i_{[jk]}$,
$\bar s_k=\bar S^r_{rk}$, and $\bar a_k=\bar A^r_{rk}$,

$$
H(\overline{\mathbf{15}})^i_{jk}
=\bar S^i_{jk}-\frac14(\delta^i_j\bar s_k+\delta^i_k\bar s_j),
$$

$$
\widehat H(\mathbf6)^i_{jk}
=\bar A^i_{jk}-\frac12(\delta^i_j\bar a_k-\delta^i_k\bar a_j),
\qquad
H(\mathbf6)^{i\ell}=\frac12\varepsilon^{\ell jk}
\widehat H(\mathbf6)^i_{jk}.
$$

Thus $(1,2)=\overline{\mathbf{15}}\oplus\mathbf6\oplus
\overline{\mathbf3}_S\oplus\overline{\mathbf3}_A$. Likewise a two-lower-index
tensor decomposes as

$$
H_{ij}=H(\overline{\mathbf6})_{ij}+\varepsilon_{ijk}H(\mathbf3)^k,
\qquad H(\mathbf3)^k=\frac12\varepsilon^{kij}H_{[ij]}.
$$

These are dual Young projectors, not process-specific conjugation tables.

Other common products are

$$
H^i_j=H(\mathbf8)^i_j+\frac13\delta^i_jH(\mathbf1),
\qquad H(\mathbf1)=H^r_r,
$$

$$
H^{ij}=H(\mathbf6)^{ij}+\varepsilon^{ijk}H(\overline{\mathbf3})_k,
$$

$$
H(\mathbf6)^{ij}=H^{(ij)},\qquad
H(\overline{\mathbf3})_k=\frac12\varepsilon_{kij}H^{[ij]},
$$

and $H^i$ is a 3. For representations outside these common cases, derive the
Littlewood-Richardson product and Young projectors from the input index content;
do not substitute a stored process answer.

## 4. Local Standard-Model four-quark operator inventory

Use

$$
(\bar x y)_{L,R}=\bar x\gamma_\mu(1\mp\gamma_5)y.
$$

For a heavy transition $Q\to q_0$, define

$$
\begin{aligned}
Q_3&=(\bar q_{0\alpha}Q_\alpha)_L
\sum_{f\in F_\mu}(\bar f_\beta f_\beta)_L,&
Q_4&=(\bar q_{0\alpha}Q_\beta)_L
\sum_{f\in F_\mu}(\bar f_\beta f_\alpha)_L,\\
Q_5&=(\bar q_{0\alpha}Q_\alpha)_L
\sum_{f\in F_\mu}(\bar f_\beta f_\beta)_R,&
Q_6&=(\bar q_{0\alpha}Q_\beta)_L
\sum_{f\in F_\mu}(\bar f_\beta f_\alpha)_R,
\end{aligned}
$$

$$
\begin{aligned}
Q_7&=\frac32(\bar q_{0\alpha}Q_\alpha)_L
\sum_f e_f(\bar f_\beta f_\beta)_R,&
Q_8&=\frac32(\bar q_{0\alpha}Q_\beta)_L
\sum_f e_f(\bar f_\beta f_\alpha)_R,\\
Q_9&=\frac32(\bar q_{0\alpha}Q_\alpha)_L
\sum_f e_f(\bar f_\beta f_\beta)_L,&
Q_{10}&=\frac32(\bar q_{0\alpha}Q_\beta)_L
\sum_f e_f(\bar f_\beta f_\alpha)_L.
\end{aligned}
$$

Here `f` in the conventional display weight $e_f$ is the bound dummy variable
that the machine authority names `sum_light`.  The compiled semantic weight is
therefore `(3/2)e_sum_light`, matching the field endpoints and declared flavor
domain exactly, while the displayed operator formula retains $e_f$.  Projection
must not accept an undeclared machine flavor `f` or widen the declared domain.

For charm, use the Notes ordered-leg convention

$$
\lambda^{(c)}_{q_1q_2}=V_{cq_1}^*V_{uq_2},\qquad
\lambda_b^{(c)}=V_{cb}^*V_{ub}.
$$

The operator basis is

$$
\begin{aligned}
\mathcal H_{\mathrm{eff}}^{\Delta C=1}
=\frac{G_F}{\sqrt2}\Bigg[
&\sum_{q_1,q_2=d,s}\lambda^{(c)}_{q_1q_2}
\left(C_1Q_1^{q_1q_2}+C_2Q_2^{q_1q_2}\right)\\
&-\lambda_b^{(c)}
\left(\sum_{a=3}^{10}C_aQ_a\right)
\Bigg]+\mathrm{h.c.},
\end{aligned}
$$

$$
Q_1^{q_1q_2}=(\bar q_{1\alpha}c_\beta)_L
(\bar u_\beta q_{2\alpha})_L,\qquad
Q_2^{q_1q_2}=(\bar q_{1\alpha}c_\alpha)_L
(\bar u_\beta q_{2\beta})_L.
$$

For bottom, let $b\to p q\bar r$, where $q=d,s$ and $p,r=u,c$, and define

$$
\lambda_{pr}^{(q)}=V_{pb}V_{rq}^*,\qquad
\lambda_t^{(q)}=V_{tb}V_{tq}^*.
$$

Separate the net-charm sectors explicitly:

$$
\begin{aligned}
\mathcal H_{\mathrm{eff}}^{\Delta B=1}
=\frac{G_F}{\sqrt2}\sum_{q=d,s}\Bigg\{
&\sum_{p=u,c}\lambda_{pp}^{(q)}
\left(C_1Q_1^{pp;q}+C_2Q_2^{pp;q}\right)\\
&+\sum_{(p,r)=(c,u),(u,c)}\lambda_{pr}^{(q)}
\left(C_1Q_1^{pr;q}+C_2Q_2^{pr;q}\right)\\
&-\lambda_t^{(q)}
\left(\sum_{a=3}^{10}C_aQ_a^{(q)}\right)
\Bigg\}+\mathrm{h.c.},
\end{aligned}
$$

$$
Q_1^{pr;q}=(\bar p_\alpha b_\beta)_L(\bar q_\beta r_\alpha)_L,
\qquad
Q_2^{pr;q}=(\bar p_\alpha b_\alpha)_L(\bar q_\beta r_\beta)_L.
$$

Explicit Q3-Q10 terms have net charm zero. The $p\ne r$
current-current sectors describe $b\to c\bar u q$ and $b\to u\bar c q$;
do not manufacture a net-charm-changing neutral-penguin operator by relabeling.

### 4.1 Color-definite sources and the Fierz restriction

The members of each pair $(Q_{2n-1},Q_{2n})$, $n=1,\ldots,5$, have identical
fields and flavor content and differ only in color labels. From every such
literal pair (each transition and heavy-pair term) Module 1 builds

$$
O_\pm^{(n)}=\frac12\left(Q_{2n}\pm Q_{2n-1}\right),\qquad
C_\pm^{(n)}(\mu)=C_{2n}(\mu)\pm C_{2n-1}(\mu),
$$

so $C_{2n-1}Q_{2n-1}+C_{2n}Q_{2n}=C_+^{(n)}O_+^{(n)}+C_-^{(n)}O_-^{(n)}$ with
the CKM monomial unchanged. The color tensor of $O_+$ ($O_-$) is symmetric
(antisymmetric) under exchange of the two produced-quark colors, equivalently
of the two incoming fields: the active heavy field and the current-2 field.
Source ids are `O+12[transition]`, `O-12[transition]`, `O+34`, ..., `O-910`,
with the literal heavy-pair suffixes. Each source keeps
`color_symmetry`, `constituents` (literal ids, fingerprints, relative signs,
color labellings), `operator_definition` and `wilson_definition`. Modules 2-9
consume only these sources, and CKM times $C_\pm^{(n)}$ is their
short-distance multiplier.

For $(V-A)\otimes(V-A)$, pairs $n=1,2,5$, the Fierz identity gives
$Q_{2n-1}(H)=Q_{2n}(H^{\rm T})$, where $H^{\rm T}$ exchanges the two
produced-quark flavor indices. When both produced quarks are light they form
one same-variance index pair $P$, and

$$
\langle O_\pm^{(n)}(H)\rangle=
\left\langle Q_{2n}\!\left(\tfrac12(1\pm P)H\right)\right\rangle .
$$

Project the $(1\pm P)/2$ part of the literal field tensor. Thus $O_+$ keeps
$\mathbf{15},\mathbf3_S$ of $H_k^{ij}$ ($\mathbf6$ of $H^{ij}$) and $O_-$ keeps
$\bar{\mathbf6},\mathbf3_A$ ($\bar{\mathbf3}$ of $H^{ij}$).
The complete light-sum delta of $O_\pm^{(2)}$ becomes a definite $\mathbf3_S$
(coordinate 2) or $\mathbf3_A$ (coordinate $-1$) instead of the linked `3_P`;
the charge-octet triplet of $O_\pm^{(5)}$ splits likewise. The LR pairs
$n=3,4$ and sources with a heavy produced quark keep every sector, including
the linked embeddings, for both signs. This removes the duplicate reduced
amplitudes that independent $Q_{2n-1}$ and $Q_{2n}$ sources would assign to
one Fierz-identical matrix element.

## 5. Charm component generation

Generate each operator separately. For Q1 and Q2,

$$
(H_{\mathrm{cc}})_k^{ij}
=\sum_{q_1,q_2=d,s}\lambda^{(c)}_{q_1q_2}
e_{q_1}^i e_u^j\bar e_{q_2,k}.
$$

The QCD-penguin and EWP tensors are

$$
(H_{\mathrm P})_k^{ij}=e_u^i\delta^j_k,
$$

$$
(H_{\mathrm{EW}})_k^{ij}
=\frac32e_u^i\mathcal Q^j_k,\qquad
\mathcal Q^i_j=\operatorname{diag}\left(\frac23,-\frac13,-\frac13\right),
\qquad \mathcal Q^i_i=0,
$$

For a complete unweighted `{u,d,s}` sum,
$(H_{\mathrm P})_k^{ij}=h^i\delta_k^j$ and its 15 and bar6 projections
vanish. Its triplet multiplicity coordinates satisfy

$$
H_{\mathrm P}(\mathbf3_S)^i=2h^i,\qquad
H_{\mathrm P}(\mathbf3_A)^i=-h^i.
$$

They are a fixed multiplicity-space combination, not two independent QCD
penguin spurions. Downstream IRA/TDA construction of an LR source must
therefore use one physical `3_P` sector with embedding coordinates $(2,-1)$ in
the $(\mathbf3_S,\mathbf3_A)$ projector basis; for LL sources the Fierz
projection of Section 4.1 keeps one coordinate. The runtime must obtain these
coordinates by evaluating the displayed delta tensor with the same projector
code used for arbitrary raw components; they are a representation rule, not a
stored decay answer. The EWP light tensor transforms as

$$
\mathbf3\otimes\mathbf8
=\mathbf{15}\oplus\overline{\mathbf6}\oplus\mathbf3,
$$

and its single triplet is likewise passed downstream as one `3_EW` sector of
an LR source, not two independent trace sectors. The projector audit may display both trace
coordinates because they are needed for exact reconstruction; coefficient
assignment follows the physical operator embedding.

Do not use either complete-sum shortcut for a restricted penguin domain. If
the pair sum runs only over a proper subset of `{u,d,s}`, its diagonal tensor
is not proportional to $\delta^i_j$ and contains both singlet and octet
pieces. Run the full projector and propagate every nonzero traceless irrep and
both triplet-multiplicity copies. A light-sum source carries no heavy-pair
metadata; explicit nonlight pair records alone carry `pair_flavor` and
`heavy_pair_terms`.

Exact current-current CKM components may populate triplet traces; only after a stated
CKM approximation may the leading charm Hamiltonian be reduced to
$\mathbf{15}\oplus\overline{\mathbf6}$.

## 6. Bottom component generation

For $b\to p q\bar r$, strip the heavy fields and generate

$$
\begin{array}{c|c|c}
p&r&\text{raw light tensor}\\ \hline
u&u&(H_{\mathrm{cc}})_k^{ij}=e_u^i e_q^j\bar e_{u,k}\\
c&u&(H_{\mathrm{cc}})^i_k=e_q^i\bar e_{u,k}\\
u&c&(H_{\mathrm{cc}})^{ij}=e_u^i e_q^j\\
c&c&(H_{\mathrm{cc}})^i=e_q^i
\end{array}
$$

For explicit bottom penguins,

$$
(H_{\mathrm P}^{(q)})_k^{ij}=e_q^i\delta^j_k,\qquad
(H_{\mathrm{EW}}^{(q)})_k^{ij}=\frac32e_q^i\mathcal Q^j_k.
$$

Here a symbolic down-type flavor $q$ has the declared domain
$q\in\{d,s\}$. It is not a generic light flavor and must never inherit the
fallback domain $\{u,d,s\}$.

At the bottom scale split every active-flavor sum before projection:

$$
\sum_{f\in F_\mu}w_f\bar f f
=\sum_{\ell=u,d,s}w_\ell\bar\ell\ell
+\sum_{h\in F_\mu\setminus\{u,d,s\}}w_h\bar h h.
$$

The unweighted light sum is a flavor singlet delta. The charge-weighted light
sum is the charge octet. A heavy pair such as $c\bar c$ is also an SU(3)_F
singlet but must retain its `pair_flavor` and external-versus-contracted tag.
The compiler therefore emits one light-sum source and one source for every
heavy flavor in the active set for each $Q_{3\text{--}10}$. The latter carries
only the remaining light legs in its Hamiltonian index signature, while its
barred and unbarred heavy fields remain in the Wick record. Do not hide this
split inside a named decay branch or reconstruct it from the requested final
state.

## 7. Penguin distinctions

Keep these mechanisms distinct:

1. explicit Q3-Q10 operators in the effective Hamiltonian;
2. RG mixing of Q1,Q2 into penguin Wilson coefficients;
3. penguin Wick contractions or long-distance rescattering generated by
   matrix elements of Q1,Q2.

The third item is handled during graph/Wick-contraction analysis. It does not
authorize rewriting a Q1,Q2 operator record as Q3-Q10 in Module 1.

## 8. Validation and output

For every operator output:

- ordered raw light-flavor tensor and sparse nonzero components;
- for a color-definite source, its constituents, color symmetry, $C_\pm$
  definition and, when the Fierz restriction applies, the projected
  produced-pair tensor that every irreducible projection uses;
- CKM and Wilson coefficient without silently changing CKM basis;
- for every exact component `value_term`, one typed short-distance
  multiplication AST containing the component-specific CKM expression, Wilson
  coefficient, canonical operator-record fingerprint, scale, and scheme;
- every irreducible projection, including multiplicity labels;
- permutation symmetries and trace constraints;
- dimension count and exact reconstruction of the raw tensor;
- retained heavy-pair, color, chirality, scale, and scheme metadata.

Run this audit for the complete compiled source inventory before testing whether
a source can reach the requested final-state Fock sector. Construct the raw
component support from each record's ordered fixed, symbolic, and summed flavor
legs. A declared flavor domain is immutable input: a projector may not widen
`sum_light: [u,d]` to `[u,d,s]`. Keep CKM and Wilson factors as exact symbolic monomials in that sparse
support. The typed monomial AST is the unique downstream physical multiplier;
its display string is not parsed, and its source-level CKM/Wilson fields are
provenance rather than a second multiplier. Numerical probes may be used only
for later rank evaluation and must
not define which physical components are nonzero. Perform the projector check
over exact rational coefficients and emit the
nonzero projected tensors, the $(p,q)$ and dimension of every irrep, a proof
that their dimension sum equals $3^{N_u+N_l}$, plus a source-level
reconstruction Boolean. Endpoint
incompatibility may later remove a source from TDA/Module 6, but it must not
erase this Module 1 certificate.

With `theory_scope.su3_breaking: "first_order"` Module 1 also records one
physical spurion, `project_hamiltonian.flavor_breaking_spurion()` (schema
`su3-flavor-breaking-spurion`): tensor `S` (LaTeX \(\mathcal S\)), irrep
\((1,1)\), traceless, index shape \((1,1)\), exact radical components
\(\mathcal S^a{}_b=\mathrm{diag}(1,1,-2)/\sqrt6\) and a content fingerprint.
Every order-1 twin sector \(H(R)\otimes\mathcal S\) shares it with the
projector and multiplicity embedding of its parent; the SU(3)-limit sectors
and their projections are unchanged.

Reject a result if an upper/lower assignment is inconsistent, a projector fails
reconstruction, an irrep dimension is missing, or operator sources were merged
before their metadata were compared. Literature component tables are external
benchmarks only and must never be stored as expected answers.

Literature links:

- [Weak Hamiltonian, CP Violation and Rare Decays](https://arxiv.org/abs/hep-ph/9806471)
- [SU(3)-Flavor Anatomy of Non-Leptonic Charm Decays](https://arxiv.org/abs/1211.3734)
- [Model-independent electroweak penguins in B decays to two pseudoscalars](https://arxiv.org/abs/hep-ph/9810482)
- [Charmed baryon decays: \(SU(3)_F\) breaking and CP violation](https://arxiv.org/abs/2506.19005)
