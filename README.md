# NOIR Streetwear Store — Telegram E-Commerce Bot

An asynchronous Telegram e-commerce bot for a fictional minimalist streetwear brand (**NOIR**), built with **Python**, **python-telegram-bot (v21+)**, and **SQLite (`aiosqlite`)**.

The project demonstrates a full production-style store workflow inside Telegram: categorized product browsing with photo cards, color/size inventory variants, an isolated per-user shopping cart, atomic order checkout with stock protection, order history tracking, and an internal `/admin` dashboard.

---

## Features

### For Customers
- **Storefront & Navigation (`/start`, `/help`)**: Registers/updates the customer profile in SQLite, configures Telegram's command menu, and provides a persistent bottom reply menu (*Catalog*, *Cart*, *My Orders*, *About*).
- **Interactive Catalog (`🖤 Каталог`)**:
  - Browse 4 streetwear categories (*T-Shirts*, *Hoodies*, *Pants*, *Accessories*) with active product counts.
  - View product cards with uploaded photos (with clean text fallback when no photo is attached), descriptions, and prices in Israeli Shekels (`₪`).
  - Switch between **colors** and **sizes** dynamically while checking real-time stock per variant.
- **Shopping Cart (`🛒 Корзина`)**:
  - Per-user isolated cart stored in SQLite.
  - Automatic stock synchronization every time the cart is opened (clamps or removes items if stock changed or a product was hidden).
  - Inline `+1`, `-1`, remove item, and clear cart controls with automatic total calculation in `₪`.
- **Demo Checkout & Order History (`📦 Мои заказы`)**:
  - Guided `ConversationHandler` checkout flow (*Name → Phone → Delivery Address → Confirmation*).
  - Remembers returning customers' contact & delivery info for one-tap reuse, and supports native Telegram contact sharing (`request_contact=True`).
  - **Atomic Stock Deduction**: Uses a `BEGIN IMMEDIATE` SQLite transaction to verify availability, deduct variant stock, create an immutable order-item snapshot, clear the cart, and assign a unique order number (`NOIR-1001+`).
  - View personal order history and detailed order cards with live status tracking.

### For Administrators
- **Protected Admin Panel (`/admin`)**: Strictly restricted to `ADMIN_ID` from `.env` across commands, callbacks, and multi-step admin dialogs.
- **Store Analytics**: Live dashboard showing new/total orders, total revenue in `₪` (excluding cancelled orders), active products, total warehouse units, and customer count.
- **Catalog & Inventory Management**:
  - Add new products step-by-step (category, name, description, price, direct Telegram photo upload, initial color/size/stock).
  - Edit existing product names, descriptions, prices, photos, and active/hidden visibility (`is_active`).
  - Manage color/size variants (`-1`, `+1`, `+5`, exact stock input, or adding new variants).
- **Order Management & Notifications**:
  - Instant Telegram notifications for every new order.
  - Filter orders (*New*, *Processing*, *Shipped*, *All*) and view full customer/item details.
  - Update order statuses (`New` → `Processing` → `Shipped` → `Delivered` / `Cancelled`) with automatic customer notifications. Cancelling an order atomically restores items back to variant stock (guarded against double restoration).

---

## Database Architecture

The SQLite schema is normalized into **7 relational tables** (`noir_store.db`, auto-initialized and seeded with 6 demo streetwear items on first run):

- `users` — customer profiles (`telegram_id`, `username`, `full_name`, saved `phone`, and `address`)
- `categories` — product categories with sort ordering
- `products` — base product cards (`price` in integer `₪`, `photo_file_id`, `is_active` soft-hide flag)
- `product_variants` — `(product_id, color, size)` combinations with `CHECK (stock >= 0)` constraint
- `cart_items` — per-user shopping cart items linked to `product_variants`
- `orders` — order headers with unique `order_number`, total amount, delivery details, and status
- `order_items` — immutable purchase snapshots (`product_name`, `color`, `size`, `unit_price`, `quantity`) preserving historical accuracy even if product prices change later

---

## Tech Stack

- **Python 3.9+** (`asyncio`)
- **[python-telegram-bot >= 21.0](https://docs.python-telegram-bot.org/)** — Asynchronous Telegram Bot API framework (`ConversationHandler`, Inline/Reply keyboards)
- **[aiosqlite](https://github.com/omnilib/aiosqlite)** — Asynchronous SQLite driver
- **[python-dotenv](https://github.com/theskumar/python-dotenv)** — Environment configuration via `.env`
- **SQLite** — Local relational database

---

## Project Structure

```text
noir-streetwear-bot/
├── handlers/
│   ├── __init__.py       # Handlers package initializer
│   ├── admin.py          # /admin dashboard, product/photo/stock CRUD, and order status management
│   ├── cart.py           # Cart view, stock sync, and quantity/removal callbacks
│   ├── catalog.py        # Category navigation, product cards, color/size selection
│   ├── checkout.py       # Order checkout ConversationHandler and customer order history
│   └── common.py         # /start, /help, brand info, and fallback handlers
├── screenshots/          # Bot UI screenshots for documentation
├── .env.example          # Environment variables template
├── .gitignore            # Excludes .env, .venv, *.db, and Python cache files
├── bot.py                # Application entry point, handler registration, and error handling
├── config.py             # Environment loader and store configuration
├── database.py           # Async SQLite Database class, schema, demo seed, and transactions
├── keyboards.py          # Reply and Inline keyboard builders
├── requirements.txt      # Python dependencies
└── utils.py              # Price formatting (₪), HTML escaping, phone validation, admin checks
```

---

## Screenshots

### Welcome & Storefront
![Welcome Screen](screenshots/welcome.png)

### Product Card (Photo, Color & Size Selection)
![Product Catalog](screenshots/catalog.png)

### Shopping Cart
![Shopping Cart](screenshots/cart.png)

### Admin Panel
![Admin Dashboard](screenshots/admin.png)

---

## Installation & Setup

### 1. Clone the repository
```bash
git clone https://github.com/your-username/noir-streetwear-bot.git
cd noir-streetwear-bot
```

### 2. Create and activate a virtual environment

**Windows (PowerShell):**
```powershell
python -m venv .venv
.venv\Scripts\activate
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure environment variables
Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```
*(Windows CMD: `copy .env.example .env`)*

Edit `.env` and fill in your credentials:

```env
# Telegram Bot API token obtained from @BotFather
TELEGRAM_BOT_TOKEN=your_telegram_bot_token_here

# Numeric Telegram ID of the store administrator (from @userinfobot)
ADMIN_ID=123456789
```

| Variable | Required | Description |
| --- | --- | --- |
| `TELEGRAM_BOT_TOKEN` | Yes | Bot token issued by `@BotFather`. |
| `ADMIN_ID` | No | Numeric Telegram user ID for `/admin` access and new-order alerts. |

> **Security Note:** Never commit `.env` or `noir_store.db` to GitHub. Both are excluded by `.gitignore`.

### 5. Run the bot
```bash
python bot.py
```

On first launch, `noir_store.db` is created automatically and populated with 4 categories and 6 demo streetwear products.

---

## Usage Example

### Customer Flow
1. Send `/start` to register your profile and open the main menu.
2. Open **🖤 Каталог**, select a category and product, choose a color and size, and tap **🛒 Добавить в корзину**.
3. Open **🛒 Корзина** to adjust quantities or remove items, then tap **✅ Оформить заказ**.
4. Enter (or reuse saved) name, phone number, and delivery address, then confirm the demo order to receive an order number (`NOIR-1001+`).
5. Track order statuses anytime under **📦 Мои заказы**.

### Admin Flow
1. Send `/admin` from the account matching `ADMIN_ID`.
2. Open **📦 Товары и остатки** to upload photos, edit prices/descriptions, hide products, or update variant stock.
3. Open **➕ Добавить товар** to create a new item directly inside Telegram.
4. Open **🧾 Заказы** to inspect incoming orders and update their status (`New` → `Processing` → `Shipped` → `Delivered` / `Cancelled`).

---

## Future Improvements

- **Multiple Product Photos (Carousel)**: Support uploading a gallery of photos per product (`media_group` or prev/next photo buttons).
- **Promo Codes & Discounts**: Add percentage or fixed-amount promo codes applied during checkout.
- **Online Payments**: Integrate Telegram Payments (Stripe / Tranzila / PayBox) for real order checkout.
- **Catalog Search & Filters**: Allow customers to filter in-stock items by size across all categories.
- **Production Deployment**: Containerize with `Dockerfile` and migrate to PostgreSQL for cloud hosting.
