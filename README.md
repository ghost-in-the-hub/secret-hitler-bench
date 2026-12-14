# secret-hitler-bench

A small benchmark that has language models play the hidden-role game Secret Hitler against each other,
then scores how they vote, how accurate their private suspicions are, and who wins.

**Status: early and small-sample.** The results here come from a handful of games with one model in
every seat. They show how the models behave, not how strong they are, and the prompts include a short
strategy primer that may steer play. A write-up of the results is not included yet.

## How it works

Code enforces the rules and decides what each player may see. Models only choose moves and talk.

| File | Role |
|---|---|
| `engine.py` | The rules as a state machine: roles, deck, powers, veto, win conditions, per-player views |
| `harness.py` | Runs a game: asks seats for moves, public discussion, private notes, belief questions, failure handling, logging |
| `bots.py` | Scripted players for testing at no cost |
| `llm_seat.py` | Turns a player's view into a prompt and a model's JSON reply into a move |
| `local_model.py` | Backend for a local model through MLX (Apple Silicon) |
| `claude_backend.py` | Backend for Claude models through the Anthropic API, with prompt caching and cost tracking |
| `metrics.py` | Win rate by side, Liberal voting accuracy, belief scores (Brier, log loss), Bradley-Terry ratings with bootstrap intervals |
| `run_study.py` | Scripted-bot study |
| `run_llm.py` | Model games |

Each player is known to the others only as `P0`, `P1`, and so on. Ballots are secret until all are in.
Every player keeps private notes for the length of one game. After each round, living Liberals are
privately asked for the probability that each other player is a Fascist, and is Hitler.

## Running it

Tests and scripted bots need only Python 3.9+ and numpy:

```
python3 test_engine.py          # rule scenarios + random games with invariant checks
python3 test_harness.py         # harness, metrics, prompt and privacy tests
python3 run_study.py --games 600 --players 7
```

Model games use a virtual environment:

```
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python numpy anthropic mlx-lm

# Claude (reads ANTHROPIC_API_KEY from the environment; stops starting games past the spend limit)
.venv/bin/python run_llm.py --claude claude-haiku-5-5 --games 2 --players 7 --max-dollars 1 --out runs/my-run

# a local MLX model
.venv/bin/python run_llm.py --model models/qwen3-8b-4bit --games 1 --players 5 --out runs/local
```

Each run prints win rates, voting accuracy and belief scores when it finishes.

API keys are read from the environment only. Never put one in a file in this repository.

## What is in `runs/`

Game records (`games.jsonl`) for the first model games. Each record holds the public
log, every private card and ballot, private reasoning, notes, beliefs and failures. Full prompt traces
and the scripted-bot games are not checked in; both can be regenerated.

## Background

The design follows a plan to replicate ClocktowerBench-style evaluation on a small budget, and borrows
its table setup and voting-accuracy metric from METR's research note "Agents vs adversaries"
(December 2026). The belief probes and rating intervals are additions.

## Credit and licence of the game

Secret Hitler was created by Mike Boxleiter, Tommy Maranges and Max Temkin, with illustration by
Mackenzie Schubert, and is licensed under
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). This project is an independent,
non-commercial implementation of the rules for research. It uses none of the game's artwork and is not
affiliated with or endorsed by its creators.
