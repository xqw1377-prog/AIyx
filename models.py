"""共享数据模型层：所有进程（main/执行器/分析/审计/通知）统一从这里导入，
避免各文件重复声明 ORM 模型导致表结构漂移。"""
import os
from datetime import datetime
from sqlalchemy import create_engine, Column, Integer, String, Text, Float, DateTime, Boolean, UniqueConstraint, event
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

DATABASE_PATH = os.getenv("DATABASE_PATH", "./zhangxiaocai.db")
DATABASE_URL = f"sqlite:///{DATABASE_PATH}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    pool_size=20,
    max_overflow=30,
    pool_timeout=60,
)
# expire_on_commit=False: 提交后实例属性保持可用，避免 close 后访问属性报 DetachedInstanceError
SessionLocal = sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=engine)
Base = declarative_base()


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (
        UniqueConstraint("shop_id", "platform", "customer_name", "content", name="uq_review_dedup"),
    )
    id = Column(Integer, primary_key=True, index=True)
    shop_id = Column(String, default="zhangxiaocai")
    platform = Column(String, nullable=False)
    customer_name = Column(String)
    rating = Column(Float, nullable=False)
    content = Column(Text, nullable=False)
    review_time = Column(DateTime)
    image_urls = Column(String)
    created_at = Column(DateTime, default=datetime.now)
    processed = Column(Boolean, default=False)
    is_alert = Column(Boolean, default=False)
    tags = Column(String)
    crawl_time = Column(DateTime)
    is_replied = Column(Boolean, default=False)
    task_id = Column(Integer)


class MarketingPost(Base):
    __tablename__ = "marketing_posts"
    id = Column(Integer, primary_key=True, index=True)
    shop_id = Column(String, default="zhangxiaocai")
    review_id = Column(Integer)
    platform = Column(String, default="xiaohongshu")
    title = Column(String)
    title_options = Column(String)
    content = Column(Text)
    hashtags = Column(String)
    status = Column(String, default="pending_review")
    image_path = Column(String)
    created_at = Column(DateTime, default=datetime.now)
    published_at = Column(DateTime)
    review_tags = Column(String)
    execute_time = Column(DateTime)
    task_type = Column(String)
    priority = Column(Integer, default=2)
    is_locked = Column(Boolean, default=False)
    locked_at = Column(DateTime)
    error_log = Column(Text)
    likes = Column(Integer, default=0)
    favorites = Column(Integer, default=0)
    comments = Column(Integer, default=0)


class SystemLog(Base):
    __tablename__ = "system_logs"
    id = Column(Integer, primary_key=True, index=True)
    shop_id = Column(String, default="zhangxiaocai")
    action = Column(String)
    target_id = Column(Integer)
    status = Column(String)
    message = Column(String)
    duration = Column(Float)
    created_at = Column(DateTime, default=datetime.now)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    shop_id = Column(String)
    action = Column(String)
    task_id = Column(Integer)
    status = Column(String)
    screenshot_path = Column(String)
    model_version = Column(String)
    prompt_version = Column(String)
    error_message = Column(Text)
    created_at = Column(DateTime, default=datetime.now)


class ShopLock(Base):
    """店铺级熔断：触发反爬/连续失败后挂起，人工确认后解锁。"""
    __tablename__ = "shop_locks"
    shop_id = Column(String, primary_key=True)
    reason = Column(String)
    locked_at = Column(DateTime, default=datetime.now)


Base.metadata.create_all(bind=engine)
