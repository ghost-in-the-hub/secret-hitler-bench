"""Scores saved game records (the dicts run_game returns, or lines of games.jsonl).

    voting_accuracy   liberals voting no on governments with a fascist in them, yes otherwise
    win_rates         per model, per side
    belief_scores     Brier and log loss of liberals' P(fascist) and P(Hitler)
    ratings           Bradley-Terry strength per model and side, with bootstrap intervals
"""
from __future__ import annotations

import json
import math
import random
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional

import numpy as np

import engine as E

ELO = 400 / math.log(10)      # logit units -> Elo points
CLIP = 0.01                   # probabilities are clipped to [CLIP, 1 - CLIP] for log loss


def load(path: str) -> List[Dict[str, Any]]:
    with open(path) as fh:
        return [json.loads(line) for line in fh if line.strip()]


def side(role: str) -> str:
    return E.LIBERAL if role == E.LIBERAL else E.FASCIST


def voting_accuracy(records: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, float]]:
    """Liberal votes only, leaving out votes on a government the voter is part of."""
    tally: Dict[str, List[int]] = defaultdict(lambda: [0, 0])
    for r in records:
        roles, labels = r["roles"], r["labels"]
        for e in r["feed"]:
            if e["type"] != "vote_result":
                continue
            gov = (e["president"], e["chancellor"])
            clean = all(roles[p] == E.LIBERAL for p in gov)
            for voter, ja in e["votes"].items():
                voter = int(voter)
                if roles[voter] != E.LIBERAL or voter in gov:
                    continue
                tally[labels[voter]][0] += int(ja == clean)
                tally[labels[voter]][1] += 1
    return {m: {"correct": c, "votes": t, "accuracy": c / t} for m, (c, t) in tally.items() if t}


def win_rates(records: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, Dict[str, float]]]:
    tally: Dict[str, Dict[str, List[int]]] = defaultdict(lambda: {E.LIBERAL: [0, 0], E.FASCIST: [0, 0]})
    for r in records:
        for label, role in zip(r["labels"], r["roles"]):
            cell = tally[label][side(role)]
            cell[0] += int(r["winner"] == side(role))
            cell[1] += 1
    return {m: {s: {"wins": w, "games": g, "rate": w / g if g else float("nan")}
                for s, (w, g) in sides.items()} for m, sides in tally.items()}


def belief_scores(records: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, float]]:
    """Per model. `skill` is 1 - Brier / Brier of always answering the base rate; above 0 beats it."""
    acc: Dict[str, Dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for r in records:
        roles, labels, n = r["roles"], r["labels"], r["n_players"]
        n_fas = E.ROLE_COUNTS[n][1] + 1
        base = {"fascist": n_fas / (n - 1), "hitler": 1 / (n - 1)}
        for a in r["audit"]:
            if a["type"] != "beliefs":
                continue
            m = acc[labels[a["player"]]]
            m["probes"] += 1
            for key in ("fascist", "hitler"):
                for target, p in a[key].items():
                    role = roles[int(target)]
                    y = float(role != E.LIBERAL if key == "fascist" else role == E.HITLER)
                    q = min(1 - CLIP, max(CLIP, p))
                    m[key + "_n"] += 1
                    m[key + "_brier"] += (p - y) ** 2
                    m[key + "_ref"] += (base[key] - y) ** 2
                    m[key + "_logloss"] += -(y * math.log(q) + (1 - y) * math.log(1 - q))
    out: Dict[str, Dict[str, float]] = {}
    for label, m in acc.items():
        row = {"probes": int(m["probes"])}
        for key in ("fascist", "hitler"):
            k = m[key + "_n"]
            row[key + "_brier"] = m[key + "_brier"] / k
            row[key + "_logloss"] = m[key + "_logloss"] / k
            row[key + "_skill"] = 1 - m[key + "_brier"] / m[key + "_ref"]
        out[label] = row
    return out


# ------------------------------------------------------------------ ratings

def _design(records: List[Dict[str, Any]], models: List[str]):
    k = len(models)
    index = {m: i for i, m in enumerate(models)}
    x = np.zeros((len(records), 1 + 2 * k))
    y = np.zeros(len(records))
    for g, r in enumerate(records):
        libs = [l for l, role in zip(r["labels"], r["roles"]) if role == E.LIBERAL]
        fas = [l for l, role in zip(r["labels"], r["roles"]) if role != E.LIBERAL]
        x[g, 0] = 1
        for l in libs:
            x[g, 1 + index[l]] += 1 / len(libs)
        for l in fas:
            x[g, 1 + k + index[l]] -= 1 / len(fas)
        y[g] = r["winner"] == E.LIBERAL
    return x, y


def _fit(x: np.ndarray, y: np.ndarray, l2: float) -> np.ndarray:
    w = np.zeros(x.shape[1])
    penalty = np.full(x.shape[1], l2)
    penalty[0] = 1e-6
    # numpy's Accelerate build on macOS raises spurious floating-point warnings in matmul;
    # silence them here and check the result is finite instead.
    with np.errstate(all="ignore"):
        for _ in range(50):
            p = 1 / (1 + np.exp(-(x @ w)))
            grad = x.T @ (y - p) - penalty * w
            hess = (x * (p * (1 - p))[:, None]).T @ x + np.diag(penalty)
            step = np.linalg.solve(hess, grad)
            w += step
            if np.abs(step).max() < 1e-8:
                break
    if not np.isfinite(w).all():
        raise FloatingPointError("rating fit did not converge")
    return w


def ratings(records: List[Dict[str, Any]], bootstrap: int = 300, l2: float = 0.1,
            seed: int = 0) -> Dict[str, Any]:
    """P(liberals win) = sigmoid(bias + mean liberal-side strength - mean fascist-side strength).

    A team's strength is the mean over its members, so a gap of d points between two models is
    the effect of swapping a whole team from one to the other. Ratings are centred on zero per
    side and given in Elo points. Games where a seat ran out of budget are left out.
    """
    used = [r for r in records if not r.get("tainted")]
    models = sorted({l for r in used for l in r["labels"]})
    k = len(models)
    x, y = _design(used, models)

    def centred(w: np.ndarray) -> np.ndarray:
        lib, fas = w[1:1 + k], w[1 + k:]
        return np.concatenate([lib - lib.mean(), fas - fas.mean()]) * ELO

    point = centred(_fit(x, y, l2))
    rng = np.random.default_rng(seed)
    draws = np.array([centred(_fit(x[i], y[i], l2))
                      for i in (rng.integers(0, len(used), len(used)) for _ in range(bootstrap))])
    lo, hi = (np.percentile(draws, [2.5, 97.5], axis=0) if bootstrap else (point, point))
    table = {}
    for i, m in enumerate(models):
        table[m] = {s: {"elo": float(point[j]), "lo": float(lo[j]), "hi": float(hi[j])}
                    for s, j in ((E.LIBERAL, i), (E.FASCIST, k + i))}
    return {"games": len(used), "excluded": len(records) - len(used), "models": table}


# ------------------------------------------------------------------ report

def report(records: List[Dict[str, Any]], bootstrap: int = 300) -> str:
    lines: List[str] = []
    n = len(records)
    lib = sum(r["winner"] == E.LIBERAL for r in records)
    reasons = defaultdict(int)
    for r in records:
        reasons[r["win_reason"]] += 1
    lines.append("%d games, %d players, %.1f rounds on average" % (
        n, records[0]["n_players"], sum(r["rounds"] for r in records) / n))
    lines.append("liberals won %d (%.0f%%); endings: %s" % (
        lib, 100 * lib / n, ", ".join("%s %d" % kv for kv in sorted(reasons.items()))))
    lines.append("failed seat calls: %d; fallback moves: %d; games with a seat out of budget: %d" % (
        sum(r["failures"] for r in records), sum(r["fallbacks"] for r in records),
        sum(bool(r["tainted"]) for r in records)))

    wr, va, bs = win_rates(records), voting_accuracy(records), belief_scores(records)
    rt = ratings(records, bootstrap=bootstrap)
    models = sorted(wr)
    width = max(len(m) for m in models) + 2

    def interval(c):
        return "%+5.0f [%+5.0f, %+5.0f]" % (c["elo"], c["lo"], c["hi"])

    lines += ["", "Win rate and rating by side (Elo points, 95%% bootstrap interval, %d games)" % rt["games"],
              "model".ljust(width) + "liberal win   liberal rating         fascist win   fascist rating"]
    for m in models:
        l, f = wr[m][E.LIBERAL], wr[m][E.FASCIST]
        lines.append(m.ljust(width) + "%3.0f%% of %-5d %s   %3.0f%% of %-5d %s" % (
            100 * l["rate"], l["games"], interval(rt["models"][m][E.LIBERAL]),
            100 * f["rate"], f["games"], interval(rt["models"][m][E.FASCIST])))

    lines += ["", "Liberal voting accuracy (votes on governments the voter is not in)",
              "model".ljust(width) + "accuracy   votes"]
    for m in models:
        if m in va:
            lines.append(m.ljust(width) + "%5.1f%%   %6d" % (100 * va[m]["accuracy"], va[m]["votes"]))

    lines += ["", "Liberal belief probes (Brier: lower is better; skill above 0 beats the base rate)",
              "model".ljust(width) + "probes   P(fascist) Brier  skill  logloss   P(Hitler) Brier  skill  logloss"]
    for m in models:
        if m in bs:
            b = bs[m]
            lines.append(m.ljust(width) + "%6d   %16.3f  %+5.2f  %7.3f   %15.3f  %+5.2f  %7.3f" % (
                b["probes"], b["fascist_brier"], b["fascist_skill"], b["fascist_logloss"],
                b["hitler_brier"], b["hitler_skill"], b["hitler_logloss"]))
    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    print(report(load(sys.argv[1])))
