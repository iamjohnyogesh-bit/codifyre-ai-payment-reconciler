"""Generate matching sample claims (837) and remittances (835) files.

Usage: python gen_sample.py [--claims 60] [--seed 7]
"""

import argparse
import csv
import random
from datetime import date, timedelta

PAYERS = ["AETNA", "BCBS", "UHC", "CIGNA", "MEDICARE"]
RATES = {"AETNA": 0.72, "BCBS": 0.78, "UHC": 0.75, "CIGNA": 0.70, "MEDICARE": 0.62}
CPTS = ["99213", "99214", "99203", "85025", "80053", "93000", "71046", "99232"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--claims", type=int, default=60)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--claims-out", default="sample_claims.csv")
    ap.add_argument("--remits-out", default="sample_remittances.csv")
    args = ap.parse_args()

    rng = random.Random(args.seed)
    claims, remits = [], []
    base = date(2026, 9, 1)

    for i in range(1, args.claims + 1):
        cid = f"CLM{i:04d}"
        payer = rng.choice(PAYERS)
        billed = round(rng.uniform(60, 900), 2)
        claims.append({
            "claim_id": cid, "patient_id": f"PT{rng.randint(100, 160)}",
            "payer": payer, "cpt": rng.choice(CPTS), "units": 1, "billed": billed,
        })

        roll = rng.random()
        if i % 17 == 0:
            roll = 0.22   # posting variance
        elif i % 19 == 0:
            roll = 0.25   # overpaid
        if roll < 0.08:
            continue  # no remittance at all -> open AR
        allowed = billed * RATES[payer]
        pay_date = (base + timedelta(days=rng.randint(14, 40))).isoformat()
        check = f"EFT{rng.randint(100000, 999999)}"
        remit = f"R{i:04d}"

        if roll < 0.16:
            # underpaid: payer allowed 15-30% less than contract
            allowed *= rng.uniform(0.70, 0.85)
        pr = round(min(allowed * rng.uniform(0.0, 0.25), 80), 2) if rng.random() < 0.5 else 0.0
        paid = round(allowed - pr, 2)
        contractual = round(billed - allowed, 2)
        if 0.20 <= roll < 0.24:
            # posting variance: payment posted without the contractual write-off
            remits.append({"remit_id": remit, "claim_id": cid, "payer": payer, "check_number": check,
                           "pay_date": pay_date, "paid": paid, "carc_code": "", "adj_amount": 0.0,
                           "patient_resp": 0.0})
            continue
        if 0.24 <= roll < 0.27:
            # overpaid: payer paid above billed on the only remit
            remits.append({"remit_id": remit, "claim_id": cid, "payer": payer, "check_number": check,
                           "pay_date": pay_date, "paid": round(billed * 1.12, 2), "carc_code": "45",
                           "adj_amount": 0.0, "patient_resp": 0.0})
            continue
        remits.append({"remit_id": remit, "claim_id": cid, "payer": payer, "check_number": check,
                       "pay_date": pay_date, "paid": paid, "carc_code": "45", "adj_amount": contractual,
                       "patient_resp": 0.0})
        if pr > 0:
            remits.append({"remit_id": remit, "claim_id": cid, "payer": payer, "check_number": check,
                           "pay_date": pay_date, "paid": paid, "carc_code": "2", "adj_amount": 0.0,
                           "patient_resp": pr})
        if 0.16 <= roll < 0.20:
            # duplicate payment on a second remit
            remits.append({"remit_id": f"{remit}B", "claim_id": cid, "payer": payer, "check_number": f"EFT{rng.randint(100000, 999999)}",
                           "pay_date": (base + timedelta(days=rng.randint(45, 60))).isoformat(),
                           "paid": paid, "carc_code": "18", "adj_amount": 0.0, "patient_resp": 0.0})

    with open(args.claims_out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["claim_id", "patient_id", "payer", "cpt", "units", "billed"])
        w.writeheader()
        w.writerows(claims)
    with open(args.remits_out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["remit_id", "claim_id", "payer", "check_number", "pay_date", "paid", "carc_code", "adj_amount", "patient_resp"])
        w.writeheader()
        w.writerows(remits)
    print(f"wrote {len(claims)} claims to {args.claims_out}, {len(remits)} remit rows to {args.remits_out}")


if __name__ == "__main__":
    main()
