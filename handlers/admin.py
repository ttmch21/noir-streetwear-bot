"""
Панель администратора магазина NOIR (/admin):
статистика, товары, фото, остатки, просмотр заказов и смена их статусов.
"""

from datetime import datetime
import logging
from typing import Optional

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from config import ORDER_STATUS_LABELS, Config
from database import Database
from utils import escape_html, format_order_status, format_price, is_admin

logger = logging.getLogger(__name__)

# Состояния админского ConversationHandler
(
    ADM_ADD_CAT,
    ADM_ADD_NAME,
    ADM_ADD_DESC,
    ADM_ADD_PRICE,
    ADM_ADD_PHOTO,
    ADM_ADD_COLOR,
    ADM_ADD_SIZE,
    ADM_ADD_STOCK,
    ADM_EDIT_VALUE,
    ADM_VAR_SET_STOCK,
    ADM_VADD_COLOR,
    ADM_VADD_SIZE,
    ADM_VADD_STOCK,
) = range(13)

QUICK_SIZES = ("S", "M", "L", "XL", "One Size")


# ==================== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ====================


def _format_dt(iso_str: str) -> str:
    try:
        return datetime.fromisoformat(iso_str).strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return iso_str


def _admin_home_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📦 Товары и остатки", callback_data="adm_products"),
                InlineKeyboardButton("➕ Добавить товар", callback_data="adm_add_prod"),
            ],
            [
                InlineKeyboardButton("🧾 Заказы", callback_data="adm_orders_menu"),
                InlineKeyboardButton("🔄 Обновить", callback_data="adm_refresh"),
            ],
        ]
    )


async def _build_dashboard_text(db: Database, config: Config) -> str:
    stats = await db.get_store_stats()
    return (
        f"🔐 <b>Админ-панель · {config.store_name}</b>\n\n"
        "<blockquote>"
        f"🆕 Новых заказов: <b>{stats['orders_new']}</b> (всего: {stats['orders_total']})\n"
        f"💰 Выручка: <code>{format_price(stats['revenue'], config.currency)}</code>\n"
        f"👕 Активных товаров: <b>{stats['products_count']}</b>\n"
        f"📦 Остаток на складе: <b>{stats['stock_sum']} шт.</b>\n"
        f"👥 Покупателей: <b>{stats['users_count']}</b>"
        "</blockquote>\n"
        "👇 <i>Выберите раздел управления:</i>"
    )


async def _build_product_admin_view(
    db: Database, config: Config, product_id: int
) -> tuple[Optional[str], Optional[InlineKeyboardMarkup]]:
    product = await db.get_product_by_id(product_id)
    if not product:
        return None, None

    variants = await db.get_product_variants(product_id, only_in_stock=False)
    status_str = "🟢 В продаже" if product["is_active"] == 1 else "🔴 Скрыт из каталога"
    photo_str = "📷 Загружено" if product.get("photo_file_id") else "Нет фото"

    var_lines = (
        "\n".join(
            f"• {escape_html(v['color'])} / <b>{escape_html(v['size'])}</b> — "
            f"<code>{v['stock']} шт.</code>"
            for v in variants
        )
        if variants
        else "• <i>Вариации пока не добавлены</i>"
    )

    text = (
        f"👕 <b>{escape_html(product['name'])}</b>\n"
        f"<i>Категория: {escape_html(product['category_name'])}</i>\n\n"
        f"<blockquote>{escape_html(product['description'])}</blockquote>\n\n"
        f"💰 <b>Цена:</b> <code>{format_price(product['price'], config.currency)}</code>\n"
        f"📌 <b>Статус:</b> {status_str}\n"
        f"🖼 <b>Фото:</b> {photo_str}\n\n"
        f"<b>Размеры и остатки:</b>\n{var_lines}"
    )

    toggle_label = "🔴 Скрыть товар" if product["is_active"] == 1 else "🟢 Вернуть в продажу"
    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("✏️ Название", callback_data=f"adm_edit_name_{product_id}"),
                InlineKeyboardButton("📝 Описание", callback_data=f"adm_edit_desc_{product_id}"),
            ],
            [
                InlineKeyboardButton("💰 Цена", callback_data=f"adm_edit_price_{product_id}"),
                InlineKeyboardButton("📷 Фото", callback_data=f"adm_edit_photo_{product_id}"),
            ],
            [
                InlineKeyboardButton("🎨 Цвета, размеры и остатки", callback_data=f"adm_vars_{product_id}"),
            ],
            [
                InlineKeyboardButton(toggle_label, callback_data=f"adm_toggle_{product_id}"),
            ],
            [
                InlineKeyboardButton("← Все товары", callback_data="adm_products"),
                InlineKeyboardButton("🏠 В админку", callback_data="adm_home"),
            ],
        ]
    )
    return text, keyboard


async def _build_variants_list_view(
    db: Database, product_id: int
) -> tuple[Optional[str], Optional[InlineKeyboardMarkup]]:
    product = await db.get_product_by_id(product_id)
    if not product:
        return None, None

    variants = await db.get_product_variants(product_id, only_in_stock=False)
    text = (
        f"🎨 <b>Вариации товара «{escape_html(product['name'])}»</b>\n\n"
        "Нажмите на вариант, чтобы изменить остаток, или добавьте новый цвет/размер:"
    )

    buttons = []
    for var in variants:
        buttons.append(
            [
                InlineKeyboardButton(
                    f"{var['color']} · {var['size']} — {var['stock']} шт.",
                    callback_data=f"adm_vview_{var['id']}",
                )
            ]
        )

    buttons.append(
        [InlineKeyboardButton("➕ Добавить цвет / размер", callback_data=f"adm_vadd_{product_id}")]
    )
    buttons.append(
        [InlineKeyboardButton("← Назад к товару", callback_data=f"adm_prod_{product_id}")]
    )
    return text, InlineKeyboardMarkup(buttons)


async def _build_single_variant_view(
    db: Database, variant_id: int
) -> tuple[Optional[str], Optional[InlineKeyboardMarkup]]:
    variant = await db.get_variant_by_id(variant_id)
    if not variant:
        return None, None

    text = (
        f"📦 <b>Управление остатком</b>\n\n"
        "<blockquote>"
        f"👕 <b>Товар:</b> {escape_html(variant['product_name'])}\n"
        f"🎨 <b>Цвет:</b> {escape_html(variant['color'])}\n"
        f"📏 <b>Размер:</b> {escape_html(variant['size'])}\n"
        f"🔢 <b>Текущий остаток:</b> <code>{variant['stock']} шт.</code>"
        "</blockquote>"
    )
    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("➖ 1", callback_data=f"adm_vadj_{variant_id}_-1"),
                InlineKeyboardButton("➕ 1", callback_data=f"adm_vadj_{variant_id}_1"),
                InlineKeyboardButton("➕ 5", callback_data=f"adm_vadj_{variant_id}_5"),
            ],
            [
                InlineKeyboardButton(
                    "✏️ Задать точный остаток", callback_data=f"adm_vset_{variant_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    "← Все вариации", callback_data=f"adm_vars_{variant['product_id']}"
                )
            ],
        ]
    )
    return text, keyboard


async def _build_admin_order_view(
    db: Database, config: Config, order_id: int
) -> tuple[Optional[str], Optional[InlineKeyboardMarkup]]:
    """Формирует подробную карточку заказа с кнопками смены статуса."""
    order = await db.get_order_details(order_id)
    if not order:
        return None, None

    items_lines = []
    for idx, item in enumerate(order["items"], start=1):
        line_sum = format_price(item["unit_price"] * item["quantity"], config.currency)
        items_lines.append(
            f"{idx}. <b>{escape_html(item['product_name'])}</b> "
            f"({escape_html(item['color'])}, {escape_html(item['size'])}) "
            f"× {item['quantity']} = <code>{line_sum}</code>"
        )

    text = (
        f"🧾 <b>Заказ {escape_html(order['order_number'])}</b>\n"
        f"📅 <i>Создан: {_format_dt(order['created_at'])}</i>\n"
        f"📌 Статус: <b>{format_order_status(order['status'])}</b>\n\n"
        + "\n".join(items_lines)
        + "\n\n<blockquote>"
        f"👤 <b>Покупатель:</b> {escape_html(order['customer_name'])}\n"
        f"📱 <b>Телефон:</b> <code>{escape_html(order['customer_phone'])}</code>\n"
        f"📍 <b>Адрес:</b> {escape_html(order['delivery_address'])}\n"
        f"💳 <b>Итого:</b> <code>{format_price(order['total_amount'], config.currency)}</code>"
        "</blockquote>"
    )

    buttons = []
    current_status = order["status"]

    if current_status == "cancelled":
        text += "\n\nℹ️ <i>Заказ отменён, товары возвращены на склад.</i>"
    else:
        status_row = []
        for status_key, label in ORDER_STATUS_LABELS.items():
            if status_key == current_status or status_key == "cancelled":
                continue
            status_row.append(
                InlineKeyboardButton(label, callback_data=f"adm_ost_{order_id}_{status_key}")
            )
            if len(status_row) == 2:
                buttons.append(status_row)
                status_row = []
        if status_row:
            buttons.append(status_row)

        buttons.append(
            [
                InlineKeyboardButton(
                    "❌ Отменить заказ (вернуть остаток)",
                    callback_data=f"adm_ocancel_ask_{order_id}",
                )
            ]
        )

    buttons.append(
        [
            InlineKeyboardButton("← К заказам", callback_data="adm_ords_all"),
            InlineKeyboardButton("🏠 В админку", callback_data="adm_home"),
        ]
    )
    return text, InlineKeyboardMarkup(buttons)


async def _notify_client_order_status(
    context: ContextTypes.DEFAULT_TYPE, order: dict
) -> None:
    """Отправляет покупателю уведомление об изменении статуса его заказа."""
    status_label = format_order_status(order["status"])
    try:
        await context.bot.send_message(
            chat_id=order["user_id"],
            text=(
                f"📦 <b>Обновление по заказу {escape_html(order['order_number'])}</b>\n\n"
                f"Новый статус вашего заказа: <b>{status_label}</b>"
            ),
            parse_mode=ParseMode.HTML,
        )
    except Exception as err:
        logger.warning(
            "Не удалось уведомить покупателя %s о статусе заказа: %s",
            order["user_id"],
            err,
        )


# ==================== ОСНОВНЫЕ КОМАНДЫ И НАВИГАЦИЯ АДМИНКИ ====================


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Открывает админ-панель по команде /admin."""
    if not update.message:
        return

    config: Config = context.bot_data["config"]
    user_id = update.effective_user.id if update.effective_user else None

    if not is_admin(user_id, config):
        await update.message.reply_text("⛔ У вас нет доступа к панели администратора.")
        return

    db: Database = context.bot_data["db"]
    text = await _build_dashboard_text(db, config)
    await update.message.reply_text(
        text=text,
        parse_mode=ParseMode.HTML,
        reply_markup=_admin_home_keyboard(),
    )


async def handle_admin_callbacks(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Обрабатывает навигацию по админке, управление товарами, остатками и заказами."""
    query = update.callback_query
    if not query or not query.data:
        return

    config: Config = context.bot_data["config"]
    user_id = update.effective_user.id if update.effective_user else None
    if not is_admin(user_id, config):
        await query.answer("⛔ Доступ запрещён.", show_alert=True)
        return

    db: Database = context.bot_data["db"]
    data = query.data

    if data in ("adm_home", "adm_refresh"):
        text = await _build_dashboard_text(db, config)
        try:
            await query.edit_message_text(
                text=text,
                parse_mode=ParseMode.HTML,
                reply_markup=_admin_home_keyboard(),
            )
            await query.answer("🔄 Статистика обновлена" if data == "adm_refresh" else None)
        except BadRequest as err:
            if "Message is not modified" in str(err):
                await query.answer("✅ Данные уже актуальны")
            else:
                raise
        return

    # -------- Раздел заказов --------

    if data == "adm_orders_menu":
        await query.answer()
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("🆕 Новые", callback_data="adm_ords_new"),
                    InlineKeyboardButton("⚙️ В обработке", callback_data="adm_ords_processing"),
                ],
                [
                    InlineKeyboardButton("🚚 Отправленные", callback_data="adm_ords_shipped"),
                    InlineKeyboardButton("📋 Все заказы", callback_data="adm_ords_all"),
                ],
                [InlineKeyboardButton("← В админку", callback_data="adm_home")],
            ]
        )
        await query.edit_message_text(
            "🧾 <b>Управление заказами</b>\n\nВыберите фильтр для просмотра:",
            parse_mode=ParseMode.HTML,
            reply_markup=kb,
        )
        return

    if data.startswith("adm_ords_"):
        await query.answer()
        filter_key = data.replace("adm_ords_", "")
        status_filter = None if filter_key == "all" else filter_key
        orders = await db.get_orders_for_admin(status=status_filter)

        title = (
            "📋 <b>Все последние заказы</b>"
            if status_filter is None
            else f"🧾 <b>Заказы · {format_order_status(status_filter)}</b>"
        )

        if not orders:
            text = f"{title}\n\n<blockquote>Заказов по этому фильтру пока нет.</blockquote>"
            buttons = []
        else:
            lines = [f"{title}\n"]
            buttons = []
            for o in orders:
                total_str = format_price(o["total_amount"], config.currency)
                status_str = format_order_status(o["status"])
                lines.append(
                    f"• <b>{escape_html(o['order_number'])}</b> · "
                    f"{escape_html(o['customer_name'])} — <code>{total_str}</code> ({status_str})"
                )
                buttons.append(
                    [
                        InlineKeyboardButton(
                            f"{o['order_number']} · {total_str} · {status_str}",
                            callback_data=f"adm_ord_{o['id']}",
                        )
                    ]
                )
            text = "\n".join(lines)

        buttons.append(
            [
                InlineKeyboardButton("← Фильтр заказов", callback_data="adm_orders_menu"),
                InlineKeyboardButton("🏠 В админку", callback_data="adm_home"),
            ]
        )
        await query.edit_message_text(
            text=text,
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(buttons),
        )
        return

    if data.startswith("adm_ord_"):
        await query.answer()
        order_id = int(data.replace("adm_ord_", ""))
        text, kb = await _build_admin_order_view(db, config, order_id)
        if not text:
            await query.edit_message_text("Заказ не найден.")
            return
        await query.edit_message_text(text=text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return

    if data.startswith("adm_ost_"):
        parts = data.split("_")
        order_id = int(parts[2])
        new_status = parts[3]

        ok, updated_order, msg = await db.update_order_status(order_id, new_status)
        await query.answer(msg, show_alert=not ok)

        if ok and updated_order:
            await _notify_client_order_status(context, updated_order)
            text, kb = await _build_admin_order_view(db, config, order_id)
            if text:
                await query.edit_message_text(
                    text=text, parse_mode=ParseMode.HTML, reply_markup=kb
                )
        return

    if data.startswith("adm_ocancel_ask_"):
        await query.answer()
        order_id = int(data.replace("adm_ocancel_ask_", ""))
        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "✅ Да, отменить заказ", callback_data=f"adm_ocancel_yes_{order_id}"
                    ),
                    InlineKeyboardButton("← Назад", callback_data=f"adm_ord_{order_id}"),
                ]
            ]
        )
        await query.edit_message_text(
            "❓ <b>Подтвердите отмену заказа</b>\n\n"
            "Статус сменится на «❌ Отменён», товары автоматически вернутся на склад, "
            "а покупатель получит уведомление.",
            parse_mode=ParseMode.HTML,
            reply_markup=kb,
        )
        return

    if data.startswith("adm_ocancel_yes_"):
        order_id = int(data.replace("adm_ocancel_yes_", ""))
        ok, updated_order, msg = await db.update_order_status(order_id, "cancelled")
        await query.answer(msg, show_alert=not ok)

        if ok and updated_order:
            await _notify_client_order_status(context, updated_order)

        text, kb = await _build_admin_order_view(db, config, order_id)
        if text:
            await query.edit_message_text(
                text=text, parse_mode=ParseMode.HTML, reply_markup=kb
            )
        return

    # -------- Раздел товаров и остатков --------

    await query.answer()

    if data == "adm_products":
        products = await db.get_all_products()
        buttons = []
        for p in products:
            status_icon = "🟢" if p["is_active"] == 1 else "🔴"
            photo_icon = "📷 " if p.get("photo_file_id") else ""
            label = (
                f"{status_icon} {photo_icon}{p['name']} · "
                f"{format_price(p['price'], config.currency)} ({p['total_stock']} шт.)"
            )
            buttons.append([InlineKeyboardButton(label, callback_data=f"adm_prod_{p['id']}")])

        buttons.append(
            [
                InlineKeyboardButton("➕ Добавить товар", callback_data="adm_add_prod"),
                InlineKeyboardButton("← В админку", callback_data="adm_home"),
            ]
        )
        await query.edit_message_text(
            "📦 <b>Товары магазина NOIR</b>\n\n"
            "🟢 — в продаже · 🔴 — скрыт · 📷 — есть фото\n"
            "👇 <i>Выберите товар для редактирования:</i>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(buttons),
        )
        return

    if data.startswith("adm_prod_"):
        product_id = int(data.replace("adm_prod_", ""))
        text, kb = await _build_product_admin_view(db, config, product_id)
        if not text:
            await query.edit_message_text("Товар не найден.")
            return
        await query.edit_message_text(text=text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return

    if data.startswith("adm_toggle_"):
        product_id = int(data.replace("adm_toggle_", ""))
        product = await db.get_product_by_id(product_id)
        if product:
            new_state = 0 if product["is_active"] == 1 else 1
            await db.update_product_field(product_id, "is_active", new_state)
        text, kb = await _build_product_admin_view(db, config, product_id)
        if text:
            await query.edit_message_text(text=text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return

    if data.startswith("adm_vars_"):
        product_id = int(data.replace("adm_vars_", ""))
        text, kb = await _build_variants_list_view(db, product_id)
        if text:
            await query.edit_message_text(text=text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return

    if data.startswith("adm_vview_"):
        variant_id = int(data.replace("adm_vview_", ""))
        text, kb = await _build_single_variant_view(db, variant_id)
        if text:
            await query.edit_message_text(text=text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return

    if data.startswith("adm_vadj_"):
        parts = data.replace("adm_vadj_", "").split("_")
        variant_id = int(parts[0])
        delta = int(parts[1])
        variant = await db.get_variant_by_id(variant_id)
        if variant:
            new_stock = max(0, variant["stock"] + delta)
            await db.update_variant_stock(variant_id, new_stock)
        text, kb = await _build_single_variant_view(db, variant_id)
        if text:
            try:
                await query.edit_message_text(
                    text=text, parse_mode=ParseMode.HTML, reply_markup=kb
                )
            except BadRequest:
                pass


# ==================== ДИАЛОГИ: ДОБАВЛЕНИЕ / РЕДАКТИРОВАНИЕ / ФОТО ====================


def _cancel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("✖️ Отмена", callback_data="adm_flow_cancel")]]
    )


async def adm_start_add_product(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Старт добавления нового товара."""
    query = update.callback_query
    if not query:
        return ConversationHandler.END

    config: Config = context.bot_data["config"]
    user_id = update.effective_user.id if update.effective_user else None
    if not is_admin(user_id, config):
        await query.answer("⛔ Доступ запрещён.", show_alert=True)
        return ConversationHandler.END

    await query.answer()
    db: Database = context.bot_data["db"]
    categories = await db.get_categories()
    context.user_data["adm_new_prod"] = {}

    buttons = [
        [InlineKeyboardButton(c["name"], callback_data=f"adm_newcat_{c['id']}")]
        for c in categories
    ]
    buttons.append([InlineKeyboardButton("✖️ Отмена", callback_data="adm_flow_cancel")])

    await query.edit_message_text(
        "➕ <b>Добавление товара · Шаг 1 из 7</b>\n\nВыберите категорию:",
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(buttons),
    )
    return ADM_ADD_CAT


async def adm_add_select_cat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query or not query.data:
        return ADM_ADD_CAT

    await query.answer()
    cat_id = int(query.data.replace("adm_newcat_", ""))
    context.user_data.setdefault("adm_new_prod", {})["category_id"] = cat_id

    await query.edit_message_text(
        "➕ <b>Добавление товара · Шаг 2 из 7</b>\n\n"
        "Введите <b>название</b> товара (например, <code>NOIR Boxy Zip Hoodie</code>):",
        parse_mode=ParseMode.HTML,
        reply_markup=_cancel_kb(),
    )
    return ADM_ADD_NAME


async def adm_add_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message or not update.message.text:
        return ADM_ADD_NAME
    if not is_admin(update.effective_user.id if update.effective_user else None, context.bot_data["config"]):
        return ConversationHandler.END

    name = update.message.text.strip()
    if len(name) < 2 or len(name) > 100:
        await update.message.reply_text("Название должно быть от 2 до 100 символов:")
        return ADM_ADD_NAME

    context.user_data["adm_new_prod"]["name"] = name
    await update.message.reply_text(
        "➕ <b>Добавление товара · Шаг 3 из 7</b>\n\n"
        "Введите <b>описание</b> товара (материал, крой, особенности):",
        parse_mode=ParseMode.HTML,
        reply_markup=_cancel_kb(),
    )
    return ADM_ADD_DESC


async def adm_add_desc(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message or not update.message.text:
        return ADM_ADD_DESC
    if not is_admin(update.effective_user.id if update.effective_user else None, context.bot_data["config"]):
        return ConversationHandler.END

    desc = update.message.text.strip()
    if len(desc) < 5 or len(desc) > 600:
        await update.message.reply_text("Описание должно быть от 5 до 600 символов:")
        return ADM_ADD_DESC

    context.user_data["adm_new_prod"]["description"] = desc
    await update.message.reply_text(
        "➕ <b>Добавление товара · Шаг 4 из 7</b>\n\n"
        "Введите <b>цену</b> в шекелях <code>₪</code> (целое число, например <code>320</code>):",
        parse_mode=ParseMode.HTML,
        reply_markup=_cancel_kb(),
    )
    return ADM_ADD_PRICE


async def adm_add_price(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message or not update.message.text:
        return ADM_ADD_PRICE
    if not is_admin(update.effective_user.id if update.effective_user else None, context.bot_data["config"]):
        return ConversationHandler.END

    raw = update.message.text.strip()
    if not raw.isdigit() or int(raw) <= 0:
        await update.message.reply_text("Введите корректную цену (положительное целое число):")
        return ADM_ADD_PRICE

    context.user_data["adm_new_prod"]["price"] = int(raw)
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("⏭ Пропустить фото", callback_data="adm_new_skip_photo")],
            [InlineKeyboardButton("✖️ Отмена", callback_data="adm_flow_cancel")],
        ]
    )
    await update.message.reply_text(
        "➕ <b>Добавление товара · Шаг 5 из 7</b>\n\n"
        "Отправьте <b>фотографию товара</b> прямо в чат (как фото, не файлом) "
        "или нажмите «⏭ Пропустить фото»:",
        parse_mode=ParseMode.HTML,
        reply_markup=kb,
    )
    return ADM_ADD_PHOTO


async def adm_add_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not is_admin(update.effective_user.id if update.effective_user else None, context.bot_data["config"]):
        return ConversationHandler.END

    if update.callback_query and update.callback_query.data == "adm_new_skip_photo":
        await update.callback_query.answer()
        context.user_data["adm_new_prod"]["photo_file_id"] = None
        await update.callback_query.edit_message_text(
            "➕ <b>Добавление товара · Шаг 6 из 7</b>\n\n"
            "Введите <b>цвет</b> первой вариации (например, <code>Чёрный</code>):",
            parse_mode=ParseMode.HTML,
            reply_markup=_cancel_kb(),
        )
        return ADM_ADD_COLOR

    if update.message and update.message.photo:
        file_id = update.message.photo[-1].file_id
        context.user_data["adm_new_prod"]["photo_file_id"] = file_id
        await update.message.reply_text(
            "📷 Фото принято!\n\n"
            "➕ <b>Добавление товара · Шаг 6 из 7</b>\n"
            "Введите <b>цвет</b> первой вариации (например, <code>Чёрный</code>):",
            parse_mode=ParseMode.HTML,
            reply_markup=_cancel_kb(),
        )
        return ADM_ADD_COLOR

    if update.message:
        await update.message.reply_text("Пожалуйста, отправьте фотографию или нажмите «Пропустить».")
    return ADM_ADD_PHOTO


async def adm_add_color(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message or not update.message.text:
        return ADM_ADD_COLOR
    if not is_admin(update.effective_user.id if update.effective_user else None, context.bot_data["config"]):
        return ConversationHandler.END

    color = update.message.text.strip()
    if len(color) < 2 or len(color) > 30:
        await update.message.reply_text("Название цвета должно быть от 2 до 30 символов:")
        return ADM_ADD_COLOR

    context.user_data["adm_new_prod"]["color"] = color
    size_buttons = [
        [
            InlineKeyboardButton(sz, callback_data=f"adm_qsize_{sz}")
            for sz in QUICK_SIZES[:3]
        ],
        [
            InlineKeyboardButton(sz, callback_data=f"adm_qsize_{sz}")
            for sz in QUICK_SIZES[3:]
        ],
        [InlineKeyboardButton("✖️ Отмена", callback_data="adm_flow_cancel")],
    ]
    await update.message.reply_text(
        "➕ <b>Добавление товара · Шаг 7 из 7 (размер)</b>\n\n"
        "Выберите размер кнопкой или введите свой текстом:",
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(size_buttons),
    )
    return ADM_ADD_SIZE


async def adm_add_size(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not is_admin(update.effective_user.id if update.effective_user else None, context.bot_data["config"]):
        return ConversationHandler.END

    if update.callback_query and update.callback_query.data.startswith("adm_qsize_"):
        await update.callback_query.answer()
        size = update.callback_query.data.replace("adm_qsize_", "")
        context.user_data["adm_new_prod"]["size"] = size
        await update.callback_query.edit_message_text(
            f"Размер: <b>{escape_html(size)}</b>\n\n"
            "Введите начальный <b>остаток на складе</b> (число, например <code>5</code>):",
            parse_mode=ParseMode.HTML,
            reply_markup=_cancel_kb(),
        )
        return ADM_ADD_STOCK

    if update.message and update.message.text:
        size = update.message.text.strip()
        if len(size) < 1 or len(size) > 15:
            await update.message.reply_text("Размер должен быть от 1 до 15 символов:")
            return ADM_ADD_SIZE
        context.user_data["adm_new_prod"]["size"] = size
        await update.message.reply_text(
            f"Размер: <b>{escape_html(size)}</b>\n\n"
            "Введите начальный <b>остаток на складе</b> (число, например <code>5</code>):",
            parse_mode=ParseMode.HTML,
            reply_markup=_cancel_kb(),
        )
        return ADM_ADD_STOCK

    return ADM_ADD_SIZE


async def adm_add_stock(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message or not update.message.text:
        return ADM_ADD_STOCK
    if not is_admin(update.effective_user.id if update.effective_user else None, context.bot_data["config"]):
        return ConversationHandler.END

    raw = update.message.text.strip()
    if not raw.isdigit() or int(raw) < 0:
        await update.message.reply_text("Остаток должен быть целым числом от 0 и выше:")
        return ADM_ADD_STOCK

    stock = int(raw)
    data = context.user_data.pop("adm_new_prod", {})
    db: Database = context.bot_data["db"]
    config: Config = context.bot_data["config"]

    product_id = await db.create_product(
        category_id=data["category_id"],
        name=data["name"],
        description=data["description"],
        price=data["price"],
        photo_file_id=data.get("photo_file_id"),
    )
    await db.add_or_update_variant(product_id, data["color"], data["size"], stock)

    text, kb = await _build_product_admin_view(db, config, product_id)
    await update.message.reply_text(
        f"✅ <b>Товар успешно добавлен!</b>\n\n{text}",
        parse_mode=ParseMode.HTML,
        reply_markup=kb,
    )
    return ConversationHandler.END


async def adm_start_edit_field(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    query = update.callback_query
    if not query or not query.data:
        return ConversationHandler.END

    config: Config = context.bot_data["config"]
    if not is_admin(update.effective_user.id if update.effective_user else None, config):
        await query.answer("⛔ Доступ запрещён.", show_alert=True)
        return ConversationHandler.END

    await query.answer()
    parts = query.data.split("_")
    field_key = parts[2]
    product_id = int(parts[3])

    context.user_data["adm_edit"] = {"field": field_key, "product_id": product_id}

    prompts = {
        "name": "Введите <b>новое название</b> товара:",
        "desc": "Введите <b>новое описание</b> товара:",
        "price": "Введите <b>новую цену</b> в шекелях <code>₪</code> (целое число > 0):",
        "photo": "Отправьте <b>новую фотографию</b> товара в чат (как обычное фото):",
    }
    await query.edit_message_text(
        prompts[field_key],
        parse_mode=ParseMode.HTML,
        reply_markup=_cancel_kb(),
    )
    return ADM_EDIT_VALUE


async def adm_receive_edit_value(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    if not update.message:
        return ADM_EDIT_VALUE

    config: Config = context.bot_data["config"]
    if not is_admin(update.effective_user.id if update.effective_user else None, config):
        return ConversationHandler.END

    edit_ctx = context.user_data.get("adm_edit")
    if not edit_ctx:
        return ConversationHandler.END

    field_key = edit_ctx["field"]
    product_id = edit_ctx["product_id"]
    db: Database = context.bot_data["db"]

    if field_key == "photo":
        if not update.message.photo:
            await update.message.reply_text("Пожалуйста, отправьте именно фотографию.")
            return ADM_EDIT_VALUE
        await db.update_product_field(
            product_id, "photo_file_id", update.message.photo[-1].file_id
        )
    elif field_key == "price":
        raw = (update.message.text or "").strip()
        if not raw.isdigit() or int(raw) <= 0:
            await update.message.reply_text("Цена должна быть целым числом больше 0:")
            return ADM_EDIT_VALUE
        await db.update_product_field(product_id, "price", int(raw))
    elif field_key == "name":
        val = (update.message.text or "").strip()
        if len(val) < 2 or len(val) > 100:
            await update.message.reply_text("Название должно быть от 2 до 100 символов:")
            return ADM_EDIT_VALUE
        await db.update_product_field(product_id, "name", val)
    elif field_key == "desc":
        val = (update.message.text or "").strip()
        if len(val) < 5 or len(val) > 600:
            await update.message.reply_text("Описание должно быть от 5 до 600 символов:")
            return ADM_EDIT_VALUE
        await db.update_product_field(product_id, "description", val)

    context.user_data.pop("adm_edit", None)
    text, kb = await _build_product_admin_view(db, config, product_id)
    await update.message.reply_text(
        f"✅ <b>Изменения сохранены!</b>\n\n{text}",
        parse_mode=ParseMode.HTML,
        reply_markup=kb,
    )
    return ConversationHandler.END


async def adm_start_set_stock(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    query = update.callback_query
    if not query or not query.data:
        return ConversationHandler.END

    config: Config = context.bot_data["config"]
    if not is_admin(update.effective_user.id if update.effective_user else None, config):
        await query.answer("⛔ Доступ запрещён.", show_alert=True)
        return ConversationHandler.END

    await query.answer()
    variant_id = int(query.data.replace("adm_vset_", ""))
    context.user_data["adm_vset_id"] = variant_id

    await query.edit_message_text(
        "✏️ Введите новый <b>точный остаток</b> (целое число 0 или больше):",
        parse_mode=ParseMode.HTML,
        reply_markup=_cancel_kb(),
    )
    return ADM_VAR_SET_STOCK


async def adm_receive_set_stock(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    if not update.message or not update.message.text:
        return ADM_VAR_SET_STOCK
    if not is_admin(update.effective_user.id if update.effective_user else None, context.bot_data["config"]):
        return ConversationHandler.END

    raw = update.message.text.strip()
    if not raw.isdigit() or int(raw) < 0:
        await update.message.reply_text("Введите целое число от 0 и выше:")
        return ADM_VAR_SET_STOCK

    variant_id = context.user_data.pop("adm_vset_id")
    db: Database = context.bot_data["db"]
    await db.update_variant_stock(variant_id, int(raw))

    text, kb = await _build_single_variant_view(db, variant_id)
    await update.message.reply_text(
        f"✅ Остаток обновлён!\n\n{text}",
        parse_mode=ParseMode.HTML,
        reply_markup=kb,
    )
    return ConversationHandler.END


async def adm_start_add_variant(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    query = update.callback_query
    if not query or not query.data:
        return ConversationHandler.END

    config: Config = context.bot_data["config"]
    if not is_admin(update.effective_user.id if update.effective_user else None, config):
        await query.answer("⛔ Доступ запрещён.", show_alert=True)
        return ConversationHandler.END

    await query.answer()
    product_id = int(query.data.replace("adm_vadd_", ""))
    context.user_data["adm_vadd"] = {"product_id": product_id}

    await query.edit_message_text(
        "🎨 Введите <b>цвет</b> новой вариации (например, <code>Пепельный</code>):",
        parse_mode=ParseMode.HTML,
        reply_markup=_cancel_kb(),
    )
    return ADM_VADD_COLOR


async def adm_vadd_color(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message or not update.message.text:
        return ADM_VADD_COLOR
    if not is_admin(update.effective_user.id if update.effective_user else None, context.bot_data["config"]):
        return ConversationHandler.END

    color = update.message.text.strip()
    if len(color) < 2 or len(color) > 30:
        await update.message.reply_text("Название цвета от 2 до 30 символов:")
        return ADM_VADD_COLOR

    context.user_data["adm_vadd"]["color"] = color
    size_buttons = [
        [InlineKeyboardButton(sz, callback_data=f"adm_vqsize_{sz}") for sz in QUICK_SIZES[:3]],
        [InlineKeyboardButton(sz, callback_data=f"adm_vqsize_{sz}") for sz in QUICK_SIZES[3:]],
        [InlineKeyboardButton("✖️ Отмена", callback_data="adm_flow_cancel")],
    ]
    await update.message.reply_text(
        "📏 Выберите <b>размер</b> кнопкой или введите текстом:",
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(size_buttons),
    )
    return ADM_VADD_SIZE


async def adm_vadd_size(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not is_admin(update.effective_user.id if update.effective_user else None, context.bot_data["config"]):
        return ConversationHandler.END

    if update.callback_query and update.callback_query.data.startswith("adm_vqsize_"):
        await update.callback_query.answer()
        size = update.callback_query.data.replace("adm_vqsize_", "")
        context.user_data["adm_vadd"]["size"] = size
        await update.callback_query.edit_message_text(
            f"Размер: <b>{escape_html(size)}</b>\n\nВведите <b>остаток</b> (целое число):",
            parse_mode=ParseMode.HTML,
            reply_markup=_cancel_kb(),
        )
        return ADM_VADD_STOCK

    if update.message and update.message.text:
        size = update.message.text.strip()
        if len(size) < 1 or len(size) > 15:
            await update.message.reply_text("Размер от 1 до 15 символов:")
            return ADM_VADD_SIZE
        context.user_data["adm_vadd"]["size"] = size
        await update.message.reply_text(
            f"Размер: <b>{escape_html(size)}</b>\n\nВведите <b>остаток</b> (целое число):",
            parse_mode=ParseMode.HTML,
            reply_markup=_cancel_kb(),
        )
        return ADM_VADD_STOCK

    return ADM_VADD_SIZE


async def adm_vadd_stock(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message or not update.message.text:
        return ADM_VADD_STOCK
    if not is_admin(update.effective_user.id if update.effective_user else None, context.bot_data["config"]):
        return ConversationHandler.END

    raw = update.message.text.strip()
    if not raw.isdigit() or int(raw) < 0:
        await update.message.reply_text("Введите целое число от 0 и выше:")
        return ADM_VADD_STOCK

    vdata = context.user_data.pop("adm_vadd")
    db: Database = context.bot_data["db"]
    await db.add_or_update_variant(
        vdata["product_id"], vdata["color"], vdata["size"], int(raw)
    )

    text, kb = await _build_variants_list_view(db, vdata["product_id"])
    await update.message.reply_text(
        f"✅ Вариация сохранена!\n\n{text}",
        parse_mode=ParseMode.HTML,
        reply_markup=kb,
    )
    return ConversationHandler.END


async def adm_flow_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Отмена любого диалога в админке."""
    for key in ("adm_new_prod", "adm_edit", "adm_vset_id", "adm_vadd"):
        context.user_data.pop(key, None)

    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            "❌ Действие отменено.",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("🏠 В админку", callback_data="adm_home")]]
            ),
        )
    elif update.message:
        await update.message.reply_text("❌ Действие отменено.")
    return ConversationHandler.END


def build_admin_conversation_handler() -> ConversationHandler:
    """Собирает ConversationHandler для добавления/редактирования товаров и остатков."""
    return ConversationHandler(
        entry_points=[
            CallbackQueryHandler(adm_start_add_product, pattern="^adm_add_prod$"),
            CallbackQueryHandler(
                adm_start_edit_field, pattern="^adm_edit_(name|desc|price|photo)_"
            ),
            CallbackQueryHandler(adm_start_set_stock, pattern="^adm_vset_"),
            CallbackQueryHandler(adm_start_add_variant, pattern="^adm_vadd_"),
        ],
        states={
            ADM_ADD_CAT: [
                CallbackQueryHandler(adm_add_select_cat, pattern="^adm_newcat_"),
            ],
            ADM_ADD_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_add_name)],
            ADM_ADD_DESC: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_add_desc)],
            ADM_ADD_PRICE: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_add_price)],
            ADM_ADD_PHOTO: [
                CallbackQueryHandler(adm_add_photo, pattern="^adm_new_skip_photo$"),
                MessageHandler(filters.PHOTO | (filters.TEXT & ~filters.COMMAND), adm_add_photo),
            ],
            ADM_ADD_COLOR: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_add_color)],
            ADM_ADD_SIZE: [
                CallbackQueryHandler(adm_add_size, pattern="^adm_qsize_"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, adm_add_size),
            ],
            ADM_ADD_STOCK: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_add_stock)],
            ADM_EDIT_VALUE: [
                MessageHandler(
                    filters.PHOTO | (filters.TEXT & ~filters.COMMAND),
                    adm_receive_edit_value,
                )
            ],
            ADM_VAR_SET_STOCK: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, adm_receive_set_stock)
            ],
            ADM_VADD_COLOR: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_vadd_color)],
            ADM_VADD_SIZE: [
                CallbackQueryHandler(adm_vadd_size, pattern="^adm_vqsize_"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, adm_vadd_size),
            ],
            ADM_VADD_STOCK: [MessageHandler(filters.TEXT & ~filters.COMMAND, adm_vadd_stock)],
        },
        fallbacks=[
            CallbackQueryHandler(adm_flow_cancel, pattern="^adm_flow_cancel$"),
            CommandHandler("cancel", adm_flow_cancel),
        ],
        allow_reentry=True,
    )