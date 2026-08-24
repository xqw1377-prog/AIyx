# 张小菜·营销大脑

餐饮门店口碑营销自动化系统：监听大众点评/美团评价 → 差评自动生成挽回回复、好评自动生成小红书笔记 → 浏览器自动化发布（存草稿，人工确认后发布）→ 看板 + 通知 + 审计。

## 架构

```
评价来源                     核心后端 (main.py, :8081)                执行层
────────                    ──────────────────────                ──────────
scrapers/meituan_admin_  →  /receive_review  入库+去重              execution_skill.py
spider.py (商家后台)        ├─ 评分≤3 → 差评挽回任务 (apology)   ←   /fetch_tasks 领任务
scrapers/mock_review_      ├─ 评分≥5 → 小红书任务 (优先级打分)      ├─ 小红书: 填内容存草稿
sender.py (联调模拟)        └─ 新菜品图片 → 出餐笔记                 └─ 美团后台: 回复差评
vision_watcher.py →        /confirm_post   人工确认
(监听 media/dishes/)       /fetch_tasks    派发(锁+安全校验+限频)    支撑进程
                           /update_task_status 回报结果             safety_monitor / notification
                           /notify_suspended 店铺熔断               analytics / audit / cloud_sync
```

- **数据**: SQLite（`zhangxiaocai.db`，WAL 模式），模型统一定义在 `models.py`
- **文案生成**: Hermes HTTP 服务（`HERMES_API_URL`，本地用 `hermes_mock.py` 模拟，协议见 `main.py:call_hermes`）
- **品牌配置**: `config/brand_identity.json`，经 `brand_config.py` 读取（`brands.{shop_id}` + `global_rules`）

## 快速开始

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium          # 执行引擎用系统 Chrome 时可跳过

cp .env.example .env                 # 按需修改（不要提交 .env）
python check_env.py                  # 环境自检

# 1. 首次登录各平台（生成浏览器 Session，人工扫码）
python browser_manager.py --shop-id zhangxiaocai --mode setup

# 2. 启动全部模块（爬虫/模拟器/云同步默认关闭，见 .env 开关）
python start_marketing_engine.py

# 3. 联调（可选）：模拟评价发送器
python scrapers/mock_review_sender.py --mode once
```

## 核心流程与安全机制

1. **去重**：`/receive_review` 按 (shop_id, platform, customer_name, content) 唯一约束拒绝重复评价。
2. **人工审核优先**：`ALLOW_AUTO_PUBLISH=0`（默认）时所有文案先进 `pending_review`，在 Dashboard 确认后才进入执行队列。
3. **任务派发**（`/fetch_tasks`）：差评挽回优先 → 按优先级降序；派发前做敏感词拦截（命中直接 failed）和每小时发布限频（超限跳过）；锁超时（默认10分钟）自动回收。
4. **店铺熔断**：执行器检测到反爬/登录态过期 → `/notify_suspended` 挂起店铺（跳过其所有任务），`DELETE /unlock/{shop_id}` 解锁；审计引擎发现 1 小时内失败≥3 次也会自动熔断。
5. **审计留痕**：执行器每个关键阶段截图并经 `/audit_log` 落库（`storage/audit/`）。

## 主要环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `FASTAPI_PORT` / `BASE_URL` / `FASTAPI_URL` | 8081 | 服务端口与地址（通知链接、执行器回连） |
| `HERMES_API_URL` / `HERMES_API_KEY` | localhost:8001/generate | 文案生成服务 |
| `DATABASE_PATH` | ./zhangxiaocai.db | SQLite 路径 |
| `ALLOW_AUTO_PUBLISH` | 0 | 1=高价值任务免审核直接执行（建议链路稳定后再开） |
| `LOCK_TIMEOUT_MINUTES` | 10 | 任务锁超时回收 |
| `ENABLE_SPIDER` / `ENABLE_MOCK_SENDER` / `ENABLE_CLOUD_SYNC` / `ENABLE_OPENCLAW` | 0/0/0/1 | 模块启用开关 |
| `ALERT_WEBHOOK` / `DINGTALK_WEBHOOK` / `PUSH_KEY` | 空 | 警报与日报推送 |

## 测试

```bash
pytest tests/ -v
```

## 目录说明

| 路径 | 说明 |
|---|---|
| `main.py` | FastAPI 核心后端（含 Dashboard: `/dashboard`） |
| `models.py` / `brand_config.py` / `log_setup.py` | 共享模型 / 品牌配置 / 日志 |
| `execution_skill.py` | Playwright 执行引擎（多候选选择器 + 截图审计） |
| `scrapers/meituan_admin_spider.py` | 商家后台评价采集（复用浏览器登录态） |
| `scrapers/mock_review_sender.py` | 模拟评价（仅联调，服务端已去重） |
| `browser_manager.py` | 平台登录 Session 管理 |
| `vision_watcher.py` | 出餐图片监听 → 出餐笔记 |
| `safety_monitor.py` / `audit_engine.py` / `analytics_engine.py` / `notification_engine.py` / `cloud_sync.py` | 支撑进程 |
| `skills/*.json` | 平台选择器配置（执行引擎内置多候选兜底） |
| `assets/images/<分类>/` | 菜品素材库（**目前为空，需放入真实图片**，文件名含分类关键词如"红烧肉"） |

## 已知注意事项

- 小红书/美团页面改版会使选择器失效：执行引擎按候选列表尝试并在失败时截图（`storage/audit/`），按截图更新 `execution_skill.py` 顶部的候选列表即可。
- `playwright_data/`、`sessions/`、`.env`、`*.db` 含登录 Cookie 和密钥，已加入 `.gitignore`，**严禁提交**。
- 历史 git 版本曾包含 `.env` 与浏览器 Cookie（首次提交时 .gitignore 未生效）。若仓库曾推送远端，务必轮换密钥并重新登录各平台。
