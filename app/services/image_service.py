"""Pexels-backed image retrieval. Images are downloaded only from Pexels CDN over HTTPS."""
from __future__ import annotations
import httpx
from app.config import settings

async def fetch_editorial_image(query: str) -> tuple[bytes, str, str]:
    if not settings.pexels_api_key:
        raise RuntimeError("PEXELS_API_KEY is required; refusing to publish a text-only placeholder")
    headers = {"Authorization": settings.pexels_api_key}
    params = {"query": query[:120], "per_page": 1, "orientation": "landscape", "size": "large"}
    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
        response = await client.get("https://api.pexels.com/v1/search", params=params, headers=headers)
        response.raise_for_status()
        photos = response.json().get("photos", [])
        if not photos:
            raise RuntimeError("No suitable editorial image was returned by Pexels")
        photo = photos[0]
        src = photo.get("src", {}).get("large") or photo.get("src", {}).get("large2x")
        if not isinstance(src, str) or not src.startswith("https://images.pexels.com/"):
            raise RuntimeError("Image URL was not on the approved Pexels CDN")
        image_response = await client.get(src)
        image_response.raise_for_status()
        content_type = image_response.headers.get("content-type", "")
        if not content_type.startswith("image/"):
            raise RuntimeError("Pexels returned a non-image response")
        data = image_response.content
        if len(data) > 8 * 1024 * 1024:
            raise RuntimeError("Image exceeds the 8 MB safety limit")
        return data, str(photo.get("photographer", "Pexels contributor")), str(photo.get("url", "https://www.pexels.com"))
