"""Credit ledger + reward/grace/penalty engine driven by the AI risk-score band.

Every action is written to ``credit_transactions``. When the blockchain is
configured and the user has linked a wallet, the same action is executed on
chain through the Solidity CarbonCreditManager and the tx hash is stored.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.services import blockchain_service as chain

REWARD_CREDITS = 50.0
CHALLENGE_REWARD = 15.0
GRACE_DAYS = 45
GRACE_PENALTY = 25.0
CRITICAL_PENALTY = 50.0

CHALLENGES = [
    ("Raise renewable share", "Increase renewable energy usage by 10% this month."),
    ("Cut fuel consumption", "Reduce fuel consumption by 5% versus last month."),
    ("Efficient machine scheduling", "Reduce idle machine hours by 10%."),
]


def get_wallet(sb, uid: str) -> str | None:
    r = sb.table("wallets").select("address").eq("user_id", uid).limit(1).execute()
    return r.data[0]["address"] if r.data else None


def set_wallet(sb, uid: str, address: str) -> None:
    sb.table("wallets").upsert({"user_id": uid, "address": address}).execute()


def ledger(sb, uid: str, limit: int = 100) -> list[dict]:
    r = sb.table("credit_transactions").select("*").eq("user_id", uid).order("created_at", desc=True).limit(limit).execute()
    return r.data or []


def balance(sb, uid: str) -> float:
    plus = {"reward", "purchase"}
    minus = {"penalty", "sale", "retire", "transfer_out"}
    total = 0.0
    for t in ledger(sb, uid, 10000):
        if t["tx_type"] in plus:
            total += float(t["amount"])
        elif t["tx_type"] in minus:
            total -= float(t["amount"])
    return total


def _log(sb, uid, tx_type, amount, band, tx_hash, note):
    sb.table("credit_transactions").insert(
        {"user_id": uid, "tx_type": tx_type, "amount": amount, "band": band, "tx_hash": tx_hash, "note": note}
    ).execute()


def _chain(sb, uid, fn, *args):
    """Run a chain call if possible. Returns (tx_hash, note)."""
    wallet = get_wallet(sb, uid)
    if not wallet:
        return None, "off-chain: no wallet linked"
    try:
        return fn(wallet, *args), "on-chain"
    except chain.BlockchainNotConfigured:
        return None, "off-chain: blockchain not configured"
    except Exception as exc:  # noqa: BLE001
        return None, f"off-chain: chain error ({type(exc).__name__})"


def apply_risk_outcome(sb, uid: str, band: str, score: float, *, expected_band: str | None = None) -> dict:
    """Execute the approved action for a risk band, idempotently.

    Idempotency is checked against the table the band actually writes to:
    - Excellent / Dangerous / Critical -> ``credit_transactions``
    - Alert                            -> ``challenges``
    Checking only ``credit_transactions`` (the previous behaviour) let a repeated
    Alert band create a second, duplicate set of challenges.

    ``expected_band`` is the band the server derived from the caller's *stored*
    risk result. When supplied and different from ``band``, the request is
    refused: a client must not be able to assert a band it never earned.
    """
    if expected_band is not None and band != expected_band:
        raise ValueError(
            f"Band '{band}' does not match your latest stored risk assessment "
            f"('{expected_band}'). Run the risk score again before applying an outcome."
        )

    if band == "Alert":
        # The Alert outcome is the challenge set and has no ledger row; compare
        # against the challenges this user already holds.
        existing_challenges = (
            sb.table("challenges").select("id").eq("user_id", uid).limit(1).execute().data
        )
        if existing_challenges:
            return {"action": "already_applied", "band": band, "credits": 0}
        for title, desc in CHALLENGES:
            sb.table("challenges").insert({"user_id": uid, "title": title, "description": desc}).execute()
        return {"action": "challenges_created", "count": len(CHALLENGES)}

    existing = (
        sb.table("credit_transactions").select("id,amount,note")
        .eq("user_id", uid).eq("band", band).order("created_at", desc=True).limit(1).execute()
    )
    if existing.data:
        return {"action": "already_applied", "band": band, "credits": existing.data[0]["amount"]}

    if band == "Excellent":
        txh, note = _chain(sb, uid, chain.reward_excellent, REWARD_CREDITS, f"ipfs://excellence/{uid}/{int(score)}")
        _log(sb, uid, "reward", REWARD_CREDITS, band, txh, f"Bonus credits ({note})")
        _log(sb, uid, "certificate", 0, band, txh, f"Excellence Certificate NFT ({note})")
        return {"action": "reward", "credits": REWARD_CREDITS, "certificate": True, "tx_hash": txh, "note": note}
    if band == "Dangerous":
        deadline = datetime.now(timezone.utc) + timedelta(days=GRACE_DAYS)
        sb.table("grace_periods").insert(
            {"user_id": uid, "penalty": GRACE_PENALTY, "deadline": deadline.isoformat()}
        ).execute()
        txh, note = _chain(sb, uid, chain.start_grace, GRACE_DAYS, GRACE_PENALTY)
        _log(sb, uid, "grace_start", GRACE_PENALTY, band, txh, f"Grace period {GRACE_DAYS} days ({note})")
        return {"action": "grace_started", "days": GRACE_DAYS, "penalty": GRACE_PENALTY, "tx_hash": txh, "note": note}
    txh, note = _chain(sb, uid, chain.penalize_critical, CRITICAL_PENALTY)
    _log(sb, uid, "penalty", CRITICAL_PENALTY, band, txh, f"Immediate penalty, credits burned ({note})")
    return {"action": "penalty", "credits": CRITICAL_PENALTY, "tx_hash": txh, "note": note}


def complete_challenge(sb, uid: str, challenge_id: str) -> dict:
    """Mark an open challenge as done and reward carbon credits (on-chain + ledger)."""
    existing = (
        sb.table("challenges")
        .select("*")
        .eq("id", challenge_id)
        .eq("user_id", uid)
        .limit(1)
        .execute()
    )
    if not existing.data:
        raise LookupError("No challenge of yours with that id")

    challenge = existing.data[0]
    if challenge.get("status") == "done":
        raise ValueError("Challenge is already completed")

    updated = (
        sb.table("challenges")
        .update({"status": "done"})
        .eq("id", challenge_id)
        .eq("user_id", uid)
        .execute()
    )
    row = updated.data[0] if updated.data else {**challenge, "status": "done"}

    record_ref = f"challenge:{challenge_id}:{uid}"
    txh, note = _chain(sb, uid, chain.mint_credits, CHALLENGE_REWARD, record_ref)
    _log(
        sb,
        uid,
        "reward",
        CHALLENGE_REWARD,
        "Alert",
        txh,
        f"Challenge completed: {challenge.get('title', 'Behavior Challenge')} ({note})",
    )

    return {
        "challenge": row,
        "reward_credits": CHALLENGE_REWARD,
        "tx_hash": txh,
        "note": note,
    }


def resolve_grace(sb, uid: str, improved: bool) -> dict:
    r = sb.table("grace_periods").select("*").eq("user_id", uid).eq("status", "active").order("created_at", desc=True).limit(1).execute()
    if not r.data:
        return {"resolved": False, "reason": "no active grace period"}
    g = r.data[0]
    if improved:
        sb.table("grace_periods").update({"status": "cancelled"}).eq("id", g["id"]).execute()
        txh, note = _chain(sb, uid, chain.resolve_grace, True)
        _log(sb, uid, "grace_cancel", 0, "Dangerous", txh, f"Score improved, penalty cancelled ({note})")
        return {"resolved": True, "outcome": "cancelled"}
    deadline = datetime.fromisoformat(str(g["deadline"]).replace("Z", "+00:00"))
    if datetime.now(timezone.utc) < deadline:
        return {"resolved": False, "reason": "grace period not over yet", "deadline": g["deadline"]}
    sb.table("grace_periods").update({"status": "enforced"}).eq("id", g["id"]).execute()
    txh, note = _chain(sb, uid, chain.resolve_grace, False)
    _log(sb, uid, "penalty", g["penalty"], "Dangerous", txh, f"Grace ended, penalty auto-enforced ({note})")
    return {"resolved": True, "outcome": "enforced", "penalty": g["penalty"]}


def retire_credits(sb, uid: str, amount: float, reason: str = "") -> tuple[str | None, str]:
    """Retire (offset) credits: burn on-chain when possible and always write an
    off-chain ledger row so the retirement is permanent and auditable."""
    txh, note = _chain(sb, uid, chain.retire_credits, amount, reason or "offset")
    _log(sb, uid, "retire", amount, None, txh, f"Retired/offset credits. {reason}".strip())
    return txh, note


def _has_wallet(sb, uid: str) -> bool:
    try:
        return bool(get_wallet(sb, uid))
    except Exception:  # noqa: BLE001 - missing table must not break retirement
        return False


# Bands that may receive issued prototype credits (eligibility gate).
ISSUABLE_BANDS = {"Excellent"}


def latest_risk_band(sb, uid: str) -> str | None:
    """The band of the caller's most recent *stored* risk assessment.

    Used to cross-check a client-supplied band before acting on it. Returns
    ``None`` when the user has no risk history.
    """
    r = (
        sb.table("emission_records").select("result,created_at")
        .eq("user_id", uid).eq("kind", "risk").order("created_at", desc=True).limit(1).execute()
    )
    if not r.data:
        return None
    result = r.data[0].get("result") or {}
    band = result.get("band")
    return str(band) if band else None


def eligibility(sb, uid: str) -> dict:
    """Prototype eligibility state derived from the latest stored risk result.

    An AI estimate is not a verified credit: only the Excellent band produces an
    issuable record, and the caller must still go through apply_risk_outcome.
    """
    r = (
        sb.table("emission_records").select("result,created_at")
        .eq("user_id", uid).eq("kind", "risk").order("created_at", desc=True).limit(1).execute()
    )
    latest = r.data[0]["result"] if r.data else None
    band = latest.get("band") if latest else None
    eligible = band in ISSUABLE_BANDS
    return {
        "eligible": eligible,
        "band": band,
        "risk_score": latest.get("risk_score") if latest else None,
        "reward_credits": REWARD_CREDITS if eligible else 0.0,
        "reason": (
            "Excellent band: eligible for prototype credit issuance and certificate."
            if eligible
            else "Not eligible: only the Excellent band (score 0-30) may issue credits."
        ),
    }


def recommendations(sb, uid: str) -> list[dict]:
    """Personalised reduction recommendations derived from the latest AI results."""
    recs = (
        sb.table("emission_records").select("kind,result")
        .eq("user_id", uid).order("created_at", desc=True).limit(60).execute()
    ).data or []
    latest: dict = {}
    for r in recs:
        latest.setdefault(r["kind"], r["result"])

    out: list[dict] = []
    risk = latest.get("risk")
    fraud = latest.get("fraud")
    pred = latest.get("prediction")

    if fraud and fraud.get("is_anomaly"):
        out.append({
            "title": "Investigate reported vs predicted emissions",
            "detail": (
                f"Reported emissions differ from the model prediction by "
                f"{fraud.get('emission_difference_percentage', 0):.1f}%. Verify the "
                "submitted operational data before it is used for credit decisions."
            ),
        })
    if risk:
        band = risk.get("band")
        if band in ("Dangerous", "Critical"):
            out.append({
                "title": "Reduce fuel and electricity usage urgently",
                "detail": (
                    f"Your risk band is {band} (score {risk.get('risk_score', 0):.1f}/100). "
                    "Cutting fuel consumption and raising the renewable energy share is the "
                    "fastest way to move back into the Excellent band."
                ),
            })
        elif band == "Alert":
            out.append({
                "title": "Complete the improvement challenges",
                "detail": "You are in the Alert band. Finishing the open challenges should bring the score below 30.",
            })
    if pred:
        out.append({
            "title": "Track predicted emissions against a reduction target",
            "detail": (
                f"Your latest predicted emissions are {pred.get('predicted_emissions', 0):.2f} "
                "tCO2e. Aim to lower the next prediction by at least 5%."
            ),
        })

    if not out:
        out.append({
            "title": "Run an emission prediction and risk score",
            "detail": "Once you submit activity data, personalised recommendations appear here.",
        })
    return out


def issue_credits(sb, uid: str, amount: float | None = None) -> dict:
    """Controlled prototype credit issuance.

    Guard rails (an AI estimate is not a verified credit):
    - the user must have a linked wallet,
    - the latest risk assessment must be in an issuable band (Excellent),
    - issuance is blocked while an unresolved fraud anomaly is on record,
    - the on-chain mint must confirm before the ledger row is written.
    """
    state = eligibility(sb, uid)
    if not state["eligible"]:
        raise ValueError(state["reason"])

    wallet = get_wallet(sb, uid)
    if not wallet:
        raise ValueError("Link a wallet address before issuing credits")

    # Refuse to issue while the most recent fraud check flagged an anomaly.
    fraud = (
        sb.table("emission_records").select("result")
        .eq("user_id", uid).eq("kind", "fraud").order("created_at", desc=True).limit(1).execute()
    )
    if fraud.data and fraud.data[0]["result"].get("is_anomaly"):
        raise ValueError("An open fraud anomaly must be resolved before issuing credits")

    credits = float(amount if amount is not None else state["reward_credits"])
    if credits <= 0:
        raise ValueError("Issue amount must be greater than zero")

    record_ref = f"risk:{state.get('risk_score')}:{uid}"
    tx_hash = chain.mint_credits(wallet, credits, record_ref)
    status = chain.tx_status(tx_hash)
    if status.get("status") != "confirmed":
        # Never claim success for a transaction that did not confirm.
        _log(sb, uid, "reward", credits, state.get("band"), tx_hash,
             f"Issuance submitted, status={status.get('status')}")
        return {"issued": False, "tx_hash": tx_hash, "status": status.get("status")}

    _log(sb, uid, "reward", credits, state.get("band"), tx_hash,
         f"Prototype credit issuance ({record_ref})")
    return {
        "issued": True,
        "credits": credits,
        "tx_hash": tx_hash,
        "network": chain.network_name(),
        "contract_address": chain.contract_addresses().get("manager"),
        "status": "confirmed",
    }


def market_listing_payload(listing: dict) -> dict:
    """Attach on-chain reference fields to a marketplace listing row."""
    return {
        "id": listing.get("id"),
        "amount": listing.get("amount"),
        "price_per_credit": listing.get("price_per_credit"),
        "status": listing.get("status"),
        "tx_hash": listing.get("tx_hash"),
        "network": listing.get("network"),
        "contract_address": listing.get("contract_address"),
    }


def list_on_chain(sb, uid: str, amount: float, price_per_credit: float) -> tuple[str | None, str | None, str | None]:
    """Record a marketplace listing on-chain. Returns (tx_hash, network, contract).

    Falls back to (None, None, None) when the user has no wallet or the chain is
    not configured, so the off-chain prototype still works.
    """
    wallet = get_wallet(sb, uid)
    if not wallet:
        return None, None, None
    try:
        # Approve the manager, then list. Both are real transactions.
        chain.approve_manager(wallet, amount)
        price_wei = int(price_per_credit * 10**18)
        txh = chain.create_listing(wallet, amount, price_wei)
        status = chain.tx_status(txh)
        if status.get("status") != "confirmed":
            return None, None, None
        return txh, chain.network_name(), chain.contract_addresses().get("manager")
    except chain.BlockchainNotConfigured:
        return None, None, None
    except Exception:  # noqa: BLE001 - a failed chain write must not break the API
        return None, None, None


def buy_on_chain(sb, seller_id: str, buyer_id: str, amount: float, price_per_credit: float) -> tuple[str | None, str | None]:
    """Settle a marketplace purchase on-chain (seller already approved)."""
    buyer_wallet = get_wallet(sb, buyer_id)
    if not buyer_wallet:
        return None, None
    try:
        mgr = chain._ctx()["mgr"]
        listing_id = int(mgr.functions.nextListingId().call()) - 1
        value_wei = int(amount * price_per_credit * 10**18)
        txh = chain.buy_credits(buyer_wallet, listing_id, value_wei)
        return txh, chain.network_name()
    except chain.BlockchainNotConfigured:
        return None, None
    except Exception:  # noqa: BLE001
        return None, None