"""Backend for OpenAI models through the Responses API. Needs OPENAI_API_KEY in the environment.

Same contract as claude_backend.ClaudeBackend: complete(system, user, max_tokens) returns
(text, prompt_tokens, output_tokens), and a refusal raises harness.SeatRefusal. The prompt is sent in
blocks with explicit cache breakpoints (see blocks); a cache key per seat keeps the accounting apart.
"""
from __future__ import annotations

from typing import Any, Optional, Tuple

from harness import SeatRefusal

# dollars per million tokens: input, cached input, cache write, output (developers.openai.com pricing, Dec 2026)
PRICES = {
    "gpt-5.6-luna": (0.20, 0.02, 0.25, 1.20),
    "gpt-5.6-terra": (2.00, 0.20, 2.50, 12.00),
    "gpt-5.6-sol": (5.00, 0.50, 6.25, 30.00),
}
THINKING_ROOM = 2000        # reasoning tokens count against the output cap
SPLIT = "\nCURRENT STATE\n"   # the game log ends here; state, notes and task follow
CHUNK = 8                   # log lines per cached block


class OpenAIBackend:
    supports_cache_key = True

    def __init__(self, model: str = "gpt-5.6-luna", effort: str = "low", client: Any = None):
        if client is None:
            from openai import OpenAI
            client = OpenAI()
        if model not in PRICES:
            raise ValueError("no price listed for %r, so its spend could not be capped; add it to PRICES" % model)
        self.client = client
        self.model = model
        self.effort = effort
        self.tokens = {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0}
        self.refusals = 0

    def complete(self, system: str, user: str, max_tokens: int, cache_key: Any = None) -> Tuple[str, int, int]:
        extra = {"prompt_cache_key": "seat-%s" % abs(hash(cache_key))} if cache_key is not None else {}
        resp = self.client.responses.create(
            model=self.model,
            input=[{"role": "developer", "content": [self.block(system, True)]},
                   {"role": "user", "content": self.blocks(user)}],
            max_output_tokens=max_tokens + THINKING_ROOM,
            reasoning={"effort": self.effort},
            prompt_cache_options={"mode": "explicit"},
            store=False,
            **extra)
        u = resp.usage
        details = getattr(u, "input_tokens_details", None)
        read = getattr(details, "cached_tokens", 0) or 0
        write = getattr(details, "cache_write_tokens", 0) or 0
        self.tokens["cache_read"] += read
        self.tokens["cache_write"] += write
        self.tokens["input"] += u.input_tokens - read - write         # input_tokens counts cached ones too
        self.tokens["output"] += u.output_tokens
        refusal = [c.refusal for item in resp.output if item.type == "message"
                   for c in item.content if c.type == "refusal"]
        if refusal:
            self.refusals += 1
            exc = SeatRefusal(refusal[0] or "refused")
            exc.usage = (u.input_tokens, u.output_tokens)
            raise exc
        return resp.output_text or "", u.input_tokens, u.output_tokens

    @staticmethod
    def block(text: str, mark: bool = False) -> dict:
        b = {"type": "input_text", "text": text}
        if mark:
            b["prompt_cache_breakpoint"] = {"mode": "explicit"}
        return b

    @classmethod
    def blocks(cls, user: str) -> list:
        """Split the prompt so that a later call can find this one's cache. On GPT-5.6 a cache entry is
        only read at a breakpoint the new request carries itself, so the game log (which only grows)
        is cut every CHUNK lines, counted from its start: those cuts stay put from call to call. Each
        full chunk ends in a breakpoint; the unfinished chunk and the state and task that follow are
        sent as plain input, with no cache write."""
        head, sep, tail = user.partition(SPLIT)
        if not sep:
            return [cls.block(user)]
        lines = head.split("\n")
        full = len(lines) // CHUNK * CHUNK
        content = [cls.block("\n".join(lines[i:i + CHUNK]) + "\n", True) for i in range(0, full, CHUNK)]
        content.append(cls.block("\n".join(lines[full:]) + sep + tail))
        return content

    def cost(self) -> float:
        p_in, p_read, p_write, p_out = PRICES[self.model]
        t = self.tokens
        return (t["input"] * p_in + t["cache_read"] * p_read + t["cache_write"] * p_write + t["output"] * p_out) / 1e6
