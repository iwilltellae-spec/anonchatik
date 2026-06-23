"""DI middleware."""
from __future__ import annotations

from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from src.services.openrouter import OpenRouterClient
from src.services.session import SessionManager


class DependenciesMiddleware(BaseMiddleware):
    def __init__(self, llm: OpenRouterClient, sm: SessionManager) -> None:
        self._llm = llm
        self._sm = sm

    async def __call__(self, handler, event: TelegramObject, data):
        data["llm"] = self._llm
        data["sm"] = self._sm
        return await handler(event, data)
