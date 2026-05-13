import os
import time
import json
import requests
import random
import math
from datetime import datetime
from playwright.sync_api import sync_playwright
from pathlib import Path

class ExecutionSkill:
    def __init__(self, api_url="http://localhost:8000"):
        self.api_url = api_url
        self.browser = None
        self.context = None
        self.page = None
        self.user_data_dir = "./playwright_data"
        self.last_task_time = None
        self.suspended_shops = set()
    
    def normal_random_delay(self, mean=5, std=3):
        delay = random.normalvariate(mean, std)
        return max(2, min(15, delay))
    
    def human_delay(self):
        delay = self.normal_random_delay()
        print(f"⏳ 模拟人类操作延迟 {delay:.1f}秒")
        time.sleep(delay)
    
    def check_anti_crawl(self, page):
        try:
            page_content = page.content().lower()
            if any(keyword in page_content for keyword in ["访问频繁", "验证码", "验证", "安全验证", "请稍后再试"]):
                print("⚠️ 检测到反爬机制，任务挂起")
                return True
        except:
            pass
        return False
    
    def suspend_shop(self, shop_id, reason):
        self.suspended_shops.add(shop_id)
        print(f"🔒 店铺 {shop_id} 已挂起，原因: {reason}")
        
        try:
            requests.post(
                f"{self.api_url}/notify_suspended",
                json={
                    "shop_id": shop_id,
                    "reason": reason,
                    "timestamp": datetime.now().isoformat()
                },
                timeout=5
            )
        except Exception as e:
            print(f"❌ 发送挂起通知失败: {e}")
    
    def init_browser(self, shop_id):
        user_data_path = Path(f"{self.user_data_dir}/{shop_id}")
        user_data_path.mkdir(parents=True, exist_ok=True)
        
        print(f"📂 使用 Session 目录: {user_data_path}")
        
        try:
            playwright = sync_playwright().start()
            self.browser = playwright.chromium.launch_persistent_context(
                user_data_dir=str(user_data_path),
                headless=False,
                channel="chrome",
                args=[
                    "--start-maximized",
                    "--disable-blink-features=AutomationControlled",
                    "--disable-web-security",
                    "--disable-features=VizDisplayCompositor"
                ],
                viewport=None
            )
            self.page = self.browser.new_page()
            print("✅ 浏览器启动成功")
        except Exception as e:
            print(f"⚠️ 浏览器启动失败，使用模拟模式: {e}")
            self.browser = None
            self.page = None
    
    def close_browser(self):
        if self.browser:
            self.browser.close()
        self.browser = None
        self.context = None
        self.page = None
    
    def fetch_tasks(self, shop_id=None):
        url = f"{self.api_url}/fetch_tasks"
        params = {}
        if shop_id:
            params["shop_id"] = shop_id
        
        try:
            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            print(f"❌ 获取任务失败: {e}")
            return {"count": 0, "tasks": []}
    
    def update_task_status(self, task_id, status, result="", error_message=""):
        url = f"{self.api_url}/update_task_status/{task_id}"
        try:
            response = requests.post(url, json={
                "status": status,
                "result": result,
                "error_message": error_message
            }, timeout=10)
            response.raise_for_status()
            print(f"✅ 任务 {task_id} 状态已更新为 {status}")
            return True
        except Exception as e:
            print(f"❌ 更新任务状态失败: {e}")
            return False
    
    def execute_xiaohongshu_task(self, task):
        print(f"🚀 执行小红书任务: {task['task_id']}")
        
        try:
            self.page.goto("https://creator.xiaohongshu.com/publish/note")
            self.human_delay()
            
            if self.check_anti_crawl(self.page):
                self.suspend_shop(task["shop_id"], "小红书检测到异常访问")
                self.update_task_status(task["task_id"], "failed", error_message="触发反爬机制")
                return False
            
            upload_button = self.page.wait_for_selector("//button[contains(text(),'上传图片')]")
            upload_button.click()
            self.human_delay()
            
            if task["payload"].get("image_path"):
                file_input = self.page.wait_for_selector('input[type="file"]', state="visible")
                file_input.set_input_files(task["payload"]["image_path"])
                print(f"📤 已上传图片: {task['payload']['image_path']}")
                self.human_delay()
            
            title_input = self.page.wait_for_selector('input[name="title"]')
            title_input.fill(task["payload"]["title"])
            print(f"✍️ 已填入标题: {task['payload']['title']}")
            self.human_delay()
            
            content_input = self.page.wait_for_selector('textarea[name="content"]')
            content_input.fill(task["payload"]["content"])
            print(f"📝 已填入正文")
            self.human_delay()
            
            hashtags = task["payload"].get("hashtags", [])
            if hashtags:
                hashtag_input = self.page.wait_for_selector('input[name="hashtags"]')
                for tag in hashtags:
                    hashtag_input.fill(tag)
                    self.page.keyboard.press("Enter")
                    time.sleep(self.normal_random_delay(1, 0.5))
                print(f"🏷️ 已填入标签: {hashtags}")
            
            save_button = self.page.wait_for_selector("//button[contains(text(),'保存草稿')]")
            save_button.click()
            self.human_delay()
            
            self.update_task_status(task["task_id"], "completed", "已保存到草稿箱")
            print("✅ 任务已完成，已保存到草稿箱")
            return True
            
        except Exception as e:
            print(f"❌ 执行小红书任务失败: {e}")
            self.update_task_status(task["task_id"], "failed", error_message=str(e))
            return False
    
    def execute_apology_task(self, task):
        print(f"🙏 执行差评回复任务: {task['task_id']}")
        
        try:
            self.page.goto("https://e.meituan.com/shopadmin/review")
            self.human_delay()
            
            if self.check_anti_crawl(self.page):
                self.suspend_shop(task["shop_id"], "大众点评检测到异常访问")
                self.update_task_status(task["task_id"], "failed", error_message="触发反爬机制")
                return False
            
            unreplied_tab = self.page.wait_for_selector("//a[contains(text(),'未回复')]")
            unreplied_tab.click()
            self.human_delay()
            
            review_items = self.page.query_selector_all(".review-item")
            for item in review_items:
                content = item.query_selector(".review-content")
                if content and task["payload"]["content"][:30] in content.text_content():
                    reply_btn = item.query_selector(".reply-btn")
                    if reply_btn:
                        reply_btn.click()
                        self.human_delay()
                        
                        reply_input = item.query_selector(".reply-input")
                        if reply_input:
                            reply_input.fill(task["payload"]["content"])
                            self.human_delay()
                            
                            send_btn = item.query_selector(".send-reply-btn")
                            if send_btn:
                                send_btn.click()
                                self.human_delay()
                                self.update_task_status(task["task_id"], "completed", "已回复差评")
                                print("✅ 差评回复已发送")
                        break
            
            return True
        except Exception as e:
            print(f"❌ 执行差评回复任务失败: {e}")
            self.update_task_status(task["task_id"], "failed", error_message=str(e))
            return False
    
    def execute_task(self, task):
        task_type = task.get("task_type")
        
        if task_type == "xiaohongshu":
            return self.execute_xiaohongshu_task(task)
        elif task_type == "apology":
            return self.execute_apology_task(task)
        else:
            print(f"❌ 未知任务类型: {task_type}")
            return False
    
    def run(self):
        print("🚀 OpenClaw 执行引擎启动")
        print(f"⏰ 任务轮询间隔: 60秒")
        print(f"📡 后端地址: {self.api_url}")
        
        try:
            while True:
                current_time = datetime.now()
                print(f"\n🕐 {current_time.strftime('%Y-%m-%d %H:%M:%S')} - 检查任务...")
                
                tasks = self.fetch_tasks()
                
                if tasks["count"] > 0:
                    print(f"📋 发现 {tasks['count']} 个待执行任务")
                    
                    for task in tasks["tasks"]:
                        if task["shop_id"] in self.suspended_shops:
                            print(f"⏭️ 跳过挂起店铺 {task['shop_id']} 的任务")
                            continue
                            
                        print(f"\n--- 任务 {task['task_id']} ---")
                        print(f"类型: {task['task_type']}")
                        print(f"店铺: {task['shop_id']}")
                        print(f"标题: {task['payload']['title'][:30]}...")
                        
                        self.init_browser(task["shop_id"])
                        try:
                            self.execute_task(task)
                        finally:
                            self.close_browser()
                            
                        self.human_delay()
                else:
                    print("📭 暂无待执行任务")
                
                time.sleep(60)
                
        except KeyboardInterrupt:
            print("\n👋 执行引擎已停止")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="OpenClaw 执行引擎")
    parser.add_argument("--api", default="http://localhost:8000", help="后端API地址")
    args = parser.parse_args()
    
    skill = ExecutionSkill(api_url=args.api)
    skill.run()