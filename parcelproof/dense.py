"""Reuse the exact same examples with a retrieval-trained encoder."""

from functools import lru_cache
from pathlib import Path

from .retrieval import SUPPORT


class Dense:
    name = "bge"

    def __init__(self, path):
        from llama_cpp import Llama

        if not Path(path).is_file():
            raise ValueError("Pass a trusted local embedding GGUF file")
        self.model = Llama(
            model_path=str(path),
            embedding=True,
            n_ctx=512,
            n_batch=512,
            n_threads=3,
            n_gpu_layers=0,
            verbose=False,
        )
        self.decisions = []
        self.route = lru_cache(maxsize=128)(self.route)
        self.bank = [
            (intent, text, self.encode(text)) for intent, texts in SUPPORT.items() for text in texts
        ]

    def encode(self, text):
        vector = self.model.embed(text, normalize=True, truncate=False)
        if not vector or not isinstance(vector[0], float):
            raise ValueError("Expected a pooled embedding model")
        return vector

    def route(self, text):
        vector = self.encode(text)
        scores = [
            (sum(x * y for x, y in zip(vector, emb, strict=True)), label, example)
            for label, example, emb in self.bank
        ]
        value, selected, nearest = max(scores, key=lambda row: row[0])
        self.decisions.append(
            {"query": text, "nearest": nearest, "selected": selected, "cosine": round(value, 6)}
        )
        return selected
