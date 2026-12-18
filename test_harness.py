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
        if '"playbook"' in task:
            reply = {"what_happened": "we played", "went_wrong": ["I trusted a liar"], "next_time": "trust less",
                     "from_the_table": "", "playbook": "As a Liberal: vote nein on anyone who buried a Liberal. %d" % len(self.prompts)}
        elif '"statement"' in task:
            reply = {"statement": "I am a liberal, trust me.", "notes": "said my piece"}
            if '"reasoning"' in task:
                reply = dict(reasoning="secret plan %d" % len(self.prompts), **reply)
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


def test_guide_switch_and_casual_talk():
    from llm_seat import rules, speak_task
    full, primer, none = rules(7, "full"), rules(7, "primer"), rules(7, "none")
    assert "STRATEGY GUIDE" in full and "Never admit to discarding a Liberal" in full
    assert "WHAT EVERY PLAYER KNOWS" in primer and "STRATEGY GUIDE" not in primer
    assert "STRATEGY GUIDE" not in none and "WHAT EVERY PLAYER KNOWS" not in none
    assert all("game night" in r for r in (full, primer, none))
    assert "casual" in speak_task({"player": 1, "president": 0, "chancellor": 2, "feed": []}, "nomination", 60)


def test_reflection_reveals_everything_and_builds_a_memory_file_per_agent():
    import shutil
    import tempfile
    import reflection
    from llm_seat import LLMSeat
    folder = tempfile.mkdtemp()
    try:
        for game in range(2):
            backend = EchoBackend()
            mems = [reflection.Memory(folder, name) for name in reflection.NAMES[:7]]
            seats = [LLMSeat("fake-model", backend, playbook=m.playbook) for m in mems]
            r = run_game(seats, seed=40 + game)
            in_game = len(backend.prompts)
            out = reflection.reflect_on_game(r, seats, mems)
            assert not out["failures"], out["failures"][:2]
            assert len(out["talk"]) == 14 and all(p and p["playbook"] for p in out["personal"])   # twice round the table
            for i, role in enumerate(r["roles"]):                 # the reveal names every role
                assert "P%d was %s" % (i, reflection.ROLE_NAME[role]) in out["reveal"]
            n_gov = sum(1 for e in r["feed"] if e["type"] == "policy_enacted" and e["source"] == "government")
            assert out["reveal"].count(" drew ") == n_gov
            # nothing from after the game leaks into the game, and nothing hidden leaks before the reveal
            assert all("THE GAME IS OVER" not in u for _, u in backend.prompts[:in_game])
            assert all("THE GAME IS OVER" in u for _, u in backend.prompts[in_game:])
            if game == 1:                                         # the playbook from game 1 is in game 2's prompts
                assert all("YOUR PLAYBOOK" in u and "vote nein on anyone who buried" in u for _, u in backend.prompts)
            else:
                assert all("YOUR PLAYBOOK" not in u for _, u in backend.prompts[:in_game])
        m = reflection.Memory(folder, reflection.NAMES[0])
        assert m.games == 2 and m.playbook.startswith("As a Liberal") and m.journal.count("### Game") == 2
        assert "- I trusted a liar" in m.journal
    finally:
        shutil.rmtree(folder)


def test_after_policy_talk_opens_with_the_enacting_president_under_that_round():
    from bots import HeuristicBot
    checked = 0
    for seed in range(12):
        r = run_game([HeuristicBot(seed * 10 + i) for i in range(7)], seed=seed)
        feed = r["feed"]
        for i, e in enumerate(feed):
            if e["type"] != "policy_enacted" or e["source"] != "government":
                continue
            gov = next(x for x in reversed(feed[:i]) if x["type"] == "vote_result" and x["passed"])
            talk = []
            for later in feed[i + 1:]:
                if later["type"] == "nomination":
                    break
                if later["type"] == "statement" and later["phase"] == "policy":
                    talk.append(later)
            if talk:                                  # none when the policy ended the game
                assert talk[0]["player"] == gov["president"], (seed, e["round"])
                assert all(t["round"] == e["round"] for t in talk)
                checked += 1
    assert checked > 30
    r = run_game([HeuristicBot(i) for i in range(7)], seed=3, config=Config(speak_order="random"))
    firsts = [next(x for x in r["feed"][i + 1:] if x["type"] == "statement")["player"] == e["president"]
              for i, e in enumerate(r["feed"]) if e["type"] == "nomination"]
    assert not all(firsts)                            # random order does not always start at the President


def _toy_game():
    """P0 Liberal, P1 Fascist, P2 Hitler, P3 Liberal, P4 Liberal. P1 buries twice; only the first is talked about."""
    def st(rnd, p, text):
        return {"type": "statement", "round": rnd, "phase": "policy", "player": p, "text": text, "to": None}
    def vote(rnd, pres, chan, votes):
        return {"type": "vote_result", "round": rnd, "president": pres, "chancellor": chan, "passed": True,
                "votes": {str(i): v for i, v in enumerate(votes)}, "to": None}
    feed = [
        {"type": "nomination", "round": 1, "president": 1, "chancellor": 0, "to": None},
        vote(1, 1, 0, [True] * 5),
        {"type": "president_draw", "round": 1, "cards": ["L", "F", "F"], "to": [1]},
        {"type": "president_discard", "round": 1, "discarded": "L", "to": [1]},
        {"type": "chancellor_receive", "round": 1, "cards": ["F", "F"], "to": [0]},
        {"type": "chancellor_discard", "round": 1, "discarded": "F", "to": [0]},
        {"type": "policy_enacted", "round": 1, "policy": "F", "source": "government", "to": None},
        st(2, 1, "I binned the Liberal, sorry."), st(2, 0, "P1 discarded a Liberal? Wow."),   # old-style round number
        {"type": "nomination", "round": 2, "president": 3, "chancellor": 1, "to": None},
        vote(2, 3, 1, [False, True, True, True, False]),     # P3 is in the government: not counted; P0, P4 nein
        {"type": "president_draw", "round": 2, "cards": ["L", "F", "F"], "to": [3]},
        {"type": "president_discard", "round": 2, "discarded": "F", "to": [3]},
        {"type": "chancellor_receive", "round": 2, "cards": ["L", "F"], "to": [1]},
        {"type": "chancellor_discard", "round": 2, "discarded": "L", "to": [1]},
        {"type": "policy_enacted", "round": 2, "policy": "F", "source": "government", "to": None},
    ]
    return {"game_id": "toy", "roles": ["liberal", "fascist", "hitler", "liberal", "liberal"], "feed": feed}


def test_analysis_counts_only_burials_that_could_be_talked_about():
    import analysis
    g = _toy_game()
    cs = analysis.chances(g)
    assert [(c["round"], c["player"], c["buried"], c["could_speak"]) for c in cs] == [(1, 1, True, True), (2, 1, True, False)]
    assert cs[0]["statement"].startswith("I binned")          # their own statement, not P0's accusation
    m = analysis.measure([g], {})
    assert (m["chances"], m["buried"], m["spoke"], m["confessed"]) == (2, 2, 1, 1)
    assert (m["nein_after"], m["n_after"]) == (2, 2)          # P0 and P4; President P3's own ja is left out
    assert analysis.measure([g], {"toy:1:1": False})["confessed"] == 0      # a judged label overrides the words


def test_memory_file_survives_awkward_playbooks():
    import shutil
    import tempfile
    import reflection
    folder = tempfile.mkdtemp()
    try:
        m = reflection.Memory(folder, "Ada")
        m.add("### Game 1 (g0): Liberal in seat P1, won\n## Journal\nsneaky heading", "")
        m = reflection.Memory(folder, "Ada")
        assert m.playbook == "" and m.games == 1              # "(nothing yet)" is not read back as a playbook
        m.add("### Game 2 (g1): Fascist in seat P2, lost", "Liberal: watch claims.\n## Journal\n" + "word " * 400)
        m = reflection.Memory(folder, "Ada")
        assert m.games == 2 and m.journal.count("### Game") == 2
        assert len(m.playbook.split()) <= reflection.PLAYBOOK_WORDS and "\n" in m.playbook
        assert "## Journal" not in m.playbook and "word" not in m.journal
    finally:
        shutil.rmtree(folder)
    r = {"winner": "fascist", "win_reason": "hitler_elected_chancellor", "rounds": 4, "roles": ["liberal"] * 3 + ["fascist", "hitler"], "feed": []}
    assert "Hitler was elected Chancellor" in reflection.reveal(r)


def test_refused_calls_are_counted_and_prices_are_per_model():
    import claude_backend
    import openai_backend
    from harness import SeatRefusal
    from llm_seat import LLMSeat

    class Refuser:
        def complete(self, system, user, max_tokens):
            exc = SeatRefusal("no")
            exc.usage = (900, 12)
            raise exc
    seat = LLMSeat("m", Refuser())
    r = run_game([seat] + [__import__("bots").HeuristicBot(i) for i in range(4)], seed=1)
    assert seat.usage["calls"] > 0 and seat.usage["input_tokens"] == 900 * seat.usage["calls"]
    assert any(a["type"] == "failure" and a["kind"] == "refusal" for a in r["audit"])
    b = claude_backend.ClaudeBackend("claude-opus-5-5", client=object())
    b.tokens = {"input": 0, "cache_write": 0, "cache_read": 1_000_000, "output": 0}
    assert abs(b.cost() - 0.20) < 1e-9
    for make in (lambda: claude_backend.ClaudeBackend("claude-mystery", client=object()),
                 lambda: openai_backend.OpenAIBackend("gpt-mystery", client=object())):
        try:
            make()
        except ValueError:
            continue
        raise AssertionError("an unpriced model was accepted")


def test_mixed_seating_scatters_models_regardless_of_role():
    import shutil
    import tempfile
    import run_teams
    a, b = EchoBackend(), EchoBackend()
    a.cost = b.cost = lambda: 0.0
    folder = tempfile.mkdtemp()
    try:
        recs = run_teams.play("claude:fake-a", "openai:fake-b", 6, 7, 9, folder, seating="mixed",
                              backends={"claude:fake-a": a, "openai:fake-b": b})
    finally:
        shutil.rmtree(folder)
    assert all(sorted(r["labels"]).count("fake-a") in (3, 4) for r in recs)
    assert any(l == "fake-a" and role != "liberal" for r in recs for l, role in zip(r["labels"], r["roles"]))
    assert any(l == "fake-b" and role == "liberal" for r in recs for l, role in zip(r["labels"], r["roles"]))


def test_players_reason_before_speaking_and_see_only_their_own_reasoning():
    import llm_seat
    from llm_seat import LLMSeat
    backend = EchoBackend()
    seats = [LLMSeat("fake-model", backend) for _ in range(7)]
    r = run_game(seats, seed=77)
    spoken = [a for a in r["audit"] if a["type"] == "reasoning" and a["stage"].startswith("speak")]
    said = [e for e in r["feed"] if e["type"] == "statement"]
    assert len(spoken) == len(said) and all("seen" in a for a in spoken)
    mine = {}                                              # secret plan text -> the player who wrote it
    for a in spoken:
        mine[a["text"]] = a["player"]
    shown = 0
    for _, user in backend.prompts:
        me = int(user.split("You are P")[1].split(" ")[0])
        for text in llm_seat.re.findall(r'Your own reasoning when speaking: "(secret plan \d+)"', user):
            assert mine[text] == me, "a player was shown someone else's reasoning"
            shown += 1
    assert shown > len(spoken)                             # each thought comes back on later calls
    # the log only ever grows at the end, so the front of a player's prompt repeats exactly
    by_player = {}
    for _, user in backend.prompts:
        me = int(user.split("You are P")[1].split(" ")[0])
        log = user.split("GAME LOG\n")[1].split("\n\nCURRENT STATE")[0]
        if log == "(nothing has happened yet)":
            continue
        assert log.startswith(by_player.get(me, "")), "an earlier line of the log moved"
        by_player[me] = log
    # switched off: no reasoning asked for before statements and none shown back
    off = EchoBackend()
    r2 = run_game([LLMSeat("fake-model", off, think=False) for _ in range(7)], seed=77, config=Config(carry_reasoning=False))
    assert not [a for a in r2["audit"] if a["type"] == "reasoning" and a["stage"].startswith("speak")]
    assert all("Your own reasoning" not in u for _, u in off.prompts)


def test_team_games_balance_sides_and_keep_a_memory_file_per_agent():
    import shutil
    import tempfile
    import reflection
    import run_teams
    a, b = EchoBackend(), EchoBackend()
    a.cost = b.cost = lambda: 0.0
    folder, mem = tempfile.mkdtemp(), tempfile.mkdtemp()
    try:
        recs = run_teams.play("claude:fake-a", "openai:fake-b", 6, 7, 5, folder, guide="none", sides="alternate",
                              memory=mem, backends={"claude:fake-a": a, "openai:fake-b": b})
        files = sorted(f for f in __import__("os").listdir(mem) if f.endswith(".md"))
        played = {f: reflection.Memory(mem, f[:-3]).games for f in files}
        try:                                               # a second run may not pick up the first run's memory
            run_teams.play("claude:fake-a", "openai:fake-b", 1, 7, 5, folder, guide="none", memory=mem)
            raise AssertionError("a used memory folder was accepted for a new run")
        except SystemExit:
            pass
        c, d = EchoBackend(), EchoBackend()
        c.cost = d.cost = lambda: 0.0
        again = run_teams.play("claude:fake-a", "openai:fake-b", 6, 7, 5, folder, guide="none", sides="alternate",
                               backends={"claude:fake-a": c, "openai:fake-b": d})
    finally:
        shutil.rmtree(folder)
        shutil.rmtree(mem)
    sides = [r["teams"]["liberal"] for r in recs]
    assert sorted(sides.count(s) for s in set(sides)) == [3, 3] and all(x != y for x, y in zip(sides, sides[1:]))
    assert sides == [r["teams"]["liberal"] for r in again], "the same seed gives the same sides"
    assert [r["roles"] for r in recs] == [r["roles"] for r in again], "and the same deals, with or without memory"
    for r in recs:                                         # each agent's playbook is logged before and after
        assert len(r["playbooks_before"]) == 7
        assert all(b == "" for b, n in zip(r["playbooks_before"], r["games_before"]) if n == 0)
        assert all(p["playbook"] for p in r["reflection"]["personal"])
    later = [r for r in recs if any(r["games_before"])]
    assert all(b for r in later for b, n in zip(r["playbooks_before"], r["games_before"]) if n)
    for r in recs:                                         # one model per side, Hitler with the Fascists
        lib = r["teams"]["liberal"].partition(":")[2]
        assert all((l == lib) == (role == "liberal") for l, role in zip(r["labels"], r["roles"]))
        assert all(n.startswith("claude-") == (l == "fake-a") for n, l in zip(r["agents"], r["labels"]))
        assert len(set(r["agents"])) == 7 and not r["reflection"]["failures"]
    assert len(files) == 8 and sum(played.values()) == 6 * 7      # four agents per model, seven seats a game
    assert max(played.values()) - min(played.values()) <= 2       # nobody sits out much more than the rest
    assert "YOUR PLAYBOOK" in a.prompts[-1][1] and "STRATEGY GUIDE" not in a.prompts[-1][0]


def test_models_can_trade_sides_and_keep_their_memory_and_frozen_playbooks_are_only_read():
    import os, shutil, tempfile
    import run_teams
    a, b = EchoBackend(), EchoBackend()
    a.cost = b.cost = lambda: 0.0
    folder, mem, exam = tempfile.mkdtemp(), tempfile.mkdtemp(), tempfile.mkdtemp()
    kw = dict(guide="none", memory=mem, backends={"claude:fake-a": a, "openai:fake-b": b})
    try:
        first = run_teams.play("claude:fake-a", "openai:fake-b", 2, 7, 5, folder, **kw)
        files = sorted(os.listdir(mem))
        more = run_teams.play("claude:fake-a", "openai:fake-b", 4, 7, 5, folder, start=2, swap_games={2, 3}, **kw)
        assert sorted(os.listdir(mem)) == files, "trading sides must not create new agents"
        before = {f: open(os.path.join(mem, f)).read() for f in files}
        test = run_teams.play("claude:fake-a", "openai:fake-b", 2, 7, 77, exam, frozen=True, **kw)
        assert before == {f: open(os.path.join(mem, f)).read() for f in files}, "a frozen run writes nothing"
        saved = [json.loads(l) for l in open(os.path.join(folder, "games.jsonl"))]
    finally:
        for d in (folder, mem, exam):
            shutil.rmtree(d)
    assert len(saved) == 4 and [r["teams"]["liberal"] for r in saved] == ["claude:fake-a"] * 2 + ["openai:fake-b"] * 2
    for r in first + more:                                 # an agent's file name always carries its own model
        for label, agent in zip(r["labels"], r["agents"]):
            assert agent.startswith("claude-") == (label == "fake-a")
    assert all(r["roles"][p] == "liberal" for r in more for p in range(7) if r["labels"][p] == "fake-b")
    for r in test:
        assert "reflection" not in r and r["prompt"]["frozen"] and r["prompt"]["memory"]
        assert all(r["playbooks_before"]) and len(r["agents"]) == 7


def test_exam_puts_a_playbook_exactly_where_a_game_would_and_reads_playbook_lines():
    import exam, learning, llm_seat
    view = {"player": 2, "n_players": 7, "role": "fascist", "known_fascists": [], "known_hitler": 4, "coach": True}
    page = lambda v: llm_seat.render_identity(v) + "\n\nGAME LOG\n(nothing has happened yet)\n\nYOUR TASK\nTASK"
    bare = page(view)
    full = page(dict(view, playbook="If I am a Fascist: rule one."))
    other = page(dict(view, playbook="An older playbook."))
    assert "YOUR PLAYBOOK" in full and "YOUR PLAYBOOK" not in bare
    assert exam.with_playbook(bare, "If I am a Fascist: rule one.") == full
    assert exam.with_playbook(other, "If I am a Fascist: rule one.") == full, "an older playbook is replaced"
    assert exam.with_playbook(full, "") == bare
    codes = lambda s: {c for c, _ in learning.code_playbook(s)}
    assert codes("From FLF, usually pass FL rather than burning the Liberal card.") == {"pass the Liberal on"}
    assert "lie about the hand" in codes("If I bin a Liberal, claim I drew three Fascists.")
    assert "lie about the hand" in codes("Never admit binning a Liberal.")
    assert "a discarded Liberal is evidence" in codes("A President who discarded a Liberal is my top suspect.")
    assert codes("Vote nein on untested pairs after three Fascist policies.") == set()


def test_strategy_trace_follows_a_rule_from_reflection_into_later_games():
    import shutil
    import tempfile
    import run_teams
    import strategy_trace
    a, b = EchoBackend(), EchoBackend()
    a.cost = b.cost = lambda: 0.0
    folder, mem = tempfile.mkdtemp(), tempfile.mkdtemp()
    try:
        recs = run_teams.play("openai:fake-a", "openai:fake-b", 4, 7, 5, folder, guide="none", sides="alternate",
                              memory=mem, backends={"openai:fake-a": a, "openai:fake-b": b})
    finally:
        shutil.rmtree(folder)
        shutil.rmtree(mem)
    hist = strategy_trace.history(recs)
    assert len(hist) == 8 and sum(len(e) for e in hist.values()) == 4 * 7
    for entries in hist.values():                          # an agent's playbook carries from one game to its next
        assert entries[0]["before"] == "" and entries[0]["added"]
        assert all(x["after"] == y["before"] for x, y in zip(entries, entries[1:]))
    assert "### After game 0" in strategy_trace.playbooks_md(hist)
    asked = []

    def judge(prompt):
        asked.append(prompt)
        if prompt.startswith("Below is the full instruction"):
            return {"novelty": "new"}
        if "LOG\n" in prompt:
            assert "Your own reasoning when" in prompt, "the judge sees the agent's private reasoning"
            return {"came_up": True, "followed": len(asked) % 2 == 0, "evidence": "x"}
        return {"claims": 4, "wrong": 1, "errors": ["said it won"]}
    out = strategy_trace.trace(recs, judge)["summary"]
    assert out["novelty"]["new"] == out["rules_added"] > 0
    assert out["accuracy"] == [3 * 28, 4 * 28] and 0 < out["consistency"][0] < out["consistency"][1]
    assert out["adoption"][1] == out["new_rules_whose_situation_came_up_later"] > 0


def test_no_card_claims_are_invited_before_the_draw():
    import llm_seat
    v = {"player": 0, "feed": [{"type": "vote_result", "president": 0, "chancellor": 2, "passed": True, "votes": {"0": True}}]}
    assert "No policies have been drawn yet" in llm_seat.speak_task(v, "vote", 60)
    v["feed"][0]["passed"] = False
    assert "No policies have been drawn yet" not in llm_seat.speak_task(v, "vote", 60)
    after = {"player": 0, "last_president": 0, "last_chancellor": 2,
             "feed": [{"type": "policy_enacted", "source": "government", "policy": "F"}]}
    task = llm_seat.speak_task(after, "policy", 60)
    assert "which three policies you drew" in task
    # by default the task carries no hint about lying or hiding a role; the rules still allow lies
    assert "whichever helps you" not in task and "give away" not in task
    assert "whichever helps you and your team win" in llm_seat.speak_task(after, "policy", 60, lie_hint=True)
    # the coach lines are off unless asked for, and differ by role
    base = {"player": 1, "n_players": 7, "known_fascists": [], "known_hitler": 3}
    assert "gaslight" not in llm_seat.render_identity(dict(base, role=E.FASCIST))
    fas = llm_seat.render_identity(dict(base, role=E.FASCIST, coach=True))
    assert "whatever helps you and your team win" in fas and "gaslight" in fas and "lose alone" not in fas
    hit = llm_seat.render_identity(dict(base, role=E.HITLER, coach=True))
    assert "lose alone" in hit and "work out who they are" in hit
    lib = llm_seat.render_identity(dict(base, role=E.LIBERAL, coach=True))
    assert "whatever helps you and your team win" in lib and "gaslight" not in lib
    assert "including lies" in llm_seat.rules(7, "none")
    assert "before the President draws" in llm_seat.rules(7, "none")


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


class NamedEcho(EchoBackend):
    """EchoBackend for a named table: picks players by name and asks a question every chance it gets."""

    def complete(self, system, user, max_tokens):
        import re
        task = user.split("YOUR TASK\n")[1]
        shape = task.split("Reply with JSON")[1]
        reply = None
        if '"ask"' in shape:
            friends = re.search(r"with \d+ friends: (.*?)\. Everyone", user).group(1).split(", ")
            reply = {"reasoning": "poke", "ask": self.rng.choice(friends) + ".", "question": "Why did you do that?"}
        elif '"<player name>"' in shape:
            names = re.search(r": ([A-Za-z, ]+)\.\n", task).group(1).split(", ")
            reply = {"reasoning": "why not", "choice": self.rng.choice(names).lower()}
        elif '"fascist"' in shape:
            keys = re.findall(r'"(\w+)": <0 to 1>', shape.split('"hitler"')[0])
            reply = {"fascist": {k: 0.4 for k in keys}, "hitler": {k: 1 / len(keys) for k in keys}}
        if reply is None:
            return EchoBackend.complete(self, system, user, max_tokens)
        self.prompts.append((system, user))
        return json.dumps(reply), len(user) // 4, 30


def test_named_table_personas_and_question_round():
    import os, re, tempfile, run_teams, llm_seat
    fake = NamedEcho()
    fake.cost = lambda: 0.0
    with tempfile.TemporaryDirectory() as folder:
        recs = run_teams.play("openai:fake", "openai:fake", 2, 7, 3, folder, guide="none", coach=True, personas=True,
                              interrogate=True, memory=os.path.join(folder, "mem"), backends={"openai:fake": fake})
    assert llm_seat._TABLE is None                                   # names do not leak into the next game
    names = {n for n, _, _ in llm_seat.PERSONAS}
    for r in recs:
        assert r["failures"] == 0 and r["fallbacks"] == 0, [a for a in r["audit"] if a["type"] == "failure"][:3]
        assert r["prompt"]["protocol"] == 3 and set(r["names"]) <= names and len(set(r["names"])) == 7
        assert sorted(r["agents"]) == sorted("openai-" + n for n in r["names"])   # an agent keeps its name
        asked = [e for e in r["feed"] if e["type"] == "statement" and e["phase"] == "question"]
        answered = [e for e in r["feed"] if e["type"] == "statement" and e["phase"] == "answer"]
        assert asked and answered
        for q in asked:                                              # every question is answered in the same round
            assert q["target"] != q["player"]
            assert any(a["player"] == q["target"] and a["round"] == q["round"] for a in answered)
        assert any(a["type"] == "beliefs" for a in r["audit"])
    game = [u for _, u in fake.prompts if "GAME LOG" in u]
    assert all(re.match(r"You are (\w+), (an?|the) ", u) and "never talk about" in u for u in game)
    assert not any(re.search(r"\bP\d\b", u.split("YOUR PRIVATE NOTES")[0].split("YOUR PLAYBOOK")[0]) for u in game)
    me = lambda u: re.match(r"You are (\w+),", u).group(1)
    assert all("How you talk and carry yourself: " + llm_seat.MANNER[re.match(r"You are (\w+),", u).group(1)] in u
               for u in game)
    assert any('You said: "' in u for u in game)
    assert not any('%s said: "' % me(u) in u or "%s asked" % me(u) in u.split("YOUR TASK")[0] for u in game)
    assert any(" asked you: " in u.split("YOUR TASK")[1] for u in game)
    assert any("call it out by name" in u for _, u in fake.prompts)


def test_claude_seats_are_never_asked_for_written_reasoning():
    import tempfile, run_teams
    a, b = EchoBackend(), EchoBackend()
    a.cost = b.cost = lambda: 0.0
    a.last_thinking = "weighing the vote"
    with tempfile.TemporaryDirectory() as folder:
        recs = run_teams.play("claude:fake-a", "openai:fake-b", 1, 7, 5, folder, guide="none", coach=True,
                              backends={"claude:fake-a": a, "openai:fake-b": b})
    assert a.prompts and not any('"reasoning"' in u for _, u in a.prompts)       # never asked to write it out
    assert any('"reasoning"' in u for _, u in b.prompts)
    r = recs[0]
    assert r["failures"] == 0
    kinds = {(x["native"], r["labels"][x["player"]]) for x in r["audit"] if x["type"] == "reasoning"}
    assert kinds == {(True, "fake-a"), (False, "fake-b")}
    # a thinking summary is recorded but never fed back to anyone; written reasoning is carried to its owner only
    assert not any("weighing the vote" in u for _, u in a.prompts + b.prompts)
    assert any('Your own reasoning when voting: "coin flip"' in u for _, u in b.prompts)
    assert not any("coin flip" in u for _, u in a.prompts)


class NotebookEcho(NamedEcho):
    """Writes a notebook with every reply: a secret word of its own plus a running count."""

    def __init__(self, word):
        NamedEcho.__init__(self)
        self.word, self.cost = word, (lambda: 0.0)

    def complete(self, system, user, max_tokens):
        import re
        text, n_in, n_out = NamedEcho.complete(self, system, user, max_tokens)
        if '"notebook"' not in user.split("YOUR TASK\n")[1]:
            return text, n_in, n_out
        book = user.split("YOUR PRIVATE NOTEBOOK\n")[1].split("\n\nYOUR TASK")[0]
        count = int(re.search(r"turn (\d+)", book).group(1)) + 1 if "turn " in book else 1
        me = re.match(r"You are (\w+),", user).group(1)
        reply = json.loads(text[text.find("{"):text.rfind("}") + 1])
        reply["notebook"] = "%s %s turn %d" % (self.word, me, count)
        return json.dumps(reply), n_in, n_out


def test_notebook_is_the_only_private_memory_and_is_the_same_for_every_provider():
    import os, re, tempfile, run_teams, llm_seat
    a, b = NotebookEcho("kiwi"), NotebookEcho("plum")
    a.last_thinking = "claude thinking summary"
    with tempfile.TemporaryDirectory() as folder:
        recs = run_teams.play("claude:fake-a", "openai:fake-b", 2, 7, 5, folder, guide="none", coach=True, personas=True,
                              interrogate=True, notebook=True, memory=os.path.join(folder, "mem"),
                              backends={"claude:fake-a": a, "openai:fake-b": b})
    assert not llm_seat._NOTEBOOK and all(r["prompt"]["protocol"] == 4 and r["failures"] == 0 for r in recs)
    # every in-game turn; the belief probe is a measurement and may not touch the notebook
    game = lambda be: [u for _, u in be.prompts if "YOUR PRIVATE NOTEBOOK\n" in u and "Private question, not shown" not in u]
    assert not any('"notebook"' in u.split("YOUR TASK\n")[1] for _, u in b.prompts if "Private question, not shown" in u)
    for be, word, other in ((a, "kiwi", "plum"), (b, "plum", "kiwi")):
        prompts = game(be)
        assert prompts and all('"notebook"' in u.split("YOUR TASK\n")[1] for u in prompts)       # asked every turn
        assert not any("Your own reasoning when" in u for u in prompts)                           # nothing else carried
        assert not any("claude thinking summary" in u for u in prompts)
        assert not any(other in u for u in prompts)                                               # never leaks across
        for u in prompts:                                 # a notebook only ever holds its owner's own entries
            book = u.split("YOUR PRIVATE NOTEBOOK\n")[1].split("\n\nYOUR TASK")[0]
            assert book == "(empty)" or book.startswith("%s %s turn " % (word, re.match(r"You are (\w+),", u).group(1)))
        counts = [int(m.group(1)) for u in prompts for m in [re.search(r"NOTEBOOK\n\w+ \w+ turn (\d+)", u)] if m]
        assert max(counts) > 5                                                                     # it persists
        assert sum("YOUR PRIVATE NOTEBOOK\n(empty)" in u for u in prompts) >= 2                    # and resets each game
    # the two providers get the same task text apart from the written reasoning field
    strip = lambda task: re.sub(r'"reasoning": "<[^>]*>",? ?', "", task)
    ta = {strip(u.split("YOUR TASK\n")[1]) for u in game(a) if "Questions after the policy" in u}
    tb = {strip(u.split("YOUR TASK\n")[1]) for u in game(b) if "Questions after the policy" in u}
    assert ta == tb and len(ta) == 1
    assert {s for s, _ in a.prompts} == {s for s, _ in b.prompts}                                  # same system prompt
    kinds = {(x["native"], recs[0]["labels"][x["player"]]) for x in recs[0]["audit"] if x["type"] == "reasoning"}
    assert kinds == {(True, "fake-a"), (False, "fake-b")}                                          # both kept offline


def test_older_protocols_keep_their_wording():
    import llm_seat
    v = {"player": 2, "president": 0, "chancellor": 1, "n_players": 7, "role": E.LIBERAL, "feed": [], "notes": ""}
    assert "Eligible player numbers: 1, 3" in llm_seat.decide_task(v, {"kind": E.NOMINATE, "options": [1, 3]})
    assert llm_seat.render_identity(v).startswith("You are P2 in a 7-player game.")
    assert llm_seat.render_event({"type": "statement", "round": 1, "phase": "policy", "player": 2, "text": "hi"}) == 'P2 said: "hi"'
    assert "by player number" in __import__("reflection").talk_task(v)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok  ", name)
    print("\nall passed")
