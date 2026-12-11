"""Local LLM access through Ollama's HTTP API. There is deliberately NO cloud
fallback: if Ollama is unavailable the caller gets a clear, actionable error."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass

import requests

from ..logging_setup import get_logger

log = get_logger("llm")


class LLMUnavailable(Exception):
    pass


@dataclass
class LLMStatus:
    ok: bool
    message: str
    models: list[str]
    model_installed: bool


@dataclass
class LLMResult:
    text: str
    model: str
    seconds: float
    prompt_tokens: int = 0
    output_tokens: int = 0


def is_cloud_model(name: str) -> bool:
    """Ollama can proxy ':cloud' models to a paid remote service. Those would send
    document text off the machine, so ResearchMate refuses them."""
    n = (name or "").lower()
    return n.endswith(":cloud") or n.endswith("-cloud") or ":cloud" in n or "-cloud:" in n


class OllamaLLM:
    def __init__(self, base_url: str, model: str, num_ctx: int = 4096, temperature: float = 0.1, timeout_s: int = 600):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.num_ctx = num_ctx
        self.temperature = temperature
        self.timeout_s = timeout_s

    # ------------------------------------------------------------------ status
    def status(self) -> LLMStatus:
        if is_cloud_model(self.model):
            return LLMStatus(False, f"'{self.model}' is an Ollama cloud model (remote, may require a paid plan). ResearchMate only uses local models.", [], False)
        try:
            r = requests.get(f"{self.base_url}/api/tags", timeout=3)
            r.raise_for_status()
            models = sorted(m.get("name", "") for m in r.json().get("models", []) if not is_cloud_model(m.get("name", "")))
        except requests.RequestException:
            return LLMStatus(False, f"Ollama is not reachable at {self.base_url}. Start the Ollama app (or run `ollama serve`).", [], False)
        installed = self.model in models or f"{self.model}:latest" in models
        if not installed:
            return LLMStatus(False, f"Ollama is running but model '{self.model}' is not downloaded. Run: ollama pull {self.model}", models, False)
        return LLMStatus(True, f"Ollama OK — model '{self.model}' available.", models, True)

    def unload(self) -> None:
        """Ask Ollama to free the model's memory."""
        try:
            requests.post(f"{self.base_url}/api/generate", json={"model": self.model, "keep_alive": 0}, timeout=10)
        except requests.RequestException:
            pass

    # ------------------------------------------------------------------ chat
    def chat(self, system: str, user: str, json_schema: dict | None = None, max_tokens: int = 800, temperature: float | None = None) -> LLMResult:
        if is_cloud_model(self.model):
            raise LLMUnavailable(f"Refusing cloud model '{self.model}': documents must stay on this machine. Choose a local model in Settings.")
        payload: dict = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "stream": False,
            "options": {
                "num_ctx": self.num_ctx,
                "temperature": self.temperature if temperature is None else temperature,
                "num_predict": max_tokens,
            },
            "keep_alive": "10m",
            "think": False,  # reasoning traces are slow on CPU and not needed here
        }
        if json_schema is not None:
            payload["format"] = json_schema
        t0 = time.time()
        try:
            r = requests.post(f"{self.base_url}/api/chat", json=payload, timeout=self.timeout_s)
        except requests.ConnectionError as e:
            raise LLMUnavailable(f"Ollama is not reachable at {self.base_url}. Start Ollama and try again.") from e
        except requests.Timeout as e:
            raise LLMUnavailable(f"The local model did not answer within {self.timeout_s}s. Try a smaller model or fewer sources (Settings).") from e
        if r.status_code == 404:
            raise LLMUnavailable(f"Model '{self.model}' is not installed in Ollama. Run: ollama pull {self.model}")
        if r.status_code >= 400:
            raise LLMUnavailable(f"Ollama returned an error ({r.status_code}): {r.text[:200]}")
        data = r.json()
        text = (data.get("message") or {}).get("content", "")
        dt = time.time() - t0
        res = LLMResult(text=text, model=self.model, seconds=dt, prompt_tokens=int(data.get("prompt_eval_count") or 0), output_tokens=int(data.get("eval_count") or 0))
        log.info("llm call model=%s prompt_tokens=%s output_tokens=%s seconds=%.1f json=%s", self.model, res.prompt_tokens, res.output_tokens, dt, json_schema is not None)
        return res

    def chat_json(self, system: str, user: str, schema: dict, max_tokens: int = 800) -> tuple[dict | list | None, LLMResult]:
        res = self.chat(system, user, json_schema=schema, max_tokens=max_tokens, temperature=0.0)
        return parse_json_loose(res.text), res


def parse_json_loose(text: str):
    """Parse JSON, tolerating code fences or leading prose. Returns None on failure."""
    if not text:
        return None
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        i, j = t.find(open_c), t.rfind(close_c)
        if i != -1 and j > i:
            try:
                return json.loads(t[i : j + 1])
            except json.JSONDecodeError:
                continue
    return None
