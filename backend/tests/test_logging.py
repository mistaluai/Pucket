import logging


def _messages(caplog, logger_name: str) -> list[str]:
    return [
        record.getMessage() for record in caplog.records if record.name == logger_name
    ]


def test_request_logging_adds_request_id_and_records_user_context(
    client, owner_headers, caplog
):
    request_id = "logging-test-123"

    with caplog.at_level(logging.INFO, logger="app.request"):
        response = client.get(
            "/auth/me",
            headers={**owner_headers, "X-Request-ID": request_id},
        )

    assert response.status_code == 200
    assert response.headers["x-request-id"] == request_id
    records = [
        record
        for record in caplog.records
        if record.name == "app.request"
        and "HTTP request completed" in record.getMessage()
    ]
    assert records
    assert records[-1].request_id == request_id
    assert records[-1].user_id is not None


def test_request_logging_generates_id_and_does_not_log_query_values(client, caplog):
    with caplog.at_level(logging.INFO, logger="app.request"):
        response = client.get("/health?secret=query-value")

    assert response.status_code == 200
    assert response.headers.get("x-request-id")
    messages = _messages(caplog, "app.request")
    assert any("HTTP request completed: GET /health -> 200" in msg for msg in messages)
    assert all("query-value" not in msg for msg in messages)


def test_auth_failure_logs_event_without_password_or_email(caplog, client):
    email = "missing@example.com"
    password = "logging-secret-password"

    with caplog.at_level(logging.WARNING, logger="app.services.auth_service"):
        response = client.post(
            "/auth/login",
            json={"email": email, "password": password},
        )

    assert response.status_code == 401
    messages = _messages(caplog, "app.services.auth_service")
    assert any("Login failed" in msg for msg in messages)
    assert all(password not in msg for msg in messages)
    assert all(email not in msg for msg in messages)


def test_mutation_logs_event_without_prompt_content(client, owner_headers, caplog):
    template = "Do not log this prompt template"

    with caplog.at_level(logging.INFO, logger="app.services.prompt_service"):
        response = client.post(
            "/projects/55555555-5555-5555-5555-555555555555/prompts",
            headers=owner_headers,
            json={"name": "logging-prompt", "template": template},
        )

    assert response.status_code == 201
    messages = _messages(caplog, "app.services.prompt_service")
    assert any("Prompt created" in msg for msg in messages)
    assert all(template not in msg for msg in messages)


def test_configure_logging_is_idempotent_and_formats_request_context():
    from app.core.logging import configure_logging

    configure_logging("INFO")
    configure_logging("INFO")

    app_logger = logging.getLogger("app")
    pucket_handlers = [
        h for h in app_logger.handlers if getattr(h, "name", None) == "pucket_console"
    ]
    assert len(pucket_handlers) == 1
    assert app_logger.level == logging.INFO

    record = logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="hello",
        args=(),
        exc_info=None,
    )
    handler = pucket_handlers[0]
    assert handler.filter(record) is True
    formatted = handler.format(record)
    assert "request_id=-" in formatted
    assert "user_id=-" in formatted
    assert "hello" in formatted
