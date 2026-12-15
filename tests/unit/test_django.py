from __future__ import annotations

import base64
import email
import email.message
import warnings
from collections.abc import Iterator
from email.message import MIMEPart
from email.mime.message import MIMEMessage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

import httpx
import pytest

django = pytest.importorskip("django")

from django.conf import settings  # noqa: E402

if not settings.configured:
    # Django 6.1 moved email backends to MAILERS; earlier versions read EMAIL_BACKEND.
    backend_setting: dict[str, Any] = (
        {"MAILERS": {"default": {"BACKEND": "isent.django.EmailBackend"}}}
        if django.VERSION >= (6, 1)
        else {"EMAIL_BACKEND": "isent.django.EmailBackend"}
    )
    settings.configure(
        DEFAULT_FROM_EMAIL="Acme <hello@mail.acme.com>",
        ISENT_API_KEY="is_test_django",
        ISENT_BASE_URL="https://api.test/v1",
        **backend_setting,
    )
    django.setup()

from django.core import mail  # noqa: E402
from django.test import override_settings  # noqa: E402

from isent import Isent, IsentError  # noqa: E402
from isent.django import EmailBackend  # noqa: E402

from .conftest import Stub, api_error, json_response  # noqa: E402


@pytest.fixture
def isent(stub: Stub) -> Iterator[Isent]:
    with httpx.Client(transport=httpx.MockTransport(stub.handle)) as http:
        yield Isent("is_test_django", base_url="https://api.test/v1", http_client=http)


@pytest.fixture
def stubbed_client(monkeypatch: pytest.MonkeyPatch, stub: Stub) -> list[Isent]:
    """Clients the backend makes itself send to the stub."""
    created: list[Isent] = []
    original = Isent.__init__

    def init(self: Isent, *args: Any, **kwargs: Any) -> None:
        original(self, *args, **kwargs, http_client=httpx.Client(transport=httpx.MockTransport(stub.handle)))
        created.append(self)

    monkeypatch.setattr(Isent, "__init__", init)
    return created


def test_send_mail_goes_through_the_configured_backend(stubbed_client: list[Isent], stub: Stub) -> None:
    stub.queue(json_response(body={"id": "em_1"}))
    assert mail.send_mail("Welcome", "Hi Amira", None, ["amira@example.com"]) == 1
    assert stub.last.url == "https://api.test/v1/emails"
    assert stub.last.headers["authorization"] == "Bearer is_test_django"
    assert "idempotency-key" in stub.last.headers
    assert stub.body() == {
        "from": "Acme <hello@mail.acme.com>",
        "to": ["amira@example.com"],
        "subject": "Welcome",
        "text": "Hi Amira",
    }
    assert len(stubbed_client) == 1


def test_sends_html_alternatives_recipients_headers_attachments_and_extras(isent: Isent, stub: Stub) -> None:
    message = mail.EmailMultiAlternatives(
        subject="Your invoice",
        body="See attached.",
        from_email="Billing <billing@mail.acme.com>",
        to=["amira@example.com"],
        cc=["cc@example.com"],
        bcc=["bcc@example.com"],
        reply_to=["support@acme.com"],
        headers={"X-Entity-Ref-ID": "42"},
    )
    message.attach_alternative("<p>See attached.</p>", "text/html")
    message.attach("usage.csv", "a,b\n", "text/csv")
    message.attach("logo.png", b"\x89PNG", "image/png")
    part = MIMEPart()
    part.set_content("notes", disposition="attachment", filename="notes.txt")
    legacy = MIMEText("old", "plain")
    legacy.add_header("Content-Disposition", "attachment", filename="old.txt")
    message.attachments += [part, legacy]  # what attach() stores, on every Django version
    message.isent = {  # type: ignore[attr-defined]
        "tags": [{"name": "category", "value": "billing"}],
        "headers": {"X-Campaign": "dec"},
        "idempotency_key": "invoice-7",
    }
    assert EmailBackend(client=isent).send_messages([message]) == 1
    assert message.isent_id == "obj_1"  # type: ignore[attr-defined]
    assert stub.last.headers["idempotency-key"] == "invoice-7"
    body = stub.body()
    assert body["html"] == "<p>See attached.</p>"
    assert body["text"] == "See attached."
    assert body["cc"] == ["cc@example.com"]
    assert body["bcc"] == ["bcc@example.com"]
    assert body["reply_to"] == ["support@acme.com"]
    assert body["headers"] == {"X-Entity-Ref-ID": "42", "X-Campaign": "dec"}
    assert body["tags"] == [{"name": "category", "value": "billing"}]
    assert body["attachments"] == [
        {"filename": "usage.csv", "content": base64.b64encode(b"a,b\n").decode(), "content_type": "text/csv"},
        {"filename": "logo.png", "content": "iVBORw==", "content_type": "image/png"},
        {"filename": "notes.txt", "content": "bm90ZXMK", "content_type": "text/plain"},
        {"filename": "old.txt", "content": "b2xk", "content_type": "text/plain"},
    ]


def test_an_html_only_message(isent: Isent, stub: Stub) -> None:
    message = mail.EmailMessage("Hi", "<p>Hi</p>", to=["amira@example.com"])
    message.content_subtype = "html"
    EmailBackend(client=isent).send_messages([message])
    assert stub.body()["html"] == "<p>Hi</p>"
    assert "text" not in stub.body()


def test_sends_every_message_and_skips_ones_without_recipients(isent: Isent, stub: Stub) -> None:
    messages = [
        mail.EmailMessage("One", "1", to=["a@example.com"]),
        mail.EmailMessage("None", "0"),
        mail.EmailMessage("Two", "2", bcc=["b@example.com"]),
    ]
    backend = EmailBackend(client=isent)
    assert backend.send_messages(messages) == 2
    assert backend.send_messages([]) == 0
    assert [stub.body(i)["subject"] for i in range(2)] == ["One", "Two"]
    backend.close()
    assert not isent._http.client.is_closed


def test_raises_api_errors_unless_failing_silently(isent: Isent, stub: Stub) -> None:
    stub.queue(api_error(422, "invalid_from_address"))
    with pytest.raises(IsentError) as error:
        EmailBackend(client=isent).send_messages([mail.EmailMessage("Hi", "Hi", "bad", ["amira@example.com"])])
    assert error.value.name == "invalid_from_address"
    stub.queue(api_error(422, "invalid_from_address"), json_response())
    messages = [mail.EmailMessage("1", "1", to=["a@example.com"]), mail.EmailMessage("2", "2", to=["b@example.com"])]
    backend = EmailBackend(fail_silently=True, client=isent)
    assert backend.fail_silently is True
    assert backend.send_messages(messages) == 1


def test_rejects_what_isent_cannot_send(isent: Isent, stub: Stub) -> None:
    backend = EmailBackend(client=isent)
    markdown = mail.EmailMultiAlternatives("Hi", "Hi", to=["a@example.com"])
    markdown.attach_alternative("# Hi", "text/markdown")
    with pytest.raises(ValueError, match="text/markdown"):
        backend.send_messages([markdown])
    unknown = mail.EmailMessage("Hi", "Hi", to=["a@example.com"])
    unknown.isent = {"priority": "high"}  # type: ignore[attr-defined]
    with pytest.raises(ValueError, match="priority"):
        backend.send_messages([unknown])
    inline = mail.EmailMessage("Hi", "Hi", to=["a@example.com"])
    inline.attachments.append(MIMEText("inline"))
    with pytest.raises(ValueError, match="filename"):
        backend.send_messages([inline])
    assert stub.requests == []


def test_options_override_the_settings(stubbed_client: list[Isent], stub: Stub) -> None:
    with EmailBackend(api_key="is_test_other", base_url="https://other.test/v1") as backend:
        backend.send_messages([mail.EmailMessage("Hi", "Hi", to=["a@example.com"])])
        assert backend.open() is False
    assert stub.last.headers["authorization"] == "Bearer is_test_other"
    assert str(stub.last.url) == "https://other.test/v1/emails"
    assert backend._client is None


@override_settings(ISENT_API_KEY=None)
def test_a_missing_key(monkeypatch: pytest.MonkeyPatch) -> None:
    messages = [mail.EmailMessage("Hi", "Hi", to=["a@example.com"])]
    with pytest.raises(IsentError, match="missing_api_key"):
        EmailBackend().send_messages(messages)
    assert EmailBackend(fail_silently=True).send_messages(messages) == 0


def forwarded_email() -> email.message.EmailMessage:
    original = email.message.EmailMessage()
    original["From"] = "Zoe <zoe@example.com>"
    original["To"] = "support@acme.com"
    original["Subject"] = "Order 42"
    original.set_content("Where is my order?")
    return original


def sent_attachments(isent: Isent, stub: Stub, message: mail.EmailMessage) -> list[dict[str, Any]]:
    assert EmailBackend(client=isent).send_messages([message]) == 1
    attachments: list[dict[str, Any]] = stub.body()["attachments"]
    return attachments


def test_inline_mime_content_id(isent: Isent, stub: Stub) -> None:
    message = mail.EmailMultiAlternatives("Hi", "Hi", to=["a@example.com"])
    message.attach_alternative('<img src="cid:logo@example.com">', "text/html")
    logo = MIMEPart()
    logo.set_content(
        b"x", maintype="image", subtype="png", disposition="inline", filename="logo.png", cid="<logo@example.com>"
    )
    file = MIMEPart()
    file.set_content("notes", disposition="attachment", filename="notes.txt", cid="<file@example.com>")
    message.attachments += [logo, file]
    inline, ordinary = sent_attachments(isent, stub, message)
    assert inline == {
        "filename": "logo.png",
        "content": "eA==",
        "content_type": "image/png",
        "content_id": "logo@example.com",
    }
    assert "content_id" not in ordinary


def test_attaches_a_forwarded_email_as_the_eml_it_holds(isent: Isent, stub: Stub) -> None:
    original = forwarded_email()
    message = mail.EmailMessage("Fwd: Order 42", "See below.", to=["ops@acme.com"])
    forward = MIMEMessage(original)
    forward.add_header("Content-Disposition", "attachment", filename="forward.eml")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # Django 6.1 deprecates MIMEBase attachments; earlier versions need them
        message.attach(forward)
    part = MIMEPart()
    part.set_content(original, disposition="attachment", filename="again.eml")
    message.attachments.append(part)
    first, second = sent_attachments(isent, stub, message)
    assert (first["filename"], first["content_type"]) == ("forward.eml", "message/rfc822")
    assert (second["filename"], second["content_type"]) == ("again.eml", "message/rfc822")
    for attachment in (first, second):
        parsed = email.message_from_bytes(base64.b64decode(attachment["content"]))
        assert parsed["Subject"] == "Order 42"
        assert parsed.get_payload().strip() == "Where is my order?"


def test_attaches_a_multipart_part_whole_so_it_can_be_read_back(isent: Isent, stub: Stub) -> None:
    bundle = MIMEMultipart("mixed")
    bundle.attach(MIMEText("one", "plain"))
    bundle.attach(MIMEText("<p>two</p>", "html"))
    bundle.add_header("Content-Disposition", "attachment", filename="bundle.mime")
    message = mail.EmailMessage("Bundle", "Attached.", to=["a@example.com"])
    message.attachments.append(bundle)
    (attachment,) = sent_attachments(isent, stub, message)
    assert attachment["content_type"] == "multipart/mixed"
    parsed = email.message_from_bytes(base64.b64decode(attachment["content"]))
    assert [p.get_payload() for p in parsed.get_payload()] == ["one", "<p>two</p>"]


def test_attaches_other_message_parts_by_their_body(isent: Isent, stub: Stub) -> None:
    status = email.message_from_bytes(
        b"Content-Type: message/delivery-status\n"
        b"Content-Disposition: attachment; filename=status.txt\n\n"
        b"Reporting-MTA: dns; mx.acme.com\n\n"
        b"Final-Recipient: rfc822; zoe@example.com\nAction: failed\n"
    )
    message = mail.EmailMessage("Bounce", "Attached.", to=["a@example.com"])
    message.attachments.append(status)
    (attachment,) = sent_attachments(isent, stub, message)
    assert attachment["content_type"] == "message/delivery-status"
    content = base64.b64decode(attachment["content"])
    assert content.startswith(b"Reporting-MTA: dns; mx.acme.com\n\n")
    assert b"Action: failed" in content


def test_never_sends_an_attachment_it_cannot_read_as_empty(isent: Isent, stub: Stub) -> None:
    class Unreadable(email.message.Message):
        def get_payload(self, *args: Any, **kwargs: Any) -> Any:
            return None

    part = Unreadable()
    part["Content-Type"] = "application/pdf"
    part["Content-Disposition"] = 'attachment; filename="a.pdf"'
    message = mail.EmailMessage("Hi", "Hi", to=["a@example.com"])
    message.attachments.append(part)
    with pytest.raises(ValueError, match=r"cannot read the content of a\.pdf"):
        EmailBackend(client=isent).send_messages([message])

    class Headless(email.message.Message):
        def as_bytes(self, *args: Any, **kwargs: Any) -> bytes:
            return b"Content-Type: message/delivery-status"

    status = Headless()
    status["Content-Type"] = "message/delivery-status"
    status["Content-Disposition"] = 'attachment; filename="status.txt"'
    message.attachments[:] = [status]
    with pytest.raises(ValueError, match="could not be written out"):
        EmailBackend(client=isent).send_messages([message])
    assert stub.requests == []


@pytest.mark.parametrize("body", ["", None])
def test_an_empty_body_is_sent_as_empty_text(isent: Isent, stub: Stub, body: str | None) -> None:
    message = mail.EmailMessage("Ping", body, to=["a@example.com"])
    EmailBackend(client=isent).send_messages([message])
    assert stub.body()["text"] == ""
    assert "html" not in stub.body()


def test_an_attachment_only_message_is_sent_with_empty_text(isent: Isent, stub: Stub) -> None:
    message = mail.EmailMessage(
        "Invoice", to=["a@example.com"], attachments=[("invoice.pdf", b"%PDF", "application/pdf")]
    )
    EmailBackend(client=isent).send_messages([message])
    body = stub.body()
    assert body["text"] == ""
    assert body["attachments"] == [
        {"filename": "invoice.pdf", "content": "JVBERg==", "content_type": "application/pdf"}
    ]


def test_no_empty_text_with_an_html_body_or_a_template(isent: Isent, stub: Stub) -> None:
    html = mail.EmailMultiAlternatives("Hi", "", to=["a@example.com"])
    html.attach_alternative("<p>Hi</p>", "text/html")
    templated = mail.EmailMessage("", "", to=["a@example.com"])
    templated.isent = {"template": {"id": "welcome"}}  # type: ignore[attr-defined]
    EmailBackend(client=isent).send_messages([html, templated])
    assert "text" not in stub.body(0)
    assert stub.body(0)["html"] == "<p>Hi</p>"
    assert "text" not in stub.body(1)
    assert "html" not in stub.body(1)
    assert stub.body(1)["template"] == {"id": "welcome"}


def test_strips_reserved_extra_headers_and_keeps_custom_headers(isent: Isent, stub: Stub) -> None:
    mixed = mail.EmailMessage(
        "Hi",
        "Hi",
        to=["amira@example.com"],
        headers={
            "Message-ID": "<msg-1@mail.acme.com>",
            "DKIM-Signature": "v=1; a=rsa-sha256",
            "Resent-From": "other@mail.acme.com",
            "X-SES-Configuration-Set": "default",
            "X-Entity-Ref-ID": "42",
        },
    )
    only_reserved = mail.EmailMessage(
        "Hi",
        "Hi",
        to=["amira@example.com"],
        headers={"Date": "Thu, 03 Dec 2026 10:00:00 +0000", "x-ses-message-tags": "k=v"},
    )
    assert EmailBackend(client=isent).send_messages([mixed, only_reserved]) == 2
    assert stub.body(0)["headers"] == {"X-Entity-Ref-ID": "42"}
    assert "headers" not in stub.body(1)
