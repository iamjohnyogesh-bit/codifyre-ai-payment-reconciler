"""Reference data: CARC adjustment codes and sample payer contract rates."""

# Minimal CARC decode table (CMS X12 Claim Adjustment Reason Codes), the
# ones a posting team sees every day.
CARC = {
    "1": "Deductible amount",
    "2": "Coinsurance amount",
    "3": "Co-payment amount",
    "4": "Procedure code inconsistent with modifier",
    "16": "Claim lacks information needed for adjudication",
    "18": "Exact duplicate claim/service",
    "22": "Coordination of benefits",
    "29": "Time limit for filing expired",
    "45": "Charge exceeds fee schedule/contracted amount",
    "50": "Non-covered service (not a medical necessity)",
    "96": "Non-covered charge(s)",
    "97": "Benefit included in another service allowance",
    "109": "Claim not covered by this payer (wrong payer)",
    "151": "Information submitted does not support this level of service",
    "197": "Precertification/authorization absent",
    "204": "Service not covered under patient's current benefit plan",
    "A1": "Claim denied charges",
    "B1": "Non-covered visits",
}

# CARC groups that normally move the amount to patient responsibility.
PATIENT_RESP_CARC = {"1", "2", "3"}

# Sample payer contract rates: the fraction of billed charge the payer is
# contractually expected to allow. Real shops load these from their contract
# management system.
PAYER_CONTRACT_RATES = {
    "AETNA": 0.72,
    "BCBS": 0.78,
    "UHC": 0.75,
    "CIGNA": 0.70,
    "MEDICARE": 0.62,
}
DEFAULT_CONTRACT_RATE = 0.70

# A claim counts as underpaid when actual allowed falls below expected by
# more than this many dollars (ignores rounding noise).
VARIANCE_TOLERANCE = 1.00


def decode_carc(code: str) -> str:
    return CARC.get(code.strip(), "Unknown reason code")
