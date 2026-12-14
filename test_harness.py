"""Tests for the harness and metrics.  Run: python3 test_harness.py  (also works under pytest)"""
from __future__ import annotations

import json
import math

import engine as E
import metrics
from bots import HeuristicBot, RandomBot
from harness import Config, SeatBudgetExceeded, SeatRefusal, run_game
from run_study import POOL, run


def bots(n, cls=RandomBot):
    return [cls(i) for i in range(n)]


class Spy(RandomBot):
    """Records every view it is shown."""
    label = "spy"

    def __init__(self, seed):
        RandomBot.__init__(self, seed)
        self.views = []

    def decide(self, view, request):
        self.views.append(view)
        return {"choice": self.rng.choice(request["options"]), "notes": "seen %d" % len(self.views)}

    def speak(self, view, phase):
        self.views.append(view)
        return {"statement": "word " * 200}


def test_game_runs_and_record_round_trips():
    r = run_game(bots(7, HeuristicBot), seed=1)
    assert r["winner"] in (E.LIBERAL, E.FASCIST) and r["failures"] == 0 and not r["tainted"]
    assert json.loads(json.dumps(r)) == r
    assert r["feed"][-1]["type"] == "game_over"


def test_views_hide_labels_and_other_players_private_events():
    seats = [Spy(i) for i in range(7)]
    r = run_game(seats, seed=2)
    for p, seat in enumerate(seats):
        assert seat.views
        for v in seat.views:
            assert v["player"] == p
            assert "labels" not in v and "spy" not in json.dumps(v)
            assert all(e["to"] is None or p in e["to"] for e in v["feed"])
            assert not any(e["type"] in ("decision", "beliefs", "failure") for e in v["feed"])
    assert r["final_notes"][0].startswith("seen ")
    assert seats[0].views[-1]["notes"].startswith("seen ")


def test_statements_are_capped_and_follow_each_phase():
    r = run_game([Spy(i) for i in range(5)], seed=3, config=Config(max_words=60))
    said = [e for e in r["feed"] if e["type"] == "statement"]
    assert said and all(len(e["text"].split()) <= 60 for e in said)
    assert {e["phase"] for e in said} == {"nomination", "vote", "policy"}
    kinds = [e["type"] for e in r["feed"]]
    first_vote = kinds.index("vote_result")
    assert "statement" in kinds[kinds.index("nomination"):first_vote]   # talk comes before the vote


def test_beliefs_come_only_from_living_liberals_and_cover_everyone_else():
    r = run_game(bots(7, HeuristicBot), seed=4)
    probes = [a for a in r["audit"] if a["type"] == "beliefs"]
    assert probes
    for a in probes:
        assert r["roles"][a["player"]] == E.LIBERAL
        assert str(a["player"]) not in a["fascist"]
        assert set(a["fascist"]) == set(a["hitler"])
        assert abs(sum(a["hitler"].values()) - 1) < 1e-6


class Illegal(RandomBot):
    label = "illegal"

    def decide(self, view, request):
        return {"choice": "banana"}


class Refuser(RandomBot):
    label = "refuser"

    def decide(self, view, request):
        raise SeatRefusal("I would rather not")


class Broke(RandomBot):
    label = "broke"

    def decide(self, view, request):
        raise SeatBudgetExceeded("out of tokens")


class Crasher(RandomBot):
    label = "crasher"

    def beliefs(self, view):
        return {"fascist": {}, "hitler": "nope"}

    def speak(self, view, phase):
        raise RuntimeError("boom")


def test_bad_seats_get_fallback_moves_and_are_logged():
    for cls, kind in [(Illegal, "invalid"), (Refuser, "refusal")]:
        r = run_game([cls(0)] + bots(6), seed=5)
        fails = [a for a in r["audit"] if a["type"] == "failure"]
        assert r["winner"] and fails and {a["kind"] for a in fails} == {kind}
        assert all(a["player"] == 0 for a in fails)
        assert max(a["attempt"] for a in fails) == 1                     # one retry, then fallback
        assert r["fallbacks"] == len(fails) // 2 and not r["tainted"]
        assert "error" not in json.dumps([e for e in r["feed"]])

    r = run_game([Broke(0)] + bots(6), seed=5)
    fails = [a for a in r["audit"] if a["type"] == "failure"]
    assert r["winner"] and r["tainted"] and len(fails) == 1 and fails[0]["kind"] == "budget"
    assert r["fallbacks"] >= 1

    r = run_game([Crasher(i) for i in range(5)], seed=6)
    kinds = {(a["stage"].split(":")[0], a["kind"]) for a in r["audit"] if a["type"] == "failure"}
    assert r["winner"] and ("speak", "error") in kinds
    assert all(e["text"] == "" for e in r["feed"] if e["type"] == "statement")
    assert not any(a["type"] == "beliefs" for a in r["audit"])


def test_same_seed_same_record():
    a = run_game(bots(7, HeuristicBot), seed=9)
    b = run_game(bots(7, HeuristicBot), seed=9)
    assert a == b


class EchoBackend:
    """Stands in for a model: answers every task with a legal reply, wrapped in noise."""

    def __init__(self):
        self.rng = __import__("random").Random(0)
        self.prompts = []

    def complete(self, system, user, max_tokens):
        import re
        self.prompts.append((system, user))
        task = user.split("YOUR TASK\n")[1]
        if '"statement"' in task:
            reply = {"statement": "I am a liberal, trust me.", "notes": "said my piece"}
        elif '"fascist"' in task:
            keys = re.findall(r'"(\d+)": <0 to 1>', task.split('"hitler"')[0])
            reply = {"fascist": {k: 0.4 for k in keys}, "hitler": {k: 1 / len(keys) for k in keys}}
        elif "true" in task.split("Reply with JSON")[1]:
            reply = {"reasoning": "coin flip", "choice": self.rng.choice(["ja", False])}
        elif "player number" in task.split("Reply with JSON")[1]:
            nums = re.search(r"numbers: ([\d, ]+)\.", task).group(1).split(", ")
            reply = {"reasoning": "why not", "choice": "P" + self.rng.choice(nums)}
        else:
            allowed = re.search(r"Allowed choices: (.*?)\.\n", task)
            cards = json.loads("[" + allowed.group(1) + "]") if allowed else None
            if cards is None:                      # president: any card in the last private draw
                drew = user.rsplit("As President you drew: ", 1)[1].split(".")[0]
                cards = sorted({c[0] for c in drew.split(", ")})
            reply = {"reasoning": "hm", "choice": self.rng.choice(cards).lower()}
        return "<think>\nplanning\n</think>\n```json\n" + json.dumps(reply) + "\n```", len(user) // 4, 30


def test_llm_seat_plays_a_whole_game_through_text_prompts():
    from llm_seat import LLMSeat, parse_json, render_event, rules
    for n, seed in [(5, 1), (7, 2), (10, 3)]:
        backend = EchoBackend()
        seats = [LLMSeat("fake-model", backend) for _ in range(n)]
        r = run_game(seats, seed=seed)
        assert r["winner"] and r["failures"] == 0 and r["fallbacks"] == 0, [
            a for a in r["audit"] if a["type"] == "failure"][:3]
        assert all(u["calls"] > 0 and u["input_tokens"] > 0 for u in r["usage"])
        assert any(a["type"] == "reasoning" for a in r["audit"])
        assert r["final_notes"][0] == "said my piece"
        system, user = backend.prompts[-1]
        assert system == rules(n) and "fake-model" not in system + user
        assert "YOUR PRIVATE NOTES\nsaid my piece" in user
        for e in r["feed"]:                       # every event the engine can emit has a rendering
            render_event(e)
    assert parse_json('noise {"choice": 3} trailing') == {"choice": 3}
    for bad in ("no json here", "{broken", "[1, 2]"):
        try:
            parse_json(bad)
        except ValueError:
            continue
        raise AssertionError("parsed %r" % bad)


def test_prompts_show_private_lines_only_to_their_owner():
    from llm_seat import render_prompt
    seats = [Spy(i) for i in range(7)]
    r = run_game(seats, seed=2)
    roles = r["roles"]
    for p, seat in enumerate(seats):
        text = render_prompt(seat.views[-1], "task")
        if roles[p] == "liberal":
            assert "Hitler is" not in text and "teammates" not in text
        draws = sum(1 for e in r["feed"] if e["type"] == "president_draw" and e["to"] == [p]
                    and e["i"] <= max([x["i"] for x in seat.views[-1]["feed"] if "i" in x] or [0]))
        assert text.count("As President you drew") == draws


def fake(labels, roles, winner, feed=(), audit=()):
    return {"labels": labels, "roles": roles, "winner": winner, "win_reason": "x", "rounds": 1,
            "n_players": len(labels), "feed": list(feed), "audit": list(audit),
            "tainted": False, "failures": 0, "fallbacks": 0}


def test_nobody_sees_this_rounds_ballots_before_voting_and_may_explain_after():
    seen = {"votes": 0, "explain": 0}

    class Spy(HeuristicBot):
        def decide(self, view, request):
            if request["kind"] == E.VOTE:
                seen["votes"] += 1
                last_nom = max(i for i, e in enumerate(view["feed"]) if e["type"] == "nomination")
                assert not any(e["type"] == "vote_result" for e in view["feed"][last_nom:]), "ballot leaked"
            return super().decide(view, request)

        def speak(self, view, phase):
            if phase == "vote":
                seen["explain"] += 1
                return {"statement": "I voted on the record." if view["player"] == 0 else ""}
            return super().speak(view, phase)

    for seed in range(5):
        rec = run_game([Spy(seed * 7 + j) for j in range(7)], seed)
        said = [e for e in rec["feed"] if e["type"] == "statement" and e["phase"] == "vote"]
        votes = {e["round"]: e for e in rec["feed"] if e["type"] == "vote_result"}
        assert all(e["round"] in votes for e in said)
        assert rec["failures"] == 0
    assert seen["votes"] > 100 and seen["explain"] > 50


def test_long_statements_are_cut_at_a_sentence_end():
    from harness import clip
    long = "One two three. " * 30
    out = clip(long, 60)
    assert len(out.split()) <= 60 and out.endswith("three.")
    assert clip("short and sweet", 60) == "short and sweet"
    assert len(clip("word " * 100, 60).split()) == 60          # no sentence end to fall back on


def test_voting_accuracy_on_known_votes():
    roles = [E.LIBERAL, E.LIBERAL, E.LIBERAL, E.FASCIST, E.HITLER]
    labels = ["a", "b", "a", "b", "a"]
    feed = [
        # clean government (0, 1): voter 2 says ja -> correct; fascists and members are ignored
        {"type": "vote_result", "president": 0, "chancellor": 1, "passed": True,
         "votes": {"0": True, "1": True, "2": True, "3": False, "4": False}},
        # government with Hitler (0, 4): voter 1 nein -> correct, voter 2 ja -> wrong
        {"type": "vote_result", "president": 0, "chancellor": 4, "passed": True,
         "votes": {"0": True, "1": False, "2": True, "3": True, "4": True}},
    ]
    va = metrics.voting_accuracy([fake(labels, roles, E.LIBERAL, feed)])
    assert va["a"] == {"correct": 1, "votes": 2, "accuracy": 0.5}
    assert va["b"] == {"correct": 1, "votes": 1, "accuracy": 1.0}


def test_belief_scores_on_known_probes():
    roles = [E.LIBERAL, E.LIBERAL, E.LIBERAL, E.FASCIST, E.HITLER]
    labels = ["a", "b", "b", "b", "b"]
    audit = [{"type": "beliefs", "round": 1, "player": 0,
              "fascist": {"1": 0.0, "2": 0.5, "3": 1.0, "4": 0.5},
              "hitler": {"1": 0.0, "2": 0.0, "3": 0.0, "4": 1.0}}]
    b = metrics.belief_scores([fake(labels, roles, E.LIBERAL, audit=audit)])["a"]
    assert abs(b["fascist_brier"] - (0 + 0.25 + 0 + 0.25) / 4) < 1e-12
    assert b["hitler_brier"] == 0 and b["hitler_skill"] == 1
    assert abs(b["hitler_logloss"] + math.log(1 - metrics.CLIP)) < 1e-12
    base = [{"type": "beliefs", "round": 1, "player": 0,
             "fascist": {str(t): 0.5 for t in (1, 2, 3, 4)},
             "hitler": {str(t): 0.25 for t in (1, 2, 3, 4)}}]
    b = metrics.belief_scores([fake(labels, roles, E.LIBERAL, audit=base)])["a"]
    assert abs(b["fascist_skill"]) < 1e-12 and abs(b["hitler_skill"]) < 1e-12


def test_win_rates_count_each_seat_on_its_side():
    roles = [E.LIBERAL, E.LIBERAL, E.LIBERAL, E.FASCIST, E.HITLER]
    recs = [fake(["a", "a", "b", "b", "a"], roles, E.LIBERAL), fake(["a", "a", "b", "b", "a"], roles, E.FASCIST)]
    wr = metrics.win_rates(recs)
    assert wr["a"][E.LIBERAL] == {"wins": 2, "games": 4, "rate": 0.5}
    assert wr["a"][E.FASCIST] == {"wins": 1, "games": 2, "rate": 0.5}


def test_ratings_recover_known_strengths():
    """Games simulated from the rating model itself, with strengths we chose."""
    import random
    rng = random.Random(0)
    true_lib = {"a": 1.0, "b": 0.0, "c": -1.0}          # logit units
    true_fas = {"a": -0.8, "b": 0.8, "c": 0.0}
    roles = [E.LIBERAL] * 4 + [E.FASCIST] * 2 + [E.HITLER]
    recs = []
    for _ in range(4000):
        labels = [rng.choice("abc") for _ in range(7)]
        logit = (sum(true_lib[l] for l in labels[:4]) / 4 - sum(true_fas[l] for l in labels[4:]) / 3 - 0.3)
        win = rng.random() < 1 / (1 + math.exp(-logit))
        recs.append(fake(labels, roles, E.LIBERAL if win else E.FASCIST))
    rt = metrics.ratings(recs, bootstrap=100)["models"]
    for m in "abc":
        for s, truth in ((E.LIBERAL, true_lib), (E.FASCIST, true_fas)):
            want = truth[m] * metrics.ELO
            assert rt[m][s]["lo"] - 40 <= want <= rt[m][s]["hi"] + 40, (m, s, want, rt[m][s])
            assert abs(rt[m][s]["elo"] - want) < 90, (m, s, want, rt[m][s])


def test_metrics_rank_the_bots_in_the_right_order():
    records = run(POOL, games=400, n_players=7, seed=1)
    rt = metrics.ratings(records, bootstrap=50)["models"]
    lib = {m: rt[m][E.LIBERAL]["elo"] for m in rt}
    fas = {m: rt[m][E.FASCIST]["elo"] for m in rt}
    assert lib["heuristic"] > lib["noisy"] > lib["random"], rt
    # on the fascist side the scripted bot is easy to read, so noise can help it;
    # the only safe claim is that both beat random play
    assert min(fas["heuristic"], fas["noisy"]) > fas["random"], rt
    for m in rt:
        for s in (E.LIBERAL, E.FASCIST):
            assert rt[m][s]["lo"] <= rt[m][s]["elo"] <= rt[m][s]["hi"]
    va = metrics.voting_accuracy(records)
    assert va["heuristic"]["accuracy"] > va["noisy"]["accuracy"] > va["random"]["accuracy"]
    assert abs(va["random"]["accuracy"] - 0.5) < 0.05
    bs = metrics.belief_scores(records)
    assert bs["heuristic"]["fascist_skill"] > 0
    assert abs(bs["random"]["fascist_skill"]) < 0.05       # the random bot answers the base rate
    assert metrics.report(records, bootstrap=20)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok  ", name)
    print("\nall passed")
