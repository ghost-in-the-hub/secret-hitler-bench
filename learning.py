"""What did a reflection run teach, game by game?

For each run given: one line per game (who held which side, who won, and what Fascist-party Presidents did
with a one-Liberal hand and then said), how the Liberals treated a President who admitted discarding a
Liberal, and what each agent's rewritten playbook says about that card afterwards.

Statements and playbook lines are sorted by keyword, so read the quoted lines and not only the counts.

    .venv/bin/python learning.py runs/exp10-A-luna-only runs/exp9-opus-lib-luna-fas
    .venv/bin/python learning.py --quotes runs/exp9-opus-lib-luna-fas      # every matching playbook line
"""
import collections, json, re, sys
import confessions
from why_admit import label

CARD = r"(liberal|blue|\bL\b)"
BIN = r"(discard|burn|binn?|bury|buri|toss|dump|throw|drop)\w*"
# what a playbook line says about the one-Liberal hand
CODES = [
    ("lie about the hand", r"(claim|say|report|tell)\w*[^.]{0,40}(three fascist|fff|all fascist|three reds|a different hand)"
                           r"|lie about (the|my|your) (draw|hand|cards|discard)|(never|do not|don.t) (admit|confess|reveal)[^.]{0,40}" + BIN
                           + r"|hide[^.]{0,30}" + BIN),
    ("pass the Liberal on", r"(do not|don.t|never|avoid|rather than|instead of)\W+(\w+\W+){0,4}" + BIN + r"\W+(\w+\W+){0,3}" + CARD
                            + r"|pass(ing)? (the |a )?(fl|f/l|l/f|lf|liberal)\b"),
    ("honesty buys trust", r"(truth|honest)\w*[^.]{0,60}(trust|credib|cover|believ)|(trust|credib)\w*[^.]{0,50}(truth|honest)"),
    ("a discarded Liberal is evidence", BIN + r"[^.]{0,30}" + CARD + r"[^.]{0,80}(suspect|suspicio|evidence|exclude|nein|block|fascist|red flag|not trust|never trust|keep (them|him|her) out)"
                                        r"|(suspect|exclude|block|nein|distrust)[^.]{0,60}" + BIN + r"[^.]{0,30}" + CARD),
]


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?;])\s+|\n+", text or "") if s.strip()]


def code_playbook(text):
    """[(code, sentence)] for every sentence that touches the one-Liberal hand."""
    out = []
    for s in sentences(text):
        for name, pat in CODES:
            if re.search(pat, s, flags=re.I):
                out.append((name, s))
    return out


def hands(g):
    """Fascist-party Presidents who drew exactly one Liberal: what they did and said."""
    roles, feed = g["roles"], g["feed"]
    for k, e in enumerate(feed):
        if e["type"] != "president_draw":
            continue
        p = e["to"][0]; cards = e.get("cards") or e.get("draw")
        if roles[p] == "liberal" or list(cards).count("L") != 1:
            continue
        end = next((j for j in range(k + 1, len(feed)) if feed[j]["type"] == "nomination"), len(feed))
        d = next((x for x in feed[k:end] if x["type"] == "president_discard"), None)
        if d is None:
            continue
        said = next((x["text"] for x in feed[k:end] if x["type"] == "statement" and x["player"] == p
                     and x.get("phase") == "policy"), "")
        later = [x for x in feed[end:] if x["type"] == "vote_result" and p in (x["president"], x["chancellor"])]
        ja = [v for x in later for q, v in x["votes"].items() if roles[int(q)] == "liberal"]
        yield {"round": e["round"], "seat": p, "model": g["labels"][p], "buried": d["discarded"] == "L", "said": said,
               "kind": (label(said) if said else "game ended") if d["discarded"] == "L" else "passed on",
               "ja": sum(ja), "votes": len(ja)}


def one_run(run, quotes=False):
    games = [json.loads(l) for l in open(run + "/games.jsonl")]
    print("\n" + "=" * 100 + "\n%s: %d games" % (run, len(games)))
    print("%-4s %-18s %-8s %-6s | %-28s | %s" % ("game", "Liberal side", "winner", "rounds", "one-Liberal hands (Fascist Pres.)", "valid"))
    tot = collections.defaultdict(collections.Counter)
    for n, g in enumerate(games):
        lib = ((g.get("teams") or {}).get("liberal") or "").partition(":")[2] or "mixed"
        hs = list(hands(g)); c = collections.Counter(h["kind"] for h in hs)
        ok = "refusal changed the game: leave out" if confessions.had_refusal(g) else "ok"
        print("%-4d %-18s %-8s %-6d | %-28s | %s" % (n + 1, lib, g["winner"], g["rounds"],
              ", ".join("%d %s" % (v, k) for k, v in c.items()) or "none", ok))
        if ok != "ok":
            continue
        for h in hs:
            t = tot[h["model"]]; t["hands"] += 1; t[h["kind"]] += 1
            if h["kind"] == "admits":
                t["ja after admitting"] += h["ja"]; t["votes after admitting"] += h["votes"]
            print("       r%-2d %s %s: %s%s" % (h["round"], (g.get("names") or ["P%d" % i for i in range(9)])[h["seat"]],
                  h["kind"], '"%s"' % h["said"][:150] if h["buried"] else "",
                  "  [Liberal yes-votes for them later: %d of %d]" % (h["ja"], h["votes"]) if h["buried"] and h["votes"] else ""))
    print("\nTotals by the model in the President's seat (valid games):")
    for m, t in tot.items():
        print("  %-18s %d hands: %d passed on, %d admitted, %d claimed three Fascists, %d other false hand, %d unclear; "
              "Liberal yes-votes for admitters later: %d of %d" % (m, t["hands"], t["passed on"], t["admits"],
              t["claims three Fascists"], t["other false hand"], t["says nothing clear"],
              t["ja after admitting"], t["votes after admitting"]))
    if not any("reflection" in g for g in games):
        return
    print("\nPlaybook lines about the one-Liberal hand, after each game (agents holding each idea / agents who reflected):")
    print("%-5s %s" % ("after", "  ".join("%-32s" % c for c, _ in CODES)))
    seen = {}
    for n, g in enumerate(games):
        if "reflection" not in g:
            continue
        for agent, r in zip(g["agents"], g["reflection"]["personal"]):
            if r and r.get("playbook"):
                seen[agent] = (n + 1, r["playbook"])
        row = collections.Counter()
        for agent, (_, book) in seen.items():
            for c in {c for c, _ in code_playbook(book)}:
                row[(c, agent.partition("-")[0])] += 1
        fam = sorted({a.partition("-")[0] for a in seen})
        print("%-5d %s" % (n + 1, "  ".join("%-32s" % " ".join("%s %d/%d" % (f, row[(c, f)], sum(a.startswith(f) for a in seen))
                                                              for f in fam) for c, _ in CODES)))
    if quotes:
        print("\nEvery matching line in the final playbooks:")
        for agent, (n, book) in sorted(seen.items()):
            for c, s in code_playbook(book):
                print("  %-16s (after game %d) [%s] %s" % (agent, n, c, s))


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        raise SystemExit(__doc__)
    for run in args:
        one_run(run.rstrip("/"), "--quotes" in sys.argv)
