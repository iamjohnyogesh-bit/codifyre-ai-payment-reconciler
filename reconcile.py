"""CLI entry point: reconcile billed claims against remittances.

Usage:
    python reconcile.py --claims sample_claims.csv --remits sample_remittances.csv --out out/
"""

import argparse
import json
import os

from payment_reconciler.reconciler import load_claims, load_remittances, reconcile, summarize, write_report
from payment_reconciler.dashboard import render_dashboard


def main():
    ap = argparse.ArgumentParser(description="Payment posting reconciler (837 vs 835)")
    ap.add_argument("--claims", required=True, help="billed claims CSV")
    ap.add_argument("--remits", required=True, help="remittance CSV")
    ap.add_argument("--out", default="out", help="output directory")
    ap.add_argument("--no-dashboard", action="store_true")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    claims = load_claims(args.claims)
    remits = load_remittances(args.remits)
    results = reconcile(claims, remits)
    summary = summarize(results)

    report_path = os.path.join(args.out, "reconciliation_report.csv")
    write_report(results, report_path)
    summary_path = os.path.join(args.out, "summary.json")
    with open(summary_path, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)

    dash_path = None
    if not args.no_dashboard:
        dash_path = os.path.join(args.out, "dashboard.html")
        with open(dash_path, "w", encoding="utf-8") as fh:
            fh.write(render_dashboard(results, summary, source_name=os.path.basename(args.claims)))

    print(f"Reconciled {summary['total_claims']} claims from {args.claims}")
    print(f"  Collection rate: {summary['collection_rate']}%  (${summary['total_paid']:,.2f} of ${summary['total_billed']:,.2f} billed)")
    print(f"  Flagged: {summary['flagged_claims']} claims | underpaid value ${summary['underpaid_value']:,.2f} | open AR ${summary['open_ar']:,.2f}")
    for status, info in summary["by_status"].items():
        print(f"  {status:<20} {info['count']:>3} claims   billed ${info['billed']:>10,.2f}   paid ${info['paid']:>10,.2f}")
    print(f"Wrote: {report_path}")
    print(f"Wrote: {summary_path}")
    if dash_path:
        print(f"Wrote: {dash_path}")


if __name__ == "__main__":
    main()
