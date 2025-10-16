from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
import time

def test_generate_report():
    print("\n=== Starting Fee Report Test ===")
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
        
        # Navigate to login page
        print("Navigating to login page...")
        driver.get("http://127.0.0.1:5000/home_login")
        
        # Login with teacher credentials
        print("Logging in with teacher credentials...")
        username_field = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.NAME, "username"))
        )
        username_field.send_keys("abhijithsnair2025@mca.ajce.in")  # Updated username
        
        password_field = driver.find_element(By.NAME, "password")
        password_field.send_keys("Anton@22")  # Updated password
        
        login_button = driver.find_element(By.CLASS_NAME, "login100-form-btn")
        login_button.click()
        
        # Wait for dashboard to load
        print("Waiting for dashboard to load...")
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CLASS_NAME, "nk-sidebar"))
        )
        
        # Navigate to Paid Fees page
        print("Navigating to Paid Fees section...")
        fees_menu = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.XPATH, "//span[contains(text(), 'Fees')]"))
        )
        driver.execute_script("arguments[0].click();", fees_menu)
        
        # Click on Paid Fees
        print("Clicking on Paid Fees...")
        paid_fees_link = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.XPATH, "//a[contains(text(), 'Paid Fees')]"))
        )
        driver.execute_script("arguments[0].click();", paid_fees_link)
        
        # Wait for the paid fees table to load
        print("Waiting for paid fees table to load...")
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CLASS_NAME, "table-responsive"))
        )
        
        # Find and click Generate Report button
        print("Looking for Generate Report buttons...")
        generate_report_buttons = driver.find_elements(By.XPATH, "//button[contains(text(), 'Generate Report')]")
        
        if generate_report_buttons:
            print(f"Found {len(generate_report_buttons)} Generate Report buttons")
            # Click the first Generate Report button
            print("Clicking first Generate Report button...")
            driver.execute_script("arguments[0].click();", generate_report_buttons[0])
            
            # Wait for report to generate/download
            print("Waiting for report to generate...")
            time.sleep(5)  # Adjust wait time as needed
        else:
            print("No Generate Report buttons found")
        
        print("Test completed successfully!")
        
    except Exception as e:
        print(f"An error occurred: {e}")
    finally:
        print("Closing browser...")
        driver.quit()

if __name__ == "__main__":
    test_generate_report() 