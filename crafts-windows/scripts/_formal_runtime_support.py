"""Private operational support for one formal SU(3) Module 10 run.

This module owns no scientific rules and exposes no public CLI.  It provides
the standard answer-free HTTPS adapter expected by the sealed Module 10
controller and a small private formal-driver helper.  Semantic work is handled
by native workers through the existing client, adapter and bridge.
"""

from __future__ import annotations

from concurrent.futures import (
    FIRST_COMPLETED,
    Future,
    ThreadPoolExecutor,
    wait,
)
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import math
import json
import pickle
import os
import signal
import shlex


def _posix_text(value) -> str:
    """Windows edition: Git Bash reads C:/... paths; a backslash there is an escape."""
    return str(value).replace("\\", "/")


import shutil
from pathlib import Path
import re
import subprocess
import sys
from threading import BoundedSemaphore, Condition, Event, Lock, RLock, Thread
import tempfile
import time
from typing import Callable, Iterable, Mapping, Sequence
import urllib.parse
from uuid import uuid4

from module10_subagent_bridge import (
    SemanticPublicationOutcome,
    SubagentSpoolBridge,
    SubagentSemanticCancelled,
    _atomic_json,
    _atomic_bytes,
)
from module10_semantic_reader import PAPER_SEMANTIC_CLAIM_SCHEMA
from _module10_events import publish_event, pending_events


_TRANSPORT_FAILURE_POLICIES = frozenset(
    {
        "bounded_crossref_metadata_attempt",
        "bounded_main_body_attempt",
        "single_citation_metadata_attempt",
        "fatal",
    }
)
_MODULE10_PROGRESS_INTERVAL_SECONDS = 60.0


_HOSTS = ("codex", "claude")


def _module10_host(host: str | None = None) -> str:
    """Return the explicit agent host, otherwise the host that launched this process."""
    if host is not None:
        if host not in _HOSTS:
            raise ValueError(f"host must be one of {_HOSTS}, not {host!r}")
        return host
    if os.environ.get("CODEX_THREAD_ID"):
        return "codex"
    if os.environ.get("CLAUDECODE") == "1":
        return "claude"
    raise ValueError("cannot detect the agent host; pass host='codex' or host='claude'")


def _host_task_origin(host: str) -> dict[str, object]:
    """Read a Codex caller's latest real task-start event once, without task content."""
    thread_id = os.environ.get("CODEX_THREAD_ID") if host == "codex" else None
    origin = {"thread_id": thread_id, "turn_id": None, "host_log_path": None,
              "task_started_at_utc": None}
    if not thread_id:
        return origin
    sessions = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))) / "sessions"
    paths = tuple(sessions.glob(f"*/*/*/rollout-*-{thread_id}.jsonl"))
    if len(paths) != 1:
        return origin
    origin["host_log_path"] = str(paths[0])
    with paths[0].open(encoding="utf-8") as stream:
        for line in stream:
            if not line.endswith("\n"):
                break
            if '"task_started"' not in line:
                continue
            record = json.loads(line)
            item = record.get("payload", {})
            if record.get("type") == "event_msg" and item.get("type") == "task_started":
                origin.update(turn_id=item.get("turn_id"), task_started_at_utc=record["timestamp"])
    return origin


_RULE_PATHS = {
    "driver": ("SKILL.md", "references/integrated-pipeline.md", "references/module10-network-routing.md", "references/module10-experimental-observables.md", "references/module11-numerical-theory-binding.md"),
}


def _rule_read_calls(role: str, *, already_read=(), paths=None, host=None) -> str:
    """Generate complete reads before the driver loads its long references.

    role="complete" is SKILL.md with every reference it links, for an explicit
    complete-reading request.
    """
    host = _module10_host(host)
    skill = Path(__file__).resolve().parent.parent
    if paths is None and role == "complete":
        paths = ("SKILL.md", *re.findall(r"references/[\w.-]+\.md", (skill / "SKILL.md").read_text()))
    calls = []
    for relative in dict.fromkeys(_RULE_PATHS[role] if paths is None else paths):
        if relative in already_read:
            continue
        path = skill / relative
        lines = path.read_text().splitlines(keepends=True)
        first, size = 1, 0
        ranges = []
        for number, line in enumerate(lines, 1):
            # One Claude Code Read call returns at most 2000 lines.
            if size and (size + len(line) > 24000 or (host == "claude" and number - first == 2000)):
                ranges.append((first, number - 1))
                first, size = number, 0
            size += len(line)
        if lines:
            ranges.append((first, len(lines)))
        for first, last in ranges:
            if host == "claude":
                calls.append(f"Read {path} offset={first} limit={last - first + 1}")
                continue
            args = {"cmd": f"sed -n '{first},{last}p' {shlex.quote(_posix_text(path))}", "max_output_tokens": 18000}
            calls.append('```javascript\n// @exec: {"max_output_tokens": 20000}\n'
                         'text(await tools.exec_command(' + json.dumps(args) + '));\n```')
    return ("\n" if host == "claude" else "\n\n").join(calls)


def _write_module10_startup(path: Path, payload: Mapping[str, object], *, exclusive=False) -> None:
    """Keep executable declaration order through every startup write."""
    _atomic_bytes(path, (json.dumps(payload, ensure_ascii=False,
        separators=(",", ":")) + "\n").encode("utf-8"), exclusive=exclusive)


_OUTBOX_LOCK = Lock()


def _announce_main_event(output_dir: str | Path, name: str, payload: object) -> None:
    """Print one main-directed entry event and keep its immutable outbox copy."""
    line = json.dumps({name: payload}, ensure_ascii=False)
    outbox = Path(output_dir) / "module10_main_outbox"
    with _OUTBOX_LOCK:
        outbox.mkdir(exist_ok=True)
        sequence = 1 + max((int(p.name.split("-", 1)[0]) for p in outbox.glob("*.json")), default=0)
        _atomic_bytes(outbox / f"{sequence:06d}-{name}.json", (line + "\n").encode("utf-8"), exclusive=True)
        print(line, flush=True)


def _print_module10_main_events(output_dir: str | Path, *, after: int = 0,
                                timeout_seconds: float = 300.0, follow: bool = False) -> int:
    """Print outbox events after a consumed sequence; return the last printed sequence.

    Without follow, return once at least one new event was printed or the
    timeout passed. With follow (a Monitor watch), keep printing until timeout.
    """
    outbox = Path(output_dir) / "module10_main_outbox"
    deadline = time.monotonic() + float(timeout_seconds)
    while True:
        for path in sorted(outbox.glob("*.json")) if outbox.is_dir() else ():
            sequence = int(path.name.split("-", 1)[0])
            if sequence <= after:
                continue
            ((name, payload),) = json.loads(path.read_text(encoding="utf-8")).items()
            print(json.dumps({"sequence": sequence, "event": name, "payload": payload},
                             ensure_ascii=False), flush=True)
            after = sequence
            if not follow:
                deadline = 0.0
        if time.monotonic() >= deadline:
            return after
        time.sleep(0.5)


def _initialize_module10_run(
    spec: Mapping[str, object], *, output_dir: str | Path, as_of_date: str, run_id: str,
    python_executable: str | Path | None = None, node_executable: str | Path | None = None,
    latexmk: str | Path | None = None, poppler_bin: str | Path | None = None,
    scheduler_task_path: str | None = None, host: str | None = None,
    experimental_database_dir: str | Path | None = None, resume: Mapping[str, object] | None = None,
) -> Path:
    """Generate the shared input-only startup and the maintained formal entry.

    ``experimental_database_dir`` names the user's experimental database; a mode
    recorded there takes its Module 10 retrieval from that database. ``resume``
    (``from_run``, ``module``, ``change``) continues a finished run from Module 10 or 11.
    """
    from module10_semantic_reader import worker_action_contract
    from module10_worker_protocol import ROLE_ACTIONS
    from module10_subagent_bridge import _canonical_worker_id

    host = _module10_host(host)
    if host == "codex":
        if None in (python_executable, node_executable, latexmk, poppler_bin, scheduler_task_path):
            raise ValueError("a Codex run passes the bundled python_executable, node_executable, latexmk, "
                             "poppler_bin and its canonical scheduler_task_path")
    else:
        found = {name: shutil.which(name) for name in ("python3", "node", "latexmk", "pdftotext")}
        python_executable = python_executable or sys.executable
        node_executable = node_executable or found["node"]
        latexmk = latexmk or found["latexmk"]
        poppler_bin = poppler_bin or (found["pdftotext"] and Path(found["pdftotext"]).parent)
        scheduler_task_path = scheduler_task_path or "/root"
        missing = [name for name, value in (("python_executable", python_executable), ("node_executable", node_executable),
                   ("latexmk", latexmk), ("poppler_bin", poppler_bin)) if not value]
        if missing:
            raise ValueError("not found on PATH; pass " + ", ".join(missing) + " explicitly")
        if not Path(python_executable).is_absolute() or not os.access(python_executable, os.X_OK):
            raise ValueError("python_executable must be an absolute executable path")
    scheduler = scheduler_task_path if scheduler_task_path == "/root" else _canonical_worker_id(scheduler_task_path)
    # Codex creates the pool through an owner subagent; Claude Code main owns its pool.
    owner_name = f"formal_m10_{uuid4().hex[:12]}" if host == "codex" else None
    owner_path = f"{scheduler}/{owner_name}" if host == "codex" else scheduler
    latexmk_path, poppler_path = Path(latexmk), Path(poppler_bin)
    node_path = Path(node_executable)
    if not node_path.is_absolute() or not node_path.is_file() or not os.access(node_path, os.X_OK):
        raise ValueError("node_executable must be the available absolute bundled Node executable" if host == "codex"
                         else "node_executable must be an absolute executable path")
    if not latexmk_path.is_absolute() or not poppler_path.is_absolute():
        raise ValueError("latexmk and poppler_bin must be absolute paths")
    for executable in (latexmk_path, poppler_path / "pdftotext.exe", poppler_path / "pdftoppm.exe"):
        if not executable.is_absolute():
            raise ValueError("runtime executables must be absolute paths")
        if not executable.is_file() or not os.access(executable, os.X_OK):
            raise RuntimeError(f"configured executable is missing or not executable: {executable}")
    from importlib.util import find_spec
    missing_packages = [name for name in ("numpy", "lxml", "pypdfium2") if find_spec(name) is None]
    if missing_packages:
        raise RuntimeError("the run's Python lacks the required packages: " + ", ".join(missing_packages))
    latexmk, poppler_bin = latexmk_path.resolve(), poppler_path.resolve()
    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    scripts = Path(__file__).resolve().parent
    startup = output / "module10_startup.json"
    origin = _host_task_origin(host)
    from shared_database_location import resolve_experimental_database
    experimental_database_dir = resolve_experimental_database(experimental_database_dir)
    database_mode = None
    if experimental_database_dir is not None:
        # Known from the run input: a mode in the experimental database reads no paper, so it needs no worker pool.
        from module10_database import database_mode_measurement_count, find_database_mode, spec_mode_identity
        found = find_database_mode(experimental_database_dir, spec_mode_identity(spec))
        if found is not None:
            database_mode = {"mode_id": found["mode"]["mode_id"], "file": found["entry"]["file"],
                             "measurement_count": database_mode_measurement_count(found)}
    startup_payload = {
        "spec": dict(spec),
        "host": host,
        "scheduler_task_path": scheduler,
        "owner_task_name": owner_name,
        "owner_task_path": owner_path,
        "task_started_at_utc": origin["task_started_at_utc"],
        "task_host": origin,
        "initialized_at_utc": datetime.now(timezone.utc).isoformat(),
        "runtime": {"output_dir": str(output), "as_of_date": as_of_date,
                    "python_executable": str(python_executable), "node_executable": str(node_path.resolve()),
                    "latexmk": str(latexmk),
                    "poppler_bin": str(poppler_bin), "run_id": run_id,
                    "experimental_database_dir": (None if experimental_database_dir is None
                                                  else str(Path(experimental_database_dir).expanduser().resolve())),
                    "experimental_database_mode": database_mode,
                    "resume": None if resume is None else {"from_run": str(Path(str(resume["from_run"])).resolve()),
                                                           "module": int(resume["module"]),
                                                           "change": list(resume.get("change") or ())}},
        "worker_options": {"python": str(python_executable), "cwd": str(output),
                           "runEventInbox": str(output / "module10_run_events")},
        "worker_actions": {role: worker_action_contract(role) for role in ROLE_ACTIONS},
    }
    _write_module10_startup(startup, startup_payload, exclusive=True)
    _atomic_json(output / "module10_launch.json", {"phase": "startup", "workers": []}, exclusive=True)
    entry = output / "module10_run.py"
    entry.write_text(
        "import sys\n"
        f"sys.path.insert(0, {str(scripts)!r})\n"
        "from _formal_runtime_support import _run_initialized_pipeline\n"
        "if __name__ == '__main__':\n"
        f"    _run_initialized_pipeline({str(startup)!r})\n", encoding="utf-8",
    )
    if database_mode is None:
        guide = (_codex_owner_guide if host == "codex" else _claude_pool_guide)(
            startup=startup, payload=startup_payload, scripts=scripts, entry=entry)
        (output / "module10_owner_startup.md").write_text(guide, encoding="utf-8")
    return startup


def _codex_owner_guide(*, startup: Path, payload: Mapping[str, object], scripts: Path, entry: Path) -> str:
    scheduler, python_executable = payload["scheduler_task_path"], payload["runtime"]["python_executable"]
    return f"""# Module 10 fixed-pool owner

The initiating agent `{scheduler}` owns the running entry, scientific decisions,
page review and delivery. Own only fixed-pool creation and native lifecycle.
Use `{python_executable}` for operational calls, importing helpers from `{scripts}`.
Read this run's prepared dispatch plan:

```python
import json
from pathlib import Path
startup = Path({str(startup)!r})
run = json.loads(startup.read_text())
print(json.dumps([{{"worker_id": w["worker_id"], "spawn_args": w["spawn_args"]}}
    for w in run["workers"]], ensure_ascii=False))
```

The entry's run_events_ready precedes this owner dispatch. Create every generated
worker consecutively with native spawn_agent, using spawn_args unchanged.
Collect the actual returned agent IDs, then use one exec call to loop over them
with _register_module10_worker(startup, worker_id=the declared worker_id (its
canonical task name), native_agent_id=the returned ID). Do not interleave
registration, clock or routine progress calls with creation or wait for paper
completion. The fixed pool has the declared interfaces and readers;
there are no replacements. The single Modules 0--11 entry runs concurrently.

If native spawn_agent is unavailable to you, or a creation call fails, creation is
not a run failure. Register the actually created subset through the same loop, then
call _delegate_module10_pool_creation({str(startup)!r}, reason=the actual obstacle)
once, return the actual created count and end without further run-channel events.
The entry then sends module10_pool_creation_required to the initiating agent, which
creates the remaining declared workers and owns their native lifecycle and release.

While scientific work is open, send observed native and tool events through
_record_module10_run_event(startup, event), using the actual event, worker_id and
occurred_at_utc (null if unavailable). Record tool_interrupted, tool_rejected and
tool_recovered with available call/cell identity; these do not set native state.
The initiating agent forwards module10_worker_resume_required to you: resume
that same worker with native followup_task and the supplied message, then record
its actual running event. Scientific decisions and reader-pool exhaustion go
directly to the initiating agent through its retained entry.

When the initiating agent sends module10_result_ready, finish any remaining
fixed-pool creation and registration, then end run-channel recording with this
single final event, after all earlier event calls have returned, replacing
CREATED_COUNT with the number of workers you actually created:

```python
import sys
sys.path.insert(0, {str(scripts)!r})
from _formal_runtime_support import _record_module10_run_event
_record_module10_run_event({str(startup)!r}, {{
    "event": "owner_released", "worker_id": {payload["owner_task_path"]!r},
    "created_count": CREATED_COUNT, "occurred_at_utc": None}})
```

Return the actual created count and end. Native worker exits need no confirmation
or further run-channel events; adapters consume their existing run_complete.
This owner return is independent of the initiating agent's review and delivery.

On a user stop or entry failure, register the actually created
subset through the same loop, then call
_stop_module10_run({str(startup)!r}, preserve_files=True).
Its ack confirms cancellation was applied and session waits were closed.
The stop event ends owner channel use; late registration remains in the event inbox. Take one native
snapshot of the actually created descendants, skip known terminal workers, and
interrupt the remaining active descendants consecutively without per-worker
queries. End without more run-channel events. The initiating agent consumes the
original entry terminal and summarizes the existing interruption report once.
Retain failed-run files for the user's next test after diagnosis.
"""


def _claude_pool_guide(*, startup: Path, payload: Mapping[str, object], scripts: Path, entry: Path) -> str:
    python = shlex.quote(_posix_text(payload["runtime"]["python_executable"]))
    output = Path(payload["runtime"]["output_dir"])
    log = output / "module10_entry.log"
    watch = python + " -c " + shlex.quote(
        f"import sys; sys.path.insert(0, {json.dumps(str(scripts))}); "
        "from _formal_runtime_support import _print_module10_main_events as p; "
        f"p({json.dumps(str(output))}, after=LAST_SEQUENCE)")
    return f"""# Module 10 fixed pool (Claude Code main)

Main (`{payload["scheduler_task_path"]}`) owns the running entry, scientific decisions,
page review, delivery and this fixed pool: creation, registration, native-event
recording, resume, stop and release. No owner subagent exists. Run operational
calls with `{payload["runtime"]["python_executable"]}` through the Bash tool,
importing helpers from `{scripts}`:

```python
import sys
sys.path.insert(0, {str(scripts)!r})
from _formal_runtime_support import (_record_module10_run_event, _register_module10_worker,
    _record_module10_worker_not_created, _stop_module10_run)
STARTUP = {str(startup)!r}
```

## Entry and events

Start the entry once with the Bash tool and run_in_background=true:

```bash
{python} {shlex.quote(_posix_text(entry))} > {shlex.quote(_posix_text(log))} 2>&1
```

Every main-directed entry event is a JSON line in that log and an immutable file
`{output / "module10_main_outbox"}/<sequence>-<event>.json`. Arm one Monitor
(timeout_ms 1800000, re-armed at each expiry) on the progress and event lines:

```bash
tail -n +1 -F {shlex.quote(_posix_text(log))} | grep -E --line-buffered '^\\[(Module|Report) |^\\{{"(module|run_|report_)|Traceback|Error'
```

Each `[Module ...]` or `[Report ...]` line is live progress: relay it to the user as one line. Each JSON
line is a main event: handle it once, in sequence order, and report it in one line
(event, paper, outcome). Scientific reasoning goes only into the submitted file
(definitions, source_basis), never into chat. After a context loss, catch up with this
Bash call (timeout 600000), replacing LAST_SEQUENCE with the last handled sequence,
and continue after the last event whose effect is recorded (registrations in
module10_launch.json, receipts beside packets):

```bash
{watch}
```

## Creation and registration

At module10_pool_creation_required, create every listed worker in one message: one
Agent call per worker, all in that same message, passing its spawn_args unchanged; drop
run_in_background only when the Agent tool has no such parameter. Then register them
all in one Bash call with each declared worker_id and the agent ID the Agent tool
returned, and handle the next event (the Module 8 packet waits meanwhile):

```python
for worker_id, agent_id in CREATED:  # [(declared worker_id, returned agent ID), ...]
    _register_module10_worker(STARTUP, worker_id=worker_id, native_agent_id=agent_id)
```

A failed spawn is not a run failure; the created subset is reduced throughput.
Record each declared worker that could not be created once with
`_record_module10_worker_not_created(STARTUP, worker_id=DECLARED_ID, reason=THE_ERROR)`,
so transferred papers stop waiting for it. If no interface or no reader could be
created, stop the run as below.

## Native events and resume

While scientific work is open, record each worker's actual native state when its
background task ends, fails or is stopped:
`_record_module10_run_event(STARTUP, {{"event": "completed", "worker_id": DECLARED_ID, "occurred_at_utc": None}})`
(or "failed"/"stopped"). At module10_worker_resume_required, resume that same agent
with SendMessage (to: its native_agent_id; message: the supplied message), then
record its "running" event. Never create a replacement worker.

## Release

At module10_result_ready, after every registration call has returned, publish once:

```python
_record_module10_run_event(STARTUP, {{"event": "owner_released",
    "worker_id": {payload["owner_task_path"]!r}, "created_count": CREATED_COUNT, "occurred_at_utc": None}})
```

CREATED_COUNT is the number of workers actually created and registered. Worker
exits after run_complete need no further events.

## Stop

On a user stop or entry failure (module10_run_terminal), register any created but
unregistered worker, then call `_stop_module10_run(STARTUP, preserve_files=True)`;
its return confirms that cancellation was applied and session waits closed. Then
stop each still-running worker once with TaskStop (its agent ID). Consume the
original entry terminal and summarize the interruption report once. Retain
failed-run files for the user's next test after diagnosis.
"""


def _build_formal_owner_initialization(initialization_path: str | Path) -> dict[str, object]:
    startup = json.loads(Path(initialization_path).read_text())
    guide = Path(initialization_path).resolve().with_name("module10_owner_startup.md")
    database_mode = startup["runtime"].get("experimental_database_mode")
    if startup["runtime"].get("resume"):
        return {"owner": None, "message": "No worker pool and no owner: a resumed run reuses its earlier collection, "
                "so no paper is read. Start the entry and answer main's packets."}
    if database_mode is not None:
        return {"owner": None, "message": f"No worker pool and no owner: the mode is {database_mode['mode_id']} "
                f"in the experimental database ({database_mode['file']}), so no paper is read. Start the entry "
                "and answer main's packets."}
    if startup["host"] == "claude":
        return {"owner": startup["owner_task_path"], "guide": str(guide),
                "message": f"Main owns the fixed pool: read {guide} once and follow it. No owner subagent is created."}
    return {"task_name": startup["owner_task_name"], "fork_turns": "none",
            "message": f"Own the fixed native pool using {guide}. The initiating agent already holds the running entry. Follow the declared dispatch plan and lifecycle."}


def _write_module10_worker_boot(record, role, node_executable, host):
    """Bind the installed host I/O once; dispatch only a role and this boot path."""
    record = Path(record)
    task = ("Acquire an assigned original using the internal-search instructions, judge candidate metadata, or for a delivered complete paper, save source facts and your scientific explanation for the interface."
            if role == "paper" else
            "Interpret the delivered paper evidence or official PDG definition using the current role guide.")
    boot = record.with_suffix(".md")
    images = "- `pages` with `assignment_id` and `source_refs`: request original images together, once per paper.\n" if role == "paper" else ""
    if host == "claude":
        cli = Path(__file__).resolve().with_name("module10_worker_cli.mjs")
        command = " ".join(shlex.quote(_posix_text(part)) for part in (node_executable, cli, record))
        # Each worker writes its inputs only into its own run folder.
        inputs = Path(json.loads(record.read_text())["channel"]) / "inputs"
        inputs.mkdir(parents=True, exist_ok=True)
        boot.write_text(task + "\nUse the delivered original evidence, catalog, role guide and scientific declaration.\n\n"
            "Run every input with the Bash tool in the foreground with timeout 600000. Never run two "
            "commands for this record at the same time. Start with:\n\n```bash\n"
            + command + " '{\"kind\":\"receive\"}'\n```\n\n"
            "The command prints only `FRAME <path>` for each delivered text frame, `IMAGE <path>` for each "
            "requested page image, then one final `BOUNDARY <json>` or `TERMINAL <json>`. Read every FRAME file "
            "completely and in order with the Read tool (continue with offset/limit when Read shows a partial view) "
            "and open every IMAGE file with the Read tool before choosing the next input. The boundary is a compact "
            "control summary; it does not repeat the original pages or imply scientific acceptance.\n\n"
            "For later inputs keep the command and replace only its last argument. Write a scientific input object "
            f"with the Write tool to a new file in your own folder `{inputs}` and pass `@<absolute file path with forward slashes>`; "
            "short control inputs may stay inline:\n\n```bash\n"
            + command + f" @{inputs.as_posix()}/input-001.json\n```\n\n"
            '`{"kind":"submit","assignment_id":"CURRENT_DELIVERED_ID","data":{/* scientific input */}}` is the input file shape.\n\n'
            'Input kinds:\n'
            '- `receive`: start or retrieve the pending reply/current boundary. It does not submit science.\n'
            '- `submit` with `assignment_id` and `data`: submit or correct the current scientific input.\n'
            + images +
            '- `transfer` with `assignment_id` and `reason`: report the concrete obstacle for independent transfer.\n\n'
            'The command drains the complete reply and stops at the next input boundary. A boundary with "wait":true '
            'means no reply arrived within its window; run {"kind":"receive"} again. '
            'An executed:false input was not saved; use the returned boundary to decide the next input.\n\n'
            'If current scientific context was lost, use {"kind":"receive", "assignment_id":"CURRENT_DELIVERED_ID", "restore":true}. '
            'Restore returns only the current assignment; normal paper processing uses the next input directly.\n\n'
            'At run_complete return completion_state and end.\n')
        return (f"Module10 {role} worker. Read {boot} with the Read tool and run its startup command; "
                "continue using its fixed command and the delivered role guide.")
    entry = str(Path(__file__).with_name("module10_worker_tool.mjs"))
    sender = str(Path(__file__).with_name("module10_worker_sender.js"))
    loader = {"cmd": "cat " + shlex.quote(sender), "max_output_tokens": 5000}
    call = 'const worker = load("module10_worker");\nconst boundary = await Function("input", "binding", "tools", "emitText", "emitImage", worker.program)(input, worker, tools, notify, image);\ntext(boundary);'
    boot.write_text(task + "\nUse the delivered original evidence, catalog, role guide and scientific declaration.\n\n"
        "Run this startup block in functions.exec once. It loads the installed sender and receives the first assignment.\n\n```javascript\n"
        '// @exec: {"yield_time_ms": 30000}\n'
        'const source = await tools.exec_command(' + json.dumps(loader) + ');\n'
        'if (source.exit_code !== 0) throw new Error(source.output);\n'
        'store("module10_worker", {program:source.output, node:' + json.dumps(str(node_executable)) + ', entry:' + json.dumps(entry) + ', record:' + json.dumps(str(record)) + '});\n'
        'const input = {kind:"receive"};\n' + call + '\n```\n\n'
        'For later inputs, fill only input and reuse the stored sender:\n\n```javascript\n'
        '// @exec: {"yield_time_ms": 30000}\n'
        'const input = {kind:"submit", assignment_id:"CURRENT_DELIVERED_ID", data:{/* scientific input */}};\n' + call + '\n```\n\n'
        'Input kinds:\n'
        '- `receive`: start or retrieve the pending reply/current boundary. It does not submit science.\n'
        '- `submit` with `assignment_id` and `data`: submit or correct the current scientific input.\n'
        + images +
        '- `transfer` with `assignment_id` and `reason`: report the concrete obstacle for independent transfer.\n\n'
        'The sender drains the complete reply and stops at the next input boundary. If exec yields, resume the same cell with functions.wait using yield_time_ms:30000 until it completes. '
        'An executed:false input was not saved; use the returned boundary to decide the next input.\n\n'
        'If the stored program is missing, rerun the startup block to load the same installed program and retrieve the current boundary. '
        'If current scientific context was lost, use {kind:"receive", assignment_id:"CURRENT_DELIVERED_ID", restore:true} through the same call. '
        'Restore returns only the current assignment; normal paper processing uses the next input directly.\n\n'
        'At run_complete return completion_state and end.\n')
    return f"Module10 {role} worker. Read {boot} and execute its startup block; continue using its fixed sender and the delivered role guide."


def _prepare_module10_workers(initialization_path: str | Path, *, available_worker_slots: int | None = None) -> list[dict[str, object]]:
    """Bind one declared concurrency budget to the fixed model pool and client inputs."""
    from module10_worker_protocol import WORKER_MODELS
    path = Path(initialization_path).resolve()
    startup = json.loads(path.read_text())
    host = startup["host"]
    if startup["runtime"].get("experimental_database_mode") is not None or startup["runtime"].get("resume"):
        # A database-mode or resumed run reads no paper: no readers, no interfaces, no main fallback reader.
        startup["workers"], startup["main_worker"] = [], None
        _write_module10_startup(path, startup)
        launch_path = path.with_name("module10_launch.json")
        launch = json.loads(launch_path.read_text())
        launch.update(available_worker_slots=0, effective_paper_worker_capacity=0, interface_worker_capacity=0,
                      pool=("not_created_resumed_run" if startup["runtime"].get("resume")
                            else "not_created_experimental_database_mode"))
        _atomic_json(launch_path, launch)
        return []
    if available_worker_slots is None and host == "claude":
        # Eighteen workers stay below Claude Code's default concurrent-subagent
        # limit of 20 together with main's other agents.
        available_worker_slots = 18
    if type(available_worker_slots) is not int or available_worker_slots < 4:
        raise PaperWorkerSchedulingBlocker("the formal run needs three interfaces and at least one reader")
    owner = startup["owner_task_path"]
    # One interface encodes what about 2.6 readers produce (5 of 18 by default);
    # three fixed interfaces were a saturated queue behind fifteen readers.
    interfaces = max(3, round(available_worker_slots / 3.6))
    capacity = available_worker_slots - interfaces
    roles = [(f"interface{index:02d}", "interface") for index in range(1, interfaces + 1)]
    roles.extend((f"reader{index:02d}", "paper") for index in range(1, capacity + 1))
    records = path.parent / "module10_workers"
    records.mkdir(exist_ok=True)
    workers = []
    for name, role in roles:
        model, effort = WORKER_MODELS[host][role]["model"], WORKER_MODELS[host][role]["reasoning_effort"]
        record = records / f"{name}.json"
        worker_id = f"{owner}/{name}"
        _atomic_json(record, {"initialization": str(path), "role": role, "worker_id": worker_id,
            "channel": str(path.parent / "module10_sessions" / name),
            "adapter": str(Path(__file__).with_name(f"module10_{role}_worker_tool.py"))}, exclusive=True)
        message = _write_module10_worker_boot(record, role, startup["runtime"]["node_executable"], host)
        spawn_args = ({"task_name": name, "fork_turns": "none", "model": model,
                       "reasoning_effort": effort, "message": message} if host == "codex" else
                      {"description": f"Module10 {name}", "subagent_type": "general-purpose",
                       "model": model, **({"effort": effort} if effort else {}),
                       "run_in_background": True, "prompt": message})
        workers.append({"role": role, "worker_id": worker_id, "model": model,
            "reasoning_effort": effort, "record_path": str(record), "spawn_args": spawn_args})
    main_record = records / "main.json"
    _atomic_json(main_record, {"initialization":str(path), "role":"paper",
        "worker_id":startup["scheduler_task_path"], "channel":str(path.parent / "module10_sessions" / "main"),
        "adapter":str(Path(__file__).with_name("module10_paper_worker_tool.py"))}, exclusive=True)
    startup["main_worker"] = {"worker_id":startup["scheduler_task_path"], "record_path":str(main_record),
        "message":_write_module10_worker_boot(main_record, "paper", startup["runtime"]["node_executable"], host)}
    startup["workers"] = workers
    _write_module10_startup(path, startup)
    launch_path = path.with_name("module10_launch.json")
    launch = json.loads(launch_path.read_text())
    launch.update(available_worker_slots=available_worker_slots, effective_paper_worker_capacity=capacity, interface_worker_capacity=interfaces)
    _atomic_json(launch_path, launch)
    return [{"worker_id": row["worker_id"], "spawn_args": row["spawn_args"]} for row in workers]


def _worker_message(startup: Mapping[str, object], definition: Mapping[str, object]) -> str:
    """The generated boot instruction used for creation and for resume."""
    return definition["spawn_args"]["message" if startup["host"] == "codex" else "prompt"]


def _run_initialized_pipeline(initialization_path: str | Path) -> dict[str, object]:
    """Own startup events, the fixed worker pool and the unchanged pipeline."""
    from integrated_pipeline import run_integrated_pipeline

    path = Path(initialization_path).resolve()
    startup = json.loads(path.read_text())
    runtime = startup["runtime"]
    if startup["host"] == "codex" and Path(runtime["python_executable"]).resolve() != Path(sys.executable).resolve():
        raise RuntimeError("formal run is not using the configured bundled Python")
    output = Path(runtime["output_dir"])
    os.chdir(output)
    with _Module10RunEvents(path) as events:
        workers = startup["workers"]
        bridge = SubagentSpoolBridge(
            output / "module10_spool",
            maximum_paper_worker_capacity=events.launch["effective_paper_worker_capacity"],
            reserved_worker_ids=tuple(row["worker_id"] for row in workers if row["role"] == "paper"),
            interface_worker_ids=tuple(row["worker_id"] for row in workers if row["role"] == "interface"),
            initialization_path=path, host=startup["host"],
            run_id=runtime["run_id"], orchestration_agent_id=startup["scheduler_task_path"],
            page_renderer_executable=Path(runtime["poppler_bin"]) / "pdftoppm.exe",
        )
        with SystemHttpsTransport(semantic_bridge=bridge) as transport:
            events.attach(transport)
            result = run_integrated_pipeline(
                startup["spec"], output_dir=output, as_of_date=runtime["as_of_date"],
                latexmk=runtime["latexmk"], poppler_bin=runtime["poppler_bin"],
                transport=transport, max_workers="all", memory_fraction=0.75,
                experimental_database_dir=runtime.get("experimental_database_dir"),
                resume=runtime.get("resume"),
            )
        events.publish_result(result)
        return result


def _finish_module10_review(output_dir: str | Path) -> dict[str, object]:
    """Record the actual final page-review completion and summarize existing events."""
    output = Path(output_dir)
    completed = datetime.now(timezone.utc).isoformat()
    _atomic_json(output / "final_page_review.json", {"review_completed_at_utc": completed})
    startup = json.loads((output / "module10_startup.json").read_text())
    launch = json.loads((output / "module10_launch.json").read_text())
    events = [json.loads(line) for line in (output / "operational_timing.jsonl").read_text().splitlines()]
    modules = [{"module": row["module"], "status": row["status"], "seconds": row["elapsed_seconds"]}
               for row in events if row["phase"] == "module"]
    driver = next((row for row in reversed(events) if row["phase"] == "driver"
                   and row["status"] in {"completed", "failed", "cancelled"}), None)
    aggregate = next((row.get("metrics", {}) for row in reversed(events)
                      if row["phase"] == "module10_aggregate"), {})
    pool_opened = launch.get("pool_registration_opened_at_utc")
    pool_registered = launch.get("pool_registered_at_utc")
    origin = startup["task_started_at_utc"]
    report = {
        "run_id": startup["runtime"]["run_id"], "host_task": startup["task_host"],
        "initialized_at_utc": startup["initialized_at_utc"], "review_completed_at_utc": completed,
        "request_to_review_seconds": None if origin is None else
            (datetime.fromisoformat(completed) - datetime.fromisoformat(origin)).total_seconds(),
        "turn_complete_seconds": None,
        "pipeline_status": None if driver is None else driver["status"],
        "pipeline_wall_seconds": None if driver is None else driver["elapsed_seconds"],
        "pool_registration_opened_at_utc": pool_opened,
        "pool_registered_at_utc": pool_registered,
        "pool_startup_wall_seconds": None if pool_opened is None or pool_registered is None else
            (datetime.fromisoformat(pool_registered) - datetime.fromisoformat(pool_opened)).total_seconds(),
        "modules": modules, "module10_metrics": aggregate,
        "timing_source": str(output / "operational_timing.jsonl"),
    }
    destination = output / "timing_report.json"
    _atomic_json(destination, report)
    diagnostics_path, source = output / "module10/result_diagnostics.json", startup
    while not diagnostics_path.is_file() and source["runtime"].get("resume"):
        # A run resumed at Module 11 keeps Module 10 in the run where it ran.
        prior = Path(source["runtime"]["resume"]["from_run"])
        diagnostics_path = prior / "module10/result_diagnostics.json"
        source = json.loads((prior / "module10_startup.json").read_text())
    diagnostics = json.loads(diagnostics_path.read_text())
    return {
        "artifacts": {name: str(path) for name, path in {
            "report_tex": output / "report/run_report.tex", "report_pdf": output / "report/run_report.pdf",
            "module11_observable_map": output / "module11/module11_observable_map.json",
            "module11_amplitude_tables": output / "module11/module11_amplitude_tables.json",
            "module11_option_comparison": output / "module11/module11_option_comparison.json",
            "module12_fit": output / "module12/module12_fit.json",
            "report_log": output / "report/run_report.log", "timing": destination,
            "diagnostics": diagnostics_path}.items() if path.is_file()},
        "pipeline_status": report["pipeline_status"],
        "module11_mapping_status": launch.get("module11_mapping_status"),
        "failed_module": next((row["module"] for row in reversed(modules) if row["status"] == "failed"), None),
        "scientific_status_meaning": "Declared closure criteria; not a verification of every paper's scientific interpretation.",
        **diagnostics["result_summary"],
        "source_decision_count": sum(len(paper["decisions"]) for paper in diagnostics["source_result_decisions"]),
        "technical_losses": diagnostics["technical_loss_summary"],
        "modules": modules, "pipeline_wall_seconds": report["pipeline_wall_seconds"],
        "request_to_review_seconds": report["request_to_review_seconds"],
        "review_completed_at_utc": completed,
    }


class _RunSessions:
    """The formal process owns the session engine; native portals never spawn adapters."""
    def __init__(self, initialization_path, on_exit):
        startup = json.loads(initialization_path.read_text())
        self.root = initialization_path.parent / "module10_sessions"
        self.root.mkdir(exist_ok=True)
        self.closing = False
        self.errors = (self.root / "engine.stderr").open("w")
        self.process = subprocess.Popen([startup["runtime"]["node_executable"],
            str(Path(__file__).with_name("module10_session_engine.mjs")), str(initialization_path)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.errors, text=True)
        ready = self.process.stdout.readline()
        if not ready or "session_engine_ready" not in json.loads(ready):
            self.process.wait()
            self.errors.close()
            raise RuntimeError("session engine failed to start; see module10_sessions/engine.stderr")
        def observe():
            code = self.process.wait()
            if not self.closing:
                on_exit(code)
        self.observer = Thread(target=observe, name="module10-session-lifecycle", daemon=True)
        self.observer.start()

    def request_close(self, state):
        if not self.closing:
            self.closing = True
            _atomic_json(self.root / "stop.json", {"completion_state":state})

    def close(self, state):
        self.request_close(state)
        self.process.wait()
        self.observer.join()
        self.process.stdin.close()
        self.process.stdout.close()
        self.errors.close()


class _Module10RunEvents:
    """One run-event receiver; native creation and interruption belong to the pool owner."""

    def __init__(self, initialization_path: Path):
        self.initialization_path = initialization_path
        self.startup = json.loads(initialization_path.read_text())
        self.path = Path(self.startup["worker_options"]["runEventInbox"])
        self.launch_path = initialization_path.with_name("module10_launch.json")
        self.launch = json.loads(self.launch_path.read_text())
        self.owner = self.startup["owner_task_path"]
        self.output_dir = Path(self.startup["runtime"]["output_dir"])
        self.transport = None
        self.condition = Condition(RLock())
        self.stop = Event()
        self.preserve_files = False
        self.events = []
        self.owner_channel_closed = False
        self.receiver_failure = None
        self.sessions = None
        self.positions = {}

    def _save(self):
        _atomic_json(self.launch_path, self.launch)
        self.condition.notify_all()

    def _announce(self, name, payload):
        _announce_main_event(self.output_dir, name, payload)

    def _pool_owner(self):
        """The agent that currently performs native pool operations."""
        return self.launch.get("pool_owner", self.owner)

    def _request_pool_creation(self, reason):
        """Hand every declared but unregistered worker to main for native creation."""
        registered = {row["worker_id"] for row in self.launch["workers"]}
        self._announce("module10_pool_creation_required", {
            "recipient": self.startup["scheduler_task_path"], "host": self.startup["host"],
            "reason": reason, "registered_count": len(registered),
            "guide": str(self.initialization_path.with_name("module10_owner_startup.md")),
            "register": "_formal_runtime_support._register_module10_worker",
            "workers": [{"worker_id": row["worker_id"], "role": row["role"], "spawn_args": row["spawn_args"]}
                        for row in self.startup["workers"] if row["worker_id"] not in registered]})

    def _accept(self, event):
        event = {**event, "received_at_utc": datetime.now(timezone.utc).isoformat()}
        kind = event["event"]
        if kind == "component_failed":
            self._component_failed(event["component"], RuntimeError(event["error_message"]))
            return
        if kind == "module8_main_input":
            self.transport._receive_module8_input(event)
            return
        if kind == "module11_main_input":
            self.transport._receive_module11_input(event)
            return
        if kind == "original_document_submitted":
            self.transport._receive_acquired_document(event)
            return
        if kind == "source_choices_submitted":
            self._accept_source_choices(event)
            return
        self.events.append(event)
        if kind == "owner_released":
            if event["worker_id"] != self.owner or len(self.launch["workers"]) != event.get("created_count"):
                raise ValueError("owner release requires every actually created worker to be registered")
            self.owner_channel_closed = True
            self._save()
            return
        if kind == "not_created":
            # A declared worker that could not be created is reduced capacity, not a failure.
            self.launch.setdefault("not_created", []).append(event["worker_id"])
            if self.transport is not None:
                self.transport.record_run_event(event)
                self.transport.retire_uncreated_worker(event["worker_id"])
            self._save()
            return
        if kind == "pool_creation_delegated":
            if event["worker_id"] != self.owner:
                raise ValueError("only the pool owner delegates native creation")
            if self.transport is not None:
                self.transport.record_run_event(event)
            if self.launch["phase"] in {"startup", "running"}:
                # Creation trouble is not cancellation: main creates the remainder.
                self.launch["pool_owner"] = self.startup["scheduler_task_path"]
                self._request_pool_creation(event.get("reason"))
            self._save()
            return
        if kind == "created":
            definition = next(row for row in self.startup["workers"] if row["worker_id"] == event["worker_id"])
            if any(row["worker_id"] == event["worker_id"] for row in self.launch["workers"]):
                raise ValueError("native worker creation was already registered")
            self.launch["workers"].append({**{key: definition[key] for key in
                ("role", "worker_id", "model", "reasoning_effort")},
                **{key: value for key, value in event.items() if key != "event"}})
            if len(self.launch["workers"]) == self.launch["available_worker_slots"]:
                self.launch["pool_registered_at_utc"] = event["received_at_utc"]
            if self.transport is not None:
                self.transport.record_run_event(event)
            self._save()
            return
        if self.launch["phase"] in {"result_ready", "failed", "cancelled"}:
            if self.transport is not None:
                self.transport.record_run_event(event)
            if kind == "stopped" and event["worker_id"] == self.owner:
                self.owner_channel_closed = True
                self.preserve_files = True
            self._save()
            return
        if kind == "source_decision_required":
            if self.transport is not None:
                self.transport.record_run_event(event)
            self._announce("module10_source_decision", {
                "packet_path": event["packet_path"],
                "recipient": self.startup["scheduler_task_path"],
            })
            return
        if kind == "paper_fallback_required":
            if self.transport is not None:self.transport.record_run_event(event)
            self._announce("module10_paper_fallback", {**event,"recipient":self.startup["scheduler_task_path"],
                "message":self.startup["main_worker"]["message"]})
            return
        if kind in {"completed","failed","interrupted","stopped","exited","running","adapter_failed"} and any(
                worker["worker_id"] == event["worker_id"] for worker in self.startup["workers"]):
            recovery = self.transport.handle_run_event(event) if self.transport is not None else False
            if recovery:
                definition = next(row for row in self.startup["workers"] if row["worker_id"] == event["worker_id"])
                if recovery == "restart_adapter":
                    _atomic_json(Path(definition["record_path"]).parent.parent / "module10_sessions" /
                                 Path(definition["record_path"]).stem / "adapter-restart.json", {"event":kind})
                native = next((row.get("native_agent_id") for row in self.launch["workers"]
                               if row["worker_id"] == event["worker_id"]), None)
                self._announce("module10_worker_resume_required", {
                    "worker_id":event["worker_id"],"reason":kind,"recipient":self._pool_owner(),
                    "native_agent_id":native,"message":_worker_message(self.startup, definition)})
            self._save()
            return
        if kind not in {"failed", "interrupted", "stopped", "exited"}:
            if self.transport is not None:
                self.transport.handle_run_event(event)
            return
        if kind == "stopped" and event["worker_id"] == self.owner:
            self.owner_channel_closed = True
        self._cancel(event)

    def _cancel(self, event):
        """Freeze science and wake the run; main confirms actual engine closure."""
        if self.launch["phase"] in {"failed", "cancelled"}:
            self._save()
            return
        self.preserve_files = True
        self.launch.update(phase="cancelled" if event["event"] == "stopped" else "failed", terminal=event)
        if self.transport is not None:
            self.transport.record_run_event(event)
            self.transport._run_failure = event.get("error_message") or str(event)
            self.transport.abort(preserve_files=True)
        else:
            from module10_subagent_bridge import _complete_module10_workers
            _complete_module10_workers(self.startup["workers"], self.startup["runtime"]["run_id"],
                "cancelled", preserve_files=True)
        if self.sessions is not None:
            self.sessions.request_close("cancelled")
        self._save()
        self._announce("module10_run_terminal", event)

    def _component_failed(self, component, error):
        event = {"event":"component_failed", "component":component,
            "occurred_at_utc":datetime.now(timezone.utc).isoformat(),
            "error_message":f"{type(error).__name__}: {error}"}
        if component == "event_receiver":
            self.receiver_failure = event
            self.launch["receiver_failure"] = event
        self.events.append(event)
        if self.launch["phase"] == "result_ready":
            # A finished scientific result cannot be revoked by cleanup failure.
            self.preserve_files = True
            if self.transport is not None:self.transport.record_run_event(event)
            self._save()
        else:
            self._cancel(event)

    def _accept_source_choices(self, event):
        from module10_subagent_bridge import (
            _lease_context, _paired_path, _HANDOFF_ASSIGNMENT_SUFFIX, _REQUEST_SUFFIX,
            _AMBIGUITY_SUFFIX, _assignment_lock, _require_open_assignment,
            PaperTransferred, SubagentSemanticCancelled,
        )
        phase = self.launch["phase"]
        if phase not in {"startup", "running"}:
            _atomic_json(Path(event["ack_path"]), {"status":phase})
            return
        submission = json.loads(Path(event["submission_path"]).read_text())
        packet = json.loads(Path(event["packet_path"]).read_text())
        if packet["run_id"] != self.startup["runtime"]["run_id"]:
            status = "wrong_run"
        else:
            packet_path = Path(event["packet_path"])
            request_path = packet_path.with_name(packet_path.name.removesuffix(_AMBIGUITY_SUFFIX) + _REQUEST_SUFFIX)
            # A source decision follows the reader's handoff: the paper's own record is its authority.
            assignment_path = _paired_path(request_path, _HANDOFF_ASSIGNMENT_SUFFIX)
            with _assignment_lock(assignment_path):
                packet = json.loads(packet_path.read_text())
                try:
                    _require_open_assignment(assignment_path, request_path, packet)
                except (PaperTransferred, SubagentSemanticCancelled, FileExistsError):
                    status = "closed_or_changed"
                else:
                    if packet["attempt"] != submission["attempt"]:
                        status = "closed_or_changed"
                    else:
                        _atomic_json(Path(packet["choices_path"]), {**_lease_context(packet), "choices":submission["choices"]}, exclusive=True)
                        status = "accepted"
        _atomic_json(Path(event["ack_path"]), {"status":status})

    def __enter__(self):
        self.path.mkdir()
        with self.condition:
            self.launch["pool_registration_opened_at_utc"] = datetime.now(timezone.utc).isoformat()
            self._save()
        self.previous_sigterm = signal.getsignal(signal.SIGTERM)
        def terminate(_signum, _frame):
            raise SubagentSemanticCancelled("formal runtime received SIGTERM")
        signal.signal(signal.SIGTERM, terminate)
        def engine_exited(code):
            with self.condition:
                self._component_failed("session_engine", RuntimeError(f"unexpected exit ({code})"))
        self.sessions = _RunSessions(self.initialization_path, engine_exited)
        def receive():
            try:
                while not self.stop.is_set():
                    for sender, sequence, event in pending_events(self.path, self.positions):
                        with self.condition:
                            self._accept(event)
                            self.positions[sender] = sequence
                    self.stop.wait(0.05)
            except Exception as error:
                with self.condition:
                    self._component_failed("event_receiver", error)
        self.thread = Thread(target=receive, name="module10-run-events", daemon=True)
        self.thread.start()
        self._announce("run_events_ready", str(self.path))
        if not self.startup["workers"]:
            # Database mode: no pool, so no owner channel to wait for.
            with self.condition:
                self.owner_channel_closed = True
                self._save()
        elif self.startup["host"] == "claude":
            with self.condition:
                self._request_pool_creation("main_owns_pool")
        return self

    def publish_result(self, result):
        """Deliver pipeline artifacts before waiting for the owner's last event."""
        with self.condition:
            if self.launch["phase"] in {"failed", "cancelled"}:
                raise SubagentSemanticCancelled(str(self.launch["terminal"]))
            self.launch["phase"] = "result_ready"
            self.launch["module11_mapping_status"] = result.get("module11_mapping_status")
            self._save()
            ready = {"status": result["status"],
                "output_dir": self.startup["runtime"]["output_dir"],
                "report_paths": result["report_paths"],
                "machine_bundle": result["module10_machine_bundle"],
                "module11_mapping_status": result.get("module11_mapping_status")}
            if result["status"] == "needs_user_query_selection":
                ready["query_selection"] = result["module10_result"]
            self._announce("module10_result_ready", ready)

    def attach(self, transport):
        with self.condition:
            self.transport = transport
            if self.launch["phase"] in {"failed", "cancelled"}:
                transport._run_failure = str(self.launch["terminal"])
                transport.abort(preserve_files=True)
                transport.raise_if_aborted()
            transport.record_run_event({"event":"task_origin", "task_started_at_utc":self.startup["task_started_at_utc"]})
            for event in self.events:
                if event["event"] in {"created", "source_decision_required", "pool_creation_delegated", "not_created"}:
                    transport.record_run_event(event)
                    if event["event"] == "not_created":
                        transport.retire_uncreated_worker(event["worker_id"])
                else:
                    transport.handle_run_event(event)
            self.launch["phase"] = "running"
            self._save()

    def __exit__(self, exc_type, error, _traceback):
        signal.signal(signal.SIGTERM, self.previous_sigterm)
        with self.condition:
            if error is not None and self.launch["phase"] not in {"failed", "cancelled"}:
                self._accept({"event":"stopped" if isinstance(error, (KeyboardInterrupt, SystemExit, SubagentSemanticCancelled)) else "failed",
                    "worker_id":self.startup["scheduler_task_path"], "occurred_at_utc":datetime.now(timezone.utc).isoformat(),
                    "error_message":f"{type(error).__name__}: {error}"})
        state = "cancelled" if self.launch["phase"] in {"failed", "cancelled"} else "completed"
        # Cancelled sessions must finish before an owner can receive policy ACK.
        # Successful delivery remains earlier than either native or owner exit.
        if state == "cancelled":
            self.sessions.close(state)
            with self.condition:
                self.launch["cancellation_applied_at_utc"] = datetime.now(timezone.utc).isoformat()
                self._save()
        with self.condition:
            self.condition.wait_for(lambda: self.owner_channel_closed or self.receiver_failure is not None)
        if state == "completed":
            self.sessions.close(state)
        self.stop.set()
        self.thread.join()
        with self.condition:
            if state == "completed":
                self.launch.update(phase="completed", terminal=None,
                    completion_applied_at_utc=datetime.now(timezone.utc).isoformat())
                self._save()
        if not self.preserve_files:
            shutil.rmtree(self.path)
            from module10_interface_worker_tool import _interface_paths
            shutil.rmtree(_interface_paths(self.startup["runtime"]["run_id"]), ignore_errors=True)


def _record_module10_run_event(initialization_path: str | Path, event: Mapping[str, object], *, sender="owner") -> None:
    """Publish once; each sender's call order survives across host processes."""
    startup = json.loads(Path(initialization_path).read_text())
    publish_event(startup["worker_options"]["runEventInbox"], sender, dict(event))


def _register_module10_worker(initialization_path: str | Path, *, worker_id: str,
    native_agent_id: str) -> None:
    """Register one actual native identity under its declared worker_id; the receiver owns registration time."""
    startup = json.loads(Path(initialization_path).read_text())
    if worker_id not in {row["worker_id"] for row in startup["workers"]}:
        raise ValueError(f"{worker_id!r} is not a declared worker_id; register the dispatch plan's "
                         "worker_id with the native agent ID, not a native task name")
    _record_module10_run_event(initialization_path, {"event":"created", "worker_id":worker_id,
        "native_agent_id":native_agent_id, "occurred_at_utc":None})


def _record_module10_worker_not_created(initialization_path: str | Path, *, worker_id: str, reason: str) -> None:
    """Record a declared worker whose native creation failed; the run continues with the created pool."""
    startup = json.loads(Path(initialization_path).read_text())
    if worker_id not in {row["worker_id"] for row in startup["workers"]}:
        raise ValueError(f"{worker_id!r} is not a declared worker_id")
    _record_module10_run_event(initialization_path, {"event":"not_created", "worker_id":worker_id,
        "error_message":str(reason), "occurred_at_utc":datetime.now(timezone.utc).isoformat()})


def _delegate_module10_pool_creation(initialization_path: str | Path, *, reason: str) -> None:
    """The Codex owner hands uncreated workers to main; creation trouble never cancels the run."""
    startup = json.loads(Path(initialization_path).read_text())
    _record_module10_run_event(initialization_path, {"event":"pool_creation_delegated",
        "worker_id":startup["owner_task_path"], "reason":str(reason),
        "occurred_at_utc":datetime.now(timezone.utc).isoformat()})


def _submit_module10_source_choices(packet_path: str | Path, *, choices) -> dict:
    """Have the existing run owner accept choices against its current lifecycle."""
    packet_path = Path(packet_path).resolve()
    packet = json.loads(packet_path.read_text())
    startup = Path(packet["initialization_path"])
    launch_path = startup.with_name("module10_launch.json")
    phase = json.loads(launch_path.read_text())["phase"]
    if phase not in {"startup", "running"}:
        return {"status":phase}
    stem = packet_path.with_name(f"source-submit-{uuid4().hex}")
    submission, ack = stem.with_suffix(".json"), stem.with_suffix(".ack.json")
    _atomic_json(submission, {"attempt":packet["attempt"], "choices":choices}, exclusive=True)
    try:
        try:
            _record_module10_run_event(startup, {"event":"source_choices_submitted",
                "packet_path":str(packet_path), "submission_path":str(submission), "ack_path":str(ack)}, sender="main")
        except OSError:
            phase = json.loads(launch_path.read_text())["phase"]
            if phase not in {"startup", "running"}:
                return {"status":phase}
            raise
        while not ack.exists():
            phase = json.loads(launch_path.read_text())["phase"]
            if phase not in {"startup", "running"}:
                return {"status":phase}
            time.sleep(0.05)
        return json.loads(ack.read_text())
    finally:
        submission.unlink(missing_ok=True)
        ack.unlink(missing_ok=True)


def _submit_module10_document(packet_path: str | Path, *, status="acquired", document_path=None,
                        format=None, body_xpath=None, locator=None, reason=None, searches=None) -> dict:
    """Continue the same original request, including its user-help lifecycle."""
    from module10_documentary import _normalized_transport_url
    packet_path = Path(packet_path).resolve()
    packet = json.loads(packet_path.read_text())
    phase = json.loads(Path(packet["initialization_path"]).with_name("module10_launch.json").read_text())["phase"]
    if phase not in {"startup", "running"}:
        return {"status": phase}
    if status not in {"acquired", "fetch", "user_help_required", "user_waiting", "user_replied", "user_skipped"}:
        raise ValueError("unknown original acquisition outcome")
    if status == "user_help_required":
        from module10_worker_protocol import ACQUISITION_SEARCHES_SCHEMA
        from module10_semantic_reader import _validate_schema_node
        _validate_schema_node(searches, ACQUISITION_SEARCHES_SCHEMA, "/searches")
    if status == "user_waiting" and packet["status"] != "user_help_required":
        raise ValueError("start the reply wait only after the full-text help request")
    if status in {"acquired", "fetch"}:
        if (status == "acquired" and not document_path) or format not in {"pdf", "html", "xml"} or not _normalized_transport_url(locator):
            raise ValueError("supply the saved original, format and actual HTTP(S) locator")
        if document_path:
            document_path = str(Path(document_path).resolve())
    elif status in {"user_help_required", "user_skipped"} and not reason:
        raise ValueError("a help or skip outcome needs its actual reason")
    _record_module10_run_event(packet["initialization_path"], {
        "event": "original_document_submitted", "packet_path": str(packet_path),
        "submission": {"status": status, "document_path": document_path, "format": format, "body_xpath": body_xpath,
            "locator": locator, "reason": reason, "searches": searches,
            "occurred_at_utc": datetime.now(timezone.utc).isoformat(), "submitted_monotonic": time.monotonic()}}, sender="main")
    return {"status": "submitted", "packet_path": str(packet_path)}


def _submit_module8_observables(packet_path: str | Path, *, definitions=None, documents=()) -> dict:
    """Submit current-run main interpretation or register already acquired original PDFs."""
    packet_path = Path(packet_path).resolve()
    packet = json.loads(packet_path.read_text())
    if (definitions is None) == (not documents):
        raise ValueError("supply either definitions or original documents")
    submission = packet_path.with_name(f"module8-submit-{uuid4().hex}.json")
    _atomic_json(submission, {"definitions": definitions} if definitions is not None else
                 {"documents": list(documents)}, exclusive=True)
    _record_module10_run_event(packet["initialization_path"], {
        "event": "module8_main_input", "packet_path": str(packet_path),
        "submission_path": str(submission)}, sender="main")
    return {"status": "submitted", "packet_path": str(packet_path)}


def _submit_module11(packet_path: str | Path, *, value: Mapping[str, object]) -> dict:
    """Submit main's answer to one Module 11 packet (review values, user choices or selections)."""
    packet_path = Path(packet_path).resolve()
    packet = json.loads(packet_path.read_text())
    submission = packet_path.with_name(f"module11-submit-{uuid4().hex}.json")
    _atomic_json(submission, {"value": dict(value)}, exclusive=True)
    _record_module10_run_event(packet["initialization_path"], {
        "event": "module11_main_input", "packet_path": str(packet_path),
        "submission_path": str(submission)}, sender="main")
    return {"status": "submitted", "packet_path": str(packet_path)}


def _stop_module10_run(initialization_path: str | Path, *, preserve_files: bool) -> None:
    """Acknowledge policy application before the owner interrupts native workers."""
    path = Path(initialization_path)
    startup = json.loads(path.read_text())
    event = {"event":"stopped", "worker_id":startup["owner_task_path"],
             "occurred_at_utc":datetime.now(timezone.utc).isoformat(), "preserve_files":preserve_files}
    _record_module10_run_event(path, event)
    while True:
        launch = json.loads(path.with_name("module10_launch.json").read_text())
        if launch.get("cancellation_applied_at_utc") or launch.get("completion_applied_at_utc"):
            return
        time.sleep(0.05)



class PaperWorkerSchedulingBlocker(ValueError):
    """The host paper-worker pool is not ready for a formal driver start."""

    blocker_type = "paper_worker_scheduling_blocker"


class SystemHttpsTransportError(RuntimeError):
    """A native system-network request failed before an HTTP response."""


_SYSTEM_HTTP_STATUS_LINE = re.compile(
    r"^HTTP/\S+\s+([1-5][0-9]{2})(?:\s|$)"
)
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


def _backend_flags(executable: Path) -> tuple[str, ...]:
    """curl alone writes proxy CONNECT replies and a progress meter; neither is the origin's answer."""
    return ("--silent", "--show-error", "--suppress-connect-headers") if executable.stem == "curl" else ()


def _read_system_header_blocks(
    path: Path,
) -> tuple[tuple[int, dict[str, str]], ...]:
    """Read every ordered HTTP header block from one system-network task."""

    try:
        lines = path.read_text(encoding="iso-8859-1").splitlines()
    except OSError as error:
        raise SystemHttpsTransportError(
            f"system HTTPS backend returned no response headers: {error}"
        ) from error
    blocks: list[tuple[int, dict[str, str]]] = []
    index = 0
    while index < len(lines):
        match = _SYSTEM_HTTP_STATUS_LINE.match(lines[index])
        if match is None:
            index += 1
            continue
        status = int(match.group(1))
        index += 1
        headers: dict[str, str] = {}
        current_name: str | None = None
        while index < len(lines):
            line = lines[index]
            if _SYSTEM_HTTP_STATUS_LINE.match(line) is not None:
                break
            index += 1
            if not line:
                break
            if line[:1] in {" ", "\t"} and current_name is not None:
                headers[current_name] += " " + line.strip()
                continue
            name, separator, value = line.partition(":")
            if not separator:
                continue
            current_name = name.strip().casefold()
            headers[current_name] = value.strip()
        blocks.append((status, headers))
    if not blocks:
        raise SystemHttpsTransportError(
            "system HTTPS backend returned no HTTP status"
        )
    return tuple(blocks)


def _redirect_chain_from_header_blocks(
    requested_url: str,
    header_blocks: Sequence[tuple[int, Mapping[str, str]]],
) -> tuple[tuple[dict[str, object], ...], str]:
    """Resolve one ordered HTTP(S) redirect chain without rejecting downgrades."""

    current_url = requested_url
    redirect_count = 0
    chain: list[dict[str, object]] = []
    for response_status, headers in header_blocks:
        raw_location = (
            headers.get("location")
            if response_status in _REDIRECT_STATUSES
            else None
        )
        next_url: str | None = None
        if raw_location:
            if redirect_count >= 20:
                raise SystemHttpsTransportError(
                    "system HTTPS backend exceeded 20 redirects"
                )
            resolved = urllib.parse.urljoin(current_url, raw_location)
            next_parts = urllib.parse.urlsplit(resolved)
            if (
                next_parts.scheme.casefold() not in {"http", "https"}
                or not next_parts.hostname
            ):
                raise SystemHttpsTransportError(
                    "system HTTPS backend received a non-HTTP(S) redirect"
                )
            next_url = resolved
            redirect_count += 1
        chain.append(
            {
                "response_url": current_url,
                "status": response_status,
                "location": raw_location,
                "next_url": next_url,
            }
        )
        if next_url is not None:
            current_url = next_url
    return tuple(chain), current_url


def _retry_after_seconds(value: str | None) -> float | None:
    """Mechanically normalize an HTTP Retry-After value for bounded work."""

    raw = str(value or "").strip()
    if not raw:
        return None
    if raw.isdigit():
        return min(float(raw), 30.0)
    try:
        parsed = parsedate_to_datetime(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return min(
        max((parsed - datetime.now(timezone.utc)).total_seconds(), 0.0),
        30.0,
    )


class SystemHttpsTransport:
    """Private mixed-operation transport for one formal Module 10 run.

    The owned HTTPS executor performs one exact-bound logical GET per work
    item; the controller may issue bounded follow-up document work items.
    Semantic work is passed once to an injected source-bound host
    bridge on a separate waiting executor.  The bridge publishes the complete
    compiler-private packet and returns one admitted-or-discarded publication
    authority; this transport starts no model operation and owns no model
    credentials.
    """

    def __init__(
        self,
        *,
        semantic_bridge: SubagentSpoolBridge,
        max_workers: int | None = None,
        timeout_seconds: float = 180.0,
    ) -> None:
        self._timeout_seconds = float(timeout_seconds)
        if self._timeout_seconds <= 0.0:
            raise ValueError("timeout_seconds must be positive")
        self._network_executables = tuple(
            executable
            for executable in (
                Path("/usr/bin/nscurl"),
                Path("/usr/bin/curl"),
                *(Path(found) for found in [shutil.which("curl")] if found),
            )
            if executable.is_file()
        )
        if not self._network_executables:
            raise SystemHttpsTransportError(
                "system HTTPS backend is unavailable: both /usr/bin/nscurl "
                "and /usr/bin/curl are missing"
            )
        self._network_backend_lock = Lock()
        self._preferred_network_backend = self._network_executables[0]
        self._executor = ThreadPoolExecutor(max_workers=max_workers)
        if not isinstance(semantic_bridge, SubagentSpoolBridge):
            raise TypeError("semantic_bridge must be a SubagentSpoolBridge")
        self._semantic_bridge = semantic_bridge
        # Handed-off papers wait for their terminal without holding a reader thread's slot.
        self._semantic_executor: ThreadPoolExecutor | None = ThreadPoolExecutor(
            max_workers=semantic_bridge.maximum_capacity + 256
        )
        self._pending: dict[Future[object], Mapping[str, object]] = {}
        self._semantic_responses_awaiting_consumption: set[str] = set()
        self._aborted = False
        self._completed = False
        self._run_failure: str | None = None
        self._run_events: list[dict[str, object]] = []
        self._native_states: dict[str, str] = {}
        self._preserve_files = False
        self._timing_journal = None
        self._origin_lock = Lock()
        self._origin_active_limit = min(4, int(self._executor._max_workers))
        self._origin_slots: dict[str, BoundedSemaphore] = {}
        self._origin_next_start: dict[str, float] = {}
        self._waiting_origins: set[str] = set()
        self._module8_condition = Condition()
        self._module8_inputs = []
        self._module11_condition = Condition()
        self._module11_inputs: dict[str, list[dict]] = {}
        # Checkpoints of this run and, when it resumes another run, that run's checkpoints and saved answers.
        self.checkpoints: Path | None = None
        self.prior_checkpoints: Path | None = None
        self._prior_answers: dict[str, dict] = {}
        self._changed_packets: tuple[str, ...] = ()
        self._module8_packet_path = None
        self._definition_documents = {}
        self._acquisition_condition = Condition()
        self._acquisition_documents = {}

    def _announce(self, name, payload):
        _announce_main_event(Path(self._semantic_bridge._initialization_path).parent, name, payload)

    def retire_uncreated_worker(self, worker_id: str) -> None:
        self._semantic_bridge.retire_uncreated_worker(worker_id)

    def _receive_acquired_document(self, event):
        with self._acquisition_condition:
            entry = self._acquisition_documents.get(event["packet_path"])
            if entry is None or entry["request"]["status"] not in {"waiting", "user_help_required", "user_waiting", "user_replied"}:
                self._announce("module10_document_receipt", {
                    "packet_path": event["packet_path"], "status": "closed_or_changed"})
                return
            entry.setdefault("submissions", []).append(event["submission"])
            # A received reply ends silence immediately, before download/conversion.
            if event["submission"]["status"] in {"user_replied", "acquired", "fetch", "user_skipped"}:
                entry["request"].pop("user_reply_deadline", None)
            self._acquisition_condition.notify_all()

    def _receive_module8_input(self, event):
        if str(event["packet_path"]) != str(self._module8_packet_path):
            raise ValueError("Module 8 submission does not belong to the waiting construction")
        path = Path(event["submission_path"])
        value = json.loads(path.read_text())
        path.unlink()
        with self._module8_condition:
            self._module8_inputs.append(value)
            self._module8_condition.notify_all()

    def fetch_https(self, url: str, kind: str = "json") -> bytes:
        """Module 11 GET of a "json", "html" or "pdf" body: keep retrying interruptions until access succeeds."""
        document = kind == "pdf"
        delay, waiting = 5.0, False
        while True:
            self.raise_if_aborted()
            retry_after = 0.0
            try:
                # A JSON body cut off mid-transfer is the transport's ordinary interrupted request.
                response = self._fetch({"request_id": f"module11:{uuid4().hex}", "url": url,
                                        **({"kind": "document"} if document else
                                           {"required_response_kind": "complete_json"} if kind == "json" else {})})
            except SystemHttpsTransportError as error:
                reason = str(error)
            else:
                status = response["status"]
                body = bytes(response["body"])
                # A PDF cut off before its %%EOF trailer is an interrupted download.
                truncated = document and body.startswith(b"%PDF") and b"%%EOF" not in body[-1024:]
                if status == 200 and body and not truncated:
                    if waiting:
                        print(f"[Module 11] access_restored: {url}", flush=True)
                    return body
                if status != 200 and status not in {408, 425, 429} and not 500 <= status <= 599:
                    raise ValueError(f"Module 11 source returned HTTP {status}: {url}; "
                                     "repair the source/access route before continuing")
                reason = (f"HTTP {status}" if status != 200 else
                          "truncated PDF body" if truncated else "empty response body")
                retry_after = float(response.get("retry_after_seconds") or 0.0)
            if not waiting:
                print(f"[Module 11] access_waiting: {url}: {reason}; retrying until access succeeds", flush=True)
                waiting = True
            self._wait_module11_access(max(delay, retry_after))
            delay = min(2.0 * delay, 60.0)

    def _wait_module11_access(self, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while True:
            self.raise_if_aborted()
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                return
            time.sleep(min(remaining, 0.5))

    def _receive_module11_input(self, event):
        path = Path(event["submission_path"])
        value = json.loads(path.read_text())["value"]
        path.unlink()
        with self._module11_condition:
            self._module11_inputs.setdefault(str(event["packet_path"]), []).append(value)
            self._module11_condition.notify_all()

    def ask_main_module11(self, name, payload, validate):
        """Announce one Module 11 packet and return main's validated answer."""
        return self.ask_main_packet(name, payload, validate, folder="module11_main")

    def reuse_answers(self, answers: Path, changed: Sequence[str]) -> None:
        """A resumed run takes each unchanged packet's saved answer; the ``changed`` packets are asked again."""
        self._prior_answers = {path.stem: json.loads(path.read_text()) for path in sorted(Path(answers).glob("*.json"))}
        self._changed_packets = tuple(changed)

    def ask_main_packet(self, name, payload, validate, *, folder):
        """Announce one main packet in the run folder and return main's validated answer, saved for a resume."""
        startup = Path(self._semantic_bridge._initialization_path)
        run = str(startup.parent)
        # Compared without this run's folder or the skill's instruction wording: the same question is recognized.
        comparable = json.loads(json.dumps({key: value for key, value in payload.items() if key != "instruction"},
                                           ensure_ascii=False).replace(run, "<run>"))
        prior = self._prior_answers.get(name)
        answers = startup.parent / "answers"
        answers.mkdir(exist_ok=True)
        if (prior is not None and prior["packet"] == comparable and name not in self._changed_packets
                and not name.startswith("report_layout_required")):
            print(f"[Answer] reused: {name} (unchanged since the resumed run).", flush=True)
            _atomic_json(answers / f"{name}.json", prior, exclusive=True)
            return validate(prior["answer"])
        directory = startup.parent / folder
        directory.mkdir(exist_ok=True)
        packet_path = directory / f"{name}.json"
        _atomic_json(packet_path, {"initialization_path": str(startup), **dict(payload),
                                   **({"previous_answer": prior["answer"]} if prior is not None else {}),
                                   "submit": "_formal_runtime_support._submit_module11(packet_path, value=...)"},
                     exclusive=True)
        key = str(packet_path.resolve())
        self._announce(name, {"packet_path": str(packet_path)})
        while True:
            with self._module11_condition:
                while not self._module11_inputs.get(key):
                    self.raise_if_aborted()
                    self._module11_condition.wait(0.5)
                value = self._module11_inputs[key].pop(0)
            try:
                answer = validate(value)
            except ValueError as error:
                self._announce("module11_input_invalid", {"packet_path": str(packet_path), "error": str(error)})
                continue
            _atomic_json(answers / f"{name}.json", {"packet": comparable, "answer": value}, exclusive=True)
            return answer

    def checkpointed(self, name: str, produce):
        """One expensive run step's result: the resumed run's saved one when present, else produced; saved here."""
        prior = None if self.prior_checkpoints is None else self.prior_checkpoints / f"{name}.pkl"
        value = pickle.loads(prior.read_bytes()) if prior is not None and prior.exists() else produce()
        if self.checkpoints is not None:
            self.checkpoints.mkdir(parents=True, exist_ok=True)
            (self.checkpoints / f"{name}.pkl").write_bytes(pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL))
        return value

    def interpret_module8_observables(self, construction, validate):
        """Suspend only the scientific producer while main completes its interpretation."""
        from hashlib import sha256
        from module10_documentary import (_OriginalDocument, _pdf_page_texts, _pdf_document_segments,
                                          _arxiv_base, _doi, _normalized_url)
        startup = Path(self._semantic_bridge._initialization_path)
        directory = startup.parent / "module8_interpretation"
        directory.mkdir(exist_ok=True)
        packet_path = directory / "construction.json"
        self._module8_packet_path = packet_path
        document_routes = ("arxiv_pdf", "inspire_fulltext", "formal_fulltext")
        packet = {"initialization_path": str(startup),
            "construction": construction,
            "source_document_fields": ["arxiv_id", "doi", "pdf_path", "locator", "route"],
            "source_document_routes": document_routes,
            "submit": "_formal_runtime_support._submit_module8_observables"}
        runtime = json.loads(startup.read_text())["runtime"]
        if runtime.get("experimental_database_mode") is not None:
            # The definitions seal before Module 10 can map the database's onto them; main sees those first.
            from module10_database import module8_database_definitions
            in_use = module8_database_definitions(runtime["experimental_database_dir"],
                                                  runtime["experimental_database_mode"]["file"])
            if in_use is not None:
                packet["experimental_database_definitions"] = in_use
        _atomic_json(packet_path, packet, exclusive=True)
        self._announce("module8_observable_definitions_required", {"packet_path": str(packet_path)})
        while True:
            with self._module8_condition:
                while not self._module8_inputs:
                    self.raise_if_aborted()
                    self._module8_condition.wait(0.5)
                value = self._module8_inputs.pop(0)
            if "definitions" in value:
                from module8_spin_kinematics import _Module8SpinKinematicsError
                try:
                    definitions = validate(value)
                except _Module8SpinKinematicsError as error:
                    self._announce("module8_definitions_invalid",
                                   {"packet_path": str(packet_path), "error": str(error)})
                    continue
                self._module8_packet_path = None
                return definitions
            receipts = []
            for item in value["documents"]:
                identities = [(kind, normalize(item.get(kind, ""))) for kind, normalize in
                              (("arxiv_id", _arxiv_base), ("doi", _doi))]
                identities = [pair for pair in identities if pair[1]]
                if not identities:
                    raise ValueError("a definition PDF needs its exact source identity")
                existing = next((self._definition_documents[k] for k in identities if k in self._definition_documents), None)
                if existing is not None:
                    receipts.append(existing["receipt"])
                    continue
                locator = _normalized_url(item["locator"])
                route = item["route"]
                if not locator or route not in document_routes:
                    raise ValueError("a definition PDF needs its admitted formal locator")
                path = Path(item["pdf_path"]).resolve()
                body = path.read_bytes()
                converted = _pdf_page_texts(body, shutil.which("pdftotext"))
                if not converted.pages:
                    raise ValueError(f"definition PDF conversion failed: {converted.outcome}")
                document = _OriginalDocument(body, sha256(body).hexdigest(),
                    tuple(_pdf_document_segments(converted.pages, locator, route=route)),
                    locator, route, "main_body")
                text_path = directory / f"original-{len(self._definition_documents)}.pages.json"
                _atomic_json(text_path, [{"page_number": i, "text": text}
                    for i, text in enumerate(converted.pages, 1)], exclusive=True)
                receipt = {"identities": identities, "pdf_path": str(path),
                           "pages_path": str(text_path), "locator": locator}
                record = {"document": document, "receipt": receipt}
                for key in identities:
                    self._definition_documents[key] = record
                receipts.append(receipt)
            self._announce("module8_original_definitions_ready", receipts)

    def bind_timing_journal(self, journal) -> None:
        self._timing_journal = journal
        for event in self._run_events:
            self._write_run_timing(event)

    @property
    def source_decisions(self):
        return tuple(self._semantic_bridge.source_decisions) if self._semantic_bridge is not None else ()

    @property
    def technical_losses(self):
        return tuple(self._semantic_bridge.technical_losses) if self._semantic_bridge is not None else ()

    def _write_run_timing(self, event: Mapping[str, object]) -> None:
        if self._timing_journal is not None:
            self._timing_journal.record(
                "module10_runtime", status=str(event["event"]), elapsed_seconds=0.0,
                operation="worker_creation" if event["event"] == "created" else "task_state",
                metrics=event,
            )

    def record_run_event(self, event: Mapping[str, object]) -> None:
        record = {"received_at_utc": datetime.now(timezone.utc).isoformat(), **event}
        self._run_events.append(record)
        self._write_run_timing(record)

    def handle_run_event(self, event: Mapping[str, object]) -> str | None:
        state, worker_id = str(event["event"]), str(event["worker_id"])
        native_states = {"running", "completed", "interrupted", "failed", "stopped", "exited"}
        if state not in native_states | {"tool_interrupted", "tool_rejected", "tool_recovered", "adapter_failed"}:
            raise ValueError(f"unsupported Module 10 run event: {state}")
        if state in native_states:
            self._native_states[worker_id] = state
        self._preserve_files |= state in {"interrupted", "failed", "stopped", "exited", "adapter_failed"}
        self.record_run_event(event)
        if self._semantic_bridge is not None:
            worker_ids = (*self._semantic_bridge._reserved_worker_ids, *self._semantic_bridge._interface_worker_ids)
            if worker_id in worker_ids:
                if state in {"completed","interrupted","failed","stopped","exited","adapter_failed"}:
                    return self._semantic_bridge.worker_unavailable(worker_id, event.get("error_message") or state,
                        adapter_failed=state == "adapter_failed")
                if state == "running":self._semantic_bridge.worker_resumed(worker_id)
                return None
        if state in {"interrupted", "failed", "stopped", "exited"}:
            self._run_failure = self._run_failure or f"{worker_id}: {state} at {event['occurred_at_utc']}" + (f": {event['error_message']}" if event.get("error_message") else "")
            self.abort(preserve_files=self._preserve_files)

    def raise_if_aborted(self) -> None:
        if self._aborted:
            raise SubagentSemanticCancelled(self._run_failure or "Module 10 run was cancelled")

    def capacities(self) -> dict[str, int]:
        return {
            "system_https": int(self._executor._max_workers),
            "semantic_reader": (
                0
                if self._semantic_bridge is None
                else self._semantic_bridge.capacity
            ),
        }

    def operational_metrics(self) -> dict[str, object]:
        """Return current-run scheduling telemetry only."""

        metrics = (
            {
                "ready_worker_capacity": 0,
                "activation_pending_worker_capacity": 0,
                "activatable_worker_capacity": 0,
                "active_worker_capacity": 0,
                "leased_worker_capacity": 0,
                "ready_worker_high_water": 0,
                "active_worker_high_water": 0,
                "first_ready_elapsed_ms": None,
                "first_active_elapsed_ms": None,
                "first_assignment_elapsed_ms": None,
                "ready_admission_blocked_occupied_count": 0,
                "completed_unconsumed_count": 0,
                "semantic_phase_latency_ms": {},
            }
            if self._semantic_bridge is None
            else self._semantic_bridge.operational_metrics()
        )
        metrics.update({
            "run_state": "cancelled" if self._aborted else "completed" if self._completed else "open",
            "native_worker_states": dict(self._native_states),
            "tool_blocking_records": [event for event in self._run_events if event["event"] in {"tool_interrupted", "tool_rejected", "tool_recovered"}],
            "worker_creation_records": [event for event in self._run_events if event["event"] == "created"],
        })
        return metrics

    def wait_for_semantic_capacity(self) -> None:
        """Wait for an adapter from the fixed, already activated pool."""
        if self._semantic_bridge is None:
            raise PaperWorkerSchedulingBlocker("semantic work requires a paper-worker bridge")
        self._semantic_bridge.wait_for_active_capacity()

    @contextmanager
    def _request_directory(self):
        directory = Path(tempfile.mkdtemp(prefix="su3-module10-system-https-request-"))
        try:
            yield directory
        finally:
            if not self._preserve_files:
                import shutil
                shutil.rmtree(directory)

    def _origin_slot(self, hostname: str) -> BoundedSemaphore:
        with self._origin_lock:
            slot = self._origin_slots.get(hostname)
            if slot is None:
                slot = BoundedSemaphore(self._origin_active_limit)
                self._origin_slots[hostname] = slot
            return slot

    def _admit_start(self, hostname: str) -> None:
        interval = (
            5.0 / 15.0
            if hostname == "inspirehep.net"
            else 0.5
            if hostname == "pdgapi.lbl.gov"
            else 0.1
        )
        with self._origin_lock:
            now = time.monotonic()
            admitted_at = max(now, self._origin_next_start.get(hostname, now))
            self._origin_next_start[hostname] = admitted_at + interval
        wait_seconds = admitted_at - time.monotonic()
        if wait_seconds > 0.0:
            time.sleep(wait_seconds)

    def _fetch(self, work_item: Mapping[str, object]) -> dict[str, object]:
        request_id = str(work_item["request_id"])
        requested_url = str(work_item["url"])
        if work_item.get("kind") == "fallback_document":
            accept_header = {"pdf": "application/pdf,application/octet-stream;q=0.9,*/*;q=0.1",
                             "html": "text/html,application/xhtml+xml;q=0.9",
                             "xml": "text/xml,application/xml;q=0.9"}[work_item["format"]]
        elif work_item.get("kind") == "document":
            accept_header = "application/pdf,application/octet-stream;q=0.9,*/*;q=0.1"
        elif work_item.get("required_response_kind") == "complete_atom":
            accept_header = (
                "application/atom+xml,application/xml;q=0.9,"
                "text/xml;q=0.8,*/*;q=0.1"
            )
        elif work_item.get("required_response_kind") == "complete_latex":
            accept_header = "application/vnd+inspire.latex.us+x-latex,text/plain;q=0.9,*/*;q=0.1"
        else:
            accept_header = "application/json,text/html,*/*;q=0.8"
        parsed_url = urllib.parse.urlsplit(requested_url)
        hostname = (parsed_url.hostname or "").casefold()
        if parsed_url.scheme.casefold() != "https" or not hostname:
            raise ValueError("system_https requires an absolute HTTPS URL")
        origin_slot = self._origin_slot(hostname)
        origin_slot.acquire()
        try:
            verified_failures = 0
            while True:
                self._admit_start(hostname)
                try:
                    response = self._exchange(requested_url, request_id, accept_header, hostname)
                    if work_item.get("required_response_kind") == "complete_json" and response["status"] == 200:
                        try:
                            json.loads(response["body"])
                        except ValueError as error:
                            # A 200 body that is not complete JSON is a cut-off transfer.
                            raise SystemHttpsTransportError(f"incomplete JSON response body: {error}") from error
                    return response
                except SystemHttpsTransportError:
                    # Network fluctuation is no answer: wait until the origin answers, then
                    # re-issue. A failure on a verified connection stands at the second one.
                    verified_failures = 0 if self._await_origin(hostname) else verified_failures + 1
                    if verified_failures == 2:
                        raise
        finally:
            origin_slot.release()

    def _await_origin(self, hostname: str) -> bool:
        """Return once the origin answers any HTTP status; True when it was unreachable."""
        delay, waited = 5.0, False
        while not self._origin_answers(hostname):
            self.raise_if_aborted()
            if not waited:
                waited = True
                with self._origin_lock:
                    announce = hostname not in self._waiting_origins
                    self._waiting_origins.add(hostname)
                if announce:
                    print(f"[Module 10] network_waiting: {hostname} is unreachable; "
                          "its requests resume when it answers", flush=True)
            time.sleep(delay)
            delay = min(2.0 * delay, 60.0)
        if waited:
            with self._origin_lock:
                announce = hostname in self._waiting_origins
                self._waiting_origins.discard(hostname)
            if announce:
                print(f"[Module 10] network_restored: {hostname}", flush=True)
        return waited

    def _origin_answers(self, hostname: str) -> bool:
        with self._request_directory() as directory:
            for executable in self._network_executables:
                headers = directory / f"probe-{executable.name}.txt"
                try:
                    subprocess.run([str(executable), *_backend_flags(executable), "-I", "-D", str(headers),
                                    "-o", os.devnull, "-m", "15", f"https://{hostname}/"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=20)
                    _read_system_header_blocks(headers)
                    return True
                except (SystemHttpsTransportError, subprocess.TimeoutExpired, OSError):
                    continue
        return False

    def _exchange(self, requested_url: str, request_id: str, accept_header: str,
                  hostname: str) -> dict[str, object]:
        with self._request_directory() as request_directory:
            with self._network_backend_lock:
                preferred_backend = self._preferred_network_backend
            backend_order = (preferred_backend,) + tuple(
                executable
                for executable in self._network_executables
                if executable != preferred_backend
            )
            deadline = time.monotonic() + self._timeout_seconds
            backend_failures: list[str] = []
            status: int | None = None
            for backend_index, executable in enumerate(backend_order):
                remaining_seconds = deadline - time.monotonic()
                if remaining_seconds <= 0.0:
                    break
                if backend_index:
                    self._admit_start(hostname)
                body_path = (
                    Path(request_directory) / f"body-{backend_index}.bin"
                )
                header_path = (
                    Path(request_directory) / f"headers-{backend_index}.txt"
                )
                observed_http_status = False
                try:
                    completed = subprocess.run(
                        [
                            str(executable),
                            *_backend_flags(executable),
                            "--location",
                            "-D",
                            str(header_path),
                            "-o",
                            str(body_path),
                            "-m",
                            str(max(1, math.ceil(remaining_seconds))),
                            "-H",
                            f"Accept: {accept_header}",
                            requested_url,
                        ],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        check=False,
                        timeout=remaining_seconds + 5.0,
                    )
                    header_blocks = _read_system_header_blocks(header_path)
                    observed_http_status = True
                    if completed.returncode != 0:
                        detail = completed.stderr.decode(
                            "utf-8", errors="replace"
                        ).strip()
                        raise SystemHttpsTransportError(
                            detail
                            or (
                                f"{executable.name} terminated without "
                                "an HTTP response"
                            )
                        )
                    status, final_headers = header_blocks[-1]
                    redirect_chain, final_url = (
                        _redirect_chain_from_header_blocks(
                            requested_url,
                            header_blocks,
                        )
                    )
                    try:
                        body = body_path.read_bytes()
                    except OSError as error:
                        raise SystemHttpsTransportError(
                            "system HTTPS backend returned no response "
                            f"body: {error}"
                        ) from error
                except (
                    SystemHttpsTransportError,
                    subprocess.TimeoutExpired,
                    OSError,
                ) as error:
                    if not observed_http_status and header_path.is_file():
                        try:
                            _read_system_header_blocks(header_path)
                        except SystemHttpsTransportError:
                            pass
                        else:
                            observed_http_status = True
                    if observed_http_status:
                        raise SystemHttpsTransportError(
                            f"{executable.name} failed after an HTTP "
                            f"status: {error}"
                        ) from error
                    status = None
                    backend_failures.append(
                        f"{executable.name}: {type(error).__name__}: {error}"
                    )
                    continue
                with self._network_backend_lock:
                    self._preferred_network_backend = executable
                break
            if status is None:
                detail = "; ".join(backend_failures) or "deadline exhausted"
                raise SystemHttpsTransportError(
                    "all available system HTTPS backends failed before "
                    f"an HTTP response: {detail}"
                )
        return {
            "request_id": request_id,
            "body": body,
            "url": requested_url,
            "status": status,
            "final_url": final_url,
            "redirect_chain": [dict(entry) for entry in redirect_chain],
            "retry_after_seconds": _retry_after_seconds(
                final_headers.get("retry-after")
            ),
            "transport_error": None,
        }

    def _read_semantically(
        self, work_item: Mapping[str, object]
    ) -> dict[str, object]:
        if self._semantic_bridge is None:
            raise RuntimeError("semantic work was leased without a subagent bridge")
        compiler_inputs = work_item["private_compiler_inputs"]
        if work_item['kind'] == 'pdg_interpretation':
            from module10_pdg_semantics import interpret_pdg
            return {'request_id':str(work_item['request_id']),
                    'pdg_interpretation':interpret_pdg(self._semantic_bridge, compiler_inputs)}
        if work_item['kind'] == 'document_acquisition':
            from module10_worker_protocol import DOCUMENT_ACQUISITION_SCHEMA
            return {'request_id': str(work_item['request_id']),
                    'document_acquisition': self._semantic_bridge(
                        private_compiler_inputs=compiler_inputs, private_documents=(),
                        required_response_kind=DOCUMENT_ACQUISITION_SCHEMA)}
        if work_item['kind'] == 'candidate_screening':
            from module10_worker_protocol import CANDIDATE_SCREENING_SCHEMA
            return {'request_id': str(work_item['request_id']),
                    'candidate_screening': self._semantic_bridge(
                        private_compiler_inputs=compiler_inputs, private_documents=(),
                        required_response_kind=CANDIDATE_SCREENING_SCHEMA)}
        if work_item.get("required_response_kind") != PAPER_SEMANTIC_CLAIM_SCHEMA:
            raise ValueError(
                "semantic work requires the current paper semantic claim schema"
            )
        publication = self._semantic_bridge(
            private_compiler_inputs=compiler_inputs,
            required_response_kind=PAPER_SEMANTIC_CLAIM_SCHEMA,
            private_documents=work_item["private_documents"],
        )
        if not isinstance(publication, SemanticPublicationOutcome):
            raise TypeError(
                "semantic bridge returned no publication authority"
            )
        return {
            "request_id": str(work_item["request_id"]),
            "semantic_publication": publication,
        }

    def continue_documents(self, action):
        """Serve current Reader document requests through this run's existing queues."""
        for batch in self._semantic_bridge.take_document_requests():
            if batch["kind"] == "acquisition":
                action.papers.request_acquisition_fetch(batch)
            else:
                action.papers.request_definitions(batch)
        for result in action.papers.completed_definitions():
            self._semantic_bridge.complete_definition_request(result)
        startup = Path(self._semantic_bridge._initialization_path)
        for request_id, request in tuple(action.papers.acquisition_requests.items()):
            status = request["status"]
            if status != "user_help_required" and not (request["owner"] == "main" and status == "waiting"):
                continue
            if request.get("main_notified_status") == status:
                continue
            directory = startup.parent / "module10_document_acquisition"
            directory.mkdir(exist_ok=True)
            packet_path = Path(request["main_packet"]) if request.get("main_packet") else directory / (uuid4().hex + ".json")
            packet = {"initialization_path": str(startup), "search_scope": action.search_scope,
                "request_id": request_id, **request["item"].payload["acquisition"],
                "owner": request["owner"], "status": status,
                "reason": request.get("reason"), "searches": request.get("searches"),
                "submit": "_formal_runtime_support._submit_module10_document"}
            _atomic_json(packet_path, packet)
            request.update(main_packet=str(packet_path), main_notified_status=status)
            with self._acquisition_condition:
                self._acquisition_documents.setdefault(str(packet_path), {"action": action, "request": request})
            event = ("module10_document_access_required" if status == "user_help_required"
                     else "module10_document_acquisition_required")
            self._announce(event, {"packet_path": str(packet_path)})
        with self._acquisition_condition:
            submissions = [(path, entry, submission)
                for path, entry in self._acquisition_documents.items() if entry["action"] is action
                for submission in entry.pop("submissions", [])]
        for path, entry, submission in submissions:
            request = entry["request"]
            request.pop("main_notified_status", None)
            try:
                action.papers.submit_acquired_document(request["item"].request_id, submission)
            except (OSError, ValueError) as error:
                request.update(status="user_help_required" if request.get("provided_by_user") else "waiting", reason=str(error))
            receipt = {"packet_path": path, "status": request["status"], "reason": request.get("reason")}
            self.record_run_event({"event": "original_document", **receipt})
            _atomic_json(Path(path).with_suffix(".receipt.json"), receipt)
            entry["receipt_status"] = request["status"]
        for request in tuple(action.papers.acquisition_requests.values()):
            if request.get("user_reply_deadline", float("inf")) <= time.monotonic():
                # The silence timer fires once, like a received reply ends it.
                request.pop("user_reply_deadline")
                reason = "user_reply_timeout: no reply within 6 minutes; skipped under the user's rule"
                action.papers.submit_acquired_document(request["item"].request_id,
                    {"status": "user_skipped", "reason": reason})
                receipt = {"packet_path": request["main_packet"], "status": "user_skipped", "reason": reason}
                self.record_run_event({"event": "original_document", **receipt})
                _atomic_json(Path(request["main_packet"]).with_suffix(".receipt.json"), receipt)
                self._announce("module10_document_receipt", receipt)
        for result in action.papers.completed_acquisitions():
            self._semantic_bridge.complete_acquisition_request(result)
        with self._acquisition_condition:
            for path, entry in tuple(self._acquisition_documents.items()):
                status = entry["request"]["status"]
                if entry.get("receipt_status") == "converting" and status != "converting":
                    # The submission receipt said converting; report the conversion's outcome.
                    receipt = {"packet_path": path, "status": status, "reason": entry["request"].get("reason")}
                    self.record_run_event({"event": "original_document", **receipt})
                    _atomic_json(Path(path).with_suffix(".receipt.json"), receipt)
                    self._announce("module10_document_receipt", receipt)
                    entry["receipt_status"] = status
                if status in {"acquired", "user_skipped", "already_acquired"}:
                    entry["request"].pop("main_packet", None)
                    entry["request"].pop("main_notified_status", None)
                    self._acquisition_documents.pop(path)

    def wait_for_document_access(self, action):
        """Only wait after other work has drained; access does not occupy a Reader."""
        if not any(request["status"] in {"user_help_required", "user_waiting", "user_replied"} for request in action.papers.acquisition_requests.values()):
            return False
        with self._acquisition_condition:
            self._acquisition_condition.wait(0.5)
        return True

    @staticmethod
    def _annotate_failure(
        error: BaseException, work_item: Mapping[str, object]
    ) -> None:
        request_id = str(work_item.get("request_id") or "")
        operation = str(work_item.get("operation") or "")
        compiler_inputs = work_item.get("private_compiler_inputs")
        compiler_inputs = (
            compiler_inputs if isinstance(compiler_inputs, Mapping) else {}
        )
        error.request_id = request_id
        error.requested_url = str(work_item.get("url") or "")
        error.operation = operation
        error.paper_id = str(compiler_inputs.get("paper_id") or "")
        error.document_route_id = str(
            compiler_inputs.get("document_route_id") or ""
        )
        target_authority = compiler_inputs.get("target_authority")
        target_by_id = (
            target_authority.get("target_by_id", {})
            if isinstance(target_authority, Mapping)
            else {}
        )
        error.affected_target_ids = tuple(
            sorted(map(str, target_by_id))
        )
        error.add_note(
            "Module 10 work binding: "
            f"request_id={request_id!r}, operation={operation!r}, "
            f"paper_id={error.paper_id!r}, route_id={error.document_route_id!r}, "
            f"url={error.requested_url!r}"
        )

    def enqueue(self, work_items: Iterable[Mapping[str, object]]) -> None:
        if self._aborted:
            raise RuntimeError("Module 10 transport is aborted")
        for work_item in work_items:
            request_id = str(work_item.get("request_id") or "")
            if not request_id or any(
                str(pending.get("request_id") or "") == request_id
                for pending in self._pending.values()
            ):
                raise RuntimeError("Module 10 work was enqueued twice")
            operation = str(work_item.get("operation") or "")
            if operation == "system_https":
                if (
                    work_item.get("transport_failure_policy")
                    not in _TRANSPORT_FAILURE_POLICIES
                ):
                    raise ValueError(
                        "system_https work has an unsupported transport failure policy"
                    )
                future = self._executor.submit(self._fetch, work_item)
            elif operation == "semantic_read":
                if (
                    self._semantic_bridge is None
                    or self._semantic_executor is None
                ):
                    raise PaperWorkerSchedulingBlocker(
                        "semantic work requires an ACTIVE bridge worker"
                    )
                future = self._semantic_executor.submit(
                    self._read_semantically, work_item
                )
            else:
                raise ValueError(f"unsupported Module 10 operation: {operation!r}")
            self._pending[future] = work_item

    def has_pending(self) -> bool:
        return bool(self._pending)

    def next_completed(
        self, *, poll_seconds: float = 5.0
    ) -> tuple[dict[str, object], ...]:
        self.raise_if_aborted()
        if not self._pending:
            return ()
        done, _not_done = wait(
            tuple(self._pending),
            timeout=max(float(poll_seconds), 0.0),
            return_when=FIRST_COMPLETED,
        )
        self.raise_if_aborted()
        responses: list[dict[str, object]] = []
        for future in sorted(
            done,
            key=lambda value: str(
                self._pending[value].get("request_id") or ""
            ),
        ):
            pending = self._pending.pop(future)
            request_id = str(pending.get("request_id") or "")
            try:
                outcome = future.result()
                if isinstance(outcome, Mapping):
                    responses.append(dict(outcome))
                else:
                    raise TypeError("Module 10 executor returned a non-mapping response")
                if pending.get("operation") == "semantic_read":
                    self._semantic_responses_awaiting_consumption.add(request_id)
            except Exception as error:
                if (
                    pending.get("operation") == "system_https"
                    and pending.get("transport_failure_policy")
                    in {
                        "bounded_crossref_metadata_attempt",
                        "bounded_main_body_attempt",
                        "single_citation_metadata_attempt",
                    }
                    and isinstance(
                        error,
                        (
                            SystemHttpsTransportError,
                            subprocess.TimeoutExpired,
                            OSError,
                        ),
                    )
                ):
                    requested_url = str(pending.get("url") or "")
                    responses.append(
                        {
                            "request_id": request_id,
                            "body": b"",
                            "url": requested_url,
                            "status": None,
                            "final_url": requested_url,
                            "redirect_chain": [],
                            "retry_after_seconds": None,
                            "transport_error": {
                                "type": type(error).__name__,
                                "message": str(error),
                            },
                        }
                    )
                    continue
                self._annotate_failure(error, pending)
                self._aborted = True
                raise
        return tuple(responses)

    def acknowledge_response_consumed(
        self,
        response: Mapping[str, object],
    ) -> bool:
        """Acknowledge a semantic response after controller submit succeeds."""

        request_id = str(response.get("request_id") or "")
        if request_id not in self._semantic_responses_awaiting_consumption:
            return False
        if self._semantic_bridge is None:
            raise RuntimeError("semantic response has no bridge")
        if not self._semantic_bridge.acknowledge_controller_consumption(
            request_id=request_id
        ):
            raise RuntimeError(
                "semantic terminal was not retained for controller consumption"
            )
        self._semantic_responses_awaiting_consumption.discard(request_id)
        return True

    def abort(self, *, preserve_files: bool = True) -> None:
        self._preserve_files |= preserve_files
        self._aborted = True
        self._semantic_bridge.cancel_run(preserve_files=self._preserve_files)
        for future in tuple(self._pending):
            future.cancel()

    def close(self) -> None:
        if self._aborted:
            self.abort()
        self._executor.shutdown(wait=not self._aborted, cancel_futures=self._aborted)
        if self._semantic_executor is not None:
            self._semantic_executor.shutdown(
                wait=not self._aborted,
                cancel_futures=self._aborted,
            )
        if not self._aborted and self._semantic_bridge is not None:
            self._semantic_bridge.complete_run()
            self._completed = True

    def __enter__(self) -> "SystemHttpsTransport":
        return self

    def __exit__(self, exc_type: object, *_exc: object) -> None:
        if exc_type is not None:
            self._aborted = True
        self.close()


def _emit_aggregate_progress(
    callback: Callable[[Mapping[str, object]], object] | None,
    snapshot: Mapping[str, object],
    *,
    status: str,
    operational_metrics: Mapping[str, object],
) -> None:
    if callback is None:
        return
    try:
        callback(
            {
                "schema": "su3-module10-aggregate-progress",
                "status": status,
                "snapshot": deepcopy(dict(snapshot)),
                "operational_metrics": deepcopy(dict(operational_metrics)),
            }
        )
    except Exception:
        # UI/progress delivery is operational telemetry, never scientific state.
        return


def _drive_private_action(
    action: object,
    *,
    transport: SystemHttpsTransport,
    progress_callback: Callable[[Mapping[str, object]], object] | None = None,
) -> Mapping[str, object]:
    """Pump mixed HTTPS/semantic work and seal the action exactly once."""

    def emit_progress(
        snapshot: Mapping[str, object],
        *,
        status: str,
        operational_metrics: Mapping[str, object],
    ) -> None:
        _emit_aggregate_progress(
            progress_callback,
            snapshot,
            status=status,
            operational_metrics=operational_metrics,
        )

    try:
        if progress_callback is not None:
            initial = action.snapshot()
            emit_progress(
                initial,
                status="started",
                operational_metrics=transport.operational_metrics(),
            )
        last_progress_at = time.monotonic()
        definitions = action.observable_definitions_source
        run_sources = Path(transport._semantic_bridge._initialization_path).parent / "module10_run_sources.json"
        while True:
            transport.raise_if_aborted()
            if action.phase == "papers" and not run_sources.exists():
                _atomic_json(run_sources, action.papers.run_source_index())
            if action.observable_definitions_pending() and definitions.done():
                # Join as soon as main's interpretation is sealed (or failed).
                action.bind_observable_definitions(
                    definitions.join(transport.raise_if_aborted)
                )
            transport.continue_documents(action)
            capacities = transport.capacities()
            work = action.take(capacities)
            if work:
                transport.enqueue(work)
            snapshot = action.snapshot()
            semantic_counts = snapshot["request_counts_by_operation"][
                "semantic_reader"
            ]
            queued_semantic_tasks = semantic_counts["queued"]
            if transport.has_pending():
                poll_seconds = (
                    0.1
                    if queued_semantic_tasks
                    else 0.5
                    if action.observable_definitions_pending()
                    else 5.0
                )
                for response in transport.next_completed(poll_seconds=poll_seconds):
                    action.submit(response)
                    transport.acknowledge_response_consumed(response)
                now = time.monotonic()
                if (
                    progress_callback is not None
                    and now - last_progress_at
                    >= _MODULE10_PROGRESS_INTERVAL_SECONDS
                ):
                    progress_snapshot = action.snapshot()
                    emit_progress(
                        progress_snapshot,
                        status="in_progress",
                        operational_metrics=transport.operational_metrics(),
                    )
                    last_progress_at = now
                continue
            if queued_semantic_tasks and capacities["semantic_reader"] == 0 and semantic_counts["in_flight"] == 0:
                transport.wait_for_semantic_capacity()
                continue
            if snapshot.get("transport_complete") is True:
                sealed = action.seal()
                if progress_callback is not None:
                    emit_progress(
                        snapshot,
                        status="search_complete",
                        operational_metrics=transport.operational_metrics(),
                    )
                return sealed
            if action.observable_definitions_pending():
                # Discovery and original acquisition are drained; every
                # remaining step reads, so wait here (cancellation aborts it).
                action.bind_observable_definitions(
                    definitions.join(transport.raise_if_aborted)
                )
                continue
            if transport.wait_for_document_access(action):
                continue
            raise RuntimeError(
                "Module 10 has open work but no declared executor capacity"
            )
    except BaseException as error:
        transport.abort()
        action.abort()
        if progress_callback is not None:
            emit_progress(
                action.snapshot(),
                status="cancelled" if isinstance(error, (SubagentSemanticCancelled, KeyboardInterrupt, SystemExit)) else "failed",
                operational_metrics=transport.operational_metrics(),
            )
        raise


def _nominal_masses(transport):
    """Current PDG central masses (GeV) for live Module 10's below-threshold status."""
    from module11_pdg import pdg_nominal_masses
    return lambda component_ids: pdg_nominal_masses(component_ids, fetch=transport.fetch_https)


def _drive_live_module10(
    module9_index: Mapping[str, object],
    *,
    as_of_date: str,
    module9_companion_indexes: Sequence[Mapping[str, object]] = (),
    transport: SystemHttpsTransport,
    progress_callback: Callable[[Mapping[str, object]], object] | None = None,
    observable_definitions: object = None,
    experimental_database: Mapping[str, object] | None = None,
) -> Mapping[str, object]:
    """Drive the private take/submit/seal lifecycle; do not finalize results.

    ``observable_definitions`` is the pending Module 8 authority (``done`` /
    ``join``).  Discovery and original acquisition start at once; the join
    precedes the first semantic task.  ``experimental_database`` is the run's
    mode found in the user's experimental database; it is taken as a whole.
    """

    from module10_live_retrieval import _open_module10_run

    if experimental_database is not None:
        return _drive_database_module10(
            module9_index, experimental_database, as_of_date=as_of_date,
            module9_companion_indexes=module9_companion_indexes, transport=transport,
            progress_callback=progress_callback, observable_definitions=observable_definitions)

    action = _open_module10_run(
        module9_index,
        as_of_date=as_of_date,
        module9_companion_indexes=module9_companion_indexes,
        observable_definitions=observable_definitions,
        nominal_masses=_nominal_masses(transport),
    )
    if isinstance(action, Mapping):
        return action
    if not isinstance(transport, SystemHttpsTransport):
        raise TypeError("formal Module 10 requires a SystemHttpsTransport")
    action.papers.same_run_originals = transport._definition_documents
    from module10_experimental_selection import _complete_selected_normalization
    from module10_live_retrieval import _register_sealed_module10_run
    fresh_action = None

    def combined_snapshot(snapshot):
        if fresh_action is None:
            return snapshot
        base = action.snapshot()
        combined = dict(snapshot)
        additive = ("parent_page_count", "canonical_paper_count", "formal_document_count",
            "semantic_processed_paper_count", "source_access_prevented_paper_count",
            "semantic_publication_discarded_paper_count", "unclosed_paper_count",
            "exact_target_match_count", "current_paper_measurement_count", "blocker_count",
            "source_retrieval_diagnostic_count", "semantic_occurrence_count",
            "semantic_unresolved_claim_count", "semantic_wait_ms", "semantic_compilation_ms",
            "document_conversion_task_count", "document_conversion_cache_hit_count", "document_conversion_wait_ms", "local_parse_ms")
        for key in additive:
            combined[key] = base[key] + snapshot[key]
        combined["request_counts_by_operation"] = {
            op: {state: base["request_counts_by_operation"][op][state] + count
                 for state, count in counts.items()}
            for op, counts in snapshot["request_counts_by_operation"].items()}
        combined["elapsed_wall_ms"] = base["elapsed_wall_ms"]
        combined["outside_local_handler_ms"] = max(0, base["elapsed_wall_ms"] - combined["local_parse_ms"])
        return combined

    def progress(event):
        if event["status"] == "search_complete" or (fresh_action is not None and event["status"] == "started"):
            return
        if progress_callback is not None:
            progress_callback({**event, "snapshot": combined_snapshot(event["snapshot"])})

    primary = transport.checkpointed("module10_collection", lambda: _drive_private_action(
        action, transport=transport, progress_callback=progress))
    rounds = iter(range(1, 1000))

    def search_denominators(requests):
        return transport.checkpointed(f"module10_reference_search_{next(rounds)}", lambda: search_round(requests))

    def search_round(requests):
        nonlocal fresh_action
        from module10_live_retrieval import _open_selected_denominator_search
        fresh_action = _open_selected_denominator_search(module9_index, requests, as_of_date=as_of_date,
            module9_companion_indexes=module9_companion_indexes)
        # Exact originals already admitted in this run are documents, not readings or values.
        fresh_action.papers.same_run_originals = {**action.papers.admitted_originals,
                                                  **transport._definition_documents}
        # Latency samples are operational metrics, shared by the fixed pool.
        fresh_action.semantic_lease_latencies_ms = action.semantic_lease_latencies_ms
        return _drive_private_action(fresh_action, transport=transport, progress_callback=progress)

    from experimental_database_io import load_database
    from shared_database_location import resolve_experimental_database
    shared = resolve_experimental_database(required=False)
    sealed = _complete_selected_normalization(
        primary, search=search_denominators, fetch=transport.fetch_https,
        database_modes={} if shared is None else load_database(shared)[1],
        ask=lambda name, payload, validate: transport.ask_main_packet(name, payload, validate, folder="module10_main"))
    _register_sealed_module10_run(module9_index, as_of_date=as_of_date,
        module9_companion_indexes=module9_companion_indexes, sealed=sealed)
    transport._completed = True
    final_snapshot = combined_snapshot((fresh_action or action).snapshot())
    _emit_aggregate_progress(progress_callback, {**final_snapshot, **sealed["search_summary"]},
        status="completed", operational_metrics=transport.operational_metrics())
    return sealed




def _drive_database_module10(module9_index, database, *, as_of_date, module9_companion_indexes, transport,
                             progress_callback, observable_definitions):
    """Module 10 for a mode in the experimental database: its whole file is the primary retrieval."""

    from module10_database import (CONVENTION_EVENT, convention_question, database_denominator_search,
                                   database_retrieval, validate_conventions)
    from module10_experimental_selection import _complete_selected_normalization
    from module10_live_retrieval import _open_module10_run, _register_sealed_module10_run

    action = _open_module10_run(module9_index, as_of_date=as_of_date,
                                module9_companion_indexes=module9_companion_indexes,
                                observable_definitions=observable_definitions)
    if isinstance(action, Mapping):
        return action
    authority = observable_definitions.join()
    action.bind_observable_definitions(authority)
    definitions = authority["definitions"]
    question = convention_question(database, definitions)
    conventions = {} if question is None else transport.ask_main_packet(
        CONVENTION_EVENT, question, lambda submission: validate_conventions(submission, question),
        folder="module10_main")
    sealed = database_retrieval(action, database, definitions=definitions, conventions=conventions)
    sealed = _complete_selected_normalization(
        sealed, search=lambda requests: database_denominator_search(database, requests), fetch=transport.fetch_https,
        database_modes=database["modes"],
        ask=lambda name, payload, validate: transport.ask_main_packet(name, payload, validate, folder="module10_main"))
    _register_sealed_module10_run(module9_index, as_of_date=as_of_date,
                                  module9_companion_indexes=module9_companion_indexes, sealed=sealed)
    transport._completed = True
    _emit_aggregate_progress(progress_callback, sealed["search_summary"], status="completed",
                             operational_metrics=transport.operational_metrics())
    return sealed

__all__ = ["PaperWorkerSchedulingBlocker", "SystemHttpsTransport"]
