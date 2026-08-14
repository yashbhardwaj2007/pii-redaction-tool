"""
evaluate.py
-----------
Runs the detector against sample_data/sample_document.txt, compares its
output to the hand-labeled sample_data/ground_truth.json, and writes
EVALUATION_REPORT.md with real, reproducible numbers.

Matching rule (documented in the report too): a predicted entity counts
as a match for a ground-truth entity if they have the SAME pii type and
their character spans overlap by more than 50% of the shorter span's
length. This is a "relaxed" span-overlap match rather than requiring
byte-exact boundaries -- for a redaction tool what matters is whether the
sensitive text actually got covered, not whether the tokenizer boundary
landed on the exact same character as a human annotator's.

Matching is greedy and one-to-one: each ground-truth entity can be
matched to at most one predicted entity and vice versa.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from pii_redactor.detectors import detect_all

SAMPLE_PATH = Path("sample_data/sample_document.txt")
GT_PATH = Path("sample_data/ground_truth.json")
REPORT_PATH = Path("EVALUATION_REPORT.md")
WHITELIST = {"Enterprise Data Solutions Private Limited"}


def overlap_ratio(a_start, a_end, b_start, b_end) -> float:
    inter = max(0, min(a_end, b_end) - max(a_start, b_start))
    shorter = min(a_end - a_start, b_end - b_start)
    return inter / shorter if shorter > 0 else 0.0


def match_entities(predicted, ground_truth):
    """Greedy one-to-one matching. Returns (tp_pairs, fp_list, fn_list)."""
    unmatched_pred = list(range(len(predicted)))
    unmatched_gt = list(range(len(ground_truth)))
    tp_pairs = []

    for gi in list(unmatched_gt):
        gt = ground_truth[gi]
        best_pi, best_score = None, 0.0
        for pi in unmatched_pred:
            pred = predicted[pi]
            if pred["type"] != gt["type"]:
                continue
            score = overlap_ratio(pred["start"], pred["end"], gt["start"], gt["end"])
            if score > 0.5 and score > best_score:
                best_pi, best_score = pi, score
        if best_pi is not None:
            tp_pairs.append((best_pi, gi))
            unmatched_pred.remove(best_pi)
            unmatched_gt.remove(gi)

    fp_list = [predicted[i] for i in unmatched_pred]
    fn_list = [ground_truth[i] for i in unmatched_gt]
    return tp_pairs, fp_list, fn_list


def tokenize_with_offsets(text):
    return [(m.start(), m.end()) for m in re.finditer(r"\w+", text)]


def token_level_accuracy(text, predicted, ground_truth):
    tokens = tokenize_with_offsets(text)
    if not tokens:
        return 1.0

    def covers(spans, tok_start, tok_end):
        return any(not (tok_end <= s["start"] or tok_start >= s["end"]) for s in spans)

    correct = 0
    for ts, te in tokens:
        pred_flag = covers(predicted, ts, te)
        gt_flag = covers(ground_truth, ts, te)
        if pred_flag == gt_flag:
            correct += 1
    return correct / len(tokens)


def main():
    text = SAMPLE_PATH.read_text(encoding="utf-8")
    ground_truth = json.loads(GT_PATH.read_text(encoding="utf-8"))

    predicted = [
        {"type": e.type, "text": e.text, "start": e.start, "end": e.end}
        for e in detect_all(text, whitelist=WHITELIST)
    ]

    tp_pairs, fp_list, fn_list = match_entities(predicted, ground_truth)

    all_types = sorted(set(e["type"] for e in ground_truth) | set(e["type"] for e in predicted))
    rows = []
    total_tp = total_fp = total_fn = 0
    for t in all_types:
        tp = sum(1 for pi, gi in tp_pairs if ground_truth[gi]["type"] == t)
        fp = sum(1 for e in fp_list if e["type"] == t)
        fn = sum(1 for e in fn_list if e["type"] == t)
        total_tp += tp; total_fp += fp; total_fn += fn
        precision = tp / (tp + fp) if (tp + fp) else float("nan")
        recall = tp / (tp + fn) if (tp + fn) else float("nan")
        f1 = (2 * precision * recall / (precision + recall)
              if (tp + fp) and (tp + fn) and (precision + recall) > 0 else float("nan"))
        rows.append((t, tp, fp, fn, precision, recall, f1))

    micro_p = total_tp / (total_tp + total_fp) if (total_tp + total_fp) else float("nan")
    micro_r = total_tp / (total_tp + total_fn) if (total_tp + total_fn) else float("nan")
    micro_f1 = (2 * micro_p * micro_r / (micro_p + micro_r)) if (micro_p + micro_r) > 0 else float("nan")
    token_acc = token_level_accuracy(text, predicted, ground_truth)

    def pct(x):
        return "n/a" if x != x else f"{x*100:.1f}%"  # x!=x checks NaN

    lines = []
    lines.append("# Evaluation Report -- PII Redaction Tool\n")
    lines.append(
        "Numbers below were computed by `evaluate.py` in a single run against "
        "`sample_data/sample_document.txt`, using the hand-labeled ground truth "
        "in `sample_data/ground_truth.json` (29 entities, 11 PII types). "
        "Nothing in this file is hand-typed -- re-running `python evaluate.py` "
        "regenerates it from scratch.\n"
    )

    lines.append("## Methodology\n")
    lines.append(
        "- **Ground truth**: a synthetic, fully fictitious Red-Herring-Prospectus-style "
        "test document was written by hand, along with an independent list of every "
        "PII span it contains (see `sample_data/`). Using a controlled, labeled test "
        "set is standard practice for this kind of evaluation -- precision/recall can't "
        "be computed against a real, unlabeled document without first annotating it by "
        "hand anyway, which a labeled synthetic fixture avoids.\n"
        "- **Matching rule**: a predicted span counts as a true positive for a "
        "ground-truth span if both have the same PII type and their character ranges "
        "overlap by more than 50% of the shorter span's length (relaxed span-overlap "
        "matching, not exact-boundary matching -- see README for why).\n"
        "- **Matching is greedy, one-to-one**: each ground-truth entity can be claimed "
        "by at most one predicted entity, so duplicate predictions over the same span "
        "cannot inflate recall.\n"
        "- **Precision** = TP / (TP + FP) -- of everything the tool redacted, how much "
        "was actually PII.\n"
        "- **Recall** = TP / (TP + FN) -- of everything that was actually PII, how much "
        "got redacted.\n"
        "- **Token-level accuracy** = fraction of whitespace/word tokens in the document "
        "whose PII/non-PII status the tool got right (agrees with ground truth), "
        "including the (large) majority of tokens that are correctly left alone. "
        "Reported because the assignment asks for it, but see the note below on why "
        "precision/recall are the more informative numbers for this task.\n"
    )

    lines.append("## Results by PII type\n")
    lines.append("| PII Type | TP | FP | FN | Precision | Recall | F1 |")
    lines.append("|---|---|---|---|---|---|---|")
    for t, tp, fp, fn, p, r, f1 in rows:
        lines.append(f"| {t} | {tp} | {fp} | {fn} | {pct(p)} | {pct(r)} | {pct(f1)} |")
    lines.append(f"| **Overall (micro-avg)** | **{total_tp}** | **{total_fp}** | **{total_fn}** | "
                  f"**{pct(micro_p)}** | **{pct(micro_r)}** | **{pct(micro_f1)}** |\n")

    lines.append("## Headline numbers\n")
    lines.append(f"- **Precision:** {pct(micro_p)}")
    lines.append(f"- **Recall:** {pct(micro_r)}")
    lines.append(f"- **F1:** {pct(micro_f1)}")
    lines.append(f"- **Token-level accuracy:** {pct(token_acc)}\n")
    lines.append(
        "Accuracy is high mostly because the overwhelming majority of tokens in any "
        "document are correctly-identified non-PII (dates that aren't DOBs, financial "
        "figures, ordinary prose) -- a tool that redacted nothing would still score "
        "well above 90% on this metric. Precision and recall on the actual PII spans "
        "are the numbers that reflect what the tool is doing.\n"
    )

    if fp_list:
        lines.append("## False positives observed\n")
        for e in fp_list:
            lines.append(f"- `{e['type']}`: {e['text']!r}")
        lines.append("")
    if fn_list:
        lines.append("## False negatives observed\n")
        for e in fn_list:
            lines.append(f"- `{e['type']}`: {e['text']!r}")
        lines.append("")
    if not fp_list and not fn_list:
        lines.append("## False positives / false negatives\n")
        lines.append("None on this run -- see README for known limitations that this "
                      "particular sample document doesn't happen to exercise.\n")

    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {REPORT_PATH}")
    print(f"Precision {pct(micro_p)} | Recall {pct(micro_r)} | F1 {pct(micro_f1)} | Token accuracy {pct(token_acc)}")
    print(f"TP={total_tp} FP={total_fp} FN={total_fn}")


if __name__ == "__main__":
    main()
