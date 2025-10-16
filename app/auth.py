from flask import Blueprint, redirect, url_for, session, flash, request, render_template
from flask_dance.contrib.google import make_google_blueprint, google
from flask_session import Session
from werkzeug.utils import secure_filename
from datetime import datetime, timedelta
from flask_mail import Mail, Message
import pandas as pd
from pymongo import MongoClient
import os
from dotenv import load_dotenv
import requests
from itsdangerous import URLSafeTimedSerializer, SignatureExpired
from werkzeug.security import generate_password_hash, check_password_hash

# Import the Flask app and the users_collection from the database module
from app import app
from .db import users_collection, teacher_collection,parent_collection
from app import mail

# Initialize the auth Blueprint
auth_bp = Blueprint('auth', __name__)

google_bp = make_google_blueprint(
    client_id=os.getenv("GOOGLE_CLIENT_ID"),
    client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
    scope=["openid", "https://www.googleapis.com/auth/userinfo.email", "https://www.googleapis.com/auth/userinfo.profile"],
    redirect_to='auth.google_authorized'
)
app.register_blueprint(google_bp, url_prefix='/google_login')

@app.after_request
def add_header(response):
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, post-check=0, pre-check=0, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '-1'
    return response

# Function to get URLSafeTimedSerializer instance
def get_serializer():
    return URLSafeTimedSerializer(app.secret_key)

@auth_bp.route('/google_authorized')
def google_authorized():
    if not google.authorized:
        return redirect(url_for('google.login'))

    resp = google.get('/oauth2/v2/userinfo')
    if not resp.ok:
        flash(f"Failed to fetch user info from Google: {resp.text}", 'error')
        return redirect(url_for('home.index'))

    user_info = resp.json()
    email = user_info.get('email')
    if email is None:
        flash("No email found in the user info response.", 'error')
        return redirect(url_for('home.index'))

    user = users_collection.find_one({"username": email})
    if user:
        session['username'] = email
        session['role'] = user.get('role')
        if user['role'] == 'admin':
            return redirect(url_for('admin.admin_index'))
        elif user['role'] == 'student':
            return redirect(url_for('student.student_index'))
        elif user['role'] == 'teacher':
            return redirect(url_for('teacher.teacher_index'))
    else:
        flash("Email not found in the system, logging out.", 'error')
        session.clear()
        return redirect(url_for('auth.logout'))

    return redirect(url_for('home.index'))

@auth_bp.route('/logout')
def logout():
    if google.authorized:
        token = google.token["access_token"]
        revoke_url = f'https://accounts.google.com/o/oauth2/revoke?token={token}'
        requests.get(revoke_url)
    session.clear()
    return redirect(url_for('home.index'))

@auth_bp.route('/login', methods=['POST'])
def login_post():
    username = request.form.get('username')
    password = request.form.get('password')

    user = users_collection.find_one({"username": username})

    if user and (check_password_hash(user['password'], password) or user["password"] == password):
        if user.get('status') == 'Inactive':
            flash("Your account is temporarily disabled. Please contact the administrator.", 'danger')
            return redirect(url_for('home.home_login'))
        
        session['username'] = username
        session['role'] = user.get('role')

        if password == 'sjhss':
            return redirect(url_for('auth.change_password'))

        if session['role'] == 'admin':
            return redirect(url_for('admin.admin_index'))
        elif session['role'] == 'student':
            return redirect(url_for('student.student_index'))
        elif session['role'] == 'teacher':
            # Check if teacher data exists
            teacher_data = users_collection.find_one({"username": username})
            if teacher_data:
                return redirect(url_for('teacher.teacher_index'))
            else:
                flash("Teacher data not found. Please contact the administrator.", 'danger')
                return redirect(url_for('home.home_login'))
        elif session['role'] == 'parent':
            # Check if parent has children in parent_data collection
            parent_data = parent_collection.find({"email": username})
            children_count = parent_collection.count_documents({"email": username})
            
            if children_count > 0:
                if children_count > 1:
                    return redirect(url_for('parent.select_child'))
                else:
                    return redirect(url_for('parent.parent_index'))
            else:
                flash("No children found for this parent account. Please contact the administrator.", 'danger')
                return redirect(url_for('home.home_login'))
        else:
            return redirect(url_for('home.home_login'))
    else:
        flash("Invalid username or password.", 'danger')
        return redirect(url_for('home.home_login'))

@auth_bp.route('/change_password', methods=['GET', 'POST'])
def change_password():
    if request.method == 'POST':
        username = session.get('username')
        new_password = request.form.get('new_password')
        confirm_password = request.form.get('confirm_password')
        hashed_password = generate_password_hash(new_password)

        if new_password != confirm_password:
            flash('Passwords do not match!', 'danger')
            return redirect(url_for('auth.change_password'))

        users_collection.update_one(
            {"username": username},
            {"$set": {"password": hashed_password}}
        )

        if session['role'] == 'admin':
            return redirect(url_for('admin.admin_index'))
        elif session['role'] == 'student':
            return redirect(url_for('student.student_index'))
        elif session['role'] == 'teacher':
            return redirect(url_for('teacher.teacher_index'))
        elif session['role'] == 'parent':
            return redirect(url_for('parent.parent_index'))
        else:
            return redirect(url_for('auth.login_post'))

    if 'username' in session:
        username = session['username']
        return render_template('change_password.html', username=username)
    else:
        return redirect(url_for('home.index'))

@auth_bp.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = request.form.get('email')
        user = users_collection.find_one({'username': email})
        if user:
            # Fetch user's name
            name = user.get('name', 'User')  # Default to 'User' if name is not found
            s = get_serializer()
            # Generate token for password reset link
            token = s.dumps(email, salt='email-confirm')
            link = url_for('auth.reset_password', token=token, _external=True)
            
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
            msg = Message(subject, sender=sender, recipients=recipients)
            msg.html = message_body
            mail.send(msg)
            
            flash('A password reset link has been sent to your email.', 'success')
        else:
            flash('Email not found.', 'danger')
        return redirect(url_for('auth.forgot_password'))
    return render_template('forgot_password.html')

@auth_bp.route('/reset_password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    try:
        s = get_serializer()
        email = s.loads(token, salt='email-confirm', max_age=600)
    except SignatureExpired:
        flash('The password reset link is expired.', 'danger')
        return redirect(url_for('auth.forgot_password'))
    
    if request.method == 'POST':
        new_password = request.form.get('new_password')
        confirm_password = request.form.get('confirm_password')
        
        if new_password != confirm_password:
            flash('Passwords do not match!', 'danger')
            return redirect(url_for('reset_password', token=token))
        
        # Check if the new password is the same as the current password
        user = users_collection.find_one({'username': email})
        if user and 'password' in user:
            current_password_hash = user['password']
            if check_password_hash(current_password_hash, new_password):
                flash('Your new password must be different from your current password.', 'danger')
                return redirect(url_for('auth.reset_password', token=token))
        
        hashed_password = generate_password_hash(new_password)
        users_collection.update_one({'username': email}, {'$set': {'password': hashed_password}})
        flash('Your password has been reset successfully.', 'success')
        return redirect(url_for('home.index'))

    return render_template('reset_password.html', token=token)