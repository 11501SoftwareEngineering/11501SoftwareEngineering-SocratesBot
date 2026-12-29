"""Import a local JSON course list and initialize the development accounts.

From backend: python -m scripts.demo_backup [PATH] [--check]
Use --teacher and --student to override the development account IDs.
"""

import argparse
import asyncio
import json
from pathlib import Path
from uuid import UUID, uuid5

from app.core.database import AsyncSessionLocal
from app.core.enums import TopicStage
from app.crud import topic as topic_crud
from app.crud.user import get_user_by_account
from app.models.course import Course, CourseInstructor, CourseMembership
from app.models.topic import Topic
from app.schemas.inquiry import SaveInquiryRequest
from app.services.course_invites import generate_invite_code
from app.services.teacher_ai_settings import effective_default_model
from scripts.seed.catalog import ACCOUNT_STUDENT, ACCOUNT_TEACHER
from scripts.seed.packs.auth import seed_auth
from scripts.seed.runner import require_development

NAMESPACE = UUID("07ea70ab-73b1-4310-985a-6cdaf674371a")


def load(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    courses = {}
    for item in data["courses"]:
        key = item["id"].strip()
        if not key or key in courses:
            raise ValueError("課程 id 不可空白或重複")
        courses[key] = parse_course(item)
    if not courses:
        raise ValueError("課程清單不可空白")
    return courses


def parse_course(data):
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
    return name, data["description"], topics


async def restore(courses, teacher_account, student_account):
    require_development()
    async with AsyncSessionLocal() as db:
        if (teacher_account, student_account) == (
            ACCOUNT_TEACHER.account_id,
            ACCOUNT_STUDENT.account_id,
        ):
            await seed_auth(db)
        teacher = await get_user_by_account(db, teacher_account)
        student = await get_user_by_account(db, student_account)
        if teacher is None or student is None:
            raise ValueError(
                "請先建立師生帳號，或用 --teacher 和 --student 指定既有帳號"
            )
        if teacher.role != ACCOUNT_TEACHER.role or student.role != ACCOUNT_STUDENT.role:
            raise ValueError("測試帳號角色不符")
        model = await effective_default_model(db, teacher.id)
        for course_key, (name, description, topics) in courses.items():
            course_id = uuid5(NAMESPACE, course_key)
            course = await db.get(Course, course_id)
            if course is None:
                course = Course(
                    id=course_id,
                    created_by=teacher.id,
                    name=name,
                    description=description,
                    invitation_code=generate_invite_code(),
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
            for key, request in topics.items():
                topic_id = uuid5(course_id, key)
                topic = await db.get(Topic, topic_id)
                if topic is not None:
                    if (
                        topic.course_id != course_id
                        or topic.stage != TopicStage.CONVERSATION
                    ):
                        raise ValueError(f"{key} 已存在但課程或階段不符")
                    print("已存在，保留原活動", request.setup.topic)
                    continue
                # Seed a complete fixture without calling the live publishing API.
                setup = request.setup
                topic = Topic(
                    id=topic_id,
                    course_id=course_id,
                    created_by=teacher.id,
                    title=setup.topic,
                    description=setup.core_question,
                    model_id=model,
                    stage=TopicStage.CONVERSATION.value,
                    content_language="zh-TW",
                    age_band=setup.age_band,
                    max_turns=setup.max_turns,
                    inquiry_topic=setup.topic,
                    core_question=setup.core_question,
                    inquiry_focus=setup.inquiry_focus,
                    background_info=setup.background_info,
                    exclusions=setup.exclusions,
                    opening_message=setup.opening_message,
                )
                db.add(topic)
                await db.flush()
                await topic_crud.record_inquiry_change(
                    db, topic, prompt_stage="demo_import", prompt_version="1"
                )
                print("已發布", request.setup.topic)
            print("課程", name, "模型", model)
        await db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "file",
        type=Path,
        nargs="?",
        default=Path(__file__).resolve().parents[1] / "demo_topics.json",
    )
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--teacher", default=ACCOUNT_TEACHER.account_id)
    parser.add_argument("--student", default=ACCOUNT_STUDENT.account_id)
    args = parser.parse_args()
    try:
        courses = load(args.file)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    if args.check:
        for name, _, topics in courses.values():
            print(name, len(topics), "題")
            for request in topics.values():
                print(request.setup.topic)
    else:
        try:
            asyncio.run(restore(courses, args.teacher, args.student))
        except ValueError as exc:
            parser.error(str(exc))
