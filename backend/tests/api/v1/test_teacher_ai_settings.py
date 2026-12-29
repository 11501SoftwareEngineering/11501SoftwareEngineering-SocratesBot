"""API tests for a teacher's provider key and default model."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import httpx
import pytest

from app.core.config import settings
from app.core.enums import UserRole
from app.core.security import decrypt_api_key
from app.services.model_client import OpenAIChatClient
from tests.api.v1.conftest import bearer_from, seed_user

_KNOWN_MODEL = "openai/gpt-6-luna"
_KNOWN_NAME = "GPT-6 Luna"
_OTHER_MODEL = "openai/gpt-6.1-sol"
_OTHER_NAME = "GPT-6.1 Sol"


@dataclass
class _Row:
    default_model_id: str | None = None
    tested_model_id: str | None = None


@dataclass
class _KeyRow:
    ciphertext: str
    masked_key: str
    position: int
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class _Model:
    model_id: str
    name: str


class _Memory:
    def __init__(self) -> None:
        self.rows: dict[uuid.UUID, _Row] = {}
        self.keys: dict[uuid.UUID, list[_KeyRow]] = {}


def _install(monkeypatch: pytest.MonkeyPatch, memory: _Memory) -> None:
    catalog = {
        _KNOWN_MODEL: _Model(model_id=_KNOWN_MODEL, name=_KNOWN_NAME),
        _OTHER_MODEL: _Model(model_id=_OTHER_MODEL, name=_OTHER_NAME),
    }

    async def get_settings(_db, user_id: uuid.UUID) -> _Row | None:
        return memory.rows.get(user_id)

    async def get_inquiry_model(_db, model_id: str) -> _Model | None:
        return catalog.get(model_id)

    async def lock_owner(_db, _user_id: uuid.UUID) -> None:
        return None

    async def list_keys(_db, user_id: uuid.UUID) -> list[_KeyRow]:
        return sorted(memory.keys.get(user_id, []), key=lambda row: row.position)

    async def add_key(_db, user_id: uuid.UUID, **values) -> _KeyRow:
        row = _KeyRow(**values)
        memory.keys.setdefault(user_id, []).append(row)
        return row

    async def delete_key(_db, user_id: uuid.UUID, key_id: uuid.UUID) -> None:
        memory.keys[user_id] = [
            row for row in memory.keys.get(user_id, []) if row.id != key_id
        ]

    async def set_order(_db, ordered) -> None:
        for position, row in enumerate(ordered):
            row.position = position

    async def set_tested_model(_db, user_id: uuid.UUID, model_id: str) -> None:
        memory.rows.setdefault(user_id, _Row()).tested_model_id = model_id

    async def set_default_model(_db, user_id: uuid.UUID, model_id: str) -> bool:
        row = memory.rows.get(user_id)
        if row is None or row.tested_model_id != model_id:
            return False
        row.default_model_id = model_id
        return True

    target = "app.services.teacher_ai_settings.settings_crud"
    monkeypatch.setattr(f"{target}.get_settings", get_settings)
    monkeypatch.setattr(f"{target}.get_inquiry_model", get_inquiry_model)
    monkeypatch.setattr(f"{target}.set_default_model", set_default_model)
    monkeypatch.setattr(f"{target}.set_tested_model", set_tested_model)
    target = "app.services.teacher_ai_settings.keys_crud"
    monkeypatch.setattr(f"{target}.lock_owner", lock_owner)
    monkeypatch.setattr(f"{target}.list_keys", list_keys)
    monkeypatch.setattr(f"{target}.add_key", add_key)
    monkeypatch.setattr(f"{target}.delete_key", delete_key)
    monkeypatch.setattr(f"{target}.set_order", set_order)


def _login(auth_client, account: str) -> str:
    response = auth_client.post(
        "/api/v1/auth/login",
        json={"account_id": account, "password": "password1"},
    )
    assert response.status_code == 200
    return bearer_from(response)


def _reject_raw_key(text: str, secret: str) -> None:
    stripped = secret.strip()
    if len(stripped) < 8:
        return
    if secret in text or stripped in text:
        raise AssertionError("response included the raw api key")


def _key(width: int) -> str:
    return "a" * width


@pytest.mark.parametrize("has_key", [False, True], ids=["new-teacher", "key-only"])
@pytest.mark.parametrize(
    ("default_id", "default_name"),
    [(_KNOWN_MODEL, _KNOWN_NAME), (_OTHER_MODEL, _OTHER_NAME)],
    ids=["luna-default", "server-override"],
)
def test_settings_show_effective_default_without_saving_a_teacher_selection(
    auth_client, store, monkeypatch, has_key, default_id, default_name
) -> None:
    memory = _Memory()
    _install(monkeypatch, memory)
    monkeypatch.setattr(settings, "OPENROUTER_DEFAULT_MODEL", default_id)
    teacher = seed_user(store, account_id="ai-default", role=UserRole.TEACHER)
    if has_key:
        memory.keys[teacher.id] = [_KeyRow("stored-ciphertext", "aaa...aaaa", 0)]
    response = auth_client.get(
        "/api/v1/users/me/ai/settings",
        headers={"Authorization": _login(auth_client, "ai-default")},
    )
    assert response.status_code == 200
    assert response.json()["default_model"] == {
        "id": default_id,
        "name": default_name,
    }
    assert response.json()["configured"] is has_key
    assert teacher.id not in memory.rows


@pytest.mark.parametrize(
    ("saved_id", "expected"),
    [
        (_OTHER_MODEL, {"id": _OTHER_MODEL, "name": _OTHER_NAME}),
        (
            "mistralai/any-model",
            {"id": "mistralai/any-model", "name": "mistralai/any-model"},
        ),
    ],
    ids=["saved-choice-wins", "own-model-shows-its-id"],
)
def test_settings_preserve_explicit_teacher_model(
    auth_client, store, monkeypatch, saved_id, expected
) -> None:
    memory = _Memory()
    _install(monkeypatch, memory)
    monkeypatch.setattr(settings, "OPENROUTER_DEFAULT_MODEL", _KNOWN_MODEL)
    teacher = seed_user(store, account_id="ai-saved", role=UserRole.TEACHER)
    memory.rows[teacher.id] = _Row(default_model_id=saved_id)
    response = auth_client.get(
        "/api/v1/users/me/ai/settings",
        headers={"Authorization": _login(auth_client, "ai-saved")},
    )
    assert response.status_code == 200
    assert response.json()["default_model"] == expected
    assert memory.rows[teacher.id].default_model_id == saved_id


def test_teacher_saves_reads_and_removes_key_and_keeps_default_model(
    auth_client, store, monkeypatch
) -> None:
    memory = _Memory()
    _install(monkeypatch, memory)
    teacher = seed_user(store, account_id="ai-teacher", role=UserRole.TEACHER)
    token = _login(auth_client, "ai-teacher")
    headers = {"Authorization": token}
    secret = _key(20)

    saved = auth_client.post(
        "/api/v1/users/me/ai/api-keys",
        headers=headers,
        json={"api_key": f"  {secret}  "},
    )
    assert saved.status_code == 201
    _reject_raw_key(saved.text, secret)
    assert saved.json()["configured"] is True
    (key,) = saved.json()["api_keys"]
    assert set(key) == {"id", "masked_key", "created_at"}
    assert key["masked_key"] == "aaa...aaaa"
    ((stored,),) = memory.keys.values()
    assert secret not in stored.ciphertext
    assert decrypt_api_key(stored.ciphertext) == secret

    memory.rows[teacher.id] = _Row(tested_model_id=_KNOWN_MODEL)
    chosen = auth_client.patch(
        "/api/v1/users/me/ai/model",
        headers=headers,
        json={"model_id": _KNOWN_MODEL},
    )
    assert chosen.status_code == 200
    assert chosen.json() == {
        "default_model": {"id": _KNOWN_MODEL, "name": _KNOWN_NAME},
        "message": "Default model updated",
    }

    current = auth_client.get("/api/v1/users/me/ai/settings", headers=headers)
    assert current.status_code == 200
    _reject_raw_key(current.text, secret)
    body = current.json()
    assert body["configured"] is True
    assert body["api_keys"] == [key]
    assert body["default_model"] == {"id": _KNOWN_MODEL, "name": _KNOWN_NAME}

    removed = auth_client.delete(
        f"/api/v1/users/me/ai/api-keys/{key['id']}", headers=headers
    )
    assert removed.status_code == 204
    assert removed.content == b""

    after = auth_client.get("/api/v1/users/me/ai/settings", headers=headers)
    assert after.status_code == 200
    _reject_raw_key(after.text, secret)
    assert after.json()["configured"] is False
    assert after.json()["api_keys"] == []
    assert after.json()["default_model"] == {"id": _KNOWN_MODEL, "name": _KNOWN_NAME}


def test_delete_api_key_is_204_when_nothing_is_stored(
    auth_client, store, monkeypatch
) -> None:
    _install(monkeypatch, _Memory())
    seed_user(store, account_id="ai-empty", role=UserRole.TEACHER)
    token = _login(auth_client, "ai-empty")
    response = auth_client.delete(
        f"/api/v1/users/me/ai/api-keys/{uuid.uuid4()}",
        headers={"Authorization": token},
    )
    assert response.status_code == 204


@pytest.mark.parametrize(
    "kind",
    ["empty", "blank", "short", "long", "whitespace"],
)
def test_bad_api_key_is_422(auth_client, store, monkeypatch, kind: str) -> None:
    _install(monkeypatch, _Memory())
    seed_user(store, account_id=f"ai-bad-{kind}", role=UserRole.TEACHER)
    token = _login(auth_client, f"ai-bad-{kind}")
    secret = {
        "empty": "",
        "blank": "   ",
        "short": _key(19),
        "long": _key(257),
        "whitespace": "aaaa aaaaaaaaaaaaaaaa",
    }[kind]
    response = auth_client.post(
        "/api/v1/users/me/ai/api-keys",
        headers={"Authorization": token},
        json={"api_key": secret},
    )
    _reject_raw_key(response.text, secret)
    assert response.status_code == 422


def _listing(*supported: list[str]) -> httpx.Response:
    endpoints = [{"supported_parameters": item} for item in supported]
    return httpx.Response(200, json={"data": {"endpoints": endpoints}})


def _priced(prompt: str, completion: str) -> httpx.Response:
    pricing = {"prompt": prompt, "completion": completion}
    return httpx.Response(200, json={"data": {"pricing": pricing}})


def _provider(monkeypatch, *responses, listing=None, price=None) -> list[dict]:
    """Answer the model calls with ``responses`` in order; return what was sent.

    ``listing`` answers the free lookup; by default it rules nothing out.
    ``price`` answers the free price lookup; by default it is unknown.
    """
    sent: list[dict] = []
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            assert "Authorization" not in request.headers
            if request.url.path.endswith("/endpoints"):
                found = listing or _listing(["structured_outputs"])
            else:
                assert "/model/" in request.url.path
                found = price or httpx.Response(404)
            if isinstance(found, Exception):
                raise found
            return found
        body = json.loads(request.content)
        sent.append({"key": request.headers["Authorization"], **body})
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(
        "app.services.teacher_ai_settings.OpenAIChatClient",
        lambda: OpenAIChatClient(transport=httpx.MockTransport(handler)),
    )
    # Usage rows need a real database; the integration test covers them.
    for name in ("begin", "finish", "fail_last"):
        monkeypatch.setattr(f"app.services.ai_usage.{name}", AsyncMock())
    return sent


def _answer(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


_GOOD = '{"reply": "你好", "ready": true}'


def _refused(status: int, message: str = "", **metadata) -> httpx.Response:
    return httpx.Response(
        status, json={"error": {"message": message, "metadata": metadata}}
    )


def _test(auth_client, headers, model_id: str):
    return auth_client.post(
        "/api/v1/users/me/ai/model/test", headers=headers, json={"model_id": model_id}
    )


def _save(auth_client, headers, model_id: str):
    return auth_client.patch(
        "/api/v1/users/me/ai/model", headers=headers, json={"model_id": model_id}
    )


def test_only_the_model_that_passed_the_test_can_be_saved(
    auth_client, store, monkeypatch
) -> None:
    _, headers = _teacher(auth_client, store, monkeypatch, "ai-test")
    _add(auth_client, headers, _named("mine"))
    sent = _provider(
        monkeypatch,
        _answer(_GOOD),
        _refused(404, "No endpoints found"),
        price=_priced("0.000003", "0.000015"),
    )
    model = "mistralai/some-model:free"
    assert _save(auth_client, headers, model).status_code == 422

    tested = _test(auth_client, headers, f"  {model} ")
    assert tested.status_code == 200
    body = tested.json()
    assert (body["ok"], body["model_id"], body["reason"]) == (True, model, None)
    assert body["latency_ms"] >= 0
    assert (body["input_price_usd"], body["output_price_usd"]) == (3, 15)
    assert sent[0]["key"] == f"Bearer {_named('mine')}"
    assert sent[0]["model"] == model
    # The same request shape real tasks use, so a pass means something.
    assert sent[0]["response_format"]["json_schema"]["strict"] is True
    assert sent[0]["reasoning"] == {"effort": "low"}

    other = _save(auth_client, headers, _KNOWN_MODEL)
    assert other.status_code == 422
    assert other.json()["detail"] == "Model has not passed the test"
    # A later failure does not take away the pass.
    assert _test(auth_client, headers, "mistralai/bad").json()["ok"] is False
    assert _save(auth_client, headers, "mistralai/bad").status_code == 422
    saved = _save(auth_client, headers, model)
    assert saved.status_code == 200
    assert saved.json()["default_model"] == {"id": model, "name": model}


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (_refused(401), "invalid_key"),
        (_refused(402), "no_credit"),
        (_refused(403, limit_source="key"), "no_credit"),
        (_refused(403, "flagged"), "provider_error"),
        (_refused(400, "x/y is not a valid model ID"), "model_not_found"),
        (_refused(404, "No endpoints found for x/y."), "model_not_found"),
        (_refused(404, "This model has been retired."), "model_not_found"),
        (
            _refused(404, "No endpoints available matching your data policy."),
            "provider_error",
        ),
        (
            _refused(404, "No endpoints found that can handle the parameters."),
            "unsupported_format",
        ),
        (_refused(400, "Provider returned error"), "provider_error"),
        (_refused(429), "rate_limited"),
        (_refused(500), "provider_error"),
        (httpx.ReadTimeout("slow"), "timeout"),
        (httpx.ConnectError("down"), "provider_error"),
        (_answer("Sure! Here is the JSON"), "unsupported_format"),
        (_answer('{"greeting": "hi"}'), "unsupported_format"),
        (_answer('{"reply": "hi", "ready": "yes"}'), "unsupported_format"),
        (_answer('{"reply": "hi", "ready": false}'), "unsupported_format"),
        (_answer('{"reply": " \\n", "ready": true}'), "unsupported_format"),
    ],
)
def test_a_failed_test_says_why_and_saves_nothing(
    auth_client, store, monkeypatch, answer, reason
) -> None:
    memory, headers = _teacher(auth_client, store, monkeypatch, "ai-fail")
    _add(auth_client, headers, _named("mine"))
    _provider(monkeypatch, answer)
    response = _test(auth_client, headers, "author/some-model")
    assert response.status_code == 200
    assert (response.json()["ok"], response.json()["reason"]) == (False, reason)
    assert memory.rows == {}


@pytest.mark.parametrize(
    ("listing", "reason"),
    [
        (httpx.Response(404, json={"error": {"code": 404}}), "model_not_found"),
        (_listing(["reasoning"], ["max_tokens"]), "unsupported_format"),
    ],
)
def test_the_free_lookup_stops_a_model_that_cannot_work(
    auth_client, store, monkeypatch, listing, reason
) -> None:
    memory, headers = _teacher(auth_client, store, monkeypatch, "ai-lookup")
    _add(auth_client, headers, _named("mine"))
    sent = _provider(monkeypatch, listing=listing)
    body = _test(auth_client, headers, "author/some-model").json()
    assert (body["ok"], body["reason"]) == (False, reason)
    # No tokens spent and nothing saved.
    assert sent == [] and memory.rows == {}


@pytest.mark.parametrize(
    "listing",
    [
        _listing(["reasoning"], ["structured_outputs"]),
        _listing(),
        httpx.Response(500),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"data": None}),
        httpx.ConnectError("down"),
        httpx.ReadTimeout("slow"),
    ],
)
def test_an_unclear_lookup_still_sends_the_real_request(
    auth_client, store, monkeypatch, listing
) -> None:
    _, headers = _teacher(auth_client, store, monkeypatch, "ai-unclear")
    _add(auth_client, headers, _named("mine"))
    sent = _provider(monkeypatch, _answer(_GOOD), listing=listing)
    assert _test(auth_client, headers, "author/some-model").json()["ok"] is True
    assert len(sent) == 1


@pytest.mark.parametrize(
    ("price", "expected"),
    [
        (_priced("0.000000075", "0.00000025"), [0.075, 0.25]),
        (_priced("0", "0"), [0, 0]),
        # A router model has no fixed price.
        (_priced("-1", "-1"), [None, None]),
        (_priced("NaN", "0"), [None, None]),
        (httpx.Response(404, json={"error": {}}), [None, None]),
        (httpx.Response(200, json={"data": {}}), [None, None]),
        (httpx.ConnectError("down"), [None, None]),
    ],
)
def test_default_model_price_is_looked_up_without_a_key(
    auth_client, store, monkeypatch, price, expected
) -> None:
    _, headers = _teacher(auth_client, store, monkeypatch, "ai-price")
    sent = _provider(monkeypatch, price=price)
    response = auth_client.get("/api/v1/users/me/ai/model/price", headers=headers)
    assert response.status_code == 200
    assert response.json() == {
        "model_id": settings.OPENROUTER_DEFAULT_MODEL,
        "input_price_usd": expected[0],
        "output_price_usd": expected[1],
    }
    assert sent == []


def test_model_test_needs_a_key(auth_client, store, monkeypatch) -> None:
    _, headers = _teacher(auth_client, store, monkeypatch, "ai-nokey")
    sent = _provider(monkeypatch)
    response = _test(auth_client, headers, _KNOWN_MODEL)
    assert response.status_code == 409
    assert response.json()["detail"] == "Teacher API key is not configured"
    assert sent == []


@pytest.mark.parametrize(
    "model_id",
    [
        "",
        "gpt-4o",
        "a/b/c",
        "https://openrouter.ai/a/b",
        "a/b c",
        "a/" + "b" * 127,
        # Dot segments would point the lookup at another OpenRouter path.
        "../foo",
        "a/..",
        "./x",
        "~../foo",
    ],
)
def test_malformed_model_id_is_422(auth_client, store, monkeypatch, model_id) -> None:
    _, headers = _teacher(auth_client, store, monkeypatch, "ai-malformed")
    sent = _provider(monkeypatch)
    assert _test(auth_client, headers, model_id).status_code == 422
    assert _save(auth_client, headers, model_id).status_code == 422
    assert sent == []


def test_student_is_forbidden(auth_client, store, monkeypatch) -> None:
    _install(monkeypatch, _Memory())
    seed_user(store, account_id="ai-student", role=UserRole.USER)
    token = _login(auth_client, "ai-student")
    headers = {"Authorization": token}
    secret = _key(20)
    calls = [
        auth_client.get("/api/v1/users/me/ai/settings", headers=headers),
        auth_client.post(
            "/api/v1/users/me/ai/api-keys",
            headers=headers,
            json={"api_key": secret},
        ),
        auth_client.delete(
            f"/api/v1/users/me/ai/api-keys/{uuid.uuid4()}", headers=headers
        ),
        auth_client.patch(
            "/api/v1/users/me/ai/model",
            headers=headers,
            json={"model_id": _KNOWN_MODEL},
        ),
        _test(auth_client, headers, _KNOWN_MODEL),
        auth_client.get("/api/v1/users/me/ai/model/price", headers=headers),
    ]
    assert [call.status_code for call in calls] == [403] * 6
    _reject_raw_key("".join(call.text for call in calls), secret)


def test_missing_auth_on_reads_and_delete_is_401(auth_client, monkeypatch) -> None:
    _install(monkeypatch, _Memory())
    read = auth_client.get("/api/v1/users/me/ai/settings")
    removed = auth_client.delete(f"/api/v1/users/me/ai/api-keys/{uuid.uuid4()}")
    assert read.status_code == 401
    assert removed.status_code == 401


def test_missing_auth_on_writes_is_401(auth_client, monkeypatch) -> None:
    _install(monkeypatch, _Memory())
    secret = _key(20)
    saved = auth_client.post(
        "/api/v1/users/me/ai/api-keys",
        json={"api_key": secret},
    )
    chosen = auth_client.patch(
        "/api/v1/users/me/ai/model",
        json={"model_id": _KNOWN_MODEL},
    )
    _reject_raw_key(saved.text, secret)
    assert saved.status_code == 401
    assert chosen.status_code == 401


def test_api_key_max_length(auth_client, store, monkeypatch) -> None:
    _install(monkeypatch, _Memory())
    seed_user(store, account_id="ai-max", role=UserRole.TEACHER)
    secret = _key(256)
    response = auth_client.post(
        "/api/v1/users/me/ai/api-keys",
        headers={"Authorization": _login(auth_client, "ai-max")},
        json={"api_key": secret},
    )
    assert response.status_code == 201
    _reject_raw_key(response.text, secret)


def _teacher(auth_client, store, monkeypatch, account: str) -> tuple[_Memory, dict]:
    memory = _Memory()
    _install(monkeypatch, memory)
    seed_user(store, account_id=account, role=UserRole.TEACHER)
    return memory, {"Authorization": _login(auth_client, account)}


def _add(auth_client, headers, key: str):
    return auth_client.post(
        "/api/v1/users/me/ai/api-keys", headers=headers, json={"api_key": key}
    )


def _named(name: str) -> str:
    return f"sk-or-v1-0000000000-{name}"


def test_keys_are_listed_in_the_order_the_teacher_sets(
    auth_client, store, monkeypatch
) -> None:
    _, headers = _teacher(auth_client, store, monkeypatch, "ai-order")
    for name in ("aaaa", "bbbb", "cccc"):
        added = _add(auth_client, headers, _named(name))
    ids = [key["id"] for key in added.json()["api_keys"]]
    assert [k["masked_key"][-4:] for k in added.json()["api_keys"]] == [
        "aaaa",
        "bbbb",
        "cccc",
    ]
    wanted = [ids[2], ids[0], ids[1]]
    ordered = auth_client.put(
        "/api/v1/users/me/ai/api-keys/order", headers=headers, json={"key_ids": wanted}
    )
    assert ordered.status_code == 200
    current = auth_client.get("/api/v1/users/me/ai/settings", headers=headers).json()
    assert [key["id"] for key in current["api_keys"]] == wanted

    # A list from a tab that missed a change must not drop or invent keys.
    for stale in (ids[:2], [ids[0], ids[0], ids[1]], [*ids, str(uuid.uuid4())]):
        response = auth_client.put(
            "/api/v1/users/me/ai/api-keys/order",
            headers=headers,
            json={"key_ids": stale},
        )
        assert response.status_code == 409
        assert response.json()["detail"] == "API keys changed"


def test_duplicate_and_eleventh_key_are_409(auth_client, store, monkeypatch) -> None:
    memory, headers = _teacher(auth_client, store, monkeypatch, "ai-many")
    for name in "abcdefghij":
        assert _add(auth_client, headers, _named(name)).status_code == 201
    again = _add(auth_client, headers, _named("a"))
    assert (again.status_code, again.json()["detail"]) == (409, "API key already added")
    extra = _add(auth_client, headers, _named("k"))
    assert (extra.status_code, extra.json()["detail"]) == (409, "API key limit reached")
    assert sum(len(rows) for rows in memory.keys.values()) == 10


def test_a_teacher_cannot_delete_another_teachers_key(
    auth_client, store, monkeypatch
) -> None:
    memory, headers = _teacher(auth_client, store, monkeypatch, "ai-mine")
    other = _KeyRow("x", "...", 0)
    owner = uuid.uuid4()
    memory.keys[owner] = [other]
    response = auth_client.delete(
        f"/api/v1/users/me/ai/api-keys/{other.id}", headers=headers
    )
    assert response.status_code == 204
    assert memory.keys[owner] == [other]
