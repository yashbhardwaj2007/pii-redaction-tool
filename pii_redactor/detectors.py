"""
detectors.py
------------
All PII *detection* logic lives here. Nothing in this file mutates or
redacts text -- it only finds spans and labels them. That separation is
what makes the tool easy to extend (see README "How to extend").

To add a new PII type:
    1. Write a function `find_<type>(text) -> list[Entity]`
    2. Register it in `REGEX_DETECTORS` (or call it explicitly in
       `detect_all` if it needs spaCy/context that the others don't)
    3. Add a fake-value generator for it in fake_generator.py
That's it -- detect_all(), the overlap resolver, and the CLI all pick
it up automatically.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


# ---------------------------------------------------------------------------
# PII type constants
# ---------------------------------------------------------------------------
FULL_NAME = "FULL_NAME"
EMAIL = "EMAIL"
PHONE = "PHONE"
COMPANY = "COMPANY"
ADDRESS = "ADDRESS"
SSN = "SSN"
CREDIT_CARD = "CREDIT_CARD"
DOB = "DOB"
IP_ADDRESS = "IP_ADDRESS"
PAN = "PAN"                # India: Permanent Account Number (bonus, see README)
AADHAAR = "AADHAAR"        # India: Aadhaar number (bonus, see README)

# Priority used when two detected spans overlap -- lower number wins.
# Highly-distinctive, low-ambiguity formats are trusted over broad ones.
TYPE_PRIORITY = [
    SSN, PAN, AADHAAR, DOB, CREDIT_CARD, EMAIL, IP_ADDRESS, PHONE,
    ADDRESS, FULL_NAME, COMPANY,
]


@dataclass
class Entity:
    type: str
    text: str
    start: int
    end: int

    def __repr__(self):
        return f"Entity({self.type}, {self.text!r}, {self.start}-{self.end})"


# ---------------------------------------------------------------------------
# Structured / regex detectors
# ---------------------------------------------------------------------------

_EMAIL_RE = re.compile(
    r"\b[A-Za-z0-9](?:[A-Za-z0-9._%+-]*[A-Za-z0-9])?@"
    r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,}\b"
)

# Shared/role-based inboxes are conventionally not treated as *personal*
# PII (analogous to the assignment's own Order/Ticket-number example).
# This is a stated, deliberate choice -- see README -- not an oversight.
_ROLE_BASED_LOCAL_PARTS = {
    "helpdesk", "info", "support", "admin", "sales", "contact", "noreply",
    "no-reply", "hr", "careers", "press", "media", "compliance", "grievance",
    "investors", "webmaster", "office",
}

# Indian mobile numbers: optional +91, then a 10-digit number starting 6-9.
# Allows common space/hyphen groupings. Deliberately does NOT match
# landline numbers with STD codes (e.g. 011-23456789) -- see README limitations.
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{2}[\s-]?\d{3}[\s-]?\d{4}(?!\d)"
)

_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")

_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")

# Must be exactly 3 groups of 4 -- guarded on both sides so it doesn't
# partially match inside a longer digit-group sequence (e.g. a 16-digit
# reference number formatted the same way).
_AADHAAR_RE = re.compile(
    r"(?<!\d{4}[\s-])(?<!\d)\d{4}[\s-]\d{4}[\s-]\d{4}(?!\d)(?![\s-]\d{4})"
)

# Broad candidate net for card numbers; Luhn check below does the real
# precision work (this directly targets the "Order/Ticket number" false
# positive risk called out in the assignment).
_CARD_CANDIDATE_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")

_IP_RE = re.compile(
    r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b"
)

_MONTHS = (
    "January|February|March|April|May|June|July|"
    "August|September|October|November|December"
)
_DATE_RE = re.compile(
    rf"\b(?:\d{{1,2}}[/-]\d{{1,2}}[/-]\d{{2,4}}"
    rf"|\d{{1,2}}\s+(?:{_MONTHS})\s+\d{{4}}"
    rf"|(?:{_MONTHS})\s+\d{{1,2}},?\s+\d{{4}})\b"
)
_DOB_CONTEXT_RE = re.compile(
    r"(?:date of birth|d\.?o\.?b\.?|born on|born)", re.IGNORECASE
)

_ADDRESS_KEYWORDS = [
    "Registered Office", "Regd. Office", "Regd Office", "Corporate Office",
    "resides at", "residing at", "R/o", "Address",
]
_PIN_RE = re.compile(r"\d{6}")

_HONORIFIC_NAME_RE = re.compile(
    r"\b(?:Mr|Mrs|Ms|Dr|Shri|Smt)\.?[ ]+([A-Z][a-z]+(?:[ ]+[A-Z][a-z]+){0,2})\b"
)
_LABELED_NAME_RE = re.compile(
    r"(?:Name|Employee|Officer)[ ]*:[ ]*([A-Z][a-z]+(?:[ ]+[A-Z][a-z]+){1,2})",
)

_COMPANY_SUFFIX_RE = re.compile(
    r"\b(?:[A-Z][A-Za-z&'-]*[ ]+){1,6}"
    r"(?:Private Limited|Pvt\.? Ltd\.?|Limited|Ltd\.?|LLP|Inc\.?|"
    r"Corporation|Corp\.?|& Associates)\b"
)

# Generic corporate-document boilerplate that spaCy's model (trained mostly
# on news/web text) regularly mistags as an organization or person in this
# kind of filing. These are structural phrases, not names -- exclude them
# generically rather than special-casing our own sample text.
_GENERIC_NON_ENTITY_PHRASES = {
    "the company", "our company", "the group", "the firm",
    "corporate office", "registered office", "regd. office",
    "date of birth", "red herring prospectus", "aadhaar", "kyc",
}


def _luhn_valid(digits: str) -> bool:
    """Standard Luhn checksum -- used to tell real-looking card numbers
    apart from arbitrary long digit runs (order numbers, ticket refs, etc.)."""
    total = 0
    parity = len(digits) % 2
    for i, ch in enumerate(digits):
        d = int(ch)
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def find_emails(text: str) -> list[Entity]:
    out = []
    for m in _EMAIL_RE.finditer(text):
        local_part = m.group().split("@")[0].lower()
        if local_part in _ROLE_BASED_LOCAL_PARTS:
            continue
        out.append(Entity(EMAIL, m.group(), m.start(), m.end()))
    return out


def find_phones(text: str) -> list[Entity]:
    return [Entity(PHONE, m.group(), m.start(), m.end()) for m in _PHONE_RE.finditer(text)]


def find_ssns(text: str) -> list[Entity]:
    return [Entity(SSN, m.group(), m.start(), m.end()) for m in _SSN_RE.finditer(text)]


def find_pans(text: str) -> list[Entity]:
    return [Entity(PAN, m.group(), m.start(), m.end()) for m in _PAN_RE.finditer(text)]


def find_aadhaar(text: str) -> list[Entity]:
    return [Entity(AADHAAR, m.group(), m.start(), m.end()) for m in _AADHAAR_RE.finditer(text)]


def find_ip_addresses(text: str) -> list[Entity]:
    return [Entity(IP_ADDRESS, m.group(), m.start(), m.end()) for m in _IP_RE.finditer(text)]


def find_credit_cards(text: str) -> list[Entity]:
    out = []
    for m in _CARD_CANDIDATE_RE.finditer(text):
        raw = m.group()
        digits = re.sub(r"[ -]", "", raw)
        if 13 <= len(digits) <= 19 and _luhn_valid(digits):
            out.append(Entity(CREDIT_CARD, raw, m.start(), m.end()))
    return out


def find_dob(text: str) -> list[Entity]:
    """Only flags dates that sit near an explicit birth-date context keyword.
    Blanket date-redaction was tried and rejected -- prospectus-style
    documents are full of incorporation/filing/meeting dates that are NOT
    PII, and redacting all of them would wreck precision (and usability)."""
    out = []
    for m in _DATE_RE.finditer(text):
        window_start = max(0, m.start() - 40)
        context = text[window_start:m.start()]
        if _DOB_CONTEXT_RE.search(context):
            out.append(Entity(DOB, m.group(), m.start(), m.end()))
    return out


def find_addresses(text: str) -> list[Entity]:
    """Keyword-anchored block capture. This is the weakest-precision
    detector in the toolkit (see README) -- free-form address parsing
    without a trained model is inherently heuristic."""
    out = []
    for kw in _ADDRESS_KEYWORDS:
        for m in re.finditer(re.escape(kw), text):
            tail_start = m.end()
            tail = text[tail_start:tail_start + 160]
            # capture up to end of line, or up to a PIN code + few chars, whichever first
            line_end = tail.find("\n")
            pin_match = _PIN_RE.search(tail)
            if pin_match:
                cut = pin_match.end()
            elif line_end != -1:
                cut = line_end
            else:
                cut = min(len(tail), 120)
            span_text = tail[:cut].lstrip(" :\u2013-")
            span_text = span_text.rstrip(" .")
            if len(span_text) < 5:
                continue
            start = tail_start + (len(tail[:cut]) - len(tail[:cut].lstrip(" :\u2013-")))
            end = start + len(span_text)
            out.append(Entity(ADDRESS, text[start:end], start, end))
    return out


def find_names_regex(text: str) -> list[Entity]:
    """Honorific- and label-anchored names. Runs alongside spaCy NER as a
    high-precision supplement (spaCy sometimes misses names in dense
    legal/financial prose)."""
    out = []
    for m in _HONORIFIC_NAME_RE.finditer(text):
        out.append(Entity(FULL_NAME, m.group(1), m.start(1), m.end(1)))
    for m in _LABELED_NAME_RE.finditer(text):
        out.append(Entity(FULL_NAME, m.group(1), m.start(1), m.end(1)))
    return out


def find_companies_regex(text: str) -> list[Entity]:
    return [Entity(COMPANY, m.group(), m.start(), m.end()) for m in _COMPANY_SUFFIX_RE.finditer(text)]


# ---------------------------------------------------------------------------
# spaCy-backed detectors (names / companies, supplementing the regex ones)
# ---------------------------------------------------------------------------

_NLP = None
_SPACY_AVAILABLE = True


def _get_nlp():
    global _NLP, _SPACY_AVAILABLE
    if _NLP is not None or not _SPACY_AVAILABLE:
        return _NLP
    try:
        import spacy
        _NLP = spacy.load("en_core_web_md")
    except Exception:
        try:
            import spacy
            _NLP = spacy.load("en_core_web_sm")
        except Exception:
            _SPACY_AVAILABLE = False
            _NLP = None
    return _NLP


def _clean_spacy_span(ent) -> tuple[str, int, int] | None:
    """spaCy's small/medium English models weren't trained on dense,
    form-like legal/financial text (ALL-CAPS headers, 'Label: value'
    lines), and it shows: on this document style it occasionally merges
    an entity with the following line, or tags a bare acronym/label
    (PAN, SSN, IP, PII) as a name or company. This applies a few cheap,
    explainable filters rather than pretending the raw model output is
    reliable here -- see README for the false positives this still lets
    through and why we didn't chase every one of them."""
    text, start, end = ent.text, ent.start_char, ent.end_char

    nl = text.find("\n")
    if nl != -1:
        text = text[:nl]
        end = start + nl

    text = text.strip()
    if not text:
        return None
    if text.lower() in _GENERIC_NON_ENTITY_PHRASES:
        return None
    if any(ch.isdigit() for ch in text):
        return None
    if text.isupper() and len(text) <= 4:
        return None
    # re-derive start/end after any leading whitespace was stripped
    start = ent.start_char + ent.text.find(text[0]) if text else start
    end = start + len(text)
    return text, start, end


def find_names_and_companies_spacy(text: str) -> list[Entity]:
    nlp = _get_nlp()
    if nlp is None:
        return []
    out = []
    doc = nlp(text)
    for ent in doc.ents:
        if ent.label_ not in ("PERSON", "ORG"):
            continue
        cleaned = _clean_spacy_span(ent)
        if cleaned is None:
            continue
        clean_text, start, end = cleaned
        pii_type = FULL_NAME if ent.label_ == "PERSON" else COMPANY
        out.append(Entity(pii_type, clean_text, start, end))
    return out


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

REGEX_DETECTORS = [
    find_emails, find_phones, find_ssns, find_pans, find_aadhaar,
    find_ip_addresses, find_credit_cards, find_dob, find_addresses,
    find_names_regex, find_companies_regex,
]


def _resolve_overlaps(entities: list[Entity]) -> list[Entity]:
    """Greedy resolution: sort by type priority then by span length
    (longer/more-specific wins), keep first, drop anything that overlaps
    a span already kept."""
    priority_index = {t: i for i, t in enumerate(TYPE_PRIORITY)}
    ordered = sorted(
        entities,
        key=lambda e: (priority_index.get(e.type, 99), -(e.end - e.start)),
    )
    kept: list[Entity] = []
    occupied: list[tuple[int, int]] = []
    for e in ordered:
        if any(not (e.end <= s or e.start >= en) for s, en in occupied):
            continue
        kept.append(e)
        occupied.append((e.start, e.end))
    return sorted(kept, key=lambda e: e.start)


def detect_all(text: str, whitelist: set[str] | None = None) -> list[Entity]:
    """Run every detector, merge results, drop whitelisted terms, and
    resolve any overlapping spans. Returns entities sorted by position."""
    whitelist = whitelist or set()
    entities: list[Entity] = []
    for fn in REGEX_DETECTORS:
        entities.extend(fn(text))
    entities.extend(find_names_and_companies_spacy(text))

    if whitelist:
        entities = [e for e in entities if e.text.strip() not in whitelist]

    return _resolve_overlaps(entities)
