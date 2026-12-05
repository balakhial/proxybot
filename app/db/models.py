from datetime import datetime, timezone
from sqlalchemy import String, Integer, DateTime, Boolean, Text, Float, UniqueConstraint, ForeignKey, LargeBinary
from sqlalchemy.orm import Mapped, mapped_column
from app.db.database import Base

def now_utc(): return datetime.now(timezone.utc)

class Proxy(Base):
    __tablename__ = "proxies"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    server: Mapped[str] = mapped_column(String(255), index=True)
    port: Mapped[int] = mapped_column(Integer)
    secret: Mapped[str] = mapped_column(String(512))
    source: Mapped[str] = mapped_column(String(500), default="unknown")
    status: Mapped[str] = mapped_column(String(30), default="unverified")
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    __table_args__ = (UniqueConstraint("server", "port", "secret", name="uq_proxy_identity"),)

class PublishedPost(Base):
    __tablename__ = "published_posts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slot_key: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(30), default="queued")
    content: Mapped[str] = mapped_column(Text, default="")
    telegram_message_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

class PostMedia(Base):
    """Image bytes retained for an admin-approved draft; one image per post."""
    __tablename__ = "post_media"
    post_id: Mapped[int] = mapped_column(ForeignKey("published_posts.id", ondelete="CASCADE"), primary_key=True)
    image: Mapped[bytes] = mapped_column(LargeBinary)
    filename: Mapped[str] = mapped_column(String(120), default="proxybot.jpg")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text)

class ProxyTest(Base):
    __tablename__ = "proxy_tests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    proxy_id: Mapped[int] = mapped_column(ForeignKey("proxies.id", ondelete="CASCADE"), index=True)
    success: Mapped[bool] = mapped_column(Boolean, default=False)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    tested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
