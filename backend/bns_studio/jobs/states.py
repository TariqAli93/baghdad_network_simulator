"""Job states and the transitions between them (the database's check constraint lists the same states).

queued ──► running ──► completed
  │           │  └───► failed | cancelled | interrupted
  │           ▼
  │       cancelling ──► cancelled | completed | failed | interrupted
  ▼
cancelled (before it started)

`completed` after `cancelling` is not a contradiction: the cancel file is honoured only while a worker traces; a
run that is already evaluating finishes and writes its run folder.
"""

from __future__ import annotations

QUEUED, RUNNING, CANCELLING = "queued", "running", "cancelling"
COMPLETED, FAILED, CANCELLED, INTERRUPTED = "completed", "failed", "cancelled", "interrupted"
STATES = (QUEUED, RUNNING, CANCELLING, COMPLETED, FAILED, CANCELLED, INTERRUPTED)

LIVE = frozenset({RUNNING, CANCELLING})               # a run process exists (or is being started)
ACTIVE = frozenset({QUEUED, RUNNING, CANCELLING})
TERMINAL = frozenset({COMPLETED, FAILED, CANCELLED, INTERRUPTED})
RESUMABLE = frozenset({FAILED, CANCELLED, INTERRUPTED})
DUPLICATE_TARGETS = frozenset({QUEUED, RUNNING})      # a new submission of the same input returns these

TRANSITIONS: dict[str, frozenset[str]] = {
    QUEUED: frozenset({RUNNING, CANCELLED, FAILED}),
    RUNNING: frozenset({CANCELLING, COMPLETED, FAILED, CANCELLED, INTERRUPTED}),
    CANCELLING: frozenset({COMPLETED, FAILED, CANCELLED, INTERRUPTED}),
    COMPLETED: frozenset(), FAILED: frozenset(), CANCELLED: frozenset(), INTERRUPTED: frozenset(),
}


def execution(state: str) -> str:
    """The display name the earlier API returned as `execution` (Running, Completed, ...)."""
    return state.capitalize()
