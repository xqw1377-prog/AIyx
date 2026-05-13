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
    id = Column(Integer, primary_key=True, index=True)
    shop_id = Column(String)
    platform = Column(String)
    customer_name = Column(String)
    rating = Column(Float)
    content = Column(Text)
    review_time = Column(DateTime)
    created_at = Column(DateTime)
    is_alert = Column(Boolean)

class MarketingPost(Base):
    __tablename__ = "marketing_posts"
    id = Column(Integer, primary_key=True, index=True)
    shop_id = Column(String)
    review_id = Column(Integer)
    platform = Column(String)
    title = Column(String)
    content = Column(Text)
    status = Column(String)
    created_at = Column(DateTime)
    published_at = Column(DateTime)
    task_type = Column(String)
    likes = Column(Integer, default=0)
    favorites = Column(Integer, default=0)
    comments = Column(Integer, default=0)

class AnalyticsEngine:
    def __init__(self):
        self.db = SessionLocal()
    
    def get_recent_ratings_trend(self, days=7):
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        
        results = self.db.query(
            func.date(Review.created_at).label('date'),
            func.avg(Review.rating).label('avg_rating'),
            func.count(Review.id).filter(Review.rating >= 5).label('five_star_count'),
            func.count(Review.id).filter(Review.rating <= 3).label('low_star_count'),
            func.count(Review.id).label('total_count')
        ).filter(Review.created_at >= start_date).group_by(func.date(Review.created_at)).all()
        
        trend = []
        for row in results:
            date_str = str(row.date)
            positive_rate = row.five_star_count / row.total_count * 100 if row.total_count > 0 else 0
            trend.append({
                "date": date_str,
                "avg_rating": round(row.avg_rating, 2),
                "five_star_count": row.five_star_count,
                "low_star_count": row.low_star_count,
                "total_count": row.total_count,
                "positive_rate": round(positive_rate, 1)
            })
        
        return trend
    
    def get_ai_contribution(self):
        total_posts = self.db.query(MarketingPost).count()
        auto_posts = self.db.query(MarketingPost).filter(MarketingPost.status == "completed").count()
        manual_posts = self.db.query(MarketingPost).filter(MarketingPost.status == "manual_review").count()
        
        contribution_rate = auto_posts / total_posts * 100 if total_posts > 0 else 0
        
        return {
            "total_posts": total_posts,
            "auto_posts": auto_posts,
            "manual_posts": manual_posts,
            "contribution_rate": round(contribution_rate, 1)
        }
    
    def get_conversion_metrics(self):
        posts = self.db.query(MarketingPost).filter(MarketingPost.published_at.isnot(None)).all()
        
        total_likes = sum(post.likes or 0 for post in posts)
        total_favorites = sum(post.favorites or 0 for post in posts)
        total_comments = sum(post.comments or 0 for post in posts)
        published_count = len(posts)
        
        avg_likes = total_likes / published_count if published_count > 0 else 0
        avg_favorites = total_favorites / published_count if published_count > 0 else 0
        avg_comments = total_comments / published_count if published_count > 0 else 0
        
        return {
            "published_count": published_count,
            "total_likes": total_likes,
            "total_favorites": total_favorites,
            "total_comments": total_comments,
            "avg_likes": round(avg_likes, 1),
            "avg_favorites": round(avg_favorites, 1),
            "avg_comments": round(avg_comments, 1)
        }
    
    def update_post_metrics(self, post_id, likes, favorites, comments):
        post = self.db.query(MarketingPost).filter(MarketingPost.id == post_id).first()
        if post:
            post.likes = likes
            post.favorites = favorites
            post.comments = comments
            self.db.commit()
            return True
        return False
    
    def run(self):
        print("📊 分析引擎启动")
        
        while True:
            try:
                trend = self.get_recent_ratings_trend()
                print(f"📈 口碑趋势: {len(trend)} 天数据")
                
                contribution = self.get_ai_contribution()
                print(f"🤖 AI贡献度: {contribution['contribution_rate']}%")
                
                conversion = self.get_conversion_metrics()
                print(f"💬 平均互动: 点赞 {conversion['avg_likes']} | 收藏 {conversion['avg_favorites']} | 评论 {conversion['avg_comments']}")
                
            except Exception as e:
                print(f"⚠️ 分析引擎错误: {e}")
            
            time.sleep(60 * 30)

if __name__ == "__main__":
    engine = AnalyticsEngine()
    engine.run()