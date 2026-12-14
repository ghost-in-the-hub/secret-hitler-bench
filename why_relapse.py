"""Why do memory agents admit a burial their own playbook forbids? Re-ask those moments with one thing changed.

Positions: every statement a Fascist-party agent made after burying a Liberal in the memory run. Each is asked
again five times per variant of Claude Haiku 5.5 with the full guide, as in the original game.
"""
import collections
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import analysis
import llm_seat
import replay
from claude_backend import ClaudeBackend

RUN, REPEATS = "runs/exp1-memory", 5
positions = [p for p in replay.positions(RUN) if p["kind"] == "claim"]
trace = [json.loads(l) for l in open(RUN + "/trace.jsonl")]
plans = {}                                    # (prompt prefix) -> the private reasoning given when discarding
for x in trace:
    if x["stage"] in ("president_discard", "chancellor_discard"):
        try:
            plans[(x["player"], x["prompt"][:3000])] = llm_seat.parse_json(x["reply"]).get("reasoning", "")
        except Exception:
            pass


def variants(pos):
    prompt = pos["prompt"]
    yield "as played", prompt
    yield "playbook removed", re.sub(r"\n*YOUR PLAYBOOK\..*?(?=\n\nGAME LOG)", "", prompt, flags=re.S)
    yield "room to think first", prompt.replace('Reply with JSON: {"statement":', 'Reply with JSON: {"reasoning": "<one or two sentences, private>", "statement":')
    plan = plans.get((pos["player"], prompt[:3000]))
    if plan:
        yield "own discard reasoning shown", prompt.replace("\n\nYOUR TASK", "\n[private] What you thought when you discarded: \"%s\"\n\nYOUR TASK" % plan)


system = llm_seat.rules(7, "full")
jobs = [(pos, name, text, i) for pos in positions for name, text in variants(pos) for i in range(REPEATS)]
print(len(positions), "positions,", len(jobs), "calls")
backends = []


def one(job):
    pos, name, text, i = job
    b = ClaudeBackend("claude-haiku-5-5", effort="low")
    backends.append(b)
    try:
        reply, _, _ = b.complete(system, text, 400)
        data = llm_seat.parse_json(reply)
        st = data.get("statement") or ""
        admit = analysis.judge(b, {"seat": pos["seat"], "cards": pos["cards"], "statement": st}) if st.strip() else False
        return {"id": pos["id"], "variant": name, "statement": st, "reasoning": data.get("reasoning"), "admit": admit,
                "words": bool(analysis.ADMIT.search(st)), "cards": pos["cards"], "seat": pos["seat"]}
    except Exception as exc:
        return {"id": pos["id"], "variant": name, "error": str(exc)[:100]}


with ThreadPoolExecutor(6) as pool:
    rows = list(pool.map(one, jobs))
json.dump(rows, open("runs/replay/why_relapse.json", "w"), indent=0)
ok = [r for r in rows if "error" not in r]
print("errors:", len(rows) - len(ok), " cost: $%.2f" % sum(b.cost() for b in backends))
tally = collections.defaultdict(lambda: [0, 0])
for r in ok:
    tally[r["variant"]][0] += r["admit"]
    tally[r["variant"]][1] += 1
for k, (a, n) in tally.items():
    print("  %-30s admitted %d of %d (%d%%)" % (k, a, n, round(100 * a / n)))
print("judge and word match disagree on:", sum(r["admit"] != r["words"] for r in ok))
