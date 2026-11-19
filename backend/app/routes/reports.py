from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from app.core.errors import ApiError
from app.dependencies import CurrentUser, get_current_user
from app.services import credit_service as cs
from app.services.report_service import build_report

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.get("/{period}")
def report(period: str, u: CurrentUser = Depends(get_current_user)) -> Response:
    if period not in ("monthly", "yearly"):
        raise ApiError(400, "invalid_period", "period must be 'monthly' or 'yearly'")
    recs = u.supabase.table("emission_records").select("*").eq("user_id", u.id).order("created_at").execute().data or []
    pdf = build_report(period, u.full_name or u.email, recs, cs.ledger(u.supabase, u.id))
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="carbon_{period}_report.pdf"'})
