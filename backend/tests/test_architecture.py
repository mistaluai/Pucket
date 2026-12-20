import ast
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1] / "app"
FORBIDDEN_HTTP_PACKAGES = {"fastapi", "starlette"}


def _imported_root_modules(file_path: Path) -> set[str]:
    tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def test_inner_layers_do_not_import_fastapi_or_starlette():
    violations: list[str] = []
    for layer in ("models", "schemas", "services"):
        layer_dir = APP_DIR / layer
        for py_file in sorted(layer_dir.rglob("*.py")):
            imported = _imported_root_modules(py_file)
            bad = imported & FORBIDDEN_HTTP_PACKAGES
            if bad:
                rel = py_file.relative_to(APP_DIR)
                violations.append(f"{rel}: {sorted(bad)}")

    assert violations == [], f"HTTP framework leaked into inner layers: {violations}"
