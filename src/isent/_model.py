"""The base of every response object: typed attributes, built from the API's JSON without changing your data."""

from __future__ import annotations

import copy
import dataclasses
import types
import typing
from collections.abc import Callable, Iterator, Mapping
from typing import Any, ClassVar, Generic, Protocol, TypeVar, Union, get_args, get_origin

from ._response import ResponseInfo

__all__ = ["HasId", "Model", "Page", "page_of", "parse_page", "redacted_repr", "wire"]

M = TypeVar("M", bound="Model")


def wire(name: str, *, default: Any = dataclasses.MISSING) -> Any:
    """A field whose JSON name is not its attribute name (``contentType`` read as ``content_type``)."""
    return dataclasses.field(default=default, metadata={"wire": name})


REDACTED = "[redacted]"


def redacted_repr(obj: Model, *secrets: str) -> str:
    """The dataclass repr, with the values of ``secrets`` (field names) shown as ``[redacted]``.

    For the objects that carry a secret (a new API key's ``token``, a webhook's ``signing_secret``): the attribute and
    ``to_dict()`` keep the real value, but ``repr()``, ``str()``, f-strings, logs and tracebacks never show it.
    """
    shown = ", ".join(
        f"{f.name}={REDACTED if f.name in secrets else repr(getattr(obj, f.name))}"
        for f in dataclasses.fields(obj)  # type: ignore[arg-type]
        if f.repr
    )
    return f"{type(obj).__qualname__}({shown})"


class _FieldSpec(typing.NamedTuple):
    attr: str
    wire: str
    type: Any


class Model:
    """A response object.

    Fields are attributes with the API's snake_case names (``from`` is ``from_``). Timestamps are ISO 8601 strings.
    Free-form maps (contact ``properties``, segment ``filter``, delivery ``payload`` ...) are plain dicts, exactly as
    sent. ``to_dict()`` returns the JSON as received, including fields this SDK version does not know yet.
    """

    __fields_cache: ClassVar[dict[type[Model], tuple[_FieldSpec, ...]]] = {}

    _raw: dict[str, Any]
    _response: ResponseInfo | None

    @classmethod
    def _fields(cls) -> tuple[_FieldSpec, ...]:
        cached = Model.__fields_cache.get(cls)
        if cached is None:
            hints = typing.get_type_hints(cls)
            cached = tuple(
                _FieldSpec(f.name, f.metadata.get("wire", f.name.rstrip("_")), hints[f.name])
                for f in dataclasses.fields(cls)  # type: ignore[arg-type]
            )
            Model.__fields_cache[cls] = cached
        return cached

    @classmethod
    def from_dict(cls: type[M], data: Mapping[str, Any]) -> M:
        """Build the object from its JSON (wire) form."""
        values = {spec.attr: _convert(spec.type, data.get(spec.wire)) for spec in cls._fields()}
        obj = cls(**values)
        obj._raw = dict(data)
        obj._response = None
        return obj

    def to_dict(self) -> dict[str, Any]:
        """The object's JSON as the API sent it (a copy)."""
        raw = getattr(self, "_raw", None)
        if raw is None:
            return {spec.wire: _unconvert(getattr(self, spec.attr)) for spec in type(self)._fields()}
        return copy.deepcopy(raw)

    @property
    def last_response(self) -> ResponseInfo | None:
        """The HTTP response this object came from: status, headers, rate limit, request id.

        Set on the object a method returns; ``None`` on objects nested inside it or built by hand.
        """
        return getattr(self, "_response", None)


def _unconvert(value: Any) -> Any:
    if isinstance(value, Model):
        return value.to_dict()
    if isinstance(value, list):
        return [_unconvert(v) for v in value]
    return value


def _convert(tp: Any, value: Any) -> Any:
    """Shape a JSON value after a field's annotation. Lenient: a value of an unexpected shape is kept as it is."""
    if value is None:
        return None
    origin = get_origin(tp)
    if origin is Union or origin is types.UnionType:
        options = [a for a in get_args(tp) if a is not type(None)]
        if len(options) == 1:
            return _convert(options[0], value)
        return value
    if origin is list:
        (item,) = get_args(tp)
        return [_convert(item, v) for v in value] if isinstance(value, list) else value
    if isinstance(tp, type) and issubclass(tp, Model):
        return tp.from_dict(value) if isinstance(value, Mapping) else value
    if tp is int and isinstance(value, str):
        # The spec allows integers as numeric strings; hand out ints.
        try:
            return int(value)
        except ValueError:
            return value
    return value


class HasId(Protocol):
    @property
    def id(self) -> str: ...


T = TypeVar("T")


@dataclasses.dataclass(kw_only=True)
class Page(Model, Generic[T]):
    """A list: one page of a paginated list (newest first), or every item of the others.

    Iterate it for the items of this page; use the resource's ``iterate()`` to walk every page.
    """

    object: str
    has_more: bool
    """More items follow: pass the last item's id as ``after``, or use ``iterate()``."""
    data: list[T]

    def __iter__(self) -> Iterator[T]:
        return iter(self.data)

    def __len__(self) -> int:
        return len(self.data)


def parse_page(data: Mapping[str, Any], item: type[M]) -> Page[M]:
    """A list response, its items built as ``item``."""
    items = data.get("data")
    page: Page[M] = Page(
        object=data.get("object", "list"),
        has_more=bool(data.get("has_more", False)),
        data=[item.from_dict(v) if isinstance(v, Mapping) else v for v in items] if isinstance(items, list) else [],
    )
    page._raw = dict(data)
    page._response = None
    return page


def page_of(item: type[M]) -> Callable[[Mapping[str, Any]], Page[M]]:
    """The parser of a list of ``item``."""
    return lambda data: parse_page(data, item)
