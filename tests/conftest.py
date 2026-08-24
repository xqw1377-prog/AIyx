"""pytest 全局夹具：在导入任何业务模块之前，把数据库切到临时文件，
避免测试污染真实库（.env 中的 DATABASE_PATH 不会覆盖已显式设置的环境变量）。"""
import os
import tempfile

_tmpdir = tempfile.mkdtemp(prefix="zxc_test_")
os.environ["DATABASE_PATH"] = os.path.join(_tmpdir, "test.db")
os.environ["ALLOW_AUTO_PUBLISH"] = "0"
os.environ["HERMES_API_URL"] = "http://localhost:59999/generate"  # 不可达 → 走兜底文案
