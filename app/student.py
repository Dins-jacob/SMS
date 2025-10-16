from flask import Blueprint, render_template, request, redirect, url_for, session, flash, jsonify, make_response, send_file, current_app
from pymongo import MongoClient
from datetime import datetime, timedelta
from werkzeug.utils import secure_filename
from app import app
import pandas as pd
import os
import stripe
from bson import ObjectId
import io
import json  # Add this import here with other imports
from reportlab.lib.pagesizes import letter, A4
from reportlab.pdfgen import canvas
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from app.utils import login_required
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.colors import HexColor
import google.generativeai as genai

from dotenv import load_dotenv
load_dotenv()
GOOGLE_API_KEY = os.getenv('GOOGLE_API_KEY')


stripe.api_key = 'sk_test_51PpROj055fnVuCXwoJZs3mcliywEuMVHx8gcqAPdIeeX5nRNty6GH6Dz5QdFvS6iV2O3GaLTWeUwxD1V9BHM3fdS00XKJBgORh'

# Configure Gemini
genai.configure(api_key=GOOGLE_API_KEY)
model = genai.GenerativeModel('gemini-2.0-flash-thinking-exp')

student_bp = Blueprint('student', __name__)

client = MongoClient('mongodb+srv://antonthomas:antonthomas@cluster0.dc87twj.mongodb.net/sms?retryWrites=true&w=majority&appName=Cluster0')
db = client.sms
collection = db.student_data
fee_collection = db.fee
collection_subscriptions = db.subscriptions
student_notifications_collection = db.student_notifications
student_performance_collection = db.student_performance

from .ml_analysis import preprocess_data, train_model, analyze_student_performance
import pandas as pd

def get_applicable_feedback_forms(student):
    student_class = student['class']
    print("student_class", student_class)
    section = get_section_for_class(student_class)
    print("student_section", section)
    
    feedback_query = {
        'status': True,
        '$or': [
            {'applicability': 'all_students'},
            {'$and': [
                {'applicability': 'class_specific'},
                {'class_ids': {'$in': [str(student_class), student_class]}}
            ]},
            {'$and': [
                {'applicability': 'section_specific'},
                {'sections': {'$in': [section, section.lower()]}}
            ]}
        ]
    }
    
    feedback_forms = list(db.feedback.find(feedback_query))
    print("feedback_forms", feedback_forms)
    
    # Filter out feedback forms that the student has already completed
    completed_feedback_ids = student.get('completed_feedback', [])
    feedback_forms = [form for form in feedback_forms if str(form['_id']) not in completed_feedback_ids]
    
    # Convert ObjectId to string for each form
    for form in feedback_forms:
        form['_id'] = str(form['_id'])
    
    return feedback_forms

@student_bp.route('/student_index')
@login_required
def student_index():
    if session.get('username') and session.get('role') == 'student':
        student = db.student_data.find_one({'email': session.get('username')})
        current_time = datetime.now()
        
        # Fetch fee information for the student
        fees_query = {
            '$and': [
                {'status': 'Active'},
                {'$or': [
                    {'applicability': 'all_students'},
                    {'$and': [
                        {'applicability': 'class_specific'},
                        {'class_ids': {'$in': [f"{student['class']} {student['division']}"]}}
                    ]}
                ]}
            ]
        }
        
        # Fetch fees and convert ObjectId to string for each fee
        all_fees = list(fee_collection.find(fees_query))
        
        # Fetch paid fees for the current student
        paid_fees = db.fee_payment.find({'username': session.get('username'), 'status': 'paid'})
        paid_fee_ids = [str(fee['fee_id']) for fee in paid_fees]
        
        # Filter out paid fees
        fees = [fee for fee in all_fees if str(fee['_id']) not in paid_fee_ids]
        
        for fee in fees:
            fee['_id'] = str(fee['_id'])
        
        # Convert due_date strings to datetime objects and calculate days until due
        for fee in fees:
            if 'due_date' in fee:
                if isinstance(fee['due_date'], str):
                    fee['due_date'] = datetime.strptime(fee['due_date'], '%Y-%m-%d').date()
                fee['days_until_due'] = (fee['due_date'] - current_time.date()).days

        # Perform performance analysis
        try:
            student_id = student['_id']
            
            # Fetch submissions (assignments)
            submissions = list(db.submissions.find({'student_id': student_id}))
            
            # Fetch exam marks
            exam_marks = list(db.exam_marks.find({'student_id': ObjectId(student_id)}))
            
            # Fetch attendance records
            attendance_records = list(db.attendance.find({'adm_no': student['adm_no']}))
            
            # Calculate average assignment score (convert from 6-point scale to 100-point scale)
            if submissions:
                total_assignment_score = sum(submission.get('mark', 0) for submission in submissions)
                avg_assignment_score = (total_assignment_score / (len(submissions) * 6)) * 100
            else:
                avg_assignment_score = 0
            
            # Calculate average exam score
            if exam_marks:
                total_exam_score = sum(float(mark['marks']) for mark in exam_marks if 'marks' in mark)
                avg_exam_score = total_exam_score / len(exam_marks)
            else:
                avg_exam_score = 0
            
            # Calculate attendance rate
            attendance_rate = calculate_attendance_percentage(attendance_records)
            
            # Predict performance
            predicted_performance = predict_performance(avg_assignment_score, avg_exam_score, attendance_rate)
            
            # Assess risk level
            risk_level = assess_risk(predicted_performance)
            
            # Generate detailed suggestions
            suggestions = generate_detailed_suggestions(avg_assignment_score, avg_exam_score, attendance_rate, predicted_performance)
            
            # Prepare performance data for storage
            performance_data = {
                'student_id': student['_id'],
                'student_name': student['name'],
                'student_email': student['email'],
                'student_class': f"{student['class']} {student['division']}",
                'avg_assignment_score': round(avg_assignment_score, 2),
                'avg_exam_score': round(avg_exam_score, 2),
                'attendance_rate': round(attendance_rate, 2),
                'predicted_performance': round(predicted_performance, 2),
                'risk_level': risk_level,
                'last_updated': datetime.now()
            }

            # Update or insert performance data
            student_performance_collection.update_one(
                {'student_id': student['_id']},
                {'$set': performance_data},
                upsert=True
            )
            
            # Prepare analysis result
            analysis_result = {
                'avg_assignment_score': round(avg_assignment_score, 2),
                'avg_exam_score': round(avg_exam_score, 2),
                'attendance_rate': round(attendance_rate, 2),
                'predicted_performance': round(predicted_performance, 2),
                'risk_level': risk_level,
                'suggestions': suggestions
            }
            
        except Exception as e:
            app.logger.error(f"Error in performance analysis: {str(e)}")
            analysis_result = {"error": f"An error occurred during analysis: {str(e)}"}

        # Get applicable feedback forms
        feedback_forms = get_applicable_feedback_forms(student)

        return render_template('student/index.html', student=student, current_time=current_time, 
                               fees=fees, feedback_forms=feedback_forms, analysis_result=analysis_result)
    else:
        flash('Please log in as a student to access the dashboard.', 'warning')
        return redirect(url_for('home.index'))


def get_section_for_class(class_number):
    if isinstance(class_number, str):
        class_number = int(class_number)
    
    if 1 <= class_number <= 4:
        return 'LP'
    elif 5 <= class_number <= 7:
        return 'UP'
    elif 8 <= class_number <= 10:
        return 'HS'
    else:
        return None

@student_bp.route('/submit_feedback', methods=['POST'])
def submit_feedback():
    if session.get('username') and session.get('role') == 'student':
        student = db.student_data.find_one({'email': session.get('username')})
        feedback_id = request.form.get('feedback_id')
        responses = request.form.getlist('responses[]')
        
        # Fetch the feedback form to get the questions
        feedback_form = db.feedback.find_one({'_id': ObjectId(feedback_id)})
        
        if not feedback_form:
            flash('Feedback form not found.', 'error')
            return redirect(url_for('student.student_index'))
        
        # Create a list of question-response pairs
        question_responses = []
        for question, response in zip(feedback_form['questions'], responses):
            question_responses.append({
                'question': question['text'],
                'response': response
            })
        
        feedback_response = {
            'student_id': student['_id'],
            'feedback_id': ObjectId(feedback_id),
            'name': student['name'],
            'adm_no': student['adm_no'],  # Add admission number
            'class': student['class'],
            'division': student['division'],
            'question_responses': question_responses,
            'submitted_at': datetime.now()
        }
        
        db.feedback_responses.insert_one(feedback_response)
        
        # Update the student's completed_feedback list
        db.student_data.update_one(
            {'_id': student['_id']},
            {'$addToSet': {'completed_feedback': feedback_id}}
        )
        
        flash('Feedback submitted successfully!', 'success')
        return redirect(url_for('student.student_index'))
    else:
        flash('Please log in as a student to submit feedback.', 'warning')
        return redirect(url_for('home.index'))

# Helper functions (make sure these are defined)
def calculate_attendance_percentage(attendance_records):
    total_days = len(attendance_records)
    present_days = sum(1 for record in attendance_records if record['fn_status'] == 'X' or record['an_status'] == 'X')
    return (present_days / total_days) * 100 if total_days > 0 else 0

def calculate_final_grade(assignment_mark, exam_marks, attendance_records):
    exam_average = sum(mark['mark'] for mark in exam_marks) / len(exam_marks) if exam_marks else 0
    attendance_percentage = calculate_attendance_percentage(attendance_records)
    
    final_grade = (0.3 * assignment_mark) + (0.5 * exam_average) + (0.2 * attendance_percentage)
    return final_grade


@student_bp.route('/student_profile')
def student_profile():
    username = session.get('username')

    if not username:
        return redirect(url_for('home.index'))

    student = collection.find_one({'email': username})

    if not student:
        flash('Student data not found.', 'danger')
        return redirect(url_for('home.index'))

    current_time = datetime.now()
    return render_template('student/student_profile.html', student=student, current_time=current_time)

@student_bp.route('/update_student_profile', methods=['POST'])
def update_student_profile():
    username = session.get('username')

    if not username:
        return redirect(url_for('home.index'))

    updated_data = {
        'dob': request.form.get('dob'),
        'blood_group': request.form.get('blood_group'),
        'address': request.form.get('address'),
        'city': request.form.get('city'),
        'state': request.form.get('state'),
        'zip': request.form.get('zip'),
        'phone': request.form.get('phone'),
        'father_name': request.form.get('father_name'),
        'father_occupation': request.form.get('father_occupation'),
        'father_phone': request.form.get('father_phone'),
        'mother_name': request.form.get('mother_name'),
        'mother_occupation': request.form.get('mother_occupation'),
        'mother_phone': request.form.get('mother_phone'),
    }

    try:
        result = collection.update_one({'email': username}, {'$set': updated_data})
        if result.modified_count > 0:
            flash('Profile updated successfully!', 'success')
        else:
            flash('No changes made or update failed.', 'warning')
    except Exception as e:
        flash(f'An error occurred: {str(e)}', 'danger')

    return redirect(url_for('student.student_profile'))

@student_bp.route('/update_profile_picture', methods=['POST'])
def update_profile_picture():
    username = session.get('username')

    if not username:
        return redirect(url_for('home.index'))

    if 'profile_picture' not in request.files:
        flash('No file part', 'danger')
        return redirect(url_for('student.student_profile'))

    file = request.files['profile_picture']

    if file.filename == '':
        flash('No selected file', 'danger')
        return redirect(url_for('student.student_profile'))

    if file and allowed_file_image(file.filename):
        filename = secure_filename(file.filename)
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        collection.update_one({'email': username}, {'$set': {'profile_picture': filename}})
        flash('Profile picture updated successfully!', 'success')
    else:
        flash('Invalid file type', 'danger')

    return redirect(url_for('student.student_profile'))

def allowed_file_image(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in {'png', 'jpg', 'jpeg', 'gif'}


@student_bp.route('/create-checkout-session', methods=['POST'])
def create_checkout_session():
    amount = int(request.form.get('amount', 1000))  # Amount in paise
    fee_category = request.form.get('fee_category')
    fee_id = request.form.get('fee_id')
    user_id = session.get("username")  # Using username as user_id

    if not user_id:
        flash('User not logged in', 'error')
        return redirect(url_for('student.student_index'))

    try:
        checkout_session = stripe.checkout.Session.create(
            payment_method_types=['card'],
            line_items=[
                {
                    'price_data': {
                        'currency': 'inr',
                        'unit_amount': amount,
                        'product_data': {
                            'name': f'Fee Payment - {fee_category}',
                        },
                    },
                    'quantity': 1,
                },
            ],
            mode='payment',
            success_url=url_for('student.payment_success', _external=True) + '?session_id={CHECKOUT_SESSION_ID}',
            cancel_url=url_for('student.payment_cancel', _external=True),
        )
        
        # Insert payment details into fee_payment collection
        db.fee_payment.insert_one({
            'username': user_id,
            'amount': amount / 100,  # Convert paise to rupees
            'fee_category': fee_category,
            'date': datetime.utcnow(),
            'fee_id': fee_id,
            'status': 'pending',
            'session_id': checkout_session.id  # Add session_id to the document
        })
        
        # Redirect to Stripe's checkout page
        return redirect(checkout_session.url, code=303)
    except Exception as e:
        flash(f'An error occurred: {str(e)}', 'error')
        return redirect(url_for('student.student_index'))

@student_bp.route('/payment-success')
def payment_success():
    session_id = request.args.get('session_id')
    if not session_id:
        flash('No session ID provided.', 'error')
        return redirect(url_for('student.student_index'))

    try:
        stripe_session = stripe.checkout.Session.retrieve(session_id)
        if stripe_session.payment_status == 'paid':
            # Retrieve the payment details from fee_payment
            payment_details = db.fee_payment.find_one({'session_id': session_id})
            
            if payment_details:
                # Update payment status in fee_payment
                db.fee_payment.update_one(
                    {'session_id': session_id},
                    {'$set': {'status': 'paid'}}
                )
                
                flash('Payment successful!', 'success')
            else:
                flash('Payment details not found', 'error')
        else:
            flash('Payment not completed.', 'warning')
    except stripe.error.StripeError as e:
        flash(f'An error occurred: {str(e)}', 'error')
        return redirect(url_for('student.student_index'))
    
    return render_template('student/success.html')

@student_bp.route('/payment-cancel')
def payment_cancel():
    return render_template('student/cancel.html')

@student_bp.route('/student_attendance')
def student_attendance():
    username = session.get('username')

    if not username:
        return redirect(url_for('home.index'))

    student = collection.find_one({'email': username})
    if not student:
        flash('Student not found.', 'danger')
        return redirect(url_for('student.student_index'))

    attendance_reports = list(db.attendance.find({'adm_no': student['adm_no']}))

    if not attendance_reports:
        flash('No attendance records found.', 'info')

    current_time = datetime.now()
    return render_template('student/student_attendance.html', 
                           attendance_reports=attendance_reports, 
                           student=student,
                           current_time=current_time)
@student_bp.route('/get_attendance_status')
def get_attendance_status():
    username = session.get('username')
    date = request.args.get('date')

    if not username:
        return jsonify({'success': False, 'message': 'User not logged in'})

    student = collection.find_one({'email': username})
    if not student:
        return jsonify({'success': False, 'message': 'Student not found'})

    attendance_record = db.attendance.find_one({'adm_no': student['adm_no'], 'date': date})

    if not attendance_record:
        return jsonify({'success': False, 'attendance': []})

    attendance_status = {
        '_id': str(attendance_record['_id']),
        'date': attendance_record['date'],
        'class': attendance_record['class'],
        'division': attendance_record['division'],
        'student_id': str(attendance_record['student_id']),
        'adm_no': attendance_record['adm_no'],
        'name': attendance_record['name'],
        'fn_status': attendance_record['fn_status'],
        'an_status': attendance_record['an_status'],
        'updated_at': attendance_record['updated_at']
    }

    return jsonify({'success': True, 'attendance': [attendance_status]})
@student_bp.route('/get_attendance_dates')
def get_attendance_dates():
    username = session.get('username')

    if not username:
        return jsonify({'success': False, 'message': 'User not logged in'})

    student = collection.find_one({'email': username})
    if not student:
        return jsonify({'success': False, 'message': 'Student not found'})

    attendance_records = db.attendance.find({'adm_no': student['adm_no']})
    attendance_dates = [record['date'] for record in attendance_records]

    return jsonify({'success': True, 'attendance_dates': attendance_dates})

@student_bp.route('/get_attendance_report')
def get_attendance_report():
    try:
        username = session.get('username')

        if not username:    
            return jsonify({'success': False, 'message': 'User not logged in'})

        student = db.student_data.find_one({'email': username})
        if not student:
            return jsonify({'success': False, 'message': 'Student not found'})

        # Find the first and last attendance records for the student
        first_attendance = db.attendance.find_one({'adm_no': student['adm_no']}, sort=[('date', 1)])
        last_attendance = db.attendance.find_one({'adm_no': student['adm_no']}, sort=[('date', -1)])


        if not first_attendance or not last_attendance:
            return jsonify({'success': False, 'message': 'No attendance records found for the student.'})

        actual_start_date = first_attendance['date']
        actual_end_date = last_attendance['date']

        # Query the database for attendance records within the actual date range
        attendance_records = list(db.attendance.find({
            'adm_no': student['adm_no'],
            'date': {'$gte': actual_start_date, '$lte': actual_end_date}
        }))
        
        if not attendance_records:
            return jsonify({'success': False, 'message': 'No attendance records found for the student.'})

        # Initialize a dictionary to store student attendance
        attendance_report = []
        total_days = 0
        present_days = 0

        for record in attendance_records:
            attendance_status = {
                '_id': str(record['_id']),
                'date': record['date'],
                'class': record['class'],
                'division': record['division'],
                'student_id': str(record['student_id']),
                'adm_no': record['adm_no'],
                'name': record['name'],
                'fn_status': record['fn_status'],
                'an_status': record['an_status'],
                'updated_at': record['updated_at']
            }
            attendance_report.append(attendance_status)
            total_days += 1
            if record['fn_status'] == 'X' or record['an_status'] == 'X':
                present_days += 1
            elif record['fn_status'] == 'A' and record['an_status'] == 'A':
                pass  # Both FN and AN are absent, do not count as present
            else:
                present_days += 1  # If either FN or AN is present, count as present

        attendance_percentage = (present_days / total_days) * 100 if total_days > 0 else 0

        print({
            'success': True,
            'attendance_report': attendance_report,
            'attendance_percentage': round(attendance_percentage, 2),
            'start_date': actual_start_date,
            'end_date': actual_end_date
        })
        return jsonify({
            'success': True,
            'class': student['class'],
            'division': student['division'],
            'attendance_report': attendance_report,
            'attendance_percentage': round(attendance_percentage, 2),
            'start_date': actual_start_date,
            'end_date': actual_end_date
        })
    except Exception as e:
        app.logger.error(f"Error loading attendance report: {str(e)}")
        return jsonify({'success': False, 'message': 'An error occurred while loading attendance report. Please try again.'})

@student_bp.route('/download_attendance_pdf')
def download_attendance_pdf():
    if session.get('username') and session.get('role') == 'student':
        student = collection.find_one({'email': session.get('username')})
        
        # Fetch attendance report data
        response = get_attendance_report()
        data = response.get_json()
        
        if data['success']:
            # Calculate total_days and present_days
            attendance_report = data['attendance_report']
            total_days = len(attendance_report)
            present_days = sum(1 for record in attendance_report if record['fn_status'] == 'X' or record['an_status'] == 'X')
            
            # Create a PDF buffer
            buffer = io.BytesIO()
            
            # Create the PDF object with A4 size and better margins
            doc = SimpleDocTemplate(
                buffer,
                pagesize=A4,
                rightMargin=50,
                leftMargin=50,
                topMargin=50,
                bottomMargin=30
            )
            
            # Container for the 'Flowable' objects
            elements = []
            
            # Custom styles
            styles = getSampleStyleSheet()
            styles.add(ParagraphStyle(
                name='SchoolTitle',
                parent=styles['Heading1'],
                fontSize=24,
                spaceAfter=30,
                alignment=TA_CENTER,
                textColor=HexColor('#1a237e'),
                fontName='Helvetica-Bold'
            ))
            
            # Title
            elements.append(Paragraph("Scholarch", styles['SchoolTitle']))
            elements.append(Paragraph("Attendance Report", styles['Heading2']))
            
            # Add decorative line
            elements.append(HRFlowable(
                width="90%",
                thickness=2,
                color=HexColor('#1a237e'),
                spaceBefore=10,
                spaceAfter=20
            ))

            # Student Information with better styling
            student_info = [
                ["Student Name:", student['name'], "Class:", f"{data['class']} {data['division']}"],
                ["Admission No:", student['adm_no'], "Period:", f"{data['start_date']} to {data['end_date']}"],
            ]
            t = Table(student_info, colWidths=[1.5*inch, 2*inch, 1.5*inch, 2*inch])
            t.setStyle(TableStyle([
                ('BACKGROUND', (0,0), (-1,-1), HexColor('#f3f4f6')),
                ('TEXTCOLOR', (0,0), (-1,-1), HexColor('#1a237e')),
                ('ALIGN', (0,0), (-1,-1), 'LEFT'),
                ('FONTNAME', (0,0), (-1,-1), 'Helvetica-Bold'),
                ('FONTSIZE', (0,0), (-1,-1), 10),
                ('TOPPADDING', (0,0), (-1,-1), 12),
                ('BOTTOMPADDING', (0,0), (-1,-1), 12),
                ('GRID', (0,0), (-1,-1), 1, HexColor('#e0e0e0')),
            ]))
            elements.append(t)
            elements.append(Spacer(1, 20))

            # Attendance Summary with improved styling
            elements.append(Paragraph("Attendance Summary", styles['Heading3']))
            elements.append(Spacer(1, 10))
            
            attendance_summary = [
                ["Total Days", "Present", "Absent", "Percentage"],
                [str(total_days), str(present_days), str(total_days - present_days), f"{data['attendance_percentage']}%"]
            ]
            summary_table = Table(attendance_summary, colWidths=[1.75*inch]*4)
            summary_table.setStyle(TableStyle([
                ('BACKGROUND', (0,0), (-1,0), HexColor('#1a237e')),
                ('TEXTCOLOR', (0,0), (-1,0), colors.white),
                ('ALIGN', (0,0), (-1,-1), 'CENTER'),
                ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
                ('FONTSIZE', (0,0), (-1,-1), 10),
                ('TOPPADDING', (0,0), (-1,-1), 12),
                ('BOTTOMPADDING', (0,0), (-1,-1), 12),
                ('BACKGROUND', (0,1), (-1,-1), HexColor('#f3f4f6')),
                ('GRID', (0,0), (-1,-1), 1, HexColor('#e0e0e0')),
            ]))
            elements.append(summary_table)
            elements.append(Spacer(1, 20))

            # Detailed Attendance with improved styling
            elements.append(Paragraph("Detailed Attendance", styles['Heading3']))
            elements.append(Spacer(1, 10))

            detailed_attendance = [['Date', 'Forenoon', 'Afternoon']]
            for record in attendance_report:
                detailed_attendance.append([
                    record['date'],
                    'Present' if record['fn_status'] == 'X' else 'Absent',
                    'Present' if record['an_status'] == 'X' else 'Absent'
                ])

            detailed_table = Table(detailed_attendance, colWidths=[2.33*inch]*3)
            detailed_table.setStyle(TableStyle([
                ('BACKGROUND', (0,0), (-1,0), HexColor('#1a237e')),
                ('TEXTCOLOR', (0,0), (-1,0), colors.white),
                ('ALIGN', (0,0), (-1,-1), 'CENTER'),
                ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
                ('FONTSIZE', (0,0), (-1,-1), 10),
                ('TOPPADDING', (0,0), (-1,-1), 8),
                ('BOTTOMPADDING', (0,0), (-1,-1), 8),
                ('BACKGROUND', (0,1), (-1,-1), HexColor('#f3f4f6')),
                ('GRID', (0,0), (-1,-1), 1, HexColor('#e0e0e0')),
                ('ROWBACKGROUNDS', (0,1), (-1,-1), [HexColor('#f3f4f6'), HexColor('#ffffff')]),
            ]))
            elements.append(detailed_table)

            # Footer with signature line
            elements.append(Spacer(1, 30))
            elements.append(HRFlowable(
                width="90%",
                thickness=1,
                color=HexColor('#1a237e'),
                spaceBefore=10,
                spaceAfter=10
            ))
            elements.append(Paragraph(
                "This is a computer-generated report and does not require a signature.",
                ParagraphStyle(
                    'Footer',
                    parent=styles['Normal'],
                    alignment=TA_CENTER,
                    textColor=HexColor('#666666'),
                    fontSize=8
                )
            ))
            
            # Build the PDF
            doc.build(elements)
            buffer.seek(0)
            
            # Send the PDF as a downloadable file
            return send_file(buffer, as_attachment=True, download_name=f"attendance_report_{student['adm_no']}.pdf", mimetype='application/pdf')
        
        flash('Unable to generate attendance report.', 'error')
        return redirect(url_for('student.student_attendance'))
    
    flash('Please log in as a student to access this page.', 'warning')
    return redirect(url_for('home.index'))

@student_bp.route('/upload_assignments')
def upload_assignments():
    if session.get('username') and session.get('role') == 'student':
        student = collection.find_one({'email': session.get('username')})
        return render_template('student/upload_assignments.html', student=student)
    else:
        flash('Please log in as a student to access this page.', 'warning')
        return redirect(url_for('home.index'))

@student_bp.route('/get_subjects')
def get_subjects():
    if session.get('username'):
        try:
            student = collection.find_one({'email': session.get('username')})
            student_class = f"{student['class']} {student['division']}"  # Format: "8 A"
            
            # Query the subject_teacher collection directly with the class_name
            subjects = list(db.subject_teacher.find({'class_name': student_class}))
            
            # Process the subjects list
            processed_subjects = []
            for subject in subjects:
                processed_subject = {
                    'id': str(subject['subject_id']),
                    'name': subject['subject_name'],
                    'teacher_name': subject['teacher_name']
                }
                processed_subjects.append(processed_subject)
            
            return jsonify({
                'success': True, 
                'subjects': processed_subjects
            })
            
        except Exception as e:
            print(f"Error in get_subjects: {str(e)}")  # For debugging
            return jsonify({
                'success': False, 
                'message': 'Error loading subjects. Please try again later.'
            }), 500
            
    return jsonify({
        'success': False, 
        'message': 'Unauthorized'
    }), 401

@student_bp.route('/get_assignments')
def get_assignments():
    if session.get('username'):
        subject_id = request.args.get('subject_id')
        if not subject_id:
            return jsonify({'success': False, 'message': 'Subject ID is required'}), 400

        try:
            # Get the current student's information
            student = db.student_data.find_one({'email': session.get('username')})
            student_id = student['_id']
            student_class = student['class']
            student_division = student['division']
            student_academic_year = student.get('academic_year')  # Get student's academic year

            # Construct the class_name string
            class_name = f"{student_class} {student_division}"

            # Fetch assignments for the given subject, student's class, and matching academic year
            assignments = list(db.assignments.find({
                'subject_id': ObjectId(subject_id),
                'class_name': class_name,
                'academic_year': student_academic_year  # Add academic year filter
            }))

            assignments_data = []
            for assignment in assignments:
                # Fetch the subject details
                subject = db.subject_collection.find_one({'_id': ObjectId(subject_id)})
                
                # Check submission status
                submission = db.submissions.find_one({
                    'student_id': student_id,
                    'assignment_id': assignment['_id']
                })

                # Determine status based on assignment status and due date
                if assignment.get('status') == 'Closed':
                    status = 'Closed'
                elif assignment['due_date'] < datetime.now():
                    status = 'Overdue'
                else:
                    status = 'Open'

                uploaded_file = submission['file_path'].split('/')[-1] if submission else None
                mark = submission.get('mark') if submission else None

                assignment_data = {
                    'id': str(assignment['_id']),
                    'title': assignment['title'],
                    'description': assignment['description'],
                    'due_date': assignment['due_date'].strftime('%Y-%m-%d'),
                    'status': status,
                    'subject_name': subject['name'] if subject else 'Unknown Subject',
                    'uploaded_file': uploaded_file,
                    'mark': mark
                }
                assignments_data.append(assignment_data)

            return jsonify({'success': True, 'assignments': assignments_data})
        except Exception as e:
            app.logger.error(f"Error loading assignments: {str(e)}")
            return jsonify({'success': False, 'message': 'An error occurred while loading assignments. Please try again.'}), 500
    return jsonify({'success': False, 'message': 'Unauthorized'}), 401

import os
from werkzeug.utils import secure_filename

from flask import send_file
import os

@student_bp.route('/view_uploaded_file/<assignment_id>')
def view_uploaded_file(assignment_id):
    if session.get('username'):
        student = db.student_data.find_one({'email': session.get('username')})
        student_id = student['_id']

        submission = db.submissions.find_one({
            'student_id': student_id,
            'assignment_id': ObjectId(assignment_id)
        })

        if submission and os.path.exists(submission['file_path']):
            return send_file(submission['file_path'], as_attachment=False)
        else:
            return "File not found", 404
    return "Unauthorized", 401

@student_bp.route('/upload_assignment', methods=['POST'])
def upload_assignment():
    if session.get('username'):
        assignment_id = request.form.get('assignmentId')
        file = request.files.get('assignmentFile')
        
        if not assignment_id or not file:
            return jsonify({'success': False, 'message': 'Missing assignment ID or file'}), 400

        student = db.student_data.find_one({'email': session.get('username')})
        student_id = student['_id']

        # Check if a submission already exists
        existing_submission = db.submissions.find_one({
            'student_id': student_id,
            'assignment_id': ObjectId(assignment_id)
        })

        if existing_submission:
            # Delete the old file if it exists
            if os.path.exists(existing_submission['file_path']):
                os.remove(existing_submission['file_path'])

        # Save the new file
        filename = secure_filename(file.filename)
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(file_path)

        submission_data = {
            'student_id': student_id,
            'assignment_id': ObjectId(assignment_id),
            'file_path': file_path,
            'submitted_at': datetime.now()
        }

        if existing_submission:
            # Update existing submission
            db.submissions.update_one(
                {'_id': existing_submission['_id']},
                {'$set': submission_data}
            )
        else:
            # Create new submission
            db.submissions.insert_one(submission_data)

        return jsonify({'success': True, 'message': 'Assignment uploaded successfully', 'filename': filename})
    return jsonify({'success': False, 'message': 'Unauthorized'}), 401

def allowed_file(filename):
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


@student_bp.route('/paid_fees_student')
def paid_fees_student():
    if session.get('username') and session.get('role') == 'student':
        student = collection.find_one({'email': session.get('username')})
        current_time = datetime.now()
        
        # Fetch only paid fees for the current student
        paid_fees = list(db.fee_payment.find({
            'username': session.get('username'),
            'status': 'paid'
        }))
        
        # Fetch the corresponding fee details and add them to paid_fees
        for paid_fee in paid_fees:
            fee_details = fee_collection.find_one({'_id': ObjectId(paid_fee['fee_id'])})
            if fee_details:
                paid_fee['category_name'] = fee_details.get('category_name')
                paid_fee['description'] = fee_details.get('description')
            else:
                paid_fee['category_name'] = 'Unknown'
                paid_fee['description'] = 'Fee details not found'
        
        return render_template('student/paid_fees_student.html', 
                               student=student, 
                               current_time=current_time, 
                               paid_fees=paid_fees)
    else:
        flash('Please log in as a student to access this page.', 'warning')
        return redirect(url_for('home.index'))


@student_bp.route('/view_fees_student')
def view_fees_student():
    if session.get('username') and session.get('role') == 'student':
        student = collection.find_one({'email': session.get('username')})
        current_time = datetime.now()
        
        # Fetch fee information for the student
        fees_query = {
            '$and': [
                {'status': 'Active'},
                {'$or': [
                    {'applicability': 'all_students'},
                    {'$and': [
                        {'applicability': 'class_specific'},
                        {'class_ids': {'$in': [f"{student['class']} {student['division']}"]}}
                    ]}
                ]}
            ]
        }
        
        # Fetch fees and convert ObjectId to string for each fee
        all_fees = list(fee_collection.find(fees_query))
        
        # Fetch paid fees for the current student
        paid_fees = db.fee_payment.find({'username': session.get('username'), 'status': 'paid'})
        paid_fee_ids = [str(fee['fee_id']) for fee in paid_fees]
        
        # Filter out paid fees
        fees = [fee for fee in all_fees if str(fee['_id']) not in paid_fee_ids]
        
        for fee in fees:
            fee['_id'] = str(fee['_id'])
        
        # Convert due_date strings to datetime objects and calculate days until due
        for fee in fees:
            if 'due_date' in fee:
                if isinstance(fee['due_date'], str):
                    fee['due_date'] = datetime.strptime(fee['due_date'], '%Y-%m-%d').date()
                fee['days_until_due'] = (fee['due_date'] - current_time.date()).days
        
        return render_template('student/view_fees_student.html', student=student, current_time=current_time, fees=fees)
    else:
        flash('Please log in as a student to access this page.', 'warning')
        return redirect(url_for('home.index'))
    
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib import colors

from reportlab.lib.enums import TA_CENTER

from reportlab.lib.enums import TA_RIGHT

@student_bp.route('/generate_fee_report', methods=['POST'])
def generate_fee_report():
    if session.get('username') and session.get('role') == 'student':
        try:
            fee_id = request.form.get('fee_id')
            student = collection.find_one({'email': session.get('username')})
            fee_payment = db.fee_payment.find_one({'_id': ObjectId(fee_id)})
            
            if not fee_payment:
                flash('Fee payment record not found.', 'error')
                return redirect(url_for('student.paid_fees_student'))
            
            # Create PDF buffer
            buffer = io.BytesIO()
            
            # Create the PDF object
            doc = SimpleDocTemplate(
                buffer,
                pagesize=letter,
                rightMargin=50,
                leftMargin=50,
                topMargin=50,
                bottomMargin=30
            )
            
            # Container for elements
            elements = []
            
            # Custom styles
            styles = getSampleStyleSheet()
            styles.add(ParagraphStyle(
                name='SchoolTitle',
                parent=styles['Heading1'],
                fontSize=24,
                spaceAfter=30,
                alignment=TA_CENTER,
                textColor=colors.HexColor('#1a237e'),
                fontName='Helvetica-Bold'
            ))
            
            styles.add(ParagraphStyle(
                name='ReceiptTitle',
                parent=styles['Heading2'],
                fontSize=18,
                spaceAfter=20,
                alignment=TA_CENTER,
                textColor=colors.HexColor('#283593'),
                fontName='Helvetica-Bold'
            ))
            
            # School Title
            elements.append(Paragraph("Scholarch", styles['SchoolTitle']))
            
            # Receipt Title with decorative line
            elements.append(Paragraph("Fee Payment Receipt", styles['ReceiptTitle']))
            
            # Add decorative line
            elements.append(HRFlowable(
                width="90%",
                thickness=2,
                color=colors.HexColor('#1a237e'),
                spaceBefore=10,
                spaceAfter=20
            ))
            
            # Receipt Information
            receipt_info = [
                ["Receipt No:", str(fee_payment['_id']), "Date:", fee_payment['date'].strftime('%d %B %Y')],
                ["Student Name:", student['name'], "Class:", f"{student['class']} {student['division']}"],
                ["Admission No:", student['adm_no'], "Academic Year:", student.get('academic_year', 'N/A')],
            ]
            
            receipt_table = Table(receipt_info, colWidths=[1.5*inch, 2*inch, 1.5*inch, 2*inch])
            receipt_table.setStyle(TableStyle([
                ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#f3f4f6')),
                ('TEXTCOLOR', (0,0), (-1,-1), colors.HexColor('#1a237e')),
                ('ALIGN', (0,0), (-1,-1), 'LEFT'),
                ('FONTNAME', (0,0), (-1,-1), 'Helvetica-Bold'),
                ('FONTSIZE', (0,0), (-1,-1), 10),
                ('TOPPADDING', (0,0), (-1,-1), 12),
                ('BOTTOMPADDING', (0,0), (-1,-1), 12),
                ('GRID', (0,0), (-1,-1), 1, colors.HexColor('#e0e0e0')),
            ]))
            elements.append(receipt_table)
            elements.append(Spacer(1, 20))
            
            # Payment Details
            elements.append(Paragraph("Payment Details", styles['ReceiptTitle']))
            
            payment_details = [
                ["Fee Category", "Amount", "Payment Status", "Transaction ID"],
                [
                    fee_payment.get('fee_category', 'N/A'),
                    f"₹{fee_payment.get('amount', 0):,.2f}",
                    fee_payment.get('status', 'N/A').upper(),
                    # Truncate transaction ID if it's too long
                    (fee_payment.get('session_id', 'N/A')[:20] + '...') 
                    if len(str(fee_payment.get('session_id', 'N/A'))) > 20 
                    else fee_payment.get('session_id', 'N/A')
                ]
            ]
            
            # Payment Details table adjustments
            payment_table = Table(payment_details, colWidths=[
                2*inch,     # Fee Category - slightly wider
                1.5*inch,   # Amount - slightly wider
                1.5*inch,   # Payment Status - slightly wider
                2*inch      # Transaction ID - adjusted to be more compact
            ])
            
            payment_table.setStyle(TableStyle([
                ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1a237e')),
                ('TEXTCOLOR', (0,0), (-1,0), colors.white),
                ('ALIGN', (0,0), (-1,-1), 'CENTER'),
                ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
                ('FONTSIZE', (0,0), (-1,0), 10),  # Reduced font size
                ('FONTNAME', (0,1), (-1,-1), 'Helvetica'),
                ('FONTSIZE', (0,1), (-1,-1), 9),  # Reduced font size for data
                ('BACKGROUND', (0,1), (-1,-1), colors.HexColor('#f3f4f6')),
                ('GRID', (0,0), (-1,-1), 1, colors.HexColor('#1a237e')),
                ('TOPPADDING', (0,0), (-1,-1), 8),  # Reduced padding
                ('BOTTOMPADDING', (0,0), (-1,-1), 8),  # Reduced padding
                ('WORDWRAP', (0,0), (-1,-1), True),
                ('LEFTPADDING', (0,0), (-1,-1), 5),  # Added left padding
                ('RIGHTPADDING', (0,0), (-1,-1), 5),  # Added right padding
            ]))
            elements.append(payment_table)
            elements.append(Spacer(1, 30))
            
            # Footer
            footer_style = ParagraphStyle(
                'Footer',
                parent=styles['Normal'],
                fontSize=8,
                textColor=colors.HexColor('#666666'),
                alignment=TA_CENTER
            )
            
            elements.append(Paragraph(
                f"Generated on {datetime.now().strftime('%d %B %Y, %I:%M %p')}",
                footer_style
            ))
            elements.append(Spacer(1, 10))
            elements.append(Paragraph(
                "This is a computer-generated receipt and does not require a signature.",
                footer_style
            ))
            
            # Build and return PDF
            doc.build(elements)
            buffer.seek(0)
            
            return send_file(
                buffer,
                as_attachment=True,
                download_name=f"fee_receipt_{student['adm_no']}_{fee_payment['_id']}.pdf",
                mimetype='application/pdf'
            )
            
        except Exception as e:
            print(f"Error generating fee receipt: {str(e)}")
            flash('Unable to generate fee receipt.', 'error')
            return redirect(url_for('student.paid_fees_student'))
    
    flash('Please log in as a student to access this page.', 'warning')
    return redirect(url_for('home.index'))

@student_bp.route('/exam_results')
def exam_results():
    if session.get('username') and session.get('role') == 'student':
        student = collection.find_one({'email': session.get('username')})
        current_time = datetime.now()
        
        # Fetch exam marks for the current student, filtered by class and division
        exam_marks = list(db.exam_marks.find({
            'student_id': ObjectId(student['_id']),
            'class': student['class'],
            'division': student['division']
        }))
        
        # Fetch exam details for each mark
        for mark in exam_marks:
            assigned_exam = db.assigned_exams.find_one({'_id': mark['assigned_exam_id']})
            
            if assigned_exam:
                exam_category = db.exam_categories.find_one({'_id': assigned_exam['exam_category_id']})
                mark['exam_name'] = exam_category.get('name', 'Unknown Exam') if exam_category else 'Unknown Exam'
                mark['total_marks'] = assigned_exam.get('total_marks', 100)
            else:
                mark['exam_name'] = 'Unknown Exam'
                mark['total_marks'] = 100  # Default to 100 if not specified
            
            # Use the subject_name directly from the exam_marks document
            mark['subject_name'] = mark.get('subject_name', 'Unknown Subject')
        
        return render_template('student/exam_results.html', student=student, current_time=current_time, exam_marks=exam_marks)
    else:
        flash('Please log in as a student to access this page.', 'warning')
        return redirect(url_for('home.index'))

#ml


from .ml_analysis import preprocess_data, train_model, analyze_student_performance
from bson import ObjectId
from sklearn.model_selection import train_test_split
# from sklearn.preprocessing import StandardScaler
from sklearn.ensemble import RandomForestRegressor
from bson import ObjectId
import joblib
from sklearn.preprocessing import StandardScaler

def train_and_save_model():
    try:
        # Fetch all student data
        students = list(collection.find())
        
        # Prepare training data
        X = []
        y = []
        
        for student in students:
            student_id = student['_id']
            
            # Fetch submissions (assignments)
            submissions = list(db.submissions.find({'student_id': student_id}))
            
            # Fetch exam marks
            exam_marks = list(db.exam_marks.find({'student_id': ObjectId(student_id)}))
            
            # Fetch attendance records
            attendance_records = list(db.attendance.find({'adm_no': student['adm_no']}))
            
            # Calculate average assignment score
            if submissions:
                total_assignment_score = sum(submission.get('mark', 0) for submission in submissions)
                avg_assignment_score = (total_assignment_score / (len(submissions) * 6)) * 100
            else:
                avg_assignment_score = 0
            
            # Calculate average exam score
            if exam_marks:
                total_exam_score = sum(float(mark['marks']) for mark in exam_marks if 'marks' in mark)
                avg_exam_score = total_exam_score / len(exam_marks)
            else:
                avg_exam_score = 0
            
            # Calculate attendance rate
            attendance_rate = calculate_attendance_percentage(attendance_records)
            
            # Use overall performance as the target variable (you may need to adjust this)
            overall_performance = (avg_assignment_score + avg_exam_score + attendance_rate) / 3
            
            X.append([avg_assignment_score, avg_exam_score, attendance_rate])
            y.append(overall_performance)
        
        # Split the data
        X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
        
        # Scale the features
        scaler = StandardScaler()
        X_train_scaled = scaler.fit_transform(X_train)
        X_test_scaled = scaler.transform(X_test)
        
        # Train the model
        model = RandomForestRegressor(n_estimators=100, random_state=42)
        model.fit(X_train_scaled, y_train)
        
        # Save the model and scaler
        joblib.dump(model, 'student_performance_model.joblib')
        joblib.dump(scaler, 'student_performance_scaler.joblib')
        
        # Evaluate the model
        train_score = model.score(X_train_scaled, y_train)
        test_score = model.score(X_test_scaled, y_test)
        
        return {
            'train_score': train_score,
            'test_score': test_score,
            'model_saved': True
        }
    except Exception as e:
        print(f"Error in train_and_save_model: {str(e)}")
        return {
            'error': str(e),
            'model_saved': False
        }
import os
import time
import joblib
from sklearn.preprocessing import StandardScaler

def predict_performance(avg_assignment_score, avg_exam_score, attendance_rate):
    model_file = 'student_performance_model.joblib'
    scaler_file = 'student_performance_scaler.joblib'
    
    def is_file_recent(file_path, max_age_minutes=60):
        if not os.path.exists(file_path):
            return False
        file_age = time.time() - os.path.getmtime(file_path)
        return file_age < (max_age_minutes * 60)

    try:
        if not is_file_recent(model_file) or not is_file_recent(scaler_file):
            print("Model or scaler file is outdated or missing. Training a new model.")
            training_result = train_and_save_model()
            print("new model")
            if not training_result['model_saved']:
                raise FileNotFoundError("Failed to train and save new model")

        model = joblib.load(model_file)
        scaler = joblib.load(scaler_file)
        print("Model loaded successfully")

        input_data = [[avg_assignment_score, avg_exam_score, attendance_rate]]
        input_data_scaled = scaler.transform(input_data)
        print("Input data scaled:", input_data_scaled)

        predicted_performance = model.predict(input_data_scaled)[0]
        print("Predicted performance:", predicted_performance)
        return predicted_performance

    except Exception as e:
        print(f"Error in predict_performance: {str(e)}")
        print("Using placeholder prediction.")
        return (avg_assignment_score + avg_exam_score + attendance_rate) / 3

def assess_risk(predicted_performance):
    if predicted_performance < 40:
        return "High Risk"
    elif predicted_performance < 60:
        return "Moderate Risk"
    elif predicted_performance < 75:
        return "Low Risk"
    else:
        return "No Risk"

def generate_detailed_suggestions(avg_assignment_score, avg_exam_score, attendance_rate, predicted_performance):
    suggestions = []
    
    if avg_assignment_score < 60:  # This threshold is now appropriate for a 100-point scale
        suggestions.append("Focus on improving assignment scores:")
        suggestions.append("- Set aside dedicated time for assignments")
        suggestions.append("- Seek clarification from teachers on unclear topics")
        suggestions.append("- Form study groups to discuss and work on assignments")
    
    if avg_exam_score < 60:
        suggestions.append("Work on exam preparation strategies:")
        suggestions.append("- Create a study schedule and stick to it")
        suggestions.append("- Use active recall techniques like flashcards")
        suggestions.append("- Practice with past exam papers")
        suggestions.append("- Attend extra classes or tutoring sessions if available")
    
    if attendance_rate < 80:
        suggestions.append("Improve class attendance:")
        suggestions.append("- Set multiple alarms to ensure you wake up on time")
        suggestions.append("- Plan your route to school to avoid delays")
        suggestions.append("- If you're missing classes due to health issues, consult with the school nurse")
    
    if predicted_performance < 50:
        suggestions.append("General improvement strategies:")
        suggestions.append("- Meet with your class teacher to discuss your performance")
        suggestions.append("- Consider joining or starting a peer support group")
        suggestions.append("- Explore different learning styles to find what works best for you")
    
    if not suggestions:
        suggestions.append("Keep up the good work!")
        suggestions.append("- Consider taking on additional academic challenges")
        suggestions.append("- Help your classmates who might be struggling")
        suggestions.append("- Explore advanced topics in subjects you excel in")
    
    return suggestions

@student_bp.route('/performance_analysis')
def performance_analysis():
    if session.get('username') and session.get('role') == 'student':
        student = collection.find_one({'email': session.get('username')})
        
        try:
            # Fetch student data
            student_id = student['_id']
            
            # Fetch submissions (assignments)
            submissions = list(db.submissions.find({'student_id': student_id}))
            
            # Fetch exam marks
            exam_marks = list(db.exam_marks.find({'student_id': ObjectId(student_id)}))
            
            # Fetch attendance records
            attendance_records = list(db.attendance.find({'adm_no': student['adm_no']}))
            
            # Calculate average assignment score (convert from 6-point scale to 100-point scale)
            if submissions:
                total_assignment_score = sum(submission.get('mark', 0) for submission in submissions)
                avg_assignment_score = (total_assignment_score / (len(submissions) * 6)) * 100
            else:
                avg_assignment_score = 0
            
            # Calculate average exam score
            if exam_marks:
                total_exam_score = sum(float(mark['marks']) for mark in exam_marks if 'marks' in mark)
                avg_exam_score = total_exam_score / len(exam_marks)
            else:
                avg_exam_score = 0
            
            # Calculate attendance rate
            attendance_rate = calculate_attendance_percentage(attendance_records)
            
            # Predict performance
            predicted_performance = predict_performance(avg_assignment_score, avg_exam_score, attendance_rate)
            
            # Prepare analysis result
            analysis_result = {
                'avg_assignment_score': round(avg_assignment_score, 2),
                'avg_exam_score': round(avg_exam_score, 2),
                'attendance_rate': round(attendance_rate, 2),
                'predicted_performance': round(predicted_performance, 2),
                'suggestions': generate_suggestions(avg_assignment_score, avg_exam_score, attendance_rate)
            }
            
            # Add this line for debugging
            print("Analysis Result:", analysis_result)
            
        except Exception as e:
            # If any error occurs during the analysis, set a default message
            analysis_result = {"error": f"An error occurred during analysis: {str(e)}"}
            print("Error in analysis:", str(e))  # Add this line for debugging
        
        return render_template('student/performance_analysis.html', 
                               student=student, 
                               analysis_result=analysis_result)
    else:
        flash('Please log in as a student to access this page.', 'warning')
        return redirect(url_for('home.index'))

def generate_suggestions(avg_assignment_score, avg_exam_score, attendance_rate):
    suggestions = []
    if avg_assignment_score < 60:
        suggestions.append("Focus on improving assignment scores. Consider seeking help from teachers or classmates.")
    if avg_exam_score < 60:
        suggestions.append("Work on exam preparation strategies. Review past papers and create a study schedule.")
    if attendance_rate < 80:
        suggestions.append("Improve class attendance for better overall performance.")
    if not suggestions:
        suggestions.append("Keep up the good work! Consider taking on additional challenges to further improve.")
    return suggestions

# Helper functions remain the same

# Helper functions
def calculate_attendance_percentage(attendance_records):
    total_days = len(attendance_records)
    present_days = sum(1 for record in attendance_records if record['fn_status'] == 'X' or record['an_status'] == 'X')
    return (present_days / total_days) * 100 if total_days > 0 else 0
def calculate_final_grade(assignment_mark, exam_mark, attendance_records):
    # You can adjust these weights as needed
    assignment_weight = 0.3
    exam_weight = 0.5
    attendance_weight = 0.2
    
    final_grade = (assignment_weight * assignment_mark) + (exam_weight * exam_average) + (attendance_weight * attendance_percentage)
    return final_grade


from bson import ObjectId
@student_bp.route('/get_student_notifications')
def get_student_notifications():
    if session.get('username') and session.get('role') == 'student':
        student = collection.find_one({'email': session.get('username')})
        student_id = student['_id']
        student_class = student.get('class')
        
        class_data = db.class_data.find_one({'class': str(student_class)})
        if class_data:
            class_id = str(class_data['_id'])
        else:
            return jsonify({'error': 'Class data not found'}), 404

        notifications = list(db.notifications.find({
            '$and': [
                {'status': True},
                {'$or': [
                    {'applicability': 'all'},
                    {'applicability': 'all_students'},
                    {'$and': [
                        {'applicability': 'class_specific'},
                        {'class_ids': class_id}
                    ]}
                ]}
            ]
        }).sort('created_at', -1))

        processed_notifications = []
        for notification in notifications:
            notification['_id'] = str(notification['_id'])
            notification['created_at'] = notification['created_at'].strftime('%Y-%m-%d %H:%M:%S')
            
            # Check if the notification has been read by this student
            read_status = student_notifications_collection.find_one({
                'student_id': student_id,
                'notification_id': notification['_id']
            })
            
            if not read_status or not read_status.get('read', False):
                notification['read'] = False
                processed_notifications.append(notification)

        return jsonify({'notifications': processed_notifications})
    else:
        return jsonify({'error': 'Unauthorized'}), 401

@student_bp.route('/student_notifications')
def student_notifications():
    if session.get('username') and session.get('role') == 'student':
        student = collection.find_one({'email': session.get('username')})
        return render_template('student/student_notifications.html', student=student)
    else:
        flash('Please log in as a student to access this page.', 'warning')
        return redirect(url_for('home.index'))

@student_bp.route('/mark_notifications_as_read', methods=['POST'])
def mark_notifications_as_read():
    if session.get('username') and session.get('role') == 'student':
        student = collection.find_one({'email': session.get('username')})
        student_id = student['_id']
        student_class = student.get('class')
        
        class_data = db.class_data.find_one({'class': str(student_class)})
        if class_data:
            class_id = str(class_data['_id'])
        else:
            return jsonify({'success': False, 'message': 'Class data not found'}), 404

        # Get all relevant notifications
        notifications = db.notifications.find({
            '$and': [
                {'status': True},
                {'$or': [
                    {'applicability': 'all'},
                    {'applicability': 'all_students'},
                    {'$and': [
                        {'applicability': 'class_specific'},
                        {'class_ids': class_id}
                    ]}
                ]}
            ]
        })

        # Mark notifications as read for this student
        for notification in notifications:
            student_notifications_collection.update_one(
                {'student_id': student_id, 'notification_id': str(notification['_id'])},
                {'$set': {'read': True}},
                upsert=True
            )

        return jsonify({'success': True})
    else:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
@student_bp.route('/get_all_student_notifications')
def get_all_student_notifications():
    if session.get('username') and session.get('role') == 'student':
        student = collection.find_one({'email': session.get('username')})
        student_id = student['_id']
        student_class = student.get('class')
        
        class_data = db.class_data.find_one({'class': str(student_class)})
        if class_data:
            class_id = str(class_data['_id'])
        else:
            return jsonify({'error': 'Class data not found'}), 404

        notifications = list(db.notifications.find({
            '$and': [
                {'status': True},
                {'$or': [
                    {'applicability': 'all'},
                    {'applicability': 'all_students'},
                    {'$and': [
                        {'applicability': 'class_specific'},
                        {'class_ids': class_id}
                    ]}
                ]}
            ]
        }).sort('created_at', -1))

        processed_notifications = []
        for notification in notifications:
            notification['_id'] = str(notification['_id'])
            notification['created_at'] = notification['created_at'].strftime('%Y-%m-%d %H:%M:%S')
            
            # Check if the notification has been read by this student
            read_status = student_notifications_collection.find_one({
                'student_id': student_id,
                'notification_id': notification['_id']
            })
            
            notification['read'] = bool(read_status and read_status.get('read', False))
            processed_notifications.append(notification)

        return jsonify({'notifications': processed_notifications})
    else:
        return jsonify({'error': 'Unauthorized'}), 401
    
from datetime import datetime

@student_bp.route('/student_course_schedule')
def student_course_schedule():
    username = session.get('username')
    if not username:
        flash('Please log in to view your course schedule.', 'warning')
        return redirect(url_for('home.index'))

    student = db.student_data.find_one({'email': username})
    if not student:
        flash('Student data not found. Please contact the administrator.', 'danger')
        return redirect(url_for('home.index'))
    print("student['class']",student['division'])
        
    # Fetch the course schedule
    course_schedule = db.class_schedules.find_one({
        'class_number': str(student['class']),
        'division': student['division']
    })
    print("course_schedule",course_schedule)

    # Fetch the class teacher's name
    class_teacher = db.class_teacher.find_one({
        'class': str(student['class']),
        'division': student['division']
    })
    class_teacher_name = class_teacher['class_teacher_name'] if class_teacher and 'class_teacher_name' in class_teacher else 'Not Assigned'

    # Get the current time
    current_time = datetime.now()

    return render_template('student/student_course_schedule.html', 
                           student=student,
                           course_schedule=course_schedule,
                           class_teacher_name=class_teacher_name,
                           current_time=current_time)

from datetime import datetime
from bson import ObjectId

@student_bp.route('/events')
@login_required
def student_events():
    # Fetch the current student
    student = db.student_data.find_one({'email': session.get('username')})
    
    if not student:
        flash('Student data not found.', 'danger')
        return redirect(url_for('student.student_index'))

    # Fetch all events
    current_date = datetime.now().date()
    events = list(db.events.find({
        'date': {'$gte': current_date.strftime('%Y-%m-%d')}
    }).sort('date', 1))  # Sort events by date in ascending order

    # Convert string dates to datetime objects for comparison
    for event in events:
        event['date'] = datetime.strptime(event['date'], '%Y-%m-%d').date()

    current_time = datetime.now()
    
    return render_template('student/student_events.html', 
                           student=student,
                           events=events,
                           current_time=current_time)
# ... existing code ...

@student_bp.route('/apply_leave', methods=['GET', 'POST'])
@login_required
def apply_leave():
    if session.get('username') and session.get('role') == 'student':
        student = collection.find_one({'email': session.get('username')})
        current_time = datetime.now()

        if request.method == 'POST':
            leave_date = request.form.get('leave_date')
            leave_type = request.form.get('leave_type')
            reason = request.form.get('reason')

            if not leave_date or not leave_type or not reason:
                flash('Please fill in all fields.', 'error')
                return redirect(url_for('student.apply_leave'))

            # Check if leave already exists for this date
            existing_leave = db.leave_applications.find_one({
                'student_id': student['_id'],
                'leave_date': datetime.strptime(leave_date, '%Y-%m-%d'),
                'status': {'$in': ['Pending', 'Approved']}
            })

            if existing_leave:
                flash('A leave application already exists for this date.', 'error')
                return redirect(url_for('student.apply_leave'))

            leave_date = datetime.strptime(leave_date, '%Y-%m-%d')
            
            leave_application = {
                'student_id': student['_id'],
                'student_name': student['name'],
                'adm_no': student['adm_no'],
                'class': student['class'],
                'division': student['division'],
                'leave_date': leave_date,
                'leave_type': leave_type,
                'reason': reason,
                'status': 'Pending',
                'applied_on': current_time,
                'remarks': ''  # Added empty remarks field
            }

            db.leave_applications.insert_one(leave_application)
            flash('Leave application submitted successfully.', 'success')
            return redirect(url_for('student.apply_leave'))

        # GET request: display form and applications
        pending_leaves = list(db.leave_applications.find({
            'student_id': student['_id'],
            'status': 'Pending'
        }).sort('applied_on', -1))
        
        approved_leaves = list(db.leave_applications.find({
            'student_id': student['_id'],
            'status': 'Approved'
        }).sort('applied_on', -1))
        
        rejected_leaves = list(db.leave_applications.find({  # Added rejected leaves
            'student_id': student['_id'],
            'status': 'Rejected'
        }).sort('applied_on', -1))
        
        return render_template('student/apply_leave.html', 
                               student=student, 
                               current_time=current_time,
                               pending_leaves=pending_leaves,
                               approved_leaves=approved_leaves,
                               rejected_leaves=rejected_leaves)  # Added to template context
    else:
        flash('Please log in as a student to access this page.', 'warning')
        return redirect(url_for('home.index'))

@student_bp.route('/validate_leave_date')
@login_required
def validate_leave_date():
    if session.get('username') and session.get('role') == 'student':
        date_str = request.args.get('date')
        try:
            # Convert string to datetime
            leave_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            current_date = datetime.now().date()
            
            # Check if date is within the allowed range (7 days before and after)
            min_date = current_date - timedelta(days=7)
            max_date = current_date + timedelta(days=7)
            
            if leave_date < min_date or leave_date > max_date:
                return jsonify({
                    'valid': False,
                    'message': 'Leave can only be applied within 7 days before or after today'
                })
            
            # Check for existing leave application
            student = collection.find_one({'email': session.get('username')})
            existing_leave = db.leave_applications.find_one({
                'student_id': student['_id'],
                'leave_date': datetime.combine(leave_date, datetime.min.time()),  # Convert to datetime
                'status': {'$in': ['Pending', 'Approved']}
            })
            
            if existing_leave:
                return jsonify({
                    'valid': False,
                    'message': 'Leave application already exists for this date'
                })
            
            return jsonify({
                'valid': True,
                'message': 'Date is valid for leave application'
            })
            
        except ValueError as e:
            print(f"Date validation error: {str(e)}")  # Debug log
            return jsonify({
                'valid': False,
                'message': 'Invalid date format'
            })
        except Exception as e:
            print(f"Unexpected error: {str(e)}")  # Debug log
            return jsonify({
                'valid': False,
                'message': 'An error occurred while validating the date'
            })
    
    return jsonify({
        'valid': False,
        'message': 'Unauthorized access'
    }), 401

@student_bp.route('/get_leave_history')
@login_required
def get_leave_history():
    if session.get('username') and session.get('role') == 'student':
        student = collection.find_one({'email': session.get('username')})
        
        leave_history = list(db.leave_applications.find({
            'student_id': student['_id']
        }).sort('applied_on', -1))
        
        for leave in leave_history:
            leave['_id'] = str(leave['_id'])
            leave['leave_date'] = leave['leave_date'].strftime('%Y-%m-%d')
            leave['applied_on'] = leave['applied_on'].strftime('%Y-%m-%d %H:%M')
            # Include remarks in the response
            leave['remarks'] = leave.get('remarks', '')
        
        return jsonify({
            'success': True,
            'leave_history': leave_history
        })
    
    return jsonify({
        'success': False,
        'message': 'Unauthorized access'
    }), 401

@student_bp.route('/cancel_leave/<leave_id>', methods=['POST'])
@login_required
def cancel_leave(leave_id):
    if session.get('username') and session.get('role') == 'student':
        student = collection.find_one({'email': session.get('username')})
        
        # Find and update the leave application
        leave = db.leave_applications.find_one({
            '_id': ObjectId(leave_id),
            'student_id': student['_id'],
            'status': 'Pending'  # Can only cancel pending applications
        })
        
        if leave:
            db.leave_applications.update_one(
                {'_id': ObjectId(leave_id)},
                {'$set': {'status': 'Cancelled'}}
            )
            return jsonify({
                'success': True,
                'message': 'Leave application cancelled successfully'
            })
        
        return jsonify({
            'success': False,
            'message': 'Leave application not found or cannot be cancelled'
        }), 404
    
    return jsonify({
        'success': False,
        'message': 'Unauthorized access'
    }), 401

@student_bp.route('/study_materials')
@login_required
def study_materials():
    if session.get('username') and session.get('role') == 'student':
        student = collection.find_one({'email': session.get('username')})
        current_time = datetime.now()
        
        # Format student's class and division to match the materials format
        student_class_name = f"{student['class']} {student['division']}"
        print("student_class_name",student_class_name)
        
        # Fetch study materials for the student's class
        materials = list(db.resources.find({
            '$and': [
                {'class_name': student_class_name},
                {'status': 'Active'}
            ]
        }).sort('upload_date', -1))
        print("materials",materials)
        
        # Create a dictionary to store materials by subject
        materials_by_subject = {}
        
        # Process and organize materials by subject
        for material in materials:
            subject_name = material['subject_name']
            
            # Process material data
            material['_id'] = str(material['_id'])
            material['upload_date'] = material['upload_date'].strftime('%d %b, %Y')
            
            # Add to materials_by_subject dictionary
            if subject_name not in materials_by_subject:
                materials_by_subject[subject_name] = []
            materials_by_subject[subject_name].append(material)
        
        return render_template('student/study_materials.html', 
                            student=student,
                            current_time=current_time,
                            materials_by_subject=materials_by_subject)
    else:
        flash('Please log in as a student to access this page.', 'warning')
        return redirect(url_for('home.index'))

@student_bp.route('/chat_with_ai', methods=['POST'])
def student_chat_with_ai():
    try:
        message = request.json.get('message')
        student = collection.find_one({'email': session.get('username')})
        message_lower = message.lower()
        db_data = {}
        ai_response = ""

        # First check for database-driven queries
        if 'attendance' in message_lower:
            attendance_records = list(db.attendance.find({
                'adm_no': student['adm_no']
            }).sort('date', -1).limit(10))
            
            if attendance_records:
                # Process attendance data as before
                total_days = len(attendance_records)
                present_days = sum(1 for record in attendance_records 
                                if record['fn_status'] == 'X' or record['an_status'] == 'X')
                attendance_percentage = (present_days / total_days * 100) if total_days > 0 else 0
                
                recent_records = []
                for record in attendance_records[:5]:
                    recent_records.append({
                        'date': record['date'],
                        'forenoon': record['fn_status'],
                        'afternoon': record['an_status']
                    })

                db_data['attendance'] = {
                    'type': 'attendance',
                    'data': {
                        'summary': {
                            'present_days': present_days,
                            'absent_days': total_days - present_days,
                            'total_days': total_days,
                            'percentage': round(attendance_percentage, 2)
                        },
                        'recent_records': recent_records
                    },
                    'link': url_for('student.student_attendance')
                }
                ai_response = f"Here's your attendance summary. Your current attendance rate is {round(attendance_percentage, 2)}%. Would you like me to analyze this for you or explain how to improve your attendance?"

        elif any(word in message_lower for word in ['schedule', 'timetable', 'class']):
            current_date = datetime.now()
            day_of_week = current_date.strftime('%A').lower()
            
            course_schedule = db.class_schedules.find_one({
                'class_number': str(student['class']),
                'division': student['division']
            })

            # Fetch the class teacher's name
            class_teacher = db.class_teacher.find_one({
                'class': str(student['class']),
                'division': student['division']
            })
            class_teacher_name = class_teacher['class_teacher_name'] if class_teacher and 'class_teacher_name' in class_teacher else 'Not Assigned'
            
            if course_schedule and 'schedule' in course_schedule:
                today_periods = []
                for period in course_schedule['schedule']:
                    if 'hour' in period:
                        today_periods.append({
                            'hour': period['hour'],
                            'subject': period.get(day_of_week, '-')
                        })

                db_data['schedule'] = {
                    'type': 'schedule',
                    'data': {
                        'class': student['class'],
                        'division': student['division'],
                        'day': current_date.strftime('%A'),
                        'teacher_name': class_teacher_name,
                        'periods': today_periods
                    },
                    'link': url_for('student.student_course_schedule')
                }
                ai_response = f"Here's your class schedule for {current_date.strftime('%A')}. Would you like me to help you plan your study time around these classes?"

        elif 'leave' in message_lower:
            leave_records = db.leave_applications.find({
                'student_id': student['_id']
            }).sort('applied_on', -1)

            leave_data = {
                'pending': [],
                'approved': [],
                'rejected': []
            }

            for record in leave_records:
                leave_info = {
                    'leave_date': record['leave_date'],
                    'leave_type': record['leave_type'],
                    'reason': record['reason'],
                    'status': record['status']
                }
                leave_data[record['status'].lower()].append(leave_info)

            db_data['leave'] = {
                'type': 'leave_applications',
                'data': leave_data,
                'link': url_for('student.apply_leave')
            }
            
            total_leaves = sum(len(leaves) for leaves in leave_data.values())
            if total_leaves > 0:
                ai_response = "Here are your leave applications. Would you like to apply for a new leave or check the status of a pending application?"
            else:
                ai_response = "You don't have any leave applications yet. Would you like to apply for a leave?"

        # Now handle other queries with AI responses
        else:
            # Use Gemini for educational queries
            try:
                # Academic subject queries
                academic_subjects = {
                    'math': ['mathematics', 'algebra', 'geometry', 'calculus'],
                    'science': ['physics', 'chemistry', 'biology'],
                    'english': ['grammar', 'literature', 'writing'],
                    'history': ['social studies', 'civics'],
                    'computer': ['programming', 'coding', 'it', 'polymorphism', 'inheritance']
                }

                # Check if message contains academic subject keywords
                subject_found = None
                for subject, keywords in academic_subjects.items():
                    if any(keyword in message_lower for keyword in keywords):
                        subject_found = subject
                        break

                if subject_found:
                        prompt = f"Explain {message} in simple terms with examples, suitable for a student."
                        response = model.generate_content(prompt)
                        ai_response = response.text if response.text else f"I can help you with {subject_found.capitalize()}. What specific topic would you like to learn about?"
                        db_data['suggestion'] = {'type': 'link', 'url': url_for('student.study_materials')}

                # Event queries
                elif any(word in message_lower for word in ['event', 'events', 'program', 'function']):
                    events = list(db.events.find({
                        'date': {'$gte': datetime.now().strftime('%Y-%m-%d')}
                    }).sort('date', 1).limit(3))

                    if events:
                        db_data['events'] = {
                            'type': 'events',
                            'data': [{
                                'name': event.get('name'),
                                'date': event.get('date'),
                                'description': event.get('description')
                            } for event in events]
                        }
                        ai_response = "Here are the upcoming events in our school. Would you like to see the full calendar?"
                    else:
                        ai_response = "There are no upcoming events scheduled at the moment. Check back later for updates!"

                # Quiz-related queries
                elif any(word in message_lower for word in ['quiz', 'test results', 'quiz results']):
                    student_id = student['_id']
                    recent_quizzes = list(db.quiz_submissions.find({
                        'student_id': str(student_id),
                        'status': 'valuated'
                    }).sort('submitted_at', -1).limit(3))

                    if recent_quizzes:
                        db_data['quiz_results'] = {
                            'type': 'quiz_results',
                            'data': [{
                                'quiz_name': quiz.get('quiz_name'),
                                'mark': quiz.get('mark'),
                                'total_questions': quiz.get('total_questions'),
                                'submitted_at': quiz.get('submitted_at')
                            } for quiz in recent_quizzes]
                        }
                        ai_response = "Here are your recent quiz results. Would you like me to analyze your performance?"
                    else:
                        ai_response = "You haven't taken any quizzes yet. Would you like to see the available quizzes?"
                    db_data['suggestion'] = {'type': 'link', 'url': url_for('student.student_quiz')}

                # Help query
                elif 'help' in message_lower:
                    ai_response = ("I can help you with:\n"
                                 "1. 📚 Academic Subjects (Math, Science, English, etc.)\n"
                                 "2. 📊 Attendance Records\n"
                                 "3. 📅 Class Schedule\n"
                                 "4. 📝 Leave Applications\n"
                                 "5. 📈 Quiz Results\n"
                                 "6. 🎓 Study Materials\n"
                                 "7. 📆 School Events\n"
                                 "8. 💰 Fee Payments\n"
                                 "9. 📋 Assignments\n\n"
                                 "What would you like to know more about?")

                # Greeting patterns
                elif any(greeting in message_lower for greeting in ['hi', 'hello', 'hey', 'good morning', 'good afternoon', 'good evening']):
                    current_hour = datetime.now().hour
                    greeting_time = (
                        "morning" if 5 <= current_hour < 12
                        else "afternoon" if 12 <= current_hour < 17
                        else "evening"
                    )
                    ai_response = f"Good {greeting_time}, {student['name']}! 👋\nHow can I assist you today? You can ask me about:\n" \
                                "- Your academic progress 📚\n" \
                                "- Class schedule 📅\n" \
                                "- Attendance records 📊\n" \
                                "- Or any other school-related matters!"

                # For all other queries, use Gemini
                else:
                    prompt = f"""You are an educational AI assistant. Please provide a clear, concise, and informative response to the following question. 
                    Include relevant examples and key points. If discussing a programming concept, include simple code examples.
                    
                    Student's question: {message}
                    
                    Format your response with:
                    - Clear explanations
                    - Bullet points for key concepts
                    - Examples where relevant
                    - Simple code snippets if it's a programming topic
                    """

                    response = model.generate_content(prompt)
                    ai_response = response.text if response.text else "I understand you're asking about something else. Could you please be more specific?"

            except Exception as e:
                ai_response = (f"I understand you're asking about '{message}'. To help you better, could you please:\n"
                             "1. Ask about specific subjects or topics\n"
                             "2. Check your academic records (attendance, grades, etc.)\n"
                             "3. View school schedules and events\n"
                             "4. Or type 'help' to see all available options")

        return jsonify({
            'success': True,
            'ai_response': ai_response,
            'db_data': db_data
        })

    except Exception as e:
        print(f"Error in chat_with_ai: {str(e)}")
        return jsonify({
            'success': False,
            'message': 'Sorry, I encountered an error while processing your request.'
        })

def update_quiz_status(quiz):
    current_time = datetime.now()
    if quiz['status'] == 'Scheduled' and quiz['start_date'] <= current_time:
        # Update quiz status to 'Active'
        db.quizzes.update_one(
            {'_id': quiz['_id']},
            {'$set': {'status': 'Active'}}
        )
        quiz['status'] = 'Active'
    elif quiz['status'] == 'Active' and quiz['end_date'] <= current_time:
        # Update quiz status to 'Completed'
        db.quizzes.update_one(
            {'_id': quiz['_id']},
            {'$set': {'status': 'Completed'}}
        )
        quiz['status'] = 'Completed'
    return quiz

@student_bp.route('/quizzes')
@login_required
def student_quiz():
    if session.get('username') and session.get('role') == 'student':
        try:
            student = db.student_data.find_one({'email': session.get('username')})
            current_time = datetime.now()
            
            # Get student's submitted quizzes
            submitted_quizzes = {
                submission['quiz_id']: submission 
                for submission in db.quiz_submissions.find({
                    'student_id': str(student['_id'])
                })
            }
            
            # Get all subject-teacher mappings for student's class
            subject_teachers = list(db.subject_teacher.find({
                'class_name': f"{student['class']} {student['division']}"
            }))
            
            # Get all quizzes
            quizzes = list(db.quizzes.find())
            processed_quizzes = []
            
            for quiz in quizzes:
                # Get subject teacher info
                subject_teacher = next(
                    (st for st in subject_teachers if str(st['_id']) == str(quiz['subject_teacher_id'])),
                    None
                )
                
                if subject_teacher:
                    # Check if quiz needs status update based on time
                    start_date = quiz['start_date']
                    end_date = quiz['end_date']
                    
                    # Update status based on current time
                    if current_time >= start_date and current_time <= end_date and quiz['status'] == 'Scheduled':
                        # Update to Open if within time window
                        db.quizzes.update_one(
                            {'_id': quiz['_id']},
                            {'$set': {'status': 'Open'}}
                        )
                        quiz['status'] = 'Open'
                    elif current_time > end_date and quiz['status'] == 'Open':
                        # Update to Closed if past end time
                        db.quizzes.update_one(
                            {'_id': quiz['_id']},
                            {'$set': {'status': 'Closed'}}
                        )
                        quiz['status'] = 'Closed'
                    
                    # Check if quiz has been submitted
                    submission = submitted_quizzes.get(str(quiz['_id']))
                    
                    quiz_data = {
                        '_id': str(quiz['_id']),
                        'name': quiz['name'],
                        'subject_name': subject_teacher['subject_name'],
                        'teacher_name': subject_teacher['teacher_name'],
                        'start_date': quiz['start_date'],
                        'end_date': quiz['end_date'],
                        'status': quiz['status'],
                        'is_attempted': bool(submission),
                        'is_valuated': submission.get('status') == 'valuated' if submission else False,
                        'score': submission.get('mark') if submission else None,
                        'total_questions': submission.get('total_questions') if submission else None,
                        'submission_status': submission.get('status') if submission else None,
                        'is_active': (
                            current_time >= start_date and
                            current_time <= end_date and
                            quiz['status'] == 'Open' and
                            not bool(submission)  # Not already attempted
                        )
                    }
                    processed_quizzes.append(quiz_data)
            
            # Sort quizzes by start date
            processed_quizzes.sort(key=lambda x: x['start_date'], reverse=True)
            
            return render_template(
                'student/student_quiz.html',
                student=student,
                quizzes=processed_quizzes,
                current_time=current_time
            )
            
        except Exception as e:
            print(f"Error in student_quiz route: {str(e)}")
            flash(f'An error occurred: {str(e)}', 'error')
            return redirect(url_for('student.student_index'))
            
    return redirect(url_for('auth.login'))

@student_bp.route('/quiz/<quiz_id>/take')
@login_required
def take_quiz(quiz_id):
    if session.get('username') and session.get('role') == 'student':
        try:
            # Get quiz details
            quiz = db.quizzes.find_one({'_id': ObjectId(quiz_id)})
            if not quiz:
                return jsonify({'error': 'Quiz not found'}), 404

            # Parse quiz content
            questions = []
            current_question = None
            content_lines = quiz['content'].split('\n')
            
            for line in content_lines:
                line = line.strip()
                
                # Skip empty lines and the "Quiz" header
                if not line or line == '**Quiz**' or line == '**Multiple-Choice Quiz**':
                    continue
                
                # New question starts
                if line.startswith('**Question'):
                    if current_question and current_question.get('text'):
                        questions.append(current_question)
                    current_question = {
                        'text': '',
                        'options': []
                    }
                    continue
                
                # Question text (after "Question X:" or on its own line)
                if current_question and not current_question['text']:
                    if ':' in line:
                        current_question['text'] = line.split(':', 1)[1].strip()
                    else:
                        current_question['text'] = line
                    continue
                
                # Handle options in different formats
                if current_question:
                    # Format: (a) Option text
                    if line.startswith('(') and ') ' in line:
                        current_question['options'].append(line.strip())
                    
                    # Format: -Option text or Options: -Option text
                    elif line.startswith('-') or (line.startswith('Options:') and '-' in line):
                        option = line.replace('Options:', '').replace('-', '').strip()
                        if option:
                            # Add letter prefix if missing
                            if not option.startswith('('):
                                letter = chr(97 + len(current_question['options']))  # a, b, c, d
                                option = f"({letter}) {option}"
                            current_question['options'].append(option)

            # Add the last question
            if current_question and current_question.get('text') and current_question.get('options'):
                questions.append(current_question)

            # Clean up and format questions
            cleaned_questions = []
            for i, q in enumerate(questions):
                if q['text'] and q['options']:  # Only include complete questions
                    cleaned_question = {
                        'id': f'q{i+1}',
                        'text': q['text'],
                        'options': q['options']
                    }
                    cleaned_questions.append(cleaned_question)

            print("Parsed questions:", cleaned_questions)  # Debug output

            return jsonify({
                'quiz_id': str(quiz['_id']),
                'quiz_name': quiz.get('name', 'Quiz'),
                'questions': cleaned_questions
            })

        except Exception as e:
            print(f"Error in take_quiz route: {str(e)}")
            return jsonify({'error': str(e)}), 500

    return jsonify({'error': 'Unauthorized'}), 401

@student_bp.route('/quiz/<quiz_id>/submit', methods=['POST'])
@login_required
def submit_quiz(quiz_id):
    if session.get('username') and session.get('role') == 'student':
        try:
            student = db.student_data.find_one({'email': session.get('username')})
            data = request.get_json()
            
            if not data or 'answers' not in data:
                return jsonify({
                    'success': False,
                    'message': 'No answers provided'
                }), 400

            answers = data['answers']
            
            # Check for existing submission
            existing_attempt = db.quiz_attempts.find_one({
                'student_id': str(student['_id']),
                'quiz_id': quiz_id
            })
            
            if existing_attempt:
                return jsonify({
                    'success': False,
                    'message': 'You have already attempted this quiz'
                }), 400

            # Get quiz details
            quiz = db.quizzes.find_one({'_id': ObjectId(quiz_id)})
            if not quiz:
                return jsonify({
                    'success': False,
                    'message': 'Quiz not found'
                }), 404

            # Create submission record
            submission = {
                'student_id': str(student['_id']),
                'student_name': student.get('name', ''),
                'quiz_id': quiz_id,
                'quiz_name': quiz.get('name', ''),
                'answers': answers,
                'submitted_at': datetime.now(),
                'class': student.get('class'),
                'division': student.get('division')
            }

            # Save submission
            result = db.quiz_submissions.insert_one(submission)
            
            # Record attempt
            db.quiz_attempts.insert_one({
                'student_id': str(student['_id']),
                'quiz_id': quiz_id,
                'attempted_at': datetime.now()
            })

            return jsonify({
                'success': True,
                'message': 'Quiz submitted successfully!',
                'submission_id': str(result.inserted_id)
            })

        except Exception as e:
            print(f"Error in submit_quiz: {str(e)}")
            return jsonify({
                'success': False,
                'message': f'Error submitting quiz: {str(e)}'
            }), 500

    return jsonify({
        'success': False,
        'message': 'Unauthorized'
    }), 401

@student_bp.route('/quiz/<quiz_id>/check-submission')
@login_required
def check_quiz_submission(quiz_id):
    if session.get('username') and session.get('role') == 'student':
        try:
            student = db.student_data.find_one({'email': session.get('username')})
            existing_submission = db.quiz_submissions.find_one({
                'student_id': str(student['_id']),
                'quiz_id': quiz_id
            })
            
            return jsonify({
                'submitted': bool(existing_submission)
            })
            
        except Exception as e:
            print(f"Error checking quiz submission: {str(e)}")
            return jsonify({
                'error': str(e)
            }), 500
    
    return jsonify({'error': 'Unauthorized'}), 401

@student_bp.route('/student/quiz/<quiz_id>/score')
@login_required
def get_quiz_score(quiz_id):
    if session.get('username') and session.get('role') == 'student':
        try:
            student = db.student_data.find_one({'email': session.get('username')})
            
            # Get the quiz submission
            submission = db.quiz_submissions.find_one({
                'student_id': str(student['_id']),
                'quiz_id': quiz_id,
                'status': 'valuated'
            })
            
            if not submission:
                return jsonify({
                    'status': 'error',
                    'message': 'Quiz submission not found or not yet valuated'
                }), 404

            # Get the quiz details
            quiz = db.quizzes.find_one({'_id': ObjectId(quiz_id)})
            if not quiz:
                return jsonify({
                    'status': 'error',
                    'message': 'Quiz not found'
                }), 404

            # Parse quiz content to get questions and correct answers
            questions = parse_quiz_content(quiz['content'])
            
            return jsonify({
                'status': 'success',
                'mark': submission.get('mark', 0),
                'total_questions': submission.get('total_questions', len(questions)),
                'correct_answers': submission.get('correct_answers', 0),
                'student_answers': submission.get('answers', {}),
                'questions': questions
            })

        except Exception as e:
            print(f"Error in get_quiz_score: {str(e)}")
            return jsonify({
                'status': 'error',
                'message': f'Error retrieving quiz score: {str(e)}'
            }), 500

    return jsonify({
        'status': 'error',
        'message': 'Unauthorized'
    }), 401

@student_bp.route('/student/view_quiz_score')
@login_required
def view_quiz_score():
    if session.get('username') and session.get('role') == 'student':
        try:
            quiz_id = request.args.get('quiz_id')
            student = db.student_data.find_one({'email': session.get('username')})
            
            if not quiz_id or not student:
                return jsonify({
                    'status': 'error',
                    'message': 'Quiz ID or student not found'
                }), 400

            # Get quiz details and submission
            quiz = db.quizzes.find_one({'_id': ObjectId(quiz_id)})
            submission = db.quiz_submissions.find_one({
                'quiz_id': str(quiz_id),
                'student_id': str(student['_id'])
            })
            
            if not quiz or not submission:
                return jsonify({
                    'status': 'error',
                    'message': 'Quiz or submission not found'
                }), 404

            # Parse quiz content
            questions = []
            lines = quiz['content'].split('\n')
            current_question = None
            current_explanation = None
            
            for i, line in enumerate(lines):
                line = line.strip()
                
                if not line or line == '**Quiz**':
                    continue
                    
                if line.startswith('**Question'):
                    if current_question:
                        questions.append(current_question)
                    
                    # Get the next line which contains the question text
                    if i + 1 < len(lines):
                        question_text = lines[i + 1].strip()
                    else:
                        question_text = ""
                        
                    current_question = {
                        'number': len(questions) + 1,
                        'text': question_text,
                        'options': [],
                        'correct_answer': None,
                        'explanation': None
                    }
                    
                elif line.startswith('(') and current_question:
                    current_question['options'].append(line)
                    
                elif line.startswith('**Correct Answer:**') and current_question:
                    current_question['correct_answer'] = line.replace('**Correct Answer:**', '').strip()
                    
                elif line.startswith('**Explanation:**') and current_question:
                    current_explanation = line.replace('**Explanation:**', '').strip()
                    current_question['explanation'] = current_explanation

            # Add the last question
            if current_question:
                questions.append(current_question)

            # Process each question to include student's answer
            for i, question in enumerate(questions):
                q_num = f'q{i+1}'
                student_answer = submission['answers'].get(q_num, '')
                question['student_answer'] = student_answer
                question['is_correct'] = student_answer == question['correct_answer']
                
                # Format options with letter labels
                formatted_options = []
                for idx, option in enumerate(question['options']):
                    formatted_options.append({
                        'letter': chr(65 + idx),  # A, B, C, D
                        'text': option,
                        'is_student_answer': option == student_answer,
                        'is_correct_answer': option == question['correct_answer']
                    })
                question['options'] = formatted_options

            return jsonify({
                'status': 'success',
                'quiz_name': quiz.get('name', ''),
                'mark': submission.get('mark', 0),
                'total_questions': len(questions),
                'correct_answers': submission.get('correct_answers', 0),
                'questions': questions,
                'submitted_at': submission.get('submitted_at', None)
            })

        except Exception as e:
            print(f"Error in view_quiz_score: {str(e)}")
            return jsonify({
                'status': 'error',
                'message': f'Error retrieving quiz score: {str(e)}'
            }), 500

    return jsonify({
        'status': 'error',
        'message': 'Unauthorized'
    }), 401

@student_bp.route('/community')
@login_required
def community():
    if session.get('username') and session.get('role') == 'student':
        student = db.student_data.find_one({'email': session.get('username')})
        current_time = datetime.now()
        
        # Fetch all posts with author details
        posts = list(db.community_posts.find().sort('created_at', -1))
        
        # Convert ObjectId to string and ensure author_image exists
        for post in posts:
            post['_id'] = str(post['_id'])
            if 'author_id' in post:
                post['author_id'] = str(post['author_id'])
            # Ensure author_image exists with a default value
            if 'author_image' not in post:
                post['author_image'] = 'default.png'  # Set default profile picture
            # Format the date
            if 'created_at' in post:
                post['created_at'] = post['created_at'].strftime('%B %d, %Y at %I:%M %p')
        
        return render_template('community.html', 
                            student=student,
                            current_time=current_time,
                            posts=posts)
    return redirect(url_for('home.index'))

from werkzeug.exceptions import RequestEntityTooLarge

import ffmpeg
import tempfile

def compress_video(input_path, target_size_mb=25):
    """Compress video to target size while maintaining quality"""
    try:
        print(f"Starting compression for {input_path}")
        # Create a temporary file for the compressed video
        temp_output = tempfile.NamedTemporaryFile(delete=False, suffix='.mp4').name
        
        # Get original video size
        original_size = os.path.getsize(input_path) / (1024 * 1024)  # MB
        print(f"Original size: {original_size:.2f} MB")
        
        # Get video information
        probe = ffmpeg.probe(input_path)
        duration = float(probe['streams'][0]['duration'])
        print(f"Video duration: {duration} seconds")
        
        # Calculate target bitrate (video + audio)
        target_total_bitrate = (target_size_mb * 8192) / duration  # Convert to kilobits
        video_bitrate = int(target_total_bitrate * 0.95)  # 95% for video
        audio_bitrate = int(target_total_bitrate * 0.05)  # 5% for audio
        
        print(f"Target bitrates - Video: {video_bitrate}k, Audio: {audio_bitrate}k")
        
        try:
            # Update status to show processing has started
            update_compression_status(progress=10, status="Starting FFmpeg processing...")
            
            # Compress video with quality preservation
            stream = ffmpeg.input(input_path)
            stream = ffmpeg.output(stream, temp_output,
                               **{
                                   'c:v': 'libx264',
                                   'c:a': 'aac',
                                   'b:v': f'{video_bitrate}k',
                                   'b:a': f'{audio_bitrate}k',
                                   'preset': 'fast',  # Changed to 'fast' for quicker processing
                                   'crf': '28',      # Slightly reduced quality for faster compression
                                   'movflags': '+faststart'
                               })
            
            # Run ffmpeg with progress updates
            process = ffmpeg.run_async(stream, pipe_stdout=True, pipe_stderr=True)
            
            # Update status periodically while processing
            while process.poll() is None:
                update_compression_status(progress=30, status="Processing video...")
                time.sleep(1)
            
            if process.returncode != 0:
                stderr = process.stderr.read().decode() if process.stderr else "No error output"
                raise Exception(f"FFmpeg failed with return code {process.returncode}: {stderr}")
            
            if not os.path.exists(temp_output):
                raise Exception("Output file was not created")
            
            compressed_size = os.path.getsize(temp_output) / (1024 * 1024)  # MB
            print(f"Compression complete. Final size: {compressed_size:.2f} MB")
            
            update_compression_status(progress=90, status="Finalizing...")
            
            return {
                'success': True,
                'output_path': temp_output,
                'original_size': original_size,
                'compressed_size': compressed_size
            }
            
        except ffmpeg.Error as e:
            error_message = e.stderr.decode() if e.stderr else str(e)
            print(f"FFmpeg error: {error_message}")
            if os.path.exists(temp_output):
                os.remove(temp_output)
            raise Exception(f"FFmpeg error: {error_message}")
            
    except Exception as e:
        print(f"Video compression error: {str(e)}")
        if 'temp_output' in locals() and os.path.exists(temp_output):
            os.remove(temp_output)
        return {
            'success': False,
            'error': str(e)
        }

def compress_video_background(input_path, timestamp, original_filename, original_size):
    try:
        print(f"Starting background compression for {original_filename}")
        update_compression_status(
            progress=5,
            status="Initializing compression...",
            in_progress=True
        )
        
        # Compress video
        compression_result = compress_video(input_path)
        
        if compression_result['success']:
            update_compression_status(progress=95, status="Saving compressed video...")
            
            # Generate compressed filename
            compressed_filename = f"compressed_{timestamp}_{original_filename}"
            final_folder = os.path.join(current_app.root_path, 'static', 'uploads')
            os.makedirs(final_folder, exist_ok=True)
            compressed_path = os.path.join(final_folder, compressed_filename)
            
            # Move compressed file to final location
            shutil.move(compression_result['output_path'], compressed_path)
            
            # Calculate compression stats
            compressed_size = os.path.getsize(compressed_path) / (1024 * 1024)
            reduction = ((original_size - compressed_size) / original_size) * 100
            
            print(f"Compression completed successfully. Reduction: {reduction:.1f}%")
            
            # Update status with success
            update_compression_status(
                progress=100,
                status="Complete",
                complete=True,
                success=True,
                result={
                    'filename': compressed_filename,
                    'original_size': f"{original_size:.2f}",
                    'compressed_size': f"{compressed_size:.2f}",
                    'reduction': f"{reduction:.1f}"
                }
            )
        else:
            error_msg = compression_result.get('error', 'Unknown compression error')
            print(f"Compression failed: {error_msg}")
            raise Exception(error_msg)
            
    except Exception as e:
        error_msg = str(e)
        print(f"Compression background error: {error_msg}")
        update_compression_status(
            progress=100,
            status="Failed",
            complete=True,
            success=False,
            error=error_msg
        )
    finally:
        # Clean up temporary file
        if os.path.exists(input_path):
            try:
                os.remove(input_path)
                print(f"Cleaned up temporary file: {input_path}")
            except Exception as e:
                print(f"Error removing temporary file: {str(e)}")

@student_bp.route('/compression_status')
@login_required
def compression_status_route():
    if not session.get('username') or session.get('role') != 'student':
        return jsonify({'error': 'Unauthorized'}), 401

    try:
        status = get_compression_status()
        # Add timestamp to prevent caching
        status['timestamp'] = datetime.now().timestamp()
        return jsonify(status)
    except Exception as e:
        print(f"Error getting compression status: {str(e)}")
        return jsonify({
            'error': str(e),
            'timestamp': datetime.now().timestamp()
        }), 500

@student_bp.route('/community/create_post', methods=['POST'])
@login_required
def create_post():
    if session.get('username') and session.get('role') == 'student':
        try:
            student = db.student_data.find_one({'email': session.get('username')})
            content = request.form.get('content', '').strip()
            media = request.files.get('media')
            
            if not content and not media:
                return jsonify({
                    'success': False,
                    'message': 'Post must contain either text or media'
                }), 400

            post = {
                'author_id': str(student['_id']),
                'author_name': student['name'],
                'author_image': student.get('profile_picture', 'default.png'),
                'content': content,
                'created_at': datetime.now(),
                'likes': [],
                'comments': []
            }
            
            # Handle media upload
            if media and allowed_file(media.filename):
                try:
                    # Generate unique filename with timestamp
                    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                    original_filename = secure_filename(media.filename)
                    filename = f"{timestamp}_{original_filename}"
                    
                    # Ensure upload folder exists
                    upload_folder = os.path.join(current_app.root_path, 'static', 'uploads')
                    os.makedirs(upload_folder, exist_ok=True)
                    
                    media_path = os.path.join(upload_folder, filename)
                    
                    # Save uploaded file
                    media.save(media_path)
                    original_size = os.path.getsize(media_path) / (1024 * 1024)  # Size in MB
                    
                    if is_video(filename):
                        if original_size > 25:  # If video is larger than 25MB
                            compression_result = compress_video(media_path)
                            
                            if compression_result['success']:
                                # Use compressed video
                                compressed_filename = f"compressed_{filename}"
                                compressed_path = os.path.join(upload_folder, compressed_filename)
                                
                                # Move compressed file to uploads directory
                                shutil.move(compression_result['output_path'], compressed_path)
                                
                                # Remove original file
                                os.remove(media_path)
                                
                                post['media'] = {
                                    'type': 'video',
                                    'filename': compressed_filename,
                                    'original_size': f"{compression_result['original_size']:.2f} MB",
                                    'compressed_size': f"{compression_result['compressed_size']:.2f} MB"
                                }
                            else:
                                os.remove(media_path)
                                return jsonify({
                                    'success': False,
                                    'message': f'Error compressing video: {compression_result["error"]}'
                                }), 500
                        else:
                            # Use original video if it's under 25MB
                            post['media'] = {
                                'type': 'video',
                                'filename': filename,
                                'size': f"{original_size:.2f} MB"
                            }
                    else:
                        # Handle image
                        if original_size > 5:  # If image is larger than 5MB
                            os.remove(media_path)
                            return jsonify({
                                'success': False,
                                'message': 'Image size exceeds maximum limit of 5MB'
                            }), 413
                        
                        post['media'] = {
                            'type': 'image',
                            'filename': filename,
                            'size': f"{original_size:.2f} MB"
                        }
                    
                except Exception as e:
                    print(f"Media upload error: {str(e)}")
                    if os.path.exists(media_path):
                        os.remove(media_path)
                    return jsonify({
                        'success': False,
                        'message': f'Error uploading media: {str(e)}'
                    }), 500
            
            # Insert post into database
            result = db.community_posts.insert_one(post)
            
            # Convert ObjectId to string for JSON response
            response_post = post.copy()
            response_post['_id'] = str(result.inserted_id)
            
            return jsonify({
                'success': True,
                'post': response_post,
                'message': 'Post created successfully'
            })
            
        except Exception as e:
            print(f"Error creating post: {str(e)}")
            return jsonify({
                'success': False,
                'message': f'An error occurred: {str(e)}'
            }), 500
    
    return jsonify({
        'success': False,
        'message': 'Unauthorized'
    }), 401

def allowed_file(filename):
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'mp4', 'mov', 'avi', 'webm'}
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def is_video(filename):
    VIDEO_EXTENSIONS = {'mp4', 'mov', 'avi', 'webm'}
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in VIDEO_EXTENSIONS

@student_bp.route('/community/delete_post/<post_id>', methods=['DELETE'])
@login_required
def delete_post(post_id):
    if session.get('username') and session.get('role') == 'student':
        try:
            # Get the post and verify ownership
            student = db.student_data.find_one({'email': session.get('username')})
            post = db.community_posts.find_one({'_id': ObjectId(post_id)})
            
            if not post:
                return jsonify({'success': False, 'message': 'Post not found'}), 404
                
            if str(post.get('author_id')) != str(student.get('_id')):
                return jsonify({'success': False, 'message': 'Unauthorized to delete this post'}), 403

            # Delete associated image if exists
            if post.get('image'):
                image_path = os.path.join(current_app.config['UPLOAD_FOLDER'], post['image'])
                if os.path.exists(image_path):
                    try:
                        os.remove(image_path)
                    except Exception as e:
                        print(f"Error deleting image file: {e}")

            # Delete the post
            result = db.community_posts.delete_one({'_id': ObjectId(post_id)})
            
            if result.deleted_count > 0:
                return jsonify({'success': True, 'message': 'Post deleted successfully'})
            else:
                return jsonify({'success': False, 'message': 'Failed to delete post'}), 500

        except Exception as e:
            print(f"Error deleting post: {e}")
            return jsonify({'success': False, 'message': str(e)}), 500

    return jsonify({'success': False, 'message': 'Unauthorized'}), 401

@student_bp.route('/community/like_post/<post_id>', methods=['POST'])
@login_required
def like_post(post_id):
    if session.get('username') and session.get('role') == 'student':
        student = db.student_data.find_one({'email': session.get('username')})
        post = db.community_posts.find_one({'_id': ObjectId(post_id)})
        
        if student and post:
            student_id = str(student['_id'])
            likes = post.get('likes', [])
            
            if student_id in likes:
                db.community_posts.update_one(
                    {'_id': ObjectId(post_id)},
                    {'$pull': {'likes': student_id}}
                )
                action = 'unliked'
            else:
                db.community_posts.update_one(
                    {'_id': ObjectId(post_id)},
                    {'$addToSet': {'likes': student_id}}
                )
                action = 'liked'
            
            updated_post = db.community_posts.find_one({'_id': ObjectId(post_id)})
            return jsonify({
                'success': True,
                'action': action,
                'likes_count': len(updated_post.get('likes', []))
            })
    
    return jsonify({'success': False}), 401

@student_bp.route('/community/add_comment/<post_id>', methods=['POST'])
@login_required
def add_comment(post_id):
    if session.get('username') and session.get('role') == 'student':
        try:
            student = db.student_data.find_one({'email': session.get('username')})
            data = request.get_json()
            comment_text = data.get('comment', '').strip()
            
            if not comment_text:
                return jsonify({
                    'success': False,
                    'message': 'Comment cannot be empty'
                }), 400

            comment = {
                '_id': ObjectId(),  # Generate a new ObjectId for the comment
                'author_id': str(student['_id']),
                'author_name': student['name'],
                'author_image': student.get('profile_picture', 'default.png'),
                'content': comment_text,
                'created_at': datetime.now()
            }
            
            # Add comment to post
            result = db.community_posts.update_one(
                {'_id': ObjectId(post_id)},
                {'$push': {'comments': comment}}
            )
            
            if result.modified_count > 0:
                return jsonify({
                    'success': True,
                    'comment': {
                        **comment,
                        '_id': str(comment['_id'])  # Convert ObjectId to string
                    }
                })
            
            return jsonify({
                'success': False,
                'message': 'Failed to add comment'
            }), 500
            
        except Exception as e:
            print(f"Error adding comment: {e}")
            return jsonify({
                'success': False,
                'message': 'An error occurred while adding the comment'
            }), 500
    
    return jsonify({
        'success': False,
        'message': 'Unauthorized'
    }), 401

@student_bp.route('/community/delete_comment/<post_id>/<comment_id>', methods=['DELETE'])
@login_required
def delete_comment(post_id, comment_id):
    if session.get('username') and session.get('role') == 'student':
        try:
            student = db.student_data.find_one({'email': session.get('username')})
            
            # Remove comment from post
            result = db.community_posts.update_one(
                {'_id': ObjectId(post_id)},
                {'$pull': {'comments': {'_id': ObjectId(comment_id)}}}
            )
            
            if result.modified_count > 0:
                return jsonify({
                    'success': True,
                    'message': 'Comment deleted successfully'
                })
            
            return jsonify({
                'success': False,
                'message': 'Comment not found'
            }), 404
            
        except Exception as e:
            print(f"Error deleting comment: {e}")
            return jsonify({
                'success': False,
                'message': 'An error occurred while deleting the comment'
            }), 500
    
    return jsonify({
        'success': False,
        'message': 'Unauthorized'
    }), 401

@student_bp.route('/community/edit_post/<post_id>', methods=['PUT'])
@login_required
def edit_post(post_id):
    if session.get('username') and session.get('role') == 'student':
        try:
            data = request.get_json()
            content = data.get('content', '').strip()
            
            if not content:
                return jsonify({
                    'success': False,
                    'message': 'Post content cannot be empty'
                }), 400

            student = db.student_data.find_one({'email': session.get('username')})
            post = db.community_posts.find_one({'_id': ObjectId(post_id)})
            
            if not post:
                return jsonify({
                    'success': False,
                    'message': 'Post not found'
                }), 404
                
            if str(post.get('author_id')) != str(student.get('_id')):
                return jsonify({
                    'success': False,
                    'message': 'Unauthorized to edit this post'
                }), 403

            result = db.community_posts.update_one(
                {'_id': ObjectId(post_id)},
                {'$set': {'content': content}}
            )
            
            if result.modified_count > 0:
                return jsonify({
                    'success': True,
                    'message': 'Post updated successfully'
                })
            else:
                return jsonify({
                    'success': False,
                    'message': 'No changes made to the post'
                }), 400

        except Exception as e:
            print(f"Error editing post: {e}")
            return jsonify({
                'success': False,
                'message': str(e)
            }), 500

    return jsonify({
        'success': False,
        'message': 'Unauthorized'
    }), 401

@student_bp.route('/community/edit_comment/<post_id>/<comment_id>', methods=['PUT'])
@login_required
def edit_comment(post_id, comment_id):
    if session.get('username') and session.get('role') == 'student':
        try:
            data = request.get_json()
            new_content = data.get('content', '').strip()
            
            if not new_content:
                return jsonify({
                    'success': False,
                    'message': 'Comment cannot be empty'
                }), 400

            student = db.student_data.find_one({'email': session.get('username')})
            
            # Update the comment in the post's comments array
            result = db.community_posts.update_one(
                {
                    '_id': ObjectId(post_id),
                    'comments._id': ObjectId(comment_id),
                    'comments.author_id': str(student['_id'])  # Ensure only author can edit
                },
                {'$set': {'comments.$.content': new_content}}
            )
            
            if result.modified_count > 0:
                return jsonify({
                    'success': True,
                    'message': 'Comment updated successfully'
                })
            else:
                return jsonify({
                    'success': False,
                    'message': 'Comment not found or unauthorized'
                }), 404

        except Exception as e:
            print(f"Error editing comment: {e}")
            return jsonify({
                'success': False,
                'message': 'An error occurred while editing the comment'
            }), 500
    
    return jsonify({
        'success': False,
        'message': 'Unauthorized'
    }), 401

from threading import Thread
import tempfile
import os
import shutil
from datetime import datetime
from werkzeug.utils import secure_filename

# Global variable to track compression status
compression_status = {
    'in_progress': False,
    'progress': 0,
    'complete': False,
    'success': False,
    'result': None,
    'error': None
}

def get_compression_status():
    return compression_status

def update_compression_status(**kwargs):
    global compression_status
    compression_status.update(kwargs)

@student_bp.route('/start_video_compression', methods=['POST'])
@login_required
def start_video_compression():
    if not session.get('username') or session.get('role') != 'student':
        return jsonify({'error': 'Unauthorized'}), 401

    try:
        if 'video' not in request.files:
            return jsonify({'error': 'No video file provided'}), 400
            
        video_file = request.files['video']
        if not video_file.filename or not is_video(video_file.filename):
            return jsonify({'error': 'Invalid video file type'}), 400

        # Create temp upload directory if it doesn't exist
        temp_folder = os.path.join(current_app.root_path, 'static', 'uploads', 'temp')
        os.makedirs(temp_folder, exist_ok=True)
        
        # Save original file with timestamp
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        original_filename = secure_filename(video_file.filename)
        temp_filename = f"temp_{timestamp}_{original_filename}"
        temp_path = os.path.join(temp_folder, temp_filename)
        
        video_file.save(temp_path)
        original_size = os.path.getsize(temp_path) / (1024 * 1024)  # Size in MB

        # Reset compression status
        update_compression_status(
            in_progress=True,
            progress=0,
            complete=False,
            success=False,
            result=None,
            error=None
        )

        # Start compression in background
        compression_thread = Thread(
            target=compress_video_background,
            args=(temp_path, timestamp, original_filename, original_size)
        )
        compression_thread.daemon = True  # Make thread daemon so it doesn't block application shutdown
        compression_thread.start()

        return jsonify({
            'success': True,
            'message': 'Compression started',
            'original_size': f"{original_size:.2f}"
        })

    except Exception as e:
        print(f"Error in start_video_compression: {str(e)}")
        return jsonify({'error': str(e)}), 500

@student_bp.route('/online_class_student')
def online_class_student():
    username = session.get('username')
    if not username:
        flash('Please log in as a student to access this page.', 'warning')
        return redirect(url_for('home.index'))

    student = db.student_data.find_one({'email': username})
    if not student:
        flash('Student not found.', 'danger')
        return redirect(url_for('home.index'))

    # Format class and section to match the online_classes collection format
    student_class = f"{student['class']} {student['division']}"

    # Fetch online classes for student's class
    online_classes = list(db.online_classes.find({
        'class_name': student_class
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

        # Get teacher name for each class
        teacher = db.teacher_data.find_one({'_id': class_info['teacher_id']})
        if teacher:
            class_info['teacher_name'] = teacher.get('name', 'Unknown Teacher')

    return render_template('student/online_class_student.html',
                         student=student,
                         online_classes=online_classes)

@student_bp.route('/student_certificates')
@login_required
def student_certificates():
    if session.get('username') and session.get('role') == 'student':
        try:
            student = db.student_data.find_one({'email': session.get('username')})
            
            # Get all certificates for the student
            certificates = list(db.certificates.find({
                'participant_data.Email': student['email'],
                'status': 'Active'
            }).sort('generated_at', -1))

            # Enhance certificate data with event details
            for cert in certificates:
                # Get event details
                event = db.certificate_events.find_one({'_id': ObjectId(cert['event_id'])})
                if event:
                    cert['event_name'] = event.get('name', 'Unknown Event')
                else:
                    cert['event_name'] = 'Unknown Event'
                
                # Convert ObjectId to string
                cert['_id'] = str(cert['_id'])

            return render_template('student/student_certificates.html',
                                student=student,
                                certificates=certificates,
                                current_time=datetime.now())
                                
        except Exception as e:
            print(f"Error fetching certificates: {str(e)}")
            flash('Error fetching certificates', 'error')
            return redirect(url_for('student.student_index'))

    return redirect(url_for('auth.login'))

@student_bp.route('/download_student_certificate/<certificate_id>')
@login_required
def download_student_certificate(certificate_id):
    if session.get('username') and session.get('role') == 'student':
        try:
            student = db.student_data.find_one({'email': session.get('username')})
            
            # Find the certificate
            certificate = db.certificates.find_one({
                '_id': ObjectId(certificate_id),
                'participant_data.Email': student['email']
            })

            if not certificate:
                flash('Certificate not found', 'error')
                return redirect(url_for('student.student_certificates'))

            # Get the file path
            file_path = os.path.join(current_app.root_path, 'static', certificate['file_path'])
            
            if not os.path.exists(file_path):
                flash('Certificate file not found', 'error')
                return redirect(url_for('student.student_certificates'))

            # Generate a clean filename for download
            download_name = f"certificate_{certificate['certificate_number']}.pdf"

            return send_file(
                file_path,
                as_attachment=True,
                download_name=download_name,
                mimetype='application/pdf'
            )

        except Exception as e:
            print(f"Error downloading certificate: {str(e)}")
            flash('Error downloading certificate', 'error')
            return redirect(url_for('student.student_certificates'))

    return redirect(url_for('auth.login'))