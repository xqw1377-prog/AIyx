import json
import time
import os
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.options import Options

class OpenClawEngine:
    def __init__(self, selector_config_path):
        self.selector_config = self.load_config(selector_config_path)
        self.driver = None
    
    def load_config(self, config_path):
        with open(config_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    
    def init_driver(self):
        chrome_options = Options()
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--start-maximized")
        self.driver = webdriver.Chrome(options=chrome_options)
    
    def get_selector(self, section, selector_name):
        if section in self.selector_config and 'selectors' in self.selector_config[section]:
            return self.selector_config[section]['selectors'].get(selector_name)
        return None
    
    def login(self, username, password):
        login_config = self.selector_config.get('login', {})
        url = login_config.get('url', '')
        if not url:
            print("❌ 登录URL未配置")
            return False
        
        self.driver.get(url)
        time.sleep(2)
        
        try:
            phone_input = WebDriverWait(self.driver, 10).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, self.get_selector('login', 'phone_input')))
            )
            phone_input.send_keys(username)
            
            pwd_input = self.driver.find_element(By.CSS_SELECTOR, self.get_selector('login', 'password_input'))
            pwd_input.send_keys(password)
            
            submit_btn = self.driver.find_element(By.CSS_SELECTOR, self.get_selector('login', 'submit_button'))
            submit_btn.click()
            
            time.sleep(5)
            print("✅ 登录成功")
            return True
        except Exception as e:
            print(f"❌ 登录失败: {e}")
            return False
    
    def execute_action(self, action_name, params=None):
        actions = self.selector_config.get('actions', {})
        action = actions.get(action_name)
        
        if not action:
            print(f"❌ 未找到动作: {action_name}")
            return None
        
        print(f"🚀 执行动作: {action.get('name', action_name)}")
        steps = action.get('steps', [])
        
        for step in steps:
            step_action = step.get('action')
            selector_name = step.get('selector')
            url = step.get('url')
            text = step.get('text', '')
            seconds = step.get('seconds', 1)
            files = step.get('files', [])
            tags = step.get('tags', [])
            
            if params:
                text = text.format(**params)
                if isinstance(files, str):
                    files = files.format(**params)
                    files = json.loads(files) if files.startswith('[') else [files]
            
            try:
                if step_action == 'navigate':
                    self.driver.get(url)
                    print(f"    🌐 导航到: {url}")
                
                elif step_action == 'click':
                    selector = self.get_selector('publish_page', selector_name)
                    if selector.startswith('//'):
                        element = WebDriverWait(self.driver, 10).until(
                            EC.element_to_be_clickable((By.XPATH, selector)))
                    else:
                        element = WebDriverWait(self.driver, 10).until(
                            EC.element_to_be_clickable((By.CSS_SELECTOR, selector)))
                    element.click()
                    print(f"    🖱️ 点击: {selector_name}")
                
                elif step_action == 'wait':
                    time.sleep(seconds)
                    print(f"    ⏳ 等待 {seconds}秒")
                
                elif step_action == 'type':
                    selector = self.get_selector('publish_page', selector_name)
                    element = WebDriverWait(self.driver, 10).until(
                        EC.presence_of_element_located((By.CSS_SELECTOR, selector)))
                    element.send_keys(text)
                    print(f"    ✍️ 输入文本: {text[:30]}...")
                
                elif step_action == 'type_hashtags':
                    selector = self.get_selector('publish_page', selector_name)
                    element = WebDriverWait(self.driver, 10).until(
                        EC.presence_of_element_located((By.CSS_SELECTOR, selector)))
                    for tag in tags:
                        element.send_keys(tag)
                        element.send_keys(Keys.ENTER)
                        time.sleep(0.3)
                    print(f"    🏷️ 输入标签: {tags}")
                
                elif step_action == 'upload':
                    selector = self.get_selector('publish_page', selector_name)
                    element = self.driver.find_element(By.CSS_SELECTOR, selector)
                    for file_path in files:
                        element.send_keys(os.path.abspath(file_path))
                        time.sleep(1)
                    print(f"    📤 上传文件: {files}")
                
                elif step_action == 'clear':
                    selector = self.get_selector('publish_page', selector_name)
                    element = self.driver.find_element(By.CSS_SELECTOR, selector)
                    element.clear()
                    print(f"    🧹 清空输入框: {selector_name}")
                
                elif step_action == 'extract':
                    selector = self.get_selector('review_page', selector_name)
                    elements = self.driver.find_elements(By.CSS_SELECTOR, selector)
                    print(f"    📥 提取元素: {len(elements)}个")
                
            except Exception as e:
                print(f"    ❌ 步骤失败 [{step_action}]: {e}")
                return False
        
        print(f"✅ 动作执行完成")
        return True
    
    def create_xiaohongshu_draft(self, title, content, hashtags, image_paths):
        print(f"📝 创建小红书草稿: {title}")
        
        params = {
            'title': title,
            'content': content,
            'image_paths': json.dumps(image_paths),
            'hashtags': hashtags
        }
        
        return self.execute_action('create_draft', params)
    
    def close(self):
        if self.driver:
            self.driver.quit()

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="OpenClaw 执行引擎")
    parser.add_argument("--config", required=True, help="选择器配置文件路径")
    parser.add_argument("--action", required=True, help="要执行的动作名称")
    parser.add_argument("--title", help="帖子标题")
    parser.add_argument("--content", help="帖子内容")
    parser.add_argument("--hashtags", help="标签（逗号分隔）")
    parser.add_argument("--images", help="图片路径（逗号分隔）")
    
    args = parser.parse_args()
    
    engine = OpenClawEngine(args.config)
    engine.init_driver()
    
    if args.action == 'create_draft':
        hashtags = args.hashtags.split(',') if args.hashtags else []
        images = args.images.split(',') if args.images else []
        engine.create_xiaohongshu_draft(args.title, args.content, hashtags, images)
    
    input("按回车键关闭浏览器...")
    engine.close()