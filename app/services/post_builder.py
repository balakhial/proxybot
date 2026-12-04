import html
from datetime import datetime, timezone
from urllib.parse import urlencode

def build_caption(item: dict, proxies: list, photographer: str, photo_url: str) -> str:
    title = html.escape(item["title"])
    body = html.escape(item["body"][:360])
    destination = html.escape(item.get("destination", ""))
    parts = [f"<b>{title}</b>", body]
    if destination:
        parts.append(f"📍 {destination}")
    parts.append("<b>پروکسی‌های منتخب MTProto</b>")
    for index, proxy in enumerate(proxies, 1):
        query = urlencode({"server": proxy.server, "port": proxy.port, "secret": proxy.secret})
        link = html.escape(f"tg://proxy?{query}", quote=True)
        parts.append(f'{index}. <a href="{link}">{html.escape(proxy.server)}:{proxy.port}</a> · امتیاز {proxy.score:.0f}')
    parts.append(f'🧪 تست اتصال: {datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}')
    parts.append(f'📷 عکس: <a href="{html.escape(photo_url, quote=True)}">{html.escape(photographer)}</a> / Pexels')
    parts.append("وضعیت پروکسی ممکن است پس از انتشار تغییر کند.")
    caption = "\n\n".join(parts)
    if len(caption) > 1024:
        raise RuntimeError("Caption exceeds Telegram's 1024-character photo caption limit")
    return caption
