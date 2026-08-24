"""模拟评价发送器：仅用于本地联调。

服务端 /receive_review 已做去重（同店铺/平台/顾客/内容只处理一次），
即使连续模式重复发送也不会再污染数据库。
"""
import os
import time
import random
import requests
from datetime import datetime

TEST_REVIEWS = [
    {
        "customer_name": "美食达人小王",
        "rating": 5.0,
        "content": "这家店的红烧肉太绝了！入口即化，肥而不腻，配上米饭能吃三大碗！服务也很热情，下次还来！",
        "image_urls": [],
        "tags": ["口味好", "服务棒"]
    },
    {
        "customer_name": "吃货小李",
        "rating": 4.5,
        "content": "环境挺不错的，菜品味道也可以，就是上菜有点慢了",
        "image_urls": [],
        "tags": ["环境美"]
    },
    {
        "customer_name": "不满意的顾客",
        "rating": 2.0,
        "content": "红烧肉太甜了，根本没法吃！等了半小时才上菜，服务态度也很差",
        "image_urls": [],
        "tags": []
    },
    {
        "customer_name": "回头客张姐",
        "rating": 5.0,
        "content": "每周都来吃，地三鲜和番茄炒蛋是我的最爱！性价比超高，推荐给大家！",
        "image_urls": [],
        "tags": ["口味好"]
    }
]


class MockReviewSender:
    def __init__(self, api_url=None):
        self.api_url = api_url or os.getenv("FASTAPI_URL", "http://localhost:8081") + "/receive_review"
        self.min_interval = 30
        self.max_interval = 60

    def send_review(self, review_data):
        try:
            response = requests.post(self.api_url, json=review_data, timeout=10)
            response.raise_for_status()
            result = response.json()
            print(f"✅ 推送成功 (status={result.get('status')}, review_id={result.get('review_id')})")
            return True
        except Exception as e:
            print(f"❌ 推送失败: {e}")
            return False

    def run_once(self):
        print("🔄 模拟模式：发送测试评价（重复内容会被服务端去重跳过）...")
        for i, review in enumerate(TEST_REVIEWS):
            review_data = {
                "shop_id": "zhangxiaocai",
                "platform": "大众点评",
                "customer_name": review["customer_name"],
                "rating": review["rating"],
                "content": review["content"],
                "review_time": datetime.now().isoformat(),
                "image_urls": review["image_urls"],
                "is_replied": False,
                "tags": review["tags"],
                "crawl_time": datetime.now().isoformat()
            }

            print(f"\n📤 发送测试评价 {i + 1}: {review['customer_name']} ({review['rating']}星)")
            self.send_review(review_data)
            time.sleep(random.randint(2, 5))

    def run_continuous(self):
        print("🔄 连续模拟模式启动")
        while True:
            self.run_once()
            interval = random.randint(self.min_interval, self.max_interval)
            print(f"\n⏰ 下次发送将在 {interval} 秒后")
            time.sleep(interval)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="模拟评价发送器（仅用于联调）")
    parser.add_argument("--api", default=None, help="FastAPI接口地址（默认取 FASTAPI_URL 环境变量）")
    parser.add_argument("--mode", default="once", choices=["once", "continuous"], help="运行模式")

    args = parser.parse_args()

    sender = MockReviewSender(api_url=args.api)
    if args.mode == "continuous":
        sender.run_continuous()
    else:
        sender.run_once()
