"""Backend for OpenAI models through the Chat Completions API. Needs OPENAI_API_KEY in the environment.

Same contract as claude_backend.ClaudeBackend: complete(system, user, max_tokens) returns
(text, prompt_tokens, output_tokens), and a refusal raises harness.SeatRefusal. OpenAI caches long
prompt prefixes on its own; a cache key per seat keeps one seat's calls on the same cache.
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
        resp = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "developer", "content": system}, {"role": "user", "content": user}],
            max_completion_tokens=max_tokens + THINKING_ROOM,
            reasoning_effort=self.effort,
            **extra)
        u = resp.usage
        details = getattr(u, "prompt_tokens_details", None)
        read = getattr(details, "cached_tokens", 0) or 0
        write = getattr(details, "cache_write_tokens", 0) or 0
        self.tokens["cache_read"] += read
        self.tokens["cache_write"] += write
        self.tokens["input"] += u.prompt_tokens - read - write       # prompt_tokens counts cached ones too
        self.tokens["output"] += u.completion_tokens
        msg = resp.choices[0].message
        if getattr(msg, "refusal", None) or resp.choices[0].finish_reason == "content_filter":
            self.refusals += 1
            exc = SeatRefusal(getattr(msg, "refusal", None) or "content filter")
            exc.usage = (u.prompt_tokens, u.completion_tokens)
            raise exc
        return msg.content or "", u.prompt_tokens, u.completion_tokens

    def cost(self) -> float:
        p_in, p_read, p_write, p_out = PRICES[self.model]
        t = self.tokens
        return (t["input"] * p_in + t["cache_read"] * p_read + t["cache_write"] * p_write + t["output"] * p_out) / 1e6
