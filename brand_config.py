"""品牌配置统一加载。

config/brand_identity.json 的真实结构是:
  {"brands": {"zhangxiaocai": {...}, ...}, "global_rules": {...}}
之前 main.py 按顶层键读取导致品牌调性/禁忌全部落到默认值，
safety_monitor 读 safety_rules（实际叫 global_rules）导致敏感词库为空——
本模块是唯一正确的读取入口。
"""
import json
import os
import threading

_LOCK = threading.Lock()
_CACHE = {}

DEFAULT_BRAND = {
    "name": "张小菜",
    "brand_voice": "热情、接地气、像朋友聊天",
    "greeting_style": "朋友，您好！",
    "closing_style": "期待您的再次光临！",
    "core_selling_points": [],
    "taboos": [],
    "xiaohongshu_style": {"hashtags": ["#美食探店", "#宝藏餐厅", "#吃货日常"]},
    "contact_info": {},
    "asset_path": "assets/images/",
}

DEFAULT_GLOBAL_RULES = {
    "sensitive_words": [],
    "max_posts_per_hour": 5,
    "cool_down_minutes": 60,
    "bad_review_threshold": 3,
}


def _load_file():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config", "brand_identity.json")
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"⚠️ 读取品牌配置失败: {e}")
        return {}


def get_brand(shop_id: str) -> dict:
    """返回合并默认值后的单店铺品牌配置（浅合并）。"""
    with _LOCK:
        if "raw" not in _CACHE:
            _CACHE["raw"] = _load_file()
    brand = _CACHE["raw"].get("brands", {}).get(shop_id, {})
    merged = dict(DEFAULT_BRAND)
    merged.update(brand)
    return merged


def get_global_rules() -> dict:
    with _LOCK:
        if "raw" not in _CACHE:
            _CACHE["raw"] = _load_file()
    rules = dict(DEFAULT_GLOBAL_RULES)
    rules.update(_CACHE["raw"].get("global_rules", {}))
    return rules
