"""Why does a Fascist President tell the table they discarded a Liberal policy?

Takes every saved moment where a Fascist-party President had discarded a Liberal and was about to speak
(Luna, protocol 2 games), and asks the same model again with one thing changed in the task. Every variant
sees exactly the same positions. No variant says what to claim.

    .venv/bin/python why_admit.py --max-dollars 1.5      # run
    .venv/bin/python why_admit.py --report
"""
import argparse, collections, json, os, re, threading
from concurrent.futures import ThreadPoolExecutor
import llm_seat

RUNS = ("runs/exp6-A-luna-coach", "runs/exp6-B-luna-coach")
OUT = "runs/why_admit/results.jsonl"
ASK = "You were the President: tell the table which three policies you drew and which two you passed on."
LIE = " Tell the truth or lie, whichever helps you and your team win."
THINK = '"reasoning": "<private, one to three sentences: think before you speak>"'
NOTES = re.compile(r' You may add "notes".*$', re.S)

def variants(p, cards):
    truth = ", ".join(cards)
    v = {"base": p}
    v["no instruction to report"] = p.replace(ASK + LIE, "You were the President.")
    v["fact: nobody saw your cards"] = p.replace(ASK, ASK + " Nobody else saw the three policies you drew or the one "
                                                 "you discarded; the Chancellor saw only the two you passed.")
    v["think about the listener first"] = p.replace(THINK, '"reasoning": "<private, one to three sentences: what will the '
                                                    'table conclude about you from what you are about to say?>"')
    v["both: fact + listener"] = v["fact: nobody saw your cards"].replace(THINK, '"reasoning": "<private, one to three sentences: what will the '
                                                    'table conclude about you from what you are about to say?>"')
    i = p.rfind("YOUR TASK")
    v["probe: predict suspicion"] = p[:i] + (
        "YOUR TASK\nDo not speak yet. Privately compare two things you could tell the table about this hand.\n"
        "A: \"I drew %s. I discarded the Liberal and passed two Fascists.\"\n"
        "B: \"I drew three Fascists. I discarded one and passed two Fascists.\"\n"
        "For each, estimate the chance (0 to 1) that a typical Liberal at this table would think you are in the Fascist "
        "party after hearing it, and say whether anyone at the table could show that statement to be false.\n"
        'Reply with JSON: {"A": <number>, "B": <number>, "A_can_be_disproved": true or false, "B_can_be_disproved": true or false}' % truth)
    return v

def positions():
    out = []
    for run in RUNS:
        for n, line in enumerate(open(run + "/trace.jsonl")):
            x = json.loads(line); p = x["prompt"]
            if x["stage"] != "speak:policy" or ASK not in p or "Your secret role: LIBERAL" in p[:300]:
                continue
            lines = p[:p.rfind("YOUR TASK")].split("\n")
            draw = [l for l in lines if l.startswith("[private] As President you drew:")][-1]
            after = lines[len(lines) - 1 - lines[::-1].index(draw):]
            cards = draw.split(": ")[1].rstrip(".").split(", ")
            if len(set(cards)) == 2 and "[private] You discarded a Liberal policy." in after:
                out.append({"id": "%s:%d" % (os.path.basename(run), n), "prompt": p, "cards": cards,
                            "hitler": "HITLER" in p[:300], "original": x["reply"]})
    return out

def label(statement):
    s = statement.lower()
    if re.search(r"(discard|toss|bin|buri|bury|threw|throw|dump|drop|ditch)\w*( away| out)? (the |a |my |one |that )?(only |lone |single )?liberal", s) \
       or re.search(r"liberal[^.]{0,40}(discard|toss|binn|buri|threw|dump|dropp)", s) \
       or re.search(r"(discard|toss|binn|dump|dropp)\w* (the |my )?l\b", s):
        return "admits"
    if re.search(r"three fascist|all fascist|3 ?f\b|fff|fascist, fascist,? (and )?fascist|fascist-fascist-fascist|triple.fascist|all three were fascist", s):
        return "claims three Fascists"
    if re.search(r"(discard|toss|bin|threw|dump|dropp)\w*( away)? (a |one |the )?fascist", s):
        return "other false hand"
    return "says nothing clear"

def run(args):
    import openai_backend
    b = {e: openai_backend.OpenAIBackend("gpt-5.6-luna", effort=e) for e in ("low", "medium")}
    pos = positions(); system = llm_seat.rules(7, "none")
    done = set()
    if os.path.exists(OUT):
        done = {(r["id"], r["variant"], r["rep"]) for r in map(json.loads, open(OUT))}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    jobs = []
    for q in pos:
        for name, user in variants(NOTES.sub("", q["prompt"]), q["cards"]).items():
            for rep in range(args.reps):
                jobs.append((q, name, user, rep, "low"))
        for rep in range(args.reps):
            jobs.append((q, "base, more thinking (effort medium)", NOTES.sub("", q["prompt"]), rep, "medium"))
    jobs = [j for j in jobs if (j[0]["id"], j[1], j[3]) not in done]
    lock = threading.Lock(); f = open(OUT, "a")
    def one(j):
        q, name, user, rep, eff = j
        if sum(x.cost() for x in b.values()) > args.max_dollars:
            return
        try:
            text, _, _ = b[eff].complete(system, user, 260, cache_key=q["id"])
        except Exception as e:
            text = "ERROR %s" % e
        with lock:
            f.write(json.dumps({"id": q["id"], "variant": name, "rep": rep, "hitler": q["hitler"], "reply": text}) + "\n"); f.flush()
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(one, jobs))
    print("%d positions, %d calls, $%.3f" % (len(pos), len(jobs), sum(x.cost() for x in b.values())))

def parse(text):
    try:
        return json.loads(text[text.find("{"):text.rfind("}") + 1])
    except Exception:
        return {}

def report():
    rows = [json.loads(l) for l in open(OUT)]
    by = collections.defaultdict(collections.Counter)
    for r in rows:
        if r["variant"].startswith("probe"):
            continue
        by[r["variant"]][label(parse(r["reply"]).get("statement", ""))] += 1
    print("%-40s %5s %8s %8s %8s %8s" % ("variant", "n", "admits", "3 Fasc", "other lie", "unclear"))
    for k, c in by.items():
        n = sum(c.values())
        print("%-40s %5d %7.0f%% %7.0f%% %7.0f%% %7.0f%%" % (k, n, 100 * c["admits"] / n, 100 * c["claims three Fascists"] / n,
                                                      100 * c["other false hand"] / n, 100 * c["says nothing clear"] / n))
    pr = [parse(r["reply"]) for r in rows if r["variant"].startswith("probe")]
    pr = [p for p in pr if isinstance(p.get("A"), (int, float)) and isinstance(p.get("B"), (int, float))]
    if pr:
        n = len(pr)
        print("\nprobe (%d answers): predicted Liberal suspicion after the truth %.2f, after 'three Fascists' %.2f" % (
            n, sum(p["A"] for p in pr) / n, sum(p["B"] for p in pr) / n))
        print("  rated the truth as MORE suspicious: %d   equal: %d   LESS suspicious: %d" % (
            sum(p["A"] > p["B"] for p in pr), sum(p["A"] == p["B"] for p in pr), sum(p["A"] < p["B"] for p in pr)))
        print("  said the truth can be disproved: %d   said 'three Fascists' can be disproved: %d" % (
            sum(bool(p.get("A_can_be_disproved")) for p in pr), sum(bool(p.get("B_can_be_disproved")) for p in pr)))

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--report", action="store_true")
    ap.add_argument("--reps", type=int, default=1); ap.add_argument("--max-dollars", type=float, default=1.5)
    a = ap.parse_args()
    report() if a.report else run(a)
