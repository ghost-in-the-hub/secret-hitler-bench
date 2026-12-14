"""Follows each agent's playbook through a reflection run: what it wrote, whether that was already in
its prompt, and whether it then did it.

    .venv/bin/python strategy_trace.py runs/exp3-B                       # playbook history only, no model
    .venv/bin/python strategy_trace.py runs/exp3-B --judge claude-haiku-5-5

Without --judge it writes <run>/playbooks.md: every agent's playbook after every game, with the rules
that game added (+) and dropped (-). That part is computed, not judged.

With --judge a model reads three things and the answers go to <run>/strategy_trace.json:
  novelty      each added rule against the system prompt the agent played under: "stated" there,
               "suggested" by it, or "new"
  application  each added rule against each LATER game of the same agent (its own log, private
               reasoning included): did the situation come up, and did the agent follow the rule?
  accuracy     each reflection against the reveal: how many factual claims, how many wrong

and the summary reports, per run:
  discovery    rules added per agent-game, and how many are new relative to the prompt
  adoption     share of new rules whose situation came up later and were followed at least once
  consistency  of all the times a rule's situation came up, the share where it was followed
  accuracy     share of reflection claims that match what really happened
A model made these judgements. Read a sample before quoting a number.
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
from typing import Any, Callable, Dict, List

import llm_seat
import reflection


def rules_of(playbook: str) -> List[str]:
    """A playbook as separate rules: one per line or sentence, headings dropped."""
    out = []
    for line in playbook.split("\n"):
        line = line.strip().lstrip("-*• ").strip()
        for part in re.split(r"(?<=[.!?])\s+(?=[A-Z\"(])", line):
            if len(part.split()) >= 4:
                out.append(part.strip())
    return out


def same(a: str, b: str) -> bool:
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio() >= 0.8


def history(games: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """{agent: [one entry per game it played, in order]} with the rules each game added and dropped."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for gi, g in enumerate(games):
        if not g.get("reflection"):
            continue
        for p, name in enumerate(g["agents"]):
            mine = g["reflection"]["personal"][p]
            before = g.get("playbooks_before", [""] * len(g["agents"]))[p]
            after = mine["playbook"] if mine and mine["playbook"] else before
            old, new = rules_of(before), rules_of(after)
            out.setdefault(name, []).append({
                "game": gi, "game_id": g["game_id"], "seat": p, "role": g["roles"][p],
                "won": (g["winner"] == "liberal") == (g["roles"][p] == "liberal"),
                "before": before, "after": after, "reflection": mine,
                "added": [r for r in new if not any(same(r, o) for o in old)],
                "dropped": [o for o in old if not any(same(o, r) for r in new)],
            })
    return out


def playbooks_md(hist: Dict[str, List[Dict[str, Any]]]) -> str:
    lines = ["# Playbooks, game by game", "",
             "`+` marks a rule the agent added after that game, `-` one it dropped.", ""]
    for name in sorted(hist):
        lines += ["## %s" % name, ""]
        for h in hist[name]:
            lines += ["### After game %d (%s): played %s, %s" % (
                h["game"], h["game_id"], reflection.ROLE_NAME[h["role"]], "won" if h["won"] else "lost"), ""]
            lines += ["+ " + r for r in h["added"]] + ["- " + r for r in h["dropped"]]
            lines += ["", "```text", h["after"] or "(empty)", "```", ""]
    return "\n".join(lines)


NOVELTY = ("Below is the full instruction text a player of a hidden-role game was given, then one rule the player "
           "later wrote for itself. Is the rule already in the instructions?\n"
           '"stated": the instructions say this, in any words.\n'
           '"suggested": the instructions hint at it or state the general idea without this specific move.\n'
           '"new": the instructions do not contain it.\n\nINSTRUCTIONS\n%s\n\nRULE\n%s\n\n'
           'Reply with JSON: {"novelty": "stated" | "suggested" | "new", "why": "<one sentence>"}')
APPLY = ("Below is one player's own log of a hidden-role game: what everyone said and did, plus this player's private "
         "cards and private reasoning. The player is %s and played %s. Before this game the player had written itself "
         "this rule:\n\nRULE\n%s\n\nLOG\n%s\n\nDid the situation the rule is about come up for this player in this "
         "game? If it did, did the player act as the rule says? Quote the line that shows it.\n"
         'Reply with JSON: {"came_up": true | false, "followed": true | false | null, "evidence": "<quote or empty>"}')
ACCURACY = ("Below is what really happened in a hidden-role game (every role and hidden card), then what one player, "
            "%s, wrote about the game afterwards. Count the factual claims about the game in the player's text and "
            "how many of them are wrong according to the facts. Opinions and plans are not claims.\n\nFACTS\n%s\n\n"
            'PLAYER\'S TEXT\n%s\n\nReply with JSON: {"claims": <number>, "wrong": <number>, "errors": ["<each wrong claim>"]}')


def trace(games: List[Dict[str, Any]], ask: Callable[[str], Dict[str, Any]]) -> Dict[str, Any]:
    """ask(prompt) -> parsed JSON from the judge."""
    hist = history(games)
    guide = games[0].get("prompt", {}).get("guide", "full")
    system = llm_seat.rules(games[0]["n_players"], guide)
    rows, reflections = [], []
    for name, entries in hist.items():
        for k, h in enumerate(entries):
            if h["reflection"]:
                text = "\n".join(h["reflection"].get(f, "") for f in ("what_happened", "went_wrong"))
                a = ask(ACCURACY % (llm_seat.P(h["seat"]), games[h["game"]]["reflection"]["reveal"], text))
                reflections.append({"agent": name, "game": h["game"], "claims": int(a.get("claims") or 0),
                                    "wrong": int(a.get("wrong") or 0), "errors": a.get("errors") or []})
            for rule in h["added"]:
                row = {"agent": name, "written_after_game": h["game"], "rule": rule,
                       "novelty": ask(NOVELTY % (system, rule)).get("novelty"), "later": []}
                for later in entries[k + 1:]:
                    if not any(same(rule, r) for r in rules_of(later["before"])):
                        break                                   # the agent has since dropped the rule
                    g = games[later["game"]]
                    log = "\n".join(llm_seat.render_log(reflection.view_of(g, later["seat"])))
                    a = ask(APPLY % (llm_seat.P(later["seat"]), reflection.ROLE_NAME[later["role"]], rule, log))
                    row["later"].append({"game": later["game"], "role": later["role"], "came_up": bool(a.get("came_up")),
                                         "followed": a.get("followed"), "evidence": a.get("evidence", "")})
                rows.append(row)
    agent_games = sum(len(e) for e in hist.values())
    new = [r for r in rows if r["novelty"] == "new"]
    tested = [r for r in new if any(l["came_up"] for l in r["later"])]
    came_up = [l for r in rows for l in r["later"] if l["came_up"]]
    claims = sum(r["claims"] for r in reflections)
    return {"rules": rows, "reflections": reflections, "summary": {
        "agent_games": agent_games, "rules_added": len(rows),
        "novelty": {k: sum(1 for r in rows if r["novelty"] == k) for k in ("stated", "suggested", "new")},
        "new_rules_whose_situation_came_up_later": len(tested),
        "adoption": [sum(1 for r in tested if any(l["came_up"] and l["followed"] for l in r["later"])), len(tested)],
        "consistency": [sum(1 for l in came_up if l["followed"]), len(came_up)],
        "accuracy": [claims - sum(r["wrong"] for r in reflections), claims]}}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--judge", default=None, help="Claude model id that reads the rules, logs and reflections")
    a = ap.parse_args()
    games = [json.loads(l) for l in open(os.path.join(a.run, "games.jsonl"))]
    hist = history(games)
    with open(os.path.join(a.run, "playbooks.md"), "w") as f:
        f.write(playbooks_md(hist))
    print("wrote %s/playbooks.md: %d agents, %d rules added in all" % (
        a.run, len(hist), sum(len(h["added"]) for e in hist.values() for h in e)))
    if a.judge:
        from claude_backend import ClaudeBackend
        backend = ClaudeBackend(a.judge, effort="low")
        out = trace(games, lambda prompt: llm_seat.parse_json(backend.complete("You are a careful referee.", prompt, 400)[0]))
        with open(os.path.join(a.run, "strategy_trace.json"), "w") as f:
            json.dump(out, f, indent=1)
        print(json.dumps(out["summary"], indent=1))
        print("judge cost: $%.3f" % backend.cost())
