"""AI incident analysis of a failed request's trace, for the admin console."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status

from app.api.deps import SuperAdminUser
from app.schemas.incident_analysis import Incident, StartIncident
from app.services import incident_runner

router = APIRouter(prefix="/admin/incident-analyses", tags=["admin-console"])


@router.post(
    "",
    response_model=Incident,
    status_code=status.HTTP_202_ACCEPTED,
    responses={200: {"description": "This trace's analysis is already running"}},
)
async def start_analysis(
    payload: StartIncident, response: Response, _admin: SuperAdminUser
) -> Incident:
    """Start analyzing a trace, or return the analysis already running for it.

    The analysis runs in this backend process and is kept one hour after it
    ends; the admin console keeps finished reports in the browser.
    """
    incident, created = incident_runner.start(payload.trace_id)
    if not created:
        response.status_code = status.HTTP_200_OK
    return incident


@router.get(
    "/{incident_id}",
    response_model=Incident,
    responses={404: {"description": "Unknown, or ended over an hour ago"}},
)
async def read_analysis(incident_id: UUID, _admin: SuperAdminUser) -> Incident:
    """One analysis: its status while it runs, then its evidence and report."""
    incident = incident_runner.get(incident_id)
    if incident is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Analysis not found")
    return incident
