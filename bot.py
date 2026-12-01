"""
Точка входа Telegram-бота NOIR Streetwear Store.
Этап 6: Панель администратора (статистика, товары, фото, остатки).
"""

import logging

from telegram import BotCommand, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from config import load_config
from database import Database
from handlers.admin import (
    admin_command,
    build_admin_conversation_handler,
    handle_admin_callbacks,
)
from handlers.cart import handle_cart_callbacks, show_cart
from handlers.catalog import (
    handle_add_to_cart,
    handle_category_view,
    handle_product_callbacks,
    show_categories,
)
from handlers.checkout import (
    build_checkout_conversation_handler,
    handle_order_details,
    show_my_orders,
)
from handlers.common import (
    about_brand,
    help_command,
    start_command,
    unknown_text,
)
from keyboards import BTN_ABOUT, BTN_CART, BTN_CATALOG, BTN_ORDERS

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logging.getLogger("httpx").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)


async def post_init(application: Application) -> None:
    """Инициализация базы данных, демо-товаров и меню команд при старте бота."""
    db: Database = application.bot_data["db"]
    await db.init_db()
    await db.seed_demo_data()

    categories = await db.get_categories()
    total_products = sum(cat["product_count"] for cat in categories)
    logger.info(
        "База данных SQLite готова (категорий: %s, активных товаров: %s).",
        len(categories),
        total_products,
    )

    await application.bot.set_my_commands(
        [
            BotCommand("start", "Главное меню NOIR"),
            BotCommand("help", "Справка по магазину"),
        ]
    )
    me = await application.bot.get_me()
    logger.info("Бот запущен в Telegram: @%s", me.username)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Глобальный обработчик ошибок."""
    logger.error("Ошибка при обработке обновления:", exc_info=context.error)

    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(
                "◼️ Произошла техническая ошибка. Попробуйте повторить действие чуть позже."
            )
        except Exception as send_err:
            logger.error("Не удалось отправить сообщение об ошибке: %s", send_err)


def main() -> None:
    """Сборка и запуск бота."""
    config = load_config()
    db = Database(config.db_path)

    application = (
        Application.builder()
        .token(config.bot_token)
        .post_init(post_init)
        .build()
    )

    application.bot_data["config"] = config
    application.bot_data["db"] = db

    # Диалоги (обязательно до общих обработчиков)
    application.add_handler(build_checkout_conversation_handler())
    application.add_handler(build_admin_conversation_handler())

    # Базовые команды
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("admin", admin_command))

    # Кнопки главного меню
    application.add_handler(MessageHandler(filters.Text([BTN_CATALOG]), show_categories))
    application.add_handler(MessageHandler(filters.Text([BTN_CART]), show_cart))
    application.add_handler(MessageHandler(filters.Text([BTN_ORDERS]), show_my_orders))
    application.add_handler(MessageHandler(filters.Text([BTN_ABOUT]), about_brand))

    # Inline-навигация по каталогу и добавление в корзину
    application.add_handler(CallbackQueryHandler(show_categories, pattern="^open_catalog$"))
    application.add_handler(CallbackQueryHandler(handle_category_view, pattern="^cat_"))
    application.add_handler(CallbackQueryHandler(handle_product_callbacks, pattern="^prod_"))
    application.add_handler(CallbackQueryHandler(handle_add_to_cart, pattern="^cart_add_"))

    # Inline-управление корзиной
    application.add_handler(CallbackQueryHandler(show_cart, pattern="^open_cart$"))
    application.add_handler(
        CallbackQueryHandler(
            handle_cart_callbacks, pattern="^cart_(inc|dec|del|clear|noop)"
        )
    )

    # История заказов
    application.add_handler(CallbackQueryHandler(show_my_orders, pattern="^open_orders$"))
    application.add_handler(CallbackQueryHandler(handle_order_details, pattern="^ord_view_"))

    # Навигация по админке
    application.add_handler(CallbackQueryHandler(handle_admin_callbacks, pattern="^adm_"))

    # Любой другой текст
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, unknown_text)
    )

    application.add_error_handler(error_handler)

    logger.info("Запуск %s %s...", config.store_name, config.store_subtitle)
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    try:
        main()
    except ValueError as config_err:
        logger.critical("Ошибка конфигурации: %s", config_err)
    except Exception as fatal_err:
        logger.critical("Критическая ошибка запуска: %s", fatal_err)