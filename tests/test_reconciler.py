import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from payment_reconciler.data import decode_carc
from payment_reconciler.reconciler import (
    DUP, MATCHED, NO_REMIT, OVERPAID, UNDERPAID, VARIANCE,
    load_claims, load_remittances, reconcile, summarize, write_report,
)
from payment_reconciler.dashboard import render_dashboard


def claim(**kw):
    base = {"line_no": 2, "claim_id": "C1", "patient_id": "P1", "payer": "BCBS",
            "cpt": "99213", "units": 1, "billed": 100.0}
    base.update(kw)
    return base


def remit_row(cid, remit="R1", paid=78.0, carc="45", adj=22.0, pr=0.0):
    return {"remit_id": remit, "claim_id": cid, "check_number": "EFT1",
            "pay_date": "2026-09-15", "paid": paid,
            "adjustments": [{"carc": carc, "desc": decode_carc(carc), "amount": adj, "patient_resp": pr}] if carc else [],
            "remits": {remit}, "paid_by_remit": {remit: paid}, "total_paid": paid}


class TestData(unittest.TestCase):
    def test_carc_decode_known(self):
        self.assertIn("fee schedule", decode_carc("45"))
        self.assertIn("Deductible", decode_carc("1"))

    def test_carc_decode_unknown(self):
        self.assertEqual(decode_carc("9999"), "Unknown reason code")


class TestReconcile(unittest.TestCase):
    def test_matched(self):
        res = reconcile([claim()], {"C1": remit_row("C1")})
        self.assertEqual(res[0]["status"], MATCHED)
        self.assertEqual(res[0]["balance"], 0.0)

    def test_matched_with_patient_resp(self):
        # billed 100, allowed 78, PR 8, paid 70, contractual 22
        r = {"remits": {"R1"}, "paid_by_remit": {"R1": 70.0}, "total_paid": 70.0,
             "adjustments": [
                 {"carc": "45", "desc": "", "amount": 22.0, "patient_resp": 0.0},
                 {"carc": "2", "desc": "", "amount": 0.0, "patient_resp": 8.0},
             ]}
        res = reconcile([claim()], {"C1": r})
        self.assertEqual(res[0]["status"], MATCHED)
        self.assertEqual(res[0]["patient_resp"], 8.0)

    def test_no_remittance(self):
        res = reconcile([claim()], {})
        self.assertEqual(res[0]["status"], NO_REMIT)
        self.assertEqual(res[0]["balance"], 100.0)

    def test_underpaid(self):
        # BCBS contract 78% of billed; payer allows only 50
        r = {"remits": {"R1"}, "paid_by_remit": {"R1": 50.0}, "total_paid": 50.0,
             "adjustments": [{"carc": "45", "desc": "", "amount": 50.0, "patient_resp": 0.0}]}
        res = reconcile([claim()], {"C1": r})
        self.assertEqual(res[0]["status"], UNDERPAID)

    def test_overpaid(self):
        res = reconcile([claim()], {"C1": remit_row("C1", paid=120.0, adj=0.0)})
        self.assertEqual(res[0]["status"], OVERPAID)

    def test_duplicate_payment(self):
        r = {"remits": {"R1", "R2"}, "paid_by_remit": {"R1": 78.0, "R2": 78.0}, "total_paid": 156.0,
             "adjustments": [{"carc": "45", "desc": "", "amount": 22.0, "patient_resp": 0.0},
                             {"carc": "18", "desc": "", "amount": 0.0, "patient_resp": 0.0}]}
        res = reconcile([claim()], {"C1": r})
        self.assertEqual(res[0]["status"], DUP)

    def test_posting_variance(self):
        # paid 78 but no contractual adjustment recorded -> 22 unaccounted
        r = {"remits": {"R1"}, "paid_by_remit": {"R1": 78.0}, "total_paid": 78.0,
             "adjustments": []}
        res = reconcile([claim()], {"C1": r})
        self.assertEqual(res[0]["status"], VARIANCE)
        self.assertEqual(res[0]["balance"], 22.0)

    def test_pr_amount_column_counts(self):
        # PR as adjustment amount with no patient_resp column
        r = {"remits": {"R1"}, "paid_by_remit": {"R1": 70.0}, "total_paid": 70.0,
             "adjustments": [
                 {"carc": "45", "desc": "", "amount": 22.0, "patient_resp": 0.0},
                 {"carc": "1", "desc": "", "amount": 8.0, "patient_resp": 0.0},
             ]}
        res = reconcile([claim()], {"C1": r})
        self.assertEqual(res[0]["status"], MATCHED)
        self.assertEqual(res[0]["patient_resp"], 8.0)


class TestFiles(unittest.TestCase):
    def test_claims_missing_column(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "bad.csv")
            with open(p, "w") as fh:
                fh.write("claim_id,payer\nC1,BCBS\n")
            with self.assertRaises(ValueError):
                load_claims(p)

    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            cp = os.path.join(td, "claims.csv")
            with open(cp, "w") as fh:
                fh.write("claim_id,patient_id,payer,cpt,units,billed\nC1,P1,bcbs,99213,1,100.00\nC2,P2,aetna,85025,1,60.00\n")
            rp = os.path.join(td, "remits.csv")
            with open(rp, "w") as fh:
                fh.write("remit_id,claim_id,payer,check_number,pay_date,paid,carc_code,adj_amount,patient_resp\n")
                fh.write("R1,C1,BCBS,EFT1,2026-09-15,78.00,45,22.00,0\n")
            claims = load_claims(cp)
            self.assertEqual(claims[0]["payer"], "BCBS")  # upper-cased
            remits = load_remittances(rp)
            res = reconcile(claims, remits)
            self.assertEqual(res[0]["status"], MATCHED)
            self.assertEqual(res[1]["status"], NO_REMIT)
            out = os.path.join(td, "report.csv")
            write_report(res, out)
            with open(out) as fh:
                self.assertEqual(len(fh.readlines()), 3)  # header + 2 rows

    def test_summarize(self):
        res = reconcile([claim(claim_id="C1"), claim(claim_id="C2", billed=200.0)],
                        {"C1": remit_row("C1")})
        s = summarize(res)
        self.assertEqual(s["total_claims"], 2)
        self.assertEqual(s["flagged_claims"], 1)
        self.assertEqual(s["total_billed"], 300.0)
        self.assertEqual(s["total_paid"], 78.0)
        self.assertEqual(s["open_ar"], 200.0)


class TestDashboard(unittest.TestCase):
    def test_renders(self):
        res = reconcile([claim(claim_id="C1"), claim(claim_id="C2", billed=200.0)],
                        {"C1": remit_row("C1")})
        page = render_dashboard(res, summarize(res), source_name="sample_claims.csv")
        self.assertIn("Codifyre AI", page)
        self.assertIn("theme-toggle", page)
        self.assertIn("C2", page)          # flagged row present
        self.assertIn("NO REMIT", page)


if __name__ == "__main__":
    unittest.main()
