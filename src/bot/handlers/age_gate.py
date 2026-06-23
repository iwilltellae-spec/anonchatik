"""Возрастной гейт + первое приветствие."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from src.bot.handlers.commands import show_idle_menu
from src.utils.logger import get_logger

logger = get_logger(__name__)
router = Router(name="age_gate")

_CONSENTED: set[int] = set()


def has_consent(uid: int) -> bool:
    return uid in _CONSENTED


@router.message(Command("start"))
async def cmd_start(message: Message) -> None:
    if message.from_user.id in _CONSENTED:
        await show_idle_menu(message)
        return
    await message.answer(
        "<b>🔞 Анонимный чат 18+</b>\n\n"
        "Этот бот — анонимный чат с виртуальными собеседницами. "
        "Внутри может быть откровенный контент.\n\n"
        "Подтверди, что тебе исполнилось <b>18 лет</b>.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Мне 18+", callback_data="age:yes"),
            InlineKeyboardButton(text="❌ Нет", callback_data="age:no"),
        ]]),
    )


@router.callback_query(F.data == "age:yes")
async def consent_yes(cb: CallbackQuery) -> None:
    _CONSENTED.add(cb.from_user.id)
    logger.info("Consent: %s", cb.from_user.id)
    await cb.message.edit_text(
        "✅ Готово.\n\nДобро пожаловать в анонимный чат."
    )
    await show_idle_menu(cb.message, user_id=cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data == "age:no")
async def consent_no(cb: CallbackQuery) -> None:
    await cb.message.edit_text("Окей. Возвращайся когда исполнится 18.")
    await cb.answer()
