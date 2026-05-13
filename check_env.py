import subprocess
import sys

REQUIRED_PACKAGES = [
    "requests",
    "fastapi",
    "uvicorn",
    "sqlalchemy",
    "pydantic",
    "python-dotenv",
    "watchdog",
    "playwright"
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
    
    print("\n📦 Python 版本:")
    print(f"   {sys.version}")
    
    print("\n📦 依赖包检查:")
    installed = 0
    missing = 0
    
    for package in REQUIRED_PACKAGES:
        ok, status = check_package(package)
        if ok:
            installed += 1
        else:
            missing += 1
        print(f"   {status} {package}")
    
    print("\n📁 目录结构检查:")
    directories = [
        ("assets/images/", "菜品素材库"),
        ("assets/customer_feedback/", "顾客评价图片"),
        ("sessions/", "登录Session"),
        ("logs/", "日志目录"),
        ("storage/", "存储目录"),
        ("config/", "配置文件")
    ]
    
    import os
    for path, desc in directories:
        exists = os.path.exists(path)
        status = "✓" if exists else "✗"
        print(f"   {status} {path} ({desc})")
    
    print("\n=" * 50)
    if missing == 0:
        print("✅ 所有依赖已安装！")
        print("🚀 可以启动营销引擎了！")
    else:
        print(f"⚠️ 缺少 {missing} 个依赖包")
        print("请运行: pip install " + " ".join(REQUIRED_PACKAGES))
    
    return missing == 0

if __name__ == "__main__":
    main()