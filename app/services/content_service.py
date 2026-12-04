"""Generate concise Persian editorial copy; the model is instructed not to invent attributions."""
from __future__ import annotations
import json
import random
from openai import AsyncOpenAI
from app.config import settings

CATEGORIES = ["جهانگردی و مکان‌های جهان", "ادبیات و شعر کلاسیک", "سینما و روایت", "دانستنی فرهنگی"]

async def create_editorial_item() -> dict:
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is required; refusing to publish placeholder copy")
    category = random.choice(CATEGORIES)
    client = AsyncOpenAI(api_key=settings.openai_api_key)
    response = await client.chat.completions.create(
        model=settings.openai_model,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": (
                "تو دبیر محتوای یک کانال فارسی هستی. خروجی فقط JSON معتبر با کلیدهای title, body, destination, image_query, source_note باشد. "
                "فارسی روان و دقیق بنویس. متن بدنه حداکثر 380 نویسه باشد. هیچ نقل‌قول، شعر یا دیالوگ دارای حق نشر را بازتولید نکن. "
                "اگر از شاعر کلاسیک نام می‌بری، شعر را نقل نکن و فقط برداشت خودت را بنویس؛ انتساب ساختگی ممنوع. "
                "برای مکان‌ها از مقصد شناخته‌شده و واقعی استفاده کن. از ادعاهای خبری یا مناسبت روز که راستی‌آزمایی نشده‌اند خودداری کن. "
                "image_query باید عبارت کوتاه انگلیسی برای جست‌وجوی عکس واقعی باشد. source_note در صورت نیاز منبع/نوع اطلاعات را کوتاه مشخص کند؛ اگر منبع مشخص نیست خالی باشد."
            )},
            {"role": "user", "content": f"یک آیتم محتوایی برای دسته «{category}» بساز. عنوان جذاب، متن آموزنده و کوتاه، مقصد در صورت ارتباط (وگرنه خالی)، و عبارت جست‌وجوی تصویر بده."}
        ], temperature=0.85, max_tokens=450)
    raw = response.choices[0].message.content or "{}"
    try:
        item = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("Content API returned invalid JSON") from exc
    required = ("title", "body", "image_query")
    if any(not isinstance(item.get(k), str) or not item[k].strip() for k in required):
        raise RuntimeError("Content API response is missing required fields")
    item["category"] = category
    for key in ("title", "body", "destination", "image_query", "source_note"):
        item[key] = str(item.get(key, "")).strip()
    return item

# Backward-compatible wrapper used by older stage-1 routes.
async def create_daily_caption() -> str:
    item = await create_editorial_item()
    return f"{item['title']}\n\n{item['body']}"
