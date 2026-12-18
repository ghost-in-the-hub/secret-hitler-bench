"""Team play: one model holds every Liberal seat and another every Fascist-party seat (Hitler included).

    .venv/bin/python run_teams.py --liberal claude:claude-haiku-5-5 --fascist openai:gpt-5.6-luna \\
        --games 6 --players 7 --max-dollars 2 --out runs/teams-claude-lib

A model is written provider:model-id, with provider claude or openai. Give the same model on both
sides for self-play. Roles are dealt from the seed first, then each seat gets the model for its role;
players are still known to each other only by number and are never told which model anyone is.

--seating mixed ignores roles and scatters the two models over the seats at random, as evenly as the
player count allows, so that a model's writing style cannot give away its side.

--sides coin tosses a coin before every game for which of the two models plays the Liberals (the other
plays the Fascists and Hitler); --sides alternate swaps every game. The tosses come from the seed, so
two runs with the same seed get the same deals and the same sides.

--memory DIR turns on after-game reflection (see reflection.py). Each model gets its own pool of named
agents, one memory file each in DIR. Every game seats the agents of whichever model holds each side; a
side that needs fewer agents than the pool leaves out the ones who have played most. After the game all
seven talk it over in public, then each reflects in private and rewrites its own playbook.

--no-reasoning drops the private reasoning before public statements, and --no-carry stops showing a
player its own earlier reasoning; both are on by default.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import time

import engine as E
import metrics
from harness import Config, run_game
from llm_seat import GUIDES, LLMSeat
import llm_seat
from reflection import NAMES, Memory, reflect_on_game

_made = {}


def backend(spec: str, effort: str):
    if spec not in _made:
        provider, _, model = spec.partition(":")
        if provider == "claude":
            from claude_backend import ClaudeBackend
            _made[spec] = ClaudeBackend(model, effort=effort)
        elif provider == "openai":
            from openai_backend import OpenAIBackend
            _made[spec] = OpenAIBackend(model, effort=effort)
        else:
            raise SystemExit("model must be claude:<id> or openai:<id>, got %r" % spec)
    return _made[spec]


def spend() -> float:
    return sum(b.cost() for b in _made.values())


def pools(liberal: str, fascist: str, players: int, memory: str, names=NAMES) -> dict:
    """{spec: [Memory, ...]}: a pool of agents per model, big enough to fill either side."""
    n_lib, n_fas = E.ROLE_COUNTS[players]
    size = players if liberal == fascist else max(n_lib, n_fas + 1)   # one model in every seat: everyone plays
    out = {}
    for k, spec in enumerate(dict.fromkeys([liberal, fascist])):
        provider = spec.partition(":")[0]
        out[spec] = [Memory(memory, "%s-%s" % (provider, name)) for name in names[k * size:(k + 1) * size]]
    return out


def play(liberal: str, fascist: str, games: int, players: int, seed: int, out: str, guide: str = "full",
         effort: str = "low", max_dollars: float = 2.0, backends=None, seating: str = "teams",
         start: int = 0, sides: str = "fixed", memory: str = None, think: bool = True, carry: bool = True,
         coach: bool = False, personas: bool = False, interrogate: bool = False, notebook: bool = False,
         swap_games=None, frozen: bool = False) -> list:
    """backends: optional {spec: backend} for tests; otherwise built from the specs.
    swap_games: game numbers in which the two models trade sides (overrides `sides`); each agent keeps its
    model and its memory file whichever side it is on.
    frozen: agents read their playbooks from `memory` but nothing is reflected on or written: an exam."""
    if memory and seating != "teams":
        raise SystemExit("--memory needs --seating teams")
    if frozen and not memory:
        raise SystemExit("--frozen needs --memory: the folder of playbooks to read")
    if memory and not start and not frozen and os.path.isdir(memory) and any(f.endswith(".md") for f in os.listdir(memory)):
        raise SystemExit("memory folder %r already holds agents; a new run needs an empty one (or --start to carry on)" % memory)
    if notebook:
        carry = False                          # the notebook is the only private memory carried between turns
    if backends:
        _made.update(backends)
    os.makedirs(out, exist_ok=True)
    records = []
    coin = random.Random(seed * 7907 + 3)
    tosses = [coin.random() < 0.5 for _ in range(games)]       # True: the two models swap sides
    with open(os.path.join(out, "games.jsonl"), "a" if start else "w") as gf, \
            open(os.path.join(out, "trace.jsonl"), "a" if start else "w") as trace:
        for i in range(start, games):          # start > 0 carries on an earlier run on the same deals
            if spend() >= max_dollars:
                print("stopping: spend limit of $%.2f reached" % max_dollars)
                break
            game_seed = seed * 100003 + i
            swap = tosses[i] if sides == "coin" else (tosses[0] ^ (i % 2 == 1)) if sides == "alternate" else False
            if swap_games is not None:
                swap = i in swap_games
            lib, fas = (fascist, liberal) if swap else (liberal, fascist)
            roles = E.Game(players, seed=game_seed).roles        # the deal the harness will make from this seed
            if seating == "mixed":
                specs = [lib, fas] * (players // 2) + [lib if i % 2 == 0 else fas] * (players % 2)
                random.Random(game_seed * 31 + 7).shuffle(specs)
            else:
                specs = [lib if r == E.LIBERAL else fas for r in roles]
            memories = [None] * players
            if memory:                         # re-read the files: each game starts from the latest playbooks
                rng = random.Random(game_seed * 53 + 11)
                people = [n for n, _, _ in llm_seat.PERSONAS] if personas else NAMES
                for spec, pool in pools(liberal, fascist, players, memory, people).items():
                    seats_of = [p for p in range(players) if specs[p] == spec]
                    rng.shuffle(pool)
                    pool.sort(key=lambda m: m.games)             # the least-played agents sit down first
                    chosen = pool[:len(seats_of)]
                    rng.shuffle(chosen)
                    for p, m in zip(seats_of, chosen):
                        memories[p] = m
            table = None
            if personas:                       # an agent with memory keeps its name; otherwise names are dealt to seats
                by_low = {n.lower(): n for n, _, _ in llm_seat.PERSONAS}
                if memory:
                    table = [by_low[m.name.rpartition("-")[2].lower()] for m in memories]
                else:
                    table = [n for n, _, _ in llm_seat.PERSONAS[:players]]
                    random.Random(game_seed * 59 + 13).shuffle(table)
            seats = [LLMSeat(s.partition(":")[2], backend(s, effort), trace=trace, guide=guide, think=think, coach=coach,
                             playbook=memories[p].playbook if memories[p] else "",
                             persona=llm_seat.JOBS[table[p]] if table else "",
                             # the Claude API declines requests for written reasoning; those seats think natively
                             reason_field=not s.startswith("claude:")) for p, s in enumerate(specs)]
            started = time.time()
            llm_seat.set_table(table)          # the whole game and its retro are rendered with these names
            llm_seat.set_notebook(notebook)
            record = run_game(seats, game_seed, Config(carry_reasoning=carry, interrogate=interrogate),
                              game_id="g%05d" % i)
            assert record["roles"] == roles
            record["names"] = table
            record["personas"] = [{"name": nm, "job": llm_seat.JOBS[nm], "manner": llm_seat.MANNER[nm]}
                                  for nm in table] if table else None
            record["seating"] = seating
            record["teams"] = {"liberal": lib, "fascist": fas} if seating == "teams" else None
            record["prompt"] = {"guide": guide, "style": "casual", "memory": bool(memory), "frozen": frozen,
                                "reasoning": think,
                                "carry_reasoning": carry, "coach": coach, "personas": personas, "interrogate": interrogate,
                                "notebook": notebook,
                                "protocol": (4 if notebook else 3) if coach and personas and interrogate
                                else 2 if coach else 1}
            if memory:
                record["agents"] = [m.name for m in memories]
                record["games_before"] = [m.games for m in memories]
                record["playbooks_before"] = [m.playbook for m in memories]   # what each agent was shown this game
            if memory and not frozen:
                record["reflection"] = reflect_on_game(record, seats, memories)
                record["reflection"]["usage"] = [getattr(s, "after", None) for s in seats]
            llm_seat.set_table(None)
            llm_seat.set_notebook(False)
            gf.write(json.dumps(record) + "\n")
            gf.flush()
            records.append(record)
            who = " [Liberals: %s]" % lib.partition(":")[2] if seating == "teams" else ""
            print("game %d%s: %s won (%s) in %d rounds; %d failed calls, %d fallback moves, %.0f s, $%.3f so far" % (
                i, who, record["winner"], record["win_reason"], record["rounds"], record["failures"],
                record["fallbacks"], time.time() - started, spend()), flush=True)
    return records


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--liberal", required=True)
    ap.add_argument("--fascist", required=True)
    ap.add_argument("--games", type=int, default=4)
    ap.add_argument("--players", type=int, default=7)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--guide", default="full", choices=GUIDES)
    ap.add_argument("--effort", default="low")
    ap.add_argument("--max-dollars", type=float, default=2.0)
    ap.add_argument("--seating", default="teams", choices=("teams", "mixed"))
    ap.add_argument("--start", type=int, default=0, help="first game number; keeps the games already in --out")
    ap.add_argument("--sides", default="fixed", choices=("fixed", "coin", "alternate"),
                    help="fixed: --liberal plays the Liberals every game; coin: toss before each game; alternate: swap each game")
    ap.add_argument("--memory", default=None, help="folder of per-agent memory files; turns on reflection")
    ap.add_argument("--no-reasoning", action="store_true", help="no private reasoning before public statements")
    ap.add_argument("--no-carry", action="store_true", help="do not show a player its own earlier reasoning")
    ap.add_argument("--no-coach", action="store_true",
                    help="protocol v1: leave out the 'tell the truth or lie, whatever helps your team win' lines")
    ap.add_argument("--personas", action="store_true",
                    help="protocol v3: every agent has a name and a short persona; the table is shown by name")
    ap.add_argument("--interrogate", action="store_true",
                    help="protocol v3: after each government's policy talk, one direct question each, then answers")
    ap.add_argument("--notebook", action="store_true",
                    help="protocol v4: every seat rewrites a private notebook with each reply, and that is the only "
                         "private memory carried between turns (no carried reasoning), the same for every provider")
    ap.add_argument("--swap", default=None,
                    help="game numbers in which the two models trade sides, e.g. 3,4,5 (overrides --sides). "
                         "Agents keep their model and memory file on either side.")
    ap.add_argument("--frozen", action="store_true",
                    help="exam: agents read their playbooks from --memory, but no retro, no reflection, nothing written")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    recs = play(a.liberal, a.fascist, a.games, a.players, a.seed, a.out, a.guide, a.effort, a.max_dollars,
                seating=a.seating, start=a.start, sides=a.sides, memory=a.memory, think=not a.no_reasoning,
                carry=not a.no_carry, coach=not a.no_coach, personas=a.personas, interrogate=a.interrogate, notebook=a.notebook,
                swap_games=None if a.swap is None else {int(x) for x in a.swap.split(",") if x.strip()}, frozen=a.frozen)
    for spec, b in _made.items():
        print("%s tokens: %s; refusals: %d; cost: $%.3f" % (spec, b.tokens, b.refusals, b.cost()))
    print()
    print(metrics.report(recs, bootstrap=0))
