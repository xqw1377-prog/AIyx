import os
import subprocess
import threading
import time
from datetime import datetime

import requests

from log_setup import setup_logging

logger = setup_logging("cloud")

RESTART_FLAG_DIR = "./restart_flags"
CLOUD_SYNC_TOKEN = os.getenv("CLOUD_SYNC_TOKEN", "")  # 留空则禁用远程重启
BASE_URL = os.getenv("BASE_URL", "http://localhost:8081")


class CloudSync:
    """内网穿透 + 远程运维。

    重启能力通过 restart_flags/ 目录实现：写一个以服务名命名的标记文件，
    start_marketing_engine.py 的守护循环检测到后重启对应模块。"""

    def __init__(self):
        self.tunnel_process = None
        self.public_url = None

    def start_tunnel(self, local_port=8081):
        logger.info("🌐 正在启动内网穿透...")
        try:
            self.tunnel_process = subprocess.Popen(
                ["npx", "localtunnel", "--port", str(local_port)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True
            )
        except Exception as e:
            logger.error(f"❌ 启动内网穿透失败: {e}")
            return None

        # localtunnel 持续运行，不能 communicate() 阻塞读；
        # 用子线程在超时窗口内逐行读取，抓到 "your url is" 即返回
        found = {"url": None}

        def reader():
            for line in self.tunnel_process.stdout:
                line = line.strip()
                if line:
                    logger.info(f"[localtunnel] {line}")
                if "your url is" in line.lower():
                    found["url"] = line.split("your url is")[-1].strip()
                    return

        thread = threading.Thread(target=reader, daemon=True)
        thread.start()
        thread.join(timeout=15)

        if found["url"]:
            self.public_url = found["url"]
            logger.info(f"✅ 内网穿透已启动: {self.public_url}")
        else:
            logger.warning("⚠️ 15秒内未获取到公网地址，localtunnel 可能仍在连接中")
        return self.public_url

    def stop_tunnel(self):
        if self.tunnel_process:
            self.tunnel_process.terminate()
            self.tunnel_process = None
        self.public_url = None
        logger.info("🛑 内网穿透已停止")

    def verify_token(self, token):
        if not CLOUD_SYNC_TOKEN:
            return False
        return token == CLOUD_SYNC_TOKEN

    def restart_service(self, service_name, token):
        if not self.verify_token(token):
            return {"status": "error", "message": "无效的访问令牌或未启用远程重启"}

        services = {
            "spider": "spider",
            "mock_sender": "mock_sender",
            "openclaw": "openclaw",
            "vision": "vision",
            "notification": "notification",
            "analytics": "analytics",
            "audit": "audit",
            "safety": "safety",
        }
        if service_name not in services:
            return {"status": "error", "message": f"未知服务，可选: {list(services)}"}

        os.makedirs(RESTART_FLAG_DIR, exist_ok=True)
        flag_path = os.path.join(RESTART_FLAG_DIR, service_name)
        with open(flag_path, "w") as f:
            f.write(datetime.now().isoformat())

        logger.info(f"🔄 已写入重启标记: {flag_path}（由 start_marketing_engine 守护进程执行重启）")
        return {"status": "success", "message": f"{service_name} 重启标记已写入，守护进程将执行重启"}

    def get_system_status(self, token):
        if not self.verify_token(token):
            return {"status": "error", "message": "无效的访问令牌或未启用远程查询"}

        api_alive = False
        try:
            resp = requests.get(f"{BASE_URL}/shop_status", timeout=5)
            api_alive = resp.status_code == 200
        except Exception:
            pass

        return {
            "status": "success",
            "public_url": self.public_url,
            "api_alive": api_alive,
            "last_sync": datetime.now().isoformat()
        }

    def run(self):
        logger.info("☁️ 云端同步服务启动")
        self.start_tunnel()
        try:
            while True:
                time.sleep(60)
                if self.tunnel_process and self.tunnel_process.poll() is not None:
                    logger.info("🔄 隧道已断开，重新连接...")
                    self.start_tunnel()
        except KeyboardInterrupt:
            self.stop_tunnel()
            logger.info("👋 云端同步服务已停止")


if __name__ == "__main__":
    sync = CloudSync()
    sync.run()
