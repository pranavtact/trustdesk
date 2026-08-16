from __future__ import annotations

import hashlib
import math
import os
from dataclasses import dataclass
from typing import Iterable


def _tokenize(text: str) -> list[str]:
    return [token for token in __import__("re").findall(r"[a-z0-9_]+", text.lower()) if len(token) > 2]


@dataclass
class MockEmbeddingProvider:
    dimension: int = 16

    def embed_text(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        for token in _tokenize(text):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = digest[0] % self.dimension
            vector[index] += 1.0 + (digest[1] / 255.0)

        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [round(value / norm, 6) for value in vector]

    def embed_many(self, texts: Iterable[str]) -> list[list[float]]:
        return [self.embed_text(text) for text in texts]


class OpenAICompatibleEmbeddingProvider:
    """Small OpenAI-compatible embedding wrapper used when mock mode is disabled."""

    def __init__(self, api_key: str | None = None, base_url: str | None = None, model: str | None = None):
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY") or os.environ.get("GPT_PROVIDER_KEY")
        self.base_url = (base_url or os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        self.model = model or os.environ.get("GPT_MODEL_NAME") or "text-embedding-3-small"

    def _post_json(self, payload: dict) -> dict:
        import json
        from urllib.request import Request, urlopen

        if not self.api_key:
            raise RuntimeError("OPENAI_API_KEY or GPT_PROVIDER_KEY is required for live embeddings")

        request = Request(
            f"{self.base_url}/embeddings",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        with urlopen(request, timeout=60) as response:
            return json.loads(response.read().decode("utf-8"))

    def embed_text(self, text: str) -> list[float]:
        response = self._post_json({"model": self.model, "input": text})
        return response["data"][0]["embedding"]

    def embed_many(self, texts: Iterable[str]) -> list[list[float]]:
        response = self._post_json({"model": self.model, "input": list(texts)})
        return [item["embedding"] for item in response["data"]]


def get_embedding_provider():
    mode = os.environ.get("EMBEDDINGS_MODE", "mock").strip().lower()
    if mode == "openai":
        return OpenAICompatibleEmbeddingProvider()
    return MockEmbeddingProvider()
