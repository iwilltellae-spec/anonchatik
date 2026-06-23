"""OpenRouter клиент с fallback цепочкой."""
from __future__ import annotations

import asyncio
from typing import Optional

import aiohttp

from src.utils.logger import get_logger

logger = get_logger(__name__)

API_URL = "https://openrouter.ai/api/v1/chat/completions"
_RETRYABLE_STATUSES = {408, 425, 429, 500, 502, 503, 504}
_FALLBACK_DELAY_SEC = 1.5


class OpenRouterError(Exception):
    pass


class OpenRouterClient:
    def __init__(self, api_key: str, models: list[str]) -> None:
        if not models:
            raise ValueError("Нужна хотя бы одна модель")
        self._api_key = api_key
        self._models = models
        self._session: Optional[aiohttp.ClientSession] = None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=90),
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": "https://t.me/anon_chat_bot",
                    "X-Title": "Anon Chat Bot",
                },
            )
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    async def chat(self, messages: list[dict], *, temperature: float = 1.0,
                   max_tokens: int = 500) -> str:
        last_error: Exception | None = None
        for idx, model in enumerate(self._models):
            if idx > 0:
                await asyncio.sleep(_FALLBACK_DELAY_SEC)
            try:
                reply = await self._chat_one(model, messages,
                                             temperature=temperature, max_tokens=max_tokens)
                if idx > 0:
                    logger.info("✅ Fallback на #%d: %s", idx, model)
                return reply
            except OpenRouterError as e:
                last_error = e
                if not getattr(e, "retryable", False):
                    raise
                logger.warning("Модель %s упала (%s) — пробую следующую", model, e)
        raise OpenRouterError(f"Все модели недоступны. {last_error}")

    async def _chat_one(self, model, messages, *, temperature, max_tokens):
        session = await self._get_session()
        payload = {
            "model": model, "messages": messages,
            "temperature": temperature, "max_tokens": max_tokens,
            "top_p": 0.95, "frequency_penalty": 0.3, "presence_penalty": 0.3,
        }
        logger.info("OpenRouter: model=%s, messages=%d", model, len(messages))
        async with session.post(API_URL, json=payload) as resp:
            try:
                data = await resp.json()
            except Exception:
                data = {"error": {"message": await resp.text()}}
            if resp.status != 200:
                err = (data.get("error") or {}).get("message") or str(data)[:300]
                logger.error("OpenRouter %s on %s: %s", resp.status, model, err)
                exc = OpenRouterError(self._humanize(resp.status, err))
                exc.retryable = (resp.status in _RETRYABLE_STATUSES
                                 or resp.status == 404
                                 or "rate" in err.lower()
                                 or "no endpoints" in err.lower())
                raise exc
            try:
                content = data["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError) as e:
                exc = OpenRouterError(f"Неожиданный ответ: {e}")
                exc.retryable = True
                raise exc
            if not content or not content.strip():
                exc = OpenRouterError("Пустой ответ")
                exc.retryable = True
                raise exc
            return content.strip()

    @staticmethod
    def _humanize(status: int, msg: str) -> str:
        m = msg.lower()
        if status == 401: return "Неверный OpenRouter ключ"
        if status == 402: return "На OpenRouter кончились кредиты"
        if status == 429: return "Лимит модели исчерпан"
        if "moderat" in m: return "Модерация не пропустила"
        return f"OpenRouter ({status}): {msg[:200]}"
