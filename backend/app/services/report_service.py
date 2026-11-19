"""AI-powered report generation: pandas aggregation + matplotlib charts + reportlab PDF."""
from __future__ import annotations

import io
from datetime import datetime

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import cm  # noqa: E402
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle  # noqa: E402


def _records_df(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["created_at"] = pd.to_datetime(df["created_at"], utc=True)
    return df


def _chart(fig) -> Image:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=130, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return Image(buf, width=16 * cm, height=6.5 * cm)


def build_report(period: str, user_label: str, records: list[dict], transactions: list[dict]) -> bytes:
    df = _records_df(records)
    now = pd.Timestamp.now(tz="UTC")
    days = {"monthly": 30, "yearly": 365}.get(period, 30)
    if not df.empty:
        df = df[df["created_at"] >= now - pd.Timedelta(days=days)]
    styles = getSampleStyleSheet()
    story = [
        Paragraph(f"Carbon Credit Management System - {period.capitalize()} Report", styles["Title"]),
        Paragraph(f"Organization: {user_label} | Generated: {datetime.utcnow():%Y-%m-%d %H:%M} UTC", styles["Normal"]),
        Spacer(1, 12),
    ]

    pred = df[df["kind"] == "prediction"] if not df.empty else df
    risk = df[df["kind"] == "risk"] if not df.empty else df
    fraud = df[df["kind"] == "fraud"] if not df.empty else df

    # Summary
    pe = [r["predicted_emissions"] for r in pred["result"]] if len(pred) else []
    rs = [r["risk_score"] for r in risk["result"]] if len(risk) else []
    anomalies = sum(1 for r in fraud["result"] if r.get("is_anomaly")) if len(fraud) else 0
    rows = [
        ["Metric", "Value"],
        ["Emission predictions in period", str(len(pe))],
        ["Average predicted emissions", f"{sum(pe)/len(pe):.2f}" if pe else "n/a"],
        ["Risk assessments in period", str(len(rs))],
        ["Latest risk score", f"{rs[-1]:.1f} ({risk['result'].iloc[-1]['band']})" if rs else "n/a"],
        ["Fraud checks / anomalies", f"{len(fraud)} / {anomalies}"],
    ]
    t = Table(rows, colWidths=[9 * cm, 7 * cm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2e7d32")),
                           ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("GRID", (0, 0), (-1, -1), 0.4, colors.grey)]))
    story += [Paragraph("Summary", styles["Heading2"]), t, Spacer(1, 12)]

    if pe:
        fig, ax = plt.subplots(figsize=(8, 3.2))
        ax.plot(pred["created_at"], pe, marker="o", color="#2e7d32")
        ax.set_title("Predicted emissions over time"); ax.set_ylabel("Emissions"); fig.autofmt_xdate()
        story += [Paragraph("Emission Trend", styles["Heading2"]), _chart(fig)]
    if rs:
        fig, ax = plt.subplots(figsize=(8, 3.2))
        ax.plot(risk["created_at"], rs, marker="s", color="#c62828")
        for y, c in [(30, "green"), (50, "gold"), (70, "orange")]:
            ax.axhline(y, ls="--", color=c, lw=0.8)
        ax.set_ylim(0, 100); ax.set_title("Risk score (0-30 Excellent, 31-50 Alert, 51-70 Dangerous, 71+ Critical)", fontsize=8)
        fig.autofmt_xdate()
        story += [Paragraph("Risk Score Trend", styles["Heading2"]), _chart(fig)]

    # Recommendations from latest band
    story.append(Paragraph("AI Recommendations", styles["Heading2"]))
    band = risk["result"].iloc[-1]["band"] if rs else None
    advice = {
        "Excellent": "Emissions behaviour is excellent. Maintain current practices; bonus credits and certificate apply.",
        "Alert": "Complete the suggested improvement challenges (renewables share, fuel and machine-hour reduction).",
        "Dangerous": "A penalty grace period applies. Reduce emissions within the window to cancel the penalty.",
        "Critical": "Immediate corrective action is required; credits are penalized. Audit fuel and electricity usage.",
    }.get(band, "Run an emission prediction and risk score to receive recommendations.")
    story += [Paragraph(advice, styles["Normal"]), Spacer(1, 12)]

    # Credit activity
    tx_rows = [["Date", "Type", "Amount", "Note"]] + [
        [str(t["created_at"])[:10], t["tx_type"], str(t["amount"]), (t.get("note") or "")[:45]] for t in transactions[:15]
    ]
    story.append(Paragraph("Credit Activity", styles["Heading2"]))
    tt = Table(tx_rows, colWidths=[2.5 * cm, 3 * cm, 2.5 * cm, 8 * cm])
    tt.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 8),
                            ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey)]))
    story.append(tt)

    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, title=f"{period} carbon report").build(story)
    return buf.getvalue()
