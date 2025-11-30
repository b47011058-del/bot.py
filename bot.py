import logging
import requests
import json
import asyncio
import re
import httpx
from datetime import datetime, date
from telegram import (
    Update, 
    InlineKeyboardButton, 
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    KeyboardButton
)
from telegram.ext import (
    Application, 
    CommandHandler, 
    MessageHandler, 
    CallbackQueryHandler, 
    ConversationHandler, 
    ContextTypes, 
    filters
)
from telegram.constants import ParseMode

# ==============================================================================
# 1. الإعدادات الأساسية
# ==============================================================================

# إعدادات البوت
BOT_TOKEN = "7278916431:AAF3DKd6fGz_17kLsrE1PeC53Na5S9I_REI"  # استبدل بتوكن البوت الحقيقي
API_URL = "https://mtimpbkuwznteintrvqk.supabase.co/functions/v1/api-chat"
API_KEY = "wgpt_orfxa6l3mpncnaco7fk3hgi6xzmrdr2w"

# قائمة الأدمن (ضع هنا أي دي الأدمن الخاص بك)
ADMIN_IDS = [7845383853, 7845383853]  # استبدل بأيدي الأدمن الحقيقية

# قناة المطور الإجبارية
DEVELOPER_CHANNEL = "@HackerExos_VIP"  # استبدل بقناتك الحقيقية

# حالات المحادثة للوحة التحكم
BROADCAST_MESSAGE, FORWARD_MESSAGE, ADD_CHANNEL, REMOVE_CHANNEL, ADD_PRO_USER, REMOVE_PRO_USER, BAN_USER, UNBAN_USER = range(8)

# إعداد التسجيل
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ==============================================================================
# 2. نظام قاعدة البيانات (مؤقت)
# ==============================================================================

class Database:
    def __init__(self):
        self.users = {}
        self.channels = [{'id': DEVELOPER_CHANNEL, 'name': 'قناة المطور'}]
        self.pro_users = set()
        self.banned_users = set()
        self.errors = []
        self.notifications_enabled = True
        self.bot_active = True
        self.invite_links = {}  # {user_id: {'code': 'ABC123', 'uses': 0, 'subscribed_users': set(), 'pending_rewards': 0}}
        self.user_credits = {}  # {user_id: {'credits': 0, 'daily_messages': 0, 'last_reset': '2024-01-01'}}
        self.used_invite_codes = set()  # لمنع استخدام أكثر من رابط دعوة
    
    async def get_user_lang(self, user_id: int) -> str:
        """الحصول على لغة المستخدم"""
        return self.users.get(user_id, {}).get('lang', 'ar')
    
    async def get_total_users_count(self) -> int:
        """عدد المستخدمين الكلي"""
        return len(self.users)
    
    async def get_active_users_count(self) -> int:
        """عدد المستخدمين النشطين"""
        return len([u for u in self.users.values() if u.get('active', True)])
    
    async def get_banned_users_count(self) -> int:
        """عدد المستخدمين المحظورين"""
        return len(self.banned_users)
    
    async def get_pro_users_count(self) -> int:
        """عدد مستخدمي برو"""
        return len(self.pro_users)
    
    async def get_all_users(self):
        """الحصول على جميع المستخدمين"""
        return list(self.users.keys())
    
    async def add_pro_user(self, user_id: int):
        """إضافة مستخدم برو"""
        self.pro_users.add(user_id)
    
    async def remove_pro_user(self, user_id: int):
        """إزالة مستخدم برو"""
        self.pro_users.discard(user_id)
    
    async def ban_user(self, user_id: int):
        """حظر مستخدم"""
        self.banned_users.add(user_id)
    
    async def unban_user(self, user_id: int):
        """فك حظر مستخدم"""
        self.banned_users.discard(user_id)
    
    async def add_force_join_channel(self, channel_id: str, channel_name: str):
        """إضافة قناة إجبارية"""
        self.channels.append({'id': channel_id, 'name': channel_name})
    
    async def remove_force_join_channel(self, channel_id: str):
        """حذف قناة إجبارية"""
        self.channels = [ch for ch in self.channels if ch['id'] != channel_id]
    
    async def are_notifications_enabled(self) -> bool:
        """التحقق من تفعيل الإشعارات"""
        return self.notifications_enabled
    
    async def set_notifications_enabled(self, enabled: bool):
        """تفعيل/تعطيل الإشعارات"""
        self.notifications_enabled = enabled
    
    async def is_bot_active(self) -> bool:
        """التحقق من حالة البوت"""
        return self.bot_active
    
    async def set_bot_active(self, active: bool):
        """تفعيل/تعطيل البوت"""
        self.bot_active = active
    
    async def log_error(self, error_message: str, user_id: int = None):
        """تسجيل خطأ"""
        self.errors.append({
            'timestamp': datetime.now().isoformat(),
            'error_message': error_message,
            'user_id': user_id
        })
        # الاحتفاظ بآخر 100 خطأ فقط
        if len(self.errors) > 100:
            self.errors.pop(0)
    
    async def get_errors_count(self) -> int:
        """عدد الأخطاء"""
        return len(self.errors)
    
    async def get_latest_errors(self, count: int = 10):
        """الحصول على آخر الأخطاء"""
        return self.errors[-count:] if self.errors else []
    
    async def clear_all_errors(self):
        """مسح جميع الأخطاء"""
        self.errors.clear()
    
    # نظام الرصيد والرسائل اليومية
    async def get_user_credits(self, user_id: int) -> dict:
        """الحصول على رصيد المستخدم"""
        if user_id not in self.user_credits:
            self.user_credits[user_id] = {
                'credits': 0,
                'daily_messages': 0,
                'last_reset': date.today().isoformat()
            }
        return self.user_credits[user_id]
    
    async def reset_daily_messages(self, user_id: int):
        """إعادة تعيين الرسائل اليومية"""
        if user_id in self.user_credits:
            self.user_credits[user_id]['daily_messages'] = 0
            self.user_credits[user_id]['last_reset'] = date.today().isoformat()
    
    async def can_send_message(self, user_id: int) -> bool:
        """التحقق إذا كان المستخدم يمكنه إرسال رسالة"""
        user_credits = await self.get_user_credits(user_id)
        
        # التحقق من إعادة تعيين الرسائل اليومية
        today = date.today().isoformat()
        if user_credits['last_reset'] != today:
            await self.reset_daily_messages(user_id)
            user_credits = await self.get_user_credits(user_id)
        
        # مستخدمي برو لا حدود لهم
        if user_id in self.pro_users:
            return True
        
        # التحقق من الرسائل اليومية (10 للجميع)
        if user_credits['daily_messages'] < 10:
            return True
        
        # التحقق من الرصيد
        return user_credits['credits'] > 0
    
    async def use_message_credit(self, user_id: int):
        """استخدام رصيد رسالة"""
        user_credits = await self.get_user_credits(user_id)
        
        # مستخدمي برو لا يخصم منهم
        if user_id in self.pro_users:
            return True
        
        # زيادة عداد الرسائل اليومية
        user_credits['daily_messages'] += 1
        
        # إذا تجاوز الحد اليومي، يخصم من الرصيد
        if user_credits['daily_messages'] > 10:
            user_credits['credits'] -= 1
        
        return True
    
    async def add_credits(self, user_id: int, amount: int):
        """إضافة رصيد للمستخدم"""
        user_credits = await self.get_user_credits(user_id)
        user_credits['credits'] += amount
    
    async def get_remaining_messages(self, user_id: int) -> dict:
        """الحصول على الرسائل المتبقية"""
        user_credits = await self.get_user_credits(user_id)
        
        # التحقق من إعادة تعيين الرسائل اليومية
        today = date.today().isoformat()
        if user_credits['last_reset'] != today:
            await self.reset_daily_messages(user_id)
            user_credits = await self.get_user_credits(user_id)
        
        daily_remaining = max(0, 10 - user_credits['daily_messages'])
        credit_remaining = user_credits['credits']
        
        return {
            'daily': daily_remaining,
            'credits': credit_remaining,
            'is_pro': user_id in self.pro_users
        }
    
    # نظام رابط الدعوة
    async def generate_invite_code(self, user_id: int) -> str:
        """إنشاء كود دعوة للمستخدم"""
        import random
        import string
        
        code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
        self.invite_links[user_id] = {
            'code': code,
            'subscribed_users': set(),  # مستخدمين اشتركوا في القناة
            'pending_rewards': 0,  # عدد المشتركين المتبقي للوصول إلى 5
            'total_subscribed': 0  # إجمالي المشتركين
        }
        return code
    
    async def get_invite_code(self, user_id: int) -> str:
        """الحصول على كود الدعوة للمستخدم"""
        if user_id not in self.invite_links:
            return await self.generate_invite_code(user_id)
        return self.invite_links[user_id]['code']
    
    async def use_invite_code(self, code: str, new_user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
        """استخدام كود دعوة"""
        # منع استخدام أكثر من رابط دعوة
        if new_user_id in self.used_invite_codes:
            return False
        
        for user_id, data in self.invite_links.items():
            if data['code'] == code:
                # منع المستخدم من استخدام كوده الخاص
                if user_id == new_user_id:
                    return False
                
                # التحقق إذا كان المستخدم الجديد مشتركاً في القناة
                is_subscribed = await self.check_user_subscription(new_user_id, context)
                
                if is_subscribed:
                    # إضافة المستخدم إلى قائمة المشتركين
                    data['subscribed_users'].add(new_user_id)
                    data['total_subscribed'] += 1
                    data['pending_rewards'] += 1
                    
                    # إذا وصل عدد المشتركين إلى 5، منح 10 رصيد
                    if data['pending_rewards'] >= 5:
                        rewards_count = data['pending_rewards'] // 5
                        credits_to_add = rewards_count * 10
                        await self.add_credits(user_id, credits_to_add)
                        data['pending_rewards'] = data['pending_rewards'] % 5
                
                # إضافة 5 رصيد للمستخدم الجديد
                await self.add_credits(new_user_id, 5)
                
                #标记该用户已使用过邀请码
                self.used_invite_codes.add(new_user_id)
                
                return True
        return False
    
    async def check_user_subscription(self, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
        """التحقق من اشتراك المستخدم في القناة"""
        try:
            for channel in self.channels:
                member = await context.bot.get_chat_member(channel['id'], user_id)
                if member.status in ['left', 'kicked']:
                    return False
            return True
        except Exception as e:
            logger.error(f"Error checking subscription for {user_id}: {e}")
            return False
    
    async def get_invite_stats(self, user_id: int) -> dict:
        """الحصول على إحصائيات الدعوة"""
        if user_id not in self.invite_links:
            await self.generate_invite_code(user_id)
        return self.invite_links[user_id]
    
    async def get_credits_earned(self, user_id: int) -> int:
        """الحصول على إجمالي الرصيد المكتسب من الدعوات"""
        if user_id not in self.invite_links:
            return 0
        data = self.invite_links[user_id]
        return (data['total_subscribed'] // 5) * 10

# ==============================================================================
# 3. نظام النصوص متعددة اللغات
# ==============================================================================

TEXTS = {
    'ar': {
        'ADMIN_ONLY': '❌ هذا الأمر متاح للأدمن فقط.',
        'USERS_STATS': '📊 إحصائيات المستخدمين:\n👥 الكلي: {total}\n✅ النشطين: {active}\n🚫 المحظورين: {banned}\n⭐ برو: {pro}',
        'MANAGE_USERS': '👥 إدارة المستخدمين',
        'BROADCAST': '📢 إذاعة',
        'FORWARD': '🔄 توجيه',
        'ADD_FORCE_JOIN': '➕ إضافة قناة إجبارية',
        'REMOVE_FORCE_JOIN': '➖ حذف قناة إجبارية',
        'ADD_PRO': '⭐ إضافة مستخدم برو',
        'REMOVE_PRO': '🔻 إزالة مستخدم برو',
        'BAN_USER': '🚫 حظر مستخدم',
        'UNBAN_USER': '✅ فك حظر مستخدم',
        'ERRORS_PANEL': '🐛 لوحة الأخطاء',
        'ENABLE_NOTIFICATIONS': '🔔 تفعيل الإشعارات',
        'DISABLE_NOTIFICATIONS': '🔕 تعطيل الإشعارات',
        'START_BOT': '▶️ تشغيل البوت',
        'STOP_BOT': '⏹️ إيقاف البوت',
        'BACK_TO_PANEL': '🔙 العودة للوحة',
        'BROADCAST_ENTER': '📢 أرسل رسالة الإذاعة:',
        'FORWARD_ENTER': '🔄 أرسل الرسالة للتوجيه:',
        'ADD_CHANNEL_ENTER': '➕ أرسل معرف القناة (مثال: @channel):',
        'REMOVE_CHANNEL_ENTER': '➖ أرسل معرف القناة لحذفها:',
        'ADD_PRO_ENTER': '⭐ أرسل أي دي المستخدم لإضافته لبرو:',
        'REMOVE_PRO_ENTER': '🔻 أرسل أي دي المستخدم لإزالته من برو:',
        'BAN_USER_ENTER': '🚫 أرسل أي دي المستخدم لحظره:',
        'UNBAN_USER_ENTER': '✅ أرسل أي دي المستخدم لفك حظره:',
        'BROADCAST_SENT': '✅ تم إرسال الإذاعة إلى {success} من {total} مستخدم',
        'FORWARD_SENT': '✅ تم توجيه الرسالة إلى {success} من {total} مستخدم',
        'CHANNEL_ADDED': '✅ تمت إضافة القناة بنجاح',
        'CHANNEL_REMOVED': '✅ تم حذف القناة بنجاح',
        'PRO_ADDED': '✅ تمت إضافة المستخدم لبرو بنجاح',
        'PRO_REMOVED': '✅ تمت إزالة المستخدم من برو بنجاح',
        'USER_BANNED': '✅ تم حظر المستخدم بنجاح',
        'USER_UNBANNED': '✅ تم فك حظر المستخدم بنجاح',
        'NOTIFICATIONS_ENABLED': '✅ تم تفعيل الإشعارات',
        'NOTIFICATIONS_DISABLED': '✅ تم تعطيل الإشعارات',
        'BOT_STARTED': '✅ تم تشغيل البوت',
        'BOT_STOPPED': '✅ تم إيقاف البوت',
        'OPERATION_CANCELLED': '❌ تم إلغاء العملية',
        'TOTAL_ERRORS': '🐛 إجمالي الأخطاء: {count}',
        'VIEW_ERRORS': '📋 عرض الأخطاء',
        'CLEAR_ERRORS': '🧹 مسح الأخطاء',
        'NO_ERRORS': '✅ لا توجد أخطاء',
        'LATEST_ERRORS': '📋 آخر الأخطاء:\n\n{errors}',
        'ERRORS_CLEARED': '✅ تم مسح جميع الأخطاء',
        'NEW_CHAT_STARTED': '🔄 بدأت محادثة جديدة',
        'NOT_SUBSCRIBED': '📢 **عذراً!**\n\nيجب الاشتراك في قناة المطور أولاً لاستخدام البوت.\n\n{channels}\n\nبعد الاشتراك، اضغط على /start',
        'MESSAGE_LIMIT_REACHED': '📊 **انتهت رسائلك اليومية!**\n\nلقد استخدمت جميع الـ10 رسائل المجانية لليوم.\n\n💎 **الرسائل المتبقية:**\n• اليوم: {daily_remaining}\n• الرصيد: {credit_remaining}\n\n🎯 **لزيادة رسائلك:**\n• ادعو أصدقاء واحصل على 10 رصيد لكل 5 أصدقاء يشتركون في القناة\n• اشترك في البريميوم لإزالة الحدود\n\n🔗 رابط الدعوة: /invite',
        'INVITE_MESSAGE': '🎁 **نظام الدعوة**\n\n🔗 **رابط دعوتك:**\n`https://t.me/{bot_username}?start={invite_code}`\n\n📊 **إحصائيات دعوتك:**\n• المشتركين في القناة: {subscribed_count}\n• المتبقي للجائزة: {remaining}/5\n• الرصيد المكتسب: {credits_earned}\n\n💎 **مكافآت الدعوة:**\n• تحصل على 10 رصيد لكل 5 أصدقاء *يشتركون في القناة*\n• صديقك يحصل على 5 رصيد فوراً\n• بدون اشتراك في القناة: لا تحصل على نقاط!\n\n🎯 **10 رصيد = 10 رسائل إضافية**',
        'INVITE_USED': '🎉 **مبروك!**\n\nلقد حصلت على 5 رصيد!\n\n📊 **رصيدك الحالي:**\n• الرسائل اليومية: {daily}\n• الرصيد: {credits}\n\n💡 **نصيحة:** اشترك في القناة لتحصل على مكافآت عندما يدعوك أصدقاؤك!',
        'INVITE_ALREADY_USED': '⚠️ **لقد استخدمت رابط دعوة مسبقاً**\n\nلا يمكن استخدام أكثر من رابط دعوة.',
        'INVITE_SELF': '❌ **لا يمكنك استخدام رابط دعوتك**\n\nاستخدم الرابط لدعوة أصدقائك!',
        'INVITE_INVALID': '❌ **رابط دعوة غير صحيح**\n\nتأكد من صحة الرابط وحاول مرة أخرى.',
        'CREDITS_INFO': '📊 **رصيدك الحالي**\n\n💎 **الرسائل المتبقية:**\n• اليوم: {daily}\n• الرصيد: {credits}\n\n⭐ **حالة البريميوم:** {premium_status}\n\n🎯 **لزيادة رسائلك:**\n• ادعو أصدقاء: /invite\n• اشترك في البريميوم',
        'ADMIN_BUTTON': '🎛️ لوحة التحكم',
        'REWARD_ACHIEVED': '🎊 **تهانينا!**\n\nلقد وصل عدد المشتركين عبر رابطك إلى {count} أشخاص!\n\n💎 **المكافأة:** 10 رصيد\n📈 **رصيدك الجديد:** {new_credits}'
    }
}

def get_text(key: str, lang: str = 'ar') -> str:
    """الحصول على النص باللغة المطلوبة"""
    return TEXTS.get(lang, TEXTS['ar']).get(key, key)

async def get_user_lang(user_id: int) -> str:
    """الحصول على لغة المستخدم"""
    return await db.get_user_lang(user_id)

# ==============================================================================
# 4. نظام استخراج إجابات الذكاء الاصطناعي
# ==============================================================================

class AIResponseExtractor:
    """
    فئة متخصصة في استخراج ومعالجة الإجابات من واجهة الذكاء الاصطناعي
    """
    
    def __init__(self, api_url: str, api_key: str):
        self.api_url = api_url
        self.api_key = api_key
        self.sessions = {}
    
    def extract_buttons_from_text(self, text: str) -> tuple:
        """
        استخراج الأزرار من النص إذا وجدت بصيغة [النص](الرابط)
        """
        buttons = []
        button_regex = r"\[([^\]]+)\]\((https?://[^\)]+)\)"
        matches = re.findall(button_regex, text)
        
        if matches:
            # إزالة الأزرار من النص الأصلي
            clean_text = re.sub(button_regex, "", text).strip()
            
            # إنشاء قائمة الأزرار
            for btn_text, btn_url in matches:
                buttons.append(InlineKeyboardButton(btn_text, url=btn_url))
            
            return clean_text, buttons
        else:
            return text, []
    
    def escape_markdown(self, text: str) -> str:
        """
        تهريب أحرف Markdown لتجنب مشاكل التنسيق في تليجرام
        """
        escape_chars = r'_*[]()~`>#+-=|{}.!'
        for char in escape_chars:
            text = text.replace(char, f'\\{char}')
        return text
    
    def format_code_blocks(self, text: str) -> str:
        """
        تنسيق كتل الكود في النص لعرضها بشكل جميل في تليجرام
        """
        # البحث عن كتل الكود مع اللغة
        code_blocks_with_lang = re.findall(r"```(\w+)\n(.*?)```", text, re.DOTALL)
        # البحث عن كتل الكود بدون لغة
        code_blocks_simple = re.findall(r"```\n(.*?)```", text, re.DOTALL)
        
        placeholder_text = text
        
        # معالجة كتل الكود مع اللغة
        for i, (lang, code) in enumerate(code_blocks_with_lang):
            placeholder = f"CODEPLACEHOLDER{i}WITHLANG"
            placeholder_text = placeholder_text.replace(f"```{lang}\n{code}```", placeholder, 1)
        
        # معالجة كتل الكود البسيطة
        for i, code in enumerate(code_blocks_simple, start=len(code_blocks_with_lang)):
            placeholder = f"CODEPLACEHOLDER{i}SIMPLE"
            placeholder_text = placeholder_text.replace(f"```\n{code}```", placeholder, 1)
        
        # تهريب النص العادي
        escaped_text = self.escape_markdown(placeholder_text)
        final_text = escaped_text
        
        # استبدال كتل الكود مع اللغة
        for i, (lang, code) in enumerate(code_blocks_with_lang):
            placeholder = f"CODEPLACEHOLDER{i}WITHLANG"
            formatted_code = f"\n*‎━━━━━━「 💻 {lang.upper()} 」━━━━━━━━*\n```\n{code.strip()}\n```\n"
            final_text = final_text.replace(placeholder, formatted_code, 1)
        
        # استبدال كتل الكود البسيطة
        for i, code in enumerate(code_blocks_simple, start=len(code_blocks_with_lang)):
            placeholder = f"CODEPLACEHOLDER{i}SIMPLE"
            formatted_code = f"\n*‎━━━━━━━「 💻 CODE 」━━━━━━━━*\n```\n{code.strip()}\n```\n"
            final_text = final_text.replace(placeholder, formatted_code, 1)
        
        return final_text.strip()
    
    def extract_response_components(self, text: str) -> tuple:
        """
        استخراج جميع مكونات الرد من النص الخام
        """
        if not text:
            return "⚠️ لم يتم استلام رد واضح.", None
        
        # استخراج الأزرار أولاً
        clean_text, buttons = self.extract_buttons_from_text(text)
        
        # تنسيق كتل الكود
        formatted_text = self.format_code_blocks(clean_text)
        
        # إنشاء لوحة الأزرار إذا كانت هناك أزرار
        reply_markup = None
        if buttons:
            # تقسيم الأزرار إلى صفوف (زرين في كل صف)
            button_rows = []
            for i in range(0, len(buttons), 2):
                button_rows.append(buttons[i:i+2])
            reply_markup = InlineKeyboardMarkup(button_rows)
        
        return formatted_text, reply_markup
    
    async def get_ai_response(self, user_id: int, message: str, lang: str = "ar") -> tuple:
        """
        الحصول على رد من واجهة الذكاء الاصطناعي
        """
        # تحضير البيانات للإرسال
        params = {
            'message': message,
            'key': self.api_key,
            'format': 'json',
            'session_id': self.sessions.get(user_id, "auto")
        }
        
        try:
            # إرسال الطلب إلى API
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(self.api_url, params=params)
                response.raise_for_status()
                
                data = response.json()
                
                # استخراج النص الخام من الرد
                if isinstance(data, dict):
                    response_text = data.get('response', data.get('message', ''))
                    # تحديث معرف الجلسة إذا كان موجوداً في الرد
                    if session_id := data.get('session_id'):
                        self.sessions[user_id] = session_id
                elif isinstance(data, str):
                    response_text = data
                else:
                    response_text = str(data)
                
                if not response_text:
                    error_msg = "⚠️ لم أستطع معالجة طلبك. يرجى المحاولة مرة أخرى."
                    return error_msg, None, None
                
                # استخراج المكونات وتنسيقها
                formatted_text, reply_markup = self.extract_response_components(response_text)
                
                return formatted_text, reply_markup, self.sessions.get(user_id)
                
        except httpx.TimeoutException:
            logger.error("AI API Error: Request timed out")
            error_msg = "⏰ انتهت مهلة الاتصال بالخادم. يرجى المحاولة مرة أخرى."
            return error_msg, None, None
            
        except httpx.HTTPStatusError as e:
            logger.error(f"AI API HTTP Error: {e.response.status_code} - {e.response.text}")
            error_msg = "🔧 حدث خطأ في الخادم. يرجى المحاولة لاحقاً."
            return error_msg, None, None
            
        except httpx.RequestError as e:
            logger.error(f"AI API Connection Error: {e}")
            error_msg = "🌐 تعذر الاتصال بالخادم. يرجى التحقق من اتصالك بالإنترنت."
            return error_msg, None, None
            
        except Exception as e:
            logger.error(f"AI API Unknown Error: {e}")
            error_msg = "❌ حدث خطأ غير متوقع. يرجى المحاولة مرة أخرى."
            return error_msg, None, None
    
    def clear_user_session(self, user_id: int):
        """مسح جلسة مستخدم معين"""
        self.sessions.pop(user_id, None)
    
    def get_user_session_id(self, user_id: int) -> str:
        """الحصول على معرف جلسة المستخدم"""
        return self.sessions.get(user_id)
    
    def set_user_session_id(self, user_id: int, session_id: str):
        """تعيين معرف جلسة للمستخدم"""
        self.sessions[user_id] = session_id

# ==============================================================================
# 5. إنشاء الكائنات الأساسية
# ==============================================================================

# إنشاء كائن قاعدة البيانات
db = Database()

# إنشاء كائن الذكاء الاصطناعي
ai_extractor = AIResponseExtractor(API_URL, API_KEY)

# ==============================================================================
# 6. دوال مساعدة للبوت
# ==============================================================================

def is_admin(user_id: int):
    """التحقق إذا كان المستخدم أدمن"""
    return user_id in ADMIN_IDS

async def handle_ai_message(user_id: int, message: str, lang: str = "ar") -> tuple:
    """
    دالة مبسطة لمعالجة رسائل الذكاء الاصطناعي في البوت
    """
    response_text, reply_markup, session_id = await ai_extractor.get_ai_response(
        user_id, message, lang
    )
    
    # تسجيل معلومات الجلسة للأدمن
    if session_id:
        logger.info(f"Session for user {user_id}: {session_id}")
    
    return response_text, reply_markup

async def clear_user_ai_session(user_id: int):
    """مسح جلسة الذكاء الاصطناعي لمستخدم معين"""
    ai_extractor.clear_user_session(user_id)
    logger.info(f"Cleared AI session for user {user_id}")

async def check_channel_subscription(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """التحقق من اشتراك المستخدم في القنوات الإجبارية"""
    for channel in db.channels:
        try:
            member = await context.bot.get_chat_member(channel['id'], user_id)
            if member.status in ['left', 'kicked']:
                return False
        except Exception as e:
            logger.error(f"Error checking channel subscription for {channel['id']}: {e}")
            continue
    return True

async def show_channel_subscription_required(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """عرض رسالة الاشتراك الإجباري"""
    channels_text = ""
    for channel in db.channels:
        channels_text += f"• {channel['name']}: {channel['id']}\n"
    
    message = get_text("NOT_SUBSCRIBED", "ar").format(channels=channels_text)
    
    # إنشاء أزرار للقنوات
    buttons = []
    for channel in db.channels:
        buttons.append([InlineKeyboardButton(f"انضم إلى {channel['name']}", url=f"https://t.me/{channel['id'][1:]}")])
    
    buttons.append([InlineKeyboardButton("✅ تحقق من الاشتراك", callback_data="check_subscription")])
    
    await update.message.reply_text(
        message,
        reply_markup=InlineKeyboardMarkup(buttons),
        parse_mode=ParseMode.MARKDOWN
    )

async def send_reward_notification(context: ContextTypes.DEFAULT_TYPE, user_id: int, count: int, new_credits: int):
    """إرسال إشعار بتحقيق المكافأة"""
    try:
        reward_message = get_text("REWARD_ACHIEVED", "ar").format(
            count=count,
            new_credits=new_credits
        )
        await context.bot.send_message(
            chat_id=user_id,
            text=reward_message,
            parse_mode=ParseMode.MARKDOWN
        )
    except Exception as e:
        logger.error(f"Failed to send reward notification to {user_id}: {e}")

# ==============================================================================
# 7. معالجات الأوامر الأساسية
# ==============================================================================

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج أمر /start"""
    user_id = update.effective_user.id
    user_name = update.effective_user.first_name
    
    # التحقق من رابط الدعوة
    if context.args and len(context.args) > 0:
        invite_code = context.args[0]
        if invite_code and len(invite_code) == 6:
            success = await db.use_invite_code(invite_code, user_id, context)
            if success:
                lang = await get_user_lang(user_id)
                remaining = await db.get_remaining_messages(user_id)
                
                await update.message.reply_text(
                    get_text("INVITE_USED", lang).format(
                        daily=remaining['daily'],
                        credits=remaining['credits']
                    ),
                    parse_mode=ParseMode.MARKDOWN
                )
                
                # إرسال إشعار للمستخدم صاحب الرابط إذا حقق مكافأة
                for owner_id, data in db.invite_links.items():
                    if data['code'] == invite_code:
                        # التحقق إذا وصل عدد المشتركين إلى مضاعفات 5
                        if data['total_subscribed'] % 5 == 0 and data['total_subscribed'] > 0:
                            owner_credits = await db.get_user_credits(owner_id)
                            await send_reward_notification(context, owner_id, data['total_subscribed'], owner_credits['credits'])
                        break
            else:
                # التحقق إذا كان المستخدم حاول استخدام كوده الخاص
                user_invite_code = await db.get_invite_code(user_id)
                if invite_code == user_invite_code:
                    await update.message.reply_text(get_text("INVITE_SELF", "ar"))
                elif user_id in db.used_invite_codes:
                    await update.message.reply_text(get_text("INVITE_ALREADY_USED", "ar"))
                else:
                    await update.message.reply_text(get_text("INVITE_INVALID", "ar"))
    
    # التحقق من الاشتراك في القنوات
    if not await check_channel_subscription(user_id, context):
        await show_channel_subscription_required(update, context)
        return
    
    # تسجيل المستخدم إذا لم يكن مسجلاً
    if user_id not in db.users:
        db.users[user_id] = {'lang': 'ar', 'active': True, 'first_seen': datetime.now().isoformat()}
        logger.info(f"New user registered: {user_id} - {user_name}")
    
    welcome_message = f"""
    🚀 أهلاً وسهلاً *{user_name}*! 

أنا بوت الذكاء الاصطناعي *WormGPT* 🤖

✨ *ما يمكنني مساعدتك فيه:*
• الإجابة على الأسئلة العامة
• المساعدة في البرمجة والتطوير
• الكتابة والإبداع
• حل المشكلات
• شرح المفاهيم

📝 *طريقة الاستخدام:*
فقط اكتب رسالتك وسأرد عليك فوراً!

⚡ *أوامر سريعة:*
/start - إعادة تشغيل البوت
/help - المساعدة
/new - بدء محادثة جديدة
/credits - رصيدك
/invite - دعوة الأصدقاء

💎 *نظام الرسائل:*
• 10 رسائل مجانية يومياً
• 10 رصيد لكل 5 أصدقاء *يشتركون في القناة* عبر رابطك
• 5 رصيد للصديق المدعو
• اشتراك بريميوم لإزالة الحدود

💭 *ملاحظة:* المحادثة مستمرة، يمكنني تذكر سياق الحديث!
    """
    
    # إنشاء لوحة المفاتيح
    keyboard_buttons = [
        [KeyboardButton("🆘 المساعدة"), KeyboardButton("🔄 محادثة جديدة")],
        [KeyboardButton("💎 رصيدي"), KeyboardButton("🔗 دعوة الأصدقاء")]
    ]
    
    # إضافة زر الأدمن فقط للأدمن
    if is_admin(user_id):
        keyboard_buttons.append([KeyboardButton(get_text("ADMIN_BUTTON", "ar"))])
    
    keyboard_buttons.append([KeyboardButton("ℹ️ معلومات"), KeyboardButton("⭐ المميزات")])
    
    reply_markup = ReplyKeyboardMarkup(keyboard_buttons, resize_keyboard=True)
    
    await update.message.reply_text(
        welcome_message,
        reply_markup=reply_markup,
        parse_mode=ParseMode.MARKDOWN
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج أمر /help"""
    help_text = """
    📖 *دليل استخدام البوت*

🎯 *كيفية الاستخدام:*
• اكتب أي سؤال أو رسالة وسأرد عليك
• المحادثة مستمرة، يمكنني تذكر السياق
• استخدم /new لبدء محادثة جديدة

🔧 *الأوامر المتاحة:*
/start - بدء استخدام البوت
/help - عرض هذه المساعدة  
/new - بدء محادثة جديدة
/credits - عرض رصيدك
/invite - دعوة الأصدقاء

💎 *نظام الرسائل:*
• 10 رسائل مجانية يومياً
• 10 رصيد لكل 5 أصدقاء *يشتركون في القناة* عبر رابطك
• 5 رصيد للصديق المدعو
• البريميوم يزيل جميع الحدود

💡 *نصائح:*
• يمكنك طرح أسئلة تقنية، برمجية، أو عامة
• أستطيع كتابة كود برمجي لك
• يمكنني شرح المفاهيم المعقدة
• أساعد في حل المشكلات

🚀 *ابدأ الآن بكتابة رسالتك!*
    """
    
    await update.message.reply_text(help_text, parse_mode=ParseMode.MARKDOWN)

async def credits_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """عرض رصيد المستخدم"""
    user_id = update.effective_user.id
    remaining = await db.get_remaining_messages(user_id)
    
    premium_status = "مفعل ✅" if remaining['is_pro'] else "غير مفعل ❌"
    
    credits_text = get_text("CREDITS_INFO", "ar").format(
        daily=remaining['daily'],
        credits=remaining['credits'],
        premium_status=premium_status
    )
    
    await update.message.reply_text(credits_text, parse_mode=ParseMode.MARKDOWN)

async def invite_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """إنشاء رابط دعوة"""
    user_id = update.effective_user.id
    
    # الحصول على كود الدعوة
    invite_code = await db.get_invite_code(user_id)
    invite_stats = await db.get_invite_stats(user_id)
    credits_earned = await db.get_credits_earned(user_id)
    
    # الحصول على معرف البوت
    bot_username = (await context.bot.get_me()).username
    
    remaining_for_reward = 5 - (invite_stats['total_subscribed'] % 5)
    if remaining_for_reward == 5:
        remaining_for_reward = 0
    
    invite_text = get_text("INVITE_MESSAGE", "ar").format(
        bot_username=bot_username,
        invite_code=invite_code,
        subscribed_count=invite_stats['total_subscribed'],
        remaining=remaining_for_reward,
        credits_earned=credits_earned
    )
    
    await update.message.reply_text(invite_text, parse_mode=ParseMode.MARKDOWN)

async def new_chat_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج أمر /new - بدء محادثة جديدة"""
    user_id = update.effective_user.id
    
    # مسح جلسة الذكاء الاصطناعي
    await clear_user_ai_session(user_id)
    
    lang = await get_user_lang(user_id)
    new_chat_msg = get_text("NEW_CHAT_STARTED", lang)
    
    await update.message.reply_text(
        f"🔄 {new_chat_msg}\n\n💭 *اكتب رسالتك الآن...*",
        parse_mode=ParseMode.MARKDOWN
    )
async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج أمر /stats - إحصائيات البوت"""
    user_id = update.effective_user.id
    
    if not is_admin(user_id):
        await update.message.reply_text(get_text("ADMIN_ONLY", await get_user_lang(user_id)))
        return
    
    total_users = await db.get_total_users_count()
    active_users = await db.get_active_users_count()
    banned_users = await db.get_banned_users_count()
    pro_users = await db.get_pro_users_count()
    
    stats_text = f"""
    📊 *إحصائيات البوت*

👥 *المستخدمين:*
• الكلي: {total_users}
• النشطين: {active_users} 
• المحظورين: {banned_users}
• المميزين: {pro_users}

⚙️ *الحالة:*
• البوت: {'🟢 نشط' if await db.is_bot_active() else '🔴 متوقف'}
• الإشعارات: {'🔔 مفعلة' if await db.are_notifications_enabled() else '🔕 معطلة'}

💾 *النظام:*
• الأخطاء: {await db.get_errors_count()}
• الجلسات: {len(ai_extractor.sessions)}
    """
    
    await update.message.reply_text(stats_text, parse_mode=ParseMode.MARKDOWN)

async def info_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معلومات عن البوت"""
    info_text = """
    ℹ️ *معلومات البوت*

🤖 *الاسم:* WormGPT AI Bot
🧠 *التقنية:* الذكاء الاصطناعي المتقدم
⚡ *الإصدار:* 1.0
🔧 *المطور:* فريق WormGPT

📈 *المميزات:*
• محادثات ذكية مستمرة
• دعم الأكواد البرمجية
• استخراج الروابط والأزرار
• تنسيق متقدم للنص
• لوحة تحكم متكاملة
• نظام رصيد ودعوة

🌐 *الدعم:*
للأسئلة والدعم التقني، راسل المطور.
    """
    
    await update.message.reply_text(info_text, parse_mode=ParseMode.MARKDOWN)

async def features_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """مميزات البوت"""
    features_text = """
    ⭐ *مميزات البوت*

🔹 *ذكاء اصطناعي متقدم*
- فهم السياق والمحادثات المستمرة
- إجابات دقيقة ومفصلة
- دعم متعدد المجالات

🔹 *دعم برمجي كامل*
- كتابة وتصحيح الأكواد
- شرح المفاهيم البرمجية
- حل المشكلات التقنية

🔹 *تنسيق متقدم*
- عرض الأكواد بشكل منظم
- أزرار تفاعلية
- تنسيق Markdown

🔹 *نظام رصيد متكامل*
- 10 رسائل مجانية يومياً
- 10 رصيد لكل صديق تدعوه ويشترك في القناة
- 5 رصيد للصديق المدعو
- اشتراك بريميوم

🔹 *إدارة متكاملة*
- لوحة تحكم للأدمن
- إحصائيات مفصلة
- إدارة المستخدمين

🚀 *جرب البوت الآن!*
    """
    
    await update.message.reply_text(features_text, parse_mode=ParseMode.MARKDOWN)

# ==============================================================================
# 8. معالجة الرسائل النصية
# ==============================================================================

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالجة الرسائل النصية"""
    user_id = update.effective_user.id
    user_name = update.effective_user.first_name
    user_message = update.message.text
    
    # التحقق من حالة البوت
    if not await db.is_bot_active():
        await update.message.reply_text("⏸️ البوت متوقف حالياً. يرجى المحاولة لاحقاً.")
        return
    
    # التحقق من الحظر
    if user_id in db.banned_users:
        await update.message.reply_text("🚫 تم حظرك من استخدام البوت.")
        return
    
    # التحقق من الاشتراك في القنوات
    if not await check_channel_subscription(user_id, context):
        await show_channel_subscription_required(update, context)
        return
    
    # التحقق من الرسائل المتبقية
    if not await db.can_send_message(user_id):
        remaining = await db.get_remaining_messages(user_id)
        message_limit_text = get_text("MESSAGE_LIMIT_REACHED", "ar").format(
            daily_remaining=remaining['daily'],
            credit_remaining=remaining['credits']
        )
        await update.message.reply_text(message_limit_text, parse_mode=ParseMode.MARKDOWN)
        return
    
    # معالجة الأزرار الخاصة
    if user_message == "🆘 المساعدة":
        await help_command(update, context)
        return
    elif user_message == "🔄 محادثة جديدة":
        await new_chat_command(update, context)
        return
    elif user_message == "💎 رصيدي":
        await credits_command(update, context)
        return
    elif user_message == "🔗 دعوة الأصدقاء":
        await invite_command(update, context)
        return
    elif user_message == get_text("ADMIN_BUTTON", "ar"):
        await admin_panel(update, context)
        return
    elif user_message == "ℹ️ معلومات":
        await info_command(update, context)
        return
    elif user_message == "⭐ المميزات":
        await features_command(update, context)
        return
    
    logger.info(f"رسالة من {user_id} ({user_name}): {user_message}")
    
    # استخدام رصيد الرسالة
    await db.use_message_credit(user_id)
    
    # إظهار حالة الكتابة
    await update.message.chat.send_action(action="typing")
    
    try:
        # الحصول على الرد من الذكاء الاصطناعي
        response_text, reply_markup = await handle_ai_message(user_id, user_message, "ar")
        
        # إرسال الرد مع تقسيم الرسائل الطويلة
        if len(response_text) > 4096:
            for i in range(0, len(response_text), 4096):
                chunk = response_text[i:i+4096]
                await update.message.reply_text(
                    chunk,
                    parse_mode=ParseMode.MARKDOWN,
                    reply_markup=reply_markup if i + 4096 >= len(response_text) else None
                )
        else:
            await update.message.reply_text(
                response_text,
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=reply_markup
            )
            
    except Exception as e:
        logger.error(f"خطأ في معالجة الرسالة: {e}")
        await db.log_error(str(e), user_id)
        await update.message.reply_text("❌ عذراً، حدث خطأ أثناء معالجة طلبك.")

# ==============================================================================
# 9. معالج التحقق من الاشتراك
# ==============================================================================

async def check_subscription_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج التحقق من الاشتراك"""
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    
    if await check_channel_subscription(user_id, context):
        await query.edit_message_text("✅ تم التحقق من اشتراكك! اضغط /start لبدء استخدام البوت.")
    else:
        await query.edit_message_text("❌ لم يتم العثور على اشتراكك. يرجى الاشتراك في جميع القنوات المطلوبة.")

# ==============================================================================
# 10. لوحة التحكم للأدمن
# ==============================================================================

async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """عرض لوحة التحكم للأدمن"""
    user_id = update.effective_user.id
    
    if not is_admin(user_id):
        await update.message.reply_text(get_text("ADMIN_ONLY", await get_user_lang(user_id)))
        return
    
    lang = await get_user_lang(user_id)
    
    # إحصائيات المستخدمين
    total_users = await db.get_total_users_count()
    active_users = await db.get_active_users_count()
    banned_users = await db.get_banned_users_count()
    pro_users = await db.get_pro_users_count()
    
    stats_text = get_text("USERS_STATS", lang).format(
        total=total_users,
        active=active_users,
        banned=banned_users,
        pro=pro_users
    )
    
    keyboard = [
        [InlineKeyboardButton(get_text("MANAGE_USERS", lang), callback_data="admin_manage_users")],
        [InlineKeyboardButton(get_text("BROADCAST", lang), callback_data="admin_broadcast")],
        [InlineKeyboardButton(get_text("FORWARD", lang), callback_data="admin_forward")],
        [InlineKeyboardButton(get_text("ADD_FORCE_JOIN", lang), callback_data="admin_add_channel")],
        [InlineKeyboardButton(get_text("REMOVE_FORCE_JOIN", lang), callback_data="admin_remove_channel")],
        [InlineKeyboardButton(get_text("ADD_PRO", lang), callback_data="admin_add_pro")],
        [InlineKeyboardButton(get_text("REMOVE_PRO", lang), callback_data="admin_remove_pro")],
        [InlineKeyboardButton(get_text("BAN_USER", lang), callback_data="admin_ban_user")],
        [InlineKeyboardButton(get_text("UNBAN_USER", lang), callback_data="admin_unban_user")],
        [InlineKeyboardButton(get_text("ERRORS_PANEL", lang), callback_data="admin_errors_panel")],
        [
            InlineKeyboardButton(
                get_text("ENABLE_NOTIFICATIONS", lang) if not await db.are_notifications_enabled() else get_text("DISABLE_NOTIFICATIONS", lang), 
                callback_data="admin_toggle_notifications"
            )
        ],
        [
            InlineKeyboardButton(
                get_text("START_BOT", lang) if not await db.is_bot_active() else get_text("STOP_BOT", lang), 
                callback_data="admin_toggle_bot"
            )
        ],
    ]
    
    await update.message.reply_text(
        f"🎛️ *لوحة التحكم*\n\n{stats_text}",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN
    )

async def admin_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالجة نداءات لوحة التحكم"""
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    if not is_admin(user_id):
        await query.edit_message_text(get_text("ADMIN_ONLY", await get_user_lang(user_id)))
        return
    
    lang = await get_user_lang(user_id)
    data = query.data
    
    if data == "admin_manage_users":
        # تحديث الإحصائيات
        total_users = await db.get_total_users_count()
        active_users = await db.get_active_users_count()
        banned_users = await db.get_banned_users_count()
        pro_users = await db.get_pro_users_count()
        
        stats_text = get_text("USERS_STATS", lang).format(
            total=total_users,
            active=active_users,
            banned=banned_users,
            pro=pro_users
        )
        
        keyboard = [[InlineKeyboardButton(get_text("BACK_TO_PANEL", lang), callback_data="admin_back")]]
        await query.edit_message_text(stats_text, reply_markup=InlineKeyboardMarkup(keyboard))
        
    elif data == "admin_broadcast":
        await query.edit_message_text(get_text("BROADCAST_ENTER", lang))
        return BROADCAST_MESSAGE
        
    elif data == "admin_forward":
        await query.edit_message_text(get_text("FORWARD_ENTER", lang))
        return FORWARD_MESSAGE
        
    elif data == "admin_add_channel":
        await query.edit_message_text(get_text("ADD_CHANNEL_ENTER", lang))
        return ADD_CHANNEL
        
    elif data == "admin_remove_channel":
        await query.edit_message_text(get_text("REMOVE_CHANNEL_ENTER", lang))
        return REMOVE_CHANNEL
        
    elif data == "admin_add_pro":
        await query.edit_message_text(get_text("ADD_PRO_ENTER", lang))
        return ADD_PRO_USER
        
    elif data == "admin_remove_pro":
        await query.edit_message_text(get_text("REMOVE_PRO_ENTER", lang))
        return REMOVE_PRO_USER
        
    elif data == "admin_ban_user":
        await query.edit_message_text(get_text("BAN_USER_ENTER", lang))
        return BAN_USER
        
    elif data == "admin_unban_user":
        await query.edit_message_text(get_text("UNBAN_USER_ENTER", lang))
        return UNBAN_USER
        
    elif data == "admin_errors_panel":
        await show_errors_panel(query, context)
        
    elif data == "admin_toggle_notifications":
        current = await db.are_notifications_enabled()
        await db.set_notifications_enabled(not current)
        status_text = get_text("NOTIFICATIONS_DISABLED", lang) if current else get_text("NOTIFICATIONS_ENABLED", lang)
        await query.edit_message_text(status_text)
        await asyncio.sleep(2)
        await admin_panel_from_query(query, context)
        
    elif data == "admin_toggle_bot":
        current = await db.is_bot_active()
        await db.set_bot_active(not current)
        status_text = get_text("BOT_STOPPED", lang) if current else get_text("BOT_STARTED", lang)
        await query.edit_message_text(status_text)
        await asyncio.sleep(2)
        await admin_panel_from_query(query, context)
        
    elif data == "admin_back":
        await admin_panel_from_query(query, context)
        
    elif data == "admin_view_errors":
        await show_latest_errors(query, context)
        
    elif data == "admin_clear_errors":
        await clear_errors(query, context)

async def show_errors_panel(query, context):
    """عرض لوحة الأخطاء"""
    user_id = query.from_user.id
    lang = await get_user_lang(user_id)
    
    errors_count = await db.get_errors_count()
    
    keyboard = [
        [InlineKeyboardButton(get_text("VIEW_ERRORS", lang), callback_data="admin_view_errors")],
        [InlineKeyboardButton(get_text("CLEAR_ERRORS", lang), callback_data="admin_clear_errors")],
        [InlineKeyboardButton(get_text("BACK_TO_PANEL", lang), callback_data="admin_back")]
    ]
    
    await query.edit_message_text(
        f"🐛 *لوحة الأخطاء*\n\n{get_text('TOTAL_ERRORS', lang).format(count=errors_count)}",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN
    )

async def show_latest_errors(query, context):
    """عرض آخر الأخطاء"""
    user_id = query.from_user.id
    lang = await get_user_lang(user_id)
    
    errors = await db.get_latest_errors(10)
    
    if not errors:
        await query.edit_message_text(get_text("NO_ERRORS", lang))
        await asyncio.sleep(2)
        await show_errors_panel(query, context)
        return
    
    errors_text = ""
    for error in errors:
        timestamp = datetime.fromisoformat(error['timestamp']).strftime("%Y-%m-%d %H:%M:%S")
        errors_text += f"⏰ {timestamp}\n"
        errors_text += f"❌ {error['error_message'][:100]}...\n"
        if error['user_id']:
            errors_text += f"👤 User: {error['user_id']}\n"
        errors_text += "─" * 30 + "\n"
    
    keyboard = [[InlineKeyboardButton(get_text("BACK_TO_PANEL", lang), callback_data="admin_errors_panel")]]
    
    await query.edit_message_text(
        get_text("LATEST_ERRORS", lang).format(errors=errors_text),
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def clear_errors(query, context):
    """مسح الأخطاء"""
    user_id = query.from_user.id
    lang = await get_user_lang(user_id)
    
    await db.clear_all_errors()
    await query.edit_message_text(get_text("ERRORS_CLEARED", lang))
    await asyncio.sleep(2)
    await show_errors_panel(query, context)

async def admin_panel_from_query(query, context):
    """عرض لوحة التحكم من نداء استعلام"""
    user_id = query.from_user.id
    lang = await get_user_lang(user_id)
    
    total_users = await db.get_total_users_count()
    active_users = await db.get_active_users_count()
    banned_users = await db.get_banned_users_count()
    pro_users = await db.get_pro_users_count()
    
    stats_text = get_text("USERS_STATS", lang).format(
        total=total_users,
        active=active_users,
        banned=banned_users,
        pro=pro_users
    )
    
    keyboard = [
        [InlineKeyboardButton(get_text("MANAGE_USERS", lang), callback_data="admin_manage_users")],
        [InlineKeyboardButton(get_text("BROADCAST", lang), callback_data="admin_broadcast")],
        [InlineKeyboardButton(get_text("FORWARD", lang), callback_data="admin_forward")],
        [InlineKeyboardButton(get_text("ADD_FORCE_JOIN", lang), callback_data="admin_add_channel")],
        [InlineKeyboardButton(get_text("REMOVE_FORCE_JOIN", lang), callback_data="admin_remove_channel")],
        [InlineKeyboardButton(get_text("ADD_PRO", lang), callback_data="admin_add_pro")],
        [InlineKeyboardButton(get_text("REMOVE_PRO", lang), callback_data="admin_remove_pro")],
        [InlineKeyboardButton(get_text("BAN_USER", lang), callback_data="admin_ban_user")],
        [InlineKeyboardButton(get_text("UNBAN_USER", lang), callback_data="admin_unban_user")],
        [InlineKeyboardButton(get_text("ERRORS_PANEL", lang), callback_data="admin_errors_panel")],
        [
            InlineKeyboardButton(
                get_text("ENABLE_NOTIFICATIONS", lang) if not await db.are_notifications_enabled() else get_text("DISABLE_NOTIFICATIONS", lang), 
                callback_data="admin_toggle_notifications"
            )
        ],
        [
            InlineKeyboardButton(
                get_text("START_BOT", lang) if not await db.is_bot_active() else get_text("STOP_BOT", lang), 
                callback_data="admin_toggle_bot"
            )
        ],
    ]
    
    await query.edit_message_text(
        f"🎛️ *لوحة التحكم*\n\n{stats_text}",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN
    )

# ==============================================================================
# 11. معالجات لوحة التحكم
# ==============================================================================

async def handle_broadcast_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالجة رسالة الإذاعة"""
    if not is_admin(update.effective_user.id):
        return ConversationHandler.END
        
    message = update.message
    users = await db.get_all_users()
    success = 0
    total = len(users)
    
    for user in users:
        try:
            await message.copy(user)
            success += 1
            await asyncio.sleep(0.1)  # تجنب حظر البوت
        except Exception as e:
            logger.error(f"Failed to send broadcast to {user}: {e}")
    
    lang = await get_user_lang(update.effective_user.id)
    await message.reply_text(get_text("BROADCAST_SENT", lang).format(success=success, total=total))
    return ConversationHandler.END

async def handle_forward_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالجة رسالة التوجيه"""
    if not is_admin(update.effective_user.id):
        return ConversationHandler.END
        
    message = update.message
    users = await db.get_all_users()
    success = 0
    total = len(users)
    
    for user in users:
        try:
            await message.forward(user)
            success += 1
            await asyncio.sleep(0.1)
        except Exception as e:
            logger.error(f"Failed to forward message to {user}: {e}")
    
    lang = await get_user_lang(update.effective_user.id)
    await message.reply_text(get_text("FORWARD_SENT", lang).format(success=success, total=total))
    return ConversationHandler.END

async def handle_add_channel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """إضافة قناة إجبارية"""
    if not is_admin(update.effective_user.id):
        return ConversationHandler.END
        
    channel = update.message.text.strip()
    if not channel.startswith('@'):
        channel = '@' + channel
        
    await db.add_force_join_channel(channel, channel)
    
    lang = await get_user_lang(update.effective_user.id)
    await update.message.reply_text(get_text("CHANNEL_ADDED", lang))
    return ConversationHandler.END

async def handle_remove_channel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """حذف قناة إجبارية"""
    if not is_admin(update.effective_user.id):
        return ConversationHandler.END
        
    channel = update.message.text.strip()
    if not channel.startswith('@'):
        channel = '@' + channel
        
    await db.remove_force_join_channel(channel)
    
    lang = await get_user_lang(update.effective_user.id)
    await update.message.reply_text(get_text("CHANNEL_REMOVED", lang))
    return ConversationHandler.END

async def handle_add_pro_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """إضافة مستخدم برو"""
    if not is_admin(update.effective_user.id):
        return ConversationHandler.END
        
    try:
        user_id = int(update.message.text.strip())
        await db.add_pro_user(user_id)
        
        lang = await get_user_lang(update.effective_user.id)
        await update.message.reply_text(get_text("PRO_ADDED", lang))
    except ValueError:
        await update.message.reply_text("❌ خطأ: أي دي المستخدم يجب أن يكون رقماً")
    
    return ConversationHandler.END

async def handle_remove_pro_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """إزالة مستخدم برو"""
    if not is_admin(update.effective_user.id):
        return ConversationHandler.END
        
    try:
        user_id = int(update.message.text.strip())
        await db.remove_pro_user(user_id)
        
        lang = await get_user_lang(update.effective_user.id)
        await update.message.reply_text(get_text("PRO_REMOVED", lang))
    except ValueError:
        await update.message.reply_text("❌ خطأ: أي دي المستخدم يجب أن يكون رقماً")
    
    return ConversationHandler.END

async def handle_ban_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """حظر مستخدم"""
    if not is_admin(update.effective_user.id):
        return ConversationHandler.END
        
    try:
        user_id = int(update.message.text.strip())
        await db.ban_user(user_id)
        
        lang = await get_user_lang(update.effective_user.id)
        await update.message.reply_text(get_text("USER_BANNED", lang))
    except ValueError:
        await update.message.reply_text("❌ خطأ: أي دي المستخدم يجب أن يكون رقماً")
    
    return ConversationHandler.END

async def handle_unban_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """فك حظر مستخدم"""
    if not is_admin(update.effective_user.id):
        return ConversationHandler.END
        
    try:
        user_id = int(update.message.text.strip())
        await db.unban_user(user_id)
        
        lang = await get_user_lang(update.effective_user.id)
        await update.message.reply_text(get_text("USER_UNBANNED", lang))
    except ValueError:
        await update.message.reply_text("❌ خطأ: أي دي المستخدم يجب أن يكون رقماً")
    
    return ConversationHandler.END

async def cancel_operation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """إلغاء العملية"""
    lang = await get_user_lang(update.effective_user.id)
    await update.message.reply_text(get_text("OPERATION_CANCELLED", lang))
    return ConversationHandler.END

# ==============================================================================
# 12. معالج الأخطاء
# ==============================================================================

async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج الأخطاء العام"""
    error = context.error
    user_id = update.effective_user.id if update and update.effective_user else None
    
    logger.error(f"حدث خطأ: {error}")
    await db.log_error(str(error), user_id)
    
    if update and update.message:
        await update.message.reply_text("⚠️ عذراً، حدث خطأ غير متوقع. يرجى المحاولة مرة أخرى.")

# ==============================================================================
# 13. الدالة الرئيسية
# ==============================================================================

def main():
    """الدالة الرئيسية لتشغيل البوت"""
    # إنشاء تطبيق البوت
    application = Application.builder().token(BOT_TOKEN).build()
    
    # إضافة المعالجات الأساسية
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("new", new_chat_command))
    application.add_handler(CommandHandler("credits", credits_command))
    application.add_handler(CommandHandler("invite", invite_command))
    application.add_handler(CommandHandler("stats", stats_command))
    application.add_handler(CommandHandler("admin", admin_panel))
    
    # إضافة معالج التحقق من الاشتراك
    application.add_handler(CallbackQueryHandler(check_subscription_callback, pattern="^check_subscription$"))
    
    # إضافة معالج المحادثة للوحة التحكم
    admin_conversation = ConversationHandler(
        entry_points=[CallbackQueryHandler(admin_callback_handler, pattern="^admin_")],
        states={
            BROADCAST_MESSAGE: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_broadcast_message)],
            FORWARD_MESSAGE: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_forward_message)],
            ADD_CHANNEL: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_add_channel)],
            REMOVE_CHANNEL: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_remove_channel)],
            ADD_PRO_USER: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_add_pro_user)],
            REMOVE_PRO_USER: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_remove_pro_user)],
            BAN_USER: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_ban_user)],
            UNBAN_USER: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_unban_user)],
        },
        fallbacks=[CommandHandler("cancel", cancel_operation)],
        name="admin_conversation",
        persistent=False
    )
    
    application.add_handler(admin_conversation)
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    # إضافة معالج الأخطاء
    application.add_error_handler(error_handler)
    
    # بدء البوت
    print("🤖 بوت WormGPT AI يعمل...")
    print("📊 للإحصائيات: /stats")
    print("🎛️ للوحة التحكم: /admin")
    print("🔗 قناة المطور الإجبارية:", DEVELOPER_CHANNEL)
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()