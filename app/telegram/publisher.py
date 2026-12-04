from aiogram import Bot
from aiogram.types import BufferedInputFile
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from app.config import settings

async def _bot() -> Bot:
    if not settings.telegram_bot_token or not settings.telegram_channel_id:
        raise RuntimeError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHANNEL_ID must be configured")
    return Bot(settings.telegram_bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))

async def publish_text(text: str) -> str:
    bot = await _bot()
    try:
        message = await bot.send_message(settings.telegram_channel_id, text, disable_web_page_preview=True)
        return str(message.message_id)
    finally:
        await bot.session.close()

async def publish_photo(image: bytes, caption: str, filename: str = "proxybot.jpg") -> str:
    bot = await _bot()
    try:
        photo = BufferedInputFile(image, filename=filename)
        message = await bot.send_photo(settings.telegram_channel_id, photo=photo, caption=caption)
        return str(message.message_id)
    finally:
        await bot.session.close()
