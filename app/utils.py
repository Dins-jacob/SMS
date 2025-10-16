from flask import Flask, request, render_template_string, redirect, url_for, Blueprint, session, flash, render_template, jsonify, get_flashed_messages
from flask_session import Session
from flask_dance.contrib.google import make_google_blueprint, google
from flask_mail import Mail, Message
from pymongo import MongoClient
from datetime import datetime, timedelta
from werkzeug.utils import secure_filename
import pandas as pd
import os
from dotenv import load_dotenv
import requests
from itsdangerous import URLSafeTimedSerializer, SignatureExpired
from werkzeug.security import generate_password_hash, check_password_hash
from .db import db
from functools import wraps

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY")
app.config['SESSION_TYPE'] = 'filesystem'
Session(app)

# Flask-Mail configuration
app.config['MAIL_SERVER'] = os.getenv('MAIL_SERVER', 'smtp.gmail.com')
app.config['MAIL_PORT'] = int(os.getenv('MAIL_PORT', '587'))
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = os.getenv('MAIL_USERNAME')
app.config['MAIL_PASSWORD'] = os.getenv('MAIL_PASSWORD')
mail = Mail(app)
# In your Flask app configuration
app.config['UPLOAD_FOLDER_MAIL_ATTACHMENTS'] = 'app/static/uploads/mail_attachments'

# MongoDB configuration
client = MongoClient('mongodb+srv://antonthomas:antonthomas@cluster0.dc87twj.mongodb.net/sms?retryWrites=true&w=majority&appName=Cluster0')
db = client.sms

utils_bp = Blueprint('utils', __name__)

student_data_collection = db.student_data
users_collection = db.users

@app.route('/send', methods=['POST'])
def send():
    admission_no = request.form.get('admission_no')
    # Process admission_no as needed
    # For example, send an email, update a database record, etc.
    return redirect(url_for('new_student'))  # Redirect back to the student list page after processing

@utils_bp.route('/send_bulk_mail', methods=['GET', 'POST'])
def send_bulk_mail():
    if request.method == 'POST':
        # Fetch only inactive student data from MongoDB
        inactive_students = student_data_collection.find({'status': 'Inactive'}, {'email': 1, 'adm_no': 1, 'name': 1, 'class': 1, '_id': 0})
        
        inactive_students_list = list(inactive_students)
        
        if not inactive_students_list:
            return jsonify({
                'status': 'info',
                'message': 'No inactive students remaining to send emails.'
            })

        emails_sent = 0
        with mail.connect() as conn:
            for student in inactive_students_list:
                email = student.get('email')
                admission_number = student.get('adm_no')
                name = student.get('name')
                class_name = student.get('class')

                if email and admission_number:
                    profile_link = "http://127.0.0.1:5000/"
                    user_data = db.users.find_one({'email': email})
                    if user_data:
                        username = user_data['email']
                        password = user_data['password']
                    else:
                        username = email
                        password = 'sjhss'
                    
                    message_body = render_template_string("""
                    <!DOCTYPE html>
                    <html>
                    <head>
                    </head>
                    <body>
                        <div style="font-family: Arial, sans-serif; background-color: #f9f9f9; border: 1px solid #ddd; border-radius: 8px; padding: 20px; max-width: 600px; margin: 0 auto; box-shadow: 0 4px 8px rgba(0, 0, 0, 0.1);">
                            <h3>Dear {{ name }},</h3>

                            <p>Your profile can be accessed using the following link:</p>
                            <p><a href="{{ profile_link }}" style="display: inline-block; background-color: #007bff; color: white; padding: 10px 20px; text-align: center; text-decoration: none; border-radius: 5px; margin-top: 15px; cursor: pointer; transition: background-color 0.3s;">Click here to login</a></p>

                            <p><strong>Admission Number:</strong> {{ admission_number }}</p>
                            <p><strong>Username:</strong> {{ username }}</p>
                            <p><strong>Password:</strong> {{ password }} </p>
                            <p>(Please change your password immediately after logging in)</p>

                            <br>
                            <p>Best Regards,<br>
                            School Management System</p>
                        </div>

                        <style>
                            a:hover {
                                background-color: #0056b3 !important;
                            }
                        </style>
                    </body>
                    </html>
                    """, name=name, profile_link=profile_link, username=username, password=password, class_name=class_name, admission_number=admission_number)

                    msg = Message("Your Profile Link and Login Information",
                                  sender=app.config['MAIL_USERNAME'],
                                  recipients=[email])
                    msg.html = message_body
                    conn.send(msg)
                    
                    # Update student status to Active
                    student_data_collection.update_one({'email': email}, {'$set': {'status': 'Active'}})
                    users_collection.update_one({'email': email}, {'$set': {'status': 'Active'}})
                    
                    emails_sent += 1

        return jsonify({
            'status': 'success',
            'message': f'Bulk emails sent successfully to {emails_sent} inactive students. Their status has been updated to Active.'
        })

    return render_template('admin/new_student.html')

@utils_bp.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = request.form.get('email')
        user = users_collection.find_one({'username': email})
        if user:
            # Fetch user's name
            name = user.get('name', 'User')  # Default to 'User' if name is not found

            # Generate token for password reset link
            token = s.dumps(email, salt='email-confirm')
            link = url_for('reset_password', token=token, _external=True)

            # Constructing a more professional email body with a card-like layout
            subject = "Password Reset Request"
            sender = app.config['MAIL_USERNAME']  # Use configured email
            recipients = [email]

            # Render email template with user's name and reset link
            message_body = f"""
            <!DOCTYPE html>
            <html>
            <head>
                <style>
                    .card {{
                        background-color: #f0f0f0;
                        border: 1px solid #dddddd;
                        border-radius: 8px;
                        padding: 20px;
                        max-width: 600px;
                        margin: 0 auto;
                        box-shadow: 0 4px 8px rgba(0, 0, 0, 0.1);
                        font-family: Arial, sans-serif;
                    }}
                    .button {{
                        display: inline-block;
                        background-color: #007bff;
                        color: white;
                        padding: 10px 20px;
                        text-align: center;
                        text-decoration: none;
                        border-radius: 5px;
                        margin-top: 15px;
                        cursor: pointer;
                        transition: background-color 0.3s;
                        border: none; /* Remove button border */
                        font-size: 16px;
                        display: block; /* Make button full width */
                    }}
                    .button:hover {{
                        background-color: #0056b3;
                    }}
                    .card-content {{
                        color: #444444;
                    }}
                    .card-footer {{
                        font-size: 14px;
                        color: #777777;
                    }}
                </style>
            </head>
            <body>
                <div class="card">
                    <div class="card-content">
                        <h3>Password Reset Request</h3>
                        <p>Dear {name},</p>
                        <p>You have requested a password reset for your account. Please click the button below to reset your password.</p>
                    </div>
                    <div style="text-align: left;">
                        <a href="{link}" class="button">Reset Password</a>
                    </div>
                    <div class="card-footer">
                        <p>If you did not request this change, please ignore this email.</p>
                        <br>
                        <p>Best regards,<br>School Management System Team</p>
                    </div>
                </div>
            </body>
            </html>
            """

            # Send email
            msg = Message(subject,
                          sender=app.config['MAIL_USERNAME'],
                          recipients=recipients)
            msg.html = message_body
            mail.send(msg)

            flash('A password reset link has been sent to your email.', 'success')
        else:
            flash('Email not found.', 'danger')
        return redirect(url_for('forgot_password'))
    return render_template('forgot_password.html')

@utils_bp.route('/send_bulk_mail_teachers', methods=['GET', 'POST'])
def send_bulk_mail_teachers():
    if request.method == 'POST':
        # Fetch inactive teacher data from MongoDB
        inactive_teachers = db.teacher_data.find({'status': 'Inactive'}, {'email': 1, 'teacher_id': 1, 'name': 1, 'subject': 1, '_id': 0})

        inactive_teachers_list = list(inactive_teachers)
        
        if not inactive_teachers_list:
            return jsonify({
                'status': 'info',
                'message': 'No inactive teachers remaining to send emails.'
            })

        emails_sent = 0
        with mail.connect() as conn:
            for teacher in inactive_teachers_list:
                email = teacher.get('email')
                teacher_id = teacher.get('teacher_id')
                name = teacher.get('name')
                subject = teacher.get('subject')

                if email and teacher_id:
                    profile_link = "http://127.0.0.1:5000/"
                    user_data = db.users.find_one({'username': email})
                    if user_data:
                        username = user_data['username']
                        password = user_data['password']
                    else:
                        username = email
                        password = 'sjhss'
                    
                    message_body = render_template_string("""
                    <!DOCTYPE html>
                    <html>
                    <head>
                    </head>
                    <body>
                        <div style="font-family: Arial, sans-serif; background-color: #f9f9f9; border: 1px solid #ddd; border-radius: 8px; padding: 20px; max-width: 600px; margin: 0 auto; box-shadow: 0 4px 8px rgba(0, 0, 0, 0.1);">
                            <h3>Dear {{ name }},</h3>

                            <p>Your profile can be accessed using the following link:</p>
                            <p><a href="{{ profile_link }}" style="display: inline-block; background-color: #007bff; color: white; padding: 10px 20px; text-align: center; text-decoration: none; border-radius: 5px; margin-top: 15px; cursor: pointer; transition: background-color 0.3s;">Click here to login</a></p>
                            
                            <p><strong>Teacher ID:</strong> {{ teacher_id }}</p>
                            <p><strong>Username:</strong> {{ username }}</p>
                            <p><strong>Password:</strong> {{ password }} </p>
                            <p>(Please change your password immediately after logging in)</p>
                           
                            <br>
                            <p>Best Regards,<br>
                            School Management System</p>
                        </div>
                        
                        <style>
                            a:hover {
                                background-color: #0056b3 !important;
                            }
                        </style>
                    </body>
                    </html>
                    """, name=name, profile_link=profile_link, username=username, password=password, subject=subject, teacher_id=teacher_id)

                    msg = Message("Your Profile Link and Login Information",
                                  sender=app.config['MAIL_USERNAME'],
                                  recipients=[email])
                    msg.html = message_body
                    conn.send(msg)

                    # Update teacher status to Active
                    db.teacher_data.update_one({'email': email}, {'$set': {'status': 'Active'}})
                    db.users.update_one({'username': email}, {'$set': {'status': 'Active'}})

                    emails_sent += 1

        return jsonify({
            'status': 'success',
            'message': f'Bulk emails sent successfully to {emails_sent} inactive teachers. Their status has been updated to Active.'
        })

    return render_template('admin/new_teacher.html')

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('username'):
            flash('Please log in to access this page.', 'warning')
            return redirect(url_for('home.index'))
        return f(*args, **kwargs)
    return decorated_function
