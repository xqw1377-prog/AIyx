"""API 集成测试：评价接收去重、任务队列（排序/锁/超时回收）、安全拦截、店铺熔断。"""
import sys
import os
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

import main
from models import SessionLocal, Review, MarketingPost, ShopLock

client = TestClient(main.app)


def _post_review(rating=5.0, content="红烧肉入口即化，每周都来！", name="美食达人小王"):
    return client.post("/receive_review", json={
        "shop_id": "zhangxiaocai",
        "platform": "大众点评",
        "customer_name": name,
        "rating": rating,
        "content": content,
        "review_time": datetime.now().isoformat(),
        "image_urls": [],
        "is_replied": False,
        "tags": [],
        "crawl_time": datetime.now().isoformat(),
    })


def test_receive_review_and_dedup():
    r1 = _post_review()
    assert r1.status_code == 200
    body = r1.json()
    assert body["status"] == "success"
    assert body["triggered_marketing"] is True

    # TestClient 中 background_tasks 同步执行：好评应已生成 pending_review 文案
    db = SessionLocal()
    try:
        posts = db.query(MarketingPost).filter(MarketingPost.review_id == body["review_id"]).all()
        assert len(posts) == 1
        assert posts[0].status == "pending_review"  # ALLOW_AUTO_PUBLISH=0 → 必须人工审核
    finally:
        db.close()

    # 同内容重复推送必须被拒
    r2 = _post_review()
    assert r2.json()["status"] == "duplicate"


def test_bad_review_routes_to_apology():
    r = _post_review(rating=2.0, content="太甜了没法吃", name="生气顾客")
    assert r.json()["alert"] is True

    db = SessionLocal()
    try:
        post = db.query(MarketingPost).filter(MarketingPost.review_id == r.json()["review_id"]).first()
        assert post is not None
        assert post.task_type == "apology"
    finally:
        db.close()


def test_fetch_orders_apology_first_then_priority_desc():
    db = SessionLocal()
    try:
        db.query(MarketingPost).delete()
        db.commit()
        db.add(MarketingPost(shop_id="zhangxiaocai", title="低价值好评", content="一般般",
                             status="ready_to_exec", task_type="xiaohongshu", priority=5))
        db.add(MarketingPost(shop_id="zhangxiaocai", title="高价值好评", content="回头客环境好",
                             status="ready_to_exec", task_type="xiaohongshu", priority=18))
        db.add(MarketingPost(shop_id="zhangxiaocai", title="差评回复", content="对不起",
                             status="ready_to_exec", task_type="apology", priority=1))
        db.commit()
    finally:
        db.close()

    r = client.get("/fetch_tasks")
    tasks = r.json()["tasks"]
    assert [t["task_type"] for t in tasks] == ["apology", "xiaohongshu", "xiaohongshu"]
    assert tasks[1]["priority"] == 18
    assert tasks[2]["priority"] == 5


def test_locked_task_not_refetched_and_stale_lock_released():
    # 独立状态：清空任务，只留一个
    db = SessionLocal()
    try:
        db.query(MarketingPost).delete()
        db.commit()
        db.add(MarketingPost(shop_id="zhangxiaocai", title="锁测试", content="x",
                             status="ready_to_exec", task_type="xiaohongshu", priority=10))
        db.commit()
    finally:
        db.close()

    r = client.get("/fetch_tasks")
    tasks = r.json()["tasks"]
    assert len(tasks) == 1
    task_id = tasks[0]["task_id"]

    # 已锁定的任务不会被再次领取
    r2 = client.get("/fetch_tasks")
    assert task_id not in [t["task_id"] for t in r2.json()["tasks"]]

    # 模拟锁超时（locked_at 拨回 1 小时前）→ 应自动释放并可重新领取
    db = SessionLocal()
    try:
        task = db.query(MarketingPost).filter(MarketingPost.id == task_id).first()
        task.locked_at = datetime.now() - timedelta(hours=1)
        db.commit()
    finally:
        db.close()

    r3 = client.get("/fetch_tasks")
    assert task_id in [t["task_id"] for t in r3.json()["tasks"]]


def test_sensitive_word_blocks_task():
    db = SessionLocal()
    try:
        db.add(MarketingPost(shop_id="zhangxiaocai", title="涉及政治的内容", content="正常内容",
                             status="ready_to_exec", task_type="xiaohongshu", priority=10))
        db.commit()
        post_id = db.query(MarketingPost).order_by(MarketingPost.id.desc()).first().id
    finally:
        db.close()

    r = client.get("/fetch_tasks")
    assert post_id not in [t["task_id"] for t in r.json()["tasks"]]

    db = SessionLocal()
    try:
        task = db.query(MarketingPost).filter(MarketingPost.id == post_id).first()
        assert task.status == "failed"
        assert "敏感词" in task.error_log
    finally:
        db.close()


def test_rate_limit_skips_shop():
    db = SessionLocal()
    try:
        # 过去1小时内已有 5 个完成发布（上限 5）→ 该店铺本轮所有任务被跳过
        now = datetime.now()
        for i in range(5):
            db.add(MarketingPost(shop_id="ratelimit_shop", title=f"已发布{i}", content="x",
                                 status="completed", task_type="xiaohongshu",
                                 published_at=now - timedelta(minutes=10)))
        db.add(MarketingPost(shop_id="ratelimit_shop", title="新任务", content="y",
                             status="ready_to_exec", task_type="xiaohongshu", priority=10))
        db.commit()
    finally:
        db.close()

    r = client.get("/fetch_tasks", params={"shop_id": "ratelimit_shop"})
    assert r.json()["count"] == 0


def test_shop_suspension_and_unlock():
    # 熔断挂起
    r = client.post("/notify_suspended", json={"shop_id": "suspended_shop", "reason": "反爬"})
    assert r.json()["suspended"] is True

    db = SessionLocal()
    try:
        db.add(MarketingPost(shop_id="suspended_shop", title="挂起店铺任务", content="z",
                             status="ready_to_exec", task_type="xiaohongshu", priority=10))
        db.commit()
    finally:
        db.close()

    r = client.get("/fetch_tasks", params={"shop_id": "suspended_shop"})
    assert r.json()["count"] == 0
    assert "suspended_shop" in r.json()["suspended_shops"]

    # 解锁后恢复
    r = client.delete("/unlock/suspended_shop")
    assert r.status_code == 200
    r = client.get("/fetch_tasks", params={"shop_id": "suspended_shop"})
    assert r.json()["count"] == 1


def test_update_task_status_and_metrics():
    db = SessionLocal()
    try:
        post = MarketingPost(shop_id="zhangxiaocai", title="指标测试", content="x",
                             status="completed", task_type="xiaohongshu")
        db.add(post)
        db.commit()
        post_id = post.id
    finally:
        db.close()

    r = client.post(f"/update_post_metrics/{post_id}", json={"likes": 10, "favorites": 5, "comments": 2})
    assert r.status_code == 200

    db = SessionLocal()
    try:
        post = db.query(MarketingPost).filter(MarketingPost.id == post_id).first()
        assert (post.likes, post.favorites, post.comments) == (10, 5, 2)
    finally:
        db.close()


def test_audit_log_endpoint():
    r = client.post("/audit_log", json={
        "shop_id": "zhangxiaocai", "action": "xiaohongshu",
        "task_id": 1, "status": "success", "screenshot_path": "/tmp/x.png"
    })
    assert r.status_code == 200

    db = SessionLocal()
    try:
        from models import AuditLog
        log = db.query(AuditLog).order_by(AuditLog.id.desc()).first()
        assert log.action == "xiaohongshu"
        assert log.screenshot_path == "/tmp/x.png"
    finally:
        db.close()
