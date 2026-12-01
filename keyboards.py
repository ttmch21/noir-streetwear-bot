"""
Клавиатуры магазина NOIR: главное меню, каталог и корзина.
"""

from typing import Optional

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from utils import format_price

BTN_CATALOG = "🖤 Каталог"
BTN_CART = "🛒 Корзина"
BTN_ORDERS = "📦 Мои заказы"
BTN_ABOUT = "ℹ️ О бренде"


def get_main_menu_keyboard() -> ReplyKeyboardMarkup:
    """Главное меню покупателя в нижней части экрана."""
    keyboard = [
        [KeyboardButton(BTN_CATALOG), KeyboardButton(BTN_CART)],
        [KeyboardButton(BTN_ORDERS), KeyboardButton(BTN_ABOUT)],
    ]
    return ReplyKeyboardMarkup(
        keyboard=keyboard,
        resize_keyboard=True,
        input_field_placeholder="NOIR · Выберите раздел...",
    )


def get_welcome_inline_keyboard() -> InlineKeyboardMarkup:
    """Быстрая кнопка перехода в каталог под приветствием."""
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("🖤 Открыть каталог", callback_data="open_catalog")]]
    )


def get_categories_keyboard(categories: list[dict]) -> InlineKeyboardMarkup:
    """Кнопки категорий каталога по 2 в ряд."""
    buttons = []
    row = []
    for cat in categories:
        label = f"{cat['name']} ({cat['product_count']})"
        row.append(InlineKeyboardButton(label, callback_data=f"cat_view_{cat['id']}"))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)

    return InlineKeyboardMarkup(buttons)


def get_category_products_keyboard(
    products: list[dict], currency: str = "₪"
) -> InlineKeyboardMarkup:
    """Список товаров внутри выбранной категории."""
    buttons = []
    for prod in products:
        if prod["total_stock"] > 0:
            label = f"{prod['name']} · {format_price(prod['price'], currency)}"
        else:
            label = f"{prod['name']} · Нет в наличии"
        buttons.append(
            [InlineKeyboardButton(label, callback_data=f"prod_view_{prod['id']}")]
        )

    buttons.append([InlineKeyboardButton("← Все категории", callback_data="cat_list")])
    return InlineKeyboardMarkup(buttons)


def get_product_card_keyboard(
    product: dict,
    colors: list[str],
    selected_color_idx: int,
    variants_for_color: list[dict],
    selected_variant: Optional[dict],
    currency: str = "₪",
) -> InlineKeyboardMarkup:
    """Клавиатура карточки товара: выбор цвета, размера и добавление в корзину."""
    buttons = []

    color_row = []
    for idx, color_name in enumerate(colors):
        prefix = "● " if idx == selected_color_idx else ""
        color_row.append(
            InlineKeyboardButton(
                f"{prefix}{color_name}",
                callback_data=f"prod_col_{product['id']}_{idx}",
            )
        )
        if len(color_row) == 3:
            buttons.append(color_row)
            color_row = []
    if color_row:
        buttons.append(color_row)

    size_row = []
    for var in variants_for_color:
        is_selected = selected_variant and var["id"] == selected_variant["id"]
        if var["stock"] > 0:
            mark = "✓ " if is_selected else ""
            label = f"{mark}{var['size']} ({var['stock']})"
            cb = f"prod_var_{var['id']}"
        else:
            label = f"✕ {var['size']}"
            cb = f"prod_oos_{var['id']}"

        size_row.append(InlineKeyboardButton(label, callback_data=cb))
        if len(size_row) == 3:
            buttons.append(size_row)
            size_row = []
    if size_row:
        buttons.append(size_row)

    if selected_variant and selected_variant["stock"] > 0:
        buttons.append(
            [
                InlineKeyboardButton(
                    f"🛒 Добавить в корзину · {format_price(product['price'], currency)}",
                    callback_data=f"cart_add_{selected_variant['id']}",
                )
            ]
        )

    buttons.append(
        [
            InlineKeyboardButton(
                "← Назад к товарам",
                callback_data=f"cat_view_{product['category_id']}",
            ),
            InlineKeyboardButton("🛒 Корзина", callback_data="open_cart"),
        ]
    )
    return InlineKeyboardMarkup(buttons)


def get_added_to_cart_keyboard(category_id: int) -> InlineKeyboardMarkup:
    """Кнопки сразу после успешного добавления товара в корзину."""
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🛒 Перейти в корзину", callback_data="open_cart")],
            [
                InlineKeyboardButton(
                    "← Вернуться в категорию", callback_data=f"cat_view_{category_id}"
                ),
                InlineKeyboardButton("🖤 Все категории", callback_data="cat_list"),
            ],
        ]
    )


def get_empty_cart_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура для пустой корзины."""
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("🖤 Перейти в каталог", callback_data="open_catalog")]]
    )


def get_cart_keyboard(
    items: list[dict], total_amount: int, currency: str = "₪"
) -> InlineKeyboardMarkup:
    """Клавиатура корзины с управлением количеством каждой позиции."""
    buttons = []

    for idx, item in enumerate(items, start=1):
        line_sum = format_price(item["price"] * item["quantity"], currency)
        title = f"{idx}. {item['product_name']} ({item['size']}) · {line_sum}"
        buttons.append(
            [
                InlineKeyboardButton(
                    title,
                    callback_data=f"prod_view_{item['product_id']}",
                )
            ]
        )
        buttons.append(
            [
                InlineKeyboardButton("➖", callback_data=f"cart_dec_{item['variant_id']}"),
                InlineKeyboardButton(
                    f"{item['quantity']} шт.", callback_data="cart_noop"
                ),
                InlineKeyboardButton("➕", callback_data=f"cart_inc_{item['variant_id']}"),
                InlineKeyboardButton(
                    "🗑 Удалить", callback_data=f"cart_del_{item['variant_id']}"
                ),
            ]
        )

    buttons.append(
        [
            InlineKeyboardButton(
                f"✅ Оформить заказ · {format_price(total_amount, currency)}",
                callback_data="start_checkout",
            )
        ]
    )
    buttons.append(
        [
            InlineKeyboardButton("🧹 Очистить", callback_data="cart_clear"),
            InlineKeyboardButton("🖤 В каталог", callback_data="open_catalog"),
        ]
    )
    return InlineKeyboardMarkup(buttons)