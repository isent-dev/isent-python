# Made from isent/_async/events.py by scripts/unasync.py: edit that file, then run the script.
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .. import _core
from .._core import RequestSpec
from .._models import EventAccepted
from .._params import RequestOptions
from ._http import Resource


class Events(Resource):
    def send(
        self,
        *,
        event: str,
        contact_id: str | None = None,
        email: str | None = None,
        payload: Mapping[str, Any] | None = None,
        idempotency_key: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> EventAccepted:
        """Start matching automations for ``event`` (such as ``user.signed_up``). ``POST /events``

        A partial 202 sets ``limit_reached``. If the monthly allowance blocks all matching runs,
        the API returns 429 ``monthly_quota_exceeded``.`

        Name the contact by ``contact_id`` or ``email`` (an unknown address becomes a new contact). ``payload`` is
        your data for the automation's blocks, sent as given (up to 16 KB).

        Idempotent: an ``Idempotency-Key`` is sent for you; pass ``idempotency_key`` to set your own.
        """
        body = _core.compact(
            {
                "event": event,
                "contact_id": contact_id,
                "email": email,
                "payload": dict(payload) if payload is not None else None,
            }
        )
        return self._http.request(
            RequestSpec("POST", "/events", EventAccepted.from_dict, body=body, idempotent=True),
            request_options,
            idempotency_key=idempotency_key,
        )
