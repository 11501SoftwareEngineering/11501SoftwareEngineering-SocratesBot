"""Exercise JSONB cache merges in temporary tables, never real report rows."""

import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import engine
from app.crud import report as report_crud


@pytest.mark.integration
def test_translation_merge_preserves_source_body_and_separates_reports():
    async def run():
        await engine.dispose()
        attempt_id = uuid4()
        try:
            async with engine.begin() as conn:
                await conn.execute(
                    text("""
                    CREATE TEMP TABLE report_attempts (
                        id uuid PRIMARY KEY, status text,
                        generation_meta jsonb, result_json jsonb,
                        updated_at timestamptz DEFAULT now()
                    ) ON COMMIT DROP
                """)
                )
                await conn.execute(
                    text("""
                        INSERT INTO pg_temp.report_attempts
                            (id, status, generation_meta, result_json)
                        VALUES (:id, 'ready', CAST(:meta AS jsonb), CAST(:body AS jsonb))
                    """),
                    {
                        "id": attempt_id,
                        "meta": '{"report_source":{"language":"zh-TW"},"source_digest":"original"}',
                        "body": '{"viewpoint_summary":"Original summary"}',
                    },
                )
                async with AsyncSession(bind=conn) as db:
                    await report_crud.save_translation(
                        db, attempt_id, "translation_en", {"s0": "English summary"}
                    )
                    await report_crud.save_translation(
                        db, attempt_id, "translation_es", {"s0": "Resumen"}
                    )
                    assert await report_crud.read_translation(
                        db, attempt_id, "translation_en"
                    ) == {"s0": "English summary"}
                    assert (
                        await report_crud.read_translation(
                            db, uuid4(), "translation_en"
                        )
                        is None
                    )
                    row = (
                        await db.execute(
                            text(
                                "SELECT status, result_json, generation_meta FROM pg_temp.report_attempts"
                            )
                        )
                    ).one()
                    assert row.status == "ready"
                    assert row.result_json == {"viewpoint_summary": "Original summary"}
                    assert row.generation_meta["source_digest"] == "original"
                    assert row.generation_meta["report_source"] == {"language": "zh-TW"}
                    assert row.generation_meta["translation_es"] == {"s0": "Resumen"}
                    with pytest.raises(ValueError):
                        await report_crud.save_translation(
                            db, uuid4(), "translation_en", {"s0": "Invalid"}
                        )
        finally:
            await engine.dispose()

    asyncio.run(run())
