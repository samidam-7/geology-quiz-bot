#!/usr/bin/env python3
"""
بوت الاختبارات — Quiz Bot

تم حذف جميع المواد مؤقتاً بما فيها أزرارها وأقسامها الفرعية،
بانتظار إضافة مواد جديدة.
يبقى البوت يعمل بالإحصائيات والمتصدرين وميزات المشرف.
"""

import os
import logging
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ChatMemberHandler,
    MessageHandler,
    filters,
    ContextTypes,
)
from database import (
    init_db,
    register_user,
    get_user_stats,
    get_leaderboard,
    get_all_user_ids,
    get_all_users,
    is_new_user,
)

load_dotenv()

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s — %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN")
ADMIN_IDS_RAW = os.getenv("ADMIN_IDS", "")
ADMIN_IDS: list[int] = [
    int(x.strip()) for x in ADMIN_IDS_RAW.split(",") if x.strip().isdigit()
]

if not BOT_TOKEN:
    raise ValueError("❌ BOT_TOKEN غير موجود في متغيرات البيئة!")

# حالة انتظار المشرف (مثلاً: انتظار صورة للبث)
admin_pending: dict[int, str] = {}

NO_SUBJECTS_MESSAGE = (
    "📚 *لا توجد مواد متاحة حالياً*\n\n"
    "تم حذف جميع المواد مؤقتاً، وسيتم إضافة مواد جديدة قريباً بإذن الله. 🌟"
)

WELCOME_MESSAGE = (
    "أهلاً وسهلاً بك! 🌟\n"
    "أهلاً بك في بوت الاختبارات.\n"
    "-----------------------------------\n"
    "📚 لا توجد مواد متاحة حالياً — سيتم إضافة مواد جديدة قريباً.\n"
    "-----------------------------------\n"
    "📋 الأوامر المتوفرة:\n"
    "📊 احصائياتي – اعرض إحصائياتك الشخصية\n"
    "🏆 المتصدرين – شاهد قائمة المتصدرين\n"
    "❓ الاوامر – عرض قائمة الأوامر"
)

COMMANDS_MESSAGE = (
    "📋 *الأوامر المتوفرة:*\n\n"
    "📊 *احصائياتي* — اعرض إحصائياتك الشخصية\n"
    "🏆 *المتصدرين* — شاهد قائمة المتصدرين\n"
    "❓ *الاوامر* — عرض قائمة الأوامر\n\n"
    "📚 لا توجد مواد متاحة حالياً."
)


def main_menu_keyboard() -> InlineKeyboardMarkup:
    """القائمة الرئيسية — بدون أي مواد حالياً."""
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 احصائياتي", callback_data="stats")],
        [InlineKeyboardButton("🏆 المتصدرين", callback_data="leaderboard")],
    ])


def back_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="back_main")]
    ])


async def _register_and_notify(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user:
        return
    new = await is_new_user(user.id)
    await register_user(
        user.id, user.username or "",
        user.first_name or "", user.last_name or "",
    )
    if new and user.id not in ADMIN_IDS:
        name = user.first_name or "بدون اسم"
        uname = f"@{user.username}" if user.username else "بدون يوزرنيم"
        for admin_id in ADMIN_IDS:
            try:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=(
                        "🆕 *مستخدم جديد فعّل البوت!*\n\n"
                        f"👤 [{name}](tg://user?id={user.id})\n"
                        f"🔗 {uname}\n🆔 `{user.id}`"
                    ),
                    parse_mode="Markdown",
                    disable_web_page_preview=True,
                )
            except Exception:
                pass


async def _send_stats(chat_id: int, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> None:
    stats = await get_user_stats(user_id)
    if not stats:
        text = "📊 *إحصائياتك*\n\nلا توجد بيانات بعد."
    else:
        total_q = stats.get("total_q") or 0
        correct = stats.get("total_correct") or 0
        pct = round(correct / total_q * 100) if total_q else 0
        text = (
            "📊 *إحصائياتك*\n\n"
            f"🎯 جلسات مكتملة: {stats.get('sessions') or 0}\n"
            f"📝 مجموع الأسئلة: {total_q}\n"
            f"✅ إجابات صحيحة: {correct}\n"
            f"❌ إجابات خاطئة: {stats.get('total_wrong') or 0}\n"
            f"📈 نسبة النجاح: {pct}%\n"
            f"📖 أخطاء متراكمة: {stats.get('mistakes') or 0}"
        )
    await context.bot.send_message(
        chat_id=chat_id, text=text,
        parse_mode="Markdown", reply_markup=back_keyboard(),
    )


async def _send_leaderboard(chat_id: int, context: ContextTypes.DEFAULT_TYPE) -> None:
    rows = await get_leaderboard(10)
    if not rows:
        text = "🏆 *المتصدرين*\n\nلا توجد بيانات بعد."
    else:
        lines = ["🏆 *المتصدرين*\n"]
        for i, r in enumerate(rows, 1):
            name = r.get("first_name") or f"مستخدم {r.get('user_id')}"
            correct = r.get("total_correct") or 0
            total_q = r.get("total_q") or 0
            lines.append(f"{i}. {name} — ✅ {correct}/{total_q}")
        text = "\n".join(lines)
    await context.bot.send_message(
        chat_id=chat_id, text=text,
        parse_mode="Markdown", reply_markup=back_keyboard(),
    )


# ─────────────────────────────────────────
# الأوامر
# ─────────────────────────────────────────

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _register_and_notify(update, context)
    await update.message.reply_text(
        WELCOME_MESSAGE, reply_markup=main_menu_keyboard(),
    )


async def menu_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _register_and_notify(update, context)
    await update.message.reply_text(
        NO_SUBJECTS_MESSAGE, parse_mode="Markdown",
        reply_markup=main_menu_keyboard(),
    )


async def quiz_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await menu_cmd(update, context)


async def stop_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "🛑 لا يوجد اختبار نشط حالياً.",
        reply_markup=main_menu_keyboard(),
    )


async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _register_and_notify(update, context)
    await _send_stats(update.effective_chat.id, update.effective_user.id, context)


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data
    chat_id = query.message.chat_id
    user = query.from_user

    await register_user(
        user.id, user.username or "",
        user.first_name or "", user.last_name or "",
    )

    if data == "back_main":
        await query.edit_message_text(
            NO_SUBJECTS_MESSAGE, parse_mode="Markdown",
            reply_markup=main_menu_keyboard(),
        )
    elif data == "stats":
        await _send_stats(chat_id, user.id, context)
    elif data == "leaderboard":
        await _send_leaderboard(chat_id, context)


# ─────────────────────────────────────────
# ميزات المشرف
# ─────────────────────────────────────────

async def _broadcast_text(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str) -> None:
    user_ids = await get_all_user_ids()
    sent = 0
    for uid in user_ids:
        try:
            await context.bot.send_message(chat_id=uid, text=text)
            sent += 1
        except Exception:
            pass
    await update.message.reply_text(f"📢 تم إرسال البث إلى {sent} مستخدم.")


async def _show_users(update: Update) -> None:
    users = await get_all_users()
    if not users:
        await update.message.reply_text("👥 لا يوجد مستخدمون بعد.")
        return
    lines = [f"👥 *المستخدمون ({len(users)}):*\n"]
    for i, u in enumerate(users, 1):
        name = u.get("first_name") or "بدون اسم"
        uname = f" · @{u['username']}" if u.get("username") else ""
        lines.append(f"{i}. [{name}](tg://user?id={u['user_id']}){uname}")
    text = "\n".join(lines)
    for i in range(0, len(text), 4000):
        await update.message.reply_text(
            text[i:i + 4000], parse_mode="Markdown",
            disable_web_page_preview=True,
        )


async def _show_owner_features(update: Update) -> None:
    await update.message.reply_text(
        "👑 *ميزات المالك الخاصة:*\n\n"
        "📢 *البث والإعلانات:*\n"
        "  `+ [نص]` — بث رسالة نصية لجميع المستخدمين\n"
        "  `إعلان صورة` — بث صورة مع/بدون نص\n\n"
        "👥 *إدارة المستخدمين:*\n"
        "  `المستخدمين` — عرض قائمة جميع المستخدمين\n\n"
        "🔔 *الإشعارات التلقائية:*\n"
        "  • إشعار فوري عند تفعيل مستخدم للبوت\n"
        "  • إشعار فوري عند حظر مستخدم للبوت\n\n"
        "🔕 *إلغاء إجراء:*\n"
        "  `إلغاء` — إلغاء أي إجراء معلّق\n\n"
        "💡 اكتب *ميزاتي* في أي وقت لعرض هذه القائمة.",
        parse_mode="Markdown",
    )


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if user.id not in ADMIN_IDS:
        return
    if admin_pending.get(user.id) != "broadcast_photo":
        return
    admin_pending.pop(user.id, None)

    photo_id = update.message.photo[-1].file_id
    caption = update.message.caption or ""
    user_ids = await get_all_user_ids()
    sent = 0
    for uid in user_ids:
        try:
            await context.bot.send_photo(chat_id=uid, photo=photo_id, caption=caption)
            sent += 1
        except Exception:
            pass
    await update.message.reply_text(f"📢 تم إرسال الصورة إلى {sent} مستخدم.")


# ─────────────────────────────────────────
# معالج النصوص
# ─────────────────────────────────────────

async def handle_answer(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _register_and_notify(update, context)
    user = update.effective_user
    chat_id = update.effective_chat.id
    text = (update.message.text or "").strip()
    is_admin = user.id in ADMIN_IDS

    # أوامر المشرف
    if is_admin:
        if text == "ميزاتي":
            await _show_owner_features(update)
            return
        if text == "المستخدمين":
            await _show_users(update)
            return
        if text == "إعلان صورة":
            admin_pending[user.id] = "broadcast_photo"
            await update.message.reply_text("📸 أرسل الصورة الآن (مع نص اختياري)، أو اكتب إلغاء.")
            return
        if text == "إلغاء":
            admin_pending.pop(user.id, None)
            await update.message.reply_text("🔕 تم إلغاء الإجراء المعلّق.")
            return
        if text.startswith("+"):
            broadcast = text[1:].strip()
            if broadcast:
                await _broadcast_text(update, context, broadcast)
                return

    # أوامر عامة
    if text in ("اختبار", "مراجعة") or text.startswith("مراجعة "):
        await update.message.reply_text(
            NO_SUBJECTS_MESSAGE, parse_mode="Markdown",
            reply_markup=main_menu_keyboard(),
        )
    elif text == "احصائياتي":
        await _send_stats(chat_id, user.id, context)
    elif text == "المتصدرين":
        await _send_leaderboard(chat_id, context)
    elif text in ("انهاء الاختبار", "إنهاء الاختبار"):
        await stop_cmd(update, context)
    elif text in ("الاوامر", "الأوامر"):
        await update.message.reply_text(
            COMMANDS_MESSAGE, parse_mode="Markdown",
            reply_markup=main_menu_keyboard(),
        )
    else:
        await update.message.reply_text(
            WELCOME_MESSAGE, reply_markup=main_menu_keyboard(),
        )


async def _chat_member_update(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    member = update.my_chat_member
    if not member:
        return

    user = member.chat
    old_status = member.old_chat_member.status
    new_status = member.new_chat_member.status

    name = user.first_name or "بدون اسم"
    uname_raw = getattr(user, "username", None)
    uname = f"@{uname_raw}" if uname_raw else "بدون يوزرنيم"
    link = f"[{name}](tg://user?id={user.id})"

    if new_status in ("kicked", "left") and old_status not in ("kicked", "left"):
        action = f"🚫 *مستخدم حظر البوت!*\n\n👤 {link}\n🔗 {uname}\n🆔 `{user.id}`"
    elif new_status == "member" and old_status in ("kicked", "left"):
        action = f"♻️ *مستخدم فعّل البوت بعد الحظر*\n\n👤 {link}\n🔗 {uname}\n🆔 `{user.id}`"
    else:
        return

    for admin_id in ADMIN_IDS:
        if user.id == admin_id:
            continue
        try:
            await context.bot.send_message(
                chat_id=admin_id, text=action,
                parse_mode="Markdown", disable_web_page_preview=True,
            )
        except Exception:
            pass


async def _on_startup(app) -> None:
    """يحذف Webhook تلقائياً عند الإقلاع (يمنع خطأ 409)"""
    try:
        wh_info = await app.bot.get_webhook_info()
        if wh_info.url:
            logger.info(f"🔗 Webhook نشط مكتشف: {wh_info.url} — جارٍ الحذف...")
            await app.bot.delete_webhook(drop_pending_updates=True)
            logger.info("✅ تم حذف Webhook بنجاح — البوت يعمل الآن بوضع Polling")
        else:
            logger.info("✅ لا يوجد Webhook نشط — وضع Polling جاهز")
    except Exception as e:
        logger.error(f"❌ خطأ أثناء حذف Webhook: {e}")


def main() -> None:
    logger.info("🚀 بدء تشغيل البوت (بدون مواد مؤقتاً)...")
    try:
        init_db()
        logger.info("✅ قاعدة البيانات جاهزة")
    except Exception as e:
        logger.warning(f"⚠️ تعذّر الاتصال بقاعدة البيانات: {e}")

    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(_on_startup)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("quiz", quiz_cmd))
    app.add_handler(CommandHandler("menu", menu_cmd))
    app.add_handler(CommandHandler("stop", stop_cmd))
    app.add_handler(CommandHandler("stats", stats_cmd))

    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(ChatMemberHandler(_chat_member_update, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(MessageHandler(filters.PHOTO & ~filters.COMMAND, handle_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_answer))

    logger.info("🚀 البوت يعمل الآن في وضع Polling...")
    app.run_polling(
        drop_pending_updates=True,
        allowed_updates=["message", "callback_query", "my_chat_member"],
    )


if __name__ == "__main__":
    main()
