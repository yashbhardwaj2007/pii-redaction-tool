"""
make_ground_truth.py
---------------------
Builds sample_data/ground_truth.json by searching for known-correct PII
substrings in the sample document and recording every occurrence (via
re.finditer), rather than hand-counting character offsets. This is the
ground truth used by evaluate.py -- it is authored independently of
detectors.py's actual behaviour (i.e. it lists what a human says SHOULD
be redacted, not what the tool happens to find).

Items explicitly left OUT of this list (and why) are documented inline --
they're the precision test cases: ticket/order references, the shared
helpdesk inbox, the issuer's own (whitelisted) name, and a card-shaped
number that fails the Luhn check.
"""
import json
import re
from pathlib import Path

TEXT = Path("sample_data/sample_document.txt").read_text(encoding="utf-8")

# (pii_type, exact substring). Every occurrence of the substring in the
# document is recorded as a separate ground-truth entity.
LABELED = [
    ("FULL_NAME", "Rashi Patil"),
    ("FULL_NAME", "Rohan Dey"),
    ("FULL_NAME", "Anjali Verma"),

    ("EMAIL", "rashhi.patil@gmail.com"),
    ("EMAIL", "rohan.dey@gmail.com"),

    ("PHONE", "+91 9876543210"),
    ("PHONE", "+91 9123456780"),
    ("PHONE", "+91 9988776655"),

    ("COMPANY", "Meridian Trust Bank Limited"),
    ("COMPANY", "Coastal Finance Bank Limited"),
    ("COMPANY", "Sharma & Associates"),
    ("COMPANY", "Nimbus Registry Services Limited"),

    ("ADDRESS", "Plot No. 42, Sector 18, Cyber City, Gurugram, Haryana - 122015"),
    ("ADDRESS", "5th Floor, Tower B, DLF Phase 3, Gurugram, Haryana - 122002"),
    ("ADDRESS", "Flat No. 12B, Green Valley Apartments,\nSector 45, Gurugram, Haryana - 122003"),
    ("ADDRESS", "House\nNo. 7, Palm Meadows, Sector 30, Gurugram, Haryana - 122001"),

    ("DOB", "14/03/1985"),
    ("DOB", "22-07-1988"),

    ("PAN", "AAAPD1234E"),
    ("PAN", "AAAPP5678F"),

    ("AADHAAR", "4521 6789 1023"),

    ("SSN", "123-45-6789"),

    ("CREDIT_CARD", "4539 1488 0343 6467"),
    ("CREDIT_CARD", "5500 0000 0000 0004"),

    ("IP_ADDRESS", "192.168.14.27"),
    ("IP_ADDRESS", "10.45.201.8"),
]

# Deliberately NOT included as PII (precision test cases):
#   "TCK-2024-88213"                 -> internal ticket ref, not PII
#   "ORD-99217743"                   -> internal order ref, not PII
#   "helpdesk@enterprisedata.example"-> shared role-based inbox, not personal PII
#   "1234 5678 9012 3456"            -> card-shaped but fails Luhn; not a real card
#   "Enterprise Data Solutions Private Limited" -> issuer's own name, whitelisted by design
#   "09/11/2011", "18 January 2026"  -> real dates in the doc, but NOT dates of birth

entities = []
for pii_type, substring in LABELED:
    matches = list(re.finditer(re.escape(substring), TEXT))
    if not matches:
        raise SystemExit(f"ERROR: substring not found in sample doc: {pii_type} {substring!r}")
    for m in matches:
        entities.append({
            "type": pii_type,
            "text": substring,
            "start": m.start(),
            "end": m.end(),
        })

entities.sort(key=lambda e: e["start"])

out_path = Path("sample_data/ground_truth.json")
out_path.write_text(json.dumps(entities, indent=2, ensure_ascii=False), encoding="utf-8")
print(f"Wrote {len(entities)} ground-truth entities to {out_path}")
by_type = {}
for e in entities:
    by_type[e["type"]] = by_type.get(e["type"], 0) + 1
for t, c in sorted(by_type.items()):
    print(f"  {t:<14} {c}")
