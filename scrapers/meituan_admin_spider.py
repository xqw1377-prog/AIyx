"""大众点评/美团商家后台评价采集器。

思路：复用 execution_skill 的 playwright_data/{shop_id} 登录态（由
browser_manager.py --mode setup 建立），直接抓 e.meituan.com 商家后台的
评价列表——比爬 C 端点评页（强反爬+登录墙）可靠得多。

注意：商家后台页面结构会改版，SELECTOR_CANDIDATES 提供多候选兜底；
上线前请先用 --once 模式人工核对抓取结果。
"""
import argparse
import os
import random
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright

from log_setup import setup_logging

logger = setup_logging("spider")

SELECTOR_CANDIDATES = {
    "review_item": ['.review-item', '[class*="review-item"]', '[class*="comment-item"]'],
    "user_name": ['.user-name', '[class*="user-name"]', '[class*="userName"]'],
    "content": ['.review-content', '[class*="review-content"]', '[class*="comment-content"]'],
    "rating": ['.star-score', '[class*="star-score"]', '[class*="score"]'],
    "review_time": ['.review-time', '[class*="review-time"]', '[class*="time"]'],
    "reply_mark": ['.reply-content', '[class*="reply"]'],
    "next_page": ['.next-page:not(.disabled)', 'a[class*="next"]:not([class*="disabled"])'],
}


class MeituanAdminSpider:
    def __init__(self, api_url=None, shop_id="zhangxiaocai"):
        self.api_url = api_url or os.getenv("FASTAPI_URL", "http://localhost:8081")
        self.shop_id = os.getenv("SHOP_ID", shop_id)
        self.user_data_dir = "./playwright_data"
        self.min_interval = int(os.getenv("SPIDER_MIN_INTERVAL", "900"))   # 15分钟
        self.max_interval = int(os.getenv("SPIDER_MAX_INTERVAL", "1800"))  # 30分钟

    def first_match(self, element, selector_key):
        for sel in SELECTOR_CANDIDATES[selector_key]:
            el = element.query_selector(sel)
            if el:
                return el
        return None

    def parse_rating(self, text):
        digits = "".join(ch for ch in (text or "") if ch.isdigit() or ch == ".")
        try:
            return float(digits)
        except ValueError:
            return 0.0

    def parse_time(self, text):
        text = (text or "").strip()
        try:
            if "分钟前" in text:
                return datetime.now() - timedelta(minutes=int(text.replace("分钟前", "") or 0))
            if "小时前" in text:
                return datetime.now() - timedelta(hours=int(text.replace("小时前", "") or 0))
            if "天前" in text:
                return datetime.now() - timedelta(days=int(text.replace("天前", "") or 0))
            if text:
                return datetime.strptime(text[:16], "%Y-%m-%d %H:%M")
        except (ValueError, TypeError):
            pass
        return None

    def send_review(self, review_data):
        try:
            response = requests.post(f"{self.api_url}/receive_review", json=review_data, timeout=10)
            response.raise_for_status()
            result = response.json()
            status = result.get("status")
            logger.info(f"{'✅ 推送成功' if status == 'success' else '⏭️ 重复评价已跳过'} "
                        f"(review_id={result.get('review_id')})")
            return True
        except Exception as e:
            logger.error(f"❌ 推送失败: {e}")
            return False

    def crawl_once(self, playwright):
        user_data_path = Path(f"{self.user_data_dir}/{self.shop_id}")
        user_data_path.mkdir(parents=True, exist_ok=True)

        browser = playwright.chromium.launch_persistent_context(
            user_data_dir=str(user_data_path),
            headless=False,
            channel="chrome",
            args=["--start-maximized", "--disable-blink-features=AutomationControlled"],
            viewport=None,
        )
        page = browser.new_page()
        pushed = 0
        try:
            page.goto("https://e.meituan.com/shopadmin/review", wait_until="domcontentloaded")
            time.sleep(5)

            if "login" in page.url.lower():
                logger.error("❌ 商家后台未登录。请先运行: python browser_manager.py --shop-id %s --mode setup",
                             self.shop_id)
                return pushed

            page_content = page.content()
            if any(kw in page_content for kw in ["访问频繁", "验证码", "安全验证"]):
                logger.warning("⚠️ 触发反爬，本次放弃（服务端会自动熔断该店铺）")
                try:
                    requests.post(f"{self.api_url}/notify_suspended", json={
                        "shop_id": self.shop_id, "reason": "商家后台触发反爬验证"
                    }, timeout=5)
                except Exception:
                    pass
                return pushed

            last_week = datetime.now() - timedelta(days=7)
            page_num = 1
            while True:
                items = []
                for sel in SELECTOR_CANDIDATES["review_item"]:
                    items = page.query_selector_all(sel)
                    if items:
                        break

                if not items:
                    logger.info(f"📭 第 {page_num} 页未解析到评价（选择器可能需更新）")
                    break

                for item in items:
                    content_el = self.first_match(item, "content")
                    content = (content_el.text_content() or "").strip() if content_el else ""
                    if not content:
                        continue

                    rating_el = self.first_match(item, "rating")
                    rating = self.parse_rating(rating_el.get_attribute("title") or rating_el.text_content()
                                               ) if rating_el else 0.0

                    user_el = self.first_match(item, "user_name")
                    customer_name = (user_el.text_content() or "").strip() if user_el else "匿名顾客"

                    time_el = self.first_match(item, "review_time")
                    review_time = self.parse_time(time_el.text_content() if time_el else "")

                    if review_time and review_time < last_week:
                        logger.info("⏰ 评价已超过一周，停止翻页")
                        return pushed

                    images = [img.get_attribute("src") for img in item.query_selector_all("img")
                              if img.get_attribute("src") and "avatar" not in (img.get_attribute("src") or "")]

                    review_data = {
                        "shop_id": self.shop_id,
                        "platform": "大众点评",
                        "customer_name": customer_name,
                        "rating": rating,
                        "content": content,
                        "review_time": review_time.isoformat() if review_time else "",
                        "image_urls": images[:3],
                        "is_replied": bool(self.first_match(item, "reply_mark")),
                        "tags": [],
                        "crawl_time": datetime.now().isoformat()
                    }
                    if self.send_review(review_data):
                        pushed += 1

                next_btn = None
                for sel in SELECTOR_CANDIDATES["next_page"]:
                    next_btn = page.query_selector(sel)
                    if next_btn:
                        break
                if not next_btn:
                    break

                next_btn.click()
                page_num += 1
                delay = random.randint(3, 8)
                logger.info(f"⏳ 翻到第 {page_num} 页，随机等待 {delay} 秒")
                time.sleep(delay)

            return pushed
        finally:
            browser.close()

    def run(self, once=False):
        while True:
            logger.info("🚀 开始抓取商家后台评价...")
            start_time = time.time()
            try:
                with sync_playwright() as playwright:
                    pushed = self.crawl_once(playwright)
                logger.info(f"📊 抓取完成，推送 {pushed} 条，耗时 {time.time() - start_time:.1f}秒")
            except Exception as e:
                logger.error(f"❌ 抓取失败: {e}")

            if once:
                return

            interval = random.randint(self.min_interval, self.max_interval)
            logger.info(f"⏰ 下次抓取将在 {interval / 60:.0f} 分钟后进行")
            time.sleep(interval)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="大众点评/美团商家后台评价采集器")
    parser.add_argument("--api", default=None, help="后端API地址（默认取 FASTAPI_URL）")
    parser.add_argument("--shop-id", default=None, help="店铺ID（默认取 SHOP_ID）")
    parser.add_argument("--once", action="store_true", help="只抓取一次（用于上线前验证）")
    args = parser.parse_args()

    spider = MeituanAdminSpider(api_url=args.api, shop_id=args.shop_id or "zhangxiaocai")
    spider.run(once=args.once)
