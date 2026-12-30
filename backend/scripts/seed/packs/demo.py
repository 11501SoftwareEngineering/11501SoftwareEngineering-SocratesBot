"""Demo pack: courses in every stage, so each merged PR has data to show.

Reports and summaries are built by the same functions the app uses
(``project_summary``, ``finalize``), with written text in place of model output.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.enums import TaPermission
from app.core.prompts import PromptStage, prompt_for
from app.core.security import encrypt_api_key, hash_password
from app.crud.teacher_api_keys import add_key, list_keys
from app.crud.user import ensure_language, get_user_by_account
from app.models.ai_usage import AiUsageEvent, AiUsagePayload
from app.models.class_summary import ClassSummaryVersion, SummaryAttempt
from app.models.course import (
    Course,
    CourseInstructor,
    CourseMembership,
    CourseTaPermission,
)
from app.models.inquiry_revision import InquiryRevision
from app.models.lookup_message import LookupMessage
from app.models.message import DialogueMessage
from app.models.report_attempt import ReportAttempt
from app.models.session import Session
from app.models.teacher_ai_settings import TeacherAiSettings
from app.models.teacher_api_key import TeacherApiKey
from app.models.topic import Topic
from app.models.user import User, UserLanguage, UserPassword
from app.services.central_synthesis import finalize, from_native
from app.services.dialogue_progress import empty_progress
from app.services.report_adapter import (
    no_responses_summary,
    project_summary,
    source_digest,
    source_snapshot,
)
from app.services.report_text import validate_report
from app.services.report_translation import text_slots
from app.services.summary_text import public_summary, summary_sections
from app.services.teacher_ai_settings import mask_api_key
from scripts.seed import demo_catalog as c
from scripts.seed.catalog import SHARED_PASSWORD
from scripts.seed.errors import SeedError

COURSE_IDS = (c.COURSE_ID, c.KEY_COURSE_ID, c.NO_SETUP_COURSE_ID)
COURSE_CODES = (c.COURSE_CODE, c.KEY_COURSE_CODE, c.NO_SETUP_COURSE_CODE)
# Not real keys: OpenRouter refuses them, but publishing an activity needs one.
FAKE_API_KEYS = ("sk-or-" + "demo" * 6, "sk-or-" + "back" * 6)
EVENT_COUNT = 48


async def seed_demo(db: AsyncSession) -> None:
    """Create the demo accounts and courses. Existing demo courses stay as they are."""
    users = await _ensure_accounts(db)
    if await db.get(Course, c.COURSE_ID) is not None:
        return
    await _reject_code_collision(db)
    now = datetime.now(UTC)
    await _courses(db, users, now)
    topics = await _topics(db, users, now)
    await _teacher_keys(db, users)
    await _open_dialogues(db, users, topics[c.OPEN_TOPIC_ID], now)
    await _draft_summary(db, users, topics[c.DRAFT_TOPIC_ID], now)
    await _published_summary(db, users, topics[c.PUBLISHED_TOPIC_ID], now)
    await _ai_events(db, users, now)
    await db.flush()


async def clear_demo(db: AsyncSession) -> None:
    """Delete the demo courses, AI events and fake API keys, nothing else.

    Demo accounts stay, with their original password and first-login state.
    An API key that someone added to one of them stays too.
    """
    await db.execute(
        delete(AiUsageEvent).where(
            AiUsageEvent.id.in_([_event_id(index) for index in range(EVENT_COUNT)])
        )
    )
    await db.execute(delete(Course).where(Course.id.in_(COURSE_IDS)))
    await db.execute(
        delete(TeacherApiKey).where(
            TeacherApiKey.user_id.in_(
                select(User.id).where(
                    User.account_id.in_([row.account_id for row in c.DEMO_ACCOUNTS])
                )
            ),
            TeacherApiKey.masked_key.in_([mask_api_key(key) for key in FAKE_API_KEYS]),
        )
    )
    digest = await run_in_threadpool(hash_password, SHARED_PASSWORD)
    for account in c.DEMO_ACCOUNTS:
        user = await get_user_by_account(db, account.account_id)
        if user is None:
            continue
        user.name = account.name
        user.password.password_hash = digest
        user.password.must_change_password = account is c.NEW_TEACHER
        language = await ensure_language(db, _language_of(account))
        if [row.language_id for row in user.languages] != [language.id]:
            user.languages = [UserLanguage(language=language)]
    await db.flush()


def _language_of(account) -> str:
    return "en" if account is c.ENGLISH_STUDENT else c.CONTENT_LANGUAGE


async def _ensure_accounts(db: AsyncSession) -> dict[str, User]:
    users: dict[str, User] = {}
    digest: str | None = None
    for account in c.DEMO_ACCOUNTS:
        user = await get_user_by_account(db, account.account_id)
        if user is None:
            digest = digest or await run_in_threadpool(hash_password, SHARED_PASSWORD)
            user = User(
                account_id=account.account_id,
                name=account.name,
                role=account.role.value,
            )
            user.password = UserPassword(
                password_hash=digest,
                must_change_password=account is c.NEW_TEACHER,
            )
            language = await ensure_language(db, _language_of(account))
            user.languages = [UserLanguage(language=language)]
            db.add(user)
        users[account.account_id] = user
    await db.flush()
    return users


async def _reject_code_collision(db: AsyncSession) -> None:
    taken = await db.scalar(
        select(Course.invitation_code).where(
            Course.invitation_code.in_(COURSE_CODES),
            Course.id.not_in(COURSE_IDS),
        )
    )
    if taken is not None:
        msg = f"invitation_code {taken!r} belongs to another course; remove it first"
        raise SeedError(msg)


async def _courses(db: AsyncSession, users: dict[str, User], now: datetime) -> None:
    teacher = users[c.TEACHER.account_id]
    key_teacher = users[c.KEY_TEACHER.account_id]
    no_setup_teacher = users[c.NO_SETUP_TEACHER.account_id]
    created = now - timedelta(days=30)
    db.add_all(
        [
            Course(
                id=c.COURSE_ID,
                name=c.COURSE_NAME,
                description=c.COURSE_DESCRIPTION,
                created_by=teacher.id,
                invitation_code=c.COURSE_CODE,
                created_at=created,
            ),
            Course(
                id=c.KEY_COURSE_ID,
                name=c.KEY_COURSE_NAME,
                created_by=key_teacher.id,
                invitation_code=c.KEY_COURSE_CODE,
                created_at=created,
            ),
            Course(
                id=c.NO_SETUP_COURSE_ID,
                name=c.NO_SETUP_COURSE_NAME,
                created_by=no_setup_teacher.id,
                invitation_code=c.NO_SETUP_COURSE_CODE,
                created_at=created,
            ),
        ]
    )
    await db.flush()
    db.add_all(
        [
            CourseInstructor(course_id=c.COURSE_ID, teacher_id=teacher.id),
            CourseInstructor(course_id=c.KEY_COURSE_ID, teacher_id=key_teacher.id),
            CourseInstructor(
                course_id=c.NO_SETUP_COURSE_ID, teacher_id=no_setup_teacher.id
            ),
        ]
    )
    joined = now - timedelta(days=28)
    for account in c.COURSE_STUDENTS:
        db.add(_member(c.COURSE_ID, users[account.account_id], "STUDENT", joined))
    db.add(_member(c.KEY_COURSE_ID, users[c.STUDENT_1.account_id], "STUDENT", joined))
    left = _member(c.COURSE_ID, users[c.LEFT_STUDENT.account_id], "STUDENT", joined)
    left.left_at = now - timedelta(days=5)
    blocked = _member(
        c.COURSE_ID, users[c.BLOCKED_STUDENT.account_id], "STUDENT", joined
    )
    blocked.left_at = blocked.blocked_at = now - timedelta(days=4)
    blocked.blocked_by = teacher.id
    ta = _member(c.COURSE_ID, users[c.TA.account_id], "TA", joined)
    limited = _member(c.COURSE_ID, users[c.LIMITED_TA.account_id], "TA", joined)
    db.add_all([left, blocked, ta, limited])
    await db.flush()
    for permission in TaPermission:
        db.add(CourseTaPermission(course_membership_id=ta.id, permission=permission))
    db.add(
        CourseTaPermission(
            course_membership_id=limited.id, permission=TaPermission.VIEW_MEMBERS
        )
    )


def _member(
    course_id: UUID, user: User, role: str, joined: datetime
) -> CourseMembership:
    return CourseMembership(
        course_id=course_id, user_id=user.id, role=role, joined_at=joined
    )


async def _topics(
    db: AsyncSession, users: dict[str, User], now: datetime
) -> dict[UUID, Topic]:
    owners = {
        c.COURSE_ID: users[c.TEACHER.account_id].id,
        c.KEY_COURSE_ID: users[c.KEY_TEACHER.account_id].id,
    }
    topics: dict[UUID, Topic] = {}
    for index, spec in enumerate(c.DEMO_TOPICS):
        topic = Topic(
            id=spec.id,
            course_id=spec.course_id,
            created_by=owners[spec.course_id],
            title=spec.title,
            stage=spec.stage,
            content_language=c.CONTENT_LANGUAGE,
            model_id=c.MODEL_ID,
            age_band=spec.age_band,
            max_turns=spec.max_turns,
            inquiry_topic=spec.title,
            core_question=spec.core_question,
            inquiry_focus=spec.inquiry_focus,
            background_info=spec.background_info,
            exclusions=spec.exclusions,
            opening_message=spec.opening_message,
            created_at=now - timedelta(days=25 - index),
        )
        topics[spec.id] = topic
        db.add(topic)
    await db.flush()
    for spec in c.DEMO_TOPICS:
        db.add(
            InquiryRevision(
                topic_id=spec.id,
                version=1,
                body={
                    "age_band": spec.age_band,
                    "max_turns": spec.max_turns,
                    "topic": spec.title,
                    "core_question": spec.core_question,
                    "inquiry_focus": spec.inquiry_focus,
                    "background_info": spec.background_info,
                    "exclusions": spec.exclusions,
                    "opening_message": spec.opening_message,
                },
            )
        )
    return topics


async def _teacher_keys(db: AsyncSession, users: dict[str, User]) -> None:
    """Give two teachers fake keys. A key someone added for a live demo stays."""
    key_teacher = users[c.KEY_TEACHER.account_id].id
    for teacher_id, fake_keys in (
        (users[c.TEACHER.account_id].id, FAKE_API_KEYS[:1]),
        (key_teacher, FAKE_API_KEYS),
    ):
        if await list_keys(db, teacher_id):
            continue
        for position, key in enumerate(fake_keys):
            await add_key(
                db,
                teacher_id,
                ciphertext=encrypt_api_key(key),
                masked_key=mask_api_key(key),
                position=position,
            )
    row = await db.get(TeacherAiSettings, key_teacher)
    if row is None:
        row = TeacherAiSettings(user_id=key_teacher)
        db.add(row)
    row.default_model_id = row.tested_model_id = "openai/gpt-6.1-terra"


# --- 對話 ---


def _milestone(turn: int, summary: str) -> dict:
    return {"met": True, "evidenceExchange": turn, "summary": summary}


def progress_of(argument: c.Argument, turns: int) -> dict:
    """The progress snapshot after ``turns`` answers of a four-step dialogue."""
    progress = empty_progress()
    steps = (
        ("position", argument.position),
        ("reason", argument.reason),
        ("examination", argument.challenge),
        ("response", argument.response),
    )
    for turn, (name, text) in enumerate(steps[:turns], 1):
        progress[name] = _milestone(turn, text)
    if turns >= 1:
        progress["currentPosition"] = argument.position
    if turns >= 2:
        progress["reasons"] = [{"text": argument.reason, "evidenceExchanges": [2]}]
    if turns >= 4:
        progress["currentPosition"] = argument.response
        progress["revisionsOrDefences"] = [
            {"text": argument.response, "evidenceExchanges": [4]}
        ]
        progress["unresolvedQuestions"] = [argument.question]
        progress["focalTensionConnection"] = argument.focus
        progress["coreAssessment"] = {
            "addressed": True,
            "positionExchange": 1,
            "challengeExchange": 3,
            "responseExchange": 4,
            "summary": argument.focus,
            "gaps": [],
            "assessedExchange": turns,
            "statusReady": True,
        }
    return progress


def exchanges_of(argument: c.Argument, turns: int) -> list[tuple[str, str]]:
    """(student answer, tutor reply) pairs; past four, short follow-up turns."""
    pairs = [
        (argument.position, c.ASK_REASON),
        (argument.reason, argument.tutor_challenge),
        (argument.challenge, c.ASK_RESPONSE),
        (argument.response, c.CLOSING),
    ]
    follow_up = (
        f"我還在想這個問題：{argument.question}",
        "這是個好問題。你覺得答案會讓你改變剛才的立場嗎？",
    )
    return [*pairs, *[follow_up] * max(0, turns - len(pairs))][:turns]


async def _dialogue(
    db: AsyncSession,
    *,
    session_id: UUID,
    user: User,
    topic: Topic,
    exchanges: list[tuple[str, str]],
    progress: dict | None,
    started: datetime,
    ending_reason: str | None = None,
    awaiting_end_consent: bool = False,
    translated: bool = False,
) -> tuple[Session, list[DialogueMessage]]:
    completed = ending_reason == "goal_reached"
    ended = started + timedelta(minutes=3 * len(exchanges) + 1)
    meta: dict = {} if progress is None else {"progress": progress}
    if translated:
        for language, texts in c.TRANSLATIONS.items():
            key = opening_cache_key(topic, language)
            meta[key] = texts[topic.opening_message or ""]
    session = Session(
        id=session_id,
        topic_id=topic.id,
        user_id=user.id,
        status="COMPLETED" if completed else "IN_PROGRESS",
        outcome="completed" if completed else "ended" if ending_reason else "open",
        goal_reached=completed or awaiting_end_consent,
        awaiting_end_consent=awaiting_end_consent,
        generation_meta=meta,
        started_at=started,
        completed_at=ended if completed else None,
        ended_at=ended if ending_reason else None,
        ending_reason=ending_reason,
    )
    db.add(session)
    await db.flush()
    lines = [("ai", topic.opening_message or "")]
    for answer, reply in exchanges:
        lines += [("student", answer), ("ai", reply)]
    messages = [
        DialogueMessage(
            session_id=session_id,
            sender=sender,
            content=content,
            created_at=started + timedelta(minutes=index),
        )
        for index, (sender, content) in enumerate(lines)
    ]
    db.add_all(messages)
    await db.flush()
    return session, messages


async def _open_dialogues(
    db: AsyncSession, users: dict[str, User], topic: Topic, now: datetime
) -> None:
    async def add(session_id, account, argument, turns, **options):
        return await _dialogue(
            db,
            session_id=session_id,
            user=users[account.account_id],
            topic=topic,
            exchanges=exchanges_of(argument, turns),
            progress=progress_of(argument, turns) if turns else None,
            started=now - timedelta(hours=20 - turns),
            **options,
        )

    await add(c.SESSION_IN_PROGRESS, c.STUDENT_1, c.ESSAY_RIGHT_TO_EXPLAIN, 2)
    await add(
        c.SESSION_CONSENT,
        c.STUDENT_2,
        c.ESSAY_TEACHER_DECIDES,
        4,
        awaiting_end_consent=True,
    )
    await add(c.SESSION_LAST_TURN, c.STUDENT_3, c.ESSAY_AI_DECIDES, 9)
    await add(
        c.SESSION_ENGLISH_OPEN,
        c.ENGLISH_STUDENT,
        c.ESSAY_AI_DECIDES,
        0,
        translated=True,
    )
    await add(
        c.SESSION_FAILED_REPORT,
        c.STUDENT_4,
        c.ESSAY_AI_DECIDES,
        4,
        ending_reason="student_requested_stop",
    )
    db.add(
        ReportAttempt(
            session_id=c.SESSION_FAILED_REPORT,
            status="failed",
            generation_meta={"progress": progress_of(c.ESSAY_AI_DECIDES, 4)},
        )
    )
    asked = now - timedelta(hours=17)
    db.add_all(
        [
            LookupMessage(
                session_id=c.SESSION_IN_PROGRESS,
                sender="student",
                content=c.LOOKUP_QUESTION,
                quote=c.LOOKUP_QUOTE,
                request_id=c.demo_id(301),
                created_at=asked,
            ),
            LookupMessage(
                session_id=c.SESSION_IN_PROGRESS,
                sender="ai",
                content=c.LOOKUP_ANSWER,
                created_at=asked + timedelta(seconds=4),
            ),
        ]
    )


# --- 報告 ---


def native_summary(argument: c.Argument, turns: int) -> dict:
    complete = turns >= 4
    return {
        "outcome": "complete" if complete else "partial",
        "workingPosition": argument.response if complete else argument.position,
        "strongestReason": argument.reason if turns >= 2 else "",
        "challengeExamined": argument.challenge if turns >= 3 else "",
        "revisionOrDefence": argument.response if complete else "",
        "focalTensionConnection": argument.focus if complete else "",
        "remainingQuestion": argument.question if complete else "",
        "reflection": "整理自這次對話中學生自己說過的內容。",
        "unmetElements": []
        if complete
        else ["回合用完前還沒有回應導魷提出的挑戰，立場是否改變還不清楚。"],
    }


async def _report(
    db: AsyncSession,
    *,
    report_id: UUID,
    session: Session,
    topic: Topic,
    messages: list[DialogueMessage],
    argument: c.Argument | None,
    turns: int,
    translated: bool = False,
) -> ReportAttempt:
    progress = (session.generation_meta or {}).get("progress")
    source = source_snapshot(session, topic, messages, progress)
    raw = (
        native_summary(argument, turns)
        if argument is not None and turns
        else no_responses_summary(c.CONTENT_LANGUAGE)
    )
    body, native = project_summary(raw, source)
    body = validate_report(body, source=source)
    prompt = prompt_for(PromptStage.PERSONAL_REPORT)
    meta = {
        "progress": progress,
        "report_source": source,
        "source_digest": source_digest(source),
        "native_summary": native,
        "report_schema_version": "native-summary-v2",
        "model_id": source["model_id"],
        "generation_method": "seed",
        "prompt_stage": prompt.stage.value,
        "prompt_version": prompt.version,
    }
    if translated:
        for language, texts in c.TRANSLATIONS.items():
            meta[report_cache_key(body, source, language)] = {
                f"s{index}": _translate(text, texts)
                for index, text in enumerate(text_slots(body).values())
            }
    finished = session.ended_at or session.started_at
    attempt = ReportAttempt(
        id=report_id,
        session_id=session.id,
        status="ready",
        result_json=body,
        generation_meta=meta,
        created_at=finished,
        updated_at=finished + timedelta(seconds=40),
    )
    db.add(attempt)
    await db.flush()
    return attempt


def _translate(text: str, texts: dict[str, str]) -> str:
    """Joined fields (position, then reason) are translated part by part."""
    return "\n\n".join(texts[part] for part in text.split("\n\n"))


def _digest(values: list, *, sort_keys: bool) -> str:
    return hashlib.sha256(json.dumps(values, sort_keys=sort_keys).encode()).hexdigest()


# These two keys mirror opening_translation.py and report_translation.py. If the
# app changes its key, `make demo-check` fails on the translated demo.
def opening_cache_key(topic: Topic, language: str) -> str:
    version = prompt_for(PromptStage.OPENING_TRANSLATION).version
    source = topic.opening_message
    digest = _digest(
        [source, topic.content_language, language, version, topic.model_id],
        sort_keys=False,
    )
    return f"opening_translation_{digest}"


def report_cache_key(body: dict, source: dict, language: str) -> str:
    version = prompt_for(PromptStage.REPORT_TRANSLATION).version
    source_language = source["material"]["interfaceLanguage"]
    digest = _digest(
        [body, source_language, language, source["model_id"], version], sort_keys=True
    )
    return f"report_translation_{digest}"


# --- 全班摘要 ---


def _group(
    label: str, description: str, members: list[int], arguments, differences=()
) -> dict:
    return {
        "label": label,
        "description": description,
        "reportIds": [f"report_{number}" for number in members],
        "commonReasons": list(
            dict.fromkeys(arguments[number - 1].reason for number in members)
        ),
        "values": [],
        "assumptions": [],
        "internalDifferences": list(differences),
    }


async def _summary_version(
    db: AsyncSession,
    *,
    topic: Topic,
    version: int,
    reports: list[ReportAttempt],
    overview: str,
    viewpoint: str,
    groups: list[dict],
    created: datetime,
    guidance: str | None = None,
    publish: bool = False,
    previous: ClassSummaryVersion | None = None,
) -> ClassSummaryVersion:
    """Add a version. The newest row also carries what students can read."""
    raw = {
        "overview": overview,
        "viewpointSummary": viewpoint,
        "groups": groups,
        "discussionQuestions": list(c.DISCUSSION_QUESTIONS[topic.id]),
        "limitations": [],
    }
    central = [from_native(str(row.id), row.generation_meta or {}) for row in reports]
    draft = finalize(raw, central, c.CONTENT_LANGUAGE)
    draft["native_synthesis"]["sources"] = [
        {
            "report_id": str(row.id),
            "session_id": str(row.session_id),
            "source_digest": (row.generation_meta or {})["source_digest"],
        }
        for row in reports
    ]
    if guidance:
        draft["native_synthesis"]["teacherGuidance"] = guidance
    db.add(
        SummaryAttempt(
            topic_id=topic.id,
            status="ready",
            result_json=draft,
            created_at=created,
            updated_at=created,
        )
    )
    shown = previous.body if previous else {}
    body = {
        **draft,
        "status": "draft",
        "published": shown.get("published"),
        "published_version": shown.get("published_version"),
        "ever_published": False,
    }
    if publish:
        body |= {
            "status": "published",
            "published": public_summary({**draft, **summary_sections(draft)}),
            "published_version": version,
            "ever_published": True,
        }
        if previous:
            previous.body = {**previous.body, "status": "withdrawn"}
    row = ClassSummaryVersion(topic_id=topic.id, version=version, body=body)
    db.add(row)
    await db.flush()
    return row


async def _draft_summary(
    db: AsyncSession, users: dict[str, User], topic: Topic, now: datetime
) -> None:
    """One draft, regrouped the way the teacher asked for."""
    accounts = (c.STUDENT_1, c.STUDENT_2, c.STUDENT_3)
    reports = []
    for index, (account, argument) in enumerate(
        zip(accounts, c.ATTENDANCE_ARGUMENTS, strict=True)
    ):
        session, messages = await _dialogue(
            db,
            session_id=c.demo_id(111 + index),
            user=users[account.account_id],
            topic=topic,
            exchanges=exchanges_of(argument, 4),
            progress=progress_of(argument, 4),
            started=now - timedelta(days=6, hours=index),
            ending_reason="goal_reached",
        )
        reports.append(
            await _report(
                db,
                report_id=c.demo_id(211 + index),
                session=session,
                topic=topic,
                messages=messages,
                argument=argument,
                turns=4,
            )
        )
    arguments = c.ATTENDANCE_ARGUMENTS
    await _summary_version(
        db,
        topic=topic,
        version=1,
        reports=reports,
        overview=c.ATTENDANCE_OVERVIEW,
        viewpoint=c.ATTENDANCE_VIEWPOINT,
        groups=[
            _group("反對蒐集", "臉部資料外洩後無法復原。", [1], arguments),
            _group(
                "有條件贊成",
                "一人看重同意，一人看重必要性。",
                [2, 3],
                arguments,
                differences=["一人認為拒絕不能有代價，一人認為大考才需要用。"],
            ),
        ],
        created=now - timedelta(days=4),
        guidance=c.SUMMARY_GUIDANCE,
    )


async def _published_summary(
    db: AsyncSession, users: dict[str, User], topic: Topic, now: datetime
) -> None:
    """Two published versions and a draft, over every way a dialogue can end."""
    plans = (
        (c.SESSION_COMPLETED, c.STUDENT_1, c.ESSAY_TEACHER_DECIDES, 4, "goal_reached"),
        (
            c.SESSION_ENGLISH_REPORT,
            c.ENGLISH_STUDENT,
            c.ESSAY_TEACHER_DECIDES,
            4,
            "student_requested_stop",
        ),
        (c.SESSION_TURN_LIMIT, c.STUDENT_3, c.ESSAY_RIGHT_TO_EXPLAIN, 2, "turn_limit"),
        (c.SESSION_AI_DECIDES, c.STUDENT_4, c.ESSAY_AI_DECIDES, 4, "goal_reached"),
        (c.SESSION_NO_ANSWER, c.STUDENT_5, None, 0, "teacher_ended_stage2"),
    )
    reports = []
    for index, (session_id, account, argument, turns, reason) in enumerate(plans):
        translated = account is c.ENGLISH_STUDENT
        exchanges = [] if argument is None else exchanges_of(argument, turns)
        if reason == "turn_limit" and argument is not None:
            # Off-topic turns use up the cap without adding evidence.
            wandering = ("我不太確定。", "沒關係，再想一下剛才的問題。")
            exchanges += [wandering] * ((topic.max_turns or 0) - turns)
        session, messages = await _dialogue(
            db,
            session_id=session_id,
            user=users[account.account_id],
            topic=topic,
            exchanges=exchanges,
            progress=None if argument is None else progress_of(argument, turns),
            started=now - timedelta(days=9, hours=index),
            ending_reason=reason,
            translated=translated,
        )
        reports.append(
            await _report(
                db,
                report_id=c.demo_id(221 + index),
                session=session,
                topic=topic,
                messages=messages,
                argument=argument,
                turns=turns,
                translated=translated,
            )
        )
    arguments = [
        plan[2] or c.ESSAY_TEACHER_DECIDES for plan in plans
    ]  # The unanswered dialogue is never grouped.
    teacher = _group("老師負責解釋", "AI 先看，老師決定並說明理由。", [1, 2], arguments)
    appeal = _group("學生要能申訴", "重點是有機會討論分數。", [3], arguments)
    criteria = _group(
        "公開標準的 AI", "標準公開並定期檢查，就能讓 AI 評分。", [4], arguments
    )
    previous = None
    for version, overview, viewpoint, groups, publish in (
        (1, c.ESSAY_OVERVIEW_1, c.ESSAY_VIEWPOINT_1, [teacher, criteria], True),
        (2, c.ESSAY_OVERVIEW_2, c.ESSAY_VIEWPOINT, [teacher, appeal, criteria], True),
        (3, c.ESSAY_OVERVIEW_3, c.ESSAY_VIEWPOINT, [teacher, appeal, criteria], False),
    ):
        previous = await _summary_version(
            db,
            topic=topic,
            version=version,
            reports=reports,
            overview=overview,
            viewpoint=viewpoint,
            groups=groups,
            created=now - timedelta(days=9 - version),
            publish=publish,
            previous=previous,
        )


# --- AI 用量 ---

_TASKS = (
    ("dialogue", "dialogue_status"),
    ("dialogue", "dialogue_planning"),
    ("report", "personal_report"),
    ("dialogue", "dialogue_validity"),
    ("setup", "inquiry_design"),
    ("summary", "class_summary"),
)
_FAILURES = (
    ("http_429", 429),
    ("http_402", 402),
    ("timeout", None),
    ("output_truncated", 200),
    ("schema_validation", 200),
)


def _event_id(index: int) -> UUID:
    return c.demo_id(5000 + index)


async def _ai_events(db: AsyncSession, users: dict[str, User], now: datetime) -> None:
    """Calls over the last two weeks; one is older than the payload retention."""
    owners = (
        (users[c.TEACHER.account_id], c.COURSE_ID, c.OPEN_TOPIC_ID, "server"),
        (users[c.KEY_TEACHER.account_id], c.KEY_COURSE_ID, c.KEY_TOPIC_ID, "teacher"),
    )
    events = []
    for index in range(EVENT_COUNT):
        teacher, course_id, topic_id, source = owners[index % 2]
        stage, task = _TASKS[(index // 2) % len(_TASKS)]
        expired = _event_id(index) == c.EVENT_EXPIRED
        started = now - (
            timedelta(days=45) if expired else timedelta(minutes=5, hours=7 * index)
        )
        failed = index % 8 == 6
        reason, http_status = (
            _FAILURES[index // 8 % len(_FAILURES)] if failed else (None, 200)
        )
        used = http_status == 200
        tokens_in, tokens_out = 1200 + 37 * index, 220 + 11 * index
        latency = 60000 if reason == "timeout" else 1400 + 90 * index
        events.append(
            AiUsageEvent(
                id=_event_id(index),
                teacher_id=teacher.id,
                stage=stage,
                task=task,
                model_id=c.MODEL_ID,
                credential_source=source,
                started_at=started,
                finished_at=started + timedelta(milliseconds=latency),
                http_status=http_status,
                input_tokens=tokens_in if used else None,
                output_tokens=tokens_out if used else None,
                total_tokens=tokens_in + tokens_out if used else None,
                cost_usd=_cost(tokens_in, tokens_out) if used else None,
                status="failed" if failed else "success",
                error_reason=reason,
                course_id=course_id,
                topic_id=topic_id,
                latency_ms=latency,
                finish_reason="stop" if used else None,
            )
        )
    db.add_all(events)
    await db.flush()
    db.add_all([_payload(event) for event in events if event.id != c.EVENT_EXPIRED])


def _cost(tokens_in: int, tokens_out: int) -> Decimal:
    """GPT-6 Luna in the catalog: 0.1 / 0.5 USD per million tokens."""
    return (Decimal(tokens_in) + 5 * Decimal(tokens_out)) / Decimal(10_000_000)


def _payload(event: AiUsageEvent) -> AiUsagePayload:
    answered = event.total_tokens is not None
    response = {
        "model": event.model_id,
        "choices": [{"message": {"role": "assistant", "content": "（示範回應）"}}],
        "usage": {
            "total_tokens": event.total_tokens,
            "cost": float(event.cost_usd or 0),
        },
    }
    return AiUsagePayload(
        event_id=event.id,
        topic_id=event.topic_id,
        request_json={
            "model": event.model_id,
            "messages": [{"role": "user", "content": f"（示範內容）{event.task}"}],
        },
        response_text=json.dumps(response, ensure_ascii=False) if answered else None,
        created_at=event.started_at,
    )
