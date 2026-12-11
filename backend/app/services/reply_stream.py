"""Turn a streamed JSON reply into visible text and SSE frames.

The tutor's reply comes back as structured JSON, for example
``{"method": "...", "content": "the visible reply"}``. While the provider streams
that JSON, ``JsonFieldReader`` picks out the characters of one top-level string
field so the student sees the reply as it is written. ``ReplyFramer`` turns those
pieces into SSE ``message`` events.

Nothing here imports the web framework, the database or the HTTP client, so the
parsing can be tested on its own.
"""

from __future__ import annotations

import json
from typing import Any

_ESCAPES = {
    '"': '"',
    "\\": "\\",
    "/": "/",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
}
_WHITESPACE = " \t\r\n"
_NEWLINES = "\r\n"
_REPLACEMENT = "�"


class JsonFieldReader:
    """Read one top-level string field out of JSON text that arrives in pieces.

    ``feed`` takes the next raw piece of JSON and returns the newly decoded
    characters of the field's value (often an empty string). Other keys, nested
    values and escaped quotes are skipped correctly, and escapes such as ``\\n``
    or ``\\u00e9`` are decoded even when split across pieces. Only the first
    occurrence of the field is read.

    This is a display preview only: the caller still parses and validates the
    complete JSON afterwards.
    """

    def __init__(self, field: str) -> None:
        self._field = field
        self._depth = 0
        self._expect_key = False
        self._value_pending = False
        self._last_key: str | None = None
        self._in_string = False
        self._role = "other"  # "key", "target" or "other"
        self._key_chars: list[str] = []
        self._escape = False
        self._hex: str | None = None
        self._high_surrogate: int | None = None
        self._finished = False

    @property
    def finished(self) -> bool:
        """True once the field's closing quote has been read."""
        return self._finished

    def feed(self, piece: str) -> str:
        out: list[str] = []
        for char in piece:
            if self._in_string:
                self._string_char(char, out)
            else:
                self._structural_char(char)
        return "".join(out)

    def _structural_char(self, char: str) -> None:
        if char in _WHITESPACE:
            return
        if char == '"':
            self._start_string()
            return
        if char in "{[":
            self._depth += 1
            self._expect_key = self._depth == 1 and char == "{"
            self._value_pending = False
        elif char in "}]":
            self._depth -= 1
            self._value_pending = False
        elif char == ":" and self._depth == 1:
            self._value_pending = True
        elif char == "," and self._depth == 1:
            self._expect_key = True
            self._value_pending = False
        else:
            # A number, true, false or null.
            self._value_pending = False

    def _start_string(self) -> None:
        self._in_string = True
        if self._depth == 1 and self._expect_key:
            self._role = "key"
            self._key_chars = []
            self._expect_key = False
        elif (
            self._depth == 1
            and self._value_pending
            and self._last_key == self._field
            and not self._finished
        ):
            self._role = "target"
        else:
            self._role = "other"
        self._value_pending = False

    def _string_char(self, char: str, out: list[str]) -> None:
        if self._hex is not None:
            self._hex += char
            if len(self._hex) == 4:
                try:
                    code = int(self._hex, 16)
                except ValueError:
                    code = 0xFFFD
                self._hex = None
                self._emit_code(code, out)
            return
        if self._escape:
            self._escape = False
            if char == "u":
                self._hex = ""
                return
            self._emit(_ESCAPES.get(char, char), out)
            return
        if char == "\\":
            self._escape = True
            return
        if char == '"':
            self._end_string(out)
            return
        self._emit(char, out)

    def _emit_code(self, code: int, out: list[str]) -> None:
        if 0xD800 <= code <= 0xDBFF:
            if self._high_surrogate is not None:
                self._emit_text(_REPLACEMENT, out)
            self._high_surrogate = code
            return
        if 0xDC00 <= code <= 0xDFFF:
            if self._high_surrogate is None:
                self._emit_text(_REPLACEMENT, out)
                return
            high, self._high_surrogate = self._high_surrogate, None
            combined = 0x10000 + ((high - 0xD800) << 10) + (code - 0xDC00)
            self._emit_text(chr(combined), out)
            return
        self._emit(chr(code), out)

    def _emit(self, text: str, out: list[str]) -> None:
        # A high surrogate must be followed by \\uDC00-\\uDFFF; anything else
        # leaves it unpaired, which UTF-8 cannot encode.
        if self._high_surrogate is not None:
            self._high_surrogate = None
            self._emit_text(_REPLACEMENT, out)
        self._emit_text(text, out)

    def _emit_text(self, text: str, out: list[str]) -> None:
        if self._role == "key":
            self._key_chars.append(text)
        elif self._role == "target":
            out.append(text)

    def _end_string(self, out: list[str]) -> None:
        if self._high_surrogate is not None:
            self._high_surrogate = None
            self._emit_text(_REPLACEMENT, out)
        self._in_string = False
        if self._role == "key":
            self._last_key = "".join(self._key_chars)
        elif self._role == "target":
            self._finished = True
        self._role = "other"


def text_event(text: str) -> str:
    """One SSE ``message`` event. CR/CRLF become LF; each line is a data line."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "".join(f"data: {line}\n" for line in lines) + "\n"


def named_event(name: str, payload: dict[str, Any]) -> str:
    """One SSE event whose data is a single line of JSON."""
    return f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def error_event(status_code: int, detail: str) -> str:
    """Terminal ``error`` event for a failure after reply text has been sent."""
    return named_event("error", {"status": status_code, "detail": detail})


class ReplyFramer:
    """Turn reply text pieces into SSE ``message`` events without losing line breaks.

    Clients join an event's data lines with LF, but common SSE parsers (including
    the frontend's ``@microsoft/fetch-event-source``) drop empty data lines at the
    *start* of an event. A piece that begins with ``\\n`` would therefore lose
    that line break. To avoid it, the framer holds back everything from the last
    non-newline character onwards, so every event it sends starts with ordinary
    text and line breaks travel at the end of the previous event instead. The
    held tail is sent by ``flush``. Leading whitespace of the whole reply is not
    shown.
    """

    def __init__(self) -> None:
        self._held = ""
        self._started = False

    @property
    def started(self) -> bool:
        """True once any visible text has been accepted."""
        return self._started

    def push(self, piece: str) -> str:
        held = self._held + piece
        if not self._started:
            held = held.lstrip()
            if not held:
                return ""
            self._started = True
        cut = len(held.rstrip(_NEWLINES)) - 1
        if cut <= 0:
            self._held = held
            return ""
        self._held = held[cut:]
        return text_event(held[:cut])

    def flush(self) -> str:
        held, self._held = self._held, ""
        return text_event(held) if held else ""
