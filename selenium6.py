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

def test_ai_teaching_tools():
    print("\n=== Starting AI Teaching Tools Test ===")
    print("Setting up Chrome options...")
    chrome_options = Options()
    
    print("Initializing Chrome WebDriver...")
    driver = webdriver.Chrome(
        service=Service(ChromeDriverManager().install()),
        options=chrome_options
    )
    
    try:
        # Maximize the window for better visibility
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
        
        # Navigate to AI Teaching Tools page
        print("Navigating to AI Teaching Tools page...")
        driver.get("http://127.0.0.1:5000/ai_tools")
        
        # Wait for the AI Tools page to load
        print("Waiting for AI Tools page to load...")
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "summarization"))
        )
        
        # Take a screenshot of the page
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        driver.save_screenshot(f"ai_tools_page_{timestamp}.png")
        
        # Click on Quiz Generator tab
        print("Clicking on Quiz Generator tab...")
        quiz_tab = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, "a[href='#quiz']"))
        )
        quiz_tab.click()
        
        # Wait for the quiz form to be visible
        print("Waiting for quiz form to load...")
        WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.ID, "quizForm"))
        )
        
        # Fill the quiz generation form
        print("Filling the quiz form...")
        
        # Input text for the quiz
        text_area = driver.find_element(By.ID, "quizText")
        text_area.clear()
        text_area.send_keys("Basic mathematics including addition, subtraction, multiplication, and division. Properties of numbers such as even, odd, prime, and composite numbers. Elementary algebra including variables, expressions, and simple equations.")
        
        # Set number of questions
        num_questions = driver.find_element(By.ID, "numQuestions")
        num_questions.clear()
        num_questions.send_keys("3")
        
        # Take a screenshot before submitting
        driver.save_screenshot(f"before_quiz_generation_{timestamp}.png")
        
        # Submit the form to generate quiz
        print("Submitting the quiz generation form...")
        generate_button = driver.find_element(By.XPATH, "//button[@type='submit' and contains(text(), 'Generate Quiz')]")
        generate_button.click()
        
        # Wait for quiz generation to complete
        print("Waiting for quiz to be generated...")
        WebDriverWait(driver, 40).until(
            EC.invisibility_of_element_located((By.ID, "quizSpinner"))
        )
        
        # Wait for the quiz result to be visible
        print("Waiting for quiz result to appear...")
        WebDriverWait(driver, 40).until(
            EC.visibility_of_element_located((By.ID, "quizResult"))
        )
        
        # Take a screenshot of the generated quiz
        driver.save_screenshot(f"generated_quiz_{timestamp}.png")
        
        # Click on Create Quiz button
        print("Clicking Create Quiz button...")
        create_quiz_btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "createQuizBtn"))
        )
        create_quiz_btn.click()
        
        # Wait for the create quiz modal to appear
        print("Waiting for Create Quiz modal...")
        WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.ID, "createQuizModal"))
        )
        
        # Fill the create quiz form
        print("Filling the create quiz form...")
        
        # Quiz name
        quiz_name = driver.find_element(By.ID, "quiz_name")
        quiz_name.clear()
        quiz_name.send_keys("Basic Mathematics Quiz")
        
        # Select subject (first option in dropdown)
        subject_dropdown = driver.find_element(By.ID, "subject_id")
        subject_select = Select(subject_dropdown)
        subject_select.select_by_index(1)  # Select the first actual subject
        
        # Description
        description = driver.find_element(By.ID, "quiz_description")
        description.clear()
        description.send_keys("A quiz covering basic mathematics concepts")
        
        # Set start date/time (tomorrow at 10:00)
        tomorrow = (datetime.now() + timedelta(days=1))
        start_datetime = tomorrow.replace(hour=10, minute=0).strftime('%Y-%m-%dT%H:%M')
        start_date_field = driver.find_element(By.ID, "quiz_start_date")
        driver.execute_script(f"arguments[0].value = '{start_datetime}';", start_date_field)
        
        # Set end date/time (tomorrow at 11:00)
        end_datetime = tomorrow.replace(hour=11, minute=0).strftime('%Y-%m-%dT%H:%M')
        end_date_field = driver.find_element(By.ID, "quiz_end_date")
        driver.execute_script(f"arguments[0].value = '{end_datetime}';", end_date_field)
        
        # Take a screenshot before submitting the form
        driver.save_screenshot(f"before_create_quiz_submit_{timestamp}.png")
        
        # Submit the form
        print("Submitting the create quiz form...")
        create_button = driver.find_element(By.XPATH, "//button[@type='submit' and contains(text(), 'Create Quiz')]")
        driver.execute_script("arguments[0].click();", create_button)
        
        # Wait for success message
        print("Waiting for quiz creation success message...")
        WebDriverWait(driver, 15).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "swal2-success"))
        )
        
        # Take a screenshot of success message
        driver.save_screenshot(f"quiz_creation_success_{timestamp}.png")
        
        print("Quiz created successfully!")
        
    except Exception as e:
        print(f"An error occurred: {e}")
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        driver.save_screenshot(f"error_screenshot_{timestamp}.png")
        raise
    finally:
        time.sleep(2)
        driver.quit()

if __name__ == "__main__":
    # Uncomment the test you want to run
    # test_schedule_online_class()
    test_ai_teaching_tools()