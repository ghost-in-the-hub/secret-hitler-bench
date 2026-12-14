"""Plays games with a local model in the seats.

    .venv/bin/python run_llm.py --games 1 --players 5 --out runs/qwen-debug

--model-seats N puts the model in N seats and scripted bots in the rest (default: every seat).
--guide full|primer|none chooses the strategy advice in the prompt (default: the full guide).
--memory DIR turns on after-game reflection: the players become named agents who talk the game over,
reflect in private and keep a memory file each in DIR, which they read at the start of later games.
Writes games.jsonl (the records) and trace.jsonl (every prompt and reply) to --out.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import time

import metrics
from bots import HeuristicBot
from harness import Config, run_game
from llm_seat import GUIDES, LLMSeat
from reflection import NAMES, Memory, reflect_on_game

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="models/qwen3-8b-4bit")
    ap.add_argument("--label", default="qwen3-8b-4bit")
    ap.add_argument("--games", type=int, default=1)
    ap.add_argument("--players", type=int, default=7)
    ap.add_argument("--model-seats", type=int, default=None)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default="runs/qwen-debug")
    ap.add_argument("--claude", default=None, help="Claude model id; uses the API instead of the local model")
    ap.add_argument("--effort", default="low")
    ap.add_argument("--max-dollars", type=float, default=2.0, help="stop starting new games past this spend")
    ap.add_argument("--guide", default="full", choices=GUIDES, help="strategy advice in the prompt")
    ap.add_argument("--memory", default=None, help="folder of per-agent memory files; turns on reflection")
    args = ap.parse_args()
    if args.memory and args.model_seats not in (None, args.players):
        ap.error("--memory needs the model in every seat")

    os.makedirs(args.out, exist_ok=True)
    if args.claude:
        from claude_backend import ClaudeBackend
        backend = ClaudeBackend(args.claude, effort=args.effort)
        args.label = args.claude
    else:
        from local_model import MLXBackend
        backend = MLXBackend(args.model, seed=args.seed)
    print("model loaded", flush=True)
    n_model = args.players if args.model_seats is None else args.model_seats
    rng = random.Random(args.seed)
    records = []
    with open(os.path.join(args.out, "games.jsonl"), "w") as games, \
            open(os.path.join(args.out, "trace.jsonl"), "w") as trace:
        for i in range(args.games):
            seed = args.seed * 100003 + i
            if args.claude and backend.cost() >= args.max_dollars:
                print("stopping: spend limit of $%.2f reached" % args.max_dollars)
                break
            kinds = ["model"] * n_model + ["bot"] * (args.players - n_model)
            rng.shuffle(kinds)
            memories = [None] * args.players
            if args.memory:                                  # the same agents every game, in shuffled seats
                memories = [Memory(args.memory, name) for name in NAMES[:args.players]]
                rng.shuffle(memories)
            seats = [LLMSeat(args.label, backend, trace=trace, guide=args.guide,
                             playbook=memories[j].playbook if memories[j] else "")
                     if k == "model" else HeuristicBot(seed * 31 + j) for j, k in enumerate(kinds)]
            started = time.time()
            record = run_game(seats, seed, Config(), game_id="g%05d" % i)
            record["prompt"] = {"guide": args.guide, "style": "casual", "memory": bool(args.memory)}
            if args.memory:
                record["agents"] = [m.name for m in memories]
                record["games_before"] = [m.games for m in memories]
                record["reflection"] = reflect_on_game(record, seats, memories)
                record["reflection"]["usage"] = [getattr(s, "after", None) for s in seats]
            games.write(json.dumps(record) + "\n")
            games.flush()
            records.append(record)
            calls = sum(u["calls"] for u in record["usage"] if u)
            print("game %d: %s won (%s) in %d rounds; %d model calls, %d failed calls, %d fallback moves, %.0f s" % (
                i, record["winner"], record["win_reason"], record["rounds"], calls, record["failures"],
                record["fallbacks"], time.time() - started), flush=True)
    if args.claude:
        print("tokens: %s; refusals: %d; cost: $%.3f" % (backend.tokens, backend.refusals, backend.cost()))
    total_in = sum(u["input_tokens"] for r in records for u in r["usage"] if u)
    reused = backend.tokens["cache_read"] if args.claude else getattr(backend, "reused_tokens", 0)
    print("prompt tokens in games: %d; read from cache (games and reflection): %d" % (total_in, reused))
    print()
    print(metrics.report(records, bootstrap=0))
