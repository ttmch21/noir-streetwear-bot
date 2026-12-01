"""
Асинхронный слой работы с базой данных SQLite (aiosqlite) для магазина NOIR.
Управляет пользователями, каталогом, вариациями товаров, корзиной и заказами.
"""

from datetime import datetime
from typing import Optional

import aiosqlite

from config import DEFAULT_CATEGORIES


class Database:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path

    async def init_db(self) -> None:
        """Создаёт таблицы, ограничения целостности и индексы, если их ещё нет."""
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute("PRAGMA foreign_keys = ON;")

            # 1. Покупатели
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    telegram_id INTEGER PRIMARY KEY,
                    username TEXT,
                    full_name TEXT NOT NULL,
                    phone TEXT,
                    address TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )

            # 2. Категории товаров
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS categories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE NOT NULL,
                    sort_order INTEGER NOT NULL DEFAULT 0
                );
                """
            )

            # 3. Карточки товаров
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL,
                    price INTEGER NOT NULL CHECK (price > 0),
                    photo_file_id TEXT,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (category_id) REFERENCES categories (id)
                );
                """
            )

            # 4. Вариации товаров (цвет + размер + остаток)
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS product_variants (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id INTEGER NOT NULL,
                    color TEXT NOT NULL,
                    size TEXT NOT NULL,
                    stock INTEGER NOT NULL DEFAULT 0 CHECK (stock >= 0),
                    UNIQUE (product_id, color, size),
                    FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE CASCADE
                );
                """
            )

            # 5. Корзины покупателей (изолированы по user_id)
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cart_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    variant_id INTEGER NOT NULL,
                    quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0),
                    updated_at TEXT NOT NULL,
                    UNIQUE (user_id, variant_id),
                    FOREIGN KEY (user_id) REFERENCES users (telegram_id),
                    FOREIGN KEY (variant_id) REFERENCES product_variants (id) ON DELETE CASCADE
                );
                """
            )

            # 6. Заказы
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS orders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    order_number TEXT UNIQUE NOT NULL,
                    user_id INTEGER NOT NULL,
                    customer_name TEXT NOT NULL,
                    customer_phone TEXT NOT NULL,
                    delivery_address TEXT NOT NULL,
                    total_amount INTEGER NOT NULL CHECK (total_amount >= 0),
                    status TEXT NOT NULL DEFAULT 'new',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users (telegram_id)
                );
                """
            )

            # 7. Позиции заказа (снимок названия, цены, цвета и размера на момент покупки)
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS order_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    order_id INTEGER NOT NULL,
                    product_id INTEGER,
                    variant_id INTEGER,
                    product_name TEXT NOT NULL,
                    color TEXT NOT NULL,
                    size TEXT NOT NULL,
                    unit_price INTEGER NOT NULL,
                    quantity INTEGER NOT NULL CHECK (quantity > 0),
                    FOREIGN KEY (order_id) REFERENCES orders (id) ON DELETE CASCADE,
                    FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE SET NULL,
                    FOREIGN KEY (variant_id) REFERENCES product_variants (id) ON DELETE SET NULL
                );
                """
            )

            await conn.commit()

    async def seed_demo_data(self) -> None:
        """
        Наполняет магазин категориями и стартовыми товарами NOIR,
        если таблица категорий ещё пуста.
        """
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute("PRAGMA foreign_keys = ON;")

            cursor = await conn.execute("SELECT COUNT(*) FROM categories;")
            count = (await cursor.fetchone())[0]
            if count > 0:
                return

            # Создаём категории
            category_ids: dict[str, int] = {}
            for idx, cat_name in enumerate(DEFAULT_CATEGORIES, start=1):
                cur = await conn.execute(
                    "INSERT INTO categories (name, sort_order) VALUES (?, ?);",
                    (cat_name, idx),
                )
                category_ids[cat_name] = cur.lastrowid

            now = datetime.now().isoformat(timespec="seconds")

            # Демо-товары бренда NOIR (цены в шекелях ₪)
            demo_products = [
                {
                    "category": "Футболки",
                    "name": "NOIR Heavy Boxy Tee",
                    "description": (
                        "Плотный премиальный хлопок 280 г/м², свободный крой boxy fit, "
                        "усиленный воротник и минималистичный принт на спине."
                    ),
                    "price": 210,
                    "variants": [
                        ("Чёрный", "S", 4),
                        ("Чёрный", "M", 6),
                        ("Чёрный", "L", 3),
                        ("Графит", "M", 5),
                        ("Графит", "L", 2),
                    ],
                },
                {
                    "category": "Футболки",
                    "name": "NOIR Acid Wash Oversize Tee",
                    "description": (
                        "Винтажная варёная текстура acid wash, спущенная линия плеча, "
                        "100% органический хлопок."
                    ),
                    "price": 240,
                    "variants": [
                        ("Угольный", "S", 3),
                        ("Угольный", "M", 4),
                        ("Угольный", "XL", 2),
                    ],
                },
                {
                    "category": "Худи",
                    "name": "NOIR Monochrome Oversize Hoodie",
                    "description": (
                        "Футер 3-нитка 460 г/м² без начёса, двойной глубокий капюшон, "
                        "объёмный силуэт и скрытые боковые карманы."
                    ),
                    "price": 420,
                    "variants": [
                        ("Чёрный", "M", 5),
                        ("Чёрный", "L", 4),
                        ("Чёрный", "XL", 2),
                        ("Пепельный", "S", 3),
                        ("Пепельный", "M", 3),
                    ],
                },
                {
                    "category": "Худи",
                    "name": "NOIR Zip Distressed Hoodie",
                    "description": (
                        "Укороченное зип-худи с металлической молнией YKK и лёгким "
                        "эффектом состаривания по швам."
                    ),
                    "price": 460,
                    "variants": [
                        ("Графит", "S", 2),
                        ("Графит", "M", 4),
                        ("Графит", "L", 1),
                    ],
                },
                {
                    "category": "Брюки",
                    "name": "NOIR Wide Cargo Pants",
                    "description": (
                        "Широкие брюки-карго из плотного рипстопа, утяжки снизу штанин "
                        "и 6 функциональных карманов."
                    ),
                    "price": 390,
                    "variants": [
                        ("Чёрный", "S", 3),
                        ("Чёрный", "M", 5),
                        ("Чёрный", "L", 4),
                        ("Олива", "M", 2),
                    ],
                },
                {
                    "category": "Аксессуары",
                    "name": "NOIR Technical Crossbody Bag",
                    "description": (
                        "Водоотталкивающий нейлон Cordura, металлическая пряжка fastex, "
                        "три отделения на влагозащитной молнии."
                    ),
                    "price": 180,
                    "variants": [
                        ("Чёрный", "One Size", 7),
                        ("Графит", "One Size", 4),
                    ],
                },
            ]

            for item in demo_products:
                cur_prod = await conn.execute(
                    """
                    INSERT INTO products (category_id, name, description, price, is_active, created_at)
                    VALUES (?, ?, ?, ?, 1, ?);
                    """,
                    (
                        category_ids[item["category"]],
                        item["name"],
                        item["description"],
                        item["price"],
                        now,
                    ),
                )
                product_id = cur_prod.lastrowid

                for color, size, stock in item["variants"]:
                    await conn.execute(
                        """
                        INSERT INTO product_variants (product_id, color, size, stock)
                        VALUES (?, ?, ?, ?);
                        """,
                        (product_id, color, size, stock),
                    )

            await conn.commit()

    # ==================== ПОЛЬЗОВАТЕЛИ ====================

    async def register_or_touch_user(
        self,
        telegram_id: int,
        username: Optional[str],
        full_name: str,
    ) -> None:
        """Регистрирует нового пользователя или обновляет его @username."""
        now = datetime.now().isoformat(timespec="seconds")
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute(
                """
                INSERT INTO users (telegram_id, username, full_name, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(telegram_id) DO UPDATE SET
                    username = excluded.username;
                """,
                (telegram_id, username, full_name, now),
            )
            await conn.commit()

    async def get_user(self, telegram_id: int) -> Optional[dict]:
        """Возвращает профиль пользователя или None."""
        async with aiosqlite.connect(self.db_path) as conn:
            conn.row_factory = aiosqlite.Row
            cursor = await conn.execute(
                "SELECT * FROM users WHERE telegram_id = ?;",
                (telegram_id,),
            )
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def update_user_checkout_info(
        self,
        telegram_id: int,
        full_name: str,
        phone: str,
        address: str,
    ) -> None:
        """Сохраняет имя, телефон и адрес доставки для будущих заказов."""
        now = datetime.now().isoformat(timespec="seconds")
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute(
                """
                INSERT INTO users (telegram_id, full_name, phone, address, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(telegram_id) DO UPDATE SET
                    full_name = excluded.full_name,
                    phone = excluded.phone,
                    address = excluded.address;
                """,
                (telegram_id, full_name, phone, address, now),
            )
            await conn.commit()

    # ==================== КАТАЛОГ И ТОВАРЫ ====================

    async def get_categories(self) -> list[dict]:
        """Возвращает категории и количество активных товаров в каждой."""
        async with aiosqlite.connect(self.db_path) as conn:
            conn.row_factory = aiosqlite.Row
            cursor = await conn.execute(
                """
                SELECT
                    c.id,
                    c.name,
                    c.sort_order,
                    COUNT(CASE WHEN p.is_active = 1 THEN 1 END) AS product_count
                FROM categories c
                LEFT JOIN products p ON c.id = p.category_id
                GROUP BY c.id
                ORDER BY c.sort_order, c.id;
                """
            )
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def get_products_by_category(
        self, category_id: int, only_active: bool = True
    ) -> list[dict]:
        """Возвращает товары выбранной категории вместе с суммарным остатком."""
        async with aiosqlite.connect(self.db_path) as conn:
            conn.row_factory = aiosqlite.Row
            active_filter = "AND p.is_active = 1" if only_active else ""
            cursor = await conn.execute(
                f"""
                SELECT
                    p.*,
                    COALESCE(SUM(v.stock), 0) AS total_stock
                FROM products p
                LEFT JOIN product_variants v ON p.id = v.product_id
                WHERE p.category_id = ? {active_filter}
                GROUP BY p.id
                ORDER BY p.id;
                """,
                (category_id,),
            )
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def get_all_products(self) -> list[dict]:
        """Для админа: все товары с категорией и общим остатком."""
        async with aiosqlite.connect(self.db_path) as conn:
            conn.row_factory = aiosqlite.Row
            cursor = await conn.execute(
                """
                SELECT
                    p.*,
                    c.name AS category_name,
                    COALESCE(SUM(v.stock), 0) AS total_stock
                FROM products p
                JOIN categories c ON p.category_id = c.id
                LEFT JOIN product_variants v ON p.id = v.product_id
                GROUP BY p.id
                ORDER BY p.is_active DESC, c.sort_order, p.id;
                """
            )
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def get_product_by_id(self, product_id: int) -> Optional[dict]:
        """Возвращает карточку товара с названием категории."""
        async with aiosqlite.connect(self.db_path) as conn:
            conn.row_factory = aiosqlite.Row
            cursor = await conn.execute(
                """
                SELECT p.*, c.name AS category_name
                FROM products p
                JOIN categories c ON p.category_id = c.id
                WHERE p.id = ?;
                """,
                (product_id,),
            )
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def get_product_variants(
        self, product_id: int, only_in_stock: bool = False
    ) -> list[dict]:
        """Возвращает вариации товара (цвет, размер, остаток)."""
        async with aiosqlite.connect(self.db_path) as conn:
            conn.row_factory = aiosqlite.Row
            stock_filter = "AND stock > 0" if only_in_stock else ""
            cursor = await conn.execute(
                f"""
                SELECT *
                FROM product_variants
                WHERE product_id = ? {stock_filter}
                ORDER BY color, id;
                """,
                (product_id,),
            )
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def get_variant_by_id(self, variant_id: int) -> Optional[dict]:
        """Возвращает вариацию вместе с информацией о товаре."""
        async with aiosqlite.connect(self.db_path) as conn:
            conn.row_factory = aiosqlite.Row
            cursor = await conn.execute(
                """
                SELECT
                    v.*,
                    p.name AS product_name,
                    p.price,
                    p.is_active,
                    p.category_id
                FROM product_variants v
                JOIN products p ON v.product_id = p.id
                WHERE v.id = ?;
                """,
                (variant_id,),
            )
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def create_product(
        self,
        category_id: int,
        name: str,
        description: str,
        price: int,
        photo_file_id: Optional[str] = None,
    ) -> int:
        """Для админа: добавляет новый товар и возвращает его ID."""
        now = datetime.now().isoformat(timespec="seconds")
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute("PRAGMA foreign_keys = ON;")
            cursor = await conn.execute(
                """
                INSERT INTO products (category_id, name, description, price, photo_file_id, is_active, created_at)
                VALUES (?, ?, ?, ?, ?, 1, ?);
                """,
                (category_id, name, description, price, photo_file_id, now),
            )
            await conn.commit()
            return cursor.lastrowid

    async def update_product_field(
        self, product_id: int, field: str, value
    ) -> None:
        """Для админа: обновляет разрешённое поле товара (name, description, price, photo_file_id, is_active)."""
        allowed_fields = {"name", "description", "price", "photo_file_id", "is_active"}
        if field not in allowed_fields:
            raise ValueError(f"Недопустимое поле для обновления: {field}")

        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute(
                f"UPDATE products SET {field} = ? WHERE id = ?;",
                (value, product_id),
            )
            await conn.commit()

    async def add_or_update_variant(
        self, product_id: int, color: str, size: str, stock: int
    ) -> int:
        """Для админа: добавляет вариацию или обновляет её остаток."""
        if stock < 0:
            raise ValueError("Остаток не может быть отрицательным.")

        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute("PRAGMA foreign_keys = ON;")
            await conn.execute(
                """
                INSERT INTO product_variants (product_id, color, size, stock)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(product_id, color, size) DO UPDATE SET
                    stock = excluded.stock;
                """,
                (product_id, color, size, stock),
            )
            await conn.commit()
            cursor = await conn.execute(
                "SELECT id FROM product_variants WHERE product_id = ? AND color = ? AND size = ?;",
                (product_id, color, size),
            )
            row = await cursor.fetchone()
            return row[0]

    async def update_variant_stock(self, variant_id: int, new_stock: int) -> None:
        """Для админа: задаёт точный остаток для вариации."""
        if new_stock < 0:
            raise ValueError("Остаток не может быть отрицательным.")
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute(
                "UPDATE product_variants SET stock = ? WHERE id = ?;",
                (new_stock, variant_id),
            )
            await conn.commit()

    # ==================== КОРЗИНА ====================

    async def add_to_cart(
        self, user_id: int, variant_id: int, quantity: int = 1
    ) -> tuple[bool, str]:
        """
        Добавляет товар в корзину пользователя с проверкой актуального остатка.
        Возвращает (успех, сообщение).
        """
        if quantity <= 0:
            return False, "Количество должно быть больше нуля."

        now = datetime.now().isoformat(timespec="seconds")
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute("PRAGMA foreign_keys = ON;")
            conn.row_factory = aiosqlite.Row

            cur_var = await conn.execute(
                """
                SELECT v.stock, p.name, p.is_active
                FROM product_variants v
                JOIN products p ON v.product_id = p.id
                WHERE v.id = ?;
                """,
                (variant_id,),
            )
            variant = await cur_var.fetchone()
            if not variant or variant["is_active"] != 1:
                return False, "Товар сейчас недоступен для заказа."
            if variant["stock"] <= 0:
                return False, "К сожалению, этого размера и цвета сейчас нет в наличии."

            cur_cart = await conn.execute(
                "SELECT quantity FROM cart_items WHERE user_id = ? AND variant_id = ?;",
                (user_id, variant_id),
            )
            existing = await cur_cart.fetchone()
            current_qty = existing["quantity"] if existing else 0
            new_qty = current_qty + quantity

            if new_qty > variant["stock"]:
                return (
                    False,
                    f"В наличии осталось только {variant['stock']} шт. "
                    f"(у вас в корзине уже {current_qty} шт.).",
                )

            await conn.execute(
                """
                INSERT INTO cart_items (user_id, variant_id, quantity, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id, variant_id) DO UPDATE SET
                    quantity = excluded.quantity,
                    updated_at = excluded.updated_at;
                """,
                (user_id, variant_id, new_qty, now),
            )
            await conn.commit()
            return True, f"Добавлено в корзину ({new_qty} шт.)."

    async def sync_and_get_cart(self, user_id: int) -> tuple[list[dict], list[str]]:
        """
        Возвращает позиции корзины пользователя, предварительно сверяя их с остатками.
        Если какой-то товар закончился или скрыт, корректирует корзину и возвращает предупреждения.
        """
        warnings: list[str] = []
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute("PRAGMA foreign_keys = ON;")
            conn.row_factory = aiosqlite.Row

            cursor = await conn.execute(
                """
                SELECT
                    ci.id AS cart_item_id,
                    ci.variant_id,
                    ci.quantity,
                    v.color,
                    v.size,
                    v.stock,
                    p.id AS product_id,
                    p.name AS product_name,
                    p.price,
                    p.is_active
                FROM cart_items ci
                JOIN product_variants v ON ci.variant_id = v.id
                JOIN products p ON v.product_id = p.id
                WHERE ci.user_id = ?
                ORDER BY ci.id;
                """,
                (user_id,),
            )
            rows = [dict(r) for r in await cursor.fetchall()]

            valid_items: list[dict] = []
            for item in rows:
                label = f"{item['product_name']} ({item['color']}, {item['size']})"
                if item["is_active"] != 1 or item["stock"] <= 0:
                    await conn.execute(
                        "DELETE FROM cart_items WHERE id = ?;", (item["cart_item_id"],)
                    )
                    warnings.append(f"• {label} — закончился и удалён из корзины.")
                elif item["quantity"] > item["stock"]:
                    await conn.execute(
                        "UPDATE cart_items SET quantity = ? WHERE id = ?;",
                        (item["stock"], item["cart_item_id"]),
                    )
                    item["quantity"] = item["stock"]
                    valid_items.append(item)
                    warnings.append(
                        f"• {label} — количество уменьшено до доступных {item['stock']} шт."
                    )
                else:
                    valid_items.append(item)

            if warnings:
                await conn.commit()

            return valid_items, warnings

    async def change_cart_quantity(
        self, user_id: int, variant_id: int, delta: int
    ) -> tuple[bool, str]:
        """Изменяет количество товара в корзине на delta (+1 или -1)."""
        now = datetime.now().isoformat(timespec="seconds")
        async with aiosqlite.connect(self.db_path) as conn:
            conn.row_factory = aiosqlite.Row
            cur = await conn.execute(
                """
                SELECT ci.quantity, v.stock, p.is_active
                FROM cart_items ci
                JOIN product_variants v ON ci.variant_id = v.id
                JOIN products p ON v.product_id = p.id
                WHERE ci.user_id = ? AND ci.variant_id = ?;
                """,
                (user_id, variant_id),
            )
            row = await cur.fetchone()
            if not row:
                return False, "Позиция не найдена в корзине."

            new_qty = row["quantity"] + delta
            if new_qty <= 0:
                await conn.execute(
                    "DELETE FROM cart_items WHERE user_id = ? AND variant_id = ?;",
                    (user_id, variant_id),
                )
                await conn.commit()
                return True, "Товар удалён из корзины."

            if row["is_active"] != 1 or new_qty > row["stock"]:
                return False, f"Доступно максимум {row['stock']} шт."

            await conn.execute(
                "UPDATE cart_items SET quantity = ?, updated_at = ? WHERE user_id = ? AND variant_id = ?;",
                (new_qty, now, user_id, variant_id),
            )
            await conn.commit()
            return True, "Количество обновлено."

    async def remove_from_cart(self, user_id: int, variant_id: int) -> None:
        """Удаляет конкретную позицию из корзины пользователя."""
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute(
                "DELETE FROM cart_items WHERE user_id = ? AND variant_id = ?;",
                (user_id, variant_id),
            )
            await conn.commit()

    async def clear_cart(self, user_id: int) -> None:
        """Полностью очищает корзину пользователя."""
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute(
                "DELETE FROM cart_items WHERE user_id = ?;",
                (user_id,),
            )
            await conn.commit()

    # ==================== ЗАКАЗЫ И АТОМАРНОЕ СПИСАНИЕ ====================

    async def create_order_from_cart(
        self,
        user_id: int,
        customer_name: str,
        customer_phone: str,
        delivery_address: str,
    ) -> tuple[bool, Optional[dict], str]:
        """
        Атомарно оформляет заказ из текущей корзины пользователя:
        проверяет остатки, списывает их, создаёт заказ, снимки позиций и очищает корзину.
        Возвращает (успех, данные_заказа, сообщение_об_ошибке).
        """
        now = datetime.now().isoformat(timespec="seconds")

        async with aiosqlite.connect(self.db_path, isolation_level=None) as conn:
            await conn.execute("PRAGMA foreign_keys = ON;")
            conn.row_factory = aiosqlite.Row

            await conn.execute("BEGIN IMMEDIATE;")
            try:
                cursor = await conn.execute(
                    """
                    SELECT
                        ci.variant_id,
                        ci.quantity,
                        v.color,
                        v.size,
                        v.stock,
                        p.id AS product_id,
                        p.name AS product_name,
                        p.price,
                        p.is_active
                    FROM cart_items ci
                    JOIN product_variants v ON ci.variant_id = v.id
                    JOIN products p ON v.product_id = p.id
                    WHERE ci.user_id = ?;
                    """,
                    (user_id,),
                )
                items = [dict(r) for r in await cursor.fetchall()]

                if not items:
                    await conn.execute("ROLLBACK;")
                    return False, None, "Ваша корзина пуста."

                total_amount = 0
                for item in items:
                    label = f"{item['product_name']} ({item['color']}, {item['size']})"
                    if item["is_active"] != 1:
                        await conn.execute("ROLLBACK;")
                        return False, None, f"Товар «{label}» больше не продаётся."

                    # Безопасное списание с проверкой остатка в самом SQL-запросе
                    upd = await conn.execute(
                        """
                        UPDATE product_variants
                        SET stock = stock - ?
                        WHERE id = ? AND stock >= ?;
                        """,
                        (item["quantity"], item["variant_id"], item["quantity"]),
                    )
                    if upd.rowcount != 1:
                        await conn.execute("ROLLBACK;")
                        return (
                            False,
                            None,
                            f"Недостаточно товара «{label}» на складе (доступно {item['stock']} шт.).",
                        )

                    total_amount += item["price"] * item["quantity"]

                # Обновляем контактные данные клиента
                await conn.execute(
                    """
                    INSERT INTO users (telegram_id, full_name, phone, address, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(telegram_id) DO UPDATE SET
                        full_name = excluded.full_name,
                        phone = excluded.phone,
                        address = excluded.address;
                    """,
                    (user_id, customer_name, customer_phone, delivery_address, now),
                )

                # Создаём заказ и присваиваем уникальный читаемый номер NOIR-1001+
                cur_order = await conn.execute(
                    """
                    INSERT INTO orders (
                        order_number, user_id, customer_name,
                        customer_phone, delivery_address,
                        total_amount, status, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, 'new', ?);
                    """,
                    (
                        f"PENDING-{user_id}-{now}",
                        user_id,
                        customer_name,
                        customer_phone,
                        delivery_address,
                        total_amount,
                        now,
                    ),
                )
                order_id = cur_order.lastrowid
                order_number = f"NOIR-{1000 + order_id}"

                await conn.execute(
                    "UPDATE orders SET order_number = ? WHERE id = ?;",
                    (order_number, order_id),
                )

                for item in items:
                    await conn.execute(
                        """
                        INSERT INTO order_items (
                            order_id, product_id, variant_id,
                            product_name, color, size, unit_price, quantity
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            order_id,
                            item["product_id"],
                            item["variant_id"],
                            item["product_name"],
                            item["color"],
                            item["size"],
                            item["price"],
                            item["quantity"],
                        ),
                    )

                await conn.execute("DELETE FROM cart_items WHERE user_id = ?;", (user_id,))
                await conn.execute("COMMIT;")

                return (
                    True,
                    {
                        "id": order_id,
                        "order_number": order_number,
                        "total_amount": total_amount,
                        "items": items,
                    },
                    "",
                )
            except Exception:
                await conn.execute("ROLLBACK;")
                raise

    async def get_user_orders(self, user_id: int) -> list[dict]:
        """Возвращает историю заказов покупателя (сначала новые)."""
        async with aiosqlite.connect(self.db_path) as conn:
            conn.row_factory = aiosqlite.Row
            cursor = await conn.execute(
                """
                SELECT *
                FROM orders
                WHERE user_id = ?
                ORDER BY id DESC
                LIMIT 15;
                """,
                (user_id,),
            )
            return [dict(r) for r in await cursor.fetchall()]

    async def get_order_details(
        self, order_id: int, user_id: Optional[int] = None
    ) -> Optional[dict]:
        """Возвращает заказ вместе со списком позиций."""
        async with aiosqlite.connect(self.db_path) as conn:
            conn.row_factory = aiosqlite.Row
            if user_id is not None:
                cur_ord = await conn.execute(
                    "SELECT * FROM orders WHERE id = ? AND user_id = ?;",
                    (order_id, user_id),
                )
            else:
                cur_ord = await conn.execute(
                    "SELECT * FROM orders WHERE id = ?;",
                    (order_id,),
                )
            order = await cur_ord.fetchone()
            if not order:
                return None

            cur_items = await conn.execute(
                "SELECT * FROM order_items WHERE order_id = ? ORDER BY id;",
                (order_id,),
            )
            result = dict(order)
            result["items"] = [dict(r) for r in await cur_items.fetchall()]
            return result

    async def get_orders_for_admin(self, status: Optional[str] = None) -> list[dict]:
        """Для админа: список заказов (всех или с конкретным статусом)."""
        async with aiosqlite.connect(self.db_path) as conn:
            conn.row_factory = aiosqlite.Row
            if status:
                cursor = await conn.execute(
                    "SELECT * FROM orders WHERE status = ? ORDER BY id DESC LIMIT 20;",
                    (status,),
                )
            else:
                cursor = await conn.execute(
                    "SELECT * FROM orders ORDER BY id DESC LIMIT 20;"
                )
            return [dict(r) for r in await cursor.fetchall()]

    async def update_order_status(
        self, order_id: int, new_status: str
    ) -> tuple[bool, Optional[dict], str]:
        """
        Для админа: меняет статус заказа.
        При переводе в 'cancelled' безопасно возвращает товары на склад (только 1 раз).
        """
        async with aiosqlite.connect(self.db_path, isolation_level=None) as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("BEGIN IMMEDIATE;")
            try:
                cur = await conn.execute(
                    "SELECT * FROM orders WHERE id = ?;",
                    (order_id,),
                )
                order = await cur.fetchone()
                if not order:
                    await conn.execute("ROLLBACK;")
                    return False, None, "Заказ не найден."

                old_status = order["status"]
                if old_status == new_status:
                    await conn.execute("ROLLBACK;")
                    return False, dict(order), "Этот статус уже установлен."

                if old_status == "cancelled":
                    await conn.execute("ROLLBACK;")
                    return (
                        False,
                        dict(order),
                        "Отменённый заказ нельзя вернуть в работу — остатки уже возвращены на склад.",
                    )

                if new_status == "cancelled":
                    cur_items = await conn.execute(
                        "SELECT variant_id, quantity FROM order_items WHERE order_id = ?;",
                        (order_id,),
                    )
                    for item in await cur_items.fetchall():
                        if item["variant_id"] is not None:
                            await conn.execute(
                                "UPDATE product_variants SET stock = stock + ? WHERE id = ?;",
                                (item["quantity"], item["variant_id"]),
                            )

                await conn.execute(
                    "UPDATE orders SET status = ? WHERE id = ?;",
                    (new_status, order_id),
                )
                await conn.execute("COMMIT;")

                updated_order = dict(order)
                updated_order["status"] = new_status
                return True, updated_order, "Статус обновлён."
            except Exception:
                await conn.execute("ROLLBACK;")
                raise

    async def get_store_stats(self) -> dict:
        """Статистика магазина для панели администратора."""
        async with aiosqlite.connect(self.db_path) as conn:
            users_count = (await (await conn.execute("SELECT COUNT(*) FROM users;")).fetchone())[0]
            products_count = (
                await (await conn.execute("SELECT COUNT(*) FROM products WHERE is_active = 1;")).fetchone()
            )[0]
            stock_sum = (
                await (
                    await conn.execute(
                        """
                        SELECT COALESCE(SUM(v.stock), 0)
                        FROM product_variants v
                        JOIN products p ON v.product_id = p.id
                        WHERE p.is_active = 1;
                        """
                    )
                ).fetchone()
            )[0]
            orders_total = (await (await conn.execute("SELECT COUNT(*) FROM orders;")).fetchone())[0]
            orders_new = (
                await (await conn.execute("SELECT COUNT(*) FROM orders WHERE status = 'new';")).fetchone()
            )[0]
            revenue = (
                await (
                    await conn.execute(
                        "SELECT COALESCE(SUM(total_amount), 0) FROM orders WHERE status != 'cancelled';"
                    )
                ).fetchone()
            )[0]

            return {
                "users_count": users_count,
                "products_count": products_count,
                "stock_sum": stock_sum,
                "orders_total": orders_total,
                "orders_new": orders_new,
                "revenue": revenue,
            }