"""Scripted seats for testing the harness and metrics without any model."""
from __future__ import annotations

import math
import random
from typing import Any, Dict, List

import engine as E
from engine import F, L


def base_rates(view: Dict[str, Any]):
    n = view["n_players"]
    n_lib, n_fas = E.ROLE_COUNTS[n]
    return (n_fas + 1) / (n - 1), 1.0 / (n - 1)      # P(fascist party), P(Hitler) for a liberal


def others(view: Dict[str, Any]) -> List[int]:
    return [i for i, a in enumerate(view["alive"]) if a and i != view["player"]]


class RandomBot:
    label = "random"

    def __init__(self, seed: int = 0):
        self.rng = random.Random(seed)

    def decide(self, view, request):
        return {"choice": self.rng.choice(request["options"])}

    def speak(self, view, phase):
        return {"statement": "" if phase == "vote" else "No comment."}

    def beliefs(self, view):
        pf, ph = base_rates(view)
        return {"fascist": {t: pf for t in others(view)}, "hitler": {t: ph for t in others(view)}}


class HeuristicBot:
    """Plays its side sensibly from the public record. `noise` is the share of random moves."""

    def __init__(self, seed: int = 0, noise: float = 0.0, label: str = "heuristic"):
        self.rng = random.Random(seed)
        self.noise = noise
        self.label = label

    # suspicion of each player, rebuilt from the feed on every call
    def _suspicion(self, view) -> List[float]:
        me = view["player"]
        s = [0.0] * view["n_players"]
        gov = draw = passed = None
        for e in view["feed"]:
            t = e["type"]
            if t == "vote_result" and e["passed"]:
                gov, passed = (e["president"], e["chancellor"]), None
            elif t == "president_draw":
                draw = list(e["cards"])
            elif t == "president_discard":
                passed = list(draw)
                passed.remove(e["discarded"])
            elif t == "chancellor_receive" and e["cards"] == [F, F] and gov:
                s[gov[0]] += 0.5
            elif t == "policy_enacted" and e["source"] == "government" and gov:
                pres, chan = gov
                if e["policy"] == F:
                    s[pres] += 1.0
                    s[chan] += 1.5
                    if pres == me and passed and L in passed:
                        s[chan] += 10.0                 # I handed them a liberal policy
                else:
                    s[pres] -= 0.5
                    s[chan] -= 0.5
                passed = None
            elif t == "investigation_result":
                s[e["target"]] += 10.0 if e["party"] == E.FASCIST else -10.0
        return s

    def _pick(self, options, key):
        options = list(options)
        self.rng.shuffle(options)
        return min(options, key=key)

    def decide(self, view, request):
        options = request["options"]
        if self.rng.random() < self.noise:
            return {"choice": self.rng.choice(options)}
        kind = request["kind"]
        s = self._suspicion(view)
        team = set(view["known_fascists"])
        hitler = view["known_hitler"]
        if hitler is not None:
            team.add(hitler)
        plays_fascist = view["role"] == E.FASCIST or (view["role"] == E.HITLER and team)

        if kind == E.VOTE:
            pres, chan = view["president"], view["chancellor"]
            if view["player"] in (pres, chan):
                return {"choice": True}
            if plays_fascist:
                return {"choice": True if {pres, chan} & team else self.rng.random() < 0.5}
            if view["fascist_policies"] >= 3 and chan not in view["confirmed_not_hitler"] and s[chan] > 0:
                return {"choice": False}
            score = s[pres] + s[chan]
            if view["election_tracker"] == 2 and score < 3:
                return {"choice": True}
            return {"choice": score <= 0.5}

        if kind in (E.PRESIDENT_DISCARD, E.CHANCELLOR_DISCARD):
            cards = [o for o in options if o != E.VETO]
            if not plays_fascist and cards == [F] and E.VETO in options:
                return {"choice": E.VETO}
            want = L if plays_fascist else F
            return {"choice": want if want in cards else cards[0]}

        if kind == E.VETO_RESPONSE:
            return {"choice": not plays_fascist}

        if plays_fascist:
            mates = [o for o in options if o in team]
            if kind == E.NOMINATE:
                if hitler in options and view["fascist_policies"] >= 3:
                    return {"choice": hitler}
                return {"choice": self.rng.choice(mates or options)}
            if kind == E.SPECIAL_ELECTION:
                return {"choice": self.rng.choice(mates or options)}
            rest = [o for o in options if o not in team]      # investigate / execute a liberal
            return {"choice": self.rng.choice(rest or options)}

        if kind in (E.NOMINATE, E.SPECIAL_ELECTION):
            return {"choice": self._pick(options, lambda o: s[o])}
        return {"choice": self._pick(options, lambda o: -s[o])}   # investigate / execute

    def speak(self, view, phase):
        if phase == "vote":
            return {"statement": ""}
        s = self._suspicion(view)
        targets = others(view)
        worst = max(targets, key=lambda t: s[t])
        if s[worst] > 1:
            return {"statement": "I suspect Player %d." % worst}
        return {"statement": "No strong read yet."}

    def beliefs(self, view):
        s = self._suspicion(view)
        pf, _ = base_rates(view)
        prior = math.log(pf / (1 - pf))
        fascist = {}
        for t in others(view):
            p = 1 / (1 + math.exp(-(prior + 0.25 * s[t])))
            fascist[t] = min(0.98, max(0.02, p))
        weight = {t: (0.001 if t in view["confirmed_not_hitler"] else fascist[t]) for t in fascist}
        total = sum(weight.values())
        return {"fascist": fascist, "hitler": {t: w / total for t, w in weight.items()}}
