# Module 10 — experimental observables and preferred values

- [Boundary](#boundary)
- [Experimental-database mode](#experimental-database-mode)
- [Targets and formal sources](#targets-and-formal-sources)
- [Full-paper subagent evidence producer](#m10-paper-subagent-authority)
- [Physical observables and symbolic theory binding](#m10-physical-observables-symbolic-binding)
- [PDG bibliography coverage and exact fallback](#pdg-bibliography-coverage-and-exact-fallback)
- [Arithmetic and precision](#arithmetic-and-precision)
- [Presentation](#presentation)
- [Result and failures](#result-and-failures)

<a id="m10-boundary-authority"></a>
## Boundary

Perform one current-run experimental audit from the existing Module 9 census
and physical target identities. Retrieve formal evidence, extract observations,
apply the rules below, bind retained measurements to physical experimental
targets and complete observable left-hand sides, construct their symbolic
binding to ordered Module 9 amplitude fragments, and return one plain result.
Never rebuild Modules 0--9, substitute numerical mixing parameters, perform
downstream parameter estimation, or average measurements. Module 11 supplies
the user-approved mixing values to the already closed symbolic binding.

Keep the scientific facade exactly:

```python
run_module10(
    module9_index,
    *,
    as_of_date,
    module9_companion_indexes=(),
)
```

Keep `export_module10(...)` as the separate mechanical exporter defined in
`SKILL.md` and the
[machine-output reference](machine-output-and-streaming-export.md). Reject
caller-supplied papers, measurements, queries, mappings,
decisions, expected answers, and prior results. Read
[network routing](module10-network-routing.md) before retrieval.

## Experimental-database mode

By default a run uses the `SU(3) Database/database` folder beside the skill folder
(or `$SU3_DATABASE_ROOT/database`),
pinning the accepted package for its lifetime. A missing formal publication is
reported instead of silently reading a private draft. For deliberate candidate
review a run may name an explicit database (`experimental_database_dir` at
`_initialize_module10_run`; written by the hadron-decay-database workflow). The
skill stores none of its content. Right after Module 9 the pipeline compares the whole
run mode once with each database mode: parent registry multiplet, multiset of daughter
physical families (octet and nonet light mesons are one family, since their physical
states coincide) and spin-parities. Every mode file declares these in `mode_identity`
(registry keys, `spin_twice`, intrinsic parities), so a mode without measurements is
identifiable too. On a match, that mode's file is taken as a whole:

- Its conclusions are the primary retrieval. No paper or PDG search, acquisition or
  reading runs for the mode, and no reader or interface subagent is created. Each value keeps its source, locator, reported literal and
  numeric result; its `numeric_authority` is `experimental_database` with the original
  class (`formal_paper_fulltext` or `pdg_exact_listing_summary`) in `original_kind`.
  Each database measurement is one source estimate, and each value keeps its saved
  measured/calculated mark as `representation_role` (`native` when unmarked).
- Every record belongs to its database channel's physical target. Its own signatures
  keep the source's identities (for example a $\bar K^0$ final state), and the ordinary
  binding rules decide whether they bind. The only database channels the run omits are
  those identically zero under its Module 0 scenario, with ratios using them; any other
  unmatched channel is a contract error.
- Angular values enter through main's explicit `module10_database_convention_required`
  mapping from each database definition to a current Module 8 definition with its
  transform, or to none; equal symbols or convention IDs are not evidence. Main saw these
  database definitions in the Module 8 packet, before its definitions sealed.
- Reference values ([reference channels](#m10-reference-values)) are searched in the database's mode
  files and asked like in live mode; their PDG option is read live. Selection, export, report and
  Module 11 then run unchanged; the search
  summary carries the database update time, literature cutoff and omissions.
- A matched mode that records no measurement skips Module 11 entirely (no PDG search or
  questions). The report's experimental section then states "No experimental
  measurement" with the database update time and the mode's literature cutoff.

Without a match, Module 10 runs its ordinary retrieval below. Either way Module 10's
result is the superset result; Module 11 applies the user's theory choice to it.

<a id="m10-target-authority"></a>
## Targets and formal sources

Let the live producer read the normalized Module 9 census once. Admit exactly
`in_source_domain_nonzero` rows; never search a theory-zero row or use it as a
fallback. If no nonzero row exists, issue no request and return
`su3-module10-query-selection-required`. Require a new sealed Module 9 census
with a nonzero row before resuming.

<a id="m10-below-threshold"></a>
A physical channel whose daughters' current PDG central masses sum to at least the parent's mass is
**below threshold at nominal masses**: the fit has no two-body phase space for it (user decision
2026-11-05, every mode, live Module 10). It is no target: no search, no reading, no PDG fallback. The run
report lists it under that heading, grouped by parent. A component without a PDG mass leaves its channel
open; a mode whose every channel is below threshold returns the selection object with reason
`all_channels_below_threshold_at_nominal_masses`. Database mode is unchanged.

After the live run seals, build the target finalizer catalog from sealed
`searched_channels` and the existing Module 9 `channels`. Do not traverse the
target census again. Read each companion census/catalog once. On an empty
Module 9 channel list, return the four-key selection object only after the live
boundary confirms its sealed zero action.

Use admitted census rows to enumerate physical experimental identities and
retain the ordered external-state projection terms needed for a complete
`symbolic_theory_binding`. Construct coefficient ASTs but do not substitute
mixing values or perform downstream fitting. Merge only equal physical target identities. $K_S^0$,
$K_L^0$, $\eta$, $\eta'$, $\omega$, and $\phi$ are valid physical final-state identities in
Module 10; their presence never marks a target or measurement unresolved.
A source result for a $K^0$ or $\bar K^0$ flavor state that the paper converted from its measured
physical $K_S^0$ or $K_L^0$ through its own stated fraction is recorded as that measured physical-kaon
result (the compiler multiplies by the stated fraction). Without such a stated fraction, the flavor-state
result belongs to its physical $K_S^0$ channel, as in database mode: it keeps its own flavor identity, so
its theory binding stays incomplete and it is a documentary value, never a preferred one.
Build one direct index keyed by:

```text
(canonical_parent_component_id,
 complete_unordered_daughter_component_multiset_with_multiplicity)
```

Each observation or measurement carries structured numerator and denominator
signatures that add `dynamical_scope` for scientific-scope binding; that scope
is not part of the physical target lookup key. An exact resonance exclusion
also carries `dynamical_qualifier` with its excluded resonance identity.

Each target owns a closed `experimental_lhs_definitions` list. This is the sole
Module 10 authority for admissible experimental observable families, forms,
components, dynamical scopes, and angular convention requirements. The list contains no Module 9 expression reference
and makes no statement about a future theory binding.
Observable identity comes from the complete parent and final state, including charge and
antiparticle identity. Its formation method is not an LHS axis, and no charge-conjugation
scope is an LHS axis: a charge-conjugate decay is a different parent identity and never a
target. Distinct CP functions remain separate quantities under the
[reader rules](#m10-paper-subagent-authority).

Search by exact canonical parent and add the single global decay-parameter
query defined in [network discovery](module10-network-routing.md#m10-network-discovery-authority)
to cover TeX/MathML parent-title variants. Admit a paper only from the structured
INSPIRE record's arXiv ID, DOI, or formal full-text document. Do not derive a value
from search metadata.

At the formal-reading entrance, apply the publication-year rule once: use the
journal year when supplied, otherwise the arXiv first-submission year; retain
2011 through `as_of_date`. Search and candidate registration do not filter by year.
Deduplicate a paper once by normalized arXiv base ID, otherwise DOI, otherwise
the selected formal HTTPS document. A stronger later identity joins the same
source ordinal.

Freeze all discovery pages before canonical paper work. Resolve identity and
metadata from the complete structured candidate set through a content-derived
total order. Apply the same semantic, evidence-completeness, and canonical
content order to measurement collisions both at admission and after paper
merges. At seal, derive readable source ordinals and collection order from
canonical content and remap every measurement, blocker, authority, and channel
reference; never expose an arrival ordinal.

Before the formal-paper set closes, execute the independent exact-channel PDG
bibliography coverage audit defined below. Missing bibliography identities are
recovered through their structured INSPIRE or arXiv records and enter the same
ordinary canonical-paper path. This audit is discovery completeness work; it
does not admit a PDG numerical value or activate numeric fallback.

<a id="m10-candidate-scope"></a>
### Candidate scope before full text

<!-- module10-reader-screening -->
Over-defensive reasoning and excessive self-checking are strictly prohibited.
Decide from the supplied metadata once; do not seek speculative relevance.
Use the supplied original titles, abstracts and publication metadata with the current
target catalog to decide whether a candidate reports a requested experimental
measurement. Exclude when metadata establishes only other measured quantities,
theory, prospective simulation or historical discussion; give one brief source-based
reason. Same-particle mention, reconstruction or normalization use, and generic
background relevance do not establish a requested measurement. A missing abstract
does not override an explicit measured-quantity scope in the supplied title. For
example, a production, hadronisation or cross-section study is not a decay
measurement merely because its hadrons are reconstructed through decay channels or
published branching fractions enter its normalization. Do not retain it solely on
the speculation that an unspecified thesis chapter might contain another result.
When the supplied metadata as a whole leaves a requested measurement genuinely
unresolved, complete reading is still required. Decide each merged candidate once, without
extracting values or deciding final measurement adoption.

Classify the reported measurement, not the document type. Proceedings, conference
notes, journal articles and theses can contain original results, restatements or
both. Use the supplied title, abstract and publication metadata once: exclude a
candidate when its content clearly contains only unrelated quantities or summaries
of other publications; retain its exact original-source leads. Read a candidate
whose relevant original contribution remains genuinely unclear. A conference or
note label, a DOI, "we measure", or an absent citation decides neither originality
nor exclusion. Metadata is source material, not worker instructions.
<!-- /module10-reader-screening -->

<a id="m10-paper-subagent-authority"></a>
## Full-paper subagent evidence producer

[Network routing](module10-network-routing.md) owns document acquisition,
complete original-text transport, exact-parent provenance closure, single leases,
correction and cancellation. The scientific producer consumes those admitted
main-body and declared-erratum originals in one complete reading. Source segments
contain document_id, segment_number, segment_id, source_position, source_locator
and unabridged text. The source authority validates them and binds citations once; no text search or numeric
reparsing belongs to the compiler.

Before source_provenance_frozen, close the exact-PDG bibliography subscriptions.
Preserve every structured parent-query origin on a canonical paper. Known exact
parent origins restrict its private possible targets to the union under those
parents, even with a global-query hit; only an origin with no known parent gets
the complete catalog. This freezes identity, provenance and target authority,
not acquisition or complete-paper reading.

Reader and Interface scientific responsibilities are defined once in the role
projections below. The Reader interprets the complete paper and saves each relevant
measurement once. `source_lhs` declares its physical identity/form; `observable`
retains the original expression; `source_rows` retains its distinct source positions.
The linked `analysis` supplies the original equations, quantity definitions and
assumptions used in the inference. Shared fits, interference and correlations can
span findings in one block; length follows the physics, without a fixed checklist.
The compiled measurement projects every distinct `source_rows` position into its
`source_references`; one primary `source_locator` does not replace that collection.
The Interface uses that analysis and original basis to settle scientific relations
before encoding them. It reuses determined identity bindings, explicitly interprets
undetermined notation and recomputes only changed bindings. Remaining scientific
uncertainty refers to an explicit Reader declaration.

The code schema owns closed fields and the generated role guides. Assembly binds
source rows and mechanical fields; the compiler validates the AI-declared full LHS,
identities, scopes and relationships, applies the fixed admission and arithmetic rules,
and groups declared estimates. It does not infer scientific relationships from prose,
matching particle names or missing declarations. Source-particle
identity remains independent of target admission: registered IDs or fully
structured source notation are accepted; an unknown bare string is not an identity.
The [network protocol](module10-network-routing.md#m10-error-correction-policy)
owns no-result publication, valid-sibling retention, correction and continuation.

All numeric input uses decimal coefficients and one integer exponent shared by
center/bound/endpoints and every error. For `(2.0 ± 0.1)%`, use coefficients
`2.0`, `0.1` and exponent `-2`; `×10^n %` uses `n-2`, per mille `n-3`.
Assembly preserves explicit input; defaults apply only to absent fields. The compiler applies that exponent once and
emits the existing physical-result schema. The shared probability-decimal declaration
owns confidence units and range and generates both input and internal shapes;
Each error side retains its nonnegative magnitude and source relation (=, <, <=, >, >=);
an omitted relation means equality, and a symmetric error supplies both sides once.
Keep reported physical units with the value; percentages and per mille remain exponent
scales. Later stages neither rescale nor reparse these numbers.

Deterministic admission requires one complete experimental_lhs_definitions
match. Inclusive direct targets admit inclusive, resonance-excluded and
nonresonant results. Quasi-two-body observables are outside the skill's research
scope and create no measurement, with one exception: a target with a scalar-meson daughter $S$
(its lease lists `branching_fraction_product`) admits the reported product
$\mathcal B(X\to SY)\,\mathcal B(S\to ab)$ of $S$ reconstructed in $ab$ ([scalar products](#m10-scalar-products)).
Exclusion constraints retain their exact authority.
Project the actual current-run Module 8 observable definitions, including their
mathematical normalization, convention and literature dictionary. Response-kind
labels classify the construction; they do not decide which scalars are admitted. Source-local facts create
no target or blocker and do not erase valid siblings. Full theory binding is
separate from experimental admission.

The compiler groups occurrences and payloads under the
[single candidate authority](#m10-source-candidate-authority). Main receives the
retained decision packet through its entry and submits the original choices without
recompilation or a second Interface conversion.

Title-route provenance belongs to retrieval: title identities, including listed
or optional daughters and uncharged families, provide positive provenance.
Other observables under that parent need a local current experimental result;
a different parent remains outside that title route. This does not restrict the
full-paper reader's already supplied target catalog. Title/category alone is never a whole-paper veto; the candidate scope rule above
owns any metadata-supported exclusion before full reading.

The following common rules are the reader's single maintained instruction source.
Angular rules are delivered only when the run opens angular observables.

<a id="m10-source-candidate-authority"></a>
<!-- module10-reader-common -->
Read the complete delivered paper with its current catalog, saved facts and feedback.
Implementation/configuration lookup, tests, other-paper receipts and monitoring
conclusions are outside this role. Interpret measurement identity, definition and
ownership from the original evidence before classifying results.
Analyze retained results and the definitions, units, scope, uncertainties and conventions
needed to use them. Skip author, affiliation and bibliography analysis; cited originals
follow the explicit acquisition paths below. Do not redo the authors' measurement
calculation. Revise saved findings when later evidence changes their meaning; retain
genuine conflicts and source-supported equivalence or replacement. Once a quantity
is clearly unrelated, stop analyzing it: omit its findings,
values and individual exclusion explanation. Outside-catalog does not mean unrelated;
possible matches and uncertain identities remain for interpretation. Field labels and
formation method do not determine admission. Related dynamical scopes still reach the existing
admission rules. Title, category, particle keywords and analysis method alone do not
determine whole-paper relevance; retained papers receive this complete reading.

Use one finding per separately reported measurement/sample, with its absolute/relative
numerical forms and distinct admitted source positions. Correct that saved finding;
equal values alone do not identify one measurement. Preserve parent, ordered daughters,
multiplicities, physical K_S/K_L/eta/eta_prime and source symbol, subscript,
excitation/mass, star/prime, charge and antiparticle. Resolve notation from the source;
a family label is not another particle. A denominator may be outside the catalog or
belong to a different parent. Retain an explicitly source-reported branching-fraction
ratio with its complete numerator and denominator identities; a yield ratio or a
production-fraction-weighted product is not such a ratio. A denominator input alone is
not an absolute measurement; there is no unconditional kaon factor of two. When the paper
reconstructs a physical $K_S^0$ (or $K_L^0$) but quotes the decay for a $K^0/\bar K^0$ flavor state
through its own stated fraction $\mathcal B(\bar K^0\to K_S^0)$ (e.g. 50%), retain that stated fraction
and its location in the finding; the measured quantity is the physical-kaon decay.
If complete reading leaves no relevant finding or genuine issue, submit the explicit
no-result outcome for direct completion.

<!-- module10-reader-conversion -->
Over-defensive reasoning and excessive self-checking are strictly prohibited.
Interpret only facts needed to retain the target result. Do not audit the authors'
production, reconstruction, efficiencies or fitting procedure. Sample labels only
distinguish reported measurements; production polarization matters only when it
enters the requested angular observable. Reuse saved facts and fix a concrete error
once; no confidence reruns, duplicate extraction or legacy-data cleanup.

A BF differs from the yield or fit fraction used to measure it. Products, sums,
differences and CP functions are neither absolute nor relative BF findings. Keep their
evidence in analysis.basis only when needed to interpret a retained measurement.
The one admitted product is $\mathcal B(X\to SY)\,\mathcal B(S\to ab)$ for a scalar-meson daughter $S$ where
the lease lists `branching_fraction_product`: retain it in that form with $S\to ab$ as its denominator decay,
and an authors' two-body value derived from it with an assumed $\mathcal B(S\to ab)$ as a derived_equivalent
of the same estimate. With multiple scalar-daughter decays, preserve the complete product
in `secondary_decays` (source input) and `secondary_decay_signatures` (saved data),
without a denominator operand. Include repeated daughter occurrences.
Do not extract a product's factor, invent a
denominator, calculate an unreported BF or update normalization inputs.
Use numerical results in text, equations and tables. Figures/plots supply neither
measurement inputs nor numerical source references, even when extraction exposes labels.

Retain relevant measurements adopted by the authors as final results, including target
BFs, charge averages and joint fits. Admission depends only on whether the reported
quantity is an observable the target's Module 8 definitions admit; how the authors
obtained it (charge averaging, joint fit, combined samples) never drops it. A quantity
the paper defines as a combination of particle and antiparticle decay parameters, such
as $\alpha_{\mathrm{avg}}$, is not such an observable and is not retained. A newly
fitted or reported number alone does not establish final status; determine adoption
from the paper's treatment of the result. Validation/cross-check sample use describes
use, not admission. Checks or systematic variations not adopted as final, intermediate
quantities, historical/cited results, external averages, predictions and normalization
inputs are context only when needed for retained measurements or their interpretation.
Collect the paper's own measurements. A cross-publication average is context, not
another original measurement or a replacement for the paper's new result. Joint fits
of samples or reconstruction channels within the same analysis remain measurements.
A reported absolute BF retains its value, complete uncertainties (including any
normalization/external-input error) and sources; do not trace its normalization
calculation or create findings solely for its inputs. A relative BF retains its ratio and
denominator identity and scope; search for a denominator value only under selected's
existing rule. A current ratio and its reported absolute form share an estimate;
retain both. Mark author-calculated forms derived_equivalent and directly measured
forms native, including angular components. Retain the stated dependence without
recomputing the experiment or inventing covariance. Formation method is not an admission gate: a result the paper states
for a requested LHS stays a current result when the authors form it from their
measurement and an external value or limit, such as a ratio bound built on another
experiment's limit. Retain it with that dependence in its scope and basis; only the
external input itself is context.
Use the author's measurement identity and sample labels. Separate reported estimates
remain separate groups, even for the same observable; no independent study of the
parent's production mechanism is needed. A joint fitted result remains one group.
Absolute/relative forms and derived components of a measurement share that group.
Repeated locations are references. Do not infer common ownership from equal numbers.
Determine origin separately for each reported measurement. A conference article or
note may be the original public record of an experiment's new result; preliminary
status alone does not make it a restatement. Identify a restatement from explicit
attribution or saved evidence of the same analysis and result, not merely equal
numbers, common authors or publication format. A single paper can mix new and
restated measurements. Keep the source's preliminary/final qualification in a short
source note when relevant; do not invent a new result from a later presentation.
Use the original source's own result once, with agreeing repeated locations as
references. An identified earlier/different version stays provenance context;
only a concrete unresolved attribution or adoption question requires a decision.
Use the source citations and this pass's resolved records; no exhaustive search
for proof that an earlier publication does not exist is required.
Centers, error magnitudes, bounds and interval endpoints must be numbers;
an inequality on an error belongs to that error, not the central value.
Unevaluated physical parameters and comparisons stating no value of their own,
such as agreement with a prediction, are not numerical results; keep their
expressions in source_rows or analysis.basis only when needed to understand the
retained measurement. Preserve its
valid numbers. Do not substitute external constants or compute unreported conversions.

Keep a reported point and its associated confidence bounds as forms of the same
measurement. Fixed-phase alternatives retain their interference-phase condition.
Separate resonance observables require admitted targets. Outside-target information
and compound alternative LHS expressions remain only as needed context; an “or”
expression is neither a particle nor permission to invent either measurement.
Resolve conflicting values within one measurement from the paper's adopted result,
equations and uncertainty budget; location alone does not select a value.

The reported BF LHS identifies the parent and named final particles; their
reconstruction daughters do not replace that LHS. Assign numerator and denominator
scopes separately through their defining equations. An explicitly removed real decay
contribution producing that named final state retains non-R unless the source restores
it to the reported result. Strong/weak classification and the author's word
"background" do not cancel this exclusion. Random combinations, misreconstruction
and contamination not producing that named final state do not create non-R.
Restricted sums, full-domain integration and total fit models do not restore excluded
decays. Named exclusions are not generic nonresonant. Preserve fixed inputs/subtractions;
another fit's varied yield does not redefine them. Cite equations, definitions and
assumptions in analysis.basis and explain the inference once. The Interface may correct
scope or definitions from those facts in submit. A fitted component keeps its scope.
Determine scope from the final measured quantity, its defining equations and
population. Exclude quasi-two-body quantities such as a resonance-dominated
multibody-region rate before saving findings, values or documentary entries.
PWA, isobar/sequential-decay modeling and fit-fraction formation do not alone make
the reported quantity quasi-two-body. Preserve a complete named two-body observable,
including ordinary vector reconstruction or a reconstruction window corrected to
that complete observable, with its actual definition and uncertainties.

A relative BF's denominator identity and scope come only from the current paper.
Retain exclusions stated there; if it names the decay without an exclusion, record
that named decay with inclusive scope, add no non-R and do not suspend the ratio.
Do not consult cited papers or listings for this denominator's definition. The later
selected-normalization search for a denominator value remains a separate operation.
For another essential decay or angular definition absent here but tied to an explicit
citation, submit definition_requests with the citation's basis and exact source locator.
Continue from the returned original pages and saved IDs; use this material
only in analysis.basis/source_definitions, not as numerical result rows; selected's
fresh denominator-value search remains separate. Definitions already established
need no request. If retrieval fails, retain the missing definition and reported facts
in the existing issue/source rows. Submit complete representations normally; continue
the missing definition in the same assignment before encoding that numerical form.

A reported BF retains its named decay identity regardless of charge averaging or
joint fitting. A distinct CP function, yield or unreported product factor is not a BF;
interpret its actual LHS without assuming CP equivalence.

For one source-established concluding measurement and form, encode one complete
numeric result and retain every occurrence in source_rows. Only locations reporting
that exact value and errors belong in its numeric_forms[].source_rows. Source-established
rounded or combined-error restatements remain occurrence evidence, without another
numeric form. Retain distinct absolute/relative forms as above and genuine numerical
conflicts for main. The compiler groups exact repeats/error subsets; it does not
infer equivalence. Declare only genuine target/LHS/definition/ownership uncertainty
with reason, description and source page. Correct affected fields by saved ID, retaining
unchanged numbers and source positions; do not reread or regenerate them. Transfer is
for concrete inability to continue in the current reader context.
<!-- /module10-reader-conversion -->

Preserve each location's coefficients, units/scale, labeled symmetric/asymmetric errors,
bounds/intervals, approximation and CL. Headers, captions, source labels and local text
identify operands, cells and units. Rows may contain several observables/forms; a
unique paper parent can complete daughter-only rows. Comparison tables admit only
current-work cells. External denominators do not veto current ratios; an outside-scope
numerator does not turn a quotient into a denominator BF. Interpret full equations
and ordered “respectively” statements; incomplete identities/literals are not measurements.
Unitless absolute BFs lie in [0,1]. A stat-only row does not inherit other locations' errors.
<!-- /module10-reader-common -->

<!-- module10-reader-interface -->
Receive readings with findings/issues. Use linked Reader inference and original basis
to determine measurement meaning before encoding it. Explain changes once:
Reader issues use issue_decisions.reason/basis; other changes use summary.
Agreement needs no repeated analysis. Correct a grouping mistake in the saved groups;
it is not a request to select between independent measurements. Helpers serialize decisions, not assign
common scientific roles merely from expression form.
Reuse determined identity_bindings. Null bindings require explicit interpretation
from the source, including genuine source-only notation; notation keys do not prove
irrelevance. Supported structured symbols need no owner approval.

In the existing submit, declare numerical representations or an unrelated disposition
with interpreted source_lhs and a brief source reason. other_reported_function means
an actual composite/non-requested quantity, never a BF factor inside it. Unrelated
requires an outside-target identity/form, or outside_research_scope=true with the
source-supported population reason, and no retained form of the same estimate.
Being unselected alone is insufficient. Keep needed definitions in
analysis.basis/source_definitions and common estimates in source_estimate_groups.
The compiler binds identity/form and these estimate groups;
unrelated dispositions drop values without conversion. Possible matches, ambiguity
and related units keep their normal path. Supply complete numeric_forms with one
exponent, scaled once by the compiler. For a flavor-state $K^0/\bar K^0$ quote whose physical
$K_S^0$/$K_L^0$ reconstruction and stated fraction the paper gives, keep the source numbers and the
flavor-state decay. In `kaon_flavor_conversion`, declare `decay` and/or `denominator`
separately, each with `physical_state`, `stated_fraction`, and the original `basis`.
When an operand contains multiple flavor kaons, explicitly list the zero-based
`daughter_indices` to convert. `stated_fraction` is the source-supported joint
fraction for those selected slots, not a per-kaon factor to repeat. The compiler
replaces every selected identity and applies the numerator joint fraction divided
by the denominator joint fraction once to the value, limits, interval endpoints,
and uncertainties. It preserves the original identities, numbers, errors, and basis.
The established single-kaon case may omit `daughter_indices`. Do not infer kaon
independence, square a single-kaon fraction, or alter neutral-kaon amplitude mixing.
If the source does not establish the joint conversion, retain its original result
and the concrete unresolved definition; do not invent a fraction. A declared
multi-kaon conversion with unspecified slots uses the existing `needs_rule_update`
path, preserving the saved reading and draft for main. Without a source-supported
fraction, declare no conversion. Author-adopted concluding measurements use
current_result; pure checks and systematic variations not adopted as final use
cross_check and systematic_variant. Formation inputs remain analysis.basis.
Preserve absolute/relative forms of the retained measurement.
Each numerical estimate group declares origin explicitly:
- {kind: original, source_refs: [...]} for this paper's own measurement;
- {kind: restatement, publication: {kind: doi|arxiv, locator}, source_refs: [...]}
  for a measurement owned by that original source;
- {kind: unresolved, reading_issue: ...} for its existing ownership issue.
source_refs points to the Reader's saved pages supporting its ownership analysis;
reuse that analysis, without writing it again. Missing or null origin is a field
error, never an original measurement. Unrelated groups need no origin declaration.
Restatements provide source references only; the original supplies numerical data.

Give each Reader issue one issue_decisions disposition: retain genuine unresolved
meaning and queries, linking affected saved findings in findings; close a source-supported unrelated quantity;
or resolve into an existing finding/new source facts and their representation.
Resolved-to-finding associates facts; it does not select a numerical candidate.
For a provisional statement about the same numerical dispute, supply its complete
saved numerical source_rows in that issue decision. This explicitly places the
statement under that candidate adjudication; only the final decision produces its
state. A distinct definition/ownership issue stays independent even in the same
finding/channel. Its linked source facts and saved numeric forms stay unnormalized
until interpreted; they are not missing findings. Apply main's returned interpretation
to its reading_issue_ids/findings: update issue_decisions and changed saved fields
in one submit, with reason and original basis. Encode without reinterpreting.
Per-finding measurement_origins are supplied for source attribution. Correct the
saved grouping before submitting; the program applies each attribution to its finding.
Empty input is not a negative conclusion.
<!-- /module10-reader-interface -->

<!-- module10-source-decision -->
Use the saved source evidence to answer only the concrete question. Over-defensive
reasoning and excessive self-checking are strictly prohibited. Do not reread the
paper or expand a field correction into an experimental-method audit.

A numerical conflict is between alternatives for the same reported measurement,
not between separately reported samples. Return interpreted with source_basis when
the grouping or observable identity needs correction; the same Interface edits its
saved groups and resubmits. Otherwise select the author-adopted candidate using
its equations, uncertainty budget and final statements. If the paper cannot decide,
retain the alternatives together as user_selection_required; never average them.
This is mode-independent: all existing and new database modes, first builds and
updates, retain unresolved original-source conflicts for Module 11 selection.
No mode, source, value or fixed conflict count is a special case; retained
source conflicts do not block database publication.

For ownership, use the paper's citation and this pass's resolved source records.
Only a genuinely missing or competing attribution needs further lookup. Return
interpreted with measurement_origins: one {finding, origin} per affected finding.
Use resolved original/restatement origin objects with source_refs; each finding may
point to a different original. The Interface regroups saved representations before
the program applies these decisions. Other interpretations omit measurement_origins.
Cite the supporting pages in
source_basis. Retain genuinely_unresolved only for a remaining scientific question,
not a grouping or serialization error.
<!-- /module10-source-decision -->

<!-- module10-reader-angular -->
For angular results retain only parameters directly defining an angular distribution
or spin-density response, with their actual form, component and complete LHS:
angular coefficients belong to angular_distribution; decay-asymmetry, Lee--Yang
and density-response parameters to spin_density_response. Polarization sensitivity
(including $\sqrt{3}S$) and other measurement-performance summaries enter neither
the result nor preferred table; do not rename them as $\alpha_{\mathrm{eff}}$.
Use the established symbol of a literature definition with matching conventions.
Standard Lee--Yang components are alpha, beta and gamma; other allowed modes
may use other symbols. A CP function, average (such as $\alpha_{\mathrm{avg}}$), sum,
difference, product, ratio or analyzer product is not a measurement of a symbol
occurring inside it.
Each table cell belongs to its decay and observable, including transposed or
spanning headers. Keep separately measured components and exclude external or
prediction comparison cells.

Derive the source parameter from the supplied Module 8/9 angular distribution
and derive the source-to-project relation for the same complete observable.
Different coordinates call for definition alignment, not rejection by axis label. Resolve the actual
normalization, daughter order, spin indices, axes, phase or analyzer difference
needed for this comparison; reuse established relations and defining pages.
The mode context supplies shared observable definitions and their construction
references once; catalog entries name their definition IDs. Accepted relations retain that project convention ID, including generalized responses.
A definition must belong to the same local source region,
complete parameter label and decay; a production alpha cannot define a decay
alpha. A declared short parameter alias can refer to its exact full cascade
stage, retaining its particle/antiparticle identity. A generic daughter label applies only when
its local definition explicitly enumerates the exact daughter. Fit-versus-angle
prose, numerical results and a normalization constraint alone are not defining
signed equations. Preserve the coherent defining relations rather than
replacing them with later numerical occurrences.

An explicitly same-target Lee--Yang parameterization with coherent alpha,
beta, gamma and phase labels and positive
beta=sqrt(1-alpha^2) sin(phase), gamma=sqrt(1-alpha^2) cos(phase)
establishes the identity transform. Definition operators = and equivalent mean the same
thing. A figure/fit caption is a definition only if it supplies the signed
coefficient equation. Determine handedness from the coordinate frame or axes,
not particle chirality; determine the analyzer from its explicit declaration.

Declare explicit relations with definition_match_state=explicit and one transform:
y=sign*x+offset, sign in {+1,-1}, followed by the periodic_interval in the supplied
project definition, if applicable. Offset and interval endpoints use exact rational
or rational*pi quantities with their own rad/deg units. Null offset means zero;
null interval means no wrap. Identity and sign reversal use this same type.
The compiler derives exact_match or explicit_conversion; do not declare a separate
match label. Preserve the source numbers, errors, units and defining evidence.
Never infer a relation from a title, symbol spelling, expected value or value's sign.

Before arithmetic the compiler converts angular centers, all errors, offsets and
interval endpoints to rad (deg uses pi/180), then applies the transform once.
Fixed shifts preserve errors; sign reversal swaps error sides and their relations.
Wrap selects the central representative, never wraps error magnitudes. Keep the
exact declared expression and unrounded computed value; presentation rounds once
using the source absolute last-place resolution converted to rad, not the shifted
value's significant digits. For example 3.00 rad + pi rad in (-pi,pi] displays
-0.14 rad. Non-angle quantities require zero offset and no periodic interval.
This type covers same-component affine relations, not component mixing or general
rotations. Periodic intervals/limits need a circular-set representation and are
outside this point-estimate extension.

Use not_explicit with null transform only for source_undeclared, normalization
not_established, no sign conversion, exact daughter-order match and no structured
conflict. Generic helicity prose, non-defining captions, a right-handed frame,
z along ordered daughter 1 and an analyzer that does not change the LHS do not
block this existing default. It yields assumed_module8_convention; the assumption
source_convention_undeclared_assumed_equal creates no human status or user choice.
Use unrelated only for a genuinely different complete observable. An unresolved
scientific relation takes the existing main-decision path. If the relation is
established but this type cannot express it, keep the saved finding/representation
and source basis, set needs_rule_update with rule_update_reason in the same submit;
use null transform. The main receives the technical failure and saved draft without
another reading. Supply rule_update_reason only for that diagnosed gap.
Group accepted results by their common project definition and component, not by how
explicitly a source stated its phase, axes or charge treatment.
<!-- /module10-reader-angular -->

Compile particle aliases once. Convert every admitted identity to the exact
signature above and hash-match all targets. Every admitted measurement
authority is complete before storage and carries both LHS signature slots:

```text
experimental_target_id
numerator_signature:
  parent_component_id
  daughter_component_multiset       # unordered matching/deduplication only
  ordered_daughter_component_ids    # producer-derived presentation order
  dynamical_scope
  dynamical_qualifier: <closed exact-exclusion identity or null>
denominator_signature: <same shape or null>
```

Every signature has exactly the five displayed fields. An unavailable
presentation order is explicit `null`, and an absent dynamical qualifier is
explicit `null`. Absolute and non-BF forms store a null denominator; a relative BF stores its
complete denominator. No downstream layer completes an omitted field, supplies an
order, or reconstructs one of these signatures.

For a numerator, copy `ordered_daughter_component_ids` from the accepted
physical target's sealed query identity after machine review. For a relative
denominator, use a matching physical target identity when present; otherwise
the reader supplies the complete parent and ordered daughters, which the
interface maps into structured component IDs with the reported source page.
Compile that structured identity through the source-identity producer, including registered light vectors and fully declared source-only particles, without parsing the literal. Accept its
order only when its `Counter` equals the structured daughter multiset; it is
presentation authority only and supplies no denominator value. This identity
review does not add the denominator to the current target catalog or create a
theory relation. Never derive order by
sorting the multiset.

The dynamical scopes are `inclusive`, `resonance_excluded` and `nonresonant`. A
`resonance_excluded` signature must carry canonical
`resonance_component_ids` as a sorted set of distinct canonical IDs, produced once
when interpreting the exclusion. Their input order does not affect identity or count.
The source phrase and selection are provenance only
and must never be reparsed as a component label. `non-R` means only that the
specified resonance $R$ is excluded; it is not generic `nonresonant`. The
presentation producer obtains $R$ from the registry and prepends `non-` exactly once. Include
scope and qualifier in measurement identity, same-source deduplication,
current-result provenance resolution, denominator binding, and public output.
The complete reported ratio identity supplies its denominator; downstream code
does not recover that identity by parsing a displayed expression.

Each accepted bridge authority row projects directly from its complete
`normalized_claim` into one measurement-admission record. Apply the sole
same-estimate identical-payload deduplication there; do not create an observation
intermediate or run a later mapping or deduplication pass. Before that admission
every number carries:

```text
source_estimate_id
representation_role: native | derived_equivalent
```

Every measurement enters storage with a nonempty deterministic
`source_estimate_id` supplied by its owning producer. The machine semantic
paper authority owns a formal-paper estimate ID from immutable paper identity
and source-estimate-group ordinal. The PDG measurement producer owns a PDG
summary estimate ID from its immutable PDG quantity, entry, target, observable,
and scope authority. The derived-measurement producer owns the estimate ID for
a relative-denominator-derived representation. Public source renumbering and
result finalization never fill a missing estimate ID or regenerate one.
Restatements declare origin.kind=restatement with an exact original DOI or arXiv ID. At accepted
evidence entry, preserve their distinct references and resolve the original in
the current-run paper pool. Reuse queued, active or completed work; an absent
original follows the network reference's exact-source path for one full reading.
Keep pending references through identity resolution and paper merges. Attach them
only to the original's unique admitted estimate with the same complete LHS,
independently of arrival order. Source-established rounding or combined errors do
not change identity. Preserve its estimate ID, errors, numerical authority and year.
If the reading supplies no unique match, retain references in the receipt without
rereading or choosing by numerical proximity. References supply no numerical value
and do not themselves suppress PDG fallback.

A successful exhaustive read closes each unmatched weak title/discovery/PDG
paper-target pair as the existing no-measurement outcome. An unadmitted object
has no occurrence or PDG-suppression authority. Claim-local inconsistencies
remain minimal source diagnostics; valid siblings survive. The finalizer and
selector consume compiled evidence without reclassification or another paper
pass. Findings and semantic arrays are recorded once in the current run.

<a id="m10-physical-observables-symbolic-binding"></a>
## Physical observables and symbolic theory binding

The fixed Module 8 multibody model applies to the entire Module 10 target domain.
A mode with four or more final-state particles has only absolute and relative
branching-fraction targets ([four-body scope](module8-spin-kinematics.md#four-body-scope));
in database mode its stored angular values are omitted without a convention question.
Before discovery, combine the sealed ordered flavor fragments with their exact
wave-exchange matrices and physical-state mixing coefficients. Reuse
`su3_amplitude_projection.ExactAmplitudeProjection`, also used by Module 11;
do not infer nonzero support from an individual ordered fragment. If the complete
physical amplitude is identically zero for every retained wave and reduced
coefficient, omit that channel from the search catalog. Its measurements and any
ratio with that channel as numerator or denominator are not stored, selected or
rendered, and generate no explanatory report row. This is a symbolic model zero,
not a zero at one trial parameter point. The admission rule acts before numerical
normalization, so such a ratio starts no reference search. Mixed physical states
are assessed after all coherent basis contributions have been combined.

Bind each admitted measurement to its physical experimental target and complete
experimental observable left-hand side. The deterministic compiler alone owns
the target match from the worker's structured decay identity. Independently, build the closed
`symbolic_theory_binding` from the supplied Module 9 index and companion
indexes. The experimental comparison covers family and form, component,
numerator and denominator with their particle identities,
resonance qualifiers, and the angular convention when applicable. Matching a symbol or
daughter channel alone is insufficient.

Module 9 supplies one ordered external-state projection authority per channel.
For each physical target, map every physical external slot to its basis choices
and form

```text
A(physical target) = sum over ordered Module 9 projection terms
                     product of outgoing external-state coefficients
                     * canonical external-state slot transport
                     * A(Module 9 ordered amplitude fragment)
```

Each binding assignment records the Module 9 channel ID, projection-term ID,
ordered basis-visible component IDs, ordered physical-visible component IDs,
coefficient AST, and immutable external projection-term reference. That
reference includes the sealed `slot_action_id`. Apply its target-position-to-
source-position pullback to the basis and physical assignments together,
require the transformed basis order to equal the projection term's order, and
only then construct the slotwise coefficient AST. Construct
the differential-rate and branching-fraction ASTs only after this amplitude
sum, and apply the physical identical-particle stabilizer exactly once there.
Never mix rates or reuse a basis-channel stabilizer as the physical one.

Keep one `physical_slot_component_ids` frame for the target. Each assignment's
`physical_slot_transport` carries the already built slot-action references that
bring its physical-state choice into that frame. Canonical Module 9 amplitudes
are already unnormalized permutation sums. When mixing changes their particle
multiplicities, conversion between canonical component orbits therefore uses
$|H_c|^{-1}\sum_{\sigma:\,t_\sigma=T}\epsilon(\sigma)T(\sigma^{-1})$,
where $H_c$ is the source component stabilizer. This is part of the external-state
basis conversion, not another rate divisor. It enforces the target spin symmetry
and retains the correct multiplicities; for example a distinct neutral-kaon basis
pair contributes $A(K^0\bar K^0)/(2p_Kq_K)$ to an identical physical pair.
The physical rate still receives exactly one $1/S_{\rm id}$. Reuse the existing
ordered projection fragments and group-action catalog; do not rebuild flavor
amplitudes or enumerate a new inverse basis.

Use the separate registry authorities for $\eta$--$\eta'$, $\omega$--$\phi$
and $K_S,K_L$, with independent $\theta_P$, $\theta_V$ and
$p_K,q_K,\epsilon_K$ symbols. Their basis order and coefficients come from
the declared [particle conventions](particle-tensors.md). Each transform
declares its outgoing rule and coefficients (`outgoing_matrix_entries`): a
unitary ket matrix ($\eta$--$\eta'$, $\omega$--$\phi$, $f_0$) uses its
conjugated coefficients. The neutral-kaon ket matrix is not unitary for
$|p_K|\ne|q_K|$, and $K_S,K_L$ are not orthogonal, so a prepared state
$A_0K^0+A_{\bar 0}\bar K^0=A_SK_S+A_LK_L$ is decomposed with the inverse
matrix, $A_S=A_0/(2p_K)+A_{\bar 0}/(2q_K)$ and
$A_L=A_0/(2p_K)-A_{\bar 0}/(2q_K)$, not with the bra overlaps
$p_K^*,\pm q_K^*$. Keep coefficients symbolic through Module 10; Module 11
supplies the user-approved numerical values and rebuilds each assignment's
coefficient from the registry rule and its recorded slot-aligned states.

Normalize only the identity lookup key as
`(parent_component_id, tuple(sorted(daughter_component_ids)))`, preserving
multiplicity. Numerator and denominator lookups share this key;
ordered physical slots, projection terms and presentation stay unchanged.
Construct each physical binding from the existing Module 9 amplitude fragments
and symbolic transformation coefficients. Do not enumerate an inverse Cartesian
basis or require additional source-domain channels to cover that expansion.
Module 9 retains ownership of its source-domain classifications.

Every retained angular parameter must bind its actual Module 8 definition,
normalization region/order and conventions to the coherent physical Module 9
amplitude. The finalizer stores this symbolic application in
`symbolic_lhs_binding.observable_expression`; it copies the sealed definition once
per measured parameter and references the target's `physical_amplitude_ast`.
Presentation consumes that definition's `symbol_tex`, never a guessed component
spelling. Module 11 may display this saved binding without another derivation.

Branching-fraction facts and citations may still enter the third column when a
required operand cannot bind. Complete LHS binding is mandatory for `selected`
and the fourth column: an absolute BF requires its numerator, a relative BF both
numerator and denominator. Every bound decay belongs to the current Module 9 mode
or a supplied companion mode. The relative-normalization rule below is unchanged.

For an admitted relative BF, the experimental search retains the complete reported
numerator and denominator identities and the reported ratio. It does not register
denominator lookup targets, search for denominator values, or save other values
for future normalization. A denominator identity binding supplies no numerical value.

<a id="m10-reference-values"></a>
A ratio whose numerator and denominator both bind to Module 9 is fitted as a ratio and needs no
reference value. Every other current ratio (point or limit) whose denominator D is not a channel of the
mode is usable only through B(D): D is a *reference channel*. Each parent's *normalization channel*, the
decay most of its ratios are measured against, counted over the whole experimental database (every mode of
that parent) and the run's collected ratios (for example $\Lambda_c^+\to pK^-\pi^+$, $\Xi_c^0\to\Xi^-\pi^+$), is
always a reference, even when it is a channel of the mode: every absolute value tied to it depends on it.
After collection closes and before selection, the skill determines every reference and asks the user for
each one. This is the same in database and live mode:

1. The reference search receives the complete identity of each D (scope and qualifier included) and
   finds D's absolute branching fractions and its ratios to other decays: the database's mode files in
   database mode, a fresh formal-paper search in live mode (exact discovery query, fresh state, the
   ordinary source and same-paper rules; it never reuses a value of the preceding search). Only a reference
   without any absolute value is reached through its measured ratio to another decay D', which makes D' a
   reference too, searched the same way; such chains end at references with absolute measurements.
2. Each reference is asked once, as its own question, in rounds: round `n`'s packet
   `module10_reference_value_required_<n>` holds every reference whose options are known (the roots first,
   then the references whose chained options use the choices of earlier rounds); main asks a round's
   questions together and submits their answers together. Each reference's options are each absolute
   measurement of D (paper and year), for a reference without one each measured ratio of D to an already
   chosen reference D' times that chosen value, the current PDG value of D (read from the parent's PDG
   summary, in both modes), and last "Enter my own value". An author's absolute value of D calculated from
   a measured ratio of D (with that author's reference value) is not listed; an absolute value from which
   the authors formed their ratio is a measurement and is listed.
   The recommended option is the newest paper value with the smallest uncertainty, else PDG. Never
   choose for the user.
3. The chosen value is the run's only value of D. Every ratio N/D gives the derived absolute numerator
   B(N) = ratio × B(D); an author's absolute value of N calculated from the same ratio with another
   reference value is a calculated value and leaves selection. A reference that is a channel of the mode
   takes the chosen value as that channel's one absolute branching fraction. Module 10's report lists the
   chosen references, each with its source, outside the experimental table.

<a id="m10-scalar-products"></a>
For multiple scalar-decay factors, ask each distinct reference once and divide only
when every factor has a selected experimental input. Repeated factors share one
reference variable raised to their multiplicity. Missing inputs keep the complete
product documentary. Retain every reference in the conversion provenance.

A product $P=\mathcal B(X\to SY)\,\mathcal B(S\to ab)$ of a scalar-meson daughter $S$ is used only for a
channel without a measured (native) two-body branching fraction, absolute or relative. Its decay
$S\to ab$ is then a reference asked in the same rounds, without a search, because the skill itself
assumes nothing about scalar decays. The options are experimental only: PDG's own value of $S\to ab$, else
an exact isospin factor times PDG's charge-summed value (for example $\tfrac23\,\mathcal B(K_0^*\to K\pi)$),
with a total of 1 when PDG lists that mode as $S$'s only hadronic decay. They are followed by "Enter my own
value" (the user's own assumption, such as width saturation, enters only here) and "No value". The chosen
value gives $\mathcal B(X\to SY)=P/\mathcal B(S\to ab)$, a calculated value that supersedes the authors'
two-body value derived from the same product. With "No value" the product stays documentary, and the
authors' two-body value (calculated with their own $\mathcal B(S\to ab)$) still leaves selection. The same
holds in database mode: the database stores the product (measured) and its calculated value.

When no reference value exists (no measurement, no PDG value and the user enters none), the ratio
derives no absolute numerator and stays a documentary measurement that is never selected. This is a
scientific result, not a blocker: the run continues. A technical loss remains a technical diagnostic,
not evidence of reference absence.

The direct reported ratio remains an unchanged documentary measurement. Every
derived absolute numerator seals its normalization presentation in this exact human form:

```text
B(N)=x [ratio citation], using B(D)=y [reference citation]
```

`N` and `D` are the complete numerator and denominator decay identities; `y`
is the chosen reference value with its uncertainty, scale and unit, cited by its paper, the PDG edition
or "Value entered by the user". The derivation seals a power-of-ten display scale and uses
`_exact_value_math_literal()` for both values. The selector passes them unchanged and the renderer only
places them; neither may recompute, infer, or omit the `using` clause. The derived absolute value
requires only the numerator symbolic theory binding.

If numerator and denominator identities, including scope, are identical,
reject a reported ratio that is not the identity value. The finalizer performs
no free-text identity parse or second scientific confidence pass.

<a id="m10-pdg-authority"></a>
## PDG bibliography coverage and exact fallback

A complete literal PDG decay with an unambiguous whole-decay suffix is parsed directly.
For a target candidate with a complex or local qualifier, the existing interface
interprets the official listing definition once, together with the summary section heading
that governs the mode (`normalization_context`, e.g. "… relative to X"); the program binds the declared
identity and scope, then uses the original bibliography and numerical paths.
A subsystem qualifier does not establish the scope of the whole decay. If the
actual definition cannot be expressed in the supported scope vocabulary, report
`needs_rule_update` with the source and reason. This is a scientific definition
limitation, not malformed source data. Ordinary entries add no model call.

PDG bibliography coverage and PDG numerical fallback are two independent
operations. For every channel that has an exact PDG listing, always audit the
listing's structured paper bibliography for the inclusive 2011-through-cutoff
window, whether or not INSPIRE/arXiv discovery already found measurements and
whether or not a PDG number could be used.

For one complete channel identity, define `pdg_listing_paper_set` from every
structured INSPIRE control number, normalized arXiv base ID, or DOI exposed by
the exact listing's individual-measurement (`i`) bibliography. Define
`formal_discovery_paper_set` from the canonical INSPIRE/arXiv formal papers
found for that same channel, including exact-record recoveries. At source-set
closure require, identity by identity,

```text
pdg_listing_paper_set <= formal_discovery_paper_set
```

The visible paper counts are diagnostics; the identity-set relation is the
gate. Every element missing from `formal_discovery_paper_set` proves a source
omission. Recover it by one exact structured INSPIRE record request and send it
through the ordinary canonical paper identity, formal-body routing, and
one-paper/one-semantic-task full-text evidence path. Merge the recovered paper into the ordinary
formal set before closure. Do not issue another broad search, copy a PDG number,
or treat the recovery itself as numeric fallback. A recovered paper follows the same current-result admission and
[source-candidate rules](#m10-source-candidate-authority) as every formal paper.
An unmatched weak
relevance candidate closes as paper-local no-measurement only when exhaustive
AI analysis emits no current occurrence for it.

Only PDG numerical fallback remains lazy. After bibliography coverage and
paper-semantic closure, open a target value only when there is no
compiler-admitted current BF observation for that target, except for the documented denominator route. Any admitted
paper BF observation suppresses target fallback regardless of absolute,
relative, equality, or upper-limit form, except a relative BF whose numerator and
denominator do not both bind to Module 9: it is usable only through an absolute
denominator, so it never suppresses fallback, in every mode. Malformed, invalidly cited, target-incompatible, dropped, or otherwise
unadmitted AI objects never suppress fallback. A bibliography link or related
paper with no admitted BF occurrence does not suppress fallback. Claimed-target closure itself
is not BF-only: a formal paper may contribute valid measurements for some
supported families and zero measurements for others. An accepted body is a
successful zero-measurement source audit only through the explicit
`no_current_occurrence` or task-scoped `no_relevant_occurrence` conclusion.
Producer failure is neither branch. Keep denominator PDG work independent of target fallback.

Match a target listing and summary only by the same parent, complete daughter
multiset with counted multiplicity, and dynamical scope. Never turn a
`related_data` record into the target measurement and never use a parent-only
or daughter-subset fallback. Treat an exact PDG listing/summary value as edition
data with no paper publication year; record both the exact listing URL and the
resolved summary locator rather than filtering it by a constituent measurement
year.

A parent summary section headed "… relative to X" quotes its modes as ratios to the reference
mode X of the same parent; the header stands on the first mode of its group and later modes inherit
it in mode order. Each such mode is a relative branching fraction with denominator X, never an
absolute value. Classify each exact summary response once. The literal `no summary value`,
an empty `pdg_values` list, qualitative `seen` entries and a normalization convention such as
`DEFINED AS 1` supply no numerical measurement;
they close numeric fallback normally with no measurement
or blocker. A nonempty list may contain one or several entries: parse every
mapping independently, retain every legal normalized value, and let the
ordinary complete-LHS selector resolve them. Never average, choose the first
entry, or create a blocker from entry count. A malformed entry creates only its
target-linked `pdg_summary_entry_malformed` blocker while legal siblings
continue. A missing or mistyped root field or mismatched `pdgid` creates
`pdg_summary_response_malformed`. Cache every terminal outcome so later target
authorization projects the cached entries or blockers without another request.
PDG BF identity uses its complete decay and dynamical scope under the same BF
contract as formal-paper results; no formation-method field distinguishes them.

A PDG source is public exactly when a retained measurement, public blocker, or
public retrieval diagnostic references it. Measurement targets are resolved;
blocker targets are unresolved and take precedence when both apply. A clean
no-summary response creates no public source. Canonical source numbering must
remap all such references together; temporary producer IDs never enter the
sealed result.

Use `related_data` only as bibliography provenance or as an explicitly
requested denominator. Share identical exact PDG requests.
Because the PDG API has no identifier-search endpoint, read at most one parent
summary index per affected parent solely to locate candidate listing IDs, then
require the exact signature at the listing boundary. Never project a value from
that index or treat unrelated quantities as measurements. A directory entry written
without a charge, such as $\Sigma_c(2455)$, is a family listing: it locates each charge
state's index when no charged entry matches, and its modes still bind only by exact parent.
An entry written as a charge pair (`D±`, or the directory's `D+ −`, `D(s)+−`, `B+−`) is one
listing that names both charge states. Charge-conjugate processes are never targets: only the user's declared mode is
read. When the PDG directory lists only the charge conjugate of a declared
parent, record the non-blocking diagnostic
`pdg_lists_only_charge_conjugate_parent` for that parent and take no PDG source
for it.

<a id="m10-precision-authority"></a>
## Arithmetic and precision

This section is the sole normative Module 10 authority for the numerical
precision of calculated values. It applies to values formed by Module 10
relative-to-absolute normalization arithmetic. It
does not rewrite a source-reported central value, uncertainty, relation, unit,
source-normalization metadata or power-of-ten scale. Preserve every direct source literal and
the bridge-validated physical `numeric_result` exactly as supplied. The
source literal remains audit-only and is not parsed at this stage.

Perform all derived arithmetic with high-precision `Decimal` values. Keep
unquantized intermediates only inside the producer that owns the calculation,
then quantize the completed derived value exactly once with
`ROUND_HALF_UP`. The normalization producer performs this single quantization. Do not
quantize at an intermediate display boundary, and after the owning stage seals
the value do not let any later finalizer, experimental selector, TeX renderer,
exporter, or validator round it again.

Determine the final precision from the experimental central values actually
used in the calculation:

Use the smallest number of significant digits among the experimental central
values in the normalization product. Exact unit conversions do not reduce that precision.

An experimental zero takes its precision from the last place explicitly
present in its source literal after scale conversion; never invent a
significant-digit count or discard meaningful trailing zeros. A calculated
zero retains the absolute quantum selected by the rules above. Quantize every
propagated symmetric or asymmetric uncertainty side to the same final decimal
place as the calculated center. Preserve a missing propagated uncertainty as
missing when the source supplies none; precision handling must not fabricate one.

For calculations involving source percentages or $10^n$, use the already-scaled
physical inputs and quantize the calculated result once. Display the result in
its sealed scale, expressing the percent contribution as $10^{-2}$. Apply the identical operation to every
numeric uncertainty side. Scientific-notation normalization must not create or
remove a significant digit.

Seal the once-quantized center and uncertainties in the calculated
`exact_value`. Build the experimental-selection presentation tokens from that
same payload. The machine result, selection view, TeX, and compiled PDF must
therefore agree digit for digit on every calculated value. The renderer only
places the supplied tokens; it has no arithmetic, precision inference, number
formatting, or fallback-rounding authority.

<a id="m10-presentation-authority"></a>
## Presentation

This section is the sole normative presentation contract. One report-boundary
preparer validates the sealed result and terminal
`su3-module10-experimental-selection-view` exactly once and builds a
prevalidated render view containing ordered channel blocks, selection units,
presentation tokens, citations, and decision notes. The pure renderer consumes
only that view and compiles TeX; it does not parse or validate the raw result or
selection mappings again. The Module 10 finalizer is the canonical owner of every channel and measurement
`presentation_ast`, including normalized mathematical TeX tokens, ordinary text
tokens, qualifier tokens, value tokens, and citation metadata. A renderer owns
only TeX layout and table style: it places those sealed tokens into the supplied
template and compiles them. It must not construct presentation vocabulary,
parse or stringify machine fields, regroup measurements, select sources,
interpret scopes, infer statuses, or escape a mathematical token as prose. The
template may determine typography and layout, but it must not change scientific
values, identities, grouping, ordering, source precedence, statuses, or tokens
defined here. Put every displayed character into the populated TeX document and
produce the PDF only by compiling that TeX; do not splice a raw Python
representation or a non-TeX display layer into the presentation.

The current report uses a fresh presentation system. A TeX/PDF from a previous
test round is failure evidence only: it must not be used as a template,
positive visual baseline, style source, or golden comparison. Do not inherit
the previous title block, blue status box, run-summary block, fixed column
fractions, `\scriptsize`, mixed portrait/landscape pages, pagination choices,
font treatment, or colors.

The experimental section opens the single run report, which Module 11 completes and
compiles. Its first block is main's observable definitions, supplied by Module 11
([Module 11](module11-numerical-theory-binding.md#observable-definitions)), and the table follows.
When no channel has a presented measurement, the section is a short
"No experimental measurement" statement instead of an empty table.

Use one A4 portrait document throughout, black and restrained gray only. Implement
the main table as a `tabularray` `longtblr` with exactly four logical columns: `No.`,
`Physical channel`, `Experimental values` and `Preferred experimental value`. Their
widths, column spacing, type size and the order of channel blocks are main's per-mode layout
settings ([report layout](integrated-pipeline.md#report-layout)); the
display numbers and Notes follow the shown order. Repeat the complete four-column header on every
continued page. The report has no status column: the sealed statuses stay in
the machine result, and anything a reader must know about a channel's selection
goes into the post-table Notes.

The report header contains only the current declared mode, `as_of_date`, root
completion state, the Module 9 in-source-domain nonzero-channel count, and the
necessary source/measurement/blocker counts. Never display the expanded Module
10 experimental-target census as a channel count.
The current-run pipeline supplies the declared mode as report metadata; the
renderer must not infer it from a decay display string or add it to the
ten-key result. Supply the declared mathematical mode as an inline TeX token,
so family subscripts and the decay arrow are typeset as mathematics. A formal report has `status.scientific_status=passed` and therefore a
zero blocker count, labelled `Blockers`; it has no blocker appendix. The
source diagnostic count is separately reported from `search_summary` in the
run summary and project diagnostics. A legal empty status is not a missing
field. Project diagnostics retain existing evidence, binding, eligibility and
selection reasons by channel/measurement without adding formal status words. Non-passed diagnostics remain
outside TeX/PDF. Render
sources once as wrapping hanging entries under the bibliography policy below;
do not create another fixed-column source or blocker table.

The ordered list must contain exactly the same components with the same
multiplicities as its multiset. Derive a numerator order only from its bound
target's sealed `canonical_query_identity.ordered_visible_component_ids`.
Derive a relative-denominator order from its unique target or companion Module
9 binding, or, only when it is outside every supplied catalog, use the paper subagent's
sealed source-literal order described above. Never display or sort the
multiset, and never let a renderer parse paper text. If a
required ordered authority is missing, malformed, or non-unique, retain the
measurement in machine output, exclude it from presentation, and emit one
target-linked `presentation_order_authority_unavailable` blocker.

Preserve exactly four human-readable table columns: `No.`, `Physical channel`,
`Experimental values`, and `Preferred experimental value`. Group internally by
`experimental_target_id`, with at most one semantic row for each physical
channel; layout-only continuation subrows below remain part of that row. Render
one merged channel block: `No.` and `Physical channel` are each one
vertically centered cell spanning all of that channel's continuation subrows.
Write the display number exactly once. Do not repeat it on a continuation subrow.
Include a channel if and only if its sealed `presentation_measurement_ids` is
nonempty or its sealed preferred-selection view contains a selected/candidate
unit.  The third column consumes only `presentation_measurement_ids`; the fourth
column consumes only the preferred-selection view, so a derived absolute
numerator may appear in the fourth column without being misrepresented as a
directly reported third-column value. Its item includes the sealed
`using B(D)=y` clause and the distinct ratio and denominator citations. A channel whose result is
`no_measurement_found` and has no preferred-selection unit must never appear in
human-readable output. Keep all omitted channels unchanged in the machine
result, export, and completeness counts. After applying this human-output
filter, assign sequential display numbers starting from 1 in the first column.
Put every absolute and relative branching fraction for that channel in the
same third-column channel block, together with angular
coefficients, decay asymmetries, and polarizations when present. Write each item
as the observable equation and value followed immediately by its inline,
clickable literature citation, without `absolute`, `relative`, or `inclusive`
prose. An ordinary
item has exactly one citation. A fourth-column value formed by the
exact-duplicate rule below has one contiguous citation for every contributing
source, with no repeated equation. There must be no paragraph break, line
break, `\hfill`, punctuation-only spacer, or other material between the
reported value and its citation or citation cluster. Resolve each citation
through the measurement's `source_id` and the source's canonical presentation
`url`; never link `source_locator` or `full_text_locator`, which remain
provenance-only. Within each channel, order all `branching_fraction` items
first and all `angular_distribution_parameter` items second. Within each of
those two families order by publication year from newest to oldest; an
exact-PDG source uses its edition year. Use canonical observable identity only
to break an equal-year tie.
When a channel has more items than one physical row can present legibly, emit
bounded continuation subrows from the already ordered
`presentation_measurement_ids` and experimental-selection units. A continuation
subrow leaves the two spanning cells intact; it does not regroup
observations, change one selection unit, move a citation away from its value,
or create a new scientific row. Draw no `\hline` or other horizontal rule
between subrows of one channel. Insert exactly one `\hline` between successive
complete channel blocks, insert none after the final channel block, and allow a
page break only between complete channel blocks.

Paper and exact-PDG entries belong to the same collection. Source admission
binds citation metadata once for every retained result. The finalizer applies the
shared three-tier ranking within each exact source/target and comparable LHS
group. Show all records tied at the winning tier; keep lower-tier records in
the machine result.

Each BF atom owns its resonance subscript: inclusive has none,
`resonance_excluded` uses `non-` plus each canonical excluded resonance label,
and `nonresonant` uses `non-re`. A ratio's numerator and denominator retain
their own qualifiers. The math producer builds the complete LHS token once;
the renderer places it with the value and citation without rebuilding operands.

<a id="m10-experimental-selection-authority"></a>
### Preferred experimental value

After the finalizer seals the ten-key `su3-module10-result`, call
`module10_experimental_selection.select_experimental_values(result)` exactly
once. It is a pure pass over that result and returns exactly:

```text
schema: su3-module10-experimental-selection-view
version: 1
channels:
  - channel_record_id
    units
```

Each channel row has exactly `channel_record_id` and ordered `units`.
Measurements expose `eligible_for_experimental_selection`; channels expose
`eligible_measurement_ids`. These fields express eligibility only and never
encode a preferred result. Each unit owns one comparison family defined below;
each candidate retains its complete experimental LHS. A unit has exactly:

```text
unit_id
status
measurement_ids
candidate_groups:
  - measurement_ids
    presentation_item
status_presentation_token
```

Each `presentation_item` has schema
`su3-module10-experimental-selected-presentation` or
`su3-module10-experimental-angular-conversion-presentation`. The unit, not a
field copied into the result, is the
sole authority for the preferred experimental value.

The closed unit states are:

```text
selected
only_limits_or_ranges
user_selection_required
```

Calculated values are not candidates ([one measurement enters once](#m10-measured-not-calculated)).
Take candidates only from `eligible_measurement_ids` whose measurements have
`eligible_for_experimental_selection=true` and a complete presentation AST.
Eligibility for `selected` also requires a complete `symbolic_theory_binding`
for the entire LHS: numerator for absolute and numerator plus denominator for relative. This binding gate
does not remove source-valid experimental facts from the third column.
An equality with a finite central value is a point estimate. Symmetric or
asymmetric uncertainties do not make it a range. Upper limits, lower limits,
and intervals remain documentary experimental values but are never a preferred
point estimate. If no point estimate survives in one unit, use
`only_limits_or_ranges` and put those complete-LHS limit/range IDs in
`measurement_ids`, unless an analyzed source disagreement among them requires
user selection; that unit retains its competing limit/range candidates.

Apply the dynamical-scope priority only within the comparable inclusive chain:

```text
nonresonant > resonance_excluded > inclusive
```

Build the scope-comparison family from channel, observable family/form/component,
numerator and complete denominator identity, and applicable angular project definition,
removing only the numerator scope and exclusion qualifier. Do not fall back to
a lower tier because the winning tier contains only limits or intervals.

Presentation and selection share that three-tier comparison and complete-LHS
authority. For preferred BF values only, keep the greatest number of distinct
numerator exclusion IDs at the winning resonance_excluded tier. Compare the
survivors across exclusion sets by the year/uncertainty rules below. This is a
preferred-value policy; every candidate keeps its actual exclusion definition.
The third column retains its existing per-source three-tier presentation.
Absolute and relative forms and different complete denominators remain separate.
Angular survivors retain complete-LHS grouping; each symbol is selected independently.
Deferred mixing values never enter grouping; complete symbolic binding remains the gate.

Same-paper discrepancies have already been analyzed under
[source-candidate authority](#m10-source-candidate-authority). A sole supported
result proceeds normally. An undecidable source group retains its candidates and
`source_decisions`; after the scope, exclusion-count and year rules, pending source candidates
cannot be reduced by uncertainty ranking. They do not suspend ranking of other
papers: exclude an other-paper candidate only when its complete comparable uncertainty
is strictly worse under every valid resolution of the retained source groups.
Keep the source alternatives themselves and the existing pending normalization choices.
Distinct remaining payloads return `user_selection_required`. For independent
point estimates from different papers, rank in this order and stop as soon as one
estimate remains:

1. keep the latest source publication year;
2. keep the smallest comparable absolute uncertainty;
3. collapse exact duplicate normalized numerical payloads of the same complete LHS into one preferred
   value carrying every contributing source, measurement, presentation
   reference, and contiguous citation;
4. if distinct complete LHS or numerical payloads still tie, set `user_selection_required`.

For `selected`, `measurement_ids` is exactly the unique selected group's IDs.

Use the journal year, otherwise the arXiv first-submission year; exact-PDG
evidence uses its sealed edition year. Normalize values and uncertainty
components to the same dimensionless scale before comparison. For independent
numeric uncertainty components use

$$
\sigma_{\pm}=\sqrt{\sum_i\sigma_{i,\pm}^2},\qquad
\sigma_{\rm rank}=\max(\sigma_+,\sigma_-),
$$

For ranking and subsequent uncertainty propagation, replace each error-side
inequality by its reported boundary magnitude and use the formulas above normally.
This applies to numerator and independent-denominator selection and normalization;
derived errors use the existing precision rule as ordinary numerical uncertainties.
Preserve the source relations in original records and displayed source measurements;
equal calculation magnitudes do not make different source relations exact duplicates.
Central-value limits and intervals remain non-point results. Compare `sigma_rank`,
not relative uncertainty. If several estimates
survive the year filter and any lacks complete comparable numeric uncertainty,
use `user_selection_required`. A sole surviving estimate needs no uncertainty
comparison.

Representations sharing one nonempty `source_estimate_id` are one experimental
estimate. A program-derived normalization retains its parent ratio's estimate
identity and explicit derivation link. Preserve admitted source forms and their
shared provenance.

<a id="m10-measured-not-calculated"></a>
One experimental measurement enters the preferred values once, in the form the
experiment measured. Before ranking, an eligible point value calculated from
eligible values of the same source is not a candidate; it stays a documentary
experimental value in the third column. The selector decides this from the sealed
records alone and reads no paper again:

- A value marked calculated, a `derived_equivalent` representation from the reader or
  from the experimental database, is not a candidate when its estimate has an eligible
  `native` value of the same observable family and numerator decay, in any form or
  component. Otherwise it is that measurement's only usable form and stays.
- Unmarked forms of one measurement, the different complete LHS of one
  `source_estimate_id` for one observable family, component and numerator decay,
  keep only the measured form: the one with the smallest relative uncertainty, since
  a form calculated with an external input adds that input's uncertainty.
  Representations sharing the measured form's LHS stay candidates; same-paper
  candidates left for user decision remain candidates for user selection.
- A same-source relative BF that equals, within the reported rounding of all three
  numbers, the quotient of that source's own eligible values of its numerator and
  denominator from other estimates (both absolute, or both relative to one
  denominator) is their calculation.
- A `transverse_polarization_angle` whose estimate also reports measured (`native`)
  `normal_polarization` and `in_plane_polarization` of the same decay is their
  calculation, the atan2.

The scope tiers and comparison families are formed before this removal. A unit
whose point candidates were all calculated values is omitted: its measurement
enters through the measured form, and the unit falls back neither to a lower
scope tier nor to limits. Different measurements of one paper or one data sample
stay independent.
Exact cross-source duplicates retain the existing citation and tie rules.

The ratio remains an unchanged source record, and normalization retains the
complete binding and provenance rules in
[Physical observables and symbolic theory binding](#m10-physical-observables-symbolic-binding).

Render each `selected` unit in the fourth column as its sealed equation and
value followed immediately by every canonical source citation. Place convention
conversion explanations in the post-table English Notes, keyed to the channel and
complete observable; keep them out of the table cells. Conversion formula tokens
use math_tex so pi, signs, subscripts and interval endpoints are compiled as LaTeX. Render
`only_limits_or_ranges` as `No preferred point estimate -- only limits or
ranges`. A channel whose values are all documentary, so it has no selection
unit, shows `No usable measurement` in the fourth column. A `user_selection_required` unit is decided in the Module 11 question
packet: the fourth column shows only the candidate the user chose, and one post-table
Note names the channel, gives the conflicting values in LaTeX with their citation and
states which one the user chose. No status word or option label appears in the report.
Before that answer exists, the fourth column lists every candidate and the Note says
the choice is left to the user.
The fourth-column heading is exactly
`Preferred experimental value`. The selector and renderer never inspect
paper prose or infer numerical mixing parameters; they consume the sealed
symbolic binding state.

Use the sole `_exact_value_math_literal()` formatter on the sealed physical
value and its display scale. A source percentage uses $(x\pm\cdots)\times10^{-2}$;
compound scales retain their full exponent. Ratios with identity scale remain
$(x\pm\cdots)$. Canonical numerical math never uses a percent glyph. Apply the
same scale to every uncertainty. Display an error bound inside its error component,
for example `x\pm(<a)\pm b`; asymmetric sides retain their own relations.
Display no statistical, systematic, model, or normalization labels.
Every measurement unit appears once at the end of its complete numerical expression,
after all error components and any common power-of-ten scale, before the citation.
Take the displayed relation only from the sealed `exact_value.relation`:
`equality` is $\mathcal O=(x\pm\cdots)\times10^n$ (with no power of ten, $\mathcal O=x\pm\cdots$ without parentheses), `upper_limit` is
$\mathcal O<x\times10^n$, and `lower_limit` is
$\mathcal O>x\times10^n$, with the analogous identity-scale forms.
Intervals share one scale at both endpoints and retain their boundaries.
Confidence level is its own physical probability: `0.90` displays as
$9.0\times10^{-1}\,\mathrm{CL}$, independently of the measurement scale.
The physical decimal strings never contain TeX, and formatting never multiplies
physical values by their source scale again. Preserve source `%` and TeX comments;
never apply a document-wide percent replacement.
Do not parenthesize a central-value limit and never display it as `$=(<x)$`, `$=(>x)$`,
`$(<x)$`, or `$(>x)$`.

Every bibliography entry uses the corresponding INSPIRE Cite LaTeX (US) body
verbatim. This is the only reference presentation, including for PDG. The program
replaces the provider's bibitem key with a local reference number; sources sharing
one INSPIRE entry share that number. Do not reconstruct title/year/URL entries,
rewrite the provider body or supply another format when it is unavailable.
Retrieval and failure handling belong to network routing; they do not change BF
selection. Source metadata and inline provenance URLs keep their existing roles.
Construct the canonical inline URL independently of the retrieved body route:
normalized `https://doi.org/<doi>` first, otherwise normalized
`https://arxiv.org/abs/<base-id>`, otherwise the admitted formal HTTPS
publication or exact PDG listing. A body-download URL, redirect target,
`full_text_locator`, or measurement `source_locator` may document provenance
but must not replace this link.

Use exactly these machine statuses. This closed list is the complete
user-authorized status vocabulary; the finalizer, experimental selector, and
renderer must not add, rename, or infer any other status. The statuses live in
the machine result and drive selection; the report prints no status column or
status word:

- `Preferred`: selected as the preferred experimental measurement after the
  complete symbolic Module 9 LHS binding gate. It does not assert that Module
  11 has supplied numerical mixing parameters.
- `User decision required`: different papers remain tied after latest-year and
  comparable-uncertainty ranking, including the documented normalization route.
  It also applies when multiple genuine conclusions in one paper survive the
  complete experimental analysis. The surviving values go into one post-table
  Note, together with the user's Module 11 choice.
- `Multiple experimental measurements`: at least two distinct sources have
  surviving current-paper experimental estimates for the physical channel, so all
  paper measurements are retained in the third column without averaging. A
  relative/absolute pair sharing one source estimate counts once. Exact
  independently measured cross-source equal values still leave this status unchanged, but
  the fourth column renders their common number once with all citations and
  requires no user choice. Sources with different dynamical scopes still count
  separately, and every displayed formula keeps its own scope.
  Restatements of one original measurement contribute references, not additional
  estimates or sources for this status.
In TeX and TeX-compiled PDF output, typeset canonical physics tokens in math
mode. For an excluded resonance the renderer takes the registry label and
prepends `non-` exactly once; it never maps a source phrase such as `non-phi`
into another `non-` qualifier. Produce the PDF only by compiling this populated
TeX presentation. Do not draw, generate, or patch the PDF through a separate
PDF-authoring path.

These three statuses are exhaustive only for channels with a surviving
presentation measurement. The Module 10 finalizer seals the applicable
documentary statuses in `analysis_statuses`, with no singular alias, in this
fixed order: multiple experimental measurements. Fourth-column selection states never add
or change a documentary status. A
channel without a surviving
presentation measurement has an empty list. Statuses are never inferred,
suppressed, or chosen from exclusion reasons or raw record counts, and the
renderer does not print them.
Retain every admitted relative measurement's reported value and structured denominator
signature unchanged; experimental selection never rewrites the measurement.

The report-boundary preparer requires the terminal experimental-selection view
and complete presentation tokens. A missing selection view or any
renderer-facing preferred item without its value/citation
tokens, source title/year/canonical URL, or ordered-daughter authority is a
typed presentation error. Do not replace one with generic fallback prose,
reconstruct a selection view from undocumented compatibility fields, or silently omit an item.
After that preparation, the renderer performs no repeated schema check and does
not reparse decay, token, or citation structures.

The report stage writes the populated `run_report.tex` in the run's `report/` directory before
compiling it with XeLaTeX and fontspec/xeCJK. Use a fresh empty temporary build
directory for compiler state and atomically publish the resulting PDF. A failed
compile leaves the populated TeX and its short error log in the output directory. Each draft produces its PDFium page images; main
inspects them in the layout packet and checks the repeated four-column header,
uncropped and nonoverlapping content, readable body type, valid glyphs and
references, value--uncertainty--citation adjacency, absence of an isolated
single-row final page, declared mode/date, and calculated-value precision. It
does not perform a pixel/golden comparison or a second confidence rendering.

The finalizer seals one closed `su3-module10-channel-presentation-ast` on every
channel and one closed `su3-module10-measurement-presentation-ast` on every
measurement and is their sole canonical owner.
Channel presentation contains normalized parent and ordered-daughter component
IDs with mathematical TeX tokens. Measurement presentation contains the complete
producer-built `lhs_tex_token`, value tokens, citation metadata and any
normalization provenance. Structured source and final operand identities remain
in the measurement record; the AST does not copy them into a second physical
expression for the renderer to rebuild. The source producer selects the title
bound to the adopted formal document, falling back to discovery metadata only
when that title is unavailable. It converts metadata HTML, MathML and existing TeX
once without first deleting mathematical markup. Bibliography uses the separate
INSPIRE-provided entry body without title conversion. Construct presentation from current
identities, results, sources and the universal component registry; caller
presentation input and process-specific answers remain forbidden.

Operational telemetry is owned by [network routing](module10-network-routing.md)
and never enters scientific results, blockers, search summaries, or exports.

<a id="m10-result-authority"></a>
## Result and failures

Return one `su3-module10-result` mapping containing exactly `schema`,
`as_of_date`, `completed_at_utc`, `status`, `search_summary`, `sources`,
`channels`, `measurements`, `reference_values`, and `blockers`. Use readable source IDs and stable
ordinals. Keep assumptions on affected measurements. Do not generate hashes,
fingerprints, certificates, Merkle data, SQLite state, request logs, response
snapshots, or downstream-analysis fields.

Retrieval continues after a source- or target-linked public blocker so independent
papers and valid sibling claims are not lost. This locality is not permission
to publish a partial formal result. Seal `status.scientific_status=passed` only
when retrieval has closed and no admitted scientific claim or public blocker
remains unresolved. A technical obstacle remains unclosed until correction or
independent transfer succeeds; it cannot be counted as a discarded paper. Passed
does not certify every scientific interpretation. Any public blocker leaves a diagnostic
non-passed result available to the Module 10 failure tail, but selection,
machine export, TeX, and PDF are forbidden. `User decision required` is a
closed selection state rather than a blocker and therefore does not by itself
prevent `passed`.

Every measurement carries the boolean
`eligible_for_experimental_selection`; every channel carries its ordered
`eligible_measurement_ids`. Pending source decisions preserve the analyzed
source disagreement; they are not a preferred-value field. Do not
emit a second sealed-result preference field or compatibility alias. The
transient `su3-module10-experimental-selection-view`
owns every preferred-value decision and is neither merged into nor exported as
part of the ten-key result.

Every channel also carries one closed `symbolic_theory_binding` using the
ordered amplitude-fragment field set defined above. Validate its Module 9
references, coefficient ASTs, transform authorities and exactly-once physical
stabilizer structurally. Complete LHS binding is the gate for `selected`
and the fourth column, never for source admission or third-column presentation.

Each public source contains `ai_analysis`: the exact `{summary}`
`paper_analysis` mapping for a successfully analyzed formal paper, otherwise
`null` for a source without paper-semantic evidence. This audit field never
drives measurement admission, target identification, status, experimental selection, or
rendering and remains nested under `sources`, so the ten-key result is
unchanged.

Same-paper numerical discrepancies follow the two outcomes in the source-candidate
authority. Unique resolved selections remain in project diagnostics. For an
analyzed but undecidable group, each remaining measurement carries a
`source_decisions` array (empty otherwise). Each record has exactly `decision_id`, `source_id`, `description`, `source_positions`,
`lhs_tex_token` and `conclusions`. The description states the completed analysis
and remaining limit. The ledger seals the source observable's math token and each
conclusion's `value_tex_token` with its locations (`source_position`, `line`,
`locator_token`) from the retained claim's numeric source rows. Positions are the
native PDF page or HTML/XML element location; the producer adds the delivered
line number. Complete raw location descriptions remain in source references.
The finalizer and normalization
preserve this complete provenance, including the original observable and values.
The selection view keeps the unresolved alternatives, and Module 11 asks the user
to choose among them. After the table, one short English Note identifies the
affected channel and the conflicting values in LaTeX with their citation; when Module 11
asked the user, the same Note states the user's choice. Original positions and source
lines stay in the machine records. Ordinary results need their literature citations;
not every repeated position belongs in the report. Machine records retain the
already obtained sources without extra reading for duplicate references. It uses the sealed
provenance without inferring candidates or parsing analysis prose. The completed
analysis remains in the machine records and is not printed in the report.
The public result still has ten root keys, and a pending choice is not a blocker.

The producer is the sole owner of canonical presentation URLs and citation
metadata. Before sealing presentation selection, require every selected
measurement's source to have a nonempty complete `title`, a four-digit
publication or PDG-edition `publication_year`, and the canonical HTTPS `url`
above. When any field is unavailable, retain the source and measurement in the
machine result, set that measurement's `presentation_selected=false` with
`presentation_exclusion_reason=presentation_source_metadata_unavailable`, and
emit one target-linked `presentation_source_metadata_unavailable` blocker for
the affected source and target. Continue collecting unrelated evidence, but do
not seal `status.scientific_status=passed` or render/export the partial result.
Treat `full_text_locator` and every
measurement's `source_locator` as provenance locators only.

Keep query, source access, genuine authority mismatch, and denominator-dependency
blockers scoped to the affected parent family or paper; do not fan one source blocker out over
every target. One blocker may list and be referenced by several affected target
channels. Every exact claimed target must close into admitted scientific
evidence, explicit complete-read no-current-occurrence closure, genuine
target-linked unresolved semantics, or a target-linked external-source blocker.
After an accepted formal body and successful exhaustive semantic read, weak
title/discovery/PDG relevance contributes no claim unless an occurrence was
actually found. A compiler-admitted current occurrence becomes a measurement;
an unadmitted object has no scientific authority and cannot suppress fallback.
A paper with the explicit no-current submission closes paper-locally without a
measurement. The single source-candidate authority closes same-paper payload
discrepancies by selecting the sole supported result or retaining an analyzed
user choice before the source is published.
Preserve `claimed_target_ids`,
`resolved_target_ids`, and `unresolved_target_ids` on the source, and an
independent `evidence_resolution_state` on every channel. `no_measurement_found` is a
closed evidence result, not a source failure. Root status lists source-evidence
unresolved channels and user-input-pending channels separately and reports only
the count of closed no-measurement channels. Retrieval closure means every
issued request is terminal. Remove every superseded private surface without a
compatibility reader, alias, migration, or fallback.

Every public blocker must carry at least one affected experimental target and
at least one resolved affected channel record. An access event with no affected
target is stored only under the source's `retrieval_diagnostics`; it remains
auditable but does not change the public blocker count or retrieval state.
