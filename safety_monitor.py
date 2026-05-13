import os
import json
import time
from datetime import datetime, timedelta
from collections import defaultdict

class SafetyMonitor:
    def __init__(self):
        self.brand_config = self.load_brand_config()
        self.post_timestamps = defaultdict(list)
        self.blocked_tasks = set()
    
    def load_brand_config(self):
        config_path = "./config/brand_identity.json"
        if os.path.exists(config_path):
            with open(config_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {}
    
    def check_sensitive_words(self, text):
        sensitive_words = self.brand_config.get("safety_rules", {}).get("sensitive_words", [])
        for word in sensitive_words:
            if word in text:
                print(f"⚠️ 检测到敏感词: {word}")
                return True, word
        return False, None
    
    def check_rate_limit(self, shop_id):
        max_posts = self.brand_config.get("safety_rules", {}).get("max_posts_per_hour", 5)
        now = datetime.now()
        one_hour_ago = now - timedelta(hours=1)
        
        timestamps = [t for t in self.post_timestamps[shop_id] if t >= one_hour_ago]
        
        if len(timestamps) >= max_posts:
            wait_time = (one_hour_ago + timedelta(hours=1) - now).seconds
            print(f"⚠️ 店铺 {shop_id} 已达到每小时发布上限 ({max_posts}次)，需要等待 {wait_time}秒")
            return True, wait_time
        
        return False, 0
    
    def record_post(self, shop_id):
        self.post_timestamps[shop_id].append(datetime.now())
        
        one_hour_ago = datetime.now() - timedelta(hours=1)
        self.post_timestamps[shop_id] = [
            t for t in self.post_timestamps[shop_id] if t >= one_hour_ago
        ]
    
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
        
        if errors:
            return False, errors
        
        return True, []
    
    def block_task(self, task_id, reason):
        self.blocked_tasks.add(task_id)
        print(f"🔒 任务 {task_id} 已被封锁: {reason}")
    
    def is_blocked(self, task_id):
        return task_id in self.blocked_tasks
    
    def release_blocked(self, task_id):
        self.blocked_tasks.discard(task_id)
        print(f"🔓 任务 {task_id} 已解除封锁")
    
    def run(self):
        print("🔒 安全监控系统启动")
        print(f"📋 敏感词库: {self.brand_config.get('safety_rules', {}).get('sensitive_words', [])}")
        print(f"📊 频率限制: 每小时最多 {self.brand_config.get('safety_rules', {}).get('max_posts_per_hour', 5)} 次")
        
        while True:
            time.sleep(60)
            
            now = datetime.now()
            one_hour_ago = now - timedelta(hours=1)
            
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
    print(f"测试任务验证结果: {'通过' if valid else '失败'}")
    if errors:
        for error in errors:
            print(f"  - {error}")
    
    monitor.run()