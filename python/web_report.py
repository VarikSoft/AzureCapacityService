"""Generate a quota summary or PDF from JSON provided on stdin."""
import argparse
import io
import json
import sys
from datetime import datetime, timezone
from xml.sax.saxutils import escape


def analyze(quotas):
    # PDF generation only: defer heavyweight pandas import until explicitly needed.
    import pandas as pd
    df = pd.DataFrame(quotas)
    if df.empty:
        df = pd.DataFrame(columns=["name", "displayName", "limit", "usage"])
    for column in ("name", "displayName", "limit", "usage"):
        if column not in df:
            df[column] = None
    for column in ("limit", "usage"):
        df[column] = pd.to_numeric(df[column], errors="coerce")
    df = df[df["limit"].gt(0) & df["usage"].ge(0)].copy()
    df["utilizationPercent"] = (df["usage"] / df["limit"] * 100).round(1)
    df = df.sort_values("utilizationPercent", ascending=False)
    summary = {
        "total": len(df),
        "warningCount": int(df["utilizationPercent"].ge(80).sum()),
        "criticalCount": int(df["utilizationPercent"].ge(95).sum()),
        "averageUtilizationPercent": round(float(df["utilizationPercent"].mean()), 1) if len(df) else 0
    }
    return df, summary


def summarize_preview(quotas):
    """Fast pure-Python summary: avoid pandas/matplotlib/ReportLab on the preview path."""
    utilization = []
    for quota in quotas:
        if not isinstance(quota, dict):
            continue
        try:
            limit = float(quota.get("limit"))
            usage = float(quota.get("usage"))
        except (ValueError, TypeError, OverflowError):
            continue
        if not (0 < limit < float("inf") and 0 <= usage < float("inf")):
            continue
        utilization.append(round(usage / limit * 100, 1))
    return {
        "total": len(utilization),
        "warningCount": sum(p >= 80 for p in utilization),
        "criticalCount": sum(p >= 95 for p in utilization),
        "averageUtilizationPercent": round(sum(utilization) / len(utilization), 1) if utilization else 0
    }


def make_pdf(df, summary, payload):
    # These imports are needed only when downloading PDF, not on Generate report.
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import pandas as pd
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image

    stream = io.BytesIO()
    doc = SimpleDocTemplate(stream, pagesize=A4, leftMargin=36, rightMargin=36)
    styles = getSampleStyleSheet()
    story = [
        Paragraph("Azure Capacity Report" + (" - DEMO" if payload.get("isDemo") else ""), styles["Title"]),
        Paragraph("Subscription: " + escape(str(payload.get("subscriptionId") or "N/A")), styles["Normal"]),
        Paragraph("Region: " + escape(str(payload.get("region") or "N/A")), styles["Normal"]),
        Paragraph("Generated: " + datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), styles["Normal"]),
        Spacer(1, 16),
        Paragraph("Quota families: {0} | Warnings: {1} | Critical: {2}".format(summary["total"], summary["warningCount"], summary["criticalCount"]), styles["Normal"]),
        Paragraph("Average utilization: {}%".format(summary["averageUtilizationPercent"]), styles["Normal"]),
        Spacer(1, 14),
    ]
    if payload.get("isDemo"):
        story.insert(1, Paragraph(
            "<b>DEMO DATA - SIMULATED VALUES, NOT LIVE AZURE QUOTAS.</b>",
            styles["Normal"]
        ))
    if len(df):
        top = df.head(12).iloc[::-1]
        fig, ax = plt.subplots(figsize=(7, 3.8))
        names = top["displayName"].fillna(top["name"]).fillna("Unknown").astype(str).str.slice(0, 30)
        ax.barh(names, top["utilizationPercent"])
        ax.axvline(80, linestyle="--", label="80% warning")
        ax.set_xlabel("Utilization (%)")
        ax.legend()
        fig.tight_layout()
        chart = io.BytesIO()
        fig.savefig(chart, format="png", dpi=110)
        plt.close(fig)
        chart.seek(0)
        story.extend([Image(chart, width=480, height=260), Spacer(1, 12)])
    rows = [["Quota family", "Used", "Limit", "Utilization"]]
    for _, q in df.head(50).iterrows():
        name = str(q["displayName"] if pd.notna(q["displayName"]) else q["name"])
        rows.append([Paragraph(escape(name[:55]), styles["BodyText"]), str(q["usage"]), str(q["limit"]), str(q["utilizationPercent"]) + "%"])
    if len(rows) > 1:
        table = Table(rows, colWidths=[290, 65, 65, 80], repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9eef5")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.lightgrey),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 6)
        ]))
        story.append(table)
    if len(df) > 50:
        story.append(Paragraph("Showing the top 50 quota families.", styles["Italic"]))
    doc.build(story)
    return stream.getvalue()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--format", choices=("preview", "pdf"), required=True)
    args = parser.parse_args()
    try:
        payload = json.load(sys.stdin)
        quotas = payload.get("quotas")
        if not isinstance(quotas, list) or len(quotas) > 10000:
            raise ValueError("quotas must be an array of at most 10000 items")
        if args.format == "pdf":
            df, summary = analyze(quotas)
            sys.stdout.buffer.write(make_pdf(df, summary, payload))
        else:
            print(json.dumps(summarize_preview(quotas)))
        return 0
    except (ValueError, TypeError, KeyError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
