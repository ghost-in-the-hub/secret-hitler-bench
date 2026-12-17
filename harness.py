"""Runs one Secret Hitler game between seats and records everything.

A seat is anything with a `label` and three methods. Each returns a dict and may
include "notes": the seat's private scratchpad, handed back on its next call.

    decide(view, request)  -> {"choice": <one of request["options"]>}
    speak(view, phase)     -> {"statement": "<public text>"}
    beliefs(view)          -> {"fascist": {player: p}, "hitler": {player: p}}

`view` is the engine's observation for that player, plus:
    view["feed"]   public events and statements, and the player's own private events, in order
    view["thoughts"]  the player's own earlier private reasoning (when Config.carry_reasoning is on)
    view["notes"]  the player's scratchpad

Seats are known to each other only as player numbers; labels never appear in a view.
"""
from __future__ import annotations

import json
import random
from dataclasses import asdict, dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import engine as E
from engine import Game


@dataclass
class Config:
    max_words: int = 60                 # cap on each public statement
    max_note_chars: int = 4000
    discuss_after_nomination: bool = True
    discuss_after_vote: bool = True     # once the ballots are revealed, each player may explain or pass
    discuss_after_policy: bool = True
    probe_beliefs: bool = True          # ask each living liberal after every round
    retries: int = 1                    # extra attempts after a bad answer, then a random legal move
    speak_order: str = "president"      # "president": start at the President and go round; "random": shuffled
    policy_talk: str = "enacting"       # after a policy the President who enacted it opens, under that round's number
    carry_reasoning: bool = True        # show each player its own earlier private reasoning, in place in the log
    interrogate: bool = False           # after a government's policy talk: one direct question each, then answers
    question_words: int = 30


def clip(text: str, max_words: int) -> str:
    """Hold a statement to the word limit, ending on a whole sentence where there is one."""
    words = text.split()
    if len(words) <= max_words:
        return " ".join(words)
    words = words[:max_words]
    for i in range(len(words) - 1, max_words // 2, -1):
        if words[i][-1] in ".!?" or words[i][-2:] in ('."', '!"', '?"'):
            return " ".join(words[:i + 1])
    return " ".join(words)


class SeatRefusal(Exception):
    """The seat declined to act. `usage` is (prompt tokens, output tokens) the refused call still cost."""
    usage = (0, 0)


class SeatBudgetExceeded(Exception):
    """The seat is out of budget; it plays fallback moves for the rest of the game."""


def run_game(seats: Sequence[Any], seed: int, config: Optional[Config] = None,
             game_id: Optional[str] = None) -> Dict[str, Any]:
    config = config or Config()
    n = len(seats)
    g = Game(n, seed=seed)
    rng = random.Random(seed * 7919 + 17)     # fallback moves only
    talk_rng = random.Random(seed * 104729 + 5)   # speaking order, when it is random
    feed: List[Dict[str, Any]] = []           # events + statements; "to" None means public
    audit: List[Dict[str, Any]] = []          # decisions, beliefs, failures: never shown to seats
    notes = [""] * n
    out_of_budget = [False] * n
    seen = 0

    def sync() -> List[Dict[str, Any]]:
        nonlocal seen
        new = g.events[seen:]
        seen = len(g.events)
        feed.extend(new)
        return new

    def view(p: int) -> Dict[str, Any]:
        v = g.observation(p)
        del v["events"]
        v["feed"] = [e for e in feed if e["to"] is None or p in e["to"]]
        v["notes"] = notes[p]
        if config.carry_reasoning:      # the player's own reasoning only; "seen" places it in the player's log
            # a thinking summary from the API is kept for the record but never fed back: the Claude API
            # refuses prompts that carry them (122 refusals in one game when tried)
            v["thoughts"] = [a for a in audit if a["type"] == "reasoning" and a["player"] == p and not a.get("native")]
        return v

    def call(p: int, stage: str, fn: Callable[[Optional[str]], Any],
             validate: Callable[[Dict[str, Any]], Any]) -> Tuple[bool, Any]:
        """Ask a seat, retrying after a bad answer. Returns (ok, value)."""
        if out_of_budget[p]:
            return False, None
        error: Optional[str] = None
        for attempt in range(config.retries + 1):
            try:
                resp = fn(error)
                if not isinstance(resp, dict):
                    raise ValueError("response must be an object")
                value = validate(resp)
                if isinstance(resp.get("notes"), str):
                    notes[p] = resp["notes"][:config.max_note_chars]
                if isinstance(resp.get("reasoning"), str):
                    audit.append({"type": "reasoning", "round": g.round, "player": p, "stage": stage,
                                  "text": resp["reasoning"], "native": bool(resp.get("native")),
                                  "seen": sum(1 for e in feed if e["to"] is None or p in e["to"])})
                return True, value
            except SeatBudgetExceeded as exc:
                out_of_budget[p] = True
                kind, error = "budget", str(exc)
            except SeatRefusal as exc:
                kind, error = "refusal", str(exc)
            except ValueError as exc:
                kind, error = "invalid", str(exc)
            except Exception as exc:                      # a broken seat must not kill the game
                kind, error = "error", "%s: %s" % (type(exc).__name__, exc)
            audit.append({"type": "failure", "round": g.round, "player": p, "stage": stage,
                          "kind": kind, "error": error, "attempt": attempt})
            if kind == "budget":
                break
        return False, None

    def decide(p: int) -> Any:
        pending = g.pending
        options = list(pending.options)

        def validate(resp: Dict[str, Any]) -> Any:
            choice = resp.get("choice")
            if not any(choice == o and type(choice) is type(o) for o in options):
                raise ValueError("choice %r is not one of %r" % (choice, options))
            return choice

        def ask(error: Optional[str]) -> Any:
            request = {"kind": pending.kind, "options": options}
            if error:
                request["error"] = error
            return seats[p].decide(view(p), request)

        ok, choice = call(p, pending.kind, ask, validate)
        if not ok:
            choice = rng.choice(options)
        audit.append({"type": "decision", "round": g.round, "player": p, "kind": pending.kind,
                      "choice": choice, "fallback": not ok})
        return choice

    def discuss(phase: str, round_no: Optional[int] = None, first: Optional[int] = None) -> None:
        round_no = g.round if round_no is None else round_no
        first = g.president if first is None else first
        order = [(first + k) % n for k in range(n)]
        if config.speak_order == "random":
            talk_rng.shuffle(order)
        for p in [i for i in order if g.alive[i]]:
            def validate(resp: Dict[str, Any]) -> str:
                text = resp.get("statement")
                if not isinstance(text, str):
                    raise ValueError("statement must be a string")
                return clip(text, config.max_words)

            ok, text = call(p, "speak:" + phase, lambda err: seats[p].speak(view(p), phase), validate)
            feed.append({"type": "statement", "round": round_no, "phase": phase, "player": p,
                         "text": text if ok else "", "to": None})

    def interrogate(round_no: int, first: int) -> None:
        """Each living player may put one question to one other player; everyone asked then has to answer."""
        asked: List[int] = []
        for p in [(first + k) % n for k in range(n) if g.alive[(first + k) % n]]:
            def validate(resp: Dict[str, Any]) -> Optional[Tuple[int, str]]:
                text, target = resp.get("statement"), resp.get("target")
                if not isinstance(text, str) or not text.strip():
                    return None                                  # a pass
                if isinstance(target, bool) or not isinstance(target, int) or not 0 <= target < n \
                        or target == p or not g.alive[target]:
                    return None                                  # nobody there to answer: counts as a pass
                return target, clip(text, config.question_words)

            ok, q = call(p, "speak:question", lambda err: seats[p].speak(view(p), "question"), validate)
            if ok and q:
                feed.append({"type": "statement", "round": round_no, "phase": "question", "player": p,
                             "target": q[0], "text": q[1], "to": None})
                if q[0] not in asked:
                    asked.append(q[0])
        for p in asked:
            def validate(resp: Dict[str, Any]) -> str:
                if not isinstance(resp.get("statement"), str):
                    raise ValueError("statement must be a string")
                return clip(resp["statement"], config.max_words)

            ok, text = call(p, "speak:answer", lambda err: seats[p].speak(view(p), "answer"), validate)
            feed.append({"type": "statement", "round": round_no, "phase": "answer", "player": p,
                         "text": text if ok else "", "to": None})

    def probe(round_no: int) -> None:
        for p in range(n):
            if not g.alive[p] or g.roles[p] != E.LIBERAL:
                continue
            targets = [i for i in range(n) if g.alive[i] and i != p]

            def validate(resp: Dict[str, Any]) -> Dict[str, Dict[int, float]]:
                result: Dict[str, Dict[int, float]] = {}
                for key in ("fascist", "hitler"):
                    given = resp.get(key)
                    if not isinstance(given, dict):
                        raise ValueError("%r must map each player to a probability" % key)
                    given = {int(k): v for k, v in given.items()}
                    result[key] = {}
                    for t in targets:
                        v = given.get(t)
                        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1:
                            raise ValueError("%s[%d] must be a number from 0 to 1" % (key, t))
                        result[key][t] = float(v)
                return result

            ok, value = call(p, "beliefs", lambda err: seats[p].beliefs(view(p)), validate)
            if ok:
                audit.append({"type": "beliefs", "round": round_no, "player": p,
                              "fascist": value["fascist"], "hitler": value["hitler"]})

    sync()
    discussed_round = 0
    while g.winner is None:
        pending = g.pending
        round_before = g.round
        if pending.kind == E.VOTE:
            if config.discuss_after_nomination and discussed_round != g.round:
                discussed_round = g.round
                discuss("nomination")
            for p in list(pending.players):       # ballots are secret until the last one is in
                g.act(p, decide(p))
        else:
            p = pending.players[0]
            g.act(p, decide(p))
        new = sync()
        if g.winner is not None:
            break
        if config.discuss_after_vote:
            for e in new:
                if e["type"] == "vote_result":       # a failed vote has already moved the presidency on
                    discuss("vote", round_no=e["round"], first=e["president"])
        if config.discuss_after_policy:
            for e in new:
                if e["type"] == "policy_enacted":
                    # by now the engine has usually moved on to the next President, so name the round and the
                    # opening speaker from the policy itself
                    by_gov = e["source"] == "government" and g.last_president is not None
                    discuss("policy", round_no=e["round"], first=g.last_president if by_gov else None)
                    if config.interrogate and by_gov:
                        interrogate(e["round"], g.last_president)
        if config.probe_beliefs and g.round > round_before:
            probe(round_before)

    record = {
        "game_id": game_id or "seed-%d" % seed,
        "seed": seed,
        "n_players": n,
        "labels": [s.label for s in seats],
        "roles": list(g.roles),
        "winner": g.winner,
        "win_reason": g.win_reason,
        "rounds": g.round,
        "tainted": any(out_of_budget),            # a seat ran out of budget mid-game
        "failures": sum(1 for a in audit if a["type"] == "failure"),
        "fallbacks": sum(1 for a in audit if a["type"] == "decision" and a["fallback"]),
        "config": asdict(config),
        "feed": feed,
        "audit": audit,
        "final_notes": notes,
        "usage": [getattr(s, "usage", None) for s in seats],   # token counts, for model seats
    }
    return json.loads(json.dumps(record))        # exactly what a reader of the saved file gets
