"""The research status: the study district's dataset, the configuration and the validation evidence, and what still
limits research use (no UI code; formerly computed in app/views/research_status.py).

Everything comes from bns.app.dashboard.study_summary (the district and its primary dataset) and
bns.analysis.readiness.indicators (the scientific and technical status). The states are information: none of them
blocks a simulation; whether a result is validated is decided per run by bns.analysis.classification.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from bns.analysis import readiness
from bns.app import dashboard

# the general limitations every result carries (bns.i18n keys limitations.general.<key>)
LIMITATIONS = ("heights", "validated", "shannon", "greedy", "validation_scope", "candidate_6g", "runs_compared")


@dataclass
class ResearchStatus:
    area: dict                       # study district (dashboard.study_summary)
    dataset: dict                    # its primary dataset's record
    dataset_state: str               # missing | synthetic | plain
    configuration: str               # the configuration indicator's state (Research Baseline / Custom Experiment / ...)
    validation_done: bool            # convergence and the MATLAB comparison both completed
    indicators: list[readiness.Indicator]
    limitations: tuple[str, ...]


def status(root: Path) -> ResearchStatus:
    area, dataset = dashboard.study_summary(root)
    found = readiness.indicators(root)
    by_id = {i.id: i for i in found}
    if not dataset.get("available"):
        kind = "missing"
    elif dataset.get("synthetic_percent") is not None:
        kind = "synthetic"
    else:
        kind = "plain"
    configuration = by_id["configuration"].state if "configuration" in by_id else readiness.INCOMPLETE
    done = all(by_id.get(k) is not None and by_id[k].state == readiness.COMPLETED for k in ("convergence", "matlab"))
    return ResearchStatus(area, dataset, kind, configuration, done, found, LIMITATIONS)
