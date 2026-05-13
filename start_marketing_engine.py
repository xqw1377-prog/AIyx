import os
import sys
import time
import signal
import multiprocessing
from datetime import datetime

MODULES = [
    {
        "name": "FastAPI",
        "script": "main.py",
        "env": {"FASTAPI_PORT": "8081"},
        "color": "\033[92m",
        "restart_delay": 60
    },
    {
        "name": "Scrapling",
        "script": "scrapers/test_spider.py",
        "args": ["--mode", "continuous"],
        "color": "\033[94m",
        "restart_delay": 60
    },
    {
        "name": "VisionWatcher",
        "script": "vision_watcher.py",
        "color": "\033[96m",
        "restart_delay": 60
    },
    {
        "name": "OpenClaw",
        "script": "execution_skill.py",
        "args": ["--api", "http://localhost:8081"],
        "color": "\033[93m",
        "restart_delay": 60
    },
    {
        "name": "SafetyMonitor",
        "script": "safety_monitor.py",
        "color": "\033[95m",
        "restart_delay": 60
    },
    {
        "name": "Notification",
        "script": "notification_engine.py",
        "color": "\033[91m",
        "restart_delay": 60
    },
    {
        "name": "Analytics",
        "script": "analytics_engine.py",
        "color": "\033[90m",
        "restart_delay": 60
    },
    {
        "name": "Audit",
        "script": "audit_engine.py",
        "color": "\033[36m",
        "restart_delay": 60
    },
    {
        "name": "CloudSync",
        "script": "cloud_sync.py",
        "color": "\033[94m",
        "restart_delay": 60
    }
]

RESET_COLOR = "\033[0m"

class ModuleProcess:
    def __init__(self, config):
        self.config = config
        self.process = None
        self.last_restart = 0
        self.crashed = False
    
    def start(self):
        env = os.environ.copy()
        if "env" in self.config:
            env.update(self.config["env"])
        
        args = [sys.executable, self.config["script"]]
        if "args" in self.config:
            args.extend(self.config["args"])
        
        self.process = multiprocessing.Process(
            target=self._run,
            args=(args, env),
            name=self.config["name"]
        )
        self.process.start()
        self.last_restart = time.time()
        self.crashed = False
        print(f"{self.config['color']}[{self.config['name']}] 已启动{RESET_COLOR}")
    
    def _run(self, args, env):
        os.environ.update(env)
        os.execv(args[0], args)
    
    def check(self):
        if self.process and not self.process.is_alive():
            if not self.crashed:
                print(f"\033[91m[{self.config['name']}] 进程崩溃！{RESET_COLOR}")
                self.crashed = True
            
            restart_delay = self.config.get("restart_delay", 60)
            if time.time() - self.last_restart >= restart_delay:
                print(f"{self.config['color']}[{self.config['name']}] 尝试重启...{RESET_COLOR}")
                self.start()
    
    def stop(self):
        if self.process and self.process.is_alive():
            self.process.terminate()
            self.process.join()
            print(f"\033[91m[{self.config['name']}] 已停止{RESET_COLOR}")

def main():
    print("🚀 张小菜·AI营销军团启动中...")
    print("=" * 60)
    
    modules = []
    for module_config in MODULES:
        module = ModuleProcess(module_config)
        module.start()
        modules.append(module)
    
    print("=" * 60)
    print("✅ 所有模块已启动！")
    print("按 Ctrl+C 停止所有服务")
    print("=" * 60)
    
    def signal_handler(signum, frame):
        print("\n⏹️ 收到停止信号，正在关闭所有模块...")
        for module in modules:
            module.stop()
        print("👋 营销引擎已关闭")
        sys.exit(0)
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    try:
        while True:
            for module in modules:
                module.check()
            time.sleep(5)
    except KeyboardInterrupt:
        signal_handler(None, None)

if __name__ == "__main__":
    multiprocessing.set_start_method('spawn')
    main()