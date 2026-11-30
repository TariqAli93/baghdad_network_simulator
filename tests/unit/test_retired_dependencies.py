"""Guard against accidental runtime imports of the retired web UI stack."""
import ast
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RETIRED = {"streamlit", "plotly"}


def test_retired_dependencies_are_not_locked():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    packages = {p["name"] for p in lock["package"]}
    assert not (RETIRED & packages)
    assert "python-multipart" in packages
    assert any(d.startswith("python-multipart==") for d in project["project"]["dependencies"])


def test_retired_ui_imports_are_absent_from_runtime():
    offenders = []
    for directory in ("src", "backend/bns_studio", "scripts"):
        for path in (ROOT / directory).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))):
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or ""]
                else:
                    continue
                for name in names:
                    if name.split(".")[0] in RETIRED:
                        offenders.append(f"{path.relative_to(ROOT)}:{node.lineno}: {name}")
    assert offenders == []
