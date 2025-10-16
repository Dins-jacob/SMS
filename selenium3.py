from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
import time
from datetime import datetime
import os

def test_compose_mail():
    print("\n=== Starting Compose Mail Test ===")
    print("Setting up Chrome options...")
    chrome_options = Options()
    
    print("Initializing Chrome WebDriver...")
    driver = webdriver.Chrome(
        service=Service(ChromeDriverManager().install()),
        options=chrome_options
    )
    
    try:
        # Maximize the window
        print("Maximizing browser window...")
        driver.maximize_window()
        
        # Login to teacher panel
        print("Navigating to login page...")
        driver.get("http://127.0.0.1:5000/home_login")
        
        print("Logging in as teacher...")
        username_field = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.NAME, "username"))
        )
        username_field.send_keys("aleenajacob512@gmail.com")
        
        password_field = driver.find_element(By.NAME, "password")
        password_field.send_keys("Anton@24")
        
        login_button = driver.find_element(By.CLASS_NAME, "login100-form-btn")
        login_button.click()
        
        # Wait for teacher dashboard to load
        print("Waiting for teacher dashboard...")
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CLASS_NAME, "nk-sidebar"))
        )
        
        # Navigate to Mail section
        print("Navigating to Mail section...")
        mail_menu = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.XPATH, "//span[contains(text(), 'Mail')]"))
        )
        mail_menu.click()
        
        # Click on Compose Mail
        print("Clicking on Compose Mail...")
        compose_mail = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.XPATH, "//a[contains(text(), 'Compose')]"))
        )
        compose_mail.click()
        
        # Wait for the compose mail form to load
        print("Waiting for compose mail form...")
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "mailForm"))
        )
        
        # Select recipients using JavaScript
        print("Selecting recipients...")
        student_checkboxes = WebDriverWait(driver, 10).until(
            EC.presence_of_all_elements_located((By.CLASS_NAME, "student-checkbox"))
        )
        for checkbox in student_checkboxes[:2]:
            driver.execute_script("arguments[0].click();", checkbox)
            time.sleep(0.5)
        
        # Fill in subject
        print("Entering subject...")
        subject_field = driver.find_element(By.ID, "subject")
        subject_field.send_keys("Test Mail from Selenium")
        
        # Enter message
        print("Entering message...")
        message_field = driver.find_element(By.ID, "message")
        message_field.send_keys("This is a test message sent via Selenium automated testing.")
        
        # Submit the form using JavaScript
        print("Submitting the form...")
        submit_button = driver.find_element(By.XPATH, "//button[@type='submit']")
        driver.execute_script("arguments[0].click();", submit_button)
        
        # Wait for success message
        print("Waiting for success message...")
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CLASS_NAME, "swal2-success"))
        )
        
        print("Mail composed successfully!")
        
    except Exception as e:
        print(f"An error occurred: {e}")
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        driver.save_screenshot(f"error_screenshot_{timestamp}.png")
        raise
    finally:
        time.sleep(2)
        driver.quit()

if __name__ == "__main__":
    test_compose_mail() 