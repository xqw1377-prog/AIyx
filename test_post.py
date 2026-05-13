import requests
import json
from datetime import datetime

def test_receive_review():
    url = "http://localhost:8000/receive_review"
    
    test_data = {
        "shop_id": "zhangxiaocai",
        "platform": "大众点评",
        "customer_name": "吃货小王",
        "rating": 5.0,
        "content": "这家店的红烧肉太绝了！环境也很好，服务员态度热情周到，下次还会再来！",
        "review_time": datetime.now().isoformat(),
        "image_urls": [],
        "is_replied": False,
        "tags": [],
        "crawl_time": datetime.now().isoformat()
    }
    
    print("📤 发送测试评价...")
    print(f"数据: {json.dumps(test_data, ensure_ascii=False, indent=2)}")
    
    try:
        response = requests.post(url, json=test_data, timeout=10)
        response.raise_for_status()
        result = response.json()
        print(f"\n✅ 响应成功:")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        
        if result.get("triggered_marketing"):
            print("\n⏳ 等待 Hermes 生成文案...")
            import time
            time.sleep(3)
            
            pending_url = "http://localhost:8000/get_pending_tasks"
            pending_response = requests.get(pending_url, timeout=10)
            pending_result = pending_response.json()
            
            if pending_result["count"] > 0:
                print(f"🎉 已生成 {pending_result['count']} 条待审核文案")
                for task in pending_result["tasks"]:
                    print(f"\n标题: {task['title']}")
                    print(f"内容: {task['content'][:100]}...")
                    print(f"标签: {task['hashtags']}")
                    print(f"图片: {task['image_path']}")
    
    except Exception as e:
        print(f"❌ 测试失败: {e}")

def test_fetch_tasks():
    url = "http://localhost:8000/fetch_tasks"
    
    print("\n🔄 测试获取待执行任务...")
    
    try:
        response = requests.get(url, timeout=10)
        result = response.json()
        print(f"待执行任务数: {result['count']}")
        if result['count'] > 0:
            for task in result['tasks']:
                print(f"\n任务ID: {task['task_id']}")
                print(f"类型: {task['task_type']}")
                print(f"目标URL: {task['payload']['target_url']}")
    except Exception as e:
        print(f"❌ 获取任务失败: {e}")

if __name__ == "__main__":
    test_receive_review()
    test_fetch_tasks()