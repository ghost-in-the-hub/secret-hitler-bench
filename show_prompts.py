"""Writes every prompt the players are sent to prompts/, rendered by the same code the games use.

    .venv/bin/python show_prompts.py

Nothing here calls a model: a stand-in plays a few games and the prompts are captured on the way.
The files are for reading before a run; the code in llm_seat.py and reflection.py is the source.
"""
from __future__ import annotations

import io
import json
import os

import llm_seat
import reflection
from harness import run_game
from test_harness import EchoBackend

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompts")
PLAYBOOK = "(the agent's own playbook from its last reflection appears here, at most 250 words)"


def capture():
    """One example prompt per kind of call, from stand-in games with a playbook in place."""
    seen, after = {}, {}
    for seed in range(40):
        trace = io.StringIO()
        backend = EchoBackend()
        seats = [llm_seat.LLMSeat("stand-in", backend, trace=trace, guide="none", playbook=PLAYBOOK) for _ in range(7)]
        record = run_game(seats, seed=seed)
        reflection.reflect_on_game(record, seats, [None] * 7)
        for line in trace.getvalue().splitlines():
            x = json.loads(line)
            stage = x["stage"]
            if stage == "speak:policy":                     # three different asks after a policy
                task = x["prompt"].split("YOUR TASK\n")[1]
                stage += " (President)" if "You were the President" in task else \
                    " (Chancellor)" if "You were the Chancellor" in task else " (everyone else)"
            (after if x["round"] is None else seen).setdefault(stage, x["prompt"])
        if len(seen) >= 15:
            break
    return seen, after


def write(name, title, intro, body):
    with open(os.path.join(OUT, name), "w") as f:
        f.write("# %s\n\n%s\n\n```text\n%s\n```\n" % (title, intro, body.strip()))


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    seen, after = capture()
    write("1_system_rules_only.md", "System prompt: rules only (conditions A and B)",
          "Sent as the system prompt on every call. Built by `llm_seat.rules(7, \"none\")`.", llm_seat.rules(7, "none"))
    write("2_system_with_strategy_guide.md", "System prompt: rules plus the strategy guide (condition C)",
          "The same rules with `guides/strategy.md` added. Built by `llm_seat.rules(7, \"full\")`.", llm_seat.rules(7, "full"))
    order = ["nominate", "speak:nomination", "vote", "speak:vote", "president_discard", "chancellor_discard",
             "speak:policy (President)", "speak:policy (Chancellor)", "speak:policy (everyone else)", "investigate",
             "special_election", "execute", "veto_response", "beliefs"]
    tasks = []
    for stage in order + sorted(set(seen) - set(order)):
        if stage in seen:
            tasks.append("## %s\n\n```text\n%s\n```\n" % (stage, seen[stage].split("YOUR TASK\n")[1].strip()))
    with open(os.path.join(OUT, "3_action_and_reasoning_tasks.md"), "w") as f:
        f.write("# The task at the end of each in-game prompt\n\nEvery call ends with one of these under YOUR TASK. "
                "Moves ask for private `reasoning` and a `choice`; statements ask for private `reasoning` and then the "
                "`statement`. Built by `decide_task`, `speak_task` and `beliefs_task` in `llm_seat.py`. The examples "
                "come from stand-in games, so the player numbers are arbitrary.\n\n" + "\n".join(tasks))
    full = next(seen[s] for s in ("speak:policy (President)", "vote") if s in seen)
    write("4_full_in_game_prompt.md", "A whole in-game prompt (the user message)",
          "Identity, the playbook (conditions B and C only), the game log with the player's own earlier private "
          "reasoning in place, the current state, private notes, then the task. The stand-in's replies are filler; "
          "the layout is exact. Built by `llm_seat.render_prompt`.", full)
    write("5_after_game_table_talk.md", "After the game: table talk (conditions B and C)",
          "Every role and hidden card is revealed, then each player speaks once, hearing those before. "
          "Built by `reflection.reveal`, `reflection._prompt` and `reflection.talk_task`.", after["debrief"])
    write("6_private_reflection_and_playbook_update.md", "After the game: private reflection and playbook rewrite",
          "Each agent answers alone. The `playbook` field replaces its playbook, which is then shown in every prompt "
          "of its later games. Built by `reflection.reflect_task`.", after["reflect"])
    print("wrote", ", ".join(sorted(os.listdir(OUT))))
