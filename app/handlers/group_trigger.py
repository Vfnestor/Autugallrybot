from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, MessageHandler, filters, CallbackQueryHandler
from app.config import Config, logger

async def trigger_ostad(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.effective_message
    chat = update.effective_chat

    # فقط در گروه‌ها اجرا شود
    if chat.type not in ["group", "supergroup"]:
        return

    # بررسی ادمین بودن کاربر
    is_admin = user.id in Config.ADMIN_IDS

    # دکمه‌های منوی کاربران (برای همه)
    user_buttons = [
        [InlineKeyboardButton("👤 پروفایل من", callback_data="user_profile")],
        [InlineKeyboardButton("🖼 گالری تصاویر", callback_data="user_gallery")],
        [InlineKeyboardButton("🏆 جدول امتیازات", callback_data="user_leaderboard")]
    ]

    if is_admin:
        # دکمه‌های منوی مدیر (فقط برای ادمین)
        admin_buttons = [
            [InlineKeyboardButton("⚙️ تنظیمات مسابقه", callback_data="admin_settings")],
            [InlineKeyboardButton("🚀 شروع/پایان مسابقه", callback_data="admin_contest")]
        ]
        
        # ترکیب منوی ادمین و منوی کاربران (منوی ادمین بالاتر نمایش داده می‌شود)
        all_buttons = admin_buttons + user_buttons
        reply_markup = InlineKeyboardMarkup(all_buttons)
        
        await message.reply_text("جانم مدیر 🫡", reply_markup=reply_markup)
        
    else:
        # منوی کاربر عادی
        reply_markup = InlineKeyboardMarkup(user_buttons)
        
        await message.reply_text("بله چطور میتونم کمکتون کنم؟", reply_markup=reply_markup)


async def handle_group_menu_clicks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """مدیریت کلیک روی دکمه‌های منو در گروه"""
    query = update.callback_query
    user_id = query.from_user.id

    # 🔒 لایه امنیتی: بررسی مجدد ادمین بودن برای دکمه‌های منوی مدیر
    if query.data.startswith("admin_"):
        if user_id not in Config.ADMIN_IDS:
            # اگر کاربر عادی روی دکمه مدیر کلیک کرد، یک هشدار به او نشان بده
            await query.answer("⛔ شما دسترسی به منوی مدیر ندارید!", show_alert=True)
            return

    # اگر ادمین بود یا دکمه مربوط به کاربران بود:
    await query.answer()

    # اینجا منطق هر دکمه را می‌نویسید
    if query.data == "user_profile":
        await query.message.reply_text("در حال دریافت پروفایل شما...")
    elif query.data == "user_gallery":
        await query.message.reply_text("در حال باز کردن گالری...")
    elif query.data == "admin_settings":
        await query.message.reply_text("ورود به تنظیمات ادمین...")
    elif query.data == "admin_contest":
        await query.message.reply_text("پنل مدیریت مسابقه...")


def register_group_trigger_handlers(application):
    # ۱. هندلر برای وقتی کسی کلمه "استاد" را می‌نویسد
    application.add_handler(
        MessageHandler(filters.TEXT & filters.Regex(r'^استاد$'), trigger_ostad)
    )
    
    # ۲. هندلر برای کلیک روی دکمه‌های منو در گروه
    application.add_handler(
        CallbackQueryHandler(handle_group_menu_clicks, pattern="^(user_|admin_).*")
    )