# isent for Python

The official Python SDK for the [isent](https://isent.dev) email API.

- Python 3.10+, typed (`py.typed`, checked with `mypy --strict`), one runtime dependency: [httpx](https://www.python-httpx.org).
- A synchronous client, `Isent`, and an asyncio client, `AsyncIsent`, with the same methods.
- Every API operation, with keyword arguments in and typed objects out; errors raise `IsentError`.
- Automatic idempotency keys, safe retries and a timeout.
- Auto-pagination, attachment helpers, webhook verification and a Django email backend.

## Install

```sh
pip install isent
# or: uv add isent · poetry add isent
```

## Quickstart

```python
from isent import Isent

isent = Isent("is_live_...")  # or set ISENT_API_KEY and call Isent()

email = isent.emails.send(
    from_="Acme <hello@mail.acme.com>",
    to="amira@example.com",
    subject="Welcome to Acme",
    html="<p>Thanks for signing up.</p>",
)
print(email.id)
```

`from` is a Python keyword, so the argument is `from_` (and so is the attribute on objects that have one).

With asyncio:

```python
import asyncio

from isent import AsyncIsent


async def main() -> None:
    async with AsyncIsent() as isent:
        email = await isent.emails.send(
            from_="Acme <hello@mail.acme.com>", to="amira@example.com", subject="Hi", text="Hi"
        )
        print(email.id)


asyncio.run(main())
```

Keep your API key on the server. Test keys (`is_test_...`) work the same way as live keys (`is_live_...`).

### Options

```python
import httpx
from isent import Isent

isent = Isent(
    "is_live_...",  # or ISENT_API_KEY
    base_url="https://api.isent.dev/v1",  # or ISENT_BASE_URL
    timeout=30.0,  # seconds per attempt
    max_retries=2,  # retries after the first attempt
    headers={"x-team": "growth"},  # sent with every request
    http_client=httpx.Client(),  # your own client (proxies, transports); httpx.AsyncClient for AsyncIsent
)
```

A client holds a connection pool: make one and reuse it, and close it when you are done (`isent.close()`,
`await isent.aclose()`, or use it as a context manager). A client you pass in `http_client` is yours to close.

Every method also takes `request_options={"timeout": 5, "max_retries": 0, "headers": {...}}` for one call.

### Resources

`emails`, `received_emails` (with `received_emails.attachments`), `domains`, `api_keys`, `contacts` (with `contacts.topics`),
`segments` (with `segments.contacts`), `topics`, `broadcasts`, `templates`, `events`, `webhooks` (with `webhooks.deliveries`)
and `suppressions`. Method names follow the API reference in snake_case, including `list`, `create`, `get`, `update`,
`delete` and actions such as `emails.cancel`, `domains.verify`, `templates.publish` or `webhooks.rotate_secret`.

```python
domain = isent.domains.create(name="mail.acme.com")
for record in domain.records or []:
    print(record.type, record.name, record.value)

contact = isent.contacts.create(email="amira@example.com", first_name="Amira", properties={"plan": "pro"})
isent.contacts.update(contact.id, last_name=None)  # None sends null, to clear a field
isent.segments.contacts.add("seg_123", contact_ids=[contact.id])
```

Arguments and fields use the API's snake_case names. Nested request objects are `TypedDict`s (`EmailTagParam`,
`TemplateParam`, `AttachmentParam`, `BatchEmailParams`, ...), so plain dicts work and your type checker checks them.
Any mapping or iterable works where a dict or list is expected (`UserDict`, `MappingProxyType`, tuples,
generators), at any depth, and `date`, `Enum`, `Decimal` and `UUID` values are sent as JSON.
Dates are ISO 8601 strings in responses; `scheduled_at` also takes a `datetime` (a naive one is taken as UTC). Your
own data is never rewritten: contact `properties`, email `headers`, template `variables`, segment `filter` and event
`payload` keep their keys exactly as you send them.

Responses are dataclasses with attribute access. `obj.to_dict()` gives the JSON as the API sent it, including fields
this version of the SDK does not know yet.

Secrets stay out of logs: `repr()` and `str()` of a new API key (`api_keys.create`) and of a webhook with its signing
secret (`webhooks.create`, `webhooks.rotate_secret`) show `token` and `signing_secret` as `[redacted]`, and the client
never shows its API key. Read the attribute (`key.token`) or `to_dict()` to get the value.

## Errors

Every failure raises an `IsentError`:

```python
from isent import IsentError

try:
    domain = isent.domains.get("dom_123")
except IsentError as error:
    if error.name != "not_found":
        raise
    domain = None
```

`IsentError` has:

- `name`: the API's error name (`validation_error`, `invalid_from_address`, `rate_limit_exceeded`, ...; a name this
  version does not know yet is kept as sent), or one of the client's own: `missing_api_key` (raised by the
  constructor), `network_error`, `timeout`, `invalid_attachment` and `unknown_error`;
- `status_code`: the HTTP status, or `None` when no response arrived;
- `request_id`: the request id from the response headers, for support;
- `headers`: the response headers, or `None`;
- `message`: a readable explanation. Branch on `name`, not on `message`.

Cancelling an asyncio task cancels its request and any retries, with the usual `asyncio.CancelledError`.

An id that is empty, `"."` or `".."` raises `ValueError` and nothing is sent: once the URL is normalised it would
reach another endpoint. The client never follows a redirect, even with an `http_client` set to (the API key would go
along): a 3xx answer raises `unknown_error` with its status.

### Response headers

Every object a method returns carries the response it came from in `last_response`:

```python
email = isent.emails.send(...)
info = email.last_response
info.status_code  # 200
info.headers["x-request-id"]
info.request_id  # x-request-id, else x-vercel-id
info.rate_limit  # RateLimit(limit=10, remaining=9, reset=1), or None
info.idempotent_replayed  # True when the API returned the first response again
```

## Retries and timeouts

Requests that are safe to repeat are retried, up to `max_retries` (default 2) times:

- `GET` requests, and the sends that carry an idempotency key (`emails.send`, `emails.batch`, `events.send`);
- on `429`, `5xx` (except `501`), network errors and timeouts;
- after `retry-after` when the API sends it (a wait over 60 s is not waited for: the error is raised), otherwise
  after an exponential backoff with full jitter (0.5 s, 1 s, 2 s, ..., capped at 8 s).

Other requests are sent once. Each attempt times out after `timeout` seconds (default 30), counted as httpx counts
it: connecting, sending, each wait for data and getting a pooled connection each have the full timeout.

```python
isent.emails.list(request_options={"timeout": 5, "max_retries": 0})
```

## Idempotency

`emails.send`, `emails.batch` and `events.send` always carry an `Idempotency-Key` (a UUID v7 by default), reused on
every retry, so a retried send is sent once. To make a retry from your side safe too (a queue, a later process), pass
your own key:

```python
email = isent.emails.send(**receipt, idempotency_key=f"receipt-{order.id}")
email.last_response.idempotent_replayed  # True when the API returned the first response again
```

A blank key counts as no key: one is generated. Only a per-call key (`idempotency_key=` or an `Idempotency-Key` in
`request_options["headers"]`) is used: an `Idempotency-Key` in the client's `headers` is never sent, since one fixed
key would make every later send a replay of the first. No other operation sends an `Idempotency-Key`.

## Pagination

Paginated lists (`emails`, `received_emails`, `contacts`, `broadcasts`, `suppressions`, `webhooks.deliveries`) return one
page per call.

```python
page = isent.contacts.list(limit=100)
page.data, page.has_more  # pass the last id as `after` for the next page
```

Or iterate over every item; pages are fetched as you go:

```python
for contact in isent.contacts.iterate(segment_id="seg_123"):
    print(contact.email)


async def print_contacts(isent: AsyncIsent) -> None:  # the same with AsyncIsent
    async for contact in isent.contacts.iterate(segment_id="seg_123"):
        print(contact.email)
```

## Sandbox

Use a test key without a domain restriction to render a message and simulate one event. The response includes an
unsigned webhook fixture. No email or webhook is sent.

```python
sample = isent.emails.simulate(
    from_="hello@example.com",
    to="support@example.com",
    subject="Hello {{name}}",
    text="Welcome!",
    event="email.delivered",
    variables={"name": "Amira"},
)
sample.preview.subject  # "Hello Amira"
sample.event.data  # sample webhook data
```

## Received emails

Use a live full-access key. Filter by envelope recipient, domain ID or search text, then fetch the body and
attachment metadata by email ID. You can also pass the `email_id` from an `email.received` webhook to `get()`.

```python
page = isent.received_emails.list(recipient="support@example.com", query="invoice", limit=10)
for summary in page:
    message = isent.received_emails.get(summary.id)
    for attachment in message.attachments:
        if attachment.available and attachment.id:
            download = isent.received_emails.attachments.download(message.id, attachment.id)
            file_bytes = download.content
```

Downloads return up to 10 MiB of original bytes. Treat sender-provided content, including HTML and filenames, as
untrusted. An expired attachment raises `IsentError` with status 404.

## Attachments

Give each attachment `content`, a file `path` or a `url`; the SDK encodes it to base64 before sending.

```python
from pathlib import Path
from isent import Attachment

isent.emails.send(
    from_="Acme <billing@mail.acme.com>",
    to="amira@example.com",
    subject="Your invoice",
    text="Attached.",
    attachments=[
        {"filename": "invoice.pdf", "content": pdf_bytes},  # bytes, or base64 text
        {"filename": "usage.csv", "content": upload},  # a binary file object, read now
        {"path": Path("terms.pdf")},  # read from disk
        {"url": "https://cdn.acme.com/logo.png"},  # downloaded now, with its content type
        Attachment.from_path("report.pdf", content_type="application/pdf"),  # encoded right away
    ],
)
```

For inline images, pass a unique `content_id` of 1–78 characters per attachment, optionally ending in `@domain`.
Use the bare ID without angle brackets or `cid:` in the attachment. Add `cid:` when referencing it in HTML.
The API validates these IDs. Attachments are available only for individual sends.

```python
isent.emails.send(
    from_="Acme <billing@mail.acme.com>",
    to="amira@example.com",
    subject="Welcome",
    html='<img src="cid:logo" alt="Acme">',
    attachments=[Attachment.from_path("logo.png", content_type="image/png", content_id="logo")],
)
```

All four `Attachment` helpers and plain attachment dictionaries accept `content_id`. Sent email attachment
metadata exposes the ID as `content_id` alongside `content_type`. In Django, give inline MIME parts a filename
and a `Content-ID` header such as `<logo@example.com>`. The backend removes the surrounding angle brackets.

The filename defaults to the file's or URL's last segment, and `content_type` to the download's (the API otherwise
infers it from the extension). `Attachment.from_path`, `from_bytes`, `from_file` and `from_url` build SDK-owned
attachments whose `repr()`, `str()` and `pprint` redact signed URLs (origin only), URL-derived filenames
(`[from-url]`) and inline base64 content; caller-owned plain `dict` inputs (`{"url": "https://..."}`) and serialized
wire JSON payloads retain their literal fields, so use `Attachment.from_url(...)` or avoid logging raw request dicts
when URLs carry credentials. Attachments total at most 3 MB and are not allowed in batches. A file that cannot be read or fetched raises
`invalid_attachment` without sending. A `url` must be `http` or `https`; the download follows up to 10 redirects, only
to `http` or `https` and never from `https` to `http`, and stops past 3 MB. Downloads use the call's timeout: a slow host raises `timeout`, and nothing is
sent. Attachment URL downloads never reuse a custom `http_client`'s `auth`, `cookies`, default query `params`, or
credential headers (`Authorization`, `Proxy-Authorization`, `Cookie`, or API-key headers), and always check each
redirect hop manually rather than using automatic client redirects.

## Webhooks

isent signs webhooks with [Standard Webhooks](https://www.standardwebhooks.com). Verify each request with the raw
body (not parsed and re-serialized JSON) and your endpoint's `whsec_` signing secret. `webhooks.verify` returns the
typed event, or raises a `WebhookVerificationError` with a `reason` (`invalid_signature`, `timestamp_too_old`, ...).
It needs no client and no API key. `headers` is any
mapping (Django, Flask and werkzeug, Starlette, httpx, a dict) or iterable of `(name, value)` pairs, such as ASGI's
`scope["headers"]`; it is read once.

```python
from isent.webhooks import ContactCreatedEvent, EmailBouncedEvent, WebhookEvent


def handle(event: WebhookEvent) -> None:
    match event:
        case EmailBouncedEvent(data=data):
            suppress(data.to, data.event.bounce_type)
        case ContactCreatedEvent(data=contact):
            welcome(contact.email)
```

Every event of the API has a class (`EmailDeliveredEvent`, `DomainUpdatedEvent`, ...); an event type newer than this
version arrives as `UnknownWebhookEvent`, with its `data` as a dict. Deliveries are retried: deduplicate on the
`webhook-id` header, which is the same on every retry and replay.

### Django

```python
from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from isent import webhooks


@csrf_exempt
@require_POST
def isent_webhook(request):
    try:
        event = webhooks.verify(request.body, request.headers, settings.ISENT_WEBHOOK_SECRET)
    except webhooks.WebhookVerificationError:
        return HttpResponse(status=400)
    handle(event)
    return HttpResponse(status=204)
```

### FastAPI

```python
import os
from fastapi import FastAPI, HTTPException, Request, Response
from isent import webhooks

app = FastAPI()


@app.post("/webhooks/isent")
async def isent_webhook(request: Request) -> Response:
    try:
        event = webhooks.verify(await request.body(), request.headers, os.environ["ISENT_WEBHOOK_SECRET"])
    except webhooks.WebhookVerificationError:
        raise HTTPException(status_code=400)
    handle(event)
    return Response(status_code=204)
```

### Flask

```python
import os
from flask import Flask, request
from isent import webhooks

app = Flask(__name__)


@app.post("/webhooks/isent")
def isent_webhook():
    try:
        event = webhooks.verify(request.get_data(), request.headers, os.environ["ISENT_WEBHOOK_SECRET"])
    except webhooks.WebhookVerificationError:
        return "", 400
    handle(event)
    return "", 204
```

To test your handler, sign a payload yourself with `webhooks.sign(id=..., timestamp=..., payload=..., secret=...)`
and send it as the `webhook-signature` header.

## Django email backend

Send Django's email (`send_mail`, `EmailMessage`, password resets, error reports) through isent:

```sh
pip install "isent[django]"
```

```python
# settings.py, Django 6.1 and later
MAILERS = {"default": {"BACKEND": "isent.django.EmailBackend"}}
# earlier versions
EMAIL_BACKEND = "isent.django.EmailBackend"

ISENT_API_KEY = os.environ["ISENT_API_KEY"]  # optional: the ISENT_API_KEY environment variable is read too
DEFAULT_FROM_EMAIL = "Acme <hello@mail.acme.com>"
```

Text and HTML bodies (`html_message`, `attach_alternative(html, "text/html")`), cc, bcc, reply-to, extra headers and
attachments are sent (a forwarded email as the `.eml` it holds, a multipart part as a whole MIME entity), and every
message gets an idempotency key. A message with no body, such as one with only attachments, is sent with empty
text. For isent's own options, set `message.isent` before sending; read the email's id afterwards:

```python
message = EmailMultiAlternatives("Your invoice", "See attached.", to=["amira@example.com"])
message.isent = {"tags": [{"name": "category", "value": "billing"}], "idempotency_key": f"invoice-{invoice.id}"}
message.send()
message.isent_id  # "em_..."
```

`message.isent` takes `tags`, `scheduled_at`, `template`, `headers` and `idempotency_key`. The backend's options
(`OPTIONS` of the mailer, or keyword arguments) are `api_key`, `base_url` and `client`.

## License

MIT
