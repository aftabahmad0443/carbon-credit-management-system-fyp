"""Context-aware NLP chatbot using local TF-IDF semantic intent retrieval.

Answers strictly from the caller's own stored database records (emission
predictions, fraud/double-counting checks, SHAP risk explanations, credit
ledger, grace periods, and behavior challenges) with zero external API access,
as specified in the project proposal.
"""
from __future__ import annotations

from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

BAND_HELP = {
    "Excellent": "Score 0-30: bonus credits (50 CCR) and an Excellence Certificate NFT are awarded.",
    "Alert": "Score 31-50: personalized improvement challenges are generated; completing each awards 15 CCR.",
    "Dangerous": "Score 51-70: a 45-day penalty grace period starts; improve your score to cancel the penalty.",
    "Critical": "Score 71-100: 50 CCR credits are burned immediately as a penalty.",
}

INTENT_EXAMPLES: dict[str, list[str]] = {
    "summary": [
        "give me an overview of my account",
        "summarize my carbon status and dashboard",
        "what is my current status overall",
        "full summary of emissions risk and credits",
    ],
    "shap_why": [
        "why is my risk score high or low",
        "what factors contributed to my risk score",
        "explain my risk score shap drivers",
        "reason behind my emission risk rating",
    ],
    "risk": [
        "what is my risk score and band",
        "check my emission risk rating",
        "am i in excellent alert dangerous or critical band",
    ],
    "emission": [
        "what are my predicted carbon emissions",
        "how much co2 am i emitting",
        "show my carbon footprint prediction",
    ],
    "fraud": [
        "was any fraud or anomaly detected",
        "did i have double counting in my emissions",
        "check suspicious activity or duplicate claims",
    ],
    "credits": [
        "how many carbon credits do i have",
        "what is my wallet balance and tokens",
        "check my ccr balance and linked wallet",
    ],
    "grace": [
        "do i have an active grace period or penalty",
        "when is my penalty deadline",
        "how do i avoid burning credits",
    ],
    "challenges": [
        "what challenges do i need to complete",
        "how can i improve my score and earn rewards",
        "give me recommendations to reduce emissions",
    ],
    "nft": [
        "how do i get an excellence certificate nft",
        "show my blockchain certificates",
    ],
    "report": [
        "how can i download my monthly or yearly pdf report",
        "generate analytical report",
    ],
}

_CORPUS_TEXTS: list[str] = []
_CORPUS_INTENTS: list[str] = []
for _intent, _phrases in INTENT_EXAMPLES.items():
    for _p in _phrases:
        _CORPUS_TEXTS.append(_p)
        _CORPUS_INTENTS.append(_intent)

_VECTORIZER = TfidfVectorizer(ngram_range=(1, 2), stop_words="english")
_MATRIX = _VECTORIZER.fit_transform(_CORPUS_TEXTS)


def _classify_intent(question: str) -> str:
    q = question.lower().strip()
    # Direct high-precision triggers first
    if any(k in q for k in ("why", "factor", "shap", "explain", "driver", "reason")):
        if any(k in q for k in ("risk", "score", "band", "high", "low")):
            return "shap_why"
    if any(k in q for k in ("summary", "overview", "status", "everything")):
        return "summary"

    vec = _VECTORIZER.transform([q])
    sims = cosine_similarity(vec, _MATRIX)[0]
    best_idx = int(sims.argmax())
    if sims[best_idx] >= 0.18:
        return _CORPUS_INTENTS[best_idx]

    # Keyword fallback
    if any(k in q for k in ("risk", "score", "band")):
        return "risk"
    if any(k in q for k in ("emission", "predict", "co2", "footprint")):
        return "emission"
    if any(k in q for k in ("fraud", "anomal", "double", "duplicate", "suspicious")):
        return "fraud"
    if any(k in q for k in ("credit", "balance", "wallet", "token")):
        return "credits"
    if any(k in q for k in ("grace", "penalty", "burn")):
        return "grace"
    if any(k in q for k in ("challenge", "improve", "reduce", "recommend", "reward")):
        return "challenges"
    if any(k in q for k in ("nft", "certificate")):
        return "nft"
    if any(k in q for k in ("report", "pdf")):
        return "report"
    return "unknown"


def _latest(records: list[dict[str, Any]], kind: str) -> dict[str, Any] | None:
    for r in records:
        if r.get("kind") == kind:
            return r.get("result")
    return None


def answer(
    question: str,
    records: list[dict],
    balance: float,
    wallet: str | None,
    grace: list[dict],
    challenges: list[dict],
) -> str:
    intent = _classify_intent(question)
    risk = _latest(records, "risk")
    pred = _latest(records, "prediction")
    fraud = _latest(records, "fraud")

    if intent == "summary":
        parts = [f"Credit Balance: {balance:.2f} CCR (Wallet: {wallet or 'not linked'})."]
        if pred:
            parts.append(f"Latest Predicted Emissions: {pred['predicted_emissions']:.2f} tCO2e.")
        if risk:
            parts.append(f"Risk Score: {risk['risk_score']:.1f}/100 ({risk['band']}).")
        if fraud:
            parts.append(f"Fraud/Anomaly Status: {fraud.get('detection_status', 'checked')}.")
        open_c = [c for c in challenges if c.get("status") == "open"]
        parts.append(f"Open Behavior Challenges: {len(open_c)}.")
        return " ".join(parts)

    if intent == "shap_why":
        if not risk:
            return "You have no risk score yet. Run the Emission Risk Score on the Emissions & AI page first."
        shap = risk.get("shap_explainability") or {}
        factors = shap.get("top_factors") or []
        if factors:
            top_str = ", ".join(
                f"{f['feature']} ({'+' if f['shap_value'] >= 0 else ''}{f['shap_value']})"
                for f in factors[:3]
            )
            return (
                f"Your risk score is {risk['risk_score']:.1f}/100 ({risk['band']}). "
                f"According to SHAP explainability, the top contributing factors are: {top_str}."
            )
        return f"Your risk score is {risk['risk_score']:.1f}/100 ({risk['band']}). {BAND_HELP.get(risk['band'], '')}"

    if intent == "risk":
        if not risk:
            return "You have no risk score yet. Run the Emission Risk Score on the Emissions & AI page."
        return f"Your latest risk score is {risk['risk_score']:.1f}/100 ({risk['band']}). {BAND_HELP.get(risk['band'], '')}"

    if intent == "emission":
        if not pred:
            return "No emission prediction found yet. Submit your operational data on the Emissions & AI page."
        return f"Your latest predicted emissions are {pred['predicted_emissions']:.2f} tCO2e (model: {pred['model_used']})."

    if intent == "fraud":
        if not fraud:
            return "No fraud or double-counting check has been run yet."
        if fraud.get("double_counting_detected"):
            return f"Alert: Double-counting was detected! {fraud.get('double_counting_reason', '')}"
        state = "flagged as an anomaly" if fraud.get("is_anomaly") else "normal"
        return (
            f"Your latest fraud check was {state} "
            f"(difference {fraud.get('emission_difference_percentage', 0):.1f}% between reported and predicted emissions; "
            f"no double-counting detected)."
        )

    if intent == "credits":
        w = wallet or "no wallet linked yet"
        return f"Your carbon credit balance is {balance:.2f} CCR. Linked wallet: {w}."

    if intent == "grace":
        active = [g for g in grace if g.get("status") == "active"]
        if active:
            return (
                f"You have an active grace period ending {str(active[0]['deadline'])[:10]} "
                f"with a possible penalty of {active[0]['penalty']} CCR. Improve your risk score before then to cancel it."
            )
        return "You have no active penalty grace period."

    if intent == "challenges":
        open_c = [c for c in challenges if c.get("status") == "open"]
        if open_c:
            items = "; ".join(f"{c['title']} - {c['description']}" for c in open_c[:3])
            return f"Open behavior challenges (each awards 15 CCR on completion): {items}"
        return "No open challenges right now. To keep emissions low: raise renewable energy share, cut fuel use, and reduce idle machine hours."

    if intent == "nft":
        return "Organizations achieving the Excellent risk band (score 0-30) automatically receive an Excellence Certificate NFT minted on the blockchain."

    if intent == "report":
        return "Open the Reports page to generate and download a comprehensive monthly or yearly PDF analytical report with charts."

    return (
        "I analyze your internal carbon records in real time. Ask me about your risk score, "
        "SHAP score drivers, predicted emissions, double-counting/fraud checks, credit balance, "
        "grace periods, behavior challenges, NFT certificates, or PDF reports."
    )