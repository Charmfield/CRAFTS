"""Immutable run events; observing a file never consumes a control message."""
import _portable_os as fcntl
import hashlib
import json
from pathlib import Path
from uuid import uuid4


def publish_event(inbox, sender, event):
    directory = Path(inbox) / hashlib.sha256(sender.encode()).hexdigest()[:24]
    directory.mkdir(parents=True, exist_ok=True)
    # A sender can span successive host calls/processes. Serialize publication,
    # not native creation, so its release always follows its registrations.
    with (directory / "publish.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        sequence = 1 + max((int(p.name.split("-", 1)[0]) for p in directory.glob("*.json")), default=0)
        event_id = uuid4().hex
        record = {**event, "event_id": event_id, "sender": sender, "sequence": sequence}
        temporary = directory / (event_id + ".tmp")
        temporary.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        temporary.rename(directory / f"{sequence:08d}-{event_id}.json")
    return event_id


def pending_events(inbox, positions):
    for directory in sorted(Path(inbox).iterdir()):
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.json")):
            sequence = int(path.name.split("-", 1)[0])
            if sequence > positions.get(directory.name, 0):
                yield directory.name, sequence, json.loads(path.read_text())
