"""Alternative router: nearest support utterance in the same frozen model."""

from functools import lru_cache

from .planner import LocalMLX

SUPPORT = {
    "start": [
        "I need to send back the shirt.",
        "Open a return for this purchase.",
        "请提交一张退货申请",
    ],
    "policy": [
        "Is this product still returnable?",
        "Am I eligible for a return?",
        "想问是否在退货期内",
    ],
    "track": [
        "Please look up our old return receipt.",
        "Please check the status of the previous return.",
        "查查我原有退货申请的进度",
    ],
    "other": [
        "I need a promo code.",
        "I want to edit the address on the parcel.",
        "请给我一张打折券",
    ],
}


class Retrieval(LocalMLX):
    """Uses the decoder as a feature extractor. Not a trained sentence encoder."""

    name = "retrieval"

    def __init__(self, path):
        import mlx.core as mx

        super().__init__(path)
        self.route = lru_cache(maxsize=128)(self.route)
        self.examples = [(label, text) for label, texts in SUPPORT.items() for text in texts]
        self.bank = mx.stack([self.encode(text) for _, text in self.examples])
        mx.eval(self.bank)

    def encode(self, text):
        import mlx.core as mx

        ids = self.tokenizer.encode(text, add_special_tokens=False)
        if not 1 <= len(ids) <= 512:
            raise ValueError("Expected between 1 and 512 input tokens")
        hidden = self.model.model(mx.array([ids]))[0].astype(mx.float32)
        pooled = hidden.mean(0)
        return pooled / mx.maximum(mx.linalg.norm(pooled), 1e-8)

    def route(self, text):
        import mlx.core as mx

        similarities = self.bank @ self.encode(text)
        top = int(mx.argmax(similarities).item())
        selected, nearest = self.examples[top]
        self.decisions.append(
            {
                "query": text,
                "nearest": nearest,
                "selected": selected,
                "cosine": round(similarities[top].item(), 6),
            }
        )
        return selected
