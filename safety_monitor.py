import time
from datetime import datetime, timedelta
from collections import defaultdict

from brand_config import get_global_rules
from log_setup import setup_logging

logger = setup_logging("safety")


class SafetyMonitor:
    """安全策略校验：敏感词 + 每小时发布频率。

    注意：主链路的强制校验在 main.py 的 /fetch_tasks 内基于数据库完成（跨进程有效），
    本类作为独立进程运行时提供周期性清理与自检；也可作为库被其他模块复用。"""

    def __init__(self):
        self.post_timestamps = defaultdict(list)
        self.blocked_tasks = set()

    def check_sensitive_words(self, text):
        for word in get_global_rules().get("sensitive_words", []):
            if word in text:
                logger.warning(f"⚠️ 检测到敏感词: {word}")
                return True, word
        return False, None

    def check_rate_limit(self, shop_id):
        max_posts = get_global_rules().get("max_posts_per_hour", 5)
        now = datetime.now()
        one_hour_ago = now - timedelta(hours=1)

        timestamps = [t for t in self.post_timestamps[shop_id] if t >= one_hour_ago]
        self.post_timestamps[shop_id] = timestamps

        if len(timestamps) >= max_posts:
            wait_time = (timestamps[0] + timedelta(hours=1) - now).seconds
            logger.warning(f"⚠️ 店铺 {shop_id} 已达到每小时发布上限 ({max_posts}次)，需等待 {wait_time}秒")
            return True, wait_time
        return False, 0

    def record_post(self, shop_id):
        self.post_timestamps[shop_id].append(datetime.now())

    def validate_task(self, task):
        errors = []
        content = task.get("payload", {}).get("content", "")
        title = task.get("payload", {}).get("title", "")

        has_sensitive, word = self.check_sensitive_words(content + title)
        if has_sensitive:
            errors.append(f"敏感词检测: {word}")

        is_limited, wait_time = self.check_rate_limit(task.get("shop_id"))
        if is_limited:
            errors.append(f"频率限制: 需要等待 {wait_time}秒")

        return (len(errors) == 0), errors

    def block_task(self, task_id, reason):
        self.blocked_tasks.add(task_id)
        logger.warning(f"🔒 任务 {task_id} 已被封锁: {reason}")

    def is_blocked(self, task_id):
        return task_id in self.blocked_tasks

    def release_blocked(self, task_id):
        self.blocked_tasks.discard(task_id)
        logger.info(f"🔓 任务 {task_id} 已解除封锁")

    def run(self):
        rules = get_global_rules()
        logger.info("🔒 安全监控系统启动")
        logger.info(f"📋 敏感词库: {rules.get('sensitive_words', [])}")
        logger.info(f"📊 频率限制: 每小时最多 {rules.get('max_posts_per_hour', 5)} 次")

        while True:
            time.sleep(60)
            one_hour_ago = datetime.now() - timedelta(hours=1)
            for shop_id in list(self.post_timestamps.keys()):
                self.post_timestamps[shop_id] = [
                    t for t in self.post_timestamps[shop_id] if t >= one_hour_ago
                ]
                if not self.post_timestamps[shop_id]:
                    del self.post_timestamps[shop_id]


if __name__ == "__main__":
    monitor = SafetyMonitor()

    test_task = {
        "task_id": "test_1",
        "shop_id": "zhangxiaocai",
        "payload": {
            "title": "天呐！这家店真的绝了",
            "content": "姐妹们！今天发现了一家宝藏餐厅，真的绝绝子！"
        }
    }

    valid, errors = monitor.validate_task(test_task)
    logger.info(f"测试任务验证结果: {'通过' if valid else '失败'}")
    for error in errors:
        logger.info(f"  - {error}")

    monitor.run()
