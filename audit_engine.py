import os
import time
from datetime import datetime, timedelta

import requests

from models import SessionLocal, AuditLog
from log_setup import setup_logging

logger = setup_logging("audit")

ALERT_WEBHOOK = os.getenv("ALERT_WEBHOOK", "")
SMTP_HOST = os.getenv("SMTP_HOST", "")  # 留空则不发邮件，仅 Webhook/日志


class AuditEngine:
    """合规审计：扫描 audit_logs（由执行器经 /audit_log 端点写入），
    连续失败的店铺自动熔断（写 shop_locks，由 fetch_tasks 强制生效）。"""

    def __init__(self):
        from models import ShopLock
        self.ShopLock = ShopLock

    def lock_shop(self, shop_id, failure_count):
        logger.warning(f"🔒 店铺 {shop_id} 1小时内失败 {failure_count} 次，触发熔断")
        db = SessionLocal()
        try:
            if not db.query(self.ShopLock).filter(self.ShopLock.shop_id == shop_id).first():
                db.add(self.ShopLock(shop_id=shop_id, reason=f"1小时内发布失败{failure_count}次",
                                     locked_at=datetime.now()))
                db.commit()
        finally:
            db.close()

        if ALERT_WEBHOOK:
            try:
                requests.post(ALERT_WEBHOOK, json={
                    "message": f"⚠️ 店铺 {shop_id} 已被熔断锁定（连续发布失败），"
                               f"解锁请访问 DELETE {os.getenv('BASE_URL', 'http://localhost:8081')}/unlock/{shop_id}",
                    "timestamp": datetime.now().isoformat()
                }, timeout=5)
            except Exception as e:
                logger.warning(f"Webhook 发送失败: {e}")

        if SMTP_HOST:
            self._send_email(shop_id, failure_count)

    def _send_email(self, shop_id, failure_count):
        try:
            import smtplib
            from email.mime.text import MIMEText

            msg = MIMEText(
                f"店铺 {shop_id} 1小时内发布失败 {failure_count} 次，已自动熔断。\n"
                f"请检查账号登录状态、平台限制、网络连接。\n"
                f"解锁: DELETE {os.getenv('BASE_URL', 'http://localhost:8081')}/unlock/{shop_id}",
                'plain')
            msg['From'] = "audit@zhangxiaocai.com"
            msg['To'] = "manager@zhangxiaocai.com"
            msg['Subject'] = f"⚠️ 店铺 {shop_id} 已被锁定"

            server = smtplib.SMTP(SMTP_HOST, 1025)
            server.sendmail(msg['From'], msg['To'], msg.as_string())
            server.quit()
            logger.info("📧 异常报告已发送")
        except Exception as e:
            logger.warning(f"⚠️ 发送邮件失败: {e}")

    def run(self):
        logger.info("🔍 合规审计引擎启动")
        while True:
            try:
                db = SessionLocal()
                try:
                    rows = db.query(AuditLog).filter(
                        AuditLog.status == "failed",
                        AuditLog.created_at >= datetime.now() - timedelta(hours=1)
                    ).all()

                    failure_by_shop = {}
                    for row in rows:
                        failure_by_shop.setdefault(row.shop_id, []).append(row)

                    for shop_id, failures in failure_by_shop.items():
                        if len(failures) >= 3:
                            self.lock_shop(shop_id, len(failures))
                finally:
                    db.close()

            except Exception as e:
                logger.warning(f"⚠️ 审计引擎错误: {e}")

            time.sleep(60)


if __name__ == "__main__":
    engine = AuditEngine()
    engine.run()
