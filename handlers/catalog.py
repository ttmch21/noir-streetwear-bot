"""
Обработчики каталога NOIR:
категории, карточки товаров (с фото и без), выбор цвета/размера и добавление в корзину.
"""

import logging
from typing import Optional

from telegram import InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import ContextTypes

from config import Config
from database import Database
from keyboards import (
    get_added_to_cart_keyboard,
    get_categories_keyboard,
    get_category_products_keyboard,
    get_product_card_keyboard,
)
from utils import escape_html, format_price

logger = logging.getLogger(__name__)


async def _render_message(
    query,
    text: str,
    reply_markup: InlineKeyboardMarkup,
    photo_file_id: Optional[str] = None,
) -> None:
    """
    Безопасно обновляет карточку в чате:
    учитывает переход между текстовыми меню и карточками с фотографией.
    """
    message = query.message
    if not message:
        return

    has_photo_now = bool(message.photo)

    try:
        # Случай 1: и текущее сообщение, и новое — без фото
        if not has_photo_now and not photo_file_id:
            await query.edit_message_text(
                text=text,
                parse_mode=ParseMode.HTML,
                reply_markup=reply_markup,
            )
            return

        # Случай 2: текущее сообщение с фото, и новое тоже с фото — меняем подпись
        if has_photo_now and photo_file_id:
            await query.edit_message_caption(
                caption=text,
                parse_mode=ParseMode.HTML,
                reply_markup=reply_markup,
            )
            return
    except BadRequest as err:
        if "Message is not modified" in str(err):
            return
        logger.warning("Ошибка редактирования карточки: %s", err)

    # Случай 3: тип сообщения меняется (текст -> фото или фото -> текст)
    try:
        await message.delete()
    except Exception:
        pass

    if photo_file_id:
        await message.chat.send_photo(
            photo=photo_file_id,
            caption=text,
            parse_mode=ParseMode.HTML,
            reply_markup=reply_markup,
        )
    else:
        await message.chat.send_message(
            text=text,
            parse_mode=ParseMode.HTML,
            reply_markup=reply_markup,
        )


def _build_product_caption(
    product: dict,
    selected_color: Optional[str],
    selected_variant: Optional[dict],
    currency: str,
) -> str:
    """Формирует текст карточки товара."""
    price_str = format_price(product["price"], currency)
    lines = [
        f"◼️ <b>{escape_html(product['name'])}</b>",
        f"<i>Категория: {escape_html(product['category_name'])}</i>\n",
        f"<blockquote>{escape_html(product['description'])}</blockquote>\n",
        f"💰 <b>Цена:</b> <code>{price_str}</code>",
    ]

    if selected_variant:
        if selected_variant["stock"] > 0:
            lines.append(
                f"🎨 <b>Выбрано:</b> {escape_html(selected_variant['color'])} · "
                f"размер <b>{escape_html(selected_variant['size'])}</b> "
                f"(в наличии: {selected_variant['stock']} шт.)"
            )
        else:
            lines.append("❌ Выбранного размера нет в наличии.")
    elif selected_color:
        lines.append(
            f"🎨 <b>Цвет:</b> {escape_html(selected_color)}\n"
            "👇 <i>Выберите размер, чтобы добавить товар в корзину:</i>"
        )
    else:
        lines.append("❌ <i>Товар временно закончился.</i>")

    return "\n".join(lines)


async def _show_product_state(
    query,
    db: Database,
    config: Config,
    product_id: int,
    color_idx: Optional[int] = None,
    variant_id: Optional[int] = None,
) -> None:
    """Собирает и отрисовывает карточку товара с выбранным цветом/размером."""
    product = await db.get_product_by_id(product_id)
    if not product or product["is_active"] != 1:
        await query.answer("Этот товар больше недоступен.", show_alert=True)
        return

    variants = await db.get_product_variants(product_id, only_in_stock=False)
    if not variants:
        text = _build_product_caption(product, None, None, config.currency)
        kb = InlineKeyboardMarkup(
            [
                [
                    {
                        "text": "← Назад к товарам",
                        "callback_data": f"cat_view_{product['category_id']}",
                    }
                ]
            ]
        )
        await _render_message(query, text, kb, product.get("photo_file_id"))
        return

    # Уникальные цвета в порядке их появления
    colors = list(dict.fromkeys(v["color"] for v in variants))

    selected_variant: Optional[dict] = None
    if variant_id is not None:
        selected_variant = next((v for v in variants if v["id"] == variant_id), None)
        if selected_variant:
            color_idx = colors.index(selected_variant["color"])

    if color_idx is None or color_idx < 0 or color_idx >= len(colors):
        # По умолчанию выбираем первый цвет, где есть хоть 1 штука в наличии
        in_stock_color = next((v["color"] for v in variants if v["stock"] > 0), colors[0])
        color_idx = colors.index(in_stock_color)

    selected_color = colors[color_idx]
    variants_for_color = [v for v in variants if v["color"] == selected_color]

    # Если у цвета ровно 1 размер (например, One Size) и он в наличии — выберем автоматически
    if selected_variant is None and len(variants_for_color) == 1 and variants_for_color[0]["stock"] > 0:
        selected_variant = variants_for_color[0]

    text = _build_product_caption(
        product, selected_color, selected_variant, config.currency
    )
    keyboard = get_product_card_keyboard(
        product=product,
        colors=colors,
        selected_color_idx=color_idx,
        variants_for_color=variants_for_color,
        selected_variant=selected_variant,
        currency=config.currency,
    )
    await _render_message(query, text, keyboard, product.get("photo_file_id"))


# ==================== ОБРАБОТЧИКИ ====================


async def show_categories(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Показывает список категорий каталога NOIR."""
    db: Database = context.bot_data["db"]
    categories = await db.get_categories()

    text = (
        "🖤 <b>Каталог NOIR</b>\n\n"
        "<blockquote>Выберите категорию одежды или аксессуаров:</blockquote>"
    )
    keyboard = get_categories_keyboard(categories)

    if update.callback_query:
        await update.callback_query.answer()
        await _render_message(update.callback_query, text, keyboard, photo_file_id=None)
    elif update.message:
        await update.message.reply_text(
            text=text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
        )


async def handle_category_view(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Показывает товары выбранной категории."""
    query = update.callback_query
    if not query or not query.data:
        return

    await query.answer()
    db: Database = context.bot_data["db"]
    config: Config = context.bot_data["config"]

    if query.data == "cat_list":
        await show_categories(update, context)
        return

    category_id = int(query.data.replace("cat_view_", ""))
    categories = await db.get_categories()
    cat = next((c for c in categories if c["id"] == category_id), None)
    if not cat:
        await show_categories(update, context)
        return

    products = await db.get_products_by_category(category_id, only_active=True)

    if not products:
        text = (
            f"◼️ <b>{escape_html(cat['name'])}</b>\n\n"
            "<blockquote>В этой категории пока нет активных товаров.</blockquote>"
        )
    else:
        text = (
            f"◼️ <b>{escape_html(cat['name'])}</b>\n\n"
            "👇 <i>Выберите модель, чтобы посмотреть описание, фото и размеры:</i>"
        )

    keyboard = get_category_products_keyboard(products, config.currency)
    await _render_message(query, text, keyboard, photo_file_id=None)


async def handle_product_callbacks(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Обрабатывает просмотр товара, переключение цвета и выбор размера."""
    query = update.callback_query
    if not query or not query.data:
        return

    db: Database = context.bot_data["db"]
    config: Config = context.bot_data["config"]
    data = query.data

    if data.startswith("prod_oos_"):
        await query.answer("❌ Этого размера сейчас нет в наличии.", show_alert=True)
        return

    await query.answer()

    if data.startswith("prod_view_"):
        product_id = int(data.replace("prod_view_", ""))
        await _show_product_state(query, db, config, product_id=product_id)
        return

    if data.startswith("prod_col_"):
        parts = data.replace("prod_col_", "").split("_")
        product_id = int(parts[0])
        color_idx = int(parts[1])
        await _show_product_state(
            query, db, config, product_id=product_id, color_idx=color_idx
        )
        return

    if data.startswith("prod_var_"):
        variant_id = int(data.replace("prod_var_", ""))
        variant = await db.get_variant_by_id(variant_id)
        if not variant:
            await query.answer("Вариант товара не найден.", show_alert=True)
            return
        await _show_product_state(
            query,
            db,
            config,
            product_id=variant["product_id"],
            variant_id=variant_id,
        )


async def handle_add_to_cart(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Добавляет выбранный цвет и размер в корзину пользователя."""
    query = update.callback_query
    if not query or not query.data or not update.effective_user:
        return

    db: Database = context.bot_data["db"]
    user = update.effective_user
    variant_id = int(query.data.replace("cart_add_", ""))

    # Гарантируем, что пользователь уже есть в таблице users
    full_name = f"{user.first_name or ''} {user.last_name or ''}".strip() or "Гость"
    await db.register_or_touch_user(
        telegram_id=user.id,
        username=user.username,
        full_name=full_name,
    )

    variant = await db.get_variant_by_id(variant_id)
    if not variant:
        await query.answer("Этот товар больше не найден.", show_alert=True)
        return

    success, msg = await db.add_to_cart(user.id, variant_id, quantity=1)
    if not success:
        await query.answer(msg, show_alert=True)
        return

    await query.answer("✅ Добавлено в корзину!")

    confirm_text = (
        f"✅ <b>Товар добавлен в корзину</b>\n\n"
        "<blockquote>"
        f"<b>{escape_html(variant['product_name'])}</b>\n"
        f"🎨 Цвет: {escape_html(variant['color'])} · Размер: <b>{escape_html(variant['size'])}</b>\n"
        f"📦 {escape_html(msg)}"
        "</blockquote>"
    )
    await _render_message(
        query,
        confirm_text,
        get_added_to_cart_keyboard(variant["category_id"]),
        photo_file_id=None,
    )