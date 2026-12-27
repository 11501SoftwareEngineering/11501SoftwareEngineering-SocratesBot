"""Streamed reply parsing and SSE framing; pure functions, no services."""

import json
import random

import pytest

from app.services.reply_stream import (
    JsonFieldReader,
    ReplyFramer,
    error_event,
    text_event,
)


def decode_events(wire: str) -> list[tuple[str, str]]:
    """Same decoding as tests.unit.test_dialogue_contract, without importing the app."""
    events = []
    for block in wire.split("\n\n"):
        if not block:
            continue
        event, data = "message", []
        for line in block.split("\n"):
            if line.startswith("event:"):
                event = line[6:].removeprefix(" ")
            elif line.startswith("data:"):
                data.append(line[5:].removeprefix(" "))
        events.append((event, "\n".join(data)))
    return events


TEXTS = [
    "Consider a case where the rule fails.",
    'She said "wait" \\ then left.',
    "first line\nsecond line\n\nthird",
    "\n\nstarts with blank lines",
    "ends with blank lines\n\n",
    "tab\tand\rcarriage\r\nreturn",
    "中文回覆\uff1a如果條件改變了呢\uff1f",
    "emoji 🦑 and accents café",
    "control \u0001 and \u2028 separators \u2029",
    "{not: json} [brackets] , commas : colons",
    "",
]


def _pieces(raw: str, seed: int) -> list[str]:
    rng = random.Random(seed)  # noqa: S311 - repeatable test data
    pieces, start = [], 0
    while start < len(raw):
        size = rng.randint(1, 7)
        pieces.append(raw[start : start + size])
        start += size
    return pieces


def _read(raw: str, field: str, seed: int) -> str:
    reader = JsonFieldReader(field)
    return "".join(reader.feed(piece) for piece in _pieces(raw, seed))


@pytest.mark.parametrize("text", TEXTS)
@pytest.mark.parametrize("ascii_only", [True, False])
@pytest.mark.parametrize("seed", range(5))
def test_reader_recovers_the_field_from_any_split(text, ascii_only, seed):
    raw = json.dumps(
        {"method": "present_counterexample", "content": text},
        ensure_ascii=ascii_only,
    )
    assert _read(raw, "content", seed) == text


@pytest.mark.parametrize("seed", range(5))
def test_reader_ignores_other_keys_nested_values_and_lookalikes(seed):
    raw = json.dumps(
        {
            "note": 'a "content": "fake" inside a string',
            "nested": {"content": "nested fake", "list": [{"content": "x"}, 1]},
            "numbers": [1, 2.5, -3e2, True, False, None],
            "content": "the real one",
            "after": "ignored",
        }
    )
    assert _read(raw, "content", seed) == "the real one"


def test_reader_reads_the_field_even_when_it_comes_first():
    raw = '{ "hint" : "Why do you think so?" , "other": 1 }'
    assert _read(raw, "hint", 0) == "Why do you think so?"


def test_reader_reports_finished_only_after_the_closing_quote():
    reader = JsonFieldReader("content")
    assert reader.feed('{"content":"Hel') == "Hel"
    assert not reader.finished
    assert reader.feed('lo"') == "lo"
    assert reader.finished
    # Only the first occurrence is read.
    assert reader.feed(',"content":"again"}') == ""


def test_reader_splits_surrogate_pairs_and_replaces_lone_halves():
    raw = '{"content":"\\ud83e\\udd91 \\ud800x \\udc00"}'
    for seed in range(5):
        assert _read(raw, "content", seed) == "🦑 �x �"


def test_reader_returns_nothing_for_a_missing_field():
    assert _read('{"method":"present_counterexample"}', "content", 0) == ""


def _framed(pieces: list[str]) -> str:
    framer = ReplyFramer()
    wire = "".join(framer.push(piece) for piece in pieces) + framer.flush()
    return "".join(data for _, data in decode_events(wire))


@pytest.mark.parametrize("text", TEXTS)
@pytest.mark.parametrize("seed", range(5))
def test_framer_keeps_every_line_break(text, seed):
    expected = text.replace("\r\n", "\n").replace("\r", "\n").lstrip()
    assert _framed(_pieces(text, seed)) == expected


def test_framer_never_starts_an_event_with_a_line_break():
    framer = ReplyFramer()
    wire = "".join(
        framer.push(piece) for piece in ["Hello", "\n\n", "World", "\n", "!", "\n"]
    )
    wire += framer.flush()
    events = decode_events(wire)
    assert all(not data.startswith("\n") for _, data in events)
    assert "".join(data for _, data in events) == "Hello\n\nWorld\n!\n"


def test_framer_does_not_double_a_split_crlf():
    assert _framed(["a\r", "\nb"]) == "a\nb"


def test_framer_holds_text_until_flush_when_only_one_character_arrived():
    framer = ReplyFramer()
    assert framer.push("  ") == ""
    assert not framer.started
    assert framer.push("A") == ""
    assert framer.started
    assert decode_events(framer.flush()) == [("message", "A")]
    assert framer.flush() == ""


def test_text_and_error_events_decode():
    assert decode_events(text_event("a\nb")) == [("message", "a\nb")]
    name, data = decode_events(error_event(409, "Dialogue changed while replying"))[0]
    assert name == "error"
    assert json.loads(data) == {
        "status": 409,
        "detail": "Dialogue changed while replying",
    }
