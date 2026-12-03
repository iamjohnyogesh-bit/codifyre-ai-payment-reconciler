"""Reconciliation engine.

Inputs (CSV):

claims (837 side):
    claim_id,patient_id,payer,cpt,units,billed

remittances (835 side):
    remit_id,claim_id,payer,check_number,pay_date,paid,carc_code,adj_amount,patient_resp
    (one row per adjustment; paid repeats per row for multi-adjustment lines -
     the engine takes paid = MAX(paid) per remit_id+claim_id and sums adjustments)

Statuses:
    MATCHED            paid + adjustments + patient_resp == billed (within tolerance)
    UNDERPAID          allowed (billed - contractual write-offs) below payer contract rate
    OVERPAID           payer paid more than billed
    NO_REMITTANCE      claim never appears in any remittance
    DUPLICATE_PAYMENT  the same claim was paid on more than one remit
"""

import csv
from collections import defaultdict

from .data import (
    DEFAULT_CONTRACT_RATE, PAYER_CONTRACT_RATES, PATIENT_RESP_CARC,
    VARIANCE_TOLERANCE, decode_carc,
)

MATCHED = "MATCHED"
UNDERPAID = "UNDERPAID"
OVERPAID = "OVERPAID"
NO_REMIT = "NO_REMITTANCE"
DUP = "DUPLICATE_PAYMENT"
VARIANCE = "POSTING_VARIANCE"


def load_claims(path: str) -> list:
    rows = []
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        required = {"claim_id", "patient_id", "payer", "cpt", "units", "billed"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"claims file missing columns: {sorted(missing)}")
        for i, raw in enumerate(reader, start=2):
            row = {
                "line_no": i,
                "claim_id": (raw.get("claim_id") or "").strip(),
                "patient_id": (raw.get("patient_id") or "").strip(),
                "payer": (raw.get("payer") or "").strip().upper(),
                "cpt": (raw.get("cpt") or "").strip(),
                "units": int((raw.get("units") or "1").strip() or 1),
                "billed": float((raw.get("billed") or "0").strip() or 0),
            }
            if not row["claim_id"]:
                raise ValueError(f"line {i}: claim_id is required")
            rows.append(row)
    return rows


def load_remittances(path: str) -> dict:
    """Group 835 rows by claim_id -> {paid, adjustments[], checks, pay_dates}."""
    by_claim = defaultdict(lambda: {"paid_by_remit": {}, "adjustments": [], "remits": set()})
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        required = {"remit_id", "claim_id", "check_number", "pay_date", "paid", "carc_code", "adj_amount", "patient_resp"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"remittance file missing columns: {sorted(missing)}")
        for raw in reader:
            cid = (raw.get("claim_id") or "").strip()
            if not cid:
                continue
            rec = by_claim[cid]
            remit = (raw.get("remit_id") or "").strip()
            rec["remits"].add(remit)
            paid = float((raw.get("paid") or "0").strip() or 0)
            rec["paid_by_remit"][remit] = max(rec["paid_by_remit"].get(remit, 0.0), paid)
            carc = (raw.get("carc_code") or "").strip()
            if carc:
                rec["adjustments"].append({
                    "carc": carc,
                    "desc": decode_carc(carc),
                    "amount": float((raw.get("adj_amount") or "0").strip() or 0),
                    "patient_resp": float((raw.get("patient_resp") or "0").strip() or 0),
                })
    for rec in by_claim.values():
        rec["total_paid"] = round(sum(rec["paid_by_remit"].values()), 2)
    return by_claim


def reconcile(claims: list, remits: dict) -> list:
    results = []
    for claim in claims:
        r = remits.get(claim["claim_id"])
        base = dict(claim)
        base.update({
            "status": MATCHED, "paid": 0.0, "expected_allowed": 0.0,
            "contractual_adj": 0.0, "patient_resp": 0.0, "balance": 0.0,
            "remit_count": 0, "reason": "", "carcs": "",
        })
        if r is None:
            base["status"] = NO_REMIT
            base["balance"] = claim["billed"]
            base["reason"] = "Claim not found in any remittance; still open AR."
            results.append(base)
            continue

        paid = r["total_paid"]
        contractual = 0.0
        patient = 0.0
        for a in r["adjustments"]:
            if a["carc"] in PATIENT_RESP_CARC:
                # PR rows: explicit patient_resp column wins, else the amount itself
                patient += a["patient_resp"] if a["patient_resp"] > 0 else a["amount"]
            else:
                contractual += a["amount"]
                patient += a["patient_resp"]  # PR can ride along on any row
        contractual = round(contractual, 2)
        patient = round(patient, 2)
        accounted = round(paid + contractual + patient, 2)
        balance = round(claim["billed"] - accounted, 2)

        rate = PAYER_CONTRACT_RATES.get(claim["payer"], DEFAULT_CONTRACT_RATE)
        expected_allowed = round(claim["billed"] * rate, 2)

        base.update({
            "paid": paid, "contractual_adj": contractual, "patient_resp": patient,
            "balance": balance, "remit_count": len(r["remits"]),
            "expected_allowed": expected_allowed,
            "carcs": "|".join(sorted({a["carc"] for a in r["adjustments"]})),
        })

        if len(r["remits"]) > 1 and sum(1 for v in r["paid_by_remit"].values() if v > 0) > 1:
            base["status"] = DUP
            base["reason"] = f"Paid on {len(r['remits'])} separate remits; total ${paid:,.2f} vs billed ${claim['billed']:,.2f}."
        elif paid - claim["billed"] > VARIANCE_TOLERANCE:
            base["status"] = OVERPAID
            base["reason"] = f"Payer paid ${paid:,.2f} against ${claim['billed']:,.2f} billed."
        elif paid + patient < expected_allowed - VARIANCE_TOLERANCE and paid > 0:
            # check underpayment before "matched": a posting can balance to zero
            # simply because the payer took a larger contractual write-off
            base["status"] = UNDERPAID
            base["reason"] = (
                f"Allowed ${paid + patient:,.2f} vs expected ${expected_allowed:,.2f} "
                f"({claim['payer']} contract ~{int(rate*100)}% of billed)."
            )
        elif abs(balance) <= VARIANCE_TOLERANCE:
            base["status"] = MATCHED
            base["reason"] = "Paid + adjustments + patient responsibility = billed."
            base["balance"] = 0.0
        else:
            base["status"] = VARIANCE
            base["reason"] = f"Unaccounted balance ${balance:,.2f} after payments and adjustments."
        results.append(base)
    return results


def summarize(results: list) -> dict:
    by_status = defaultdict(lambda: {"count": 0, "billed": 0.0, "paid": 0.0})
    by_payer = defaultdict(lambda: {"count": 0, "billed": 0.0, "paid": 0.0, "flagged": 0})
    for r in results:
        st = by_status[r["status"]]
        st["count"] += 1
        st["billed"] += r["billed"]
        st["paid"] += r["paid"]
        p = by_payer[r["payer"]]
        p["count"] += 1
        p["billed"] += r["billed"]
        p["paid"] += r["paid"]
        if r["status"] != MATCHED:
            p["flagged"] += 1
    flagged = sum(v["count"] for k, v in by_status.items() if k != MATCHED)
    total_billed = round(sum(r["billed"] for r in results), 2)
    total_paid = round(sum(r["paid"] for r in results), 2)
    return {
        "total_claims": len(results),
        "flagged_claims": flagged,
        "total_billed": total_billed,
        "total_paid": total_paid,
        "collection_rate": round(100.0 * total_paid / total_billed, 1) if total_billed else 0.0,
        "underpaid_value": round(sum(r["expected_allowed"] - r["paid"] - r["patient_resp"] for r in results if r["status"] == UNDERPAID), 2),
        "open_ar": round(sum(r["balance"] for r in results if r["status"] == NO_REMIT), 2),
        "by_status": {k: dict(v, billed=round(v["billed"], 2), paid=round(v["paid"], 2)) for k, v in sorted(by_status.items())},
        "by_payer": {k: dict(v, billed=round(v["billed"], 2), paid=round(v["paid"], 2)) for k, v in sorted(by_payer.items())},
    }


def write_report(results: list, path: str) -> None:
    fields = ["claim_id", "patient_id", "payer", "cpt", "units", "billed", "paid",
              "expected_allowed", "contractual_adj", "patient_resp", "balance",
              "remit_count", "status", "carcs", "reason"]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for r in results:
            writer.writerow({k: r[k] for k in fields})
