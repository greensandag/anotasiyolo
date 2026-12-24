"""Kesesuaian dua kali pelabelan pada gambar yang sama."""

import random
from collections import Counter

from .tracking import iou

MATCH_IOU = 0.5
RESAMPLES = 2000


def _rect(box: dict):
    return box["x"], box["y"], box["w"], box["h"]


def match(first: list[dict], second: list[dict], minimum: float = MATCH_IOU) -> list[tuple[int, int, float]]:
    """Pasangkan box satu lawan satu, dimulai dari yang paling berhimpit, tanpa melihat kelasnya."""
    pairs = sorted(
        ((iou(_rect(a), _rect(b)), i, j) for i, a in enumerate(first) for j, b in enumerate(second)),
        reverse=True,
    )
    used_first, used_second, result = set(), set(), []
    for overlap, i, j in pairs:
        if overlap < minimum:
            break
        if i not in used_first and j not in used_second:
            used_first.add(i)
            used_second.add(j)
            result.append((i, j, overlap))
    return result


def compare(first: list[dict], second: list[dict]) -> dict:
    """Bandingkan satu gambar. Box yang ditandai ragu di salah satu pihak tidak dihitung."""
    pairs = match(first, second)
    matched, overlaps, classes, skip_first, skip_second = 0, [], [], set(), set()
    for i, j, overlap in pairs:
        if first[i].get("uncertain") or second[j].get("uncertain"):
            skip_first.add(i)
            skip_second.add(j)
            continue
        matched += 1
        overlaps.append(overlap)
        classes.append((first[i]["class_id"], second[j]["class_id"]))
    paired_first, paired_second = {i for i, _, _ in pairs}, {j for _, j, _ in pairs}
    only_first = sum(i not in paired_first and not a.get("uncertain") for i, a in enumerate(first))
    only_second = sum(j not in paired_second and not b.get("uncertain") for j, b in enumerate(second))
    return {
        "matched": matched, "only_first": only_first, "only_second": only_second,
        "overlaps": overlaps, "classes": classes,
    }


def f1(results: list[dict]) -> float | None:
    matched = sum(r["matched"] for r in results)
    missed = sum(r["only_first"] + r["only_second"] for r in results)
    return 2 * matched / (2 * matched + missed) if matched + missed else None


def interval(results: list[dict]) -> tuple[float, float] | None:
    """Selang kepercayaan 95% untuk F1, dengan bootstrap per gambar."""
    if len(results) < 2 or f1(results) is None:
        return None
    rng = random.Random(0)
    values = sorted(
        value for _ in range(RESAMPLES)
        if (value := f1(rng.choices(results, k=len(results)))) is not None
    )
    return values[int(0.025 * len(values))], values[int(0.975 * len(values)) - 1]


def kappa(pairs: list[tuple[int, int]]) -> float | None:
    """Cohen's kappa untuk kelas. None jika hanya satu kelas yang muncul."""
    if not pairs:
        return None
    first, second = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    if len(first | second) < 2:
        return None
    observed = sum(a == b for a, b in pairs) / len(pairs)
    expected = sum(first[c] * second[c] for c in first) / len(pairs) ** 2
    return (observed - expected) / (1 - expected) if expected < 1 else None


def summarize(results: list[dict]) -> dict:
    overlaps = [value for r in results for value in r["overlaps"]]
    classes = [pair for r in results for pair in r["classes"]]
    return {
        "images": len(results),
        "matched": sum(r["matched"] for r in results),
        "only_first": sum(r["only_first"] for r in results),
        "only_second": sum(r["only_second"] for r in results),
        "f1": f1(results), "interval": interval(results),
        "mean_iou": sum(overlaps) / len(overlaps) if overlaps else None,
        "class_agreement": sum(a == b for a, b in classes) / len(classes) if classes else None,
        "kappa": kappa(classes),
    }
