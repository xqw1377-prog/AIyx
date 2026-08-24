from fastapi import FastAPI
from pydantic import BaseModel
import random

app = FastAPI(title="Hermes Mock API", version="2.0")


class GenerationRequest(BaseModel):
    """与 main.py 的 call_hermes 协议对齐：
    请求 {system_prompt, user_prompt, max_tokens}
    响应 {titles, title, content, hashtags, reply_content}"""
    system_prompt: str = ""
    user_prompt: str = ""
    max_tokens: int = 500

    # 兼容旧调用方（xiaohongshu_publisher 等遗留脚本）
    rating: float = 5.0
    content: str = ""
    keywords: list = []
    type: str = "general"
    image_count: int = 0


@app.post("/generate")
async def generate_content(request: GenerationRequest):
    is_apology = "差评" in request.system_prompt or "道歉" in request.system_prompt
    source_content = request.content or request.user_prompt

    if is_apology:
        return {
            "reply_content": (
                "朋友，您好！非常抱歉这次用餐体验让您不满意，您的每一条反馈我们都认真记下了。"
                "为表达歉意，下次到店我们赠送一份招牌甜品，也想当面听听您的建议。"
                "方便的话加店长微信，我们第一时间为您安排。期待您的再次光临！"
            )
        }

    titles = [
        "绝了！这家店我能天天来！",
        "挖到宝了！人均XX吃到撑",
        "本地人私藏的宝藏餐厅",
        "打卡网红餐厅，果然名不虚传",
        "被闺蜜按头安利的神仙餐厅",
        "这家店的XX真的绝绝子！",
        "终于吃到传说中的XX了",
        "年度最佳餐厅没有之一！"
    ]

    templates = [
        "{content}\n\n真的太好吃了，每一口都是惊喜！强烈推荐给姐妹们～\n\n环境也超棒，拍照超出片！",
        "今天和朋友来打卡这家店，真的被惊艳到了！\n\n{content}\n\n性价比超高，下次还要来！",
        "发现一家宝藏餐厅！{content}\n\n服务态度很好，菜品也很新鲜，爱了爱了！",
        "来旅游必打卡的餐厅！{content}\n\n本地人都推荐的店，果然没错！"
    ]

    hashtags_pool = [
        "#美食探店", "#宝藏餐厅", "#吃货日常", "#打卡网红店",
        "#美食分享", "#周末去哪儿", "#同城美食", "#必吃榜",
        "#美食推荐", "#探店日记", "#跟我来探店", "#小红书美食"
    ]

    selected_title = random.choice(titles)
    selected_template = random.choice(templates)

    if request.keywords:
        selected_title = selected_title.replace("XX", request.keywords[0])
    else:
        selected_title = selected_title.replace("XX", "招牌菜")

    body = source_content[:200] + "..." if len(source_content) > 200 else source_content
    content = selected_template.format(content=body)

    selected_hashtags = random.sample(hashtags_pool, min(8, len(hashtags_pool)))
    if request.keywords:
        for kw in request.keywords[:3]:
            selected_hashtags.append(f"#{kw}")

    return {
        "titles": [selected_title] + random.sample(titles, 2),
        "title": selected_title,
        "content": content,
        "hashtags": selected_hashtags,
        "reply_content": ""
    }


if __name__ == "__main__":
    import uvicorn
    import os
    port = int(os.getenv("HERMES_PORT", 8001))
    uvicorn.run(app, host="0.0.0.0", port=port)
