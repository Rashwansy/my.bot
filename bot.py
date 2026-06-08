import logging
import re
import datetime
import os
import httpx
import aiosqlite
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes, ConversationHandler

# إعداد السجلات (Logging)
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

# --- الإعدادات الأساسية الخاصة بك ---
BOT_TOKEN = "8741525849:AAH_6FaF6Iz3NWARUk-6BrXQ5qAk8lc7sFA"
ADMIN_ID = 8653914865  
CHANNEL_USERNAME = "@SHAHEEN1_BOT"  
SUPPORT_USERNAME = "@Mohammad123rr123"      

ICHANCY_API_BASE = "https://agentapi.ichancy.com" 
AGENT_EMAIL = "rashwan11@agent.nsp"
AGENT_PASSWORD = "Rr123@rr123"
AGENT_ID = "2653669"
DOLLAR_RATE = 12000  
# اجعل مسار قاعدة البيانات داخل مجلد البيانات الخاص بالسيرفر
DB_FILE = "/tmp/bot_data.db"
# قوائم الكلمات المفتاحية للتحقق من الخروج الذكي والانتقال الفوري بين القوائم
ALL_MENU_BUTTONS = [
    "⚽️ Ichancy ⚽️", "🔻 الشحن في البوت 🔻", "🔺 السحب من البوت 🔺", 
    "💵 الرصيد 💵", "💰 دعوة الأصدقاء 💰", "📝 الشروط والاحكام 📝", 
    "💬 التواصل مع الدعم 💬", "🔄 استرداد اخر طلب سحب 🔄", "🔙 القائمة الرئيسية",
    "انشاء حساب", "معلومات حسابي", "شحن رصيد في الحساب", "سحب رصيد من الحساب",
    "شام كاش سوري", "شام كاش دولار", "سريتيل كاش",
    "شام كاش دولار (سحب)", "شام كاش سوري (سحب)", "سريتيل كاش (سحب)", "حواله مالية"
]

# حالات المحادثة الكاملة والمنظمة (22 حالة)
(
    MAIN_MENU, ICHANCY_MENU, REG_USER, REG_PASS, DEP_M_ACC, WITH_M_ACC,
    SHAHEN_MENU, SHAM_S, SHAM_S_A, SHAM_D, SHAM_D_A, SYRIATEL_C, SYRIATEL_C_A,
    WITHDRAW_MENU, 
    WITH_SHAM_D_AMT, WITH_SHAM_D_WAL,
    WITH_SHAM_S_AMT, WITH_SHAM_S_WAL,
    WITH_SYR_AMT, WITH_SYR_WAL,
    WITH_HARM_AMT, WITH_HARM_INFO
) = range(22)

# ملف نصي محلي للتحقق الإضافي السريع من عمليات التسجيل المكررة لمنع تخطي الـ DB
def has_user_account(user_id):
    if not os.path.exists("users.txt"):
        return False
    with open("users.txt", "r") as f:
        users = f.read().splitlines()
        return str(user_id) in users

def save_user_account(user_id):
    with open("users.txt", "a") as f:
        f.write(str(user_id) + "\n")

# --- دالة إنشاء لوحات المفاتيح (Keyboards) ---
def get_main_keyboard():
    return ReplyKeyboardMarkup([
        [KeyboardButton("⚽️ Ichancy ⚽️")],
        [KeyboardButton("🔻 الشحن في البوت 🔻"), KeyboardButton("🔺 السحب من البوت 🔺")],
        [KeyboardButton("💵 الرصيد 💵"), KeyboardButton("💰 دعوة الأصدقاء 💰")],
        [KeyboardButton("🔄 استرداد اخر طلب سحب 🔄")],
        [KeyboardButton("📝 الشروط والاحكام 📝"), KeyboardButton("💬 التواصل مع الدعم 💬")]
    ], resize_keyboard=True)

def get_ichancy_keyboard():
    return ReplyKeyboardMarkup([
        [KeyboardButton("انشاء حساب"), KeyboardButton("معلومات حسابي")],
        [KeyboardButton("شحن رصيد في الحساب"), KeyboardButton("سحب رصيد من الحساب")],
        [KeyboardButton("🔙 القائمة الرئيسية")]
    ], resize_keyboard=True)

def get_deposit_keyboard():
    return ReplyKeyboardMarkup([
        [KeyboardButton("شام كاش سوري"), KeyboardButton("شام كاش دولار")],
        [KeyboardButton("سريتيل كاش"), KeyboardButton("🔙 القائمة الرئيسية")]
    ], resize_keyboard=True)

def get_withdraw_keyboard():
    return ReplyKeyboardMarkup([
        [KeyboardButton("شام كاش دولار (سحب)"), KeyboardButton("شام كاش سوري (سحب)")],
        [KeyboardButton("سريتيل كاش (سحب)"), KeyboardButton("حواله مالية")],
        [KeyboardButton("🔙 القائمة الرئيسية")]
    ], resize_keyboard=True)


# --- إعداد وتثبيت قاعدة البيانات عند الإقلاع ---


async def init_db():
    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                balance REAL DEFAULT 0.0,
                ichancy_user TEXT DEFAULT NULL,
                ichancy_pass TEXT DEFAULT NULL,
                ichancy_player_id TEXT DEFAULT NULL,
                referrer_id INTEGER DEFAULT NULL,
                agreed_terms INTEGER DEFAULT 0,
                withdraw_status TEXT DEFAULT 'none',
                last_withdraw_amount REAL DEFAULT 0.0,
                last_admin_msg_id INTEGER DEFAULT NULL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS agent_tokens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                access_token TEXT,
                refresh_token TEXT,
                updated_at TEXT
            )
        """)
        await db.commit()

# --- دالة تدوير وجلب توكن الوكيل من السيرفر بشكل تلقائي ---
async def get_agent_tokens(force_refresh=False):
    if not force_refresh:
        async with aiosqlite.connect(DB_FILE) as db:
            async with db.execute("SELECT access_token, refresh_token, updated_at FROM agent_tokens ORDER BY id DESC LIMIT 1") as cursor:
                row = await cursor.fetchone()
    else:
        row = None
            
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json"
    }

    if row and not force_refresh:
        access_token, refresh_token, updated_at_str = row
        try:
            updated_at = datetime.datetime.fromisoformat(updated_at_str)
            time_passed = datetime.datetime.now() - updated_at
            
            if time_passed < datetime.timedelta(minutes=50):
                return access_token
                
            if time_passed < datetime.timedelta(days=7):
                logger.info("التوكن يقترب من الانتهاء، يتم تجديده عبر السيرفر تلقائياً...")
                url_refresh = f"{ICHANCY_API_BASE.rstrip('/')}/global/api/UserApi/refreshToken"
                payload_refresh = {"refreshToken": refresh_token}
                
                async with httpx.AsyncClient(verify=False) as client:
                    res = await client.post(url_refresh, json=payload_refresh, headers=headers, timeout=15.0)
                    if res.status_code == 200:
                        data = res.json()
                        if data.get("status") and "result" in data and isinstance(data["result"], dict) and "accessToken" in data["result"]:
                            new_access = data["result"]["accessToken"]
                            new_refresh = data["result"]["refreshToken"]
                            now_str = datetime.datetime.now().isoformat()
                            
                            async with aiosqlite.connect(DB_FILE) as db:
                                await db.execute("DELETE FROM agent_tokens")
                                await db.execute("INSERT INTO agent_tokens (access_token, refresh_token, updated_at) VALUES (?, ?, ?)", 
                                                 (new_access, new_refresh, now_str))
                                await db.commit()
                            return new_access
        except Exception as e:
            logger.error(f"فشل تجديد التوكن المساعد: {e}")

    logger.info("يتم إرسال طلب تسجيل دخول كامل جديد للوكيل (signIn)...")
    url_signin = f"{ICHANCY_API_BASE.rstrip('/')}/global/api/UserApi/signIn"
    payload_signin = {"username": AGENT_EMAIL, "password": AGENT_PASSWORD}
    
    async with httpx.AsyncClient(verify=False) as client:
        try:
            response = await client.post(url_signin, json=payload_signin, headers=headers, timeout=15.0)
            if response.status_code == 200:
                data = response.json()
                # معالجة استجابة التوكن كما وردت في مستند الصفحة 4
                if data.get("status") and "result" in data and isinstance(data["result"], dict):
                    acc_token = data["result"].get("accessToken")
                    ref_token = data["result"].get("refreshToken")
                    if acc_token and ref_token:
                        now_str = datetime.datetime.now().isoformat()
                        async with aiosqlite.connect(DB_FILE) as db:
                            await db.execute("DELETE FROM agent_tokens")
                            await db.execute("INSERT INTO agent_tokens (access_token, refresh_token, updated_at) VALUES (?, ?, ?)", 
                                             (acc_token, ref_token, now_str))
                            await db.commit()
                        return acc_token
                logger.error(f"استجابة السيرفر تفتقر لبيانات التوكن: {data}")
            else:
                logger.error(f"فشل طلب تسجيل الدخول، رمز الاستجابة: {response.status_code}")
        except Exception as e:
            logger.error(f"خطأ اتصال أثناء محاولة تسجيل دخول الوكيل: {e}")
            
    return None

# --- ميزات التحقق من القنوات والاشتراك الإجباري ---
async def is_subscribed(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if user_id == ADMIN_ID:
        return True
    try:
        member = await context.bot.get_chat_member(chat_id=CHANNEL_USERNAME, user_id=user_id)
        if member.status in ['member', 'administrator', 'creator']:
            return True
    except Exception as e:
        logger.error(f"خطأ أثناء التحقق من الاشتراك الإجباري: {e}")
    return False

# حماية Middleware حقيقية تمنع معالجة الحالات إذا لم يكن مشتركاً
async def check_subscription_middleware(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or not update.effective_message:
        return
    user_id = update.effective_user.id
    if user_id == ADMIN_ID:
        return
        
    if not await is_subscribed(user_id, context):
        channel_link = f"https://t.me/{CHANNEL_USERNAME.replace('@','')}"
        keyboard = [[InlineKeyboardButton("اضغط هنا للاشتراك في القناة 📢", url=channel_link)]]
        await update.effective_message.reply_text(
            "⚠️ عذراً! يجب أن تشترك بالقناة أولاً لتتمكن من استخدام البوت وميزاته.",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        raise ConversationHandler.END

# --- الانتقال الذكي الفوري من أي مرحلة في حال الضغط على زر قائمة أخرى ---
async def handle_global_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str):
    context.user_data.clear()
    if text == "🔙 القائمة الرئيسية":
        await update.message.reply_text("تم العودة للقائمة الرئيسية.", reply_markup=get_main_keyboard())
        return MAIN_MENU
    elif text in ["⚽️ Ichancy ⚽️", "انشاء حساب", "معلومات حسابي", "شحن رصيد في الحساب", "سحب رصيد من الحساب"]:
        await update.message.reply_text("⚽️ قائمة خدمات موقع إيشانسي ⚽️", reply_markup=get_ichancy_keyboard())
        return ICHANCY_MENU
    elif text in ["🔻 الشحن في البوت 🔻", "شام كاش سوري", "شام كاش دولار", "سريتيل كاش"]:
        await update.message.reply_text("اختر طريقة الشحن المناسبة لك:", reply_markup=get_deposit_keyboard())
        return SHAHEN_MENU
    elif text in ["🔺 السحب من البوت 🔺", "شام كاش دولار (سحب)", "شام كاش سوري (سحب)", "سريتيل كاش (سحب)", "حواله مالية"]:
        await update.message.reply_text("اختر طريقة السحب المطلوبة:", reply_markup=get_withdraw_keyboard())
        return WITHDRAW_MENU
    else:
        await update.message.reply_text("تم العودة للقائمة الرئيسية.", reply_markup=get_main_keyboard())
        return MAIN_MENU

# --- أوامر البوت الأساسية ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    username = update.effective_user.username or "مستخدم"
    context.user_data.clear()

    if context.args and context.args[0].isdigit():
        ref_id = int(context.args[0])
        if ref_id != user_id:
            context.user_data['referrer_id'] = ref_id

    async with aiosqlite.connect(DB_FILE) as db:
        async with db.execute("SELECT agreed_terms FROM users WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            if not row:
                ref_id = context.user_data.get('referrer_id', None)
                await db.execute("INSERT INTO users (user_id, username, referrer_id) VALUES (?, ?, ?)", (user_id, username, ref_id))
                await db.commit()
                agreed = 0
            else:
                agreed = row[0]

    if not agreed:
        terms_text = (
            "شروط واحكام استخدام البوت:\n\n"
            "🟥 أنت المسؤول الوحيد عن أموالك، دورنا يقتصر على الوساطة بينك وبين الموقع، مع ضمان إيداع وسحب أموالك بكفاءة وموثوقية.\n\n"
            "🟥 لا يجوز للاعب إيداع وسحب الأرصدة بهدف التبديل بين وسائل الدفع. تحتفظ إدارة البوت بالحق في سحب أي رصيد والاحتفاظ به إذا تم اكتشاف عملية تبديل أو أي انتهاك لقوانين البوت.\n\n"
            "🟥 إنشاء أكثر من حساب يؤدي إلى حظر جميع الحسابات وتجميد الأرصدة الموجودة فيها، وذلك وفقاً لشروط وأحكام الموقع للحد من الأنشطة الاحتيالية، وامتثالاً لسياسة اللعب النظيف.\n\n"
            "🟥 أي محاولات للغش أو إنشاء حسابات متعددة بغرض الاستفادة من رصيد الإحالة ستؤدي إلى تجميد حسابك فوراً وإزالة جميع الإحالات الخاصة بك.\n\n"
            "يُعدّ انضمامك للقناة والاستمرار في استخدام البوت بمثابة الموافقة على هذه الشروط، وتحمل المسؤولية الكاملة عن أي انتهاك لها."
        )
        keyboard = [[InlineKeyboardButton("✅ موافق على الشروط والأحكام", callback_data="agree_terms")]]
        await update.message.reply_text(terms_text, reply_markup=InlineKeyboardMarkup(keyboard))
        return ConversationHandler.END
    else:
        if await is_subscribed(user_id, context):
            await update.message.reply_text("أهلاً بك مجدداً في القائمة الرئيسية البوت جاهز لخدمتك.", reply_markup=get_main_keyboard())
            return MAIN_MENU
        else:
            channel_link = f"https://t.me/{CHANNEL_USERNAME.replace('@','')}"
            keyboard = [[InlineKeyboardButton("اضغط هنا للاشتراك في القناة 📢", url=channel_link)]]
            await update.message.reply_text("⚠️ عذراً! يجب أن تشترك بالقناة أولاً لتتمكن من استخدام البوت وميزاته.", reply_markup=InlineKeyboardMarkup(keyboard))
            return ConversationHandler.END

async def terms_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    
    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("UPDATE users SET agreed_terms = 1 WHERE user_id = ?", (user_id,))
        await db.commit()
    
    await query.answer("✅ تم قبول الشروط.")
    channel_link = f"https://t.me/{CHANNEL_USERNAME.replace('@','')}"
    keyboard = [[InlineKeyboardButton("اضغط هنا للاشتراك في القناة 📢", url=channel_link)]]
    
    await query.edit_message_text(
        "✅ تم قبول الشروط بنجاح!\n\nالآن يرجى الاشتراك في القناة لتفعيل البوت:\n" + channel_link,
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

# --- معالج أزرار القائمة الرئيسية ---
async def main_menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user_id = update.effective_user.id
    
    if not await is_subscribed(user_id, context):
        return MAIN_MENU

    if text == "⚽️ Ichancy ⚽️":
        await update.message.reply_text("⚽️ قائمة خدمات موقع إيشانسي ⚽️", reply_markup=get_ichancy_keyboard())
        return ICHANCY_MENU
    elif text == "🔻 الشحن في البوت 🔻":
        await update.message.reply_text("اختر طريقة الشحن المناسبة لك:", reply_markup=get_deposit_keyboard())
        return SHAHEN_MENU
    elif text == "🔺 السحب من البوت 🔺":
        async with aiosqlite.connect(DB_FILE) as db:
            async with db.execute("SELECT withdraw_status FROM users WHERE user_id = ?", (user_id,)) as cursor:
                row = await cursor.fetchone()
                status = row[0] if row else 'none'
        
        if status == 'pending':
            await update.message.reply_text("❌ عذراً، لا يمكنك رفع طلب سحب جديد! لديك طلب سحب سابق قيد الانتظار حالياً.", reply_markup=get_main_keyboard())
            return MAIN_MENU
            
        await update.message.reply_text("اختر طريقة السحب المطلوبة:", reply_markup=get_withdraw_keyboard())
        return WITHDRAW_MENU

    elif text == "🔄 استرداد اخر طلب سحب 🔄":
        async with aiosqlite.connect(DB_FILE) as db:
            async with db.execute("SELECT withdraw_status FROM users WHERE user_id = ?", (user_id,)) as cursor:
                row = await cursor.fetchone()
                status = row[0] if row else 'none'
        
        info_text = (
            "كيف يعمل الاسترداد؟\n"
            "- سيقوم النظام بإلغاء اخر طلب سحب قمت بتقديمه ولم تتم الموافقة عليه\n"
            "- يرجى الانتباه الى أن اخر طلب يمكن استرداده فقط\n"
            "- في حال رغبتك باسترداد طلبات سحب اخرى يرجى مراسلتنا عن طريق ارسال رسالة للدعم"
        )
        
        if status == 'pending':
            buttons = [[InlineKeyboardButton("🔄 استرداد الطلب المعلق", callback_data=f"refund_req_{user_id}")]]
            buttons.append([InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="back_to_main")])
            await update.message.reply_text(info_text, reply_markup=InlineKeyboardMarkup(buttons))
        else:
            await update.message.reply_text(info_text)
            await update.message.reply_text("لاتملك طلب سحب معلق في حسابك حالياً.", reply_markup=get_main_keyboard())
        return MAIN_MENU

    elif text == "💵 الرصيد 💵":
        async with aiosqlite.connect(DB_FILE) as db:
            async with db.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)) as cursor:
                row = await cursor.fetchone()
                bal = row[0] if row else 0.0
        await update.message.reply_text(f"💳 رصيدك الحالي في البوت هو: {bal:.2f} ليرة سورية")
        return MAIN_MENU
    elif text == "💰 دعوة الأصدقاء 💰":
        bot_info = await context.bot.get_me()
        ref_link = f"https://t.me/{bot_info.username}?start={user_id}"
        await update.message.reply_text(f"💰 شارك رابط إحالتك هذا مع أصدقائك لربح النقاط:\n{ref_link}")
        return MAIN_MENU
    elif text == "📝 الشروط والاحكام 📝":
        terms_text = (
            "شروط واحكام استخدام البوت:\n\n"
            "🟥 أنت المسؤول الوحيد عن أموالك، دورنا يقتصر على الوساطة بينك وبين الموقع، مع ضمان إيداع وسحب أموالك بكفاءة وموثوقية.\n\n"
            "🟥 لا يجوز للاعب إيداع وسحب الأرصدة بهدف التبديل بين وسائل الدفع. تحتفظ إدارة البوت بالحق في سحب أي رصيد والاحتفاظ به إذا تم اكتشاف عملية تبديل أو أي انتهاك لقوانين البوت.\n\n"
            "🟥 إنشاء أكثر من حساب يؤدي إلى حظر جميع الحسابات وتجميد الأرصدة الموجودة فيها، وذلك وفقاً لشروط وأحكام الموقع للحد من الأنشطة الاحتيالية، وامتثالاً لسياسة اللعب النظيف.\n\n"
            "🟥 أي محاولات للغش أو إنشاء حسابات متعددة بغرض الاستفادة من رصيد الإحالة ستؤدي إلى تجميد حسابك فوراً وإزالة جميع الإحالات الخاصة بك.\n\n"
            "يُعدّ انضمامك للقناة والاستمرار في استخدام البوت بمثابة الموافقة على هذه الشروط، وتحمل المسؤولية الكاملة عن أي انتهاك لها."
        )
        await update.message.reply_text(terms_text)
        return MAIN_MENU
    elif text == "💬 التواصل مع الدعم 💬":
        await update.message.reply_text(f"💬 للتواصل مع الدعم الفني يرجى مراسلة المعرف التالي: {SUPPORT_USERNAME}")
        return MAIN_MENU
    
    await update.message.reply_text("⚠️ عذراً، الخيار غير صحيح. يرجى استخدام الأزرار المتاحة أسفل الشاشة للتنقل.", reply_markup=get_main_keyboard())
    return MAIN_MENU

# --- معالجة طلبات إلغاء السحب واسترداد الأموال التفاعلية ---
async def refund_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    if query.data == "back_to_main":
        await query.answer()
        await query.message.reply_text("تم العودة للقائمة الرئيسية.", reply_markup=get_main_keyboard())
        return

    if query.data.startswith("refund_req_"):
        await query.answer()
        async with aiosqlite.connect(DB_FILE) as db:
            async with db.execute("SELECT withdraw_status, last_withdraw_amount, last_admin_msg_id FROM users WHERE user_id = ?", (user_id,)) as cursor:
                row = await cursor.fetchone()
                status, total_debited, admin_msg_id = row if row else ('none', 0.0, None)
        
        if status != 'pending' or total_debited <= 0:
            await query.edit_message_text("❌ ليس لديك أي طلب سحب معلق حالياً لاسترداده.")
            return

        async with aiosqlite.connect(DB_FILE) as db:
            await db.execute("UPDATE users SET balance = balance + ?, withdraw_status = 'none', last_withdraw_amount = 0.0 WHERE user_id = ?", (total_debited, user_id))
            await db.commit()
            
        if admin_msg_id:
            try: await context.bot.edit_message_text(chat_id=ADMIN_ID, message_id=admin_msg_id, text=f"🚫 طلب سحب ملغي ومسترد من قبل المستخدم تلقائياً.")
            except Exception: pass
            
        await query.edit_message_text(f"✅ تم استرداد طلب السحب المعلق الخاص بك بنجاح وإعادة كامل الرصيد المخصوم لطلبك.")
        await query.message.reply_text("تمت العملية بنجاح.", reply_markup=get_main_keyboard())

# --- قائمة خدمات إيشانسي ---
async def ichancy_menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user_id = update.effective_user.id
    
    if text == "🔙 القائمة الرئيسية":
        await update.message.reply_text("تم العودة للقائمة الرئيسية.", reply_markup=get_main_keyboard())
        return MAIN_MENU
        
    async with aiosqlite.connect(DB_FILE) as db:
        async with db.execute("SELECT ichancy_user, ichancy_pass, balance, ichancy_player_id FROM users WHERE user_id = ?", (user_id,)) as cursor:
            user_row = await cursor.fetchone()
            ichancy_user, ichancy_pass, current_bal, player_id = user_row if user_row else (None, None, 0.0, None)

    if text == "انشاء حساب":
        if has_user_account(user_id) or ichancy_user:
            await update.message.reply_text("❌ عذراً، لا يمكنك إنشاء أكثر من حساب واحد.")
            return ICHANCY_MENU
        await update.message.reply_text("👤 يرجى إدخال اسم المستخدم المراد إنشاؤه (أحرف إنجليزية وأرقام دون فواصل):")
        return REG_USER
    elif text == "معلومات حسابي":
        if not ichancy_user:
            await update.message.reply_text("⚠️ ليس لديك أي حساب مسجل في البوت حالياً.")
        else:
            await update.message.reply_text(
                f"📋 **معلومات حساب إيشانسي الخاص بك:**\n\n👤 **اسم المستخدم:** `{ichancy_user}`\n🔑 **كلمة المرور:** `{ichancy_pass}`\n🆔 **معرف اللاعب:** `{player_id}`",
                parse_mode="Markdown"
            )
        return ICHANCY_MENU
    elif text == "شحن رصيد في الحساب":
        if not ichancy_user:
            await update.message.reply_text("يرجى إنشاء حساب أولاً.")
            return ICHANCY_MENU
        await update.message.reply_text(f"أدخل المبلغ المراد شحنه من رصيد البوت الخاص بك (رصيدك الحالي: {current_bal}):")
        return DEP_M_ACC
    elif text == "سحب رصيد من الحساب":
        if not ichancy_user:
            await update.message.reply_text("يرجى إنشاء حساب أولاً.")
            return ICHANCY_MENU
        await update.message.reply_text("أدخل قيمة الرصيد المراد سحبها من الموقع لإضافتها لرصيد البوت:")
        return WITH_M_ACC
    
    await update.message.reply_text("⚠️ خيار غير صحيح، يرجى اختيار أحد الخيارات من الأزرار الظاهرة بالأسفل.", reply_markup=get_ichancy_keyboard())
    return ICHANCY_MENU

# --- عملية تسجيل اللاعب ---
async def reg_user_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    username = update.message.text.strip()
    if username in ALL_MENU_BUTTONS:
        return await handle_global_buttons(update, context, username)
    
    context.user_data['reg_username'] = username
    await update.message.reply_text("شكراً لك. الآن الرجاء إدخال كلمة المرور الخاصة بك:")
    return REG_PASS

async def reg_user_pass(update: Update, context: ContextTypes.DEFAULT_TYPE):
    password = update.message.text.strip()
    if password in ALL_MENU_BUTTONS:
        return await handle_global_buttons(update, context, password)
        
    username = context.user_data.get('reg_username')
    user_id = update.effective_user.id
    
    token = await get_agent_tokens()
    if not token:
        await update.message.reply_text("❌ خطأ في الاتصال بخادم الموقع حالياً، حاول مجدداً لاحقاً.", reply_markup=get_ichancy_keyboard())
        return ICHANCY_MENU

    headers = {
        "Authorization": f"Bearer {token}", 
        "Content-Type": "application/json",
        "Accept": "application/json, text/plain, */*",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    
    payload = {
        "player": {
            "email": f"{username}@botuser.com", 
            "password": password, 
            "parentId": int(AGENT_ID),  
            "login": username,
            "currencyCode": "NSP",
            "registrationPlatform": 1  
        }
    }
    
    url = f"{ICHANCY_API_BASE.rstrip('/')}/global/api/UserApi/registerPlayer"
    try:
        async with httpx.AsyncClient(verify=False) as client:
            res = await client.post(url, json=payload, headers=headers, timeout=15.0)
            data = res.json()
            
            # معالجة انتهاء صلاحية التوكن المفاجئ بناءً على توثيق الصفحة 3 لملف الدمج
            if data.get("result") == "ex":
                logger.info("تم رصد انتهاء توكن أثناء التسجيل، يتم التجديد الإجباري...")
                token = await get_agent_tokens(force_refresh=True)
                headers["Authorization"] = f"Bearer {token}"
                res = await client.post(url, json=payload, headers=headers, timeout=15.0)
                data = res.json()

            if res.status_code == 200 and data.get("status") == True:
                player_id = "غير معروف"
                if isinstance(data.get("result"), dict):
                    player_id = data["result"].get("id", "غير معروف")
                
                async with aiosqlite.connect(DB_FILE) as db:
                    await db.execute(
                        "UPDATE users SET ichancy_user = ?, ichancy_pass = ?, ichancy_player_id = ? WHERE user_id = ?",
                        (username, password, str(player_id), user_id)
                    )
                    await db.commit()
                
                save_user_account(user_id)
                await update.message.reply_text("🎉 تم إنشاء حسابك بنجاح في الموقع وحفظه بالبوت!", reply_markup=get_ichancy_keyboard())
            else:
                msg_err = data.get("message", "بيانات مكررة أو غير مدعومة من السيرفر")
                await update.message.reply_text(f"❌ فشل إنشاء الحساب من السيرفر: {msg_err}", reply_markup=get_ichancy_keyboard())
    except Exception as e:
        logger.error(f"Error during registration execution: {e}")
        await update.message.reply_text("❌ حدث خطأ غير متوقع أثناء معالجة وإرسال طلب التسجيل.", reply_markup=get_ichancy_keyboard())
    
    return ICHANCY_MENU

# --- عمليات إيداع وشحن الرصيد الفعلي للموقع من رصيد البوت ---
async def deposit_to_ichancy_acc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    amount_str = update.message.text.strip()
    user_id = update.effective_user.id
    if amount_str in ALL_MENU_BUTTONS:
        return await handle_global_buttons(update, context, amount_str)

    if not amount_str.isdigit() or float(amount_str) <= 0:
        await update.message.reply_text("⚠️ تحذير: القيمة المدخلة غير صحيحة! يرجى إرسال مبلغ الشحن بشكل أرقام صحيحة فقط:")
        return DEP_M_ACC
    amount = float(amount_str)
    
    async with aiosqlite.connect(DB_FILE) as db:
        async with db.execute("SELECT balance, ichancy_player_id FROM users WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            balance, player_id = row if row else (0.0, None)
            
    if amount > balance:
        await update.message.reply_text("❌ عذراً، رصيدك الحالي في البوت غير كافي لإتمام هذه العملية.", reply_markup=get_ichancy_keyboard())
        return ICHANCY_MENU
        
    token = await get_agent_tokens()
    if not token:
        await update.message.reply_text("خطأ في الاتصال بخادم الكاشيرة، حاول لاحقاً.", reply_markup=get_ichancy_keyboard())
        return ICHANCY_MENU
        
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    payload = {"amount": amount, "comment": "شحن عبر البوت", "playerId": player_id if player_id else "", "currencyCode": "NSP", "currency": "NSP", "moneyStatus": 5}
    async with httpx.AsyncClient(verify=False) as client:
        url = f"{ICHANCY_API_BASE.rstrip('/')}/global/api/UserApi/depositToPlayer"
        try:
            res = await client.post(url, json=payload, headers=headers)
            data = res.json()
            if data.get("result") == "ex":
                token = await get_agent_tokens(force_refresh=True)
                headers["Authorization"] = f"Bearer {token}"
                res = await client.post(url, json=payload, headers=headers)
                data = res.json()

            if res.status_code == 200 and data.get("status") == True and data.get("result") is not False:
                async with aiosqlite.connect(DB_FILE) as db:
                    await db.execute("UPDATE users SET balance = balance - ? WHERE user_id = ?", (amount, user_id))
                    await db.commit()
                await update.message.reply_text(f"✅ تم شحن حسابك بنجاح بمبلغ {amount} ليرة سورية.", reply_markup=get_ichancy_keyboard())
            else:
                await update.message.reply_text("❌ فشلت عملية الشحن، تفقد حساب الكاشير أو تواصل مع الإدارة.", reply_markup=get_ichancy_keyboard())
        except Exception as e:
            await update.message.reply_text("خطأ غير متوقع أثناء معالجة العملية.")
    return ICHANCY_MENU

# --- سحب رصيد اللاعب من الموقع لحساب البوت المحلي (تمت مطابقتها لصفحة 18 بقيمة سالبة) ---
async def withdraw_from_ichancy_acc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    amount_str = update.message.text.strip()
    user_id = update.effective_user.id
    if amount_str in ALL_MENU_BUTTONS:
        return await handle_global_buttons(update, context, amount_str)

    if not amount_str.isdigit() or float(amount_str) <= 0:
        await update.message.reply_text("⚠️ تحذير: القيمة المدخلة غير صحيحة. يرجى كتابة مبلغ السحب المطلوب بالأرقام فقط:")
        return WITH_M_ACC
    amount = float(amount_str)
    
    token = await get_agent_tokens()
    if not token:
        await update.message.reply_text("خطأ في الاتصال بخادم الكاشيرة، حاول لاحقاً.", reply_markup=get_ichancy_keyboard())
        return ICHANCY_MENU
        
    async with aiosqlite.connect(DB_FILE) as db:
        async with db.execute("SELECT ichancy_player_id FROM users WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            player_id = row[0] if row else None
            
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    
    # ⚠️ تعديل جوهري بناء على صفحة 18 من مستند الكاشير: القيمة يجب أن تكون سالبة عند السحب من اللاعب
    negative_amount = -abs(amount)
    
    payload = {
        "amount": negative_amount, 
        "comment": "سحب للبوت", 
        "playerId": player_id if player_id else "", 
        "currencyCode": "NSP", 
        "currency": "NSP", 
        "moneyStatus": 5
    }
    
    async with httpx.AsyncClient(verify=False) as client:
        url = f"{ICHANCY_API_BASE.rstrip('/')}/global/api/UserApi/withdrawFromPlayer"
        try:
            res = await client.post(url, json=payload, headers=headers)
            data = res.json()
            if data.get("result") == "ex":
                token = await get_agent_tokens(force_refresh=True)
                headers["Authorization"] = f"Bearer {token}"
                res = await client.post(url, json=payload, headers=headers)
                data = res.json()

            if res.status_code == 200 and data.get("status") == True:
                async with aiosqlite.connect(DB_FILE) as db:
                    await db.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user_id))
                    await db.commit()
                await update.message.reply_text(f"✅ تم سحب مبلغ {amount} من حسابك في الموقع بنجاح وإضافته إلى رصيدك بالبوت.", reply_markup=get_ichancy_keyboard())
            else:
                # طباعة تفاصيل الخطأ القادم من السيرفر للمساعدة في فحص القيود
                content_err = "فشل طلب السحب، تأكد من وجود رصيد كافٍ في حسابك بالموقع أولاً."
                if "notification" in data and len(data["notification"]) > 0:
                    content_err = data["notification"][0].get("content", content_err)
                await update.message.reply_text(f"❌ {content_err}", reply_markup=get_ichancy_keyboard())
        except Exception as e:
            logger.error(f"Withdraw error: {e}")
            await update.message.reply_text("❌ فشل في معالجة طلب السحب التلقائي.")
    return ICHANCY_MENU

# --- قائمة طرق الشحن في البوت (إيداع محلي كاش) ---
async def deposit_menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if text in ALL_MENU_BUTTONS and text not in ["شام كاش سوري", "شام كاش دولار", "سريتيل كاش"]:
        return await handle_global_buttons(update, context, text)

    SHAM_CASH_CODE = "4feecc04d6cff51c6f475c05a538d522"
    SYRIATEL_CASH_CODE = "99214516"

    if text == "شام كاش سوري":
        await update.message.reply_text(
            f"أرسل المبلغ المراد شحنه إلى الحساب التالي وبعملة السوري.\n\nالحساب الخاص بالبوت:\n`{SHAM_CASH_CODE}`\n\nبعد دفع المبلغ... قم بإرسال رقم العملية المكون من 9 أو 10 أرقام.\n⚠️ لا تقبل عملية الشحن من دون رقم العملية!", 
            parse_mode="Markdown"
        )
        return SHAM_S

    elif text == "شام كاش دولار":
        await update.message.reply_text(
            f"أرسل المبلغ المراد شحنه إلى الحساب التالي وبعملة الدولار حصراً.\n\nالحساب الخاص بالبوت:\n`{SHAM_CASH_CODE}`\n\nبعد دفع المبلغ... قم بإرسال رقم العملية المكون من 9 أو 10 أرقام.\n⚠️ لا تقبل عملية الشحن من دون رقم العملية!", 
            parse_mode="Markdown"
        )
        return SHAM_D

    elif text == "سريتيل كاش":
        await update.message.reply_text(
            f"أرسل المبلغ المراد شحنه إلى الكود التالي وبطريقة التحويل اليدوي.\n\nكود السيرتيل كاش الخاص بالبوت:\n`{SYRIATEL_CASH_CODE}`\n\nوبعد دفع المبلغ، قم بإرسال رقم العملية المكون من 12 رقم.\n\n⚠️ **تنبيه:** لا تقبل عمليات الشحن من دون رقم العملية!",
            parse_mode="Markdown"
        )
        return SYRIATEL_C
    
    await update.message.reply_text("⚠️ خيار غير صحيح، يرجى اختيار وسيلة الإيداع من الأزرار المتاحة بالأسفل.", reply_markup=get_deposit_keyboard())
    return SHAHEN_MENU

async def finalize_deposit_request(update: Update, context: ContextTypes.DEFAULT_TYPE, method_name: str, amount: float, tx_id: str):
    user_id = update.effective_user.id
    
    report_text = f"🔔 **طلب إيداع جديد يحتاج موافقة:**\n\n👤 المستخدم: `{user_id}`\n💳 الطريقة: {method_name}\n🔢 رقم العملية: `{tx_id}`\n💰 المبلغ: {amount:.2f} ل.س"
    admin_keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("✅ موافقة", callback_data=f"d_app_{user_id}_{amount}"), InlineKeyboardButton("❌ رفض", callback_data=f"d_rej_{user_id}_{amount}")]])
    
    await context.bot.send_message(chat_id=ADMIN_ID, text=report_text, parse_mode="Markdown", reply_markup=admin_keyboard)
    await update.message.reply_text("طلبك قيد المعالجة حالياً، يرجى الانتظار لحين مراجعته من الإدارة والموافقة.", reply_markup=get_main_keyboard())
    return MAIN_MENU

async def admin_deposit_decision(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    parts = query.data.split("_")
    action, target_user_id, amount = parts[1], int(parts[2]), float(parts[3])
    if action == "app":
        async with aiosqlite.connect(DB_FILE) as db: 
            await db.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, target_user_id))
            await db.commit()
        await query.edit_message_text(text=f"{query.message.text}\n\n✅ تم قبول الإيداع.")
        try: await context.bot.send_message(chat_id=target_user_id, text=f"✅ تم قبول إيداعك! أضيفت {amount} ل.س لرصيدك.")
        except: pass
    else:
        await query.edit_message_text(text=f"{query.message.text}\n\n❌ تم رفض الإيداع.")
        try: await context.bot.send_message(chat_id=target_user_id, text="❌ تم رفض طلب الإيداع من قبل الإدارة.")
        except: pass

async def process_sham_s_tx(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tx_id = update.message.text.strip()
    if tx_id in ALL_MENU_BUTTONS: return await handle_global_buttons(update, context, tx_id)
    if not (tx_id.isdigit() and len(tx_id) in [9, 10]):
        await update.message.reply_text("⚠️ تحذير: رقم العملية غير صحيح! يجب أن يتكون من 9 أو 10 أرقام.")
        return SHAM_S
    context.user_data['tx_id'] = tx_id
    await update.message.reply_text("ادخل المبلغ المالي الذي تم ارساله بالليرة السورية:")
    return SHAM_S_A

async def process_sham_s_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    amount_str = update.message.text.strip()
    if_global = await handle_global_buttons(update, context, amount_str) if amount_str in ALL_MENU_BUTTONS else None
    if if_global: return if_global
    if not amount_str.isdigit() or float(amount_str) <= 0:
        await update.message.reply_text("⚠️ يرجى إدخال مبلغ صحيح.")
        return SHAM_S_A
    return await finalize_deposit_request(update, context, "شام كاش سوري", float(amount_str), context.user_data.get('tx_id'))

async def process_sham_d_tx(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tx_id = update.message.text.strip()
    if tx_id in ALL_MENU_BUTTONS: return await handle_global_buttons(update, context, tx_id)
    if not (tx_id.isdigit() and len(tx_id) in [9, 10]):
        await update.message.reply_text("⚠️ رقم عملية غير صحيح. أعد الإدخال:")
        return SHAM_D
    context.user_data['tx_id'] = tx_id
    await update.message.reply_text("ادخل المبلغ المالي المرسل (بالدولار):")
    return SHAM_D_A

async def process_sham_d_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    amount_str = update.message.text.strip()
    if_global = await handle_global_buttons(update, context, amount_str) if amount_str in ALL_MENU_BUTTONS else None
    if if_global: return if_global
    try: 
        usd_amt = float(amount_str)
        syr_amt = usd_amt * DOLLAR_RATE
    except: 
        return SHAM_D_A
    return await finalize_deposit_request(update, context, "شام كاش دولار", syr_amt, context.user_data.get('tx_id'))

async def process_syr_tx(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tx_id = update.message.text.strip()
    if tx_id in ALL_MENU_BUTTONS: return await handle_global_buttons(update, context, tx_id)
    if not (tx_id.isdigit() and len(tx_id) == 12):
        await update.message.reply_text("⚠️ رقم عملية سيريتيل كاش غير صحيح. أعد المحاولة:")
        return SYRIATEL_C
    context.user_data['tx_id'] = tx_id
    await update.message.reply_text("ادخل المبلغ السوري الذي تم تحويله:")
    return SYRIATEL_C_A

async def process_syr_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    amount_str = update.message.text.strip()
    if_global = await handle_global_buttons(update, context, amount_str) if amount_str in ALL_MENU_BUTTONS else None
    if if_global: return if_global
    if not amount_str.isdigit() or float(amount_str) <= 0: return SYRIATEL_C_A
    return await finalize_deposit_request(update, context, "سريتيل كاش", float(amount_str), context.user_data.get('tx_id'))

# --- قائمة السحب من البوت لكاش خارجي ---
async def withdraw_menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user_id = update.effective_user.id

    if text in ALL_MENU_BUTTONS and text not in ["شام كاش دولار (سحب)", "شام كاش سوري (سحب)", "سريتيل كاش (سحب)", "حواله مالية"]:
        return await handle_global_buttons(update, context, text)

    async with aiosqlite.connect(DB_FILE) as db:
        async with db.execute("SELECT withdraw_status FROM users WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            status = row[0] if row else 'none'
    if status == 'pending':
        await update.message.reply_text("❌ لديك طلب سحب قديم معلق. يرجى الانتظار لحين معالجته أو استرداده.", reply_markup=get_main_keyboard())
        return MAIN_MENU

    if text == "شام كاش دولار (سحب)":
        await update.message.reply_text("المدة: 24 ساعة ● العمولة: 10% من المبلغ المسحوب\n\nحدد قيمة المبلغ بالدولار:")
        return WITH_SHAM_D_AMT
    elif text == "شام كاش سوري (سحب)":
        await update.message.reply_text("المدة: 24 ساعة ● العمولة: 10% من المبلغ المسحوب ● الحد الادنى : 500\n\nحدد قيمة المبلغ بالليرة السورية:")
        return WITH_SHAM_S_AMT
    elif text == "سريتيل كاش (سحب)":
        await update.message.reply_text("المدة: 12 ساعة ● العمولة: 5% من المبلغ المسحوب ● الحد الادنى : 500\n\nحدد قيمة المبلغ بالليرة السورية:")
        return WITH_SYR_AMT
    elif text == "حواله مالية":
        await update.message.reply_text("حوالات الهرم - الفؤاد ● العمولة: 10% من المبلغ المسحوب\n\nحدد قيمة المبلغ بالليرة السورية:")
        return WITH_HARM_AMT
    
    await update.message.reply_text("⚠️ خيار غير صحيح، يرجى اختيار طريقة السحب المطلوبة من القائمة.", reply_markup=get_withdraw_keyboard())
    return WITHDRAW_MENU


async def finalize_withdraw_request(update: Update, context: ContextTypes.DEFAULT_TYPE, method_name: str, requested_amount: float, commission_percentage: float, wallet_info: str, is_usd: bool = False):
    user_id = update.effective_user.id
    
    if is_usd:
        total_to_deduct_syr = requested_amount * DOLLAR_RATE
        commission_syr = total_to_deduct_syr * commission_percentage
        net_to_send_syr = total_to_deduct_syr - commission_syr
        net_to_send_usd = requested_amount * (1 - commission_percentage)
    else:
        total_to_deduct_syr = requested_amount
        commission_syr = total_to_deduct_syr * commission_percentage
        net_to_send_syr = total_to_deduct_syr - commission_syr

    async with aiosqlite.connect(DB_FILE) as db:
        async with db.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            current_balance = row[0] if row else 0.0

    if total_to_deduct_syr > current_balance:
        await update.message.reply_text(f"❌ رصيدك الحالي غير كافي لسحب هذا المبلغ.", reply_markup=get_main_keyboard())
        return MAIN_MENU

    remaining_balance = current_balance - total_to_deduct_syr

    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("UPDATE users SET balance = ?, withdraw_status = 'pending', last_withdraw_amount = ? WHERE user_id = ?", 
                         (remaining_balance, total_to_deduct_syr, user_id))
        await db.commit()

    report_text = (
        f"📊 **تفاصيل طلب السحب الخاص بك:**\n"
        f"━━━━━━━━━━━━━━━━━━━\n"
        f"🔹 **طريقة السحب:** {method_name}\n"
        f"💵 **إجمالي المبلغ المسحوب من رصيدك:** {requested_amount:.2f} {'$' if is_usd else 'ل.س'}\n"
        f"✨ **العمولة المستقطعة:** {commission_syr:.2f} ل.س ({int(commission_percentage*100)}%)\n"
        f"💰 **صافي المبلغ الذي سيصلك فعلياً:** {net_to_send_usd if is_usd else net_to_send_syr:.2f} {'$' if is_usd else 'ل.س'}\n"
        f"💳 **رصيدك المتبقي في البوت:** {remaining_balance:.2f} ل.س\n"
        f"📌 **بيانات التحويل:** `{wallet_info}`\n"
        f"━━━━━━━━━━━━━━━━━━━\n"
        f"⏳ **الحالة:** قيد الانتظار."
    )

    await update.message.reply_text(report_text, parse_mode="Markdown", reply_markup=get_main_keyboard())

    admin_keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ موافقة", callback_data=f"w_app_{user_id}_{total_to_deduct_syr}"), 
         InlineKeyboardButton("❌ رفض", callback_data=f"w_rej_{user_id}_{total_to_deduct_syr}")]
    ])
    
    admin_msg = await context.bot.send_message(
        chat_id=ADMIN_ID, 
        text=f"🔔 **طلب سحب جديد يحتاج موافقة:**\n\n👤 **معرف المستخدم:** {user_id}\n" + report_text,
        parse_mode="Markdown",
        reply_markup=admin_keyboard
    )

    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("UPDATE users SET last_admin_msg_id = ? WHERE user_id = ?", (admin_msg.message_id, user_id))
        await db.commit()

    return MAIN_MENU

async def with_sham_d_amt_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    amt_str = update.message.text.strip()
    if amt_str in ALL_MENU_BUTTONS: return await handle_global_buttons(update, context, amt_str)
    try:
        usd_amt = float(amt_str)
        if usd_amt <= 0: raise ValueError
    except ValueError:
        await update.message.reply_text("⚠️ تحذير: يرجى كتابة مبلغ رقمي صحيح بالدولار:")
        return WITH_SHAM_D_AMT
    context.user_data['w_amount_base'] = usd_amt
    await update.message.reply_text("ارسل عنوان محفظة الشام كاش المراد الارسال اليها:")
    return WITH_SHAM_D_WAL

async def with_sham_d_wal_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    wallet = update.message.text.strip()
    if wallet in ALL_MENU_BUTTONS: return await handle_global_buttons(update, context, wallet)
    if len(wallet) < 5 or wallet.isdigit():
        await update.message.reply_text("⚠️ تحذير: معرف أو عنوان المحفظة قصير جداً. أعد إرساله مجدداً:")
        return WITH_SHAM_D_WAL
    base_amt = context.user_data.get('w_amount_base')
    return await finalize_withdraw_request(update, context, "شام كاش دولار (سحب)", base_amt, 0.10, wallet, is_usd=True)

async def with_sham_s_amt_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    amt_str = update.message.text.strip()
    if amt_str in ALL_MENU_BUTTONS: return await handle_global_buttons(update, context, amt_str)
    try:
        syr_amt = float(amt_str)
        if syr_amt < 500:
            await update.message.reply_text("⚠️ الحد الأدنى للسحب هو 500 ل.س. يرجى إدخال قيمة مساوية أو أكبر:")
            return WITH_SHAM_S_AMT
    except ValueError:
        await update.message.reply_text("⚠️ تحذير: القيمة المدخلة للمبلغ غير صحيحة.")
        return WITH_SHAM_S_AMT
    context.user_data['w_amount_base'] = syr_amt
    await update.message.reply_text("يرجى إدخال محفظة الشام كاش الخاصة بك:")
    return WITH_SHAM_S_WAL

async def with_sham_s_wal_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    wallet = update.message.text.strip()
    if wallet in ALL_MENU_BUTTONS: return await handle_global_buttons(update, context, wallet)
    if len(wallet) < 5:
        await update.message.reply_text("⚠️ تحذير: عنوان محفظة الشام كاش المدخل غير صحيح، يرجى إعادة كتابته:")
        return WITH_SHAM_S_WAL
    base_amt = context.user_data.get('w_amount_base')
    return await finalize_withdraw_request(update, context, "شام كاش سوري (سحب)", base_amt, 0.10, wallet)

async def with_syr_amt_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    amt_str = update.message.text.strip()
    if amt_str in ALL_MENU_BUTTONS: return await handle_global_buttons(update, context, amt_str)
    try:
        syr_amt = float(amt_str)
        if syr_amt < 500:
            await update.message.reply_text("⚠️ الحد الأدنى للسحب هو 500 ل.س. يرجى كتابة مبلغ أكبر:")
            return WITH_SYR_AMT
    except ValueError:
        await update.message.reply_text("⚠️ تحذير: يرجى إدخال قيمة رقمية مفهومة وصحيحة حصراً للمبلغ:")
        return WITH_SYR_AMT
    context.user_data['w_amount_base'] = syr_amt
    await update.message.reply_text("أرسل كود الحافظة (سيريتيل كاش) والمكون من أرقام:")
    return WITH_SYR_WAL

async def with_syr_wal_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    wallet = update.message.text.strip()
    if wallet in ALL_MENU_BUTTONS: return await handle_global_buttons(update, context, wallet)
    if not wallet.isdigit() or len(wallet) < 6:
        await update.message.reply_text("⚠️ تحذير: رقم أو كود حافظة سيريتيل كاش المدخل غير صحيح! يرجى إدخال أرقام صحيحة:")
        return WITH_SYR_WAL
    base_amt = context.user_data.get('w_amount_base')
    return await finalize_withdraw_request(update, context, "سريتيل كاش (سحب)", base_amt, 0.05, wallet)

async def with_harm_amt_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    amt_str = update.message.text.strip()
    if amt_str in ALL_MENU_BUTTONS: return await handle_global_buttons(update, context, amt_str)
    try:
        syr_amt = float(amt_str)
        if syr_amt <= 0: raise ValueError
    except ValueError:
        await update.message.reply_text("⚠️ تحذير: القيمة المدخلة لمبلغ الحوالة غير صحيحة، يرجى كتابة أرقام فقط:")
        return WITH_HARM_AMT
    context.user_data['w_amount_base'] = syr_amt
    await update.message.reply_text("يرجى إدخال معلوماتك الشخصية بالكامل (الاسم الكامل - رقم الهاتف - المحافظة) لاستلام الحوالة:")
    return WITH_HARM_INFO

async def with_harm_info_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    info = update.message.text.strip()
    if info in ALL_MENU_BUTTONS: return await handle_global_buttons(update, context, info)
    if len(info) < 12 or info.isdigit():
        await update.message.reply_text("⚠️ تحذير: يرجى كتابة البيانات بالكامل وبشكل واضح:")
        return WITH_HARM_INFO
    base_amt = context.user_data.get('w_amount_base')
    return await finalize_withdraw_request(update, context, "حواله مالية", base_amt, 0.10, info)

# --- قرار المسؤول للسحب ---
async def admin_decision_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    parts = query.data.split("_")
    action, target_user_id, total_debited = parts[1], int(parts[2]), float(parts[3])
    
    if action == "app":
        async with aiosqlite.connect(DB_FILE) as db:
            await db.execute("UPDATE users SET withdraw_status = 'none', last_withdraw_amount = 0.0 WHERE user_id = ?", (target_user_id,))
            await db.commit()
        await query.edit_message_text(text=f"{query.message.text}\n\n✅ تم قبول الطلب بنجاح.")
        try: await context.bot.send_message(chat_id=target_user_id, text="✅ وافقت الإدارة على طلب السحب الخاص بك وتم تحويل الأموال بنجاح.")
        except Exception: pass
        
    elif action == "rej":
        async with aiosqlite.connect(DB_FILE) as db:
            await db.execute("UPDATE users SET balance = balance + ?, withdraw_status = 'none', last_withdraw_amount = 0.0 WHERE user_id = ?", (total_debited, target_user_id))
            await db.commit()
        await query.edit_message_text(text=f"{query.message.text}\n\n❌ تم رفض الطلب وإعادة الرصيد.")
        try: await context.bot.send_message(chat_id=target_user_id, text=f"❌ تم رفض طلب السحب الخاص بك وتم إعادة المبلغ لحسابك.")
        except Exception: pass

async def set_bot_menu_commands(application: Application):
    await application.bot.set_my_commands([("start", "إعادة تشغيل البوت 🔄")])

# --- تشغيل البوت ---
def main():
    import asyncio
    try:
        loop = asyncio.get_event_loop()
        loop.run_until_complete(init_db())
    except RuntimeError:
        asyncio.run(init_db())

    app = Application.builder().token(BOT_TOKEN).post_init(set_bot_menu_commands).build()
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, check_subscription_middleware), group=-1)

    conv_handler = ConversationHandler(
        entry_points=[
            CommandHandler("start", start),
            MessageHandler(filters.TEXT & ~filters.COMMAND, main_menu_handler)
        ],
        states={
            MAIN_MENU: [MessageHandler(filters.TEXT & ~filters.COMMAND, main_menu_handler)],
            ICHANCY_MENU: [MessageHandler(filters.TEXT & ~filters.COMMAND, ichancy_menu_handler)],
            REG_USER: [MessageHandler(filters.TEXT & ~filters.COMMAND, reg_user_name)],
            REG_PASS: [MessageHandler(filters.TEXT & ~filters.COMMAND, reg_user_pass)],
            DEP_M_ACC: [MessageHandler(filters.TEXT & ~filters.COMMAND, deposit_to_ichancy_acc)],
            WITH_M_ACC: [MessageHandler(filters.TEXT & ~filters.COMMAND, withdraw_from_ichancy_acc)],
            
            SHAHEN_MENU: [MessageHandler(filters.TEXT & ~filters.COMMAND, deposit_menu_handler)],
            SHAM_S: [MessageHandler(filters.TEXT & ~filters.COMMAND, process_sham_s_tx)],
            SHAM_S_A: [MessageHandler(filters.TEXT & ~filters.COMMAND, process_sham_s_amount)],
            SHAM_D: [MessageHandler(filters.TEXT & ~filters.COMMAND, process_sham_d_tx)],
            SHAM_D_A: [MessageHandler(filters.TEXT & ~filters.COMMAND, process_sham_d_amount)],
            SYRIATEL_C: [MessageHandler(filters.TEXT & ~filters.COMMAND, process_syr_tx)],
            SYRIATEL_C_A: [MessageHandler(filters.TEXT & ~filters.COMMAND, process_syr_amount)],
            
            WITHDRAW_MENU: [MessageHandler(filters.TEXT & ~filters.COMMAND, withdraw_menu_handler)],
            WITH_SHAM_D_AMT: [MessageHandler(filters.TEXT & ~filters.COMMAND, with_sham_d_amt_handler)],
            WITH_SHAM_D_WAL: [MessageHandler(filters.TEXT & ~filters.COMMAND, with_sham_d_wal_handler)],
            WITH_SHAM_S_AMT: [MessageHandler(filters.TEXT & ~filters.COMMAND, with_sham_s_amt_handler)],
            WITH_SHAM_S_WAL: [MessageHandler(filters.TEXT & ~filters.COMMAND, with_sham_s_wal_handler)],
            WITH_SYR_AMT: [MessageHandler(filters.TEXT & ~filters.COMMAND, with_syr_amt_handler)],
            WITH_SYR_WAL: [MessageHandler(filters.TEXT & ~filters.COMMAND, with_syr_wal_handler)],
            WITH_HARM_AMT: [MessageHandler(filters.TEXT & ~filters.COMMAND, with_harm_amt_handler)],
            WITH_HARM_INFO: [MessageHandler(filters.TEXT & ~filters.COMMAND, with_harm_info_handler)]
        },
        fallbacks=[CommandHandler("start", start)]
    )
    
    app.add_handler(conv_handler)
    app.add_handler(CallbackQueryHandler(terms_callback, pattern="^agree_terms$"))
    app.add_handler(CallbackQueryHandler(refund_callback_handler, pattern="^(refund_req_|back_to_main)"))
    app.add_handler(CallbackQueryHandler(admin_decision_callback, pattern="^w_(app|rej)_"))
    app.add_handler(CallbackQueryHandler(admin_deposit_decision, pattern="^d_(app|rej)_"))
    
    print("تم دمج شروط الـ API الجديد... البوت جاهز للرفع والعمل العالمي!")
    app.run_polling()

if __name__ == "__main__":
    main()