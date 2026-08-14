# Evaluation Report -- PII Redaction Tool

Numbers below were computed by `evaluate.py` in a single run against `sample_data/sample_document.txt`, using the hand-labeled ground truth in `sample_data/ground_truth.json` (29 entities, 11 PII types). Nothing in this file is hand-typed -- re-running `python evaluate.py` regenerates it from scratch.

## Methodology

- **Ground truth**: a synthetic, fully fictitious Red-Herring-Prospectus-style test document was written by hand, along with an independent list of every PII span it contains (see `sample_data/`). Using a controlled, labeled test set is standard practice for this kind of evaluation -- precision/recall can't be computed against a real, unlabeled document without first annotating it by hand anyway, which a labeled synthetic fixture avoids.
- **Matching rule**: a predicted span counts as a true positive for a ground-truth span if both have the same PII type and their character ranges overlap by more than 50% of the shorter span's length (relaxed span-overlap matching, not exact-boundary matching -- see README for why).
- **Matching is greedy, one-to-one**: each ground-truth entity can be claimed by at most one predicted entity, so duplicate predictions over the same span cannot inflate recall.
- **Precision** = TP / (TP + FP) -- of everything the tool redacted, how much was actually PII.
- **Recall** = TP / (TP + FN) -- of everything that was actually PII, how much got redacted.
- **Token-level accuracy** = fraction of whitespace/word tokens in the document whose PII/non-PII status the tool got right (agrees with ground truth), including the (large) majority of tokens that are correctly left alone. Reported because the assignment asks for it, but see the note below on why precision/recall are the more informative numbers for this task.

## Results by PII type

| PII Type | TP | FP | FN | Precision | Recall | F1 |
|---|---|---|---|---|---|---|
| AADHAAR | 1 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| ADDRESS | 4 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| COMPANY | 4 | 2 | 0 | 66.7% | 100.0% | 80.0% |
| CREDIT_CARD | 2 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| DOB | 2 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| EMAIL | 2 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| FULL_NAME | 6 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| IP_ADDRESS | 2 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| PAN | 2 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| PHONE | 3 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| SSN | 1 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| **Overall (micro-avg)** | **29** | **2** | **0** | **93.5%** | **100.0%** | **96.7%** |

## Headline numbers

- **Precision:** 93.5%
- **Recall:** 100.0%
- **F1:** 96.7%
- **Token-level accuracy:** 98.6%

Accuracy is high mostly because the overwhelming majority of tokens in any document are correctly-identified non-PII (dates that aren't DOBs, financial figures, ordinary prose) -- a tool that redacted nothing would still score well above 90% on this metric. Precision and recall on the actual PII spans are the numbers that reflect what the tool is doing.

## False positives observed

- `COMPANY`: 'Chartered Accountants'
- `COMPANY`: 'ACCESS LOG (INTERNAL USE'
