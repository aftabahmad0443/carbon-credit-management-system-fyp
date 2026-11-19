"""Context-aware chatbot. Answers strictly from the caller's own stored data
(emission records, risk scores, credit ledger) - no external API access, as
the proposal requires. Intent matching is keyword based for predictable output.
"""
from __future__ import annotations

BAND_HELP = {
    "Excellent": "Score 0-30: bonus credits and an Excellence Certificate NFT are awarded.",
    "Alert": "Score 31-50: you get personalized improvement challenges.",
    "Dangerous": "Score 51-70: a penalty grace period starts; improve your score to cancel the penalty.",
    "Critical": "Score 71-100: credits are burned immediately as a penalty.",
}


def _latest(records, kind):
    for r in records:  # records sorted newest first
        if r["kind"] == kind:
            return r["result"]
    return None


def answer(question: str, records: list[dict], balance: float, wallet: str | None, grace: list[dict], challenges: list[dict]) -> str:
    q = question.lower()
    risk, pred, fraud = _latest(records, "risk"), _latest(records, "prediction"), _latest(records, "fraud")

    if any(k in q for k in ("risk", "score", "band")):
        if not risk:
            return "You have no risk score yet. Run the Emission Risk Score on the Emissions & AI page."
        return f"Your latest risk score is {risk['risk_score']:.1f}/100 ({risk['band']}). {BAND_HELP[risk['band']]}"
    if any(k in q for k in ("emission", "predict", "co2", "carbon footprint")):
        if not pred:
            return "No emission prediction found yet. Submit your operational data on the Emissions & AI page."
        return f"Your latest predicted emissions are {pred['predicted_emissions']:.2f} (model: {pred['model_used']})."
    if any(k in q for k in ("fraud", "anomal", "suspicious")):
        if not fraud:
            return "No fraud check has been run yet."
        state = "flagged as an anomaly" if fraud["is_anomaly"] else "normal"
        return f"Your latest fraud check was {state} (difference {fraud['emission_difference_percentage']:.1f}% between reported and predicted emissions)."
    if any(k in q for k in ("credit", "balance", "wallet", "token")):
        w = wallet or "no wallet linked yet"
        return f"Your carbon credit balance is {balance:.2f} CCR. Wallet: {w}."
    if any(k in q for k in ("grace", "penalty")):
        active = [g for g in grace if g["status"] == "active"]
        if active:
            return f"You have an active grace period ending {str(active[0]['deadline'])[:10]} with a possible penalty of {active[0]['penalty']} credits. Improve your risk score before then to cancel it."
        return "You have no active grace period."
    if any(k in q for k in ("challenge", "improve", "reduce", "recommend", "how can i")):
        open_c = [c for c in challenges if c["status"] == "open"]
        if open_c:
            return "Open challenges: " + "; ".join(f"{c['title']} - {c['description']}" for c in open_c[:3])
        return "No open challenges. Generally: raise renewable energy share, cut fuel use and reduce idle machine hours."
    if any(k in q for k in ("nft", "certificate")):
        return "Organizations with an Excellent risk band (score 0-30) receive an Excellence Certificate NFT on the blockchain."
    if any(k in q for k in ("report", "pdf")):
        return "Open the Reports page to download a monthly or yearly PDF report."
    return ("I can answer about your risk score, predicted emissions, fraud checks, credit balance, grace period, "
            "challenges, certificates and reports. Try: 'What is my risk score?'")
