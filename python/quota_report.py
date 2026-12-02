"""Fetch Azure quota data and generate a readable CSV, HTML and chart."""
import argparse
from pathlib import Path
import sys
import requests
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def build_report(quotas, output):
    df = pd.DataFrame(quotas)
    if df.empty:
        print("No quota data returned.")
        return
    required = {"name", "displayName", "limit", "usage", "available"}
    if not required.issubset(df.columns):
        raise ValueError(f"Missing columns: {required - set(df.columns)}")
    for key in ("limit", "usage", "available"):
        df[key] = pd.to_numeric(df[key], errors="raise")
    df["utilizationPercent"] = (df["usage"] / df["limit"].where(df["limit"] > 0)).fillna(0).mul(100).round(1)
    df = df.sort_values("utilizationPercent", ascending=False)
    output.mkdir(parents=True, exist_ok=True)
    df.to_csv(output / "quotas.csv", index=False)
    (output / "report.html").write_text("<!doctype html><html><head><meta charset='utf-8'><title>Azure Quota Report</title></head><body><h1>Azure Capacity Report</h1><p>High utilization (80%+): "+str((df["utilizationPercent"]>=80).sum())+"</p>"+df.to_html(index=False,escape=True)+"</body></html>",encoding="utf-8")
    top = df.head(12).iloc[::-1]
    fig, ax = plt.subplots(figsize=(11, 6))
    ax.barh(top["displayName"].fillna(top["name"]),top["utilizationPercent"])
    ax.axvline(80,linestyle="--",label="80% warning")
    ax.set_xlabel("Utilization (%)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(output / "utilization.png",dpi=160)
    plt.close(fig)
    print(f"Reports generated in {output}")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url",default="http://localhost:5000")
    parser.add_argument("--subscription",required=True)
    parser.add_argument("--region",default="swedencentral")
    parser.add_argument("--output",type=Path,default=Path("reports"))
    args=parser.parse_args()
    try:
        url=f"{args.api_url.rstrip('/')}/api/subscriptions/{args.subscription}/regions/{args.region}/quotas"
        response=requests.get(url,timeout=30)
        response.raise_for_status()
        payload=response.json()
        if not isinstance(payload.get("quotas"),list):
            raise ValueError("Invalid API response")
        build_report(payload["quotas"],args.output)
    except (requests.RequestException,ValueError,OSError) as exc:
        print(f"Report failed: {exc}",file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
