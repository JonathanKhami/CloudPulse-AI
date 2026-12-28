"""Test the local model boundary without opening a network socket."""

import json
from http.client import BadStatusLine
from unittest.mock import Mock

import pytest

from app import local_draft
from app.evidence import Claim, Passage
from app.local_draft import MAX_RESPONSE, LocalWriter

EVIDENCE = [
    Passage(
        id="case-LOC-0001",
        kind="incident",
        title="CPU usage",
        text="CPU reached 98% at detection.",
        metric="cpu",
    ),
    Passage(
        id="guide-cpu",
        kind="guide",
        title="CPU investigation",
        text="Examine the process list and check for a scheduled job.",
        metric="cpu",
    ),
]
OPTIONS = {
    "summary": [
        Claim(section="impact", text="CPU reached 98%.", sources=["case-LOC-0001"]),
        Claim(
            section="timeline", text="The CPU rule opened an incident.", sources=["case-LOC-0001"]
        ),
    ],
    "hypothesis": [
        Claim(section="hypothesis", text="A scheduled job may be active.", sources=["guide-cpu"]),
        Claim(section="hypothesis", text="A worker may be busy.", sources=["guide-cpu"]),
    ],
    "next_check": [
        Claim(section="check", text="Check the job schedule.", sources=["guide-cpu"]),
        Claim(section="check", text="Inspect CPU usage by process.", sources=["guide-cpu"]),
    ],
}
CHOSEN = [OPTIONS["summary"][0], OPTIONS["hypothesis"][1], OPTIONS["next_check"][1]]
DRAFT = {name: claim.text for name, claim in zip(OPTIONS, CHOSEN, strict=True)}


def reply(content: dict = DRAFT, **fields) -> bytes:
    choice = {"finish_reason": "stop", "message": {"content": json.dumps(content)}, **fields}
    return json.dumps({"choices": [choice]}).encode()


@pytest.fixture
def http(monkeypatch: pytest.MonkeyPatch) -> Mock:
    factory = Mock()
    monkeypatch.setattr(local_draft, "HTTPConnection", factory)
    response = factory.return_value.getresponse.return_value
    response.status = 200
    response.read.return_value = reply()
    return factory


def test_local_request_is_constrained_and_reuses_original_citations(http, monkeypatch):
    monkeypatch.setenv("CLOUDPULSE_ASSISTANT_MODEL", "smollm2:135m")
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.invalid")
    monkeypatch.setenv("OPENAI_API_KEY", "excluded-test-value")
    result = LocalWriter().draft("impact", EVIDENCE, OPTIONS)
    assert result == CHOSEN
    assert all(actual is original for actual, original in zip(result, CHOSEN, strict=True))

    http.assert_called_once_with("127.0.0.1", 11434, timeout=45)
    connection = http.return_value
    args, kwargs = connection.request.call_args
    assert args == ("POST", "/v1/chat/completions")
    assert "Authorization" not in kwargs["headers"]
    assert b"excluded-test-value" not in kwargs["body"]
    body = json.loads(kwargs["body"])
    assert body["model"] == "smollm2:135m"
    assert not body["stream"] and "tools" not in body
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    context = json.loads(body["messages"][1]["content"])
    assert context["evidence"] == [p.text for p in EVIDENCE]
    assert context["focus"] == "impact"
    response_format = body["response_format"]
    assert response_format["type"] == "json_schema"
    assert response_format["json_schema"]["strict"]
    schema = response_format["json_schema"]["schema"]
    assert not schema["additionalProperties"]
    assert set(schema["required"]) == set(OPTIONS)
    for name, choices in OPTIONS.items():
        allowed = [option.text for option in choices]
        assert context["approved_sentences"][name] == allowed
        assert schema["properties"][name] == {"type": "string", "enum": allowed}
    connection.getresponse.return_value.read.assert_called_once_with(MAX_RESPONSE + 1)
    connection.close.assert_called_once()


def test_unknown_model_cannot_override_allowlist(http, monkeypatch):
    monkeypatch.setenv("CLOUDPULSE_ASSISTANT_MODEL", "unknown:cloud")
    assert LocalWriter().draft("impact", EVIDENCE, OPTIONS) == CHOSEN
    body = json.loads(http.return_value.request.call_args.kwargs["body"])
    assert body["model"] == local_draft.MODELS[0]


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(reply({**DRAFT, "summary": "CPU reached 99%."}), id="tampered-value"),
        pytest.param(reply({**DRAFT, "hypothesis": DRAFT["summary"]}), id="wrong-section"),
        pytest.param(reply({**DRAFT, "sources": ["fake"]}), id="fabricated-citation"),
        pytest.param(reply({**DRAFT, "next_check": 1}), id="wrong-type"),
        pytest.param(reply({"summary": DRAFT["summary"]}), id="missing-fields"),
        pytest.param(reply(finish_reason="length"), id="truncated"),
        pytest.param(reply(message={"content": json.dumps(DRAFT), "tool_calls": [{}]}), id="tool"),
        pytest.param(reply(message=None), id="missing-message"),
        pytest.param(reply(message={}), id="missing-content"),
        pytest.param(b'{"choices":[]}', id="no-choices"),
        pytest.param(b"not-json", id="invalid-envelope"),
        pytest.param(reply(message={"content": "plain text"}), id="invalid-content"),
        pytest.param(reply().ljust(MAX_RESPONSE + 1), id="oversized-valid-json"),
    ],
)
def test_invalid_model_reply_is_discarded_and_next_call_can_succeed(http, payload):
    writer = LocalWriter()
    connection = http.return_value
    connection.getresponse.return_value.read.side_effect = [payload, reply()]
    assert writer.draft("impact", EVIDENCE, OPTIONS) is None
    connection.close.assert_called_once()
    assert writer.draft("impact", EVIDENCE, OPTIONS) == CHOSEN


@pytest.mark.parametrize("status", [302, 404, 503])
def test_non_success_never_follows_redirects_or_uses_the_response_body(http, status):
    connection = http.return_value
    response = connection.getresponse.return_value
    response.status = status
    assert LocalWriter().draft("impact", EVIDENCE, OPTIONS) is None
    http.assert_called_once()
    response.read.assert_not_called()
    connection.close.assert_called_once()


@pytest.mark.parametrize("error", [TimeoutError(), ConnectionRefusedError(), BadStatusLine("bad")])
def test_transport_failures_close_connection_and_release_slot(http, error):
    writer = LocalWriter()
    connection = http.return_value
    connection.getresponse.side_effect = [error, connection.getresponse.return_value]
    assert writer.draft("impact", EVIDENCE, OPTIONS) is None
    connection.close.assert_called_once()
    assert writer.draft("impact", EVIDENCE, OPTIONS) == CHOSEN


def test_busy_writer_declines_a_second_request_without_waiting(http, monkeypatch):
    slot = Mock()
    slot.acquire.return_value = False
    monkeypatch.setattr(local_draft, "BoundedSemaphore", lambda: slot)
    assert LocalWriter().draft("impact", EVIDENCE, OPTIONS) is None
    slot.acquire.assert_called_once_with(blocking=False)
    slot.release.assert_not_called()
    http.assert_not_called()


@pytest.mark.parametrize(
    "options", [{}, {"summary": OPTIONS["summary"]}, {**OPTIONS, "next_check": []}]
)
def test_incomplete_evidence_options_do_not_contact_model(http, options):
    assert LocalWriter().draft("impact", EVIDENCE, options) is None
    http.assert_not_called()
