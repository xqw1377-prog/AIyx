from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from sqlalchemy import create_engine, Column, Integer, String, Text, Float, DateTime
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from datetime import datetime
import requests
import time
import json
import os

DATABASE_URL = "sqlite:///./reviews.db"
HERMES_API_URL = "http://localhost:8001/generate"
MENU_IMAGES_PATH = "./menu_images/"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

class Review(Base):
    __tablename__ = "reviews"
    id = Column(Integer, primary_key=True, index=True)
    rating = Column(Float, nullable=False)
    content = Column(Text, nullable=False)
    images = Column(String)
    username = Column(String)
    review_time = Column(DateTime)
    created_at = Column(DateTime, default=datetime.now)
    processed = Column(Integer, default=0)

class GeneratedContent(Base):
    __tablename__ = "generated_content"
    id = Column(Integer, primary_key=True, index=True)
    review_id = Column(Integer)
    title = Column(String)
    content = Column(Text)
    hashtags = Column(String)
    created_at = Column(DateTime, default=datetime.now)
    published = Column(Integer, default=0)

Base.metadata.create_all(bind=engine)

class XiaohongshuPublisher:
    def __init__(self):
        self.driver = None
        self.db = SessionLocal()
    
    def init_driver(self):
        chrome_options = Options()
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--start-maximized")
        self.driver = webdriver.Chrome(options=chrome_options)
    
    def extract_keywords(self, content):
        keywords = []
        food_keywords = ["火锅", "烤肉", "海鲜", "牛排", "甜点", "奶茶", "披萨", "寿司", "拉面", "汉堡"]
        positive_words = ["好吃", "美味", "绝了", "推荐", "必点", "惊艳", "正宗", "地道"]
        
        for kw in food_keywords:
            if kw in content:
                keywords.append(kw)
        
        for word in positive_words:
            if word in content:
                keywords.append(word)
        
        return keywords[:5]
    
    def get_menu_images(self, keywords):
        images = []
        if os.path.exists(MENU_IMAGES_PATH):
            for filename in os.listdir(MENU_IMAGES_PATH):
                if any(kw in filename for kw in keywords):
                    images.append(os.path.join(MENU_IMAGES_PATH, filename))
        return images[:9]
    
    def generate_content(self, review):
        keywords = self.extract_keywords(review.content)
        menu_images = self.get_menu_images(keywords)
        
        try:
            response = requests.post(
                HERMES_API_URL,
                json={
                    "rating": review.rating,
                    "content": review.content,
                    "keywords": keywords,
                    "type": "xiaohongshu",
                    "image_count": len(menu_images)
                },
                timeout=30
            )
            response.raise_for_status()
            result = response.json()
            
            return {
                "title": result.get("title", "发现宝藏餐厅"),
                "content": result.get("content", review.content),
                "hashtags": result.get("hashtags", ["#美食探店", "#宝藏餐厅"]),
                "images": menu_images
            }
        except Exception as e:
            default_hashtags = ["#美食探店", "#宝藏餐厅", "#吃货日常"] + [f"#{kw}" for kw in keywords]
            return {
                "title": f"挖到宝了！这家店的{keywords[0] if keywords else '菜'}绝了",
                "content": f"今天来打卡一家超棒的餐厅！\n\n{review.content}\n\n真的太好吃了，强烈推荐给大家！",
                "hashtags": default_hashtags[:10],
                "images": menu_images
            }
    
    def login_xiaohongshu(self):
        self.driver.get("https://www.xiaohongshu.com/login")
        time.sleep(5)
        print("请手动完成小红书登录，登录后按任意键继续...")
        input()
    
    def publish_note(self, content_data):
        self.driver.get("https://creator.xiaohongshu.com/publish/note")
        time.sleep(3)
        
        try:
            upload_btn = WebDriverWait(self.driver, 10).until(
                EC.element_to_be_clickable((By.XPATH, "//button[contains(text(),'上传图片')]"))
            )
            upload_btn.click()
            time.sleep(2)
            
            if content_data["images"]:
                file_input = self.driver.find_element(By.CLASS_NAME, "upload-input")
                for img_path in content_data["images"]:
                    file_input.send_keys(os.path.abspath(img_path))
                    time.sleep(1)
            
            title_input = WebDriverWait(self.driver, 10).until(
                EC.presence_of_element_located((By.NAME, "title"))
            )
            title_input.send_keys(content_data["title"])
            
            content_input = self.driver.find_element(By.NAME, "content")
            content_input.send_keys(content_data["content"])
            
            hashtag_input = self.driver.find_element(By.NAME, "hashtags")
            for tag in content_data["hashtags"]:
                hashtag_input.send_keys(tag)
                hashtag_input.send_keys(Keys.ENTER)
                time.sleep(0.5)
            
            time.sleep(3)
            print("内容已填入，请检查并手动点击发布按钮")
            
        except Exception as e:
            print(f"Publish note failed: {e}")
    
    def process_five_star_reviews(self):
        five_star_reviews = self.db.query(Review).filter(
            Review.rating == 5.0,
            Review.processed == 0
        ).all()
        
        if not five_star_reviews:
            print("没有新的5星好评")
            return
        
        self.init_driver()
        self.login_xiaohongshu()
        
        for review in five_star_reviews:
            print(f"Processing review {review.id}...")
            content_data = self.generate_content(review)
            
            db_content = GeneratedContent(
                review_id=review.id,
                title=content_data["title"],
                content=content_data["content"],
                hashtags=json.dumps(content_data["hashtags"])
            )
            self.db.add(db_content)
            
            self.publish_note(content_data)
            
            review.processed = 1
            self.db.commit()
            
            print(f"Review {review.id} processed successfully")
            time.sleep(5)
        
        self.driver.quit()
    
    def run(self):
        self.process_five_star_reviews()

if __name__ == "__main__":
    publisher = XiaohongshuPublisher()
    publisher.run()