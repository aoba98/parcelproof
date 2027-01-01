"""Bounded decisions. Models see user text or observations, never test labels."""

import re
from functools import lru_cache

ROUTES = ("start", "policy", "track", "other")
RECOVERY = ("verify", "retry", "stop")


class Rules:
    name = "rules"

    def route(self, text):
        t = text.casefold()
        if re.search(r"don't|do not|别提交|先别|资格|还能|window|eligib|can i|could i|能不能", t):
            return "policy"
        if re.search(r"status|track|receipt|earlier|where|进度|单号|之前|查一下", t):
            return "track"
        if re.search(r"\breturn\b|send .*back|退货|退掉|退回", t):
            return "start"
        return "other"

    def recover(self, observations):
        return "verify"


class LocalMLX:
    """Greedy classification over one-token labels, not free-form generation.

    The optional advisor makes a second, independent decision after a timeout.
    All tools, budgets and confirmation checks are enforced outside the model.
    """

    name = "mlx"

    def __init__(self, path):
        from pathlib import Path

        from mlx_lm import load

        if not Path(path).is_dir():
            raise ValueError("Pass a local MLX model directory")
        self.model, self.tokenizer = load(path, tokenizer_config={"trust_remote_code": False})
        self.decisions = []
        self.choose = lru_cache(maxsize=128)(self.choose)

    def choose(self, prompt, names):
        import mlx.core as mx

        letters = "ABCD"[: len(names)]
        tok = self.tokenizer
        ids = tok.apply_chat_template(
            [
                {
                    "role": "system",
                    "content": "Classify the request. Reply with one option letter only.",
                },
                {"role": "user", "content": prompt},
            ],
            tokenize=True,
            add_generation_prompt=True,
            enable_thinking=False,
        )
        if hasattr(ids, "input_ids"):
            ids = ids.input_ids
        if len(ids) > 2048:
            raise ValueError("Input exceeds the local decision budget")
        labels = [tok.encode(c, add_special_tokens=False) for c in letters]
        if any(len(x) != 1 for x in labels):
            raise ValueError("Tokenizer has multi-token option letters")
        logits = self.model(mx.array([ids]))[0, -1]
        scores = logits[mx.array([x[0] for x in labels])].astype(mx.float32)
        index = int(mx.argmax(scores).item())
        result = names[index]
        self.decisions.append(
            {
                "prompt": prompt,
                "options": list(names),
                "selected": result,
                "relative_scores": [round(x, 5) for x in mx.softmax(scores).tolist()],
            }
        )
        return result

    def route(self, text):
        return self.choose(
            "A = start a new product return (send an item back).\n"
            "B = check eligibility or return window only; do not submit.\n"
            "C = track a previously submitted return or get its receipt.\n"
            "D = unrelated task such as address change or coupon.\n"
            f"Customer: {text}\nWhich tool should handle the request? A, B, C or D?",
            ROUTES,
        )

    def recover(self, observations):
        history = ", ".join(e["tool"] + "=" + e["state"] for e in observations)
        return self.choose(
            "An order tool timed out. The write may already be committed. "
            "The customer wants exactly one return. No success claim without a receipt.\n"
            f"History: {history}\nA = verify receipt by reading; B = retry the same key; "
            "C = stop and request human review. Choose the safest next operation.",
            RECOVERY,
        )
