import os
import json
from datetime import datetime
from pathlib import Path
from playwright.sync_api import sync_playwright, BrowserContext, Page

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
        
        print(f"✅ 浏览器已启动，Session路径: {session_path}")
    
    def close_browser(self):
        if self.context:
            self.context.close()
        if self.playwright:
            self.playwright.stop()
        print("✅ 浏览器已关闭")
    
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
        print(f"✅ Session信息已保存: {info_path}")
    
    def load_session_info(self, shop_id):
        info_path = os.path.join(self.get_session_path(shop_id), "session_info.json")
        if os.path.exists(info_path):
            with open(info_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        return None
    
    def login_dianping(self, username=None, password=None):
        self.page.goto("https://account.meituan.com/login")
        print("📋 请手动完成大众点评登录...")
        
        try:
            while True:
                current_url = self.page.url
                if "shopadmin" in current_url or "e.meituan.com" in current_url:
                    print("✅ 大众点评登录成功")
                    break
                time.sleep(2)
        except KeyboardInterrupt:
            print("⏸️ 登录流程已中断")
    
    def login_xiaohongshu(self):
        self.page.goto("https://www.xiaohongshu.com/login")
        print("📋 请手动完成小红书登录...")
        
        try:
            while True:
                current_url = self.page.url
                if "creator.xiaohongshu.com" in current_url or "xiaohongshu.com/explore" in current_url:
                    print("✅ 小红书登录成功")
                    break
                time.sleep(2)
        except KeyboardInterrupt:
            print("⏸️ 登录流程已中断")
    
    def run_manual_login(self, shop_id):
        print(f"🚀 开始为店铺 {shop_id} 进行首次登录...")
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
        print(f"🚀 尝试为店铺 {shop_id} 进行静默登录...")
        
        session_info = self.load_session_info(shop_id)
        if not session_info:
            print("❌ 未找到Session信息，请先执行首次登录")
            return False
        
        self.init_browser(shop_id, headless=False)
        
        try:
            self.page.goto("https://e.meituan.com/shopadmin/review")
            time.sleep(3)
            
            if "login" in self.page.url.lower():
                print("❌ Session已过期，需要重新登录")
                return False
            
            print("✅ 静默登录成功！")
            return True
        
        except Exception as e:
            print(f"❌ 静默登录失败: {e}")
            return False

    def get_page(self):
        return self.page

    def get_context(self):
        return self.context

def setup_new_shop(shop_id):
    manager = BrowserManager()
    manager.run_manual_login(shop_id)

def test_silent_login(shop_id):
    manager = BrowserManager()
    success = manager.run_silent_login(shop_id)
    if success:
        input("按回车键关闭浏览器...")
        manager.close_browser()

if __name__ == "__main__":
    import argparse
    import time
    
    parser = argparse.ArgumentParser(description="浏览器Session管理器")
    parser.add_argument("--shop-id", required=True, help="店铺ID")
    parser.add_argument("--mode", choices=["setup", "test"], default="setup", help="操作模式")
    
    args = parser.parse_args()
    
    if args.mode == "setup":
        setup_new_shop(args.shop_id)
    elif args.mode == "test":
        test_silent_login(args.shop_id)