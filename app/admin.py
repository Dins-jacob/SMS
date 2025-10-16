from flask import Blueprint, render_template, request, redirect, url_for, session, flash, jsonify, current_app, send_file
from pymongo import MongoClient
import os
from datetime import datetime
from werkzeug.utils import secure_filename
from app import app, mail
import pandas as pd
from bson import ObjectId
import json
import io
from io import BytesIO
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter, landscape
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
from datetime import datetime, timedelta 
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import smtplib
import csv
from email.mime.application import MIMEApplication  # Add this import at the top
admin_bp = Blueprint('admin', __name__, template_folder='templates/admin')

# MongoDB connection
client = MongoClient(os.getenv('MONGO_URI'))
db = client.sms
fee_collection=db.fee
fee_category_collection=db.fee_category
collection = db.student_data
users_collection = db.users
teacher_collection = db.teacher_data
class_collection = db.class_data

@admin_bp.route('/admin_index')
def admin_index():
    if session.get('username') and session.get('role') == 'admin':
        # Basic Stats
        student_count = collection.count_documents({})
        teacher_count = teacher_collection.count_documents({})
        class_count = class_collection.count_documents({})
        
        # Modified class distribution logic
        class_distribution = {
            'Lower Primary (1-4)': 0,
            'Upper Primary (5-7)': 0,
            'High School (8-10)': 0
        }
        
        pipeline = [
            {"$group": {"_id": "$class", "count": {"$sum": 1}}}
        ]
        class_stats = list(collection.aggregate(pipeline))
        
        for stat in class_stats:
            class_num = int(stat['_id'])
            if 1 <= class_num <= 4:
                class_distribution['Lower Primary (1-4)'] += stat['count']
            elif 5 <= class_num <= 7:
                class_distribution['Upper Primary (5-7)'] += stat['count']
            elif 8 <= class_num <= 10:
                class_distribution['High School (8-10)'] += stat['count']

        # Get enrollment trends (last 6 months)
        current_date = datetime.now()
        six_months_ago = current_date - timedelta(days=180)
        
        pipeline = [
            {
                "$match": {
                    "created_time": {
                        "$gte": six_months_ago,
                        "$lte": current_date
                    }
                }
            },
            {
                "$group": {
                    "_id": {
                        "year": {"$year": "$created_time"},
                        "month": {"$month": "$created_time"}
                    },
                    "count": {"$sum": 1}
                }
            },
            {"$sort": {"_id.year": 1, "_id.month": 1}}
        ]
        enrollment_trends = list(users_collection.aggregate(pipeline))

        # Format enrollment data for chart
        months = []
        enrollment_counts = []
        for trend in enrollment_trends:
            month_name = datetime(trend['_id']['year'], trend['_id']['month'], 1).strftime('%b')
            months.append(month_name)
            enrollment_counts.append(trend['count'])

        # Get upcoming events
        upcoming_events = list(db.events.find({
            'date': {'$gte': str(current_date.date())}
        }).sort('date', 1).limit(3))

        # Get recent fee payments
        recent_payments = list(db.fee_payment.find().sort('date', -1).limit(5))
        
        # Calculate fee collection statistics
        total_fee_collected = db.fee_payment.aggregate([
            {"$match": {"status": "paid"}},
            {"$group": {"_id": None, "total": {"$sum": "$amount"}}}
        ])
        total_fee_collected = list(total_fee_collected)
        fee_collected = total_fee_collected[0]['total'] if total_fee_collected else 0

        return render_template('admin/index.html',
                             student_count=student_count,
                             teacher_count=teacher_count,
                             class_count=class_count,
                             class_distribution=class_distribution,
                             months=months,
                             enrollment_counts=enrollment_counts,
                             upcoming_events=upcoming_events,
                             recent_payments=recent_payments,
                             fee_collected=fee_collected,
                             current_date=current_date.strftime('%Y-%m-%d'))
    else:
        return redirect(url_for('home.index'))

@admin_bp.route('/new_student')
def new_student():
    students = list(collection.find())
    return render_template('new_student.html', students=students)

def get_current_academic_year():
    current_year = db.academic_years.find_one({'is_current': True})
    return current_year['academic_year'] if current_year else None

@admin_bp.route('/new_student_byform', methods=['POST'])
def new_student_byform():
    adm_no = request.form.get('adm_no')
    roll_no = request.form.get('roll_no')
    name = request.form.get('name')
    student_class = request.form.get('class')
    division = request.form.get('division')
    email = request.form.get('email')
    status = request.form.get('status', 'Active')

    # Get current academic year
    current_academic_year = get_current_academic_year()
    if not current_academic_year:
        return jsonify({'success': False, 'error': 'No current academic year set'})

    try:
        roll_no = int(roll_no)
        student_class = int(student_class)
    except ValueError:
        return jsonify({'success': False, 'error': 'Invalid input for roll number or class'})

    if collection.find_one({'adm_no': adm_no}):
        return jsonify({'success': False, 'error': 'Admission number already exists'})

    if collection.find_one({'roll_no': roll_no, 'class': student_class, 'division': division}):
        return jsonify({'success': False, 'error': 'Roll number already exists in this class and division'})

    if users_collection.find_one({'email': email}):
        return jsonify({'success': False, 'error': 'Email already exists'})

    new_student = {
        'adm_no': adm_no,
        'roll_no': roll_no,
        'name': name,
        'class': student_class,
        'division': division,
        'email': email,
        'status': status,
        'academic_year': current_academic_year
    }

    try:
        # Insert new student record
        collection.insert_one(new_student)
        
        # Insert default user information into the users collection
        default_user_data = {
            'username': email,
            'password': 'sjhss',  # Consider hashing passwords in a real application
            'role': 'student',
            'created_time': datetime.now(),
            'status': 'Active',
            'academic_year': current_academic_year
        }
        # Check if a user with the same email already exists
        existing_user = users_collection.find_one({'username': email})
        if not existing_user:
            users_collection.insert_one(default_user_data)
        
        return jsonify({'success': True, 'message': 'New student added successfully'})
    except Exception as e:
        return jsonify({'success': False, 'error': f'An error occurred: {str(e)}'})

@admin_bp.route('/check_roll_no', methods=['POST'])
def check_roll_no():
    roll_no = request.form.get('roll_no')
    student_class = request.form.get('class')
    division = request.form.get('division')
    try:
        roll_no = int(roll_no)
        student_class = int(student_class)
    except ValueError:
        return jsonify({"exists": False})

    if collection.find_one({"roll_no": roll_no, "class": student_class, "division": division}):
        return jsonify({"exists": True})
    else:
        return jsonify({"exists": False})



@admin_bp.route('/check_adm_no', methods=['POST'])
def check_adm_no():
    adm_no = request.form.get('adm_no')
    if collection.find_one({"adm_no": adm_no}):
        return jsonify({"exists": True})
    else:
        return jsonify({"exists": False})

@admin_bp.route('/check_email', methods=['POST'])
def check_email():
    email = request.form.get('email')
    if users_collection.find_one({"username": email}):
        return jsonify({"exists": True})
    else:
        return jsonify({"exists": False})
    

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ['xls', 'xlsx']

@admin_bp.route('/download_student_template')
def download_student_template():
    # Create a DataFrame with the required columns, excluding 'status'
    df = pd.DataFrame(columns=['roll_no', 'adm_no', 'name', 'class', 'division', 'email'])
    
    # Create a BytesIO object to store the Excel file
    output = io.BytesIO()
    
    # Write the DataFrame to the BytesIO object
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df.to_excel(writer, index=False, sheet_name='Students')
    
    # Seek to the beginning of the BytesIO object
    output.seek(0)
    
    # Send the file
    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name='student_template.xlsx'
    )

@admin_bp.route('/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return jsonify({"error": "No file part"}), 400
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "No selected file"}), 400
    
    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)
        
        # Get current academic year
        current_academic_year = db.academic_years.find_one({'is_current': True})
        if not current_academic_year:
            return jsonify({"error": "No current academic year set"}), 400
        
        # Process the file and get all records
        all_data = process_excel_file(filepath)
        
        if all_data:
            # Add current academic year to each record
            for record in all_data:
                record['academic_year'] = current_academic_year['academic_year']
                # Status is already set to 'Inactive' in process_excel_file
            
            # Insert all records into the student_data collection
            collection.insert_many(all_data)
            
            # Insert default user information into the users collection for each record that meets the condition
            for record in all_data:
                email = record.get('email')
                if email:
                    # Check if a user with the same email already exists
                    existing_user = db.users.find_one({'username': email})
                    if not existing_user:
                        default_user_data = {
                            'username': email,
                            'password': 'sjhss',
                            'role': 'student',
                            'created_time': datetime.now(),
                            'status': 'Inactive',  # Set user status to 'Inactive'
                            'academic_year': current_academic_year['academic_year']
                        }
                        # Insert without specifying _id to avoid DuplicateKeyError
                        db.users.insert_one(default_user_data)
        
        # Redirect to show all students, including newly uploaded ones
        return redirect(url_for('admin.new_student'))
    
    return jsonify({"error": "File type not allowed"}), 400

def process_excel_file(filepath):
    # Read Excel file and convert admission numbers to string
    df = pd.read_excel(filepath)
    
    # Convert admission number column to string
    df['adm_no'] = df['adm_no'].astype(str)
    
    records = df.to_dict(orient='records')

    # Filter out records that already exist in the database or in new_records
    new_records = []
    existing_adm_nos = set()
    existing_emails = set()

    # Collect existing admission numbers and emails from the database
    existing_records = list(collection.find({}, {'adm_no': 1, 'email': 1}))
    for record in existing_records:
        existing_adm_nos.add(record.get('adm_no'))
        existing_emails.add(record.get('email'))

    # Iterate through records in the Excel file
    for record in records:
        admission_number = record.get('adm_no')
        email = record.get('email')

        if admission_number and email:
            # Check if admission_number or email already exists in the database or in new_records
            if admission_number in existing_adm_nos or email in existing_emails or record in new_records:
                continue  # Skip duplicate records
            else:
                # Set status to "Inactive" for new records
                record['status'] = 'Inactive'
                new_records.append(record)
                existing_adm_nos.add(admission_number)
                existing_emails.add(email)

    return new_records


def allowed_file(filename):
    ALLOWED_EXTENSIONS = {'xls', 'xlsx', 'csv'}
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@admin_bp.route('/new_teacher')
def new_teacher():
    # Fetch all teacher data from the teacher_data collection
    teachers = list(teacher_collection.find())
    return render_template('admin/new_teacher.html', teachers=teachers)

@admin_bp.route('/new_teacher_byform', methods=['POST'])
def new_teacher_byform():
    teacher_id = request.form.get('teacher_id')
    name = request.form.get('name')
    subject = request.form.get('subject')
    email = request.form.get('email')
    status = request.form.get('status', 'Active')
    designation = request.form.get('designation')  # New field for designation

    # Check if the teacher ID already exists
    if teacher_collection.find_one({'teacher_id': teacher_id}):
        return redirect(url_for('admin.new_teacher', error='teacher_id_exists'))

    # Check if the email already exists in both collections
    if teacher_collection.find_one({'email': email}) or users_collection.find_one({'username': email}):
        return redirect(url_for('admin.new_teacher', error='email_exists'))

    new_teacher = {
        'teacher_id': teacher_id,
        'name': name,
        'subject': subject,
        'email': email,
        'status': status,
        'designation': designation  # Add designation to the new teacher document
    }

    try:
        # Insert the new teacher into the teacher_collection
        teacher_collection.insert_one(new_teacher)

        # Insert into users_collection
        default_user_data = {
            'username': email,
            'password': 'sjhss',
            'role': 'teacher',
            'created_time': datetime.now(),
            'status': 'Active'
        }
        users_collection.insert_one(default_user_data)
    except Exception as e:
        # Handle the exception as needed, e.g., log it
        print(f"Error adding new teacher: {e}")

    return redirect(url_for('admin.new_teacher'))

@admin_bp.route('/upload_teacher_list', methods=['POST'])
def upload_teacher_file():
    if 'file' not in request.files:
        return jsonify({"error": "No file part"}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "No selected file"}), 400

    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)

        # Process the file and get all records
        all_data = process_teacher_excel_file(filepath)

        if all_data:
            try:
                # Insert all records into the teacher_data collection
                teacher_collection.insert_many(all_data)
                print("Data inserted successfully.")  # Debugging statement
            except Exception as e:
                print(f"Error inserting data: {e}")  # Debugging statement

            # Insert default user information into the users collection for each record that meets the condition
            for record in all_data:
                email = record.get('email')
                if email:
                    # Check if a user with the same email already exists
                    existing_user = users_collection.find_one({'username': email})
                    if not existing_user:
                        default_user_data = {
                            'username': email,
                            'password': 'sjhss',
                            'role': 'teacher',
                            'created_time': datetime.now(),
                            'status': 'Active'
                        }
                        # Insert without specifying _id to avoid DuplicateKeyError
                        users_collection.insert_one(default_user_data)

        # Redirect to show all teachers, including newly uploaded ones
        return redirect(url_for('admin.new_teacher'))

    return jsonify({"error": "File type not allowed"}), 400

from flask import send_file
import pandas as pd
import io

@admin_bp.route('/download_teacher_template')
def download_teacher_template():
    # Create a DataFrame with the required columns
    df = pd.DataFrame(columns=['teacher_id', 'name', 'subject', 'email', 'designation'])
    
    # Create a BytesIO object to store the Excel file
    output = io.BytesIO()
    
    # Write the DataFrame to the BytesIO object
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df.to_excel(writer, index=False, sheet_name='Teachers')
    
    # Seek to the beginning of the BytesIO object
    output.seek(0)
    
    # Send the file
    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name='teacher_template.xlsx'
    )

def process_teacher_excel_file(filepath):
    df = pd.read_excel(filepath)
    records = df.to_dict(orient='records')

    print(f"Raw records from file: {records}")  # Debugging statement

    # Filter out records that already exist in the database or in new_records
    new_records = []
    existing_teacher_ids = set()
    existing_emails = set()

    # Collect existing teacher IDs and emails from the database
    existing_records = list(teacher_collection.find({}, {'teacher_id': 1, 'email': 1}))
    for record in existing_records:
        existing_teacher_ids.add(record.get('teacher_id'))
        existing_emails.add(record.get('email'))

    # Iterate through records in the Excel file
    for record in records:
        teacher_id = record.get('teacher_id')
        email = record.get('email')

        if teacher_id and email:
            # Check if teacher_id or email already exists in the database or in new_records
            if teacher_id in existing_teacher_ids or email in existing_emails or record in new_records:
                continue  # Skip duplicate records
            else:
                # Set status to "Inactive" for new records
                record['status'] = 'Inactive'
                new_records.append(record)
                existing_teacher_ids.add(teacher_id)
                existing_emails.add(email)

    print(f"New records to insert: {new_records}")  # Debugging statement

    return new_records


# Route to check if teacher ID exists
@admin_bp.route('/check_teacher_id', methods=['POST'])
def check_teacher_id():
    teacher_id = int(request.form.get('teacher_id'))
    if teacher_collection.find_one({"teacher_id": teacher_id}):
        return jsonify({"exists": True})
    else:
        return jsonify({"exists": False})

# Route to check if teacher email exists
@admin_bp.route('/check_teacher_email', methods=['POST'])
def check_teacher_email():
    email = request.form.get('email')
    if users_collection.find_one({"username": email}):
        return jsonify({"exists": True})
    else:
        return jsonify({"exists": False})
    
@admin_bp.route('/update_profile_picture', methods=['POST'])
def update_profile_picture():
    username = session.get('username')
    
    if not username:
        return redirect(url_for('first_page'))
    
    if 'profile_picture' not in request.files:
        flash('No file part', 'danger')
        return redirect(url_for('student_profile'))
    
    file = request.files['profile_picture']
    
    if file.filename == '':
        flash('No selected file', 'danger')
        return redirect(url_for('student_profile'))
    
    if file and allowed_file_image(file.filename):
        filename = secure_filename(file.filename)
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        collection.update_one({'email': username}, {'$set': {'profile_picture': filename}})
        flash('Profile picture updated successfully!', 'success')
    else:
        flash('Invalid file type', 'danger')
    
    return redirect(url_for('student.student_profile'))

def allowed_file_image(filename):
    """Check if the file has an allowed image extension."""
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in {'png', 'jpg', 'jpeg'}

def validate_certificate_image(file):
    """Validate a certificate template image file for size, format, and dimensions."""
    if file is None or file.filename == '':
        return False, "No file selected"
    
    # Check file extension
    if not allowed_file_image(file.filename):
        return False, "Invalid file format. Only JPG and PNG formats are allowed."
    
    # Check file size (max 10MB)
    if file.content_length and file.content_length > 10 * 1024 * 1024:
        return False, "File size exceeds 10MB limit."
    
    try:
        # Read the start of the file to verify it's a valid image
        file_start = file.stream.read(1024)
        file.stream.seek(0)  # Reset file pointer
        
        # Simple validation of JPG/PNG headers
        is_jpg = file_start.startswith(b'\xff\xd8\xff')
        is_png = file_start.startswith(b'\x89\x50\x4e\x47\x0d\x0a\x1a\x0a')
        
        if not (is_jpg or is_png):
            return False, "File does not appear to be a valid image."
        
        return True, "Valid certificate template image"
    except Exception as e:
        return False, f"Error validating image: {str(e)}"

@admin_bp.route('/new_class_byform', methods=['POST'])
def new_class_byform():
    try:
        class_name = request.form.get('class')
        division = request.form.get('division')

        if not class_name or not division:
            return jsonify({
                'success': False,
                'message': 'Class and Division fields are required'
            })

        # Validate class is a number between 1-10 but keep as string
        if not class_name.isdigit() or not (1 <= int(class_name) <= 10):
            return jsonify({
                'success': False,
                'message': 'Class must be a number between 1 and 10'
            })

        # Validate division is a single uppercase letter
        if not division.isalpha() or len(division) != 1 or not division.isupper():
            return jsonify({
                'success': False,
                'message': 'Division must be a single uppercase letter'
            })

        # Check if the class with the same name and division already exists
        existing_class = class_collection.find_one({'class': class_name, 'division': division})
        if existing_class:
            return jsonify({
                'success': False,
                'message': f'Class {class_name} Division {division} already exists'
            })

        new_class = {
            'class': class_name,  # Store as string
            'division': division
        }

        class_collection.insert_one(new_class)
        
        return jsonify({
            'success': True,
            'message': f'Class {class_name} Division {division} added successfully'
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'An error occurred: {str(e)}'
        })

@admin_bp.route('/new_class')
def view_class():
    # Fetch all class data from the class_data collection
    classes = list(class_collection.find())

    # Group classes and divisions
    grouped_classes = {}
    for item in classes:
        class_name = item.get('class')
        division = item.get('division')
        if class_name not in grouped_classes:
            grouped_classes[class_name] = []
        grouped_classes[class_name].append(division)

    # Sort classes and divisions
    grouped_classes = dict(sorted(grouped_classes.items()))
    for class_name in grouped_classes:
        grouped_classes[class_name].sort()

    print("Grouped Classes:", grouped_classes)  # Debugging line

    # Render the template with the grouped_classes variable
    return render_template('admin/view_class.html', grouped_classes=grouped_classes)

@app.route('/view_students/<class_name>/<division>', methods=['GET'])
def view_students_by_division(class_name, division):
    students = get_students_by_class_and_division(class_name, division)
    current_academic_year = get_current_academic_year()
    return render_template('admin/view_students_by_division.html', 
                           students=students, 
                           class_name=class_name, 
                           division=division,
                           current_academic_year=current_academic_year)

def get_students_by_class_and_division(class_name, division):
    # Query MongoDB for students with the specified class and division, excluding those with 'Completed' status
    students = collection.find({
        'class': int(class_name), 
        'division': division,
        'status': {'$ne': 'Completed'}  # Exclude students with 'Completed' status
    })
    return list(students)  # Convert the cursor to a list

@app.route('/update_student_status', methods=['POST'])
def update_student_status():
    email = request.form.get('email')
    new_status = request.form.get('status')

    print(f"Received email: {email}")
    print(f"Received new_status: {new_status}")

    if not email or not new_status:
        return jsonify({'success': False, 'error': 'Missing email or status'})

    try:
        # Update the student status in both collections
        result = collection.update_one({'email': email}, {'$set': {'status': new_status}})
        result2 = users_collection.update_one({'username': email}, {'$set': {'status': new_status}})

        print(f"Update result: {result.modified_count}")

        if result.modified_count > 0 or result2.modified_count > 0:
            return jsonify({'success': True})
        else:
            return jsonify({'success': False, 'error': 'No document updated or email not found'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@admin_bp.route('/admin_update_student_profile', methods=['POST'])
def admin_update_student_profile():
    email = request.form.get('email')
    
    # First check if student exists
    existing_student = collection.find_one({'email': email})
    if not existing_student:
        return jsonify({
            'success': False,
            'message': 'Student record not found.'
        })

    # Collect updated data from the form
    updated_data = {
        'name': request.form.get('name'),
        'dob': request.form.get('dob'),
        'blood_group': request.form.get('blood_group'),
        'address': request.form.get('address'),
        'city': request.form.get('city'),
        'state': request.form.get('state'),
        'zip': request.form.get('zip'),
        'father_name': request.form.get('father_name'),
        'father_occupation': request.form.get('father_occupation'),
        'father_phone': request.form.get('father_phone'),
        'mother_name': request.form.get('mother_name'),
        'mother_occupation': request.form.get('mother_occupation'),
        'mother_phone': request.form.get('mother_phone')
    }

    # Handle admission number separately - convert to integer if present
    adm_no = request.form.get('adm_no')
    if adm_no and adm_no.strip():
        updated_data['adm_no'] = adm_no.strip()

    # Remove any None values or empty strings
    updated_data = {k: v for k, v in updated_data.items() if v is not None and (not isinstance(v, str) or v.strip() != '')}

    try:
        # Update the student record
        result = collection.update_one(
            {'email': email}, 
            {'$set': updated_data}
        )

        if result.modified_count > 0:
            return jsonify({
                'success': True,
                'message': 'Profile has been updated successfully!'
            })
        else:
            return jsonify({
                'success': False,
                'message': 'No changes were made to the profile.'
            })
            
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'An error occurred while updating: {str(e)}'
        })

def save_photo(photo):
    if photo:
        # Secure the filename and create the full path
        filename = secure_filename(photo.filename)
        photo_path = os.path.join('app/static/uploads', filename)
        
        # Check if the directory exists, create if not
        if not os.path.exists(os.path.dirname(photo_path)):
            os.makedirs(os.path.dirname(photo_path))
        
        # Save the file
        photo.save(photo_path)
        return filename
    return None


@admin_bp.route('/home_page_details')
def home_page_details():
    # Fetch details for Manager, Headmaster, PTA President, and Senior Assistant
    manager = db.home_data.find_one({'role': 'manager'})
    headmaster = db.home_data.find_one({'role': 'headmaster'})
    pta_president = db.home_data.find_one({'role': 'pta_president'})
    senior_assistant = db.home_data.find_one({'role': 'senior_assistant'})

    return render_template('admin/home_details.html', manager=manager, headmaster=headmaster, pta_president=pta_president, senior_assistant=senior_assistant)

@admin_bp.route('/insert_home_data', methods=['POST'])
def insert_home_data():
    role = request.form.get('role')
    name = request.form.get(f'{role}_name')
    photo = request.files.get(f'{role}_photo')
    phone = request.form.get(f'{role}_phone')
    email = request.form.get(f'{role}_email')

    try:
        # Get existing data
        existing_data = db.home_data.find_one({'role': role})
        
        # Prepare update data
        update_data = {
            'name': name,
            'phone': phone,
            'email': email
        }

        # Only update photo if a new one is provided
        if photo and photo.filename:
            photo_filename = save_photo(photo)
            update_data['photo'] = photo_filename
        elif not existing_data:
            # If this is a new record and no photo is provided, use a default
            update_data['photo'] = 'default.jpg'

        # Insert or update data into MongoDB
        db.home_data.update_one(
            {'role': role},
            {'$set': update_data},
            upsert=True
        )
        
        flash(f'{role.replace("_", " ").title()} details updated successfully!', 'success')
    except Exception as e:
        flash(f'An error occurred: {str(e)}', 'danger')

    return redirect(url_for('admin.home_page_details'))

@admin_bp.route('/view_teachers')
def view_teachers():
    # Fetch all teachers from the database
    teachers = list(db.teacher_data.find())
    
    # Convert ObjectId to string for each teacher
    for teacher in teachers:
        teacher['_id'] = str(teacher['_id'])
    
    return render_template('admin/view_teachers.html', teachers=teachers)

@admin_bp.route('/update_teacher_status', methods=['POST'])
def update_teacher_status():
    email = request.form.get('email')
    new_status = request.form.get('status')
    
    try:
        # Update the teacher's status in the teacher_collection
        teacher_collection.update_one(
            {'email': email},
            {'$set': {'status': new_status}}
        )
        
        # Update the teacher's status in the users_collection
        users_collection.update_one(
            {'username': email},
            {'$set': {'status': new_status}}
        )
        
        return jsonify({'success': True, 'message': 'Status updated successfully in both collections'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@admin_bp.route('/edit_teacher', methods=['POST'])
def edit_teacher():
    email = request.form.get('email')
    name = request.form.get('name')
    subject = request.form.get('subject')
    phone = request.form.get('phone')
    address = request.form.get('address')
    qualification = request.form.get('qualification')
    experience = request.form.get('experience')
    designation = request.form.get('designation')  # Added designation field
    
    try:
        # Update the teacher's information in the database
        db.teachers.update_one(
            {'email': email},
            {'$set': {
                'name': name,
                'subject': subject,
                'phone': phone,
                'address': address,
                'qualification': qualification,
                'experience': experience,
                'designation': designation  # Added designation to the update
            }}
        )
        flash('Teacher information updated successfully', 'success')
    except Exception as e:
        flash(f'An error occurred: {str(e)}', 'danger')
    
    return redirect(url_for('admin.view_teachers'))

@admin_bp.route('/admin_update_teacher_profile', methods=['POST'])
def admin_update_teacher_profile():
    email = request.form.get('email')
    
    # Collect all form data
    update_data = {
        'name': request.form.get('name'),
        'dob': request.form.get('dob'),
        'phone': request.form.get('phone'),
        'address': request.form.get('address'),
        'city': request.form.get('city'),
        'state': request.form.get('state'),
        'zip': request.form.get('zip'),
        'marital_status': request.form.get('marital_status'),
        'subject': request.form.get('subject'),
        'experience': request.form.get('experience'),
        'qualifications': request.form.get('qualifications'),
        'account_holder_name': request.form.get('account_holder_name'),
        'bank_account_number': request.form.get('bank_account_number'),
        'ifsc_code': request.form.get('ifsc_code'),
        'bank_branch': request.form.get('bank_branch'),
        'aadhaar_number': request.form.get('aadhaar_number'),
        'pan_number': request.form.get('pan_number'),
        'designation': request.form.get('designation')  # Added designation field
    }
    
    try:
        # Update the teacher's information in the teacher_collection
        result = teacher_collection.update_one(
            {'email': email},
            {'$set': update_data}
        )
        
        if result.modified_count > 0:
            flash('Teacher profile updated successfully', 'success')
        else:
            flash('No changes were made to the teacher profile', 'info')
        
        return redirect(url_for('admin.view_teachers'))
    except Exception as e:
        flash(f'An error occurred: {str(e)}', 'danger')
        return redirect(url_for('admin.view_teachers'))


@admin_bp.route('/delete_multiple_classes', methods=['POST'])
def delete_multiple_classes():
    classes_to_delete = request.form.getlist('classes_to_delete')

    if not classes_to_delete:
        flash('No classes selected for deletion', 'warning')
        return redirect(url_for('admin.view_class'))

    try:
        deleted_count = 0
        for class_info in classes_to_delete:
            class_name, division = class_info.split('|')
            
            # Delete the class from the class_collection
            result = class_collection.delete_one({
                'class': class_name,
                'division': division
            })

            if result.deleted_count > 0:
                # Delete all students associated with this class
                class_collection.delete_many({
                    'class': class_name,
                    'division': division
                })
                deleted_count += 1

        if deleted_count > 0:
            flash(f'{deleted_count} class(es) have been deleted successfully', 'success')
        else:
            flash('No classes were deleted', 'warning')

    except Exception as e:
        flash(f'An error occurred while deleting classes: {str(e)}', 'danger')

    return redirect(url_for('admin.view_class'))

@admin_bp.route('/assign_class_teacher')
def assign_class_teacher():
    return render_template('admin/assign_class_teacher.html')
    
@admin_bp.route('/get_teachers_by_designation')
def get_teachers_by_designation():
    designation = request.args.get('designation')
    if not designation:
        return jsonify({'error': 'Designation is required'}), 400

    try:
        teachers = teacher_collection.find({'designation': designation}, {'_id': 0, 'name': 1, 'email': 1, 'teacher_id': 1})
        teacher_list = list(teachers)
        return jsonify(teacher_list)
    except Exception as e:
        current_app.logger.error(f"Error fetching teachers: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching teachers'}), 500

@admin_bp.route('/assign_class_teacher', methods=['POST'])
def assign_class_teacher_post():
    teacher_email = request.form.get('teacher_email')
    class_name = request.form.get('class')
    division = request.form.get('division')
    force = request.form.get('force') == 'true'

    if not teacher_email or not class_name or not division:
        return jsonify({'success': False, 'error': 'Please provide teacher email, class, and division'}), 400

    try:
        # Fetch the teacher's details
        teacher = teacher_collection.find_one({'email': teacher_email})
        if not teacher:
            current_app.logger.error(f"Teacher not found for email: {teacher_email}")
            return jsonify({'success': False, 'error': 'Teacher not found'}), 404

        teacher_id = teacher['teacher_id']
        teacher_name = teacher['name']
        teacher_designation = teacher['designation']

        # If not forcing the assignment, check for existing assignments
        if not force:
            # Check if teacher already has a class assignment
            existing_teacher_assignment = class_collection.find_one({'class_teacher_id': teacher_id})
            if existing_teacher_assignment:
                return jsonify({
                    'success': False, 
                    'error': f'This teacher is already assigned to Class {existing_teacher_assignment["class"]} Division {existing_teacher_assignment["division"]}',
                    'requireConfirmation': True,
                    'confirmationType': 'existing_teacher'
                }), 409

            # Check if class already has a teacher
            existing_class_assignment = class_collection.find_one({
                'class': class_name, 
                'division': division,
                'class_teacher_id': {'$exists': True, '$ne': ''}
            })
            if existing_class_assignment:
                return jsonify({
                    'success': False,
                    'error': f'This class already has {existing_class_assignment["class_teacher_name"]} assigned as class teacher',
                    'requireConfirmation': True,
                    'confirmationType': 'existing_class'
                }), 409

            # If no existing assignments, still require confirmation
            return jsonify({
                'success': False,
                'error': f'Are you sure you want to assign {teacher_name} as class teacher for Class {class_name} Division {division}?',
                'requireConfirmation': True,
                'confirmationType': 'new_assignment'
            }), 409

        # Validate class range based on teacher designation
        class_number = int(class_name)
        if (teacher_designation == 'LPSTA' and class_number not in range(1, 5)) or \
           (teacher_designation == 'UPSTA' and class_number not in range(5, 8)) or \
           (teacher_designation == 'HSTA' and class_number not in range(8, 11)):
            return jsonify({'success': False, 'error': 'Teacher designation does not match the class range'}), 400

        # Remove the teacher from any previous class assignment
        class_collection.update_many(
            {'class_teacher_id': teacher_id},
            {'$unset': {
                'class_teacher_id': '',
                'class_teacher_name': '',
                'class_teacher_email': ''
            }}
        )

        # Update the class document with the assigned teacher
        result = class_collection.update_one(
            {'class': class_name, 'division': division},
            {'$set': {
                'class_teacher_id': teacher_id,
                'class_teacher_name': teacher_name,
                'class_teacher_email': teacher_email
            }}
        )

        # Insert/Update record in class_teacher collection
        db.class_teacher.update_one(
            {'class': class_name, 'division': division},
            {'$set': {
                'class_teacher_id': teacher_id,
                'class_teacher_name': teacher_name,
                'class_teacher_email': teacher_email,
                'updated_at': datetime.now()
            }},
            upsert=True
        )

        if result.modified_count > 0:
            return jsonify({'success': True, 'message': 'Teacher assigned successfully'})
        else:
            return jsonify({'success': False, 'error': 'Failed to assign teacher'}), 500

    except Exception as e:
        current_app.logger.error(f"Error in assign_class_teacher: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

@admin_bp.route('/get_classes_by_range')
def get_classes_by_range():
    designation = request.args.get('designation')

    if not designation:
        return jsonify({'error': 'Designation is required'}), 400

    try:
        if designation == 'LPSTA':
            class_range = range(1, 5)  # 1 to 4
        elif designation == 'UPSTA':
            class_range = range(5, 8)  # 5 to 7
        elif designation == 'HSTA':
            class_range = range(8, 11)  # 8 to 10
        else:
            return jsonify({'error': 'Invalid designation'}), 400

        # Query the database for classes within the range
        classes = class_collection.find(
            {'class': {'$in': [str(c) for c in class_range]}},
            {'_id': 1, 'class': 1, 'division': 1, 'class_teacher_id': 1, 'class_teacher_name': 1}
        )

        # Format the results as a table-like structure
        class_table = []
        for c in classes:
            class_info = {
                'id': str(c['_id']),
                'class': c['class'],
                'division': c['division'],
                'teacher_name': c.get('class_teacher_name', 'Not Assigned'),
                'teacher_id': c.get('class_teacher_id', '')
            }
            class_table.append(class_info)

        if not class_table:
            return jsonify({'warning': 'No classes found for this designation'}), 404

        return jsonify(class_table)
    except Exception as e:
        current_app.logger.error(f"Error fetching classes: {str(e)}")
        return jsonify({'error': f'An error occurred while fetching classes: {str(e)}. Please try again.'}), 500

@admin_bp.route('/fee_categories')
def fee_categories():
    return render_template('admin/fee_categories.html')

@admin_bp.route('/set_new_fees')
def set_new_fees():
    return render_template('admin/set_new_fee.html')

@admin_bp.route('/get_fee_categories', methods=['GET'])
def get_fee_categories():
    try:
        # Fetch fee categories from the database
        fee_categories = fee_category_collection.find({}, {'_id': 1, 'name': 1, 'description': 1})
        
        # Convert ObjectId to string for JSON serialization
        categories_list = [{
            'id': str(category['_id']),
            'name': category['name'],
            'description': category.get('description', '')
        } for category in fee_categories]
        
        return jsonify(categories_list)
    except Exception as e:
        current_app.logger.error(f"Error fetching fee categories: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching fee categories'}), 500

@admin_bp.route('/add_fee_category', methods=['POST'])
def add_fee_category():
    try:
        name = request.form.get('name')
        description = request.form.get('description')
        
        if not name:
            return jsonify({'error': 'Category name is required'}), 400
        
        # Insert new fee category into the database
        result = fee_category_collection.insert_one({
            'name': name,
            'description': description
        })
        
        return jsonify({'message': 'Fee category added successfully', 'id': str(result.inserted_id)}), 201
    except Exception as e:
        current_app.logger.error(f"Error adding fee category: {str(e)}")
        return jsonify({'error': 'An error occurred while adding fee category'}), 500

@admin_bp.route('/get_fee_category', methods=['GET'])
def get_fee_category():
    try:
        category_id = request.args.get('id')
        
        if not category_id:
            return jsonify({'error': 'Category ID is required'}), 400
        
        # Fetch the specific fee category from the database
        category = fee_category_collection.find_one({'_id': ObjectId(category_id)})
        
        if not category:
            return jsonify({'error': 'Fee category not found'}), 404
        
        return jsonify({
            'id': str(category['_id']),
            'name': category['name'],
            'description': category.get('description', '')
        })
    except Exception as e:
        current_app.logger.error(f"Error fetching fee category: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching fee category'}), 500

@admin_bp.route('/update_fee_category', methods=['POST'])
def update_fee_category():
    try:
        category_id = request.form.get('id')
        name = request.form.get('name')
        description = request.form.get('description')
        
        if not category_id or not name:
            return jsonify({'error': 'Category ID and name are required'}), 400
        
        # Update the fee category in the database
        result = fee_category_collection.update_one(
            {'_id': ObjectId(category_id)},
            {'$set': {'name': name, 'description': description}}
        )
        
        if result.modified_count == 0:
            return jsonify({'error': 'Fee category not found or no changes made'}), 404
        
        return jsonify({'message': 'Fee category updated successfully'})
    except Exception as e:
        current_app.logger.error(f"Error updating fee category: {str(e)}")
        return jsonify({'error': 'An error occurred while updating fee category'}), 500

@admin_bp.route('/delete_fee_categories', methods=['POST'])
def delete_fee_categories():
    try:
        category_ids = request.form.getlist('categories[]')
        
        if not category_ids:
            return jsonify({'error': 'No categories selected for deletion'}), 400
        
        # Convert string IDs to ObjectId
        object_ids = [ObjectId(id) for id in category_ids]
        
        # Delete the selected fee categories from the database
        result = fee_category_collection.delete_many({'_id': {'$in': object_ids}})
        
        if result.deleted_count == 0:
            return jsonify({'error': 'No fee categories were deleted'}), 404
        
        return jsonify({'message': f'{result.deleted_count} fee categories deleted successfully'})
    except Exception as e:
        current_app.logger.error(f"Error deleting fee categories: {str(e)}")
        return jsonify({'error': 'An error occurred while deleting fee categories'}), 500
    
@admin_bp.route('/set_new_fee', methods=['GET', 'POST'])
def set_new_fee():
    if request.method == 'POST':
        try:
            # Extract data from the JSON request
            data = request.get_json()
            applicability = data.get('applicability')
            class_ids = data.get('class_ids')
            category_id = data.get('category_id')
            description = data.get('description')
            amount = float(data.get('amount'))
            due_date = data.get('due_date')
            status = data.get('status')

            # Fetch the category name
            category = fee_category_collection.find_one({'_id': ObjectId(category_id)})
            if not category:
                return jsonify({'error': 'Invalid category ID'}), 400
            category_name = category['name']

            # Create a new fee document
            new_fee = {
                'applicability': applicability,
                'class_ids': class_ids if class_ids else None,
                'category_id': ObjectId(category_id),
                'category_name': category_name,
                'description': description,
                'amount': amount,
                'due_date': due_date,
                'status': status,
                'created_at': datetime.utcnow()
            }

            # Insert the new fee into the database
            result = fee_collection.insert_one(new_fee)

            if result.inserted_id:
                return jsonify({'message': 'New fee set successfully!'}), 200
            else:
                return jsonify({'error': 'Failed to set new fee'}), 500

        except Exception as e:
            current_app.logger.error(f"Error setting new fee: {str(e)}")
            return jsonify({'error': 'An error occurred while setting new fee'}), 500

    # If it's a GET request, render the set_new_fee.html template
    return render_template('admin/set_new_fee.html')

@admin_bp.route('/get_classes', methods=['GET'])
def get_classes():
    try:
        classes = list(class_collection.find({}, {'_id': 1, 'class': 1, 'division': 1}))
        for cls in classes:
            cls['id'] = str(cls['_id'])
            cls['name'] = f"{cls['class']} {cls['division']}"
            del cls['_id'], cls['class'], cls['division']
        return jsonify(classes), 200
    except Exception as e:
        current_app.logger.error(f"Error fetching classes: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching classes'}), 500
@admin_bp.route('/view_all_fees')
def view_all_fees():
    try:
        # Fetch all fees from the database
        fees = list(fee_collection.find())
        
        # Convert ObjectId to string for each fee and handle None values
        for fee in fees:
            fee['id'] = str(fee['_id'])
            fee['class_ids'] = fee.get('class_ids', [])
            for key, value in fee.items():
                if value is None:
                    fee[key] = ""  # Replace None with empty string
        
        return render_template('admin/view_all_fees.html', fees=fees)
    except Exception as e:
        current_app.logger.error(f"Error fetching fees: {str(e)}")
        return render_template('admin/view_all_fees.html', error='An error occurred while fetching fees')

@admin_bp.route('/update_fee_status', methods=['POST'])
def update_fee_status():
    try:
        fee_id = request.form.get('id')
        new_status = request.form.get('status')
        
        # Update the fee status in the database
        result = fee_collection.update_one(
            {'_id': ObjectId(fee_id)},
            {'$set': {'status': new_status}}
        )
        
        if result.modified_count > 0:
            return jsonify({'success': True}), 200
        else:
            return jsonify({'success': False, 'message': 'Fee not found or status not updated'}), 404
    except Exception as e:
        current_app.logger.error(f"Error updating fee status: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while updating fee status'}), 500

@admin_bp.route('/view_get_fee_categories', methods=['GET'])
def view_get_fee_categories():
    try:
        # Fetch all fee categories from the database
        categories = list(fee_category_collection.find({}, {'_id': 1, 'name': 1}))
        
        # Convert ObjectId to string for JSON serialization
        formatted_categories = [{'id': str(cat['_id']), 'name': cat['name']} for cat in categories]
        
        return jsonify(formatted_categories), 200
    except Exception as e:
        current_app.logger.error(f"Error fetching fee categories: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching fee categories'}), 500

@admin_bp.route('/update_fee', methods=['POST'])
def update_fee():
    try:
        fee_id = request.form.get('feeId')
        amount = float(request.form.get('amount'))
        category = request.form.get('category')
        due_date = request.form.get('dueDate')
        description = request.form.get('description')
        applicability = request.form.get('applicability')
        class_ids = request.form.get('class_ids').split(',') if applicability == 'class_specific' else None

        # Update the fee in the database
        update_data = {
            'amount': amount,
            'category_name': category,
            'due_date': due_date,
            'description': description,
            'applicability': applicability,
            'class_ids': class_ids
        }
        result = fee_collection.update_one(
            {'_id': ObjectId(fee_id)},
            {'$set': update_data}
        )

        if result.modified_count > 0:
            return jsonify({'success': True}), 200
        else:
            return jsonify({'success': False, 'message': 'Fee not found or not updated'}), 404
    except Exception as e:
        current_app.logger.error(f"Error updating fee: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while updating fee'}), 500


@admin_bp.route('/delete_fee', methods=['POST'])
def delete_fee():
    try:
        fee_id = request.form.get('feeId')

        if not fee_id:
            return jsonify({'success': False, 'message': 'Fee ID is required'}), 400

        result = fee_collection.delete_one({'_id': ObjectId(fee_id)})

        if result.deleted_count > 0:
            return jsonify({'success': True, 'message': 'Fee deleted successfully'}), 200
        else:
            return jsonify({'success': False, 'message': 'Fee not found'}), 404
    except Exception as e:
        current_app.logger.error(f"Error deleting fee: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while deleting fee'}), 500

@admin_bp.route('/add_subject', methods=['GET'])
def add_subject():
    return render_template('admin/add_subject.html')

@admin_bp.route('/assign_subject_teacher', methods=['GET'])
def assign_subject_teachers():
    return render_template('admin/assign_subject_teacher.html')

@admin_bp.route('/get_subjectss', methods=['GET'])
def get_subjectss():
    try:
        subjects = db.subject_collection.find({}, {'_id': 1, 'name': 1, 'section': 1, 'code': 1})
        subject_list = [
            {
                'id': str(subject['_id']),
                'name': subject['name'],
                'section': subject['section'],
                'code': subject['code']
            } for subject in subjects
        ]
        return jsonify({'success': True, 'subjects': subject_list}), 200
    except Exception as e:
        current_app.logger.error(f"Error fetching subjects: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while fetching subjects'}), 500

@admin_bp.route('/delete_subject', methods=['POST'])
def delete_subject():
    try:
        subject_id = request.form.get('subjectId')

        if not subject_id:
            return jsonify({'success': False, 'message': 'Subject ID is required'}), 400

        result = db.subject_collection.delete_one({'_id': ObjectId(subject_id)})

        if result.deleted_count > 0:
            return jsonify({'success': True, 'message': 'Subject deleted successfully'}), 200
        else:
            return jsonify({'success': False, 'message': 'Subject not found'}), 404
    except Exception as e:
        current_app.logger.error(f"Error deleting subject: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while deleting subject'}), 500
@admin_bp.route('/add_subjects', methods=['POST'])
def add_subjects():
    try:
        section = request.form.get('section')
        name = request.form.get('name')
        code = request.form.get('code')

        if not all([section, name, code]):
            return jsonify({'success': False, 'message': 'All fields are required'}), 400

        new_subject = {
            'section': section,
            'name': name,
            'code': code
        }

        result = db.subject_collection.insert_one(new_subject)

        if result.inserted_id:
            return jsonify({'success': True, 'message': 'Subject added successfully'}), 200
        else:
            return jsonify({'success': False, 'message': 'Failed to add subject'}), 500

    except Exception as e:
        current_app.logger.error(f"Error adding subject: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while adding subject'}), 500

@admin_bp.route('/update_subject', methods=['POST'])
def update_subject():
    try:
        subject_id = request.form.get('id')  # Changed from 'subjectId' to 'id'
        section = request.form.get('section')
        name = request.form.get('name')
        code = request.form.get('code')

        if not all([subject_id, section, name, code]):
            return jsonify({'success': False, 'message': 'All fields are required'}), 400

        update_data = {
            'section': section,
            'name': name,
            'code': code
        }

        result = db.subject_collection.update_one(
            {'_id': ObjectId(subject_id)},
            {'$set': update_data}
        )

        if result.modified_count > 0:
            return jsonify({'success': True, 'message': 'Subject updated successfully'}), 200
        elif result.matched_count > 0:
            return jsonify({'success': True, 'message': 'No changes were made to the subject'}), 200
        else:
            return jsonify({'success': False, 'message': 'Subject not found'}), 404

    except Exception as e:
        current_app.logger.error(f"Error updating subject: {str(e)}")
        return jsonify({'success': False, 'message': 'Error updating subject. Please try again.'}), 500
@admin_bp.route('/get_classes_by_section', methods=['GET'])
def get_classes_by_section():
    try:
        section = request.args.get('section')
        if not section:
            return jsonify({'error': 'Section is required'}), 400

        class_range = []
        if section == 'LPSTA':
            class_range = ['1', '2', '3', '4']
        elif section == 'UPSTA':
            class_range = ['5', '6', '7']
        elif section == 'HSTA':
            class_range = ['8', '9', '10']

        # Fetch classes from the database that match the section's class range
        classes = list(class_collection.find(
            {'class': {'$in': class_range}},
            {'_id': 1, 'class': 1, 'division': 1}
        ))

        # Format the classes for JSON response
        formatted_classes = []
        for cls in classes:
            formatted_classes.append({
                'id': str(cls['_id']),
                'class': cls['class'],
                'division': cls['division']
            })

        return jsonify(formatted_classes)
    except Exception as e:
        current_app.logger.error(f"Error fetching classes: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching classes'}), 500

@admin_bp.route('/get_subjects_by_section', methods=['GET'])
def get_subjects_by_section():
    try:
        section = request.args.get('section')
        if not section:
            return jsonify({'error': 'Section is required'}), 400

        subjects = list(db.subject_collection.find({'section': section}, {'_id': 1, 'name': 1}))
        for subject in subjects:
            subject['id'] = str(subject['_id'])
            del subject['_id']

        return jsonify(subjects)
    except Exception as e:
        current_app.logger.error(f"Error fetching subjects: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching subjects'}), 500

@admin_bp.route('/get_teachers_by_section', methods=['GET'])
def get_teachers_by_section():
    try:
        section = request.args.get('section')
        if not section:
            return jsonify({'error': 'Section is required'}), 400

        teachers = list(db.teacher_data.find({'designation': section}, {'_id': 1, 'name': 1}))
        for teacher in teachers:
            teacher['id'] = str(teacher['_id'])
            del teacher['_id']

        return jsonify(teachers)
    except Exception as e:
        current_app.logger.error(f"Error fetching teachers: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching teachers'}), 500

@admin_bp.route('/assign_subject_teacher', methods=['POST'])
def assign_subject_teacher():
    try:
        class_name = request.form.get('class_name')
        subject_id = request.form.get('subject_id')
        teacher_id = request.form.get('teacher_id')
        section = request.form.get('section')

        if not all([class_name, subject_id, teacher_id, section]):
            return jsonify({'success': False, 'error': 'All fields are required'}), 400

        # Fetch additional details
        subject_data = db.subject_collection.find_one({'_id': ObjectId(subject_id)})
        teacher_data = db.teacher_data.find_one({'_id': ObjectId(teacher_id)})

        if not all([subject_data, teacher_data]):
            return jsonify({'success': False, 'error': 'Invalid subject or teacher'}), 400

        # Check if assignment already exists
        existing_assignment = db.subject_teacher.find_one({
            'class_name': class_name,
            'subject_id': ObjectId(subject_id)
        })

        if existing_assignment:
            return jsonify({'success': False, 'error': 'Assignment already exists for this class and subject'}), 400

        # Check teacher workload
        teacher_workload = db.subject_teacher.count_documents({'teacher_id': ObjectId(teacher_id)})
        if teacher_workload >= 4:
            flash('Teacher workload is high. Cannot assign more than 4 subjects.', 'error')
            return jsonify({'success': False, 'error': 'Teacher workload is high. Cannot assign more than 4 subjects.'}), 400

        assignment = {
            'class_name': class_name,
            'subject_id': ObjectId(subject_id),
            'subject_name': subject_data['name'],
            'teacher_id': ObjectId(teacher_id),
            'teacher_name': teacher_data['name'],
            'section': section
        }

        result = db.subject_teacher.insert_one(assignment)

        if result.inserted_id:
            return jsonify({'success': True, 'message': 'Assignment successful'})
        else:
            current_app.logger.error("Failed to insert assignment into database")
            return jsonify({'success': False, 'error': 'Error assigning teacher. Please try again.'}), 500

    except Exception as e:
        current_app.logger.error(f"Error assigning subject teacher: {str(e)}")
        if 'workload' in str(e):
            flash('Teacher workload is high. Cannot assign more than 4 subjects.', 'error')
            return jsonify({'success': False, 'error': 'Teacher workload is high. Cannot assign more than 4 subjects.'}), 400
        return jsonify({'success': False, 'error': 'Error assigning teacher. Please try again.'}), 500

@admin_bp.route('/check_exam_category', methods=['POST'])
def check_exam_category():
    try:
        category_name = request.form.get('name')
        if not category_name:
            return jsonify({'exists': False})

        existing_category = db.exam_categories.find_one({'name': category_name})
        return jsonify({'exists': bool(existing_category)})
    except Exception as e:
        current_app.logger.error(f"Error checking exam category: {str(e)}")
        return jsonify({'exists': False, 'error': str(e)})

@admin_bp.route('/get_assignmentss', methods=['GET'])
def get_assignmentss():
    try:
        section = request.args.get('section')
        if not section:
            return jsonify({'error': 'Section is required'}), 400

        assignments = list(db.subject_teacher.find({'section': section}, 
                                                   {'_id': 1, 'class_name': 1, 'subject_name': 1, 'teacher_name': 1}))
        for assignment in assignments:
            assignment['id'] = str(assignment['_id'])
            del assignment['_id']

        return jsonify(assignments)
    except Exception as e:
        current_app.logger.error(f"Error fetching assignments: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching assignments'}), 500

@admin_bp.route('/delete_assignment', methods=['POST'])
def delete_assignment():
    try:
        assignment_id = request.form.get('assignment_id')
        if not assignment_id:
            return jsonify({'success': False, 'error': 'Assignment ID is required'}), 400

        result = db.subject_teacher.delete_one({'_id': ObjectId(assignment_id)})

        if result.deleted_count > 0:
            return jsonify({'success': True, 'message': 'Assignment deleted successfully'})
        else:
            return jsonify({'success': False, 'error': 'Assignment not found'}), 404

    except Exception as e:
        current_app.logger.error(f"Error deleting assignment: {str(e)}")
        return jsonify({'success': False, 'error': 'Error deleting assignment. Please try again.'}), 500
@admin_bp.route('/academic_year', methods=['GET'])
def academic_year():
    return render_template('admin/academic_year.html')

@admin_bp.route('/add_academic_year', methods=['POST'])
def add_academic_year():
    try:
        academic_year = request.form.get('academic_year')
        start_date = request.form.get('start_date')
        end_date = request.form.get('end_date')

        if not all([academic_year, start_date, end_date]):
            return jsonify({'success': False, 'error': 'All fields are required'}), 400

        # Find the current latest academic year
        latest_year = db.academic_years.find_one(sort=[("academic_year", -1)])

        # Set this new year as current
        is_current = True

        # Update all other years to not current
        db.academic_years.update_many({}, {'$set': {'is_current': False}})

        result = db.academic_years.insert_one({
            'academic_year': academic_year,
            'start_date': start_date,
            'end_date': end_date,
            'is_current': is_current
        })

        if result.inserted_id:
            return jsonify({'success': True, 'message': 'Academic year added successfully'})
        else:
            return jsonify({'success': False, 'error': 'Failed to add academic year'}), 500

    except Exception as e:
        current_app.logger.error(f"Error adding academic year: {str(e)}")
        return jsonify({'success': False, 'error': 'An error occurred while adding academic year'}), 500

@admin_bp.route('/get_academic_years', methods=['GET'])
def get_academic_years():
    try:
        academic_years = list(db.academic_years.find({}, {'_id': 1, 'academic_year': 1, 'start_date': 1, 'end_date': 1, 'is_current': 1}))
        for year in academic_years:
            year['id'] = str(year['_id'])
            del year['_id']
        return jsonify(academic_years)
    except Exception as e:
        current_app.logger.error(f"Error fetching academic years: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching academic years'}), 500

@admin_bp.route('/get_academic_year', methods=['GET'])
def get_academic_year():
    try:
        year_id = request.args.get('id')
        if not year_id:
            return jsonify({'error': 'Academic year ID is required'}), 400

        year = db.academic_years.find_one({'_id': ObjectId(year_id)})
        if year:
            year['id'] = str(year['_id'])
            del year['_id']
            return jsonify(year)
        else:
            return jsonify({'error': 'Academic year not found'}), 404
    except Exception as e:
        current_app.logger.error(f"Error fetching academic year: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching academic year'}), 500

@admin_bp.route('/update_academic_year', methods=['POST'])
def update_academic_year():
    try:
        year_id = request.form.get('id')
        academic_year = request.form.get('academic_year')
        start_date = request.form.get('start_date')
        end_date = request.form.get('end_date')

        if not all([year_id, academic_year, start_date, end_date]):
            return jsonify({'success': False, 'error': 'All fields are required'}), 400

        # Find the current latest academic year
        latest_year = db.academic_years.find_one(sort=[("academic_year", -1)])

        # Determine if this updated year should be set as current
        is_current = True if not latest_year or academic_year > latest_year['academic_year'] else False

        # If this is going to be the new current year, update all others to not current
        if is_current:
            db.academic_years.update_many({}, {'$set': {'is_current': False}})

        result = db.academic_years.update_one(
            {'_id': ObjectId(year_id)},
            {'$set': {
                'academic_year': academic_year,
                'start_date': start_date,
                'end_date': end_date,
                'is_current': is_current
            }}
        )

        if result.modified_count > 0:
            return jsonify({'success': True, 'message': 'Academic year updated successfully'})
        else:
            return jsonify({'success': False, 'error': 'No changes made or academic year not found'}), 404

    except Exception as e:
        current_app.logger.error(f"Error updating academic year: {str(e)}")
        return jsonify({'success': False, 'error': 'An error occurred while updating academic year'}), 500

@admin_bp.route('/delete_academic_year', methods=['POST'])
def delete_academic_year():
    try:
        year_id = request.form.get('id')
        if not year_id:
            return jsonify({'success': False, 'error': 'Academic year ID is required'}), 400

        result = db.academic_years.delete_one({'_id': ObjectId(year_id)})

        if result.deleted_count > 0:
            # After deletion, set the latest year as current
            latest_year = db.academic_years.find_one(sort=[("academic_year", -1)])
            if latest_year:
                db.academic_years.update_many({}, {'$set': {'is_current': False}})
                db.academic_years.update_one({'_id': latest_year['_id']}, {'$set': {'is_current': True}})
            return jsonify({'success': True, 'message': 'Academic year deleted successfully'})
        else:
            return jsonify({'success': False, 'error': 'Academic year not found'}), 404

    except Exception as e:
        current_app.logger.error(f"Error deleting academic year: {str(e)}")
        return jsonify({'success': False, 'error': 'An error occurred while deleting academic year'}), 500

@admin_bp.route('/set_current_academic_year', methods=['POST'])
def set_current_academic_year():
    try:
        year_id = request.form.get('id')
        if not year_id:
            return jsonify({'success': False, 'error': 'Academic year ID is required'}), 400

        # Update all academic years to set is_current to False
        db.academic_years.update_many({}, {'$set': {'is_current': False}})

        # Set the selected academic year as current
        result = db.academic_years.update_one(
            {'_id': ObjectId(year_id)},
            {'$set': {'is_current': True}}
        )

        if result.modified_count > 0:
            return jsonify({'success': True, 'message': 'Current academic year updated successfully'})
        else:
            return jsonify({'success': False, 'error': 'Academic year not found or no changes made'}), 404

    except Exception as e:
        current_app.logger.error(f"Error setting current academic year: {str(e)}")
        return jsonify({'success': False, 'error': 'An error occurred while setting current academic year'}), 500



from flask import jsonify, request
from bson import ObjectId

@admin_bp.route('/get_exam_categories', methods=['GET'])
def get_exam_categories():
    try:
        categories = list(db.exam_categories.find())
        for category in categories:
            category['_id'] = str(category['_id'])
        return jsonify({'success': True, 'categories': categories})
    except Exception as e:
        current_app.logger.error(f"Error fetching exam categories: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while fetching exam categories'})

@admin_bp.route('/add_exam_category', methods=['GET', 'POST'])
def add_exam_category():
    if request.method == 'POST':
        try:
            category_name = request.form.get('name')
            if not category_name:
                return jsonify({'success': False, 'message': 'Category name is required'})

            existing_category = db.exam_categories.find_one({'name': category_name})
            if existing_category:
                return jsonify({'success': False, 'message': 'Category already exists'})

            result = db.exam_categories.insert_one({'name': category_name})
            if result.inserted_id:
                return jsonify({'success': True, 'message': 'Exam category added successfully'})
            else:
                return jsonify({'success': False, 'message': 'Failed to add exam category'})
        except Exception as e:
            current_app.logger.error(f"Error adding exam category: {str(e)}")
            return jsonify({'success': False, 'message': 'An error occurred while adding exam category'})
    else:
        return render_template('admin/add_exam_category.html')

@admin_bp.route('/get_exam_category', methods=['GET'])
def get_exam_category():
    try:
        category_id = request.args.get('id')
        category = db.exam_categories.find_one({'_id': ObjectId(category_id)})
        if category:
            category['_id'] = str(category['_id'])
            return jsonify({'success': True, 'category': category})
        else:
            return jsonify({'success': False, 'message': 'Exam category not found'})
    except Exception as e:
        current_app.logger.error(f"Error fetching exam category: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while fetching exam category'})

@admin_bp.route('/update_exam_category', methods=['POST'])
def update_exam_category():
    try:
        category_id = request.form.get('id')
        category_name = request.form.get('name')
        if not category_id or not category_name:
            return jsonify({'success': False, 'message': 'Category ID and name are required'})

        result = db.exam_categories.update_one(
            {'_id': ObjectId(category_id)},
            {'$set': {'name': category_name}}
        )
        if result.modified_count > 0:
            return jsonify({'success': True, 'message': 'Exam category updated successfully'})
        else:
            return jsonify({'success': False, 'message': 'Failed to update exam category'})
    except Exception as e:
        current_app.logger.error(f"Error updating exam category: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while updating exam category'})

@admin_bp.route('/delete_exam_category', methods=['POST'])
def delete_exam_category():
    try:
        category_id = request.form.get('id')
        if not category_id:
            return jsonify({'success': False, 'message': 'Category ID is required'})

        result = db.exam_categories.delete_one({'_id': ObjectId(category_id)})
        if result.deleted_count > 0:
            return jsonify({'success': True, 'message': 'Exam category deleted successfully'})
        else:
            return jsonify({'success': False, 'message': 'Failed to delete exam category'})
    except Exception as e:
        current_app.logger.error(f"Error deleting exam category: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while deleting exam category'})
@admin_bp.route('/assign_exam', methods=['GET'])
def assign_exam():
    try:
        return render_template('admin/assign_exams.html')
    except Exception as e:
        current_app.logger.error(f"Error loading assign exams page: {str(e)}")
        return jsonify({'success': False, 'error': f'An error occurred while loading the assign exams page: {str(e)}'}), 500

@admin_bp.route('/get_exam_categories', methods=['GET'])
def get_exam_categoriess():
    try:
        categories = list(db.exam_categories.find())
        for category in categories:
            category['_id'] = str(category['_id'])
        return jsonify({"success": True, "categories": categories})
    except Exception as e:
        current_app.logger.error(f"Error fetching exam categories: {str(e)}")
        return jsonify({"success": False, "message": str(e)})

@admin_bp.route('/get_classes', methods=['GET'])
def get_classess():
    try:
        classes = list(db.classes.find({}, {"_id": 1, "name": 1}))
        for cls in classes:
            cls['id'] = str(cls['_id'])
            del cls['_id']
        return jsonify(classes)
    except Exception as e:
        current_app.logger.error(f"Error fetching classes: {str(e)}")
        return jsonify({"error": str(e)}), 500
    
@admin_bp.route('/get_classes2', methods=['GET'])
def get_classess2():
    try:
        # Fetch all classes from the database
        classes = list(class_collection.find({}, {"class": 1}))
        
        # Extract unique class numbers and sort them
        unique_classes = sorted(set(cls['class'] for cls in classes))
        
        # Format the result
        result = [{'id': str(cls), 'name': str(cls)} for cls in unique_classes]
        
        return jsonify(result)
    except Exception as e:
        current_app.logger.error(f"Error fetching classes: {str(e)}")
        return jsonify({"error": str(e)}), 500
    
from bson import ObjectId

from bson import ObjectId

from bson import ObjectId
from collections import defaultdict

@admin_bp.route('/get_classes3', methods=['GET'])
def get_classess3():
    try:
        # Fetch all classes from the database
        classes = list(class_collection.find({}, {"_id": 1, "class": 1}))
        
        # Group classes by class number
        class_groups = defaultdict(list)
        for cls in classes:
            class_groups[int(cls['class'])].append(str(cls['_id']))
        
        # Sort class numbers and create result
        result = [
            {
                'id': class_groups[class_num][0],  # Use the first ID for each class
                'name': str(class_num)
            }
            for class_num in sorted(class_groups.keys())
        ]
        
        return jsonify(result)
    except Exception as e:
        current_app.logger.error(f"Error fetching classes: {str(e)}")
        return jsonify({"error": str(e)}), 500

@admin_bp.route('/assign_exam', methods=['POST'])
def assign_exam_post():
    try:
        data = request.get_json()
        current_app.logger.info(f"Received data: {data}")  # Log received data

        exam_data = {
            "exam_category_id": ObjectId(data['exam_category_id']),
            "total_marks": int(data['total_marks']),
            "last_date_for_marks": data['last_date_for_marks'],
            "applicability": data['applicability'],
            "created_at": datetime.utcnow(),
            "status": "Active"
        }

        if data['applicability'] == 'all_classes':
            exam_data['all_classes'] = True
            exam_data['sections'] = []
            exam_data['classes'] = []
        elif data['applicability'] == 'selected_sections':
            exam_data['sections'] = data['sections']
            exam_data['classes'] = []
        elif data['applicability'] == 'selected_classes':
            exam_data['classes'] = [int(c) for c in data['classes'] if c]
            exam_data['sections'] = []

        current_app.logger.info(f"Processed exam data: {exam_data}")  # Log processed data

        result = db.assigned_exams.insert_one(exam_data)

        if result.inserted_id:
            return jsonify({"success": True, "message": "Exam assigned successfully"}), 200
        else:
            return jsonify({"success": False, "message": "Failed to assign exam"}), 500

    except Exception as e:
        current_app.logger.error(f"Error assigning exam: {str(e)}")
        return jsonify({"success": False, "message": f"An error occurred while assigning the exam: {str(e)}"}), 500
@admin_bp.route('/view_all_exams')
def view_all_exams():
    try:
        exams = list(db.assigned_exams.find())
        
        for exam in exams:
            exam['id'] = str(exam['_id'])
            exam['category_name'] = db.exam_categories.find_one({'_id': exam['exam_category_id']})['name']
            
            if exam['applicability'] == 'all_classes':
                exam['applicability_details'] = 'All Classes'
            elif exam['applicability'] == 'selected_sections':
                exam['applicability_details'] = f"Selected Sections: {', '.join(exam['sections'])}"
            elif exam['applicability'] == 'selected_classes':
                exam['applicability_details'] = f"Selected Classes: {', '.join(map(str, exam['classes']))}"
            else:
                exam['applicability_details'] = 'Unknown'
            
            for key, value in exam.items():
                if value is None:
                    exam[key] = ""
        
        return render_template('admin/view_all_exams.html', exams=exams)
    except Exception as e:
        current_app.logger.error(f"Error fetching exams: {str(e)}")
        return render_template('admin/view_all_exams.html', error='An error occurred while fetching exams')

@admin_bp.route('/update_exam_status', methods=['POST'])
def update_exam_status():
    try:
        exam_id = request.form.get('id')
        new_status = request.form.get('status')
        
        result = db.assigned_exams.update_one(
            {'_id': ObjectId(exam_id)},
            {'$set': {'status': new_status}}
        )
        
        if result.modified_count > 0:
            return jsonify({'success': True}), 200
        else:
            return jsonify({'success': False, 'message': 'Exam not found or status not changed'}), 404
    except Exception as e:
        current_app.logger.error(f"Error updating exam status: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while updating exam status'}), 500

@admin_bp.route('/update_exam', methods=['POST'])
def update_exam():
    try:
        exam_id = request.form.get('examId')
        category = request.form.get('category')
        total_marks = int(request.form.get('totalMarks'))
        last_date = request.form.get('lastDate')
        applicability = request.form.get('applicability')
        sections = request.form.get('sections', '').split(',') if request.form.get('sections') else []
        classes = [int(c) for c in request.form.get('classes', '').split(',') if c] if request.form.get('classes') else []

        # Find the exam category ID
        exam_category = db.exam_categories.find_one({'name': category})
        if not exam_category:
            return jsonify({'success': False, 'message': 'Exam category not found'}), 404

        update_data = {
            'exam_category_id': exam_category['_id'],
            'total_marks': total_marks,
            'last_date_for_marks': last_date,
            'applicability': applicability,
            'all_classes': applicability == 'all_classes',
            'sections': sections,
            'classes': classes
        }

        result = db.assigned_exams.update_one(
            {'_id': ObjectId(exam_id)},
            {'$set': update_data}
        )

        if result.modified_count > 0:
            return jsonify({'success': True, 'message': 'Exam updated successfully'}), 200
        else:
            return jsonify({'success': False, 'message': 'No changes were made to the exam'}), 200

    except Exception as e:
        current_app.logger.error(f"Error updating exam: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while updating the exam'}), 500

@admin_bp.route('/delete_exam', methods=['POST'])
def delete_exam():
    try:
        exam_id = request.form.get('examId')

        if not exam_id:
            return jsonify({'success': False, 'message': 'Exam ID is required'}), 400

        result = db.assigned_exams.delete_one({'_id': ObjectId(exam_id)})

        if result.deleted_count > 0:
            return jsonify({'success': True, 'message': 'Exam deleted successfully'}), 200
        else:
            return jsonify({'success': False, 'message': 'Exam not found'}), 404
    except Exception as e:
        current_app.logger.error(f"Error deleting exam: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while deleting exam'}), 500

@admin_bp.route('/get_all_classes', methods=['GET'])
def get_all_classes():
    try:
        classes = list(class_collection.find({}, {'_id': 1, 'class': 1}))
        formatted_classes = [{'id': str(cls['_id']), 'name': cls['class']} for cls in classes]
        return jsonify(formatted_classes)
    except Exception as e:
        current_app.logger.error(f"Error fetching classes: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching classes'}), 500
    
@admin_bp.route('/manage_events')
def manage_events():
    return render_template('admin/manage_events.html')

@admin_bp.route('/get_events', methods=['GET'])
def get_events():
    try:
        events = list(db.events.find())
        for event in events:
            event['id'] = str(event['_id'])
            del event['_id']
        return jsonify(events), 200
    except Exception as e:
        current_app.logger.error(f"Error fetching events: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching events'}), 500

@admin_bp.route('/create_event', methods=['POST'])
def create_event():
    try:
        event_data = {
            'name': request.form.get('name'),
            'date': request.form.get('date'),
            'time': request.form.get('time'),
            'description': request.form.get('description')
        }
        
        # Validate the data
        if not all(event_data.values()):
            return jsonify({'success': False, 'message': 'All fields are required'}), 400

        # Insert event into events collection
        result = db.events.insert_one(event_data)
        
        if result.inserted_id:
            # Create notification for the event
            notification_data = {
                'title': f"New Event: {event_data['name']}",
                'description': f"Date: {event_data['date']}, Time: {event_data['time']}\n{event_data['description']}",
                'applicability': 'all',
                'created_at': datetime.now(),
                'status': True,
                'event_id': str(result.inserted_id)
            }
            db.notifications.insert_one(notification_data)
            
            return jsonify({'success': True, 'id': str(result.inserted_id)}), 201
        else:
            return jsonify({'success': False, 'message': 'Failed to insert event into database'}), 500
    except Exception as e:
        current_app.logger.error(f"Error creating event: {str(e)}")
        return jsonify({'success': False, 'message': f'An error occurred while creating event: {str(e)}'}), 500

@admin_bp.route('/update_event', methods=['POST'])
def update_event():
    try:
        event_id = request.form.get('id')
        update_data = {
            'name': request.form.get('name'),
            'date': request.form.get('date'),
            'time': request.form.get('time'),
            'description': request.form.get('description')
        }
        result = db.events.update_one({'_id': ObjectId(event_id)}, {'$set': update_data})
        if result.modified_count > 0:
            # Update or create notification for the event
            notification_data = {
                'title': f"Updated Event: {update_data['name']}",
                'description': f"Date: {update_data['date']}, Time: {update_data['time']}\n{update_data['description']}",
                'applicability': 'all',
                'created_at': datetime.now(),
                'status': True,
                'event_id': event_id
            }
            db.notifications.update_one(
                {'event_id': event_id},
                {'$set': notification_data},
                upsert=True
            )
            return jsonify({'success': True}), 200
        else:
            return jsonify({'success': False, 'message': 'Event not found or not updated'}), 404
    except Exception as e:
        current_app.logger.error(f"Error updating event: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while updating event'}), 500

@admin_bp.route('/delete_event', methods=['POST'])
def delete_event():
    try:
        event_id = request.form.get('id')
        
        # Delete the event
        event_result = db.events.delete_one({'_id': ObjectId(event_id)})
        
        # Delete the associated notification
        notification_result = db.notifications.delete_one({'event_id': event_id})
        
        if event_result.deleted_count > 0:
            message = 'Event deleted successfully'
            if notification_result.deleted_count > 0:
                message += ' along with its associated notification'
            return jsonify({'success': True, 'message': message}), 200
        else:
            return jsonify({'success': False, 'message': 'Event not found'}), 404
    except Exception as e:
        current_app.logger.error(f"Error deleting event: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while deleting event'}), 500

@admin_bp.route('/manage_notifications')
def manage_notifications():
    return render_template('admin/manage_notifications.html')
from app import socketio

@admin_bp.route('/create_notification', methods=['POST'])
def create_notification():
    try:
        title = request.form.get('title')
        description = request.form.get('description')
        applicability = request.form.get('applicability')
        class_ids = json.loads(request.form.get('class_ids', '[]'))

        notification_data = {
            'title': title,
            'description': description,
            'applicability': applicability,
            'created_at': datetime.now(),
            'status': True
        }

        if applicability == 'class_specific':
            notification_data['class_ids'] = class_ids

        if 'file' in request.files:
            file = request.files['file']
            if file.filename != '':
                filename = secure_filename(file.filename)
                file_path = os.path.join(current_app.config['UPLOAD_FOLDER'], filename)
                file.save(file_path)
                notification_data['file_path'] = file_path

        result = db.notifications.insert_one(notification_data)
        
        if result.inserted_id:
            new_notification = notification_data.copy()
            new_notification['_id'] = str(result.inserted_id)
            
            try:
                # Emit the new notification based on applicability
                if new_notification['applicability'] in ['all', 'all_students', 'teachers']:
                    socketio.emit('new_notification', {'notification': new_notification})
                elif new_notification['applicability'] == 'class_specific' and 'class_ids' in new_notification:
                    students = db.student_data.find({'class': {'$in': new_notification['class_ids']}})
                    for student in students:
                        if '_id' in student:
                            socketio.emit('new_notification', {'notification': new_notification}, room=str(student['_id']))
            except Exception as socket_error:
                current_app.logger.error(f"Socket emission error: {str(socket_error)}")
                # Continue with the notification creation even if socket emission fails
            
            return jsonify({'success': True, 'message': 'Notification created successfully'}), 201
        else:
            return jsonify({'success': False, 'message': 'Failed to create notification'}), 500
    except Exception as e:
        current_app.logger.error(f"Error creating notification: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while creating notification'}), 500

@admin_bp.route('/get_notifications', methods=['GET'])
def get_notifications():
    try:
        notifications = list(db.notifications.find())
        for notification in notifications:
            notification['_id'] = str(notification['_id'])
            notification['created_at'] = notification['created_at'].strftime('%Y-%m-%d %H:%M:%S')
            if notification['applicability'] == 'class_specific':
                class_ids = notification.get('class_ids', [])
                class_names = []
                for class_id in class_ids:
                    class_doc = class_collection.find_one({'_id': ObjectId(class_id)})
                    if class_doc:
                        class_names.append(class_doc.get('class', ''))  # Only get the class name
                notification['class_names'] = ', '.join(set(class_names))  # Use set to remove duplicates
            
            # Check if file exists and add file information
            if 'file_path' in notification:
                file_path = notification['file_path']
                if os.path.exists(file_path):
                    notification['has_file'] = True
                    notification['file_name'] = os.path.basename(file_path)
                else:
                    notification['has_file'] = False
            else:
                notification['has_file'] = False

        return jsonify(notifications), 200
    except Exception as e:
        current_app.logger.error(f"Error fetching notifications: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching notifications'}), 500

@admin_bp.route('/get_notification/<notification_id>', methods=['GET'])
def get_notification(notification_id):
    try:
        notification = db.notifications.find_one({'_id': ObjectId(notification_id)})
        if notification:
            notification['_id'] = str(notification['_id'])
            notification['created_at'] = notification['created_at'].strftime('%Y-%m-%d %H:%M:%S')
            return jsonify(notification), 200
        else:
            return jsonify({'error': 'Notification not found'}), 404
    except Exception as e:
        current_app.logger.error(f"Error fetching notification: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching the notification'}), 500

@admin_bp.route('/update_notification', methods=['POST'])
def update_notification():
    try:
        notification_id = request.form.get('id')
        update_data = {
            'title': request.form.get('title'),
            'description': request.form.get('description'),
            'applicability': request.form.get('applicability')
        }
        
        if update_data['applicability'] == 'class_specific':
            update_data['class_ids'] = json.loads(request.form.get('class_ids', '[]'))
        else:
            # Remove class_ids if applicability is not class_specific
            db.notifications.update_one(
                {'_id': ObjectId(notification_id)},
                {'$unset': {'class_ids': ''}}
            )

        # Handle file upload if present
        if 'file' in request.files:
            file = request.files['file']
            if file.filename != '':
                filename = secure_filename(file.filename)
                file_path = os.path.join(current_app.config['UPLOAD_FOLDER'], filename)
                file.save(file_path)
                update_data['file_path'] = file_path

        result = db.notifications.update_one(
            {'_id': ObjectId(notification_id)},
            {'$set': update_data}
        )
        
        if result.modified_count > 0:
            return jsonify({'success': True}), 200
        else:
            return jsonify({'success': False, 'message': 'Notification not found or not updated'}), 404
    except Exception as e:
        current_app.logger.error(f"Error updating notification: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while updating notification'}), 500

@admin_bp.route('/delete_notification', methods=['POST'])
def delete_notification():
    try:
        notification_id = request.form.get('id')
        result = db.notifications.delete_one({'_id': ObjectId(notification_id)})
        if result.deleted_count > 0:
            return jsonify({'success': True, 'message': 'Notification deleted successfully'}), 200
        else:
            return jsonify({'success': False, 'message': 'Notification not found'}), 404
    except Exception as e:
        current_app.logger.error(f"Error deleting notification: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while deleting notification'}), 500

@admin_bp.route('/toggle_notification_status', methods=['POST'])
def toggle_notification_status():
    try:
        notification_id = request.form.get('id')
        new_status = request.form.get('status') == 'true'
        
        result = db.notifications.update_one(
            {'_id': ObjectId(notification_id)},
            {'$set': {'status': new_status}}
        )
        
        if result.modified_count > 0:
            return jsonify({'success': True}), 200
        else:
            return jsonify({'success': False, 'message': 'Notification not found or status not changed'}), 404
    except Exception as e:
        current_app.logger.error(f"Error toggling notification status: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while toggling notification status'}), 500

@admin_bp.route('/view_notification_file/<notification_id>')
def view_notification_file(notification_id):
    try:
        notification = db.notifications.find_one({'_id': ObjectId(notification_id)})
        if notification and 'file_path' in notification:
            file_path = notification['file_path']
            if os.path.exists(file_path):
                return send_file(file_path, as_attachment=True)
            else:
                current_app.logger.error(f"File not found at path: {file_path}")
                return "File not found on server", 404
        else:
            current_app.logger.error(f"Notification not found or file_path not in notification: {notification_id}")
            return "File information not found", 404
    except Exception as e:
        current_app.logger.error(f"Error viewing notification file: {str(e)}", exc_info=True)
        return f"An error occurred while viewing the file: {str(e)}", 500
    
@admin_bp.route('/promote_students', methods=['POST'])
def promote_students():
    current_class = request.form.get('current_class')
    current_division = request.form.get('current_division')
    students_to_promote = request.form.getlist('students_to_promote')

    if not students_to_promote:
        return jsonify({
            'success': False,
            'message': 'No students selected for promotion',
            'icon': 'warning'
        })

    try:
        current_academic_year = get_current_academic_year()
        if not current_academic_year:
            return jsonify({
                'success': False,
                'message': 'No current academic year set',
                'icon': 'error'
            })

        promoted_count = 0
        completed_count = 0

        for student_email in students_to_promote:
            student = collection.find_one({'email': student_email})
            if not student:
                continue

            if int(student['class']) == 10:
                collection.update_one(
                    {'email': student_email},
                    {
                        '$set': {
                            'status': 'Completed'
                            # Removed 'academic_year' update for class 10
                        }
                    }
                )
                completed_count += 1
            elif student['academic_year'] != current_academic_year:
                new_class = int(student['class']) + 1
                collection.update_one(
                    {'email': student_email},
                    {
                        '$set': {
                            'class': new_class,  # Storing as integer
                            'academic_year': current_academic_year
                        }
                    }
                )
                promoted_count += 1

        message = f'{promoted_count} students have been promoted. '
        if completed_count > 0:
            message += f'{completed_count} students have completed their studies.'

        return jsonify({
            'success': True,
            'message': message,
            'icon': 'success'
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'An error occurred while promoting students: {str(e)}',
            'icon': 'error'
        })

@admin_bp.route('/manage_feedback')
def manage_feedback():
    return render_template('admin/feedback.html')

@admin_bp.route('/create_feedback', methods=['POST'])
def create_feedback():
    try:
        title = request.form.get('title')
        due_date = request.form.get('dueDate')
        applicability = request.form.get('applicability')
        questions = json.loads(request.form.get('questions'))

        feedback_data = {
            'title': title,
            'applicability': applicability,
            'due_date': due_date,
            'questions': questions,
            'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'status': True
        }

        if applicability == 'class_specific':
            class_ids = json.loads(request.form.get('class_ids'))
            feedback_data['class_ids'] = class_ids
        elif applicability == 'section_specific':
            sections = json.loads(request.form.get('sections'))
            feedback_data['sections'] = sections

        result = db.feedback.insert_one(feedback_data)

        if result.inserted_id:
            current_app.logger.info(f"Feedback created successfully: {result.inserted_id}")
            return jsonify({'success': True, 'message': 'Feedback created successfully'})
        else:
            current_app.logger.error("Failed to create feedback: No inserted_id returned")
            return jsonify({'success': False, 'message': 'Failed to create feedback'})

    except Exception as e:
        current_app.logger.error(f"Error creating feedback: {str(e)}")
        return jsonify({'success': False, 'message': f'An error occurred while creating feedback: {str(e)}'}), 500

@admin_bp.route('/update_feedback', methods=['POST'])
def update_feedback():
    try:
        feedback_id = request.form.get('id')
        title = request.form.get('title')
        applicability = request.form.get('applicability')
        due_date = request.form.get('dueDate')
        questions = json.loads(request.form.get('questions'))

        update_data = {
            'title': title,
            'applicability': applicability,
            'due_date': due_date,
            'questions': questions
        }

        if applicability == 'class_specific':
            class_ids = json.loads(request.form.get('class_ids', '[]'))
            update_data['class_ids'] = [int(class_id) for class_id in class_ids]
        elif applicability == 'section_specific':
            sections = json.loads(request.form.get('sections', '[]'))
            update_data['sections'] = sections

        result = db.feedback.update_one(
            {'_id': ObjectId(feedback_id)},
            {'$set': update_data}
        )

        if result.modified_count > 0:
            return jsonify({'success': True, 'message': 'Feedback updated successfully'}), 200
        else:
            return jsonify({'success': False, 'message': 'No changes were made to the feedback'}), 200
    except Exception as e:
        current_app.logger.error(f"Error updating feedback: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while updating feedback'}), 500

@admin_bp.route('/get_feedback_by_id', methods=['GET'])
def get_feedback_by_id():
    try:
        feedback_id = request.args.get('id')
        feedback = db.feedback.find_one({'_id': ObjectId(feedback_id)})
        
        if feedback:
            feedback['_id'] = str(feedback['_id'])
            return jsonify(feedback), 200
        else:
            return jsonify({'success': False, 'message': 'Feedback not found'}), 404
    except Exception as e:
        current_app.logger.error(f"Error fetching feedback: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while fetching feedback'}), 500

@admin_bp.route('/get_feedback', methods=['GET'])
def get_feedback():
    try:
        current_app.logger.info("Fetching feedback data")
        feedback_data = list(db.feedback.find().sort('created_at', -1))
        current_app.logger.info(f"Found {len(feedback_data)} feedback items")
        
        processed_feedback = []
        for item in feedback_data:
            processed_item = {
                '_id': str(item['_id']),
                'title': item['title'],
                'applicability': item['applicability'],
                'due_date': item['due_date'],
                'created_at': item['created_at'],
                'status': item.get('status', True)
            }
            
            if item['applicability'] == 'class_specific':
                class_names = []
                for class_id in item.get('class_ids', []):
                    class_names.append(str(class_id))
                processed_item['class_names'] = ', '.join(class_names)
            elif item['applicability'] == 'section_specific':
                processed_item['sections'] = item.get('sections', [])

            processed_feedback.append(processed_item)

        current_app.logger.info(f"Processed feedback data: {processed_feedback}")
        return jsonify(processed_feedback), 200
    except Exception as e:
        current_app.logger.error(f"Error fetching feedback: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching feedback'}), 500

# Add routes for editing and deleting feedback here

@admin_bp.route('/toggle_feedback_status', methods=['POST'])
def toggle_feedback_status():
    try:
        feedback_id = request.form.get('id')
        new_status = request.form.get('status') == 'true'
        
        result = db.feedback.update_one(
            {'_id': ObjectId(feedback_id)},
            {'$set': {'status': new_status}}
        )
        
        if result.modified_count > 0:
            return jsonify({'success': True}), 200
        else:
            return jsonify({'success': False, 'message': 'Feedback not found or status not changed'}), 404
    except Exception as e:
        current_app.logger.error(f"Error toggling feedback status: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while toggling feedback status'}), 500

@admin_bp.route('/delete_feedback', methods=['POST'])
def delete_feedback():
    try:
        feedback_id = request.form.get('id')
        result = db.feedback.delete_one({'_id': ObjectId(feedback_id)})
        if result.deleted_count > 0:
            return jsonify({'success': True, 'message': 'Feedback deleted successfully'}), 200
        else:
            return jsonify({'success': False, 'message': 'Feedback not found'}), 404
    except Exception as e:
        current_app.logger.error(f"Error deleting feedback: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while deleting feedback'}), 500 
    
@admin_bp.route('/feedback_responses')
def feedback_responses():
    try:
        # Fetch all classes with their divisions from class_data collection
        classes = list(db.class_data.find({}, {'_id': 0, 'class': 1, 'division': 1}))
        
        # Sort classes numerically and alphabetically by division
        classes.sort(key=lambda x: (int(x['class']), x['division']))
        
        return render_template('admin/feedback_responses.html', classes=classes)
    except Exception as e:
        current_app.logger.error(f"Error fetching classes: {str(e)}")
        flash('An error occurred while fetching classes', 'error')
        return redirect(url_for('admin.admin_index'))

@admin_bp.route('/get_feedbacks_for_class', methods=['GET'])
def get_feedbacks_for_class():
    try:
        class_number = request.args.get('class')
        
        # Fetch feedbacks applicable to all students or specific to this class
        feedbacks = list(db.feedback.find({
            '$or': [
                {'applicability': 'all_students'},
                {'applicability': 'class_specific', 'class_ids': int(class_number)},
            ]
        }))
        
        # Process feedbacks
        for feedback in feedbacks:
            feedback['_id'] = str(feedback['_id'])
        
        return jsonify(feedbacks)
    except Exception as e:
        current_app.logger.error(f"Error fetching feedbacks: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching feedbacks'}), 500

@admin_bp.route('/get_student_responses', methods=['GET'])
def get_student_responses():
    try:
        class_number = request.args.get('class')
        feedback_id = request.args.get('feedback_id')
        
        # Fetch all students from the selected class
        students = list(db.student_data.find({'class': int(class_number)}))
        
        # Fetch responses for the selected feedback and class
        responses = list(db.feedback_responses.find({
            'feedback_id': ObjectId(feedback_id),
            'class': int(class_number)
        }))
        
        # Process the students and responses
        processed_students = []
        for student in students:
            student_data = {
                '_id': str(student['_id']),
                'name': student['name'],
                'adm_no': student['adm_no'],
                'class': student['class']
            }
            
            # Find the corresponding response for this student
            response = next((r for r in responses if str(r['student_id']) == str(student['_id'])), None)
            
            if response:
                student_data['response'] = {
                    '_id': str(response['_id']),
                    'submitted_at': response['submitted_at'].strftime('%Y-%m-%d %H:%M:%S') if isinstance(response['submitted_at'], datetime) else response['submitted_at'],
                    'question_responses': response['question_responses']
                }
            else:
                student_data['response'] = None
            
            processed_students.append(student_data)
        
        return jsonify({
            'students': processed_students
        })
    except Exception as e:
        current_app.logger.error(f"Error fetching student responses: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching student responses'}), 500




@admin_bp.route('/get_response_details', methods=['GET'])
def get_response_details():
    try:
        response_id = request.args.get('id')
        response = db.feedback_responses.find_one({'_id': ObjectId(response_id)})
        
        if response:
            # Convert ObjectId to string for JSON serialization
            response['_id'] = str(response['_id'])
            response['student_id'] = str(response['student_id'])
            response['feedback_id'] = str(response['feedback_id'])
            
            # Format the timestamp
            if isinstance(response['submitted_at'], datetime):
                response['submitted_at'] = response['submitted_at'].strftime('%Y-%m-%d %H:%M:%S')
            
            return jsonify({
                'success': True,
                'response': response
            })
        else:
            return jsonify({
                'success': False,
                'message': 'Response not found'
            }), 404
    except Exception as e:
        current_app.logger.error(f"Error fetching response details: {str(e)}")
        return jsonify({
            'success': False,
            'message': 'An error occurred while fetching response details'
        }), 500
    
@admin_bp.route('/get_passout_students')
def get_passout_students():
    selected_academic_year = request.args.get('academic_year')

    students = list(collection.find({
        'academic_year': selected_academic_year,
        'status': 'Completed'
    }, {
        '_id': 1,
        'adm_no': 1,
        'name': 1,
        'roll_no': 1,
        'email': 1,
        'status': 1
    }))

    for student in students:
        student['_id'] = str(student['_id'])
    
    return jsonify(students)

from io import BytesIO
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet

@admin_bp.route('/get_passout_students')
def get_passout_students_route():
    selected_academic_year = request.args.get('academic_year')
    students = fetch_passout_students(selected_academic_year)
    return jsonify(students)

def fetch_passout_students(academic_year):
    students = list(collection.find({
        'academic_year': academic_year,
        'status': 'Completed'
    }, {
        '_id': 1,
        'adm_no': 1,
        'name': 1,
        'email': 1,
        'status': 1,
        'class': 1,
        'division': 1
    }))

    for student in students:
        student['_id'] = str(student['_id'])
    
    return students

from reportlab.lib.units import inch
from reportlab.lib.pagesizes import landscape, letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Spacer, Image
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

@admin_bp.route('/download_passout_student_list_pdf')
def download_passout_student_list_pdf():
    academic_year = request.args.get('academic_year')
    
    # Fetch pass-out students for the given academic year
    passout_students = fetch_passout_students(academic_year)
    
    # Create a PDF
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(letter), topMargin=0.5*inch, bottomMargin=0.5*inch)
    elements = []

    # Add header
    styles = getSampleStyleSheet()
    header_style = ParagraphStyle(
        'Header1',
        parent=styles['Heading1'],
        fontSize=28,
        textColor=colors.navy,
        spaceAfter=0.3*inch,
        alignment=1  # Center alignment
    )
    elements.append(Paragraph("Scholarch", header_style))

    # Add academic year information
    info_style = ParagraphStyle(
        'Info',
        parent=styles['Normal'],
        fontSize=14,
        textColor=colors.darkslategray,
        spaceAfter=0.2*inch,
        alignment=1  # Center alignment
    )
    elements.append(Paragraph(f"Pass-out Students - Academic Year: {academic_year}", info_style))

    # Add spacer
    elements.append(Spacer(1, 0.3*inch))

    # Create table data
    data = [['Adm No', 'Name', 'Class', 'Division', 'Email', 'Status']]
    for student in passout_students:
        data.append([
            student.get('adm_no', 'N/A'),
            student.get('name', 'N/A'),
            student.get('class', 'N/A'),
            student.get('division', 'N/A'),
            student.get('email', 'N/A'),
            student.get('status', 'N/A')
        ])

    # Create table
    table = Table(data, colWidths=[0.8*inch, 2*inch, 0.8*inch, 0.8*inch, 3*inch, 1*inch])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.navy),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 12),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
        ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
        ('TEXTCOLOR', (0, 1), (-1, -1), colors.black),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 1), (-1, -1), 10),
        ('TOPPADDING', (0, 1), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 1), (-1, -1), 6),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))

    elements.append(table)

    # Add footer
    def add_footer(canvas, doc):
        canvas.saveState()
        canvas.setFont('Helvetica', 9)
        canvas.drawString(0.5*inch, 0.3*inch, f"Generated on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        canvas.drawRightString(doc.pagesize[0] - 0.5*inch, 0.3*inch, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    # Build PDF
    doc.build(elements, onFirstPage=add_footer, onLaterPages=add_footer)

    buffer.seek(0)
    return send_file(
        buffer,
        as_attachment=True,
        download_name=f'passout_students_{academic_year}.pdf',
        mimetype='application/pdf'
    )

@admin_bp.route('/view_students_admin')
def view_students_admin():
    # Fetch all class data from the class_collection
    classes = list(class_collection.find())

    # Group classes and divisions
    grouped_classes = {}
    for item in classes:
        class_name = item.get('class')
        division = item.get('division')
        if class_name not in grouped_classes:
            grouped_classes[class_name] = []
        grouped_classes[class_name].append(division)

    # Sort classes and divisions
    grouped_classes = dict(sorted(grouped_classes.items()))
    for class_name in grouped_classes:
        grouped_classes[class_name].sort()

    # Fetch all academic years
    academic_years = list(set(collection.distinct('academic_year')))
    academic_years.sort(reverse=True)

    return render_template('admin/view_students_admin.html', grouped_classes=grouped_classes, academic_years=academic_years)

@admin_bp.route('/get_divisions')
def get_divisions():
    selected_class = request.args.get('class')
    divisions = list(class_collection.find({'class': selected_class}).distinct('division'))
    return jsonify(divisions)



@admin_bp.route('/get_students')
def get_students():
    selected_class = int(request.args.get('class'))
    selected_division = request.args.get('division')
    current_academic_year = get_current_academic_year()

    students = list(collection.find({
        'class': selected_class,
        'division': selected_division,
        'academic_year': current_academic_year
    }, {
        '_id': 1,
        'adm_no': 1,
        'name': 1,
        'roll_no': 1,
        'email': 1,
        'status': 1
    }))

    for student in students:
        student['_id'] = str(student['_id'])
    
    return jsonify(students)

@admin_bp.route('/get_student_details/<student_id>')
def get_student_details(student_id):
    student = collection.find_one({'_id': ObjectId(student_id)})
    if student:
        student['_id'] = str(student['_id'])  # Convert ObjectId to string
        return jsonify({'success': True, 'student': student})
    else:
        return jsonify({'success': False, 'message': 'Student not found'})
    


@admin_bp.route('/download_student_list_pdf')
def download_student_list_pdf():
    selected_class = int(request.args.get('class'))
    selected_division = request.args.get('division')
    current_academic_year = get_current_academic_year()

    students = list(collection.find({
        'class': selected_class,
        'division': selected_division,
        'academic_year': current_academic_year
    }, {
        'adm_no': 1,
        'name': 1,
        'roll_no': 1,
        'email': 1,
        'status': 1
    }))

    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(letter), topMargin=0.5*inch, bottomMargin=0.5*inch)
    elements = []

    # # Add logo
    # logo_path = os.path.join(current_app.config['UPLOAD_FOLDER'], 'logo.jpg')
    # logo = Image(logo_path, width=1.5*inch, height=1.5*inch)
    # elements.append(logo)

    # Add header
    styles = getSampleStyleSheet()
    header_style = ParagraphStyle(
        'Header1',
        parent=styles['Heading1'],
        fontSize=28,
        textColor=colors.navy,
        spaceAfter=0.3*inch,
        alignment=1  # Center alignment
    )
    elements.append(Paragraph("Scholarch", header_style))

    # Add class and division information
    info_style = ParagraphStyle(
        'Info',
        parent=styles['Normal'],
        fontSize=14,
        textColor=colors.darkslategray,
        spaceAfter=0.2*inch,
        alignment=1  # Center alignment
    )
    elements.append(Paragraph(f"Class: {selected_class} | Division: {selected_division}", info_style))
    elements.append(Paragraph(f"Academic Year: {current_academic_year}", info_style))

    # Add spacer
    elements.append(Spacer(1, 0.3*inch))

    # Create table data
    data = [['Adm No', 'Name', 'Roll No', 'Email', 'Status']]
    for student in students:
        data.append([
            student['adm_no'],
            student['name'],
            student['roll_no'],
            student['email'],
            student['status']
        ])

    # Create table
    table = Table(data, colWidths=[0.8*inch, 2*inch, 0.8*inch, 3*inch, 1*inch])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.navy),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 12),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
        ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
        ('TEXTCOLOR', (0, 1), (-1, -1), colors.black),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 1), (-1, -1), 10),
        ('TOPPADDING', (0, 1), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 1), (-1, -1), 6),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))

    elements.append(table)

    # Add footer
    def add_footer(canvas, doc):
        canvas.saveState()
        canvas.setFont('Helvetica', 9)
        canvas.drawString(0.5*inch, 0.3*inch, f"Generated on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        canvas.drawRightString(doc.pagesize[0] - 0.5*inch, 0.3*inch, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    # Build PDF
    doc.build(elements, onFirstPage=add_footer, onLaterPages=add_footer)

    buffer.seek(0)
    return send_file(
        buffer,
        as_attachment=True,
        download_name=f'student_list_class_{selected_class}_{selected_division}.pdf',
        mimetype='application/pdf'
    )

@admin_bp.route('/paid_fee_admin')
def paid_fee_admin():
    # Sort classes numerically and by division
    classes = list(class_collection.find({}, {'_id': 0, 'class': 1, 'division': 1}))
    classes.sort(key=lambda x: (int(x['class']), x['division']))
    return render_template('admin/paid_fee_admin.html', classes=classes)

from bson import ObjectId

@admin_bp.route('/get_fees_for_class')
def get_fees_for_class():
    selected_class = request.args.get('class')
    selected_division = request.args.get('division')
    if not selected_class or not selected_division:
        return jsonify({'error': 'Class or division not selected'}), 400

    try:
        # Combine class and division
        class_division = f"{selected_class} {selected_division}"

        # Fetch fees that are applicable to the selected class or all students
        fees = list(fee_collection.find({
            '$or': [
                {'applicability': 'all_students'},
                {'applicability': 'class_specific', 'class_ids': class_division}
            ]
        }, {'_id': 1, 'category_name': 1, 'amount': 1, 'due_date': 1}))
        
        for fee in fees:
            fee['_id'] = str(fee['_id'])
            # No need to format due_date as it's already a string
        return jsonify(fees)
    except Exception as e:
        current_app.logger.error(f"Error fetching fees: {str(e)}")
        return jsonify({'error': 'An error occurred while fetching fees'}), 500

@app.route('/mark_fee_as_paid', methods=['POST'])
def mark_fee_as_paid():
    class_info = request.form.get('class')
    fee_id = request.form.get('fee_id')
    adm_no = request.form.get('adm_no')
    
    # Create a new payment record
    payment = {
        "username": f"{adm_no}@mca.ajce.in",  # Assuming this is the format
        "amount": 0,  # You need to get this from the fee details
        "fee_category": "",  # You need to get this from the fee details
        "date": datetime.utcnow(),
        "fee_id": fee_id,
        "status": "paid",
        "session_id": "manual_payment"  # Or generate a unique ID
    }
    
    # Insert the payment into the database
    result = db.fee_payment.insert_one(payment)
    
    if result.inserted_id:
        return jsonify({"success": True})
    else:
        return jsonify({"success": False}), 400

@app.route('/download_invoice')
def download_invoice():
    payment_id = request.args.get('payment_id')
    
    # Fetch the payment details from the database
    payment = db.fee_payment.find_one({"_id": ObjectId(payment_id)})
    
    if not payment:
        return "Invoice not found", 404
    
    # Create a PDF invoice
    buffer = io.BytesIO()
    p = canvas.Canvas(buffer, pagesize=letter)
    
    # Add invoice details to the PDF
    p.drawString(100, 750, f"Invoice for {payment['fee_category']}")
    p.drawString(100, 700, f"Amount: {payment['amount']}")
    p.drawString(100, 650, f"Date: {payment['date']}")
    p.drawString(100, 600, f"Status: {payment['status']}")
    
    p.showPage()
    p.save()
    
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name=f"invoice_{payment_id}.pdf", mimetype='application/pdf')

@admin_bp.route('/get_fee_status')
def get_fee_status():
    selected_class, selected_division = request.args.get('class').split('_')
    fee_id = request.args.get('fee_id')

    try:
        # Fetch the fee details
        fee = fee_collection.find_one({'_id': ObjectId(fee_id)})
        if not fee:
            return jsonify({'error': 'Fee not found'}), 404

        # Fetch students for the selected class and division
        students = list(collection.find({
            'class': int(selected_class),
            'division': selected_division
        }, {
            '_id': 1,
            'name': 1,
            'adm_no': 1,
            'email': 1  # Added email field
        }))

        # Fetch payment status for each student
        for student in students:
            payment = db.fee_payment.find_one({
                'username': student['email'],  # Use the email field
                'fee_id': fee_id,
                'status': 'paid'  # Only consider paid fees
            })
            if payment:
                payment['_id'] = str(payment['_id'])  # Convert ObjectId to string
            student['payment'] = payment
            student['_id'] = str(student['_id'])  # Convert ObjectId to string

        result = {
            'fee': {
                'id': str(fee['_id']),
                'category_name': fee['category_name'],
                'amount': fee['amount'],
                'due_date': fee['due_date']
            },
            'students': students
        }

        return jsonify(result)

    except Exception as e:
        current_app.logger.error(f"Error fetching fee status: {str(e)}")
        return jsonify({'error': f'An error occurred while fetching fee status: {str(e)}'}), 500

@admin_bp.route('/download_receipt/<payment_id>')
def download_receipt(payment_id):
    try:
        # Fetch payment details
        payment = db.fee_payment.find_one({'_id': ObjectId(payment_id)})
        if not payment:
            return jsonify({'error': 'Payment not found'}), 404

        # Fetch student details
        student_email = payment['username']
        student = collection.find_one({'email': student_email})
        if not student:
            return jsonify({'error': 'Student not found'}), 404

        # Fetch fee details
        fee = fee_collection.find_one({'_id': ObjectId(payment['fee_id'])})
        if not fee:
            return jsonify({'error': 'Fee not found'}), 404

        # Create a PDF
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter, rightMargin=72, leftMargin=72, topMargin=72, bottomMargin=72)
        elements = []

        # Add header with logo and institution name
        styles = getSampleStyleSheet()
        header_style = ParagraphStyle(
            'Header',
            parent=styles['Title'],
            fontSize=24,
            textColor=colors.navy,
            alignment=1  # Center alignment
        )
        elements.append(Paragraph("Scholarch", header_style))
        elements.append(Spacer(1, 12))

        # Add receipt title
        title_style = ParagraphStyle(
            'Title',
            parent=styles['Title'],
            fontSize=18,
            textColor=colors.black,
            alignment=1  # Center alignment
        )
        elements.append(Paragraph("Fee Payment Receipt", title_style))
        elements.append(Spacer(1, 24))

        # Add receipt details in a table
        data = [
            ['Date:', payment['date'].strftime('%Y-%m-%d')],
            ['Student Name:', student['name']],
            ['Admission No:', student['adm_no']],
            ['Fee Category:', fee['category_name']],
            ['Amount Paid:', f"{payment['amount']}/-"],  # Use rupee sign
            ['Payment Status:', payment['status']]
        ]
        table = Table(data, colWidths=[150, 300])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.lightgrey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.black),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, -1), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 12),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 12),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ]))
        elements.append(table)
        elements.append(Spacer(1, 24))

        # Add footer
        footer_style = ParagraphStyle(
            'Footer',
            parent=styles['Normal'],
            fontSize=10,
            textColor=colors.grey,
            alignment=1  # Center alignment
        )
        footer_text = "Thank you for your payment. For any queries, contact us at support@scholarch.com"
        elements.append(Paragraph(footer_text, footer_style))

        # Build PDF
        doc.build(elements)

        buffer.seek(0)
        return send_file(
            buffer,
            as_attachment=True,
            download_name=f'receipt_{payment_id}.pdf',
            mimetype='application/pdf'
        )

    except Exception as e:
        current_app.logger.error(f"Error generating receipt: {str(e)}")
        return jsonify({'error': 'An error occurred while generating the receipt'}), 500
    
@admin_bp.route('/get_home_data/<role>')
def get_home_data(role):
    try:
        # Find the data for the specified role
        data = db.home_data.find_one({'role': role}, {'_id': 0})
        
        if data:
            return jsonify({
                'success': True,
                'data': data
            })
        else:
            return jsonify({
                'success': False,
                'message': f'No data found for {role}'
            })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': str(e)
        })




@admin_bp.route('/admin_manage_parents')
def admin_manage_parents():
    # Fetch all class data from the class_collection
    classes = list(class_collection.find())

    # Group classes and divisions
    grouped_classes = {}
    for item in classes:
        class_name = item.get('class')
        division = item.get('division')
        if class_name not in grouped_classes:
            grouped_classes[class_name] = []
        grouped_classes[class_name].append(division)

    # Sort classes and divisions
    grouped_classes = dict(sorted(grouped_classes.items()))
    for class_name in grouped_classes:
        grouped_classes[class_name].sort()

    return render_template('admin/admin_manage_parents.html', grouped_classes=grouped_classes)

@admin_bp.route('/get_parents')
def get_parents():
    selected_class = int(request.args.get('class'))
    selected_division = request.args.get('division')

    # Get students
    students = list(collection.find({
        'class': selected_class,
        'division': selected_division,
        'status': 'Active'
    }))

    # Get parent data
    parent_data = {}
    for parent in db.parent_data.find({'student_id': {'$in': [s['_id'] for s in students]}}):
        parent_data[parent['student_id']] = parent

    # Get user information from users collection
    user_info = {}
    parent_emails = [p.get('email') for p in parent_data.values() if p.get('email')]
    
    # Find all users with matching emails
    existing_users = list(db.users.find({'username': {'$in': parent_emails}}))
    for user in existing_users:
        user_info[user['username']] = {
            'status': user.get('status', 'Inactive'),
            'exists': True
        }

    result = []
    for student in students:
        parent = parent_data.get(student['_id'])
        parent_email = parent.get('email') if parent else None
        
        # Check if user exists in users collection
        user_data = user_info.get(parent_email, {'status': 'Inactive', 'exists': False})
        
        student_data = {
            'student_id': str(student['_id']),
            'student_name': student['name'],
            'student_roll_no': student.get('roll_no', ''),
            'student_adm_no': student['adm_no'],
            'parent_name': parent.get('name') if parent else None,
            'parent_email': parent_email,
            'relation': parent.get('relation') if parent else None,
            'parent_status': user_data['status'],
        }
        result.append(student_data)
    
    return jsonify(result)

@admin_bp.route('/get_parent_details/<student_id>')
def get_parent_details(student_id):
    try:
        # Find the parent record
        parent = db.parent_data.find_one({'student_id': ObjectId(student_id)})
        
        if parent:
            # Convert ObjectId to string for JSON serialization
            parent['_id'] = str(parent['_id'])
            parent['student_id'] = str(parent['student_id'])
            
            return jsonify({
                'success': True,
                'data': parent
            })
        else:
            # If no parent record exists, return student details to populate the form
            student = collection.find_one({'_id': ObjectId(student_id)})
            if student:
                return jsonify({
                    'success': True,
                    'data': {
                        'student_id': str(student['_id']),
                        'student_name': student['name'],
                        'student_email': student['email'],
                        'student_class': student['class'],
                        'student_division': student['division'],
                        'status': 'Inactive',
                        'name': '',
                        'email': '',
                        'relation': ''
                    }
                })
            
        return jsonify({
            'success': False,
            'message': 'Parent/Student not found'
        }), 404

    except Exception as e:
        current_app.logger.error(f"Error fetching parent details: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'An error occurred: {str(e)}'
        }), 500


@admin_bp.route('/parent_credentials')
def parent_credentials():
    # Fetch all class data from the class_collection
    classes = list(class_collection.find())

    # Group classes and divisions
    grouped_classes = {}
    for item in classes:
        class_name = int(item.get('class'))
        division = item.get('division')
        if class_name not in grouped_classes:
            grouped_classes[class_name] = []
        grouped_classes[class_name].append(division)

    # Sort classes and divisions
    grouped_classes = dict(sorted(grouped_classes.items()))
    for class_name in grouped_classes:
        grouped_classes[class_name].sort()

    return render_template('admin/parent_credentials.html', grouped_classes=grouped_classes)

@admin_bp.route('/send_parent_credentials', methods=['POST'])
def send_parent_credentials():
    try:
        class_name = request.form.get('class')
        division = request.form.get('division')
        parents_data = json.loads(request.form.get('parents'))

        # Get the base URL from the request
        base_url = request.url_root
        login_url = f"{base_url}home_login"

        # Group students by parent email
        grouped_parents = {}
        for parent in parents_data:
            parent_email = parent['parentEmail']
            if parent_email not in grouped_parents:
                grouped_parents[parent_email] = {
                    'parentName': parent['parentName'],
                    'parentEmail': parent_email,
                    'relation': parent['relation'],
                    'children': []
                }
            grouped_parents[parent_email]['children'].append({
                'studentId': parent['studentId'],
                'studentName': parent['studentName'],
                'admNo': parent['admNo'],
                'class': class_name,
                'division': division,
                'studentEmail': parent.get('studentEmail', '')
            })

        emails_sent = 0
        successful_parents = []

        for parent_email, parent_info in grouped_parents.items():
            # Create parent data documents for each child
            for child in parent_info['children']:
                parent_doc = {
                    'student_id': ObjectId(child['studentId']),
                    'email': parent_email,
                    'name': parent_info['parentName'],
                    'relation': parent_info['relation'],
                    'student_class': int(child['class']),
                    'student_division': child['division'],
                    'student_email': child['studentEmail'],
                    'student_name': child['studentName'],
                    'status': 'Inactive'
                }

                # Insert or update parent data
                db.parent_data.update_one(
                    {'email': parent_email, 'student_id': ObjectId(child['studentId'])},
                    {'$set': parent_doc},
                    upsert=True
                )

            try:
                # Generate children information HTML
                children_info = ""
                for i, child in enumerate(parent_info['children'], 1):
                    children_info += f"""
                        <div class="student-info">
                            <strong>Child {i} Information:</strong><br>
                            Student Name: {child['studentName']}<br>
                            Admission No: {child['admNo']}<br>
                            Class: {child['class']} {child['division']}
                        </div>
                    """

                # Updated email template with multiple children
                email_body = f"""
                <html>
                <head>
                    <style>
                        body {{
                            font-family: Arial, sans-serif;
                            line-height: 1.6;
                            color: #333333;
                        }}
                        .container {{
                            max-width: 600px;
                            margin: 0 auto;
                            padding: 20px;
                        }}
                        .header {{
                            background-color: #f8f9fa;
                            padding: 20px;
                            text-align: center;
                            border-bottom: 3px solid #007bff;
                        }}
                        .content {{
                            padding: 20px;
                        }}
                        .credentials {{
                            background-color: #f8f9fa;
                            padding: 15px;
                            margin: 20px 0;
                            border-left: 4px solid #007bff;
                        }}
                        .student-info {{
                            background-color: #f8f9fa;
                            padding: 15px;
                            margin: 20px 0;
                            border-left: 4px solid #28a745;
                        }}
                        .footer {{
                            text-align: center;
                            padding-top: 20px;
                            border-top: 1px solid #dee2e6;
                            color: #6c757d;
                        }}
                        .login-button {{
                            display: inline-block;
                            padding: 12px 24px;
                            background-color: #007bff;
                            color: white;
                            text-decoration: none;
                            border-radius: 5px;
                            margin: 20px 0;
                            font-weight: bold;
                        }}
                        .login-button:hover {{
                            background-color: #0056b3;
                        }}
                        .button-container {{
                            text-align: center;
                            margin: 25px 0;
                        }}
                    </style>
                </head>
                <body>
                    <div class="container">
                        <div class="header">
                            <h2>Parent Portal Access Credentials</h2>
                        </div>
                        
                        <div class="content">
                            <p>Dear {parent_info['parentName']},</p>
                            
                            <p>Your login credentials for the parent portal have been created. Please find your access details below:</p>
                            
                            <div class="credentials">
                                <strong>Login Details:</strong><br>
                                Username: {parent_email}<br>
                                Password: sjhss
                            </div>
                            
                            <h3>Your Children's Information:</h3>
                            {children_info}
                            
                            <div class="button-container">
                                <a href="{login_url}" class="login-button">Login to Parent Portal</a>
                            </div>
                            
                            <p>For security reasons, we recommend changing your password after your first login.</p>
                            
                            <p>Please note:</p>
                            <ul>
                                <li>Keep your login credentials confidential</li>
                                <li>Access the parent portal regularly to stay updated with your children's progress</li>
                                <li>Contact the school administration if you face any issues with login</li>
                            </ul>
                        </div>
                        
                        <div class="footer">
                            <p>Best regards,<br>School Administration</p>
                            <small>This is an automated message. Please do not reply to this email.</small>
                        </div>
                    </div>
                </body>
                </html>
                """

                msg = MIMEMultipart('alternative')
                msg['From'] = current_app.config['MAIL_USERNAME']
                msg['To'] = parent_email
                msg['Subject'] = 'Parent Portal Login Credentials'
                msg.attach(MIMEText(email_body, 'html'))

                with smtplib.SMTP(current_app.config['MAIL_SERVER'], current_app.config['MAIL_PORT']) as server:
                    server.starttls()
                    server.login(current_app.config['MAIL_USERNAME'], current_app.config['MAIL_PASSWORD'])
                    server.send_message(msg)

                # If email sent successfully, add to successful list
                successful_parents.append({
                    'email': parent_email,
                    'user_data': {
                        'username': parent_email,
                        'password': 'sjhss',
                        'role': 'parent',
                        'created_time': datetime.utcnow(),
                        'status': 'Active'
                    }
                })
                emails_sent += 1

            except Exception as e:
                current_app.logger.error(f"Failed to send email to {parent_email}: {str(e)}")
                continue

        # After all emails are sent, update database for successful ones
        for parent in successful_parents:
            # Update or insert user account
            db.users.update_one(
                {'username': parent['email']},
                {'$set': parent['user_data']},
                upsert=True
            )

            # Update parent status in parent_data
            db.parent_data.update_many(
                {'email': parent['email']},
                {'$set': {'status': 'Active'}}
            )

        if emails_sent > 0:
            return jsonify({
                'success': True,
                'message': f'Successfully sent {emails_sent} emails and created/updated parent accounts.'
            })
        else:
            return jsonify({
                'success': False,
                'message': 'No eligible parents found to send credentials.'
            })

    except Exception as e:
        current_app.logger.error(f"Error sending parent credentials: {str(e)}")
        return jsonify({
            'success': False,
            'message': str(e)
        })

@admin_bp.route('/toggle_parent_status', methods=['POST'])
def toggle_parent_status():
    try:
        email = request.form.get('email')
        new_status = request.form.get('new_status')
        
        if not email or not new_status:
            return jsonify({
                'success': False,
                'message': 'Email and new status are required'
            })

        # Update user status in users collection
        result = db.users.update_one(
            {'username': email},
            {'$set': {
                'status': new_status,
                'updated_time': datetime.utcnow()
            }}
        )
        
        if result.modified_count > 0:
            # Also update parent_data collection if needed
            db.parent_data.update_many(
                {'email': email},
                {'$set': {'status': new_status}}
            )
            
            return jsonify({
                'success': True,
                'message': f'Account successfully {new_status.lower()}d'
            })
        else:
            return jsonify({
                'success': False,
                'message': 'No account found with this email'
            })
            
    except Exception as e:
        current_app.logger.error(f"Error toggling parent status: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'An error occurred: {str(e)}'
        })

@admin_bp.route('/update_parent_info', methods=['POST'])
def update_parent_info():
    try:
        # Get data from request
        student_id = request.form.get('student_id')
        parent_name = request.form.get('parent_name')
        parent_email = request.form.get('parent_email')
        relation = request.form.get('relation')

        # Validate required fields
        if not all([student_id, parent_name, parent_email, relation]):
            return jsonify({
                'success': False,
                'message': 'All fields are required'
            })

        # Get student details from student collection
        student = collection.find_one({'_id': ObjectId(student_id)})
        if not student:
            return jsonify({
                'success': False,
                'message': 'Student not found'
            })

        # Check if user exists in users collection
        existing_user = db.users.find_one({'username': parent_email})
        has_account = existing_user is not None

        # Determine status
        if has_account:
            status = existing_user.get('status', 'Inactive')
        else:
            status = 'No Account'

        current_time = datetime.utcnow()

        # Prepare parent data document
        parent_doc = {
            'student_id': ObjectId(student_id),
            'email': parent_email,
            'name': parent_name,
            'relation': relation,
            'status': status,
            'updated_at': current_time,
            'student_name': student.get('name', ''),
            'student_class': student.get('class', ''),
            'student_division': student.get('division', ''),
            'student_adm_no': student.get('adm_no', ''),
            'student_email': student.get('email', '')
        }

        # Check if parent record already exists
        existing_parent = db.parent_data.find_one({'student_id': ObjectId(student_id)})
        if not existing_parent:
            parent_doc['created_at'] = current_time

        # Update or insert parent data
        parent_result = db.parent_data.update_one(
            {'student_id': ObjectId(student_id)},
            {'$set': parent_doc},
            upsert=True
        )

        # Only update users collection if account exists or needs to be created
        if has_account or request.form.get('create_account'):
            user_doc = {
                'username': parent_email,
                'password': 'sjhss',  # Default password
                'role': 'parent',
                'status': 'Inactive',  # Set to Inactive when updating
                'updated_time': current_time
            }

            # If it's a new user, add created_time
            if not has_account:
                user_doc['created_time'] = current_time

            user_result = db.users.update_one(
                {'username': parent_email},
                {'$set': user_doc},
                upsert=True
            )

        response_data = {
            'success': True,
            'message': 'Parent information updated successfully',
            'data': {
                'student_id': str(parent_doc['student_id']),
                'email': parent_doc['email'],
                'name': parent_doc['name'],
                'relation': parent_doc['relation'],
                'student_name': parent_doc['student_name'],
                'student_class': parent_doc['student_class'],
                'student_division': parent_doc['student_division'],
                'student_adm_no': parent_doc['student_adm_no'],
                'student_email': parent_doc['student_email'],
                'status': status,
                'has_account': has_account or request.form.get('create_account', False)
            }
        }

        return jsonify(response_data)

    except Exception as e:
        current_app.logger.error(f"Error updating parent info: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'An error occurred: {str(e)}'
        })

@admin_bp.route('/manage_certificates')
def manage_certificates():
    return render_template('admin/manage_certificates.html')

@admin_bp.route('/get_certificate_events', methods=['GET'])
def get_certificate_events():
    try:
        # Get certificate events from the database
        certificate_events = list(db.certificate_events.find({}))
        
        # Convert ObjectId to string for JSON serialization
        for event in certificate_events:
            event['id'] = str(event['_id'])
            del event['_id']
            
        return jsonify(certificate_events)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@admin_bp.route('/create_certificate_event', methods=['POST'])
def create_certificate_event():
    try:
        # Extract data from request
        data = request.form
        event_name = data.get('name')
        start_date = data.get('startDate')
        end_date = data.get('endDate')
        days = int(data.get('days'))
        participants = int(data.get('participants'))
        categories = request.form.getlist('categories[]')
        
        # Validate data
        if not event_name or not start_date or not end_date or not days or not participants or not categories:
            return jsonify({'success': False, 'message': 'Missing required fields'}), 400
        
        # Create certificate event document
        certificate_event = {
            'name': event_name,
            'startDate': start_date,
            'endDate': end_date,
            'days': days,
            'participants': participants,
            'categories': categories,
            'status': 'Active',
            'created_at': datetime.now()
        }
        
        # Insert into database
        result = db.certificate_events.insert_one(certificate_event)
        event_id = str(result.inserted_id)
        
        # Automatically add default fields for this event
        default_fields = [
            {
                'event_id': event_id,
                'name': 'Name',
                'is_default': True,
                'created_at': datetime.now()
            },
            {
                'event_id': event_id,
                'name': 'Email',
                'is_default': True,
                'created_at': datetime.now()
            },
            {
                'event_id': event_id,
                'name': 'Phone',
                'is_default': True,
                'created_at': datetime.now()
            }
        ]
        
        # Insert default fields
        db.certificate_fields.insert_many(default_fields)
        print(f"Added default fields for new event {event_id}")
        
        return jsonify({
            'success': True, 
            'message': 'Certificate event created successfully',
            'id': event_id
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@admin_bp.route('/update_certificate_event', methods=['POST'])
def update_certificate_event():
    try:
        # Extract data from request
        data = request.form
        event_id = data.get('id')
        event_name = data.get('name')
        start_date = data.get('startDate')
        end_date = data.get('endDate')
        days = int(data.get('days'))
        participants = int(data.get('participants'))
        categories = request.form.getlist('categories[]')
        status = data.get('status')
        
        # Validate data
        if not event_id or not event_name or not start_date or not end_date or not days or not participants or not categories or not status:
            return jsonify({'success': False, 'message': 'Missing required fields'}), 400
        
        # Update in database
        result = db.certificate_events.update_one(
            {'_id': ObjectId(event_id)},
            {'$set': {
                'name': event_name,
                'startDate': start_date,
                'endDate': end_date,
                'days': days,
                'participants': participants,
                'categories': categories,
                'status': status,
                'updated_at': datetime.now()
            }}
        )
        
        if result.matched_count == 0:
            return jsonify({'success': False, 'message': 'Certificate event not found'}), 404
        
        return jsonify({'success': True, 'message': 'Certificate event updated successfully'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@admin_bp.route('/delete_certificate_event', methods=['POST'])
def delete_certificate_event():
    try:
        event_id = request.form.get('id')
        
        if not event_id:
            return jsonify({'success': False, 'message': 'Event ID is required'}), 400
        
        result = db.certificate_events.delete_one({'_id': ObjectId(event_id)})
        
        if result.deleted_count == 0:
            return jsonify({'success': False, 'message': 'Certificate event not found'}), 404
        
        return jsonify({'success': True, 'message': 'Certificate event deleted successfully'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@admin_bp.route('/manage_certificate_template/<event_id>')
def manage_certificate_template(event_id):
    try:
        # Get certificate event details
        certificate_event = db.certificate_events.find_one({'_id': ObjectId(event_id)})
        
        if not certificate_event:
            flash('Certificate event not found', 'error')
            return redirect(url_for('admin.manage_certificates'))
        
        # Convert ObjectId to string for JSON serialization
        certificate_event['id'] = str(certificate_event['_id'])
        del certificate_event['_id']
        
        # Get registration fields for this event if they exist
        registration_fields = list(db.certificate_fields.find({'event_id': event_id}))
        
        # If no fields exist for this event (should not happen with the new implementation),
        # create the default fields now
        if not registration_fields:
            print(f"No fields found for event {event_id}, creating default fields")
            default_fields = [
                {
                    'event_id': event_id,
                    'name': 'Name',
                    'is_default': True,
                    'created_at': datetime.now()
                },
                {
                    'event_id': event_id,
                    'name': 'Email',
                    'is_default': True,
                    'created_at': datetime.now()
                },
                {
                    'event_id': event_id,
                    'name': 'Phone',
                    'is_default': True,
                    'created_at': datetime.now()
                }
            ]
            
            # Insert default fields
            result = db.certificate_fields.insert_many(default_fields)
            
            # Get the inserted fields with IDs
            registration_fields = list(db.certificate_fields.find({'event_id': event_id}))
        
        # Process fields for template rendering
        for field in registration_fields:
            field['id'] = str(field['_id'])
            del field['_id']
        
        # Get certificate template status for each category
        template_status = {}
        for category in certificate_event['categories']:
            template = db.certificate_templates.find_one({
                'event_id': event_id,
                'category': category
            })
            template_status[category] = template is not None
        
        return render_template('admin/certificate_template.html', 
                               event=certificate_event, 
                               registration_fields=registration_fields,
                               template_status=template_status)
    except Exception as e:
        flash(f'An error occurred: {str(e)}', 'error')
        return redirect(url_for('admin.manage_certificates'))

@admin_bp.route('/add_certificate_fields', methods=['POST'])
def add_certificate_fields():
    try:
        print("Received form data:", request.form)
        event_id = request.form.get('event_id')
        field_names = request.form.getlist('field_names[]')
        
        print(f"Event ID: {event_id}, Field names: {field_names}")
        
        if not event_id:
            return jsonify({'success': False, 'message': 'Event ID is required'}), 400
        
        # Ensure default fields are always included
        default_fields = ['Name', 'Email', 'Phone']
        
        # Add default fields if not present
        for default_field in default_fields:
            if default_field not in field_names:
                field_names.append(default_field)
                print(f"Added missing default field: {default_field}")
        
        # Validate field names - ensure no empty fields
        valid_field_names = [name.strip() for name in field_names if name.strip()]
        
        if not valid_field_names:
            return jsonify({'success': False, 'message': 'At least one field name is required'}), 400
            
        # Delete existing fields for this event
        result = db.certificate_fields.delete_many({'event_id': event_id})
        print(f"Deleted {result.deleted_count} existing fields")
        
        # Insert new fields
        fields_to_insert = []
        for field_name in valid_field_names:
            # Mark default fields
            is_default = field_name in default_fields
            
            fields_to_insert.append({
                'event_id': event_id,
                'name': field_name,
                'is_default': is_default,
                'created_at': datetime.now()
            })
        
        print(f"Fields to insert: {fields_to_insert}")
        
        inserted_fields = []
        if fields_to_insert:
            result = db.certificate_fields.insert_many(fields_to_insert)
            print(f"Inserted {len(result.inserted_ids)} fields")
            
            # Get the inserted documents with IDs for response
            for i, field in enumerate(fields_to_insert):
                inserted_field = {
                    'id': str(result.inserted_ids[i]),
                    'event_id': field['event_id'],
                    'name': field['name'],
                    'is_default': field['is_default']
                }
                inserted_fields.append(inserted_field)
        else:
            print("No fields to insert")
        
        return jsonify({
            'success': True, 
            'message': 'Certificate fields updated successfully',
            'fields': inserted_fields
        })
    except Exception as e:
        print(f"Error adding certificate fields: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': f'An error occurred: {str(e)}'}), 500

@admin_bp.route('/get_certificate_fields/<event_id>', methods=['GET'])
def get_certificate_fields(event_id):
    try:
        # Get registration fields for this event
        fields = list(db.certificate_fields.find({'event_id': event_id}))
        
        # If there are no fields found, ensure default fields exist
        if not fields:
            default_fields = [
                {'name': 'Name', 'is_default': True},
                {'name': 'Email', 'is_default': True},
                {'name': 'Phone', 'is_default': True}
            ]
            
            # Add temporary IDs for the response
            for field in default_fields:
                field['id'] = 'default_' + field['name'].lower()
                field['event_id'] = event_id
                
            return jsonify(default_fields)
        
        for field in fields:
            field['id'] = str(field['_id'])
            del field['_id']
            
            # Ensure is_default property exists
            if 'is_default' not in field:
                field['is_default'] = field['name'] in ['Name', 'Email', 'Phone']
        
        return jsonify(fields)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@admin_bp.route('/edit_certificate_template/<event_id>/<category>')
def edit_certificate_template(event_id, category):
    try:
        # Get certificate event details
        certificate_event = db.certificate_events.find_one({'_id': ObjectId(event_id)})
        
        if not certificate_event:
            flash('Certificate event not found', 'error')
            return redirect(url_for('admin.manage_certificates'))
        
        # Convert ObjectId to string for JSON serialization
        certificate_event['id'] = str(certificate_event['_id'])
        del certificate_event['_id']
        
        # Get registration fields for this event
        registration_fields = list(db.certificate_fields.find({'event_id': event_id}))
        for field in registration_fields:
            field['id'] = str(field['_id'])
            del field['_id']
        
        # Get existing template if it exists
        template = db.certificate_templates.find_one({
            'event_id': event_id,
            'category': category
        })
        
        if template:
            template['id'] = str(template['_id'])
            del template['_id']
            # Convert field_settings from JSON string if needed
            if 'field_settings' in template and isinstance(template['field_settings'], str):
                template['field_settings'] = json.loads(template['field_settings'])
        
        # Add current timestamp for cache busting
        timestamp = datetime.now().timestamp()
        
        return render_template('admin/certificate_edit_templates.html', 
                              event=certificate_event, 
                              category=category, 
                              template=template, 
                              registration_fields=registration_fields,
                              timestamp=timestamp)
    except Exception as e:
        flash(f'An error occurred: {str(e)}', 'error')
        return redirect(url_for('admin.manage_certificate_template', event_id=event_id))

@admin_bp.route('/view_certificate_template/<event_id>/<category>')
def view_certificate_template(event_id, category):
    try:
        # Get certificate event details
        certificate_event = db.certificate_events.find_one({'_id': ObjectId(event_id)})
        
        if not certificate_event:
            flash('Certificate event not found', 'error')
            return redirect(url_for('admin.manage_certificates'))
        
        # Get template
        template = db.certificate_templates.find_one({
            'event_id': event_id,
            'category': category
        })
        
        if not template:
            flash('Certificate template not found', 'error')
            return redirect(url_for('admin.manage_certificate_template', event_id=event_id))
        
        template['id'] = str(template['_id'])
        del template['_id']
        
        # Get registration fields for this event
        registration_fields = list(db.certificate_fields.find({'event_id': event_id}))
        for field in registration_fields:
            field['id'] = str(field['_id'])
        
        # Check if there's an existing template
        template = db.certificate_templates.find_one({
            'event_id': event_id,
            'category': category
        })
        
        # Add current timestamp for cache busting
        timestamp = datetime.now().timestamp()
        
        return render_template('admin/certificate_view_template.html', 
                              event=certificate_event, 
                              category=category, 
                              template=template, 
                              registration_fields=registration_fields,
                              timestamp=timestamp)
    except Exception as e:
        flash(f'An error occurred: {str(e)}', 'error')
        return redirect(url_for('admin.manage_certificate_template', event_id=event_id))

@admin_bp.route('/save_certificate_template', methods=['POST'])
def save_certificate_template():
    try:
        event_id = request.form.get('event_id')
        category = request.form.get('category')
        field_settings = request.form.get('field_settings')
        
        print(f"[DEBUG] Saving certificate template - Event ID: {event_id}, Category: {category}")
        
        if not event_id or not category or not field_settings:
            print(f"[ERROR] Missing required fields - Event ID: {event_id}, Category: {category}, Field settings: {'Present' if field_settings else 'Missing'}")
            flash('Missing required fields', 'error')
            return redirect(url_for('admin.edit_certificate_template', event_id=event_id, category=category))
        
        # Parse and validate field settings
        try:
            settings = json.loads(field_settings)
            # Validate and normalize coordinates for each field
            for field_id, field_data in settings.items():
                if 'x' in field_data and 'y' in field_data:
                    # Convert coordinates to numbers if they're strings
                    field_data['x'] = float(field_data['x'])
                    field_data['y'] = float(field_data['y'])
                    
                    # Ensure font size is a number
                    if 'fontSize' in field_data:
                        field_data['fontSize'] = float(field_data['fontSize'])
                    
                    # Set default text alignment if not specified
                    if 'textAlign' not in field_data:
                        field_data['textAlign'] = 'center'
                    
                    # Set default text formatting based on field name
                    field_name = field_data.get('name', '').lower()
                    if field_name == 'name':
                        field_data['textTransform'] = 'uppercase'
                    
                    print(f"[DEBUG] Field {field_id} settings:")
                    print(f"  - coordinates: x={field_data['x']}, y={field_data['y']}")
                    print(f"  - font size: {field_data.get('fontSize')}")
                    print(f"  - text align: {field_data.get('textAlign')}")
                    print(f"  - text transform: {field_data.get('textTransform', 'none')}")
                
                # Update field_settings with normalized values
                field_settings = json.dumps(settings)
            
        except json.JSONDecodeError as e:
            print(f"[ERROR] Invalid JSON for field_settings: {str(e)}")
            flash(f'Invalid field settings format: {str(e)}', 'error')
            return redirect(url_for('admin.edit_certificate_template', event_id=event_id, category=category))
        
        relative_path = None
        
        # Check if template file was uploaded
        if 'template_file' in request.files:
            template_file = request.files['template_file']
            print(f"[DEBUG] Template file: {template_file.filename}, Content type: {template_file.content_type}")
            
            if template_file.filename != '':
                # Validate the certificate image
                is_valid, validation_message = validate_certificate_image(template_file)
                if not is_valid:
                    print(f"[ERROR] Invalid certificate image: {validation_message}")
                    flash(validation_message, 'error')
                    return redirect(url_for('admin.edit_certificate_template', event_id=event_id, category=category))
                
                # Create a secure filename
                filename = secure_filename(template_file.filename)
                
                try:
                    # Create the directory if it doesn't exist
                    upload_folder = current_app.config['UPLOAD_FOLDER']
                    print(f"[DEBUG] Upload folder from config: {upload_folder}")
                    
                    # Normalize path for the OS (handle Windows paths)
                    upload_folder = os.path.normpath(upload_folder)
                    
                    # Make absolute path explicit
                    if not os.path.isabs(upload_folder):
                        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                        upload_folder = os.path.join(base_dir, upload_folder)
                        print(f"[DEBUG] Converted to absolute path: {upload_folder}")
                    
                    template_dir = os.path.normpath(os.path.join(upload_folder, 'certificate_templates'))
                    print(f"[DEBUG] Normalized template directory: {template_dir}")
                    
                    # Make sure the parent directory exists first - create all intermediate directories
                    try:
                        os.makedirs(template_dir, exist_ok=True)
                        print(f"[DEBUG] Directory structure created/verified: {template_dir}")
                    except Exception as dir_error:
                        print(f"[ERROR] Failed to create directory: {str(dir_error)}")
                        flash(f"Failed to create directory: {str(dir_error)}", 'error')
                        return redirect(url_for('admin.edit_certificate_template', event_id=event_id, category=category))
                    
                    # Double check if directory exists after creation attempt
                    if not os.path.exists(template_dir):
                        print(f"[ERROR] Directory doesn't exist even after creation attempt: {template_dir}")
                        flash(f"Directory creation failed: {template_dir}", 'error')
                        return redirect(url_for('admin.edit_certificate_template', event_id=event_id, category=category))
                    
                    # Save the file with a unique filename based on event_id and category
                    file_name_with_prefix = f"{event_id}_{category}_{filename}"
                    file_path = os.path.join(template_dir, file_name_with_prefix)
                    print(f"[DEBUG] Attempting to save file to: {file_path}")
                    
                    # IMPORTANT: Use the exact same approach that works in the test endpoint
                    template_file.save(file_path)
                    
                    # Double-check if file was saved successfully
                    if os.path.exists(file_path):
                        file_size = os.path.getsize(file_path)
                        print(f"[DEBUG] File saved to: {file_path}")
                    else:
                        print(f"[ERROR] File not found after save: {file_path}")
                        flash('File was not saved correctly', 'error')
                        return redirect(url_for('admin.edit_certificate_template', event_id=event_id, category=category))
                    
                    # Get relative path for storage using forward slashes for URL
                    # IMPORTANT: Use the correct relative path from the static folder
                    relative_path = os.path.join('uploads', 'certificate_templates', file_name_with_prefix).replace('\\', '/')
                    print(f"[DEBUG] Relative path for DB storage: {relative_path}")
                except Exception as e:
                    print(f"[ERROR] Error saving file: {str(e)}")
                    import traceback
                    traceback.print_exc()
                    flash(f'Error saving file: {str(e)}', 'error')
                    return redirect(url_for('admin.edit_certificate_template', event_id=event_id, category=category))
            else:
                # No new file uploaded, check if there's an existing template
                existing_template = db.certificate_templates.find_one({
                    'event_id': event_id,
                    'category': category
                })
                
                if existing_template and 'template_path' in existing_template:
                    relative_path = existing_template['template_path']
                    print(f"[DEBUG] Using existing template path: {relative_path}")
                else:
                    error_msg = 'Template file is required'
                    print(f"[ERROR] {error_msg}")
                    flash(error_msg, 'error')
                    return redirect(url_for('admin.edit_certificate_template', event_id=event_id, category=category))
        else:
            # Check if we're updating an existing template
            existing_template = db.certificate_templates.find_one({
                'event_id': event_id,
                'category': category
            })
            
            if existing_template and 'template_path' in existing_template:
                relative_path = existing_template['template_path']
                print(f"[DEBUG] No file uploaded, using existing template path: {relative_path}")
                
                # Verify the template file still exists on disk
                upload_folder = current_app.config['UPLOAD_FOLDER']
                upload_folder = os.path.normpath(upload_folder)
                full_path = os.path.normpath(os.path.join(upload_folder, relative_path))
                print(f"[DEBUG] Checking if existing file exists: {full_path}")
                
                if not os.path.exists(full_path):
                    print(f"[WARNING] Template file does not exist on disk: {full_path}")
                    # We'll continue anyway since we have the path in the database
            else:
                error_msg = 'Template file is required'
                print(f"[ERROR] {error_msg}")
                flash(error_msg, 'error')
                return redirect(url_for('admin.edit_certificate_template', event_id=event_id, category=category))
        
        # Update or insert the template
        result = db.certificate_templates.update_one(
            {
                'event_id': event_id,
                'category': category
            },
            {
                '$set': {
                    'event_id': event_id,
                    'category': category,
                    'template_path': relative_path,
                    'field_settings': field_settings,
                    'updated_at': datetime.now(),
                    'page_size': {
                        'width': landscape(letter)[0],
                        'height': landscape(letter)[1]
                    }
                }
            },
            upsert=True
        )
        
        print(f"[DEBUG] Database update result: {result.modified_count} documents modified, {result.upserted_id} upserted")
        
        flash('Certificate template saved successfully', 'success')
        return redirect(url_for('admin.edit_certificate_template', event_id=event_id, category=category))
        
    except Exception as e:
        print(f"[ERROR] Error saving certificate template: {str(e)}")
        import traceback
        traceback.print_exc()
        flash(f'An error occurred: {str(e)}', 'error')
        return redirect(url_for('admin.edit_certificate_template', event_id=event_id, category=category))

@admin_bp.route('/generate_test_certificate/<event_id>/<category>', methods=['GET'])

def generate_test_certificate(event_id, category):
    """Generate a test certificate to preview how it will look with sample data."""
    try:
        # Get certificate event details
        event = mongo.db.certificate_events.find_one({'_id': ObjectId(event_id)})
        if not event:
            flash('Certificate event not found', 'error')
            return redirect(url_for('admin.manage_certificates'))
        
        # Convert ObjectId to string for the template
        event['id'] = str(event['_id'])
        
        # Get certificate template
        template = mongo.db.certificate_templates.find_one({
            'event_id': event_id,
            'category': category
        })
        
        if not template:
            flash('Certificate template not found for this category', 'error')
            return redirect(url_for('admin.manage_certificate_template', event_id=event_id))
        
        # Get registration fields
        registration_fields = list(mongo.db.certificate_fields.find({'event_id': event_id}))
        for field in registration_fields:
            field['id'] = str(field['_id'])
        
        # Generate sample data for each field
        sample_data = {}
        for field in registration_fields:
            # Use realistic sample data based on field name
            field_name = field['name'].lower()
            if 'name' in field_name:
                sample_data[field['id']] = 'John Doe'
            elif 'email' in field_name:
                sample_data[field['id']] = 'johndoe@example.com'
            elif 'phone' in field_name:
                sample_data[field['id']] = '+1234567890'
            elif 'role' in field_name or 'position' in field_name:
                sample_data[field['id']] = 'Software Developer'
            elif 'company' in field_name or 'organization' in field_name:
                sample_data[field['id']] = 'Acme Corporation'
            elif 'department' in field_name:
                sample_data[field['id']] = 'Engineering'
            elif 'date' in field_name:
                sample_data[field['id']] = datetime.now().strftime('%B %d, %Y')
            else:
                sample_data[field['id']] = f'Sample {field["name"]}'
        
        # Add certificate number
        sample_data['certificate_number'] = 'CERT-12345-XYZ'
        
        # Add verification link
        sample_data['verification_url'] = request.host_url + 'verify/CERT-12345-XYZ'
        
        # Add event dates in a nice format
        start_date = datetime.strptime(event['startDate'], '%Y-%m-%d')
        end_date = datetime.strptime(event['endDate'], '%Y-%m-%d')
        sample_data['event_dates'] = f"{start_date.strftime('%B %d')} - {end_date.strftime('%B %d, %Y')}"
        
        return render_template('admin/certificate_preview.html', 
                              event=event, 
                              category=category, 
                              template=template, 
                              registration_fields=registration_fields,
                              sample_data=sample_data)
    
    except Exception as e:
        flash(f'Error generating test certificate: {str(e)}', 'error')
        return redirect(url_for('admin.manage_certificate_template', event_id=event_id))

@admin_bp.route('/test_certificate_upload', methods=['GET', 'POST'])
def test_certificate_upload():
    """Test route to verify database connectivity and file upload functionality."""
    try:
        # Test MongoDB connection
        db_info = {}
        try:
            db_info['certificate_events_count'] = db.certificate_events.count_documents({})
            db_info['certificate_templates_count'] = db.certificate_templates.count_documents({})
            db_info['certificate_fields_count'] = db.certificate_fields.count_documents({})
            db_info['connection_status'] = 'Connected'
        except Exception as e:
            db_info['connection_status'] = f'Error: {str(e)}'
        
        # Test upload directory
        upload_info = {}
        try:
            upload_folder = current_app.config['UPLOAD_FOLDER']
            # Normalize path for the OS (handle Windows paths)
            upload_folder = os.path.normpath(upload_folder)
            upload_info['upload_folder'] = upload_folder
            
            template_dir = os.path.normpath(os.path.join(upload_folder, 'certificate_templates'))
            upload_info['template_dir'] = template_dir
            
            # Ensure the directory exists
            os.makedirs(template_dir, exist_ok=True)
            print(f"[DEBUG] Test directory created/verified: {template_dir}")
            
            # Check if directory is writable
            test_file_path = os.path.join(template_dir, 'test_write.txt')
            with open(test_file_path, 'w') as f:
                f.write('Test write operation')
            
            # Clean up test file
            os.remove(test_file_path)
            
            upload_info['status'] = 'Writable'
            upload_info['exists'] = os.path.exists(template_dir)
        except Exception as e:
            upload_info['status'] = f'Error: {str(e)}'
        
        # Handle POST request for direct file upload testing
        upload_test_result = None
        if request.method == 'POST':
            upload_test_result = {}
            
            if 'test_file' not in request.files:
                upload_test_result['status'] = 'error'
                upload_test_result['message'] = 'No file part in the request'
            else:
                file = request.files['test_file']
                
                if file.filename == '':
                    upload_test_result['status'] = 'error'
                    upload_test_result['message'] = 'No file selected'
                else:
                    # Check file type
                    is_valid, validation_message = validate_certificate_image(file)
                    upload_test_result['validation'] = {
                        'is_valid': is_valid,
                        'message': validation_message
                    }
                    
                    if is_valid:
                        # Create a secure filename
                        filename = secure_filename(file.filename)
                        test_path = os.path.join(template_dir, f"test_{filename}")
                        
                        try:
                            # Save the file
                            file.save(test_path)
                            
                            # Check if file was saved successfully
                            if os.path.exists(test_path):
                                file_size = os.path.getsize(test_path)
                                upload_test_result['status'] = 'success'
                                upload_test_result['message'] = f'File saved successfully at {test_path}'
                                upload_test_result['file_size'] = file_size
                                upload_test_result['path'] = test_path
                                
                                # For cleanup, you might want to remove the test file
                                # os.remove(test_path)
                            else:
                                upload_test_result['status'] = 'error'
                                upload_test_result['message'] = 'File was not saved'
                        except Exception as e:
                            upload_test_result['status'] = 'error'
                            upload_test_result['message'] = f'Error saving file: {str(e)}'
        
        # Return JSON for API requests
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.args.get('format') == 'json':
            result = {
                'success': True,
                'db_info': db_info,
                'upload_info': upload_info,
                'allowed_extensions': current_app.config.get('ALLOWED_IMAGE_EXTENSIONS', ['jpg', 'jpeg', 'png'])
            }
            
            if upload_test_result:
                result['upload_test'] = upload_test_result
                
            return jsonify(result)
        
        # Render HTML page for browser requests
        return render_template('admin/test_certificate_upload.html', 
                               db_info=db_info, 
                               upload_info=upload_info, 
                               upload_test_result=upload_test_result,
                               allowed_extensions=current_app.config.get('ALLOWED_IMAGE_EXTENSIONS', ['jpg', 'jpeg', 'png']))
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        })

@admin_bp.route('/get_template_data/<event_id>/<category>')
def get_template_data(event_id, category):
    try:
        # Get template data
        template = db.certificate_templates.find_one({
            'event_id': event_id,
            'category': category
        })
        
        if not template:
            return jsonify({'success': False, 'message': 'Template not found'})
        
        # Convert ObjectId to string
        template['_id'] = str(template['_id'])
        
        return jsonify({
            'success': True,
            'template': template
        })
    except Exception as e:
        current_app.logger.error(f"Error fetching template data: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

@admin_bp.route('/manage_certificate_participants/<event_id>')
def manage_certificate_participants(event_id):
    try:
        # Get certificate event details
        event = db.certificate_events.find_one({'_id': ObjectId(event_id)})
        if not event:
            flash('Certificate event not found', 'error')
            return redirect(url_for('admin.manage_certificates'))
        
        return render_template('admin/manage_certificate_participants.html', event=event)
    except Exception as e:
        flash(f'An error occurred: {str(e)}', 'error')
        return redirect(url_for('admin.manage_certificates'))

@admin_bp.route('/get_certificate_event/<event_id>')
def get_certificate_event(event_id):
    try:
        event = db.certificate_events.find_one({'_id': ObjectId(event_id)})
        if not event:
            return jsonify({'success': False, 'message': 'Event not found'}), 404
        
        event['id'] = str(event['_id'])
        del event['_id']
        
        return jsonify({'success': True, 'event': event})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@admin_bp.route('/get_certificate_participants/<event_id>')
def get_certificate_participants(event_id):
    try:
        participants = list(db.certificate_participants.find({'event_id': event_id}))
        for participant in participants:
            participant['id'] = str(participant['_id'])
            del participant['_id']
            # Ensure all required fields exist
            for field in ['Name', 'Email', 'Phone', 'category', 'status']:
                if field not in participant:
                    participant[field] = 'N/A'
        
        return jsonify({'success': True, 'participants': participants})
    except Exception as e:
        current_app.logger.error(f"Error fetching participants: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

@admin_bp.route('/download_participant_format/<event_id>/<category>')
def download_participant_format(event_id, category):
    try:
        # Get event details to get the fields
        event = db.certificate_events.find_one({'_id': ObjectId(event_id)})
        if not event:
            return jsonify({'success': False, 'message': 'Event not found'}), 404
        
        # Get registration fields for this event
        fields = list(db.certificate_fields.find({'event_id': event_id}))
        
        # Create CSV file
        output = io.StringIO()
        writer = csv.writer(output)
        
        # Write header row with field names
        header = [field['name'] for field in fields]
        writer.writerow(header)  # Write header row
        
        # Create the response
        output.seek(0)
        return send_file(
            io.BytesIO(output.getvalue().encode('utf-8')),
            mimetype='text/csv',
            as_attachment=True,
            download_name=f'participant_format_{category}.csv'
        )
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@admin_bp.route('/upload_certificate_participants/<event_id>', methods=['POST'])
def upload_certificate_participants(event_id):
    try:
        if 'file' not in request.files:
            return jsonify({'success': False, 'message': 'No file uploaded'})

        file = request.files['file']
        category = request.form.get('category')

        if not category:
            return jsonify({'success': False, 'message': 'Category is required'})

        if file.filename == '':
            return jsonify({'success': False, 'message': 'No file selected'})

        if not file.filename.endswith('.csv'):
            return jsonify({'success': False, 'message': 'Only CSV files are allowed'})

        # Read CSV file
        df = pd.read_csv(file)
        required_columns = ['Name', 'Email']
        
        # Validate required columns
        if not all(col in df.columns for col in required_columns):
            return jsonify({'success': False, 'message': 'CSV must contain Name and Email columns'})

        # Process each row
        success_count = 0
        duplicate_count = 0
        error_count = 0
        duplicates = []
        errors = []

        for index, row in df.iterrows():
            try:
                # Check for required fields
                if pd.isna(row['Name']) or pd.isna(row['Email']):
                    errors.append(f"Row {index + 2}: Name and Email are required")
                    error_count += 1
                    continue

                # Check if participant exists
                existing = db.certificate_participants.find_one({
                    'event_id': event_id,
                    'Email': row['Email']
                })

                if existing:
                    # Check if category already exists for this participant
                    category_exists = db.certificate_participants.find_one({
                        'event_id': event_id,
                        'Email': row['Email'],
                        'category': category
                    })

                    if category_exists:
                        duplicates.append(f"{row['Email']} - {category}")
                        duplicate_count += 1
                        continue
                    else:
                        # Add new category to existing participant
                        new_participant = {
                            'event_id': event_id,
                            'Name': row['Name'],
                            'Email': row['Email'],
                            'Phone': str(row.get('Phone', '')),
                            'category': category,
                            'status': 'Active',
                            'created_at': datetime.now()
                        }
                        
                        # Add any additional fields from CSV
                        for col in df.columns:
                            if col not in ['Name', 'Email', 'Phone'] and not pd.isna(row[col]):
                                new_participant[col] = str(row[col])
                        
                        db.certificate_participants.insert_one(new_participant)
                        success_count += 1
                else:
                    # Create new participant
                    new_participant = {
                        'event_id': event_id,
                        'Name': row['Name'],
                        'Email': row['Email'],
                        'Phone': str(row.get('Phone', '')),
                        'category': category,
                        'status': 'Active',
                        'created_at': datetime.now()
                    }
                    
                    # Add any additional fields from CSV
                    for col in df.columns:
                        if col not in ['Name', 'Email', 'Phone'] and not pd.isna(row[col]):
                            new_participant[col] = str(row[col])
                    
                    db.certificate_participants.insert_one(new_participant)
                    success_count += 1

            except Exception as e:
                errors.append(f"Row {index + 2}: {str(e)}")
                error_count += 1

        # Prepare response message
        message = f"Successfully processed {success_count} participants."
        if duplicate_count > 0:
            message += f"\nSkipped {duplicate_count} duplicates."
        if error_count > 0:
            message += f"\nEncountered {error_count} errors."

        return jsonify({
            'success': True,
            'message': message,
            'details': {
                'success_count': success_count,
                'duplicate_count': duplicate_count,
                'error_count': error_count,
                'duplicates': duplicates,
                'errors': errors
            }
        })

    except Exception as e:
        current_app.logger.error(f"Error in bulk upload: {str(e)}")
        return jsonify({'success': False, 'message': str(e)})

@admin_bp.route('/register_certificate_participant/<event_id>', methods=['POST'])
def register_certificate_participant(event_id):
    try:
        # Get form data
        category = request.form.get('category')
        name = request.form.get('Name')
        email = request.form.get('Email', '').strip().lower()  # Normalize email

        # Validate required fields
        if not all([category, name, email]):
            return jsonify({
                'success': False,
                'message': 'All fields (Category, Name, and Email) are required'
            }), 400

        # Check for duplicate BEFORE creating any data
        if check_participant_exists(event_id, category, email):
            return jsonify({
                'success': False,
                'message': f'A participant with email {email} is already registered for the {category} category'
            }), 409  # 409 Conflict status code

        # Create participant data
        participant_data = {
            'event_id': event_id,
            'category': category,
            'Name': name,
            'Email': email,
            'status': 'Active',
            'created_at': datetime.now()
        }

        # Add optional fields if provided
        for field, value in request.form.items():
            if field not in ['category', 'Name', 'Email'] and value:
                participant_data[field] = value

        # Try to insert with a unique index check
        try:
            # First, ensure there's a unique index on the combination
            db.certificate_participants.create_index(
                [("event_id", 1), ("category", 1), ("Email", 1)],
                unique=True,
                name="unique_participant_category"
            )

            # Attempt to insert
            result = db.certificate_participants.insert_one(participant_data)
            
            if result.inserted_id:
                return jsonify({
                    'success': True,
                    'message': 'Participant registered successfully',
                    'id': str(result.inserted_id)
                })
            else:
                return jsonify({
                    'success': False,
                    'message': 'Failed to register participant'
                }), 500

        except Exception as insert_error:
            if "duplicate key error" in str(insert_error).lower():
                return jsonify({
                    'success': False,
                    'message': f'A participant with email {email} is already registered for the {category} category'
                }), 409
            raise

    except Exception as e:
        current_app.logger.error(f"Error registering participant: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'An error occurred: {str(e)}'
        }), 500

@admin_bp.route('/update_participant/<event_id>/<participant_id>', methods=['POST'])
def update_participant(event_id, participant_id):
    try:
        # Get form data
        category = request.form.get('category')
        name = request.form.get('Name')
        email = request.form.get('Email')

        # Validate required fields
        missing_fields = []
        if not category:
            missing_fields.append('Category')
        if not name:
            missing_fields.append('Name')
        if not email:
            missing_fields.append('Email')

        if missing_fields:
            return jsonify({
                'success': False,
                'message': f'Missing required fields: {", ".join(missing_fields)}'
            })

        # Create update data
        update_data = {
            'category': category,
            'Name': name,
            'Email': email,
            'updated_at': datetime.now()
        }

        # Add optional fields if provided
        for field, value in request.form.items():
            if field not in ['category', 'Name', 'Email'] and value:
                update_data[field] = value

        # Update the participant
        result = db.certificate_participants.update_one(
            {
                '_id': ObjectId(participant_id),
                'event_id': event_id
            },
            {'$set': update_data}
        )

        if result.modified_count > 0:
            return jsonify({
                'success': True,
                'message': 'Participant updated successfully'
            })
        else:
            return jsonify({
                'success': False,
                'message': 'Participant not found or no changes made'
            })

    except Exception as e:
        current_app.logger.error(f"Error updating participant: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

@admin_bp.route('/delete_participant/<event_id>/<participant_id>', methods=['DELETE'])
def delete_participant(event_id, participant_id):
    try:
        # Get category from request data instead of args since it's DELETE
        data = request.get_json() or {}
        category = data.get('category')
        
        if category == 'all':
            # Delete all entries for this participant
            participant = db.certificate_participants.find_one({'_id': ObjectId(participant_id)})
            if participant:
                db.certificate_participants.delete_many({
                    'event_id': event_id,
                    'Email': participant['Email']
                })
        else:
            # Delete only specific category
            db.certificate_participants.delete_one({
                '_id': ObjectId(participant_id),
                'category': category
            })
            
        return jsonify({'success': True, 'message': 'Deleted successfully'})
        
    except Exception as e:
        current_app.logger.error(f"Error deleting participant: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

@admin_bp.route('/get_participant/<event_id>/<participant_id>')
def get_participant(event_id, participant_id):
    try:
        participant = db.certificate_participants.find_one({
            '_id': ObjectId(participant_id),
            'event_id': event_id
        })
        
        if participant:
            participant['id'] = str(participant['_id'])
            del participant['_id']
            return jsonify({'success': True, 'participant': participant})
        else:
            return jsonify({'success': False, 'message': 'Participant not found'}), 404
            
    except Exception as e:
        current_app.logger.error(f"Error fetching participant: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

# Existing routes continue below...

@admin_bp.route('/generate_certificate/<event_id>/<participant_id>', methods=['POST'])
def generate_certificate(event_id, participant_id):
    try:
        current_app.logger.info(f"Starting certificate generation for event {event_id}, participant {participant_id}")
        
        category = request.form.get('category')
        if not category:
            return jsonify({'success': False, 'message': 'Category is required'})

        # Check if certificate already exists
        existing_certificate = db.certificates.find_one({
            'event_id': event_id,
            'participant_id': participant_id,
            'category': category,
            'status': 'Active'
        })

        if existing_certificate:
            return jsonify({
                'success': False,
                'message': f'Certificate already issued for this participant in {category} category'
            })

        # Get participant data
        participant = db.certificate_participants.find_one({
            '_id': ObjectId(participant_id),
            'event_id': event_id
        })

        if not participant:
            return jsonify({'success': False, 'message': 'Participant not found'})

        # Get event details
        event = db.certificate_events.find_one({'_id': ObjectId(event_id)})
        if not event:
            return jsonify({'success': False, 'message': 'Event not found'})

        # Get certificate template
        template = db.certificate_templates.find_one({
            'event_id': event_id,
            'category': category
        })
        
        if not template:
            return jsonify({'success': False, 'message': 'Certificate template not found'})

        # Get template path and verify it exists
        template_path = template.get('template_path')
        if not template_path:
            return jsonify({'success': False, 'message': 'Template path is missing'})

        # Normalize template path
        template_path = template_path.replace('\\', '/')
        if template_path.startswith('static/'):
            template_path = template_path[7:]

        # Construct full template path
        full_template_path = os.path.join(current_app.root_path, 'static', template_path)
        current_app.logger.info(f"Looking for template at: {full_template_path}")

        if not os.path.exists(full_template_path):
            return jsonify({'success': False, 'message': 'Certificate template file not found'})

        # Create output directory in static/uploads/generated_certificates
        output_dir = os.path.join(current_app.root_path, 'static', 'uploads', 'generated_certificates')
        os.makedirs(output_dir, exist_ok=True)

        # Generate unique certificate number
        timestamp = datetime.now().strftime('%y%m%d%H%M')
        event_code = event_id[-4:]
        participant_code = participant_id[-4:]
        certificate_number = f"C{event_code}{participant_code}{timestamp}"

        # Create filename using participant name and event name
        participant_name = participant.get('Name', '').strip()
        event_name = event.get('name', '').strip()
        
        def clean_filename(name):
            name = name.replace(' ', '_')
            name = ''.join(c for c in name if c.isalnum() or c in '_-')
            return name

        participant_name_clean = clean_filename(participant_name)
        event_name_clean = clean_filename(event_name)
        category_clean = clean_filename(category)
        
        filename = f"{participant_name_clean}_{event_name_clean}_{category_clean}_certificate_{timestamp}.pdf"
        output_path = os.path.join(output_dir, filename)
        
        try:
            # Create PDF with landscape orientation
            page_width, page_height = landscape(letter)
            c = canvas.Canvas(output_path, pagesize=landscape(letter))
            
            # Add template background
            img = ImageReader(full_template_path)
            c.drawImage(img, 0, 0, width=page_width, height=page_height)

            # Get field settings
            field_settings = template.get('field_settings', '{}')
            if isinstance(field_settings, str):
                field_settings = json.loads(field_settings)

            # Add participant data
            for field_id, settings in field_settings.items():
                if settings.get('visible', True):
                    field_name = settings.get('name', '')
                    field_value = participant.get(field_name, '')
                    
                    # Skip empty fields
                    if not field_value:
                        continue
                    
                    # Configure text properties
                    font_name = settings.get('fontFamily', 'Helvetica').split(',')[0].strip("'")
                    if font_name not in c.getAvailableFonts():
                        font_name = 'Helvetica'
                    
                    # Get base font size and apply scaling
                    base_font_size = float(settings.get('fontSize', 12))
                    font_size = base_font_size * 0.75  # Scale down font size for better matching
                    
                    # Format text based on field name and settings
                    text = str(field_value)
                    if settings.get('textTransform') == 'uppercase' or field_name.lower() == 'name':
                        text = text.upper()

                    # Apply text styling before measuring text
                    original_font_name = font_name
                    if settings.get('bold'):
                        font_name = font_name + '-Bold'
                    if settings.get('italic'):
                        if '-Bold' in font_name:
                            font_name = font_name.replace('-Bold', '-BoldOblique')
                        else:
                            font_name = font_name + '-Oblique'
                    
                    # Fallback to original font if styled version not available
                    if font_name not in c.getAvailableFonts():
                        font_name = original_font_name
                    
                    # Set font and measure text
                    c.setFont(font_name, font_size)
                    text_width = c.stringWidth(text, font_name, font_size)
                    text_height = font_size
                    
                    # Parse color
                    color = settings.get('color', '#000000').lstrip('#')
                    r, g, b = tuple(int(color[i:i+2], 16)/255 for i in (0, 2, 4))
                    c.setFillColorRGB(r, g, b)
                    
                    # Get position from template
                    x = float(settings.get('x', 0))
                    y = float(settings.get('y', 0))
                    
                    # Convert coordinates from template (top-left) to PDF (bottom-left)
                    # Add special positioning adjustments for different fields
                    if field_name.lower() == 'name':
                        # Get position from template and apply adjustments
                        y_offset = 75  # Keep the lower positioning
                        
                        # Calculate horizontal position with increased right offset
                        text_align = settings.get('textAlign', 'center')
                        if text_align == 'center':
                            # Increase from 15 to 25 points for more rightward movement
                            pdf_x = (x + 85) - (text_width / 2)
                        else:
                            pdf_x = x + 85  # Increase from 15 to 25 points
                        
                        # Calculate vertical position
                        pdf_y = page_height - (y + y_offset) - text_height
                        
                        # Adjust font size specifically for name
                        font_size = base_font_size * 0.9
                        c.setFont(font_name, font_size)
                        text_width = c.stringWidth(text, font_name, font_size)
                    else:
                        # Standard positioning for other fields
                        pdf_y = page_height - y - text_height
                        pdf_x = x
                        
                        # Handle text alignment for other fields
                        text_align = settings.get('textAlign', 'center')
                        if text_align == 'center':
                            pdf_x = x - (text_width / 2)
                        elif text_align == 'right':
                            pdf_x = x - text_width
                    
                    # Draw text at calculated position
                    c.drawString(pdf_x, pdf_y, text)
                    
                    # Draw underline if specified
                    if settings.get('underline'):
                        underline_offset = 2
                        if field_name.lower() == 'name':
                            underline_offset = 3  # Slightly larger gap for name field
                        c.setLineWidth(0.5)
                        c.line(pdf_x, pdf_y - underline_offset, 
                              pdf_x + text_width, pdf_y - underline_offset)

            # Add certificate number at bottom with improved positioning
            c.setFont('Helvetica', 8)
            c.setFillColorRGB(0, 0, 0)
            c.drawString(50, 30, f"Certificate Number: {certificate_number}")

            # Save the PDF
            c.save()

            # Store the relative path for database
            relative_path = 'uploads/generated_certificates/' + filename

            # Create certificate record
            certificate_data = {
                'event_id': event_id,
                'participant_id': participant_id,
                'category': category,
                'certificate_number': certificate_number,
                'template_id': str(template['_id']),
                'participant_data': participant,
                'file_path': relative_path,
                'generated_at': datetime.now(),
                'status': 'Active'
            }

            # Save to database
            result = db.certificates.insert_one(certificate_data)
            
            if result.inserted_id:
                # Check if participant is a student
                participant_email = participant.get('Email')
                if participant_email:
                    student = db.student_data.find_one({'email': participant_email})
                    if student:
                        # Create notification for the student
                        notification_data = {
                            'title': f'Certificate Generated - {event["name"]}',
                            'description': f'Your certificate for {event["name"]} ({category}) has been generated.',
                            'type': 'certificate',
                            'status': True,
                            'created_at': datetime.now(),
                            'applicability': 'student_specific',
                            'student_id': str(student['_id']),
                            'certificate_id': str(result.inserted_id),
                            'event_id': event_id,
                            'file_path': relative_path
                        }
                        
                        # Insert notification
                        db.notifications.insert_one(notification_data)

                current_app.logger.info(f"Certificate generated successfully at {output_path}")
                return jsonify({
                    'success': True,
                    'message': 'Certificate generated successfully',
                    'certificate_id': str(result.inserted_id)
                })
            else:
                raise Exception("Failed to create certificate record")

        except Exception as e:
            current_app.logger.error(f"Error generating PDF: {str(e)}")
            if os.path.exists(output_path):
                os.remove(output_path)
            raise

    except Exception as e:
        current_app.logger.error(f"Error in certificate generation: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'An error occurred while generating the certificate: {str(e)}'
        }), 500

@admin_bp.route('/view_certificate/<event_id>/<participant_id>')
def view_certificate(event_id, participant_id):
    try:
        # Find the latest certificate for this participant
        certificate = db.certificates.find_one({
            'event_id': event_id,
            'participant_id': participant_id,
            'status': 'Active'
        }, sort=[('generated_at', -1)])

        if not certificate:
            return jsonify({'success': False, 'message': 'Certificate not found'})

        # Get the file path
        file_path = certificate.get('file_path')
        if not file_path:
            return jsonify({'success': False, 'message': 'Certificate file path not found'})

        # Log the file path for debugging
        current_app.logger.info(f"Certificate file path: {file_path}")

        # Check if file exists in different possible locations
        possible_paths = [
            os.path.join(current_app.config['UPLOAD_FOLDER'], file_path),
            os.path.join('app', 'static', file_path),
            os.path.join(current_app.root_path, 'static', file_path),
            file_path
        ]

        file_exists = False
        for path in possible_paths:
            current_app.logger.info(f"Checking path: {path}")
            if os.path.exists(path):
                file_exists = True
                current_app.logger.info(f"File found at: {path}")
                break

        if not file_exists:
            current_app.logger.error("Certificate file not found in any location")
            return jsonify({'success': False, 'message': 'Certificate file not found on server'})

        # Get the certificate file URL
        certificate_url = url_for('static', 
                                filename=file_path,
                                _external=True,
                                t=datetime.now().timestamp())  # Add timestamp to prevent caching

        return jsonify({
            'success': True,
            'certificate_url': certificate_url,
            'certificate_number': certificate['certificate_number']
        })

    except Exception as e:
        current_app.logger.error(f"Error viewing certificate: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

@admin_bp.route('/download_certificate/<event_id>/<participant_id>')
def download_certificate(event_id, participant_id):
    try:
        # Find the latest certificate
        certificate = db.certificates.find_one({
            'event_id': event_id,
            'participant_id': participant_id,
            'status': 'Active'
        }, sort=[('generated_at', -1)])

        if not certificate:
            flash('Certificate not found', 'error')
            return redirect(url_for('admin.manage_certificate_participants', event_id=event_id))

        file_path = os.path.join(current_app.config['UPLOAD_FOLDER'], certificate['file_path'])
        if not os.path.exists(file_path):
            flash('Certificate file not found', 'error')
            return redirect(url_for('admin.manage_certificate_participants', event_id=event_id))

        return send_file(
            file_path,
            as_attachment=True,
            download_name=f"certificate_{certificate['certificate_number']}.pdf",
            mimetype='application/pdf'
        )

    except Exception as e:
        current_app.logger.error(f"Error downloading certificate: {str(e)}")
        flash(f'Error downloading certificate: {str(e)}', 'error')
        return redirect(url_for('admin.manage_certificate_participants', event_id=event_id))

@admin_bp.route('/delete_certificate/<event_id>/<participant_id>', methods=['DELETE'])
def delete_certificate(event_id, participant_id):
    try:
        current_app.logger.info(f"Attempting to delete certificate for event {event_id}, participant {participant_id}")
        
        # Find all certificates for this participant in this event
        certificates = list(db.certificates.find({
            'event_id': event_id,
            'participant_id': participant_id,
            'status': 'Active'
        }))

        if not certificates:
            current_app.logger.warning("No certificates found to delete")
            return jsonify({
                'success': False,
                'message': 'No certificates found'
            }), 404

        deleted_files = []
        deleted_records = 0

        for certificate in certificates:
            try:
                # Get the file path
                file_path = certificate.get('file_path')
                if file_path:
                    # Try different possible file locations
                    possible_paths = [
                        os.path.join(current_app.config['UPLOAD_FOLDER'], file_path),
                        os.path.join('app', 'static', file_path),
                        os.path.join(current_app.root_path, 'static', file_path),
                        file_path
                    ]

                    for path in possible_paths:
                        current_app.logger.info(f"Checking path: {path}")
                        if os.path.exists(path):
                            try:
                                os.remove(path)
                                deleted_files.append(path)
                                current_app.logger.info(f"Successfully deleted file: {path}")
                                break
                            except Exception as file_error:
                                current_app.logger.error(f"Error deleting file {path}: {str(file_error)}")

                # Delete from database
                result = db.certificates.delete_one({'_id': certificate['_id']})
                if result.deleted_count > 0:
                    deleted_records += 1
                    current_app.logger.info(f"Deleted certificate record with ID: {certificate['_id']}")

            except Exception as cert_error:
                current_app.logger.error(f"Error processing certificate {certificate.get('_id')}: {str(cert_error)}")

        # Check if we deleted anything
        if deleted_records > 0 or deleted_files:
            success_message = f"Deleted {deleted_records} certificate records"
            if deleted_files:
                success_message += f" and {len(deleted_files)} files"
            
            current_app.logger.info(success_message)
            return jsonify({
                'success': True,
                'message': success_message,
                'deleted_records': deleted_records,
                'deleted_files': deleted_files
            })
        else:
            error_message = "Failed to delete any certificates or files"
            current_app.logger.error(error_message)
            return jsonify({
                'success': False,
                'message': error_message
            }), 500

    except Exception as e:
        error_message = f"Error deleting certificate: {str(e)}"
        current_app.logger.error(error_message)
        return jsonify({
            'success': False,
            'message': error_message
        }), 500

@admin_bp.route('/get_participant_certificates/<event_id>/<participant_id>')
def get_participant_certificates(event_id, participant_id):
    try:
        # Find all active certificates for this participant in this event
        certificates = list(db.certificates.find({
            'event_id': event_id,
            'participant_id': participant_id,
            'status': 'Active'
        }, {
            'category': 1,
            'generated_at': 1
        }))

        # Convert ObjectId to string and format dates
        for cert in certificates:
            cert['_id'] = str(cert['_id'])
            if 'generated_at' in cert:
                cert['generated_at'] = cert['generated_at'].strftime('%Y-%m-%d %H:%M:%S')

        return jsonify({
            'success': True,
            'certificates': certificates
        })

    except Exception as e:
        current_app.logger.error(f"Error fetching participant certificates: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'An error occurred while fetching certificates: {str(e)}',
            'certificates': []
        }), 500

@admin_bp.route('/view_certificate_file/<cert_id>')
def view_certificate_file(cert_id):
    try:
        # Find the certificate
        certificate = db.certificates.find_one({'_id': ObjectId(cert_id)})
        
        if not certificate:
            return jsonify({'success': False, 'message': 'Certificate not found'})

        # Get the certificate file URL
        certificate_url = url_for('static', 
                                filename=certificate['file_path'],
                                _external=True)

        return jsonify({
            'success': True,
            'certificate_url': certificate_url,
            'certificate_number': certificate['certificate_number']
        })

    except Exception as e:
        current_app.logger.error(f"Error viewing certificate file: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

@admin_bp.route('/download_certificate_file/<cert_id>')
def download_certificate_file(cert_id):
    try:
        # Find the certificate
        certificate = db.certificates.find_one({'_id': ObjectId(cert_id)})
        
        if not certificate:
            flash('Certificate not found', 'error')
            return redirect(url_for('admin.manage_certificate_participants', 
                                  event_id=certificate['event_id']))

        # Get the file path
        file_path = certificate.get('file_path')
        if not file_path:
            flash('Certificate file path not found', 'error')
            return redirect(url_for('admin.manage_certificate_participants', 
                                  event_id=certificate['event_id']))

        # Normalize the path
        file_path = file_path.replace('\\', '/')
        if file_path.startswith('static/'):
            file_path = file_path[7:]

        # Construct the full file path
        full_path = os.path.join(current_app.root_path, 'static', file_path)
        
        # Log the path for debugging
        current_app.logger.info(f"Attempting to download file from: {full_path}")

        if not os.path.exists(full_path):
            current_app.logger.error(f"Certificate file not found at: {full_path}")
            flash('Certificate file not found on server', 'error')
            return redirect(url_for('admin.manage_certificate_participants', 
                                  event_id=certificate['event_id']))

        # Get participant and event details for the filename
        participant = db.certificate_participants.find_one({'_id': ObjectId(certificate['participant_id'])})
        event = db.certificate_events.find_one({'_id': ObjectId(certificate['event_id'])})
        
        # Create a meaningful filename
        def clean_filename(name):
            # Replace spaces with underscores
            name = name.replace(' ', '_')
            # Remove any characters that aren't alphanumeric, underscore, or hyphen
            name = ''.join(c for c in name if c.isalnum() or c in '_-')
            return name

        participant_name = clean_filename(participant.get('Name', 'participant')) if participant else 'participant'
        event_name = clean_filename(event.get('name', 'event')) if event else 'event'
        category = clean_filename(certificate.get('category', 'certificate'))
        
        # Create download name with "certificate" included
        download_name = f"{participant_name}_{event_name}_{category}_certificate.pdf"

        try:
            # Send the file with proper mimetype
            return send_file(
                full_path,
                mimetype='application/pdf',
                as_attachment=True,
                download_name=download_name
            )
        except Exception as e:
            current_app.logger.error(f"Error sending file: {str(e)}")
            flash(f'Error downloading certificate: {str(e)}', 'error')
            return redirect(url_for('admin.manage_certificate_participants', 
                                  event_id=certificate['event_id']))

    except Exception as e:
        current_app.logger.error(f"Error in download_certificate_file: {str(e)}")
        flash(f'Error: {str(e)}', 'error')
        return redirect(url_for('admin.manage_certificate_participants', 
                              event_id=certificate['event_id'] if certificate else None))

@admin_bp.route('/delete_certificate_file/<cert_id>', methods=['DELETE'])
def delete_certificate_file(cert_id):
    try:
        # Find the certificate
        certificate = db.certificates.find_one({'_id': ObjectId(cert_id)})
        
        if not certificate:
            return jsonify({
                'success': False,
                'message': 'Certificate not found'
            }), 404

        # Get the file path
        file_path = os.path.join(current_app.config['UPLOAD_FOLDER'], certificate['file_path'])

        # Delete the physical file if it exists
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
                current_app.logger.info(f"Deleted certificate file: {file_path}")
            except Exception as e:
                current_app.logger.error(f"Error deleting certificate file: {str(e)}")
                return jsonify({
                    'success': False,
                    'message': f'Error deleting certificate file: {str(e)}'
                }), 500

        # Delete from database
        result = db.certificates.delete_one({'_id': ObjectId(cert_id)})

        if result.deleted_count > 0:
            return jsonify({
                'success': True,
                'message': 'Certificate deleted successfully'
            })
        else:
            return jsonify({
                'success': False,
                'message': 'Failed to delete certificate from database'
            }), 500

    except Exception as e:
        current_app.logger.error(f"Error deleting certificate file: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'An error occurred while deleting the certificate: {str(e)}'
        }), 500



@admin_bp.route('/view_certificate_by_id/<cert_id>')
def view_certificate_by_id(cert_id):
    try:
        # Find the certificate
        certificate = db.certificates.find_one({'_id': ObjectId(cert_id)})
        
        if not certificate:
            return jsonify({'success': False, 'message': 'Certificate not found'})

        # Get the file path
        file_path = certificate.get('file_path')
        if not file_path:
            return jsonify({'success': False, 'message': 'Certificate file path not found'})

        # Log the file path for debugging
        current_app.logger.info(f"Original file path: {file_path}")

        # Normalize the path to use forward slashes
        file_path = file_path.replace('\\', '/')
        
        # Remove 'static/' prefix if present
        if file_path.startswith('static/'):
            file_path = file_path[7:]
            
        # Remove 'uploads/' prefix if present
        if file_path.startswith('uploads/'):
            file_path = file_path[8:]

        # Construct the URL path
        url_path = f'uploads/generated_certificates/{os.path.basename(file_path)}'
        
        # Check if the physical file exists
        physical_path = os.path.join(current_app.root_path, 'static', url_path)
        current_app.logger.info(f"Checking physical file at: {physical_path}")
        
        if not os.path.exists(physical_path):
            current_app.logger.error(f"Certificate file not found at: {physical_path}")
            return jsonify({'success': False, 'message': 'Certificate file not found on server'})

        # Generate the URL using url_for
        certificate_url = url_for('static', 
                                filename=url_path,
                                _external=True,
                                t=datetime.now().timestamp())

        current_app.logger.info(f"Generated certificate URL: {certificate_url}")

        return jsonify({
            'success': True,
            'certificate_url': certificate_url,
            'certificate_number': certificate.get('certificate_number', ''),
            'category': certificate.get('category', ''),
            'generated_at': certificate.get('generated_at', '').strftime('%Y-%m-%d %H:%M:%S') if certificate.get('generated_at') else ''
        })

    except Exception as e:
        current_app.logger.error(f"Error viewing certificate: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

@admin_bp.route('/check_student_status', methods=['POST'])
def check_student_status():
    try:
        email = request.form.get('email')
        if not email:
            return jsonify({'success': False, 'message': 'Email is required'})

        # Check if the email exists in student_data collection
        student = collection.find_one({'email': email})
        
        # Check if the email exists in users collection with role 'student'
        user = users_collection.find_one({'username': email, 'role': 'student'})

        is_student = bool(student and user)

        response = {
            'success': True,
            'is_student': is_student,
            'message': 'Scholar' if is_student else 'Non-Scholar'
        }

        # Add class and division information if student exists
        if is_student and student:
            response['class_info'] = f"{student.get('class')} {student.get('division')}"

        return jsonify(response)

    except Exception as e:
        current_app.logger.error(f"Error checking student status: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'Error checking student status: {str(e)}'
        }), 500

@admin_bp.route('/check_student_details', methods=['POST'])
def check_student_details():
    try:
        email = request.form.get('email')
        if not email:
            return jsonify({'success': False, 'message': 'Email is required'})

        # Check if the email exists in student_data collection
        student = collection.find_one({'email': email})
        
        # Check if the email exists in users collection with role 'student'
        user = users_collection.find_one({'username': email, 'role': 'student'})

        is_student = bool(student and user)

        response_data = {
            'success': True,
            'is_student': is_student,
        }

        if is_student and student:
            # Add student details for auto-fill
            response_data['student_details'] = {
                'name': student.get('name', ''),
                'phone': student.get('phone', ''),
                # Add any other fields you want to auto-fill
            }
            response_data['class_info'] = f"{student.get('class')} {student.get('division')}"
            response_data['message'] = 'Internal participant found'
        else:
            response_data['message'] = 'External participant'

        return jsonify(response_data)

    except Exception as e:
        current_app.logger.error(f"Error checking student details: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'Error checking student details: {str(e)}'
        }), 500

@admin_bp.route('/send_certificate_email', methods=['POST'])
def send_certificate_email():
    try:
        participant_id = request.form.get('participant_id')
        certificate_id = request.form.get('certificate_id')
        event_id = request.form.get('event_id')

        # Get participant details
        participant = db.certificate_participants.find_one({'_id': ObjectId(participant_id)})
        if not participant:
            return jsonify({'success': False, 'message': 'Participant not found'})

        # Get certificate details
        certificate = db.certificates.find_one({'_id': ObjectId(certificate_id)})
        if not certificate:
            return jsonify({'success': False, 'message': 'Certificate not found'})

        # Get event details
        event = db.certificate_events.find_one({'_id': ObjectId(event_id)})
        if not event:
            return jsonify({'success': False, 'message': 'Event not found'})

        # Get the certificate file path
        file_path = certificate.get('file_path')
        if not file_path:
            return jsonify({'success': False, 'message': 'Certificate file path not found'})

        # Normalize the path and construct full path
        file_path = file_path.replace('\\', '/')
        if file_path.startswith('static/'):
            file_path = file_path[7:]
        full_path = os.path.join(current_app.root_path, 'static', file_path)

        if not os.path.exists(full_path):
            return jsonify({'success': False, 'message': 'Certificate file not found on server'})

        # Generate certificate URL for email body
        certificate_url = url_for('static',
                                filename=certificate['file_path'],
                                _external=True)

        # Create email HTML content with enhanced design
        email_html = f"""
        <html>
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <style>
                @import url('https://fonts.googleapis.com/css2?family=Poppins:wght@300;400;500;600;700&display=swap');
                body {{
                    font-family: 'Poppins', Arial, sans-serif;
                    line-height: 1.6;
                    color: #333333;
                    margin: 0;
                    padding: 0;
                    background-color: #f4f7fa;
                }}
                .container {{
                    max-width: 600px;
                    margin: 40px auto;
                    padding: 0;
                    background-color: #ffffff;
                    border-radius: 10px;
                    overflow: hidden;
                    box-shadow: 0 4px 6px rgba(0, 0, 0, 0.1);
                }}
                .header {{
                    background: linear-gradient(135deg, #4a90e2 0%, #357abd 100%);
                    color: white;
                    text-align: center;
                    padding: 40px 20px;
                }}
                .header h1 {{
                    margin: 0;
                    font-size: 28px;
                    font-weight: 600;
                    letter-spacing: 0.5px;
                }}
                .header p {{
                    margin: 10px 0 0;
                    opacity: 0.9;
                    font-size: 16px;
                }}
                .content {{
                    padding: 40px 30px;
                }}
                .greeting {{
                    font-size: 18px;
                    margin-bottom: 25px;
                    color: #2c3e50;
                }}
                .certificate-info {{
                    background-color: #f8f9fa;
                    padding: 25px;
                    border-radius: 8px;
                    margin: 25px 0;
                    border-left: 4px solid #4a90e2;
                }}
                .certificate-info p {{
                    margin: 10px 0;
                    font-size: 15px;
                }}
                .certificate-info strong {{
                    color: #2c3e50;
                }}
                .button-container {{
                    text-align: center;
                    margin: 35px 0;
                }}
                .button {{
                    display: inline-block;
                    padding: 14px 30px;
                    background: linear-gradient(135deg, #4a90e2 0%, #357abd 100%);
                    color: white;
                    text-decoration: none;
                    border-radius: 25px;
                    font-weight: 500;
                    font-size: 16px;
                    transition: transform 0.2s ease;
                    box-shadow: 0 4px 6px rgba(74, 144, 226, 0.2);
                }}
                .button:hover {{
                    transform: translateY(-2px);
                    box-shadow: 0 6px 8px rgba(74, 144, 226, 0.3);
                }}
                .note {{
                    background-color: #fff8e1;
                    padding: 15px 20px;
                    border-radius: 8px;
                    font-size: 14px;
                    color: #856404;
                    margin: 25px 0;
                }}
                .footer {{
                    text-align: center;
                    margin-top: 40px;
                    padding: 20px;
                    background-color: #f8f9fa;
                    border-top: 1px solid #eee;
                    color: #666666;
                    font-size: 13px;
                }}
                .social-links {{
                    margin: 20px 0;
                }}
                .social-links a {{
                    color: #4a90e2;
                    margin: 0 10px;
                    text-decoration: none;
                }}
                .achievement-icon {{
                    font-size: 48px;
                    margin-bottom: 20px;
                }}
                .divider {{
                    height: 1px;
                    background: linear-gradient(to right, transparent, #e0e0e0, transparent);
                    margin: 30px 0;
                }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <div class="achievement-icon">🎓</div>
                    <h1>Certificate of Achievement</h1>
                    <p>Your recognition of excellence awaits!</p>
                </div>
                <div class="content">
                    <div class="greeting">
                        <p>Dear <strong>{participant['Name']}</strong>,</p>
                    </div>
                    
                    <p>🎉 Congratulations! We are thrilled to inform you that your certificate for <strong>{event['name']}</strong> has been issued. This recognition represents your outstanding dedication and achievement in this event.</p>
                    
                    <div class="certificate-info">
                        <p><strong>🏆 Event:</strong> {event['name']}</p>
                        <p><strong>📋 Category:</strong> {certificate['category']}</p>
                        <p><strong>🔢 Certificate Number:</strong> {certificate['certificate_number']}</p>
                        <p><strong>📅 Issue Date:</strong> {certificate['generated_at'].strftime('%B %d, %Y')}</p>
                    </div>
                    
                    <div class="button-container">
                        <a href="{certificate_url}" class="button" target="_blank">
                            🔍 View Your Certificate
                        </a>
                    </div>

                    <div class="note">
                        <p><strong>📎 Important Notes:</strong></p>
                        <ul style="margin: 10px 0; padding-left: 20px;">
                            <li>Your certificate has been attached to this email for your convenience.</li>
                            <li>The certificate includes a unique verification number for authenticity.</li>
                            <li>You can download and share your certificate using the button above.</li>
                        </ul>
                    </div>
                    
                    <div class="divider"></div>
                    
                    <p>If you have any questions or need assistance, our support team is here to help. Feel free to reach out to us at any time.</p>
                    
                    <p style="margin-top: 30px;">Best regards,<br><strong>Scholarch</strong></p>
                </div>
                <div class="footer">
                    <div class="social-links">
                        <a href="#">🌐 Website</a> |
                        <a href="#">📱 Facebook</a> |
                        <a href="#">🐦 Twitter</a> |
                        <a href="#">💼 LinkedIn</a>
                    </div>
                    <p>This is an automated email. Please do not reply to this message.</p>
                    <p>© {datetime.now().year} Scholarch. All rights reserved.</p>
                </div>
            </div>
        </body>
        </html>
        """

        # Create email message
        msg = MIMEMultipart()
        msg['Subject'] = f"🎉 Your Certificate for {event['name']} is Ready!"
        msg['From'] = current_app.config['MAIL_USERNAME']
        msg['To'] = participant['Email']

        # Add HTML content
        msg.attach(MIMEText(email_html, 'html'))

        # Attach the PDF certificate
        with open(full_path, 'rb') as f:
            pdf = MIMEApplication(f.read(), _subtype='pdf')
            pdf.add_header('Content-Disposition', 'attachment', 
                         filename=f"certificate_{certificate['certificate_number']}.pdf")
            msg.attach(pdf)

        # Send email
        with smtplib.SMTP(current_app.config['MAIL_SERVER'], current_app.config['MAIL_PORT']) as server:
            server.starttls()
            server.login(current_app.config['MAIL_USERNAME'], current_app.config['MAIL_PASSWORD'])
            server.send_message(msg)

        return jsonify({'success': True, 'message': 'Certificate email sent successfully'})

    except Exception as e:
        current_app.logger.error(f"Error sending certificate email: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

@admin_bp.route('/delete_certificate_template/<event_id>/<category>', methods=['DELETE'])
def delete_certificate_template(event_id, category):
    try:
        # Find the template
        template = db.certificate_templates.find_one({
            'event_id': event_id,
            'category': category
        })
        
        if not template:
            return jsonify({
                'success': False,
                'message': 'Template not found'
            }), 404

        # Delete the template file if it exists
        if 'template_path' in template:
            try:
                # Normalize the path
                template_path = template['template_path'].replace('\\', '/')
                if template_path.startswith('static/'):
                    template_path = template_path[7:]

                # Construct full path
                full_path = os.path.join(current_app.root_path, 'static', template_path)
                
                if os.path.exists(full_path):
                    os.remove(full_path)
                    current_app.logger.info(f"Deleted template file: {full_path}")
            except Exception as e:
                current_app.logger.error(f"Error deleting template file: {str(e)}")
                # Continue with deletion even if file removal fails

        # Delete the template record from database
        result = db.certificate_templates.delete_one({
            'event_id': event_id,
            'category': category
        })

        if result.deleted_count > 0:
            # Update template status in event
            db.certificate_events.update_one(
                {'_id': ObjectId(event_id)},
                {'$pull': {'template_categories': category}}
            )

            return jsonify({
                'success': True,
                'message': 'Certificate template deleted successfully'
            })
        else:
            return jsonify({
                'success': False,
                'message': 'Failed to delete template from database'
            }), 500

    except Exception as e:
        current_app.logger.error(f"Error deleting certificate template: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'An error occurred while deleting the template: {str(e)}'
        }), 500

def check_participant_exists(event_id, category, email):
    """
    Check if a participant with the same email and category already exists for the event.
    Returns True if exists, False otherwise.
    """
    try:
        existing = db.certificate_participants.find_one({
            'event_id': event_id,
            'category': category,
            'Email': email.strip().lower()  # Normalize email for comparison
        })
        return bool(existing)
    except Exception as e:
        current_app.logger.error(f"Error checking participant existence: {str(e)}")
        return False

@admin_bp.route('/add_participant_category/<event_id>', methods=['POST'])
def add_participant_category(event_id):
    try:
        email = request.form.get('Email')
        category = request.form.get('category')
        
        if not email or not category:
            return jsonify({'success': False, 'message': 'Email and category are required'})
            
        # Find existing participant
        participant = db.certificate_participants.find_one({
            'event_id': event_id,
            'Email': email
        })
        
        if not participant:
            return jsonify({'success': False, 'message': 'Participant not found'})
            
        # Check if category already exists for this participant
        existing_category = db.certificate_participants.find_one({
            'event_id': event_id,
            'Email': email,
            'category': category
        })
        
        if existing_category:
            return jsonify({'success': False, 'message': f'Category {category} already exists for this participant'})
            
        # Create new participant entry with same details but new category
        new_participant = {
            'event_id': event_id,
            'Name': participant['Name'],
            'Email': email,
            'Phone': participant.get('Phone', ''),
            'category': category,
            'status': 'Active',
            'created_at': datetime.now()
        }
        
        # Add any additional fields from the form
        for key in request.form:
            if key not in ['Email', 'Name', 'Phone', 'category']:
                new_participant[key] = request.form[key]
                
            db.certificate_participants.insert_one(new_participant)
        
        return jsonify({'success': True, 'message': 'Category added successfully'})
        
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})