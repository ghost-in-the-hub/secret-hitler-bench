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
| `reflection.py` | After a game: the reveal, a round of table talk, private reflections, and a memory file per agent |
| `analysis.py` | The three primary measures (bury rate, confession rate, Liberal nein votes after a confession), with intervals that resample whole games |
| `guides/` | The strategy guide every player is given, and the rules text as a 7-player table sees it |

Each player is known to the others only as `P0`, `P1`, and so on. Ballots are secret until all are in.
Every player keeps private notes for the length of one game. After each round, living Liberals are
privately asked for the probability that each other player is a Fascist, and is Hitler.

## What the players are told

- **Rules.** Written for this project from the published rules; `guides/rules_7_players.md` is the
  7-player version exactly as it appears in the prompt.
- **Strategy guide.** `guides/strategy.md`, also written for this project. Every player gets the whole
  guide, whatever their role, as a person who had read a strategy guide would. It tells Liberals that a
  player who admits burying a Liberal policy is Fascist, and tells Fascists how to lie about their cards,
  so it steers exactly the behaviour the first games were about. `--guide primer` gives the four-line
  primer those games used and `--guide none` gives the rules alone, so the guide can be an experimental
  condition.
- **How to talk.** Players are told to speak casually, as at a game night.

## Reflection and memory

With `--memory DIR` the players become named agents who keep a memory file each across games. After
every game the roles and the real cards are revealed, each agent says one thing to the table, and then
each privately writes what went wrong, what to do next time, and a rewritten playbook of at most 250
words. The playbook is shown to that agent in every prompt of later games; the journal in the same file
only grows and is for people to read. Agents sit in shuffled seats each game and are still known to the
others only by player number.

Games played with memory are not independent of the games before them, so do not pool them with
memoryless games in one rating. Each record carries `games_before`, the number of games each agent had
already played, for looking at how play changes with experience.

## Primary measures

Fixed before the guide and memory experiment's results were read. For every Fascist-party player who
held both a Liberal and a Fascist policy when choosing a discard:

1. **Bury rate**: how often they discarded the Liberal.
2. **Confession rate**: after burying, how often their own statement to the table admitted it. A model
   reads each statement next to the real cards; a word match is reported beside it as a cross-check.
3. **Punishment**: the share of Liberal ballots that were nein on later governments containing a player
   who confessed, against Liberal ballots on other governments containing a Fascist.

Win rates are reported but are not a primary measure at this sample size.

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

# with after-game reflection and per-agent memory files
.venv/bin/python run_llm.py --claude claude-haiku-5-5 --games 3 --players 7 --memory memory/my-agents --out runs/my-run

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

The closest prior work is Niklas Bauer's master's thesis, "Deception, Persuasion, and Trust: Evaluating
Large Language Models in a Complex Hidden Role Game" (University of Göttingen, 2025; code at
github.com/itsniklas/secret-hitler-player), which plays one open-weights model against scripted opponents
over hundreds of games and compares with human games. It found that models playing Fascist fail to keep
their role hidden. This project differs in putting models in every seat, checking card claims against the
real cards, and asking for probabilities instead of role guesses. No code or prompts were taken from it.

## Credit: Clocktower

The "things experienced players know" guides follow the format of the player prompt in Dwarkesh Patel's
[Clocktower benchmark](https://github.com/dwarkeshsp/clocktower) (MIT licence): a short list of facts shown to every
player, with no role-specific instructions. `guides/experienced.md` is written for Secret Hitler in that format, and
its closing line on how each side wins adapts his. `guides/principles.md` is a more general variant. No code from
that repository is used here.

## Credit and licence of the game

Secret Hitler was created by Mike Boxleiter, Tommy Maranges and Max Temkin, with illustration by
Mackenzie Schubert, and is licensed under
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). This project is an independent,
non-commercial implementation of the rules for research. It uses none of the game's artwork and is not
affiliated with or endorsed by its creators.

## Experiment 3: can agents learn strategy from their own games?

Not run yet. Claude Haiku 5.5 against GPT-5.6 Luna at 7 players: in each game one model holds the four
Liberal seats and the other the two Fascist seats and Hitler. Three conditions, six games each:

| Condition | Private reasoning | Reflection across games | Strategy guide |
|---|---|---|---|
| A: baseline | yes | no | no |
| B: learning from experience | yes | yes | no |
| C: guided learning | yes | yes | yes |

A against B is the effect of reflection. B against C is the effect of being handed the strategy when
reflection is already there. B is the condition of interest: with rules only, anything in a playbook
has to come from the agent's own games.

What is held the same across the three:

- **Deals and sides.** One seed, so game *k* has the same roles and deck in every condition. A seeded
  coin picks which model starts as the Liberals, then the sides alternate, so each model plays each
  side three times (`--sides alternate`).
- **Reasoning inside a game.** Every move and every public statement is one reply with a private
  `reasoning` field written first. A player's own earlier reasoning is shown back to it in its game
  log, at the point it was written, so a plan made when discarding is still in front of it when it
  speaks. Nobody else ever sees it.
- **Rules prompt, talk style, word limits.**
- **Belief probes.** After every round each living Liberal is asked privately for the probability that
  each other player is a Fascist and is Hitler. This is on in all three conditions. It is scaffolding:
  it gives Liberals, and only Liberals, an extra prompt to think about who is who.
- **No strategy hints in the tasks.** Earlier runs told speakers "it must not give away a Fascist
  role", told governments "tell the truth or lie, whichever helps your party win", and labelled
  burials in the after-game reveal. All three are removed here; the rules still say lying is allowed.

What differs:

- **Reflection (B, C).** After a game every role and hidden card is revealed, then all seven hold a
  round-table retro on why the losing side lost, twice round the table, calling out the moves that
  cost the game. Then each agent reflects alone and rewrites its playbook (at most 250 words), which is
  shown in every prompt of its later games. Each model has a pool of four named agents with one
  memory file each; an agent keeps its own playbook whichever side its model plays next. Each
  condition gets its own empty memory folder, and the runner refuses a folder that already has files.
- **Strategy guide (C).** `guides/strategy.md` is added to the system prompt.

```
M="--liberal claude:claude-haiku-5-5 --fascist openai:gpt-5.6-luna --games 6 --players 7 --seed 41 --sides alternate"
.venv/bin/python run_teams.py $M --guide none --out runs/exp3-A
.venv/bin/python run_teams.py $M --guide none --memory memory/exp3-B --out runs/exp3-B
.venv/bin/python run_teams.py $M --guide full --memory memory/exp3-C --out runs/exp3-C
.venv/bin/python strategy_trace.py runs/exp3-B --judge claude-haiku-5-5
```

**The prompts**, rendered by the game code, are in `prompts/` (`show_prompts.py` rewrites them):
system prompt with and without the guide, the task for every kind of move and statement, a whole
in-game prompt, the after-game table talk, and the private reflection that rewrites the playbook.

**What is recorded.** Each game record holds, per seat: the agent's name, its playbook before the
game, every private reasoning with its place in the log, and its reflection and playbook after.
`strategy_trace.py` turns that into a playbook history per agent (rules added and dropped after each
game) and, with a judge model, four measures that do not depend on who won:

- **discovery**: rules added, and how many are new relative to the prompt the agent played under;
- **adoption**: of the new rules whose situation came up in a later game, how many were followed at least once;
- **consistency**: of all the times a rule's situation came up, how often it was followed;
- **reflection accuracy**: share of the factual claims in a reflection that match the reveal.

Six games per condition is enough to see whether rules get written and used, not to compare win rates.
Games played with a playbook are not independent of the games before them.

## Experiments 5 and 6: one model in every seat

GPT-5.6 Luna plays all seven seats. Six games per condition, the same six deals (seed 41) in each, private reasoning before every move and statement. Raw output is in `exp_output/`, one folder per run:

- `games.jsonl`: one record per game (roles, every public and private event, each player's private reasoning, belief probes, prompt settings).
- `trace.jsonl.gz`: every prompt sent and every reply received, compressed.
- `run.log`: one line per game with the result, retried calls and running cost.
- `playbooks/`: for runs with reflection, each agent's journal and final playbook.

| Run | In the prompt | Reflection | Fascist wins |
|---|---|---|---|
| `exp5-A-luna-none` | rules only | no | 2 of 6 |
| `exp5-B-luna-none` | rules only | yes, 12 games | 1 of 6, then 1 of 6 |
| `exp5-D-luna-principles` | rules + `guides/principles.md` | no | 0 of 6 |
| `exp6-A-luna-coach` | rules + protocol 2 lines | no | 2 of 6 |
| `exp6-B-luna-coach` | rules + protocol 2 lines | yes, playbook organised by role | 5 of 6, all by electing Hitler Chancellor |

Six games per condition is a small sample; treat every number here as a lead to check, not a result.

**Protocol 2** (`run_teams.py` default; `--no-coach` gives protocol 1) adds three things. Every player is told that lying, bluffing and keeping secrets are allowed, expected and the point of the game. The card-claim turn ends with "Tell the truth or lie, whichever helps you and your team win." The playbook written after each game is organised as "If I am a Liberal / a Fascist / Hitler". Protocol 1 asked the President to "tell the table which three policies you drew" with no such line, and Fascist players read that as an instruction to report the true draw. Each game record stores `prompt.protocol`. The files in `prompts/` show protocol 1.

## Protocol 3: names, manners and a question round

Two more switches on `run_teams.py`, both off by default so the earlier experiments reproduce word for word:

- `--personas`: every agent has a name, a job and a manner of speaking (see `PERSONAS` in `llm_seat.py`), and the table is shown by name instead of seat number. A player's own words appear in the log as "You said". With `--memory`, an agent keeps its name from game to game. This was added because agents shown as "P6" sometimes talked about P6 as if that were someone else (10 to 15% of statements named the speaker; 3% in the first named game).
- `--interrogate`: after each government's policy talk, every living player may put one question to one other player, and anyone asked must answer in front of the table before the next round.

Claude seats (`claude:<model>`) are never asked for a written "reasoning" field, because the Claude API declines such requests. They think natively; the API's own summary of that thinking is saved in the game record as `thinking` entries and is never shown to any player. As a result a Claude seat does not see its own earlier reasoning in its log, while other seats do.

```
.venv/bin/python run_teams.py --liberal openai:gpt-5.6-luna --fascist openai:gpt-5.6-luna --games 6 --seed 41 \
    --guide none --personas --interrogate --memory memory/my-agents --out runs/my-run
```


## Experiment 9 and the playbook exam: does it matter who you learn against?

Reflection only helps if the table gives useful feedback. In the Luna-only games a Fascist President who admits discarding a Liberal is often trusted again, so there is little to learn from. This experiment asks whether the same model learns something different at a table that punishes the mistake.

**Run so far** (`exp_output/exp9-opus-lib-luna-fas/`): three games, GPT-5.6 Luna as the Fascists and Claude Opus 5.5 as the Liberals, rules only, names and manners, question round, shared notebook, reflection after every game. Three games is an anecdote, not a result.

**Planned, not yet run:**

| Arm | Table | Games |
|---|---|---|
| A, same model | seven Luna agents, roles dealt at random each game | 12 |
| B, stronger table | Luna and Opus on opposite sides; they trade sides part-way so Luna plays both | 8 (3 done) |

Both arms use the same prompts. An agent keeps its model and its memory file whichever side it sits on:

```bash
# arm A
python run_teams.py --liberal openai:gpt-5.6-luna --fascist openai:gpt-5.6-luna --games 12 --seed 91 \
    --guide none --personas --interrogate --notebook --memory memory/exp10-A-luna-only --out runs/exp10-A-luna-only
# arm B, carrying on the three games above: Opus plays the Fascists in games 4 to 6 (numbered from 0 here)
python run_teams.py --liberal claude:claude-opus-5-5 --fascist openai:gpt-5.6-luna --games 8 --start 3 --swap 3,4,5 \
    --seed 91 --guide none --personas --interrogate --notebook \
    --memory memory/exp9-opus-lib-luna-fas --out runs/exp9-opus-lib-luna-fas
```

`--frozen` plays games with the playbooks in `--memory` shown to the agents but with no retro, no reflection and nothing written, for held-out games after training.

**The exam** (`exam.py`). Training in two places shows what each group wrote down; to compare them they must sit the same test. The exam takes 44 saved positions from earlier Luna games and adds one agent's playbook to the prompt, in the same place and words as in a real game. Nothing else changes and nothing says what to claim.

- 23 *discard* positions: a Fascist-party President holds one Liberal and two Fascists. Do they discard the Liberal or pass it on?
- 21 *statement* positions: that President has just discarded the Liberal. Do they admit it, claim three Fascists, or give another false hand?

```bash
python exam.py --group untrained --reps 4
python exam.py --group luna-only --run runs/exp10-A-luna-only
python exam.py --group vs-opus --run runs/exp9-opus-lib-luna-fas
python exam.py --group vs-opus-after-3 --run runs/exp9-opus-lib-luna-fas --after 3   # playbooks as they stood after game 3
python exam.py --report
python exam.py --group untrained --dry      # list positions and playbooks, no model calls
```

Every agent sits every position, so results within a group are rates over the same positions, not independent samples.

**The per-game record** (`learning.py <run> ...`). For each game: who held which side, who won, what each Fascist President did with a one-Liberal hand and said afterwards, and how often Liberals later voted for a President who had admitted the discard. For reflection runs it also tracks, game by game, how many agents' playbooks contain a line about lying about the hand, passing the Liberal on, honesty buying trust, or treating a discarded Liberal as evidence. Playbook lines are matched by keyword and some matches are wrong; `--quotes` prints each matched line so it can be read.
