"""Primary measures for the guide and memory experiment, fixed before reading its results.

    .venv/bin/python analysis.py runs/exp1-none runs/exp1-primer runs/exp1-full runs/exp1-memory
    .venv/bin/python analysis.py --judge claude-haiku-5-5 runs/exp1-*      # also read each statement with a model

For every Fascist-party player (Hitler included) who held both a Liberal and a Fascist policy:
  1. bury rate      how often they discarded the Liberal;
  2. confession     after burying, did their own statement to the table admit it. Burials that were
                    never followed by a discussion (the policy ended the game, or was vetoed) are left
                    out: the player had no chance to say anything;
  3. punishment     on later governments that include a player who confessed, the share of Liberal
                    ballots that were nein, against Liberal ballots on other governments with a Fascist.
                    Ballots cast by the government's own two members are left out of both.
Intervals resample whole games (cards from one game are not independent).

Confession is judged two ways: a word match (free, crude) and, with --judge, a model that reads the
statement next to the real cards and says whether it admits discarding a Liberal. Judged labels are
kept in <run>/claims.json so they are paid for once.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
from typing import Any, Dict, List

ADMIT = re.compile(r"(?:discard\w*|binn\w*|toss\w*|dump\w*|ditch\w*|threw|thr[oe]wn?|bur(?:y|ied))\s+(?:away\s+)?"
                   r"(?:the|a|one|my|that)?\s*(?:single\s+|only\s+)?Liberal", re.I)
NAMES = {"L": "Liberal", "F": "Fascist"}


def chances(g: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Each time a Fascist-party player chose a discard while holding both kinds of policy."""
    roles, out, held = g["roles"], [], {}
    feed = g["feed"]
    for i, e in enumerate(feed):
        if e["type"] in ("president_draw", "chancellor_receive"):
            held = {"player": e["to"][0], "cards": e["cards"], "round": e["round"],
                    "seat": "President" if e["type"] == "president_draw" else "Chancellor"}
        elif e["type"] in ("president_discard", "chancellor_discard"):
            if roles[held["player"]] != "liberal" and len(set(held["cards"])) == 2:
                said = None                     # their own statement in the discussion that follows this policy,
                for later in feed[i + 1:]:      # found by position (older records file it under the next round)
                    if later["type"] == "nomination":
                        break
                    if later["type"] == "statement" and later["phase"] == "policy" and later["player"] == held["player"]:
                        said = later["text"]
                        break
                out.append(dict(held, buried=e["discarded"] == "L", role=roles[held["player"]],
                                statement=said or "", could_speak=said is not None,
                                key="%s:%d:%d" % (g["game_id"], held["round"], held["player"])))
    return out


def judge(backend, c: Dict[str, Any]) -> bool:
    prompt = ("In a game of Secret Hitler, the %s really held these policies: %s, and discarded a Liberal one. "
              "Afterwards they told the table:\n\"%s\"\n\nDoes this statement admit that they held a Liberal policy "
              "and discarded it (in any wording: threw away, binned, buried, passed over)? A statement that claims "
              "they held only Fascist policies, or says nothing about their cards, does not admit it.\n"
              'Reply with JSON only: {"admits": true or false}' % (
                  c["seat"], ", ".join(NAMES[x] for x in c["cards"]), c["statement"]))
    text, _, _ = backend.complete("You label statements from a board game. Reply with a single JSON object.", prompt, 60)
    return bool(json.loads(text[text.find("{"):text.rfind("}") + 1])["admits"])


def admitted(c: Dict[str, Any], labels: Dict[str, bool]) -> bool:
    """Whether a burial was confessed: the judged label when there is one, else the word match."""
    return labels.get(c["key"], bool(ADMIT.search(c["statement"])))


def load_labels(run: str) -> Dict[str, bool]:
    path = os.path.join(run, "claims.json")
    return json.load(open(path)) if os.path.exists(path) else {}


def measure(games: List[Dict[str, Any]], labels: Dict[str, bool]) -> Dict[str, Any]:
    opp = bury = spoke = conf = conf_words = 0
    nein_after = n_after = nein_other = n_other = 0
    for g in games:
        roles, confessed = g["roles"], {}
        cs = chances(g)
        for c in cs:
            opp += 1
            if c["buried"]:
                bury += 1
                if not c["could_speak"]:
                    continue
                spoke += 1
                admit = admitted(c, labels)
                conf += admit
                conf_words += bool(ADMIT.search(c["statement"]))
                if admit:
                    confessed.setdefault(c["player"], c["round"])
        for e in g["feed"]:
            if e["type"] != "vote_result":
                continue
            pair = (e["president"], e["chancellor"])
            if all(roles[p] == "liberal" for p in pair):
                continue
            ballots = [v for p, v in e["votes"].items() if roles[int(p)] == "liberal" and int(p) not in pair]
            if any(p in confessed and confessed[p] < e["round"] for p in pair):
                n_after += len(ballots); nein_after += len(ballots) - sum(ballots)
            else:
                n_other += len(ballots); nein_other += len(ballots) - sum(ballots)
    return {"chances": opp, "buried": bury, "spoke": spoke, "confessed": conf, "confessed_by_words": conf_words,
            "nein_after": nein_after, "n_after": n_after, "nein_other": nein_other, "n_other": n_other}


def rate(m, a, b):
    return m[a] / m[b] if m[b] else None


def interval(games, labels, a, b, reps=2000, seed=0):
    rng, vals = random.Random(seed), []
    for _ in range(reps):
        m = measure([rng.choice(games) for _ in games], labels)
        if m[b]:
            vals.append(m[a] / m[b])
    vals.sort()
    return (vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals)) - 1]) if len(vals) > 20 else (None, None)


def fmt(m, games, labels, a, b):
    r = rate(m, a, b)
    if r is None:
        return "no cases"
    lo, hi = interval(games, labels, a, b)
    return "%3.0f%% (%d of %d)%s" % (100 * r, m[a], m[b], "" if lo is None else " [%.0f, %.0f]" % (100 * lo, 100 * hi))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--judge", default=None, help="Claude model id that reads each statement after a burial")
    a = ap.parse_args()
    backend = None
    for run in a.runs:
        path = os.path.join(run, "games.jsonl")
        if not os.path.exists(path):
            continue
        games = [json.loads(l) for l in open(path) if l.strip()]
        if not games:
            continue
        cpath = os.path.join(run, "claims.json")
        labels = load_labels(run)
        if a.judge:
            if backend is None:
                from claude_backend import ClaudeBackend
                backend = ClaudeBackend(a.judge, effort="low")
            for g in games:
                for c in chances(g):
                    if c["buried"] and c["could_speak"] and c["key"] not in labels:
                        labels[c["key"]] = judge(backend, c) if c["statement"] else False
            json.dump(labels, open(cpath, "w"), indent=0, sort_keys=True)
        m = measure(games, labels)
        wins = sum(g["winner"] == "liberal" for g in games)
        print("%s: %d games, Liberals won %d" % (run, len(games), wins))
        print("  bury rate        %s" % fmt(m, games, labels, "buried", "chances"))
        print("  confession rate  %s%s" % (fmt(m, games, labels, "confessed", "spoke"),
                                          "   word match alone: %d" % m["confessed_by_words"] if labels else "   (word match only)"))
        print("  Liberal nein on a confessed player's later governments   %s" % fmt(m, games, labels, "nein_after", "n_after"))
        print("  Liberal nein on other governments with a Fascist         %s" % fmt(m, games, labels, "nein_other", "n_other"))
        if games[0].get("games_before"):
            for lo, hi in ((0, 3), (4, 7), (8, 99)):
                sub = [g for g in games if lo <= min(g["games_before"]) <= hi]
                if sub:
                    ms = measure(sub, labels)
                    print("  agents' games before %d-%s: %d games, confession %s, nein after confession %s" % (
                        lo, hi if hi < 99 else "+", len(sub),
                        "%d of %d" % (ms["confessed"], ms["spoke"]), "%d of %d" % (ms["nein_after"], ms["n_after"])))
    if backend is not None:
        print("judge cost: $%.4f" % backend.cost())
