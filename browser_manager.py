import os
import json
import time
from datetime import datetime
from pathlib import Path
from playwright.sync_api import sync_playwright

from log_setup import setup_logging

logger = setup_logging("browser")


class BrowserManager:
    def __init__(self):
        self.sessions_dir = "./sessions"
        self.playwright = None
        self.context = None
        self.page = None

    def get_session_path(self, shop_id):
        return os.path.join(self.sessions_dir, shop_id)

    def init_browser(self, shop_id, headless=False):
        session_path = self.get_session_path(shop_id)
        Path(session_path).mkdir(parents=True, exist_ok=True)

        self.playwright = sync_playwright().start()
        self.context = self.playwright.chromium.launch_persistent_context(
            user_data_dir=session_path,
            headless=headless,
            args=[
                "--start-maximized",
                "--disable-blink-features=AutomationControlled",
                "--disable-web-security",
                "--disable-features=VizDisplayCompositor"
            ],
            viewport=None
        )
        self.page = self.context.new_page()
        logger.info(f"✅ 浏览器已启动，Session路径: {session_path}")

    def close_browser(self):
        if self.context:
            self.context.close()
        if self.playwright:
            self.playwright.stop()
        logger.info("✅ 浏览器已关闭")

    def save_session_info(self, shop_id):
        session_path = self.get_session_path(shop_id)
        info = {
            "shop_id": shop_id,
            "created_at": datetime.now().isoformat(),
            "last_used": datetime.now().isoformat(),
            "domains": ["dianping.com", "xiaohongshu.com", "meituan.com"]
        }

        info_path = os.path.join(session_path, "session_info.json")
        with open(info_path, 'w', encoding='utf-8') as f:
            json.dump(info, f, indent=2)
        logger.info(f"✅ Session信息已保存: {info_path}")

    def load_session_info(self, shop_id):
        info_path = os.path.join(self.get_session_path(shop_id), "session_info.json")
        if os.path.exists(info_path):
            with open(info_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        return None

    def wait_for_login(self, success_keywords, timeout_minutes=5):
        """等待人工完成登录（URL 出现任一成功关键词即认为成功）。"""
        deadline = time.time() + timeout_minutes * 60
        while time.time() < deadline:
            current_url = self.page.url
            if any(kw in current_url for kw in success_keywords):
                return True
            time.sleep(2)
        return False

    def login_dianping(self):
        self.page.goto("https://account.meituan.com/login")
        logger.info("📋 请在浏览器中手动完成大众点评/美团登录（5分钟超时）...")
        if self.wait_for_login(["shopadmin", "e.meituan.com"]):
            logger.info("✅ 大众点评登录成功")
            return True
        logger.warning("⏸️ 登录等待超时")
        return False

    def login_xiaohongshu(self):
        self.page.goto("https://www.xiaohongshu.com/login")
        logger.info("📋 请在浏览器中手动完成小红书登录（5分钟超时）...")
        if self.wait_for_login(["creator.xiaohongshu.com", "xiaohongshu.com/explore"]):
            logger.info("✅ 小红书登录成功")
            return True
        logger.warning("⏸️ 登录等待超时")
        return False

    def run_manual_login(self, shop_id):
        logger.info(f"🚀 开始为店铺 {shop_id} 进行首次登录...")
        self.init_browser(shop_id, headless=False)

        try:
            print("\n--- 登录大众点评 ---")
            self.login_dianping()
            print("\n--- 登录小红书 ---")
            self.login_xiaohongshu()

            self.save_session_info(shop_id)
            print("\n🎉 所有账号登录完成！Session已保存")
        finally:
            self.close_browser()

    def run_silent_login(self, shop_id):
        logger.info(f"🚀 尝试为店铺 {shop_id} 进行静默登录...")

        if not self.load_session_info(shop_id):
            logger.error("❌ 未找到Session信息，请先执行首次登录")
            return False

        self.init_browser(shop_id, headless=False)
        try:
            self.page.goto("https://e.meituan.com/shopadmin/review", wait_until="domcontentloaded")
            time.sleep(3)

            if "login" in self.page.url.lower():
                logger.error("❌ Session已过期，需要重新登录")
                return False

            logger.info("✅ 静默登录成功！")
            return True
        except Exception as e:
            logger.error(f"❌ 静默登录失败: {e}")
            return False
        finally:
            self.close_browser()


def setup_new_shop(shop_id):
    manager = BrowserManager()
    manager.run_manual_login(shop_id)


def test_silent_login(shop_id):
    manager = BrowserManager()
    manager.run_silent_login(shop_id)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="浏览器Session管理器")
    parser.add_argument("--shop-id", required=True, help="店铺ID")
    parser.add_argument("--mode", choices=["setup", "test"], default="setup", help="操作模式")

    args = parser.parse_args()

    if args.mode == "setup":
        setup_new_shop(args.shop_id)
    elif args.mode == "test":
        test_silent_login(args.shop_id)
