from app.services.proxy_sources import parse_mtproto

def test_parse_valid_proxy():
    data = parse_mtproto('tg://proxy?server=149.154.167.50&port=443&secret=0123456789abcdef0123456789abcdef')
    assert len(data) == 1
    assert data[0]["port"] == 443

def test_ignore_invalid_and_duplicates():
    line = 'tg://proxy?server=bad&port=99999&secret=short tg://proxy?server=149.154.167.50&port=443&secret=0123456789abcdef0123456789abcdef tg://proxy?server=149.154.167.50&port=443&secret=0123456789abcdef0123456789abcdef'
    assert len(parse_mtproto(line)) == 1

from app.services.proxy_sources import parse_mtproto

def test_parse_only_public_valid_mtproto_links():
    good = "tg://proxy?server=149.154.167.50&port=443&secret=" + "a" * 32
    private = "tg://proxy?server=127.0.0.1&port=443&secret=" + "b" * 32
    invalid_secret = "tg://proxy?server=149.154.167.50&port=443&secret=nothex"
    found = parse_mtproto(" ".join([good, good, private, invalid_secret]))
    assert len(found) == 1
    assert found[0]["server"] == "149.154.167.50"


def test_parse_dd_and_faketls_secret_formats():
    dd = "tg://proxy?server=149.154.167.50&port=443&secret=dd" + "c" * 32
    ee = "tg://proxy?server=149.154.167.50&port=443&secret=ee" + "d" * 32 + "example.com"
    assert len(parse_mtproto(dd + " " + ee)) == 2

def test_publish_caption_contains_three_mtproto_links_and_fits_telegram():
    from types import SimpleNamespace
    from app.services.post_builder import build_caption
    proxies = [SimpleNamespace(server=f"149.154.167.{50+i}", port=443, secret="a"*32, score=90-i) for i in range(3)]
    item = {"title": "سفر در جهان", "body": "متن آزمایشی کوتاه", "destination": "پاریس"}
    caption = build_caption(item, proxies, "Photographer", "https://www.pexels.com/photo/example")
    assert caption.count("tg://proxy?") == 3
    assert len(caption) <= 1024

def test_mtproto_test_fails_closed_without_telegram_api_credentials():
    import asyncio
    from app.services.mtproto_tester import test_mtproto
    result = asyncio.run(test_mtproto("149.154.167.50", 443, "a" * 32))
    assert result.success is False
    assert "not configured" in result.error
