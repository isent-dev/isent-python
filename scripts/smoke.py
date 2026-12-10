"""Live smoke test: send one email with an is_test_ key and read it back, with this SDK.

    export ISENT_API_KEY=is_test_... ISENT_SMOKE_FROM="Smoke <smoke@your-verified-domain>"
    uv run python scripts/smoke.py

Sends one email, replays the send with the same Idempotency-Key, then reads the email back. Exits non-zero on any
failure; skips (exit 0) when ISENT_API_KEY is not set. Only is_test_ keys are accepted. ISENT_BASE_URL points it at
another API; with ISENT_SMOKE_MOCK=1 (a mock such as Prism, which answers with example data) it checks only that
every call succeeds.
"""

from __future__ import annotations

from typing import NoReturn


def fail(message: str) -> NoReturn:
    import sys

    print(f"smoke: FAIL {message}", file=sys.stderr)
    sys.exit(1)


def _strip_mailbox_comments(raw: str) -> str | None:
    depth = 0
    in_quotes = False
    in_literal = False
    out: list[str] = []
    i = 0
    while i < len(raw):
        ch = raw[i]
        if depth > 0:
            if ch == "\\":
                if i + 1 >= len(raw):
                    return None
                i += 2
                continue
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    out.append(" ")
        elif in_quotes:
            out.append(ch)
            if ch == "\\":
                if i + 1 >= len(raw):
                    return None
                i += 1
                out.append(raw[i])
            elif ch == '"':
                in_quotes = False
        elif in_literal:
            if ch == "[":
                return None
            out.append(ch)
            if ch == "\\":
                if i + 1 >= len(raw):
                    return None
                i += 1
                out.append(raw[i])
            elif ch == "]":
                in_literal = False
        elif ch == "(":
            depth = 1
        elif ch in (")", "]"):
            return None
        else:
            if ch == '"':
                in_quotes = True
            elif ch == "[":
                in_literal = True
            out.append(ch)
        i += 1
    if depth != 0 or in_quotes or in_literal:
        return None
    return "".join(out).strip(" \t")


def _unfold_mailbox_fws(raw: str) -> str | None:
    if not raw:
        return None
    out: list[str] = []
    escaped = False
    i = 0
    while i < len(raw):
        ch = raw[i]
        code = ord(ch)
        if ch == "\r":
            if escaped or i + 2 >= len(raw) or raw[i + 1] != "\n" or raw[i + 2] not in (" ", "\t"):
                return None
            i += 2
            continue
        if ch == "\n" or (code < 0x20 and ch != "\t") or code >= 0x7F:
            return None
        out.append(ch)
        escaped = (not escaped) and ch == "\\"
        i += 1
    return "".join(out)


def _normalize_domain_literal(raw_domain: str) -> str | None:
    out: list[str] = []
    i = 1
    end = len(raw_domain) - 1
    while i < end:
        ch = raw_domain[i]
        if ch in ("[", "]"):
            return None
        if ch == "\\":
            if i + 1 >= end:
                return None
            i += 1
            esc = raw_domain[i]
            code = ord(esc)
            if esc != "\t" and (code < 0x20 or code > 0x7E):
                return None
            out.append(f"\\{esc}" if esc in (" ", "\t", "[", "]", "\\") else esc)
        elif ch not in (" ", "\t"):
            code = ord(ch)
            if code < 0x21 or code > 0x7E:
                return None
            out.append(ch)
        i += 1
    return f"[{''.join(out)}]" if out else None


_ATEXT_PUNCT = frozenset("!#$%&'*+/=?^_`{|}~-")


def _trim_ascii_wsp(value: str) -> str:
    start = 0
    end = len(value)
    while start < end and value[start] in (" ", "\t"):
        start += 1
    while end > start and value[end - 1] in (" ", "\t"):
        end -= 1
    return value[start:end]


def _is_alnum_ascii(ch: str) -> bool:
    code = ord(ch)
    return (0x41 <= code <= 0x5A) or (0x61 <= code <= 0x7A) or (0x30 <= code <= 0x39)


def _is_atext_char(ch: str) -> bool:
    return _is_alnum_ascii(ch) or ch in _ATEXT_PUNCT


def _is_valid_domain_label(label: str) -> bool:
    if not label or not _is_alnum_ascii(label[0]) or not _is_alnum_ascii(label[-1]):
        return False
    return all(_is_alnum_ascii(ch) or ch == "-" for ch in label[1:-1])


def _unescape_quoted_inner(inner: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(inner):
        if inner[i] == "\\" and i + 1 < len(inner):
            i += 1
            out.append(inner[i])
        else:
            out.append(inner[i])
        i += 1
    return "".join(out)


def _read_quoted_token(text: str, start: int) -> int:
    i = start + 1
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            if i + 1 >= len(text):
                return -1
            i += 2
            continue
        if ch == '"':
            return i + 1
        i += 1
    return -1


def _read_bracket_literal(text: str, start: int) -> int:
    i = start + 1
    while i < len(text):
        ch = text[i]
        if ch == "[":
            return -1
        if ch == "\\":
            if i + 1 >= len(text):
                return -1
            i += 2
            continue
        if ch == "]":
            return i + 1
        i += 1
    return -1


def _parse_domain_spec(raw: str) -> str | None:
    trimmed = _trim_ascii_wsp(raw)
    if not trimmed:
        return None
    if trimmed.startswith("["):
        if _read_bracket_literal(trimmed, 0) != len(trimmed):
            return None
        return _normalize_domain_literal(trimmed)
    clean_labels: list[str] = []
    for raw_label in trimmed.split("."):
        label = _trim_ascii_wsp(raw_label)
        if not _is_valid_domain_label(label):
            return None
        clean_labels.append(label)
    return ".".join(clean_labels)


def _is_valid_display_name(raw: str) -> bool:
    s = _trim_ascii_wsp(raw)
    if not s:
        return True
    i = 0
    saw_first_word = False
    while i < len(s):
        ch = s[i]
        if ch in (" ", "\t"):
            i += 1
        elif ch == '"':
            end = _read_quoted_token(s, i)
            if end < 0:
                return False
            saw_first_word = True
            i = end
        elif _is_atext_char(ch):
            saw_first_word = True
            while i < len(s) and _is_atext_char(s[i]):
                i += 1
        elif ch == "." and saw_first_word:
            i += 1
        else:
            return False
    return saw_first_word


def _split_route_hops(route_body: str) -> list[str] | None:
    hops: list[str] = []
    start = 0
    i = 0
    while i < len(route_body):
        ch = route_body[i]
        if ch == "[":
            end = _read_bracket_literal(route_body, i)
            if end < 0:
                return None
            i = end
            continue
        if ch == ",":
            hops.append(route_body[start:i])
            start = i + 1
        i += 1
    hops.append(route_body[start:])
    return hops


def _strip_obs_route(angle_inner: str) -> str:
    i = 0
    while i < len(angle_inner) and angle_inner[i] in (" ", "\t", ","):
        i += 1
    if i >= len(angle_inner) or angle_inner[i] != "@":
        return angle_inner
    colon_idx = -1
    j = i
    while j < len(angle_inner):
        ch = angle_inner[j]
        if ch == '"':
            end = _read_quoted_token(angle_inner, j)
            if end < 0:
                return ""
            j = end
            continue
        if ch == "[":
            end = _read_bracket_literal(angle_inner, j)
            if end < 0:
                return ""
            j = end
            continue
        if ch == ":":
            colon_idx = j
            break
        j += 1
    if colon_idx < 0:
        return ""
    hops = _split_route_hops(angle_inner[:colon_idx])
    if hops is None:
        return ""
    saw_hop = False
    for raw_hop in hops:
        hop = _trim_ascii_wsp(raw_hop)
        if not hop:
            continue
        if not hop.startswith("@") or _parse_domain_spec(hop[1:]) is None:
            return ""
        saw_hop = True
    return angle_inner[colon_idx + 1 :] if saw_hop else ""


def _parse_addr_spec(addr_spec: str) -> str:
    at_idx = -1
    i = 0
    while i < len(addr_spec):
        ch = addr_spec[i]
        if ch == '"':
            end = _read_quoted_token(addr_spec, i)
            if end < 0:
                return ""
            i = end
            continue
        if ch == "[":
            end = _read_bracket_literal(addr_spec, i)
            if end < 0:
                return ""
            i = end
            continue
        if ch in ("@", ",", ";", "<", ">"):
            if ch != "@" or at_idx >= 0:
                return ""
            at_idx = i
        i += 1
    if at_idx <= 0 or at_idx >= len(addr_spec) - 1:
        return ""
    raw_local = _trim_ascii_wsp(addr_spec[:at_idx])
    domain_val = _parse_domain_spec(addr_spec[at_idx + 1 :])
    if not raw_local or domain_val is None:
        return ""

    words: list[str] = []
    pos = 0
    expect_word = True
    while pos < len(raw_local):
        while pos < len(raw_local) and raw_local[pos] in (" ", "\t"):
            pos += 1
        if pos >= len(raw_local):
            break
        if expect_word:
            if raw_local[pos] == '"':
                end = _read_quoted_token(raw_local, pos)
                if end < 0:
                    return ""
                words.append(_unescape_quoted_inner(raw_local[pos + 1 : end - 1]))
                pos = end
            elif _is_atext_char(raw_local[pos]):
                start = pos
                while pos < len(raw_local) and _is_atext_char(raw_local[pos]):
                    pos += 1
                words.append(raw_local[start:pos])
            else:
                return ""
            expect_word = False
        else:
            if raw_local[pos] != ".":
                return ""
            pos += 1
            expect_word = True
    if expect_word or not words:
        return ""
    return f"{'.'.join(words).lower()}@{domain_val.lower()}"


def extract_mailbox(raw: str) -> str:
    unfolded = _unfold_mailbox_fws(raw)
    if not unfolded:
        return ""
    cleaned = _strip_mailbox_comments(unfolded)
    if not cleaned:
        return ""
    lt_idx = -1
    gt_idx = -1
    i = 0
    while i < len(cleaned):
        ch = cleaned[i]
        if ch == '"':
            end = _read_quoted_token(cleaned, i)
            if end < 0:
                return ""
            i = end
            continue
        if ch == "[":
            end = _read_bracket_literal(cleaned, i)
            if end < 0:
                return ""
            i = end
            continue
        if ch == "<":
            if lt_idx >= 0 or gt_idx >= 0:
                return ""
            lt_idx = i
        elif ch == ">":
            if lt_idx < 0 or gt_idx >= 0:
                return ""
            gt_idx = i
        i += 1
    if lt_idx >= 0 or gt_idx >= 0:
        if lt_idx < 0 or gt_idx != len(cleaned) - 1:
            return ""
        if not _is_valid_display_name(cleaned[:lt_idx]):
            return ""
        addr_spec = _strip_obs_route(cleaned[lt_idx + 1 : gt_idx])
    else:
        addr_spec = cleaned
    return _parse_addr_spec(addr_spec) if addr_spec else ""


def has_expected_recipient(recipients: object, to: str) -> bool:
    expected_mailbox = extract_mailbox(to)
    if not expected_mailbox or not isinstance(recipients, (list, tuple)) or len(recipients) == 0:
        return False
    matched = False
    for address in recipients:
        if not isinstance(address, str):
            return False
        parsed = extract_mailbox(address)
        if not parsed:
            return False
        if parsed == expected_mailbox:
            matched = True
    return matched


def main() -> None:
    try:
        import os
        import time
        from datetime import datetime, timezone

        from isent import EmailDetail, Isent, IsentError, SendEmailResponse

        key = os.environ.get("ISENT_API_KEY", "")
        if not key:
            print("smoke: ISENT_API_KEY is not set; skipping the live smoke test.")
            return
        if not key.startswith("is_test_"):
            fail("ISENT_API_KEY must be an is_test_ key; the smoke test never uses live keys.")
        sender = os.environ.get("ISENT_SMOKE_FROM", "")
        if not sender:
            fail("ISENT_SMOKE_FROM is not set: a sender on a verified domain, e.g. Smoke <smoke@mail.example.com>.")
        to = os.environ.get("ISENT_SMOKE_TO") or sender
        mock = os.environ.get("ISENT_SMOKE_MOCK") == "1"

        stamp = datetime.now(timezone.utc).isoformat()
        subject = f"isent SDK smoke {stamp}"
        idempotency_key = f"smoke-python-{stamp}"

        with Isent(key) as isent:

            def send() -> SendEmailResponse:
                return isent.emails.send(
                    from_=sender,
                    to=to,
                    subject=subject,
                    text=f"Sent by the isent Python SDK smoke test at {stamp}.",
                    tags=[{"name": "source", "value": "sdk-smoke"}],
                    idempotency_key=idempotency_key,
                )

            sent = send()
            if not sent.id:
                fail("emails.send returned no id.")
            print("smoke: sent email")

            replay = send()
            if not mock:
                if replay.id != sent.id:
                    fail("the replay returned a different email id.")
                if not (replay.last_response and replay.last_response.idempotent_replayed):
                    fail("the replay did not answer idempotent-replayed: true.")
            print("smoke: replay returned the same email")

            email: EmailDetail | None = None
            for _ in range(10):
                try:
                    email = isent.emails.get(sent.id)
                    break
                except IsentError as error:
                    if error.name != "not_found":
                        raise
                    time.sleep(1)
            if email is None:
                fail("emails.get did not find the sent email.")
            if not mock:
                if email.id != sent.id:
                    fail("emails.get returned a different email id.")
                if email.subject != subject:
                    fail("emails.get returned a different subject.")
                if not has_expected_recipient(email.to, to):
                    fail("emails.get did not include the expected recipient.")
            print("smoke: read back email")
        print("smoke: ok")
    except Exception:
        fail("smoke API call failed.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        fail("smoke API call failed.")
