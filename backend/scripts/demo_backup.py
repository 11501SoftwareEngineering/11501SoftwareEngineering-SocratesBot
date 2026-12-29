"""Restore a local demo course from a portable topic list."""

import argparse
import asyncio
import json
from pathlib import Path
from uuid import UUID, uuid5

from app.core.database import AsyncSessionLocal
from app.core.enums import TopicStage
from app.crud.user import get_user_by_account
from app.models.course import Course, CourseInstructor, CourseMembership
from app.models.topic import Topic
from app.schemas.inquiry import SaveInquiryRequest
from app.services.inquiry import publish_inquiry
from app.services.teacher_ai_settings import effective_default_model
from scripts.seed.catalog import ACCOUNT_STUDENT, ACCOUNT_TEACHER
from scripts.seed.packs.auth import seed_auth
from scripts.seed.runner import require_development

NAMESPACE = UUID("07ea70ab-73b1-4310-985a-6cdaf674371a")


def load(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    name = data["course"].strip()
    if not name or not data["topics"]:
        raise ValueError("課程名稱與題目清單不可空白")
    topics = {}
    for item in data["topics"]:
        key = item["id"].strip()
        if not key or key in topics:
            raise ValueError("題目 id 不可空白或重複")
        request = SaveInquiryRequest.model_validate(
            {"content_language": "zh-TW", "setup": item["setup"]}
        )
        if any(not value for value in request.setup.model_dump().values()):
            raise ValueError(f"{key} 必須填完八欄")
        topics[key] = request
    return name, topics


async def restore(name, topics):
    require_development()
    async with AsyncSessionLocal() as db:
        await seed_auth(db)
        teacher = await get_user_by_account(db, ACCOUNT_TEACHER.account_id)
        student = await get_user_by_account(db, ACCOUNT_STUDENT.account_id)
        if teacher.role != ACCOUNT_TEACHER.role or student.role != ACCOUNT_STUDENT.role:
            raise ValueError("測試帳號角色不符")
        course = await db.get(Course, NAMESPACE)
        if course is None:
            course = Course(
                id=NAMESPACE,
                created_by=teacher.id,
                name=name,
                invitation_code="DM" + NAMESPACE.hex[:6].upper(),
            )
            db.add(course)
            await db.flush()
            db.add(CourseInstructor(course_id=course.id, teacher_id=teacher.id))
            db.add(
                CourseMembership(
                    course_id=course.id, user_id=student.id, role="STUDENT"
                )
            )
            await db.flush()
        elif course.created_by != teacher.id or course.name != name:
            raise ValueError("備援課程與清單不符，請檢查課程名稱與擁有者")
        model = await effective_default_model(db, teacher.id)
        for key, request in topics.items():
            topic_id = uuid5(NAMESPACE, key)
            topic = await db.get(Topic, topic_id)
            if topic is not None:
                if (
                    topic.course_id != NAMESPACE
                    or topic.stage != TopicStage.CONVERSATION
                ):
                    raise ValueError(f"{key} 已存在但課程或階段不符")
                print("已存在，保留原活動", request.setup.topic)
                continue
            db.add(
                Topic(
                    id=topic_id,
                    course_id=NAMESPACE,
                    created_by=teacher.id,
                    title=request.setup.topic,
                    model_id=model,
                    content_language="zh-TW",
                )
            )
            await db.flush()
            await publish_inquiry(db, teacher, topic_id, request)
            print("已發布", request.setup.topic)
        await db.commit()
        print("課程", name, "模型", model)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    name, topics = load(args.file)
    if args.check:
        print(name, len(topics), "題")
        for request in topics.values():
            print(request.setup.topic)
    else:
        asyncio.run(restore(name, topics))
