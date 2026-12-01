"""
Вспомогательные функции для всего проекта.
"""

import html
import re
from typing import Optional

from config import ORDER_STATUS_LABELS, Config


def escape_html(value: Optional[str]) -> str:
    """Экранирует спецсимволы HTML (<, >, &), чтобы не ломалась разметка Telegram."""
    if not value:
        return ""
    return html.escape(str(value))


def format_price(amount: int, currency: str = "₪") -> str:
    """Форматирует цену в шекелях с разделителями тысяч: 1 250 ₪."""
    formatted_number = f"{amount:,}".replace(",", " ")
    return f"{formatted_number} {currency}"


def format_order_status(status_key: str) -> str:
    """Преобразует код статуса из БД в красивый читаемый вид."""
    return ORDER_STATUS_LABELS.get(status_key, status_key)


def is_admin(user_id: Optional[int], config: Config) -> bool:
    """Проверяет, имеет ли пользователь права администратора."""
    if user_id is None or config.admin_id is None:
        return False
    return user_id == config.admin_id


def validate_phone(raw_phone: str) -> Optional[str]:
    """
    Проверяет номер телефона: должно быть от 9 до 15 цифр.
    Возвращает очищенную строку или None, если формат неверный.
    """
    cleaned = raw_phone.strip()
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) < 9 or len(digits) > 15:
        return None
    return cleaned