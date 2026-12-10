# Made from isent/_async/api_keys.py by scripts/unasync.py: edit that file, then run the script.
from __future__ import annotations

from typing import Literal

from .. import _core
from .._core import RequestSpec, encode_path
from .._model import Page, page_of
from .._models import ApiKey, ApiKeyCreated, DeletedObject
from .._params import RequestOptions
from ._http import Resource


class ApiKeys(Resource):
    def list(self, *, request_options: RequestOptions | None = None) -> Page[ApiKey]:
        """The keys that work now, newest first: revoked and expired keys are left out. Tokens are never returned again;
        ``token_prefix`` identifies a key. ``GET /api-keys``
        """
        return self._http.request(RequestSpec("GET", "/api-keys", page_of(ApiKey)), request_options)

    def create(
        self,
        *,
        name: str,
        permission: Literal["full_access", "sending_access"] | None = None,
        domain_id: str | None = None,
        mode: Literal["live", "test"] | None = None,
        request_options: RequestOptions | None = None,
    ) -> ApiKeyCreated:
        """Create a key. ``token`` is in this answer only: store it now. ``POST /api-keys``

        ``domain_id`` limits a ``sending_access`` key to one domain. A key created with an API key is tied to it
        (``parent_key_id``): revoking that key revokes this one too, and it expires when that key does
        (``expires_at``). To rotate a key, create the replacement in the dashboard or with a key you keep. A team can
        hold 50 active keys; past that, this raises ``validation_error`` (422) until a key is revoked.
        """
        body = _core.compact({"name": name, "permission": permission, "domain_id": domain_id, "mode": mode})
        return self._http.request(RequestSpec("POST", "/api-keys", ApiKeyCreated.from_dict, body=body), request_options)

    def delete(self, id: str, *, request_options: RequestOptions | None = None) -> DeletedObject:
        """Revoke a key: requests with it fail from now on. ``DELETE /api-keys/{id}``

        Keys created with this key (their ``parent_key_id``) are revoked too, and the keys they created: to rotate a
        key, create the replacement in the dashboard or with a key you keep.
        """
        return self._http.request(
            RequestSpec("DELETE", f"/api-keys/{encode_path(id)}", DeletedObject.from_dict), request_options
        )
