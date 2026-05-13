from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.options import Options
import requests
import time
import json

class DianpingReviewCrawler:
    def __init__(self, username, password, store_url, api_url="http://localhost:8000/api/receive-review"):
        self.username = username
        self.password = password
        self.store_url = store_url
        self.api_url = api_url
        self.driver = None
        
    def init_driver(self):
        chrome_options = Options()
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--start-maximized")
        self.driver = webdriver.Chrome(options=chrome_options)
    
    def login(self):
        self.driver.get("https://account.meituan.com/login")
        time.sleep(2)
        
        try:
            phone_input = WebDriverWait(self.driver, 10).until(
                EC.presence_of_element_located((By.ID, "mobile"))
            )
            phone_input.send_keys(self.username)
            
            pwd_input = self.driver.find_element(By.ID, "password")
            pwd_input.send_keys(self.password)
            
            login_btn = self.driver.find_element(By.ID, "submit-btn")
            login_btn.click()
            
            time.sleep(5)
            return True
        except Exception as e:
            print(f"Login failed: {e}")
            return False
    
    def navigate_to_reviews(self):
        self.driver.get(self.store_url)
        time.sleep(3)
        
        try:
            review_tab = WebDriverWait(self.driver, 10).until(
                EC.element_to_be_clickable((By.XPATH, "//a[contains(text(),'评价')]"))
            )
            review_tab.click()
            time.sleep(2)
            return True
        except Exception as e:
            print(f"Navigate to reviews failed: {e}")
            return False
    
    def parse_reviews(self):
        reviews = []
        
        try:
            review_items = WebDriverWait(self.driver, 10).until(
                EC.presence_of_all_elements_located((By.CLASS_NAME, "review-item"))
            )
            
            for item in review_items:
                try:
                    rating = item.find_element(By.CLASS_NAME, "star").get_attribute("title")
                    rating = float(rating.replace("星", ""))
                    
                    content = item.find_element(By.CLASS_NAME, "review-content").text
                    
                    images = []
                    img_elements = item.find_elements(By.CLASS_NAME, "review-img")
                    for img in img_elements:
                        img_url = img.get_attribute("src")
                        if img_url:
                            images.append(img_url)
                    
                    username = item.find_element(By.CLASS_NAME, "user-name").text
                    review_time = item.find_element(By.CLASS_NAME, "review-time").text
                    
                    reviews.append({
                        "rating": rating,
                        "content": content,
                        "images": images,
                        "username": username,
                        "review_time": review_time
                    })
                except Exception as e:
                    print(f"Parse review item failed: {e}")
                    continue
            
            return reviews
        except Exception as e:
            print(f"Parse reviews failed: {e}")
            return []
    
    def send_to_api(self, reviews):
        for review in reviews:
            try:
                response = requests.post(
                    self.api_url,
                    json=review,
                    timeout=10
                )
                response.raise_for_status()
                print(f"Sent review successfully: {response.json()}")
            except Exception as e:
                print(f"Send to API failed: {e}")
    
    def run(self):
        try:
            self.init_driver()
            if not self.login():
                return
            
            if not self.navigate_to_reviews():
                return
            
            reviews = self.parse_reviews()
            if reviews:
                self.send_to_api(reviews)
                print(f"Total {len(reviews)} reviews sent to API")
        finally:
            if self.driver:
                self.driver.quit()

if __name__ == "__main__":
    config = {
        "username": "YOUR_DIANPING_PHONE",
        "password": "YOUR_DIANPING_PASSWORD",
        "store_url": "https://www.dianping.com/shop/YOUR_SHOP_ID",
        "api_url": "http://localhost:8000/api/receive-review"
    }
    
    crawler = DianpingReviewCrawler(
        username=config["username"],
        password=config["password"],
        store_url=config["store_url"],
        api_url=config["api_url"]
    )
    crawler.run()