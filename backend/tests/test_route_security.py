import inspect
from collections.abc import Iterator
from typing import Any

from fastapi import status
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute
from fastapi.security import HTTPBearer
from starlette.routing import Route

from app.main import app
from app.repositories.mock.auth_mock_repository import SEED_COLLAB_ID
from app.repositories.mock.evaluation_mock_repository import (
    SEED_EVALUATION_SCHEMA_ID,
    SEED_RUN_IDS,
)
from app.repositories.mock.experiment_mock_repository import SEED_EXPERIMENT_ID
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID

RouteKey = tuple[str, str]

ALLOWED_BUILTIN_STARLETTE_PATHS: frozenset[str] = frozenset(
    {
        "/openapi.json",
        "/docs",
        "/docs/oauth2-redirect",
        "/redoc",
    }
)

PUBLIC_ROUTES: frozenset[RouteKey] = frozenset(
    {
        ("GET", "/health"),
        ("GET", "/health/ready"),
        ("POST", "/auth/register"),
        ("POST", "/auth/login"),
    }
)

AUTHENTICATED_ROUTES: frozenset[RouteKey] = frozenset(
    {
        ("POST", "/auth/logout"),
        ("GET", "/auth/me"),
        ("POST", "/projects"),
        ("GET", "/projects"),
    }
)

PROJECT_COLLABORATOR_ROUTES: frozenset[RouteKey] = frozenset(
    {
        ("GET", "/projects/{project_id}"),
        ("GET", "/projects/{project_id}/members"),
        ("POST", "/projects/{project_id}/prompts"),
        ("GET", "/projects/{project_id}/prompts"),
        ("GET", "/projects/{project_id}/prompts/{prompt_name}"),
        ("DELETE", "/projects/{project_id}/prompts/{prompt_name}"),
        ("POST", "/projects/{project_id}/prompts/{prompt_name}/restore"),
        ("POST", "/projects/{project_id}/prompts/{prompt_name}/versions"),
        ("GET", "/projects/{project_id}/prompts/{prompt_name}/versions"),
        (
            "GET",
            "/projects/{project_id}/prompts/{prompt_name}/versions/labels/{label_value}",
        ),
        ("GET", "/projects/{project_id}/prompts/{prompt_name}/versions/compare"),
        (
            "GET",
            "/projects/{project_id}/prompts/{prompt_name}/versions/{version_number}",
        ),
        ("PUT", "/projects/{project_id}/prompts/{prompt_name}/labels/{label_value}"),
        (
            "DELETE",
            "/projects/{project_id}/prompts/{prompt_name}/labels/{label_value}",
        ),
        ("POST", "/projects/{project_id}/evaluation-schemas"),
        ("GET", "/projects/{project_id}/evaluation-schemas"),
        ("GET", "/projects/{project_id}/evaluation-schemas/{schema_id}"),
        ("PATCH", "/projects/{project_id}/evaluation-schemas/{schema_id}"),
        ("DELETE", "/projects/{project_id}/evaluation-schemas/{schema_id}"),
        ("POST", "/projects/{project_id}/evaluation-schemas/{schema_id}/restore"),
        ("POST", "/projects/{project_id}/runs"),
        ("GET", "/projects/{project_id}/runs"),
        ("GET", "/projects/{project_id}/runs/{run_id}"),
        ("GET", "/projects/{project_id}/runs/{run_id}/payload"),
        ("POST", "/projects/{project_id}/experiments"),
        ("GET", "/projects/{project_id}/experiments"),
        ("GET", "/projects/{project_id}/experiments/{experiment_id}"),
        ("PATCH", "/projects/{project_id}/experiments/{experiment_id}/status"),
        ("POST", "/projects/{project_id}/experiments/{experiment_id}/resolve"),
        ("GET", "/projects/{project_id}/experiments/{experiment_id}/metrics"),
    }
)

API_KEY_ALLOWED_ROUTES: frozenset[RouteKey] = frozenset(
    {
        ("GET", "/projects/{project_id}/prompts"),
        ("GET", "/projects/{project_id}/prompts/{prompt_name}"),
        ("GET", "/projects/{project_id}/prompts/{prompt_name}/versions"),
        (
            "GET",
            "/projects/{project_id}/prompts/{prompt_name}/versions/labels/{label_value}",
        ),
        (
            "GET",
            "/projects/{project_id}/prompts/{prompt_name}/versions/{version_number}",
        ),
        ("POST", "/projects/{project_id}/runs"),
        ("GET", "/projects/{project_id}/experiments"),
        ("GET", "/projects/{project_id}/experiments/{experiment_id}"),
        ("POST", "/projects/{project_id}/experiments/{experiment_id}/resolve"),
    }
)

PROJECT_OWNER_ROUTES: frozenset[RouteKey] = frozenset(
    {
        ("PATCH", "/projects/{project_id}"),
        ("DELETE", "/projects/{project_id}"),
        ("POST", "/projects/{project_id}/members"),
        ("DELETE", "/projects/{project_id}/members/{user_id}"),
        ("POST", "/projects/{project_id}/api-keys"),
        ("GET", "/projects/{project_id}/api-keys"),
        ("DELETE", "/projects/{project_id}/api-keys/{api_key_id}"),
    }
)

PROJECT_SCOPED_ROUTES: frozenset[RouteKey] = (
    PROJECT_COLLABORATOR_ROUTES | PROJECT_OWNER_ROUTES
)


def _iter_api_routes() -> Iterator[tuple[RouteKey, Dependant]]:
    for route in app.routes:
        if isinstance(route, APIRoute):
            for method in sorted((route.methods or set()) - {"HEAD", "OPTIONS"}):
                yield (method, route.path), route.dependant
            continue

        effective_contexts_fn = getattr(route, "effective_route_contexts", None)
        if callable(effective_contexts_fn):
            for ctx in effective_contexts_fn():
                if getattr(ctx, "starlette_route", None) is not None:
                    continue
                dependant = getattr(ctx, "dependant", None)
                if isinstance(dependant, Dependant):
                    methods = getattr(ctx, "methods", None) or set()
                    for method in sorted(methods - {"HEAD", "OPTIONS"}):
                        yield (method, ctx.path), dependant


def _iter_dependency_callables(dependant: Dependant) -> list[Any]:
    callables: list[Any] = []
    stack = list(dependant.dependencies)
    while stack:
        current = stack.pop()
        if current.call is not None:
            callables.append(current.call)
        stack.extend(current.dependencies)
    return callables


def _has_bearer_auth(dependant: Dependant) -> bool:
    return any(
        isinstance(call, HTTPBearer) for call in _iter_dependency_callables(dependant)
    )


def _has_project_scope_guard(dependant: Dependant) -> bool:
    for call in _iter_dependency_callables(dependant):
        if callable(call):
            try:
                params = inspect.signature(call).parameters
            except (TypeError, ValueError):
                continue
            if "project_id" in params:
                return True
    return False


def _format_sample_path(path: str) -> str:
    return path.format(
        project_id=str(SEED_PROJECT_ID),
        user_id=str(SEED_COLLAB_ID),
        prompt_name="code-reviewer",
        version_number="1",
        label_value="production",
        schema_id=str(SEED_EVALUATION_SCHEMA_ID),
        run_id=str(SEED_RUN_IDS[0]),
        experiment_id=str(SEED_EXPERIMENT_ID),
        api_key_id="99999999-9999-9999-9999-999999999999",
    )


def test_all_routes_are_explicitly_classified_deny_by_default():
    # Ensure no raw Starlette routes exist outside FastAPI's built-in docs endpoints
    unexpected_raw_routes: list[str] = []
    for route in app.routes:
        if isinstance(route, APIRoute):
            continue
        effective_contexts_fn = getattr(route, "effective_route_contexts", None)
        if callable(effective_contexts_fn):
            for ctx in effective_contexts_fn():
                if getattr(ctx, "starlette_route", None) is not None:
                    unexpected_raw_routes.append(getattr(ctx, "path", repr(ctx)))
        elif isinstance(route, Route):
            if route.path not in ALLOWED_BUILTIN_STARLETTE_PATHS:
                unexpected_raw_routes.append(route.path)
        else:
            unexpected_raw_routes.append(repr(route))
    assert unexpected_raw_routes == []

    # Ensure classifications are mutually disjoint
    groups = (
        PUBLIC_ROUTES,
        AUTHENTICATED_ROUTES,
        PROJECT_COLLABORATOR_ROUTES,
        PROJECT_OWNER_ROUTES,
    )
    for idx, left in enumerate(groups):
        for right in groups[idx + 1 :]:
            assert left.isdisjoint(right)

    discovered = {key for key, _ in _iter_api_routes()}
    classified = PUBLIC_ROUTES | AUTHENTICATED_ROUTES | PROJECT_SCOPED_ROUTES

    unclassified = sorted(discovered - classified)
    stale = sorted(classified - discovered)
    assert unclassified == [], f"Unclassified routes detected: {unclassified}"
    assert stale == [], f"Stale route entries in security audit: {stale}"

    for _, path in PROJECT_SCOPED_ROUTES:
        assert "{project_id}" in path
    for _, path in PUBLIC_ROUTES | AUTHENTICATED_ROUTES:
        assert "{project_id}" not in path


def test_route_dependency_graphs_match_security_classification():
    for key, dependant in _iter_api_routes():
        if key in PUBLIC_ROUTES:
            assert not _has_bearer_auth(
                dependant
            ), f"Public route {key} has bearer auth"
            assert not _has_project_scope_guard(
                dependant
            ), f"Public route {key} has project guard"
        elif key in AUTHENTICATED_ROUTES:
            assert _has_bearer_auth(
                dependant
            ), f"Authenticated route {key} is missing bearer auth"
            assert not _has_project_scope_guard(
                dependant
            ), f"Non-project route {key} has project guard"
        else:
            assert key in PROJECT_SCOPED_ROUTES
            assert _has_bearer_auth(
                dependant
            ), f"Project route {key} is missing bearer auth"
            assert _has_project_scope_guard(
                dependant
            ), f"Project route {key} is missing project authorization guard"


def test_all_protected_routes_reject_unauthenticated_requests_with_401(client):
    protected = sorted(AUTHENTICATED_ROUTES | PROJECT_SCOPED_ROUTES)
    for method, path in protected:
        resp = client.request(method, _format_sample_path(path))
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED, (
            f"Expected 401 for unauthenticated {method} {path}, "
            f"got {resp.status_code}"
        )


def test_all_project_scoped_routes_reject_non_member_and_enforce_owner_role_with_403(
    client, collab_headers
):
    reg = client.post(
        "/auth/register",
        json={
            "email": "route-audit-outsider@example.com",
            "password": "securepassword123",
        },
    )
    assert reg.status_code == status.HTTP_201_CREATED
    login = client.post(
        "/auth/login",
        json={
            "email": "route-audit-outsider@example.com",
            "password": "securepassword123",
        },
    )
    outsider_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    for method, path in sorted(PROJECT_SCOPED_ROUTES):
        resp = client.request(
            method, _format_sample_path(path), headers=outsider_headers
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN, (
            f"Expected 403 for non-member on {method} {path}, "
            f"got {resp.status_code}"
        )

    for method, path in sorted(PROJECT_OWNER_ROUTES):
        resp = client.request(method, _format_sample_path(path), headers=collab_headers)
        assert resp.status_code == status.HTTP_403_FORBIDDEN, (
            f"Expected 403 for collaborator on owner-only {method} {path}, "
            f"got {resp.status_code}"
        )


def test_api_key_least_privilege_route_matrix(client, owner_headers):
    assert API_KEY_ALLOWED_ROUTES.issubset(PROJECT_COLLABORATOR_ROUTES)

    created = client.post(
        f"/projects/{SEED_PROJECT_ID}/api-keys",
        json={"name": "audit-key"},
        headers=owner_headers,
    )
    assert created.status_code == status.HTTP_201_CREATED
    api_key_headers = {"Authorization": f"Bearer {created.json()['raw_key']}"}

    # Human-only project routes MUST reject a valid API key with 403 API_KEY_FORBIDDEN
    human_only_project_routes = sorted(PROJECT_SCOPED_ROUTES - API_KEY_ALLOWED_ROUTES)
    for method, path in human_only_project_routes:
        resp = client.request(
            method, _format_sample_path(path), headers=api_key_headers
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN, (
            f"Expected 403 for API key on human-only {method} {path}, "
            f"got {resp.status_code}"
        )
        assert resp.json()["code"] == "API_KEY_FORBIDDEN"

    # Authenticated non-project routes (/auth/*, /projects) MUST reject API keys with 401
    for method, path in sorted(AUTHENTICATED_ROUTES):
        resp = client.request(method, path, headers=api_key_headers)
        assert (
            resp.status_code == status.HTTP_401_UNAUTHORIZED
        ), f"Expected 401 for API key on {method} {path}, got {resp.status_code}"

    # SDK-allowed routes pass auth/authz (not 401 or 403)
    for method, path in sorted(API_KEY_ALLOWED_ROUTES):
        resp = client.request(
            method, _format_sample_path(path), headers=api_key_headers
        )
        assert resp.status_code not in (
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        ), f"API key unexpectedly denied on {method} {path}: {resp.status_code}"
