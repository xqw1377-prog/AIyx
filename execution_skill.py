import os
import time
import random
import requests
from datetime import datetime
from pathlib import Path
from playwright.sync_api import sync_playwright
from log_setup import setup_logging

logger = setup_logging("executor")

# 真实页面与配置中的选择器可能随平台改版变化，按候选列表依次尝试
XHS_SELECTORS = {
    "title": [
        'input[placeholder*="填写标题"]',
        'input[name="title"]',
        '.d-title input[type="text"]',
        'input[autocomplete="off"][maxlength="20"]',
    ],
    "content": [
        'div[contenteditable="true"]',
        '.ql-editor',
        'textarea[name="content"]',
        '#post-textarea',
    ],
    "file": ['input[type="file"]'],
    "save_draft": [
        '//div[contains(text(),"存草稿")]',
        '//button[contains(text(),"存草稿")]',
        '//div[contains(text(),"保存草稿")]',
        '//button[contains(text(),"保存草稿")]',
    ],
}

MEITUAN_SELECTORS = {
    "unreplied_tab": ['//a[contains(text(),"未回复")]', '//div[contains(text(),"未回复")]'],
    "review_item": ['.review-item', '[class*="review-item"]'],
    "reply_button": ['.reply-btn', '//div[contains(text(),"回复")]'],
    "reply_input": ['.reply-input', 'textarea', 'div[contenteditable="true"]'],
    "send_button": ['.send-reply-btn', '//div[contains(text(),"发送")]', '//button[contains(text(),"发送")]'],
}


class ExecutionSkill:
    def __init__(self, api_url=None):
        self.api_url = api_url or os.getenv("FASTAPI_URL", "http://localhost:8081")
        self.browser = None
        self.page = None
        self.playwright = None
        self.current_shop = None
        self.user_data_dir = "./playwright_data"

    # ---------- 基础工具 ----------

    def normal_random_delay(self, mean=5, std=3):
        delay = random.normalvariate(mean, std)
        return max(2, min(15, delay))

    def human_delay(self):
        delay = self.normal_random_delay()
        logger.info(f"⏳ 模拟人类操作延迟 {delay:.1f}秒")
        time.sleep(delay)

    def resolve_selector(self, candidates, timeout=8000, state="visible"):
        """按候选列表依次尝试定位元素，全部失败返回 None。"""
        for selector in candidates:
            try:
                el = self.page.wait_for_selector(selector, timeout=timeout, state=state)
                if el:
                    logger.info(f"🎯 命中选择器: {selector}")
                    return el
            except Exception:
                continue
        return None

    def audit(self, shop_id, action, task_id, status, screenshot_path=None, error_message=None):
        try:
            requests.post(f"{self.api_url}/audit_log", json={
                "shop_id": shop_id, "action": action, "task_id": task_id,
                "status": status, "screenshot_path": screenshot_path,
                "error_message": error_message,
            }, timeout=5)
        except Exception as e:
            logger.warning(f"审计上报失败: {e}")

    def take_screenshot(self, shop_id, task_id, stage):
        try:
            path = Path(f"./storage/audit/shop_{shop_id}/{datetime.now().strftime('%Y%m%d')}")
            path.mkdir(parents=True, exist_ok=True)
            filepath = str(path / f"task_{task_id}_{stage}_{int(time.time())}.png")
            self.page.screenshot(path=filepath, full_page=False)
            logger.info(f"📸 截图已保存: {filepath}")
            return filepath
        except Exception as e:
            logger.warning(f"截图失败: {e}")
            return None

    # ---------- 后端交互 ----------

    def fetch_tasks(self, shop_id=None):
        params = {"shop_id": shop_id} if shop_id else {}
        try:
            response = requests.get(f"{self.api_url}/fetch_tasks", params=params, timeout=10)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"❌ 获取任务失败: {e}")
            return {"count": 0, "tasks": []}

    def update_task_status(self, task_id, status, result="", error_message=""):
        try:
            response = requests.post(f"{self.api_url}/update_task_status/{task_id}", json={
                "status": status, "result": result, "error_message": error_message
            }, timeout=10)
            response.raise_for_status()
            logger.info(f"✅ 任务 {task_id} 状态已更新为 {status}")
            return True
        except Exception as e:
            logger.error(f"❌ 更新任务状态失败: {e}")
            return False

    def suspend_shop(self, shop_id, reason):
        logger.warning(f"🔒 店铺 {shop_id} 已挂起，原因: {reason}")
        try:
            requests.post(f"{self.api_url}/notify_suspended", json={
                "shop_id": shop_id, "reason": reason,
                "timestamp": datetime.now().isoformat()
            }, timeout=5)
        except Exception as e:
            logger.error(f"❌ 发送挂起通知失败: {e}")

    # ---------- 浏览器管理 ----------

    def init_browser(self, shop_id):
        """同一店铺复用浏览器；启动失败返回 False，调用方必须中止任务。"""
        if self.browser and self.page and self.current_shop == shop_id:
            return True

        self.close_browser()

        user_data_path = Path(f"{self.user_data_dir}/{shop_id}")
        user_data_path.mkdir(parents=True, exist_ok=True)
        logger.info(f"📂 使用 Session 目录: {user_data_path}")

        try:
            self.playwright = sync_playwright().start()
            self.browser = self.playwright.chromium.launch_persistent_context(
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
            self.current_shop = shop_id
            logger.info("✅ 浏览器启动成功")
            return True
        except Exception as e:
            logger.error(f"❌ 浏览器启动失败: {e}")
            self.browser = None
            self.page = None
            self.current_shop = None
            return False

    def close_browser(self):
        for attr in ("browser", "playwright"):
            obj = getattr(self, attr, None)
            if obj:
                try:
                    obj.close()
                except Exception:
                    pass
        self.browser = None
        self.page = None
        self.playwright = None
        self.current_shop = None

    def check_anti_crawl(self):
        try:
            content = self.page.content().lower()
            if any(kw in content for kw in ["访问频繁", "验证码", "安全验证", "请稍后再试"]):
                logger.warning("⚠️ 检测到反爬机制")
                return True
        except Exception:
            pass
        return False

    # ---------- 任务执行 ----------

    def execute_xiaohongshu_task(self, task):
        shop_id = task["shop_id"]
        task_id = task["task_id"]
        logger.info(f"🚀 执行小红书任务: {task_id}")

        try:
            self.page.goto("https://creator.xiaohongshu.com/publish/note", wait_until="domcontentloaded")
            self.human_delay()

            if self.check_anti_crawl():
                self.suspend_shop(shop_id, "小红书检测到异常访问")
                self.update_task_status(task_id, "failed", error_message="触发反爬机制")
                self.audit(shop_id, "xiaohongshu", task_id, "failed", error_message="触发反爬机制")
                return False

            # 未登录时引导人工扫码，Session 恢复后继续
            if "login" in self.page.url.lower():
                shot = self.take_screenshot(shop_id, task_id, "need_login")
                self.audit(shop_id, "xiaohongshu", task_id, "need_login", screenshot_path=shot,
                           error_message="Session过期，等待人工重新登录")
                logger.error("❌ 小红书 Session 已过期，请运行 browser_manager.py --mode setup 重新登录")
                self.update_task_status(task_id, "failed", error_message="小红书登录态过期")
                return False

            payload = task["payload"]

            # 图片：真实页面存在隐藏的 input[type=file]，无需先点"上传图片"Tab
            if payload.get("image_path") and os.path.exists(payload["image_path"]):
                file_input = self.resolve_selector(XHS_SELECTORS["file"], timeout=5000, state="attached")
                if file_input:
                    file_input.set_input_files(payload["image_path"])
                    logger.info(f"📤 已上传图片: {payload['image_path']}")
                    time.sleep(3)

            title_input = self.resolve_selector(XHS_SELECTORS["title"])
            if not title_input:
                shot = self.take_screenshot(shop_id, task_id, "no_title_input")
                raise RuntimeError(f"未找到标题输入框，候选: {XHS_SELECTORS['title']}（截图: {shot}）")
            title_input.fill(payload["title"][:20])
            logger.info(f"✍️ 已填入标题: {payload['title'][:20]}")
            self.human_delay()

            content_input = self.resolve_selector(XHS_SELECTORS["content"])
            if not content_input:
                shot = self.take_screenshot(shop_id, task_id, "no_content_input")
                raise RuntimeError(f"未找到正文输入框（截图: {shot}）")

            # 真实发布页没有独立标签输入框，标签直接拼进正文
            hashtags = payload.get("hashtags", [])
            full_content = payload["content"]
            if hashtags:
                full_content = full_content.rstrip() + "\n\n" + " ".join(hashtags)
            content_input.fill(full_content)
            logger.info("📝 已填入正文（含标签）")
            self.human_delay()

            filled_shot = self.take_screenshot(shop_id, task_id, "filled")

            save_button = self.resolve_selector(XHS_SELECTORS["save_draft"])
            if not save_button:
                logger.warning("⚠️ 未找到「存草稿」按钮，内容已填入，保留页面供人工检查")
                self.audit(shop_id, "xiaohongshu", task_id, "manual_check", screenshot_path=filled_shot,
                           error_message="未找到存草稿按钮，需人工确认")
                self.update_task_status(task_id, "failed", error_message="未找到存草稿按钮，内容已填入页面待人工发布")
                return False

            save_button.click()
            time.sleep(3)
            saved_shot = self.take_screenshot(shop_id, task_id, "saved")

            self.update_task_status(task_id, "completed", "已保存到草稿箱")
            self.audit(shop_id, "xiaohongshu", task_id, "success", screenshot_path=saved_shot)
            logger.info("✅ 任务已完成，已保存到草稿箱")
            return True

        except Exception as e:
            logger.error(f"❌ 执行小红书任务失败: {e}")
            shot = self.take_screenshot(shop_id, task_id, "error")
            self.update_task_status(task_id, "failed", error_message=str(e)[:400])
            self.audit(shop_id, "xiaohongshu", task_id, "failed", screenshot_path=shot, error_message=str(e)[:400])
            return False

    def execute_apology_task(self, task):
        shop_id = task["shop_id"]
        task_id = task["task_id"]
        logger.info(f"🙏 执行差评回复任务: {task_id}")

        try:
            self.page.goto("https://e.meituan.com/shopadmin/review", wait_until="domcontentloaded")
            self.human_delay()

            if "login" in self.page.url.lower():
                logger.error("❌ 美团商家后台 Session 已过期，请运行 browser_manager.py --mode setup 重新登录")
                self.update_task_status(task_id, "failed", error_message="美团后台登录态过期")
                self.audit(shop_id, "apology", task_id, "failed", error_message="登录态过期")
                return False

            if self.check_anti_crawl():
                self.suspend_shop(shop_id, "美团后台检测到异常访问")
                self.update_task_status(task_id, "failed", error_message="触发反爬机制")
                self.audit(shop_id, "apology", task_id, "failed", error_message="触发反爬机制")
                return False

            tab = self.resolve_selector(MEITUAN_SELECTORS["unreplied_tab"])
            if tab:
                tab.click()
                self.human_delay()

            reply_snippet = task["payload"]["content"][:30]
            items = []
            for sel in MEITUAN_SELECTORS["review_item"]:
                items = self.page.query_selector_all(sel)
                if items:
                    break

            for item in items:
                content_el = item.query_selector(".review-content") or item.query_selector("[class*='content']")
                if content_el and reply_snippet in (content_el.text_content() or ""):
                    reply_btn = None
                    for sel in MEITUAN_SELECTORS["reply_button"]:
                        reply_btn = item.query_selector(sel)
                        if reply_btn:
                            break
                    if reply_btn:
                        reply_btn.click()
                        self.human_delay()

                        reply_input = None
                        for sel in MEITUAN_SELECTORS["reply_input"]:
                            reply_input = item.query_selector(sel) or self.page.query_selector(sel)
                            if reply_input:
                                break
                        if reply_input:
                            reply_input.fill(task["payload"]["content"])
                            self.human_delay()

                            send_btn = None
                            for sel in MEITUAN_SELECTORS["send_button"]:
                                send_btn = item.query_selector(sel) or self.page.query_selector(sel)
                                if send_btn:
                                    break
                            if send_btn:
                                send_btn.click()
                                time.sleep(2)
                                shot = self.take_screenshot(shop_id, task_id, "replied")
                                self.update_task_status(task_id, "completed", "已回复差评")
                                self.audit(shop_id, "apology", task_id, "success", screenshot_path=shot)
                                logger.info("✅ 差评回复已发送")
                                return True
                    break

            shot = self.take_screenshot(shop_id, task_id, "not_found")
            raise RuntimeError(f"未在未回复列表中找到目标评价（截图: {shot}），可能已被人工回复")

        except Exception as e:
            logger.error(f"❌ 执行差评回复任务失败: {e}")
            shot = self.take_screenshot(shop_id, task_id, "error")
            self.update_task_status(task_id, "failed", error_message=str(e)[:400])
            self.audit(shop_id, "apology", task_id, "failed", screenshot_path=shot, error_message=str(e)[:400])
            return False

    def execute_task(self, task):
        task_type = task.get("task_type")
        if task_type == "xiaohongshu":
            return self.execute_xiaohongshu_task(task)
        elif task_type == "apology":
            return self.execute_apology_task(task)
        logger.error(f"❌ 未知任务类型: {task_type}")
        return False

    def run(self):
        poll_seconds = int(os.getenv("EXEC_POLL_SECONDS", "60"))
        logger.info("🚀 OpenClaw 执行引擎启动")
        logger.info(f"⏰ 任务轮询间隔: {poll_seconds}秒")
        logger.info(f"📡 后端地址: {self.api_url}")

        consecutive_failures = 0
        try:
            while True:
                logger.info(f"\n🕐 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} - 检查任务...")
                tasks = self.fetch_tasks()

                if tasks["count"] > 0:
                    logger.info(f"📋 发现 {tasks['count']} 个待执行任务")
                    for task in tasks["tasks"]:
                        logger.info(f"\n--- 任务 {task['task_id']} (类型: {task['task_type']}, 店铺: {task['shop_id']}) ---")

                        # 浏览器启动失败必须中止任务并如实上报，绝不能带着 None page 继续执行
                        if not self.init_browser(task["shop_id"]):
                            error_msg = "浏览器启动失败（Chrome 未安装或被占用），任务中止"
                            logger.error(f"❌ {error_msg}")
                            self.update_task_status(task["task_id"], "failed", error_message=error_msg)
                            self.audit(task["shop_id"], task["task_type"], task["task_id"], "failed",
                                       error_message=error_msg)
                            time.sleep(30)
                            break

                        success = self.execute_task(task)
                        consecutive_failures = 0 if success else consecutive_failures + 1

                        # 连续失败 3 次说明环境异常，暂停轮询避免雪崩
                        if consecutive_failures >= 3:
                            logger.warning("⚠️ 连续 3 次执行失败，休眠 10 分钟后重试")
                            self.close_browser()
                            consecutive_failures = 0
                            time.sleep(600)
                            break

                        self.human_delay()
                else:
                    logger.info("📭 暂无待执行任务")

                time.sleep(poll_seconds)

        except KeyboardInterrupt:
            logger.info("\n👋 执行引擎已停止")
        finally:
            self.close_browser()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="OpenClaw 执行引擎")
    parser.add_argument("--api", default=None, help="后端API地址（默认取 FASTAPI_URL 环境变量）")
    args = parser.parse_args()

    skill = ExecutionSkill(api_url=args.api)
    skill.run()
