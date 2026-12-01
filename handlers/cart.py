"""
Обработчики корзины покупателя:
просмотр позиций, пересчёт суммы, изменение количества (+ / -) и очистка.
"""

import logging

from telegram import Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import ContextTypes

from config import Config
from database import Database
from keyboards import get_cart_keyboard, get_empty_cart_keyboard
from utils import escape_html, format_price

logger = logging.getLogger(__name__)


def _build_cart_view(
    items: list[dict], warnings: list[str], currency: str
) -> tuple[str, object]:
    """Формирует текст корзины, итоговую сумму и клавиатуру."""
    warning_block = ""
    if warnings:
        warning_lines = "\n".join(escape_html(w) for w in warnings)
        warning_block = f"⚠️ <b>Изменения по наличию:</b>\n{warning_lines}\n\n"

    if not items:
        text = (
            f"🛒 <b>Ваша корзина пуста</b>\n\n"
            f"{warning_block}"
            "<blockquote>Добавьте понравившиеся модели из каталога NOIR.</blockquote>"
        )
        return text, get_empty_cart_keyboard()

    lines = ["🛒 <b>Ваша корзина</b>\n"]
    if warning_block:
        lines.append(warning_block.rstrip())

    total_amount = 0
    for idx, item in enumerate(items, start=1):
        unit_price = item["price"]
        line_total = unit_price * item["quantity"]
        total_amount += line_total

        lines.append(
            "<blockquote>"
            f"<b>{idx}. {escape_html(item['product_name'])}</b>\n"
            f"🎨 {escape_html(item['color'])} · Размер: <b>{escape_html(item['size'])}</b>\n"
            f"💰 {format_price(unit_price, currency)} × {item['quantity']} шт. = "
            f"<code>{format_price(line_total, currency)}</code>"
            "</blockquote>"
        )

    lines.append(f"\n💳 <b>Итого к оплате:</b> <code>{format_price(total_amount, currency)}</code>")
    keyboard = get_cart_keyboard(items, total_amount, currency)
    return "\n".join(lines), keyboard


async def _send_or_edit_cart(
    update: Update, text: str, keyboard
) -> None:
    """Показывает или обновляет сообщение корзины (учитывая переход с фото-карточки)."""
    if update.callback_query:
        query = update.callback_query
        msg = query.message
        if not msg:
            return

        if msg.photo:
            try:
                await msg.delete()
            except Exception:
                pass
            await msg.chat.send_message(
                text=text,
                parse_mode=ParseMode.HTML,
                reply_markup=keyboard,
            )
            return

        try:
            await query.edit_message_text(
                text=text,
                parse_mode=ParseMode.HTML,
                reply_markup=keyboard,
            )
        except BadRequest as err:
            if "Message is not modified" not in str(err):
                logger.warning("Ошибка обновления корзины: %s", err)
    elif update.message:
        await update.message.reply_text(
            text=text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
        )


async def show_cart(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Открывает корзину и сверяет её с актуальными остатками."""
    if not update.effective_user:
        return

    if update.callback_query:
        await update.callback_query.answer()

    db: Database = context.bot_data["db"]
    config: Config = context.bot_data["config"]

    items, warnings = await db.sync_and_get_cart(update.effective_user.id)
    text, keyboard = _build_cart_view(items, warnings, config.currency)
    await _send_or_edit_cart(update, text, keyboard)


async def handle_cart_callbacks(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Обрабатывает кнопки +, -, Удалить и Очистить в корзине."""
    query = update.callback_query
    if not query or not query.data or not update.effective_user:
        return

    db: Database = context.bot_data["db"]
    config: Config = context.bot_data["config"]
    user_id = update.effective_user.id
    data = query.data

    if data == "cart_noop":
        await query.answer()
        return

    if data == "cart_clear":
        await db.clear_cart(user_id)
        await query.answer("Корзина очищена")
    elif data.startswith("cart_inc_"):
        variant_id = int(data.replace("cart_inc_", ""))
        ok, msg = await db.change_cart_quantity(user_id, variant_id, delta=+1)
        await query.answer(None if ok else msg, show_alert=not ok)
    elif data.startswith("cart_dec_"):
        variant_id = int(data.replace("cart_dec_", ""))
        ok, msg = await db.change_cart_quantity(user_id, variant_id, delta=-1)
        await query.answer(None if ok else msg, show_alert=not ok)
    elif data.startswith("cart_del_"):
        variant_id = int(data.replace("cart_del_", ""))
        await db.remove_from_cart(user_id, variant_id)
        await query.answer("Позиция удалена")

    items, warnings = await db.sync_and_get_cart(user_id)
    text, keyboard = _build_cart_view(items, warnings, config.currency)
    await _send_or_edit_cart(update, text, keyboard)