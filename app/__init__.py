from flask import Flask
from flask_session import Session
from flask_dance.contrib.google import make_google_blueprint
from flask_mail import Mail
from pymongo import MongoClient
from datetime import timedelta, datetime
import os
from dotenv import load_dotenv
from flask_socketio import SocketIO

load_dotenv()  # Load environment variables from .env file

app = Flask(__name__)
socketio = SocketIO(app)

# Flask-Mail configuration - Set this before any other configurations
app.config.update(
    MAIL_SERVER='smtp.gmail.com',  # Gmail SMTP server
    MAIL_PORT=587,
    MAIL_USE_TLS=True,
    MAIL_USE_SSL=False,
    MAIL_USERNAME=os.getenv('MAIL_USERNAME'),
    MAIL_PASSWORD=os.getenv('MAIL_PASSWORD'),
    MAIL_DEFAULT_SENDER=os.getenv('MAIL_USERNAME'),
    MAIL_MAX_EMAILS=5,
    MAIL_ASCII_ATTACHMENTS=False
)

# Initialize Flask-Mail immediately after configuration
mail = Mail(app)

# Rest of your configurations
app.config['MAX_CONTENT_LENGTH'] = 1024 * 1024 * 100  # 100MB max-body-size
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=30)
app.secret_key = os.getenv("FLASK_SECRET_KEY")
app.config['UPLOAD_FOLDER'] = os.path.join(os.getcwd(), 'app/static/uploads')

# Create necessary upload directories
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'certificate_templates'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'generated_certificates'), exist_ok=True)

app.config['SESSION_TYPE'] = 'filesystem'
Session(app)
os.environ['OAUTHLIB_INSECURE_TRANSPORT'] = '1'

# Detailed debug logging for email configuration
print("\n=== Email Configuration Debug ===")
print(f"MAIL_SERVER: {app.config['MAIL_SERVER']}")
print(f"MAIL_PORT: {app.config['MAIL_PORT']}")
print(f"MAIL_USE_TLS: {app.config['MAIL_USE_TLS']}")
print(f"MAIL_USE_SSL: {app.config['MAIL_USE_SSL']}")
print(f"MAIL_USERNAME: {app.config['MAIL_USERNAME']}")
print(f"MAIL_PASSWORD length: {len(app.config['MAIL_PASSWORD']) if app.config['MAIL_PASSWORD'] else 0}")
print("===============================\n")

# MongoDB connection
mongo_uri='mongodb+srv://antonthomas:antonthomas@cluster0.dc87twj.mongodb.net/sms?retryWrites=true&w=majority&appName=Cluster0'
client =MongoClient(mongo_uri)
db = client.sms
users_collection = db.users

from .auth import auth_bp
from .home import home_bp
from .student import student_bp
from .teacher import teacher_bp
from .admin import admin_bp
from .utils import utils_bp
from .parent import parent_bp

app.register_blueprint(auth_bp)
app.register_blueprint(home_bp)
app.register_blueprint(student_bp)
app.register_blueprint(teacher_bp)
app.register_blueprint(admin_bp)
app.register_blueprint(utils_bp)
app.register_blueprint(parent_bp)

@app.template_filter('to_date')
def to_date(date_string):
    if isinstance(date_string, str):
        return datetime.strptime(date_string, '%Y-%m-%d').date()
    return date_string

@app.template_filter('datetime')
def format_datetime(value):
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError:
            return value
    return value.strftime('%B %d, %Y at %I:%M %p')
