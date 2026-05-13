import json
import time
import random
import requests
from datetime import datetime, timedelta

TEST_REVIEWS = [
    {
        "customer_name": "美食达人小王",
        "rating": 5.0,
        "content": "这家店的红烧肉太绝了！入口即化，肥而不腻，配上米饭能吃三大碗！服务也很热情，下次还来！",
        "image_urls": ["https://neeko-copilot.bytedance.net/api/text_to_image?prompt=delicious%20chinese%20braised%20pork%20belly%20hongshaorou%20food%20photography&image_size=landscape_4_3"],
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
        "image_urls": ["https://neeko-copilot.bytedance.net/api/text_to_image?prompt=chinese%20vegetable%20dishes%20sanxian%20tomato%20scrambled%20eggs%20food%20photography&image_size=landscape_4_3"],
        "tags": ["口味好"]
    }
]

class TestSpider:
    def __init__(self, api_url="http://localhost:8081/receive_review"):
        self.api_url = api_url
        self.min_interval = 30
        self.max_interval = 60
    
    def send_review(self, review_data):
        try:
            response = requests.post(self.api_url, json=review_data, timeout=10)
            response.raise_for_status()
            result = response.json()
            print(f"✅ 推送成功，评价ID: {result.get('review_id')}")
            return True
        except Exception as e:
            print(f"❌ 推送失败: {e}")
            return False
    
    def run_test(self):
        print("🔄 测试模式：模拟发送评价...")
        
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
            
            print(f"\n📤 发送测试评价 {i+1}:")
            print(f"   顾客: {review['customer_name']}")
            print(f"   评分: {review['rating']}星")
            print(f"   内容: {review['content'][:30]}...")
            
            self.send_review(review_data)
            time.sleep(random.randint(2, 5))
    
    def scheduled_run(self):
        print("🔄 连续测试模式启动")
        
        while True:
            self.run_test()
            interval = random.randint(self.min_interval, self.max_interval)
            print(f"\n⏰ 下次测试将在 {interval} 秒后进行")
            time.sleep(interval)

if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="测试评价发送器")
    parser.add_argument("--api", default="http://localhost:8081/receive_review", help="FastAPI接口地址")
    parser.add_argument("--mode", default="scheduled", choices=["scheduled", "continuous"], help="运行模式")
    
    args = parser.parse_args()
    
    spider = TestSpider(args.api)
    
    if args.mode == "continuous":
        spider.scheduled_run()
    else:
        spider.run_test()