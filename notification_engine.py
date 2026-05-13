import os
import time
import json
import requests
from datetime import datetime, timedelta
from sqlalchemy import create_engine, Column, Integer, String, Text, Float, DateTime, Boolean, func
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

DATABASE_URL = "sqlite:///./zhangxiaocai.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

class Review(Base):
    __tablename__ = "reviews"
    id = Column(Integer, primary_key=True)
    shop_id = Column(String)
    rating = Column(Float)
    content = Column(Text)
    created_at = Column(DateTime)

class MarketingPost(Base):
    __tablename__ = "marketing_posts"
    id = Column(Integer, primary_key=True)
    shop_id = Column(String)
    status = Column(String)
    task_type = Column(String)
    created_at = Column(DateTime)

class NotificationEngine:
    def __init__(self):
        self.db = SessionLocal()
        self.push_url = os.getenv("PUSH_URL", "")
        self.push_key = os.getenv("PUSH_KEY", "")
    
    def send_dingtalk(self, title, content):
        try:
            webhook_url = os.getenv("DINGTALK_WEBHOOK", "")
            if not webhook_url:
                return False
            
            data = {
                "msgtype": "text",
                "text": {
                    "content": f"{title}\n\n{content}"
                }
            }
            response = requests.post(webhook_url, json=data, timeout=10)
            return response.status_code == 200
        except Exception as e:
            print(f"⚠️ 钉钉推送失败: {e}")
            return False
    
    def send_pushdeer(self, text, desp=""):
        try:
            if not self.push_key:
                return False
            
            url = f"https://api.pushdeer.com/message/push?pushkey={self.push_key}&text={text}&desp={desp}"
            response = requests.get(url, timeout=10)
            return response.status_code == 200
        except Exception as e:
            print(f"⚠️ PushDeer推送失败: {e}")
            return False
    
    def send_notification(self, title, content):
        success = False
        success |= self.send_dingtalk(title, content)
        success |= self.send_pushdeer(title, content)
        return success
    
    def send_bad_review_alert(self, review):
        title = f"🚨 [{review.shop_id}] 差评警报"
        content = f"""
顾客评分: {review.rating}星
评价内容: {review.content[:100]}...
查看链接: http://localhost:8081/dashboard

✅ 立即发布回复
❌ 暂缓处理
"""
        self.send_notification(title, content)
        print(f"📤 已发送差评警报: {review.id}")
    
    def send_daily_report(self):
        today = datetime.now().date()
        start_of_day = datetime(today.year, today.month, today.day)
        
        total_reviews = self.db.query(Review).filter(Review.created_at >= start_of_day).count()
        bad_reviews = self.db.query(Review).filter(Review.created_at >= start_of_day, Review.rating <= 3).count()
        good_reviews = self.db.query(Review).filter(Review.created_at >= start_of_day, Review.rating >= 5).count()
        
        posts = self.db.query(MarketingPost).filter(MarketingPost.created_at >= start_of_day).count()
        completed_posts = self.db.query(MarketingPost).filter(
            MarketingPost.created_at >= start_of_day, 
            MarketingPost.status == "completed"
        ).count()
        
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

📱 查看详情: http://localhost:8081/dashboard
"""
        self.send_notification(title, content)
        print("📤 已发送每日战报")
    
    def run(self):
        print("🔔 消息推送引擎启动")
        
        while True:
            try:
                now = datetime.now()
                
                if now.hour == 22 and now.minute == 0:
                    self.send_daily_report()
                    time.sleep(60)
                
                time.sleep(10)
                
            except Exception as e:
                print(f"⚠️ 推送引擎错误: {e}")
                time.sleep(60)

if __name__ == "__main__":
    engine = NotificationEngine()
    engine.run()