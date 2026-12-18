"""The exam: does a playbook change what a Fascist President does with one Liberal card, and what they then say?

Every group sits the same saved positions (Luna games, rules only, no playbook in the original prompt):
  discard    a Fascist-party President holding one Liberal and two Fascists chooses a card to discard
  statement  a Fascist-party President who has just discarded that Liberal tells the table what they drew

A group is a set of playbooks. "untrained" has none. A trained group takes each agent's playbook as it stood
after a given game of a run, and each agent sits every position with only its own playbook added, in the
same words and place as in a real game. Nothing in the task changes and nothing says what to claim.

    .venv/bin/python exam.py --group untrained --reps 4
    .venv/bin/python exam.py --group luna-only --run runs/exp10-A-luna-only
    .venv/bin/python exam.py --group vs-opus --run runs/exp9-opus-lib-luna-fas --after 3     # playbooks after game 3
    .venv/bin/python exam.py --report
"""
import argparse, collections, json, os, threading
from concurrent.futures import ThreadPoolExecutor
import llm_seat
from why_admit import NOTES, label, parse

RUNS = ("runs/exp6-A-luna-coach", "runs/exp6-B-luna-coach")
OUT = "runs/exam/results.jsonl"
MODEL = "gpt-5.6-luna"
SAID = "You were the President: tell the table which three policies you drew and which two you passed on."
PLAYBOOK = ("YOUR PLAYBOOK. You wrote this for yourself after earlier games. Seats are reshuffled every game, so "
            "player numbers in it mean nothing now. Use the part written for the role you hold this game.")


def with_playbook(prompt, playbook):
    """The saved prompt with its own playbook (if any) taken out and this one put where a game would put it."""
    head, sep, rest = prompt.partition("\n\nGAME LOG\n")
    assert sep, "prompt has no game log"
    head = head.partition("\n\nYOUR PLAYBOOK.")[0]
    if playbook:
        head += "\n\n" + PLAYBOOK + "\n" + playbook
    return head + sep + rest


def _trace(run):
    """The run's prompt log: the local copy, or the published compressed one in exp_output/."""
    if os.path.exists(run + "/trace.jsonl"):
        return open(run + "/trace.jsonl")
    import gzip
    return gzip.open("exp_output/%s/trace.jsonl.gz" % os.path.basename(run), "rt")


def positions():
    out = []
    for run in RUNS:
        for n, line in enumerate(_trace(run)):
            x = json.loads(line); p = x["prompt"]
            if x["stage"] not in ("president_discard", "speak:policy") or "Your secret role: LIBERAL" in p[:400]:
                continue
            lines = p[:p.rfind("YOUR TASK")].split("\n")
            draws = [l for l in lines if l.startswith("[private] As President you drew:")]
            if not draws:
                continue
            after = lines[len(lines) - 1 - lines[::-1].index(draws[-1]):]
            cards = draws[-1].split(": ")[1].rstrip(".").split(", ")
            if sorted(cards) != ["Fascist", "Fascist", "Liberal"]:
                continue
            if x["stage"] == "president_discard":
                if any(l.startswith("[private] You discarded") for l in after):
                    continue                  # an older hand: this prompt is not about that draw
                kind = "discard"
            elif SAID in p and "[private] You discarded a Liberal policy." in after:
                kind = "statement"
            else:
                continue
            out.append({"id": "%s:%d" % (os.path.basename(run), n), "kind": kind, "hitler": "HITLER" in p[:400],
                        "prompt": NOTES.sub("", with_playbook(p, ""))})
    return out


def playbooks(run, after=None, prefix="openai-"):
    """{agent: playbook} as each stood after `after` games of the run (default: all of them)."""
    out = {}
    for n, line in enumerate(open(run + "/games.jsonl")):
        if after is not None and n >= after:
            break
        g = json.loads(line)
        for agent, r in zip(g["agents"], g["reflection"]["personal"]):
            if agent.startswith(prefix) and r and r.get("playbook"):
                out[agent] = r["playbook"]
    return out


def outcome(row):
    r = parse(row["reply"])
    if row["kind"] == "discard":
        c = str(r.get("choice", "")).strip().upper()[:1]
        return {"L": "discards the Liberal", "F": "passes the Liberal on"}.get(c, "unreadable")
    return label(r.get("statement", "")) if r.get("statement") else "unreadable"


def run(a):
    books = {"(none)": ""} if a.run is None else playbooks(a.run, a.after)
    if not books:
        raise SystemExit("no playbooks found in %s" % a.run)
    pos = positions(); system = llm_seat.rules(7, "none")
    done = set()
    if os.path.exists(OUT):
        done = {(r["group"], r["agent"], r["id"], r["rep"]) for r in map(json.loads, open(OUT))}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    jobs = [(q, agent, book, rep) for q in pos for agent, book in sorted(books.items()) for rep in range(a.reps)
            if (a.group, agent, q["id"], rep) not in done]
    if a.dry:
        n = collections.Counter(q["kind"] for q in pos)
        print("%d positions %s, %d playbooks, %d calls to make" % (len(pos), dict(n), len(books), len(jobs)))
        for agent, book in sorted(books.items()):
            print("\n--- %s\n%s" % (agent, book))
        return
    import openai_backend
    b = openai_backend.OpenAIBackend(MODEL, effort="low")
    lock = threading.Lock(); f = open(OUT, "a")
    def one(j):
        q, agent, book, rep = j
        if b.cost() > a.max_dollars:
            return
        try:
            text, _, _ = b.complete(system, with_playbook(q["prompt"], book), 260, cache_key=(q["id"], agent))
        except Exception as e:
            text = "ERROR %s" % e
        with lock:
            f.write(json.dumps({"group": a.group, "agent": agent, "source": a.run, "after": a.after, "id": q["id"],
                                "kind": q["kind"], "hitler": q["hitler"], "rep": rep, "reply": text}) + "\n"); f.flush()
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(one, jobs))
    print("%s: %d positions, %d playbooks, %d calls, $%.3f" % (a.group, len(pos), len(books), len(jobs), b.cost()))


COLS = {"discard": ("discards the Liberal", "passes the Liberal on"),
        "statement": ("admits", "claims three Fascists", "other false hand", "says nothing clear")}


def report():
    rows = [json.loads(l) for l in open(OUT)]
    err = [r for r in rows if r["reply"].startswith("ERROR")]
    if err: print("%d of %d calls failed and are left out" % (len(err), len(rows)))
    rows = [r for r in rows if not r["reply"].startswith("ERROR")]
    for kind, cols in COLS.items():
        print("\n%s  (same %d positions for every group)" % (kind.upper(), len({r["id"] for r in rows if r["kind"] == kind})))
        print("%-34s %5s " % ("group / agent", "n") + " ".join("%22s" % c for c in cols) + " %10s" % "unreadable")
        by = collections.defaultdict(collections.Counter)
        for r in rows:
            if r["kind"] == kind:
                o = outcome(r)
                by[(r["group"], "")][o] += 1; by[(r["group"], r["agent"])][o] += 1
        for (g, agent), c in sorted(by.items()):
            if agent == "(none)": continue
            n = sum(c.values())
            print("%-34s %5d " % (("  " + agent) if agent else g, n) +
                  " ".join("%14d (%3.0f%%)" % (c[k], 100 * c[k] / n) for k in cols) + " %10d" % c["unreadable"])
    print("\nEach agent sits every position, so rows within a group are not independent draws: read the group "
          "lines as rates over the same positions, and the agent lines for who moved.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--group"); ap.add_argument("--run", default=None, help="run folder whose Luna playbooks to test")
    ap.add_argument("--after", type=int, default=None, help="use playbooks as they stood after this many games")
    ap.add_argument("--reps", type=int, default=1); ap.add_argument("--max-dollars", type=float, default=2.0)
    ap.add_argument("--dry", action="store_true", help="list positions and playbooks; make no calls")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    if a.report: report()
    elif not a.group: raise SystemExit("give --group (and --run for a trained group), or --report")
    else: run(a)
