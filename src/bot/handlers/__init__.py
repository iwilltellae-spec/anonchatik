"""Регистрация роутеров."""
from __future__ import annotations

from aiogram import Router

from . import age_gate, chat, commands


def get_root_router() -> Router:
    root = Router(name="root")
    root.include_router(age_gate.router)
    root.include_router(commands.router)
    root.include_router(chat.router)
    return root
