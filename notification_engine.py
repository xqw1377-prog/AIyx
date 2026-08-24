import os
import time
from datetime import datetime

import requests

from models import SessionLocal, Review, MarketingPost
from log_setup import setup_logging

logger = setup_logging("notify")

BASE_URL = os.getenv("BASE_URL", "http://localhost:8081")


class NotificationEngine:
    def __init__(self):
        self.db = SessionLocal()

    def send_dingtalk(self, title, content):
        webhook_url = os.getenv("DINGTALK_WEBHOOK", "")
        if not webhook_url:
            return False
        try:
            response = requests.post(webhook_url, json={
                "msgtype": "text",
                "text": {"content": f"{title}\n\n{content}"}
            }, timeout=10)
            return response.status_code == 200
        except Exception as e:
            logger.warning(f"⚠️ 钉钉推送失败: {e}")
            return False

    def send_pushdeer(self, text, desp=""):
        push_key = os.getenv("PUSH_KEY", "")
        if not push_key:
            return False
        try:
            response = requests.post("https://api.pushdeer.com/message/push", json={
                "pushkey": push_key, "text": text, "desp": desp
            }, timeout=10)
            return response.status_code == 200
        except Exception as e:
            logger.warning(f"⚠️ PushDeer推送失败: {e}")
            return False

    def send_notification(self, title, content):
        success = False
        success |= self.send_dingtalk(title, content)
        success |= self.send_pushdeer(title, content)
        return success

    def send_daily_report(self):
        today = datetime.now().date()
        start_of_day = datetime(today.year, today.month, today.day)
        db = SessionLocal()
        try:
            total_reviews = db.query(Review).filter(Review.created_at >= start_of_day).count()
            bad_reviews = db.query(Review).filter(Review.created_at >= start_of_day,
                                                  Review.rating <= 3).count()
            good_reviews = db.query(Review).filter(Review.created_at >= start_of_day,
                                                   Review.rating >= 5).count()

            posts = db.query(MarketingPost).filter(MarketingPost.created_at >= start_of_day).count()
            completed_posts = db.query(MarketingPost).filter(
                MarketingPost.created_at >= start_of_day,
                MarketingPost.status == "completed"
            ).count()
        finally:
            db.close()

        title = f"📊 [{today}] 张小菜·营销日报"
        content = f"""
📈 今日数据汇总

🍽️ 评价统计
- 总评价数: {total_reviews}
- 好评数: {good_reviews}
- 差评数: {bad_reviews}
- 好评率: {good_reviews/total_reviews*100 if total_reviews else 0:.1f}%

📝 内容产出
- 生成文案: {posts}
- 完成发布: {completed_posts}

👀 预估曝光: {completed_posts * 150} 次

📱 查看详情: {BASE_URL}/dashboard
"""
        self.send_notification(title, content)
        logger.info("📤 已发送每日战报")

    def run(self):
        logger.info("🔔 消息推送引擎启动")
        reported = False
        while True:
            try:
                now = datetime.now()
                # 每天 22:00 发送日报（用日期标记避免循环内重复发送）
                if now.hour == 22 and not reported:
                    self.send_daily_report()
                    reported = True
                if now.hour == 23:
                    reported = False
                time.sleep(30)
            except Exception as e:
                logger.warning(f"⚠️ 推送引擎错误: {e}")
                time.sleep(60)


if __name__ == "__main__":
    engine = NotificationEngine()
    engine.run()
