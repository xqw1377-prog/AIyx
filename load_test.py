import os
import time
import json
import random
import threading
from datetime import datetime
import requests

SHOP_IDS = [f"shop_{i:04d}" for i in range(1, 101)]
REVIEW_TEMPLATES = [
    {"rating": 5.0, "content": "这家店真的太棒了！菜品新鲜，味道正宗，服务态度也好！下次还会再来！"},
    {"rating": 4.5, "content": "整体还不错，环境挺好的，就是上菜有点慢，希望改进。"},
    {"rating": 3.0, "content": "一般般吧，没有想象中那么好吃，价格也不算便宜。"},
    {"rating": 2.0, "content": "非常失望，菜都凉了才上来，味道也很差，不会再来了！"},
    {"rating": 5.0, "content": "五星好评！红烧肉太绝了，入口即化，推荐给大家！"}
]

CUSTOMER_NAMES = ["美食达人", "吃货小王", "爱吃饭的猫", "美食探店", "好好吃饭", "干饭人", "美食家"]

class LoadTester:
    def __init__(self, api_url="http://localhost:8081"):
        self.api_url = api_url
        self.success_count = 0
        self.failure_count = 0
        self.response_times = []
        self.start_time = None
        self.lock = threading.Lock()
    
    def send_review(self, shop_id, review):
        start = time.time()
        try:
            data = {
                "shop_id": shop_id,
                "platform": "大众点评",
                "customer_name": random.choice(CUSTOMER_NAMES),
                "rating": review["rating"],
                "content": review["content"],
                "review_time": datetime.now().isoformat(),
                "image_urls": [],
                "is_replied": False,
                "tags": [],
                "crawl_time": datetime.now().isoformat()
            }
            
            response = requests.post(f"{self.api_url}/receive_review", json=data, timeout=10)
            response.raise_for_status()
            
            with self.lock:
                self.success_count += 1
                self.response_times.append(time.time() - start)
                
            return True
        except Exception as e:
            with self.lock:
                self.failure_count += 1
            return False
    
    def run_test(self, num_reviews=500):
        print(f"🚀 开始压测：{num_reviews} 条评价，{len(SHOP_IDS)} 家店铺")
        self.start_time = time.time()
        
        threads = []
        for i in range(num_reviews):
            shop_id = random.choice(SHOP_IDS)
            review = random.choice(REVIEW_TEMPLATES)
            
            thread = threading.Thread(target=self.send_review, args=(shop_id, review))
            threads.append(thread)
            
            if i % 10 == 0:
                for t in threads[-10:]:
                    t.start()
                time.sleep(0.1)
        
        for thread in threads:
            if thread.is_alive():
                thread.join()
        
        total_time = time.time() - self.start_time
        avg_response = sum(self.response_times) / len(self.response_times) if self.response_times else 0
        max_response = max(self.response_times) if self.response_times else 0
        
        print("=" * 60)
        print("📊 压测结果")
        print(f"总评价数: {num_reviews}")
        print(f"成功: {self.success_count}")
        print(f"失败: {self.failure_count}")
        print(f"成功率: {self.success_count/num_reviews*100:.1f}%")
        print(f"总耗时: {total_time:.2f}秒")
        print(f"平均响应: {avg_response*1000:.2f}ms")
        print(f"最大响应: {max_response*1000:.2f}ms")
        print(f"处理速率: {num_reviews/total_time:.1f} 条/秒")
        print("=" * 60)
        
        return {
            "total_reviews": num_reviews,
            "success_count": self.success_count,
            "failure_count": self.failure_count,
            "success_rate": self.success_count/num_reviews*100,
            "total_time": total_time,
            "avg_response_ms": avg_response*1000,
            "max_response_ms": max_response*1000,
            "rate_per_second": num_reviews/total_time
        }

if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="千店压测工具")
    parser.add_argument("--api", default="http://localhost:8081", help="FastAPI地址")
    parser.add_argument("--reviews", type=int, default=500, help="评价数量")
    
    args = parser.parse_args()
    
    tester = LoadTester(args.api)
    tester.run_test(args.reviews)