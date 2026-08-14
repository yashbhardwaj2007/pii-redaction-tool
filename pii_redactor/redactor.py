"""
redactor.py
-----------
Ties detectors.py and fake_generator.py together: detect entities, then
replace each span with its consistent fake value. Replacement happens
from the end of the string backwards so earlier character offsets stay
valid as we go.
"""

from __future__ import annotations

from dataclasses import dataclass

from .detectors import detect_all, Entity
from .fake_generator import FakeValueMapper


@dataclass
class RedactionResult:
    redacted_text: str
    entities: list[Entity]
    mapper: FakeValueMapper
    counts_by_type: dict[str, int]


def redact_document(text: str, whitelist: set[str] | None = None) -> RedactionResult:
    entities = detect_all(text, whitelist=whitelist)
    mapper = FakeValueMapper()

    # Two phases, deliberately not combined:
    #   1. Generate every fake value first, with FULL_NAME entities
    #      processed before everything else. This matters because
    #      EMAIL's generator tries to derive "firstname.lastname" from an
    #      already-registered person name -- if we generated-and-spliced
    #      in a single reverse-position pass (needed for safe string
    #      splicing, see phase 2), an email appearing *after* its
    #      matching name in the document would be generated before that
    #      name had been registered, and the link would silently fail.
    #   2. Splice the text from the end backwards so earlier offsets
    #      stay valid as replacements change the string length.
    from .detectors import FULL_NAME
    for e in entities:
        if e.type == FULL_NAME:
            mapper.get_fake(e.type, e.text)
    for e in entities:
        mapper.get_fake(e.type, e.text)

    redacted = text
    for e in sorted(entities, key=lambda e: e.start, reverse=True):
        fake = mapper.get_fake(e.type, e.text)
        redacted = redacted[:e.start] + fake + redacted[e.end:]

    counts: dict[str, int] = {}
    for e in entities:
        counts[e.type] = counts.get(e.type, 0) + 1

    return RedactionResult(
        redacted_text=redacted,
        entities=sorted(entities, key=lambda e: e.start),
        mapper=mapper,
        counts_by_type=counts,
    )
