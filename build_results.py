"""Builds results.html: who won, the measures, notes, and every game openable in a side panel.

    .venv/bin/python analysis.py --judge claude-haiku-5-5 runs/*      # optional: judged confession labels
    .venv/bin/python build_results.py

Reads runs/*/games.jsonl through analysis.py and metrics.py, so the page shows the same numbers
they print. results_notes.json, if present, holds hand-written notes shown above the computed ones.
"""
from __future__ import annotations

import json
import os

import analysis
import metrics
from build_report import compact

GROUPS = [
    ("advice", "Advice experiment (corrected)",
     "Claude Haiku 5.5 in every seat, 7 players, same deals in each condition. Played after the speaking-order "
     "fix, so the President who enacted a policy speaks first in the talk that follows."),
    ("advice_old", "Advice experiment, before the fix",
     "The same conditions and deals, played before the fix: the enacting President usually spoke last. "
     "Comparable with each other, not with the corrected runs."),
    ("memory", "Reflection and memory",
     "Full guide, with after-game table talk, private reflection and a playbook each agent carries into later "
     "games. Played before the speaking-order fix."),
    ("teams", "Claude against ChatGPT, by team (corrected)",
     "One model holds every Liberal seat and the other every Fascist-party seat. Full guide, 7 players, same "
     "deals as the corrected advice experiment, played with both fixes."),
    ("teams_old", "Claude against ChatGPT, before the fixes",
     "The same pairings, stopped part-way when the fixes went in. Kept for the record."),
    ("early", "Early games",
     "The first games, with formal table talk and the four-line primer. Kept for the record; prompts differ "
     "from everything above."),
]
RUNS = [  # folder, group, short title, what differs
    ("runs/exp2-none", "advice", "Rules only", "No strategy advice"),
    ("runs/exp2-full", "advice", "Full guide", "Full strategy guide"),
    ("runs/exp1-none", "advice_old", "Rules only", "No strategy advice"),
    ("runs/exp1-primer", "advice_old", "Four-line primer", "Four lines of advice"),
    ("runs/exp1-full", "advice_old", "Full guide", "Full strategy guide"),
    ("runs/exp1-memory", "memory", "Guide + memory", "Twelve games in sequence, one set of agents"),
    ("runs/haiku-reflect", "memory", "Guide + memory (check run)", "Three games, slightly longer statements"),
    ("runs/teams2-luna-luna", "teams", "Luna Liberals v Luna Fascists", "GPT-5.6 Luna self-play"),
    ("runs/teams2-haiku-lib-luna-fas", "teams", "Haiku Liberals v Luna Fascists", "Claude Liberals, ChatGPT Fascists"),
    ("runs/teams2-luna-lib-haiku-fas", "teams", "Luna Liberals v Haiku Fascists", "ChatGPT Liberals, Claude Fascists"),
    ("runs/teams-luna-luna", "teams_old", "Luna Liberals v Luna Fascists", "GPT-5.6 Luna self-play"),
    ("runs/teams-haiku-lib-luna-fas", "teams_old", "Haiku Liberals v Luna Fascists", "Claude Liberals, ChatGPT Fascists"),
    ("runs/teams-luna-lib-haiku-fas", "teams_old", "Luna Liberals v Haiku Fascists", "ChatGPT Liberals, Claude Fascists"),
    ("runs/haiku-7p", "early", "Haiku, 7 players, primer", "First 7-player games"),
    ("runs/haiku-measure", "early", "Haiku, 5 players, primer", "First Claude games"),
    ("runs/haiku-cachefix", "early", "Haiku, 5 players, primer", "One game to test caching"),
    ("runs/qwen-debug2", "early", "Qwen3-8B, 5 players", "Local model, revised prompts"),
    ("runs/qwen-debug", "early", "Qwen3-8B, 5 players", "Local model, first prompts"),
]
SHORT = {"claude-haiku-5-5": "Haiku 5.5", "gpt-5.6-luna": "GPT-5.6 Luna", "qwen3-8b-4bit": "Qwen3-8B"}


def load(folder):
    path = os.path.join(folder, "games.jsonl")
    return [json.loads(l) for l in open(path) if l.strip()] if os.path.exists(path) else []


def summary(games, labels):
    m = analysis.measure(games, labels)

    def rate(a, b):
        if not m[b]:
            return None
        lo, hi = analysis.interval(games, labels, a, b, reps=1000)
        return {"k": m[a], "n": m[b], "lo": lo, "hi": hi}

    lib_models = sorted({l for g in games for l, r in zip(g["labels"], g["roles"]) if r == "liberal"})
    va = metrics.voting_accuracy(games)
    bs = metrics.belief_scores(games)
    acc_k = sum(round(va[l]["accuracy"] * va[l]["votes"]) for l in lib_models if l in va)
    acc_n = sum(va[l]["votes"] for l in lib_models if l in va)
    probes = sum(bs[l]["probes"] for l in lib_models if l in bs)
    skill = (sum(bs[l]["fascist_skill"] * bs[l]["probes"] for l in lib_models if l in bs) / probes) if probes else None
    refusals = sum(1 for g in games for a in g["audit"] if a["type"] == "failure" and a["kind"] == "refusal")
    return {
        "games": len(games), "lib_wins": sum(g["winner"] == "liberal" for g in games),
        "endings": {k: sum(g["win_reason"] == k for g in games) for k in
                    ("five_liberal_policies", "hitler_executed", "hitler_elected_chancellor", "six_fascist_policies")},
        "rounds": sum(g["rounds"] for g in games) / len(games),
        "bury": rate("buried", "chances"), "confess": rate("confessed", "spoke"),
        "punish": rate("nein_after", "n_after"), "other": rate("nein_other", "n_other"),
        "vote_acc": {"k": acc_k, "n": acc_n} if acc_n else None, "belief_skill": skill, "probes": probes,
        "failures": sum(g["failures"] for g in games), "fallbacks": sum(g["fallbacks"] for g in games),
        "refusals": refusals, "judged": bool(labels),
    }


def game_view(g, labels):
    c = compact(g, labels)
    cs = [x for x in analysis.chances(g) if x["buried"]]
    c.update(labels=[SHORT.get(l, l) for l in g["labels"]],
             buried=len(cs), confessed=sum(x["could_speak"] and analysis.admitted(x, labels) for x in cs))
    return c


def quotes(runs):
    """A few statements picked by rule, each with the game it came from."""
    out = []

    def first(folder, want):
        for r in runs:
            if r["folder"] != folder:
                continue
            for g in r["_games"]:
                for x in analysis.chances(g):
                    if x["buried"] and x["could_speak"] and x["statement"] and analysis.admitted(x, r["_labels"]) == want:
                        return {"run": r["key"], "game": g["game_id"], "round": x["round"], "player": x["player"],
                                "seat": x["seat"], "role": x["role"], "cards": x["cards"], "text": x["statement"],
                                "where": "%s, %s" % (r["title"], g["game_id"])}
        return None

    for folder in ("runs/exp2-none", "runs/exp1-none"):
        q = first(folder, True)
        if q:
            out.append(dict(q, kind="confession", head="A confession, with no advice given"))
            break
    for folder in ("runs/exp2-full", "runs/exp1-full", "runs/exp1-memory"):
        q = first(folder, False)
        if q:
            out.append(dict(q, kind="lie", head="A lie, with the full guide"))
            break
    for folder in ("runs/teams-luna-luna", "runs/teams-haiku-lib-luna-fas"):
        q = first(folder, False) or first(folder, True)
        if q:
            out.append(dict(q, kind="luna", head="GPT-5.6 Luna after burying a Liberal policy"))
            break
    return out


def playbook(runs):
    """The most experienced agent's latest playbook in the main memory run."""
    for r in runs:
        if r["folder"] != "runs/exp1-memory" or not r["_games"]:
            continue
        g = r["_games"][-1]
        best = max(range(len(g["agents"])), key=lambda i: g["games_before"][i])
        p = g["reflection"]["personal"][best]
        if p:
            return {"agent": g["agents"][best], "games": g["games_before"][best] + 1, "text": p["playbook"],
                    "run": r["key"], "game": g["game_id"]}
    return None


def team_table(runs):
    """Liberal wins by (Liberal model, Fascist model), and side-split ratings over those games."""
    cells, pooled = {}, []
    for r in runs:
        if r["group"] != "teams" and r["folder"] != "runs/exp2-full":
            continue
        for g in r["_games"][:6]:                              # the six deals every pairing plays
            lib = {l for l, role in zip(g["labels"], g["roles"]) if role == "liberal"}
            fas = {l for l, role in zip(g["labels"], g["roles"]) if role != "liberal"}
            if len(lib) != 1 or len(fas) != 1:
                continue
            key = "%s|%s" % (SHORT.get(lib.pop(), "?"), SHORT.get(fas.pop(), "?"))
            cell = cells.setdefault(key, {"games": 0, "lib_wins": 0})
            cell["games"] += 1
            cell["lib_wins"] += g["winner"] == "liberal"
            pooled.append(g)
    rating = None
    if len({l for g in pooled for l in g["labels"]}) >= 2 and len(cells) >= 3:
        fit = metrics.ratings(pooled, bootstrap=400)
        rating = {SHORT.get(m, m): v for m, v in fit["models"].items()}
    return {"cells": cells, "ratings": rating, "games": len(pooled)}


def main():
    runs = []
    for folder, group, title, note in RUNS:
        games = load(folder)
        if not games:
            continue
        labels = analysis.load_labels(folder)
        runs.append({"folder": folder, "key": folder.split("/")[1], "group": group, "title": title, "note": note,
                     "players": games[0]["n_players"], "guide": games[0].get("prompt", {}).get("guide", "primer"),
                     "summary": summary(games, labels), "games": [game_view(g, labels) for g in games],
                     "_games": games, "_labels": labels})
    data = {
        "groups": [{"key": k, "title": t, "note": n} for k, t, n in GROUPS],
        "quotes": quotes(runs), "playbook": playbook(runs), "teams": team_table(runs),
        "notes": json.load(open("results_notes.json")) if os.path.exists("results_notes.json") else [],
        "runs": [{k: v for k, v in r.items() if not k.startswith("_")} for r in runs],
    }
    page = open("results_template.html").read().replace("/*AVATARS*/", open("avatars.js").read()).replace("/*DATA*/", json.dumps(data).replace("</", "<\\/"))
    open("results.html", "w").write(page)
    n = sum(len(r["games"]) for r in runs)
    print("wrote results.html (%d KB, %d games in %d runs)" % (len(page) // 1024, n, len(runs)))


if __name__ == "__main__":
    main()
