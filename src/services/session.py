"""
Менеджер сессий анонимного чата.

Каждый пользователь имеет состояние:
- IDLE: ничего не делает (видит главное меню)
- SEARCHING: в поиске партнёра
- CHATTING: разговаривает с персонажкой

При переходе в SEARCHING запускается фоновая задача:
1. Случайная задержка 3-30 сек ("ищем партнёра")
2. Выбор случайной персонажки из каталога
3. Сообщение "✅ Собеседник найден"
4. Возможно — фоновая задача "она пишет первой" с задержкой
"""
from __future__ import annotations

import asyncio
import random
import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Deque, Optional

from src.personas.catalog import Persona, pick_random_persona
from src.utils.logger import get_logger

logger = get_logger(__name__)


class State(str, Enum):
    IDLE = "idle"
    SEARCHING = "searching"
    CHATTING = "chatting"


@dataclass
class Session:
    user_id: int
    state: State = State.IDLE
    persona: Optional[Persona] = None
    history: Deque[dict] = field(default_factory=lambda: deque(maxlen=30))
    started_at: float = 0.0
    last_user_msg_at: float = 0.0
    last_bot_msg_at: float = 0.0
    busy_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    message_queue: list[str] = field(default_factory=list)
    # Задачи в фоне (поиск, "пишет первой") — чтобы можно было отменить.
    bg_tasks: list[asyncio.Task] = field(default_factory=list)
    # Защита от спама команд (поиск/стоп).
    last_action_at: float = 0.0


class SessionManager:
    def __init__(self, history_size: int = 30) -> None:
        self._history_size = history_size
        self._sessions: dict[int, Session] = {}

    def get(self, user_id: int) -> Session:
        if user_id not in self._sessions:
            s = Session(user_id=user_id)
            s.history = deque(maxlen=self._history_size)
            self._sessions[user_id] = s
        return self._sessions[user_id]

    def start_search(self, user_id: int) -> Session:
        s = self.get(user_id)
        self._cancel_bg(s)
        s.state = State.SEARCHING
        s.persona = None
        s.history.clear()
        s.message_queue.clear()
        return s

    def assign_match(self, user_id: int, persona: Persona) -> Session:
        s = self.get(user_id)
        s.persona = persona
        s.state = State.CHATTING
        s.started_at = time.time()
        s.last_user_msg_at = time.time()
        s.last_bot_msg_at = 0.0
        return s

    def end_chat(self, user_id: int) -> None:
        s = self.get(user_id)
        self._cancel_bg(s)
        s.state = State.IDLE
        s.persona = None
        s.history.clear()
        s.message_queue.clear()

    def _cancel_bg(self, s: Session) -> None:
        for t in s.bg_tasks:
            if not t.done():
                t.cancel()
        s.bg_tasks.clear()

    def add_bg_task(self, user_id: int, task: asyncio.Task) -> None:
        s = self.get(user_id)
        # Очистим завершённые.
        s.bg_tasks = [t for t in s.bg_tasks if not t.done()]
        s.bg_tasks.append(task)

    # ---- история ----
    def add_user_msg(self, user_id: int, text: str) -> None:
        s = self.get(user_id)
        s.history.append({"role": "user", "content": text})
        s.last_user_msg_at = time.time()

    def add_assistant_msg(self, user_id: int, text: str) -> None:
        s = self.get(user_id)
        s.history.append({"role": "assistant", "content": text})
        s.last_bot_msg_at = time.time()


def pick_persona() -> Persona:
    return pick_random_persona()


def search_delay() -> float:
    """Сколько 'искать' партнёра. Реалистичная случайная задержка."""
    return random.uniform(3.0, 18.0)
