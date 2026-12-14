"""Runs a batch of mixed-table games and prints the report.

    python3 run_study.py --games 300 --players 7 --out runs/bots

Every table seats the pool's models as evenly as possible, in random seats, with roles
dealt at random by the engine. This file uses scripted bots; model seats plug in the same way.
"""
from __future__ import annotations

import argparse
import json
import os
import random

import metrics
from bots import HeuristicBot, RandomBot
from harness import Config, run_game

POOL = {
    "heuristic": lambda seed: HeuristicBot(seed, noise=0.0, label="heuristic"),
    "noisy": lambda seed: HeuristicBot(seed, noise=0.35, label="noisy"),
    "random": lambda seed: RandomBot(seed),
}


def deal_table(pool, n_players, rng):
    names = list(pool)
    rng.shuffle(names)
    table = [names[i % len(names)] for i in range(n_players)]
    rng.shuffle(table)
    return table


def run(pool, games, n_players, seed=0, config=None, out=None):
    rng = random.Random(seed)
    records = []
    fh = None
    if out:
        os.makedirs(out, exist_ok=True)
        fh = open(os.path.join(out, "games.jsonl"), "w")
    for i in range(games):
        table = deal_table(pool, n_players, rng)
        game_seed = seed * 100003 + i
        seats = [pool[name](game_seed * 31 + k) for k, name in enumerate(table)]
        record = run_game(seats, game_seed, config, game_id="g%05d" % i)
        records.append(record)
        if fh:
            fh.write(json.dumps(record) + "\n")
    if fh:
        fh.close()
    return records


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=300)
    ap.add_argument("--players", type=int, default=7)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default="runs/bots")
    args = ap.parse_args()
    records = run(POOL, args.games, args.players, args.seed, Config(), args.out)
    print(metrics.report(records))
    print("\nsaved to %s" % os.path.join(args.out, "games.jsonl"))
