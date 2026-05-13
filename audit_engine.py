import os
import time
import json
from datetime import datetime, timedelta
from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime, Boolean, func
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

DATABASE_URL = "sqlite:///./zhangxiaocai.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    shop_id = Column(String)
    action = Column(String)
    task_id = Column(Integer)
    status = Column(String)
    screenshot_path = Column(String)
    model_version = Column(String)
    prompt_version = Column(String)
    error_message = Column(Text)
    created_at = Column(DateTime)

class AuditEngine:
    def __init__(self):
        self.db = SessionLocal()
    
    def create_audit_log(self, shop_id, action, task_id=None, status="success", 
                        screenshot_path=None, model_version="1.0", 
                        prompt_version="1.0", error_message=None):
        audit = AuditLog(
            shop_id=shop_id,
            action=action,
            task_id=task_id,
            status=status,
            screenshot_path=screenshot_path,
            model_version=model_version,
            prompt_version=prompt_version,
            error_message=error_message,
            created_at=datetime.now()
        )
        self.db.add(audit)
        self.db.commit()
        print(f"📝 审计日志已记录: {action}")
    
    def save_screenshot(self, shop_id, screenshot_bytes):
        today = datetime.now()
        path = f"./storage/audit/shop_{shop_id}/{today.strftime('%Y%m%d')}"
        os.makedirs(path, exist_ok=True)
        
        filename = f"screenshot_{int(time.time())}.png"
        filepath = os.path.join(path, filename)
        
        with open(filepath, 'wb') as f:
            f.write(screenshot_bytes)
        
        return filepath
    
    def check_failed_attempts(self, shop_id):
        recent_failures = self.db.query(AuditLog).filter(
            AuditLog.shop_id == shop_id,
            AuditLog.status == "failed",
            AuditLog.created_at >= datetime.now() - timedelta(hours=1)
        ).count()
        
        return recent_failures >= 3
    
    def lock_shop(self, shop_id):
        print(f"🔒 店铺 {shop_id} 因连续失败已被锁定")
        
        try:
            import smtplib
            from email.mime.text import MIMEText
            from email.mime.multipart import MIMEMultipart
            
            msg = MIMEMultipart()
            msg['From'] = "audit@zhangxiaocai.com"
            msg['To'] = "manager@zhangxiaocai.com"
            msg['Subject'] = f"⚠️ 店铺 {shop_id} 已被锁定"
            
            body = f"""
            店铺 {shop_id} 连续 3 次发布失败，已自动锁定。
            
            请检查：
            - 账号登录状态
            - 平台限制
            - 网络连接
            
            如需解锁，请访问：http://localhost:8081/unlock/{shop_id}
            """
            msg.attach(MIMEText(body, 'plain'))
            
            server = smtplib.SMTP('localhost', 1025)
            server.sendmail("audit@zhangxiaocai.com", "manager@zhangxiaocai.com", msg.as_string())
            server.quit()
            print("📧 异常报告已发送")
        except Exception as e:
            print(f"⚠️ 发送邮件失败: {e}")
    
    def get_audit_history(self, shop_id=None, limit=100):
        query = self.db.query(AuditLog).order_by(AuditLog.created_at.desc())
        
        if shop_id:
            query = query.filter(AuditLog.shop_id == shop_id)
        
        return query.limit(limit).all()
    
    def run(self):
        print("🔍 合规审计引擎启动")
        
        while True:
            try:
                shops_to_check = self.db.query(AuditLog.shop_id).filter(
                    AuditLog.status == "failed",
                    AuditLog.created_at >= datetime.now() - timedelta(hours=1)
                ).distinct().all()
                
                for (shop_id,) in shops_to_check:
                    if self.check_failed_attempts(shop_id):
                        self.lock_shop(shop_id)
                
            except Exception as e:
                print(f"⚠️ 审计引擎错误: {e}")
            
            time.sleep(60)

if __name__ == "__main__":
    engine = AuditEngine()
    engine.run()