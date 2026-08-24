import time
import requests
import os
import json
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

FASTAPI_URL = os.getenv("FASTAPI_URL", "http://localhost:8081")
WATCH_FOLDER = os.getenv("WATCH_FOLDER", "./media/dishes/")

DISH_KEYWORDS = {
    "hongshaorou": ["红烧肉", "东坡肉", "秘制肉", "招牌肉"],
    "huoguo": ["火锅", "锅底", "涮肉", "麻辣"],
    "xiaochi": ["小吃", "点心", "甜品", "甜点"],
    "caipu": ["菜品", "招牌", "特色", "菜"],
    "huanjing": ["环境", "装修", "氛围", "干净"],
    "fuwu": ["服务", "态度", "热情", "周到"]
}

COPYWRITING_TEMPLATES = {
    "hongshaorou": {
        "title": "🔥今日新鲜出锅！秘制红烧肉来啦！",
        "content": "姐妹们！今天的红烧肉新鲜出锅啦！\n\n选用上等五花肉，慢火炖煮2小时，肥而不腻，入口即化！\n\n📍{restaurant_name}\n#今日出餐 #红烧肉 #美食分享",
        "hashtags": ["#红烧肉", "#今日出餐", "#美食探店", "#吃货日常"]
    },
    "huoguo": {
        "title": "🍲火锅控必看！今日锅底新鲜熬制！",
        "content": "火锅控们看过来！今日锅底新鲜熬制8小时！\n\n麻辣鲜香，越煮越入味，配上新鲜食材绝了！\n\n📍{restaurant_name}\n#火锅 #今日出餐 #美食分享",
        "hashtags": ["#火锅", "#今日出餐", "#美食探店", "#火锅控"]
    },
    "xiaochi": {
        "title": "🧁今日甜品上新！颜值与美味并存！",
        "content": "今日甜品上新啦！颜值超高，味道更是绝绝子！\n\n每一口都是幸福的味道，快来尝尝吧！\n\n📍{restaurant_name}\n#甜品 #今日出餐 #美食分享",
        "hashtags": ["#甜品", "#今日出餐", "#美食探店", "#下午茶"]
    },
    "caipu": {
        "title": "✨今日招牌菜新鲜出炉！必点！",
        "content": "今日招牌菜新鲜出炉！\n\n每一道都是我们的拿手好菜，吃过的都说好！\n\n📍{restaurant_name}\n#招牌菜 #今日出餐 #美食分享",
        "hashtags": ["#招牌菜", "#今日出餐", "#美食探店", "#必吃"]
    },
    "huanjing": {
        "title": "🌿温馨小店，给你家的感觉！",
        "content": "来看看我们温馨的小店！\n\n干净整洁的环境，舒适的用餐体验，就像在家吃饭一样！\n\n📍{restaurant_name}\n#环境 #餐厅 #美食探店",
        "hashtags": ["#环境", "#餐厅", "#美食探店", "#打卡"]
    }
}

class ImageHandler(FileSystemEventHandler):
    def __init__(self):
        self.restaurant_name = os.getenv("RESTAURANT_NAME", "张小菜")
    
    def extract_dish_tag(self, filename):
        filename_lower = filename.lower()
        
        for category, keywords in DISH_KEYWORDS.items():
            for keyword in keywords:
                if keyword in filename_lower or keyword.lower() in filename_lower:
                    return category
        
        return "caipu"
    
    def match_template(self, dish_tag):
        return COPYWRITING_TEMPLATES.get(dish_tag, COPYWRITING_TEMPLATES["caipu"])
    
    def on_created(self, event):
        if not event.is_directory:
            file_path = event.src_path
            if file_path.lower().endswith(('.jpg', '.jpeg', '.png', '.gif')):
                print(f"🖼️ 检测到新图片: {file_path}")
                self.process_new_image(file_path)
    
    def on_modified(self, event):
        if not event.is_directory:
            file_path = event.src_path
            if file_path.lower().endswith(('.jpg', '.jpeg', '.png', '.gif')):
                print(f"🔄 图片已更新: {file_path}")
    
    def process_new_image(self, image_path):
        filename = os.path.basename(image_path)
        dish_tag = self.extract_dish_tag(filename)
        template = self.match_template(dish_tag)
        
        print(f"🏷️ 识别菜品标签: {dish_tag}")
        print(f"📝 使用文案模板: {template['title']}")
        
        self.send_to_backend(image_path, dish_tag, template)
    
    def send_to_backend(self, image_path, dish_tag, template):
        try:
            content = template["content"].format(restaurant_name=self.restaurant_name)
            
            response = requests.post(
                f"{FASTAPI_URL}/notify_new_dish_image",
                json={
                    "image_path": image_path,
                    "timestamp": datetime.now().isoformat(),
                    "dish_tag": dish_tag,
                    "title": template["title"],
                    "content": content,
                    "hashtags": template["hashtags"]
                },
                timeout=10
            )
            response.raise_for_status()
            result = response.json()
            print(f"✅ 图片通知成功，生成帖子ID: {result.get('post_id')}")
        except Exception as e:
            print(f"❌ 图片通知失败: {e}")

def main():
    if not os.path.exists(WATCH_FOLDER):
        os.makedirs(WATCH_FOLDER, exist_ok=True)
        print(f"📁 创建监控文件夹: {WATCH_FOLDER}")
    
    event_handler = ImageHandler()
    observer = Observer()
    observer.schedule(event_handler, WATCH_FOLDER, recursive=False)
    
    print(f"👁️ 视觉哨兵已启动，监控文件夹: {WATCH_FOLDER}")
    print(f"📡 连接后端: {FASTAPI_URL}")
    print(f"🏠 餐厅名称: {os.getenv('RESTAURANT_NAME', '张小菜')}")
    print("按 Ctrl+C 停止监控...")
    
    observer.start()
    
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
        print("\n👋 视觉哨兵已停止")
    
    observer.join()

if __name__ == "__main__":
    main()