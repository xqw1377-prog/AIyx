from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy import case
from datetime import datetime, timedelta
import json
import os
import requests
import time
from dotenv import load_dotenv

from models import SessionLocal, Review, MarketingPost, SystemLog, AuditLog, ShopLock
from brand_config import get_brand, get_global_rules
from log_setup import setup_logging

load_dotenv()

logger = setup_logging("main")

app = FastAPI(title="张小菜·营销大脑", version="2.0")

HERMES_API_URL = os.getenv("HERMES_API_URL", "http://localhost:8001/generate")
HERMES_API_KEY = os.getenv("HERMES_API_KEY", "")
RESTAURANT_NAME = os.getenv("RESTAURANT_NAME", "张小菜")
RESTAURANT_ADDRESS = os.getenv("RESTAURANT_ADDRESS", "某某路88号")
SIGNATURE_DISH = os.getenv("SIGNATURE_DISH", "张小菜红烧肉")
ASSETS_FOLDER = os.getenv("ASSETS_FOLDER", "./assets/images/")
ALERT_WEBHOOK = os.getenv("ALERT_WEBHOOK", "")
SHOP_ID = os.getenv("SHOP_ID", "zhangxiaocai")
BASE_URL = os.getenv("BASE_URL", "http://localhost:8081")
# 自动发布开关：默认关闭，所有任务先人工审核；确认链路稳定后再开启
ALLOW_AUTO_PUBLISH = os.getenv("ALLOW_AUTO_PUBLISH", "0") == "1"
# 任务被领取后超过该时长未回报，自动释放锁
LOCK_TIMEOUT_MINUTES = int(os.getenv("LOCK_TIMEOUT_MINUTES", "10"))

KEYWORD_CATEGORIES = {
    "hongshaorou": ["红烧肉", "东坡肉", "秘制肉", "招牌肉"],
    "huoguo": ["火锅", "锅底", "涮肉", "麻辣"],
    "xiaochi": ["小吃", "点心", "甜品", "甜点"],
    "caipu": ["菜品", "招牌", "特色", "菜"],
    "huanjing": ["环境", "装修", "氛围", "干净", "舒适"],
    "fuwu": ["服务", "态度", "热情", "周到"],
    "weidao": ["味道", "好吃", "美味", "口感", "鲜嫩"]
}


def get_storage_path(shop_id, platform):
    today = datetime.now()
    path = f"./storage/shop_{shop_id}/{today.strftime('%Y%m%d')}/{platform}"
    os.makedirs(path, exist_ok=True)
    return path


def calculate_priority(review_content, rating, has_images=False):
    priority = 5

    if rating <= 3:
        priority += 5
        if rating <= 2:
            priority += 3

    high_value_keywords = ["回头客", "老地方", "常来", "常客", "每周都来", "忠实顾客"]
    for keyword in high_value_keywords:
        if keyword in review_content:
            priority += 10
            break

    quality_keywords = ["环境", "装修", "氛围", "干净", "舒适"]
    for keyword in quality_keywords:
        if keyword in review_content:
            priority += 2

    if has_images:
        priority += 3

    return min(priority, 20)


class ReviewItem(BaseModel):
    shop_id: str = SHOP_ID
    platform: str
    customer_name: str = ""
    rating: float
    content: str
    review_time: str = ""
    image_urls: list = []
    is_replied: bool = False
    tags: list = []
    crawl_time: str = ""


class TaskUpdateItem(BaseModel):
    status: str
    result: str = ""
    error_message: str = ""


class AuditLogItem(BaseModel):
    model_config = {"protected_namespaces": ()}
    shop_id: str
    action: str
    task_id: int = None
    status: str = "success"
    screenshot_path: str = None
    model_version: str = "1.0"
    prompt_version: str = "1.0"
    error_message: str = None


class PostMetricsItem(BaseModel):
    likes: int = 0
    favorites: int = 0
    comments: int = 0


def extract_tags(content):
    tags = []
    if any(word in content for word in ["好吃", "美味", "味道", "口感", "鲜嫩"]):
        tags.append("口味好")
    if any(word in content for word in ["服务", "态度", "热情", "周到"]):
        tags.append("服务棒")
    if any(word in content for word in ["环境", "装修", "干净", "氛围"]):
        tags.append("环境美")
    return tags


def match_image_by_content(content):
    matched_category = None
    max_matches = 0

    for category, keywords in KEYWORD_CATEGORIES.items():
        matches = sum(1 for kw in keywords if kw in content)
        if matches > max_matches:
            max_matches = matches
            matched_category = category

    for category in ([matched_category] if matched_category else ["caipu"]):
        category_path = os.path.join(ASSETS_FOLDER, category)
        if os.path.exists(category_path):
            images = [f for f in os.listdir(category_path) if f.lower().endswith(('.jpg', '.jpeg', '.png'))]
            if images:
                images.sort(key=lambda x: os.path.getmtime(os.path.join(category_path, x)), reverse=True)
                return os.path.join(category_path, images[0])

    return None


def send_alert_webhook(message):
    if not ALERT_WEBHOOK:
        return
    try:
        requests.post(
            ALERT_WEBHOOK,
            json={"message": message, "timestamp": datetime.now().isoformat()},
            timeout=5
        )
        logger.info("📤 警报已发送到 Webhook")
    except Exception as e:
        logger.warning(f"❌ 警报发送失败: {e}")


def log_action(action, target_id, status, message, duration=0, shop_id=SHOP_ID):
    db = SessionLocal()
    try:
        db.add(SystemLog(
            shop_id=shop_id, action=action, target_id=target_id,
            status=status, message=message, duration=duration
        ))
        db.commit()
    finally:
        db.close()


def call_hermes(system_prompt: str, user_prompt: str, max_tokens: int = 500) -> dict:
    """调用文案生成服务，协议统一为:
    请求 {system_prompt, user_prompt, max_tokens}
    响应 {titles: [], title, content, hashtags: [], reply_content}"""
    headers = {"Authorization": f"Bearer {HERMES_API_KEY}"} if HERMES_API_KEY else {}
    response = requests.post(
        HERMES_API_URL,
        json={"system_prompt": system_prompt, "user_prompt": user_prompt, "max_tokens": max_tokens},
        headers=headers,
        timeout=30
    )
    response.raise_for_status()
    return response.json()


def parse_titles(result: dict, fallback: list) -> list:
    titles = result.get("titles")
    if not titles and result.get("title"):
        titles = [result["title"]]
    return titles if titles else fallback


def generate_xiaohongshu_task(review_id: int, rating: float, content: str, review_tags: list, shop_id: str):
    start_time = time.time()
    logger.info(f"🚀 [小红书任务] 生成中，评价ID: {review_id}")

    brand = get_brand(shop_id)
    brand_name = brand.get("name", RESTAURANT_NAME)
    selling_points = brand.get("core_selling_points", [])
    taboos = brand.get("taboos", [])
    contact_info = brand.get("contact_info", {})
    xiaohongshu_style = brand.get("xiaohongshu_style", {})

    taboos_text = "\n".join([f"- {taboo}" for taboo in taboos])
    selling_points_text = ", ".join(selling_points)

    system_prompt = f"""你是一位资深的餐饮店长，经营着名为"{brand_name}"的餐厅。
    餐厅地址：{contact_info.get('address', RESTAURANT_ADDRESS)}
    招牌菜：{SIGNATURE_DISH}
    核心卖点：{selling_points_text}

    品牌调性要求：
    - 语气亲切、接地气，像朋友聊天一样
    - 不要过度营销，保持真实感

    禁忌规则：
    {taboos_text}

    请基于提供的顾客好评，撰写爆款小红书文案。要求：
    1. 标题要吸引眼球，包含关键词
    2. 正文要活泼亲切，多用Emoji，200-300字
    3. 自然融入餐厅特色和地址信息
    4. 标签风格参考：{xiaohongshu_style.get('hashtags', ['#美食探店'])}

    输出格式：JSON，包含 titles(数组)、content(字符串)、hashtags(数组)
    """

    titles = None
    try:
        result = call_hermes(
            system_prompt,
            f"基于以下顾客好评生成小红书文案：\n\n评价内容：{content}\n评分：{rating}星\n标签：{review_tags}"
        )
        titles = parse_titles(result, [f"【{brand_name}】这家店绝了！"])
        post_content = result.get("content", f"姐妹们！今天发现了一家宝藏餐厅！\n\n{content}")
        hashtags = result.get("hashtags", ["#美食探店", "#宝藏餐厅", "#吃货日常"])
    except Exception as e:
        logger.warning(f"⚠️ Hermes API调用失败，使用默认文案: {e}")
        titles = [
            f"【{brand_name}】这家店我能天天来！",
            f"挖到宝了！{SIGNATURE_DISH}太绝了",
            f"被闺蜜按头安利的{brand_name}"
        ]
        post_content = f"姐妹们！今天发现了一家宝藏餐厅！\n\n{content}\n\n强推他们家的{SIGNATURE_DISH}，真的绝绝子！📍{contact_info.get('address', RESTAURANT_ADDRESS)}✨"
        hashtags = xiaohongshu_style.get("hashtags", ["#美食探店", "#宝藏餐厅", "#吃货日常"])

    db = SessionLocal()
    try:
        db_review = db.query(Review).filter(Review.id == review_id).first()
        has_images = False
        customer_image_path = None

        if db_review and db_review.image_urls:
            try:
                image_urls = json.loads(db_review.image_urls)
                if image_urls:
                    has_images = True
                    storage_path = get_storage_path(shop_id, "dianping")
                    filename = f"review_{review_id}_{int(time.time())}.jpg"
                    customer_image_path = os.path.join(storage_path, filename)

                    response = requests.get(image_urls[0], timeout=10)
                    with open(customer_image_path, 'wb') as f:
                        f.write(response.content)
                    logger.info(f"📥 已下载顾客图片: {customer_image_path}")
            except Exception as e:
                logger.warning(f"⚠️ 下载顾客图片失败: {e}")

        image_path = customer_image_path or match_image_by_content(content)

        priority = calculate_priority(content, rating, has_images)

        auto_publish = ALLOW_AUTO_PUBLISH and (has_images or priority >= 15)

        logger.info(f"⚡ [优先级评估] 任务优先级: {priority}/20, 自动发布: {auto_publish}")

        marketing_post = MarketingPost(
            shop_id=shop_id,
            review_id=review_id,
            title=titles[0],
            title_options=json.dumps(titles),
            content=post_content,
            hashtags=json.dumps(hashtags),
            status="ready_to_exec" if auto_publish else "pending_review",
            image_path=image_path,
            review_tags=json.dumps(review_tags),
            task_type="xiaohongshu",
            priority=priority
        )
        db.add(marketing_post)
        db.commit()

        if db_review:
            db_review.task_id = marketing_post.id
            db.commit()

        duration = time.time() - start_time
        log_action("generate_xiaohongshu", review_id, "success",
                   f"小红书任务生成成功，帖子ID: {marketing_post.id}", duration, shop_id)
        logger.info(f"✅ [小红书任务] 已生成，ID: {marketing_post.id}, 耗时: {duration:.2f}秒")
    finally:
        db.close()


def generate_apology_task(review_id: int, rating: float, content: str, shop_id: str):
    start_time = time.time()
    logger.info(f"🙏 [差评挽回] 生成中，评价ID: {review_id}")

    brand = get_brand(shop_id)
    brand_name = brand.get("name", RESTAURANT_NAME)
    contact_info = brand.get("contact_info", {})
    greeting_style = brand.get("greeting_style", "朋友，您好！")
    closing_style = brand.get("closing_style", "期待您的再次光临！")

    system_prompt = f"""你是"{brand_name}"餐厅的店长，正在处理顾客差评。

    品牌调性要求：
    - 语气真诚、温暖，像朋友一样交流
    - 不要用"亲"称呼顾客，要用"朋友"
    - 保持接地气，不要过度客气

    回复要求：
    1. 使用"{greeting_style}"开头
    2. 首先诚恳道歉，表达对顾客感受的理解
    3. 提出具体补偿方案（如赠送甜品、下次到店优惠等）
    4. 引导顾客添加店长微信：{contact_info.get('wechat', '')}
    5. 使用"{closing_style}"结尾

    输出格式：JSON，包含 reply_content(字符串)
    """

    try:
        result = call_hermes(
            system_prompt,
            f"针对以下差评生成回复：\n\n评价内容：{content}\n评分：{rating}星",
            max_tokens=300
        )
        reply_content = result.get("reply_content", "")
        if not reply_content:
            raise ValueError("Hermes 未返回 reply_content")
    except Exception as e:
        logger.warning(f"⚠️ Hermes API调用失败，使用默认回复: {e}")
        reply_content = f"亲爱的顾客，非常抱歉这次用餐体验让您不满意！您的反馈对我们非常重要，我们已经认真反思。为表达歉意，下次您到店用餐时，我们将赠送一份招牌甜品，请您给我们一个改进的机会，期待您的再次光临！【{brand_name}】"

    db = SessionLocal()
    try:
        marketing_post = MarketingPost(
            shop_id=shop_id,
            review_id=review_id,
            title=f"差评回复 - {brand_name}",
            content=reply_content,
            status="pending_review",
            task_type="apology",
            priority=1
        )
        db.add(marketing_post)
        db.commit()

        db_review = db.query(Review).filter(Review.id == review_id).first()
        if db_review:
            db_review.task_id = marketing_post.id
            db.commit()

        alert_message = f"🚨 【{brand_name}】收到差评！\n评分：{rating}星\n顾客：{db_review.customer_name if db_review else '匿名'}\n内容：{content[:50]}..."
        send_alert_webhook(alert_message)

        duration = time.time() - start_time
        log_action("generate_apology", review_id, "alert",
                   f"差评回复已生成，帖子ID: {marketing_post.id}", duration, shop_id)
        logger.info(f"✅ [差评挽回] 已生成，ID: {marketing_post.id}, 耗时: {duration:.2f}秒")
    finally:
        db.close()


@app.post("/receive_review")
async def receive_review(review: ReviewItem, background_tasks: BackgroundTasks):
    start_time = time.time()

    db = SessionLocal()
    try:
        # 去重：同店铺/平台/顾客/内容的评价只处理一次（修复测试数据重复灌入问题）
        existing = db.query(Review).filter(
            Review.shop_id == review.shop_id,
            Review.platform == review.platform,
            Review.customer_name == review.customer_name,
            Review.content == review.content
        ).first()
        if existing:
            return {"status": "duplicate", "review_id": existing.id, "message": "评价已存在，跳过处理"}

        review_time = datetime.fromisoformat(review.review_time) if review.review_time else datetime.now()
        crawl_time = datetime.fromisoformat(review.crawl_time) if review.crawl_time else datetime.now()

        db_review = Review(
            shop_id=review.shop_id,
            platform=review.platform,
            customer_name=review.customer_name,
            rating=review.rating,
            content=review.content,
            review_time=review_time,
            image_urls=json.dumps(review.image_urls),
            is_replied=review.is_replied,
            tags=json.dumps(review.tags),
            crawl_time=crawl_time
        )
        db.add(db_review)
        db.commit()
        db.refresh(db_review)

        review_tags = extract_tags(review.content)
        db_review.tags = json.dumps(review_tags)

        if review.rating <= 3.0:
            db_review.is_alert = True
            db.commit()
            logger.info(f"🚨 [ALERT] 收到差评！ID: {db_review.id}, 评分: {review.rating}, 顾客: {review.customer_name}")
            log_action("receive_review", db_review.id, "alert", f"差评警报，评分: {review.rating}", 0, review.shop_id)
            background_tasks.add_task(generate_apology_task, db_review.id, review.rating, review.content, review.shop_id)

        elif review.rating >= 5.0 and not review.is_replied:
            background_tasks.add_task(generate_xiaohongshu_task, db_review.id, review.rating, review.content, review_tags, review.shop_id)

        db.commit()
    finally:
        db.close()

    duration = time.time() - start_time
    log_action("receive_review", db_review.id, "success", "评价接收成功", duration, review.shop_id)

    return {
        "status": "success",
        "review_id": db_review.id,
        "alert": review.rating <= 3.0,
        "triggered_marketing": review.rating >= 5.0 and not review.is_replied,
        "tags": review_tags,
        "duration": f"{duration:.2f}秒"
    }


def release_stale_locks(db):
    """回收超时未回报的任务锁，防止执行器崩溃后任务永久锁死。"""
    threshold = datetime.now() - timedelta(minutes=LOCK_TIMEOUT_MINUTES)
    stale = db.query(MarketingPost).filter(
        MarketingPost.is_locked == True,
        MarketingPost.locked_at < threshold
    ).all()
    for task in stale:
        logger.warning(f"🔓 释放超时任务锁: {task.id} (锁定于 {task.locked_at})")
        task.is_locked = False
        task.locked_at = None
    if stale:
        db.commit()
    return len(stale)


def find_sensitive_word(text: str):
    for word in get_global_rules().get("sensitive_words", []):
        if word in text:
            return word
    return None


def shop_rate_limited(db, shop_id: str) -> bool:
    """基于数据库已完成发布数做频率限制，跨进程有效。"""
    max_posts = get_global_rules().get("max_posts_per_hour", 5)
    one_hour_ago = datetime.now() - timedelta(hours=1)
    recent = db.query(MarketingPost).filter(
        MarketingPost.shop_id == shop_id,
        MarketingPost.published_at.isnot(None),
        MarketingPost.published_at >= one_hour_ago
    ).count()
    return recent >= max_posts, recent, max_posts


@app.get("/fetch_tasks")
async def fetch_tasks(shop_id: str = None, task_type: str = None, limit: int = 10):
    db = SessionLocal()
    try:
        release_stale_locks(db)

        # 排除已熔断挂起的店铺
        suspended = {lock.shop_id for lock in db.query(ShopLock).all()}

        # 差评挽回最优先，其次按优先级从高到低（高价值任务先执行）
        query = db.query(MarketingPost).filter(
            MarketingPost.status == "ready_to_exec",
            MarketingPost.is_locked == False
        ).order_by(
            case((MarketingPost.task_type == "apology", 0), else_=1),
            MarketingPost.priority.desc(),
            MarketingPost.created_at.asc()
        )

        if shop_id:
            query = query.filter(MarketingPost.shop_id == shop_id)
        if task_type:
            query = query.filter(MarketingPost.task_type == task_type)

        tasks = query.limit(limit * 2).all()

        result = []
        rate_limited_shops = set()
        for task in tasks:
            if len(result) >= limit:
                break
            if task.shop_id in suspended:
                continue
            if task.shop_id in rate_limited_shops:
                continue

            # 安全校验：敏感词直接判失败；频率超限则本轮跳过该店铺
            sensitive = find_sensitive_word((task.title or "") + (task.content or ""))
            if sensitive:
                task.status = "failed"
                task.error_log = f"安全拦截：命中敏感词「{sensitive}」"
                task.is_locked = False
                db.commit()
                log_action("safety_block", task.id, "failed", task.error_log, 0, task.shop_id)
                send_alert_webhook(f"🔒 任务 {task.id} 被安全策略拦截：命中敏感词「{sensitive}」")
                continue

            limited, recent, max_posts = shop_rate_limited(db, task.shop_id)
            if limited:
                rate_limited_shops.add(task.shop_id)
                logger.info(f"⏳ 店铺 {task.shop_id} 已达每小时发布上限 ({recent}/{max_posts})，本轮跳过")
                continue

            task.is_locked = True
            task.locked_at = datetime.now()
            db.commit()

            result.append({
                "task_id": task.id,
                "shop_id": task.shop_id,
                "review_id": task.review_id,
                "task_type": task.task_type,
                "platform": task.platform,
                "priority": task.priority,
                "payload": {
                    "title": task.title,
                    "content": task.content,
                    "hashtags": json.loads(task.hashtags) if task.hashtags else [],
                    "image_path": task.image_path,
                    "target_url": "https://creator.xiaohongshu.com/publish/note" if task.task_type == "xiaohongshu" else "https://e.meituan.com/shopadmin/review"
                },
                "execute_time": task.execute_time,
                "created_at": task.created_at
            })

        return {"count": len(result), "tasks": result, "suspended_shops": sorted(suspended)}
    finally:
        db.close()


@app.post("/update_task_status/{task_id}")
async def update_task_status(task_id: int, data: TaskUpdateItem):
    valid_status = ["pending_review", "ready_to_exec", "completed", "failed"]
    if data.status not in valid_status:
        raise HTTPException(status_code=400, detail=f"无效状态，可选值: {valid_status}")

    db = SessionLocal()
    try:
        task = db.query(MarketingPost).filter(MarketingPost.id == task_id).first()
        if not task:
            raise HTTPException(status_code=404, detail="任务不存在")

        task.status = data.status
        task.is_locked = False
        task.locked_at = None

        if data.status == "completed":
            task.published_at = datetime.now()
            task.error_log = None
        elif data.status == "failed":
            task.error_log = data.error_message[:500] if data.error_message else None
            logger.error(f"❌ 任务 {task_id} 执行失败: {data.error_message[:100]}")
            send_alert_webhook(f"❌ 任务 {task_id} 执行失败: {data.error_message[:100]}")

        db.commit()
        log_action("update_task", task_id, data.status, data.result if data.result else "任务状态已更新", 0, task.shop_id)

        return {"status": "success", "task_id": task_id, "new_status": data.status, "result": data.result}
    finally:
        db.close()


@app.put("/confirm_post/{post_id}")
async def confirm_post(post_id: int):
    db = SessionLocal()
    try:
        post = db.query(MarketingPost).filter(MarketingPost.id == post_id).first()
        if not post:
            raise HTTPException(status_code=404, detail="帖子不存在")
        if post.status != "pending_review":
            raise HTTPException(status_code=400, detail=f"当前状态为 {post.status}，无法确认")

        post.status = "ready_to_exec"
        post.execute_time = datetime.now()
        db.commit()
        log_action("confirm_post", post_id, "success", "帖子已确认，等待执行", 0, post.shop_id)
        return {"status": "success", "post_id": post_id, "new_status": "ready_to_exec"}
    finally:
        db.close()


@app.post("/notify_new_dish_image")
async def notify_new_dish_image(data: dict, background_tasks: BackgroundTasks):
    logger.info(f"🖼️ [IMAGE ALERT] 新菜品图片已上传: {data.get('image_path')}")

    db = SessionLocal()
    try:
        system_prompt = f"""你是一位资深的餐饮店长，经营着名为"{RESTAURANT_NAME}"的餐厅。
        请根据新出餐的菜品图片，撰写一篇"今日新鲜出餐"主题的小红书笔记。
        风格活泼亲切，多用Emoji，正文约200字左右。
        输出格式：JSON，包含 title、content、hashtags
        """

        title = content = None
        hashtags = None
        try:
            result = call_hermes(system_prompt, "生成一篇「今日新鲜出餐」主题的小红书笔记，约200字")
            title = result.get("title")
            content = result.get("content")
            hashtags = result.get("hashtags")
        except Exception as e:
            logger.warning(f"⚠️ Hermes API调用失败: {e}")

        # 依次回退：Hermes 结果 → 视觉哨兵传入的模板 → 通用默认
        title = title or data.get("title") or f"【{RESTAURANT_NAME}】今日新鲜出餐！"
        content = content or data.get("content") or f"今日新鲜出炉的美味来啦！🔥\n\n新鲜食材，用心烹饪，每一口都是幸福的味道～\n\n快来{RESTAURANT_NAME}尝尝吧！✨"
        hashtags = hashtags or data.get("hashtags") or ["#今日出餐", "#新鲜美食", "#美食分享", "#吃货日常"]

        marketing_post = MarketingPost(
            shop_id=data.get("shop_id", SHOP_ID),
            review_id=None,
            title=title,
            content=content,
            hashtags=json.dumps(hashtags),
            status="pending_review",
            image_path=data.get("image_path"),
            review_tags=json.dumps(["出餐"]),
            task_type="xiaohongshu"
        )
        db.add(marketing_post)
        db.commit()

        log_action("image_upload", marketing_post.id, "success", "新菜品图片触发文案生成", 0)

        return {
            "status": "success",
            "post_id": marketing_post.id,
            "publish_command": {
                "command_id": f"publish_{marketing_post.id}_{int(time.time())}",
                "action": "create_draft",
                "platform": "xiaohongshu",
                "payload": {
                    "title": title,
                    "content": content,
                    "hashtags": hashtags,
                    "image_paths": [data.get("image_path")] if data.get("image_path") else [],
                    "save_as_draft": True
                },
                "selector_config": "skills/xiaohongshu_selector.json"
            }
        }
    finally:
        db.close()


@app.get("/get_pending_tasks")
async def get_pending_tasks(shop_id: str = None, task_type: str = None):
    db = SessionLocal()
    try:
        query = db.query(MarketingPost).filter(MarketingPost.status == "pending_review")
        if shop_id:
            query = query.filter(MarketingPost.shop_id == shop_id)
        if task_type:
            query = query.filter(MarketingPost.task_type == task_type)

        tasks = []
        for task in query.all():
            tasks.append({
                "id": task.id,
                "shop_id": task.shop_id,
                "review_id": task.review_id,
                "platform": task.platform,
                "title": task.title,
                "content": task.content,
                "hashtags": json.loads(task.hashtags) if task.hashtags else [],
                "image_path": task.image_path,
                "review_tags": json.loads(task.review_tags) if task.review_tags else [],
                "task_type": task.task_type,
                "priority": task.priority,
                "created_at": task.created_at
            })
        return {"count": len(tasks), "tasks": tasks}
    finally:
        db.close()


@app.post("/notify_suspended")
async def notify_suspended(data: dict):
    """执行器检测到反爬/异常时调用，店铺熔断挂起。"""
    shop_id = data.get("shop_id")
    reason = data.get("reason", "未知原因")
    if not shop_id:
        raise HTTPException(status_code=400, detail="缺少 shop_id")

    db = SessionLocal()
    try:
        lock = db.query(ShopLock).filter(ShopLock.shop_id == shop_id).first()
        if not lock:
            db.add(ShopLock(shop_id=shop_id, reason=reason, locked_at=datetime.now()))
            db.commit()
        log_action("shop_suspended", None, "alert", f"店铺已挂起: {reason}", 0, shop_id)
        send_alert_webhook(f"🔒 店铺 {shop_id} 已熔断挂起：{reason}")
        return {"status": "success", "shop_id": shop_id, "suspended": True, "reason": reason}
    finally:
        db.close()


@app.delete("/unlock/{shop_id}")
async def unlock_shop(shop_id: str):
    db = SessionLocal()
    try:
        lock = db.query(ShopLock).filter(ShopLock.shop_id == shop_id).first()
        if lock:
            db.delete(lock)
            db.commit()
        log_action("shop_unlock", None, "success", "店铺已解锁", 0, shop_id)
        return {"status": "success", "shop_id": shop_id, "suspended": False}
    finally:
        db.close()


@app.get("/shop_status")
async def shop_status():
    db = SessionLocal()
    try:
        locks = db.query(ShopLock).all()
        return {"suspended_shops": [{"shop_id": l.shop_id, "reason": l.reason, "locked_at": l.locked_at} for l in locks]}
    finally:
        db.close()


@app.post("/audit_log")
async def audit_log(data: AuditLogItem):
    """执行器上报审计日志（含执行截图路径），统一落库。"""
    db = SessionLocal()
    try:
        db.add(AuditLog(
            shop_id=data.shop_id, action=data.action, task_id=data.task_id,
            status=data.status, screenshot_path=data.screenshot_path,
            model_version=data.model_version, prompt_version=data.prompt_version,
            error_message=data.error_message, created_at=datetime.now()
        ))
        db.commit()
        return {"status": "success"}
    finally:
        db.close()


@app.post("/update_post_metrics/{post_id}")
async def update_post_metrics(post_id: int, data: PostMetricsItem):
    """效果回收：发布后回填笔记互动数据。"""
    db = SessionLocal()
    try:
        post = db.query(MarketingPost).filter(MarketingPost.id == post_id).first()
        if not post:
            raise HTTPException(status_code=404, detail="帖子不存在")
        post.likes = data.likes
        post.favorites = data.favorites
        post.comments = data.comments
        db.commit()
        log_action("update_metrics", post_id, "success",
                   f"互动数据: 赞{data.likes}/藏{data.favorites}/评{data.comments}", 0, post.shop_id)
        return {"status": "success", "post_id": post_id}
    finally:
        db.close()


@app.get("/get_system_logs")
async def get_system_logs(shop_id: str = None, limit: int = 50):
    db = SessionLocal()
    try:
        query = db.query(SystemLog).order_by(SystemLog.created_at.desc())
        if shop_id:
            query = query.filter(SystemLog.shop_id == shop_id)
        logs = query.limit(limit).all()
        return {"count": len(logs), "logs": [{
            "id": log.id, "shop_id": log.shop_id, "action": log.action,
            "target_id": log.target_id, "status": log.status, "message": log.message,
            "duration": log.duration, "created_at": log.created_at
        } for log in logs]}
    finally:
        db.close()


@app.get("/get_reviews")
async def get_reviews(shop_id: str = None, skip: int = 0, limit: int = 10, rating_filter: float = None):
    db = SessionLocal()
    try:
        query = db.query(Review)
        if shop_id:
            query = query.filter(Review.shop_id == shop_id)
        if rating_filter:
            query = query.filter(Review.rating == rating_filter)
        reviews = query.offset(skip).limit(limit).all()
        return {"count": len(reviews), "reviews": [{
            "id": review.id, "shop_id": review.shop_id, "platform": review.platform,
            "customer_name": review.customer_name, "rating": review.rating,
            "content": review.content, "review_time": review.review_time,
            "image_urls": json.loads(review.image_urls) if review.image_urls else [],
            "created_at": review.created_at, "is_alert": review.is_alert,
            "tags": json.loads(review.tags) if review.tags else []
        } for review in reviews]}
    finally:
        db.close()


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(shop_id: str = None):
    db = SessionLocal()
    try:
        query_reviews = db.query(Review)
        query_posts = db.query(MarketingPost)
        query_logs = db.query(SystemLog)

        if shop_id:
            query_reviews = query_reviews.filter(Review.shop_id == shop_id)
            query_posts = query_posts.filter(MarketingPost.shop_id == shop_id)
            query_logs = query_logs.filter(SystemLog.shop_id == shop_id)

        today = datetime.now().date()
        today_reviews = query_reviews.filter(Review.created_at >= datetime(today.year, today.month, today.day)).count()
        alert_count = query_reviews.filter(Review.is_alert == True).count()
        published_count = query_posts.filter(MarketingPost.status == "completed").filter(MarketingPost.created_at >= datetime(today.year, today.month, today.day)).count()
        pending_posts = query_posts.filter(MarketingPost.status == "pending_review").count()
        ready_posts = query_posts.filter(MarketingPost.status == "ready_to_exec").count()

        recent_reviews = query_reviews.order_by(Review.created_at.desc()).limit(5).all()
        recent_posts = query_posts.order_by(MarketingPost.created_at.desc()).limit(8).all()
        recent_logs = query_logs.order_by(SystemLog.created_at.desc()).limit(20).all()

        review_cards = ""
        for review in recent_reviews:
            rating_color = "#2ed573" if review.rating >= 4 else "#ffa502" if review.rating >= 3 else "#ff4757"
            post = db.query(MarketingPost).filter(MarketingPost.review_id == review.id).first()
            reply_preview = post.content[:50] + "..." if post else "等待生成..."

            review_cards += f"""
        <div class="review-card">
            <div class="review-header">
                <span class="rating" style="color: {rating_color};">{'⭐' * int(review.rating)}</span>
                <span class="customer">{review.customer_name}</span>
                <span class="time">{review.created_at.strftime('%H:%M')}</span>
            </div>
            <p class="review-content">{review.content}</p>
            <div class="reply-preview">
                <div class="preview-label">AI回复预览:</div>
                <p>{reply_preview}</p>
            </div>
        </div>
        """

        post_cards = ""
        for post in recent_posts:
            status_color = "#ffa502" if post.status == "pending_review" else "#2ed573" if post.status == "ready_to_exec" else "#ff4757" if post.status == "failed" else "#999"
            status_bg = "#fff5eb" if post.status == "pending_review" else "#ebffeb" if post.status == "ready_to_exec" else "#2a1a2e" if post.status == "failed" else "#f8f8f8"
            status_text = {"pending_review": "待审核", "ready_to_exec": "待执行", "completed": "已完成", "failed": "失败"}.get(post.status, post.status)
            priority_badge = f'<span style="background: #e74c3c; color: white; padding: 2px 6px; border-radius: 4px; font-size: 12px;">优先级{post.priority}</span>' if post.priority else ""

            post_cards += f"""
        <div class="post-card" style="background: {status_bg};">
            <div class="post-header">
                <span class="status" style="color: {status_color};">{status_text}</span>
                {priority_badge}
            </div>
            <h3>{post.title}</h3>
            <p>{(post.content or '')[:60]}...</p>
            <div class="post-actions">
                {post.status == 'pending_review' and f'<button onclick="confirmPost({post.id})" style="background: #2ed573; color: white; border: none; padding: 6px 12px; border-radius: 4px; cursor: pointer;">确认发布</button>' or ''}
            </div>
        </div>
        """

        log_lines = ""
        for log in recent_logs:
            status_color = "#2ed573" if log.status == "success" else "#ff4757" if log.status == "alert" else "#ffa502"
            log_lines += f'<div class="log-line"><span class="log-time">{log.created_at.strftime("%H:%M:%S")}</span><span class="log-status" style="color: {status_color};">[{log.status}]</span><span class="log-message">{log.message}</span></div>'

        html = f"""
    <!DOCTYPE html>
    <html lang="zh-CN">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>{RESTAURANT_NAME} - 作战指挥室</title>
        <style>
            * {{ box-sizing: border-box; }}
            body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; margin: 0; padding: 20px; background: #1a1a2e; color: #fff; }}
            .header {{ background: linear-gradient(135deg, #e94560, #ff6b6b); padding: 25px; border-radius: 12px; margin-bottom: 20px; }}
            .header h1 {{ margin: 0; font-size: 28px; display: flex; align-items: center; gap: 10px; }}
            .header p {{ margin: 5px 0 0; opacity: 0.8; }}
            .stats {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 15px; margin-bottom: 20px; }}
            .stat-card {{ background: #16213e; padding: 20px; border-radius: 10px; text-align: center; }}
            .stat-value {{ font-size: 36px; font-weight: bold; color: #e94560; }}
            .stat-label {{ color: #888; font-size: 13px; margin-top: 5px; }}
            .main-content {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin-bottom: 20px; }}
            .section {{ background: #16213e; padding: 20px; border-radius: 10px; }}
            .section h2 {{ margin: 0 0 15px; font-size: 18px; display: flex; align-items: center; gap: 8px; }}
            .review-card {{ background: #0f3460; padding: 15px; border-radius: 8px; margin-bottom: 10px; }}
            .review-header {{ display: flex; align-items: center; gap: 10px; margin-bottom: 8px; }}
            .rating {{ font-size: 16px; }}
            .customer {{ font-weight: 600; }}
            .time {{ margin-left: auto; color: #888; font-size: 12px; }}
            .review-content {{ margin: 0 0 10px; color: #ccc; font-size: 14px; }}
            .reply-preview {{ background: rgba(255,255,255,0.05); padding: 10px; border-radius: 6px; margin-bottom: 10px; }}
            .preview-label {{ font-size: 12px; color: #e94560; margin-bottom: 5px; }}
            .reply-preview p {{ margin: 0; font-size: 13px; color: #999; }}
            .post-card {{ padding: 15px; border-radius: 8px; margin-bottom: 10px; }}
            .post-header {{ display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }}
            .status {{ font-weight: 600; }}
            .post-card h3 {{ margin: 0 0 8px; font-size: 15px; color: #fff; }}
            .post-card p {{ margin: 0 0 10px; font-size: 13px; color: #888; }}
            .log-container {{ background: #0f0f0f; padding: 15px; border-radius: 10px; }}
            .log-container h2 {{ margin: 0 0 15px; font-size: 18px; }}
            .log-window {{ background: #0a0a0a; height: 200px; overflow-y: auto; padding: 10px; border-radius: 6px; font-family: 'Monaco', monospace; font-size: 13px; }}
            .log-line {{ display: flex; gap: 10px; margin-bottom: 5px; }}
            .log-time {{ color: #666; }}
            .log-status {{ font-weight: 600; }}
            .log-message {{ color: #ccc; }}
            button:hover {{ opacity: 0.8; }}
        </style>
    </head>
    <body>
        <div class="header">
            <h1>⚔️ {RESTAURANT_NAME} - 作战指挥室</h1>
            <p>实时监控 · 智能营销 · 数据驱动</p>
        </div>

        <div class="stats">
            <div class="stat-card">
                <div class="stat-value">{today_reviews}</div>
                <div class="stat-label">今日点评</div>
            </div>
            <div class="stat-card">
                <div class="stat-value" style="color: #ff4757;">{alert_count}</div>
                <div class="stat-label">待处理差评</div>
            </div>
            <div class="stat-card">
                <div class="stat-value" style="color: #ffa502;">{pending_posts}</div>
                <div class="stat-label">待审核文案</div>
            </div>
            <div class="stat-card">
                <div class="stat-value" style="color: #2ed573;">{ready_posts}</div>
                <div class="stat-label">待执行任务</div>
            </div>
            <div class="stat-card">
                <div class="stat-value" style="color: #00d9ff;">{published_count}</div>
                <div class="stat-label">今日发布</div>
            </div>
        </div>

        <div class="main-content">
            <div class="section">
                <h2>📡 实时任务流</h2>
                {review_cards if review_cards else '<p style="color: #666; text-align: center;">暂无实时数据</p>'}
            </div>

            <div class="section">
                <h2>📝 待办清单</h2>
                {post_cards if post_cards else '<p style="color: #666; text-align: center;">暂无待办任务</p>'}
            </div>
        </div>

        <div class="log-container">
            <h2>📊 执行日志终端</h2>
            <div class="log-window" id="logWindow">
                {log_lines}
            </div>
        </div>

        <script>
            async function confirmPost(postId) {{
                const response = await fetch(`/confirm_post/${{postId}}`, {{ method: 'PUT' }});
                const result = await response.json();
                if (result.status === 'success') {{
                    alert('确认成功！任务已加入执行队列');
                    location.reload();
                }} else {{
                    alert('操作失败');
                }}
            }}

            setInterval(() => {{
                fetch('/get_system_logs?limit=20')
                    .then(r => r.json())
                    .then(data => {{
                        const logWindow = document.getElementById('logWindow');
                        let html = '';
                        data.logs.forEach(log => {{
                            const color = log.status === 'success' ? '#2ed573' : log.status === 'alert' ? '#ff4757' : '#ffa502';
                            html += `<div class="log-line"><span class="log-time">${{new Date(log.created_at).toLocaleTimeString()}}</span><span class="log-status" style="color: ${{color}};">[${{log.status}}]</span><span class="log-message">${{log.message}}</span></div>`;
                        }});
                        logWindow.innerHTML = html;
                        logWindow.scrollTop = logWindow.scrollHeight;
                    }});
            }}, 3000);
        </script>
    </body>
    </html>
    """

        return HTMLResponse(content=html)
    finally:
        db.close()


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("FASTAPI_PORT", 8081))
    uvicorn.run(app, host="0.0.0.0", port=port)
