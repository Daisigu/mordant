"""Theme state file (current palette, history, extension counter)."""
from __future__ import annotations

import json

from .paths import data_dir

# ------------------------------------------------------------- state / env
def state_path():
    return data_dir() / "state.json"


def load_state():
    p = state_path()
    if p.exists():
        return json.loads(p.read_text())
    return {"current": None, "history": [], "seen": [], "ext": {"counter": 0, "themes": []}}


def save_state(st):
    state_path().parent.mkdir(parents=True, exist_ok=True)
    state_path().write_text(json.dumps(st, indent=1))
