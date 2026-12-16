"""Backend for Claude models through the Anthropic API. Needs ANTHROPIC_API_KEY or `ant auth login`.

The prompt is sent as two blocks: the rules, identity and game log (which only grow, so they are
cached), then the current state and task. A refusal is raised as SeatRefusal and never retried on
another model, because a benchmark must not swap the player silently.
"""
from __future__ import annotations

import re

import anthropic

from harness import SeatRefusal

PRICES = {  # dollars per million tokens: input, cache read, output (cache writes cost 1.25x input)
    "claude-haiku-5-5": (0.10, 0.01, 0.50), "claude-sonnet-5-5": (2.0, 0.10, 10.0),
    "claude-opus-5-5": (4.0, 0.20, 20.0), "claude-fable-5-2": (8.0, 0.20, 40.0),
}
SPLIT = "\nCURRENT STATE\n"
THINKING_ROOM = 2000          # max_tokens also has to cover the model's thinking


class ClaudeBackend:
    def __init__(self, model: str = "claude-haiku-5-5", effort: str = "low", client=None):
        if model not in PRICES:
            raise ValueError("no price listed for %r, so its spend could not be capped; add it to PRICES" % model)
        self.model, self.effort = model, effort
        self.client = client or anthropic.Anthropic()
        self.tokens = {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0}
        self.refusals = 0
        self.last_thinking = ""       # the API's summary of the thinking behind the latest reply, if any

    def complete(self, system: str, user: str, max_tokens: int):
        content = self.blocks(user)
        r = self.client.messages.create(
            model=self.model, max_tokens=max_tokens + THINKING_ROOM, system=system,
            output_config={"effort": self.effort},
            thinking={"type": "adaptive", "display": "summarized"},
            messages=[{"role": "user", "content": content}])
        self.last_thinking = "\n".join(getattr(b, "thinking", "") or "" for b in r.content
                                       if b.type == "thinking").strip()
        u = r.usage
        write = getattr(u, "cache_creation_input_tokens", 0) or 0
        read = getattr(u, "cache_read_input_tokens", 0) or 0
        self.tokens["input"] += u.input_tokens
        self.tokens["cache_write"] += write
        self.tokens["cache_read"] += read
        self.tokens["output"] += u.output_tokens
        if r.stop_reason == "refusal":
            self.refusals += 1
            exc = SeatRefusal("model refused")
            exc.usage = (u.input_tokens + write + read, u.output_tokens)
            raise exc
        text = "".join(b.text for b in r.content if b.type == "text")
        return text, u.input_tokens + write + read, u.output_tokens

    @staticmethod
    def blocks(user: str):
        """Split the prompt into one block per round of the log, so that block boundaries stay put as
        the log grows. A cache entry is only found again at a block boundary: the end of the last
        finished round is marked for the next calls to read, and the end of the log for calls that
        follow with nothing new in between."""
        head, sep, tail = user.partition(SPLIT)
        if not sep:
            return [{"type": "text", "text": user}]
        parts = [p for p in re.split(r"(?=\nRound \d+: President )", head) if p]
        content = [{"type": "text", "text": p} for p in parts]
        for block in content[-2:]:
            block["cache_control"] = {"type": "ephemeral"}
        content.append({"type": "text", "text": sep + tail})
        return content

    def cost(self) -> float:
        """Dollars spent so far."""
        p_in, p_read, p_out = PRICES[self.model]
        t = self.tokens
        return ((t["input"] + 1.25 * t["cache_write"]) * p_in + t["cache_read"] * p_read + t["output"] * p_out) / 1e6
