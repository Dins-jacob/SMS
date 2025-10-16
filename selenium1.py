from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
import time

def test_valid_login():
    print("\n=== Starting Login Test ===")
    print("Setting up Chrome options...")
    chrome_options = Options()
    
    print("Initializing Chrome WebDriver...")
    driver = webdriver.Chrome(
        service=Service(ChromeDriverManager().install()),
        options=chrome_options
    )
    
    try:
        print("Navigating to login page...")
        driver.get("http://127.0.0.1:5000/home_login")
        
        print("Waiting for username field...")
        username_field = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.NAME, "username"))
        )
        print("Entering username...")
        username_field.send_keys("aleenajacob512@gmail.com")
        
        print("Entering password...")
        password_field = driver.find_element(By.NAME, "password")
        password_field.send_keys("Anton@24")
        
        print("Clicking login button...")
        login_button = driver.find_element(By.CLASS_NAME, "login100-form-btn")
        login_button.click()
        
        print("Waiting for page redirect...")
        WebDriverWait(driver, 10).until(
            EC.url_changes("http://localhost:5000/login")
        )
        
        current_url = driver.current_url
        assert "login" not in current_url.lower(), "Login failed - still on login page"
        
        print("Login test passed successfully!")
        
    except Exception as e:
        print(f"Test failed: {str(e)}")
        raise
    
    finally:
        time.sleep(2)  # Brief pause to see the result
        driver.quit()

if __name__ == "__main__":
    test_valid_login()
