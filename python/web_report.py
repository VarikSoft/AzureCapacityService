"""Generate a quota summary or PDF from JSON provided on stdin."""
import argparse
import base64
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


def quota_chart_rows(quotas):
    """Single source for chart datasets used by the site and PDF."""
    rows = []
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
        label = quota.get("displayName") or quota.get("name") or "Unknown"
        rows.append({"name": str(label)[:72], "percent": round(usage / limit * 100, 1)})
    rows.sort(key=lambda row: row["percent"], reverse=True)
    return rows


def utilization_color(percent):
    if percent >= 95:
        return "#dc2626"
    if percent >= 80:
        return "#d97706"
    return "#3b82f6"


def svg_base64(svg):
    return base64.b64encode(svg.encode("utf-8")).decode("ascii")


def utilization_svg(rows):
    """Draw the site chart using Python stdlib only: no heavy imports for previews."""
    top = rows[:10]
    width, chart_x, chart_w = 1100, 298, 685
    height = 94 + len(top) * 38
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<title>Quota utilization by family</title>',
        '<rect width="100%" height="100%" fill="#ffffff"/>'
    ]
    for tick in (0, 25, 50, 75, 100):
        x = chart_x + chart_w * tick / 100
        parts.append(f'<line x1="{x:.0f}" y1="39" x2="{x:.0f}" y2="{height-18}" stroke="#e2e8f0" stroke-width="1"/>')
        parts.append(f'<text x="{x:.0f}" y="25" fill="#64748b" font-size="12" font-family="Arial" text-anchor="middle">{tick}%</text>')
    for idx, row in enumerate(top):
        y = 52 + idx * 38
        name = escape(row["name"][:34])
        value = row["percent"]
        bar_w = chart_w * min(max(value, 0), 100) / 100
        color = utilization_color(value)
        parts.append(f'<text x="0" y="{y+17}" fill="#334155" font-size="13" font-family="Arial">{name}</text>')
        parts.append(f'<rect x="{chart_x}" y="{y}" width="{chart_w}" height="22" rx="4" fill="#f1f5f9"/>')
        if bar_w:
            parts.append(f'<rect x="{chart_x}" y="{y}" width="{bar_w:.1f}" height="22" rx="4" fill="{color}"/>')
        parts.append(f'<text x="{chart_x+chart_w+18}" y="{y+17}" fill="#1e293b" font-weight="bold" font-size="13" font-family="Arial">{value:g}%</text>')
    if not top:
        parts.append('<text x="20" y="58" fill="#64748b" font-size="14" font-family="Arial">No quotas with valid limits.</text>')
    parts.append('</svg>')
    return svg_base64("".join(parts))


def distribution_svg(summary):
    """Risk distribution chart from the exact summary used in the PDF."""
    total = summary["total"]
    critical = summary["criticalCount"]
    warning_only = summary["warningCount"] - critical
    healthy = max(total - summary["warningCount"], 0)
    segments = [
        ("Healthy (<80%)", healthy, "#3b82f6"),
        ("Warning (80-94%)", warning_only, "#d97706"),
        ("Critical (95%+)", critical, "#dc2626")
    ]
    width, chart_x, chart_w = 1100, 220, 725
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="196" viewBox="0 0 {width} 196">',
        '<title>Quota risk distribution</title>',
        '<rect width="100%" height="100%" fill="#ffffff"/>'
    ]
    for idx, (name, count, color) in enumerate(segments):
        y = 15 + idx * 56
        bar_w = chart_w * count / total if total else 0
        parts.append(f'<text x="0" y="{y+17}" fill="#334155" font-size="14" font-family="Arial">{escape(name)}</text>')
        parts.append(f'<rect x="{chart_x}" y="{y}" width="{chart_w}" height="25" rx="4" fill="#f1f5f9"/>')
        if bar_w:
            parts.append(f'<rect x="{chart_x}" y="{y}" width="{bar_w:.1f}" height="25" rx="4" fill="{color}"/>')
        parts.append(f'<text x="{chart_x+chart_w+18}" y="{y+18}" fill="#1e293b" font-weight="bold" font-size="14" font-family="Arial">{count} / {total}</text>')
    parts.append('</svg>')
    return svg_base64("".join(parts))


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
    chart_rows = quota_chart_rows(payload.get("quotas") or [])
    if chart_rows:
        top = chart_rows[:10][::-1]
        fig, ax = plt.subplots(figsize=(7.1, 3.8))
        names = [row["name"][:30] for row in top]
        values = [row["percent"] for row in top]
        ax.barh(names, values, color=[utilization_color(v) for v in values])
        ax.set_xlim(0, max(100, max(values) * 1.08))
        ax.axvline(80, color="#d97706", linestyle="--", linewidth=1)
        ax.axvline(95, color="#dc2626", linestyle="--", linewidth=1)
        ax.set_xlabel("Utilization (%)")
        ax.set_title("Top quota utilization")
        fig.tight_layout()
        chart = io.BytesIO()
        fig.savefig(chart, format="png", dpi=110)
        plt.close(fig)
        chart.seek(0)
        story.extend([Image(chart, width=480, height=257), Spacer(1, 12)])

    counts = [
        max(summary["total"] - summary["warningCount"], 0),
        summary["warningCount"] - summary["criticalCount"],
        summary["criticalCount"]
    ]
    fig2, ax2 = plt.subplots(figsize=(7.1, 1.8))
    left = 0
    for count, label, color in zip(counts,
                                   ["Healthy (<80%)", "Warning (80-94%)", "Critical (95%+)"],
                                   ["#3b82f6", "#d97706", "#dc2626"]):
        ax2.barh(["Quota families"], [count], left=left, color=color, height=0.45, label=f"{label}: {count}")
        left += count
    ax2.set_xlim(0, max(summary["total"], 1))
    ax2.set_title("Quota risk distribution")
    ax2.legend(loc="lower center", bbox_to_anchor=(0.5, -0.65), ncol=3, fontsize=7)
    ax2.tick_params(axis="y", length=0)
    fig2.tight_layout()
    risk_chart = io.BytesIO()
    fig2.savefig(risk_chart, format="png", dpi=110, bbox_inches="tight")
    plt.close(fig2)
    risk_chart.seek(0)
    story.extend([Image(risk_chart, width=480, height=140), Spacer(1, 12)])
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
            summary = summarize_preview(quotas)
            rows = quota_chart_rows(quotas)
            summary["chartSvgBase64"] = utilization_svg(rows)
            summary["riskSvgBase64"] = distribution_svg(summary)
            print(json.dumps(summary))
        return 0
    except (ValueError, TypeError, KeyError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
