from flask import Blueprint, render_template, jsonify, request
from .db import home_collection, db
from .utils import mail
from flask_mail import Message
from datetime import datetime
from flask import current_app as app

home_bp = Blueprint('home', __name__)

@home_bp.route("/")
def index():
    # Fetching the data from the home_collection including phone and email
    team_members = home_collection.find({}, {
        '_id': 0, 
        'role': 1, 
        'name': 1, 
        'photo': 1,
        'phone': 1,  # Added this
        'email': 1   # Added this
    })
    
    # Organize the data to pass to the template
    team_data = {member['role']: member for member in team_members}

    return render_template("home/index.html", team_data=team_data)

@home_bp.route("/home_login")
def home_login():
    return render_template('login.html')

@home_bp.route("/send_contact_message", methods=['POST'])
def send_contact_message():
    try:
        name = request.form.get('name')
        email = request.form.get('email')
        subject = request.form.get('subject')
        message = request.form.get('message')

        if not all([name, email, subject, message]):
            return jsonify({'success': False, 'message': 'Please fill all required fields'})

        # Create HTML message with professional formatting
        html_message = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <style>
                .email-container {{
                    font-family: Arial, sans-serif;
                    max-width: 600px;
                    margin: 0 auto;
                    padding: 20px;
                }}
                .message-content {{
                    background-color: #f9f9f9;
                    border: 1px solid #ddd;
                    border-radius: 8px;
                    padding: 20px;
                    margin-bottom: 20px;
                }}
                .sender-info {{
                    margin-bottom: 20px;
                    padding-bottom: 20px;
                    border-bottom: 1px solid #ddd;
                }}
            </style>
        </head>
        <body>
            <div class="email-container">
                <div class="sender-info">
                    <strong>From:</strong> {name} ({email})
                </div>
                <div class="message-content">
                    {message}
                </div>
            </div>
        </body>
        </html>
        """

        # Send email using Flask-Mail
        with mail.connect() as conn:
            msg = Message(
                subject=f"Contact Form: {subject}",
                sender=app.config['MAIL_USERNAME'],  # Use configured email
                recipients=[app.config['MAIL_USERNAME']],  # Use configured email
                html=html_message,
                reply_to=email  # Set reply-to as the sender's email
            )
            conn.send(msg)

        # Store in database if needed
        contact_data = {
            'name': name,
            'email': email,
            'subject': subject,
            'message': message,
            'sent_date': datetime.now(),
            'status': 'received'
        }
        db.contact_messages.insert_one(contact_data)

        return jsonify({
            'success': True,
            'message': 'Message sent successfully'
        })

    except Exception as e:
        print(f"Error sending contact message: {str(e)}")  # For debugging
        return jsonify({
            'success': False,
            'message': f'An error occurred: {str(e)}'
        })

@home_bp.route("/send_query", methods=['POST'])
def send_query():
    try:
        email = request.form.get('email')
        phone = request.form.get('phone')
        query = request.form.get('query')

        if not all([email, phone, query]):
            return jsonify({'success': False, 'message': 'Please fill all required fields'})

        # Create HTML message with professional formatting
        html_message = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <style>
                .email-container {{
                    font-family: Arial, sans-serif;
                    max-width: 600px;
                    margin: 0 auto;
                    padding: 20px;
                }}
                .query-content {{
                    background-color: #f9f9f9;
                    border: 1px solid #ddd;
                    border-radius: 8px;
                    padding: 20px;
                    margin-bottom: 20px;
                }}
                .contact-info {{
                    margin-bottom: 20px;
                    padding-bottom: 20px;
                    border-bottom: 1px solid #ddd;
                }}
            </style>
        </head>
        <body>
            <div class="email-container">
                <div class="contact-info">
                    <strong>Contact Information:</strong><br>
                    Email: {email}<br>
                    Phone: {phone}
                </div>
                <div class="query-content">
                    <strong>Query:</strong><br>
                    {query}
                </div>
            </div>
        </body>
        </html>
        """

        # Send email using Flask-Mail with error handling
        try:
            with mail.connect() as conn:
                msg = Message(
                    subject=f"New Query from Website",
                    sender=app.config['MAIL_USERNAME'],
                    recipients=[app.config['MAIL_USERNAME']],
                    html=html_message,
                    reply_to=email
                )
                conn.send(msg)
        except Exception as mail_error:
            print(f"SMTP Error details: {str(mail_error)}")
            return jsonify({
                'success': False,
                'message': f'Email sending failed: {str(mail_error)}'
            })

        # Store in database
        query_data = {
            'email': email,
            'phone': phone,
            'query': query,
            'submitted_date': datetime.now(),
            'status': 'pending'
        }
        db.queries.insert_one(query_data)

        return jsonify({
            'success': True,
            'message': 'Query submitted successfully'
        })

    except Exception as e:
        print(f"Error submitting query: {str(e)}")  # For debugging
        return jsonify({
            'success': False,
            'message': f'An error occurred: {str(e)}'
        })
