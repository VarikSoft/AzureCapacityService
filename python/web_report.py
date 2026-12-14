"""Generate a quota summary or PDF from JSON provided on stdin."""
import argparse
import base64
import io
import json
import sys
from datetime import datetime, timezone
from xml.sax.saxutils import escape


def analyze(quotas):
    """Filter and sort quota data using Python stdlib only.

    PDF and preview use the same utilization rules and threshold definitions.
    """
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
        rows.append({
            "name": str(quota.get("displayName") or quota.get("name") or "Unknown"),
            "usage": usage,
            "limit": limit,
            "utilizationPercent": round(usage / limit * 100, 1),
        })
    rows.sort(key=lambda row: row["utilizationPercent"], reverse=True)
    total = len(rows)
    warnings = sum(row["utilizationPercent"] >= 80 for row in rows)
    critical = sum(row["utilizationPercent"] >= 95 for row in rows)
    summary = {
        "total": total,
        "warningCount": warnings,
        "criticalCount": critical,
        "averageUtilizationPercent": round(
            sum(row["utilizationPercent"] for row in rows) / total, 1
        ) if total else 0,
    }
    return rows, summary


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


def make_pdf(rows, summary, payload):
    """Build a compact, vector-chart PDF with ReportLab only.

    Avoid pandas, NumPy, Matplotlib, and font-cache initialization on Azure F1.
    The charts are drawn as PDF vectors from the same Python quota statistics
    used for the browser SVGs; no screenshots or local browser work is involved.
    """
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Flowable
    )

    class UtilizationChart(Flowable):
        def __init__(self, dataset):
            Flowable.__init__(self)
            self.rows = dataset[:10]
            self.width = 500
            self.height = 43 + max(1, len(self.rows)) * 27

        def draw(self):
            canvas = self.canv
            chart_x, chart_width = 218, 234
            for tick in (0, 25, 50, 75, 100):
                x = chart_x + chart_width * tick / 100
                canvas.setStrokeColor(colors.HexColor("#e2e8f0"))
                canvas.line(x, 12, x, self.height - 18)
                canvas.setFillColor(colors.HexColor("#64748b"))
                canvas.setFont("Helvetica", 7)
                canvas.drawCentredString(x, self.height - 11, f"{tick}%")

            if not self.rows:
                canvas.setFillColor(colors.HexColor("#64748b"))
                canvas.drawString(10, self.height - 35, "No quota families with positive limits.")
            for index, row in enumerate(self.rows):
                y = self.height - 39 - index * 27
                canvas.setFillColor(colors.HexColor("#334155"))
                canvas.setFont("Helvetica", 8)
                label = row["name"][:38]
                canvas.drawString(2, y + 5, label.encode("ascii", "replace").decode("ascii"))
                canvas.setFillColor(colors.HexColor("#f1f5f9"))
                canvas.roundRect(chart_x, y, chart_width, 15, 3, stroke=0, fill=1)
                percent = row["utilizationPercent"]
                fraction = max(0, min(percent / 100, 1))
                if fraction > 0:
                    canvas.setFillColor(colors.HexColor(utilization_color(percent)))
                    canvas.roundRect(chart_x, y, chart_width * fraction, 15, 3, stroke=0, fill=1)
                canvas.setFillColor(colors.HexColor("#1e293b"))
                canvas.setFont("Helvetica-Bold", 8)
                canvas.drawRightString(498, y + 4, f"{percent:g}%")

    class RiskChart(Flowable):
        def __init__(self, result):
            Flowable.__init__(self)
            self.result = result
            self.width = 500
            self.height = 96

        def draw(self):
            canvas = self.canv
            total = self.result["total"]
            critical = self.result["criticalCount"]
            warning_only = self.result["warningCount"] - critical
            healthy = max(total - self.result["warningCount"], 0)
            for index, (name, count, color) in enumerate((
                ("Healthy (<80%)", healthy, "#3b82f6"),
                ("Warning (80-94%)", warning_only, "#d97706"),
                ("Critical (95%+)", critical, "#dc2626"),
            )):
                y = 73 - 29 * index
                canvas.setFillColor(colors.HexColor("#334155"))
                canvas.setFont("Helvetica", 8)
                canvas.drawString(2, y + 4, name)
                canvas.setFillColor(colors.HexColor("#f1f5f9"))
                canvas.roundRect(145, y, 295, 15, 3, stroke=0, fill=1)
                if total and count:
                    canvas.setFillColor(colors.HexColor(color))
                    canvas.roundRect(145, y, 295 * count / total, 15, 3, stroke=0, fill=1)
                canvas.setFillColor(colors.HexColor("#1e293b"))
                canvas.setFont("Helvetica-Bold", 8)
                canvas.drawRightString(494, y + 4, f"{count} / {total}")

    def value_text(number):
        return f"{number:g}"

    stream = io.BytesIO()
    doc = SimpleDocTemplate(stream, pagesize=A4, leftMargin=38, rightMargin=38,
                            topMargin=35, bottomMargin=35)
    styles = getSampleStyleSheet()
    story = [
        Paragraph("Azure Capacity Report" + (" - DEMO" if payload.get("isDemo") else ""),
                  styles["Title"]),
    ]
    if payload.get("isDemo"):
        story.append(Paragraph("<b>DEMO DATA - SIMULATED VALUES, NOT LIVE AZURE QUOTAS.</b>",
                               styles["Normal"]))
        story.append(Spacer(1, 7))
    story.extend([
        Paragraph("Subscription: " + escape(str(payload.get("subscriptionId") or "N/A")),
                  styles["Normal"]),
        Paragraph("Region: " + escape(str(payload.get("region") or "N/A")),
                  styles["Normal"]),
        Paragraph("Generated: " + datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                  styles["Normal"]),
        Spacer(1, 15),
        Paragraph("Quota families: {total}  |  Warnings: {warningCount}  |  Critical: {criticalCount}".format(**summary),
                  styles["Normal"]),
        Paragraph(f"Average utilization: {summary['averageUtilizationPercent']:g}%",
                  styles["Normal"]),
        Spacer(1, 12),
        Paragraph("<b>Top quota utilization</b>", styles["Heading3"]),
        UtilizationChart(rows),
        Spacer(1, 7),
        Paragraph("<b>Quota risk distribution</b>", styles["Heading3"]),
        RiskChart(summary),
        Spacer(1, 14),
        Paragraph("<b>Quota details</b>", styles["Heading3"]),
    ])
    table_rows = [["Quota family", "Used", "Limit", "Utilization"]]
    for row in rows[:50]:
        table_rows.append([
            Paragraph(escape(row["name"][:68]), styles["BodyText"]),
            value_text(row["usage"]),
            value_text(row["limit"]),
            f"{row['utilizationPercent']:g}%",
        ])
    if len(table_rows) > 1:
        table = Table(table_rows, colWidths=[285, 65, 65, 78], repeatRows=1, hAlign="LEFT")
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9eef5")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.lightgrey),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.append(table)
    else:
        story.append(Paragraph("No valid quota families to display.", styles["Normal"]))
    if len(rows) > 50:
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
            rows, summary = analyze(quotas)
            sys.stdout.buffer.write(make_pdf(rows, summary, payload))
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
