import os
import subprocess
import sys

REQUIRED_PACKAGES = [
    "requests",
    "fastapi",
    "uvicorn",
    "sqlalchemy",
    "pydantic",
    "dotenv",
    "watchdog",
    "playwright",
    "httpx",
]


def check_package(package):
    try:
        __import__(package.replace("-", "_"))
        return True, "✓"
    except ImportError:
        return False, "✗"


def main():
    print("🔍 环境检查启动...")
    print("=" * 50)

    print(f"\n📦 Python 版本:\n   {sys.version}")

    print("\n📦 依赖包检查:")
    installed = 0
    missing = 0
    for package in REQUIRED_PACKAGES:
        ok, status = check_package(package)
        installed += ok
        missing += not ok
        print(f"   {status} {package}")

    print("\n📁 目录结构检查:")
    directories = [
        ("assets/images/", "菜品素材库（注意: 目前为空，需放入真实菜品图）"),
        ("config/", "品牌配置"),
        ("sessions/", "登录Session（browser_manager --mode setup 生成）"),
        ("playwright_data/", "执行器Session（自动生成）"),
        ("logs/", "日志目录"),
        ("storage/", "存储目录"),
    ]
    for path, desc in directories:
        status = "✓" if os.path.exists(path) else "✗"
        print(f"   {status} {path} ({desc})")

    print("\n⚙️ 关键环境变量（.env）:")
    env_keys = [
        ("HERMES_API_URL", "文案生成服务地址"),
        ("BASE_URL", "对外访问地址（通知里的链接）"),
        ("ALLOW_AUTO_PUBLISH", "自动发布开关（默认0=全部人工审核）"),
        ("ENABLE_SPIDER", "商家后台采集器开关"),
        ("ENABLE_MOCK_SENDER", "模拟评价发送器开关（联调用）"),
    ]
    for key, desc in env_keys:
        value = os.getenv(key, "")
        shown = value if key in ("ALLOW_AUTO_PUBLISH", "ENABLE_SPIDER", "ENABLE_MOCK_SENDER") else (value or "(未设置)")
        print(f"   {'✓' if value else '-'} {key} = {shown} ({desc})")

    print("\n" + "=" * 50)
    if missing == 0:
        print("✅ 所有依赖已安装！")
        print("🚀 可以启动营销引擎了: python start_marketing_engine.py")
    else:
        print(f"⚠️ 缺少 {missing} 个依赖包")
        print("请运行: pip install -r requirements.txt")

    return missing == 0


if __name__ == "__main__":
    main()
