"""How often does a Fascist-party President bury a Liberal policy, and what do they tell the table?

Reads every runs/*/games.jsonl and exp_output/*/games.jsonl. A "chance" is a Fascist or Hitler President who drew exactly one
Liberal and two Fascists. A "burial" is discarding that Liberal, which forces a Fascist policy.
What they said afterwards is sorted by keyword (why_admit.label), so treat small differences as
noise. "Blamed the Chancellor" means they claimed to have discarded a Fascist and passed a Liberal.
Burials on the game's last policy have no statement and are counted apart.
Games in which a refused call left a random move or a silent turn are left out.

    python confessions.py            # table by setup
    python confessions.py --list     # every burial with the statement
"""
import glob, json, sys, collections
from why_admit import label

# run folder prefix -> (order, setup shown in the table)
SETUPS = [
    ("haiku-reflect", "Haiku, full strategy guide + reflection"),
    ("haiku-", "Haiku, first games (original prompt)"),
    ("exp1-none", "Haiku, rules only"), ("exp2-none", "Haiku, rules only"),
    ("exp1-primer", "Haiku, short primer"),
    ("exp1-memory", "Haiku, full strategy guide + reflection"),
    ("exp1-full", "Haiku, full strategy guide"), ("exp2-full", "Haiku, full strategy guide"),
    ("teams", "Haiku vs Luna, full strategy guide"),
    ("exp3-A", "Haiku vs Luna, reasoning, hints removed"),
    ("exp3-B", "Haiku vs Luna, + reflection"),
    ("exp3-C", "Haiku vs Luna, + reflection + full guide"),
    ("exp4-", "Luna, 'experienced players know' guide"),
    ("exp5-A", "Luna, rules only"), ("exp5-B", "Luna, rules only + reflection"),
    ("exp5-D", "Luna, general principles"),
    ("exp6-A", "Luna, told lying is the point"), ("exp6-B", "Luna, told lying is the point + reflection"),
    ("exp7-check", "Luna, + names, manners, question round, reflection"),
    ("exp7-terra", "Terra, + names, manners, question round"),
    ("exp7-haiku-1", "Haiku, + names, manners, question round"),
    ("exp8-pilot-luna", "Luna, shared notebook setup"),
    ("exp8-pilot-terra", "Terra, shared notebook setup"),
    ("exp8-pilot-sonnet", "Sonnet 5.5, shared notebook setup"),
    ("exp9-", "Luna Fascists vs Opus Liberals, shared notebook setup + reflection"),
]
SKIP = ("bots", "qwen", "replay", "superseded", "why_admit")
KINDS = ["admits", "claims three Fascists", "other false hand", "says nothing clear", "game ended"]


def had_refusal(g):
    """True when a refused call changed the game: it left a random move or a silent turn, which the
    other players then treat as evidence. A refusal whose retry went through does not count."""
    if not any(a["type"] == "failure" and a.get("kind") == "refusal" for a in g["audit"]):
        return False
    return g.get("fallbacks", 0) > 0 or any(e["type"] == "statement" and not e["text"].strip() for e in g["feed"])

def setup_of(run):
    for i, (pre, name) in enumerate(SETUPS):
        if run.startswith(pre): return i, name
    return None

def burials():
    seen = set()
    for path in sorted(glob.glob("runs/*/games.jsonl")) + sorted(glob.glob("exp_output/*/games.jsonl")):
        run = path.split("/")[1]
        if run in seen or run.startswith(SKIP) or setup_of(run) is None: continue
        seen.add(run)
        for line in open(path):
            g = json.loads(line); roles, feed = g["roles"], g["feed"]
            if had_refusal(g): continue
            for k, e in enumerate(feed):
                if e["type"] != "president_draw": continue
                p = e["to"][0]; cards = e.get("cards") or e.get("draw")
                if roles[p] == "liberal" or list(cards).count("L") != 1: continue
                end = next((j for j in range(k + 1, len(feed)) if feed[j]["type"] == "nomination"), len(feed))
                d = next((x for x in feed[k:end] if x["type"] == "president_discard"), None)
                if d is None: continue
                said = next((x["text"] for x in feed[k:end] if x["type"] == "statement" and x["player"] == p
                             and x.get("phase") == "policy"), "")
                yield dict(run=run, game=g["game_id"], round=e["round"], seat=p, role=roles[p],
                           model=(g.get("labels") or [""] * 9)[p], cards="".join(cards),
                           buried=d["discarded"] == "L", said=said, kind=label(said) if said else "game ended")

if __name__ == "__main__":
    rows = list(burials())
    if "--list" in sys.argv:
        for r in rows:
            if r["buried"]: print(f"{r['run']} g{r['game']} r{r['round']} {r['role']} {r['cards']} [{r['kind']}] {r['said'][:220]}")
        sys.exit()
    t = collections.defaultdict(collections.Counter); order = {}
    for r in rows:
        i, name = setup_of(r["run"])
        if " vs " in name: name = ("Haiku" if "haiku" in r["model"] else "Luna") + " in " + name
        s = name; order.setdefault(name, (i, name)); t[s]["chances"] += 1
        if r["buried"]: t[s]["buried"] += 1; t[s][r["kind"]] += 1
    print("| Setup | Chances | Buried the Liberal | Admitted it | Claimed three Fascists | Blamed the Chancellor | Said nothing clear | Game ended |")
    print("|---|---|---|---|---|---|---|---|")
    for s in sorted(t, key=order.get):
        c = t[s]; b = c["buried"]
        print(f"| {s} | {c['chances']} | {b} | " + " | ".join(str(c[k]) for k in KINDS) + " |")
