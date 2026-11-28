"""The two readers of docs/references.md keep different semantics on purpose (Phase 4 closure): the importer
(bns_studio.migration.importer.parse_registry) records the registry as it is, problems included; the core's
bns.app.sources.registry answers "what does this id cite" for the source panel. One fixture pins each difference."""

from __future__ import annotations

from bns.app import sources
from bns_studio.migration.importer import parse_registry

REGISTRY = """# References

| ID | Document | Used for | Check | Licence |
|---|---|---|---|---|
| `R-ONE` | First, https://example.org/one. | power | checked | CC BY |
| `R-ONE` | First again (a second row of the same id) | power | checked | CC BY |
| `R-BAD` | A row with a missing cell | x |
| `R-TWO` | Second | noise | checked | — |

| ID | Dataset | Used for | Check |
|---|---|---|---|
| `D-ONE` | A dataset, https://example.org/data | heights | checked |
"""


def _core(tmp_path) -> dict:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "references.md").write_text(REGISTRY, encoding="utf-8")
    return sources.registry(tmp_path)


def test_the_importer_keeps_every_row_and_reports_malformed_ones():
    rows, problems = parse_registry(REGISTRY)
    assert [r["key"] for r in rows] == ["R-ONE", "R-ONE", "R-TWO", "D-ONE"]        # duplicates kept: as recorded
    assert problems == ["R-BAD: 3 cells, the table header has 5"]                   # reported, not dropped silently
    assert rows[0]["url"] == "https://example.org/one" and rows[0]["licence"] == "CC BY"
    assert rows[3]["title"] == ""                                                   # only Document/Reference/Source


def test_the_core_keeps_the_first_row_per_id_and_reads_every_title_column(tmp_path):
    reg = _core(tmp_path)
    assert list(reg) == ["R-ONE", "R-TWO", "D-ONE"]                                 # first row wins, malformed skipped
    assert reg["R-ONE"]["title"].startswith("First,") and reg["R-ONE"]["url"] == "https://example.org/one"
    assert reg["D-ONE"]["title"].startswith("A dataset") and reg["D-ONE"]["url"] == "https://example.org/data"


def test_both_read_the_real_registry_with_the_same_ids(tmp_path):
    """On the repository's registry the difference does not matter today: the same ids, the same URLs."""
    from bns.runtime import PROJECT_ROOT
    rows, problems = parse_registry((PROJECT_ROOT / "docs" / "references.md").read_text(encoding="utf-8"))
    reg = sources.registry(PROJECT_ROOT)
    assert problems == []
    assert {r["key"] for r in rows} == set(reg)
    first = {}
    for r in rows:
        first.setdefault(r["key"], r)
    assert {k: v["url"] for k, v in first.items()} == {k: v["url"] for k, v in reg.items()}
