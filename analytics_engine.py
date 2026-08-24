import time
from datetime import datetime, timedelta

from sqlalchemy import func

from models import SessionLocal, Review, MarketingPost
from log_setup import setup_logging

logger = setup_logging("analytics")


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
            positive_rate = row.five_star_count / row.total_count * 100 if row.total_count > 0 else 0
            trend.append({
                "date": str(row.date),
                "avg_rating": round(row.avg_rating, 2) if row.avg_rating else 0,
                "five_star_count": row.five_star_count,
                "low_star_count": row.low_star_count,
                "total_count": row.total_count,
                "positive_rate": round(positive_rate, 1)
            })
        return trend

    def get_ai_contribution(self):
        total_posts = self.db.query(MarketingPost).count()
        auto_posts = self.db.query(MarketingPost).filter(MarketingPost.status == "completed").count()
        failed_posts = self.db.query(MarketingPost).filter(MarketingPost.status == "failed").count()

        contribution_rate = auto_posts / total_posts * 100 if total_posts > 0 else 0
        return {
            "total_posts": total_posts,
            "auto_posts": auto_posts,
            "failed_posts": failed_posts,
            "contribution_rate": round(contribution_rate, 1)
        }

    def get_conversion_metrics(self):
        posts = self.db.query(MarketingPost).filter(MarketingPost.published_at.isnot(None)).all()

        total_likes = sum(post.likes or 0 for post in posts)
        total_favorites = sum(post.favorites or 0 for post in posts)
        total_comments = sum(post.comments or 0 for post in posts)
        published_count = len(posts)

        # 互动数据需通过 /update_post_metrics 回填，未回填前均值按 0 展示
        return {
            "published_count": published_count,
            "total_likes": total_likes,
            "total_favorites": total_favorites,
            "total_comments": total_comments,
            "avg_likes": round(total_likes / published_count, 1) if published_count else 0,
            "avg_favorites": round(total_favorites / published_count, 1) if published_count else 0,
            "avg_comments": round(total_comments / published_count, 1) if published_count else 0
        }

    def run(self):
        logger.info("📊 分析引擎启动")
        while True:
            try:
                trend = self.get_recent_ratings_trend()
                logger.info(f"📈 口碑趋势: {len(trend)} 天数据")

                contribution = self.get_ai_contribution()
                logger.info(f"🤖 AI贡献度: {contribution['contribution_rate']}% "
                            f"(完成 {contribution['auto_posts']}/{contribution['total_posts']}, "
                            f"失败 {contribution['failed_posts']})")

                conversion = self.get_conversion_metrics()
                logger.info(f"💬 平均互动: 赞 {conversion['avg_likes']} | 藏 {conversion['avg_favorites']} | "
                            f"评 {conversion['avg_comments']}（需回填互动数据）")

            except Exception as e:
                logger.warning(f"⚠️ 分析引擎错误: {e}")

            time.sleep(60 * 30)


if __name__ == "__main__":
    engine = AnalyticsEngine()
    engine.run()
