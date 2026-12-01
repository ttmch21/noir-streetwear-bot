"""
Базовые обработчики: /start, /help, «О бренде» и временные заглушки меню.
"""

import logging

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from config import Config
from database import Database
from keyboards import get_main_menu_keyboard, get_welcome_inline_keyboard
from utils import escape_html

logger = logging.getLogger(__name__)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Приветствие покупателя в стиле NOIR, сохранение профиля в БД и показ меню."""
    if not update.message:
        return

    config: Config = context.bot_data["config"]
    db: Database = context.bot_data["db"]
    user = update.effective_user
    name = escape_html(user.first_name) if user and user.first_name else "гость"

    if user:
        full_name = f"{user.first_name or ''} {user.last_name or ''}".strip() or "Гость"
        await db.register_or_touch_user(
            telegram_id=user.id,
            username=user.username,
            full_name=full_name,
        )

    text = (
        f"◼️ <b>{config.store_name}</b> · <i>{config.store_subtitle}</i>\n\n"
        f"Добро пожаловать, <b>{name}</b>.\n\n"
        "<blockquote>"
        "Минималистичная уличная одежда с характером.\n"
        "• Лимитированные дропы и плотный хлопок\n"
        "• Актуальные остатки по цветам и размерам\n"
        "• Оформление заказа в пару кликов"
        "</blockquote>\n"
        "👇 <i>Используйте меню ниже для навигации:</i>"
    )

    await update.message.reply_text(
        text=text,
        parse_mode=ParseMode.HTML,
        reply_markup=get_main_menu_keyboard(),
    )
    await update.message.reply_text(
        "Готовы посмотреть новую коллекцию?",
        reply_markup=get_welcome_inline_keyboard(),
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Краткая справка по разделам магазина."""
    if not update.message:
        return

    config: Config = context.bot_data["config"]
    text = (
        f"◼️ <b>Навигация · {config.store_name}</b>\n\n"
        "<blockquote>"
        "<b>🖤 Каталог</b> — категории, фото и выбор размера/цвета\n"
        "<b>🛒 Корзина</b> — выбранные позиции и расчёт суммы в ₪\n"
        "<b>📦 Мои заказы</b> — история покупок и статусы\n"
        "<b>ℹ️ О бренде</b> — концепция магазина и условия"
        "</blockquote>\n"
        "Если кнопки скрылись, нажмите /start."
    )

    await update.message.reply_text(
        text=text,
        parse_mode=ParseMode.HTML,
        reply_markup=get_main_menu_keyboard(),
    )


async def about_brand(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Раздел «О бренде»."""
    if not update.message:
        return

    config: Config = context.bot_data["config"]
    text = (
        f"◼️ <b>О бренде {config.store_name}</b>\n\n"
        "<blockquote>"
        "<b>NOIR</b> — концептуальный streetwear-бренд, вдохновлённый "
        "архитектурой, монохромом и уличной культурой.\n\n"
        "• Валюта магазина: <code>₪ (ILS)</code>\n"
        "• Демонстрационный магазин для портфолио"
        "</blockquote>"
    )

    await update.message.reply_text(
        text=text,
        parse_mode=ParseMode.HTML,
        reply_markup=get_main_menu_keyboard(),
    )


async def stage_placeholder(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Временная заглушка для каталога, корзины и заказов (до Этапов 3–5)."""
    text = (
        "◼️ <b>Раздел в разработке</b>\n\n"
        "<blockquote>"
        "База данных и демо-товары уже созданы. Интерактивный каталог, "
        "корзину и оформление заказа мы подключим на следующих этапах."
        "</blockquote>"
    )

    if update.callback_query:
        await update.callback_query.answer()
        if update.callback_query.message:
            await update.callback_query.message.reply_text(
                text=text,
                parse_mode=ParseMode.HTML,
            )
    elif update.message:
        await update.message.reply_text(text=text, parse_mode=ParseMode.HTML)


async def unknown_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Ответ на произвольный текст вне сценариев."""
    if not update.message:
        return

    await update.message.reply_text(
        "◼️ Пожалуйста, выберите нужный раздел в меню ниже.",
        reply_markup=get_main_menu_keyboard(),
    )