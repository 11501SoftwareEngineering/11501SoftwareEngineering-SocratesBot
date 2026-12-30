"""Import a local JSON course list into development or production databases.

Development:
    python -m scripts.demo_backup [PATH] [--check]

Production (existing accounts only; never seeds dev accounts):
    python -m scripts.demo_backup [PATH] --allow-production --teacher <ACCOUNT> [--student <ACCOUNT> ...]
"""

import argparse
import asyncio
import json
from collections.abc import Sequence
from pathlib import Path
from uuid import UUID, uuid5

from sqlalchemy import select

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.enums import TopicStage, UserRole
from app.crud import topic as topic_crud
from app.crud.user import get_user_by_account
from app.models.course import Course, CourseInstructor, CourseMembership
from app.models.topic import Topic
from app.schemas.inquiry import SaveInquiryRequest
from app.services.course_invites import generate_invite_code
from app.services.teacher_ai_settings import effective_default_model
from scripts.seed.catalog import ACCOUNT_STUDENT, ACCOUNT_TEACHER
from scripts.seed.packs.auth import seed_auth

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


def _resolve_target_accounts(
    teacher_account: str | None,
    student_accounts: Sequence[str] | None,
    *,
    is_dev: bool,
) -> tuple[str, list[str], bool]:
    """Return (teacher_account, student_accounts, should_seed_dev_auth)."""
    teacher = teacher_account.strip() if teacher_account is not None else ""
    students: list[str] = []
    if student_accounts is not None:
        for raw in student_accounts:
            cleaned = raw.strip()
            if not cleaned:
                raise ValueError("--student 不可空白")
            if cleaned not in students:
                students.append(cleaned)

    if not is_dev:
        if not teacher:
            raise ValueError("正式環境必須以 --teacher 指定既有教師帳號")
        return teacher, students, False

    if teacher_account is None and student_accounts is None:
        return ACCOUNT_TEACHER.account_id, [ACCOUNT_STUDENT.account_id], True

    if not teacher:
        teacher = ACCOUNT_TEACHER.account_id

    should_seed_dev_auth = teacher == ACCOUNT_TEACHER.account_id and students == [
        ACCOUNT_STUDENT.account_id
    ]
    return teacher, students, should_seed_dev_auth


async def restore(
    courses,
    teacher_account: str | None = None,
    student_accounts: Sequence[str] | None = None,
    *,
    allow_production: bool = False,
):
    is_dev = settings.APP_ENV == "development"
    if not is_dev and not allow_production:
        raise ValueError(
            f"目前 APP_ENV={settings.APP_ENV!r} 非 development，"
            "若要在正式機匯入展示課程，請加上 --allow-production 並以 --teacher 指定既有教師帳號"
        )

    resolved_teacher, resolved_students, should_seed_dev_auth = (
        _resolve_target_accounts(
            teacher_account,
            student_accounts,
            is_dev=is_dev,
        )
    )

    async with AsyncSessionLocal() as db:
        if should_seed_dev_auth:
            await seed_auth(db)

        teacher = await get_user_by_account(db, resolved_teacher)
        if teacher is None:
            raise ValueError(f"找不到教師帳號：{resolved_teacher}，請先建立帳號")
        if teacher.role != UserRole.TEACHER:
            raise ValueError(f"帳號 {resolved_teacher} 不是教師角色")

        students = []
        for account_id in resolved_students:
            student = await get_user_by_account(db, account_id)
            if student is None:
                raise ValueError(f"找不到學生帳號：{account_id}，請先建立帳號")
            if student.role != UserRole.USER:
                raise ValueError(f"帳號 {account_id} 不是學生角色")
            students.append(student)

        model = await effective_default_model(db, teacher.id)
        for course_key, (name, description, topics) in courses.items():
            course_id = uuid5(NAMESPACE, f"{teacher.id}:{course_key}")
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
                await db.flush()
            elif course.created_by != teacher.id or course.name != name:
                raise ValueError("備援課程與清單不符，請檢查課程名稱與擁有者")

            for student in students:
                membership = await db.scalar(
                    select(CourseMembership).where(
                        CourseMembership.course_id == course.id,
                        CourseMembership.user_id == student.id,
                    )
                )
                if membership is None:
                    db.add(
                        CourseMembership(
                            course_id=course.id,
                            user_id=student.id,
                            role="STUDENT",
                        )
                    )
                    await db.flush()
                elif (
                    membership.left_at is not None or membership.blocked_at is not None
                ):
                    print("略過已離開或停權的學生", student.account_id, "於課程", name)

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
            print("課程", name, "邀請碼", course.invitation_code, "模型", model)
        await db.commit()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "file",
        type=Path,
        nargs="?",
        default=Path(__file__).resolve().parents[1] / "demo_topics.json",
    )
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--allow-production",
        action="store_true",
        help="允許在 APP_ENV 非 development 的正式環境匯入（不會建立開發測試帳號）",
    )
    parser.add_argument(
        "--teacher",
        default=None,
        help="既有教師帳號（正式環境必填，開發環境省略時預設為 dev-teacher）",
    )
    parser.add_argument(
        "--student",
        dest="students",
        action="append",
        default=None,
        help="要加入課程的既有學生帳號，可重複指定多次（正式環境可省略，改用邀請碼加入）",
    )
    return parser


if __name__ == "__main__":
    parser = build_parser()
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
            asyncio.run(
                restore(
                    courses,
                    args.teacher,
                    args.students,
                    allow_production=args.allow_production,
                )
            )
        except ValueError as exc:
            parser.error(str(exc))
