from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select
from webdriver_manager.chrome import ChromeDriverManager
import time
from datetime import datetime, timedelta
import os

def test_schedule_online_class():
    print("\n=== Starting Online Class Scheduling Test ===")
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
        
        # Let the page fully load
        print("Allowing page to fully load...")
        time.sleep(3)
        
        # Directly navigate to Online Classes page
        print("Directly navigating to Online Classes page...")
        driver.get("http://127.0.0.1:5000/online_class")
        
        # Wait for the Online Classes page to load
        print("Waiting for Online Classes page to load...")
        time.sleep(3)
        
        # From the screenshot, the button has a + icon and "Schedule New Class" text
        print("Looking for Schedule New Class button...")
        
        # Try multiple selectors to find the button
        try:
            # Try by class and text content
            schedule_class_button = WebDriverWait(driver, 10).until(
                EC.element_to_be_clickable((By.XPATH, "//a[contains(@class, 'btn') and contains(text(), 'Schedule New Class')] | //button[contains(@class, 'btn') and contains(text(), 'Schedule New Class')]"))
            )
        except:
            try:
                # Try by prefix + icon and text
                schedule_class_button = WebDriverWait(driver, 10).until(
                    EC.element_to_be_clickable((By.XPATH, "//*[contains(text(), 'Schedule New Class') or contains(text(), 'chedule New Class')]"))
                )
            except:
                # Try to find it by the exact look from screenshot - blue button with + icon
                schedule_class_button = WebDriverWait(driver, 10).until(
                    EC.element_to_be_clickable((By.CSS_SELECTOR, ".btn-primary, a.btn"))
                )
        
        # Print some info about the found button
        print(f"Found button: '{schedule_class_button.text}'")
        print(f"Button class: '{schedule_class_button.get_attribute('class')}'")
        
        # Ensure the button is visible
        driver.execute_script("arguments[0].scrollIntoView(true);", schedule_class_button)
        time.sleep(1)
        
        # Click the button
        print("Clicking Schedule New Class button...")
        driver.execute_script("arguments[0].click();", schedule_class_button)
        
        # Wait for the modal
        print("Waiting for Schedule Class modal...")
        WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.ID, "scheduleClassModal"))
        )
        
        # Fill the form
        print("Filling the class scheduling form...")
        
        # Select subject (9A HSTA)
        print("Selecting subject: Maths - 9 A HSTA...")
        subject_dropdown = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "subject_id"))
        )
        
        # Find the option by text content that contains "Maths - 9 A HSTA"
        subject_options = Select(subject_dropdown)
        for option in subject_options.options:
            if "Maths" in option.text and "9" in option.text and "A" in option.text:
                option.click()
                print(f"Selected option: {option.text}")
                break
        
        # Enter topic
        print("Entering topic...")
        topic_field = driver.find_element(By.NAME, "topic")
        topic_field.send_keys("Algebra Fundamentals")
        
        # Set date (tomorrow's date to avoid validation issues)
        print("Setting class date...")
        tomorrow = (datetime.now() + timedelta(days=1)).strftime('%Y-%m-%d')
        date_field = driver.find_element(By.NAME, "date")
        driver.execute_script(f"arguments[0].value = '{tomorrow}';", date_field)
        
        # Set start time (10:00 AM)
        print("Setting start time...")
        start_time_field = driver.find_element(By.NAME, "start_time")
        driver.execute_script("arguments[0].value = '10:00';", start_time_field)
        
        # Set end time (11:00 AM)
        print("Setting end time...")
        end_time_field = driver.find_element(By.NAME, "end_time")
        driver.execute_script("arguments[0].value = '11:00';", end_time_field)
        
        # Trigger change event to calculate duration
        print("Calculating duration...")
        driver.execute_script("arguments[0].dispatchEvent(new Event('change'));", end_time_field)
        
        # Wait for duration to be calculated
        print("Waiting for duration to be calculated...")
        time.sleep(2)
        
        # Submit the form
        print("Submitting the form...")
        submit_button = driver.find_element(By.XPATH, "//button[@type='submit' and contains(text(), 'Schedule Class')]")
        driver.execute_script("arguments[0].click();", submit_button)
        
        # Wait for success message
        print("Waiting for success message...")
        WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "swal2-success"))
        )
        
        print("Class scheduled successfully!")
        
    except Exception as e:
        print(f"An error occurred: {e}")
        raise
    finally:
        time.sleep(2)
        driver.quit()

if __name__ == "__main__":
    test_schedule_online_class()