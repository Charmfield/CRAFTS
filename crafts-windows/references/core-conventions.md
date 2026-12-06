# Core SU(3)_F Conventions

## Indices and invariants

- Light flavors are `1=u`, `2=d`, `3=s`.
- Upper indices transform as the fundamental `{\bf 3}` and lower indices as `{\bf \bar 3}`.
- Repeated indices are summed only when one is upper and one is lower.
- The invariant tensors are `\delta^i_j`, `\varepsilon^{ijk}`, and `\varepsilon_{ijk}`, with `\varepsilon^{123}=\varepsilon_{123}=1`.
- Levi-Civita tensors are used only to convert equivalent SU(3) index forms, for example between an antitriplet one-index field and an antisymmetric two-index field.

## Representation-to-index rule

For an SU(3) irrep labeled by `(p,q)`:

- An annihilation operator carries `p` upper indices and `q` lower indices.
- A production operator carries `q` upper indices and `p` lower indices.
- Within one irreducible `(p,q)` tensor, the `p` upper indices are symmetric,
  the `q` lower indices are symmetric, and every upper-lower trace vanishes
  when both `p` and `q` are nonzero.
- All tensor expressions must close every upper index with exactly one lower index.

An explicit `(p,q)` in a process record is authoritative over every multiplet
alias. Use an alias only when no representation is supplied. In particular,
`(0,0)` declares a flavor singlet independently of the particle's display
name.

Examples:

- `{\bf 3}` is `(1,0)`: annihilation `T^i`, production `T_i`.
- `{\bf \bar 3}` is `(0,1)`: annihilation `T_i`, production `T^i`.
- `{\bf 8}` is `(1,1)`: annihilation and production may both be represented as one upper and one lower index, with a final-state transpose for outgoing matrices.
- `{\bf 15}` is `(2,1)`: use a spurion `H({\bf 15})_i^{jk}` symmetric in `j,k` and traceless on either upper index.

## Ordered slots versus physical statistics

Repeated external fields are first distinct ordered slots.  For (n) slots
carrying the same field type, construct the ordinary ordered tensor product
and the complete (S_n) slot action.  Membership in one multiplet does not by
itself replace (R^{\otimes n}) by \({\rm Sym}^nR\) or \(\wedge^nR\).

Keep two authorities separate:

- `slot_permutation_authority` stores the complete ordered-slot group action
  and synchronizes flavor components, Jacobi coordinates and momenta,
  helicities, spin frames, wave keys, flavor terms, and graph-local KPW
  support;
- `physical_identical_stabilizer` is derived for each physical component
  channel from canonical particle/component IDs.  Its order, equivalently the
  product of factorials of actually identical particle groups, is the sole
  phase-space statistics divisor and is applied exactly once in the rate.

The two objects have distinct schemas and fingerprints.  A complete (S_3)
slot action therefore has order six for three pseudoscalar-octet slots whether
the selected physical channel contains three different particles, two equal
particles, or three equal particles; the corresponding physical stabilizer
orders are respectively one, two, and six.

## Final-state transpose convention

Outgoing octet matrices are written with a transpose:

```tex
(\mathbf B_n^{\rm T})^i_j,\qquad
(P^{\rm T})^i_j,\qquad
(V^{\rm T})^i_j .
```

The transpose is a bookkeeping convention for final-state production fields.  It is not an additional SU(3) representation.

For TDA contractions, the octet baryon is often converted to a rank-three tensor:

```tex
(\mathbf B_n^{\rm T})_{ijk}
\equiv \varepsilon_{ij\ell}(\mathbf B_n^{\rm T})^\ell_k .
```

This tensor is antisymmetric in the first two lower indices and is not an independent representation.

The valence tensor need not have the canonical Dynkin rank. Infer an
epsilon-dual embedding from index variance, not from a decay name. The four
common conversions are

```tex
X^{ab}=\varepsilon^{abm}X_m,\qquad
X_{ab}=\varepsilon_{abm}X^m,
```

```tex
X_{abc}=\varepsilon_{abm}X^m_c,\qquad
\bar X^{abc}=\varepsilon^{abm}\bar X^c_m.
```

They cover heavy antitriplet baryons and their antiparticles, and the
rank-three valence realizations of light octet baryons and antibaryons. A
dummy-index or upper/lower conjugation of these relations is not a new process
rule.

Without an explicit `(p,q)`, the registered multiplet fixes the exchange
symmetry of its light valence slots: antisymmetric for the light pair of a
heavy antitriplet baryon and for the first two slots of a rank-three
(anti)baryon octet, symmetric for the light pair of a heavy sextet, and fully
symmetric for the (anti)decuplet.  The Wick enumeration applies these as
signed slot exchanges: related matchings share one signed orbit, and a
matching fixed by an odd exchange vanishes in the SU(3) limit, e.g. both
antisymmetric spectators of `B_c_bar3` entering the symmetric decuplet.
Such a matching is kept and drawn as a topology flagged
`vanishes_in_su3_limit`, because a first-order SU(3)-breaking spurion on one
of its lines lifts the cancellation.  Outgoing
antidecuplets use \((\overline{\mathbf B}_D^{\rm T})^{ijk}\), the production
form of the `(0,3)` field.

## Trace and zero rules

Delete these structures before applying KPW:

- Final octet-baryon traces: `(\mathbf B_n^{\rm T})^i_i=0`.
- Meson traces are retained in the default amplitude workflow: `(P^{\rm T})^i_i` and `(V^{\rm T})^i_i` are allowed contractions unless the user explicitly asks for an additional meson-octet trace convention in a separate calculation.
- Hamiltonian trace contractions forbidden by irreducibility, such as
  `H({\bf 15})_r^{jr}=H({\bf 15})_r^{rj}=0`.
- The corresponding trace of the embedded antisymmetric spurion
  `\widehat H({\bf \overline 6})_r^{jr}=0` when the trace is built from `\varepsilon^{jk\ell}H({\bf \overline 6})_{i\ell}`.
- Any contraction where a symmetric tensor is paired with a purely antisymmetric tensor over the same two indices.

Do not delete a whole irrep globally because one local contraction is KPW-forbidden.
