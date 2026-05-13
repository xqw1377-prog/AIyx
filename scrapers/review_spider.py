import json
import time
import random
import requests
import os
from datetime import datetime, timedelta
from scrapling import Scrapling, Selector
from fake_useragent import UserAgent

class DianpingReviewSpider:
    def __init__(self, shop_url, api_url="http://localhost:8000/receive_review"):
        self.shop_url = shop_url
        self.api_url = api_url
        self.ua = UserAgent()
        self.last_crawl_time = None
        self.min_interval = 15 * 60
        self.max_interval = 30 * 60
        self.crawl_count = 0
        self.success_count = 0
        self.quality_images = []
    
    def get_storage_path(self):
        today = datetime.now()
        path = f"./assets/customer_feedback/{today.strftime('%Y%m%d')}"
        os.makedirs(path, exist_ok=True)
        return path
    
    def download_images(self, image_urls, review_id):
        saved_paths = []
        storage_path = self.get_storage_path()
        
        for i, url in enumerate(image_urls[:3]):
            try:
                response = requests.get(url, timeout=10)
                filename = f"review_{review_id}_{i}.jpg"
                filepath = os.path.join(storage_path, filename)
                with open(filepath, 'wb') as f:
                    f.write(response.content)
                
                saved_paths.append(filepath)
                
                if self.is_high_quality(filepath):
                    self.quality_images.append(filepath)
                    print(f"🌟 发现优质素材: {filepath}")
                
            except Exception as e:
                print(f"⚠️ 下载图片失败: {e}")
        
        return saved_paths
    
    def is_high_quality(self, filepath):
        try:
            size = os.path.getsize(filepath)
            return size > 100 * 1024
        except:
            return False
    
    def get_random_headers(self):
        return {
            'User-Agent': self.ua.random,
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Cache-Control': 'max-age=0',
            'Sec-Ch-Ua': '"Not_A Brand";v="8", "Chromium";v="120", "Google Chrome";v="120"',
            'Sec-Ch-Ua-Mobile': '?0',
            'Sec-Ch-Ua-Platform': '"macOS"',
            'Sec-Fetch-Dest': 'document',
            'Sec-Fetch-Mode': 'navigate',
            'Sec-Fetch-Site': 'none',
            'Sec-Fetch-User': '?1',
            'Upgrade-Insecure-Requests': '1'
        }
    
    def crawl_reviews(self):
        session = Scrapling(
            headers=self.get_random_headers(),
            delay=2,
            random_delay=True,
            max_retries=3
        )
        
        all_reviews = []
        page = 1
        last_week = datetime.now() - timedelta(days=7)
        
        while True:
            try:
                url = f"{self.shop_url}?page={page}" if page > 1 else self.shop_url
                print(f"🌐 正在抓取第 {page} 页: {url}")
                
                start_time = time.time()
                session.get(url)
                elapsed = time.time() - start_time
                print(f"⏱️ 页面加载耗时: {elapsed:.2f}秒")
                
                reviews = session.extract(
                    Selector(".review-item", multiple=True).extract({
                        "username": Selector(".user-name", type="text"),
                        "rating": Selector(".star-score", type="attr", attr="title"),
                        "content": Selector(".review-content", type="text"),
                        "review_time": Selector(".review-time", type="text"),
                        "is_replied": Selector(".reply-content", type="exists"),
                        "images": Selector(".review-image-list img", type="list", attr="src"),
                        "tags": Selector(".review-tags span", type="list")
                    })
                )
                
                if not reviews:
                    print("📭 没有更多评价了")
                    break
                
                for review in reviews:
                    self.crawl_count += 1
                    rating = self.parse_rating(review.get("rating", ""))
                    review_time = self.parse_time(review.get("review_time", ""))
                    is_replied = review.get("is_replied", False)
                    
                    if review_time and review_time < last_week:
                        print("⏰ 已超过一周，停止抓取")
                        return all_reviews
                    
                    review_data = {
                        "platform": "大众点评",
                        "customer_name": review.get("username", ""),
                        "rating": rating,
                        "content": review.get("content", ""),
                        "review_time": review_time.isoformat() if review_time else "",
                        "image_urls": review.get("images", []),
                        "is_replied": is_replied,
                        "tags": review.get("tags", []),
                        "crawl_time": datetime.now().isoformat()
                    }
                    all_reviews.append(review_data)
                    
                    if rating >= 5.0 and not is_replied:
                        print(f"⭐ 发现5星好评！立即推送...")
                        self.send_single_review(review_data)
                
                print(f"✅ 第 {page} 页抓取完成，共 {len(reviews)} 条评价")
                
                if not self.has_next_page(session):
                    break
                
                page += 1
                self.random_delay()
                
            except Exception as e:
                print(f"❌ 抓取第 {page} 页失败: {e}")
                break
        
        return all_reviews
    
    def parse_rating(self, rating_str):
        try:
            if rating_str:
                return float(rating_str.replace("星", ""))
            return 0.0
        except:
            return 0.0
    
    def parse_time(self, time_str):
        try:
            if "分钟前" in time_str:
                return datetime.now() - timedelta(minutes=int(time_str.replace("分钟前", "")))
            elif "小时前" in time_str:
                return datetime.now() - timedelta(hours=int(time_str.replace("小时前", "")))
            elif "天前" in time_str:
                return datetime.now() - timedelta(days=int(time_str.replace("天前", "")))
            elif time_str:
                return datetime.strptime(time_str, "%Y-%m-%d %H:%M")
            return None
        except:
            return None
    
    def has_next_page(self, session):
        try:
            next_btn = session.find(Selector(".next-page", type="exists"))
            return next_btn
        except:
            return False
    
    def random_delay(self):
        delay = random.randint(3, 8)
        print(f"⏳ 随机等待 {delay} 秒")
        time.sleep(delay)
    
    def send_single_review(self, review):
        try:
            start_time = time.time()
            response = requests.post(
                self.api_url,
                json=review,
                headers={'Content-Type': 'application/json'},
                timeout=10
            )
            elapsed = time.time() - start_time
            
            response.raise_for_status()
            result = response.json()
            self.success_count += 1
            print(f"✅ 推送成功，评价ID: {result.get('review_id')}, 耗时: {elapsed:.2f}秒")
            return True
        except Exception as e:
            print(f"❌ 推送失败: {e}")
            return False
    
    def send_to_api(self, reviews):
        print(f"📤 准备发送 {len(reviews)} 条评价到 API")
        
        for review in reviews:
            if not self.send_single_review(review):
                time.sleep(random.randint(1, 3))
    
    def should_crawl(self):
        if not self.last_crawl_time:
            return True
        
        elapsed = (datetime.now() - self.last_crawl_time).total_seconds()
        return elapsed >= self.min_interval
    
    def run(self, test_mode=False):
        if not self.should_crawl() and not test_mode:
            elapsed = (datetime.now() - self.last_crawl_time).total_seconds() / 60
            print(f"⏳ 距离上次抓取仅 {elapsed:.1f} 分钟，跳过本次")
            return
        
        print("🚀 开始抓取大众点评评价...")
        start_time = time.time()
        
        reviews = self.crawl_reviews()
        
        elapsed = time.time() - start_time
        print(f"📊 抓取完成！共抓取 {self.crawl_count} 条，成功推送 {self.success_count} 条，耗时 {elapsed:.2f}秒")
        
        if reviews and not test_mode:
            self.last_crawl_time = datetime.now()
            next_interval = random.randint(self.min_interval, self.max_interval)
            print(f"⏰ 下次抓取将在 {next_interval/60:.0f} 分钟后进行")
    
    def scheduled_run(self):
        while True:
            self.run()
            interval = random.randint(self.min_interval, self.max_interval)
            time.sleep(interval)

if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="大众点评评价采集器")
    parser.add_argument("--url", default="https://www.dianping.com/shop/review_all", help="大众点评门店评价页面URL")
    parser.add_argument("--api", default="http://localhost:8080/receive_review", help="FastAPI接口地址")
    parser.add_argument("--test", action="store_true", help="测试模式，立即执行")
    parser.add_argument("--mode", default="scheduled", choices=["scheduled", "continuous"], help="运行模式")
    
    args = parser.parse_args()
    
    spider = DianpingReviewSpider(args.url, args.api)
    
    if args.test:
        spider.run(test_mode=True)
    elif args.mode == "continuous":
        print("🔄 连续采集模式启动")
        spider.scheduled_run()
    else:
        spider.run()