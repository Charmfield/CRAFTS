# Graph-Derived TikZ-Feynman TDA Diagrams

Use this reference when drawing topological/quark-flow diagrams for TDA
amplitudes.  The diagram is a rendering of a graph AST; it is not an independent
source of topology information.

## Required Preamble

```tex
\usepackage{tikz}
\usepackage{adjustbox}
\usepackage[compat=1.1.0]{tikz-feynman}
\tikzfeynmanset{warn luatex=false}
\usetikzlibrary{positioning,decorations.pathmorphing,decorations.pathreplacing,decorations.markings,calc,arrows.meta}
```

Use manual coordinates.  Do not use automatic graph-layout keys, because the
skill must compile with ordinary `pdflatex`/`latexmk -pdf`.

## Diagram Grammar

- Generate and seal the topology graph in Module 3 before drawing from that
  graph AST with the internal renderer.
- Do not hand-draw a free-form TikZ figure when a graph AST is available.
- Render each panel through a `tikzpicture` containing a `feynman` environment,
  explicit `\vertex` declarations, and one `\diagram*` edge block.  This mirrors
  the declared source-column grammar and keeps quark-line flow readable.
- Wrap every panel in `\begin{minipage}[b]{...}`. The optional argument is
  square-bracket `[b]`, not `{b}`. Give every row a fixed number of equal-width
  minipages and use empty bottom-aligned placeholders for missing final columns;
  this keeps the bottoms and topology-label baselines equal without changing
  any panel's quark coordinates.
- For an operator-resolved figure, group geometric panels in this order:
  tree, penguin, and self-energy. Do not draw textual class headings.
  Use $T_i$, $P_i$, and $\Sigma_i$ as the respective panel-label families,
  with numbering local to each family. A loop-free external
  emission/exchange/annihilation routing with a `Q1-Q2` realization is $T_i$,
  including tree annihilation. If the same visible graph also has `Q3-Q10`
  sources, draw it once as $T_i$ and retain every source in the AST. A
  loop-free external routing supported only by direct `Q3-Q10` operators is
  $P_i$, as are explicit inter-current penguin contractions. `Self-energy`
  means a same-current self-contraction and is labeled $\Sigma_i$.
- Classify with both source support and loop incidence. Do not turn
  `Q1-Q2` tree annihilation into a penguin merely because two initial lines
  meet the weak operator, and do not call a `Q3-Q10`-only flavor-diagonal
  external current a tree graph merely because its short-distance loop has
  already been absorbed into the Wilson coefficient.
- For a loop-free annihilation panel whose two operator currents have no visible
  connecting line, keep both crossed dots but place them compactly: use a
  vertical center separation of about $0.58\,\mathrm{cm}$ when clearance permits,
  rather than separating the initial and final current groups by a full row.
- Do not draw a `W` boson line. Mark the two bilinear-current endpoints of the
  local four-quark operator with `crossed dot` insertions. For `Q1-Q2` tree
  emission/exchange these coincide with the endpoints of the omitted charged
  weak connection. For a direct `Q3-Q10` insertion they are effective-current
  insertions and must not be described as literal charged-$W$ vertices. A
  flavor-diagonal external line such as
  $c_{\rm in}\mathbin{\to}\otimes\mathbin{\to}c_{\rm out}$ carries one crossed
  dot; the second dot lies on the other bilinear current. Do not replace this
  external contraction by a closed two-dot loop.
- Draw initial quark-flow lines horizontally from left to right.  Use parallel
  line spacing across all panels.
- All left-side quark labels in a panel must lie on one fixed vertical line, and
  all right-side quark or antiquark labels must lie on one fixed vertical line.
- Derive heavy-hadron labels from the declared valence slots. Group every
  multi-character LaTeX subscript, writing $B_{bc}$, $B_{cc}$, and $B_{bb}$;
  never emit raw `B_bc`, escaped `B\_bc`, or an ungrouped subscript. This is a
  rendering rule, not a process-specific label fixture.
- A quark line without a weak vertex is a single connected fermion edge and must
  show only one arrow.  A quark line with a weak vertex is split into two fermion
  edges, with the crossed-dot vertex at the line midpoint and one arrow on each
  side.  Compute that midpoint from the visible left and right line-end
  coordinates; do not keep a historical fixed `x` coordinate when label or brace
  spacing changes.
- Use a compact TikZ-Feynman fermion arrow marker.  Set
  `\tikzfeynmanset{arrow size=1.0pt}` in generated figures unless a later
  user review requests a different size.  Do not shrink arrows by replacing the
  `fermion` line style with a different hand-drawn arrow style.
- A nonparallel `q\bar q` pair comes only from a weak endpoint or from vacuum
  pair creation.  Its production vertex is an independent vertex; it must not be
  placed on an unrelated spectator or baryon quark line.
- The antiquark from a weak or vacuum endpoint may form the final meson with any
  available final quark.  The graph generator must enumerate that assignment;
  it must not force the antiquark to pair with the quark emitted at the same
  endpoint.
- If a created `q\bar q` pair is split between the final meson and final baryon,
  draw the two outgoing pair lines as a local pair above the upper spectator
  line whenever possible.  The pair-production crossed dot must not sit on a
  spectator line, and the omitted weak connection between crossed dots should
  not cross spectator quark lines merely because of the drawing layout.
- Use particle-composition brackets with the correct opening direction: the
  initial `\mathbf B_c` bracket opens toward the three initial quark lines, while
  final-state brackets on the right open back toward their quark content.
- Particle-composition brackets are drawn from fixed vertical coordinates, not
  from text-node anchors whose widths differ.  If meson and baryon groups would
  overlap, move one final-particle group outside the other's vertical span or
  reorder the quark rows; do not allow visually overlapping brackets.
- All final-state particle-composition brackets in a panel must lie on the same
  fixed vertical line.  Avoid overlap by moving the final-particle group outside
  the other group's vertical span or by reordering the quark rows, not by shifting
  one final-state bracket to another horizontal position.
- Particle labels are outside braces.  Quark labels inside the braces describe
  particle composition and flow labels, not SU(3) tensor variance.
- For three-body and multi-body final states with repeated multiplet types, do
  not display slot numbers on the final-particle brace labels.  Internal graph
  slots may still be named `P_1`, `P_2`, `V_1`, etc. for the graph AST and tensor
  construction, but the rendered labels should be `P`, `P`, `V`, etc.
- Separate internal topology identity from the public panel label. Keep
  graph-AST IDs such as `G1` and `D3` unchanged, but display a rule-derived
  class label $T_i$, $P_i$, $\Sigma_i$, or $G_i$. Render every numeric part as
  a true mathematical subscript. Never infer the class from the internal-ID
  prefix, and never add a class heading to compensate for an ambiguous label.
- Quark and antiquark routing from the same endpoint must meet at the endpoint.
  In generated TikZ, draw the line to an empty coordinate vertex and place the
  text label separately; do not let the line terminate on the boundary of a text
  node, because this can make the quark and antiquark lines look disconnected.
- For a `q\bar q` pair vertex, especially a vacuum-pair vertex with no crossed
  dot marker, use a zero-size TikZ coordinate as the common endpoint and keep
  the pair lines in the same `diagram*` `fermion` style as all other quark-flow
  lines.  The line style and arrow shape must not change merely to force the
  two slanted lines to meet.
- Whenever several vacuum-created `q\bar q` vertices admit a common horizontal
  coordinate with straight, noncrossing branches and the required clearance,
  place all compatible source points on that one vertical column. This includes
  sources that feed different final particles. Search every allowed
  final-particle order, within-particle quark-row order, and compact vertical
  spacing before treating a common column as impossible. Only a genuinely
  incompatible cyclic pairing, for which common-column vertices necessarily
  coincide or straight branches necessarily cross, may retain separate
  horizontal lanes. Never stagger a compatible set as a shortcut or add a bent
  cosmetic connector.
- Use zero-size coordinate endpoints for quark-flow line ends, and place labels
  as separate text nodes very close to those coordinates.  Do not use an empty
  TikZ-Feynman vertex as a line endpoint when it creates an unnecessary visual
  gap between the line and the label.
- Place labels close to the line endpoints, then place the particle-composition
  braces close to the labels without overlap.  It is invalid for a quark label,
  an antiquark label, or a particle label to overlap a brace, but excessive
  whitespace between labels and braces should also be avoided.
- Do not draw an extra connector inside a final-state brace to show that two
  labels belong to the same final meson or baryon.  Final-state membership is
  represented by the brace grouping and by the graph AST, not by additional
  non-physical line segments.
- Never route a pair-created branch through a rectangular or curved
  final-state gutter.  Such a detour changes the visual quark-flow grammar and
  is not a valid cure for a crossing.  Reorder complete final-particle groups
  and their internal rows instead; if necessary, relax only the preferred
  exterior placement of an inter-current loop.
- Pair-created quark and antiquark routing must end on the common final-label
  vertical line.  The antiquark line arrow runs back toward the pair-production
  point, not away from it.

## Current Visual Baseline Invariants

These invariants are process independent.  They summarize the current accepted
direction of user review and must be preserved unless a later review explicitly
changes them.

- The figure is derived from the graph AST; a rendered picture is never an input
  answer and never defines the topology by itself.
- No explicit `W` line is drawn.  The two weak endpoints are represented only by
  crossed dots.
- An initial constituent contracted into a weak current is never omitted. If
  that current continues to a final constituent, draw one horizontal line
  through the crossed dot and retain both Wick-edge IDs in the AST. If it has
  no external continuation, draw a horizontal half-line from the initial label
  to that crossed dot. Apply the same rule to the active heavy quark or
  antiquark; stripping its SU(3) flavor index never removes its quark-flow line.
  If two initial constituents annihilate in the same current, place their left
  endpoints at distinct vertical positions and converge both fermion lines on
  the one crossed dot; never overlay the two incoming segments or labels.
  Use the reversed TikZ-Feynman arrow direction for an antiquark through-line
  or incoming antiquark stub.
- Distinguish the two four-quark internal-contraction geometries from the Wick
  incidence data. If the contracted quark and antiquark belong to different
  weak currents, first try moving their weak host row to the outer boundary of
  the quark stack. If two initial valence legs feed the two dots, first test the
  two adjacent outer rows; on the upper exterior the left dot is on the upper
  row and the right dot on the adjacent lower row. Build both upper and lower
  candidates and choose the clear exterior, preferring upper only on a tie.
  When no straight, contiguous final-state embedding exists with an exterior
  host, retain direct quark branches and permit the loop on an interior host.
  Open a local vertical corridor by shifting complete rows above or below the
  host; never shrink the loop or bend a quark branch. Attach the path to the right side
  of the left crossed dot and the left side of the right crossed dot. The path
  is the major $270^\circ$ circular arc, approximated by three continuous
  $90^\circ$ cubic Bezier segments using
  $\kappa=4(\sqrt2-1)/3$. Keep one fermion arrow on the complete path. Enforce
  at least $0.90\,\mathrm{cm}$ weak-dot center separation, sample every segment,
  and reject any collision or insufficient clearance. Test horizontal extent
  against the actual brace column minus its clearance, not against the quark
  endpoint column. The two weak dots must also be horizontally centered as one
  pair in the visible quark-flow span. For visible endpoints $x_L,x_R$ and dot
  centers $x_1,x_2$, enforce
  $x_1-x_L=x_R-x_2$ and record both run lengths. Every inter-current panel uses
  the same declared visual radius $0.88\,\mathrm{cm}$ within
  $0.02\,\mathrm{cm}$; choose the dot separation from their vertical offset so
  this radius remains fixed. Reject a source/PDF mismatch even when the computed
  center and radius pass. Never replace this path
  by a small interior cap. If both contracted legs belong to the same current, draw instead a
  finite-radius fermion self-loop tangent to that current's crossed dot. The
  self-energy circle has radius at least $0.44\,\mathrm{cm}$ and lies to the
  right or left of the weak vertex, not above or below it. First try the host
  row or detached dot on the outer boundary. Compute both side placements,
  prefer the right whenever both are clear, and use the left only when right is blocked.
  If the omitted direct weak connection to that exterior dot would cross a
  quark line, move the dot into an adjacent internal corridor and shift whole
  rows to clear the unchanged circle; do not draw or route the omitted line.
  Require at least $0.14\,\mathrm{cm}$ net clearance to the nearest unrelated
  quark line; do not shrink the circle to pass. Certify the full envelope
  against quark segments, pair-production vertices, other weak vertices, and
  panel bounds. Draw one compact fermion-flow arrow away from the crossed dot.
  The
  directed contraction also remains explicit in the graph AST. Never replace
  the inter-current three-quarter loop by a one-dot self-loop, or vice versa.
- The layout report for every inter-current loop records `outward_side`, the
  weak-row boundary certificate, the three Bezier control-point pairs, the
  curve bounding box, loop radius, weak-pair center offset, visible left/right
  run lengths and their imbalance, and minimum clearance. The automatic gate
  fails if the radius or centering relation is violated. For every self-loop it records
  exterior or interior-corridor placement, left/right choice, the nearest
  unrelated quark segment, and actual net
  clearance. These values are computed from coordinates and are never fixtures.
- Keep either internal-contraction curve clear of every spectator/final line.
  Reorder complete quark rows and final-particle groups instead of sloping a
  direct line. A separate vacuum-created $q\bar q$ pair remains attached only
  to its own pair coordinate and is not joined to the internal contraction.
- If exterior placement forces a pair-created branch to cross a spectator for
  every row ordering, exterior placement loses priority. Search interior-loop
  corridors with the same declared radius and require every pair-created
  branch to remain one direct TikZ-Feynman edge. Record the placement mode as
  `interior_clearance_corridor`; any pair-branch detour is an automatic hard
  failure.
- A crossed dot on a horizontal quark line sits at the midpoint of the visible
  line segment.  Pair-production crossed dots sit at the independent pair vertex,
  not on another quark line.
- A pair-production crossed dot must be vertically centered between the outgoing
  quark and antiquark endpoints of that pair. The coordinate must equal their
  exact arithmetic midpoint, not merely lie somewhere inside their interval.
  Do not move the crossed dot
  toward the omitted weak connection to avoid a crossing; adjust final-particle
  row order or compact spacing instead.
- Horizontal initial quark lines with no weak insertion are continuous single
  fermion edges with one arrow.  Horizontal lines with a weak insertion are two
  fermion edges meeting at the crossed dot, with one arrow on each side.
- Treat horizontality as a coordinate constraint, not a visual suggestion:
  every direct initial-to-final quark flow has identical left/right $y$
  coordinates. Never remove a crossing by sloping a spectator or direct active
  line; reorder final slots and particle groups instead. Only an internal
  contraction, a separately produced $q\bar q$ pair, or two initial
  constituents proven by the graph AST to annihilate at the same weak-current
  vertex may be slanted/curved.
- Fermion arrows use the compact `arrow size=1.0pt` setting; the arrow marker
  should be visibly smaller than TikZ-Feynman's default while preserving the
  same quark-flow line style.
- Slanted pair-created `q\bar q` lines meet at exactly one zero-size coordinate
  vertex.  The renderer may not change their TikZ-Feynman fermion style or arrow
  convention merely to make them meet.
- Distinct pair-creation and weak-current vertices must have
  distinct coordinates. Assign separate horizontal lanes when midpoint heights
  coincide; do not collapse independent vertices into one apparent source.
  Use nominal lane spacing of $0.48\,\mathrm{cm}$ and require at least
  $0.44\,\mathrm{cm}$ separation whenever either endpoint is a vacuum-pair
  vertex. When an independent weak pair source and a vacuum pair source have
  coincident or nearby vertical midpoints, require at least
  $0.72\,\mathrm{cm}$ center separation so that the two physical production
  vertices cannot look like one four-line fan. Two weak-current dots on distinct parallel rows may use the smaller
  row spacing fixed by the quark-line stack. The clearance test includes a
  weak-current dot even when that current has no external final-state leg.
- Left labels share one vertical alignment, right quark labels share one vertical
  alignment, and all right final-state braces share one vertical alignment.
- Labels should be close to their line endpoints and braces should be close to
  labels, but no quark label, antiquark label, topology label, or particle label
  may overlap a brace.
- Use `\footnotesize` for quark and particle-composition labels in generated
  review figures unless a process becomes too crowded.  If the larger labels
  approach a brace, first move the brace column slightly outward; do not shrink
  the graph or change the quark routing to hide the collision.
- Meson or baryon membership is shown only by right-side brace grouping and the
  graph AST.  Do not draw extra connector marks inside a brace.
- If the omitted weak connection between crossed dots would visually cross an
  unrelated quark line, reorder the rows or final-particle groups when the graph
  permits it; do not move a weak endpoint onto an unrelated line. In a pure
  tree panel only, a final-particle adjacency cycle may leave no straight
  embedding after exhaustive row permutations. Then certify an undrawn route
  outside the complete fermion stack. This exception changes no visible quark
  edge and is forbidden for panels containing an internal penguin or self-loop.
  A direct crossing-free candidate always outranks this fallback, even if it
  requires nested pair-source columns, separate source lanes, or a wider group
  ordering.
- A weak current with no external final-state leg is not placed generically
  above the whole panel. Put its crossed dot on the adjacent empty side of the
  active-current dot, so their omitted connection crosses no horizontal line.
  In an internal-contraction panel, never replace that direct connection by an
  exterior polyline; change the row layout and keep the loop radius fixed. The
  final figure contains no explicit `W` line in either case.
- For three-body or multi-final-particle diagrams, crossing avoidance is a hard
  requirement, not a preference.  Do not keep a fixed vertical order such as
  `P_1`, `B`, `P_2` when it forces visible quark-flow lines or the omitted weak
  connection to cross unrelated quark lines.  The renderer must try allowed
  final-group orders and within-group row orders, then choose a no-crossing
  layout without changing the graph AST.
- For `W`-emission in a multi-final process, do not impose a shortcut rule that
  places the charm-line final group between the two final groups fed by the
  weak-produced `q\bar q` pair.  That can remove the omitted-`W` crossing while
  forcing the pair-created quark line through the charm horizontal line.  The
  renderer must enumerate all final-group orders and decide from actual segment
  intersections of both visible quark-flow lines and the omitted weak
  connection.
- Pair-created `q\bar q` vertices in multi-final-particle panels should be
  placed in the vertical gap between the two final groups they connect.  The
  connected quark labels inside each group should be placed on the boundary row
  facing the other group, so the short slanted pair lines do not pass over any
  unrelated horizontal quark line.
- When the pair endpoint midpoint would land on an unrelated horizontal quark
  line, keep the midpoint rule and search a different final-group or within-group
  row order.  Do not fix the collision by offsetting the pair vertex away from
  the midpoint of its two outgoing lines.
- Do not satisfy crossing avoidance by pushing a pair-created vertex almost onto
  the final-label column.  The two slanted `q\bar q` lines must keep the same
  readable V-shape scale as the accepted two-body diagrams; move the vertex
  leftward and use vertical ordering to avoid crossings.
- The preceding rule governs the primary left-column search. If and only if
  that exhaustive search has no hard-feasible layout, run the audited
  mixed-side fallback. Enumerate subsets of two-leg pair sources by increasing
  cardinality and move only the smallest feasible subset beyond the common
  final braces. Keep all unaffected sources on their original left columns.
  Keep every final-state flavor symbol on the ordinary common label column
  ($x=4.05\,\mathrm{cm}$ in the reviewed grammar). For a moved source, begin
  each visible branch to the right of the complete flavor symbol
  ($x=4.50\,\mathrm{cm}$), then connect it directly to the source by one
  continuous straight TikZ-Feynman fermion segment. Use brace-relative source
  columns $x_{\rm brace}+0.55\,\mathrm{cm}$ for an outer fan,
  $x_{\rm brace}+0.45\,\mathrm{cm}$ for a fan containing one inner source, and
  $x_{\rm brace}+0.37\,\mathrm{cm}$ for a fan containing two inner sources.
  Never hide a branch behind a white label box, break it at the label, add a
  bend, or move every pair source merely because one source conflicts.
- If no no-crossing layout is found at the current compact spacing, widen the
  vertical spacing and search again.  Do not emit a review figure with visible
  line crossings and call it acceptable.
- Final-particle groups should be separated only enough to avoid label, brace,
  and line overlap.  Large empty vertical gaps between final particles are a
  layout failure; pull meson and baryon braces closer while keeping them
  visually distinct and aligned on the same right-side vertical line.
- Bottom alignment is a LaTeX box-layout constraint: each panel remains an
  independent TikZ-Feynman picture inside a `[b]` minipage. Do not imitate bottom
  alignment by moving weak vertices, sloping horizontal quark lines, or adding
  panel-specific vertical offsets to the graph geometry.

## Graph-To-Figure Contract

Every panel must be invertible:

1. The panel identifies its weak mechanism.
2. Every quark or antiquark line has one source and one final-particle target.
3. The right braces uniquely determine which quarks enter each final particle.
4. Repeated final-state multiplets may have identical display labels such as
   `P`; their slot identity is carried by the graph AST and their vertical brace
   grouping, not by rendered subscripts.
5. Dummy label changes do not change the graph signature.
6. The caption states that visible `q_i,q_j,...` labels are quark-flow labels.

## Reusable Styles

```tex
\tikzset{
  tdaLine/.style={/tikzfeynman/fermion,thin},
  tdaAntiLine/.style={thin,-{Stealth[length=1.7pt]}},
  tdaBracket/.style={decorate,decoration={brace,amplitude=4pt},thick,blue!70!black},
  tdaLabel/.style={font=\footnotesize},
  tdaParticle/.style={font=\footnotesize\bfseries},
  tdaTopo/.style={font=\small\itshape}
}
```

## Minimal Generated Panel Shape

The renderer should produce panels with this structure.  The concrete
labels and row assignments come from the graph AST; this snippet is a grammar
template, not a topology answer.

```tex
\begin{tikzpicture}
\begin{feynman}
\vertex (a1) {$c$};
\vertex[right=2cm of a1] (a2) {};
\vertex at (a2) [crossed dot] {};
\vertex[right=2cm of a2] (a3) {$q$};

\vertex[above=2.2em of a2] (m0) {};
\vertex at (m0) [crossed dot] {};
\vertex[right=1.6cm of m0] (m1) {$q$};
\vertex[below=1.4em of m1] (m2) {$\bar q$};

\vertex[below=2em of a1] (b1) {$q$};
\vertex[right=2cm of b1] (b2) {};
\vertex[right=2cm of b2] (b3) {$q$};

\diagram* {
  {[edges=fermion]
    (a1) -- (a2) -- (a3),
    (m2) -- (m0) -- (m1),
    (b1) -- (b2) -- (b3)
  }
};

\draw [decoration={brace}, decorate] ($(b1.south west)+(0.25em,0em)$)
  -- ($(a1.north west)+(0em,0em)$) node [pos=0.5,left] {$\mathbf B_c$};
\draw [decoration={brace}, decorate] (m1.north east)
  -- (m2.south east) node [pos=0.5,right] {$M$};
\draw [decoration={brace}, decorate] (a3.north east)
  -- (b3.south east) node [pos=0.5,right] {$\mathbf B_f$};
\end{feynman}
\end{tikzpicture}
```

## Generation-boundary visual validation

Apply these checks once at an explicitly requested topology-visualization
boundary:

- Apply the same non-crossing optimizer to two-body and multibody panels.
- Run a coordinate-free combinatorial pass before testing coordinates.
  Enumerate all final-particle block orders and all distinct constituent-row
  orders while preserving block contiguity. Direct pair spans must be laminar:
  disjoint or nested. Endpoint order $A\,B\,A\,B$ is a hard alternating-span
  conflict. Likewise, an unrelated horizontal initial line strictly inside the
  endpoint span of a direct pair fan is a hard conflict because one straight
  branch must cross it at every vertical spacing.
- Only combinatorially planar row orders enter the fixed-coordinate pass. The
  fixed-coordinate pass must use the reviewed pair-source columns, then search
  vertical corridor expansions, loop side or orientation, and hidden weak
  routes. Report `planar_embedding_found`,
  `planar_but_fixed_columns_infeasible`, or `strict_grammar_nonplanar`; do not
  collapse these outcomes into a generic renderer failure.
- A `strict_grammar_nonplanar` report is valid only after exhaustive finite
  enumeration. Store an audit certificate containing the number of legal row
  orders, rejected-order count, conflict-class histogram, and a
  minimum-conflict witness. If combinatorial orders survive but coordinates do
  not, store the fixed columns, number of coordinate candidates evaluated, and
  selected hard conflicts. Neither certificate is a physics-answer fixture.
- Check the coordinate-level clearance from every pair-production or weak-current
  vertex to every unrelated visible fermion segment, including horizontal
  initial lines, slanted pair branches, initial weak-current stubs, and visible
  line pieces on either side of another crossed dot. Segment incidence follows
  graph-edge ownership rather than accidental coordinate coincidence. A vertex
  lying exactly on an unrelated segment is an automatic hard failure, never a
  valid way to remove a crossing. A crossed dot belonging to an
  initial through-line is allowed on that line and is excluded from this test.
- Derive pair-source columns only from local interval containment of the two
  final endpoint rows. A two-leg $q\bar q$ fan containing no other pair fan has
  source $x=1.86\,\mathrm{cm}$, whether it is vacuum-created or carries a
  crossed weak dot. For one contained pair use
  $(x_{\rm outer},x_{\rm inner})=(1.86,2.86)\,\mathrm{cm}$. For two contained
pairs use $x_{\rm outer}=1.86\,\mathrm{cm}$ and
  $x_{\rm inner}=3.26\,\mathrm{cm}$ for the inner sources. Preserve exact
  vertical midpoint placement. In the two-inner case use the planar endpoint
  order outer, inner A, inner A, inner B, inner B, outer and symmetrically open
  the outer endpoint rows until each inner source has nonzero certified
  clearance from both outer branches. Never recenter one panel independently; if
  final-row reordering cannot realize these columns without a crossing or
  clearance failure, retain the topology and attach the corresponding audit
  status and certificate.
- If the complete left-column pass fails, enumerate mixed-side assignments in
  increasing number of moved two-leg sources. A source may be placed just
  beyond the final braces only when that move participates in a hard-feasible
  zero-crossing solution. Keep every unaffected source on its original left
  column. Pair spans on the same side must remain laminar; opposite-side fans
  occupy disjoint horizontal domains. Report the selected source IDs and every
  rejected subset. This is a runtime layout search, not a process-specific
  exception table.
- Record any remaining collision in the panel's layout status; it does not stop the run.
- Rendering is not an existence test. If every allowed row, group, lane, and
  spacing candidate fails these geometry rules, preserve the graph AST and its
  TDA tensor, report either `strict_grammar_nonplanar` or
  `planar_but_fixed_columns_infeasible`, and list the incompatible constraints.
  Never discard the topology because the renderer has not found a compliant
  drawing.

- A visual pass is not sufficient unless the graph-to-tensor check also passes.
