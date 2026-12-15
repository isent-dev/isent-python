"""Every operation of the spec, called through the SDK, with the request it must send.

`call` works on both clients: it returns the result (sync) or a coroutine (async).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import isent as sdk


@dataclass(frozen=True)
class Operation:
    id: str
    call: Callable[[Any], Any]
    method: str
    path: str
    returns: type[sdk.Model]
    query: dict[str, str] = field(default_factory=dict)
    body: Any = None


EMAIL = {"from": "Acme <hello@mail.acme.com>", "to": ["amira@example.com"], "subject": "Hi", "html": "<p>Hi</p>"}

OPERATIONS: list[Operation] = [
    # emails
    Operation(
        "emails.send",
        lambda c: c.emails.send(
            from_="Acme <hello@mail.acme.com>",
            to=("amira@example.com", "zoe@example.com"),
            cc="cc@example.com",
            bcc=["bcc@example.com"],
            reply_to="support@acme.com",
            subject="Hi",
            html="<p>Hi</p>",
            text="Hi",
            tags=[{"name": "category", "value": "welcome"}],
            headers={"X-Entity-Ref-ID": "42"},
            attachments=[{"filename": "a.txt", "content": b"hello"}],
            scheduled_at=datetime(2030, 1, 1, 9, tzinfo=timezone.utc),
        ),
        "POST",
        "/emails",
        sdk.SendEmailResponse,
        body={
            "from": "Acme <hello@mail.acme.com>",
            "to": ["amira@example.com", "zoe@example.com"],
            "cc": ["cc@example.com"],
            "bcc": ["bcc@example.com"],
            "reply_to": ["support@acme.com"],
            "subject": "Hi",
            "html": "<p>Hi</p>",
            "text": "Hi",
            "tags": [{"name": "category", "value": "welcome"}],
            "headers": {"X-Entity-Ref-ID": "42"},
            "attachments": [{"filename": "a.txt", "content": "aGVsbG8="}],
            "scheduled_at": "2030-01-01T09:00:00+00:00",
        },
    ),
    Operation(
        "emails.simulate",
        lambda c: c.emails.simulate(
            from_="hello@example.com",
            to="support@example.com",
            subject="Hello {{name}}",
            text="Hello!",
            event="email.received",
            variables={"name": "Amira"},
        ),
        "POST",
        "/sandbox/emails",
        sdk.SandboxEmail,
        body={
            "from": "hello@example.com",
            "to": ["support@example.com"],
            "subject": "Hello {{name}}",
            "text": "Hello!",
            "event": "email.received",
            "variables": {"name": "Amira"},
        },
    ),
    Operation(
        "emails.batch",
        lambda c: c.emails.batch([EMAIL, {**EMAIL, "to": ("zoe@example.com",), "template": {"id": "welcome"}}]),
        "POST",
        "/emails/batch",
        sdk.SendBatchResponse,
        body=[EMAIL, {**EMAIL, "to": ["zoe@example.com"], "template": {"id": "welcome"}}],
    ),
    Operation(
        "emails.list",
        lambda c: c.emails.list(limit=10, after="em_9"),
        "GET",
        "/emails",
        sdk.Page,
        query={"limit": "10", "after": "em_9"},
    ),
    Operation("emails.get", lambda c: c.emails.get("em_1"), "GET", "/emails/em_1", sdk.EmailDetail),
    Operation(
        "emails.update",
        lambda c: c.emails.update("em_1", scheduled_at="in 1 hour"),
        "PATCH",
        "/emails/em_1",
        sdk.Email,
        body={"scheduled_at": "in 1 hour"},
    ),
    Operation("emails.cancel", lambda c: c.emails.cancel("em_1"), "POST", "/emails/em_1/cancel", sdk.Email),
    # received emails
    Operation(
        "receivedEmails.list",
        lambda c: c.received_emails.list(
            limit=5, after="em_9", recipient="support+sales@example.com", query="a & b", domain_id="dom_1"
        ),
        "GET",
        "/received-emails",
        sdk.Page,
        query={
            "limit": "5",
            "after": "em_9",
            "recipient": "support+sales@example.com",
            "query": "a & b",
            "domain_id": "dom_1",
        },
    ),
    Operation(
        "receivedEmails.get",
        lambda c: c.received_emails.get("em_1"),
        "GET",
        "/received-emails/em_1",
        sdk.ReceivedEmailDetail,
    ),
    Operation(
        "receivedEmails.attachments.download",
        lambda c: c.received_emails.attachments.download("em_1", "att_1"),
        "GET",
        "/received-emails/em_1/attachments/att_1",
        sdk.AttachmentDownload,
    ),
    # domains
    Operation("domains.list", lambda c: c.domains.list(), "GET", "/domains", sdk.Page),
    Operation(
        "domains.create",
        lambda c: c.domains.create(
            name="mail.acme.com",
            region="us-east-1",
            return_path="send",
            open_tracking=True,
            click_tracking=False,
            tracking_subdomain="links",
            receiving=True,
        ),
        "POST",
        "/domains",
        sdk.Domain,
        body={
            "name": "mail.acme.com",
            "region": "us-east-1",
            "return_path": "send",
            "open_tracking": True,
            "click_tracking": False,
            "tracking_subdomain": "links",
            "receiving": True,
        },
    ),
    Operation("domains.get", lambda c: c.domains.get("dom_1"), "GET", "/domains/dom_1", sdk.Domain),
    Operation("domains.verify", lambda c: c.domains.verify("dom_1"), "POST", "/domains/dom_1/verify", sdk.Domain),
    Operation(
        "domains.update",
        lambda c: c.domains.update(
            "dom_1",
            open_tracking=False,
            click_tracking=True,
            tls="enforced",
            tracking_subdomain="t",
            sending=True,
            receiving=False,
            ip_pool="dedicated",
            dedicated_ip_id=None,
        ),
        "PATCH",
        "/domains/dom_1",
        sdk.Domain,
        body={
            "open_tracking": False,
            "click_tracking": True,
            "tls": "enforced",
            "tracking_subdomain": "t",
            "sending": True,
            "receiving": False,
            "ip_pool": "dedicated",
            "dedicated_ip_id": None,
        },
    ),
    Operation("domains.delete", lambda c: c.domains.delete("dom_1"), "DELETE", "/domains/dom_1", sdk.DeletedObject),
    # api keys
    Operation("apiKeys.list", lambda c: c.api_keys.list(), "GET", "/api-keys", sdk.Page),
    Operation(
        "apiKeys.create",
        lambda c: c.api_keys.create(name="CI", permission="sending_access", domain_id="dom_1", mode="test"),
        "POST",
        "/api-keys",
        sdk.ApiKeyCreated,
        body={"name": "CI", "permission": "sending_access", "domain_id": "dom_1", "mode": "test"},
    ),
    Operation("apiKeys.delete", lambda c: c.api_keys.delete("key_1"), "DELETE", "/api-keys/key_1", sdk.DeletedObject),
    # contacts
    Operation(
        "contacts.list",
        lambda c: c.contacts.list(search="amira", segment_id="seg_1", limit=5, after="con_9"),
        "GET",
        "/contacts",
        sdk.Page,
        query={"search": "amira", "segment_id": "seg_1", "limit": "5", "after": "con_9"},
    ),
    Operation(
        "contacts.create",
        lambda c: c.contacts.create(
            email="amira@example.com",
            first_name="Amira",
            last_name="K",
            unsubscribed=False,
            properties={"plan_tier": "pro", "signupSource": "ads", "seats": 3},
            topics=[{"id": "top_1", "subscribed": True}],
            segment_ids=("seg_1",),
        ),
        "POST",
        "/contacts",
        sdk.Contact,
        body={
            "email": "amira@example.com",
            "first_name": "Amira",
            "last_name": "K",
            "unsubscribed": False,
            "properties": {"plan_tier": "pro", "signupSource": "ads", "seats": 3},
            "topics": [{"id": "top_1", "subscribed": True}],
            "segment_ids": ["seg_1"],
        },
    ),
    Operation(
        "contacts.get",
        lambda c: c.contacts.get("amira+news@example.com"),
        "GET",
        "/contacts/amira+news@example.com",
        sdk.Contact,
    ),
    Operation(
        "contacts.update",
        lambda c: c.contacts.update(
            "con_1",
            first_name="Amira",
            last_name=None,
            unsubscribed=True,
            properties={"plan_tier": None},
            topics=[{"id": "top_1", "subscribed": False}],
        ),
        "PATCH",
        "/contacts/con_1",
        sdk.Contact,
        body={
            "first_name": "Amira",
            "last_name": None,
            "unsubscribed": True,
            "properties": {"plan_tier": None},
            "topics": [{"id": "top_1", "subscribed": False}],
        },
    ),
    Operation("contacts.delete", lambda c: c.contacts.delete("con_1"), "DELETE", "/contacts/con_1", sdk.DeletedObject),
    Operation(
        "contacts.topics.list", lambda c: c.contacts.topics.list("con_1"), "GET", "/contacts/con_1/topics", sdk.Page
    ),
    Operation(
        "contacts.topics.update",
        lambda c: c.contacts.topics.update("con_1", [{"id": "top_1", "subscribed": False}]),
        "PATCH",
        "/contacts/con_1/topics",
        sdk.Page,
        body=[{"id": "top_1", "subscribed": False}],
    ),
    # segments
    Operation("segments.list", lambda c: c.segments.list(), "GET", "/segments", sdk.Page),
    Operation(
        "segments.create",
        lambda c: c.segments.create(name="VIP", filter={"plan_tier": {"eq": "pro"}}),
        "POST",
        "/segments",
        sdk.Segment,
        body={"name": "VIP", "filter": {"plan_tier": {"eq": "pro"}}},
    ),
    Operation("segments.get", lambda c: c.segments.get("seg_1"), "GET", "/segments/seg_1", sdk.Segment),
    Operation(
        "segments.update",
        lambda c: c.segments.update("seg_1", name="VIPs", filter=None),
        "PATCH",
        "/segments/seg_1",
        sdk.Segment,
        body={"name": "VIPs", "filter": None},
    ),
    Operation("segments.delete", lambda c: c.segments.delete("seg_1"), "DELETE", "/segments/seg_1", sdk.DeletedObject),
    Operation(
        "segments.contacts.add",
        lambda c: c.segments.contacts.add("seg_1", contact_ids=["con_1"], emails=("zoe@example.com",)),
        "POST",
        "/segments/seg_1/contacts",
        sdk.SegmentContactsAdded,
        body={"contact_ids": ["con_1"], "emails": ["zoe@example.com"]},
    ),
    Operation(
        "segments.contacts.remove",
        lambda c: c.segments.contacts.remove("seg_1", "con_1"),
        "DELETE",
        "/segments/seg_1/contacts/con_1",
        sdk.SegmentContactRemoved,
    ),
    # topics
    Operation("topics.list", lambda c: c.topics.list(), "GET", "/topics", sdk.Page),
    Operation(
        "topics.create",
        lambda c: c.topics.create(
            name="Product news", description="Monthly", default_subscription="opt_out", visibility="public"
        ),
        "POST",
        "/topics",
        sdk.Topic,
        body={
            "name": "Product news",
            "description": "Monthly",
            "default_subscription": "opt_out",
            "visibility": "public",
        },
    ),
    Operation("topics.get", lambda c: c.topics.get("top_1"), "GET", "/topics/top_1", sdk.Topic),
    Operation(
        "topics.update",
        lambda c: c.topics.update(
            "top_1", name="News", description=None, default_subscription="opt_in", visibility="private"
        ),
        "PATCH",
        "/topics/top_1",
        sdk.Topic,
        body={"name": "News", "description": None, "default_subscription": "opt_in", "visibility": "private"},
    ),
    Operation("topics.delete", lambda c: c.topics.delete("top_1"), "DELETE", "/topics/top_1", sdk.DeletedObject),
    # broadcasts
    Operation(
        "broadcasts.list",
        lambda c: c.broadcasts.list(limit=2),
        "GET",
        "/broadcasts",
        sdk.Page,
        query={"limit": "2"},
    ),
    Operation(
        "broadcasts.create",
        lambda c: c.broadcasts.create(
            name="Launch",
            segment_id=None,
            topic_id="top_1",
            template_id="tpl_1",
            from_="Acme <news@mail.acme.com>",
            reply_to="support@acme.com",
            subject="We launched",
            preview_text="Big news",
            html="<p>Hi {{first_name}}</p>",
            text="Hi",
        ),
        "POST",
        "/broadcasts",
        sdk.Broadcast,
        body={
            "name": "Launch",
            "segment_id": None,
            "topic_id": "top_1",
            "template_id": "tpl_1",
            "from": "Acme <news@mail.acme.com>",
            "reply_to": "support@acme.com",
            "subject": "We launched",
            "preview_text": "Big news",
            "html": "<p>Hi {{first_name}}</p>",
            "text": "Hi",
        },
    ),
    Operation("broadcasts.get", lambda c: c.broadcasts.get("bc_1"), "GET", "/broadcasts/bc_1", sdk.Broadcast),
    Operation(
        "broadcasts.update",
        lambda c: c.broadcasts.update(
            "bc_1",
            name="Launch!",
            segment_id="seg_1",
            topic_id=None,
            template_id=None,
            from_="news@mail.acme.com",
            reply_to=None,
            subject="Launched",
            preview_text=None,
            html=None,
            text=None,
        ),
        "PATCH",
        "/broadcasts/bc_1",
        sdk.Broadcast,
        body={
            "name": "Launch!",
            "segment_id": "seg_1",
            "topic_id": None,
            "template_id": None,
            "from": "news@mail.acme.com",
            "reply_to": None,
            "subject": "Launched",
            "preview_text": None,
            "html": None,
            "text": None,
        },
    ),
    Operation(
        "broadcasts.send",
        lambda c: c.broadcasts.send("bc_1", scheduled_at="in 1 hour"),
        "POST",
        "/broadcasts/bc_1/send",
        sdk.Broadcast,
        body={"scheduled_at": "in 1 hour"},
    ),
    Operation(
        "broadcasts.cancel", lambda c: c.broadcasts.cancel("bc_1"), "POST", "/broadcasts/bc_1/cancel", sdk.Broadcast
    ),
    Operation(
        "broadcasts.delete", lambda c: c.broadcasts.delete("bc_1"), "DELETE", "/broadcasts/bc_1", sdk.DeletedObject
    ),
    # templates
    Operation("templates.list", lambda c: c.templates.list(), "GET", "/templates", sdk.Page),
    Operation(
        "templates.create",
        lambda c: c.templates.create(
            name="Welcome",
            alias="welcome",
            subject="Hi {{first_name}}",
            preview_text="Thanks for signing up",
            from_="Acme <hello@mail.acme.com>",
            reply_to="support@acme.com",
            html="<p>Hi</p>",
            text="Hi",
            variables=[
                {"key": "first_name", "type": "string", "fallback": "there"},
                {"key": "verify_url", "type": "url", "required": True},
                {"key": "joined_on", "type": "date", "required": False},
            ],
        ),
        "POST",
        "/templates",
        sdk.Template,
        body={
            "name": "Welcome",
            "alias": "welcome",
            "subject": "Hi {{first_name}}",
            "preview_text": "Thanks for signing up",
            "from": "Acme <hello@mail.acme.com>",
            "reply_to": "support@acme.com",
            "html": "<p>Hi</p>",
            "text": "Hi",
            "variables": [
                {"key": "first_name", "type": "string", "fallback": "there"},
                {"key": "verify_url", "type": "url", "required": True},
                {"key": "joined_on", "type": "date", "required": False},
            ],
        },
    ),
    Operation("templates.get", lambda c: c.templates.get("welcome"), "GET", "/templates/welcome", sdk.Template),
    Operation(
        "templates.update",
        lambda c: c.templates.update(
            "welcome",
            name="Welcome 2",
            alias=None,
            subject="Hello",
            preview_text=None,
            from_=None,
            reply_to=None,
            html="<p>Hello</p>",
            text=None,
            variables=[{"key": "n", "type": "number"}],
        ),
        "PATCH",
        "/templates/welcome",
        sdk.Template,
        body={
            "name": "Welcome 2",
            "alias": None,
            "subject": "Hello",
            "preview_text": None,
            "from": None,
            "reply_to": None,
            "html": "<p>Hello</p>",
            "text": None,
            "variables": [{"key": "n", "type": "number"}],
        },
    ),
    Operation(
        "templates.publish",
        lambda c: c.templates.publish("welcome"),
        "POST",
        "/templates/welcome/publish",
        sdk.Template,
    ),
    Operation(
        "templates.delete", lambda c: c.templates.delete("welcome"), "DELETE", "/templates/welcome", sdk.DeletedObject
    ),
    # events
    Operation(
        "events.send",
        lambda c: c.events.send(
            event="order.paid", contact_id="con_1", email="amira@example.com", payload={"order_id": "o_1"}
        ),
        "POST",
        "/events",
        sdk.EventAccepted,
        body={
            "event": "order.paid",
            "contact_id": "con_1",
            "email": "amira@example.com",
            "payload": {"order_id": "o_1"},
        },
    ),
    # webhooks
    Operation("webhooks.list", lambda c: c.webhooks.list(), "GET", "/webhooks", sdk.Page),
    Operation(
        "webhooks.create",
        lambda c: c.webhooks.create(url="https://acme.com/hooks", events=("email.bounced",), description="Prod"),
        "POST",
        "/webhooks",
        sdk.WebhookWithSecret,
        body={"url": "https://acme.com/hooks", "events": ["email.bounced"], "description": "Prod"},
    ),
    Operation("webhooks.get", lambda c: c.webhooks.get("wh_1"), "GET", "/webhooks/wh_1", sdk.Webhook),
    Operation(
        "webhooks.update",
        lambda c: c.webhooks.update(
            "wh_1", url="https://acme.com/h2", events=["email.sent"], description="Staging", status="disabled"
        ),
        "PATCH",
        "/webhooks/wh_1",
        sdk.Webhook,
        body={"url": "https://acme.com/h2", "events": ["email.sent"], "description": "Staging", "status": "disabled"},
    ),
    Operation("webhooks.delete", lambda c: c.webhooks.delete("wh_1"), "DELETE", "/webhooks/wh_1", sdk.DeletedObject),
    Operation(
        "webhooks.rotateSecret",
        lambda c: c.webhooks.rotate_secret("wh_1"),
        "POST",
        "/webhooks/wh_1/rotate-secret",
        sdk.WebhookWithSecret,
    ),
    Operation(
        "webhooks.deliveries.list",
        lambda c: c.webhooks.deliveries.list("wh_1", limit=3, after="del_9"),
        "GET",
        "/webhooks/wh_1/deliveries",
        sdk.Page,
        query={"limit": "3", "after": "del_9"},
    ),
    Operation(
        "webhooks.deliveries.replay",
        lambda c: c.webhooks.deliveries.replay("wh_1", "del_1"),
        "POST",
        "/webhooks/wh_1/deliveries/del_1/replay",
        sdk.WebhookDelivery,
    ),
    Operation(
        "webhooks.test",
        lambda c: c.webhooks.test("wh_1", event="email.sent"),
        "POST",
        "/webhooks/wh_1/test",
        sdk.WebhookDelivery,
        body={"event": "email.sent"},
    ),
    # suppressions
    Operation(
        "suppressions.list",
        lambda c: c.suppressions.list(reason="bounce", search="acme", limit=4, after="sup_9"),
        "GET",
        "/suppressions",
        sdk.Page,
        query={"reason": "bounce", "search": "acme", "limit": "4", "after": "sup_9"},
    ),
    Operation(
        "suppressions.create",
        lambda c: c.suppressions.create(email="zoe@example.com", detail="Asked by phone"),
        "POST",
        "/suppressions",
        sdk.Suppression,
        body={"email": "zoe@example.com", "detail": "Asked by phone"},
    ),
    Operation(
        "suppressions.delete",
        lambda c: c.suppressions.delete("zoe@example.com"),
        "DELETE",
        "/suppressions/zoe@example.com",
        sdk.DeletedSuppression,
    ),
]

IDEMPOTENT = {"emails.send", "emails.batch", "events.send"}
PAGINATED = {
    "emails.list",
    "receivedEmails.list",
    "contacts.list",
    "broadcasts.list",
    "suppressions.list",
    "webhooks.deliveries.list",
}
