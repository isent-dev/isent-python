from __future__ import annotations

import copy
import json
import pprint
import time

import pytest

from isent import (
    NOT_GIVEN,
    ApiKeyCreated,
    AsyncIsent,
    Contact,
    Domain,
    EmailAttachment,
    EmailDetail,
    EventAccepted,
    Isent,
    NotGiven,
    SandboxEmailEvent,
    SandboxEmailPreview,
    Template,
    WebhookWithSecret,
    _core,
    webhooks,
)
from isent._model import _convert

from .conftest import Stub, json_response


def test_from_dict_shapes_nested_objects_and_keeps_unknown_fields() -> None:
    data = {
        "object": "domain",
        "id": "dom_1",
        "name": "mail.acme.com",
        "records": [{"record": "MX", "priority": "10", "ttl": "Auto"}],
        "brand_new_field": {"a": 1},
    }
    domain = Domain.from_dict(data)
    assert domain.records is not None
    assert domain.records[0].priority == 10
    assert domain.records[0].ttl == "Auto"
    assert domain.to_dict() == data
    assert domain.to_dict() is not data
    assert domain.last_response is None


def test_api_keys_and_templates_carry_the_fields_of_the_synced_api() -> None:
    key = ApiKeyCreated.from_dict(
        {
            "object": "api_key",
            "id": "key_2",
            "token": "is_live_x",
            "expires_at": "2027-01-01T00:00:00.000Z",
            "parent_key_id": "key_1",
        }
    )
    assert key.expires_at == "2027-01-01T00:00:00.000Z"
    assert key.parent_key_id == "key_1"
    template = Template.from_dict(
        {
            "object": "template",
            "preview_text": "Thanks",
            "editor": "html",
            "variables": [{"key": "url", "type": "url", "required": True}, {"key": "d", "type": "date"}],
        }
    )
    assert template.preview_text == "Thanks"
    assert template.editor == "html"
    assert [(v.type, v.required) for v in template.variables] == [("url", True), ("date", None)]


def test_sandbox_preview_and_unsigned_event(client: Isent, stub: Stub) -> None:
    raw = {
        "id": "em_test_1",
        "preview": {"subject": "Hello Amira", "html": "<p>Welcome</p>", "text": None},
        "event": {
            "type": "email.delivered",
            "created_at": "2026-01-01T00:00:00Z",
            "data": {"email_id": "em_test_1", "to": ["support@example.com"]},
        },
    }
    stub.queue(json_response(body=raw))
    result = client.emails.simulate(
        from_="hello@example.com",
        to=["support@example.com"],
        subject="Hello {{name}}",
        html="<p>Welcome</p>",
        event="email.delivered",
        variables={"name": "Amira"},
    )
    assert isinstance(result.preview, SandboxEmailPreview)
    assert result.preview.subject == "Hello Amira"
    assert result.preview.text is None
    assert isinstance(result.event, SandboxEmailEvent)
    assert result.event.data["email_id"] == result.id
    assert result.to_dict() == raw


def test_partial_event_acceptance_preserves_started_runs() -> None:
    run = {"object": "automation_run", "id": "run_1", "automation_id": "au_1", "status": "running"}
    raw = {"object": "event", "event": "order.paid", "contact_id": "con_1", "runs": [run]}
    assert EventAccepted.from_dict(raw).limit_reached is None
    event = EventAccepted.from_dict({**raw, "limit_reached": True})
    assert event.limit_reached is True
    assert event.runs[0].id == "run_1"


def test_wire_names_differ_from_attributes() -> None:
    attachment = EmailAttachment.from_dict({"filename": "a.pdf", "contentType": "application/pdf", "size": 3})
    assert attachment.content_type == "application/pdf"
    detail = EmailDetail.from_dict({"from": "a@acme.com", "attachments": [attachment.to_dict()]})
    assert detail.from_ == "a@acme.com"
    assert detail.attachments is not None
    assert detail.attachments[0] == attachment


def test_inline_attachment_metadata_preserves_both_wire_names() -> None:
    raw = {"filename": "logo.png", "contentType": "image/png", "size": 21, "content_id": "logo"}
    attachment = EmailDetail.from_dict({"attachments": [raw]}).attachments[0]
    assert attachment.content_type == "image/png"
    assert attachment.content_id == "logo"
    assert attachment.to_dict() == raw
    assert EmailAttachment(filename="logo.png", content_type="image/png", size=21, content_id="logo").to_dict() == raw


def test_a_model_built_by_hand_serialises_to_wire_names() -> None:
    attachment = EmailAttachment(filename="a.pdf", content_type="text/plain", size=1)
    assert attachment.to_dict() == {"filename": "a.pdf", "contentType": "text/plain", "size": 1}


def test_conversion_is_lenient() -> None:
    assert _convert(int, "abc") == "abc"
    assert _convert(list[int], "x") == "x"
    assert _convert(int | str, "1") == "1"
    assert _convert(Domain, "dom_1") == "dom_1"
    assert Domain.from_dict({"records": "none"}).records == "none"


def test_models_compare_copy_and_print() -> None:
    a = Contact.from_dict({"id": "con_1", "email": "a@example.com"})
    b = Contact.from_dict({"id": "con_1", "email": "a@example.com"})
    assert a == b
    assert copy.deepcopy(a) == a
    assert "con_1" in repr(a)


@pytest.mark.parametrize(
    ("model", "field", "body"),
    [
        (ApiKeyCreated, "token", {"object": "api_key", "id": "key_1", "name": "ci", "token": "is_live_SECRET123"}),
        (WebhookWithSecret, "signing_secret", {"object": "webhook", "id": "wh_1", "signing_secret": "whsec_SECRET123"}),
    ],
)
def test_secrets_are_redacted_in_every_string_form_but_readable(model: type, field: str, body: dict[str, str]) -> None:
    obj = model.from_dict(body)
    secret = body[field]
    for text in (repr(obj), str(obj), f"{obj}", f"{obj!r}", pprint.pformat(obj), repr([obj]), repr({"k": obj})):
        assert secret not in text
        assert "SECRET123" not in text
    assert f"{field}='[redacted]'" not in repr(obj)
    assert f"{field}=[redacted]" in repr(obj)
    assert body["id"] in repr(obj)
    assert getattr(obj, field) == secret
    assert obj.to_dict()[field] == secret
    assert json.dumps(obj.to_dict()).count(secret) == 1
    assert copy.deepcopy(obj) == obj


def test_the_client_never_shows_its_api_key() -> None:
    isent = Isent("is_live_SECRET123", headers={"x-team": "a"})
    for text in (repr(isent), str(isent), repr(isent._http.config), repr(isent._http), repr(isent.emails)):
        assert "SECRET123" not in text
    isent.close()


def test_not_given_is_a_falsy_singleton() -> None:
    assert NotGiven() is NOT_GIVEN
    assert not NOT_GIVEN
    assert repr(NOT_GIVEN) == "NOT_GIVEN"


def test_query_booleans_are_lowercase() -> None:
    assert _core._query_value(True) == "true"
    assert _core._query_value(False) == "false"
    assert _core._query_value(5) == "5"


def test_the_webhook_clock_is_the_system_clock() -> None:
    assert abs(webhooks._now() - time.time()) < 5


async def test_async_webhooks_verify_and_batch_from(aclient: AsyncIsent, stub: Stub) -> None:
    payload = '{"type":"email.sent","created_at":"","data":{}}'
    now = int(time.time())
    headers = {
        "webhook-id": "msg_1",
        "webhook-timestamp": str(now),
        "webhook-signature": webhooks.sign(id="msg_1", timestamp=now, payload=payload, secret="whsec_aGk="),
    }
    assert aclient.webhooks.verify(payload, headers, "whsec_aGk=").type == "email.sent"
    stub.queue(json_response(body={"data": [{"id": "em_1"}]}))
    await aclient.emails.batch([{"from_": "a@acme.com", "to": "b@example.com", "text": "Hi"}])  # type: ignore[typeddict-unknown-key]
    assert stub.body() == [{"from": "a@acme.com", "to": ["b@example.com"], "text": "Hi"}]


async def test_async_attachment_download_network_error(aclient: AsyncIsent, stub: Stub) -> None:
    import httpx

    from isent import IsentError

    stub.queue(httpx.ConnectError("refused"))
    with pytest.raises(IsentError, match="invalid_attachment"):
        await aclient.emails.send(to="a@example.com", attachments=[{"url": "https://files.example.com/a.pdf"}])
