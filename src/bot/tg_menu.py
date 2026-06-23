"""Меню команд Telegram."""
from __future__ import annotations

from aiogram import Bot
from aiogram.types import BotCommand, MenuButtonCommands


COMMANDS = [
    BotCommand(command="menu", description="🏠 Главное меню"),
    BotCommand(command="stop", description="❌ Завершить чат"),
    BotCommand(command="help", description="ℹ️ Помощь"),
]


async def setup_menu(bot: Bot) -> None:
    await bot.set_my_commands(COMMANDS)
    await bot.set_chat_menu_button(menu_button=MenuButtonCommands())
