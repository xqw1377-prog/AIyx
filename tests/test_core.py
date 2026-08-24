"""核心纯逻辑测试：优先级打分、标签提取、Hermes 响应解析、品牌配置读取。"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from brand_config import get_brand, get_global_rules


def test_calculate_priority_high_value():
    from main import calculate_priority
    # 回头客(+10) + 5星好评基准5 + 带图(+3) = 18
    assert calculate_priority("每周都来吃，红烧肉绝了", 5.0, has_images=True) == 18


def test_calculate_priority_bad_review():
    from main import calculate_priority
    # 2星: 5 + 5 + 3 = 13
    assert calculate_priority("难吃", 2.0) == 13


def test_calculate_priority_capped_at_20():
    from main import calculate_priority
    assert calculate_priority("回头客常来，环境好", 1.0, has_images=True) == 20


def test_extract_tags():
    from main import extract_tags
    tags = extract_tags("味道好，服务热情，环境干净")
    assert tags == ["口味好", "服务棒", "环境美"]


def test_parse_titles_accepts_both_shapes():
    from main import parse_titles
    assert parse_titles({"titles": ["a", "b"]}, ["x"]) == ["a", "b"]
    assert parse_titles({"title": "only"}, ["x"]) == ["only"]
    assert parse_titles({}, ["fallback"]) == ["fallback"]


def test_brand_config_reads_nested_structure():
    """回归测试：品牌配置嵌套在 brands.{shop_id} 下，顶层读取曾导致全部落到默认值。"""
    brand = get_brand("zhangxiaocai")
    assert brand["name"] == "张小菜"
    assert "现炒" in brand["core_selling_points"]
    assert len(brand["taboos"]) > 0
    assert brand["contact_info"].get("wechat") == "zhangxiaocai_official"

    brand2 = get_brand("denglichifan")
    assert brand2["name"] == "等里吃饭"

    # 未知店铺回落到默认品牌
    brand3 = get_brand("unknown_shop")
    assert brand3["name"] == "张小菜"


def test_global_rules_sensitive_words_loaded():
    """回归测试：安全监控曾读错键名（safety_rules vs global_rules）导致敏感词库为空。"""
    rules = get_global_rules()
    assert "政治" in rules["sensitive_words"]
    assert rules["max_posts_per_hour"] == 5
