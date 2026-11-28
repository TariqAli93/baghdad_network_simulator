"""Phase 2 gate for jobs and events: real simulations through the job table, watched on the event stream.

  uv run python backend/tools/phase2_jobs_check.py [--port 8612] [--out docs/web-studio/phase2-jobs-check.json]

Starts its own studio server (python -m bns_studio, a separate data folder outputs/studio/phase2-jobs-check so the
user's studio database is untouched) and follows GET /api/v1/events like a browser (Last-Event-ID on reconnect).
Configurations: the demonstration experiment, one station, preview profile, research-baseline radio values, with a
sector-1 bearing that the path-gain cache does not hold yet (checked before each job; nothing is saved in
outputs/experiments). The runs are ordinary immutable run folders (custom experiments).

A  1.8 GHz: submitted (and again with the same Idempotency-Key and as a duplicate), runs to completion.
B  1.8 + 3.5 GHz (two workers, one per band): cancelled once the 1.8 GHz traces are committed; the cache keeps them;
   resumed: the new run reports them cached and traces only 3.5 GHz.
C  1.8 GHz: the server process is killed mid-trace (the run process is not), restarted, and re-attaches the run.
D  1.8 GHz: the server and the run process are both killed mid-trace; after the restart the job is interrupted;
   resumed, the new job runs to completion.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import replace
from pathlib import Path

import httpx
import psutil

from bns.app import experiments as xp
from bns.app import workspace as ws
from bns.runtime import PROJECT_ROOT
from bns.simulation.cache import PathGainCache

ROOT = PROJECT_ROOT
BEARINGS = (11.0, 13.0, 17.0, 19.0, 23.0, 29.0, 31.0, 37.0, 41.0, 43.0, 47.0, 53.0, 59.0, 61.0, 67.0, 71.0)


def configuration(name: str, carriers: list[str], used: set[float]) -> tuple[dict, dict[str, int]]:
    base = xp.load(ROOT, "demo-research-baseline-network")
    exp = copy.deepcopy(base.to_dict())
    exp.update(experiment_id=f"phase2-jobs-{name.lower()}", name=f"Phase 2 jobs check {name} (2026-11-28)",
               profile="preview", cell_size_m=25.0, rays_per_site=100_000_000, origin={}, notes=(
                   "Web studio Phase 2: job table and event stream; one station, preview profile; sector-1 bearing "
                   "chosen so the run traces."))
    for c in exp["carriers"]:
        c["selected"] = c["id"] in carriers
    cache = PathGainCache(ROOT / "data" / "cache" / "pathgain")
    station = ws.Station.from_dict(exp["stations"][0])
    for bearing in BEARINGS:
        if bearing in used:
            continue
        exp["stations"] = [{**exp["stations"][0], "azimuth_deg": bearing}]
        ctx = xp.context(ROOT, xp.Experiment.from_dict(exp))
        status = ws.trace_status(ws.jobs(ctx, [replace(station, azimuth_deg=bearing)],
                                         [c for c in exp["carriers"] if c["selected"]]), cache)
        missing = {c: len(status[c].missing_keys) for c in carriers}
        if all(missing.values()):
            used.add(bearing)
            return exp, missing
    raise SystemExit(f"{name}: every candidate bearing is already cached")


def missing_now(exp: dict, carriers: list[str]) -> dict[str, int]:
    cache = PathGainCache(ROOT / "data" / "cache" / "pathgain")
    ctx = xp.context(ROOT, xp.Experiment.from_dict(exp))
    st = ws.Station.from_dict(exp["stations"][0])
    status = ws.trace_status(ws.jobs(ctx, [st], [c for c in exp["carriers"] if c["id"] in carriers]), cache)
    return {c: len(status[c].missing_keys) for c in carriers}


class Server:
    def __init__(self, port: int, data: Path, log: Path):
        self.port, self.data, self.log, self.proc = port, data, log, None

    def start(self) -> float:
        t0 = time.time()
        env = {**os.environ, "BNS_STUDIO_DATA": str(self.data), "PYTHONUNBUFFERED": "1"}
        out = open(self.log, "a", encoding="utf-8")
        self.proc = subprocess.Popen([sys.executable, "-m", "bns_studio", "--no-browser", "--port", str(self.port)],
                                     cwd=ROOT, env=env, stdout=out, stderr=subprocess.STDOUT)
        for _ in range(240):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/v1/health", timeout=2) as r:
                    if r.status == 200:
                        return time.time() - t0
            except OSError:
                pass
            time.sleep(0.25)
        raise SystemExit("the server did not start")

    def kill(self) -> None:
        """A hard stop of the server process tree only (never its run processes: they are in their own group and
        are found by pid from the job table)."""
        procs = []
        try:
            root = psutil.Process(self.proc.pid)
            procs = [root] + [c for c in root.children(recursive=True) if "bns_studio" in " ".join(c.cmdline())]
        except psutil.NoSuchProcess:
            pass
        for p in procs:
            try:
                p.kill()
            except psutil.NoSuchProcess:
                pass
        psutil.wait_procs(procs, timeout=10)

    def stop(self) -> None:
        self.kill()


class Api:
    def __init__(self, port: int):
        self.base, self.token = f"http://127.0.0.1:{port}", ""

    def refresh(self) -> None:
        self.token = self.get("/api/v1/session")["csrf_token"]

    def call(self, method: str, path: str, body: dict | None = None, headers: dict | None = None) -> tuple[int, dict]:
        req = urllib.request.Request(self.base + path, method=method,
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"content-type": "application/json", "x-csrf-token": self.token,
                                              **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode() or "{}")

    def get(self, path: str) -> dict:
        return self.call("GET", path)[1]


class Listener(threading.Thread):
    """A browser-like EventSource: records every frame; on a lost connection waits 3 s and reconnects with
    Last-Event-ID."""

    def __init__(self, port: int):
        super().__init__(daemon=True)
        self.url, self.last, self.events, self.connections, self.stopping = \
            f"http://127.0.0.1:{port}/api/v1/events", None, [], [], False
        self.lock = threading.Lock()

    def run(self) -> None:
        while not self.stopping:
            headers = {"accept-encoding": "gzip"} | ({"last-event-id": str(self.last)} if self.last is not None else {})
            t0 = time.time()
            try:
                with httpx.Client(timeout=httpx.Timeout(10, read=30)) as c, c.stream("GET", self.url,
                                                                                    headers=headers) as r:
                    self.connections.append({"at": t0, "status": r.status_code, "last_event_id": self.last,
                                             "content_encoding": r.headers.get("content-encoding")})
                    frame: dict = {}
                    for line in r.iter_lines():
                        if self.stopping:
                            return
                        if line == "":
                            if "event" in frame:
                                self._record(frame)
                            frame = {}
                        elif line.startswith(":"):
                            self._record({"event": "heartbeat"})
                        elif ": " in line:
                            k, v = line.split(": ", 1)
                            frame[k] = v
            except (httpx.HTTPError, OSError):
                pass
            time.sleep(3.0)

    def _record(self, frame: dict) -> None:
        data = json.loads(frame["data"]) if "data" in frame else {}
        if "id" in frame:
            self.last = int(frame["id"])
        with self.lock:
            self.events.append({"t": time.time(), "id": int(frame["id"]) if "id" in frame else None,
                                "event": frame["event"], "type": data.get("type"), "entity": data.get("entity_id"),
                                "payload": data.get("payload", data)})

    def wait(self, pred, timeout: float, after: int = 0) -> dict:
        end = time.time() + timeout
        while time.time() < end:
            with self.lock:
                for e in self.events[after:]:
                    if pred(e):
                        return e
            time.sleep(0.2)
        raise SystemExit(f"timed out waiting for an event ({timeout} s)")

    def of(self, job_id: str) -> list[dict]:
        with self.lock:
            return [e for e in self.events if e["entity"] == job_id]


def state_is(job_id: str, to: str):
    return lambda e: e["entity"] == job_id and e["type"] == "job.state" and e["payload"].get("to") == to


def summary(events: list[dict]) -> dict:
    counts: dict[str, int] = {}
    for e in events:
        counts[e["type"] or e["event"]] = counts.get(e["type"] or e["event"], 0) + 1
    states = [e["payload"].get("to") for e in events if e["type"] in ("job.state", "job.created")]
    return {"count": len(events), "by_type": counts, "states": states,
            "seconds": round(events[-1]["t"] - events[0]["t"], 1) if events else 0}


def job_record(api: Api, job_id: str) -> dict:
    j = api.get(f"/api/v1/jobs/{job_id}")
    return {k: j[k] for k in ("job_id", "state", "done", "total", "committed", "retries", "output_run", "run_id",
                              "resumed_from", "input_hash", "checkpoints", "error", "elapsed_seconds")} | {
        "attempt_exit_codes": [a.get("exit_code") for a in j["attempts"]]}


def kill_tree(pid: int) -> None:
    try:
        p = psutil.Process(pid)
        procs = [p] + p.children(recursive=True)
    except psutil.NoSuchProcess:
        return
    for q in procs:
        try:
            q.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(procs, timeout=10)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8612)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    data = ROOT / "outputs" / "studio" / "phase2-jobs-check"
    data.mkdir(parents=True, exist_ok=True)
    server = Server(args.port, data, data / "server.log")
    used: set[float] = set()
    plan = {n: configuration(n, c, used) for n, c in (("A", ["lte_1800"]), ("B", ["lte_1800", "nr_3500"]),
                                                       ("C", ["lte_1800"]), ("D", ["lte_1800"]))}
    for n, (exp, missing) in plan.items():
        print(f"{n}: bearing {exp['stations'][0]['azimuth_deg']}°, missing {missing}", flush=True)
    result: dict = {"date": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "port": args.port, "data_dir": str(data),
                    "configurations": {n: {"bearing_deg": e["stations"][0]["azimuth_deg"], "missing_before": m}
                                       for n, (e, m) in plan.items()}}
    result["server_start_seconds"] = round(server.start(), 2)
    api = Api(args.port)
    api.refresh()
    listener = Listener(args.port)
    listener.start()
    time.sleep(1.5)
    try:
        # ---------------------------------------------------------------- A: complete
        exp, _ = plan["A"]
        body = {"experiment": exp, "carriers": ["lte_1800"]}
        t0 = time.time()
        key = f"phase2-check-A-{int(t0)}"                       # one key per check run
        code, a = api.call("POST", "/api/v1/jobs", body, {"Idempotency-Key": key})
        assert code == 202, (code, a)
        code2, a2 = api.call("POST", "/api/v1/jobs", body, {"Idempotency-Key": key})
        conflict, _ = api.call("POST", "/api/v1/jobs", {**body, "coverage_target": 0.9}, {"Idempotency-Key": key})
        code3, a3 = api.call("POST", "/api/v1/jobs", body)
        print(f"A {a['job_id']} {a['state']} (HTTP {code}); same key -> {a2['job_id'] == a['job_id']}, "
              f"duplicate -> {a3['job_id'] == a['job_id']}", flush=True)
        started = listener.wait(state_is(a["job_id"], "running"), 60)
        done = listener.wait(state_is(a["job_id"], "completed"), 900)
        rec = job_record(api, a["job_id"])
        run_dirs = list(ROOT.glob(f"outputs/runs/*/{rec['output_run']}")) if rec["output_run"] else []
        result["A"] = {"job": rec, "http": [code, code2, code3], "same_key_other_body_http": conflict,
                       "same_key_same_job": a2["job_id"] == a["job_id"],
                       "duplicate_same_job": a3["job_id"] == a["job_id"],
                       "queued_to_running_s": round(started["t"] - t0, 2),
                       "running_to_completed_s": round(done["t"] - started["t"], 1),
                       "run_folder_exists": bool(run_dirs), "events": summary(listener.of(a["job_id"])),
                       "missing_after": missing_now(exp, ["lte_1800"])}
        print("A", json.dumps(result["A"]["events"]), flush=True)

        # ---------------------------------------------------------------- B: cancel mid-trace, resume
        exp, _ = plan["B"]
        body = {"experiment": exp, "carriers": ["lte_1800", "nr_3500"]}
        _, b = api.call("POST", "/api/v1/jobs", body)
        listener.wait(lambda e: e["entity"] == b["job_id"] and e["type"] == "job.checkpoint"
                      and e["payload"].get("traces_committed", 0) >= 3, 900)
        # the 1.8 GHz worker committed; wait until the 3.5 GHz worker is tracing, then cancel
        listener.wait(lambda e: e["entity"] == b["job_id"] and e["type"] in ("job.progress", "job.attempt")
                      and e["payload"].get("committed") == 3, 120)
        time.sleep(4.0)
        t_cancel = time.time()
        cancel_code, c1 = api.call("POST", f"/api/v1/jobs/{b['job_id']}/cancel")
        cancel_code2, c2 = api.call("POST", f"/api/v1/jobs/{b['job_id']}/cancel")
        cancelled = listener.wait(state_is(b["job_id"], "cancelled"), 300)
        rec_b = job_record(api, b["job_id"])
        cache_after_cancel = missing_now(exp, ["lte_1800", "nr_3500"])
        code, r = api.call("POST", f"/api/v1/jobs/{b['job_id']}/resume")
        ckpt = listener.wait(lambda e: e["entity"] == r["job_id"] and e["type"] == "job.checkpoint", 300)
        done_r = listener.wait(state_is(r["job_id"], "completed"), 900)
        result["B"] = {"job": rec_b, "cancel_http": [cancel_code, cancel_code2],
                       "cancel_states": [c1["state"], c2["state"]],
                       "cancel_revisions": [c1["revision"], c2["revision"]],
                       "cancel_to_cancelled_s": round(cancelled["t"] - t_cancel, 2),
                       "missing_after_cancel": cache_after_cancel, "events": summary(listener.of(b["job_id"])),
                       "resume": {"job": job_record(api, r["job_id"]), "http": code,
                                  "first_checkpoint": ckpt["payload"],
                                  "running_to_completed_s": round(done_r["t"] - ckpt["t"], 1),
                                  "events": summary(listener.of(r["job_id"]))},
                       "missing_after_resume": missing_now(exp, ["lte_1800", "nr_3500"])}
        print("B", json.dumps({k: result["B"][k] for k in ("cancel_states", "missing_after_cancel")}), flush=True)

        # ---------------------------------------------------------------- C: server killed, run re-attached
        exp, _ = plan["C"]
        _, cj = api.call("POST", "/api/v1/jobs", {"experiment": exp, "carriers": ["lte_1800"]})
        listener.wait(lambda e: e["entity"] == cj["job_id"] and e["type"] == "job.progress"
                      and e["payload"].get("done", 0) >= 1, 900)
        before = api.get(f"/api/v1/jobs/{cj['job_id']}")
        t_kill = time.time()
        server.kill()
        alive_after_kill = psutil.pid_exists(before["pid"])
        time.sleep(3.0)
        restart_s = server.start()
        api.refresh()
        reattached = listener.wait(lambda e: e["entity"] == cj["job_id"] and e["type"] == "job.reattached", 120)
        done_c = listener.wait(state_is(cj["job_id"], "completed"), 900)
        rec_c = job_record(api, cj["job_id"])
        lines = api.get(f"/api/v1/jobs/{cj['job_id']}/events?limit=1000")["items"]
        numbers = [e["payload"]["line"] for e in lines if "line" in e["payload"]]
        result["C"] = {"job": rec_c, "pid": before["pid"], "run_alive_after_server_kill": alive_after_kill,
                       "progress_at_kill": [before["done"], before["total"]], "restart_s": round(restart_s, 2),
                       "kill_to_reattached_s": round(reattached["t"] - t_kill, 1),
                       "owner_before": before["owner"], "owner_after": api.get(f"/api/v1/jobs/{cj['job_id']}")["owner"],
                       "log_lines_recorded": len(numbers), "log_lines_unique_contiguous":
                           numbers == list(range(len(numbers))),
                       "completed_after_restart_s": round(done_c["t"] - reattached["t"], 1),
                       "events": summary(listener.of(cj["job_id"]))}
        print("C", json.dumps({k: result["C"][k] for k in ("run_alive_after_server_kill", "kill_to_reattached_s",
                                                          "log_lines_unique_contiguous")}), flush=True)

        # ---------------------------------------------------------------- D: server and run killed → interrupted
        exp, _ = plan["D"]
        _, dj = api.call("POST", "/api/v1/jobs", {"experiment": exp, "carriers": ["lte_1800"]})
        listener.wait(lambda e: e["entity"] == dj["job_id"] and e["type"] == "job.progress"
                      and e["payload"].get("done", 0) >= 1, 900)
        before = api.get(f"/api/v1/jobs/{dj['job_id']}")
        server.kill()
        kill_tree(before["pid"])
        time.sleep(3.0)
        server.start()
        api.refresh()
        interrupted = listener.wait(state_is(dj["job_id"], "interrupted"), 120)
        code, rj = api.call("POST", f"/api/v1/jobs/{dj['job_id']}/resume")
        ckpt_d = listener.wait(lambda e: e["entity"] == rj["job_id"] and e["type"] == "job.checkpoint", 300)
        done_d = listener.wait(state_is(rj["job_id"], "completed"), 900)
        result["D"] = {"job": job_record(api, dj["job_id"]), "reason": interrupted["payload"].get("reason"),
                       "resume": {"job": job_record(api, rj["job_id"]), "http": code,
                                  "first_checkpoint": ckpt_d["payload"],
                                  "running_to_completed_s": round(done_d["t"] - ckpt_d["t"], 1)},
                       "events": summary(listener.of(dj["job_id"]))}
        print("D", json.dumps({"state": result["D"]["job"]["state"], "reason": result["D"]["reason"]}), flush=True)
    finally:
        listener.stopping = True
        with listener.lock:
            all_events = list(listener.events)
        result["stream"] = {"connections": listener.connections, "frames": len(all_events),
                            "by_event": {k: sum(1 for e in all_events if e["event"] == k)
                                         for k in sorted({e["event"] for e in all_events})},
                            "ids_strictly_increasing": all(
                                a["id"] < b["id"] for a, b in zip(
                                    [e for e in all_events if e["id"] is not None and e["event"] not in ("hello",)],
                                    [e for e in all_events if e["id"] is not None and e["event"] not in ("hello",)][1:],
                                    strict=False))}
        server.stop()
    print(json.dumps(result, indent=1, ensure_ascii=False)[:6000], flush=True)
    if args.out:
        args.out.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
