"""Команды и главное меню."""
from __future__ import annotations

from typing import Optional

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from src.services.session import SessionManager, State

router = Router(name="commands")


def idle_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔍 Найти собеседницу", callback_data="act:search")],
        [InlineKeyboardButton(text="ℹ️ Как это работает", callback_data="act:help")],
    ])


def chatting_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Завершить чат", callback_data="act:stop")],
    ])


def searching_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🛑 Отменить поиск", callback_data="act:cancel_search")],
    ])


async def show_idle_menu(message: Message, user_id: Optional[int] = None) -> None:
    text = (
        "<b>💬 Анонимный чат</b>\n\n"
        "Нажми <b>🔍 Найти собеседницу</b> — система найдёт случайную "
        "девушку, готовую поболтать.\n\n"
        "<i>Каждый раз — новый человек. Никто не знает кто ты.</i>"
    )
    await message.answer(text, reply_markup=idle_kb())


@router.message(Command("menu"))
async def cmd_menu(message: Message, sm: SessionManager) -> None:
    s = sm.get(message.from_user.id)
    if s.state == State.CHATTING:
        await message.answer(
            f"💬 <i>Сейчас ты в чате.</i>",
            reply_markup=chatting_kb(),
        )
    elif s.state == State.SEARCHING:
        await message.answer(
            "🔍 <i>Поиск идёт…</i>",
            reply_markup=searching_kb(),
        )
    else:
        await show_idle_menu(message)


@router.message(Command("stop", "end"))
async def cmd_stop(message: Message, sm: SessionManager) -> None:
    s = sm.get(message.from_user.id)
    if s.state != State.IDLE:
        sm.end_chat(message.from_user.id)
        await message.answer("💔 Чат завершён.", reply_markup=idle_kb())
    else:
        await show_idle_menu(message)


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(
        "<b>ℹ️ Как пользоваться</b>\n\n"
        "🔍 <b>Найти собеседницу</b> — бот случайно подберёт девушку.\n"
        "💬 <b>Общайся</b> — просто пиши сообщения.\n"
        "❌ <b>Завершить</b> — закончить разговор.\n"
        "🔄 <b>Новый поиск</b> — найти другую.\n\n"
        "<i>Все собеседницы — разные. Имя, возраст, характер, манера "
        "общения. Иногда тебе попадётся стесняшка, иногда дерзкая, "
        "иногда болтушка. Никогда не знаешь кто будет.</i>\n\n"
        "Команды: /menu /stop /help",
    )
