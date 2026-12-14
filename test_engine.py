"""Tests for the Secret Hitler engine.

Run:  python3 test_engine.py            (rule scenarios + 2,000 random games per player count)
      python3 test_engine.py 20000      (more random games per player count)
Also works under pytest.
"""
from __future__ import annotations

import random
import sys
from collections import Counter

import engine as E
from engine import F, L, Game


# ------------------------------------------------------------------ helpers

def rig(g, lib=0, fas=0, top=()):
    """Put `lib`/`fas` policies on the board and make `top` the next cards drawn, in order."""
    rest = [L] * (6 - lib) + [F] * (11 - fas)
    for c in top:
        rest.remove(c)
    g.rng.shuffle(rest)
    g.deck = rest + list(reversed(top))
    g.discard, g.hand = [], []
    g.liberal_policies, g.fascist_policies = lib, fas


def vote_all(g, ja):
    for p in list(g.pending.players):
        g.act(p, ja)


def elect(g, chancellor=None, ja=True):
    if chancellor is None:
        chancellor = next(c for c in g.pending.options if g.roles[c] != E.HITLER)
    g.act(g.president, chancellor)
    vote_all(g, ja)
    return chancellor


def game_where(n, cond):
    for seed in range(500):
        g = Game(n, seed=seed)
        if cond(g):
            return g
    raise AssertionError("no seed found")


def check_invariants(g):
    cards = Counter(g.deck + g.discard + g.hand)
    assert cards[L] + g.liberal_policies == 6 and cards[F] + g.fascist_policies == 11
    assert g.liberal_policies <= 5 and g.fascist_policies <= 6
    assert sum(g.alive) >= g.n - 2
    hitler = g.roles.index(E.HITLER)
    if g.winner is None:
        p = g.pending
        assert p.options and p.players
        assert all(g.alive[i] for i in p.players)
        assert g.alive[g.president] and g.alive[hitler]
        assert 0 <= g.tracker <= 2
        assert g.liberal_policies < 5 and g.fascist_policies < 6
        assert len(g.hand) in (0, 2, 3)
        if not g.hand:
            assert len(g.deck) >= 3
        if p.kind == E.NOMINATE:
            assert g.president not in p.options
    else:
        assert g.pending is None
        assert (g.winner, g.win_reason) in {
            (E.LIBERAL, "five_liberal_policies"), (E.LIBERAL, "hitler_executed"),
            (E.FASCIST, "six_fascist_policies"), (E.FASCIST, "hitler_elected_chancellor")}
    for i in range(g.n):                     # nobody sees another player's private events
        for e in g.observation(i)["events"]:
            assert e["to"] is None or i in e["to"]


def play_random(n, seed, check=True):
    g = Game(n, seed=seed)
    bot = random.Random(seed + 1)
    steps = 0
    while g.winner is None:
        p = g.pending
        g.act(bot.choice(p.players), bot.choice(p.options))
        steps += 1
        assert steps < 5000, "game did not finish"
        if check:
            check_invariants(g)
    return g


# ------------------------------------------------------------------ rule scenarios

def test_role_counts_and_knowledge():
    for n, (n_lib, n_fas) in E.ROLE_COUNTS.items():
        g = Game(n, seed=n)
        c = Counter(g.roles)
        assert (c[E.LIBERAL], c[E.FASCIST], c[E.HITLER]) == (n_lib, n_fas, 1)
        hitler = g.roles.index(E.HITLER)
        fascists = [i for i, r in enumerate(g.roles) if r == E.FASCIST]
        for i in range(n):
            o = g.observation(i)
            if g.roles[i] == E.LIBERAL:
                assert o["known_fascists"] == [] and o["known_hitler"] is None
            elif g.roles[i] == E.FASCIST:
                assert o["known_hitler"] == hitler
                assert o["known_fascists"] == [f for f in fascists if f != i]
        knows = g.observation(hitler)["known_fascists"]
        assert knows == (fascists if n <= 6 else [])


def test_hitler_chancellor_wins_only_after_three_fascist_policies():
    cond = lambda g: g.roles[g.president] != E.HITLER
    g = game_where(5, cond)
    rig(g, fas=3)
    elect(g, g.roles.index(E.HITLER))
    assert (g.winner, g.win_reason) == (E.FASCIST, "hitler_elected_chancellor")

    g = game_where(5, cond)
    rig(g, fas=2)
    elect(g, g.roles.index(E.HITLER))
    assert g.winner is None and g.pending.kind == E.PRESIDENT_DISCARD


def test_tie_vote_fails():
    g = Game(6, seed=0)
    g.act(g.president, g.pending.options[0])
    for k, p in enumerate(list(g.pending.players)):
        g.act(p, k < 3)
    assert g.events[-1]["type"] == "vote_result" and g.events[-1]["passed"] is False
    assert g.tracker == 1 and g.last_chancellor is None


def test_chaos_enacts_top_card_without_power_and_clears_term_limits():
    g = Game(5, seed=0)
    rig(g, fas=2, top=[F])
    g.last_president, g.last_chancellor = 3, 4
    for _ in range(3):
        elect(g, g.pending.options[0], ja=False)
    assert g.fascist_policies == 3 and g.tracker == 0
    assert g.last_president is None and g.last_chancellor is None
    assert g.pending.kind == E.NOMINATE
    assert not any(e["type"] == "policy_peek" for e in g.events)


def test_term_limits():
    g = Game(7, seed=0)
    a, b = [i for i in range(7) if i != g.president][:2]
    g.last_president, g.last_chancellor = a, b
    assert a not in g.eligible_chancellors() and b not in g.eligible_chancellors()
    for i in [i for i in range(7) if i not in (a, b, g.president)][:2]:
        g.alive[i] = False                    # five left: only the last chancellor is barred
    assert a in g.eligible_chancellors() and b not in g.eligible_chancellors()


def test_powers_by_player_count():
    for n, fas, kind in [(5, 3, None), (5, 4, E.EXECUTE), (7, 2, E.INVESTIGATE),
                         (7, 3, E.SPECIAL_ELECTION), (9, 1, E.INVESTIGATE), (10, 5, E.EXECUTE),
                         (7, 1, None), (5, 1, None)]:
        g = Game(n, seed=1)
        rig(g, fas=fas - 1, top=[F, F, F])
        elect(g)
        g.act(g.president, F)
        g.act(g.chancellor, F)
        assert g.fascist_policies == fas
        if kind is None:
            assert g.pending.kind == E.NOMINATE
            peeked = any(e["type"] == "policy_peek_result" for e in g.events)
            assert peeked == (n <= 6 and fas == 3)
        else:
            assert g.pending.kind == kind, (n, fas, g.pending.kind)


def test_special_election_returns_to_rotation():
    g = Game(7, seed=2)
    rig(g, fas=2, top=[F, F, F])
    p0 = g.president
    elect(g)
    g.act(p0, F)
    g.act(g.chancellor, F)
    target = (p0 + 3) % 7
    g.act(p0, target)
    assert g.president == target
    elect(g, g.pending.options[0], ja=False)
    assert g.president == (p0 + 1) % 7


def test_investigation():
    g = game_where(7, lambda g: g.roles[g.president] != E.HITLER)
    hitler = g.roles.index(E.HITLER)
    rig(g, fas=1, top=[F, F, F])
    p0 = g.president
    elect(g)
    g.act(p0, F)
    g.act(g.chancellor, F)
    g.act(p0, hitler)
    result = g.events[-1]
    assert result["type"] == "investigation_result" and result["party"] == E.FASCIST
    assert result["to"] == [p0]
    assert hitler in g.investigated


def test_execution():
    g = game_where(5, lambda g: g.roles[g.president] != E.HITLER)
    hitler = g.roles.index(E.HITLER)
    rig(g, fas=3, top=[F, F, F])
    p0 = g.president
    elect(g)
    g.act(p0, F)
    g.act(g.chancellor, F)
    victim = next(i for i in g.pending.options if i != hitler)
    g2_state = (g.president, victim)
    g.act(p0, victim)
    assert not g.alive[victim] and g.winner is None
    assert victim not in g.pending.players and victim not in g.pending.options
    assert g2_state[0] == p0

    g = game_where(5, lambda g: g.roles[g.president] != E.HITLER)
    hitler = g.roles.index(E.HITLER)
    rig(g, fas=3, top=[F, F, F])
    elect(g)
    g.act(g.president, F)
    g.act(g.chancellor, F)
    g.act(g.president, hitler)
    assert (g.winner, g.win_reason) == (E.LIBERAL, "hitler_executed")


def test_veto():
    def setup(top):
        g = Game(5, seed=3)
        rig(g, fas=5, top=top)
        elect(g)
        g.act(g.president, F)
        assert E.VETO in g.pending.options
        g.act(g.chancellor, E.VETO)
        return g

    g = setup([F, F, L])                      # agreed: both cards discarded, tracker advances
    g.act(g.president, True)
    assert g.tracker == 1 and g.fascist_policies == 5 and g.liberal_policies == 0
    assert len(g.discard) == 3 and g.pending.kind == E.NOMINATE

    g = setup([F, F, L])                      # refused: chancellor must enact
    g.act(g.president, False)
    assert g.pending.kind == E.CHANCELLOR_DISCARD and E.VETO not in g.pending.options
    g.act(g.chancellor, F)
    assert g.liberal_policies == 1 and g.tracker == 0

    g = Game(5, seed=3)                       # a veto as the third failure causes chaos
    rig(g, fas=5, top=[F, F, L, L])
    g.tracker = 2
    elect(g)
    g.act(g.president, F)
    g.act(g.chancellor, E.VETO)
    g.act(g.president, True)
    assert g.liberal_policies == 1 and g.tracker == 0 and g.last_president is None

    g = Game(5, seed=3)                       # no veto before five fascist policies
    rig(g, fas=4, top=[F, F, L])
    elect(g)
    g.act(g.president, F)
    assert E.VETO not in g.pending.options


def test_reshuffle_keeps_three_cards_available():
    g = Game(5, seed=4)
    for _ in range(5):                        # 5 sessions x 3 cards = 15 of 17 drawn
        if g.winner:
            break
        elect(g)
        if g.winner:
            break
        g.act(g.president, g.pending.options[0])
        g.act(g.chancellor, g.pending.options[0])
        check_invariants(g)
        while g.winner is None and g.pending.kind != E.NOMINATE:
            g.act(g.pending.players[0], g.pending.options[0])
    assert any(e["type"] == "reshuffle" for e in g.events)


def test_illegal_actions_raise():
    g = Game(5, seed=0)
    bad = [(g.president, g.president), ((g.president + 1) % 5, g.pending.options[0]),
           (g.president, True), (g.president, 99)]
    for player, choice in bad:
        try:
            g.act(player, choice)
        except ValueError:
            continue
        raise AssertionError("accepted illegal action %r" % ((player, choice),))
    g.act(g.president, g.pending.options[0])
    voter = g.pending.players[0]
    g.act(voter, True)
    for player, choice in [(voter, True), (g.pending.players[0], 1)]:
        try:
            g.act(player, choice)
        except ValueError:
            continue
        raise AssertionError("accepted illegal vote")


def test_votes_hidden_until_all_cast():
    g = Game(5, seed=0)
    g.act(g.president, g.pending.options[0])
    g.act(g.pending.players[0], True)
    assert g.events[-1]["type"] == "nomination"


def test_same_seed_same_game():
    a, b = play_random(7, 11, check=False), play_random(7, 11, check=False)
    assert a.events == b.events and a.roles == b.roles


def test_random_games(per_count=300):
    return run_random(per_count)


def run_random(per_count):
    rows = []
    for n in range(5, 11):
        wins, steps, rounds = Counter(), 0, 0
        for seed in range(per_count):
            g = play_random(n, seed * 7 + n)
            wins[g.win_reason] += 1
            steps += len([e for e in g.events])
            rounds += g.round
        rows.append((n, wins, rounds / per_count))
    return rows


if __name__ == "__main__":
    per_count = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    tests = [(k, v) for k, v in sorted(globals().items())
             if k.startswith("test_") and k != "test_random_games"]
    for name, fn in tests:
        fn()
        print("ok  ", name)
    print("\n%d random-bot games per player count, invariants checked after every action:" % per_count)
    reasons = ["five_liberal_policies", "hitler_executed", "six_fascist_policies", "hitler_elected_chancellor"]
    print("players  rounds  " + "  ".join(r for r in reasons))
    for n, wins, rounds in run_random(per_count):
        print("%7d  %6.1f  " % (n, rounds) + "  ".join(
            ("%4.1f%%" % (100.0 * wins[r] / per_count)).rjust(len(r)) for r in reasons))
    print("\nall passed")
