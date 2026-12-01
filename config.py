"""
Конфигурация бота NOIR Streetwear Store:
загрузка секретов из .env и базовые настройки магазина.
"""

import os
from dataclasses import dataclass
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

# Названия и отображение статусов заказов
ORDER_STATUS_LABELS: dict[str, str] = {
    "new": "🆕 Новый",
    "processing": "⚙️ В обработке",
    "shipped": "🚚 Отправлен",
    "delivered": "✅ Доставлен",
    "cancelled": "❌ Отменён",
}

# Стартовые категории магазина
DEFAULT_CATEGORIES: tuple[str, ...] = (
    "Футболки",
    "Худи",
    "Брюки",
    "Аксессуары",
)


@dataclass(frozen=True)
class Config:
    bot_token: str
    admin_id: Optional[int]
    db_path: str = "noir_store.db"
    store_name: str = "NOIR"
    store_subtitle: str = "Streetwear Store"
    currency: str = "₪"


def load_config() -> Config:
    """Загружает и проверяет обязательные настройки из .env."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token or token == "your_telegram_bot_token_here":
        raise ValueError(
            "TELEGRAM_BOT_TOKEN не задан! Проверь локальный файл .env."
        )

    admin_raw = os.getenv("ADMIN_ID", "").strip()
    admin_id: Optional[int] = None
    if admin_raw:
        if not admin_raw.isdigit():
            raise ValueError("ADMIN_ID в .env должен содержать только цифры.")
        admin_id = int(admin_raw)

    return Config(bot_token=token, admin_id=admin_id)