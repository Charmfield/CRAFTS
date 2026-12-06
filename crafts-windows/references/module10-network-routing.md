# Module 10 — INSPIRE transport and immediate processing

- [Boundary](#boundary)
- [Capacity-aware controller](#capacity-aware-controller)
- [INSPIRE discovery](#inspire-discovery)
- [Formal full text](#formal-full-text)
- [Progress, timing, and closure](#progress-timing-and-closure)
- [Host appendix: Codex | Claude Code](#m10-network-host-appendix)

<a id="m10-network-boundary-authority"></a>
## Boundary

Keep the live Module 9 index and one Module 10 run in the same persistent
interactive Python process. Module 10 owns physical-target enumeration, exact-parent
discovery, source identity, formal-source admission, complete-paper packet
construction, deterministic evidence consumption, exact-signature mapping, and
closure. The platform owns network execution, native worker creation and interruption, and the existing
client/adapter bridge, together with timeouts, rate limits and both capacities. Never
serialize or reconstruct the live Module 9 index between batches.

Scientific search scope, physical expansion and the full symbolic-LHS binding
gate are owned by [experimental observables](module10-experimental-observables.md).

Use the maintained pipeline entry and its private
`_formal_runtime_support.SystemHttpsTransport` / `_drive_live_module10` adapter.
They own the independent HTTPS and paper queues, capacity-driven `take/submit`,
`seal()`, and the single `run_module10(...)` consumption bound to the same live
Module 9 object, companions and date. The driver uses this entry directly;
it adds no event loop, scientific rule, public facade, CLI or import fallback.

### Formal local runtime

Before a formal local Modules 0--12 run, resolve the configured runtime and use its
absolute Python executable for the persistent scientific process and Python
operational adapter. On Codex this is the configured bundled workspace dependency
runtime; do not use `sys.executable`, `python3` from `PATH`, `/usr/bin/env`, or a
system or python.org Python as a fallback there. On Claude Code it is the Python
resolved at initialization (by default `python3` on `PATH`). Launch that process with
host system-network permission from the outset; a sandboxed launch is not a
formal Module 10 network attempt and must not be used as a connectivity probe.
Record the absolute Python executable in the aggregate audit.

Delegate HTTPS execution from that adapter first to the absolute macOS system
`/usr/bin/nscurl` executable. This is the standard answer-free URLSession
backend; it is not another Python runtime. URLSession owns the current system
proxy and PAC configuration, keychain trust evaluation, DNS, active-interface
selection, IPv4/IPv6 path selection, and application-protocol negotiation. If
that backend fails before producing any HTTP status, fail over once and
automatically to the absolute system `/usr/bin/curl` executable under the same
work item, headers, URL, redirect policy, trust checks, and remaining hard
deadline. Once the fallback completes an HTTP exchange, prefer it for later
requests in the same transport. This backend failover is generic and
transport-internal: it is not a source retry and it never occurs after an HTTP
status has been observed. curl runs with `--silent --show-error
--suppress-connect-headers`, so a proxy's CONNECT reply is never read as the
origin's status and a failure keeps only its one-line error.

Never add a connectivity, trust, or TLS branch keyed by a Wi-Fi network, VPN,
SSID, hostname, certificate authority, address family, TLS version, cipher,
proxy endpoint, or response body. Hostname-specific scheduling remains limited
to the documented source rate budgets. A network change therefore changes only
system network state, not Module 10 scientific input.

Negotiate ordinary automatic document work as `application/pdf` with
`application/octet-stream` as the lower-priority binary representation. Supplemental
acquisition requests the format selected by its Reader; non-document work retains
its existing JSON/HTML negotiation. Leave each system backend's
native user agent unchanged. Do not advertise HTML ahead of PDF for a document route,
set a custom crawler user agent, impersonate a browser, or add a publisher
exception.

Run each backend attempt as one redirect-following system task so proxy state,
cookies, authentication handshakes, DNS/interface selection, and trust state
remain continuous across its redirect chain. Dump every ordered response
header block, derive the exact final HTTP status and final URL mechanically from
that chain, and preserve the final body plus the original requested URL. The
transport envelope also carries the complete ordered redirect chain as response
URL, status, raw `Location`, and resolved next URL records. Follow only ordinary
HTTP 301, 302, 303, 307, and 308 locations as continuations of the same logical
GET, never as retries. Initial work URLs remain HTTPS, but an ordinary chain may
move between HTTPS and HTTP in either direction; a scheme downgrade alone never
terminates the request or marks the paper inaccessible. Reject only a redirect
outside HTTP(S) or an invalid absolute continuation. Apply one 180-second hard
deadline across the primary attempt and possible backend failover, permit at
most 20 redirects per attempt, and perform no more than those two system GET
attempts per work item. No Module 10 work has an application-layer retry; one
logical request is one work item.
Semantic work creates no replacement task; its local correction is defined below.
Keep ordinary certificate and hostname verification enabled
on HTTPS hops. Do not install a Python TLS context or convert a native transport
failure into an HTTP status. A bounded Crossref or main-body failure may become
only its closed typed attempt outcome defined below. Never split a
cookie-mediated redirect handshake inside one system-backend attempt.

On Codex the driver verifies the bundled Python against `Path(sys.executable).resolve()`
before Module 9; a mismatch is a preflight failure. Missing host network permission or
absence of both system HTTPS backends is a preflight failure on either host.

<a id="m10-network-controller-authority"></a>
## Capacity-aware controller

Each work item carries `request_id`, `operation`, `required_response_kind`, and
its route metadata. HTTPS work additionally carries `url` and the explicit
`transport_failure_policy`: `bounded_crossref_metadata_attempt` only for one
Crossref exact-work metadata attempt, `bounded_main_body_attempt` for one ordinary
main-body or supplemental original attempt, and otherwise `fatal`. One request ID means one
operation and one response envelope; only a pre-status backend failover may
perform the second fresh system GET described above. HTTPS responses
preserve body, integer status when an HTTP exchange completed,
requested/final URLs, ordered redirect chain, and normalized final
`Retry-After` or null. Nontrivial document chains remain nonblocking retrieval
diagnostics. Semantic work holds one ordered accepted main-body and declared-erratum bundle;
the bridge reuses the original files and their successful format conversion.

Pass the current independent capacities to `take(...)` as `system_https` and
`semantic_reader`. The former is the transport executor's actual reserved
worker count. The latter is the bridge's current host-confirmed ACTIVE count;
it is zero without the bridge and rises only when identities from the fixed
startup pool become ACTIVE. Subtract in-flight work per executor and never
advertise more than usable capacity. A positive ACTIVE subset smaller than the
fixed pool is ordinary reduced throughput. Do not hard-code a ceiling, invent
capacity, cache scientific results, or probe failed paths. The formal runtime and body-routing sections own the fixed failover
limit; capacity changes do not reopen routes.

The local transport creates its executor once. Per hostname, allow at most
`min(4, executor_workers)` active exchanges and stagger new connections by at
least 100 ms. For INSPIRE, also require an interval of at least `5/15` seconds,
preserving its official 15-requests-per-5-seconds IP budget. Key admission by
parsed hostname, reserve the next start under its lock, and wait outside the
lock. Admission is scheduling, not a retry, and does not alter reported
capacity.

### Run and worker allocation

Main declares the worker budget once; the [host appendix](#m10-network-host-appendix)
gives each host's accounting and default. A run whose mode is in the experimental database
has no pool: its bridge is the control plane alone (zero readers and interfaces), and no
owner, creation request or release event exists. `_prepare_module10_workers` reserves
`max(1, round(budget/3.6))` interfaces and the remaining readers for that budget (any budget of at least one interface and one reader), with models from the single host
table `module10_worker_protocol.WORKER_MODELS` (Codex: `gpt-6-astra/xhigh` interfaces
and `gpt-6.1-sol/max` readers; Claude Code: `opus` interfaces and `sonnet/xhigh` readers),
which adapter readiness and activation acknowledgements also use. Declared, created
and ACTIVE capacity stay distinct; the same fixed capacity drives the native pool and
bridge, and an actually created subset is ordinary reduced throughput.

The [integrated pipeline](integrated-pipeline.md) owns initialization, main's launch,
control-message handling and delivery. The pool owner (a Codex owner subagent; main
on Claude Code and after a Codex delegation) follows the generated
`module10_owner_startup.md`: create the fixed pool with consecutive native calls while
the pipeline runs and register each actual native identity under its declared
worker_id. An owner that cannot create, for want of a native spawn tool or after a
failed creation call, registers its created subset and calls
`_delegate_module10_pool_creation`; the entry then sends main
`module10_pool_creation_required` with the remaining dispatch plan. Creation trouble
never cancels the run; a declared worker that main cannot create is recorded once as
`not_created`, so independent transfer no longer waits for that reader and main's
fallback follows the readers that exist. The final `owner_released` carries the actually created count,
which must equal the applied registrations. Only ACTIVE readers
receive ready papers. Applied cancellation and owner channel release are separate
facts; late events remain in the retained inbox if the receiver has failed.

### Existing host entry and original-page delivery

The run-owned Node engine owns each role adapter, scientific draft, operation ID
and delivery cursor. Each short spawn message points to its generated boot file,
which binds the host's fixed program to `scripts/module10_worker_tool.mjs` with the
Node path resolved at initialization. On Codex the boot loads
`scripts/module10_worker_sender.js` once into exec store/load and that program uses
`exec_command`/`write_stdin`; on Claude Code the boot runs
`scripts/module10_worker_cli.mjs` through Bash.
Models fill one role input object; the program owns waiting and source display.
On Codex the boot, sender and same-cell `functions.wait` use a 30000 ms yield; the
Claude Code command waits at most 150000 ms for a reply, below the 180 s after which
Claude Code moves a Bash call to the background and ends the worker's turn. Completed
work returns immediately, and the existing internal wait/deadline rules are unchanged.
The fixed program serializes that object as JSON data for the private command entry, which
parses it as data; source text does not supply executable program steps.
Only readers receive the existing
optional image request. An interface has no image method or generated image branch.
The skill is independent of the project directory; no additional MCP server is required.

Candidate batches use the same reader lease, sender and submit input, with the
`screen` action and its generated schema. They have no PDF, scientific draft or
Interface job. The run retains metadata and decisions once under `received_candidates`;
no rejected hit is counted as a complete reading, semantic discard or access failure.
The candidate count is distinct from the retained canonical-paper census. Independent
reference searches screen against their own fresh catalog; essential definition
documents and errata remain on their existing exact-reference paths.

For a retained paper, the reader receives the complete original before submitting its analysis.
The session frames original text together with its declaration and context, using the existing
60000-byte transport target. Long pages and long lines continue in the next
response without deleting text. Every source segment retains its source_ref, native position, line numbers and
continuation character positions; only the final frame closes that segment. No summaries replace source text.

On Codex the fixed sender forwards text with notify and images with image. Command reads
use max_output_tokens=50000 to retain each reply; exec/wait output
budgets do not govern the notified text. On Claude Code the command writes the texts
unescaped to frame files and prints only their paths, so no tool-output limit cuts a
reply. This is per-reply transport capacity, not
a limit on paper length or analysis. The fixed program consumes the helper's
machine envelope and drains every frame of the same reply, without model continuation
calls. Waiting preserves the pending input; continuation uses `{kind:'receive'}`.
At the next scientific input boundary the program returns a compact control summary,
the final exec/wait output on Codex and the final `BOUNDARY` line on Claude Code. It identifies the current
assignment and available input, retains executed:false for skipped input, and
does not repeat the original pages or imply scientific acceptance. The explicit inputs are:

- `receive`: startup, pending reply or the current compact boundary; it never saves
  a scientific draft or infers a negative result.
- `submit` with `data`: scientific input, including an empty object, which retains
  the existing scientific feedback.
- `pages` with `source_refs`: the existing reader-only image request, once per paper.
- `transfer` with `reason`: the existing independent transfer.

Submit, image requests and transfer carry the current response's assignment_id. Wrong or
missing assignment identity is refused before draft mutation; a transfer's new
assignment does not accept the retired identity.

Explicit `receive` with `restore:true` and the current assignment_id returns the
cached current-stage guide, declaration, context, original source and saved draft
with stable IDs. It does not rerun acquisition, conversion or scientific validation,
or restore previous-paper receipts. Ordinary receive stays compact. If another
reply is still being delivered, new input is marked `executed:false`; the program
drains that reply without replaying the skipped input.

The response starts with the previous assignment's actual terminal/transfer receipt,
the current assignment and paper identity, next action, required fields and saved
references. Original text follows. Delivery ACK tracks helper consumption, not
final model-context completeness. Transport trouble
cannot conclude a paper.

### One scientific contract per role

The program selects the reading or conversion operation from its current state.
Reader data has one shape for initial input, incremental updates and correction.
The declaration derives new finding/row required fields from the same unit schemas
used by the draft. New findings and source rows receive stable references, including locatable drafts
with invalid fields. Supplying an existing reference changes only specified fields;
omission retains saved content. New source locations use the same row structure.
Deleting a finding also removes its source rows; row deletion removes only that row. Error paths locate fields;
there is no general modification-command language. Same-action references bind new
findings without an extra call merely to obtain IDs.

After all original pages have been delivered, submit the summary and linked
analysis for claims, or an explicit negative outcome when none remain. Corrections
reuse saved facts and IDs. Validate
an explicit outcome before saving it; an invalid value is a current-call error,
not a saved draft. Omission retains a previously valid outcome. Failed input
never implies `no_current_occurrence`. Saved measurements cannot be erased by a
negative outcome. Scientific meanings and source admissibility remain defined by
[the science reference](module10-experimental-observables.md).

The interface retains scientific objects under stable assignment-owned IDs.
Omitted group/representation IDs create new units; explicit IDs only name saved units.
A representation ID is unique across groups. Place it in another group to move it;
a bare ID preserves its content, while correction supplies its complete scientific type.
Explicit delete.representations removes only named units; empty groups disappear and
IDs are never reused. Untouched numerical forms, source references, definitions and
issue decisions remain saved. Error paths name the affected stable ID. PDG definition
interpretation remains a distinct scientific input.

A read/submit may include `definition_requests` for a retained finding whose necessary
decay or angular definition is absent and explicitly cited. Relative-BF denominators
use only the current paper and have no external definition-request operand.
Save the current draft once; the same
assignment waits for exact-reference retrieval on the existing TaskLedger/HTTPS lane.
The returned definition documents retain their own source identity and original page
coordinates. Their pages append to the current authority without changing saved IDs
or rereading old pages. Continue the original action, citing only the needed definition
in analysis.basis/source_definitions. A definition document never starts a result-reading
job or supplies numerical source rows. When ordinary retrieval fails, main handles
supplemental acquisition through the [full-text handoff](#formal-full-text), so the
waiting assignment does not need another Reader slot. A skip under the full-text
user-help rule returns an unavailable definition with the existing resolver/document-attempt
diagnostics. Keep saved facts/issues and complete representations,
then continue the definition in this assignment. An incomplete numerical form waits
for its definition; a field correction does not require whole-paper transfer.
No separate fetch command, worker pool, retry policy or selected-normalization value
reuse is added.

The role guide comes from the science reference; schemas own field definitions.
The current action selects its declaration. Screening receives screening rules,
candidate metadata and the complete authorized catalog; acquisition receives its
rules and exact original request with prior attempts. Full reading receives common
and applicable angular rules plus the full scientific context before the original.
Unchanged guides, declarations and context are reused within a stage; a stage or
context change supplies the applicable content, and restore supplies the current
assignment's complete content. No scientific rule or source text is shortened.
The current catalog is replaced only when its authorized target context changes.
Grouping adjacent parents preserves target IDs, ordered daughters, LHS definitions
and scopes across experimental and reference searches.

The reading boundary validates locatable units and citations together, retaining
unchanged valid units. A complete reading with an explicit no-result outcome goes
directly through the existing compiler, terminal publication and consumption, without
an Interface job. Readings with findings or genuine issues enter the Interface's
existing representations and issue decisions. Its unrelated disposition can correct
a saved finding. It reuses the reader's summary when unchanged; no routine second
reading is added. PDG definition interpretation retains its separate input and path.

The shared interface job pool supplies original pages cited in reader analysis,
deduplicated across findings. It receives the complete linked inference and retained
facts. The interface declares measurement relations, equivalences, dependencies and
unrelated dispositions from those sources. The compiler validates those declarations
and preserves source locations; it does not infer dependencies from shared prose
or a matching denominator name. See the science reference for all admission rules.

### Correction, transfer and paper completion

<a id="m10-error-correction-policy"></a>
A paper has only three scientific final states: correctly submitted; correctly
excluded under the source rules; or genuine ambiguity handed to the initiating
main agent through its existing decision path. Correction, transfer, reanalysis,
main-agent takeover and technical incompleteness are intermediate states.

Malformed fields, arrays, source lines and scientific-input inconsistencies return
to the responsible role in the same scientific input type. Correct all located
errors from the original evidence and retained facts. There is no correction-count
budget, count-based discard or publication of partially corrected content.
Unchanged successful units are not regenerated or recompiled for confidence.

The initiating main receives `module10_source_decision.packet_path` from its entry
and submits the existing choices via `_submit_module10_source_choices`. The packet
contains candidates or linked scientific questions and necessary cached original
pages, without prior opinions. The science reference owns interpretation and final
states. No interface waits for main: the interface job closes when its packet is
posted, and a completed interpretation returns with the paper's saved Interface draft
to the next free interface;
a candidate decision replaces its linked provisional judgments. Invalid choices
remain correctable in the same entry. A shared definition question takes this path,
not a technical transfer to another reader.

A concrete inability to continue in the current reader context retires the old assignment and transfers
the same original documents
once to another reader in the existing pool. A running original reader can then take
another paper. The new reader receives the complete original pages, current targets
and rules, without the paper's previous findings, summary, analysis or suggested
answer. The existing assignment authority prevents stale writes; the associated
old interface job is retired with that assignment. The replacement analysis alone
produces the paper's single publication. No new retry queue or larger worker pool
is introduced.

A diagnosed shared-contract representation gap belongs to the initiating main's
existing technical-failure handling; another reader uses the same contract and cannot
repair it. Submit needs_rule_update in the affected angular definition with its
concrete rule_update_reason and saved representation. The bridge preserves the
current draft before reporting the failure; no transfer or rereading is involved.

If that reader also cannot continue, or no other reader exists, the initiating main agent
takes over the original paper through `module10_paper_fallback`. This is a last-resort
processing handoff, not scientific ambiguity or a closed paper. The main agent uses
the same source and scientific contract. Normal papers get no added main-agent pass.

Native completed/failed/interrupted/exited notifications are interpreted against
the assignment's current continuation owner. An ended worker leaves ACTIVE capacity.
A Reader's native failure retires a paper only while its input is still needed.
A submitted reading continues with its existing Interface/main transaction and live
adapter under the paper's own assignment record; the Reader's slot is free at that
handoff and it takes the next ready paper. Restarting that adapter transfers its
unfinished handed-off papers. Actual adapter failure remains a concrete inability to continue, recorded
separately from native state. Only a required adapter replacement stops that adapter;
native recovery otherwise reconnects through the existing receive/restore entry. On
`module10_worker_resume_required`, its recipient, the current pool owner (main
forwards it to a Codex owner subagent), resumes that same native worker with
the generated message and reports its actual running event; the live adapter must
acknowledge activation before restoring capacity. Do not relabel completed as exited,
wait for an arbitrary silence interval, or create a replacement worker. Completion
after `run_complete`, and cleanup after cancellation, cause no reassignment.

The controller commits a paper-local result once and retains the existing receipt,
source decisions and timings. Only successful consumption frees its original
transient source files. Failed transfer attempts remain project diagnostics and
are never supplied as answers to another reader. A paper awaiting correction,
transfer or takeover continues to count as unclosed.

Run events use immutable ordinary files published by atomic rename in the run inbox.
Each sender's sequence orders its registrations and final event; observing files does
not consume events. The existing receiver alone applies them. Native events after
result_ready or cancellation are diagnostic only, with no reassignment or result
revocation. Occurrence and receipt times stay distinct; unavailable metadata is null.

The pool owner's generated guide owns actual-subset registration, stop, one native
snapshot and interruption of active descendants. A single cancellation operation freezes
science, preserves unfinished sources and wakes session waits. Main records cancellation
applied only after the real session engine closes; stop waits for that fact, independently
of owner release. Receiver failure names the failed component and lets main end the
runtime after applying cancellation, without waiting for a dead receiver's ACK. Late
actual registrations and stop remain in the preserved inbox. Main consumes the original
entry terminal and interruption report. Cancellation is not a scientific final state.

Cancellation publishes run completion to interface and reader adapters, including
readers waiting for input or an interface reply. They return
`run_complete/completion_state=cancelled`, without a scientific response, correction
or retry. Consumed paper files remain; the cancellation record retains open-paper
identities and phases, and the Module 10 tail writes `interrupted_run.json` with
the pending aggregate and timing. Module and driver statuses are `cancelled`.
These partial files do not constitute a sealed scientific result. A run
interruption is not a source failure, channel
no-measurement result or reason to revoke selected values.

Serialize each immutable request once and hash those bytes once. Keep target
identity, task transitions, source catalog, evidence ledger and PDG subscriptions
under their respective single owners. The controller alone advances discovery,
bibliography coverage, papers, numerical fallback and completion. Internal
identity keys are canonicalized at the live Module 9 boundary; ordered public
projection references retain their existing representation.

### Deterministic scheduling and failure transport

The run opens with the pending Module 8 observable-definitions authority. Discovery,
PDG coverage and original downloads start at once; targets then carry only the
definition-independent branching-fraction forms. Coverage closes into screening only
after the join, which appends the angular forms to every target, freezes the target
authority, then applies held document outcomes and releases held PDG interpretations
and Reader acquisitions in order. Retention waits for the join because main's same-run
originals are final only then: a paper main also registered reuses that original, as in
the sequential order. No semantic task exists before the join; a failed or cancelled
join is terminal.

While INSPIRE pages remain open, buffer normalized records. At final-page
closure, freeze the canonical paper set by content identity and metadata order,
preserve the union of exact parent-query origins, and run exact-listing PDG
bibliography coverage. Reuse one identity across origins; resolve a missing structured
identity only through the existing exact INSPIRE record request. At coverage closure,
freeze provenance and the target catalog. An exact PDG target-reference subscription
already supplies positive relevance and follows the ordinary reading path. Other merged
candidates receive one metadata-only screening through the fixed Reader pool, in
complete batches using the existing 60000-byte message target. Passing decisions
immediately open ordinary body acquisition; excluded hits remain retrieval records,
not formal-paper sources. Start full-paper interpretation after screening closes.

Enqueue each accepted complete original immediately. At each lease choose the
current ready bundle with descending complete Unicode length then canonical
identity; never idle an ACTIVE worker for a slower download. Build the direct
target and observable indexes once, maintain unfinished-paper and
`open_kind_counts` counters, and update them exactly once per terminal/reopen.
Do not rebuild the frontier or rescan all targets during `submit(...)`.
Response order never selects metadata, routes, surviving measurements, source
ordinals, or collection order; an identical terminal-response set yields an
identical scientific collection. Complete semantic evidence before numeric PDG
fallback.

Only a completed HTTP exchange has an integer status in 100--599. TLS,
certificate, DNS, proxy, timeout, permission, and adapter failures never become
status `0`. A pre-status failure from the preferred system backend first
receives the single transport-internal failover above; if all available system
backends fail, the request has no answer: network fluctuation is never a result.
The transport waits until the same origin answers a probe with any HTTP status
(5 s doubling to 60 s between probes), prints `[Module 10] network_waiting` once per
outage and `network_restored` after it, and re-issues the same request under the
same request ID; waiting is no attempt. A completed 200 response to a JSON request
whose body is not complete JSON is a cut-off transfer and is handled the same way.
Only a second failure while the origin answers stands; that combined typed transport failure follows the work item's
declared failure policy. A
`bounded_crossref_metadata_attempt` or `bounded_main_body_attempt` transport
failure returns null status, empty body and redirect chain, exact URLs, and its
error type/message. Bounded failures follow the existing Crossref or main-body attempt policy in
[Formal full text](#formal-full-text). A
`fatal` transport failure attaches its request ID, requested URL, and operation
to the original exception and stops without sealing. A real `HTTPError` is a
completed HTTP response and is submitted once with its integer status and body.

<a id="m10-network-discovery-authority"></a>
## INSPIRE discovery

Read the Module 9 census once and project only
`in_source_domain_nonzero` rows. If none exists, issue no request and return the
typed query-selection result.

For the initial experimental search, group physical targets by exact canonical parent. For each distinct parent,
request INSPIRE Literature with the equivalent of:

```text
(titles.title:"<equivalent particle spelling>" or ...)
and subject Experiment-HEP and not document_type:note and (jy > 2010 or de > 2009)
```

Retain one global decay-parameter supplement for parent-title variants:

```text
t decay and t parameter*
and subject Experiment-HEP and not document_type:note and (jy > 2010 or de > 2009)
```

Every INSPIRE discovery query, including the selected-normalization search, carries the
reading window `(jy > 2010 or de > 2009)` and excludes INSPIRE `note` records (collaboration
public, conference and technical notes, such as LHCb-PUB/CONF, ATLAS-CONF or CMS-PAS).
An exact lookup of a cited publication does not use this scope; a note reached that way
follows the shared relevance and source-ownership rules. An exact subscription keeps its own record. Original papers are read only from 2011 through the
run year, so discovery never asks for papers that cannot be read. A paper's reading year is its
journal year, else its arXiv year, else its earliest date; the one-year margin on the earliest
date keeps a late-2010 preprint published in 2011. The reading step and the PDG bibliography
audit use the same year bound.

Before body acquisition, apply the single [candidate scope rule](module10-experimental-observables.md#m10-candidate-scope)
to merged original metadata and the current target catalog. Retained candidates still
receive complete original-paper reading; no hadron-class title word is required.

The existing source-identity layer owns particle names and their finite equivalent
spellings, derived from registered notation and formal PDG name metadata. Search
and exact source/PDG identity parsing use that same authority. It preserves charge,
antiparticle, subscript and excitation identity; masses in names are notation, never
inferred numerical input. A registered conjugate without its own multiplet entry takes
its partner's notation (a charged state flips its charge, a neutral one toggles its bar).
Charge-free bases are search-only aliases.

INSPIRE matches a title phrase by word tokens: it splits at spaces, `$`, `\`, braces, `^`,
parentheses, `/` and signs, keeps `_` inside a word (so `0_b` is one word), drops a lone `_`, gives `+` and `-` no
token, and indexes MathML tag names as words. A charged spelling is therefore the charge-free
one, so exact parents with the same stem, flavour, prime and bar share one charge-free title
search, and its records serve every parent of that group. The group's clause ORs short
token phrases of the title styles found for charm and bottom hadrons in 34,557 experimental
titles of heavy-flavour collaborations: the stem as its name, `\varName`, Unicode or `\it`
Unicode (a barred stem as `bar`, `overline`, `anti` or a `bar` suffix); joined to its flavour
as `_x`, ` x`, ` _x`, `_ x` or compact, or through `\mathrm`, `\rm`, `\text`, `\textrm` or
`\it`; `\pm`/`\mp` before the flavour; a neutral member's `0`, fused (`D0`, `Λb0`,
`Omega0(c)`) or between stem and flavour (`\Lambda^0_b`); and the MathML forms (`Ξ mi mi b`,
`Ξ mi mrow mrow mi b`, upright `Ξ mi mi mathvariant normal b`). Drop a phrase
that contains another kept phrase, since it can add no record. A bare one-letter parent
without a flavour subscript (`D^0`, `D^+`, `B^-`) is alone a word in thousands of titles
("D meson", "B-factory"), so it is searched only followed by a decay word (`to`,
`rightarrow`, `decay`, `decays`, `meson`, `mesons`, `hadronic`, `branching`) or by a word that starts one of the mode's
final-state particles (`K`, `K0`, `K_S`, `KS`, `K0S`, `pi`, `π`, `eta`, `η`, `anti`, `bar` ...),
with a neutral parent's `0` charge-first or fused (`D 0 to`, `D0 K`) and a charged parent's
charge pair before its arrow (`B pm to`). Send Unicode literally, never
ASCII-escaped. These phrases serve discovery only; exact source and PDG identity matching
keeps its own aliases.

OR the phrases inside one clause, with one logical query per group and normal pagination.
INSPIRE answers HTTP 502 once a request URL passes about 2,100 characters (2,100 pass,
2,200 fail), and it drops or fails later pages of long OR-lists (37 phrase clauses failed 4 of 4
times on pages 2-3, 10 never). So a clause is requested as chunks of at most ten phrase clauses
whose URL stays within 2,000 characters in the form INSPIRE's next-page links use (each space as
`%20`, page number included). The chunks are the group's one logical query, each paginated normally, their
records merged for every parent of the group, and any failed chunk is the family blocker of
every parent in it. Do not AND a title-result-word whitelist.

For the independent selected-normalization search, construct each discovery
clause from the complete denominator: exact parent AND every final-state
particle. Preserve charge, antiparticle, subscript, excitation, star/prime and
daughter multiplicity. Use the exact parent's title phrases above in the title clause,
requested in chunks of those phrases, each with the complete daughter conjunction,
within the same URL limit;
search each daughter across title, abstract, keywords or indexed full text, so
the complete final state need not appear in the title. Derive equivalent
spellings from registered or structured source-particle notation. Combine
multiple requested decays under one parent with OR between complete decay
clauses, never by pooling their daughter lists. Keep the Experiment-HEP constraint. Do not replace these queries
with the uncharged-family or parent-only template, including after zero hits.
Scope and qualifiers remain attached to the exact denominator target for
reader matching; co-occurring search terms alone do not establish a measurement.

For both searches, request exactly:

```text
control_number
titles.title
abstracts.value
collaborations.value
publication_info.year
publication_info.material
arxiv_eprints.value
dois.value
dois.material
documents.url
documents.fulltext
documents.hidden
documents.material
documents.filename
related_records.record
related_records.relation
document_type
earliest_date
```

Never request a bare `documents` projection because it can include attachment
content. Use `size=250` and follow only `links.next` until pagination ends. Do
not truncate, retry, create substitute queries, add unrelated observable or
resonance keywords, or enumerate daughter permutations. The complete-denominator
conditions above are required query inputs, not substitute queries. See the official
[INSPIRE search syntax](https://help.inspirehep.net/knowledge-base/inspire-paper-search/)
and [REST API](https://github.com/inspirehep/rest-api-doc).

Admit only structured arXiv IDs, DOIs, and formal INSPIRE document records;
ignore unstructured locators. Original metadata supports candidate scope only,
never a measurement or its final adoption. One failed parent query
creates one family blocker, not one blocker per target.

Bind that family blocker to all current-run targets under the failed parent.
A document or erratum retrieval event with no affected current-run target is a
source `retrieval_diagnostics` entry only. It is not a public blocker and does
not downgrade root retrieval status.

The live producer is the sole owner of canonical presentation URLs. It keeps
retrieval locators separate and chooses the public source `url` independently
of response order or the successful body route. The complete URL precedence
and local missing-metadata behavior are normative only in the
experimental-observables reference.

The canonical paper pool owns identity reuse for discovery, exact PDG references
and accepted target-measurement restatement-origin references. Check normalized
arXiv IDs, DOIs and known formal URLs against queued, active and completed papers.
Reuse their existing work or terminal outcome. Resolve an absent original by its
exact DOI/arXiv record on the existing HTTPS ledger, join returned aliases and
reference locations, then register one ordinary paper reading. When no INSPIRE record
carries a historical-layout APS DOI (`10.1103/PhysRev<J>.<volume>.<article>`), first query
INSPIRE once by that exact journal citation; exactly one record must match journal, volume
and article, since newer APS articles carry DOIs of another form. When no INSPIRE record
yet carries a DOI, query the Crossref exact-work endpoint for it once; an arXiv ID that
Crossref names as the work's `has-preprint` resolves the same original by that arXiv ID.
Otherwise the exact record is a metadata mismatch, as before. A later subscription to a
forwarded lookup joins the request it was forwarded to. Confirmed target
ownership needs no additional relevance screening or broader bibliography search.
Pending exact-source work and resulting papers participate in ordinary closure;
access failures keep the existing acquisition policy. Apply publication-year
eligibility once at the formal-reading entrance, not in search or candidate
registration; an excluded paper closes without a body request or an access failure.

<a id="m10-network-documents-authority"></a>
## Formal full text

For each paper retained for full reading, try at most two system-HTTPS PDF body routes in this order:

1. the first INSPIRE `fulltext=true`, non-hidden locator whose `material` is
   `publication` or omitted; otherwise the DOI resolver's best structured
   publication locator;
2. the formal arXiv PDF declared by INSPIRE or by the exact-DOI arXiv Atom
   resolver.

Do not infer the media type of an INSPIRE full-text document from its filename
or URL suffix; official repository PDF locators may have neither `.pdf` nor a
filename. Successful `pdftotext -raw` conversion supplies the sole PDF admission
and page-text authority. Preserve the original bytes, including any prefix the
PDF parser accepts; downstream handoffs reuse that admission and conversion.

When these routes are exhausted, create one acquisition task on the existing
Reader lane, except that main acquires a cited definition already awaited by an
active assignment. Preserve its requested-document identity separately from the parent
publication for a declared erratum. The ordinary automatic PDF routes above do
not change. Supplemental acquisition rejoins the same document, Reader and Interface
path through the existing task ledger and HTTPS executor.

<!-- module10-reader-acquisition -->
Find exact-original links with the available search/open tools, using the supplied
identity and failed routes. Pass an observed HTTPS URL and format to acquire (Reader)
or fetch (main); the existing transport/converter downloads and admits it. Do not
rebuild this transport with Python/shell or use computer use. Reports follow this path;
keep declared errata distinct from their parent publication.
Search original PDF, complete HTML and article XML without format priority. Use
the first usable full text and stop; do not finish other formats for reassurance.
Reuse observed links and saved originals. HTML may name the observed full-article
XPath. Abstracts, metadata,
landing/challenge pages and snippets are not full text.

If no full text is obtained, complete effective searches in three independent source
classes: publisher originals; open/institutional repositories and open-access indexes;
author/conference archives. Prior effective attempts count. Formats or URLs at one
publisher are one class; follow concrete exact-paper leads without repeating unchanged
failures. Record each class's actual query/entry and outcome in searches. A restricted
publisher or one failed search does not end acquisition. After all three classes are
complete, submit user_help_required with searches and the actual reason, including
any necessary human access action. Main handles the user request while this acquisition
Reader takes other work. The task retrieves the original, not its measurements.
<!-- /module10-reader-acquisition -->

At `module10_document_acquisition_required`, main uses this same procedure for a cited
definition already awaited by a Reader. Submit fetch with the observed locator and
format through `_formal_runtime_support._submit_module10_document`; unsuccessful
attempts update the same packet. After three unsuccessful source classes, submit
user_help_required with searches and reason. Keep the original assignment and draft.

At `module10_document_access_required`, main requests an accessible original from the
user and immediately submits user_waiting through that same entry. The run waits up
to six minutes from this request; other independent retrieval and analysis continue.
On receiving a reply for an open request, submit user_replied before handling its
contents. The immediate submitted return only confirms event dispatch; the existing
module10_document_receipt reports the request outcome. closed_or_changed does not
resume a closed request. A usable local file uses acquired with document_path,
format and its actual HTTP(S) source locator;
a usable link uses fetch with locator and format. HTML may carry body_xpath. The
existing converter admits the original and resumes its reading path; keep originals
and successful conversions in the current run's module10/originals/.

If the supplied content is unusable, main receives the reason on this same request:
explain it and request another original, then start a new six-minute reply wait.
Do not restart automatic search. A user declining to provide it is user_skipped with
that reason. A user asking to keep searching automatically is also user_skipped;
tell them exactly: “The current search could not find an accessible full-text version
of this paper.” No reply within six minutes is
closed by the run as user_skipped with the actual timeout reason, not as an explicit
refusal or a completed reading. A received reply ends the silence timer; downloading
and conversion are not silence. Existing scientific handling of missing definitions
and source-access counts remains unchanged. Originals supplied after closure receive
only an independent explanatory follow-up; leave the completed run's machine results,
TeX, PDF, counts and timings unchanged. No resume state or post-run update path is created.

Resolve a DOI lazily only when the ordinary DOI body route is reached. Query the
Crossref exact-work endpoint once. Require a successful returned
DOI to match and inspect `message.link`. Keep explicit HTTPS PDF links, rank VOR
before AM and other versions, then intended application and normalized URL,
and select one. Any other result abandons
Crossref and continues by querying INSPIRE once by the exact DOI. Require a
matching non-erratum DOI and accept only its structured `fulltext=true`,
non-hidden `publication` or missing-`material` locator. If no publication body
is admitted, query the official arXiv Atom API once with the exact DOI, require
an entry whose `arxiv:doi` normalizes to that DOI, and retain its title together
with its explicit `link[type=application/pdf]` HTTPS locator. A successfully
adopted formal document supplies that bound title; discovery metadata supplies
the title only when the document has none. Skip this final metadata query when
INSPIRE discovery already supplied the exact arXiv PDF URL. These structured
locator requests are bounded metadata resolution and do not consume a body
route. They never parse a publisher landing page, synthesize a publisher URL, or add a
DOI/host branch. Persist each resolver attempt's request/final URL, HTTP status,
redirects, outcome and
selected candidate alongside the body-attempt audit.

Keep each metadata title bound to its exact-DOI PDF record and existing document
rank through redirects and canonical-paper merges. Bibliography presentation is
exclusively INSPIRE Cite LaTeX (US), for every source including PDG. After numeric
fallback closes, use the existing HTTPS queue once per used literature identity:
`/api/literature/<control_number>?format=latex-us`, or the exact DOI query with
`format=latex-us` when no record number is available. Retain the PDG edition's DOI
from the citation link in its already-read official directory; all quantities
from that edition share one INSPIRE entry. Include required denominator sources.
No citation request is made for an unused paper. Preserve each provider entry
body; the program binds shared local reference numbers. This final bibliography
phase adds no AI call, scientific review, status retry or title search; network
fluctuation waits as for every request. A citation the provider does not supply is
recorded as unavailable presentation (the source's DOI or arXiv link marked
unavailable); it cannot change BF selection, create a scientific blocker or fall
back to another reference format.

Each distinct main-body route is one logical GET work item; redirects inside it
remain that one attempt. A non-2xx response, a transport failure (null status),
a 2xx body that is not a PDF, or a PDF whose `pdftotext -raw` conversion yields no
usable pages consumes the route and continues to the next admitted route. Network
fluctuation waits as above for every request. Every main-body work item declares
`bounded_main_body_attempt` and Crossref metadata `bounded_crossref_metadata_attempt`;
supplemental acquisition returns its observed failure to its Reader or main owner.
Other HTTPS work declares `fatal`.

Use the second route only when the first route does not yield an accepted
complete PDF. Reuse a same-run Module 8 definition original and its successful text conversion
when exact arXiv/DOI identity matches; preserve any separately declared erratum.
The initiating main registers that original through the Module 8 handoff before
reading its definition. This adds no cross-run or independent-denominator reuse.
Once a complete original is admitted, reuse it and its successful conversion;
do not try another body route because scientific evidence did not close a claim.
The current-paper bundle contains the complete main body and every declared erratum:
each non-hidden INSPIRE erratum PDF, or, when INSPIRE holds none, each erratum DOI.
A reader acquisition route is keyed by its requested document, so several errata of one
paper are acquired separately.
Essential cited definitions keep their separate identity through definition_requests.
An HTTPS-to-HTTP redirect within an admitted request stays on that route; record
its chain and process the returned original normally. A scheme change alone neither
omits a paper nor establishes no measurement.

PDF attempts use the existing `pdftotext -raw` conversion. Supplemental HTML/XML
uses its original article subtree and native source positions. The existing two-thread
conversion executor and successful digest cache serve both paths; failed conversion
does not suppress the next attempt. `seal()` closes the executor after its futures;
`abort()` cancels queued futures and shuts it down. Each run owns these resources.
The acquisition layer
must not parse observations, select relevant regions, classify a paper for
observation routing, or create observation candidates.

Create one semantic reading task per admitted main-body/erratum bundle using its
run-scoped descriptors, complete source text and control plane. Ordinary PDF
conversion remains unchanged. Supplemental HTML/XML conversion preserves article
text, mathematics, table structure, footnotes, appendices and visual references.
Original bytes and successful conversions are saved once and reused. PDF citations
retain actual pages; HTML/XML citations retain native fragments/element locations.
Needed non-PDF visuals use their observed original asset references. The [worker session](#one-scientific-contract-per-role)
owns the single reading, conversion and existing continuations on that lease.

The scientific compiler alone owns coordinate binding, evidence admission,
PDG suppression and ambiguity semantics from experimental-observables.

A syntactically complete HTML envelope is not automatically a formal body.
Reject cookie/access/challenge interstitials and abstract-only publisher landing
pages that direct users to download the full article; do not parse any
measurement from such a page. Continue through the remaining acquisition steps
above; only an admitted original becomes worker-visible evidence.

After the experimental search closes, selected applies the science reference's
[reference-value rule](module10-experimental-observables.md#m10-reference-values); a ratio with both
Module 9 operands bound needs no lookup. Each round of reference channels starts an independent fresh
reference search (absolute values and ratios to other decays, so chained references follow) using
the complete-parent-and-final-state discovery rule above, through the same
transport and fixed worker pool. Its request IDs, papers, immutable
catalog, queries, source state and document conversions belong to the new search;
no prior candidate or value is supplied. Each paper receives the current projection
from that search's private authority. Reuse the role guide and program, not source
results. No denominator target is added to the preceding catalog.

Within the new search, formal papers precede exact denominator PDG fallback.
Bibliography coverage remains independent of numeric fallback. The scientific
reference owns the complete suppression, binding, derivation and selection rules.
Search completion is an intermediate progress event; only the completed selected
workflow and sealed result produce the run's final completion event.

<a id="m10-network-closure-authority"></a>
## Progress, timing, and closure

Append one closed current-run audit row for every document attempt. It contains
exactly the request ID, route, document role,
requested/final URLs, HTTP status, ordered redirect chain, response byte count,
document format, decision and digest, closed conversion outcome (with the PDF
return code/page count or markup segment count), character count and bounded stderr, and optional transport-error type/message. It contains no
response body or extracted page text. Preserve these rows on the private sealed
retrieval source so the Module 10 tail can join them to the finalized source
identity. Immediately after `run_module10()` returns a sealed result whose
`status.scientific_status` is not `passed`, atomically write
`scientific_closure_failure.json` in the Module 10 output directory before
raising the closure error. Keep it outside `machine_bundle`; include closure
counts, exact sealed public blocker rows, affected channel evidence states,
and, for every failed paper, DOI, arXiv ID, canonical and full-text URLs,
AI-analysis presence, unresolved targets, source-linked blockers,
occurrence-linked rejection diagnostics, and ordered attempt rows. An analyzed
paper with genuine target-linked unresolved semantics must not disappear from
this sidecar. Then stop before selection, export, or TeX/PDF
rendering; do not catch this sealed closure as an early construction failure. If
scientific action construction or finalization fails before a sealed retrieval
or result exists, write the same sidecar with stage
`module10_scientific_construction`, the typed error context, zero not-reached
closure counts, and the current aggregate operational metrics before re-raising.

Make `snapshot()` read-only and constant-time from maintained counters. Return
only:

```text
parent_page_count
canonical_paper_count
formal_document_count
semantic_processed_paper_count
source_access_prevented_paper_count
semantic_publication_discarded_paper_count
unclosed_paper_count
exact_target_match_count
current_paper_measurement_count
blocker_count
source_retrieval_diagnostic_count
request_counts_by_operation:
  system_https:
    queued
    in_flight
    completed
  semantic_reader:
    queued
    in_flight
    completed
semantic_occurrence_count
semantic_unresolved_claim_count
semantic_wait_ms
semantic_lease_latency_ms:
  count
  p50
  p95
  max
semantic_compilation_ms
document_conversion_task_count
document_conversion_cache_hit_count
document_conversion_wait_ms
elapsed wall time
time outside local handling (elapsed minus local handler time, including network and AI work)
local processing time
elapsed time since last progress
transport_complete
```

The aggregate progress envelope also carries operational-only transport
metrics: READY/ACTIVE/LEASED counts,
READY/ACTIVE high-water,
first-READY, first-ACTIVE, and first-assignment elapsed time, occupied-slot
admission-block count, and P50/P95/max for `assignment_to_claim`,
`claim_to_analysis`, `analysis_to_terminal`, and
`terminal_to_consumption`. `analysis_to_interface` isolates interface queueing;
`interface_service` covers field conversion and submission up to interface job
completion; `source_decision` separately records the initiating-agent handoff through its terminal.
The existing `semantic_compilation_ms` measures compiler processing. Native creation
records and task events join the same operational timing journal; observed
tool interruption, rejection and recovery records retain available call IDs,
occurrence/receipt times and reasons. They neither measure approval duration
nor change native state, scientific results or correction counts.
ACTIVE/LEASED counts describe acknowledged adapters and occupied slots, not AI
activity. Report native task state only from observed native events. Existing terminal consumption also aggregates
`correction_trigger_count`, `correction_success_count`,
`correction_final_discarded_count`, per-paper `first_error_to_terminal_ms`, and
`semantic_final_discarded_paper_count`; pending feedback is not a terminal count.
`first_error_to_terminal_ms` records each first-error-to-terminal span, including queue and processing time. Preserve the per-paper spans; do not sum parallel spans or label them correction compute time or extra wall time.
Append aggregate snapshots and these metrics to `operational_timing.jsonl`;
accepted-paper persistence reuses terminal timestamps. These fields stay outside
scientific results and validation, with no extra polling, ledger or periodic flush.
Initialization reads this caller's latest actual host task-start event once from
its known session identity; missing metadata remains null. Host task start,
initialization and driver entry are distinct. After the existing final page review,
`_finish_module10_review` records its actual completion and summarizes this journal
into `timing_report.json`, returning paths, final counts, decisions and timings
for one main-agent delivery message, independently of owner completion. Include
processed, access-prevented and discarded
paper counts and known technical losses, separating nonadmitted source rows from
compiled claims. Clearly unrelated measurements create no saved units or individual exclusion
reasons. An Interface correction of an already saved unrelated unit retains its
existing brief reason, outside technical losses. Original input paths and finding/row/page identities stay on rejected units;
subtract published source_references and claim IDs, counting each row once.
Repaired fields are not terminal losses. Keep rejected sources, lost sources and
known compiled claims distinct. An independent uncompiled loss leaves the result
total unknown even when other lost claims are known; unknown impacts are null and
known counts remain explicit lower bounds. These distinguish request completion
from successful paper analysis. scientific_status=passed means the declared
closure criteria passed, not that every paper's scientific interpretation was
verified. The scheduler reports processing counts, losses, unclosed papers,
produced files and actual failure stage, then ends. Paper counts combine source
records from experimental and independent normalization searches; distinguish
those records from distinct inaccessible publications in the delivery summary.
Normal progress uses the
existing compact envelope. A few calls after run_complete are acceptable when
they do not change the result or noticeably delay completion. It reports
request-to-review only with a real host start; full-turn duration remains
unavailable while that turn is still running.

Publish one aggregate Module 10 start event. In a formal uninterrupted run,
publish aggregate state at most once every minute, plus the first failure
or successful completion immediately. Continue unchanged state without a probe,
restart, or extra check. Do not expose prompts, model free text, chain of
thought, complete paper text, source spans, response bodies, numerical evidence, individual hits,
a source catalog dump, request ledgers, or private Modules 0--7 data.
The one-sentence `paper_analysis.summary` is likewise absent from progress events; it is
retained only as `sources[].ai_analysis` in the sealed result and export.

Impose no overall or per-paper-subagent deadline. Use the 180-second
per-HTTPS-request timeout, 900-second per-document `pdftotext -raw` safety timeout
and the six-minute user-reply wait above. The reply wait is not a search or analysis deadline. Treat 600 seconds from a fresh `run_module9` start through
`run_module10` return and 60 seconds of accumulated Module 10 local work as
benchmark targets, not abort conditions. Local work includes envelope handling,
lossless conversion, deterministic schema/page/Decimal validation,
source identity, PDG projection, and finalization; it
excludes network wait. An interrupted run or one with unresolved approval
stalls is not a normal-speed benchmark. Assess actual creation span from host
timestamps separately from reading, interface queueing and submission processing.

Let `seal()` succeed only when no work is queued or in flight, every parent page
is terminal, `semantic_processed_paper_count +
source_access_prevented_paper_count + semantic_publication_discarded_paper_count`
equals `canonical_paper_count`, and
`unclosed_paper_count` is zero,
every available exact PDG listing has completed
its bibliography coverage operation, and each final
`pdg_listing_paper_set <= formal_discovery_paper_set` identity relation holds.
It may materialize the sealed retrieval mapping once but must not reread paper
text, regenerate evidence, deduplicate, map, or validate science again. Remove all superseded discovery,
document, subscription, and compatibility paths.

This is retrieval closure only. Candidate decisions are completed before this paper
census; excluded metadata hits are absent from it. Their batch receipts retain counts
and elapsed time without another review or polling loop. Target-linked public blockers may remain so
unrelated papers finish, but they keep the scientific result non-passed. The integrated pipeline
may perform selection, machine export, TeX, and PDF only when the experimental
authority seals `status.scientific_status=passed`.

<a id="m10-network-host-appendix"></a>
## Host appendix: Codex | Claude Code

`startup["host"]` selects only these primitives; science, schemas, sessions,
adapters, bridge, run events and closure are identical.

On Codex, the Module 10 owner and all interfaces/readers inherit the parent's
context window and automatic-compaction settings. Keep the generated worker
model and reasoning-effort assignments.

| Primitive | Codex | Claude Code |
|---|---|---|
| Worker budget | remaining slots after main, the owner and retained reservations | `available_worker_slots`: the maximum the host allows after main's other agents; recommended and default 18 (5 interfaces + 13 readers), which fits the default concurrent-subagent limit of 20 |
| Pool owner | owner subagent; delegates the uncreated remainder to main | main |
| Create | `spawn_agent(spawn_args)`: `task_name`, `fork_turns`, `model`, `reasoning_effort`, `message` | Agent tool with `spawn_args`: `description`, `subagent_type: general-purpose`, `model`, `effort` (readers), `run_in_background: true`, `prompt` (omit `run_in_background` where the tool has no such parameter) |
| Register | `_register_module10_worker(startup, worker_id=declared worker_id, native_agent_id=returned ID)` | same, with the returned agent ID |
| Native events | owner records observed completed/failed/interrupted/exited/running | main records a background worker's end, failure or stop, and its running event after resume |
| Resume | owner: `followup_task` with the event's message | main: `SendMessage(to=native_agent_id, message)` |
| Worker I/O | boot exec cell loading `module10_worker_sender.js`; text via notify, images via image | Bash (timeout 600000): `node module10_worker_cli.mjs <record> '<json>'` or `@<input file>`; it loops over waits and continuations, writes each reply's texts unescaped to `module10_sessions/<name>/frames/<seq>.md` (≤60000 bytes, ≤1500 lines, no line over 2000 bytes; JSON blocks one field per line, long source lines as numbered continuation rows) and prints only `FRAME`, `IMAGE`, then `BOUNDARY` (`"wait":true` after an empty window) or `TERMINAL`; the worker Reads every frame and image and writes its input files only in `module10_sessions/<name>/inputs/`; one command per record at a time |
| Page images | internal image tools | Read tool on each `IMAGE` path |
| Stop | `_stop_module10_run`, one native snapshot, interrupt active descendants | `_stop_module10_run`, then TaskStop for each still-running worker |
| Release | `owner_released` with `created_count` | same, published by main |
