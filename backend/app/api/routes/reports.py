"""Forensic report listing, JSON detail and PDF export."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from app.api.deps import client_meta, get_current_user
from app.core.timeutil import iso
from app.database.session import get_db
from app.models.entities import Report, User
from app.services.audit import write_audit
from app.services.report_service import load_report_snapshot

router = APIRouter(prefix="/reports", tags=["reports"])


def _parse_report_pk(value: str) -> int:
    raw = (value or "").strip().upper()
    if raw.startswith("RPT-"):
        raw = raw[4:]
    try:
        pk = int(raw)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found") from exc
    if pk <= 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")
    return pk


def _owned_report(db: DBSession, user: User, report_id: str) -> Report:
    report = db.get(Report, _parse_report_pk(report_id))
    if report is None or report.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")
    return report


def _summary(report: Report) -> dict:
    return {
        "id": report.id,
        "report_id": report.report_id,
        "kind": report.kind,
        "title": report.title,
        "created_at": iso(report.created_at),
        "updated_at": iso(report.updated_at),
        "analysis_job_id": report.analysis_job.job_id if report.analysis_job else None,
        "verification_session_id": report.verification_session.session_id if report.verification_session else None,
    }


@router.get("")
def list_reports(
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: DBSession = Depends(get_db),
):
    rows = db.execute(
        select(Report).where(Report.owner_id == user.id).order_by(Report.id.desc()).limit(limit).offset(offset)
    ).scalars().all()
    return {"items": [_summary(r) for r in rows], "count": len(rows)}


@router.get("/{report_id}")
def get_report(report_id: str, request: Request, user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    report = _owned_report(db, user, report_id)
    snapshot = load_report_snapshot(db, report, persist=True)
    ip, ua = client_meta(request)
    write_audit(db, "report.viewed", "report", report.report_id, user.id, {"kind": report.kind}, ip, ua)
    db.commit()
    return snapshot


@router.get("/{report_id}/pdf")
def export_report_pdf(report_id: str, request: Request, user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    # Imported here so the API process does not load ReportLab/Pillow at startup.
    from app.services.report_pdf import render_report_pdf

    report = _owned_report(db, user, report_id)
    snapshot = load_report_snapshot(db, report, persist=True)
    pdf = render_report_pdf(snapshot)
    ip, ua = client_meta(request)
    write_audit(db, "report.exported_pdf", "report", report.report_id, user.id, {"kind": report.kind}, ip, ua)
    db.commit()
    filename = f"{report.report_id}_{report.kind.lower()}_forensic_report.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename=\"{filename}\"; filename*=UTF-8''{quote(filename)}",
            "Cache-Control": "private, no-store",
        },
    )
