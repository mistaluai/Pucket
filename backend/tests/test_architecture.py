import ast
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1] / "app"
FORBIDDEN_HTTP_PACKAGES = {"fastapi", "starlette"}
FORBIDDEN_MODEL_PACKAGES = {"fastapi", "starlette", "pydantic", "pydantic_settings"}
FORBIDDEN_DB_PACKAGES = {"sqlalchemy", "psycopg", "alembic"}

TESTS_DIR = Path(__file__).resolve().parent
INTERNAL_ROOT_PACKAGES = {
    "core",
    "interfaces",
    "main",
    "models",
    "repositories",
    "routers",
    "schemas",
    "security",
    "services",
}


def _imported_root_modules(file_path: Path) -> set[str]:
    tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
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


def test_no_unprefixed_internal_imports():
    violations: list[str] = []
    backend_dir = APP_DIR.parent
    for root_dir in (APP_DIR, TESTS_DIR):
        for py_file in sorted(root_dir.rglob("*.py")):
            imported = _imported_root_modules(py_file)
            bad = imported & INTERNAL_ROOT_PACKAGES
            if bad:
                rel = py_file.relative_to(backend_dir)
                violations.append(f"{rel}: {sorted(bad)}")

    assert violations == [], f"Unprefixed internal imports found: {violations}"


def _imported_full_modules(file_path: Path) -> set[str]:
    tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            modules.add(node.module)
    return modules


def test_models_layer_has_no_framework_or_outer_layer_imports():
    violations: list[str] = []
    models_dir = APP_DIR / "models"
    for py_file in sorted(models_dir.rglob("*.py")):
        for mod in sorted(_imported_full_modules(py_file)):
            root = mod.split(".")[0]
            is_forbidden_pkg = root in FORBIDDEN_MODEL_PACKAGES
            is_outer_app_layer = mod == "app" or (
                mod.startswith("app.") and not mod.startswith("app.models")
            )
            if is_forbidden_pkg or is_outer_app_layer:
                rel = py_file.relative_to(APP_DIR)
                violations.append(f"{rel}: {mod}")

    assert violations == [], f"Outer dependencies leaked into app/models: {violations}"


def test_inner_layers_and_routers_do_not_import_database_packages():
    violations: list[str] = []
    for layer in ("models", "schemas", "services", "routers"):
        layer_dir = APP_DIR / layer
        for py_file in sorted(layer_dir.rglob("*.py")):
            for mod in sorted(_imported_full_modules(py_file)):
                root = mod.split(".")[0]
                if (
                    root in FORBIDDEN_DB_PACKAGES
                    or mod == "app.db"
                    or mod.startswith("app.db.")
                ):
                    rel = py_file.relative_to(APP_DIR)
                    violations.append(f"{rel}: {mod}")

    assert violations == [], f"Database layer leaked into inner layers: {violations}"
