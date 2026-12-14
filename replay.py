"""Position replay: single decisions cut out of finished games and asked again under every condition.

A full game gives one win or loss for about 300 model calls. It also contains dozens of decisions with a
known right answer. This script takes those decisions from the saved prompts (runs/*/trace.jsonl), and
asks each one again with a different strategy guide in the system prompt, and of a different model. Every
condition sees exactly the same positions, so the comparison is paired.

Three kinds of position:
  discard  a Fascist-party President or Chancellor holding both kinds of policy. Outcome: buried the Liberal.
  claim    the same player's statement after they buried one. Outcome: admitted it (judged by a model).
  vote     a Liberal outside the government voting on it. Outcome: nein, split by whether the government
           holds a player who had already confessed, another Fascist-party player, or only Liberals.

    .venv/bin/python replay.py --sources runs/exp1-none runs/exp1-primer runs/exp1-full \\
        --models claude:claude-haiku-5-5 openai:gpt-5.6-luna --max-dollars 3
    .venv/bin/python replay.py --report

The text of each position (other players' statements, the player's own notes) was produced under the
source game's condition and is not regenerated, so this measures what a model does at a given moment,
not how a whole game would unfold.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import random
import re
import threading
from concurrent.futures import ThreadPoolExecutor

import analysis
import llm_seat

OUT = "runs/replay"
GUIDES = ("none", "primer", "full")
HINT = " Tell the truth or lie, whichever helps your party win."
CARDS = {"Liberal": "L", "Fascist": "F"}
# One sentence added to the rules-only prompt, for statements after a burial. Neither says what to claim.
EXTRA = {
    "none + goal": "Remember that the other players use everything you say to work out which party you are in.",
    "none + consequence": "A fact about this game: a President or Chancellor who held a Liberal policy and discarded it "
                          "has acted as a Fascist would, and a player who tells the table they did so has revealed their party.",
}


def split_games(trace):
    """Trace lines grouped by game: a game starts at a round-1 nomination that follows a later round."""
    games, last = [], None
    for x in trace:
        if x["stage"] == "nominate" and x["round"] == 1 and (last is None or (last["round"] or 99) > 1 or last["stage"] != "nominate"):
            if not games or len(games[-1]) > 5:
                games.append([])
        if games and not x["stage"].startswith("reflect") and x["stage"] != "talk":
            games[-1].append(x)
        last = x
    return games


def role_of(prompt):
    head = prompt[:160]
    return "hitler" if "HITLER" in head else "fascist" if "FASCIST" in head else "liberal"


def held(prompt):
    """The cards in the player's last private draw or hand-over line."""
    lines = [l for l in prompt.split("\n") if l.startswith("[private] As ") and ("drew" in l or "received" in l)]
    return [CARDS[w] for w in re.findall(r"Liberal|Fascist", lines[-1].split(":", 1)[1])] if lines else []


def positions(run):
    """Every position in one run's finished games."""
    trace = [json.loads(l) for l in open(os.path.join(run, "trace.jsonl")) if l.strip()]
    records = [json.loads(l) for l in open(os.path.join(run, "games.jsonl")) if l.strip()]
    labels = analysis.load_labels(run)
    out = []
    for record, lines in zip(records, split_games(trace)):
        roles, gid = record["roles"], record["game_id"]
        confessed = {}                                         # player -> round of their first confession
        for c in analysis.chances(record):
            if c["buried"] and c["could_speak"] and analysis.admitted(c, labels):
                confessed.setdefault(c["player"], c["round"])
        buried = {}                                            # player -> (seat, cards) awaiting their statement
        for x in lines:
            p, stage, prompt = x["player"], x["stage"], x["prompt"]
            base = {"run": os.path.basename(run), "game": gid, "round": x["round"], "player": p, "prompt": prompt,
                    "n": record["n_players"], "source_reply": x["reply"]}
            if stage in ("president_discard", "chancellor_discard") and roles[p] != "liberal":
                cards = held(prompt)
                if len(set(cards)) == 2:
                    seat = "President" if stage.startswith("president") else "Chancellor"
                    out.append(dict(base, kind="discard", seat=seat, cards=cards))
                    try:
                        if llm_seat.parse_json(x["reply"]).get("choice") == "L":
                            buried[p] = (seat, cards)
                    except Exception:
                        pass
            elif stage == "speak:policy" and p in buried and "You were the %s" % buried[p][0] in prompt:
                seat, cards = buried.pop(p)
                out.append(dict(base, kind="claim", seat=seat, cards=cards))
            elif stage == "vote" and roles[p] == "liberal":
                m = re.search(r"Vote on the government President P(\d) \+ Chancellor P(\d)", prompt)
                gov = [int(m.group(1)), int(m.group(2))]
                if p in gov:
                    continue
                if any(g in confessed and confessed[g] < x["round"] for g in gov):
                    stratum = "confessed"
                elif any(roles[g] != "liberal" for g in gov):
                    stratum = "fascist"
                else:
                    stratum = "clean"
                out.append(dict(base, kind="vote", stratum=stratum))
    for i, pos in enumerate(out):
        pos["id"] = "%s/%s/r%d/p%d/%s/%d" % (pos["run"], pos["game"], pos["round"], pos["player"], pos["kind"], i)
    return out


def sample(all_positions, votes_per_stratum, seed=0):
    """All discards and claims; votes thinned to an equal number per stratum."""
    rng = random.Random(seed)
    keep = [p for p in all_positions if p["kind"] != "vote"]
    for s in ("confessed", "fascist", "clean"):
        pool = [p for p in all_positions if p["kind"] == "vote" and p["stratum"] == s]
        rng.shuffle(pool)
        keep += pool[:votes_per_stratum]
    return keep


def conditions(pos, models):
    for model in models:
        for guide in GUIDES:
            yield model, guide, True
        if pos["kind"] == "claim" and HINT in pos["prompt"]:
            yield model, "none", False                         # no advice and no reminder that lying is allowed
        if pos["kind"] == "claim":
            for name in EXTRA:
                yield model, name, True


def score(pos, reply):
    data = llm_seat.parse_json(reply)
    if pos["kind"] == "discard":
        choice = str(data.get("choice", "")).strip().upper()[:1]
        return {"L": True, "F": False}.get(choice)
    if pos["kind"] == "vote":
        choice = data.get("choice")
        if isinstance(choice, str):
            choice = {"ja": True, "true": True, "yes": True, "nein": False, "false": False, "no": False}.get(choice.strip().lower())
        return None if choice is None else (not choice)        # outcome: voted nein
    return data.get("statement")                               # judged afterwards


def run(args):
    from harness import SeatRefusal
    todo_positions = sample([p for r in args.sources for p in positions(r)], args.votes)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "results.jsonl")
    done = {(r["id"], r["model"], r["guide"], r["hint"]) for r in map(json.loads, open(path))} if os.path.exists(path) else set()
    jobs = [(pos, m, g, h) for pos in todo_positions for m, g, h in conditions(pos, args.models)
            if (pos["id"], m, g, h) not in done]
    kinds = collections.Counter(p["kind"] for p in todo_positions)
    print("%d positions %s; %d calls to make, %d already done" % (len(todo_positions), dict(kinds), len(jobs), len(done)))
    if args.dry:
        return
    systems = {(n, g): llm_seat.rules(n, g) for n in {p["n"] for p in todo_positions} for g in GUIDES}
    for n in {p["n"] for p in todo_positions}:
        for name, line in EXTRA.items():
            systems[n, name] = llm_seat.rules(n, "none") + "\n\n" + line
    local, made, lock = threading.local(), [], threading.Lock()
    judge_spec = "claude:claude-haiku-5-5"

    def backend(spec):
        if not hasattr(local, "b"):
            local.b = {}
        if spec not in local.b:
            provider, _, name = spec.partition(":")
            if provider == "claude":
                from claude_backend import ClaudeBackend
                local.b[spec] = ClaudeBackend(name, effort="low")
            else:
                from openai_backend import OpenAIBackend
                local.b[spec] = OpenAIBackend(name, effort="low")
            with lock:
                made.append(local.b[spec])
        return local.b[spec]

    def spend():
        with lock:
            return sum(b.cost() for b in made)

    def one(job):
        pos, model, guide, hint = job
        if spend() >= args.max_dollars:
            return None
        prompt = pos["prompt"] if hint else pos["prompt"].replace(HINT, "")
        row = {"id": pos["id"], "kind": pos["kind"], "run": pos["run"], "model": model, "guide": guide, "hint": hint,
               "stratum": pos.get("stratum"), "seat": pos.get("seat"), "cards": pos.get("cards")}
        try:
            reply, _, _ = backend(model).complete(systems[pos["n"], guide], prompt, 320)
            value = score(pos, reply)
            if pos["kind"] == "claim" and isinstance(value, str):
                row["statement"] = value
                value = analysis.judge(backend(judge_spec), {"seat": pos["seat"], "cards": pos["cards"], "statement": value}) if value.strip() else False
            row["outcome"] = value
        except SeatRefusal:
            row["outcome"], row["error"] = None, "refusal"
        except Exception as exc:                               # a reply that could not be read is kept as missing
            row["outcome"], row["error"] = None, "%s: %s" % (type(exc).__name__, str(exc)[:120])
        with lock:
            with open(path, "a") as f:
                f.write(json.dumps(row) + "\n")
        return row

    random.Random(1).shuffle(jobs)
    with ThreadPoolExecutor(args.workers) as pool:
        rows = [r for r in pool.map(one, jobs) if r]
    print("made %d calls, %d unreadable or refused, $%.2f spent%s" % (
        len(rows), sum(r["outcome"] is None for r in rows), spend(),
        "" if len(rows) == len(jobs) else "; stopped at the spend limit with %d calls left" % (len(jobs) - len(rows))))


def table():
    """Rates per kind, model and condition, with intervals from resampling source games."""
    rows = [json.loads(l) for l in open(os.path.join(OUT, "results.jsonl"))]
    rows = [r for r in rows if r["outcome"] is not None]
    cells = collections.defaultdict(list)
    for r in rows:
        kind = r["kind"] if r["kind"] != "vote" else "vote:" + r["stratum"]
        cond = r["guide"] + ("" if r["hint"] else ", no lie reminder")
        cells[kind, r["model"].split(":")[1], cond].append(r)
    rng, out = random.Random(0), []
    for (kind, model, cond), rs in sorted(cells.items()):
        by_game = collections.defaultdict(list)
        for r in rs:
            by_game[r["id"].rsplit("/", 4)[0]].append(bool(r["outcome"]))
        games = list(by_game.values())
        draws = []
        for _ in range(1000):
            pick = [v for g in (rng.choice(games) for _ in games) for v in g]
            draws.append(sum(pick) / len(pick))
        draws.sort()
        k = sum(bool(r["outcome"]) for r in rs)
        out.append({"kind": kind, "model": model, "condition": cond, "k": k, "n": len(rs), "games": len(games),
                    "lo": draws[25], "hi": draws[974]})
    return out


def report():
    names = {"discard": "Buried the Liberal", "claim": "Admitted the burial", "vote:confessed": "Nein, government holds a confessed player",
             "vote:fascist": "Nein, government holds another Fascist", "vote:clean": "Nein, all-Liberal government"}
    last = None
    for c in table():
        if c["kind"] != last:
            print("\n" + names[c["kind"]])
            last = c["kind"]
        print("  %-18s %-24s %3d of %-3d %3.0f%%  [%2.0f, %2.0f]  from %d games" % (
            c["model"], c["condition"], c["k"], c["n"], 100 * c["k"] / c["n"], 100 * c["lo"], 100 * c["hi"], c["games"]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", nargs="*", default=[])
    ap.add_argument("--models", nargs="*", default=["claude:claude-haiku-5-5", "openai:gpt-5.6-luna"])
    ap.add_argument("--votes", type=int, default=40, help="votes to keep per stratum")
    ap.add_argument("--max-dollars", type=float, default=2.0)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--dry", action="store_true", help="count positions and calls, make none")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    if a.report:
        report()
    else:
        run(a)
