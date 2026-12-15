"""The official Python SDK for the isent email API (https://isent.dev).

::

    from isent import Isent

    isent = Isent()  # reads ISENT_API_KEY
    sent = isent.emails.send(
        from_="Acme <hello@mail.acme.com>",
        to="amira@example.com",
        subject="Welcome to Acme",
        html="<p>Welcome!</p>",
    )
"""

from . import webhooks
from ._async.client import AsyncIsent
from ._attachments import Attachment
from ._core import DEFAULT_BASE_URL, NOT_GIVEN, NotGiven
from ._errors import API_ERROR_NAMES, ApiErrorName, ClientErrorName, IsentError, IsentErrorName
from ._model import Model, Page
from ._models import (
    ApiKey,
    ApiKeyCreated,
    AttachmentDownload,
    AutomationRun,
    Broadcast,
    Contact,
    ContactTopic,
    DeletedObject,
    DeletedSuppression,
    DnsRecord,
    Domain,
    Email,
    EmailAttachment,
    EmailDetail,
    EmailEvent,
    EmailTag,
    EventAccepted,
    ReceivedEmail,
    ReceivedEmailAttachment,
    ReceivedEmailDetail,
    SandboxEmail,
    SandboxEmailEvent,
    SandboxEmailPreview,
    SandboxEventType,
    Segment,
    SegmentContactRemoved,
    SegmentContactsAdded,
    SendBatchResponse,
    SendEmailResponse,
    Suppression,
    Template,
    TemplateVariable,
    Topic,
    Webhook,
    WebhookDelivery,
    WebhookWithSecret,
)
from ._params import (
    AttachmentParam,
    BatchEmailParams,
    EmailTagParam,
    RequestOptions,
    TemplateParam,
    TemplateVariableParam,
    TopicSubscriptionParam,
)
from ._response import RateLimit, ResponseInfo
from ._sync.client import Isent
from ._version import __version__
from .webhooks import WebhookEvent, WebhookVerificationError

__all__ = [
    "API_ERROR_NAMES",
    "DEFAULT_BASE_URL",
    "NOT_GIVEN",
    "ApiErrorName",
    "ApiKey",
    "ApiKeyCreated",
    "AsyncIsent",
    "Attachment",
    "AttachmentDownload",
    "AttachmentParam",
    "AutomationRun",
    "BatchEmailParams",
    "Broadcast",
    "ClientErrorName",
    "Contact",
    "ContactTopic",
    "DeletedObject",
    "DeletedSuppression",
    "DnsRecord",
    "Domain",
    "Email",
    "EmailAttachment",
    "EmailDetail",
    "EmailEvent",
    "EmailTag",
    "EmailTagParam",
    "EventAccepted",
    "Isent",
    "IsentError",
    "IsentErrorName",
    "Model",
    "NotGiven",
    "Page",
    "RateLimit",
    "ReceivedEmail",
    "ReceivedEmailAttachment",
    "ReceivedEmailDetail",
    "RequestOptions",
    "ResponseInfo",
    "SandboxEmail",
    "SandboxEmailEvent",
    "SandboxEmailPreview",
    "SandboxEventType",
    "Segment",
    "SegmentContactRemoved",
    "SegmentContactsAdded",
    "SendBatchResponse",
    "SendEmailResponse",
    "Suppression",
    "Template",
    "TemplateParam",
    "TemplateVariable",
    "TemplateVariableParam",
    "Topic",
    "TopicSubscriptionParam",
    "Webhook",
    "WebhookDelivery",
    "WebhookEvent",
    "WebhookVerificationError",
    "WebhookWithSecret",
    "__version__",
    "webhooks",
]
