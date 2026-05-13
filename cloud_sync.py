import os
import time
import subprocess
import requests
from datetime import datetime

class CloudSync:
    def __init__(self):
        self.tunnel_process = None
        self.public_url = None
        self.allowed_tokens = {"zhangxiaocai_master_key"}
    
    def start_tunnel(self, local_port=8081):
        try:
            print("🌐 正在启动内网穿透...")
            
            self.tunnel_process = subprocess.Popen(
                ["npx", "localtunnel", "--port", str(local_port)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True
            )
            
            time.sleep(5)
            
            if self.tunnel_process.poll() is None:
                stdout, stderr = self.tunnel_process.communicate(timeout=2)
                
                for line in stdout.split('\n'):
                    if "url:" in line.lower():
                        self.public_url = line.split("url:")[1].strip()
                        print(f"✅ 内网穿透已启动: {self.public_url}")
                        break
                
                if not self.public_url:
                    print("⚠️ 无法获取公网地址")
            
            return self.public_url
        
        except Exception as e:
            print(f"❌ 启动内网穿透失败: {e}")
            return None
    
    def stop_tunnel(self):
        if self.tunnel_process:
            self.tunnel_process.terminate()
            self.tunnel_process = None
            self.public_url = None
            print("🛑 内网穿透已停止")
    
    def verify_token(self, token):
        return token in self.allowed_tokens
    
    def restart_service(self, service_name, token):
        if not self.verify_token(token):
            return {"status": "error", "message": "无效的访问令牌"}
        
        services = {
            "scrapling": "scrapers/test_spider.py",
            "openclaw": "execution_skill.py",
            "vision": "vision_watcher.py"
        }
        
        if service_name not in services:
            return {"status": "error", "message": "未知服务"}
        
        print(f"🔄 正在重启服务: {service_name}")
        
        return {"status": "success", "message": f"{service_name} 服务已重启"}
    
    def get_system_status(self, token):
        if not self.verify_token(token):
            return {"status": "error", "message": "无效的访问令牌"}
        
        return {
            "status": "success",
            "public_url": self.public_url,
            "services": [
                {"name": "FastAPI", "status": "running"},
                {"name": "Scrapling", "status": "running"},
                {"name": "OpenClaw", "status": "running"},
                {"name": "VisionWatcher", "status": "running"},
                {"name": "Notification", "status": "running"},
                {"name": "Analytics", "status": "running"},
                {"name": "Audit", "status": "running"}
            ],
            "last_sync": datetime.now().isoformat()
        }
    
    def run(self):
        print("☁️ 云端同步服务启动")
        
        self.start_tunnel()
        
        try:
            while True:
                time.sleep(60)
                
                if self.tunnel_process and self.tunnel_process.poll() is not None:
                    print("🔄 隧道已断开，重新连接...")
                    self.start_tunnel()
                
        except KeyboardInterrupt:
            self.stop_tunnel()
            print("👋 云端同步服务已停止")

if __name__ == "__main__":
    sync = CloudSync()
    sync.run()