"""Integration: the tested model is saved, metered, and survives a downgrade."""

from __future__ import annotations

import asyncio
import json
import uuid

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.core.database import AsyncSessionLocal, engine
from app.core.enums import UserRole
from app.core.migration import run_migrations
from app.crud import user as user_crud
from app.schemas.teacher_ai_settings import (
    ApiKeyRequest,
    DefaultModelRequest,
    ModelIdRequest,
)
from app.services import teacher_ai_settings as service
from app.services.model_client import OpenAIChatClient

MODEL = "mistralai/any-model"


def _provider(request: httpx.Request) -> httpx.Response:
    if request.method == "GET":
        # The free lookup is down, so both models reach the metered call.
        return httpx.Response(503)
    if json.loads(request.content)["model"] != MODEL:
        return httpx.Response(400, json={"error": {"message": "not a valid model ID"}})
    content = '{"reply": "hi", "ready": true}'
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


@pytest.mark.integration
def test_tested_model_is_saved_and_the_call_is_metered(monkeypatch) -> None:
    monkeypatch.setattr(
        service,
        "OpenAIChatClient",
        lambda: OpenAIChatClient(transport=httpx.MockTransport(_provider)),
    )

    async def _run() -> None:
        await engine.dispose()
        await run_migrations()
        async with AsyncSessionLocal() as db:
            user = await user_crud.create_user(
                db,
                account_id=f"model-{uuid.uuid4().hex[:10]}",
                name="Teacher",
                password="password1",
                role=UserRole.TEACHER,
            )
            await db.commit()
            teacher_id = user.id
            key = ApiKeyRequest(api_key="sk-or-v1-0000000000-model")
            await service.add_api_key(db, user, key)

            for model_id, ok in ((MODEL, True), ("mistralai/missing", False)):
                user = await user_crud.get_user_by_id(db, teacher_id)
                tested = await service.test_model(
                    db, user, ModelIdRequest(model_id=model_id)
                )
                assert tested.ok is ok
            user = await user_crud.get_user_by_id(db, teacher_id)
            with pytest.raises(HTTPException) as refused:
                await service.set_default_model(
                    db, user, DefaultModelRequest(model_id="mistralai/missing")
                )
            assert refused.value.status_code == 422
            user = await user_crud.get_user_by_id(db, teacher_id)
            await service.set_default_model(
                db, user, DefaultModelRequest(model_id=MODEL)
            )
        async with AsyncSessionLocal() as db:
            assert await service.effective_default_model(db, teacher_id) == MODEL
            rows = await db.execute(
                text(
                    "SELECT model_id, stage, credential_source, status, course_id "
                    "FROM ai_usage_events WHERE teacher_id = :id ORDER BY started_at"
                ),
                {"id": teacher_id},
            )
            assert [tuple(row) for row in rows] == [
                (MODEL, "setup", "teacher", "success", None),
                ("mistralai/missing", "setup", "teacher", "failed", None),
            ]
            await db.execute(
                text("DELETE FROM users WHERE id = :id"), {"id": teacher_id}
            )
            await db.commit()
        await engine.dispose()

    asyncio.run(_run())
