from fastapi import APIRouter, Depends

from app.api.deps import require_non_admin
from app.api.v1.routes import (
    admin_console,
    auth,
    courses,
    health,
    incident_analyses,
    inquiry,
    reports,
    student_sessions,
    summaries,
    topics,
    users,
)

# Student / teacher features: closed to config-elevated admins.
_NON_ADMIN = [Depends(require_non_admin)]

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(admin_console.router)
api_router.include_router(courses.router, dependencies=_NON_ADMIN)
api_router.include_router(student_sessions.router, dependencies=_NON_ADMIN)
api_router.include_router(topics.router, dependencies=_NON_ADMIN)
api_router.include_router(inquiry.router, dependencies=_NON_ADMIN)
api_router.include_router(reports.router, dependencies=_NON_ADMIN)
api_router.include_router(summaries.router, dependencies=_NON_ADMIN)
api_router.include_router(incident_analyses.router)
