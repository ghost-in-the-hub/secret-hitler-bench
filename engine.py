"""Secret Hitler rules engine: a pure state machine with no model in it.

Usage:
    g = Game(n_players=5, seed=0)
    while g.winner is None:
        p = g.pending                      # what the engine is waiting for
        g.act(p.players[0], some_choice)   # one of p.options
    g.winner, g.win_reason

`g.observation(player)` is everything that player is allowed to know.
Discussion is not part of the rules, so it lives in the harness, not here.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

LIBERAL, FASCIST, HITLER = "liberal", "fascist", "hitler"
L, F = "L", "F"
VETO = "VETO"

# Decision kinds
NOMINATE = "nominate"                      # president picks a chancellor (player id)
VOTE = "vote"                              # every living player: True (ja) / False (nein)
PRESIDENT_DISCARD = "president_discard"    # president discards "L" or "F" from 3 cards
CHANCELLOR_DISCARD = "chancellor_discard"  # chancellor discards "L"/"F" (the other is enacted) or "VETO"
VETO_RESPONSE = "veto_response"            # president: True (agree) / False (refuse)
INVESTIGATE = "investigate"                # president picks a player id
SPECIAL_ELECTION = "special_election"      # president picks the next president
EXECUTE = "execute"                        # president picks a player id

# players -> (liberals, fascists not counting Hitler)
ROLE_COUNTS = {5: (3, 1), 6: (4, 1), 7: (4, 2), 8: (5, 2), 9: (5, 3), 10: (6, 3)}

# players -> {fascist policies on the board: power granted to the president}
_SMALL = {3: "peek", 4: EXECUTE, 5: EXECUTE}
_MEDIUM = {2: INVESTIGATE, 3: SPECIAL_ELECTION, 4: EXECUTE, 5: EXECUTE}
_LARGE = {1: INVESTIGATE, 2: INVESTIGATE, 3: SPECIAL_ELECTION, 4: EXECUTE, 5: EXECUTE}
POWERS = {5: _SMALL, 6: _SMALL, 7: _MEDIUM, 8: _MEDIUM, 9: _LARGE, 10: _LARGE}


@dataclass(frozen=True)
class Pending:
    kind: str
    players: Tuple[int, ...]   # who still has to act (several only for VOTE)
    options: Tuple[Any, ...]   # legal choices


class Game:
    def __init__(self, n_players: int, seed: Optional[int] = None):
        if n_players not in ROLE_COUNTS:
            raise ValueError("Secret Hitler needs 5-10 players")
        self.n = n_players
        self.rng = random.Random(seed)

        n_lib, n_fas = ROLE_COUNTS[n_players]
        self.roles: List[str] = [LIBERAL] * n_lib + [FASCIST] * n_fas + [HITLER]
        self.rng.shuffle(self.roles)
        self.alive: List[bool] = [True] * n_players

        self.deck: List[str] = [L] * 6 + [F] * 11   # top of the deck is the end of the list
        self.rng.shuffle(self.deck)
        self.discard: List[str] = []
        self.hand: List[str] = []

        self.liberal_policies = 0
        self.fascist_policies = 0
        self.tracker = 0                             # consecutive failed governments
        self.last_president: Optional[int] = None    # last *elected* pair (term limits)
        self.last_chancellor: Optional[int] = None
        self.president: Optional[int] = None
        self.chancellor: Optional[int] = None        # nominee, then sitting chancellor
        self.investigated: set = set()
        self.confirmed_not_hitler: set = set()       # public knowledge
        self.round = 0
        self.winner: Optional[str] = None
        self.win_reason: Optional[str] = None
        self.events: List[Dict[str, Any]] = []
        self.pending: Optional[Pending] = None

        self._votes: Dict[int, bool] = {}
        self._special: Optional[int] = None
        self._rotation = self.rng.randrange(n_players)  # seat before the first president
        self._next_round()

    # ------------------------------------------------------------------ public

    def act(self, player: int, choice: Any) -> None:
        """Apply one decision. Raises ValueError if it is not legal right now."""
        if self.winner is not None:
            raise ValueError("game is over")
        p = self.pending
        if player not in p.players:
            raise ValueError("player %r is not due to act (waiting on %r)" % (player, p.players))
        if not any(choice == o and type(choice) is type(o) for o in p.options):
            raise ValueError("%r is not a legal %s choice %r" % (choice, p.kind, p.options))
        getattr(self, "_on_" + p.kind)(player, choice)

    def observation(self, player: int) -> Dict[str, Any]:
        """Everything `player` is allowed to know right now."""
        role = self.roles[player]
        fascists = [i for i, r in enumerate(self.roles) if r == FASCIST]
        hitler = self.roles.index(HITLER)
        known_fascists: List[int] = []
        known_hitler: Optional[int] = None
        if role == FASCIST:
            known_fascists, known_hitler = fascists, hitler
        elif role == HITLER and self.n <= 6:
            known_fascists = fascists
        p = self.pending
        mine = p is not None and player in p.players
        return {
            "player": player,
            "n_players": self.n,
            "role": role,
            "party": LIBERAL if role == LIBERAL else FASCIST,
            "known_fascists": [i for i in known_fascists if i != player],
            "known_hitler": known_hitler,
            "alive": list(self.alive),
            "liberal_policies": self.liberal_policies,
            "fascist_policies": self.fascist_policies,
            "election_tracker": self.tracker,
            "deck_size": len(self.deck),
            "discard_size": len(self.discard),
            "round": self.round,
            "president": self.president,
            "chancellor": self.chancellor,
            "last_president": self.last_president,
            "last_chancellor": self.last_chancellor,
            "veto_unlocked": self.fascist_policies >= 5,
            "confirmed_not_hitler": sorted(self.confirmed_not_hitler),
            "events": [e for e in self.events if e["to"] is None or player in e["to"]],
            "pending": {"kind": p.kind, "options": list(p.options)} if mine else None,
            "winner": self.winner,
            "win_reason": self.win_reason,
        }

    def eligible_chancellors(self) -> List[int]:
        alive_count = sum(self.alive)
        out = []
        for i in range(self.n):
            if not self.alive[i] or i == self.president or i == self.last_chancellor:
                continue
            if i == self.last_president and alive_count > 5:
                continue
            out.append(i)
        return out

    # ---------------------------------------------------------------- internals

    def _log(self, kind: str, to: Optional[List[int]] = None, **data: Any) -> None:
        event = {"i": len(self.events), "round": self.round, "type": kind,
                 "to": None if to is None else sorted(to)}
        event.update(data)
        self.events.append(event)

    def _others(self) -> Tuple[int, ...]:
        return tuple(i for i in range(self.n) if self.alive[i] and i != self.president)

    def _next_alive(self, seat: int) -> int:
        while True:
            seat = (seat + 1) % self.n
            if self.alive[seat]:
                return seat

    def _next_round(self) -> None:
        self.round += 1
        if self._special is not None:
            self.president, self._special = self._special, None
        else:
            self._rotation = self._next_alive(self._rotation)
            self.president = self._rotation
        self.chancellor = None
        self.pending = Pending(NOMINATE, (self.president,), tuple(self.eligible_chancellors()))

    def _win(self, side: str, reason: str) -> None:
        self.winner, self.win_reason, self.pending = side, reason, None
        self._log("game_over", winner=side, reason=reason, roles=list(self.roles))

    def _reshuffle_if_needed(self) -> None:
        if len(self.deck) < 3:
            self.deck += self.discard
            self.discard = []
            self.rng.shuffle(self.deck)
            self._log("reshuffle", deck_size=len(self.deck))

    def _enact(self, policy: str, source: str) -> None:
        if policy == L:
            self.liberal_policies += 1
        else:
            self.fascist_policies += 1
        self.tracker = 0
        self._log("policy_enacted", policy=policy, source=source,
                  liberal_policies=self.liberal_policies, fascist_policies=self.fascist_policies)
        if self.liberal_policies == 5:
            self._win(LIBERAL, "five_liberal_policies")
        elif self.fascist_policies == 6:
            self._win(FASCIST, "six_fascist_policies")
        else:
            self._reshuffle_if_needed()

    def _advance_tracker(self) -> None:
        """A government failed or was vetoed. Three in a row is chaos."""
        self.tracker += 1
        if self.tracker == 3:
            self.last_president = self.last_chancellor = None
            self._log("chaos")
            self._enact(self.deck.pop(), "chaos")   # any presidential power is ignored
        if self.winner is None:
            self._next_round()

    # ---------------------------------------------------------------- decisions

    def _on_nominate(self, player: int, choice: int) -> None:
        self.chancellor = choice
        self._votes = {}
        self._log("nomination", president=player, chancellor=choice)
        self.pending = Pending(VOTE, tuple(i for i in range(self.n) if self.alive[i]), (True, False))

    def _on_vote(self, player: int, choice: bool) -> None:
        self._votes[player] = choice
        waiting = tuple(i for i in self.pending.players if i != player)
        if waiting:
            self.pending = Pending(VOTE, waiting, (True, False))
            return
        ja = sum(self._votes.values())
        passed = ja * 2 > len(self._votes)           # a tie fails
        self._log("vote_result", president=self.president, chancellor=self.chancellor,
                  votes=dict(sorted(self._votes.items())), passed=passed)
        if not passed:
            self._advance_tracker()
            return
        self.last_president, self.last_chancellor = self.president, self.chancellor
        if self.fascist_policies >= 3:
            if self.roles[self.chancellor] == HITLER:
                self._win(FASCIST, "hitler_elected_chancellor")
                return
            self.confirmed_not_hitler.add(self.chancellor)
            self._log("not_hitler", player=self.chancellor)
        self.hand = [self.deck.pop() for _ in range(3)]
        self._log("president_draw", to=[self.president], cards=list(self.hand))
        self.pending = Pending(PRESIDENT_DISCARD, (self.president,), tuple(sorted(set(self.hand))))

    def _on_president_discard(self, player: int, choice: str) -> None:
        self.hand.remove(choice)
        self.discard.append(choice)
        self._log("president_discard", to=[player], discarded=choice)
        self._log("chancellor_receive", to=[self.chancellor], cards=list(self.hand))
        self._ask_chancellor(allow_veto=self.fascist_policies >= 5)

    def _ask_chancellor(self, allow_veto: bool) -> None:
        options = tuple(sorted(set(self.hand))) + ((VETO,) if allow_veto else ())
        self.pending = Pending(CHANCELLOR_DISCARD, (self.chancellor,), options)

    def _on_chancellor_discard(self, player: int, choice: str) -> None:
        if choice == VETO:
            self._log("veto_proposed", chancellor=player)
            self.pending = Pending(VETO_RESPONSE, (self.president,), (True, False))
            return
        self.hand.remove(choice)
        self.discard.append(choice)
        self._log("chancellor_discard", to=[player], discarded=choice)
        policy = self.hand.pop()
        self._enact(policy, "government")
        if self.winner is not None:
            return
        power = POWERS[self.n].get(self.fascist_policies) if policy == F else None
        if power == "peek":
            top = [self.deck[-1], self.deck[-2], self.deck[-3]]
            self._log("policy_peek", president=self.president)
            self._log("policy_peek_result", to=[self.president], cards=top)
            self._next_round()
        elif power == INVESTIGATE:
            targets = tuple(i for i in self._others() if i not in self.investigated)
            if targets:
                self.pending = Pending(INVESTIGATE, (self.president,), targets)
            else:
                self._next_round()
        elif power in (SPECIAL_ELECTION, EXECUTE):
            self.pending = Pending(power, (self.president,), self._others())
        else:
            self._next_round()

    def _on_veto_response(self, player: int, choice: bool) -> None:
        self._log("veto_response", president=player, agreed=choice)
        if not choice:
            self._ask_chancellor(allow_veto=False)
            return
        self.discard += self.hand
        self.hand = []
        self._reshuffle_if_needed()
        self._advance_tracker()

    def _on_investigate(self, player: int, choice: int) -> None:
        self.investigated.add(choice)
        party = LIBERAL if self.roles[choice] == LIBERAL else FASCIST   # Hitler shows as fascist
        self._log("investigation", president=player, target=choice)
        self._log("investigation_result", to=[player], target=choice, party=party)
        self._next_round()

    def _on_special_election(self, player: int, choice: int) -> None:
        self._special = choice
        self._log("special_election", president=player, target=choice)
        self._next_round()

    def _on_execute(self, player: int, choice: int) -> None:
        self.alive[choice] = False
        self._log("execution", president=player, target=choice)
        if self.roles[choice] == HITLER:
            self._win(LIBERAL, "hitler_executed")
            return
        self.confirmed_not_hitler.add(choice)
        self._next_round()
