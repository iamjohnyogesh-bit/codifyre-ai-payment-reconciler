# Codifyre AI - Payment Posting Reconciler

Match what you **billed** (837 claims) against what the payer **paid** (835
remittances) and surface every claim that does not reconcile: underpayments,
duplicate payments, overpayments, missing remittances and posting variances.

Part of the **Codifyre AI** series of small, complete healthcare revenue cycle
tools by Yogesh Ramasubbu.

## What it does

- Joins claims to remittances by `claim_id`, collapsing multi-row adjustments
  (CARC 45 contractual, CARC 1/2/3 patient responsibility) per remit.
- Proves each posting: `paid + contractual + patient responsibility = billed`.
- Compares allowed amount to the payer's contract rate to catch **underpayments**
  even when the posting balances to zero.
- Classifies every claim: `MATCHED`, `UNDERPAID`, `OVERPAID`,
  `DUPLICATE_PAYMENT`, `NO_REMITTANCE`, `POSTING_VARIANCE`.
- Writes a line-level CSV, a JSON summary and a self-contained HTML dashboard
  (dark theme, light toggle) with KPIs, status chart, per-payer table and a
  posting worklist.

Contract rates in `payment_reconciler/data.py` are sample values. Load your own
from your contract management system.

## Quickstart

Python 3.8+, standard library only.

```bash
python gen_sample.py        # sample_claims.csv + sample_remittances.csv
python reconcile.py --claims sample_claims.csv --remits sample_remittances.csv --out out/
```

Output on the bundled sample:

```
Reconciled 60 claims from sample_claims.csv
  Collection rate: 62.9%  ($19,739.95 of $31,380.41 billed)
  Flagged: 18 claims | underpaid value $512.78 | open AR $3,846.33
  DUPLICATE_PAYMENT      2 claims
  MATCHED               42 claims
  NO_REMITTANCE          6 claims
  OVERPAID               3 claims
  POSTING_VARIANCE       1 claims
  UNDERPAID              6 claims
```

Open `out/dashboard.html` in a browser. Sample output is committed in `out/`.

## Input schemas

Claims: `claim_id,patient_id,payer,cpt,units,billed`

Remittances (one row per adjustment):
`remit_id,claim_id,payer,check_number,pay_date,paid,carc_code,adj_amount,patient_resp`

## Tests

```bash
python -m unittest discover -s tests -v
```

14 tests cover every status, patient responsibility handling, CSV load and
report roundtrip, summary math and dashboard rendering.

## Layout

```
payment_reconciler/  data.py (CARC + rates), reconciler.py (engine), dashboard.py
reconcile.py         CLI
gen_sample.py        deterministic sample generator
tests/               unittest suite
out/                 committed sample output
```

## License

MIT - see [LICENSE](LICENSE). Copyright (c) 2026 Yogesh Ramasubbu.
