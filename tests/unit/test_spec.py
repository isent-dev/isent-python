"""The SDK against the OpenAPI document (openapi/isent.openapi.json): when the spec gains an operation, a
parameter, a schema property, an enum value, an error name or a webhook event the SDK lacks, these tests fail."""

from __future__ import annotations

import asyncio
import collections.abc
import inspect
import json
import re
import types
import typing
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, Literal, get_args, get_origin

import httpx
import pytest

import isent
from isent import API_ERROR_NAMES, AsyncIsent, Isent, Model, Page, webhooks
from isent import _params as params

from . import operations

ROOT = Path(__file__).resolve().parents[2]
SPEC: dict[str, Any] = json.loads((ROOT / "openapi" / "isent.openapi.json").read_text())
SCHEMAS: dict[str, Any] = SPEC["components"]["schemas"]
OPERATIONS = [
    (op["operationId"], method.upper(), path, op)
    for path, item in SPEC["paths"].items()
    for method, op in item.items()
    if isinstance(op, dict) and "operationId" in op
]
OP_IDS = [op_id for op_id, *_ in OPERATIONS]

# Response schemas and their classes. List schemas are Page[item]; checked separately.
MODELS: dict[str, type[Model]] = {
    "ApiKey": isent.ApiKey,
    "ApiKeyCreated": isent.ApiKeyCreated,
    "AutomationRun": isent.AutomationRun,
    "Broadcast": isent.Broadcast,
    "Contact": isent.Contact,
    "ContactTopic": isent.ContactTopic,
    "DeletedObject": isent.DeletedObject,
    "DeletedSuppression": isent.DeletedSuppression,
    "DnsRecord": isent.DnsRecord,
    "Domain": isent.Domain,
    "Email": isent.Email,
    "EmailAttachment": isent.EmailAttachment,
    "EmailDetail": isent.EmailDetail,
    "EmailEvent": isent.EmailEvent,
    "EmailTag": isent.EmailTag,
    "EventAccepted": isent.EventAccepted,
    "ReceivedEmail": isent.ReceivedEmail,
    "ReceivedEmailAttachment": isent.ReceivedEmailAttachment,
    "ReceivedEmailDetail": isent.ReceivedEmailDetail,
    "SandboxEmail": isent.SandboxEmail,
    "Segment": isent.Segment,
    "SegmentContactRemoved": isent.SegmentContactRemoved,
    "SegmentContactsAdded": isent.SegmentContactsAdded,
    "SendBatchResponse": isent.SendBatchResponse,
    "SendEmailResponse": isent.SendEmailResponse,
    "Suppression": isent.Suppression,
    "Template": isent.Template,
    "TemplateVariable": isent.TemplateVariable,
    "Topic": isent.Topic,
    "Webhook": isent.Webhook,
    "WebhookDelivery": isent.WebhookDelivery,
    "WebhookWithSecret": isent.WebhookWithSecret,
    "EmailSentEvent": webhooks.EmailSentEvent,
    "EmailDeliveredEvent": webhooks.EmailDeliveredEvent,
    "EmailDeliveryDelayedEvent": webhooks.EmailDeliveryDelayedEvent,
    "EmailBouncedEvent": webhooks.EmailBouncedEvent,
    "EmailComplainedEvent": webhooks.EmailComplainedEvent,
    "EmailOpenedEvent": webhooks.EmailOpenedEvent,
    "EmailClickedEvent": webhooks.EmailClickedEvent,
    "EmailSuppressedEvent": webhooks.EmailSuppressedEvent,
    "EmailReceivedEvent": webhooks.EmailReceivedEvent,
    "EmailScheduledEvent": webhooks.EmailScheduledEvent,
    "EmailFailedEvent": webhooks.EmailFailedEvent,
    "DomainCreatedEvent": webhooks.DomainCreatedEvent,
    "DomainUpdatedEvent": webhooks.DomainUpdatedEvent,
    "DomainDeletedEvent": webhooks.DomainDeletedEvent,
    "ContactCreatedEvent": webhooks.ContactCreatedEvent,
    "ContactUpdatedEvent": webhooks.ContactUpdatedEvent,
    "ContactDeletedEvent": webhooks.ContactDeletedEvent,
}
# Schemas the SDK represents another way.
OTHER_SCHEMAS = {
    "ApiError": "IsentError (names checked below)",
    "AttachmentDownload": "raw response bytes in AttachmentDownload.content",
    "SendEmailRequest": "the keyword arguments of emails.send and BatchEmailParams (checked with the operations)",
    "WebhookEvent": "isent.webhooks.WebhookEvent, the union of the event classes",
}
# Request objects (TypedDicts) by (operationId, property path).
REQUEST_OBJECTS: dict[tuple[str, str], type] = {
    ("emails.send", "tags"): params.EmailTagParam,
    ("emails.send", "attachments"): params.AttachmentParam,
    ("emails.send", "template"): params.TemplateParam,
    ("emails.batch", "*"): params.BatchEmailParams,
    ("emails.batch", "*.tags"): params.EmailTagParam,
    ("emails.batch", "*.template"): params.TemplateParam,
    ("contacts.create", "topics"): params.TopicSubscriptionParam,
    ("contacts.update", "topics"): params.TopicSubscriptionParam,
    ("contacts.topics.update", "*"): params.TopicSubscriptionParam,
    ("templates.create", "variables"): params.TemplateVariableParam,
    ("templates.update", "variables"): params.TemplateVariableParam,
}
# What the SDK leaves out on purpose.
LEFT_OUT = {
    ("emails.batch", "*.attachments"): "the API takes no attachments in a batch",
    ("emails.batch", "*.scheduled_at"): "the API takes no scheduling in a batch",
}


def resolve(schema: dict[str, Any]) -> dict[str, Any]:
    """The schema behind a $ref, without a null alternative."""
    while "$ref" in schema:
        schema = SCHEMAS[schema["$ref"].split("/")[-1]]
    for key in ("anyOf", "oneOf"):
        options = [s for s in schema.get(key, []) if s.get("type") != "null"]
        if len(options) == 1:
            return resolve(options[0])
    return schema


def is_nullable(schema: dict[str, Any]) -> bool:
    """The property takes JSON null (``"type": [..., "null"]`` or a null alternative)."""
    types_ = schema.get("type")
    if isinstance(types_, list) and "null" in types_:
        return True
    return any(option.get("type") == "null" for option in schema.get("anyOf", []) + schema.get("oneOf", []))


def is_object(schema: dict[str, Any]) -> bool:
    return "properties" in schema


def py_name(wire: str) -> str:
    return wire + "_" if wire in ("from",) else wire


def snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def resource_method(client: object, op_id: str) -> Any:
    *resources, name = op_id.split(".")
    target = client
    for resource in resources:
        target = getattr(target, snake(resource))
    return getattr(target, snake(name), None)


@pytest.fixture(scope="module")
def clients() -> Iterator[tuple[Isent, AsyncIsent]]:
    with Isent("is_test_spec") as sync:
        yield sync, AsyncIsent("is_test_spec")


def request_body(op: dict[str, Any]) -> dict[str, Any] | None:
    content = op.get("requestBody", {}).get("content", {}).get("application/json")
    return resolve(content["schema"]) if content else None


def unwrap(annotation: Any) -> Any:
    """The type inside Optional, Iterable, Sequence and list annotations."""
    origin = get_origin(annotation)
    if origin in (typing.Union, types.UnionType):
        options = [a for a in get_args(annotation) if a is not type(None) and a is not isent.NotGiven]
        return unwrap(options[0]) if len(options) == 1 else annotation
    if origin in (list, collections.abc.Sequence, collections.abc.Iterable):
        return unwrap(get_args(annotation)[0])
    return annotation


def typed_keys(cls: type) -> set[str]:
    return set(cls.__required_keys__) | set(cls.__optional_keys__)  # type: ignore[attr-defined]


def literal_values(annotation: Any) -> set[Any] | None:
    """The values of the Literal types inside an annotation (through Optional, unions and collections), if any."""
    values: set[Any] = set()
    found = False
    stack = [annotation]
    while stack:
        current = stack.pop()
        if get_origin(current) is Literal:
            found = True
            values |= set(get_args(current))
        else:
            stack.extend(get_args(current))
    return values if found else None


def enum_errors(where: str, enum: list[Any] | None, annotation: Any) -> list[str]:
    """A spec enum of strings must be a Literal of exactly its values (a `const: true` flag stays a bool)."""
    if not enum or not all(isinstance(value, str) for value in enum):
        return []
    values = literal_values(annotation)
    if values is None:
        return [f"{where}: an enum in the spec, typed {annotation}"]
    if values != set(enum):
        return [f"{where}: {sorted(values)} != spec {sorted(enum)}"]
    return []


def schema_enum(schema: dict[str, Any]) -> list[Any] | None:
    """The enum of a property, or of the items of an array property."""
    resolved = resolve(schema)
    if "const" in resolved:
        return [resolved["const"]]
    return resolved.get("enum") or resolve(resolved.get("items", {})).get("enum")


def check_request_object(op_id: str, prefix: str, schema: dict[str, Any], cls: type, errors: list[str]) -> None:
    keys = typed_keys(cls)
    hints = typing.get_type_hints(cls)
    for prop, sub in schema["properties"].items():
        path = f"{prefix}.{prop}" if prefix else prop
        if (op_id, path) in LEFT_OUT:
            continue
        if prop not in keys:
            errors.append(f"{op_id}: {cls.__name__} has no key {prop!r}")
            continue
        errors += enum_errors(f"{op_id}: {cls.__name__}[{prop!r}]", schema_enum(sub), hints[prop])
        check_nested_request(op_id, path, resolve(sub), hints[prop], errors)


def check_nested_request(op_id: str, path: str, schema: dict[str, Any], annotation: Any, errors: list[str]) -> None:
    target = resolve(schema.get("items", {})) if schema.get("type") == "array" else schema
    if not is_object(target):
        return
    cls = REQUEST_OBJECTS.get((op_id, path))
    if cls is None:
        errors.append(f"{op_id}: no TypedDict for the object at {path!r}")
        return
    if unwrap(annotation) is not cls:
        errors.append(f"{op_id}: {path!r} is typed {annotation}, not {cls.__name__}")
    check_request_object(op_id, path, target, cls, errors)


@pytest.mark.parametrize(("op_id", "method", "path", "op"), OPERATIONS, ids=OP_IDS)
def test_every_operation_has_a_method_with_every_parameter(
    clients: tuple[Isent, AsyncIsent], op_id: str, method: str, path: str, op: dict[str, Any]
) -> None:
    sync, async_ = clients
    errors: list[str] = []
    for client in (sync, async_):
        function = resource_method(client, op_id)
        assert function is not None, f"{type(client).__name__} has no method for {op_id}"
        assert inspect.iscoroutinefunction(function) == (client is async_), op_id
        signature = inspect.signature(function)
        hints = typing.get_type_hints(function)
        positional = [p.name for p in signature.parameters.values() if p.kind is p.POSITIONAL_OR_KEYWORD]
        keywords = {p.name for p in signature.parameters.values() if p.kind is p.KEYWORD_ONLY}
        path_params = re.findall(r"\{([^}]+)\}", path)
        body = request_body(op)
        array_body = body is not None and body.get("type") == "array"
        assert len(positional) == len(path_params) + (1 if array_body else 0), f"{op_id}: positional arguments"
        assert "request_options" in keywords
        query = {p["name"]: p.get("schema", {}) for p in op.get("parameters", []) if p.get("in") == "query"}
        errors += [f"{op_id}: no keyword {q!r}" for q in query if q not in keywords]
        for q, schema in query.items():
            if q in keywords:
                errors += enum_errors(f"{op_id}: {q}", schema_enum(schema), hints[q])
        takes_key = any(p.get("in") == "header" and p["name"] == "Idempotency-Key" for p in op.get("parameters", []))
        assert ("idempotency_key" in keywords) == takes_key, f"{op_id}: idempotency_key"
        if body is None:
            continue
        if array_body:
            items = resolve(body["items"])
            check_nested_request(op_id, "*", body, hints[positional[-1]], errors)
            assert is_object(items)
        else:
            required = set(body.get("required", []))
            for prop, sub in body.get("properties", {}).items():
                name = py_name(prop)
                if name not in keywords:
                    errors.append(f"{op_id}: no keyword {name!r}")
                    continue
                parameter = signature.parameters[name]
                assert (parameter.default is inspect.Parameter.empty) == (prop in required), f"{op_id}: {name} required"
                errors += enum_errors(f"{op_id}: {name}", schema_enum(sub), hints[name])
                if is_nullable(sub) and parameter.default is not isent.NOT_GIVEN:
                    errors.append(f"{op_id}: {name} takes null (to clear it), so it must default to NOT_GIVEN")
                check_nested_request(op_id, prop, resolve(sub), hints[name], errors)
            expected = {py_name(p) for p in body.get("properties", {})} | {"request_options", "idempotency_key"}
            errors += [f"{op_id}: keyword {k!r} is not in the spec" for k in keywords - expected]
    assert not errors, "\n".join(errors)


def sample(schema: dict[str, Any]) -> Any:
    """A value of the property's type, for a call that passes its required arguments."""
    schema = resolve(schema)
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    kind = next((t for t in kind if t != "null"), None) if isinstance(kind, list) else kind
    return {"integer": 1, "number": 1, "boolean": True, "array": [], "object": {}}.get(kind or "", "x")


@pytest.mark.parametrize(("op_id", "method", "path", "op"), OPERATIONS, ids=OP_IDS)
def test_every_nullable_property_is_sent_as_null(op_id: str, method: str, path: str, op: dict[str, Any]) -> None:
    """None sends JSON null for each property the spec lets you clear, in both clients."""
    body = request_body(op)
    nullable = [p for p, sub in (body or {}).get("properties", {}).items() if is_nullable(sub)]
    if not nullable:
        return
    assert body is not None
    sent: list[Any] = []

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={})

    args = ["x_1" for _ in re.findall(r"\{([^}]+)\}", path)]
    kwargs: dict[str, Any] = {py_name(p): sample(body["properties"][p]) for p in body.get("required", [])}
    kwargs.update({py_name(p): None for p in nullable})
    with httpx.Client(transport=httpx.MockTransport(handle)) as http, Isent("is_test_spec", http_client=http) as sync:
        resource_method(sync, op_id)(*args, **kwargs)
    asyncio.run(_call_async(op_id, handle, args, kwargs))
    for request in sent:
        assert {p: request.get(p, "left out") for p in nullable} == dict.fromkeys(nullable), op_id


async def _call_async(
    op_id: str, handle: Callable[[httpx.Request], httpx.Response], args: list[Any], kwargs: dict[str, Any]
) -> None:
    async with (
        httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http,
        AsyncIsent("is_test_spec", http_client=http) as client,
    ):
        await resource_method(client, op_id)(*args, **kwargs)


def test_every_operation_is_listed() -> None:
    assert sorted(op.id for op in operations.OPERATIONS) == sorted(OP_IDS)
    assert {op_id for op_id, _, _, op in OPERATIONS if op.get("x-isent-pagination")} == operations.PAGINATED


def test_attachment_download_is_binary() -> None:
    op = next(op for op_id, _, _, op in OPERATIONS if op_id == "receivedEmails.attachments.download")
    schema = op["responses"]["200"]["content"]["application/octet-stream"]["schema"]
    assert resolve(schema) is SCHEMAS["AttachmentDownload"]
    assert resolve(schema)["format"] == "binary"
    assert typing.get_type_hints(isent.AttachmentDownload)["content"] is bytes


def test_no_method_without_an_operation(clients: tuple[Isent, AsyncIsent]) -> None:
    extra = {"iterate", "verify"}
    for client in clients:
        known = set(OP_IDS)
        for name, resource in vars(client).items():
            if name.startswith("_"):
                continue
            stack = [(name, resource)]
            while stack:
                prefix, obj = stack.pop()
                for attr, value in vars(obj).items():
                    if not attr.startswith("_"):
                        stack.append((f"{prefix}.{attr}", value))
                for attr in dir(type(obj)):
                    if attr.startswith("_") or attr in extra:
                        continue
                    op_id = ".".join(
                        re.sub(r"_([a-z])", lambda m: m.group(1).upper(), part)
                        for part in f"{prefix}.{attr}".split(".")
                    )
                    assert op_id in known, f"{op_id} is not an operation of the spec"


def test_iterate_exactly_on_paginated_operations(clients: tuple[Isent, AsyncIsent]) -> None:
    for op_id, _, _, op in OPERATIONS:
        parent = op_id.rsplit(".", 1)[0]
        for client in clients:
            if op_id.endswith(".list"):
                has_iterate = resource_method(client, f"{parent}.iterate") is not None
                assert has_iterate == bool(op.get("x-isent-pagination")), op_id


def model_errors(name: str, schema: dict[str, Any], cls: type[Model], seen: set[str]) -> list[str]:
    if f"{name}:{cls.__name__}" in seen:
        return []
    seen.add(f"{name}:{cls.__name__}")
    fields = {spec.wire: spec for spec in cls._fields()}
    properties = schema.get("properties", {})
    errors = [f"{name}: {cls.__name__} lacks {wire!r}" for wire in properties if wire not in fields]
    errors += [
        f"{name}: {cls.__name__}.{f.attr} is not in the spec" for wire, f in fields.items() if wire not in properties
    ]
    for wire, sub in properties.items():
        if wire not in fields:
            continue
        resolved = resolve(sub)
        annotation = unwrap(fields[wire].type)
        errors += enum_errors(f"{name}.{wire}", schema_enum(sub), fields[wire].type)
        target = resolve(resolved.get("items", {})) if resolved.get("type") == "array" else resolved
        if is_object(target):
            if not (isinstance(annotation, type) and issubclass(annotation, Model)):
                errors.append(f"{name}.{wire}: an object in the spec, typed {annotation}")
                continue
            errors += model_errors(f"{name}.{wire}", target, annotation, seen)
    return errors


def test_every_schema_is_implemented_with_every_property_and_enum() -> None:
    errors: list[str] = []
    for name, schema in SCHEMAS.items():
        if name in OTHER_SCHEMAS:
            continue
        if name.endswith("List"):
            assert set(schema["properties"]) == {"object", "has_more", "data"}, name
            item = schema["properties"]["data"]["items"]["$ref"].split("/")[-1]
            assert item in MODELS, f"{name}: items {item}"
            assert {spec.wire for spec in Page._fields()} == {"object", "has_more", "data"}
            continue
        if name not in MODELS:
            errors.append(f"schema {name} has no class")
            continue
        errors += model_errors(name, schema, MODELS[name], set())
    assert not errors, "\n".join(errors)


def test_knows_every_error_name() -> None:
    assert set(SCHEMAS["ApiError"]["properties"]["name"]["enum"]) == API_ERROR_NAMES


def test_knows_every_webhook_event() -> None:
    assert set(SPEC["webhooks"]) == set(webhooks.WEBHOOK_EVENT_TYPES)
    union = set(get_args(webhooks.WebhookEvent))
    mapping = SCHEMAS["WebhookEvent"]["discriminator"]["mapping"]
    assert set(mapping) == set(webhooks.WEBHOOK_EVENT_TYPES)
    for event_type, ref in mapping.items():
        cls = MODELS[ref.split("/")[-1]]
        assert cls in union
        assert get_args(typing.get_type_hints(cls)["type"]) == (event_type,)
        body = SPEC["webhooks"][event_type]["post"]["requestBody"]["content"]["application/json"]["schema"]
        assert resolve(body) is resolve({"$ref": ref})


def test_every_api_model_is_exported() -> None:
    for cls in MODELS.values():
        module = isent if cls.__module__ == "isent._models" else webhooks
        assert getattr(module, cls.__name__) is cls
