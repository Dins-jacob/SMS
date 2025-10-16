from app import app, mail
from flask_mail import Message
import smtplib
import ssl
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv(override=True)  # Force reload of environment variables

def test_flask_mail():
    print("\n=== Testing Flask-Mail Configuration ===")
    print(f"MAIL_SERVER: {app.config['MAIL_SERVER']}")
    print(f"MAIL_PORT: {app.config['MAIL_PORT']}")
    print(f"MAIL_USE_TLS: {app.config['MAIL_USE_TLS']}")
    print(f"MAIL_USE_SSL: {app.config['MAIL_USE_SSL']}")
    print(f"MAIL_USERNAME: {app.config['MAIL_USERNAME']}")
    print(f"MAIL_PASSWORD length: {len(app.config['MAIL_PASSWORD']) if app.config['MAIL_PASSWORD'] else 0}")
    
    try:
        with app.app_context():  # Add application context
            with mail.connect() as conn:
                msg = Message(
                    subject="Test Email from Flask-Mail",
                    sender=app.config['MAIL_USERNAME'],
                    recipients=[app.config['MAIL_USERNAME']],
                    body="This is a test email from Flask-Mail"
                )
                conn.send(msg)
                print("\nFlask-Mail Test: SUCCESS - Email sent successfully!")
    except Exception as e:
        print(f"\nFlask-Mail Test: FAILED - {str(e)}")

def test_direct_smtp():
    print("\n=== Testing Direct SMTP Connection ===")
    try:
        # Create message
        message = MIMEMultipart()
        message["Subject"] = "Test Email from Direct SMTP"
        message["From"] = app.config['MAIL_USERNAME']
        message["To"] = app.config['MAIL_USERNAME']
        
        # Add body
        body = "This is a test email from direct SMTP connection"
        message.attach(MIMEText(body, "plain"))
        
        # Create secure connection
        context = ssl.create_default_context()
        
        # Try to log in to server and send email
        with smtplib.SMTP(app.config['MAIL_SERVER'], app.config['MAIL_PORT']) as server:
            print("Connecting to SMTP server...")
            server.starttls(context=context)
            print("Starting TLS...")
            print("Attempting login...")
            server.login(app.config['MAIL_USERNAME'], app.config['MAIL_PASSWORD'])
            print("Login successful!")
            print("Sending email...")
            server.sendmail(
                app.config['MAIL_USERNAME'],
                app.config['MAIL_USERNAME'],
                message.as_string()
            )
            print("Direct SMTP Test: SUCCESS - Email sent successfully!")
    except Exception as e:
        print(f"Direct SMTP Test: FAILED - {str(e)}")

def test_smtp_connection():
    print("\n=== Testing SMTP Connection ===")
    try:
        with smtplib.SMTP(app.config['MAIL_SERVER'], app.config['MAIL_PORT']) as server:
            print("Connecting to SMTP server...")
            server.set_debuglevel(1)  # Enable debug output
            server.starttls()
            print("Starting TLS...")
            print("Attempting login...")
            server.login(app.config['MAIL_USERNAME'], app.config['MAIL_PASSWORD'])
            print("SMTP Connection Test: SUCCESS - Connected and authenticated!")
    except Exception as e:
        print(f"SMTP Connection Test: FAILED - {str(e)}")

if __name__ == "__main__":
    print("Starting email configuration tests...")
    print("\nEnvironment Variables:")
    print(f"MAIL_USERNAME: {os.getenv('MAIL_USERNAME')}")
    print(f"MAIL_PASSWORD length: {len(os.getenv('MAIL_PASSWORD', ''))}")
    
    # Run tests
    test_smtp_connection()
    test_direct_smtp()
    test_flask_mail() 