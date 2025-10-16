from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
import time
from datetime import datetime

def test_add_new_fee():
    print("\n=== Starting Add New Fee Test ===")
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
        
        # Login to admin panel
        print("Navigating to login page...")
        driver.get("http://127.0.0.1:5000/home_login")
        
        print("Logging in as admin...")
        username_field = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.NAME, "username"))
        )
        username_field.send_keys("admin@gmail.com")
        
        password_field = driver.find_element(By.NAME, "password")
        password_field.send_keys("admin@123")
        
        login_button = driver.find_element(By.CLASS_NAME, "login100-form-btn")
        login_button.click()
        
        # Wait for admin dashboard to load
        print("Waiting for admin dashboard...")
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CLASS_NAME, "nk-sidebar"))
        )
        
        # Navigate to Fees section using the updated structure
        print("Navigating to Fees section...")
        # First click on the Fees menu to expand it
        fees_menu = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.XPATH, "//span[text()='Manage Fees']"))
        )
        fees_menu.click()
        
        # Then click on Set New Fee link
        print("Clicking on Set New Fee...")
        set_new_fee = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.XPATH, "//a[contains(text(), 'Set New Fee')]"))
        )
        set_new_fee.click()
        
        # Fill in the new fee form
        print("Filling new fee form...")
        
        # Select Fee Applicability
        fee_applicability = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "feeApplicability"))
        )
        fee_applicability.click()
        driver.find_element(By.XPATH, "//option[@value='all_students']").click()
        
        # Select Fee Category
        fee_category = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "feeCategory"))
        )
        # Wait for categories to load
        time.sleep(2)
        fee_category.click()
        # Select the first available category
        driver.find_element(By.CSS_SELECTOR, "#feeCategory option:nth-child(2)").click()
        
        # Enter Description
        description = driver.find_element(By.ID, "feeDescription")
        description.send_keys("Test Fee Description")
        
        # Enter Amount
        amount = driver.find_element(By.ID, "feeAmount")
        amount.send_keys("1000")
        
        # Set Due Date (current date + 30 days)
        from datetime import datetime, timedelta
        future_date = (datetime.now() + timedelta(days=30)).strftime('%Y-%m-%d')
        due_date = driver.find_element(By.ID, "feeDueDate")
        driver.execute_script(f"document.getElementById('feeDueDate').value = '{future_date}'")
        
        # Submit the form
        print("Submitting the form...")
        submit_button = driver.find_element(By.XPATH, "//button[@type='submit']")
        submit_button.click()
        
        # Wait for success message
        print("Waiting for success message...")
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CLASS_NAME, "alert-success"))
        )
        
        print("New fee added successfully!")
        
    except Exception as e:
        print(f"Test failed: {str(e)}")
        # Take screenshot on failure
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        driver.save_screenshot(f"error_screenshot_{timestamp}.png")
        raise
    
    finally:
        time.sleep(2)  # Brief pause to see the result
        driver.quit()

if __name__ == "__main__":
    test_add_new_fee() 