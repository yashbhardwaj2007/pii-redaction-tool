"""
fake_generator.py
------------------
Turns a detected real PII value into a plausible fake replacement, and
makes sure the SAME real value always maps to the SAME fake value
everywhere it appears in the document (e.g. every mention of
"Rashi Patil" becomes the same fake name, so the redacted document stays
internally consistent and readable).

Design choices worth calling out (see README for the full list):
  * Real -> fake mappings live only in memory for the duration of a run.
    They are NOT written to disk unless the caller explicitly opts in
    (main.py --save-mapping), because persisting that map would itself
    be a new real-PII-linkage artifact -- the opposite of the assignment's
    goal.
  * Fake emails always use the @example.com domain (IANA-reserved for
    documentation/testing, RFC 2606) instead of a random real-looking
    domain, so nothing generated here can collide with a real mailbox.
  * Where a fake value's format matters for downstream readability
    (phone numbers, card numbers, PAN, dates), the generator preserves
    the *shape* of the original (length, separators, prefixes) rather
    than emitting something structurally different.
"""

from __future__ import annotations

import hashlib
import random
import re
import difflib

from faker import Faker
from .detectors import (
    FULL_NAME, EMAIL, PHONE, COMPANY, ADDRESS, SSN, CREDIT_CARD,
    DOB, IP_ADDRESS, PAN, AADHAAR,
)

_MONTHS = [
    "January", "February", "March", "April", "May", "June", "July",
    "August", "September", "October", "November", "December",
]


def _seed_for(pii_type: str, value: str) -> int:
    digest = hashlib.md5(f"{pii_type}:{value.strip().lower()}".encode()).hexdigest()
    return int(digest, 16) % (2**31)


def _rng_for(pii_type: str, value: str) -> random.Random:
    return random.Random(_seed_for(pii_type, value))


class FakeValueMapper:
    """Stateful, per-run mapper. One instance per document."""

    def __init__(self):
        self._cache: dict[tuple[str, str], str] = {}
        self._name_parts: dict[str, tuple[str, str]] = {}  # normalized real name -> (fake_first, fake_last)

    def get_fake(self, pii_type: str, real_value: str) -> str:
        key = (pii_type, real_value.strip().lower())
        if key in self._cache:
            return self._cache[key]

        generator = _GENERATORS.get(pii_type, _generic_mask)
        fake_value = generator(self, real_value)
        self._cache[key] = fake_value
        return fake_value

    # -- helpers used by generators that need to link related fields -----
    def register_name(self, real_name: str, fake_first: str, fake_last: str):
        self._name_parts[real_name.strip().lower()] = (fake_first, fake_last)

    def lookup_name_parts(self, real_name_fragment: str):
        frag = real_name_fragment.strip().lower()
        if not frag:
            return None
        best_match, best_score = None, 0.0
        for real_name, parts in self._name_parts.items():
            if frag in real_name or real_name in frag:
                return parts
            score = difflib.SequenceMatcher(None, frag, real_name).ratio()
            if score > best_score:
                best_match, best_score = parts, score
        # Tolerate minor typos (e.g. "rashhi.patil" vs "Rashi Patil" --
        # taken from the assignment brief's own example email) without
        # over-matching unrelated names.
        return best_match if best_score >= 0.8 else None

    def mapping_table(self) -> dict:
        """Real -> fake pairs recorded this run (for optional audit export)."""
        return {f"[{t}] {orig}": fake for (t, orig), fake in self._cache.items()}


# ---------------------------------------------------------------------------
# Per-type generators. Each takes (mapper, real_value) -> fake_value.
# ---------------------------------------------------------------------------

def _gen_full_name(mapper: FakeValueMapper, real_value: str) -> str:
    rng = _rng_for(FULL_NAME, real_value)
    fake = Faker()
    fake.seed_instance(_seed_for(FULL_NAME, real_value))
    first, last = fake.first_name(), fake.last_name()
    mapper.register_name(real_value, first, last)
    return f"{first} {last}"


def _gen_email(mapper: FakeValueMapper, real_value: str) -> str:
    local_part = real_value.split("@")[0]
    linked = mapper.lookup_name_parts(local_part.replace(".", " "))
    if linked:
        first, last = linked
    else:
        fake = Faker()
        fake.seed_instance(_seed_for(EMAIL, real_value))
        first, last = fake.first_name(), fake.last_name()
    return f"{first}.{last}@example.com".lower()


def _gen_phone(mapper: FakeValueMapper, real_value: str) -> str:
    rng = _rng_for(PHONE, real_value)
    has_plus91 = bool(re.match(r"\s*\+91", real_value))
    digits_only = re.sub(r"\D", "", real_value)
    local = digits_only[-10:] if len(digits_only) >= 10 else digits_only
    first_digit = str(rng.choice([6, 7, 8, 9]))
    rest = "".join(str(rng.randint(0, 9)) for _ in range(len(local) - 1))
    new_local = first_digit + rest
    return f"+91 {new_local}" if has_plus91 else new_local


def _gen_company(mapper: FakeValueMapper, real_value: str) -> str:
    fake = Faker()
    fake.seed_instance(_seed_for(COMPANY, real_value))
    suffix = "Private Limited" if "private limited" in real_value.lower() or "pvt" in real_value.lower() else (
        "Limited" if "limited" in real_value.lower() or real_value.lower().endswith(" ltd") else ""
    )
    name = fake.company().split(" and ")[0].split(",")[0]
    name = re.sub(r"\b(LLC|Inc|Ltd|Group|PLC)\b\.?", "", name).strip()
    return f"{name} {suffix}".strip() if suffix else name


def _gen_address(mapper: FakeValueMapper, real_value: str) -> str:
    rng = _rng_for(ADDRESS, real_value)
    fake = Faker()
    fake.seed_instance(_seed_for(ADDRESS, real_value))
    pin = "".join(str(rng.randint(0, 9)) for _ in range(6))
    return f"{fake.street_address()}, {fake.city()} - {pin}"


def _gen_ssn(mapper: FakeValueMapper, real_value: str) -> str:
    rng = _rng_for(SSN, real_value)
    return f"{rng.randint(100,999):03d}-{rng.randint(10,99):02d}-{rng.randint(1000,9999):04d}"


def _gen_pan(mapper: FakeValueMapper, real_value: str) -> str:
    rng = _rng_for(PAN, real_value)
    letters1 = "".join(rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(5))
    digits = "".join(str(rng.randint(0, 9)) for _ in range(4))
    letter2 = rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    return f"{letters1}{digits}{letter2}"


def _gen_aadhaar(mapper: FakeValueMapper, real_value: str) -> str:
    rng = _rng_for(AADHAAR, real_value)
    sep = "-" if "-" in real_value else " "
    groups = ["".join(str(rng.randint(0, 9)) for _ in range(4)) for _ in range(3)]
    return sep.join(groups)


def _gen_credit_card(mapper: FakeValueMapper, real_value: str) -> str:
    rng = _rng_for(CREDIT_CARD, real_value)
    digits = re.sub(r"[ -]", "", real_value)
    sep = " " if " " in real_value else ("-" if "-" in real_value else "")
    new_digits = digits[0] + "".join(str(rng.randint(0, 9)) for _ in range(len(digits) - 1))
    if sep:
        chunks = [new_digits[i:i + 4] for i in range(0, len(new_digits), 4)]
        return sep.join(chunks)
    return new_digits


def _gen_dob(mapper: FakeValueMapper, real_value: str) -> str:
    rng = _rng_for(DOB, real_value)
    day = rng.randint(1, 28)
    month = rng.randint(1, 12)
    year = rng.randint(1955, 2000)
    if "/" in real_value:
        return f"{day:02d}/{month:02d}/{year}"
    if "-" in real_value and real_value[0].isdigit():
        return f"{day:02d}-{month:02d}-{year}"
    if any(m in real_value for m in _MONTHS):
        month_name = _MONTHS[month - 1]
        if real_value[0].isdigit():
            return f"{day} {month_name} {year}"
        return f"{month_name} {day}, {year}"
    return f"{day:02d}/{month:02d}/{year}"


def _gen_ip(mapper: FakeValueMapper, real_value: str) -> str:
    rng = _rng_for(IP_ADDRESS, real_value)
    return ".".join(str(rng.randint(1, 254)) for _ in range(4))


def _generic_mask(mapper: FakeValueMapper, real_value: str) -> str:
    return "[REDACTED]"


_GENERATORS = {
    FULL_NAME: _gen_full_name,
    EMAIL: _gen_email,
    PHONE: _gen_phone,
    COMPANY: _gen_company,
    ADDRESS: _gen_address,
    SSN: _gen_ssn,
    PAN: _gen_pan,
    AADHAAR: _gen_aadhaar,
    CREDIT_CARD: _gen_credit_card,
    DOB: _gen_dob,
    IP_ADDRESS: _gen_ip,
}
