"""Backend for a local model run with MLX on Apple Silicon. Needs the project's .venv.

Each seat's prompt starts the same way from one call to the next (rules, identity, a game log that
only grows), so the backend keeps one key-value cache per seat and only processes the part of the
prompt that is new.
"""
from __future__ import annotations

import mlx.core as mx
from mlx_lm import load, stream_generate
from mlx_lm.models.cache import can_trim_prompt_cache, make_prompt_cache, trim_prompt_cache
from mlx_lm.sample_utils import make_sampler


class MLXBackend:
    supports_cache_key = True

    def __init__(self, path: str, temperature: float = 0.7, top_p: float = 0.8, seed: int = 0,
                 use_cache: bool = True):
        self.model, self.tokenizer = load(path)
        self.sampler = make_sampler(temp=temperature, top_p=top_p)
        self.use_cache = use_cache
        self.caches = {}                 # cache_key -> (token ids held in the cache, cache)
        self.reused_tokens = 0           # prompt tokens that did not have to be processed again
        mx.random.seed(seed)

    def complete(self, system: str, user: str, max_tokens: int, cache_key=None):
        text = self.tokenizer.apply_chat_template(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            add_generation_prompt=True, tokenize=False, enable_thinking=False)   # Qwen3: no thinking block
        tokens = self.tokenizer.encode(text, add_special_tokens=False)
        cache, keep = None, 0
        if self.use_cache and cache_key is not None:
            held, cache = self.caches.get(cache_key, ([], None))
            if cache is None or not can_trim_prompt_cache(cache):
                held, cache = [], make_prompt_cache(self.model)
            limit = min(len(held), len(tokens) - 1)          # always leave one token to feed
            while keep < limit and held[keep] == tokens[keep]:
                keep += 1
            trim_prompt_cache(cache, cache[0].offset - keep)
        out, last = "", None
        for last in stream_generate(self.model, self.tokenizer, tokens[keep:], max_tokens=max_tokens,
                                    sampler=self.sampler, prompt_cache=cache):
            out += last.text
        if cache is not None:
            trim_prompt_cache(cache, cache[0].offset - len(tokens))      # drop the generated reply
            self.caches[cache_key] = (tokens, cache)
            self.reused_tokens += keep
        return out, len(tokens), last.generation_tokens
