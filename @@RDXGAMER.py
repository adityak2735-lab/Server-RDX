"""
Telegram Digital Store Bot — Reusable Template
================================================
Learning-focused template for: product catalog, user wallet, deposit +
admin approval, order flow, DB-backed multi-admin system, broadcast,
referral/commission, support/contact, and full settings management
(welcome message, QR code, proof/update links, how-to video).

Navigation: inline keyboard menus only, built and styled with the Bot API
9.4 `style`/`icon_custom_emoji_id` support (see `styled_button()`).

Premium tiers: the `plans` table (days + price + reseller_price per
product) IS the premium/package system — e.g. add a "7 Days" plan and
a "30 Days" plan under one product to offer tiered packages for your
own legal digital product or service.

Fill in your own LEGAL digital products/services in the `plans`
table via the Admin Panel. Nothing about product delivery is
hardcoded — the admin sends whatever content (text/photo/file) is
appropriate for their own product, and it's forwarded to the buyer.

UI notes (Telegram Bot API limitations, not a template choice):
  - Inline keyboard buttons only support standard Unicode emoji + text.
    Telegram does not offer colored/styled buttons or custom emoji on
    buttons via the Bot API — layout below uses clean multi-row grids
    with Unicode emoji instead.
  - Custom emoji IN MESSAGE TEXT (not buttons) is supported via HTML
    <tg-emoji emoji-id="..."> tags — see the `custom_emoji()` helper.
    It renders animated only for viewers with Telegram Premium; everyone
    else sees the fallback emoji you provide.

Requirements:
    pip install "python-telegram-bot>=22.7"
    (22.7+ is required for button `style`/`icon_custom_emoji_id` support —
    Bot API 9.4, Feb 2026. Older 20.x still runs the bot fine, just without
    button colors/icons.)

Run:
    python bot.py

Set BOT_TOKEN and ADMIN_IDS as environment variables before running.
ADMIN_IDS is your numeric Telegram user ID; multiple IDs may be comma-separated.
After first run, admins are stored in the database and persist across restarts.
"""

import logging
import os
import random
import sqlite3
import time
from datetime import datetime, timezone
from contextlib import closing

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    InputMediaVideo,
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)
from telegram.request import HTTPXRequest

# --------------------------------------------------------------------------
# CONFIG — fill these in
# --------------------------------------------------------------------------
BOT_TOKEN = "9007618837:AAGZToxhy4W9MRnLZM_wuTf7xP2BXHD-uvg"

# Seed admin(s) — inserted into the `admins` DB table the first time the bot
# runs. After that, admins are managed from the DB (Admin Panel > Add/Remove
# Admin) and persist across restarts. Editing this list later has no effect
# on an existing database.
SEED_ADMIN_IDS = {8115169637}  # in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}
DB_PATH = "store.db"
REFERRAL_BONUS = 5.0  # currency units credited to the referrer on first purchase

# --------------------------------------------------------------------------
# CUSTOM EMOJI (Bot API 9.4 / Feb 9, 2026 update)
# --------------------------------------------------------------------------
# As of this update, bots can attach real Telegram custom-emoji assets:
#   - In message TEXT (via a <tg-emoji emoji-id="..."> HTML tag, or a
#     custom_emoji MessageEntity) — works for ANY bot, but only renders as
#     the animated custom asset if the BOT'S OWNER account has an active
#     Telegram Premium subscription. Otherwise Telegram silently falls back
#     to the plain glyph you provide. This is a Telegram-side requirement,
#     not something the code can work around.
#   - On BUTTONS (InlineKeyboardButton / KeyboardButton) via
#     icon_custom_emoji_id — same Premium-owner requirement, and needs
#     python-telegram-bot >= 22.7 (pip install "python-telegram-bot>=22.7").
#   - Buttons can also get a `style` of "primary" (blue), "success" (green),
#     or "danger" (red) — this part does NOT require Premium, but only
#     renders on Telegram clients released after Feb 9, 2026; older clients
#     just show a normal button.
#
# Get an emoji's numeric ID by forwarding a message containing it to
# @RawDataBot (or via Bot API getCustomEmojiStickers / getForumTopicIconStickers).
CUSTOM_EMOJI_IDS = {
    "🥳": "6116224834721551067",
    "❌": "6111517649349383216",
    "⚙️": "5341715473882955310",
    "🆓": "6287221973994968108",
    "🎙": "5294339927318739359",
    "🛡": "6179259084722675328",
    "🔧": "5341715473882955310",
    "📱": "6066436332580774122",
    "🔗": "6113813004426416777",
    "🔑": "6089037760457354764",
    "🚫": "6062226517306382572",
    "💬": "4956475826762679249",
    "🛒": "6213033298789146084",
    "➡️": "6325432670234876626",
    "💯": "6239953299101981710",
    "👑": "6240081804523479887",
    "😽": "6294063023673840927",
    "📞": "5897938112654348733",
    "🪙": "6091231303334633875",
    "👇": "6091629506932514492",
    "🛍️": "6091170843080007327",
    "📦": "5924720918826848520",
    "💎": "4956719506027185156",
    "❓": "6082113830794567558",
    "🧾": "5404739128199766189",
    "📢": "6068631133883471225",
    "👈": "6091533694802075295",
    "📅": "5967412305338568701",
    "⚠️": "6240044262214343045",
    "🆕": "4956287101604725699",
    "📤": "6276057489976858389",
    "🎁": "6239894475229895983",
    "✅": "6053056504431387487",
    "👤": "4904848288345228262",
    "💰": "4958926882994127612",
    "🪪": "5936017305585586269",
    "🔒": "6237691212841622356",
    "⚡": "5429405838345265327",
    "📩": "5253742260054409879",
    "💳": "5927169041595634481",
    "📲": "6082113830794567558",
    "📸": "5429405838345265327",
    "⏳": "6222198028854367391",
    "🍷": "6237510794150419802",
}

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
# Silence noisy per-request logs from the HTTP client and PTB internals —
# keep only warnings/errors from them, while our own "store-bot" logger
# below still logs normally.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("telegram").setLevel(logging.WARNING)
logging.getLogger("apscheduler").setLevel(logging.WARNING)
log = logging.getLogger("store-bot")

# --------------------------------------------------------------------------
# DATABASE
# --------------------------------------------------------------------------

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with closing(db()) as conn, conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                name TEXT,
                balance REAL NOT NULL DEFAULT 0,
                is_reseller INTEGER NOT NULL DEFAULT 0,
                referred_by INTEGER,
                referral_credited INTEGER NOT NULL DEFAULT 0,
                joined_at INTEGER
            );

            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'General',
                emoji TEXT DEFAULT '📦',
                welcome_text TEXT,
                video_file_id TEXT,
                image_file_id TEXT,
                active INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                days INTEGER NOT NULL,
                price REAL NOT NULL,
                reseller_price REAL NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                FOREIGN KEY(product_id) REFERENCES products(id)
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                plan_id INTEGER NOT NULL,
                price_paid REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',  -- pending/delivered/cancelled
                created_at INTEGER,
                delivered_note TEXT
            );

            CREATE TABLE IF NOT EXISTS deposits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                screenshot_file_id TEXT,
                status TEXT NOT NULL DEFAULT 'pending', -- pending/approved/rejected
                created_at INTEGER
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            );

            CREATE TABLE IF NOT EXISTS support_map (
                admin_msg_id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS daily_rewards (
                user_id INTEGER NOT NULL,
                reward_date TEXT NOT NULL,
                amount REAL NOT NULL,
                PRIMARY KEY(user_id, reward_date)
            );

            CREATE TABLE IF NOT EXISTS downloads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                file_id TEXT NOT NULL,
                added_at INTEGER
            );

            CREATE TABLE IF NOT EXISTS admins (
                user_id INTEGER PRIMARY KEY,
                added_by INTEGER,
                added_at INTEGER
            );
            """
        )
        # Backward-compatible migrations for existing databases.
        try:
            conn.execute("ALTER TABLE products ADD COLUMN category TEXT NOT NULL DEFAULT 'General'")
        except sqlite3.OperationalError:
            pass
        # Backward-compatible product media migrations.
        for column, declaration in (("video_file_id", "TEXT"), ("image_file_id", "TEXT")):
            try:
                conn.execute(f"ALTER TABLE products ADD COLUMN {column} {declaration}")
            except sqlite3.OperationalError:
                pass  # column already exists
        for uid in SEED_ADMIN_IDS:
            conn.execute(
                "INSERT OR IGNORE INTO admins(user_id, added_by, added_at) VALUES(?,?,?)",
                (uid, uid, int(time.time())),
            )


def get_setting(key, default=""):
    with closing(db()) as conn:
        row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key, value):
    with closing(db()) as conn, conn:
        conn.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def get_user(user_id):
    with closing(db()) as conn:
        return conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()


def ensure_user(tg_user, referred_by=None):
    with closing(db()) as conn, conn:
        row = conn.execute("SELECT user_id FROM users WHERE user_id=?", (tg_user.id,)).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO users(user_id, username, name, referred_by, joined_at) "
                "VALUES(?,?,?,?,?)",
                (tg_user.id, tg_user.username or "", tg_user.full_name, referred_by, int(time.time())),
            )


def is_admin(user_id):
    with closing(db()) as conn:
        row = conn.execute("SELECT 1 FROM admins WHERE user_id=?", (user_id,)).fetchone()
        return row is not None


def add_admin_db(user_id, added_by):
    with closing(db()) as conn, conn:
        conn.execute(
            "INSERT OR IGNORE INTO admins(user_id, added_by, added_at) VALUES(?,?,?)",
            (user_id, added_by, int(time.time())),
        )


def remove_admin_db(user_id):
    with closing(db()) as conn, conn:
        conn.execute("DELETE FROM admins WHERE user_id=?", (user_id,))


def list_admins():
    with closing(db()) as conn:
        return conn.execute("SELECT user_id, added_at FROM admins ORDER BY added_at").fetchall()


def admin_ids():
    """Current admin user IDs, read fresh from the DB every call."""
    return [a["user_id"] for a in list_admins()]


def custom_emoji(glyph, fallback=None):
    """
    Render a Telegram custom emoji inline in HTML-parsed text, e.g.:
        f"{custom_emoji('🔥')} Hot deal!"
    Looks `glyph` up in CUSTOM_EMOJI_IDS. Falls back to the plain glyph
    (or `fallback` if given) when no ID is configured for it, or when the
    bot owner doesn't have Telegram Premium — Telegram itself handles that
    fallback silently, this just controls what shows either way.
    """
    emoji_id = CUSTOM_EMOJI_IDS.get(glyph)
    shown = fallback or glyph
    if not emoji_id:
        return shown
    return f'<tg-emoji emoji-id="{emoji_id}">{shown}</tg-emoji>'


async def render_to_chat(chat_id, context, text=None, reply_markup=None, parse_mode=ParseMode.HTML, photo=None, video=None):
    """
    Keeps ONE menu message per chat that gets edited in place across
    navigation, instead of a fresh message every tap. Tracks the current
    panel message (chat_id, message_id, kind) in context.user_data.

    Telegram's rules mean this isn't always a pure in-place edit:
      - text -> text: edit_message_text (cheap, no flicker)
      - media -> media (photo/video, possibly a *different* file, e.g.
        switching between products with different videos): edit_message_media
        replaces both the file and the caption in place.
      - Switching KIND (text -> media or media -> text): Telegram has no
        API for that on an existing message, so the old panel message is
        deleted and a new one is sent — this is the one case a fresh
        message is unavoidable, but the old one disappears instead of
        piling up, so the chat still only ever shows one active menu.
    Any unexpected failure (e.g. "message not modified", message too old
    to edit) also falls back to delete-and-resend, so this never crashes.
    """
    target_kind = "media" if (photo or video) else "text"
    panel = context.user_data.get("panel_msg")

    if panel and panel["chat_id"] == chat_id:
        try:
            if panel["kind"] == "text" and target_kind == "text":
                await context.bot.edit_message_text(
                    chat_id=chat_id, message_id=panel["message_id"],
                    text=text, reply_markup=reply_markup, parse_mode=parse_mode,
                )
                return
            if panel["kind"] == "media" and target_kind == "media":
                media = (
                    InputMediaVideo(video, caption=text, parse_mode=parse_mode) if video
                    else InputMediaPhoto(photo, caption=text, parse_mode=parse_mode)
                )
                await context.bot.edit_message_media(
                    chat_id=chat_id, message_id=panel["message_id"],
                    media=media, reply_markup=reply_markup,
                )
                return
        except Exception:
            pass  # fall through to delete-and-resend below

        try:
            await context.bot.delete_message(chat_id=chat_id, message_id=panel["message_id"])
        except Exception:
            pass  # already gone / too old to delete — fine either way

    if video:
        sent = await context.bot.send_video(chat_id, video, caption=text, reply_markup=reply_markup, parse_mode=parse_mode)
    elif photo:
        sent = await context.bot.send_photo(chat_id, photo, caption=text, reply_markup=reply_markup, parse_mode=parse_mode)
    else:
        sent = await context.bot.send_message(chat_id, text, reply_markup=reply_markup, parse_mode=parse_mode)
    context.user_data["panel_msg"] = {"chat_id": chat_id, "message_id": sent.message_id, "kind": target_kind}


async def render(query, context, text=None, reply_markup=None, parse_mode=ParseMode.HTML, photo=None, video=None):
    """Convenience wrapper around render_to_chat() for callback-query handlers."""
    await render_to_chat(query.message.chat_id, context, text=text, reply_markup=reply_markup,
                          parse_mode=parse_mode, photo=photo, video=video)


def normalize_url(raw):
    """
    Telegram silently rejects URL buttons whose value isn't a proper
    http(s):// URL (e.g. a bare "t.me/xxxx" or "@channelname") — the button
    just fails to render and the whole message edit can fail with it, which
    looks like "the link didn't save" even though it did. This normalizes
    common shorthand so the saved link actually works as a button.
    """
    raw = raw.strip()
    if not raw:
        return raw
    if raw.startswith("@"):
        return f"https://t.me/{raw[1:]}"
    if raw.startswith(("http://", "https://", "tg://")):
        return raw
    return f"https://{raw}"


def styled_button(text, callback_data=None, url=None, style=None):
    """
    Build an InlineKeyboardButton with Bot API 9.4 styling: `style` of
    'primary'/'success'/'danger', plus an automatic icon_custom_emoji_id if
    `text` starts with a glyph we have an ID for in CUSTOM_EMOJI_IDS.
    When an icon is attached, the leading plain glyph is stripped out of
    the visible text — otherwise Telegram shows the custom-emoji icon AND
    the plain emoji character side by side, which looks duplicated.
    Requires python-telegram-bot >= 22.7. Both `style` and the emoji icon
    only render on clients/bot-owner-accounts that support them — on older
    clients or a non-Premium bot owner, Telegram just shows a plain button
    with the same text, so this always degrades gracefully.
    """
    icon_id = None
    label = text
    for glyph, eid in CUSTOM_EMOJI_IDS.items():
        if text.startswith(glyph):
            icon_id = eid
            label = text[len(glyph):].lstrip()
            break
    kwargs = {}
    if style:
        kwargs["style"] = style
    if icon_id:
        kwargs["icon_custom_emoji_id"] = icon_id
    if url:
        return InlineKeyboardButton(label, url=url, **kwargs)
    return InlineKeyboardButton(label, callback_data=callback_data, **kwargs)


# --------------------------------------------------------------------------
# KEYBOARDS
# --------------------------------------------------------------------------

# Persistent reply keyboard — quick-access shortcuts that sit under the chat
# input box at all times (separate from the inline menu, which lives inside
# the message itself). Telegram only allows plain Unicode emoji as label
# text here, same limitation as inline buttons.


def main_menu_kb(user_id):
    rows = [
        [styled_button("🛒 Product Store", callback_data="shop", style="primary")],
        [styled_button("👤 My Profile", callback_data="profile", style="primary"),
         styled_button("💰 Add Balance", callback_data="deposit", style="success")],
        [styled_button("🧾 All History", callback_data="history", style="primary"),
         styled_button("👥 Referral", callback_data="refer", style="primary")],
        [styled_button("🎬 Tutorials", callback_data="howto", style="primary"),
         styled_button("🆘 Support", callback_data="support", style="primary")],
        [styled_button("🎁 Lucky Dice", callback_data="lucky", style="success"),
         styled_button("⬇️ Download Files", callback_data="downloads", style="primary")],
        [styled_button("🧾 Payment Proof", callback_data="proof", style="primary"),
         styled_button("📢 Updates", callback_data="updates", style="primary")],
    ]
    if is_admin(user_id):
        rows.append([styled_button("🛠️ Admin Panel", callback_data="admin", style="danger")])
    return InlineKeyboardMarkup(rows)


def back_kb(target="menu"):
    return InlineKeyboardMarkup([[styled_button("👈 Back", style="primary", callback_data=target)]])


# --------------------------------------------------------------------------
# START / MAIN MENU
# --------------------------------------------------------------------------

async def show_main_menu(update_or_query, context, edit=False):
    default_welcome = ("╭━━━━━━━━━━━━━━━━━━━━╮\n"
                       f"{custom_emoji('🛒')} <b>Welcome to the Store!</b>\n"
                       "╰━━━━━━━━━━━━━━━━━━━━╯\n\n"
                       "✨ Fast • Simple • Reliable\n\nSelect an option below:")
    text = get_setting("welcome_text") or default_welcome
    video = get_setting("welcome_video_file_id")
    photo = get_setting("welcome_image_file_id")
    user_id = update_or_query.from_user.id if hasattr(update_or_query, "from_user") else update_or_query.effective_user.id
    markup = main_menu_kb(user_id)
    chat = update_or_query.effective_chat if hasattr(update_or_query, "effective_chat") else update_or_query.message.chat
    await render_to_chat(chat.id, context, text=text, reply_markup=markup, photo=photo or None, video=video or None)


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    referred_by = None
    if context.args:
        try:
            ref_id = int(context.args[0])
            if ref_id != update.effective_user.id:
                referred_by = ref_id
        except ValueError:
            pass
    ensure_user(update.effective_user, referred_by)
    await show_main_menu(update, context)


# --------------------------------------------------------------------------
# SHOP
# --------------------------------------------------------------------------

async def show_shop(query, context):
    with closing(db()) as conn:
        categories = conn.execute(
            "SELECT DISTINCT category FROM products WHERE active=1 ORDER BY category COLLATE NOCASE"
        ).fetchall()
    if not categories:
        await render(query, context, "No products available yet.", reply_markup=back_kb())
        return
    category_icons = {"Android Non-Root": "🤖", "Android Root": "📱", "iPhone/iOS": "🍎", "iPhone": "🍎", "PC": "💻"}
    rows = [[styled_button(f"{category_icons.get(r['category'], '📁')} {r['category']}", callback_data=f"cat:{r['category']}", style="primary")] for r in categories]
    rows.append([styled_button("👈 Back", callback_data="menu", style="primary")])
    await render(query, context, "╭━━━━━━━━━━━━━━━━━━━━╮\n🛒 <b>PRODUCT STORE</b>\n╰━━━━━━━━━━━━━━━━━━━━╯\n\nSelect your platform / category:",
                  reply_markup=InlineKeyboardMarkup(rows), parse_mode=ParseMode.HTML)


async def show_category_products(query, context, category):
    with closing(db()) as conn:
        products = conn.execute(
            "SELECT * FROM products WHERE active=1 AND category=? ORDER BY name COLLATE NOCASE",
            (category,)
        ).fetchall()
    if not products:
        await render(query, context, "No products in this category.", reply_markup=back_kb("shop"))
        return
    rows = [[styled_button(f"{p['emoji']} {p['name']}", callback_data=f"prod:{p['id']}", style="primary")] for p in products]
    rows.append([styled_button("👈 Categories", callback_data="shop", style="primary")])
    await render(query, context, f"📁 <b>{category}</b>\n\nChoose a product:",
                  reply_markup=InlineKeyboardMarkup(rows), parse_mode=ParseMode.HTML)


async def show_product_plans(query, context, product_id):
    with closing(db()) as conn:
        product = conn.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
        plans = conn.execute(
            "SELECT * FROM plans WHERE product_id=? AND active=1", (product_id,)
        ).fetchall()
    user = get_user(query.from_user.id)
    is_reseller = bool(user["is_reseller"]) if user else False
    rows = []
    for pl in plans:
        price = pl["reseller_price"] if is_reseller else pl["price"]
        rows.append([styled_button(
            f"🛒 {pl['days']} Days - ₹{price:g}", callback_data=f"plan:{pl['id']}", style="success"
        )])
    rows.append([styled_button("👈 Back", style="primary", callback_data="shop")])
    text = product["welcome_text"] or f"{custom_emoji(product['emoji'])} <b>{product['name']}</b>"
    markup = InlineKeyboardMarkup(rows)
    await render(query, context, text, reply_markup=markup,
                 photo=(product["image_file_id"] if "image_file_id" in product.keys() else None) or None,
                 video=(None if ("image_file_id" in product.keys() and product["image_file_id"]) else product["video_file_id"] or None))


async def confirm_plan(query, context, plan_id):
    with closing(db()) as conn:
        plan = conn.execute("SELECT * FROM plans WHERE id=?", (plan_id,)).fetchone()
        product = conn.execute("SELECT * FROM products WHERE id=?", (plan["product_id"],)).fetchone()
    user = get_user(query.from_user.id)
    is_reseller = bool(user["is_reseller"])
    price = plan["reseller_price"] if is_reseller else plan["price"]
    rows = [[styled_button("✅ Confirm Payment", callback_data=f"buy:{plan_id}", style="success")],
            [styled_button("👈 Back", style="primary", callback_data=f"prod:{product['id']}")]]
    await render(query, context, 
        f"{custom_emoji(product['emoji'])} <b>{product['name']}</b>\n\n"
        f"{custom_emoji('📅')} Duration: {plan['days']} Days\n{custom_emoji('💰')} Price: ₹{price:g}\n\n"
        f"Your balance: ₹{user['balance']:g}",
        reply_markup=InlineKeyboardMarkup(rows), parse_mode=ParseMode.HTML,
    )


async def buy_plan(query, context, plan_id):
    user = get_user(query.from_user.id)
    with closing(db()) as conn:
        plan = conn.execute("SELECT * FROM plans WHERE id=?", (plan_id,)).fetchone()
        product = conn.execute("SELECT * FROM products WHERE id=?", (plan["product_id"],)).fetchone()
    price = plan["reseller_price"] if user["is_reseller"] else plan["price"]

    if user["balance"] < price:
        rows = InlineKeyboardMarkup([
            [styled_button("💰 Deposit Now", callback_data="deposit", style="success")],
            [styled_button("👈 Back", style="primary", callback_data=f"prod:{product['id']}")],
        ])
        await render(query, context, 
            f"{custom_emoji('⚠️')} <b>Insufficient Balance</b>\n\n"
            f"{custom_emoji(product['emoji'])} {product['name']} — {plan['days']} Days costs ₹{price:g}, "
            f"but your balance is ₹{user['balance']:g}.\n\n"
            f"Please deposit at least ₹{price - user['balance']:g} more to continue.",
            reply_markup=rows, parse_mode=ParseMode.HTML,
        )
        return

    with closing(db()) as conn, conn:
        conn.execute("UPDATE users SET balance = balance - ? WHERE user_id=?", (price, user["user_id"]))
        cur = conn.execute(
            "INSERT INTO orders(user_id, product_id, plan_id, price_paid, created_at) VALUES(?,?,?,?,?)",
            (user["user_id"], product["id"], plan["id"], price, int(time.time())),
        )
        order_id = cur.lastrowid

        # referral bonus on first purchase only
        if user["referred_by"] and not user["referral_credited"]:
            conn.execute("UPDATE users SET balance = balance + ? WHERE user_id=?",
                         (REFERRAL_BONUS, user["referred_by"]))
            conn.execute("UPDATE users SET referral_credited=1 WHERE user_id=?", (user["user_id"],))
            try:
                await context.bot.send_message(
                    user["referred_by"],
                    f"{custom_emoji('🔗')} You earned ₹{REFERRAL_BONUS:g} referral bonus — your referral made a purchase!",
                    parse_mode=ParseMode.HTML,
                )
            except Exception:
                pass

    await render(query, context, 
        f"{custom_emoji('✅')} Order placed! Waiting for admin to send your item. You'll be notified here.",
        reply_markup=back_kb(), parse_mode=ParseMode.HTML,
    )

    uname = f"@{query.from_user.username}" if query.from_user.username else query.from_user.full_name
    rows = InlineKeyboardMarkup([[styled_button("📤 Send Item to Buyer", callback_data=f"deliver:{order_id}", style="success")]])
    for admin_id in admin_ids():
        try:
            await context.bot.send_message(
                admin_id,
                f"{custom_emoji('🆕')} <b>New Order</b>\n\n"
                f"{custom_emoji('👤')} {uname} (<code>{user['user_id']}</code>)\n"
                f"{custom_emoji(product['emoji'])} {product['name']} — {plan['days']} Days\n"
                f"{custom_emoji('💰')} ₹{price:g}\n🆔 Order #{order_id}",
                reply_markup=rows, parse_mode=ParseMode.HTML,
            )
        except Exception:
            pass


async def deliver_order_start(query, context, order_id):
    if not is_admin(query.from_user.id):
        return
    clear_stray_flags(context)
    context.user_data["admin_action"] = None
    context.user_data["deliver_order_id"] = order_id
    await query.message.reply_text(
        f"Send the content to deliver for order #{order_id} "
        f"(text, photo, or file) — it will be forwarded to the buyer."
    )
    context.user_data["awaiting_delivery"] = True


async def handle_delivery_content(update: Update, context: ContextTypes.DEFAULT_TYPE):
    order_id = context.user_data.pop("deliver_order_id", None)
    context.user_data["awaiting_delivery"] = False
    if order_id is None:
        return
    with closing(db()) as conn:
        order = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        product = conn.execute("SELECT * FROM products WHERE id=?", (order["product_id"],)).fetchone()
        plan = conn.execute("SELECT * FROM plans WHERE id=?", (order["plan_id"],)).fetchone()
    await context.bot.send_message(
        order["user_id"],
        f"{custom_emoji('🎁')} <b>Your item has been delivered!</b>\n{custom_emoji(product['emoji'])} {product['name']} — {plan['days']} Days",
        parse_mode=ParseMode.HTML,
    )
    await update.message.copy(chat_id=order["user_id"])
    with closing(db()) as conn, conn:
        conn.execute("UPDATE orders SET status='delivered' WHERE id=?", (order_id,))
    await update.message.reply_text(f"{custom_emoji('✅')} Delivered to buyer.", parse_mode=ParseMode.HTML)


# --------------------------------------------------------------------------
# PROFILE
# --------------------------------------------------------------------------

async def show_profile(query, context):
    user = get_user(query.from_user.id)
    text = (
        "╭━━━━━━━━━━━━━━━━━━━━╮\n"
        f"{custom_emoji('👤')} <b>My Profile</b> {custom_emoji('👤')}\n"
        "╰━━━━━━━━━━━━━━━━━━━━╯\n\n"
        f"{custom_emoji('👤')} Name: {query.from_user.full_name}\n"
        f"🆔 User ID: <code>{user['user_id']}</code>\n\n"
        f"{custom_emoji('💰')} Current Balance: ₹{user['balance']:g}\n\n"
        f"{custom_emoji('🪪')} Add balance and enjoy your packages!"
    )
    rows = InlineKeyboardMarkup([
        [styled_button("💰 Deposit", callback_data="deposit", style="success")],
        [styled_button("👈 Back", style="primary", callback_data="menu")],
    ])
    await render(query, context, text, reply_markup=rows, parse_mode=ParseMode.HTML)


async def show_my_items(query, context):
    with closing(db()) as conn:
        orders = conn.execute(
            "SELECT o.*, p.name as pname, p.emoji, pl.days FROM orders o "
            "JOIN products p ON p.id=o.product_id JOIN plans pl ON pl.id=o.plan_id "
            "WHERE o.user_id=? ORDER BY o.created_at DESC", (query.from_user.id,)
        ).fetchall()
    if not orders:
        await render(query, context, "You don't have any items yet.", reply_markup=back_kb())
        return
    lines = [f"{custom_emoji('🍷')} <b>My Items</b>\n"]
    for o in orders:
        lines.append(f"{custom_emoji(o['emoji'])} {o['pname']} — {o['days']} Days — {o['status']}")
    await render(query, context, "\n".join(lines), reply_markup=back_kb(), parse_mode=ParseMode.HTML)


# --------------------------------------------------------------------------
# USER HISTORY, DAILY REWARD, AND DOWNLOAD LIBRARY
# --------------------------------------------------------------------------

async def show_history(query, context):
    uid = query.from_user.id
    with closing(db()) as conn:
        orders = conn.execute(
            "SELECT o.id, o.price_paid, o.status, o.created_at, p.name AS pname "
            "FROM orders o JOIN products p ON p.id=o.product_id "
            "WHERE o.user_id=? ORDER BY o.created_at DESC LIMIT 10", (uid,)
        ).fetchall()
        deposits = conn.execute(
            "SELECT id, amount, status, created_at FROM deposits "
            "WHERE user_id=? ORDER BY created_at DESC LIMIT 10", (uid,)
        ).fetchall()
    events = []
    for row in orders:
        events.append((row["created_at"] or 0,
            f"🛒 Order #{row['id']} — {row['pname']} — ₹{row['price_paid']:g} — {row['status']}"))
    for row in deposits:
        events.append((row["created_at"] or 0,
            f"💳 Deposit #{row['id']} — ₹{row['amount']:g} — {row['status']}"))
    events.sort(key=lambda x: x[0], reverse=True)
    if not events:
        body = "No orders or deposits yet. Visit the store to get started."
    else:
        body = "\n".join(datetime.fromtimestamp(ts).strftime("%d %b %Y") + " · " + label for ts, label in events[:15])
    await render(query, context, f"🧾 <b>Account History</b>\n\n{body}", reply_markup=back_kb("menu"), parse_mode=ParseMode.HTML)


async def claim_daily_reward(query, context):
    uid = query.from_user.id
    today = datetime.now().date().isoformat()
    with closing(db()) as conn, conn:
        existing = conn.execute(
            "SELECT amount FROM daily_rewards WHERE user_id=? AND reward_date=?", (uid, today)
        ).fetchone()
        if existing:
            await render(query, context,
                f"🎲 You already claimed today's reward of ₹{existing['amount']:g}. Come back tomorrow!",
                reply_markup=back_kb("menu"))
            return
        amount = round(random.uniform(1, 5), 2)
        conn.execute("INSERT INTO daily_rewards(user_id,reward_date,amount) VALUES(?,?,?)", (uid, today, amount))
        conn.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (amount, uid))
    await render(query, context,
        f"🎉 <b>Daily reward claimed!</b>\n\nYou received ₹{amount:.2f}.\nYour balance has been updated.",
        reply_markup=back_kb("menu"), parse_mode=ParseMode.HTML)


async def show_downloads(query, context):
    with closing(db()) as conn:
        rows = conn.execute("SELECT id,title,description FROM downloads ORDER BY added_at DESC LIMIT 30").fetchall()
    if not rows:
        await render(query, context, "⬇️ <b>Download Library</b>\n\nNo files have been published yet.", reply_markup=back_kb("menu"), parse_mode=ParseMode.HTML)
        return
    buttons = [[styled_button(f"📄 {r['title'][:45]}", callback_data=f"dl:{r['id']}", style="primary")] for r in rows]
    buttons.append([styled_button("👈 Back", callback_data="menu", style="primary")])
    details = "\n".join(f"• <b>{r['title']}</b> — {r['description']}" for r in rows)
    await render(query, context, f"⬇️ <b>Download Library</b>\n\n{details}", reply_markup=InlineKeyboardMarkup(buttons), parse_mode=ParseMode.HTML)


async def send_download(query, context, download_id):
    with closing(db()) as conn:
        item = conn.execute("SELECT * FROM downloads WHERE id=?", (download_id,)).fetchone()
    if not item:
        await query.answer("File not found.", show_alert=True)
        return
    await context.bot.send_document(query.message.chat_id, item["file_id"], caption=item["title"])


# --------------------------------------------------------------------------
# DEPOSIT
# --------------------------------------------------------------------------

async def show_deposit(query, context):
    text = (
        "╭━━━━━━━━━━━━━━━━━━━━╮\n"
        f"{custom_emoji('🪪')} <b>Deposit Balance</b> {custom_emoji('🪪')}\n"
        "╰━━━━━━━━━━━━━━━━━━━━╯\n\n"
        f"{custom_emoji('💰')} Select Deposit Amount {custom_emoji('💰')}\n\n"
        f"{custom_emoji('⚡')} Fast & Secure {custom_emoji('⚡')}\n"
        f"{custom_emoji('🔒')} Admin Approval Required {custom_emoji('🔒')}\n\n"
        f"{custom_emoji('👇')} Choose Amount {custom_emoji('👇')}"
    )
    rows = InlineKeyboardMarkup([
        [styled_button("₹99", callback_data="dep:99", style="primary")],
        [styled_button("₹299", callback_data="dep:299", style="primary"),
         styled_button("₹599", callback_data="dep:599", style="primary")],
        [styled_button("💳 Custom Amount", callback_data="dep:custom", style="success")],
        [styled_button("👈 Back", style="primary", callback_data="menu")],
    ])
    await render(query, context, text, reply_markup=rows, parse_mode=ParseMode.HTML)


async def deposit_custom_start(query, context):
    context.user_data["awaiting_custom_amount"] = True
    await render(query, context, 
        f"{custom_emoji('😽')} How much do you want to deposit?\n{custom_emoji('💰')} Type the amount (₹) and send it.",
        reply_markup=back_kb("deposit"), parse_mode=ParseMode.HTML,
    )


async def deposit_custom_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        amount = float(update.message.text.strip())
        if not (1 <= amount <= 100000):
            raise ValueError
    except (ValueError, AttributeError):
        await update.message.reply_text("Please send a valid amount between ₹1 and ₹100,000.")
        return
    context.user_data["awaiting_custom_amount"] = False
    await start_deposit_flow(update.effective_user.id, amount, update, context)


async def deposit_fixed_amount(query, context, amount):
    await start_deposit_flow(query.from_user.id, amount, query, context)


async def start_deposit_flow(user_id, amount, update_or_query, context):
    if not (1 <= float(amount) <= 100000):
        chat_id = update_or_query.effective_chat.id if hasattr(update_or_query, "effective_chat") else update_or_query.message.chat_id
        await context.bot.send_message(chat_id, "Deposit amount must be between ₹1 and ₹100,000.")
        return
    context.user_data["deposit_amount"] = float(amount)
    context.user_data["awaiting_screenshot"] = True
    qr = get_setting("qr_image_file_id")
    caption = (
        f"{custom_emoji('💳')} Deposit ₹{amount:g}\n\n"
        f"{custom_emoji('📲')} Scan The QR Code\n"
        f"{custom_emoji('💰')} Pay Exactly ₹{amount:g}\n\n"
        f"{custom_emoji('📸')} Payment Ke Baad Screenshot Send Karo\n\n"
        f"{custom_emoji('⏳')} Admin Verify Karega."
    )
    chat_id = update_or_query.effective_chat.id if hasattr(update_or_query, "effective_chat") else update_or_query.message.chat_id
    if qr:
        await context.bot.send_photo(chat_id, qr, caption=caption, parse_mode=ParseMode.HTML)
    else:
        await context.bot.send_message(chat_id, caption + "\n\n(No QR code set by admin yet.)", parse_mode=ParseMode.HTML)
    await context.bot.send_message(chat_id, f"{custom_emoji('📸')} Now send your payment screenshot here.", parse_mode=ParseMode.HTML)


async def handle_screenshot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("awaiting_screenshot"):
        return
    amount = context.user_data.pop("deposit_amount", 0)
    context.user_data["awaiting_screenshot"] = False
    photo_id = update.message.photo[-1].file_id if update.message.photo else None
    user = update.effective_user
    with closing(db()) as conn, conn:
        cur = conn.execute(
            "INSERT INTO deposits(user_id, amount, screenshot_file_id, created_at) VALUES(?,?,?,?)",
            (user.id, amount, photo_id, int(time.time())),
        )
        deposit_id = cur.lastrowid
    await update.message.reply_text(f"{custom_emoji('✅')} Screenshot received. Waiting for admin approval.", parse_mode=ParseMode.HTML)

    rows = InlineKeyboardMarkup([[
        styled_button("✅ Approve", callback_data=f"dep_approve:{deposit_id}", style="success"),
        styled_button("❌ Reject", callback_data=f"dep_reject:{deposit_id}", style="danger"),
    ]])
    uname = f"@{user.username}" if user.username else user.full_name
    caption = (
        f"{custom_emoji('🪙')} <b>Deposit Request</b>\n\n"
        f"{custom_emoji('👤')} {uname} (<code>{user.id}</code>)\n{custom_emoji('💰')} ₹{amount:g}"
    )
    for admin_id in admin_ids():
        try:
            if photo_id:
                await context.bot.send_photo(admin_id, photo_id, caption=caption, reply_markup=rows, parse_mode=ParseMode.HTML)
            else:
                await context.bot.send_message(admin_id, caption, reply_markup=rows, parse_mode=ParseMode.HTML)
        except Exception:
            pass


async def deposit_decision(query, context, deposit_id, approve):
    if not is_admin(query.from_user.id):
        return
    with closing(db()) as conn:
        dep = conn.execute("SELECT * FROM deposits WHERE id=?", (deposit_id,)).fetchone()
    if dep is None or dep["status"] != "pending":
        await query.answer("Already processed.", show_alert=True)
        return
    with closing(db()) as conn, conn:
        if approve:
            conn.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (dep["amount"], dep["user_id"]))
            conn.execute("UPDATE deposits SET status='approved' WHERE id=?", (deposit_id,))
        else:
            conn.execute("UPDATE deposits SET status='rejected' WHERE id=?", (deposit_id,))
    try:
        if approve:
            await context.bot.send_message(dep["user_id"], f"{custom_emoji('✅')} Your deposit of ₹{dep['amount']:g} was approved and added to your balance.", parse_mode=ParseMode.HTML)
        else:
            await context.bot.send_message(dep["user_id"], f"{custom_emoji('❌')} Your deposit of ₹{dep['amount']:g} was rejected. Contact support.", parse_mode=ParseMode.HTML)
    except Exception:
        pass
    approved_tag = f"{custom_emoji('✅')} Approved" if approve else f"{custom_emoji('❌')} Rejected"
    await query.edit_message_caption(caption=(query.message.caption or "") + f"\n\n{approved_tag}", parse_mode=ParseMode.HTML) \
        if query.message.caption else await query.edit_message_text((query.message.text or "") + f"\n\n{approved_tag}", parse_mode=ParseMode.HTML)


# --------------------------------------------------------------------------
# STATIC INFO PAGES (settings-driven)
# --------------------------------------------------------------------------

async def show_howto(query, context):
    video = get_setting("howto_video_file_id")
    if video:
        await render(query, context, f"{custom_emoji('❓')} How To Use", reply_markup=back_kb(), video=video)
    else:
        await render(query, context, "How-to-use video not set yet.", reply_markup=back_kb())


async def show_proof(query, context):
    link = get_setting("proof_channel_link")
    text = (
        f"{custom_emoji('🧾')} ─── Payment Proof ─── {custom_emoji('🧾')}\n\n"
        f"{custom_emoji('✅')} Verified Payment Proofs — Check Karen\n\n"
        f"{custom_emoji('👇')} Visit Our Proof Channel Below"
    )
    rows = [[styled_button("🧾 Proof Channel", url=link, style="primary")]] if link else []
    rows.append([styled_button("👈 Back", style="primary", callback_data="menu")])
    await render(query, context, text, reply_markup=InlineKeyboardMarkup(rows), parse_mode=ParseMode.HTML)


async def show_updates(query, context):
    link = get_setting("update_channel_link")
    rows = [[styled_button("📢 Updates Channel", url=link, style="primary")]] if link else []
    rows.append([styled_button("👈 Back", style="primary", callback_data="menu")])
    await render(query, context, f"{custom_emoji('📢')} Latest updates:", reply_markup=InlineKeyboardMarkup(rows), parse_mode=ParseMode.HTML)


async def show_refer(query, context):
    bot_username = (await context.bot.get_me()).username
    link = f"https://t.me/{bot_username}?start={query.from_user.id}"
    await render(query, context, 
        f"{custom_emoji('🔗')} <b>Refer & Earn</b>\n\n"
        f"Share your link. When someone joins and makes their first purchase, "
        f"you earn ₹{REFERRAL_BONUS:g}.\n\n<code>{link}</code>",
        reply_markup=back_kb(), parse_mode=ParseMode.HTML,
    )


async def show_support(query, context):
    contact_link = get_setting("contact_link", "https://t.me/Officialrdxgamer")
    text = f"{custom_emoji('💬')} Contact\n\n{custom_emoji('📩')} Send your message or a photo (with or without caption)."
    rows = [[styled_button("👤 Direct Contact", url=contact_link, style="primary")]] if contact_link else []
    rows.append([styled_button("👈 Back", style="primary", callback_data="menu")])
    clear_stray_flags(context)
    context.user_data["awaiting_support"] = True
    await render(query, context, text, reply_markup=InlineKeyboardMarkup(rows), parse_mode=ParseMode.HTML)


async def handle_support_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("awaiting_support"):
        return
    user = update.effective_user
    uname = f"@{user.username}" if user.username else user.full_name
    for admin_id in admin_ids():
        try:
            sent = await context.bot.send_message(
                admin_id, f"{custom_emoji('💬')} Message from {uname} (<code>{user.id}</code>):", parse_mode=ParseMode.HTML
            )
            forwarded = await update.message.copy(chat_id=admin_id)
            with closing(db()) as conn, conn:
                conn.execute(
                    "INSERT OR REPLACE INTO support_map(admin_msg_id, user_id) VALUES(?,?)",
                    (forwarded.message_id, user.id),
                )
        except Exception:
            pass
    await update.message.reply_text(f"{custom_emoji('✅')} Message sent to support.", parse_mode=ParseMode.HTML)


async def handle_admin_reply(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin replies to a forwarded support message -> relayed to the user."""
    if not is_admin(update.effective_user.id) or not update.message.reply_to_message:
        return
    replied_id = update.message.reply_to_message.message_id
    with closing(db()) as conn:
        row = conn.execute("SELECT user_id FROM support_map WHERE admin_msg_id=?", (replied_id,)).fetchone()
    if row:
        await update.message.copy(chat_id=row["user_id"])
        await update.message.reply_text(f"{custom_emoji('✅')} Reply sent to user.", parse_mode=ParseMode.HTML)


# --------------------------------------------------------------------------
# ADMIN PANEL
# --------------------------------------------------------------------------

def admin_menu_kb():
    rows = [
        [styled_button("➕ Add Item", callback_data="adm_additem", style="success"),
         styled_button("✏️ Edit Item", callback_data="adm_edititem", style="primary")],
        [styled_button("🗑️ Remove Item", callback_data="adm_removeitem", style="danger")],
        [styled_button("📋 List Products", callback_data="adm_listproducts", style="primary")],
        [styled_button("⬆️ Add Download File", callback_data="adm_adddownload", style="success")],
        [styled_button("💰 Add Balance", callback_data="adm_addbal", style="success"),
         styled_button("➖ Remove Balance", callback_data="adm_rembal", style="danger")],
        [styled_button("👁️ View Profile", callback_data="adm_viewprofile", style="primary")],
        [styled_button("📢 Broadcast", callback_data="adm_broadcast", style="primary")],
        [styled_button("👑 Make Reseller", callback_data="adm_makereseller", style="success"),
         styled_button("👤 Remove Reseller", callback_data="adm_remreseller", style="danger")],
        [styled_button("🛠️ Add Admin", callback_data="adm_addadmin", style="success"),
         styled_button("🚫 Remove Admin", callback_data="adm_remadmin", style="danger")],
        [styled_button("📋 List Admins", callback_data="adm_listadmins", style="primary")],
        [styled_button("✍️ Change Welcome", callback_data="adm_welcome", style="primary")],
        [styled_button("🖼️ Change QR Code", callback_data="adm_qr", style="primary")],
        [styled_button("🔗 Change Proof Link", callback_data="adm_prooflink", style="primary")],
        [styled_button("📢 Change Update Link", callback_data="adm_updatelink", style="primary")],
        [styled_button("🎬 Change How-To Video", callback_data="adm_howto", style="primary")],
        [styled_button("📇 Change Contact Link", callback_data="adm_contact", style="primary")],
        [styled_button("📊 Status", callback_data="adm_status", style="primary")],
        [styled_button("👈 Back", style="primary", callback_data="menu")],
    ]
    return InlineKeyboardMarkup(rows)


async def show_admin_panel(query, context):
    if not is_admin(query.from_user.id):
        await query.answer("Not authorized.", show_alert=True)
        return
    await render(query, context, "🛠️ <b>Admin Panel</b>", reply_markup=admin_menu_kb(), parse_mode=ParseMode.HTML)


async def show_status(query, context):
    with closing(db()) as conn:
        total_users = conn.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]
        total_resellers = conn.execute("SELECT COUNT(*) c FROM users WHERE is_reseller=1").fetchone()["c"]
        total_sales = conn.execute("SELECT COALESCE(SUM(price_paid),0) s FROM orders").fetchone()["s"]
        total_orders = conn.execute("SELECT COUNT(*) c FROM orders").fetchone()["c"]
    text = (
        f"📊 <b>Status</b>\n\n"
        f"{custom_emoji('👤')} Total Users: {total_users}\n"
        f"{custom_emoji('👑')} Total Resellers: {total_resellers}\n"
        f"{custom_emoji('🛒')} Total Orders: {total_orders}\n"
        f"{custom_emoji('💰')} Total Sales: ₹{total_sales:g}"
    )
    await render(query, context, text, reply_markup=back_kb("admin"), parse_mode=ParseMode.HTML)


# --- Generic "admin waits for next message" pattern ------------------------
# context.user_data["admin_action"] holds what we're waiting for.

def clear_stray_flags(context):
    """Reset any other flow's 'waiting for a message' flags. Called before
    starting a fresh admin action or user flow so an abandoned earlier
    flow (e.g. someone tapped Deposit > Custom Amount and never finished
    it) can never intercept text meant for a different flow."""
    for key in ("awaiting_custom_amount", "awaiting_screenshot", "awaiting_support", "awaiting_delivery"):
        context.user_data[key] = False


async def admin_prompt(query, context, action, prompt_text):
    if not is_admin(query.from_user.id):
        return
    clear_stray_flags(context)
    context.user_data["admin_action"] = action
    context.user_data["admin_wizard"] = {}
    await render(query, context, prompt_text, reply_markup=back_kb("admin"))


def product_list_text():
    """Product ID lookup list — used before Remove/Edit Item prompts so the
    admin doesn't have to guess an ID."""
    with closing(db()) as conn:
        products = conn.execute("SELECT id, emoji, name FROM products WHERE active=1 ORDER BY id").fetchall()
    if not products:
        return "No products yet."
    return "\n".join(f"🆔 <code>{p['id']}</code> — {p['emoji']} {p['name']}" for p in products)


async def admin_prompt_with_products(query, context, action, prompt_text):
    """Same as admin_prompt(), but prefixes the prompt with the current
    product ID list so the admin can see which ID to type."""
    if not is_admin(query.from_user.id):
        return
    clear_stray_flags(context)
    context.user_data["admin_action"] = action
    context.user_data["admin_wizard"] = {}
    text = f"{product_list_text()}\n\n{prompt_text}"
    await render(query, context, text, reply_markup=back_kb("admin"), parse_mode=ParseMode.HTML)


async def edit_product_menu(chat_id, context, product_id):
    """Per-product edit hub: welcome text, video, and plan management —
    reachable after picking a product ID from Edit Item."""
    with closing(db()) as conn:
        product = conn.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
    if not product:
        await render_to_chat(chat_id, context, "Product not found.", reply_markup=back_kb("admin"))
        return
    text = (
        f"✏️ <b>Edit Product</b>\n\n"
        f"{custom_emoji(product['emoji'])} <b>{product['name']}</b> (ID {product['id']})\n"
        f"🖼️ Photo: {'set' if product['image_file_id'] else 'none'}\n"
        f"🎬 Video: {'set' if product['video_file_id'] else 'none'}"
    )
    rows = InlineKeyboardMarkup([
        [styled_button("✏️ Edit Welcome Text", callback_data=f"editprod_welcome:{product_id}", style="primary")],
        [styled_button("🖼️ Edit Product Photo", callback_data=f"editprod_image:{product_id}", style="primary")],
        [styled_button("🎬 Edit Video", callback_data=f"editprod_video:{product_id}", style="primary")],
        [styled_button("📋 Manage Plans", callback_data=f"editprod_plans:{product_id}", style="primary")],
        [styled_button("👈 Back", callback_data="adm_edititem", style="primary")],
    ])
    await render_to_chat(chat_id, context, text, reply_markup=rows, parse_mode=ParseMode.HTML)


async def edit_plans_menu(chat_id, context, product_id):
    """Lists every plan on a product as a tappable button, plus Add Plan."""
    with closing(db()) as conn:
        product = conn.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
        plans = conn.execute(
            "SELECT * FROM plans WHERE product_id=? AND active=1 ORDER BY id", (product_id,)
        ).fetchall()
    rows = []
    for pl in plans:
        rows.append([styled_button(
            f"🛒 {pl['days']}d — ₹{pl['price']:g} / ₹{pl['reseller_price']:g}",
            callback_data=f"editplan:{pl['id']}", style="primary",
        )])
    rows.append([styled_button("➕ Add Plan", callback_data=f"addplan_for:{product_id}", style="success")])
    rows.append([styled_button("👈 Back", callback_data=f"editprodmenu:{product_id}", style="primary")])
    name = product["name"] if product else "?"
    text = f"📋 <b>Plans for {name}</b>\n\nTap a plan to edit its days/price or remove it."
    if not plans:
        text += "\n\n(No plans yet — tap Add Plan below.)"
    await render_to_chat(chat_id, context, text, reply_markup=InlineKeyboardMarkup(rows), parse_mode=ParseMode.HTML)


async def edit_plan_detail(chat_id, context, plan_id):
    with closing(db()) as conn:
        plan = conn.execute("SELECT * FROM plans WHERE id=?", (plan_id,)).fetchone()
    if not plan:
        await render_to_chat(chat_id, context, "Plan not found.", reply_markup=back_kb("admin"))
        return
    rows = InlineKeyboardMarkup([
        [styled_button("✏️ Edit Days/Price", callback_data=f"editplanfields:{plan_id}", style="primary")],
        [styled_button("🗑️ Remove Plan", callback_data=f"removeplan:{plan_id}", style="danger")],
        [styled_button("👈 Back", callback_data=f"editprod_plans:{plan['product_id']}", style="primary")],
    ])
    text = (
        f"🛒 <b>Plan #{plan['id']}</b>\n\n"
        f"📅 Days: {plan['days']}\n💰 Price: ₹{plan['price']:g}\n👑 Reseller Price: ₹{plan['reseller_price']:g}"
    )
    await render_to_chat(chat_id, context, text, reply_markup=rows, parse_mode=ParseMode.HTML)


async def handle_admin_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Central router for all admin free-text/photo/video input flows."""
    if not is_admin(update.effective_user.id):
        return False
    action = context.user_data.get("admin_action")
    if not action:
        return False

    msg = update.message
    wiz = context.user_data.setdefault("admin_wizard", {})

    if action == "download_title":
        title = (msg.text or "").strip()
        if not title:
            await msg.reply_text("Please enter a file title.")
            return True
        wiz["download_title"] = title[:100]
        context.user_data["admin_action"] = "download_description"
        await msg.reply_text("Send a short description (or type skip):")
        return True

    if action == "download_description":
        wiz["download_description"] = "" if (msg.text or "").strip().lower() == "skip" else (msg.text or "")[:300]
        context.user_data["admin_action"] = "download_file"
        await msg.reply_text("Now upload the document file:")
        return True

    if action == "download_file":
        if not msg.document:
            await msg.reply_text("Please upload a document file.")
            return True
        with closing(db()) as conn, conn:
            conn.execute(
                "INSERT INTO downloads(title,description,file_id,added_at) VALUES(?,?,?,?)",
                (wiz["download_title"], wiz.get("download_description", ""), msg.document.file_id, int(time.time()))
            )
        context.user_data["admin_action"] = None
        context.user_data["admin_wizard"] = {}
        await msg.reply_text("Download file published successfully.")
        return True

    if action == "additem_name":
        wiz["name"] = (msg.text or "").strip()[:80]
        if not wiz["name"]:
            await msg.reply_text("Please enter a product name.")
            return True
        context.user_data["admin_action"] = "additem_category"
        await msg.reply_text("Enter category: Android Non-Root / Android Root / iPhone/iOS / PC (legal software or services only):")
        return True

    if action == "additem_category":
        wiz["category"] = (msg.text or "General").strip()[:50] or "General"
        context.user_data["admin_action"] = "additem_image"
        await msg.reply_text("Upload the product photo/logo, or type skip:")
        return True

    if action == "additem_image":
        if msg.photo:
            wiz["image_file_id"] = msg.photo[-1].file_id
        elif msg.text and msg.text.strip().lower() in ("skip", "/skip"):
            wiz["image_file_id"] = None
        else:
            await msg.reply_text("Please upload a photo, or type skip.")
            return True
        context.user_data["admin_action"] = "additem_video"
        await msg.reply_text("Send an optional product demo video, or type skip:")
        return True

    if action == "additem_video":
        if msg.video:
            wiz["video_file_id"] = msg.video.file_id
        elif msg.text and msg.text.strip().lower() in ("skip", "/skip"):
            wiz["video_file_id"] = None
        else:
            await msg.reply_text("Please send a video, or type skip.")
            return True
        context.user_data["admin_action"] = "additem_welcome"
        await msg.reply_text("Send the welcome text for this product (custom emoji allowed).")
        return True

    if action == "additem_welcome":
        wiz["welcome_text"] = msg.text_html or msg.text
        wiz["emoji"] = "📦"
        with closing(db()) as conn, conn:
            cur = conn.execute(
                "INSERT INTO products(name, category, emoji, welcome_text, video_file_id, image_file_id) VALUES(?,?,?,?,?,?)",
                (wiz["name"], wiz.get("category", "General"), wiz["emoji"], wiz["welcome_text"], wiz.get("video_file_id"), wiz.get("image_file_id")),
            )
            wiz["product_id"] = cur.lastrowid
        context.user_data["admin_action"] = "additem_days"
        await msg.reply_text("Product created. Now enter days for the first plan:")
        return True

    if action == "additem_days":
        try:
            wiz["days"] = int(msg.text.strip())
        except ValueError:
            await msg.reply_text("Please send a number of days.")
            return True
        context.user_data["admin_action"] = "additem_price"
        await msg.reply_text("Enter normal user price:")
        return True

    if action == "additem_price":
        try:
            wiz["price"] = float(msg.text.strip())
        except ValueError:
            await msg.reply_text("Please send a valid price.")
            return True
        context.user_data["admin_action"] = "additem_resprice"
        await msg.reply_text("Enter reseller price:")
        return True

    if action == "additem_resprice":
        try:
            wiz["reseller_price"] = float(msg.text.strip())
        except ValueError:
            await msg.reply_text("Please send a valid price.")
            return True
        with closing(db()) as conn, conn:
            conn.execute(
                "INSERT INTO plans(product_id, days, price, reseller_price) VALUES(?,?,?,?)",
                (wiz["product_id"], wiz["days"], wiz["price"], wiz["reseller_price"]),
            )
        rows = InlineKeyboardMarkup([
            [styled_button("➕ Add More Plans", callback_data=f"adm_addmoreplan:{wiz['product_id']}", style="primary")],
            [styled_button("✅ Done", callback_data="admin", style="success")],
        ])
        context.user_data["admin_action"] = None
        await msg.reply_text(f"{custom_emoji('✅')} Plan added to shop.", reply_markup=rows, parse_mode=ParseMode.HTML)
        return True

    if action == "addmoreplan_days":
        try:
            wiz["days"] = int(msg.text.strip())
        except ValueError:
            await msg.reply_text("Please send a number of days.")
            return True
        context.user_data["admin_action"] = "addmoreplan_price"
        await msg.reply_text("Enter normal user price:")
        return True

    if action == "addmoreplan_price":
        try:
            wiz["price"] = float(msg.text.strip())
        except ValueError:
            await msg.reply_text("Please send a valid price.")
            return True
        context.user_data["admin_action"] = "addmoreplan_resprice"
        await msg.reply_text("Enter reseller price:")
        return True

    if action == "addmoreplan_resprice":
        try:
            wiz["reseller_price"] = float(msg.text.strip())
        except ValueError:
            await msg.reply_text("Please send a valid price.")
            return True
        with closing(db()) as conn, conn:
            conn.execute(
                "INSERT INTO plans(product_id, days, price, reseller_price) VALUES(?,?,?,?)",
                (wiz["product_id"], wiz["days"], wiz["price"], wiz["reseller_price"]),
            )
        # Loop back to the same Add More / Done choice — unlimited plans per
        # product, not capped at one extra like before.
        rows = InlineKeyboardMarkup([
            [styled_button("➕ Add More Plans", callback_data=f"adm_addmoreplan:{wiz['product_id']}", style="primary")],
            [styled_button("✅ Done", callback_data="admin", style="success")],
        ])
        context.user_data["admin_action"] = None
        await msg.reply_text(f"{custom_emoji('✅')} Another plan added.", reply_markup=rows, parse_mode=ParseMode.HTML)
        return True

    if action == "removeitem_id":
        try:
            pid = int(msg.text.strip())
        except ValueError:
            await msg.reply_text("Send a valid product ID (a number).")
            return True
        with closing(db()) as conn:
            product = conn.execute("SELECT * FROM products WHERE id=? AND active=1", (pid,)).fetchone()
        if not product:
            await msg.reply_text("No active product with that ID. Check the list above and try again.")
            return True
        with closing(db()) as conn, conn:
            conn.execute("UPDATE products SET active=0 WHERE id=?", (pid,))
        context.user_data["admin_action"] = None
        await msg.reply_text(f"{custom_emoji('✅')} Removed: {product['emoji']} {product['name']}", parse_mode=ParseMode.HTML)
        return True

    if action == "edititem_id":
        try:
            pid = int(msg.text.strip())
        except ValueError:
            await msg.reply_text("Send a valid product ID (a number).")
            return True
        with closing(db()) as conn:
            product = conn.execute("SELECT * FROM products WHERE id=? AND active=1", (pid,)).fetchone()
        if not product:
            await msg.reply_text("No active product with that ID. Check the list above and try again.")
            return True
        context.user_data["admin_action"] = None
        await edit_product_menu(msg.chat_id, context, pid)
        return True

    if action == "editprod_welcome_text":
        pid = wiz["product_id"]
        with closing(db()) as conn, conn:
            conn.execute("UPDATE products SET welcome_text=? WHERE id=?", (msg.text_html or msg.text, pid))
        context.user_data["admin_action"] = None
        await msg.reply_text(f"{custom_emoji('✅')} Welcome text updated.", parse_mode=ParseMode.HTML)
        await edit_product_menu(msg.chat_id, context, pid)
        return True

    if action == "editprod_image_file":
        pid = wiz["product_id"]
        if msg.photo:
            with closing(db()) as conn, conn:
                conn.execute("UPDATE products SET image_file_id=? WHERE id=?", (msg.photo[-1].file_id, pid))
            await msg.reply_text("Product photo updated.")
        elif msg.text and msg.text.strip().lower() in ("remove", "/remove"):
            with closing(db()) as conn, conn:
                conn.execute("UPDATE products SET image_file_id=NULL WHERE id=?", (pid,))
            await msg.reply_text("Product photo removed.")
        else:
            await msg.reply_text("Please upload a photo, or type remove.")
            return True
        context.user_data["admin_action"] = None
        await edit_product_menu(msg.chat_id, context, pid)
        return True

    if action == "editprod_video_file":
        pid = wiz["product_id"]
        if msg.video:
            with closing(db()) as conn, conn:
                conn.execute("UPDATE products SET video_file_id=? WHERE id=?", (msg.video.file_id, pid))
            await msg.reply_text(f"{custom_emoji('✅')} Video updated.", parse_mode=ParseMode.HTML)
        elif msg.text and msg.text.strip().lower() in ("remove", "/remove"):
            with closing(db()) as conn, conn:
                conn.execute("UPDATE products SET video_file_id=NULL WHERE id=?", (pid,))
            await msg.reply_text(f"{custom_emoji('✅')} Video removed.", parse_mode=ParseMode.HTML)
        else:
            await msg.reply_text("Please send a video, or type remove to clear it.")
            return True
        context.user_data["admin_action"] = None
        await edit_product_menu(msg.chat_id, context, pid)
        return True

    if action == "editplan_days":
        try:
            wiz["days"] = int(msg.text.strip())
        except ValueError:
            await msg.reply_text("Please send a number of days.")
            return True
        context.user_data["admin_action"] = "editplan_price"
        await msg.reply_text("Enter new normal user price:")
        return True

    if action == "editplan_price":
        try:
            wiz["price"] = float(msg.text.strip())
        except ValueError:
            await msg.reply_text("Please send a valid price.")
            return True
        context.user_data["admin_action"] = "editplan_resprice"
        await msg.reply_text("Enter new reseller price:")
        return True

    if action == "editplan_resprice":
        try:
            wiz["reseller_price"] = float(msg.text.strip())
        except ValueError:
            await msg.reply_text("Please send a valid price.")
            return True
        with closing(db()) as conn, conn:
            conn.execute(
                "UPDATE plans SET days=?, price=?, reseller_price=? WHERE id=?",
                (wiz["days"], wiz["price"], wiz["reseller_price"], wiz["plan_id"]),
            )
        context.user_data["admin_action"] = None
        await msg.reply_text(f"{custom_emoji('✅')} Plan updated.", parse_mode=ParseMode.HTML)
        await edit_plans_menu(msg.chat_id, context, wiz["product_id"])
        return True

    if action == "addbal_id":
        wiz["user_id"] = msg.text.strip()
        context.user_data["admin_action"] = "addbal_amount"
        await msg.reply_text("Enter amount to add:")
        return True

    if action == "addbal_amount":
        try:
            amount = float(msg.text.strip())
            with closing(db()) as conn, conn:
                conn.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (amount, int(wiz["user_id"])))
            await context.bot.send_message(int(wiz["user_id"]), f"{custom_emoji('💰')} ₹{amount:g} was added to your balance by admin.", parse_mode=ParseMode.HTML)
            await msg.reply_text(f"{custom_emoji('✅')} Balance added.", parse_mode=ParseMode.HTML)
        except Exception as e:
            await msg.reply_text(f"Error: {e}")
        context.user_data["admin_action"] = None
        return True

    if action == "rembal_id":
        wiz["user_id"] = msg.text.strip()
        context.user_data["admin_action"] = "rembal_amount"
        await msg.reply_text("Enter amount to remove:")
        return True

    if action == "rembal_amount":
        try:
            amount = float(msg.text.strip())
            with closing(db()) as conn, conn:
                conn.execute("UPDATE users SET balance = MAX(balance - ?, 0) WHERE user_id=?", (amount, int(wiz["user_id"])))
            await msg.reply_text(f"{custom_emoji('✅')} Balance removed.", parse_mode=ParseMode.HTML)
        except Exception as e:
            await msg.reply_text(f"Error: {e}")
        context.user_data["admin_action"] = None
        return True

    if action == "viewprofile_id":
        try:
            uid = int(msg.text.strip())
            u = get_user(uid)
            if not u:
                await msg.reply_text("User not found.")
            else:
                with closing(db()) as conn:
                    orders = conn.execute(
                        "SELECT p.name, pl.days, o.status FROM orders o "
                        "JOIN products p ON p.id=o.product_id JOIN plans pl ON pl.id=o.plan_id "
                        "WHERE o.user_id=?", (uid,)
                    ).fetchall()
                lines = [f"{custom_emoji('👤')} {u['name']} (@{u['username']})", f"🆔 {u['user_id']}", f"{custom_emoji('💰')} ₹{u['balance']:g}", ""]
                for o in orders:
                    lines.append(f"- {o['name']} ({o['days']}d) — {o['status']}")
                await msg.reply_text("\n".join(lines) or "No data.", parse_mode=ParseMode.HTML)
        except Exception as e:
            await msg.reply_text(f"Error: {e}")
        context.user_data["admin_action"] = None
        return True

    if action == "broadcast_content":
        with closing(db()) as conn:
            users = conn.execute("SELECT user_id FROM users").fetchall()
        sent = 0
        for u in users:
            try:
                await msg.copy(chat_id=u["user_id"])
                sent += 1
            except Exception:
                pass
        context.user_data["admin_action"] = None
        await msg.reply_text(f"{custom_emoji('✅')} Broadcast sent to {sent} users.", parse_mode=ParseMode.HTML)
        return True

    if action == "makereseller_id":
        try:
            uid = int(msg.text.strip())
            with closing(db()) as conn, conn:
                conn.execute("UPDATE users SET is_reseller=1 WHERE user_id=?", (uid,))
            await msg.reply_text(f"{custom_emoji('✅')} User is now a reseller.", parse_mode=ParseMode.HTML)
        except Exception as e:
            await msg.reply_text(f"Error: {e}")
        context.user_data["admin_action"] = None
        return True

    if action == "remreseller_id":
        try:
            uid = int(msg.text.strip())
            with closing(db()) as conn, conn:
                conn.execute("UPDATE users SET is_reseller=0 WHERE user_id=?", (uid,))
            await msg.reply_text(f"{custom_emoji('✅')} Reseller status removed.", parse_mode=ParseMode.HTML)
        except Exception as e:
            await msg.reply_text(f"Error: {e}")
        context.user_data["admin_action"] = None
        return True

    if action == "addadmin_id":
        try:
            uid = int(msg.text.strip())
            add_admin_db(uid, update.effective_user.id)
            await msg.reply_text(f"{custom_emoji('✅')} Admin added. This persists across restarts.", parse_mode=ParseMode.HTML)
            try:
                await context.bot.send_message(uid, f"{custom_emoji('🛡')} You have been made an admin of this store bot. Send /start to see the Admin Panel.", parse_mode=ParseMode.HTML)
            except Exception:
                pass
        except Exception as e:
            await msg.reply_text(f"Error: {e}")
        context.user_data["admin_action"] = None
        return True

    if action == "remadmin_id":
        try:
            uid = int(msg.text.strip())
            if uid in SEED_ADMIN_IDS:
                await msg.reply_text(f"{custom_emoji('⚠️')} Can't remove a seed admin from here — edit SEED_ADMIN_IDS in code instead.", parse_mode=ParseMode.HTML)
            else:
                remove_admin_db(uid)
                await msg.reply_text(f"{custom_emoji('✅')} Admin removed.", parse_mode=ParseMode.HTML)
        except Exception as e:
            await msg.reply_text(f"Error: {e}")
        context.user_data["admin_action"] = None
        return True

    if action == "welcome_content":
        if msg.photo:
            set_setting("welcome_image_file_id", msg.photo[-1].file_id)
            set_setting("welcome_video_file_id", "")  # clear any previous video
            set_setting("welcome_text", msg.caption_html or msg.caption or "")
        elif msg.video:
            set_setting("welcome_video_file_id", msg.video.file_id)
            set_setting("welcome_image_file_id", "")  # clear any previous photo
            set_setting("welcome_text", msg.caption_html or msg.caption or "")
        else:
            set_setting("welcome_text", msg.text_html or msg.text)
            set_setting("welcome_image_file_id", "")  # text-only: clear old media
            set_setting("welcome_video_file_id", "")
        context.user_data["admin_action"] = None
        await msg.reply_text(f"{custom_emoji('✅')} Welcome message updated.", parse_mode=ParseMode.HTML)
        return True

    if action == "qr_photo":
        if msg.photo:
            set_setting("qr_image_file_id", msg.photo[-1].file_id)
            await msg.reply_text(f"{custom_emoji('✅')} QR code updated.", parse_mode=ParseMode.HTML)
        else:
            await msg.reply_text("Please send a photo.")
            return True
        context.user_data["admin_action"] = None
        return True

    if action == "prooflink_text":
        link = normalize_url(msg.text)
        set_setting("proof_channel_link", link)
        context.user_data["admin_action"] = None
        await msg.reply_text(f"{custom_emoji('✅')} Proof channel link updated:\n{link}", parse_mode=ParseMode.HTML)
        return True

    if action == "updatelink_text":
        link = normalize_url(msg.text)
        set_setting("update_channel_link", link)
        context.user_data["admin_action"] = None
        await msg.reply_text(f"{custom_emoji('✅')} Update channel link updated:\n{link}", parse_mode=ParseMode.HTML)
        return True

    if action == "howto_video":
        if msg.video:
            set_setting("howto_video_file_id", msg.video.file_id)
            await msg.reply_text(f"{custom_emoji('✅')} How-to-use video updated.", parse_mode=ParseMode.HTML)
        else:
            await msg.reply_text("Please send a video.")
            return True
        context.user_data["admin_action"] = None
        return True

    if action == "contact_link_text":
        link = normalize_url(msg.text)
        set_setting("contact_link", link)
        context.user_data["admin_action"] = None
        await msg.reply_text(f"{custom_emoji('✅')} Contact link updated:\n{link}", parse_mode=ParseMode.HTML)
        return True

    return False


# --------------------------------------------------------------------------
# CALLBACK ROUTER
# --------------------------------------------------------------------------

async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    try:
        await query.answer()
    except Exception:
        # A transient network hiccup answering the callback (e.g. a
        # temporary ConnectError to Telegram's API) must NOT abort the
        # whole handler — answer() only clears the button's loading
        # spinner, it isn't required for the actual action below to run.
        # Without this, a single dropped connection here made taps like
        # "Add Plan" / "Remove Plan" look broken, even though the real
        # button handler never got the chance to execute.
        pass

    if data == "menu":
        await show_main_menu(query, context, edit=True)
    elif data == "shop":
        await show_shop(query, context)
    elif data.startswith("cat:"):
        await show_category_products(query, context, data.split(":", 1)[1])
    elif data.startswith("prod:"):
        await show_product_plans(query, context, int(data.split(":")[1]))
    elif data.startswith("plan:"):
        await confirm_plan(query, context, int(data.split(":")[1]))
    elif data.startswith("buy:"):
        await buy_plan(query, context, int(data.split(":")[1]))
    elif data.startswith("deliver:"):
        await deliver_order_start(query, context, int(data.split(":")[1]))
    elif data == "profile":
        await show_profile(query, context)
    elif data == "myitems":
        await show_my_items(query, context)
    elif data == "history":
        await show_history(query, context)
    elif data == "lucky":
        await claim_daily_reward(query, context)
    elif data == "downloads":
        await show_downloads(query, context)
    elif data.startswith("dl:"):
        await send_download(query, context, int(data.split(":", 1)[1]))
    elif data == "deposit":
        await show_deposit(query, context)
    elif data.startswith("dep:"):
        val = data.split(":")[1]
        if val == "custom":
            return await deposit_custom_start(query, context)
        await deposit_fixed_amount(query, context, float(val))
    elif data.startswith("dep_approve:"):
        await deposit_decision(query, context, int(data.split(":")[1]), True)
    elif data.startswith("dep_reject:"):
        await deposit_decision(query, context, int(data.split(":")[1]), False)
    elif data == "howto":
        await show_howto(query, context)
    elif data == "proof":
        await show_proof(query, context)
    elif data == "updates":
        await show_updates(query, context)
    elif data == "refer":
        await show_refer(query, context)
    elif data == "support":
        await show_support(query, context)
    elif data == "admin":
        await show_admin_panel(query, context)
    elif data == "adm_status":
        await show_status(query, context)
    elif data == "adm_additem":
        await admin_prompt(query, context, "additem_name", "Enter product name:")
    elif data == "adm_adddownload":
        await admin_prompt(query, context, "download_title", "Enter a title for the downloadable file:")
    elif data.startswith("adm_addmoreplan:"):
        clear_stray_flags(context)
        context.user_data["admin_wizard"] = {"product_id": int(data.split(":")[1])}
        context.user_data["admin_action"] = "addmoreplan_days"
        await render(query, context, "Enter days for the new plan:")
    elif data == "adm_edititem":
        await admin_prompt_with_products(query, context, "edititem_id", "Enter product ID to edit:")
    elif data == "adm_removeitem":
        await admin_prompt_with_products(query, context, "removeitem_id", "Enter product ID to remove:")
    elif data.startswith("editprodmenu:"):
        await edit_product_menu(query.message.chat_id, context, int(data.split(":")[1]))
    elif data.startswith("editprod_welcome:"):
        pid = int(data.split(":")[1])
        clear_stray_flags(context)
        context.user_data["admin_wizard"] = {"product_id": pid}
        context.user_data["admin_action"] = "editprod_welcome_text"
        await render(query, context, "Send new welcome text for this product:", reply_markup=back_kb(f"editprodmenu:{pid}"))
    elif data.startswith("editprod_image:"):
        pid = int(data.split(":")[1])
        clear_stray_flags(context)
        context.user_data["admin_wizard"] = {"product_id": pid}
        context.user_data["admin_action"] = "editprod_image_file"
        await render(query, context, "Upload the new product photo, or type remove to clear it:", reply_markup=back_kb(f"editprodmenu:{pid}"))
    elif data.startswith("editprod_video:"):
        pid = int(data.split(":")[1])
        clear_stray_flags(context)
        context.user_data["admin_wizard"] = {"product_id": pid}
        context.user_data["admin_action"] = "editprod_video_file"
        await render(query, context, "Send new video for this product, or type remove to clear it:", reply_markup=back_kb(f"editprodmenu:{pid}"))
    elif data.startswith("editprod_plans:"):
        await edit_plans_menu(query.message.chat_id, context, int(data.split(":")[1]))
    elif data.startswith("addplan_for:"):
        pid = int(data.split(":")[1])
        clear_stray_flags(context)
        context.user_data["admin_wizard"] = {"product_id": pid}
        context.user_data["admin_action"] = "addmoreplan_days"
        await render(query, context, "Enter days for the new plan:")
    elif data.startswith("editplan:"):
        await edit_plan_detail(query.message.chat_id, context, int(data.split(":")[1]))
    elif data.startswith("editplanfields:"):
        plan_id = int(data.split(":")[1])
        with closing(db()) as conn:
            plan = conn.execute("SELECT * FROM plans WHERE id=?", (plan_id,)).fetchone()
        if not plan:
            await render(query, context, "Plan not found.", reply_markup=back_kb("admin"))
        else:
            clear_stray_flags(context)
            context.user_data["admin_wizard"] = {"plan_id": plan_id, "product_id": plan["product_id"]}
            context.user_data["admin_action"] = "editplan_days"
            await render(query, context, f"Current days: {plan['days']}\nEnter new days:")
    elif data.startswith("removeplan:"):
        plan_id = int(data.split(":")[1])
        with closing(db()) as conn:
            plan = conn.execute("SELECT * FROM plans WHERE id=?", (plan_id,)).fetchone()
        if plan:
            with closing(db()) as conn, conn:
                conn.execute("UPDATE plans SET active=0 WHERE id=?", (plan_id,))
            await edit_plans_menu(query.message.chat_id, context, plan["product_id"])
        else:
            await render(query, context, "Plan not found.", reply_markup=back_kb("admin"))
    elif data == "adm_listproducts":
        await render(query, context, f"{custom_emoji('📋')} <b>Products</b>\n\n{product_list_text()}", reply_markup=back_kb("admin"))
    elif data == "adm_addbal":
        await admin_prompt(query, context, "addbal_id", "Enter user ID:")
    elif data == "adm_rembal":
        await admin_prompt(query, context, "rembal_id", "Enter user ID:")
    elif data == "adm_viewprofile":
        await admin_prompt(query, context, "viewprofile_id", "Enter user ID:")
    elif data == "adm_broadcast":
        await admin_prompt(query, context, "broadcast_content", "Send the content (text/photo/video) to broadcast to all users:")
    elif data == "adm_makereseller":
        await admin_prompt(query, context, "makereseller_id", "Enter user ID to make reseller:")
    elif data == "adm_remreseller":
        await admin_prompt(query, context, "remreseller_id", "Enter user ID to remove reseller status:")
    elif data == "adm_addadmin":
        await admin_prompt(query, context, "addadmin_id", "Enter user ID to add as admin:")
    elif data == "adm_remadmin":
        await admin_prompt(query, context, "remadmin_id", "Enter user ID to remove as admin:")
    elif data == "adm_listadmins":
        admins = list_admins()
        lines = [f"{custom_emoji('🛡')} <b>Admins</b>\n"] + [f"• <code>{a['user_id']}</code>" for a in admins]
        await render(query, context, "\n".join(lines), reply_markup=back_kb("admin"), parse_mode=ParseMode.HTML)
    elif data == "adm_welcome":
        await admin_prompt(query, context, "welcome_content", "Send new welcome text, photo, or video:")
    elif data == "adm_qr":
        await admin_prompt(query, context, "qr_photo", "Send the QR code photo:")
    elif data == "adm_prooflink":
        await admin_prompt(query, context, "prooflink_text", "Send the proof channel link:")
    elif data == "adm_updatelink":
        await admin_prompt(query, context, "updatelink_text", "Send the update channel link:")
    elif data == "adm_howto":
        await admin_prompt(query, context, "howto_video", "Send the how-to-use video:")
    elif data == "adm_contact":
        await admin_prompt(query, context, "contact_link_text", "Send the support contact link:")


# --------------------------------------------------------------------------
# GENERIC MESSAGE ROUTER (non-command text/photo/video)
# --------------------------------------------------------------------------

async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Admin delivering an order
    if is_admin(update.effective_user.id) and context.user_data.get("awaiting_delivery"):
        await handle_delivery_content(update, context)
        return

    # Admin wizard flows (add item, settings, etc.)
    if is_admin(update.effective_user.id) and context.user_data.get("admin_action"):
        handled = await handle_admin_text(update, context)
        if handled:
            return

    # Admin replying to a forwarded support message
    if is_admin(update.effective_user.id) and update.message.reply_to_message:
        await handle_admin_reply(update, context)
        return

    # User typing a custom deposit amount
    if context.user_data.get("awaiting_custom_amount"):
        await deposit_custom_amount(update, context)
        return

    # User sending a deposit screenshot
    if context.user_data.get("awaiting_screenshot"):
        await handle_screenshot(update, context)
        return

    # User sending a support message
    if context.user_data.get("awaiting_support"):
        await handle_support_message(update, context)
        return


# --------------------------------------------------------------------------
# MAIN
# --------------------------------------------------------------------------

async def on_error(update, context: ContextTypes.DEFAULT_TYPE):
    """
    Global error handler. Without this, PTB just logs "No error handlers
    are registered" and the raw traceback for every failure — including
    routine, self-recovering ones like a network timeout talking to
    Telegram's API. This logs them cleanly instead of crashing the
    handler, and the bot keeps running either way (PTB always continues
    processing the next update regardless of whether a handler is
    registered — this only changes what gets logged).
    """
    log.error("Unhandled exception while processing an update", exc_info=context.error)


def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is missing. Set it securely in your Termux environment before running the bot.")
    init_db()
    # Longer, more forgiving network timeouts — a slow/unstable connection
    # from the server to api.telegram.org (ConnectTimeout, ReadTimeout) is
    # an infrastructure issue PTB's defaults are fairly strict about; these
    # give retries more room before giving up. This doesn't fix an actually
    # broken network path (firewall/DNS/no route to api.telegram.org), only
    # transient slowness.
    request = HTTPXRequest(
        connect_timeout=20.0,
        read_timeout=20.0,
        write_timeout=20.0,
        pool_timeout=20.0,
    )
    app = Application.builder().token(BOT_TOKEN).request(request).build()
    app.add_error_handler(on_error)

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.TEXT | filters.PHOTO | filters.VIDEO | filters.Document.ALL, on_message))
from aiohttp import web
async def handle(request):
      return web.Response(text="Bot is running")
app.add_routes([web.get('/', handle)])
async def start_server():
 
     runner = web.AppRunner
     (app)

     await runner.setup()
 site = web.TCPSite(runner, '0.0.0.0', int(os.environ.get('PORT', 10000)))
await site.start()


if __name__ == "__main__":
    main()
    await start_server()
