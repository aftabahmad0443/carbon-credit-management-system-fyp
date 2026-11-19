from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.responses import ok
from app.dependencies import CurrentUser, get_current_user
from app.services import chatbot_service, credit_service as cs

router = APIRouter(prefix="/chatbot", tags=["Chatbot"])


class Ask(BaseModel):
    message: str = Field(min_length=1, max_length=500)


@router.post("/ask")
def ask(data: Ask, u: CurrentUser = Depends(get_current_user)) -> dict:
    sb = u.supabase
    recs = sb.table("emission_records").select("*").eq("user_id", u.id).order("created_at", desc=True).limit(50).execute().data or []
    grace = sb.table("grace_periods").select("*").eq("user_id", u.id).execute().data or []
    chal = sb.table("challenges").select("*").eq("user_id", u.id).execute().data or []
    reply = chatbot_service.answer(data.message, recs, cs.balance(sb, u.id), cs.get_wallet(sb, u.id), grace, chal)
    return ok({"reply": reply})
