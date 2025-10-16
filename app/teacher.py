from flask import Blueprint, render_template, request, redirect, url_for, session, flash, jsonify, send_file, make_response
from pymongo import MongoClient
from datetime import datetime, timedelta
from werkzeug.utils import secure_filename
from app import app
import pandas as pd
import os
from .db import teacher_collection
from bson import ObjectId
import io
import csv 
import xlsxwriter
from collections import Counter
from flask_mail import Message
from flask import current_app
from .utils import mail  # Import mail instance from utils
import google.generativeai as genai
import json
from google.generativeai.types import HarmCategory, HarmBlockThreshold

from dotenv import load_dotenv
load_dotenv()
GOOGLE_API_KEY = os.getenv('GOOGLE_API_KEY')

app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024 

# Configure Gemini
genai.configure(api_key=GOOGLE_API_KEY)

try:
    # Print available models for debugging
    print("Listing available models...")
    for m in genai.list_models():
        print(m.name)
    
    # Initialize the model with safety settings
    safety_settings = {
        HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_NONE,
        HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_NONE,
        HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_NONE,
        HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_NONE,
    }

    # Use models/gemini-1.5-pro which is available in the model list
    model = genai.GenerativeModel('models/gemini-2.0-flash-thinking-exp',
                                safety_settings=safety_settings)

    def generate_with_gemini(prompt):
        try:
            response = model.generate_content(prompt)
            if hasattr(response, 'text'):
                return response.text
            elif isinstance(response, list) and response:
                return response[0].text
            return "No response generated"
        except Exception as e:
            print(f"Generation error: {str(e)}")
            return f"Error: {str(e)}"

except Exception as e:
    print(f"Model initialization error: {str(e)}")
    model = None

teacher_bp = Blueprint('teacher', __name__)

client = MongoClient('mongodb+srv://antonthomas:antonthomas@cluster0.dc87twj.mongodb.net/sms?retryWrites=true&w=majority&appName=Cluster0')
db = client.sms


@teacher_bp.route('/teacher_index')
def teacher_index():
    if session.get('username') and session.get('role') == 'teacher':
        teacher = teacher_collection.find_one({'email': session.get('username')})
        print(teacher)
        if not teacher:
            flash('Teacher data not found. Please contact the administrator.', 'danger')
            return redirect(url_for('home.index'))
        
        current_time = datetime.now()
        
        # Check if the teacher is a class teacher
        class_teacher = db.class_teacher.find_one({'class_teacher_id': teacher['teacher_id']})
        print("class_teacher",class_teacher)
        is_class_teacher = bool(class_teacher)
        print(is_class_teacher)
        
        class_info = {
            'class': class_teacher['class'] if class_teacher else None,
            'division': class_teacher['division'] if class_teacher else None
        }
        
        try:
            return render_template('teacher/index.html', 
                                   teacher=teacher, 
                                   current_time=current_time, 
                                   is_class_teacher=is_class_teacher,
                                   class_info=class_info)
        except Exception as e:
            app.logger.error(f"Error rendering teacher index: {str(e)}")
            error_message = f"An error occurred while loading the page: {str(e)}. Please try again."
            flash(error_message, 'error')
            return redirect(url_for('home.index'))
    else:
        flash('Please log in as a teacher to access this page.', 'warning')
        return redirect(url_for('home.index'))


@teacher_bp.route('/teacher_profile')
def teacher_profile():
    username = session.get('username')

    if not username:
        flash('Please log in to view your profile.', 'warning')
        return redirect(url_for('home.index'))

    teacher = teacher_collection.find_one({'email': username})

    if not teacher:
        flash('Teacher data not found. Please contact the administrator.', 'danger')
        return redirect(url_for('home.index'))
    
    # Get class information for this teacher
    class_teacher_info = db.class_teacher.find_one({'teacher_email': username})
    is_class_teacher = bool(class_teacher_info)

    return render_template('teacher/teacher_profile.html', 
                         teacher=teacher,
                         is_class_teacher=is_class_teacher,
                         class_info=class_teacher_info)

@teacher_bp.route('/update_teacher_profile', methods=['POST'])
def update_teacher_profile():
    username = session.get('username')

    if not username:
        flash('Please log in to update your profile.', 'warning')
        return redirect(url_for('home.index'))

    updated_data = {
        'dob': request.form.get('dob'),
        'phone': request.form.get('phone'),
        'address': request.form.get('address'),
        'city': request.form.get('city'),
        'state': request.form.get('state'),
        'zip': request.form.get('zip'),
        'subject': request.form.get('subject'),
        'experience': request.form.get('experience'),
        'qualifications': request.form.get('qualifications'),
        'account_holder_name': request.form.get('account_holder_name'),
        'bank_account_number': request.form.get('bank_account_number'),
        'ifsc_code': request.form.get('ifsc_code'),
        'bank_branch': request.form.get('bank_branch'),
        'aadhaar_number': request.form.get('aadhaar_number'),
        'pan_number': request.form.get('pan_number'),
        'marital_status': request.form.get('marital_status'),
    }

    try:
        result = teacher_collection.update_one({'email': username}, {'$set': updated_data})
        if result.modified_count > 0:
            flash('Profile updated successfully!', 'success')
        else:
            flash('No changes made or update failed.', 'warning')
    except Exception as e:
        flash(f'An error occurred: {str(e)}', 'danger')

    return redirect(url_for('teacher.teacher_profile'))

@teacher_bp.route('/update_teacher_profile_picture', methods=['POST'])
def update_teacher_profile_picture():
    username = session.get('username')

    if not username:
        return redirect(url_for('home.index'))

    if 'profile_picture' not in request.files:
        flash('No file part', 'danger')
        return redirect(url_for('teacher.teacher_profile'))

    file = request.files['profile_picture']

    if file.filename == '':
        flash('No selected file', 'danger')
        return redirect(url_for('teacher.teacher_profile'))

    if file and allowed_file_image(file.filename):
        filename = secure_filename(file.filename)
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(file_path)
        print(f"File saved at: {file_path}")
        
        # Update the database with the file name only
        result = teacher_collection.update_one(
            {'email': username},
            {'$set': {'profile_picture': filename}}
        )
        
        if result.modified_count > 0:
            flash('Profile picture updated successfully!', 'success')
        else:
            flash('Failed to update profile picture in database.', 'danger')
            print(f"Update failed. Username: {username}, File path: {file_path}")
    else:
        flash('Invalid file type', 'danger')

    return redirect(url_for('teacher.teacher_profile'))

def allowed_file_image(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in {'png', 'jpg', 'jpeg', 'gif'}
@teacher_bp.route('/view_students_route')
def view_students_route():
    return view_students()

@teacher_bp.route('/view_students')
def view_students():
    username = session.get('username')
    if not username:
        flash('Please log in to access this page.', 'warning')
        return redirect(url_for('home.index'))

    teacher = db.teacher_data.find_one({'email': username})
    if not teacher:
        flash('Teacher not found.', 'danger')
        return redirect(url_for('teacher.teacher_index'))

    class_teacher = db.class_teacher.find_one({'teacher_email': username})
    
    if not class_teacher:
        flash('You are not assigned as a class teacher.', 'warning')
        return redirect(url_for('teacher.teacher_index'))

    class_number = class_teacher.get('class')
    division = class_teacher.get('division')

    # Fetch students for the class and division
    students = list(db.student_data.find({'class': int(class_number), 'division': division}))
    print

    if not students:
        flash('No students found for this class.', 'info')

    # Convert ObjectId to string for each student
    for student in students:
        student['_id'] = str(student['_id'])

    is_class_teacher = True  # Since we've confirmed they are a class teacher

    return render_template('teacher/view_students.html', 
                           students=students, 
                           teacher=teacher, 
                           class_info=class_teacher, 
                           is_class_teacher=is_class_teacher)

@teacher_bp.route('/get_student_details/<student_id>')
def get_student_details(student_id):
    student = db.student_data.find_one({'_id': ObjectId(student_id)})
    if student:
        student['_id'] = str(student['_id'])
        return jsonify({'success': True, 'student': student})
    else:
        return jsonify({'success': False, 'message': 'Student not found'})

@teacher_bp.route('/teacher_update_student_profile', methods=['POST'])
def teacher_update_student_profile():
    if request.method == 'POST':
        student_email = request.form.get('email')
        
        # Collect updated data from form
        updated_data = {
            'name': request.form.get('name'),
            'adm_no': request.form.get('adm_no'),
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
            'mother_phone': request.form.get('mother_phone'),
            'roll_no': request.form.get('roll_no'),
            'class': request.form.get('class'),
            'division': request.form.get('division'),
            'status': request.form.get('status'),
            'phone': request.form.get('phone'),
            'profile_picture': request.form.get('profile_picture')
        }
        
        # Update student data in database
        result = db.student_data.update_one(
            {'email': student_email},
            {'$set': updated_data}
        )
        
        if result.modified_count > 0:
            flash('Student profile updated successfully!', 'success')
        else:
            flash('No changes were made to the student profile.', 'info')
        
    return redirect(url_for('teacher.view_students'))

@teacher_bp.route('/toggle_student_status/<student_id>', methods=['POST'])
def toggle_student_status(student_id):
    new_status = request.form.get('new_status')
    if new_status not in ['Active', 'Inactive']:
        return jsonify({'success': False, 'message': 'Invalid status'})

    result = db.student_data.update_one(
        {'_id': ObjectId(student_id)},
        {'$set': {'status': new_status}}
    )

    if result.modified_count > 0:
        return jsonify({'success': True, 'message': 'Status updated successfully'})
    else:
        return jsonify({'success': False, 'message': 'Failed to update status'})





@teacher_bp.route('/attendance', methods=['GET', 'POST'])
def attendance():
    username = session.get('username')
  
    if not username:
        flash('Please log in to access this page.', 'warning')
        return redirect(url_for('home.index'))

    teacher = db.teacher_data.find_one({'email': username})
    if not teacher:
        flash('Teacher not found.', 'danger')
        return redirect(url_for('teacher.teacher_index'))

    class_teacher = db.class_teacher.find_one({'teacher_email': username})
    
    if not class_teacher:
        flash('You are not assigned as a class teacher.', 'warning')
        return redirect(url_for('teacher.teacher_index'))

    class_number = class_teacher.get('class')
    division = class_teacher.get('division')

    # For GET requests, render the attendance page
    students = list(db.student_data.find({'class': int(class_number), 'division': division}))

    if not students:
        flash('No students found for this class.', 'info')

    current_date = datetime.now().strftime('%Y-%m-%d')
    
    # Get the last attendance date
    last_attendance_date = get_last_attendance_date(class_number, division)

    is_class_teacher = True  # Since we've confirmed they are a class teacher

    class_info = {
        'class': class_number,
        'division': division
    }

    return render_template('teacher/attendance.html', 
                           teacher=teacher, 
                           class_info=class_info, 
                           current_date=current_date,
                           is_class_teacher=is_class_teacher,
                           last_attendance_date=last_attendance_date)

@teacher_bp.route('/upload_attendance', methods=['POST'])
def upload_attendance():
    if 'attendanceFile' not in request.files:
        return jsonify({'success': False, 'message': 'No file part'})
    
    file = request.files['attendanceFile']
    if file.filename == '':
        return jsonify({'success': False, 'message': 'No selected file'})
    
    if file and allowed_file(file.filename):
        try:
            # Read the Excel file
            df = pd.read_excel(file)
            
            # Check for blank FN and AN fields
            if df['FN'].isnull().any() or df['AN'].isnull().any():
                return jsonify({'success': False, 'message': 'FN and AN fields cannot be blank'})
            
            # Process attendance data
            attendance_records = []
            for _, row in df.iterrows():
                date = row['Date']
                class_number = row['Class']
                division = row['Division']
                
                # Check if attendance for this date, class, and division already exists
                existing_attendance = db.attendance.find_one({
                    'date': date,
                    'class': class_number,
                    'division': division
                })
                
                if existing_attendance:
                    return jsonify({'success': False, 'message': f'Attendance for date {date}, class {class_number}, division {division} already exists'})
                
                student_id = row['Roll No']
                adm_no = row['Admission No']
                name = row['Name']
                fn_status = row['FN']
                an_status = row['AN']
                
                # Prepare record for insertion
                attendance_records.append({
                    'date': date,
                    'class': class_number,
                    'division': division,
                    'student_id': student_id,
                    'adm_no': adm_no,
                    'name': name, 
                    'fn_status': fn_status, 
                    'an_status': an_status,
                    'updated_at': datetime.now()
                })
            
            # Insert all records at once
            if attendance_records:
                db.attendance.insert_many(attendance_records)
            
            return jsonify({'success': True, 'message': 'Attendance uploaded successfully'})
        except Exception as e:
            app.logger.error(f"Error processing attendance file: {str(e)}")
            return jsonify({'success': False, 'message': f'Error processing file: {str(e)}'})
    else:
        return jsonify({'success': False, 'message': 'Invalid file type'})

def allowed_file(filename):
    ALLOWED_EXTENSIONS = {'xlsx', 'xls'}
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def get_last_attendance_date(class_number, division):
    last_attendance = db.attendance.find_one(
        {'class': class_number, 'division': division},
        sort=[('date', -1)]
    )
    return last_attendance['date'] if last_attendance else None

def get_attendance_data(class_number, division, date=None):
    query = {'class': int(class_number), 'division': division}
    if date:
        query['date'] = date
    
    attendance_data = list(db.attendance.find(query))

    return attendance_data

def format_attendance_data(attendance_data):
    formatted_data = []
    for record in attendance_data:
        formatted_record = {
            'student_id': record['student_id'],
            'adm_no': record['adm_no'],
            'name': record['name'],
            'fn_status': record['fn_status'],
            'an_status': record['an_status']
        }
        formatted_data.append(formatted_record)
    return formatted_data


@teacher_bp.route('/get_last_attendance_date', methods=['GET'])
def get_last_attendance_date_route():
    class_number = request.args.get('class')
    division = request.args.get('division')

    if not all([class_number, division]):
        return jsonify({'success': False, 'message': 'Missing required parameters'})

    last_attendance = db.attendance.find_one(
        {'class': class_number, 'division': division},
        sort=[('date', -1)]
    )
    
    if last_attendance:
        last_date = last_attendance['date']
        return jsonify({'success': True, 'last_attendance_date': last_date})
    else:
        return jsonify({'success': True, 'last_attendance_date': None})

@teacher_bp.route('/generate_attendance_template', methods=['GET'])
def generate_attendance_template():
    try:
        # Get data from request parameters
        date = request.args.get('date')
        class_number = request.args.get('class')
        division = request.args.get('division')

        if not all([date, class_number, division]):
            return jsonify({'success': False, 'message': 'Missing required parameters'})

        # Fetch students from the database
        students = list(db.student_data.find(
            {'class': int(class_number), 'division': division},
            {'_id': 0, 'adm_no': 1, 'name': 1}
        ))

        # Create Excel file in memory
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {'in_memory': True})
        worksheet = workbook.add_worksheet()

        # Define formats
        header_format = workbook.add_format({
            'bold': True,
            'font_size': 12,
            'align': 'center',
            'valign': 'vcenter',
            'bg_color': '#D3D3D3',
            'border': 1
        })
        cell_format = workbook.add_format({
            'font_size': 11,
            'align': 'center',
            'valign': 'vcenter',
            'border': 1
        })

        # Set column widths
        worksheet.set_column('A:A', 12)  # Date
        worksheet.set_column('B:C', 8)   # Class and Division
        worksheet.set_column('D:D', 10)  # Roll No
        worksheet.set_column('E:E', 15)  # Admission No
        worksheet.set_column('F:F', 25)  # Name
        worksheet.set_column('G:H', 8)   # FN and AN

        # Write headers
        headers = ['Date', 'Class', 'Division', 'Roll No', 'Admission No', 'Name', 'FN', 'AN']
        for col, header in enumerate(headers):
            worksheet.write(0, col, header, header_format)

        # Write student data
        for row, student in enumerate(students, start=1):
            worksheet.write(row, 0, date, cell_format)
            worksheet.write(row, 1, class_number, cell_format)
            worksheet.write(row, 2, division, cell_format)
            worksheet.write(row, 3, row, cell_format)  # Roll No (assuming it's the same as the row number)
            worksheet.write(row, 4, student['adm_no'], cell_format)
            worksheet.write(row, 5, student['name'], cell_format)
            worksheet.write(row, 6, '', cell_format)  # FN column left blank
            worksheet.write(row, 7, '', cell_format)  # AN column left blank

        workbook.close()

        # Prepare the response
        output.seek(0)
        return send_file(
            output,
            as_attachment=True,
            download_name=f'attendance_template_{date}_{class_number}_{division}.xlsx',
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )

    except Exception as e:
        app.logger.error(f"Error generating attendance template: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while generating the template.'})




@teacher_bp.route('/generate_consolidated_attendance/<int:class_number>/<string:division>')
def generate_consolidated_attendance(class_number, division):
    try:
        # Find the current academic year
        current_academic_year = db.academic_years.find_one({'is_current': True})
        if not current_academic_year:
            return jsonify({'success': False, 'message': 'No current academic year found.'})

        start_date = current_academic_year['start_date']
        end_date = current_academic_year['end_date']

        # Find the first date with attendance after the start date
        first_attendance = db.attendance.find_one({
            'class': str(class_number),
            'division': division,
            'date': {'$gte': start_date}
        }, sort=[('date', 1)])

        # Find the last date with attendance before or on the end date
        last_attendance = db.attendance.find_one({
            'class': str(class_number),
            'division': division,
            'date': {'$lte': end_date}
        }, sort=[('date', -1)])

        if not first_attendance or not last_attendance:
            return jsonify({'success': False, 'message': 'No attendance records found for the current academic year.'})

        actual_start_date = first_attendance['date']
        actual_end_date = last_attendance['date']

        # Query the database for attendance records within the actual date range
        attendance_records = db.attendance.find({
            'class': str(class_number),
            'division': division,
            'date': {'$gte': actual_start_date, '$lte': actual_end_date}
        })

        # Initialize a dictionary to store student attendance
        student_attendance = {}

        for record in attendance_records:
            student_id = record['student_id']
            if student_id not in student_attendance:
                student_attendance[student_id] = {
                    'name': record['name'],
                    'adm_no': record['adm_no'],
                    'present': 0,
                    'absent': 0,
                    'total': 0
                }
            
            student_attendance[student_id]['total'] += 1  # Count each day as 1
            if record['fn_status'] == 'X' or record['an_status'] == 'X':
                student_attendance[student_id]['present'] += 1
            elif record['fn_status'] == 'A' and record['an_status'] == 'A':
                student_attendance[student_id]['absent'] += 1
            else:
                student_attendance[student_id]['present'] += 1  # If either FN or AN is present, count as present

        # Calculate attendance percentage for each student
        result = []
        for student_id, data in student_attendance.items():
            attendance_percentage = (data['present'] / data['total']) * 100 if data['total'] > 0 else 0
            result.append({
                'adm_no': data['adm_no'],
                'name': data['name'],
                'present': data['present'],
                'absent': data['absent'],
                'total': data['total'],
                'attendance_percentage': round(attendance_percentage, 2)
            })

        # Sort the result by admission number
        result.sort(key=lambda x: str(x['adm_no']))

        if not result:
            return jsonify({'success': False, 'message': 'No attendance records found for the current academic year.'})

        # Convert actual_start_date and actual_end_date to string format
        actual_start_date_str = actual_start_date.strftime('%Y-%m-%d') if isinstance(actual_start_date, datetime) else str(actual_start_date)
        actual_end_date_str = actual_end_date.strftime('%Y-%m-%d') if isinstance(actual_end_date, datetime) else str(actual_end_date)

        return jsonify({
            'success': True, 
            'consolidated_attendance': result,
            'start_date': actual_start_date_str,
            'end_date': actual_end_date_str,
            'class': class_number,
            'division': division,
            'academic_year': current_academic_year['academic_year']
        })

    except Exception as e:
        app.logger.error(f"Error generating consolidated attendance: {str(e)}")
        import traceback
        error_traceback = traceback.format_exc()
        app.logger.error(f"Full traceback: {error_traceback}")
        return jsonify({
            'success': False, 
            'message': 'An error occurred while generating consolidated attendance.',
            'error_details': str(e),
            'traceback': error_traceback
        }), 500

@teacher_bp.route('/get_students_for_attendance', methods=['GET'])
def get_students_for_attendance():
    try:
        # Get the class and division from the request parameters
        class_name = request.args.get('class')
        division = request.args.get('division')
        
        if not class_name or not division:
            return jsonify({'success': False, 'message': 'Class and division are required.'})

        # Fetch students for the class and division
        students = db.student_data.find({
            'class': int(class_name),  # Convert class to integer
            'division': division,
            'status': 'Active'  # Only fetch active students
        }).sort('roll_no', 1)

        # Prepare the student data
        student_data = [{
            '_id': str(student['_id']),
            'admission_no': student['adm_no'],
            'roll_no': student['roll_no'],
            'name': student['name']
        } for student in students]

        if not student_data:
            return jsonify({'success': False, 'message': 'No active students found for this class and division.'})

        return jsonify({'success': True, 'students': student_data})

    except Exception as e:
        app.logger.error(f"Error fetching students for attendance: {str(e)}")
        return jsonify({'success': False, 'message': f'An error occurred while fetching students: {str(e)}'})

@teacher_bp.route('/save_attendance', methods=['POST'])
def save_attendance():
    try:
        data = request.json
        date = data.get('date')
        class_number = data.get('class')
        division = data.get('division')
        attendance_list = data.get('attendance')

        if not all([date, class_number, division, attendance_list]):
            return jsonify({'success': False, 'message': 'Missing required data'})

        # Check if attendance for this date, class, and division already exists
        existing_attendance = db.attendance.find_one({
            'date': date,
            'class': class_number,
            'division': division
        })
        
        if existing_attendance:
            return jsonify({'success': False, 'message': f'Attendance for date {date}, class {class_number}, and division {division} already exists'})

        # Check if all students have both FN and AN attendance marked
        student_attendance = {}
        for attendance in attendance_list:
            student_id = attendance['student_id']
            session = attendance['session']
            if student_id not in student_attendance:
                student_attendance[student_id] = {'FN': False, 'AN': False}
            student_attendance[student_id][session] = True

        incomplete_attendance = [student_id for student_id, sessions in student_attendance.items() if not (sessions['FN'] and sessions['AN'])]
        if incomplete_attendance:
            return jsonify({'success': False, 'message': f'Incomplete attendance for student IDs: {", ".join(incomplete_attendance)}. Please mark both FN and AN attendance for all students.'})

        inserted_count = 0
        for attendance in attendance_list:
            student_id = attendance['student_id']
            session = attendance['session']
            status = attendance['status']

            student = db.student_data.find_one({'_id': ObjectId(student_id), 'class': int(class_number), 'division': division})
            if not student:
                app.logger.warning(f"Student not found for student ID: {student_id}")
                continue  # Skip if student not found

            # Check if an attendance record already exists for this student
            existing_record = db.attendance.find_one({
                'date': date,
                'class': class_number,
                'division': division,
                'student_id': student_id
            })

            if existing_record:
                # Update existing record
                result = db.attendance.update_one(
                    {'_id': existing_record['_id']},
                    {'$set': {f'{session.lower()}_status': status, 'updated_at': datetime.now()}}
                )
                if result.modified_count > 0:
                    inserted_count += 1
            else:
                # Insert new record
                attendance_record = {
                    'date': date,
                    'class': class_number,
                    'division': division,
                    'student_id': student_id,
                    'adm_no': student['adm_no'],
                    'name': student['name'],
                    f'{session.lower()}_status': status,
                    'updated_at': datetime.now()
                }
                result = db.attendance.insert_one(attendance_record)
                if result.inserted_id:
                    inserted_count += 1

        if inserted_count > 0:
            return jsonify({'success': True, 'message': 'Attendance saved successfully', 'inserted_count': inserted_count})
        else:
            app.logger.error("No attendance records were inserted or updated")
            return jsonify({'success': False, 'message': 'No attendance records were inserted or updated'})

    except Exception as e:
        app.logger.error(f"Error saving attendance: {str(e)}")
        return jsonify({'success': False, 'message': f'Error saving attendance: {str(e)}'})



@teacher_bp.route('/get_attendance_for_edit', methods=['GET'])
def get_attendance_for_edit():
    try:
        date = request.args.get('date')
        class_number = request.args.get('class')
        division = request.args.get('division')

        if not date or not class_number or not division:
            return jsonify({'success': False, 'message': 'Missing required parameters'})

        # Convert date string to datetime object
        date_obj = datetime.strptime(date, '%Y-%m-%d').date()

        # Query the database for attendance records
        attendance_records = list(db.attendance.find({
            'date': date,
            'class': class_number,
            'division': division
        }))

        if not attendance_records:
            # Return success with empty attendance list and a message
            return jsonify({'success': True, 'attendance': [], 'message': 'No attendance records found for the selected date.'})

        # Prepare the response data
        attendance_data = []
        for record in attendance_records:
            attendance_data.append({
                'student_id': str(record['student_id']),
                'admission_no': record['adm_no'],
                'name': record['name'],
                'fn_status': record.get('fn_status', ''),  # Return actual status or empty string
                'an_status': record.get('an_status', '')   # Return actual status or empty string
            })

        return jsonify({'success': True, 'attendance': attendance_data})

    except Exception as e:
        app.logger.error(f"Error retrieving attendance for edit: {str(e)}")
        return jsonify({'success': False, 'message': f'Error retrieving attendance: {str(e)}'})
@teacher_bp.route('/save_edited_attendance', methods=['POST'])
def save_edited_attendance():
    try:
        data = request.json
        date = data.get('date')
        class_number = data.get('class')
        division = data.get('division')
        attendance_data = data.get('attendance')

        if not date or not class_number or not division or not attendance_data:
            return jsonify({'success': False, 'message': 'Missing required parameters'})

        # Convert date string to datetime object
        date_obj = datetime.strptime(date, '%Y-%m-%d').date()

        # Update attendance records in the database
        updated_count = 0
        no_change_count = 0
        for record in attendance_data:
            student_id = record.get('student_id')
            fn_status = record.get('fn_status')
            an_status = record.get('an_status')

            # Prepare update data
            update_data = {}
            if fn_status is not None:
                update_data['fn_status'] = fn_status
            if an_status is not None:
                update_data['an_status'] = an_status
            
            if update_data:
                update_data['updated_at'] = datetime.now().isoformat()

                # Update existing record
                result = db.attendance.update_one(
                    {
                        'date': date,
                        'class': class_number,
                        'division': division,
                        'student_id': student_id
                    },
                    {'$set': update_data}
                )

                if result.modified_count > 0:
                    updated_count += 1
                else:
                    no_change_count += 1
            else:
                no_change_count += 1

        if updated_count > 0:
            return jsonify({'success': True, 'message': f'{updated_count} attendance records updated successfully. {no_change_count} records were unchanged.'})
        else:
            app.logger.warning(f"No attendance records were updated. {no_change_count} records were unchanged.")
            return jsonify({'success': False, 'message': 'No attendance records were updated. Please check the data and try again.'})

    except Exception as e:
        app.logger.error(f"Error updating edited attendance: {str(e)}")
        return jsonify({'success': False, 'message': f'Error updating attendance: {str(e)}'})

from datetime import date

@teacher_bp.route('/new_assignment', methods=['GET', 'POST'])
def new_assignment():
    username = session.get('username')
    if not username:
        flash('Please log in as a teacher to access this page.', 'warning')
        return redirect(url_for('home.index'))

    # Fetch teacher data
    teacher = db.teacher_data.find_one({'email': username})
    if not teacher:
        flash('Teacher not found.', 'danger')
        return redirect(url_for('home.index'))

    # Check if teacher is a class teacher
    class_teacher_info = db.class_teacher.find_one({'teacher_email': username})
    is_class_teacher = bool(class_teacher_info)

    teacher_id = teacher['_id']
    
    # Fetch teacher's subjects and classes
    teacher_subjects = list(db.subject_teacher.find({'teacher_id': ObjectId(teacher_id)}))
    
    app.logger.info(f"Teacher subjects: {teacher_subjects}")

    if request.method == 'POST':
        subject_teacher_id = request.form['subject_id']
        app.logger.info(f"Selected subject_teacher_id: {subject_teacher_id}")

        due_date = datetime.strptime(request.form['due_date'], '%Y-%m-%d').date()
        if due_date < date.today():
            flash('Due date cannot be before the current date.', 'error')
            return redirect(url_for('teacher.new_assignment'))

        # Fetch the subject_teacher document for the selected subject
        subject_teacher = db.subject_teacher.find_one({'_id': ObjectId(subject_teacher_id)})
        app.logger.info(f"Subject teacher: {subject_teacher}")
        
        if not subject_teacher:
            flash('Invalid subject selected.', 'error')
            return redirect(url_for('teacher.new_assignment'))

        # Get current academic year
        current_academic_year = db.academic_years.find_one({'is_current': True})
        if not current_academic_year:
            flash('No active academic year found.', 'error')
            return redirect(url_for('teacher.new_assignment'))

        new_assignment = {
            'teacher_id': teacher_id,
            'subject_teacher_id': ObjectId(subject_teacher_id),
            'subject_id': subject_teacher['subject_id'],
            'class_name': subject_teacher['class_name'],
            'section': subject_teacher['section'],
            'title': request.form['title'],
            'description': request.form['description'],
            'due_date': datetime.combine(due_date, datetime.min.time()),
            'created_at': datetime.now(),
            'status': 'Open',
            'academic_year': current_academic_year['academic_year']
        }
        
        app.logger.info(f"New assignment data: {new_assignment}")
        
        result = db.assignments.insert_one(new_assignment)
        if result.inserted_id:
            flash('New assignment created successfully!', 'success')
            app.logger.info(f"Assignment created with ID: {result.inserted_id}")
        else:
            flash('Failed to create new assignment.', 'error')
            app.logger.error("Failed to create new assignment")
        
        return redirect(url_for('teacher.new_assignment'))

    # Fetch all assignments for this teacher
    assignments = list(db.assignments.find({'teacher_id': ObjectId(teacher_id)}))
    app.logger.info(f"Existing assignments: {assignments}")
    
    # Prepare assignments data with subject and class information
    assignments_data = []
    current_date = datetime.now().date()
    for assignment in assignments:
        subject_teacher = db.subject_teacher.find_one({'_id': assignment['subject_teacher_id']})
        if subject_teacher:
            # Check if the due date has passed
            if assignment['due_date'].date() < current_date:
                db.assignments.update_one({'_id': assignment['_id']}, {'$set': {'status': 'Closed'}})
                status = 'Closed'
            else:
                status = assignment.get('status', 'Open')

            assignment_info = {
                'id': str(assignment['_id']),
                'title': assignment['title'],
                'description': assignment['description'],
                'due_date': assignment['due_date'].strftime('%Y-%m-%d'),
                'subject_name': subject_teacher['subject_name'],
                'class_name': subject_teacher['class_name'],
                'section': subject_teacher['section'],
                'status': status,
                'can_edit': True  # Allow editing for all assignments
            }
            assignments_data.append(assignment_info)

    # For GET requests, render the new assignment form
    return render_template('teacher/new_assignment.html', 
                           assignments=assignments_data,
                           teacher_subjects=teacher_subjects,
                           teacher=teacher,
                           is_class_teacher=is_class_teacher,
                           class_info=class_teacher_info)



from bson import ObjectId

@teacher_bp.route('/edit_assignment/<assignment_id>', methods=['POST'])
def edit_assignment(assignment_id):
    try:
        # Convert string ID to ObjectId
        assignment_obj_id = ObjectId(assignment_id)
        
        assignment = db.assignments.find_one({'_id': assignment_obj_id})
        if not assignment:
            return jsonify({'success': False, 'message': 'Assignment not found'})

        # Update the assignment
        update_data = {
            'title': request.form['title'],
            'description': request.form['description'],
            'due_date': datetime.strptime(request.form['due_date'], '%Y-%m-%d'),
            'updated_at': datetime.now()
        }
        
        # Check if the new due date is in the future
        if update_data['due_date'].date() > datetime.now().date():
            update_data['status'] = 'Open'  # Reopen the assignment if the new due date is in the future
        else:
            update_data['status'] = 'Closed'
        
        result = db.assignments.update_one({'_id': assignment_obj_id}, {'$set': update_data})
        
        if result.modified_count > 0:
            return jsonify({'success': True, 'message': 'Assignment updated successfully'})
        elif result.matched_count > 0:
            return jsonify({'success': True, 'message': 'No changes were made to the assignment'})
        else:
            return jsonify({'success': False, 'message': 'Assignment not found or could not be updated'})
    except Exception as e:
        app.logger.error(f"Error updating assignment: {str(e)}")
        return jsonify({'success': False, 'message': f'An error occurred: {str(e)}'})



@teacher_bp.route('/delete_assignment/<assignment_id>', methods=['POST'])
def delete_assignment(assignment_id):
    try:
        assignment = db.assignments.find_one({'_id': ObjectId(assignment_id)})
        if not assignment:
            return jsonify({'success': False, 'message': 'Assignment not found'})

        # Check if the assignment is closed
        if assignment.get('status') == 'Closed':
            return jsonify({'success': False, 'message': 'Cannot delete a closed assignment'})

        result = db.assignments.delete_one({'_id': ObjectId(assignment_id)})
        if result.deleted_count > 0:
            return jsonify({'success': True, 'message': 'Assignment deleted successfully'})
        else:
            return jsonify({'success': False, 'message': 'Failed to delete the assignment'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@teacher_bp.route('/get_assignment/<assignment_id>', methods=['GET'])
def get_assignment(assignment_id):
    try:
        assignment = db.assignments.find_one({'_id': ObjectId(assignment_id)})
        if not assignment:
            return jsonify({'success': False, 'message': 'Assignment not found'})

        assignment_data = {
            'id': str(assignment['_id']),
            'subject_id': str(assignment['subject_id']),
            'title': assignment['title'],
            'description': assignment['description'],
            'due_date': assignment['due_date'].strftime('%Y-%m-%d'),
        }

        return jsonify({'success': True, 'assignment': assignment_data})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@teacher_bp.route('/assignment_valuation', methods=['GET', 'POST'])
def assignment_valuation():
    username = session.get('username')
    if not username:
        flash('Please log in as a teacher to access this page.', 'warning')
        return redirect(url_for('home.index'))

    teacher = db.teacher_data.find_one({'email': username})
    if not teacher:
        flash('Teacher not found.', 'danger')
        return redirect(url_for('home.index'))

    # Get class information for this teacher
    class_teacher_info = db.class_teacher.find_one({'teacher_email': username})
    is_class_teacher = bool(class_teacher_info)

    teacher_id = teacher['_id']

    # Fetch teacher's subjects
    teacher_subjects = list(db.subject_teacher.find({'teacher_id': ObjectId(teacher_id)}))

    # Add subject_id to each subject in teacher_subjects
    for subject in teacher_subjects:
        subject['subject_id'] = str(subject['_id'])

    if request.method == 'POST':
        try:
            # Check if it's an AJAX request
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                # Process the form data
                assignment_id = request.form.get('assignment_id')
                
                # Get all the marks from the form
                marks_data = {}
                for key, value in request.form.items():
                    if key.startswith('mark_'):
                        student_id = key.replace('mark_', '')
                        try:
                            mark = float(value) if value else None
                            marks_data[student_id] = mark
                        except ValueError:
                            return jsonify({
                                'status': 'error',
                                'message': f'Invalid mark value for student {student_id}'
                            })

                # Update marks in database
                for student_id, mark in marks_data.items():
                    db.submissions.update_one(
                        {'assignment_id': ObjectId(assignment_id), 'student_id': ObjectId(student_id)},
                        {'$set': {'mark': mark, 'updated_at': datetime.now()}}
                    )

                return jsonify({
                    'status': 'success',
                    'message': 'Marks saved successfully'
                })
            
            # For non-AJAX requests, handle normally
            flash('Marks saved successfully', 'success')
            return redirect(url_for('teacher.assignment_valuation'))

        except Exception as e:
            app.logger.error(f"Error saving marks: {str(e)}")
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({
                    'status': 'error',
                    'message': f'An error occurred: {str(e)}'
                })
            flash('An error occurred while saving marks', 'error')
            return redirect(url_for('teacher.assignment_valuation'))

    selected_subject_id = request.args.get('subject_id')
    selected_assignment_id = request.args.get('assignment_id')

    assignments = []
    students = []
    selected_assignment = None

    if selected_subject_id:
        assignments = list(db.assignments.find({'subject_teacher_id': ObjectId(selected_subject_id)}))

    if selected_assignment_id:
        selected_assignment = db.assignments.find_one({'_id': ObjectId(selected_assignment_id)})
        if selected_assignment:
            subject_teacher = next((st for st in teacher_subjects if str(st['_id']) == str(selected_assignment['subject_teacher_id'])), None)
            if subject_teacher:
                class_name_parts = subject_teacher['class_name'].split()
                class_number = class_name_parts[0]
                division = class_name_parts[1] if len(class_name_parts) > 1 else subject_teacher['section']

                students = list(db.student_data.find({
                    'class': int(class_number),
                    'division': division
                }))
                
                submissions = list(db.submissions.find({'assignment_id': ObjectId(selected_assignment_id)}))
                submission_dict = {str(sub['student_id']): sub for sub in submissions}

                for student in students:
                    student_id_str = str(student['_id'])
                    if student_id_str in submission_dict:
                        student['submitted'] = True
                        student['submission_id'] = str(submission_dict[student_id_str]['_id'])
                        student['mark'] = submission_dict[student_id_str].get('mark')
                    else:
                        student['submitted'] = False
                        student['mark'] = None

    return render_template('teacher/assignment_valuation.html',
                           teacher=teacher,
                           teacher_subjects=teacher_subjects,
                           assignments=assignments,
                           students=students,
                           selected_subject_id=selected_subject_id,
                           selected_assignment_id=selected_assignment_id,
                           selected_assignment=selected_assignment,
                           is_class_teacher=is_class_teacher,
                           class_info=class_teacher_info)


import os
from flask import send_file

@teacher_bp.route('/view_submission/<submission_id>')
def view_submission(submission_id):
    if 'username' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
        
    try:
        # Find the submission
        submission = db.submissions.find_one({'_id': ObjectId(submission_id)})
        if not submission:
            return jsonify({'error': 'Submission not found'}), 404

        # Get the assignment details
        assignment = db.assignments.find_one({'_id': submission['assignment_id']})
        if not assignment:
            return jsonify({'error': 'Assignment not found'}), 404

        # Get student details
        student = db.student_data.find_one({'_id': submission['student_id']})
        if not student:
            return jsonify({'error': 'Student not found'}), 404

        # Render the submission details template
        return render_template('teacher/submission_view_partial.html',
                            submission=submission,
                            assignment=assignment,
                            student=student)

    except Exception as e:
        return jsonify({'error': str(e)}), 500

from flask import jsonify, redirect, url_for

@teacher_bp.route('/save_marks', methods=['POST'])
def save_marks():
    try:
        assignment_id = request.form.get('assignment_id')
        if not assignment_id:
            flash('Assignment ID is required', 'error')
            return redirect(url_for('teacher.assignment_valuation'))

        updated_count = 0
        for key, value in request.form.items():
            if key.startswith('mark_'):
                student_id = key.split('_')[1]
                mark = int(value) if value else None
                if mark is not None:
                    result = db.submissions.update_one(
                        {'assignment_id': ObjectId(assignment_id), 'student_id': ObjectId(student_id)},
                        {'$set': {'mark': mark}},
                        upsert=True
                    )
                    updated_count += result.modified_count + result.upserted_count

        if updated_count > 0:
            flash(f'Marks updated successfully for {updated_count} student(s)!', 'success')
        else:
            flash('No marks were updated. Please check your input.', 'warning')

        return redirect(url_for('teacher.assignment_valuation', assignment_id=assignment_id))

    except Exception as e:
        app.logger.error(f"Error in save_marks: {str(e)}")
        app.logger.error(traceback.format_exc())
        flash(f'Error saving marks: {str(e)}', 'error')
        return redirect(url_for('teacher.assignment_valuation'))
import traceback
from flask import jsonify, request, current_app as app
from bson import ObjectId

@teacher_bp.route('/get_assignments', methods=['GET'])
def get_assignments():
    try:
        subject_id = request.args.get('subject_id')
        app.logger.info(f"Fetching assignments for subject_id: {subject_id}")
        
        if not subject_id:
            app.logger.error("No subject_id provided")
            return jsonify({'error': 'No subject_id provided'}), 400
        
        try:
            subject_id_obj = ObjectId(subject_id)
        except:
            app.logger.error(f"Invalid subject_id format: {subject_id}")
            return jsonify({'error': 'Invalid subject_id format'}), 400
        
        assignments = list(db.assignments.find({'subject_id': subject_id_obj}))
        app.logger.info(f"Found {len(assignments)} assignments")
        
        formatted_assignments = []
        for assignment in assignments:
            formatted_assignment = {
                '_id': str(assignment['_id']),
                'title': assignment.get('title', 'No Title'),
                'due_date': assignment['due_date'].strftime('%Y-%m-%d') if 'due_date' in assignment else 'No Due Date'
            }
            formatted_assignments.append(formatted_assignment)
        
        return jsonify({'assignments': formatted_assignments})
    except Exception as e:
        app.logger.error(f"Error in get_assignments: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'error': str(e), 'traceback': traceback.format_exc()}), 500
@teacher_bp.route('/get_students_for_assignment', methods=['GET'])
def get_students_for_assignment():
    try:
        assignment_id = request.args.get('assignment_id')
        app.logger.info(f"Fetching students for assignment_id: {assignment_id}")
        
        assignment = db.assignments.find_one({'_id': ObjectId(assignment_id)})
        if not assignment:
            app.logger.warning(f"Assignment not found for id: {assignment_id}")
            return jsonify({'error': 'Assignment not found'}), 404

        subject_teacher = db.subject_teacher.find_one({'subject_id': assignment['subject_id']})
        if not subject_teacher:
            app.logger.warning(f"Subject teacher not found for subject_id: {assignment['subject_id']}")
            return jsonify({'error': 'Subject teacher not found'}), 404

        app.logger.info(f"Subject teacher found: {subject_teacher}")

        class_name_parts = subject_teacher['class_name'].split()
        class_number = class_name_parts[0]
        division = class_name_parts[1] if len(class_name_parts) > 1 else subject_teacher['section']

        app.logger.info(f"Fetching students for class: {class_number}, division: {division}")

        students = list(db.student_data.find({
            'class': int(class_number),
            'division': division
        }))

        app.logger.info(f"Found {len(students)} students")

        submissions = list(db.submissions.find({'assignment_id': ObjectId(assignment_id)}))
        submission_dict = {str(sub['student_id']): sub for sub in submissions}

        for student in students:
            student['_id'] = str(student['_id'])
            student_id_str = student['_id']
            if student_id_str in submission_dict:
                student['submitted'] = True
                student['submission_id'] = str(submission_dict[student_id_str]['_id'])
                student['mark'] = submission_dict[student_id_str].get('mark')
            else:
                student['submitted'] = False
                student['mark'] = None

        return jsonify({'students': students})
    except Exception as e:
        app.logger.error(f"Error in get_students_for_assignment: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({'error': str(e), 'traceback': traceback.format_exc()}), 500

from datetime import datetime, timedelta

@teacher_bp.route('/get_attendance_summary', methods=['GET'])
def get_attendance_summary():
    try:
        class_number = request.args.get('class')
        division = request.args.get('division')

        if not all([class_number, division]):
            return jsonify({'success': False, 'message': 'Missing required parameters'})

        # Get the start date of the current month
        today = datetime.now()
        start_date = today.replace(day=1)
        
        # Query for attendance records
        attendance_records = db.attendance.find({
            'class': class_number,
            'division': division,
            'date': {'$gte': start_date.strftime('%Y-%m-%d'), '$lte': today.strftime('%Y-%m-%d')}
        }).sort('date', 1)

        # Prepare the summary
        summary = []
        date_set = set()
        for record in attendance_records:
            date = record['date']
            if date not in date_set:
                date_set.add(date)
                summary.append({
                    'date': date,
                    'status': 'Marked'
                })

        # Add missing dates as 'Not Marked'
        all_dates = [start_date + timedelta(days=x) for x in range((today - start_date).days + 1)]
        for date in all_dates:
            date_str = date.strftime('%Y-%m-%d')
            if date_str not in date_set:
                summary.append({
                    'date': date_str,
                    'status': 'Not Marked'
                })

        # Sort the summary by date
        summary.sort(key=lambda x: x['date'])

        return jsonify({'success': True, 'summary': summary})

    except Exception as e:
        app.logger.error(f"Error fetching attendance summary: {str(e)}")
        return jsonify({'success': False, 'message': f'Error fetching attendance summary: {str(e)}'})
from bson import ObjectId

from bson import ObjectId

@teacher_bp.route('/exam_valuation', methods=['GET'])
def exam_valuation():
    teacher_email = session.get('username')
    teacher = db.teacher_data.find_one({'email': teacher_email})
    if not teacher:
        flash('Teacher not found.', 'error')
        return redirect(url_for('teacher.teacher_index'))

    # Get class information for this teacher
    class_teacher_info = db.class_teacher.find_one({'teacher_email': teacher_email})
    is_class_teacher = bool(class_teacher_info)

    teacher_id = teacher['_id']
    teacher_subjects = list(db.subject_teacher.find({'teacher_id': teacher_id}))
    
    assigned_exams = db.assigned_exams.find({'status': 'Active'})
    applicable_exams = []
    applicable_subjects = []

    for exam in assigned_exams:
        is_applicable = False
        applicable_subjects_for_exam = []
        
        if exam['applicability'] == 'all_classes':
            is_applicable = True
            applicable_subjects_for_exam = teacher_subjects
        elif exam['applicability'] == 'selected_classes':
            for subject in teacher_subjects:
                class_number = int(subject['class_name'].split()[0])
                if class_number in exam['classes']:
                    is_applicable = True
                    applicable_subjects_for_exam.append(subject)
        elif exam['applicability'] == 'selected_sections':
            for subject in teacher_subjects:
                if subject['section'] in exam.get('sections', []):
                    is_applicable = True
                    applicable_subjects_for_exam.append(subject)
        
        if is_applicable:
            exam_category = db.exam_categories.find_one({'_id': exam['exam_category_id']})
            exam['category_name'] = exam_category['name'] if exam_category else 'Unknown'
            
            marks_uploaded = db.exam_marks.find_one({
                'assigned_exam_id': exam['_id'],
                'uploaded_by': teacher_id
            })
            exam['status'] = 'Uploaded' if marks_uploaded else 'Not uploaded yet'
            
            # Convert ObjectId to string for JSON serialization
            exam['_id'] = str(exam['_id'])
            exam['exam_category_id'] = str(exam['exam_category_id'])
            
            # Include applicable subjects for this exam
            exam['applicable_subjects'] = [
                {
                    '_id': str(subject['_id']),
                    'subject_name': subject['subject_name'],
                    'class_name': subject['class_name']
                }
                for subject in applicable_subjects_for_exam
            ]
            
            applicable_exams.append(exam)
            applicable_subjects.extend(applicable_subjects_for_exam)

    # Remove duplicates from applicable_subjects
    applicable_subjects = [dict(t) for t in {tuple(d.items()) for d in applicable_subjects}]

    return render_template('teacher/exam_valuation.html', 
                           teacher=teacher,
                           applicable_exams=applicable_exams,
                           teacher_subjects=applicable_subjects,
                           teacher_id=str(teacher_id),
                           is_class_teacher=is_class_teacher,
                           class_info=class_teacher_info)

from flask import send_file, jsonify, request
from bson import ObjectId
import pandas as pd
import io
import xlsxwriter

@teacher_bp.route('/generate_marks_template')
def generate_marks_template():
    try:
        exam_id = request.args.get('exam_id')
        exam_category = request.args.get('exam_category')
        total_marks = request.args.get('total_marks')
        subject_name = request.args.get('subject_name')
        class_number = request.args.get('class_number')
        division = request.args.get('division')

        app.logger.info(f"Generating template for: exam_id={exam_id}, exam_category={exam_category}, total_marks={total_marks}, subject_name={subject_name}, class_number={class_number}, division={division}")

        if not all([exam_id, exam_category, total_marks, subject_name, class_number, division]):
            return jsonify({'success': False, 'message': 'Missing required parameters'}), 400

        # Get students for the class and division
        students = list(db.student_data.find({
            'class': int(class_number),
            'division': division,
            'status': 'Active'
        }).sort('roll_no', 1))

        app.logger.info(f"Found {len(students)} students for Class {class_number} {division}")

        # Create Excel file
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output)
        worksheet = workbook.add_worksheet()

        # Formats
        title_format = workbook.add_format({
            'bold': True, 'font_size': 18, 'align': 'center', 'valign': 'vcenter',
            'font_color': '#1F497D', 'border': 0
        })
        subtitle_format = workbook.add_format({
            'bold': True, 'font_size': 14, 'align': 'center', 'valign': 'vcenter',
            'font_color': '#1F497D', 'border': 0
        })
        header_format = workbook.add_format({
            'bold': True, 'font_size': 11, 'align': 'center', 'valign': 'vcenter',
            'bg_color': '#C5D9F1', 'border': 1, 'border_color': '#8DB4E2'
        })
        info_label_format = workbook.add_format({
            'bold': True, 'font_size': 11, 'align': 'right', 'valign': 'vcenter',
            'font_color': '#1F497D'
        })
        info_value_format = workbook.add_format({
            'font_size': 11, 'align': 'left', 'valign': 'vcenter'
        })
        cell_format = workbook.add_format({
            'font_size': 11, 'align': 'center', 'valign': 'vcenter', 'border': 1,
            'border_color': '#8DB4E2'
        })
        date_format = workbook.add_format({
            'font_size': 11, 'align': 'left', 'valign': 'vcenter', 'num_format': 'dd/mm/yyyy'
        })

        # Title and Subtitle
        worksheet.merge_range('A1:E1', f'{exam_category} - Class {class_number} {division}', title_format)
        worksheet.merge_range('A2:E2', f'Subject: {subject_name}', subtitle_format)

        # Exam Information
        worksheet.write('A4', 'Total Marks:', info_label_format)
        worksheet.write('B4', total_marks, info_value_format)
        worksheet.write('D4', 'Date:', info_label_format)
        
        # Write current date
        current_date = datetime.now()
        worksheet.write_datetime('E4', current_date, date_format)

        # Table headers
        worksheet.write('A6', 'Sl. No.', header_format)
        worksheet.write('B6', 'Admission No', header_format)
        worksheet.write('C6', 'Student Name', header_format)
        worksheet.write('D6', 'Marks Obtained', header_format)
        worksheet.write('E6', 'Remarks', header_format)

        # Write student data
        for index, student in enumerate(students, start=1):
            row = index + 6
            worksheet.write(f'A{row}', index, cell_format)
            worksheet.write(f'B{row}', student['adm_no'], cell_format)
            worksheet.write(f'C{row}', student['name'], cell_format)
            worksheet.write(f'D{row}', '', cell_format)
            worksheet.write(f'E{row}', '', cell_format)

        # Adjust column widths
        worksheet.set_column('A:A', 8)
        worksheet.set_column('B:B', 15)
        worksheet.set_column('C:C', 30)
        worksheet.set_column('D:D', 15)
        worksheet.set_column('E:E', 20)

        # Add borders to the entire table
        worksheet.conditional_format(f'A6:E{6+len(students)}', {'type': 'no_blanks', 'format': cell_format})

        # Freeze panes
        worksheet.freeze_panes(6, 0)

        workbook.close()
        output.seek(0)

        filename = f'{exam_category}_Class{class_number}{division}_{subject_name}_Marks_Template.xlsx'
        app.logger.info(f"Sending file: {filename}")

        return send_file(
            output,
            as_attachment=True,
            download_name=filename,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )

    except Exception as e:
        app.logger.error(f"Error generating marks template: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500


from flask import request, jsonify, current_app as app
from werkzeug.utils import secure_filename
import pandas as pd
from bson import ObjectId
from datetime import datetime

@teacher_bp.route('/upload_exam_marks', methods=['POST'])
def upload_exam_marks():
    try:
        if 'marksFile' not in request.files:
            return jsonify({'success': False, 'message': 'No file uploaded'}), 400
        
        file = request.files['marksFile']
        if file.filename == '':
            return jsonify({'success': False, 'message': 'Empty file selected'}), 400
        
        exam_id = request.form.get('exam_id')
        subject_id = request.form.get('subject_id')
        teacher_id = request.form.get('teacher_id')
        total_marks = request.form.get('total_marks')
        
        if not all([exam_id, subject_id, teacher_id, total_marks]):
            return jsonify({'success': False, 'message': 'Missing required form data'}), 400

        try:
            total_marks = float(total_marks)
        except ValueError:
            return jsonify({'success': False, 'message': 'Invalid total marks value'}), 400

        # Get subject details to extract class and division
        subject = db.subject_teacher.find_one({'_id': ObjectId(subject_id)})
        if not subject:
            return jsonify({'success': False, 'message': 'Subject not found'}), 400
            
        subject_name = subject['subject_name']
        class_parts = subject['class_name'].split()
        class_number = int(class_parts[0])
        division = class_parts[1] if len(class_parts) > 1 else subject['section']

        if file and allowed_file(file.filename):
            app.logger.info(f"Processing marks file: {file.filename}")
            
            try:
                # Read Excel file with header row specification
                df = pd.read_excel(file, skiprows=5)  # Skip the first 5 rows to get to actual data
                
                # Rename columns to match expected format
                df.columns = ['Sl No', 'Admission No', 'Name', 'Marks Obtained', 'Remarks']
                
                # Remove any rows where all values are NaN
                df = df.dropna(how='all')
                
                # Remove rows where 'Admission No' or 'Marks Obtained' is NaN
                df = df.dropna(subset=['Admission No', 'Marks Obtained'])
                
                app.logger.info(f"Processed dataframe:\n{df.head()}")
            except Exception as e:
                return jsonify({
                    'success': False, 
                    'message': f'Error reading Excel file: {str(e)}'
                }), 400

            marks_data = []
            skipped_data = []
            errors = []
            validation_errors = []

            # Process each row
            for index, row in df.iterrows():
                try:
                    # Extract data from the row
                    adm_no = str(int(row['Admission No'])) if not pd.isna(row['Admission No']) else None
                    marks_obtained = row['Marks Obtained']
                    remarks = str(row['Remarks']).strip() if not pd.isna(row['Remarks']) else ''

                    # Skip rows with missing required data
                    if pd.isna(adm_no) or pd.isna(marks_obtained):
                        validation_errors.append(f"Row {index + 1}: Missing admission number or marks")
                        continue

                    # Validate marks
                    try:
                        marks_obtained = float(marks_obtained)
                        if marks_obtained < 0:
                            validation_errors.append(f"Row {index + 1}: Negative marks not allowed for student {adm_no}")
                            continue
                        if marks_obtained > total_marks:
                            validation_errors.append(
                                f"Row {index + 1}: Marks ({marks_obtained}) exceed total marks ({total_marks}) for student {adm_no}")
                            continue
                    except ValueError:
                        validation_errors.append(f"Row {index + 1}: Invalid marks format for student {adm_no}")
                        continue

                    # Validate student
                    student = db.student_data.find_one({
                        'adm_no': adm_no,
                        'class': class_number,
                        'division': division,
                        'status': 'Active'
                    })

                    if not student:
                        validation_errors.append(
                            f"Row {index + 1}: Student {adm_no} not found in class {class_number} {division}")
                        continue

                    # Check for existing marks
                    existing_marks = db.exam_marks.find_one({
                        'assigned_exam_id': ObjectId(exam_id),
                        'subject_id': ObjectId(subject_id),
                        'student_id': student['_id']
                    })

                    if existing_marks:
                        skipped_data.append(f"Marks already exist for student {adm_no}")
                        continue

                    # Add valid marks data
                    marks_data.append({
                        'assigned_exam_id': ObjectId(exam_id),
                        'subject_id': ObjectId(subject_id),
                        'subject_name': subject_name,
                        'student_id': student['_id'],
                        'marks': marks_obtained,
                        'remarks': remarks,
                        'uploaded_by': ObjectId(teacher_id),
                        'uploaded_at': datetime.now(),
                        'class': class_number,
                        'division': division
                    })

                except Exception as e:
                    errors.append(f"Error processing row {index + 1}: {str(e)}")
                    continue

            # Handle results
            if validation_errors:
                return jsonify({
                    'success': False,
                    'message': 'Validation errors found in the uploaded file',
                    'validation_errors': validation_errors,
                    'skipped': skipped_data,
                    'errors': errors
                }), 400

            if not marks_data:
                return jsonify({
                    'success': False,
                    'message': 'No valid marks data found in the file',
                    'validation_errors': validation_errors,
                    'skipped': skipped_data,
                    'errors': errors
                }), 400

            # Insert valid marks
            try:
                result = db.exam_marks.insert_many(marks_data)
                inserted_count = len(result.inserted_ids)
                
                return jsonify({
                    'success': True,
                    'message': f'Successfully uploaded marks for {inserted_count} students',
                    'inserted': inserted_count,
                    'skipped': len(skipped_data),
                    'errors': errors
                }), 200

            except Exception as e:
                return jsonify({
                    'success': False,
                    'message': f'Database error: {str(e)}',
                    'errors': [str(e)]
                }), 500

        else:
            return jsonify({
                'success': False,
                'message': 'Invalid file type. Please upload an Excel file.'
            }), 400

    except Exception as e:
        app.logger.error(f"Error in upload_exam_marks: {str(e)}")
        app.logger.error(traceback.format_exc())
        return jsonify({
            'success': False,
            'message': 'An unexpected error occurred',
            'error': str(e)
        }), 500

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in {'xlsx', 'xls'}

@teacher_bp.route('/download_student_data/<subject_id>', methods=['GET'])
def download_student_data(subject_id):
    try:
        # Fetch student data for the given subject_id
        students = list(db.student_data.find({'subject_id': ObjectId(subject_id)}))
        
        # Create a CSV file in memory
        output = io.StringIO()
        writer = csv.writer(output)
        
        # Write CSV header
        writer.writerow(['Name', 'Admission Number', 'Class', 'Division', 'Status'])
        
        # Write student data
        for student in students:
            writer.writerow([student['name'], student['adm_no'], student['class'], student['division'], student['status']])
        
        output.seek(0)
        
        # Send the CSV file as a response
        return send_file(io.BytesIO(output.getvalue().encode()), mimetype='text/csv', as_attachment=True, attachment_filename='student_data.csv')
    
    except Exception as e:
        app.logger.error(f"Error downloading student data: {str(e)}")
        return jsonify({'success': False, 'message': 'Error downloading student data'}), 500
        
@teacher_bp.route('/get_attendance_events', methods=['GET'])
def get_attendance_events():
    try:
        start_date = request.args.get('start')
        end_date = request.args.get('end')
        class_number = request.args.get('class')
        division = request.args.get('division')

        # Convert string dates to datetime objects
        start_date = datetime.strptime(start_date, '%Y-%m-%d')
        end_date = datetime.strptime(end_date, '%Y-%m-%d')

        # Query MongoDB for attendance records within the date range
        attendance_records = db.attendance.find({
            'date': {'$gte': start_date, '$lte': end_date},
            'class': class_number,
            'division': division
        })
     
        events = []
        for record in attendance_records:
            present_count = sum(1 for status in record['attendance_data'] if status['status'] == 'Present')
            absent_count = sum(1 for status in record['attendance_data'] if status['status'] == 'Absent')
            total_count = present_count + absent_count
            attendance_percentage = (present_count / total_count) * 100 if total_count > 0 else 0

            if attendance_percentage >= 90:
                color = 'green'
            elif attendance_percentage >= 75:
                color = 'yellow'
            else:
                color = 'red'

            events.append({
                'title': f'Present: {present_count}, Absent: {absent_count}',
                'date': record['date'].strftime('%Y-%m-%d'),
                'color': color
            })

        return jsonify({'success': True, 'events': events})

    except Exception as e:
        app.logger.error(f"Error fetching attendance events: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500
    
from bson import ObjectId
from flask import jsonify
from datetime import datetime

@teacher_bp.route('/get_teacher_notifications')
def get_teacher_notifications():
    if session.get('username') and session.get('role') == 'teacher':
        teacher = db.teacher_data.find_one({'email': session.get('username')})
        teacher_id = teacher['_id']
        
        # Get class information for this teacher
        class_teacher_info = db.class_teacher.find_one({'teacher_email': session.get('username')})
        
        # Get all classes associated with this teacher
        teacher_classes = list(db.class_data.find({'class_teacher_email': session.get('username')}))
        teacher_class_ids = [str(class_info['_id']) for class_info in teacher_classes]

        # Check if we should return all notifications or only unread ones
        show_all = request.args.get('show_all', 'false').lower() == 'true'

        # Get all relevant notifications
        notifications_query = {
            '$and': [
                {'status': True},
                {'$or': [
                    {'applicability': 'all'},
                    {'applicability': 'teachers'},
                    {'$and': [
                        {'applicability': 'class_specific'},
                        {'class_ids': {'$in': teacher_class_ids}}
                    ]}
                ]}
            ]
        }

        if not show_all:
            # Add condition to fetch only unread notifications
            notifications_query['$and'].append({
                '_id': {'$nin': [ObjectId(n['notification_id']) for n in db.teacher_notifications.find({'teacher_id': teacher_id, 'read': True})]}
            })

        notifications = list(db.notifications.find(notifications_query).sort('created_at', -1))

        for notification in notifications:
            notification['_id'] = str(notification['_id'])
            notification['created_at'] = notification['created_at'].strftime('%Y-%m-%d %H:%M:%S')
            
            # Check if the notification has been read by this teacher
            read_status = db.teacher_notifications.find_one({
                'teacher_id': teacher_id,
                'notification_id': notification['_id']
            })
            notification['read'] = bool(read_status and read_status.get('read', False))

            if 'class_ids' in notification:
                notification['class_ids'] = [str(class_id) for class_id in notification['class_ids']]

        return jsonify({'notifications': notifications})
    else:
        return jsonify({'error': 'Unauthorized'}), 401


@teacher_bp.route('/teacher_notifications')
def teacher_notifications():
    username = session.get('username')
    if not username:
        flash('Please log in to view notifications.', 'warning')
        return redirect(url_for('home.index'))

    teacher = db.teacher_data.find_one({'email': username})
    
    if not teacher:
        flash('Teacher not found', 'error')
        return redirect(url_for('teacher.teacher_index'))

    # Get class information for this teacher
    class_teacher_info = db.class_teacher.find_one({'teacher_email': username})
    is_class_teacher = bool(class_teacher_info)

    # Get all classes associated with this teacher
    teacher_classes = list(db.class_data.find({'class_teacher_email': username}))
    teacher_class_ids = [str(class_info['_id']) for class_info in teacher_classes]

    # Pagination
    page = request.args.get('page', 1, type=int)
    per_page = 6

    # Fetch all active notifications with pagination
    notifications_query = {
        '$or': [
            {'applicability': 'all'},
            {'applicability': 'teachers'},
            {'applicability': 'all_students'},
            {
                'applicability': 'class_specific',
                'class_ids': {'$in': teacher_class_ids}
            }
        ],
        'status': True  # Only include active notifications
    }

    notifications_cursor = db.notifications.find(notifications_query).sort('created_at', -1).skip((page - 1) * per_page).limit(per_page)

    notifications = list(notifications_cursor)

    # Count total notifications for pagination
    total_notifications = db.notifications.count_documents(notifications_query)

    total_pages = (total_notifications + per_page - 1) // per_page

    # Add timestamp if missing
    for notification in notifications:
        if 'created_at' not in notification:
            notification['created_at'] = datetime.now()

    return render_template('teacher/teacher_notifications.html', 
                           notifications=notifications,
                           teacher=teacher, 
                           is_class_teacher=is_class_teacher,
                           class_info=class_teacher_info,
                           page=page,
                           total_pages=total_pages)


@teacher_bp.route('/mark_teacher_notifications_as_read', methods=['POST'])
def mark_teacher_notifications_as_read():
    if session.get('username') and session.get('role') == 'teacher':
        teacher = db.teacher_data.find_one({'email': session.get('username')})
        teacher_id = teacher['_id']
        
        # Get all classes associated with this teacher
        teacher_classes = list(db.class_data.find({'class_teacher_email': session.get('username')}))
        teacher_class_ids = [str(class_info['_id']) for class_info in teacher_classes]

        # Get all relevant notifications
        notifications = db.notifications.find({
            '$and': [
                {'status': True},
                {'$or': [
                    {'applicability': 'all'},
                    {'applicability': 'teachers'},
                    {'$and': [
                        {'applicability': 'class_specific'},
                        {'class_ids': {'$in': teacher_class_ids}}
                    ]}
                ]}
            ]
        })

        # Mark notifications as read for this teacher
        for notification in notifications:
            db.teacher_notifications.update_one(
                {'teacher_id': teacher_id, 'notification_id': str(notification['_id'])},
                {'$set': {'read': True}},
                upsert=True
            )

        return jsonify({'success': True})
    else:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    

@teacher_bp.route('/class_schedule')
def teacher_class_schedule():
    username = session.get('username')
    teacher = db.teacher_data.find_one({'email': username})
    
    # Get class information for this teacher
    class_teacher_info = db.class_teacher.find_one({'teacher_email': username})
    
    if not class_teacher_info:
        flash('You are not assigned to any class.', 'warning')
        return redirect(url_for('teacher.teacher_index'))
    
    class_info = {
        'class': class_teacher_info['class'],
        'division': class_teacher_info['division']
    }
    
    # Set is_class_teacher to True since we've confirmed they are a class teacher
    is_class_teacher = True
    
    # Fetch the existing schedule
    schedule = db.class_schedules.find_one({
        'class_number': class_info['class'],
        'division': class_info['division']
    })
    
    return render_template('teacher/teacher_class_schedule.html', 
                           teacher=teacher,
                           class_info=class_info,
                           is_class_teacher=is_class_teacher,
                           existing_schedule=schedule['schedule'] if schedule else None)


@teacher_bp.route('/save_class_schedule', methods=['POST'])
def save_class_schedule():
    try:
        data = request.json
        class_number = data['class_number']
        division = data['division']
        schedule = data['schedule']
        teacher_name = data['teacher_name']
        teacher_email = data['teacher_email']

        # Update or insert the schedule
        result = db.class_schedules.update_one(
            {'class_number': class_number, 'division': division},
            {'$set': {
                'schedule': schedule,
                'teacher_name': teacher_name,
                'teacher_email': teacher_email
            }},
            upsert=True
        )

        return jsonify({'success': True, 'message': 'Schedule saved successfully'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@teacher_bp.route('/get_class_schedule', methods=['GET'])
def get_class_schedule():
    try:
        class_number = request.args.get('class_number')
        division = request.args.get('division')

        schedule = db.class_schedules.find_one({'class_number': class_number, 'division': division})

        if schedule:
            return jsonify({'success': True, 'schedule': schedule['schedule']})
        else:
            return jsonify({'success': False, 'message': 'No schedule found'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})
@teacher_bp.route('/leave_approval', methods=['GET'])  # Change to GET only
def leave_approval():
    username = session.get('username')
    if not username:
        flash('Please log in to access this page.', 'warning')
        return redirect(url_for('home.index'))

    teacher = db.teacher_data.find_one({'email': username})
    if not teacher:
        flash('Teacher not found.', 'danger')
        return redirect(url_for('home.index'))

    # Check if the teacher is a class teacher
    class_teacher_info = db.class_teacher.find_one({'teacher_email': username})
    if not class_teacher_info:
        flash('You are not authorized to approve leaves.', 'warning')
        return redirect(url_for('teacher.teacher_index'))

    class_number = class_teacher_info['class']
    division = class_teacher_info['division']

    # Fetch pending applications
    pending_query = {
        'class': int(class_number),
        'division': division,
        'status': 'Pending'
    }
    pending_applications = list(db.leave_applications.find(pending_query).sort('leave_date', -1))

    # Fetch ALL applications for history
    history_query = {
        'class': int(class_number),
        'division': division
    }
    history_applications = list(db.leave_applications.find(history_query).sort('leave_date', -1))

    # Process applications
    def enhance_applications(applications):
        enhanced = []
        for app in applications:
            try:
                enhanced_app = {
                    '_id': str(app['_id']),
                    'student_name': app.get('student_name', 'Unknown'),
                    'admission_no': app.get('adm_no', 'N/A'),
                    'leave_date': app['leave_date'].strftime('%Y-%m-%d'),
                    'leave_type': app['leave_type'],
                    'reason': app.get('reason', ''),
                    'status': app.get('status', 'Pending'),
                    'applied_on': app.get('applied_on', datetime.now()).strftime('%Y-%m-%d %H:%M'),
                    'reviewed_at': app.get('reviewed_at', '').strftime('%Y-%m-%d %H:%M') if app.get('reviewed_at') else '-',
                    'remarks': app.get('remarks', '-')
                }
                enhanced.append(enhanced_app)
            except Exception as e:
                print(f"Error processing application: {str(e)}")
                continue
        return enhanced

    pending_applications = enhance_applications(pending_applications)
    history_applications = enhance_applications(history_applications)

    return render_template('teacher/leave_approval.html',
                         teacher=teacher,
                         is_class_teacher=True,
                         class_info=class_teacher_info,
                         pending_applications=pending_applications,
                         history_applications=history_applications)

@teacher_bp.route('/process_leave', methods=['POST'])
def process_leave():
    if not session.get('username'):
        return jsonify({'success': False, 'message': 'Please log in to access this feature.'})

    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'message': 'No JSON data received'})

        leave_id = data.get('leave_id')
        action = data.get('action')
        remarks = data.get('remarks', '')

        print(f"Received request: leave_id={leave_id}, action={action}, remarks={remarks}")  # Debug log

        if not leave_id or action not in ['approve', 'reject']:
            return jsonify({
                'success': False,
                'message': 'Invalid request parameters.'
            })

        # Get teacher information
        teacher = db.teacher_data.find_one({'email': session.get('username')})
        if not teacher:
            return jsonify({
                'success': False,
                'message': 'Teacher not found.'
            })

        # Update leave application
        status = 'Approved' if action == 'approve' else 'Rejected'
        result = db.leave_applications.update_one(
            {'_id': ObjectId(leave_id)},
            {
                '$set': {
                    'status': status,
                    'reviewed_by': str(teacher['_id']),
                    'reviewed_at': datetime.now(),
                    'remarks': remarks
                }
            }
        )

        if result.modified_count > 0:
            # Create notification for the student
            student_info = db.leave_applications.find_one({'_id': ObjectId(leave_id)})
            if student_info:
                notification = {
                    'student_id': student_info.get('student_id'),
                    'title': f'Leave Request {status}',
                    'description': f'Your leave request for {student_info.get("leave_date").strftime("%Y-%m-%d")} has been {status.lower()}.',
                    'type': 'leave_status',
                    'status': 'unread',
                    'created_at': datetime.now()
                }
                db.student_notifications.insert_one(notification)

            return jsonify({
                'success': True,
                'message': f'Leave application {status.lower()} successfully.'
            })
        else:
            return jsonify({
                'success': False,
                'message': 'Failed to update leave application.'
            })

    except Exception as e:
        print(f"Error processing leave application: {str(e)}")  # Debug log
        return jsonify({
            'success': False,
            'message': f'An error occurred while processing the request: {str(e)}'
        })

@teacher_bp.route('/compose_mail')
def compose_mail():
    username = session.get('username')
    if not username:
        flash('Please log in to access this page.', 'warning')
        return redirect(url_for('home.index'))

    teacher = db.teacher_data.find_one({'email': username})
    if not teacher:
        flash('Teacher not found.', 'danger')
        return redirect(url_for('teacher.teacher_index'))

    # Get class information for this teacher
    class_teacher_info = db.class_teacher.find_one({'teacher_email': username})
    if not class_teacher_info:
        flash('You are not assigned to any class.', 'warning')
        return redirect(url_for('teacher.teacher_index'))

    # Fetch students for the class
    students = list(db.student_data.find({
        'class': int(class_teacher_info['class']),
        'division': class_teacher_info['division']
    }))

    return render_template('teacher/compose_mail.html',
                         teacher=teacher,
                         is_class_teacher=True,
                         class_info=class_teacher_info,
                         students=students)

@teacher_bp.route('/send_mail', methods=['POST'])
def send_mail():
    try:
        username = session.get('username')
        if not username:
            return jsonify({'success': False, 'message': 'Please log in to send mail'})

        # Get teacher information
        teacher = db.teacher_data.find_one({'email': username})
        if not teacher:
            return jsonify({'success': False, 'message': 'Teacher information not found'})

        # Handle recipients
        recipients = request.form.getlist('recipients[]')
        if not recipients:
            return jsonify({'success': False, 'message': 'Please select at least one recipient'})

        subject = request.form.get('subject')
        message = request.form.get('message')

        if not all([subject, message]):
            return jsonify({'success': False, 'message': 'Please fill all required fields'})

        # Handle file attachments
        attachments = []
        if 'attachments[]' in request.files:
            files = request.files.getlist('attachments[]')
            for file in files:
                if file and allowed_file(file.filename):
                    filename = secure_filename(file.filename)
                    file_path = os.path.join(current_app.config['UPLOAD_FOLDER'], 'mail_attachments', filename)
                    os.makedirs(os.path.dirname(file_path), exist_ok=True)
                    file.save(file_path)
                    attachments.append({
                        'filename': filename,
                        'path': file_path
                    })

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
                .signature {{
                    border-top: 1px solid #ddd;
                    margin-top: 20px;
                    padding-top: 20px;
                }}
            </style>
        </head>
        <body>
            <div class="email-container">
                <div class="message-content">
                    {message}
                </div>
                <div class="signature">
                    <p>Best Regards,<br>
                    {teacher['name']}<br>
                    Class Teacher<br>
                    Scholarch</p>
                </div>
            </div>
        </body>
        </html>
        """

        # Send email using Flask-Mail
        with mail.connect() as conn:
            msg = Message(
                subject=subject,
                sender="atpcreations07@gmail.com",  # Using your configured sender email
                recipients=recipients
            )
            msg.html = html_message

            # Attach files if any
            for attachment in attachments:
                with open(attachment['path'], 'rb') as f:
                    msg.attach(
                        attachment['filename'],
                        'application/octet-stream',
                        f.read()
                    )

            conn.send(msg)

        # Create mail entry for database
        mail_data = {
            'sender_email': username,
            'sender_name': teacher['name'],
            'recipients': recipients,
            'subject': subject,
            'message': message,
            'attachments': [{'filename': att['filename']} for att in attachments],
            'sent_date': datetime.now(),
            'status': 'sent'
        }

        # Insert into database
        result = db.teacher_mails.insert_one(mail_data)

        if result.inserted_id:
            # Create notifications for recipients
            notifications = []
            for recipient in recipients:
                student = db.student_data.find_one({'email': recipient})
                if student:
                    notifications.append({
                        'student_id': student['_id'],
                        'title': f'New Mail from {teacher["name"]}',
                        'description': f'You have received a new mail: {subject}',
                        'type': 'mail',
                        'status': 'unread',
                        'created_at': datetime.now()
                    })
            
            if notifications:
                db.student_notifications.insert_many(notifications)

            return jsonify({
                'success': True, 
                'message': f'Mail sent successfully to {len(recipients)} recipient(s)'
            })
        else:
            return jsonify({'success': False, 'message': 'Failed to send mail'})

    except Exception as e:
        print(f"Error sending mail: {str(e)}")  # For debugging
        return jsonify({'success': False, 'message': f'An error occurred: {str(e)}'})

def allowed_file(filename):
    ALLOWED_EXTENSIONS = {'txt', 'pdf', 'png', 'jpg', 'jpeg', 'doc', 'docx', 'xls', 'xlsx'}
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@teacher_bp.route('/sent_mail')
def sent_mail():
    username = session.get('username')
    if not username:
        flash('Please log in to access this page.', 'warning')
        return redirect(url_for('home.index'))

    teacher = db.teacher_data.find_one({'email': username})
    if not teacher:
        flash('Teacher not found.', 'danger')
        return redirect(url_for('teacher.teacher_index'))

    # Fetch sent mails
    sent_mails = list(db.teacher_mails.find({
        'sender_email': username
    }).sort('sent_date', -1))

    # Process the mails for display
    for mail in sent_mails:
        mail['_id'] = str(mail['_id'])
        mail['sent_date'] = mail['sent_date'].strftime('%Y-%m-%d %H:%M')

    return render_template('teacher/sent_mail.html',
                         teacher=teacher,
                         is_class_teacher=True,
                         sent_mails=sent_mails)

@teacher_bp.route('/get_mail_details/<mail_id>')
def get_mail_details(mail_id):
    try:
        # Add debug logging
        print(f"Fetching mail details for ID: {mail_id}")
        
        mail = db.teacher_mails.find_one({'_id': ObjectId(mail_id)})
        if mail:
            # Convert ObjectId to string for JSON serialization
            mail['_id'] = str(mail['_id'])
            # Format the date
            mail['sent_date'] = mail['sent_date'].strftime('%Y-%m-%d %H:%M')
            
            # Ensure all required fields are present
            formatted_mail = {
                '_id': mail['_id'],
                'subject': mail.get('subject', 'No Subject'),
                'message': mail.get('message', ''),
                'recipients': mail.get('recipients', []),
                'sent_date': mail['sent_date'],
                'attachments': mail.get('attachments', [])
            }
            
            print("Formatted mail data:", formatted_mail)  # Debug log
            
            return jsonify({
                'success': True,
                'mail': formatted_mail
            })
        
        return jsonify({
            'success': False,
            'message': 'Mail not found'
        })
    except Exception as e:
        print(f"Error in get_mail_details: {str(e)}")  # Debug log
        return jsonify({
            'success': False,
            'message': str(e)
        })
    
@teacher_bp.route('/download_attachment/<mail_id>/<filename>')
def download_attachment(mail_id, filename):
    try:
        # Verify the mail exists and belongs to the current teacher
        mail = db.teacher_mails.find_one({
            '_id': ObjectId(mail_id),
            'sender_email': session.get('username')
        })
        
        if not mail:
            flash('Mail not found or unauthorized access', 'error')
            return redirect(url_for('teacher.sent_mail'))

        # Construct the file path
        file_path = os.path.join(current_app.config['UPLOAD_FOLDER'], 'mail_attachments', filename)
        
        if os.path.exists(file_path):
            return send_file(
                file_path,
                as_attachment=True,
                download_name=filename
            )
        else:
            flash('Attachment not found', 'error')
            return redirect(url_for('teacher.sent_mail'))
            
    except Exception as e:
        flash(f'Error downloading attachment: {str(e)}', 'error')
        return redirect(url_for('teacher.sent_mail'))
    
@teacher_bp.route('/preview_attachment/<mail_id>/<filename>')
def preview_attachment(mail_id, filename):
    try:
        # Verify the mail exists and belongs to the current teacher
        mail = db.teacher_mails.find_one({
            '_id': ObjectId(mail_id),
            'sender_email': session.get('username')
        })
        
        if not mail:
            return jsonify({'error': 'Mail not found or unauthorized access'}), 404

        # Construct the file path
        file_path = os.path.join('D:', 'project', 'SMS', 'app', 'static', 'uploads', 'mail_attachments', filename)
        
        if not os.path.exists(file_path):
            return jsonify({'error': 'File not found'}), 404

        # Get the file extension
        file_ext = os.path.splitext(filename)[1].lower()
        
        # Set appropriate MIME type
        if file_ext in ['.jpg', '.jpeg', '.png', '.gif']:
            mime_type = f'image/{file_ext[1:]}'
        elif file_ext == '.pdf':
            mime_type = 'application/pdf'
        else:
            return jsonify({'error': 'Unsupported file type for preview'}), 400

        return send_file(
            file_path,
            mimetype=mime_type,
            as_attachment=False  # Important for preview
        )

    except Exception as e:
        app.logger.error(f"Error in preview_attachment: {str(e)}")
        return jsonify({'error': str(e)}), 500
    

@teacher_bp.route('/upload_resources', methods=['GET', 'POST'])
def upload_resources():
    username = session.get('username')
    if not username:
        flash('Please log in to access this page.', 'warning')
        return redirect(url_for('home.index'))

    teacher = db.teacher_data.find_one({'email': username})
    if not teacher:
        flash('Teacher not found.', 'danger')
        return redirect(url_for('teacher.teacher_index'))

    # Get class information for this teacher
    class_teacher_info = db.class_teacher.find_one({'teacher_email': username})
    is_class_teacher = bool(class_teacher_info)

    if request.method == 'POST':
        if 'resource_file' not in request.files:
            flash('No file selected', 'danger')
            return redirect(request.url)

        file = request.files['resource_file']
        if file.filename == '':
            flash('No file selected', 'danger')
            return redirect(request.url)

        if file and allowed_file_resource_res(file.filename):
            filename = secure_filename(file.filename)
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], 'resources', filename)
            os.makedirs(os.path.dirname(file_path), exist_ok=True)
            file.save(file_path)

            subject_teacher = db.subject_teacher.find_one({'_id': ObjectId(request.form.get('subject_id'))})
            
            # Save resource information to database
            resource_data = {
                'title': request.form.get('title'),
                'description': request.form.get('description'),
                'subject_teacher_id': ObjectId(request.form.get('subject_id')),
                'subject_name': subject_teacher['subject_name'],
                'class_name': subject_teacher['class_name'],
                'section': subject_teacher['section'],
                'file_name': filename,
                'file_path': file_path,
                'uploaded_by': teacher['_id'],
                'teacher_name': teacher['name'],
                'upload_date': datetime.now(),
                'status': 'Active'  # Default status
            }
            
            db.resources.insert_one(resource_data)
            flash('Resource uploaded successfully!', 'success')
            return redirect(url_for('teacher.upload_resources'))

        flash('Invalid file type', 'danger')
        return redirect(request.url)

    # Get teacher's subjects
    teacher_subjects = list(db.subject_teacher.find({'teacher_id': teacher['_id']}))
    
    # Get all resources uploaded by this teacher
    resources = list(db.resources.find({'uploaded_by': teacher['_id']}))

    return render_template('teacher/manage_resources.html',
                         teacher=teacher,
                         teacher_subjects=teacher_subjects,
                         resources=resources,
                         is_class_teacher=is_class_teacher,
                         class_info=class_teacher_info)

@teacher_bp.route('/toggle_resource_status/<resource_id>', methods=['POST'])
def toggle_resource_status(resource_id):
    new_status = request.form.get('new_status')
    if new_status not in ['Active', 'Inactive']:
        return jsonify({'success': False, 'message': 'Invalid status'})

    result = db.resources.update_one(
        {'_id': ObjectId(resource_id)},
        {'$set': {'status': new_status}}
    )

    if result.modified_count > 0:
        return jsonify({'success': True, 'message': 'Status updated successfully'})
    else:
        return jsonify({'success': False, 'message': 'Failed to update status'})

@teacher_bp.route('/delete_resource/<resource_id>', methods=['POST'])
def delete_resource(resource_id):
    resource = db.resources.find_one({'_id': ObjectId(resource_id)})
    if resource:
        # Delete the file from storage
        try:
            os.remove(resource['file_path'])
        except OSError:
            pass  # File doesn't exist or can't be deleted
        
        # Delete the database record
        result = db.resources.delete_one({'_id': ObjectId(resource_id)})
        if result.deleted_count > 0:
            return jsonify({'success': True, 'message': 'Resource deleted successfully'})
    return jsonify({'success': False, 'message': 'Failed to delete resource'})

def allowed_file_resource_res(filename):
    ALLOWED_EXTENSIONS = {
        # Documents
        'pdf', 'doc', 'docx', 'ppt', 'pptx', 'xls', 'xlsx', 'txt',
        # Archives
        'zip', 'rar',
        # Images
        'jpg', 'jpeg', 'png', 'gif', 'bmp', 'webp', 'svg'
    }
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@teacher_bp.route('/edit_resource', methods=['POST'])
def edit_resource():
    try:
        resource_id = request.form.get('resource_id')
        title = request.form.get('title')
        description = request.form.get('description')
        subject_id = request.form.get('subject_id')

        update_data = {
            'title': title,
            'description': description,
            'subject_id': ObjectId(subject_id),
            'updated_at': datetime.now()
        }

        # Handle file upload if new file is provided
        if 'resource_file' in request.files:
            file = request.files['resource_file']
            if file and file.filename and allowed_file_resource_res(file.filename):
                # Delete old file
                old_resource = db.resources.find_one({'_id': ObjectId(resource_id)})
                if old_resource and 'file_path' in old_resource:
                    try:
                        os.remove(old_resource['file_path'])
                    except OSError:
                        pass

                # Save new file
                filename = secure_filename(file.filename)
                file_path = os.path.join(current_app.config['UPLOAD_FOLDER'], 'resources', filename)
                file.save(file_path)
                update_data['file_name'] = filename
                update_data['file_path'] = file_path

        result = db.resources.update_one(
            {'_id': ObjectId(resource_id)},
            {'$set': update_data}
        )

        if result.modified_count > 0:
            flash('Resource updated successfully!', 'success')
        else:
            flash('No changes were made to the resource.', 'info')

        return redirect(url_for('teacher.manage_resources'))

    except Exception as e:
        flash(f'Error updating resource: {str(e)}', 'error')
        return redirect(url_for('teacher.upload_resources'))
    
@teacher_bp.route('/get_resource/<resource_id>')
def get_resource(resource_id):
    try:
        # Add debug logging
        print(f"Fetching resource with ID: {resource_id}")
        
        resource = db.resources.find_one({'_id': ObjectId(resource_id)})
        if resource:
            # Convert ObjectId to string for JSON serialization
            resource['_id'] = str(resource['_id'])
            resource['subject_teacher_id'] = str(resource['subject_teacher_id'])
            
            # Add debug logging
            print(f"Found resource: {resource}")
            
            return jsonify({
                'success': True,
                'resource': {
                    '_id': resource['_id'],
                    'title': resource['title'],
                    'description': resource['description'],
                    'subject_teacher_id': resource['subject_teacher_id'],
                    'file_name': resource['file_name']
                }
            })
        
        print("Resource not found")  # Debug logging
        return jsonify({
            'success': False,
            'message': 'Resource not found'
        })
    except Exception as e:
        print(f"Error in get_resource: {str(e)}")  # Debug logging
        return jsonify({
            'success': False,
            'message': str(e)
        })
    
@teacher_bp.route('/view_marks', methods=['GET'])
def view_marks():
    teacher_email = session.get('username')
    teacher = db.teacher_data.find_one({'email': teacher_email})
    
    if not teacher:
        flash('Teacher not found.', 'error')
        return redirect(url_for('teacher.teacher_index'))

    # Get class information for this teacher
    class_teacher_info = db.class_teacher.find_one({'teacher_email': teacher_email})
    is_class_teacher = bool(class_teacher_info)

    # Get teacher's subjects
    teacher_subjects = list(db.subject_teacher.find({'teacher_id': teacher['_id']}))
    selected_subject_id = request.args.get('subject_id')
    selected_exam_id = request.args.get('exam_id')
    
    exams = []
    students_marks = []

    if selected_subject_id:
        subject = db.subject_teacher.find_one({'_id': ObjectId(selected_subject_id)})
        if subject:
            # Parse class name (e.g., "7 A" -> class: 7, division: "A")
            class_parts = subject['class_name'].split()
            class_number = int(class_parts[0])
            division = class_parts[1] if len(class_parts) > 1 else subject['section']

            # Get all applicable exams for this class
            exams = list(db.assigned_exams.find({
                'status': 'Active',
                '$or': [
                    {'all_classes': True},
                    {'classes': class_number},
                    {'sections': {'$in': [f"{class_number}-{division}"]}}
                ]
            }))

            # Add exam category names to exams
            for exam in exams:
                exam_category = db.exam_categories.find_one({'_id': exam['exam_category_id']})
                exam['category_name'] = exam_category['name'] if exam_category else 'Unknown'
                exam['total_marks'] = exam['total_marks']

            if selected_exam_id:
                # Get all students in this class and section
                students = list(db.student_data.find({
                    'class': class_number,
                    'division': division,
                    'status': 'Active'
                }).sort('roll_no', 1))

                # Get marks for all students
                for student in students:
                    mark_record = db.exam_marks.find_one({
                        'assigned_exam_id': ObjectId(selected_exam_id),
                        'subject_id': ObjectId(selected_subject_id),
                        'student_id': student['_id']
                    })
                    
                    # Get exam total marks
                    exam_info = next((exam for exam in exams if str(exam['_id']) == selected_exam_id), None)
                    total_marks = exam_info['total_marks'] if exam_info else None

                    students_marks.append({
                        'name': student['name'],
                        'adm_no': student['adm_no'],
                        'roll_no': student.get('roll_no', ''),
                        'student_id': str(student['_id']),
                        'marks': mark_record['marks'] if mark_record else None,
                        'total_marks': total_marks,
                        'remarks': mark_record.get('remarks', '') if mark_record else '',
                        'percentage': round((mark_record['marks'] / total_marks * 100), 2) if mark_record and total_marks and mark_record.get('marks') is not None else None
                    })

    return render_template('teacher/view_marks.html',
                         teacher=teacher,
                         teacher_subjects=teacher_subjects,
                         selected_subject_id=selected_subject_id,
                         selected_exam_id=selected_exam_id,
                         exams=exams,
                         students_marks=students_marks,
                         is_class_teacher=is_class_teacher,
                         class_info=class_teacher_info)

@teacher_bp.route('/update_exam_marks', methods=['POST'])
def update_exam_marks():
    try:
        student_id = request.form.get('student_id')
        exam_id = request.form.get('exam_id')
        subject_id = request.form.get('subject_id')
        marks = float(request.form.get('marks'))
        remarks = request.form.get('remarks', '').strip()

        # Check if a marks record already exists
        existing_record = db.exam_marks.find_one({
            'student_id': ObjectId(student_id),
            'assigned_exam_id': ObjectId(exam_id),
            'subject_id': ObjectId(subject_id)
        })

        if existing_record:
            # Update existing record
            result = db.exam_marks.update_one(
                {
                    'student_id': ObjectId(student_id),
                    'assigned_exam_id': ObjectId(exam_id),
                    'subject_id': ObjectId(subject_id)
                },
                {
                    '$set': {
                        'marks': marks,
                        'remarks': remarks,
                        'updated_at': datetime.now()
                    }
                }
            )
            if result.modified_count > 0:
                return jsonify({'status': 'success', 'message': 'Marks and remarks updated successfully'})
        else:
            # Create new record
            new_record = {
                'student_id': ObjectId(student_id),
                'assigned_exam_id': ObjectId(exam_id),
                'subject_id': ObjectId(subject_id),
                'marks': marks,
                'remarks': remarks,
                'created_at': datetime.now(),
                'updated_at': datetime.now()
            }
            result = db.exam_marks.insert_one(new_record)
            if result.inserted_id:
                return jsonify({'status': 'success', 'message': 'Marks and remarks added successfully'})

        return jsonify({'status': 'error', 'message': 'Failed to update marks'})

    except Exception as e:
        app.logger.error(f"Error updating marks: {str(e)}")
        return jsonify({'status': 'error', 'message': str(e)})
    
@teacher_bp.route('/view_assignments', methods=['GET'])
def view_assignments():
    username = session.get('username')
    if not username:
        flash('Please log in as a teacher to access this page.', 'warning')
        return redirect(url_for('home.index'))

    teacher = db.teacher_data.find_one({'email': username})
    if not teacher:
        flash('Teacher not found.', 'danger')
        return redirect(url_for('home.index'))

    # Get class information for this teacher
    class_teacher_info = db.class_teacher.find_one({'teacher_email': username})
    is_class_teacher = bool(class_teacher_info)

    teacher_id = teacher['_id']

    # Fetch teacher's subjects
    teacher_subjects = list(db.subject_teacher.find({'teacher_id': ObjectId(teacher_id)}))
    print("teacher_subjects", teacher_subjects)
    for subject in teacher_subjects:
        subject['subject_id'] = str(subject['_id'])

    selected_subject_id = request.args.get('subject_id')
    app.logger.debug(f"Selected subject ID: {selected_subject_id}")  # Debug log
    selected_assignment_id = request.args.get('assignment_id')

    assignments = []
    students = []
    selected_assignment = None

    if selected_subject_id:
        try:
            # Debug log for selected subject
            app.logger.debug(f"Fetching assignments for subject ID: {selected_subject_id}")
            
            # Fetch assignments for selected subject
            assignments = list(db.assignments.find({
                'subject_teacher_id': ObjectId(selected_subject_id)
            }).sort('due_date', -1))  # Sort by due date, most recent first
            print("assignments1", assignments)
            # Debug log for assignments found
            app.logger.debug(f"Found {len(assignments)} assignments: {[a['title'] for a in assignments]}")
            
        except Exception as e:
            app.logger.error(f"Error fetching assignments: {str(e)}")
            flash('Error loading assignments', 'error')
            assignments = []

        if selected_assignment_id:
            selected_assignment = db.assignments.find_one({'_id': ObjectId(selected_assignment_id)})
            if selected_assignment:
                # Get class and division from subject_teacher
                subject_teacher = next((st for st in teacher_subjects 
                                     if str(st['_id']) == str(selected_assignment['subject_teacher_id'])), None)
                
                if subject_teacher:
                    class_name_parts = subject_teacher['class_name'].split()
                    class_number = class_name_parts[0]
                    division = class_name_parts[1] if len(class_name_parts) > 1 else subject_teacher['section']

                    # Get students in this class
                    students = list(db.student_data.find({
                        'class': int(class_number),
                        'division': division
                    }))

                    # Get submissions for this assignment
                    submissions = list(db.submissions.find({'assignment_id': ObjectId(selected_assignment_id)}))
                    submission_dict = {str(sub['student_id']): sub for sub in submissions}

                    # Add submission info to students
                    for student in students:
                        student_id_str = str(student['_id'])
                        if student_id_str in submission_dict:
                            student['submitted'] = True
                            student['submission_id'] = str(submission_dict[student_id_str]['_id'])
                            student['mark'] = submission_dict[student_id_str].get('mark')
                        else:
                            student['submitted'] = False
                            student['mark'] = None

    return render_template('teacher/view_assignments.html',
                         teacher=teacher,
                         teacher_subjects=teacher_subjects,
                         assignments=assignments,
                         students=students,
                         selected_subject_id=selected_subject_id,
                         selected_assignment_id=selected_assignment_id,
                         selected_assignment=selected_assignment,
                         is_class_teacher=is_class_teacher,
                         class_info=class_teacher_info)

@teacher_bp.route('/update_assignment_mark', methods=['POST'])
def update_assignment_mark():
    try:
        submission_id = request.form.get('submission_id')
        mark = float(request.form.get('mark'))

        # Validate mark
        if mark < 0 or mark > 6:
            return jsonify({
                'success': False,
                'message': 'Mark must be between 0 and 6'
            })

        # Validate increment of 0.5
        if round(mark * 2) / 2 != mark:
            return jsonify({
                'success': False,
                'message': 'Mark must be in increments of 0.5'
            })

        # Update the submission mark
        result = db.submissions.update_one(
            {'_id': ObjectId(submission_id)},
            {
                '$set': {
                    'mark': mark,
                    'marked_at': datetime.now(),
                    'marked_by': session.get('username')
                }
            }
        )

        if result.modified_count > 0:
            # Create notification for student
            submission = db.submissions.find_one({'_id': ObjectId(submission_id)})
            if submission:
                notification = {
                    'student_id': submission['student_id'],
                    'title': 'Assignment Mark Updated',
                    'description': f'Your assignment mark has been updated to {mark}',
                    'type': 'assignment_mark',
                    'status': 'unread',
                    'created_at': datetime.now()
                }
                db.student_notifications.insert_one(notification)

            return jsonify({
                'success': True,
                'message': 'Mark updated successfully'
            })
        else:
            return jsonify({
                'success': False,
                'message': 'No changes were made'
            })

    except ValueError:
        return jsonify({
            'success': False,
            'message': 'Invalid mark value'
        })
    except Exception as e:
        print(f"Error updating mark: {str(e)}")
        return jsonify({
            'success': False,
            'message': 'An error occurred while updating the mark'
        })
    
from flask import send_file
import os

@teacher_bp.route('/download_submission/<submission_id>')
def download_submission(submission_id):
    if 'username' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
        
    try:
        # Find the submission
        submission = db.submissions.find_one({'_id': ObjectId(submission_id)})
        if not submission:
            app.logger.error(f"Submission not found: {submission_id}")
            return jsonify({'error': 'Submission not found'}), 404

        # Get the file path from the submission
        file_path = submission.get('file_path')
        if not file_path:
            app.logger.error("No file path in submission record")
            return jsonify({'error': 'File path not found in submission record'}), 404

        # Ensure the path is absolute and points to the uploads directory
        if not os.path.isabs(file_path):
            file_path = os.path.join(current_app.config['UPLOAD_FOLDER'], 'submissions', file_path)

        if not os.path.exists(file_path):
            app.logger.error(f"File does not exist at path: {file_path}")
            return jsonify({'error': 'File not found on server'}), 404

        try:
            # Get the original filename from the submission or use the basename
            original_filename = submission.get('original_filename', os.path.basename(file_path))
            
            # Send file with proper headers
            return send_file(
                file_path,
                as_attachment=True,
                download_name=original_filename,
                mimetype='application/pdf'  # Adjust if you need to support other file types
            )
        except Exception as e:
            app.logger.error(f"Error sending file: {str(e)}")
            return jsonify({'error': 'Error sending file'}), 500

    except Exception as e:
        app.logger.error(f"Error in download_submission: {str(e)}")
        return jsonify({'error': str(e)}), 500
    
from datetime import datetime

@teacher_bp.route('/chat_with_ai', methods=['POST'])
def teacher_chat_with_ai():
    try:
        if not GOOGLE_API_KEY:
            return jsonify({
                'response': 'AI chat is not configured. Please contact administrator.',
                'success': False
            }), 500

        message = request.json.get('message')
        if not message:
            
            return jsonify({'error': 'No message provided'}), 400

        # Get teacher context
        teacher = db.teacher_data.find_one({'email': session.get('username')})
        if teacher:
            context = f"You are assisting a teacher who teaches {teacher.get('subject', 'various subjects')}. Help them with teaching, lesson planning, and educational queries."
        else:
            context = "You are an educational assistant helping with academic and teaching related questions."

        # Generate response using Gemini
        response = model.generate_content(f"{context}\n\nUser: {message}")
        
        if response and response.text:
            return jsonify({
                'response': response.text,
                'success': True
            })
        else:
            return jsonify({
                'response': 'I apologize, but I was unable to generate a response. Please try again.',
                'success': False
            }), 500

    except Exception as e:
        app.logger.error(f"AI Chat Error: {str(e)}")
        return jsonify({
            'response': f'Sorry, I encountered an error: {str(e)}. Please try again.',
            'success': False
        }), 500
    

@teacher_bp.route('/manage_parents')
def manage_parents():
    username = session.get('username')
    print(f"Current username: {username}")  # Debug log
    
    if not username:
        flash('Please log in to access this page.', 'warning')
        return redirect(url_for('home.index'))

    teacher = db.teacher_data.find_one({'email': username})
    print(f"Found teacher: {teacher}")  # Debug log
    
    if not teacher:
        flash('Teacher not found.', 'danger')
        return redirect(url_for('home.index'))

    # Get class information for this teacher
    class_teacher_info = db.class_teacher.find_one({'teacher_email': username})
    print(f"Class teacher info: {class_teacher_info}")  # Debug log
    
    if not class_teacher_info:
        flash('You are not assigned as a class teacher.', 'warning')
        return redirect(url_for('teacher.teacher_index'))

    # Get students and their parent information for the teacher's class
    students_query = {
        'class': int(class_teacher_info['class']),
        'division': class_teacher_info['division'],
        'status': 'Active'  # Add status filter if you're using it
    }
    print(f"Students query: {students_query}")  # Debug log

    students = list(db.student_data.find(students_query).sort('roll_no', 1))
    print(f"Found {len(students)} students")  # Debug log

    # Enhance student data with parent information
    for student in students:
        student['_id'] = str(student['_id'])  # Convert ObjectId to string
        parent = db.parent_data.find_one({'student_id': ObjectId(student['_id'])})
        if parent:
            student['parent'] = parent
            print(f"Found parent for student {student['name']}")  # Debug log
        else:
            student['parent'] = None
            print(f"No parent found for student {student['name']}")  # Debug log

    is_class_teacher = True  # Since this route is only for class teachers

    return render_template('teacher/manage_parents.html',
                         teacher=teacher,
                         class_info=class_teacher_info,
                         students=students,
                         is_class_teacher=is_class_teacher)

@teacher_bp.route('/update_parent_info', methods=['POST'])
def update_parent_info():
    if not session.get('username'):
        return jsonify({'success': False, 'message': 'Not authenticated'})

    student_id = request.form.get('student_id')
    parent_name = request.form.get('parent_name')
    parent_email = request.form.get('parent_email')
    relation = request.form.get('relation')

    try:
        # Get student details first
        student = db.student_data.find_one({'_id': ObjectId(student_id)})
        if not student:
            return jsonify({'success': False, 'message': 'Student not found'})

        # Check if parent record already exists
        existing_parent = db.parent_data.find_one({'student_id': ObjectId(student_id)})
        
        parent_data = {
            'student_id': ObjectId(student_id),
            'name': parent_name,
            'email': parent_email,
            'relation': relation,
            'status': 'Inactive',
            'updated_at': datetime.now(),
            'student_name': student.get('name', ''),
            'student_class': student.get('class', ''),
            'student_division': student.get('division', ''),
            'student_adm_no': student.get('adm_no', ''),  # Store admission number separately
            'student_email': student.get('email', '')
        }

        if existing_parent:
            # Update existing parent record
            result = db.parent_data.update_one(
                {'student_id': ObjectId(student_id)},
                {'$set': parent_data}
            )
        else:
            # Create new parent record
            parent_data['created_at'] = datetime.now()
            result = db.parent_data.insert_one(parent_data)

        if (existing_parent and result.modified_count > 0) or (not existing_parent and result.inserted_id):
            return jsonify({'success': True, 'message': 'Parent information updated successfully'})
        else:
            return jsonify({'success': False, 'message': 'No changes made'})
            
    except Exception as e:
        print(f"Error updating parent information: {str(e)}")  # Add debug logging
        return jsonify({'success': False, 'message': f'Failed to update parent information: {str(e)}'})

@teacher_bp.route('/download_parent_credentials')
def download_parent_credentials():
    if not session.get('username'):
        flash('Please log in to access this feature.', 'warning')
        return redirect(url_for('home.index'))

    teacher = db.teacher_data.find_one({'email': session['username']})
    class_info = db.class_teacher.find_one({'teacher_email': session['username']})

    if not class_info:
        flash('You are not authorized to download credentials.', 'warning')
        return redirect(url_for('teacher.manage_parents'))

    # Get all students and their parent information
    students = list(db.student_data.find({
        'class': class_info['class'],
        'division': class_info['division']
    }))

    # Create CSV data
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Student Name', 'Admission No', 'Parent Name', 'Parent Email', 'Relation', 'Password'])

    for student in students:
        parent = db.parent_data.find_one({'student_id': student['_id']})
        if parent:
            writer.writerow([
                student['name'],
                student['adm_no'],
                parent.get('name', ''),
                parent.get('email', ''),
                parent.get('relation', ''),
                parent.get('password', 'Contact school for password')  # You might want to handle this differently
            ])

    # Create the response
    output.seek(0)
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={
            'Content-Disposition': f'attachment; filename=parent_credentials_class{class_info["class"]}_{class_info["division"]}.csv'
        }
    )

@teacher_bp.route('/ai_tools')
def ai_tools():
    if not session.get('username'):
        flash('Please log in as a teacher to access this page.', 'warning')
        return redirect(url_for('home.index'))

    username = session.get('username')
    teacher = db.teacher_data.find_one({'email': username})
    if not teacher:
        flash('Teacher not found.', 'danger')
        return redirect(url_for('home.index'))

    # Get class information for this teacher
    class_teacher_info = db.class_teacher.find_one({'teacher_email': username})
    is_class_teacher = bool(class_teacher_info)

    # Fetch teacher's subjects with complete information
    teacher_subjects = list(db.subject_teacher.find({'teacher_id': ObjectId(teacher['_id'])}))
    
    # Enhance subject information with subject names
    for subject in teacher_subjects:
        subject_info = db.subjects.find_one({'_id': subject['subject_id']})
        if subject_info:
            subject['subject_name'] = subject_info['name']

    return render_template('teacher/ai_tools.html',
                         teacher=teacher,
                         is_class_teacher=is_class_teacher,
                         class_info=class_teacher_info,
                         teacher_subjects=teacher_subjects)

@teacher_bp.route('/generate_summary', methods=['POST'])
def generate_summary():
    try:
        text = request.json.get('text')
        max_length = request.json.get('max_length', 500)  # Default to 500 characters if not specified
        
        if not text:
            return jsonify({'error': 'No text provided'}), 400

        prompt = f"""Please provide a comprehensive summary of the following text. 
        The summary should be approximately {max_length} characters long.
        Include the main points and key takeaways:

        {text}

        Please structure the summary with:
        1. Main Points (3-5 bullet points)
        2. Key Takeaways (2-3 sentences)"""

        response = model.generate_content(prompt)
        
        if response and response.text:
            summary = response.text
            original_length = len(text)
            summary_length = len(summary)
            reduction_percentage = ((original_length - summary_length) / original_length) * 100
            
            return jsonify({
                'summary': summary,
                'originalLength': original_length,
                'summaryLength': summary_length,
                'reductionPercentage': round(reduction_percentage, 1),
                'success': True
            })
        else:
            return jsonify({
                'error': 'Failed to generate summary',
                'success': False
            }), 500

    except Exception as e:
        app.logger.error(f"Summary Generation Error: {str(e)}")
        return jsonify({
            'error': f'Error generating summary: {str(e)}',
            'success': False
        }), 500

@teacher_bp.route('/generate_quiz', methods=['POST'])
def generate_quiz():
    if not model:
        return jsonify({'error': 'Gemini model not initialized'}), 500
        
    try:
        data = request.get_json()
        text = data.get('text')
        num_questions = data.get('num_questions', 5)

        if not text:
            return jsonify({'error': 'No text provided'}), 400

        prompt = f"""
        Generate a multiple-choice quiz with {num_questions} questions based on the following text.
        Format each question exactly as shown below:

        **Question 1:**
        [Question text here]
        (a) [Option 1]
        (b) [Option 2]
        (c) [Option 3]
        (d) [Option 4]

        **Correct Answer:** (letter) [Full correct answer text]
        **Explanation:** [Explanation text]

        [Repeat for remaining questions]

        Important formatting rules:
        - Use "**Question N:**" format for question numbers
        - Use lowercase letters in parentheses for options: (a), (b), (c), (d)
        - Include "**Correct Answer:**" with the letter and full answer text
        - Include "**Explanation:**" for each question
        - Add a blank line between questions

        Text for quiz:
        {text}
        """

        quiz_content = generate_with_gemini(prompt)
        if quiz_content.startswith('Error:'):
            return jsonify({'error': quiz_content}), 500

        return jsonify({
            'quiz': quiz_content
        })

    except Exception as e:
        print(f"Error in generate_quiz: {str(e)}")
        return jsonify({'error': str(e)}), 500

@teacher_bp.route('/create_quiz', methods=['POST'])
def create_quiz():
    try:
        username = session.get('username')
        teacher = db.teacher_data.find_one({'email': username})
        if not teacher:
            return jsonify({'success': False, 'message': 'Teacher not found'}), 404

        # Get form data
        quiz_name = request.form.get('quiz_name')
        subject_teacher_id = request.form.get('subject_id')
        description = request.form.get('description')
        
        # Parse dates with validation
        try:
            start_date = datetime.strptime(request.form.get('start_date'), '%Y-%m-%dT%H:%M')
            end_date = datetime.strptime(request.form.get('end_date'), '%Y-%m-%dT%H:%M')
            
            # Validate dates
            now = datetime.now()
            if start_date < now:
                return jsonify({'success': False, 'message': 'Start date must be in the future'}), 400
            if end_date <= start_date:
                return jsonify({'success': False, 'message': 'End date must be after start date'}), 400
        except ValueError:
            return jsonify({'success': False, 'message': 'Invalid date format'}), 400

        quiz_content = request.form.get('quiz_content')

        # Validate required fields
        if not all([quiz_name, subject_teacher_id, description, quiz_content]):
            return jsonify({'success': False, 'message': 'All fields are required'}), 400

        # Validate field lengths
        if len(quiz_name) < 3 or len(quiz_name) > 100:
            return jsonify({'success': False, 'message': 'Quiz name must be between 3 and 100 characters'}), 400
        if len(description) < 10 or len(description) > 500:
            return jsonify({'success': False, 'message': 'Description must be between 10 and 500 characters'}), 400

        # Get subject details
        subject_teacher = db.subject_teacher.find_one({'_id': ObjectId(subject_teacher_id)})
        if not subject_teacher:
            return jsonify({'success': False, 'message': 'Subject not found'}), 404

        # Create quiz document
        quiz = {
            'name': quiz_name,
            'description': description,
            'subject_teacher_id': ObjectId(subject_teacher_id),
            'teacher_id': teacher['_id'],
            'content': quiz_content,
            'start_date': start_date,
            'end_date': end_date,
            'status': 'Scheduled',
            'created_at': datetime.now()
        }

        # Insert into database
        result = db.quizzes.insert_one(quiz)

        return jsonify({
            'success': True,
            'message': 'Quiz created successfully',
            'quiz_id': str(result.inserted_id)
        })

    except Exception as e:
        app.logger.error(f"Quiz Creation Error: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'Error creating quiz: {str(e)}'
        }), 500

# Add this helper function at the top of the file
def update_quiz_status(quiz):
    current_time = datetime.now()
    if quiz['status'] == 'Scheduled' and quiz['start_date'] <= current_time:
        # Update quiz status to 'Open' instead of 'Active'
        db.quizzes.update_one(
            {'_id': quiz['_id']},
            {'$set': {'status': 'Open'}}
        )
        quiz['status'] = 'Open'
    elif quiz['status'] == 'Open' and quiz['end_date'] <= current_time:
        # Update quiz status to 'Closed' instead of 'Completed'
        db.quizzes.update_one(
            {'_id': quiz['_id']},
            {'$set': {'status': 'Closed'}}
        )
        quiz['status'] = 'Closed'
    return quiz

@teacher_bp.route('/manage_quizzes')
def manage_quizzes():
    if not session.get('username'):
        flash('Please log in as a teacher to access this page.', 'warning')
        return redirect(url_for('home.index'))

    username = session.get('username')
    teacher = db.teacher_data.find_one({'email': username})
    if not teacher:
        flash('Teacher not found.', 'danger')
        return redirect(url_for('home.index'))

    # Get class information for this teacher
    class_teacher_info = db.class_teacher.find_one({'teacher_email': username})
    is_class_teacher = bool(class_teacher_info)

    # Fetch teacher's subjects from subject_teacher collection
    teacher_subjects = list(db.subject_teacher.find({'teacher_id': ObjectId(teacher['_id'])}))
    
    formatted_quizzes = []
    quizzes = list(db.quizzes.find({'teacher_id': ObjectId(teacher['_id'])}))
    
    for quiz in quizzes:
        # Update quiz status based on time
        quiz = update_quiz_status(quiz)
        
        # Get subject_teacher info
        subject_teacher = db.subject_teacher.find_one({'_id': ObjectId(quiz['subject_teacher_id'])})
        if subject_teacher:
            # Format the dates
            start_date = quiz.get('start_date')
            end_date = quiz.get('end_date')
            
            formatted_quiz = {
                'id': str(quiz['_id']),
                'name': quiz.get('name', 'Untitled Quiz'),
                'description': quiz.get('description', ''),
                'subject_name': subject_teacher.get('subject_name', ''),
                'class_name': subject_teacher.get('class_name', ''),
                'section': subject_teacher.get('section', ''),
                'start_date': start_date.strftime('%Y-%m-%d') if start_date else '',
                'start_time': start_date.strftime('%H:%M') if start_date else '',
                'end_date': end_date.strftime('%Y-%m-%d') if end_date else '',
                'end_time': end_date.strftime('%H:%M') if end_date else '',
                'status': quiz.get('status', 'Unknown')
            }
            formatted_quizzes.append(formatted_quiz)

    return render_template('teacher/manage_quizzes.html',
                         teacher=teacher,
                         is_class_teacher=is_class_teacher,
                         class_info=class_teacher_info,
                         teacher_subjects=teacher_subjects,
                         quizzes=formatted_quizzes)

@teacher_bp.route('/teacher/quiz/<quiz_id>', methods=['GET'])
def get_quiz(quiz_id):
    try:
        if not ObjectId.is_valid(quiz_id):
            return jsonify({
                'success': False,
                'message': 'Invalid quiz ID format'
            }), 400

        quiz = db.quizzes.find_one({'_id': ObjectId(quiz_id)})
        if not quiz:
            return jsonify({
                'success': False,
                'message': 'Quiz not found'
            }), 404

        # Get subject_teacher info
        subject_teacher = db.subject_teacher.find_one({'_id': ObjectId(quiz['subject_teacher_id'])})
        
        # Format the quiz data
        formatted_quiz = {
            'id': str(quiz['_id']),
            'name': quiz.get('name', ''),
            'description': quiz.get('description', ''),
            'subject_name': subject_teacher.get('subject_name', 'Not specified') if subject_teacher else 'Not specified',
            'class_name': subject_teacher.get('class_name', 'Not specified') if subject_teacher else 'Not specified',
            'section': subject_teacher.get('section', '') if subject_teacher else '',
            'content': quiz.get('content', ''),
            'start_date': quiz['start_date'].strftime('%Y-%m-%d') if quiz.get('start_date') else '',
            'start_time': quiz['start_date'].strftime('%H:%M') if quiz.get('start_date') else '',
            'end_date': quiz['end_date'].strftime('%Y-%m-%d') if quiz.get('end_date') else '',
            'end_time': quiz['end_date'].strftime('%H:%M') if quiz.get('end_date') else '',
            'status': quiz.get('status', 'Unknown')
        }

        return jsonify({
            'success': True,
            'quiz': formatted_quiz
        })

    except Exception as e:
        print(f"Error fetching quiz: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'Error fetching quiz: {str(e)}'
        }), 500

@teacher_bp.route('/teacher/quiz/<quiz_id>/update', methods=['POST'])
def update_quiz(quiz_id):
    try:
        if not ObjectId.is_valid(quiz_id):
            return jsonify({
                'success': False,
                'message': 'Invalid quiz ID format'
            }), 400

        # Get quiz from database
        quiz = db.quizzes.find_one({'_id': ObjectId(quiz_id)})
        if not quiz:
            return jsonify({
                'success': False,
                'message': 'Quiz not found'
            }), 404

        # Get form data
        name = request.form.get('name')
        description = request.form.get('description')
        content = request.form.get('content')
        start_date = request.form.get('start_date')
        start_time = request.form.get('start_time')
        end_date = request.form.get('end_date')
        end_time = request.form.get('end_time')

        # Validate required fields
        if not all([name, description, content, start_date, start_time, end_date, end_time]):
            return jsonify({
                'success': False,
                'message': 'All fields are required'
            }), 400

        try:
            # Convert string dates to datetime objects
            start_datetime = datetime.strptime(f"{start_date} {start_time}", '%Y-%m-%d %H:%M')
            end_datetime = datetime.strptime(f"{end_date} {end_time}", '%Y-%m-%d %H:%M')

            # Validate dates
            now = datetime.now()
            if start_datetime < now:
                return jsonify({
                    'success': False,
                    'message': 'Start date must be in the future'
                }), 400
            if end_datetime <= start_datetime:
                return jsonify({
                    'success': False,
                    'message': 'End date must be after start date'
                }), 400

        except ValueError as e:
            return jsonify({
                'success': False,
                'message': 'Invalid date format'
            }), 400

        # Prepare update data
        update_data = {
            'name': name,
            'description': description,
            'content': content,
            'start_date': start_datetime,
            'end_date': end_datetime,
            'updated_at': datetime.now()
        }

        # Update quiz status based on new dates
        current_time = datetime.now()
        if current_time >= start_datetime and current_time <= end_datetime:
            update_data['status'] = 'Open'
        elif current_time < start_datetime:
            update_data['status'] = 'Scheduled'
        else:
            update_data['status'] = 'Closed'

        # Update the quiz
        result = db.quizzes.update_one(
            {'_id': ObjectId(quiz_id)},
            {'$set': update_data}
        )

        if result.modified_count > 0:
            return jsonify({
                'success': True,
                'message': 'Quiz updated successfully'
            })
        else:
            return jsonify({
                'success': False,
                'message': 'No changes made to the quiz'
            }), 400

    except Exception as e:
        app.logger.error(f"Error updating quiz: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'An error occurred: {str(e)}'
        }), 500

@teacher_bp.route('/quiz/<quiz_id>', methods=['DELETE'])
def delete_quiz(quiz_id):
    try:
        print(f"Attempting to delete quiz with ID: {quiz_id}")  # Debug log
        
        if not ObjectId.is_valid(quiz_id):
            return jsonify({
                'success': False,
                'message': 'Invalid quiz ID format'
            }), 400

        # Check if quiz exists
        quiz = db.quizzes.find_one({'_id': ObjectId(quiz_id)})
        if not quiz:
            return jsonify({
                'success': False,
                'message': 'Quiz not found'
            }), 404

        # Delete the quiz
        result = db.quizzes.delete_one({'_id': ObjectId(quiz_id)})
        print(f"Delete result: {result.deleted_count}")  # Debug log
        
        if result.deleted_count > 0:
            return jsonify({
                'success': True,
                'message': 'Quiz deleted successfully'
            })
        else:
            return jsonify({
                'success': False,
                'message': 'Failed to delete quiz'
            }), 500

    except Exception as e:
        print(f"Error deleting quiz: {str(e)}")  # Debug log
        return jsonify({
            'success': False,
            'message': f'Error deleting quiz: {str(e)}'
        }), 500

@teacher_bp.route('/quiz_valuation', methods=['GET'])
def quiz_valuation():
    if not session.get('username'):
        flash('Please log in as a teacher to access this page.', 'warning')
        return redirect(url_for('home.index'))

    username = session.get('username')
    teacher = db.teacher_data.find_one({'email': username})
    if not teacher:
        flash('Teacher not found.', 'danger')
        return redirect(url_for('home.index'))

    # Get class information for this teacher
    class_teacher_info = db.class_teacher.find_one({'teacher_email': username})
    is_class_teacher = bool(class_teacher_info)

    # Get selected subject_id from query parameters
    selected_subject_id = request.args.get('subject_id')
    selected_quiz_id = request.args.get('quiz_id')

    # Fetch teacher's subjects
    teacher_subjects = list(db.subject_teacher.find({'teacher_id': ObjectId(teacher['_id'])}))

    quizzes = []
    students = []
    selected_quiz = None

    if selected_subject_id:
        # Fetch quizzes for the selected subject
        quizzes = list(db.quizzes.find({
            'subject_teacher_id': ObjectId(selected_subject_id),
            'status': {'$in': ['Active', 'Completed']}
        }))

        if selected_quiz_id:
            # Get the selected quiz
            selected_quiz = db.quizzes.find_one({'_id': ObjectId(selected_quiz_id)})
            
            if selected_quiz:
                # Get total questions from quiz content
                questions = parse_quiz_content(selected_quiz['content'])
                total_questions = len(questions)

                # If no questions found in content, try to get from a submission
                if total_questions == 0:
                    sample_submission = db.quiz_submissions.find_one({'quiz_id': str(selected_quiz_id)})
                    if sample_submission and 'answers' in sample_submission:
                        total_questions = len(sample_submission['answers'])

                # Get subject_teacher info to get class and division
                subject_teacher = db.subject_teacher.find_one({'_id': ObjectId(selected_quiz['subject_teacher_id'])})
                
                if subject_teacher:
                    # Extract class and division from class_name (assuming format "9 A")
                    class_name_parts = subject_teacher['class_name'].split()
                    class_number = int(class_name_parts[0])
                    division = class_name_parts[1]

                    # Fetch students and their submissions
                    students_cursor = db.student_data.find({
                        'class': class_number,
                        'division': division,
                        'status': 'Active'
                    })

                    for student in students_cursor:
                        # Check if student has submitted the quiz
                        submission = db.quiz_submissions.find_one({
                            'student_id': str(student['_id']),
                            'quiz_id': str(selected_quiz['_id'])
                        })

                        student_info = {
                            '_id': str(student['_id']),
                            'name': student['name'],
                            'adm_no': student['adm_no'],
                            'submitted': bool(submission),
                            'mark': submission.get('mark') if submission else None,
                            'total_questions': total_questions,
                            'correct_answers': submission.get('correct_answers') if submission else None,
                            'submission_id': str(submission['_id']) if submission else None
                        }
                        students.append(student_info)

    return render_template('teacher/quiz_valuation.html',
                         teacher=teacher,
                         is_class_teacher=is_class_teacher,
                         class_info=class_teacher_info,
                         teacher_subjects=teacher_subjects,
                         quizzes=quizzes,
                         selected_subject_id=selected_subject_id,
                         selected_quiz_id=selected_quiz_id,
                         selected_quiz=selected_quiz,
                         students=students)

@teacher_bp.route('/save_quiz_marks', methods=['POST'])
def save_quiz_marks():
    try:
        quiz_id = request.form.get('quiz_id')
        if not quiz_id:
            return jsonify({'status': 'error', 'message': 'Quiz ID is required'})

        # Get all form data
        marks_data = {}
        for key, value in request.form.items():
            if key.startswith('mark_'):
                student_id = key.replace('mark_', '')
                if value.strip():  # Only process non-empty marks
                    marks_data[student_id] = float(value)

        # Update marks in quiz_submissions collection
        for student_id, mark in marks_data.items():
            db.quiz_submissions.update_one(
                {
                    'student_id': student_id,
                    'quiz_id': quiz_id
                },
                {
                    '$set': {
                        'mark': mark,
                        'marked_at': datetime.now()
                    }
                }
            )

        return jsonify({
            'status': 'success',
            'message': 'Marks saved successfully'
        })

    except Exception as e:
        app.logger.error(f"Error saving quiz marks: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': f'Error saving marks: {str(e)}'
        }), 500

@teacher_bp.route('/view_quiz_answers/<quiz_id>/<student_id>')
def view_quiz_answers(quiz_id, student_id):
    try:
        # Get quiz submission
        submission = db.quiz_submissions.find_one({
            'quiz_id': quiz_id,
            'student_id': student_id
        })

        if not submission:
            flash('Quiz submission not found.', 'error')
            return redirect(url_for('teacher.quiz_valuation'))

        # Get quiz details
        quiz = db.quizzes.find_one({'_id': ObjectId(quiz_id)})
        student = db.student_data.find_one({'_id': ObjectId(student_id)})

        if not quiz or not student:
            flash('Quiz or student details not found.', 'error')
            return redirect(url_for('teacher.quiz_valuation'))

        return render_template('teacher/view_quiz_answers.html',
                             submission=submission,
                             quiz=quiz,
                             student=student)

    except Exception as e:
        flash(f'Error viewing quiz answers: {str(e)}', 'error')
        return redirect(url_for('teacher.quiz_valuation'))

def parse_quiz_content(content):
    """Parse quiz content to extract questions and correct answers"""
    questions = []
    current_question = None
    
    lines = content.split('\n')
    for i, line in enumerate(lines):
        line = line.strip()
        
        if line.startswith('**Question'):
            if current_question:
                questions.append(current_question)
            current_question = {'options': []}
            
        elif line.startswith('(') and line.endswith(')') and current_question:
            # Store full option text like "(a) Red and blue"
            current_question['options'].append(line)
            
        elif line.startswith('**Correct Answer:**') and current_question:
            # Extract the full answer text like "(a) Red and blue"
            answer_text = line.replace('**Correct Answer:**', '').strip()
            current_question['correct_answer'] = answer_text
    
    if current_question:
        questions.append(current_question)
    
    return questions

@teacher_bp.route('/teacher/auto_valuate_quiz', methods=['POST'])
def auto_valuate_quiz():
    try:
        print("Starting auto valuation...")  # Debug log
        quiz_id = request.form.get('quiz_id')
        if not quiz_id:
            return jsonify({'status': 'error', 'message': 'Quiz ID is required'})

        # Get quiz details
        try:
            quiz = db.quizzes.find_one({'_id': ObjectId(quiz_id)})
            if not quiz:
                return jsonify({'status': 'error', 'message': 'Quiz not found'})

            # Get subject_teacher info to get class and division
            subject_teacher = db.subject_teacher.find_one({'_id': ObjectId(quiz['subject_teacher_id'])})
            if not subject_teacher:
                return jsonify({'status': 'error', 'message': 'Subject teacher info not found'})

            # Get class and division
            class_name_parts = subject_teacher['class_name'].split()
            class_number = int(class_name_parts[0])
            division = class_name_parts[1]

            # Get all students in the class
            all_students = list(db.student_data.find({
                'class': class_number,
                'division': division,
                'status': 'Active'
            }))

            # Get all submissions for this quiz
            submissions = list(db.quiz_submissions.find({
                'quiz_id': str(quiz_id),
                'status': {'$ne': 'valuated'}  # Only get unvaluated submissions
            }))

            # Create list of students who haven't submitted
            submitted_student_ids = [sub['student_id'] for sub in submissions]
            not_submitted = [
                {
                    'name': student['name'],
                    'adm_no': student['adm_no']
                }
                for student in all_students
                if str(student['_id']) not in submitted_student_ids
            ]

            # If no submissions to valuate
            if not submissions:
                return jsonify({
                    'status': 'info',
                    'message': 'No new submissions to valuate.',
                    'not_submitted': not_submitted
                })

            # Parse quiz content and get questions
            questions = parse_quiz_content(quiz['content'])
            total_questions = len(questions)
            
            if total_questions == 0:
                return jsonify({'status': 'error', 'message': 'No questions found in quiz'})

            updated_count = 0
            for submission in submissions:
                try:
                    student_answers = submission.get('answers', {})
                    correct_answers = 0

                    # Compare each answer with correct answer
                    for q_num, question in enumerate(questions, 1):
                        student_answer = student_answers.get(f'q{q_num}')
                        correct_answer = question.get('correct_answer')
                        
                        if student_answer and correct_answer and student_answer.strip() == correct_answer.strip():
                            correct_answers += 1

                    # Calculate mark and update submission
                    mark = correct_answers
                    result = db.quiz_submissions.update_one(
                        {'_id': submission['_id']},
                        {
                            '$set': {
                                'mark': mark,
                                'total_questions': total_questions,
                                'correct_answers': correct_answers,
                                'marked_at': datetime.now(),
                                'status': 'valuated'  # Update status to valuated
                            }
                        }
                    )
                    
                    if result.modified_count > 0:
                        updated_count += 1

                except Exception as e:
                    print(f"Error processing submission {submission['_id']}: {str(e)}")
                    continue

            return jsonify({
                'status': 'success',
                'message': f'Successfully valuated {updated_count} submissions',
                'total_submissions': len(submissions),
                'total_questions': total_questions,
                'not_submitted': not_submitted
            })

        except Exception as e:
            print(f"Error in quiz processing: {str(e)}")
            return jsonify({'status': 'error', 'message': str(e)})

    except Exception as e:
        print(f"Auto valuation error: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': f'Error during valuation: {str(e)}'
        }), 500

@teacher_bp.route('/teacher/get_quizzes')
def get_quizzes():
    try:
        subject_id = request.args.get('subject_id')
        if not subject_id:
            return jsonify({'status': 'error', 'message': 'Subject ID is required'})

        # Get quizzes for the subject
        quizzes = list(db.quizzes.find({
            'subject_teacher_id': ObjectId(subject_id),
            'status': {'$in': ['Active', 'Completed', 'Scheduled', 'Closed', 'Open']}
        }))

        # Serialize the quizzes data
        serialized_quizzes = []
        for quiz in quizzes:
            serialized_quiz = {
                '_id': str(quiz['_id']),
                'name': quiz.get('name', ''),
                'subject_teacher_id': str(quiz.get('subject_teacher_id', '')),
                'status': quiz.get('status', ''),
                'start_date': quiz.get('start_date', '').isoformat() if quiz.get('start_date') else '',
                'end_date': quiz.get('end_date', '').isoformat() if quiz.get('end_date') else '',
                'duration': quiz.get('duration', ''),
                'description': quiz.get('description', '')
            }
            serialized_quizzes.append(serialized_quiz)

        return jsonify({
            'status': 'success',
            'quizzes': serialized_quizzes
        })

    except Exception as e:
        print(f"Error in get_quizzes: {str(e)}")  # Debug logging
        return jsonify({'status': 'error', 'message': str(e)})

@teacher_bp.route('/teacher/get_quiz_students')
def get_quiz_students():
    try:
        quiz_id = request.args.get('quiz_id')
        if not quiz_id:
            return jsonify({'status': 'error', 'message': 'Quiz ID is required'})

        # Get quiz details
        quiz = db.quizzes.find_one({'_id': ObjectId(quiz_id)})
        if not quiz:
            return jsonify({'status': 'error', 'message': 'Quiz not found'})

        # Convert ObjectId to string in quiz object
        serialized_quiz = {
            '_id': str(quiz['_id']),
            'name': quiz.get('name', ''),
            'subject_teacher_id': str(quiz.get('subject_teacher_id', '')),
            'content': quiz.get('content', ''),
            'status': quiz.get('status', '')
        }

        # Get subject_teacher info
        subject_teacher = db.subject_teacher.find_one({'_id': ObjectId(quiz['subject_teacher_id'])})
        if not subject_teacher:
            return jsonify({'status': 'error', 'message': 'Subject teacher info not found'})

        # Get class and division
        class_name_parts = subject_teacher['class_name'].split()
        class_number = int(class_name_parts[0])
        division = class_name_parts[1]

        # Get students
        students = list(db.student_data.find({
            'class': class_number,
            'division': division,
            'status': 'Active'
        }))

        # Get submissions for this quiz
        submissions = {
            sub['student_id']: sub 
            for sub in db.quiz_submissions.find({'quiz_id': str(quiz_id)})
        }

        # Prepare student data
        student_list = []
        for student in students:
            student_id = str(student['_id'])
            submission = submissions.get(student_id)
            
            student_info = {
                '_id': student_id,
                'name': student['name'],
                'adm_no': student['adm_no'],
                'submitted': bool(submission),
                'mark': submission.get('mark') if submission else None,
                'total_questions': submission.get('total_questions') if submission else None,
                'correct_answers': submission.get('correct_answers') if submission else None,
                'status': submission.get('status', 'not submitted') if submission else 'not submitted'
            }
            student_list.append(student_info)

        # Render the student list template
        html = render_template('teacher/partials/quiz_student_list.html',
                             students=student_list,
                             quiz=serialized_quiz)

        return jsonify({
            'status': 'success',
            'html': html
        })

    except Exception as e:
        print(f"Error in get_quiz_students: {str(e)}")  # Debug logging
        return jsonify({'status': 'error', 'message': str(e)})

@teacher_bp.route('/teacher/get_quiz_answers')
def get_quiz_answers():
    try:
        student_id = request.args.get('student_id')
        quiz_id = request.args.get('quiz_id')

        if not student_id or not quiz_id:
            return jsonify({'status': 'error', 'message': 'Student ID and Quiz ID are required'})

        # Get student details
        student = db.student_data.find_one({'_id': ObjectId(student_id)})
        if not student:
            return jsonify({'status': 'error', 'message': 'Student not found'})

        # Get quiz details
        quiz = db.quizzes.find_one({'_id': ObjectId(quiz_id)})
        if not quiz:
            return jsonify({'status': 'error', 'message': 'Quiz not found'})

        # Get submission
        submission = db.quiz_submissions.find_one({
            'student_id': str(student_id),
            'quiz_id': str(quiz_id)
        })
        if not submission:
            return jsonify({'status': 'error', 'message': 'Submission not found'})

        # Parse quiz content
        questions = []
        current_question = None
        question_text = ""
        
        for line in quiz['content'].split('\n'):
            line = line.strip()
            
            if line.startswith('**Question'):
                if current_question:
                    current_question['text'] = question_text.strip()
                    questions.append(current_question)
                current_question = {'options': []}
                question_text = line.replace('**Question', '').replace(':**', ':').strip()
                
            elif line.startswith('(') and line.endswith(')') and current_question:
                current_question['options'].append(line)
                
            elif line.startswith('**Correct Answer:**') and current_question:
                current_question['correct_answer'] = line.replace('**Correct Answer:**', '').strip()
                
            elif current_question and line and not line.startswith('**'):
                question_text += " " + line

        if current_question:
            current_question['text'] = question_text.strip()
            questions.append(current_question)

        # Convert ObjectId to string in the response data
        response_data = {
            'status': 'success',
            'student_name': student['name'],
            'questions': questions,
            'student_answers': submission.get('answers', {}),
            'correct_answers': submission.get('correct_answers', 0),
            'total_questions': len(questions),
            'mark': submission.get('mark', 0)
        }

        # Convert any remaining ObjectId values to strings
        response_data = json.loads(json.dumps(response_data, default=str))

        return jsonify(response_data)

    except Exception as e:
        print(f"Error in get_quiz_answers: {str(e)}")  # Add debug logging
        return jsonify({'status': 'error', 'message': str(e)})

@teacher_bp.route('/toggle_quiz_status/<quiz_id>', methods=['POST'])
def toggle_quiz_status(quiz_id):
    try:
        # Log incoming request
        app.logger.info(f"Toggling quiz status for quiz_id: {quiz_id}")
        app.logger.info(f"Form data: {request.form}")

        # Validate quiz_id
        if not quiz_id or not ObjectId.is_valid(quiz_id):
            app.logger.error(f"Invalid quiz ID format: {quiz_id}")
            return jsonify({
                'success': False,
                'message': 'Invalid quiz ID format'
            }), 400

        # Get quiz from database
        quiz = db.quizzes.find_one({'_id': ObjectId(quiz_id)})
        if not quiz:
            app.logger.error(f"Quiz not found: {quiz_id}")
            return jsonify({
                'success': False,
                'message': 'Quiz not found'
            }), 404

        # Get form data
        new_status = request.form.get('new_status')
        new_end_date = request.form.get('new_end_date')
        new_end_time = request.form.get('new_end_time', '23:59')

        # Validate status
        if new_status not in ['Open', 'Closed']:
            app.logger.error(f"Invalid status value: {new_status}")
            return jsonify({
                'success': False,
                'message': 'Invalid status value'
            }), 400

        # Prepare update data
        update_data = {'status': new_status}
        
        # Update end date if provided
        if new_end_date:
            try:
                end_datetime = datetime.strptime(f"{new_end_date} {new_end_time}", '%Y-%m-%d %H:%M')
                update_data['end_date'] = end_datetime
            except ValueError as e:
                app.logger.error(f"Invalid date format: {str(e)}")
                return jsonify({
                    'success': False,
                    'message': 'Invalid date format'
                }), 400

        # Update quiz in database
        app.logger.info(f"Updating quiz with data: {update_data}")
        result = db.quizzes.update_one(
            {'_id': ObjectId(quiz_id)},
            {'$set': update_data}
        )

        if result.modified_count > 0:
            app.logger.info(f"Successfully updated quiz status to {new_status}")
            return jsonify({
                'success': True,
                'message': f'Quiz status updated to {new_status}'
            })
        else:
            app.logger.warning(f"No changes made to quiz {quiz_id}")
            return jsonify({
                'success': False,
                'message': 'No changes made to the quiz'
            }), 400

    except Exception as e:
        app.logger.error(f"Error updating quiz status: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'Error: {str(e)}'
        }), 500
    
@teacher_bp.route('/toggle_assignment_status/<assignment_id>', methods=['POST'])
def toggle_assignment_status(assignment_id):
    try:
        new_status = request.form.get('new_status')
        new_due_date = request.form.get('new_due_date')

        if new_status not in ['Open', 'Closed']:
            return jsonify({'success': False, 'message': 'Invalid status'})

        update_data = {'status': new_status}
        
        # If a new due date is provided, update it
        if new_due_date:
            update_data['due_date'] = datetime.strptime(new_due_date, '%Y-%m-%d')

        result = db.assignments.update_one(
            {'_id': ObjectId(assignment_id)},
            {'$set': update_data}
        )

        if result.modified_count > 0:
            return jsonify({
                'success': True, 
                'message': 'Assignment status updated successfully'
            })
        else:
            return jsonify({
                'success': False, 
                'message': 'Assignment not found or no changes made'
            })

    except Exception as e:
        app.logger.error(f"Error in toggle_assignment_status: {str(e)}")
        return jsonify({
            'success': False, 
            'message': f'An error occurred: {str(e)}'
        })


@teacher_bp.route('/quiz/edit_details/<quiz_id>', methods=['POST'])
def edit_quiz_details(quiz_id):
    try:
        if not ObjectId.is_valid(quiz_id):
            return jsonify({
                'success': False,
                'message': 'Invalid quiz ID format'
            }), 400

        # Get quiz from database
        quiz = db.quizzes.find_one({'_id': ObjectId(quiz_id)})
        if not quiz:
            return jsonify({
                'success': False,
                'message': 'Quiz not found'
            }), 404

        # Get form data
        name = request.form.get('name')
        description = request.form.get('description')
        content = request.form.get('content')
        start_date = request.form.get('start_date')
        start_time = request.form.get('start_time')
        end_date = request.form.get('end_date')
        end_time = request.form.get('end_time')

        # Validate required fields
        if not all([name, content, start_date, start_time, end_date, end_time]):
            return jsonify({
                'success': False,
                'message': 'All required fields must be filled'
            }), 400

        try:
            # Convert dates and times to datetime objects
            start_datetime = datetime.strptime(f"{start_date} {start_time}", '%Y-%m-%d %H:%M')
            end_datetime = datetime.strptime(f"{end_date} {end_time}", '%Y-%m-%d %H:%M')
            
            # Validate dates
            if end_datetime <= start_datetime:
                return jsonify({
                    'success': False,
                    'message': 'End date must be after start date'
                }), 400

        except ValueError:
            return jsonify({
                'success': False,
                'message': 'Invalid date format'
            }), 400

        # Prepare update data
        update_data = {
            'name': name,
            'description': description,
            'content': content,
            'start_date': start_datetime,
            'end_date': end_datetime,
            'updated_at': datetime.now()
        }

        # Update quiz status based on new dates
        current_time = datetime.now()
        if current_time >= start_datetime and current_time <= end_datetime:
            update_data['status'] = 'Open'
        elif current_time < start_datetime:
            update_data['status'] = 'Scheduled'
        else:
            update_data['status'] = 'Closed'

        # Update the quiz
        result = db.quizzes.update_one(
            {'_id': ObjectId(quiz_id)},
            {'$set': update_data}
        )

        if result.modified_count > 0:
            return jsonify({
                'success': True,
                'message': 'Quiz updated successfully'
            })
        else:
            return jsonify({
                'success': False,
                'message': 'No changes made to the quiz'
            }), 400

    except Exception as e:
        app.logger.error(f"Error updating quiz: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'An error occurred: {str(e)}'
        }), 500

@teacher_bp.route('/online_class')
def online_class():
    username = session.get('username')
    if not username:
        flash('Please log in as a teacher to access this page.', 'warning')
        return redirect(url_for('home.index'))

    teacher = db.teacher_data.find_one({'email': username})
    if not teacher:
        flash('Teacher not found.', 'danger')
        return redirect(url_for('home.index'))

    # Check if teacher is a class teacher
    class_teacher_info = db.class_teacher.find_one({'teacher_email': username})
    is_class_teacher = bool(class_teacher_info)

    # Fetch teacher's subjects
    teacher_subjects = list(db.subject_teacher.find({'teacher_id': ObjectId(teacher['_id'])}))

    # Fetch online classes
    online_classes = list(db.online_classes.find({
        'teacher_id': ObjectId(teacher['_id'])
    }).sort('date', -1))

    # Update class status based on current time
    current_time = datetime.now()
    for class_info in online_classes:
        # Convert string date and times to datetime objects for comparison
        date_str = class_info['date']
        start_time_str = class_info['start_time']
        end_time_str = class_info['end_time']
        
        # Parse the date string
        class_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        
        # Create datetime objects for start and end times
        class_start = datetime.combine(
            class_date,
            datetime.strptime(start_time_str, '%H:%M').time()
        )
        class_end = datetime.combine(
            class_date,
            datetime.strptime(end_time_str, '%H:%M').time()
        )
        
        # Determine status
        if current_time < class_start:
            status = 'Upcoming'
        elif current_time > class_end:
            status = 'Completed'
        else:
            status = 'Ongoing'
            
        if class_info.get('status') != status:
            db.online_classes.update_one(
                {'_id': class_info['_id']},
                {'$set': {'status': status}}
            )
            class_info['status'] = status

    return render_template('teacher/online_class.html',
                         teacher=teacher,
                         teacher_subjects=teacher_subjects,
                         online_classes=online_classes,
                         is_class_teacher=is_class_teacher,
                         class_info=class_teacher_info)

@teacher_bp.route('/schedule_online_class', methods=['POST'])
def schedule_online_class():
    try:
        username = session.get('username')
        teacher = db.teacher_data.find_one({'email': username})
        
        subject_id = ObjectId(request.form['subject_id'])
        subject = db.subject_teacher.find_one({'_id': subject_id})
        
        if not subject:
            return jsonify({'success': False, 'message': 'Invalid subject selected'})
            
        # Store date as string
        date_str = request.form['date']
        
        # Convert string times to string format for storage
        start_time = request.form['start_time']
        end_time = request.form['end_time']
        
        # Generate unique meeting ID
        meeting_id = f"{subject['subject_name']}_{date_str.replace('-', '')}_{start_time.replace(':', '')}"
        meeting_id = meeting_id.lower().replace(' ', '_')
        
        # Create Jitsi meet link
        meeting_link = f"https://meet.jit.si/{meeting_id}"
        
        new_class = {
            'teacher_id': ObjectId(teacher['_id']),
            'subject_teacher_id': subject_id,
            'subject_name': subject['subject_name'],
            'class_name': subject['class_name'],
            'section': subject['section'],
            'topic': request.form['topic'],
            'date': date_str,  # Store as string
            'start_time': start_time,  # Store as string
            'end_time': end_time,      # Store as string
            'duration': int(request.form['duration']),
            'meeting_link': meeting_link,
            'status': 'Upcoming',
            'created_at': datetime.now()
        }
        
        result = db.online_classes.insert_one(new_class)
        
        if result.inserted_id:
            return jsonify({'success': True})
        else:
            return jsonify({'success': False, 'message': 'Failed to schedule class'})
            
    except Exception as e:
        app.logger.error(f"Error scheduling class: {str(e)}")
        return jsonify({'success': False, 'message': str(e)})

@teacher_bp.route('/edit_online_class', methods=['POST'])
def edit_online_class():
    try:
        class_id = request.form.get('class_id')
        subject_id = ObjectId(request.form.get('subject_id'))
        
        # Get subject details
        subject = db.subject_teacher.find_one({'_id': subject_id})
        if not subject:
            return jsonify({'success': False, 'message': 'Invalid subject selected'})
        
        # Get form data
        topic = request.form.get('topic')
        date_str = request.form.get('date')
        start_time = request.form.get('start_time')
        end_time = request.form.get('end_time')
        duration = int(request.form.get('duration'))
        
        # Generate new meeting ID
        meeting_id = f"{subject['subject_name']}_{date_str.replace('-', '')}_{start_time.replace(':', '')}"
        meeting_id = meeting_id.lower().replace(' ', '_')
        meeting_link = f"https://meet.jit.si/{meeting_id}"
        
        # Update data
        update_data = {
            'subject_teacher_id': subject_id,
            'subject_name': subject['subject_name'],
            'class_name': subject['class_name'],
            'section': subject['section'],
            'topic': topic,
            'date': date_str,
            'start_time': start_time,
            'end_time': end_time,
            'duration': duration,
            'meeting_link': meeting_link,
            'updated_at': datetime.now()
        }
        
        # Update class status based on new dates
        current_time = datetime.now()
        class_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        class_start = datetime.combine(class_date, datetime.strptime(start_time, '%H:%M').time())
        class_end = datetime.combine(class_date, datetime.strptime(end_time, '%H:%M').time())
        
        if current_time < class_start:
            update_data['status'] = 'Upcoming'
        elif current_time > class_end:
            update_data['status'] = 'Completed'
        else:
            update_data['status'] = 'Ongoing'
        
        result = db.online_classes.update_one(
            {'_id': ObjectId(class_id)},
            {'$set': update_data}
        )
        
        if result.modified_count > 0:
            return jsonify({'success': True})
        else:
            return jsonify({'success': False, 'message': 'No changes made to the class'})
            
    except Exception as e:
        app.logger.error(f"Error updating online class: {str(e)}")
        return jsonify({'success': False, 'message': str(e)})

@teacher_bp.route('/delete_online_class/<class_id>', methods=['POST'])
def delete_online_class(class_id):
    try:
        if not ObjectId.is_valid(class_id):
            return jsonify({'success': False, 'message': 'Invalid class ID format'})
            
        # Find the class first to check its status
        online_class = db.online_classes.find_one({'_id': ObjectId(class_id)})
        
        if not online_class:
            return jsonify({'success': False, 'message': 'Class not found'})
            
        # Check if the class is completed
        if online_class.get('status') == 'Completed':
            return jsonify({'success': False, 'message': 'Cannot delete completed classes'})
        
        # Delete the class
        result = db.online_classes.delete_one({'_id': ObjectId(class_id)})
        
        if result.deleted_count > 0:
            return jsonify({
                'success': True,
                'message': 'Class deleted successfully'
            })
        else:
            return jsonify({
                'success': False,
                'message': 'Failed to delete class'
            }), 400
            
    except Exception as e:
        app.logger.error(f"Error deleting online class: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'An error occurred: {str(e)}'
        }), 500

@teacher_bp.route('/check_class_schedule_conflict', methods=['POST'])
def check_class_schedule_conflict():
    try:
        data = request.json
        date = data.get('date')
        start_time = data.get('start_time')
        end_time = data.get('end_time')
        subject_id = data.get('subject_id')
        class_id = data.get('class_id', None)  # For editing existing class
        
        # Get subject details to check conflicts for the same class
        subject = db.subject_teacher.find_one({'_id': ObjectId(subject_id)})
        if not subject:
            return jsonify({'success': False, 'message': 'Invalid subject selected'})
        
        # Convert times to datetime for comparison
        class_date = datetime.strptime(date, '%Y-%m-%d').date()
        new_start = datetime.combine(class_date, datetime.strptime(start_time, '%H:%M').time())
        new_end = datetime.combine(class_date, datetime.strptime(end_time, '%H:%M').time())
        
        # Query to find conflicting classes
        query = {
            'class_name': subject['class_name'],
            'section': subject['section'],
            'date': date,
            '$or': [
                {
                    'start_time': {'$lt': end_time},
                    'end_time': {'$gt': start_time}
                }
            ]
        }
        
        # Exclude current class when editing
        if class_id:
            query['_id'] = {'$ne': ObjectId(class_id)}
        
        conflicting_class = db.online_classes.find_one(query)
        
        if conflicting_class:
            return jsonify({
                'success': False,
                'message': f"Schedule conflict: There is already a class scheduled for {subject['class_name']} {subject['section']} from {conflicting_class['start_time']} to {conflicting_class['end_time']}"
            })
            
        return jsonify({'success': True})
        
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})