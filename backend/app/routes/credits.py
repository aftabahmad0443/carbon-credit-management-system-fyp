"""Carbon credits: wallet, ledger, risk-outcome execution, challenges, marketplace."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.errors import ApiError
from app.core.responses import ok
from app.dependencies import CurrentUser, get_current_user
from app.services import blockchain_service as chain
from app.services import credit_service as cs
from app.services.supabase_client import get_admin_client

router = APIRouter(prefix="/credits", tags=["Credits & Blockchain"])


class WalletIn(BaseModel):
    address: str = Field(pattern=r"^0x[a-fA-F0-9]{40}$")


class OutcomeIn(BaseModel):
    band: str = Field(pattern="^(Excellent|Alert|Dangerous|Critical)$")
    risk_score: float = Field(ge=0, le=100)


class GraceIn(BaseModel):
    improved: bool


class ListingIn(BaseModel):
    amount: float = Field(gt=0)
    price_per_credit: float = Field(ge=0)


@router.get("/summary")
def summary(u: CurrentUser = Depends(get_current_user)) -> dict:
    sb = u.supabase
    txs = cs.ledger(sb, u.id)
    wallet = cs.get_wallet(sb, u.id)
    # On-chain balance is the source of truth when a wallet is linked.
    on_chain = None
    if wallet and chain.is_configured():
        try:
            on_chain = chain.balance_of(wallet)
        except Exception:  # noqa: BLE001 - chain issues must not break the page
            on_chain = None
    return ok({
        "wallet": wallet,
        "balance": cs.balance(sb, u.id),
        "on_chain_balance": on_chain,
        "blockchain": {
            "configured": chain.is_configured(),
            "network": chain.network_name(),
            "contracts": chain.contract_addresses(),
        },
        "transactions": txs,
        "certificates": [t for t in txs if t["tx_type"] == "certificate"],
        "grace_periods": sb.table("grace_periods").select("*").eq("user_id", u.id).order("created_at", desc=True).execute().data,
        "challenges": sb.table("challenges").select("*").eq("user_id", u.id).order("created_at", desc=True).execute().data,
    })


@router.post("/wallet")
def link_wallet(data: WalletIn, u: CurrentUser = Depends(get_current_user)) -> dict:
    cs.set_wallet(u.supabase, u.id, data.address)
    return ok({"wallet": data.address}, "Wallet linked")


@router.post("/apply-outcome")
def apply_outcome(data: OutcomeIn, u: CurrentUser = Depends(get_current_user)) -> dict:
    """Execute the reward/challenge/grace/penalty action for a risk band.

    The band is cross-checked against the caller's latest *stored* risk result:
    a client cannot assert a band (e.g. Excellent) it never earned.
    """
    latest_band = cs.latest_risk_band(u.supabase, u.id)
    try:
        result = cs.apply_risk_outcome(
            u.supabase, u.id, data.band, data.risk_score, expected_band=latest_band
        )
    except ValueError as exc:
        raise ApiError(409, "band_mismatch", str(exc)) from exc
    return ok(result)


@router.post("/resolve-grace")
def resolve_grace(data: GraceIn, u: CurrentUser = Depends(get_current_user)) -> dict:
    return ok(cs.resolve_grace(u.supabase, u.id, data.improved))


@router.post("/challenges/{challenge_id}/complete")
def complete_challenge(challenge_id: str, u: CurrentUser = Depends(get_current_user)) -> dict:
    response = (
        u.supabase.table("challenges")
        .update({"status": "done"})
        .eq("id", challenge_id)
        .eq("user_id", u.id)
        .execute()
    )
    # The update is scoped to this user. When it matched nothing, the challenge
    # does not exist for this caller: report 404 instead of a false success.
    if not response.data:
        raise ApiError(404, "challenge_not_found", "No open challenge of yours with that id")
    return ok(response.data[0], "Challenge completed")


# ---- Marketplace (buy / sell credits) -------------------------------------
@router.get("/market")
def market(u: CurrentUser = Depends(get_current_user)) -> dict:
    r = u.supabase.table("marketplace_listings").select("*").eq("status", "open").order("created_at", desc=True).execute()
    return ok(r.data)


@router.post("/market")
def create_listing(data: ListingIn, u: CurrentUser = Depends(get_current_user)) -> dict:
    if data.amount > cs.balance(u.supabase, u.id):
        raise ApiError(400, "insufficient_credits", "You cannot list more credits than you own")

    # Record the listing on-chain when the user has a linked wallet. The tx hash
    # is stored with the row so the UI can show real confirmation state.
    txh, network, contract = cs.list_on_chain(u.supabase, u.id, data.amount, data.price_per_credit)
    row = {
        "seller_id": u.id, "amount": data.amount, "price_per_credit": data.price_per_credit,
        "tx_hash": txh, "network": network, "contract_address": contract,
    }
    r = u.supabase.table("marketplace_listings").insert(row).execute()
    return ok(r.data[0], "Listing created")


@router.post("/market/{listing_id}/cancel")
def cancel_listing(listing_id: str, u: CurrentUser = Depends(get_current_user)) -> dict:
    r = (
        u.supabase.table("marketplace_listings")
        .update({"status": "cancelled"})
        .eq("id", listing_id)
        .eq("seller_id", u.id)
        .eq("status", "open")
        .execute()
    )
    if not r.data:
        raise ApiError(404, "listing_not_found", "No open listing of yours with that id")
    return ok(r.data[0], "Listing cancelled")


@router.post("/market/{listing_id}/buy")
def buy(listing_id: str, u: CurrentUser = Depends(get_current_user)) -> dict:
    admin = get_admin_client()  # needs to write the seller's ledger row
    r = admin.table("marketplace_listings").select("*").eq("id", listing_id).eq("status", "open").limit(1).execute()
    if not r.data:
        raise ApiError(404, "listing_not_found", "Listing not available")
    lst = r.data[0]
    if lst["seller_id"] == u.id:
        raise ApiError(400, "own_listing", "You cannot buy your own listing")
    if lst["amount"] > cs.balance(admin, lst["seller_id"]):
        raise ApiError(409, "seller_insufficient", "Seller no longer holds enough credits")

    # Atomic claim: the status filter makes the UPDATE a compare-and-swap, so a
    # concurrent buyer gets no row back and cannot double-spend the listing.
    claimed = (
        admin.table("marketplace_listings")
        .update({"status": "sold"})
        .eq("id", listing_id)
        .eq("status", "open")
        .execute()
    )
    if not claimed.data:
        raise ApiError(409, "listing_taken", "Another buyer already purchased this listing")

    txh, network = cs.buy_on_chain(admin, lst["seller_id"], u.id, lst["amount"], lst.get("price_per_credit", 0))
    note = f"Marketplace trade @ {lst['price_per_credit']} per credit"
    admin.table("credit_transactions").insert([
        {"user_id": u.id, "tx_type": "purchase", "amount": lst["amount"], "note": note,
         "tx_hash": txh, "network": network},
        {"user_id": lst["seller_id"], "tx_type": "sale", "amount": lst["amount"], "note": note,
         "tx_hash": txh, "network": network},
    ]).execute()
    return ok({"bought": lst["amount"], "tx_hash": txh, "network": network}, "Purchase complete")


# ---- Transfer / retire (prototype credit lifecycle) ------------------------
class TransferIn(BaseModel):
    to_user_id: str = Field(min_length=1)
    amount: float = Field(gt=0)


class RetireIn(BaseModel):
    amount: float = Field(gt=0)
    reason: str = Field(default="", max_length=200)


@router.post("/transfer")
def transfer(data: TransferIn, u: CurrentUser = Depends(get_current_user)) -> dict:
    """Move credits to another user's wallet/ledger (prototype transfer)."""
    admin = get_admin_client()
    if data.to_user_id == u.id:
        raise ApiError(400, "self_transfer", "You cannot transfer credits to yourself")
    if data.amount > cs.balance(admin, u.id):
        raise ApiError(400, "insufficient_credits", "You do not own enough credits")
    note = "Credit transfer"
    admin.table("credit_transactions").insert([
        {"user_id": u.id, "tx_type": "sale", "amount": data.amount, "note": note},
        {"user_id": data.to_user_id, "tx_type": "purchase", "amount": data.amount, "note": note},
    ]).execute()
    return ok({"transferred": data.amount, "to": data.to_user_id}, "Transfer complete")


@router.post("/retire")
def retire(data: RetireIn, u: CurrentUser = Depends(get_current_user)) -> dict:
    """Retire (offset) credits: removed from circulation with a permanent record."""
    if data.amount > cs.balance(u.supabase, u.id):
        raise ApiError(400, "insufficient_credits", "You do not own enough credits to retire")
    txh, note = cs.retire_credits(u.supabase, u.id, data.amount, data.reason)
    return ok({"retired": data.amount, "tx_hash": txh, "note": note}, "Credits retired")


@router.post("/issue")
def issue(u: CurrentUser = Depends(get_current_user)) -> dict:
    """Controlled prototype credit issuance (eligibility-gated, on-chain mint)."""
    try:
        return ok(cs.issue_credits(u.supabase, u.id), "Credits issued")
    except ValueError as exc:
        raise ApiError(409, "not_eligible", str(exc)) from exc


@router.get("/eligibility")
def eligibility(u: CurrentUser = Depends(get_current_user)) -> dict:
    """Prototype eligibility state derived from the latest risk assessment."""
    return ok(cs.eligibility(u.supabase, u.id))


@router.get("/recommendations")
def recommendations(u: CurrentUser = Depends(get_current_user)) -> dict:
    """Personalised carbon-reduction recommendations from the latest AI results."""
    return ok(cs.recommendations(u.supabase, u.id))
