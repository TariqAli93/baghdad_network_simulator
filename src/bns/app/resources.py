"""Resources a simulation run needs, checked before it is queued.

Study areas of any size can be created (warnings only); what a run of a large area needs is checked here, before
anything executes. The estimate is array arithmetic over what the run holds, not a model of the ray tracer:

- memory: the run's evaluation (scripts/run_workspace.py -> bns.app.workspace.evaluate) loads every path-gain map
  a carrier's results need (its own sectors and those of overlapping carriers), stacks them with their loss maps
  and computes the network in float64. Its measured peak was 7.2-10.3 stacks of [sector, y, x] float64 for 6-60
  sectors (tracemalloc, tests/unit/test_resources.py keeps the estimate above the measurement), plus the layers
  every evaluated carrier keeps, the maps the run keeps loaded (it memoises every map it reads) and every
  station's own SINR layer (bns.app.run_record.extras). A trace itself stays under 1 GB whatever the grid
  (docs/benchmarks.md, E5) and
  runs in its own worker, so it is not part of this estimate.
- disk: every new cache entry is one float64 map (bns.simulation.cache; compressed, so this is an upper bound),
  and the run records its layers per carrier (bns.app.run_record).

Only what this computer cannot provide is refused: more memory than it has in total, or more disk than is free.
Memory that is in use by other programs now is a warning (a queued run may start later). These are technical
limits, never scientific ones (CLAUDE.md: only technical problems stop a run).
"""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

BYTES_PER_VALUE = 8            # float64: cache entries and every radio array
STACK_COPIES = 8               # peak of one carrier's evaluation, in sector stacks (measured 7.2-7.4 for 24-60 sectors)
CELL_ARRAYS = 32               # [y, x] arrays per evaluated carrier: kept layers and temporaries (covers the
                               # measured 10.3 stacks of a 6-sector evaluation together with STACK_COPIES)
RUN_LAYERS = 9                 # layers a run records per carrier (bns_studio.services.design.RUN_LAYERS)
ENTRY_OVERHEAD_BYTES = 4096    # npz container and metadata of one cache entry
DISK_WARN_SHARE = 0.5          # a run that would use more than half of the free disk: a warning
BASIS = ("float64 arrays of the run's evaluation (measured peak 7.2-10.3 sector stacks) and its new cache entries; "
         "a trace stays under 1 GB in its own worker (docs/benchmarks.md, E5)")


@dataclass(frozen=True)
class Estimate:
    cells: int
    carriers: int
    to_trace: int
    memory_bytes: int
    disk_bytes: int


@dataclass(frozen=True)
class Machine:
    memory_total_bytes: int | None
    memory_available_bytes: int | None
    disk_free_bytes: int | None


@dataclass(frozen=True)
class Issue:
    code: str
    severity: str              # "error" (the run is refused) or "warning"
    message: str
    details: dict = field(default_factory=dict)


def estimate(*, cells: int, evaluation_sectors: dict[str, int], to_trace: int, loaded_maps: int = 0,
             station_layers: int = 0) -> Estimate:
    """What a run needs. `cells`: cells of the receiver grid (every map covers the whole grid); `evaluation_sectors`:
    per evaluated carrier, the sector maps its results load (bns.app.workspace.evaluation_jobs); `to_trace`: traces
    not yet in the cache; `loaded_maps`: distinct cached maps the evaluation keeps loaded for the whole run
    (scripts/run_workspace.py memoises every map it reads); `station_layers`: [y, x] maps kept per station and
    carrier (bns.app.run_record.extras keeps every station's SINR alone)."""
    counts = (cells, to_trace, loaded_maps, station_layers, *evaluation_sectors.values())
    if any(n < 0 for n in counts):
        raise ValueError("Cell, sector, map and trace counts cannot be negative.")
    per_map = BYTES_PER_VALUE * int(cells)
    evaluated = [n for n in evaluation_sectors.values() if n > 0]
    memory = ((STACK_COPIES * max(evaluated) + len(evaluated) * CELL_ARRAYS + int(loaded_maps)
               + int(station_layers)) * per_map) if evaluated else 0
    disk = int(to_trace) * (per_map + ENTRY_OVERHEAD_BYTES) + len(evaluated) * RUN_LAYERS * per_map
    return Estimate(int(cells), len(evaluated), int(to_trace), memory, disk)


def for_run(ctx, stations, experiment_carriers: list[dict], requested: list[str], has) -> Estimate:
    """The estimate of the run scripts/run_workspace.py would make: the same carriers (workspace.run_scope) and jobs;
    `has(key)` says whether a trace is in the path-gain cache."""
    from bns.app import workspace as ws

    _, evaluated, traced = ws.run_scope(experiment_carriers, requested, stations)
    design = ws.jobs(ctx, stations, traced) if evaluated else {}
    unique = {sj.job.key() for js in design.values() for sj in js}
    enabled = [s for s in stations if s.enabled]
    return estimate(cells=int(np.prod(ctx.exp.grid.shape)),
                    evaluation_sectors={c["id"]: len(ws.evaluation_jobs(design, traced, c["id"])) for c in evaluated},
                    to_trace=sum(1 for k in unique if not has(k)), loaded_maps=len(unique),
                    station_layers=sum(len(ws.transmitting(enabled, c["id"])) for c in evaluated))


def for_jobs(*, cells: int, jobs_by_carrier: dict, has, kept_maps: int = 0) -> Estimate:
    """The estimate of an experiment script (run_multi_site, plan_sites, run_single_site): every traced map stays
    loaded (bns.simulation.propagation.compute returns them all), one carrier's sector stack is evaluated at a time,
    and `kept_maps` [y, x] maps are kept beside the results (for example every site alone)."""
    unique = {j.key() for js in jobs_by_carrier.values() for j in js}
    return estimate(cells=cells, evaluation_sectors={c: len(js) for c, js in jobs_by_carrier.items()},
                    to_trace=sum(1 for k in unique if not has(k)), loaded_maps=len(unique), station_layers=kept_maps)


def _existing(path: Path) -> Path:
    path = Path(path).absolute()
    while not path.exists() and path.parent != path:
        path = path.parent
    return path


def machine(folder: Path) -> Machine:
    """This computer's memory (psutil) and the free disk where the run writes (`folder` or its nearest existing
    parent). A value that cannot be read is None and is not checked."""
    total = available = free = None
    try:
        import psutil

        vm = psutil.virtual_memory()
        total, available = int(vm.total), int(vm.available)
    except Exception:                                   # no psutil or no reading on this platform
        pass
    try:
        free = int(shutil.disk_usage(_existing(folder)).free)
    except OSError:
        pass
    return Machine(total, available, free)


def _gb(n: int) -> str:
    return f"{n / 1024**3:.1f} GB"


def check(need: Estimate, have: Machine) -> list[Issue]:
    out = []
    if have.memory_total_bytes is not None and need.memory_bytes > have.memory_total_bytes:
        out.append(Issue("insufficient_memory", "error",
                         f"The run's evaluation needs about {_gb(need.memory_bytes)} of memory; this computer has "
                         f"{_gb(have.memory_total_bytes)}. Use a coarser profile, fewer stations or carriers, or a "
                         "smaller study area", {"needed_bytes": need.memory_bytes,
                                                "total_bytes": have.memory_total_bytes}))
    elif have.memory_available_bytes is not None and need.memory_bytes > have.memory_available_bytes:
        out.append(Issue("memory_low", "warning",
                         f"The run's evaluation needs about {_gb(need.memory_bytes)} of memory; "
                         f"{_gb(have.memory_available_bytes)} is free now. Close other programs before it starts",
                         {"needed_bytes": need.memory_bytes, "available_bytes": have.memory_available_bytes}))
    if have.disk_free_bytes is not None:
        details = {"needed_bytes": need.disk_bytes, "free_bytes": have.disk_free_bytes}
        if need.disk_bytes > have.disk_free_bytes:
            out.append(Issue("insufficient_disk", "error",
                             f"The run writes up to {_gb(need.disk_bytes)}; {_gb(have.disk_free_bytes)} is free on "
                             "the workspace drive", details))
        elif need.disk_bytes > DISK_WARN_SHARE * have.disk_free_bytes:
            out.append(Issue("disk_low", "warning",
                             f"The run writes up to {_gb(need.disk_bytes)}, more than half of the "
                             f"{_gb(have.disk_free_bytes)} free on the workspace drive", details))
    return out


def errors(issues: list[Issue]) -> list[Issue]:
    return [i for i in issues if i.severity == "error"]


def summary(need: Estimate, have: Machine, issues: list[Issue]) -> dict:
    """The estimate, the machine and the issues, as the API returns them."""
    return {**asdict(need), "machine": asdict(have), "issues": [asdict(i) for i in issues], "basis": BASIS}


def gate(need: Estimate, folder: Path, emit) -> bool:
    """The check of a command-line run before it traces: one `RESOURCES {json}` line, a `WARNING` line per warning,
    and for what this computer cannot provide an `ERROR` line (the run log's error) and False: the script stops."""
    have = machine(folder)
    issues = check(need, have)
    emit("RESOURCES " + json.dumps(summary(need, have, issues)))
    for i in issues:
        emit(("ERROR " if i.severity == "error" else "WARNING ") + i.message)
    return not errors(issues)
