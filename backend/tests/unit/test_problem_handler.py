from rest_framework import exceptions as drf

from fortunex.shared_kernel.api.exceptions import problem_exception_handler
from fortunex.shared_kernel.application.context import RequestContext, use_context
from fortunex.shared_kernel.domain import errors as de


def handle(exc):
    with use_context(RequestContext(correlation_id="corr-12345678")):
        return problem_exception_handler(exc, {"view": None})


def test_domain_errors_map_to_status():
    assert handle(de.NotFound()).status_code == 404
    assert handle(de.ConcurrencyConflict()).status_code == 409
    assert handle(de.BusinessRuleViolation("SC qty exceeds delivery qty")).status_code == 422
    assert handle(de.AccessDenied()).status_code == 403


def test_problem_body_shape():
    resp = handle(de.ValidationFailed(details={"qty": ["Must be positive."]}))
    assert resp.content_type == "application/problem+json"  # applied when DRF renders
    assert resp.data["code"] == "validation_failed"
    assert resp.data["errors"] == {"qty": ["Must be positive."]}
    assert resp.data["correlation_id"] == "corr-12345678"
    assert resp.data["type"].endswith("/validation_failed")


def test_drf_validation_error_flattened():
    resp = handle(drf.ValidationError({"code": "required"}))
    assert resp.status_code == 400
    assert resp.data["errors"] == {"code": ["required"]}


def test_unexpected_error_hides_details():
    resp = handle(RuntimeError("password=secret"))
    assert resp.status_code == 500
    assert "secret" not in str(resp.data)
