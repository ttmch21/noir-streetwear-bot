"""
Оформление демонстрационного заказа (ConversationHandler)
и просмотр истории заказов покупателя.
"""

from datetime import datetime
import logging

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    Update,
)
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

from config import Config
from database import Database
from handlers.cart import show_cart
from handlers.catalog import show_categories
from handlers.common import about_brand, help_command, start_command
from keyboards import (
    BTN_ABOUT,
    BTN_CART,
    BTN_CATALOG,
    BTN_ORDERS,
    get_main_menu_keyboard,
)
from utils import escape_html, format_order_status, format_price, validate_phone

logger = logging.getLogger(__name__)

# Состояния оформления заказа
(
    CHK_SAVED_DATA,
    CHK_NAME,
    CHK_PHONE,
    CHK_ADDRESS,
    CHK_CONFIRM,
) = range(5)


def _format_created_at(iso_str: str) -> str:
    try:
        return datetime.fromisoformat(iso_str).strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return iso_str


async def start_checkout(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Точка входа в оформление заказа из корзины."""
    query = update.callback_query
    if not query or not update.effective_user:
        return ConversationHandler.END

    await query.answer()
    db: Database = context.bot_data["db"]
    user = update.effective_user

    items, warnings = await db.sync_and_get_cart(user.id)
    if warnings:
        warning_text = "\n".join(escape_html(w) for w in warnings)
        await query.edit_message_text(
            f"⚠️ <b>Корзина обновилась по наличию:</b>\n{warning_text}\n\n"
            "Пожалуйста, проверьте корзину перед оформлением.",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("🛒 Открыть корзину", callback_data="open_cart")]]
            ),
        )
        return ConversationHandler.END

    if not items:
        await query.edit_message_text(
            "🛒 Ваша корзина пуста. Добавьте товары из каталога.",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("🖤 Открыть каталог", callback_data="open_catalog")]]
            ),
        )
        return ConversationHandler.END

    context.user_data["checkout"] = {}
    saved_user = await db.get_user(user.id)

    # Если у клиента уже есть сохранённые контакты и адрес — предлагаем быструю подстановку
    if saved_user and saved_user.get("phone") and saved_user.get("address"):
        context.user_data["checkout"]["saved"] = {
            "name": saved_user["full_name"],
            "phone": saved_user["phone"],
            "address": saved_user["address"],
        }
        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "✅ Использовать сохранённые данные",
                        callback_data="chk_use_saved",
                    )
                ],
                [
                    InlineKeyboardButton(
                        "✏️ Ввести новые данные",
                        callback_data="chk_new_data",
                    )
                ],
                [InlineKeyboardButton("✖️ Отменить", callback_data="chk_cancel")],
            ]
        )
        await query.edit_message_text(
            "◼️ <b>Оформление заказа</b>\n\n"
            "<blockquote>"
            f"👤 <b>Имя:</b> {escape_html(saved_user['full_name'])}\n"
            f"📱 <b>Телефон:</b> <code>{escape_html(saved_user['phone'])}</code>\n"
            f"📍 <b>Адрес:</b> {escape_html(saved_user['address'])}"
            "</blockquote>\n"
            "Использовать эти данные для доставки?",
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
        )
        return CHK_SAVED_DATA

    return await _ask_name(query, user)


async def _ask_name(query, user) -> int:
    """Просит указать имя получателя."""
    buttons = []
    if user and user.first_name:
        buttons.append(
            [
                InlineKeyboardButton(
                    f"Использовать имя «{user.first_name}»",
                    callback_data="chk_name_profile",
                )
            ]
        )
    buttons.append([InlineKeyboardButton("✖️ Отменить", callback_data="chk_cancel")])

    await query.edit_message_text(
        "◼️ <b>Оформление заказа · Шаг 1 из 3</b>\n\n"
        "Введите <b>имя получателя</b> или выберите имя из профиля:",
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(buttons),
    )
    return CHK_NAME


async def handle_saved_data_choice(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Обрабатывает выбор: использовать сохранённые контакты или ввести заново."""
    query = update.callback_query
    if not query or not query.data:
        return CHK_SAVED_DATA

    await query.answer()
    checkout = context.user_data.get("checkout", {})

    if query.data == "chk_use_saved" and "saved" in checkout:
        saved = checkout["saved"]
        checkout["name"] = saved["name"]
        checkout["phone"] = saved["phone"]
        checkout["address"] = saved["address"]
        return await _show_order_summary(query.message, context, edit=True)

    return await _ask_name(query, update.effective_user)


async def enter_checkout_name(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Сохраняет имя получателя и запрашивает телефон."""
    checkout = context.user_data.setdefault("checkout", {})

    if update.callback_query:
        query = update.callback_query
        await query.answer()
        user = update.effective_user
        checkout["name"] = user.first_name if user and user.first_name else "Покупатель"
        target_msg = query.message
    elif update.message and update.message.text:
        name = update.message.text.strip()
        if len(name) < 2 or len(name) > 60:
            await update.message.reply_text(
                "Пожалуйста, введите корректное имя (от 2 до 60 символов):"
            )
            return CHK_NAME
        checkout["name"] = name
        target_msg = update.message
    else:
        return CHK_NAME

    phone_keyboard = ReplyKeyboardMarkup(
        [
            [KeyboardButton("📱 Отправить мой номер телефона", request_contact=True)],
            [KeyboardButton("✖️ Отменить оформление")],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )

    if target_msg:
        await target_msg.reply_text(
            "◼️ <b>Оформление заказа · Шаг 2 из 3</b>\n\n"
            f"Получатель: <b>{escape_html(checkout['name'])}</b>\n"
            "Отправьте <b>номер телефона</b> сообщением или нажмите кнопку ниже:",
            parse_mode=ParseMode.HTML,
            reply_markup=phone_keyboard,
        )
    return CHK_PHONE


async def enter_checkout_phone(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Проверяет телефон и запрашивает адрес доставки."""
    if not update.message:
        return CHK_PHONE

    if update.message.contact:
        raw_phone = update.message.contact.phone_number
        if not raw_phone.startswith("+"):
            raw_phone = f"+{raw_phone}"
        phone = raw_phone
    elif update.message.text:
        raw_text = update.message.text.strip()
        if raw_text == "✖️ Отменить оформление":
            return await cancel_checkout(update, context)

        phone = validate_phone(raw_text)
        if not phone:
            await update.message.reply_text(
                "Не похоже на корректный номер телефона 😔\n"
                "Введите номер (например, <code>+972 50 123-4567</code>) "
                "или нажмите кнопку отправки контакта.",
                parse_mode=ParseMode.HTML,
            )
            return CHK_PHONE
    else:
        return CHK_PHONE

    context.user_data.setdefault("checkout", {})["phone"] = phone

    await update.message.reply_text(
        "◼️ <b>Оформление заказа · Шаг 3 из 3</b>\n\n"
        "Введите <b>адрес доставки</b> (город, улица, дом, квартира):",
        parse_mode=ParseMode.HTML,
        reply_markup=get_main_menu_keyboard(),
    )
    return CHK_ADDRESS


async def enter_checkout_address(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int:
    """Сохраняет адрес доставки и показывает итоговую карточку заказа."""
    if not update.message or not update.message.text:
        return CHK_ADDRESS

    address = update.message.text.strip()
    if len(address) < 5 or len(address) > 200:
        await update.message.reply_text(
            "Пожалуйста, укажите более подробный адрес (от 5 до 200 символов):"
        )
        return CHK_ADDRESS

    context.user_data.setdefault("checkout", {})["address"] = address
    return await _show_order_summary(update.message, context, edit=False)


async def _show_order_summary(
    message, context: ContextTypes.DEFAULT_TYPE, edit: bool
) -> int:
    """Отображает финальную проверку заказа перед подтверждением."""
    db: Database = context.bot_data["db"]
    config: Config = context.bot_data["config"]
    user_id = message.chat.id
    checkout = context.user_data.get("checkout", {})

    items, _ = await db.sync_and_get_cart(user_id)
    if not items:
        text = "🛒 Корзина оказалась пуста. Добавьте товары из каталога."
        if edit:
            await message.edit_text(text)
        else:
            await message.reply_text(text, reply_markup=get_main_menu_keyboard())
        return ConversationHandler.END

    lines = ["◼️ <b>Подтверждение заказа</b>\n"]
    total = 0
    for idx, item in enumerate(items, start=1):
        line_sum = item["price"] * item["quantity"]
        total += line_sum
        lines.append(
            f"{idx}. <b>{escape_html(item['product_name'])}</b> "
            f"({escape_html(item['color'])}, {escape_html(item['size'])}) "
            f"× {item['quantity']} = <code>{format_price(line_sum, config.currency)}</code>"
        )

    lines.append(
        "\n<blockquote>"
        f"👤 <b>Получатель:</b> {escape_html(checkout['name'])}\n"
        f"📱 <b>Телефон:</b> <code>{escape_html(checkout['phone'])}</code>\n"
        f"📍 <b>Адрес:</b> {escape_html(checkout['address'])}\n"
        f"💳 <b>К оплате:</b> <code>{format_price(total, config.currency)}</code>"
        "</blockquote>\n"
        "ℹ️ <i>Демонстрационный заказ: реальная оплата не списывается.</i>"
    )

    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✅ Подтвердить заказ", callback_data="chk_confirm")],
            [InlineKeyboardButton("✖️ Отменить", callback_data="chk_cancel")],
        ]
    )

    text = "\n".join(lines)
    if edit:
        await message.edit_text(text=text, parse_mode=ParseMode.HTML, reply_markup=keyboard)
    else:
        await message.reply_text(text=text, parse_mode=ParseMode.HTML, reply_markup=keyboard)

    return CHK_CONFIRM


async def confirm_order(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Атомарно создаёт заказ, списывает остатки и уведомляет администратора."""
    query = update.callback_query
    if not query or not update.effective_user:
        return ConversationHandler.END

    await query.answer()
    db: Database = context.bot_data["db"]
    config: Config = context.bot_data["config"]
    user = update.effective_user
    checkout = context.user_data.get("checkout", {})

    if not checkout.get("name") or not checkout.get("phone") or not checkout.get("address"):
        await query.edit_message_text("Сессия оформления устарела. Откройте корзину заново.")
        return ConversationHandler.END

    success, order_data, err_msg = await db.create_order_from_cart(
        user_id=user.id,
        customer_name=checkout["name"],
        customer_phone=checkout["phone"],
        delivery_address=checkout["address"],
    )

    if not success or not order_data:
        await query.edit_message_text(
            f"❌ <b>Не удалось оформить заказ</b>\n\n{escape_html(err_msg)}",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("🛒 Вернуться в корзину", callback_data="open_cart")]]
            ),
        )
        context.user_data.pop("checkout", None)
        return ConversationHandler.END

    order_number = order_data["order_number"]
    total_str = format_price(order_data["total_amount"], config.currency)

    await query.edit_message_text(
        f"🎉 <b>Заказ {escape_html(order_number)} оформлен!</b>\n\n"
        "<blockquote>"
        f"Статус: <b>{format_order_status('new')}</b>\n"
        f"Сумма заказа: <code>{total_str}</code>\n"
        f"Адрес доставки: {escape_html(checkout['address'])}"
        "</blockquote>\n"
        "Отслеживать статус заказа можно в разделе <b>«📦 Мои заказы»</b>.",
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(
            [[InlineKeyboardButton("📦 Мои заказы", callback_data="open_orders")]]
        ),
    )

    # Уведомление администратору о новом заказе
    if config.admin_id:
        items_lines = "\n".join(
            f"• {escape_html(i['product_name'])} ({escape_html(i['color'])}, {escape_html(i['size'])}) × {i['quantity']}"
            for i in order_data["items"]
        )
        username_str = f" (@{escape_html(user.username)})" if user.username else ""
        try:
            await context.bot.send_message(
                chat_id=config.admin_id,
                text=(
                    f"🔔 <b>Новый заказ {escape_html(order_number)}!</b>\n\n"
                    f"{items_lines}\n\n"
                    "<blockquote>"
                    f"💳 <b>Сумма:</b> <code>{total_str}</code>\n"
                    f"👤 <b>Клиент:</b> {escape_html(checkout['name'])}{username_str}\n"
                    f"📱 <b>Телефон:</b> <code>{escape_html(checkout['phone'])}</code>\n"
                    f"📍 <b>Адрес:</b> {escape_html(checkout['address'])}"
                    "</blockquote>"
                ),
                parse_mode=ParseMode.HTML,
            )
        except Exception as notify_err:
            logger.warning("Не удалось уведомить админа о новом заказе: %s", notify_err)

    context.user_data.pop("checkout", None)
    return ConversationHandler.END


async def cancel_checkout(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Отмена оформления заказа."""
    context.user_data.pop("checkout", None)
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            "❌ Оформление заказа отменено. Товары остались в вашей корзине."
        )
    elif update.message:
        await update.message.reply_text(
            "❌ Оформление заказа отменено. Товары остались в вашей корзине.",
            reply_markup=get_main_menu_keyboard(),
        )
    return ConversationHandler.END


async def _exit_and_run(
    update: Update, context: ContextTypes.DEFAULT_TYPE, handler_func
) -> int:
    context.user_data.pop("checkout", None)
    await handler_func(update, context)
    return ConversationHandler.END


async def fb_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await _exit_and_run(update, context, start_command)


async def fb_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await _exit_and_run(update, context, help_command)


async def fb_catalog(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await _exit_and_run(update, context, show_categories)


async def fb_cart(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await _exit_and_run(update, context, show_cart)


async def fb_about(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await _exit_and_run(update, context, about_brand)


async def fb_orders(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await _exit_and_run(update, context, show_my_orders)


def build_checkout_conversation_handler() -> ConversationHandler:
    """Собирает ConversationHandler для оформления заказа."""
    menu_buttons = filters.Text([BTN_CATALOG, BTN_CART, BTN_ORDERS, BTN_ABOUT])

    return ConversationHandler(
        entry_points=[
            CallbackQueryHandler(start_checkout, pattern="^start_checkout$"),
        ],
        states={
            CHK_SAVED_DATA: [
                CallbackQueryHandler(
                    handle_saved_data_choice, pattern="^chk_(use_saved|new_data)$"
                ),
            ],
            CHK_NAME: [
                CallbackQueryHandler(enter_checkout_name, pattern="^chk_name_profile$"),
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND & ~menu_buttons,
                    enter_checkout_name,
                ),
            ],
            CHK_PHONE: [
                MessageHandler(filters.CONTACT, enter_checkout_phone),
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND & ~menu_buttons,
                    enter_checkout_phone,
                ),
            ],
            CHK_ADDRESS: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND & ~menu_buttons,
                    enter_checkout_address,
                ),
            ],
            CHK_CONFIRM: [
                CallbackQueryHandler(confirm_order, pattern="^chk_confirm$"),
            ],
        },
        fallbacks=[
            CallbackQueryHandler(cancel_checkout, pattern="^chk_cancel$"),
            CommandHandler("start", fb_start),
            CommandHandler("help", fb_help),
            CommandHandler("cancel", cancel_checkout),
            MessageHandler(filters.Text([BTN_CATALOG]), fb_catalog),
            MessageHandler(filters.Text([BTN_CART]), fb_cart),
            MessageHandler(filters.Text([BTN_ORDERS]), fb_orders),
            MessageHandler(filters.Text([BTN_ABOUT]), fb_about),
        ],
        allow_reentry=True,
    )


# ==================== ИСТОРИЯ ЗАКАЗОВ ПОКУПАТЕЛЯ ====================


async def show_my_orders(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Показывает список заказов текущего пользователя."""
    if not update.effective_user:
        return

    if update.callback_query:
        await update.callback_query.answer()

    db: Database = context.bot_data["db"]
    config: Config = context.bot_data["config"]
    orders = await db.get_user_orders(update.effective_user.id)

    if not orders:
        text = (
            "📦 <b>Мои заказы</b>\n\n"
            "<blockquote>У вас пока нет оформленных заказов.</blockquote>"
        )
        keyboard = InlineKeyboardMarkup(
            [[InlineKeyboardButton("🖤 Перейти в каталог", callback_data="open_catalog")]]
        )
    else:
        lines = ["📦 <b>История ваших заказов</b>\n"]
        buttons = []
        for ord_row in orders:
            status_str = format_order_status(ord_row["status"])
            total_str = format_price(ord_row["total_amount"], config.currency)
            date_str = _format_created_at(ord_row["created_at"])

            lines.append(
                f"• <b>{escape_html(ord_row['order_number'])}</b> ({date_str}) — "
                f"<code>{total_str}</code> · {status_str}"
            )
            buttons.append(
                [
                    InlineKeyboardButton(
                        f"{ord_row['order_number']} · {total_str} · {status_str}",
                        callback_data=f"ord_view_{ord_row['id']}",
                    )
                ]
            )
        lines.append("\n👇 <i>Нажмите на заказ, чтобы посмотреть подробности:</i>")
        text = "\n".join(lines)
        keyboard = InlineKeyboardMarkup(buttons)

    if update.callback_query:
        try:
            await update.callback_query.edit_message_text(
                text=text,
                parse_mode=ParseMode.HTML,
                reply_markup=keyboard,
            )
        except BadRequest as err:
            if "Message is not modified" not in str(err):
                logger.warning("Ошибка обновления истории заказов: %s", err)
    elif update.message:
        await update.message.reply_text(
            text=text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
        )


async def handle_order_details(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Показывает подробную карточку выбранного заказа пользователя."""
    query = update.callback_query
    if not query or not query.data or not update.effective_user:
        return

    await query.answer()
    order_id = int(query.data.replace("ord_view_", ""))

    db: Database = context.bot_data["db"]
    config: Config = context.bot_data["config"]
    order = await db.get_order_details(order_id, user_id=update.effective_user.id)

    if not order:
        await query.edit_message_text("Заказ не найден.")
        return

    items_lines = []
    for idx, item in enumerate(order["items"], start=1):
        line_sum = format_price(item["unit_price"] * item["quantity"], config.currency)
        items_lines.append(
            f"{idx}. <b>{escape_html(item['product_name'])}</b> "
            f"({escape_html(item['color'])}, {escape_html(item['size'])}) "
            f"× {item['quantity']} = <code>{line_sum}</code>"
        )

    text = (
        f"📦 <b>Заказ {escape_html(order['order_number'])}</b>\n"
        f"📅 <i>Оформлен: {_format_created_at(order['created_at'])}</i>\n"
        f"📌 Статус: <b>{format_order_status(order['status'])}</b>\n\n"
        + "\n".join(items_lines)
        + "\n\n<blockquote>"
        f"👤 <b>Получатель:</b> {escape_html(order['customer_name'])}\n"
        f"📱 <b>Телефон:</b> <code>{escape_html(order['customer_phone'])}</code>\n"
        f"📍 <b>Адрес:</b> {escape_html(order['delivery_address'])}\n"
        f"💳 <b>Итого:</b> <code>{format_price(order['total_amount'], config.currency)}</code>"
        "</blockquote>"
    )

    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton("← Все мои заказы", callback_data="open_orders")]]
    )
    await query.edit_message_text(
        text=text,
        parse_mode=ParseMode.HTML,
        reply_markup=keyboard,
    )