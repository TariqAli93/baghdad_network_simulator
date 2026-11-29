"""Regenerate the fieldwork package NON-DESTRUCTIVELY and report how it differs from the existing one.

  uv run python backend/tools/fieldwork_regenerate.py --area tahrir_bab_al_sharqi_study \
      --variant osm+fp_3d_globfp --out outputs/datasets/tahrir_bab_al_sharqi_study/fieldwork-regenerated-YYYYMMDD \
      [--reference-rev db9b92d^] [--work DIR]

`scripts/fieldwork_package.py` always writes outputs/datasets/<area>/fieldwork/ (it has no output option), and
that folder is the configured observation worklist (configs/study_area.yaml `observations.worklist`). This tool
therefore never runs it on the repository: it copies the script UNCHANGED, the configuration files, the area's
height worklist and the dataset variant into a temporary root (--work, outside the repository) and runs it there,
so its own logic produces the package. The result is copied into --out, a folder that must not exist yet. Nothing
in the repository is overwritten, moved or deleted; the configured worklist stays as it is.

Existing observations are preserved: every filled row of the existing observation_template.csv and of any
observation file in data/raw/heights/<area>/ is carried into the new template unchanged (a building no longer
listed keeps its row, marked in the difference report). Nothing is filled in.

--reference-rev runs the same script a second time with `bns.geospatial.sites.shadowing_buildings` taken from that
git revision (read with `git show`, never checked out), on the same current data. If that run reproduces the
existing package, every difference is caused by the shadowing function and not by a data change; the report says
which. The difference report (fieldwork_diff.md, fieldwork_diff.csv) and the provenance (regeneration.json) are
written next to the new package.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "fieldwork_package.py"
PACKAGE_FILES = ("observation_priorities.csv", "observation_template.csv", "fieldwork_map.png", "fieldwork_map.pdf")
OBSERVATION_FIELDS = ("method_class", "height_m", "storeys", "method", "source", "date", "uncertainty_m",
                      "observer", "notes")
DATA_FIELDS = ("current_height_m", "current_category", "current_source", "footprint_m2", "x_m", "y_m")
WRAPPER = '''import runpy, sys, types
from pathlib import Path
src = Path(sys.argv[1]).read_text(encoding="utf-8")
old = types.ModuleType("bns_geospatial_sites_reference")
old.__file__ = sys.argv[1]
sys.modules[old.__name__] = old
exec(compile(src, sys.argv[1], "exec"), old.__dict__)
import bns.geospatial.sites as sites
sites.shadowing_buildings = old.shadowing_buildings
sys.argv = [sys.argv[2]] + sys.argv[3:]
runpy.run_path(sys.argv[0], run_name="__main__")
'''


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def stage(work: Path, area: str, variant: str) -> Path:
    """A temporary root with exactly what fieldwork_package.py reads."""
    root = work / "root"
    (root / "scripts").mkdir(parents=True)
    shutil.copy2(SCRIPT, root / "scripts" / SCRIPT.name)
    (root / "configs").mkdir()
    for p in (ROOT / "configs").glob("*.yaml"):
        shutil.copy2(p, root / "configs" / p.name)
    (root / "outputs" / "datasets" / area).mkdir(parents=True)
    shutil.copy2(ROOT / "outputs" / "datasets" / area / "height_worklist.csv",
                 root / "outputs" / "datasets" / area / "height_worklist.csv")
    shutil.copytree(ROOT / "data" / "scenes" / area / variant, root / "data" / "scenes" / area / variant)
    return root


def run(cmd: list[str], cwd: Path) -> str:
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)
    if p.returncode != 0:
        raise SystemExit(f"{' '.join(cmd)} failed ({p.returncode}):\n{p.stdout}\n{p.stderr}")
    return p.stdout.strip()


def read_priorities(path: Path) -> dict[str, dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return {r["building_id"]: r for r in csv.DictReader(f)}


def read_template(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        lines = [ln for ln in f if not ln.startswith("#")]
    return list(csv.DictReader(lines))


def filled(row: dict) -> bool:
    return any((row.get(k) or "").strip() for k in OBSERVATION_FIELDS)


def existing_observations(area: str, old_template: Path) -> tuple[dict[str, list[dict]], list[str]]:
    """building id -> the filled observation rows found (template and data/raw/heights/<area>/*.csv)."""
    found: dict[str, list[dict]] = {}
    sources = []
    files = [old_template] + sorted((ROOT / "data" / "raw" / "heights" / area).glob("*.csv"))
    for p in files:
        if not p.exists():
            continue
        sources.append(str(p.relative_to(ROOT)).replace("\\", "/"))
        for r in read_template(p):
            if r.get("building_id") and filled(r):
                found.setdefault(r["building_id"], []).append({**r, "_from": sources[-1]})
    return found, sources


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--area", required=True)
    ap.add_argument("--variant", required=True)
    ap.add_argument("--out", required=True, type=Path,
                    help="new folder (must not exist), inside outputs/datasets/<area>/")
    ap.add_argument("--reference-rev", default=None,
                    help="git revision whose shadowing_buildings reproduces the existing package (attribution)")
    ap.add_argument("--work", type=Path, default=None, help="temporary folder outside the repository")
    args = ap.parse_args()

    out = (ROOT / args.out).resolve() if not args.out.is_absolute() else args.out.resolve()
    allowed = (ROOT / "outputs" / "datasets" / args.area).resolve()
    if out.exists():
        print(f"{out} exists: this tool never overwrites a package. Choose a new folder.", file=sys.stderr)
        return 2
    if out.parent != allowed:
        print(f"--out must be a new folder directly inside {allowed}", file=sys.stderr)
        return 2
    existing = ROOT / "outputs" / "datasets" / args.area / "fieldwork"
    old_prio_path, old_tpl_path = existing / "observation_priorities.csv", existing / "observation_template.csv"
    work = Path(tempfile.mkdtemp(prefix="fieldwork-regen-", dir=args.work)).resolve()
    if ROOT.resolve() in [work, *work.parents]:
        print("--work must be outside the repository", file=sys.stderr)
        return 2
    before = {p.name: sha256(p) for p in existing.iterdir() if p.is_file()}

    # 1. the package, by the unmodified script on a temporary root
    new_root = stage(work / "current", args.area, args.variant)
    cmd = [sys.executable, str(new_root / "scripts" / SCRIPT.name), "--area", args.area, "--variant", args.variant]
    stdout_new = run(cmd, new_root)
    new_pkg = new_root / "outputs" / "datasets" / args.area / "fieldwork"

    # 2. attribution: the same script and data with the reference revision's shadowing function
    stdout_ref, ref = None, None
    if args.reference_rev:
        ref_root = stage(work / "reference", args.area, args.variant)
        ref_src = work / "sites_reference.py"
        ref_src.write_text(git("show", f"{args.reference_rev}:src/bns/geospatial/sites.py"), encoding="utf-8")
        wrapper = work / "with_reference_function.py"
        wrapper.write_text(WRAPPER, encoding="utf-8")
        stdout_ref = run([sys.executable, str(wrapper), str(ref_src), str(ref_root / "scripts" / SCRIPT.name),
                          "--area", args.area, "--variant", args.variant], ref_root)
        ref_pkg = ref_root / "outputs" / "datasets" / args.area / "fieldwork"
        ref = read_priorities(ref_pkg / "observation_priorities.csv")

    old, new = read_priorities(old_prio_path), read_priorities(new_pkg / "observation_priorities.csv")
    reproduces = None
    if ref is not None:
        cols = ("priority", "shadow_lines", "map_no") + DATA_FIELDS
        reproduces = set(ref) == set(old) and all(all(ref[b][c] == old[b][c] for c in cols) for b in old)

    # 3. carry existing observations into the new template, unchanged
    observations, obs_sources = existing_observations(args.area, old_tpl_path)
    template = read_template(new_pkg / "observation_template.csv")
    fields = list(template[0].keys()) if template else []
    carried, kept_unlisted = 0, []
    for row in template:
        for obs in observations.get(row["building_id"], [])[:1]:
            row.update({k: obs.get(k, "") for k in OBSERVATION_FIELDS})
            carried += 1
    extra = []
    for bid, rows in observations.items():
        if bid not in new:
            kept_unlisted.append(bid)
            extra += [{k: r.get(k, "") for k in fields} for r in rows]
    for bid, rows in observations.items():
        for r in rows[1:]:
            if bid in new:
                extra.append({k: r.get(k, "") for k in fields})

    # 4. write the new package (new folder only)
    out.mkdir(parents=False)
    for name in PACKAGE_FILES:
        if name != "observation_template.csv" and (new_pkg / name).exists():
            shutil.copy2(new_pkg / name, out / name)
    header = (new_pkg / "observation_template.csv").read_text(encoding="utf-8").splitlines()[0]
    with (out / "observation_template.csv").open("w", newline="", encoding="utf-8") as f:
        f.write(header + "\n")
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for row in template + extra:
            w.writerow(row)

    # 5. difference report
    order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3, "S": 4, "": 9}
    diff_rows = []
    for bid in sorted(set(old) | set(new), key=lambda b: (order[(new.get(b) or old.get(b))["priority"]], b)):
        o, n = old.get(bid), new.get(bid)
        changed_data = [c for c in DATA_FIELDS if o and n and o[c] != n[c]]
        if o and not n:
            change = "removed"
        elif n and not o:
            change = "added"
        elif o["priority"] != n["priority"]:
            change = f"{o['priority']} -> {n['priority']}"
        else:
            change = "unchanged priority"
        if change == "unchanged priority":
            reason = ""
        elif changed_data:
            reason = "data change: " + ", ".join(changed_data)
        elif reproduces:
            reason = (f"priority rule: P2 share of shadow lines recomputed with the current shadowing function "
                      f"(the {args.reference_rev} function reproduces the existing package on the same data)")
        else:
            reason = "priority rule: P2 share of shadow lines recomputed (current bns.geospatial.sites)"
        diff_rows.append({
            "building_id": bid, "change": change,
            "old_priority": o["priority"] if o else "", "new_priority": n["priority"] if n else "",
            "old_map_no": o["map_no"] if o else "", "new_map_no": n["map_no"] if n else "",
            "old_shadow_lines": o["shadow_lines"] if o else "", "new_shadow_lines": n["shadow_lines"] if n else "",
            "reference_shadow_lines": (ref.get(bid) or {}).get("shadow_lines", "") if ref else "",
            "data_fields_changed": ";".join(changed_data), "reason": reason,
            "has_observation": "yes" if bid in observations else "no",
        })
    with (out / "fieldwork_diff.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(diff_rows[0].keys()))
        w.writeheader()
        w.writerows(diff_rows)

    def count(d, p):
        return sum(r["priority"] == p for r in d.values())

    prios = ("P0", "P1", "P2", "P3", "S")
    p2_old = {b for b, r in old.items() if r["priority"] == "P2"}
    p2_new = {b for b, r in new.items() if r["priority"] == "P2"}
    req = ("P0", "P1", "P2", "S")
    req_old = {b for b, r in old.items() if r["priority"] in req}
    req_new = {b for b, r in new.items() if r["priority"] in req}
    data_changes = [r for r in diff_rows if r["data_fields_changed"]]
    after = {p.name: sha256(p) for p in existing.iterdir() if p.is_file()}
    md = [f"# Fieldwork package regenerated: {args.area} (difference report)", "",
          f"Generated {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')} by "
          "`backend/tools/fieldwork_regenerate.py`"
          f" (software commit `{git('rev-parse', '--short', 'HEAD').strip()}`), variant `{args.variant}`. "
          "**A proposal, not the configured worklist**: `configs/study_area.yaml` (`observations.worklist`) "
          f"still names `{old_prio_path.relative_to(ROOT).as_posix()}`, which was not changed. Adopting this list "
          "is the owner's decision.", "",
          "| Priority | Existing package | Regenerated |", "|---|---:|---:|"]
    md += [f"| {p} | {count(old, p)} | {count(new, p)} |" for p in prios]
    md += [f"| required (P0, P1, P2, S) | {len(req_old)} | {len(req_new)} |", "",
           f"- P2: {len(p2_old & p2_new)} in both, {len(p2_old - p2_new)} only in the existing package, "
           f"{len(p2_new - p2_old)} only in the regenerated one.",
           f"- Rows: {len(old)} existing, {len(new)} regenerated; "
           f"added {sum(r['change'] == 'added' for r in diff_rows)}, "
           f"removed {sum(r['change'] == 'removed' for r in diff_rows)}, priority changed "
           f"{sum('->' in r['change'] for r in diff_rows)}.",
           f"- Data changes (current height, category, source, footprint or position of a listed building between the "
           f"existing package and today's dataset): {len(data_changes)}.",
           ]
    if reproduces is not None:
        verdict = ("**reproduce the existing package exactly**" if reproduces
                   else "**do not** reproduce the existing package")
        md.append(f"- Attribution: the same script and data with `shadowing_buildings` from `{args.reference_rev}` "
                  f"{verdict} (priority, shadow lines, map number and data columns of every row)"
                  + (": every difference comes from the corrected shadowing function, none from the data."
                     if reproduces and not data_changes else "."))
    md += [f"- Observations preserved: {sum(len(v) for v in observations.values())} filled rows found in "
           f"{', '.join(f'`{s}`' for s in obs_sources) or 'no file'}; {carried} carried into the new template, "
           f"{len(kept_unlisted)} kept for buildings no longer listed.",
           f"- Existing package untouched: {len(before)} files, SHA-256 identical before and after: "
           f"{before == after}.",
           "", "## Buildings whose priority changed", "",
           "| Building | Change | Old map no. | New map no. | Shadow lines old / new | Reason |",
           "|---|---|---:|---:|---|---|"]
    md += [f"| {r['building_id']} | {r['change']} | {r['old_map_no']} | {r['new_map_no']} | "
           f"{r['old_shadow_lines']} / {r['new_shadow_lines']} | {r['reason']} |"
           for r in diff_rows if r["change"] != "unchanged priority"]
    md += ["", "Map numbers are renumbered by the script (priority order, then shadow lines, area, id): a building's "
           "map number changes even when its priority does not; the template and the map of this folder go together.",
           "", "Script output (regenerated):", "", "```", stdout_new.replace(str(new_root), "<temporary root>"), "```"]
    if stdout_ref:
        md += ["", f"Script output with the `{args.reference_rev}` function:", "", "```",
               stdout_ref.replace(str(work / 'reference' / 'root'), "<temporary root>"), "```"]
    (out / "fieldwork_diff.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (out / "regeneration.json").write_text(json.dumps({
        "command": " ".join(["uv run python backend/tools/fieldwork_regenerate.py", *sys.argv[1:]]),
        "software_commit": git("rev-parse", "HEAD").strip(),
        "working_tree_changes": [ln for ln in git("status", "--porcelain").splitlines() if ln.strip()],
        "script_sha256": sha256(SCRIPT),
        "inputs": {"height_worklist.csv": sha256(ROOT / "outputs" / "datasets" / args.area / "height_worklist.csv"),
                   "buildings.geojson": sha256(ROOT / "data" / "scenes" / args.area / args.variant
                                               / "buildings.geojson"),
                   **{f"configs/{p.name}": sha256(p) for p in sorted((ROOT / "configs").glob("*.yaml"))}},
        "existing_package_sha256": before, "existing_package_unchanged": before == after,
        "reference_rev": args.reference_rev, "reference_reproduces_existing": reproduces,
        "observations": {"sources": obs_sources, "filled_rows": sum(len(v) for v in observations.values()),
                         "carried": carried, "kept_unlisted": kept_unlisted},
        "work_folder": str(work),
    }, indent=1), encoding="utf-8")
    print(f"{out}: " + ", ".join(f"{p} {count(new, p)}" for p in prios)
          + f"; P2 both {len(p2_old & p2_new)}, only old {len(p2_old - p2_new)}, only new {len(p2_new - p2_old)}; "
          f"reference reproduces existing: {reproduces}; existing package unchanged: {before == after}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
