from flask import Blueprint, render_template, request, redirect, url_for, session, flash, jsonify, make_response, send_file
from pymongo import MongoClient
from datetime import datetime, timedelta
from werkzeug.utils import secure_filename
from app import app
import pandas as pd
import os
import stripe
from bson import ObjectId
import io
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

parent_bp = Blueprint('parent', __name__)

client = MongoClient('mongodb+srv://antonthomas:antonthomas@cluster0.dc87twj.mongodb.net/sms?retryWrites=true&w=majority&appName=Cluster0')
db = client.sms
collection = db.student_data
fee_collection = db.fee
collection_subscriptions = db.subscriptions
student_notifications_collection = db.student_notifications

from .ml_analysis import preprocess_data, train_model, analyze_student_performance
import pandas as pd


@parent_bp.route('/parent_index/<student_id>')
@parent_bp.route('/parent_index')
@login_required
def parent_index(student_id=None):
    if session.get('username') and session.get('role') == 'parent':
        current_time = datetime.now()
        parent_email = session.get('username')
        
        # Get parent data
        parent_data = db.parent_data.find_one({'email': parent_email})
        
        # Get all children count
        total_children = db.parent_data.count_documents({'email': parent_email})
        
        # Debug print
        print(f"Total children found for {parent_email}: {total_children}")
        
        selected_student = None
        analysis_result = None
        fees = None

        if student_id:
            selected_student = db.student_data.find_one({'_id': ObjectId(student_id)})
            if selected_student:
                # Get fees information
                fees = list(fee_collection.find({
                    'student_id': str(selected_student['_id']),
                    'status': 'pending'
                }))
                
                for fee in fees:
                    if 'due_date' in fee:
                        due_date = fee['due_date']
                        if isinstance(due_date, str):
                            due_date = datetime.strptime(due_date, '%Y-%m-%d')
                        days_until_due = (due_date - datetime.now()).days
                        fee['days_until_due'] = days_until_due

                # Fetch stored performance data
                stored_performance = db.student_performance.find_one({
                    'student_id': selected_student['_id']
                })

                if stored_performance:
                    # Use stored performance data
                    analysis_result = {
                        'avg_assignment_score': stored_performance['avg_assignment_score'],
                        'avg_exam_score': stored_performance['avg_exam_score'],
                        'attendance_rate': stored_performance['attendance_rate'],
                        'predicted_performance': stored_performance['predicted_performance'],
                        'risk_level': stored_performance['risk_level'],
                        'total_assignments': len(list(db.submissions.find({'student_id': selected_student['_id']}))),
                        'total_exams': len(list(db.exam_marks.find({'student_id': ObjectId(selected_student['_id'])}))),
                        'total_days': len(list(db.attendance.find({'adm_no': selected_student['adm_no']}))),
                        'performance_status': get_performance_status(
                            stored_performance['avg_assignment_score'],
                            stored_performance['avg_exam_score'],
                            stored_performance['attendance_rate']
                        ),
                        'suggestions': generate_suggestions(
                            stored_performance['avg_assignment_score'],
                            stored_performance['avg_exam_score'],
                            stored_performance['attendance_rate']
                        )
                    }
                else:
                    # Fallback to existing calculation if no stored data
                    try:
                        # Fetch submissions (assignments)
                        submissions = list(db.submissions.find({'student_id': selected_student['_id']}))
                        
                        # Fetch exam marks
                        exam_marks = list(db.exam_marks.find({'student_id': ObjectId(selected_student['_id'])}))
                        
                        # Fetch attendance records
                        attendance_records = list(db.attendance.find({'adm_no': selected_student['adm_no']}))
                        
                        # Calculate average assignment score
                        total_assignments = len(submissions)
                        if total_assignments > 0:
                            total_score = sum(float(submission.get('mark', 0)) for submission in submissions)
                            avg_assignment_score = (total_score / total_assignments)
                        else:
                            avg_assignment_score = 0
                        
                        # Calculate average exam score
                        total_exams = len(exam_marks)
                        if total_exams > 0:
                            total_exam_score = sum(float(mark.get('marks', 0)) for mark in exam_marks)
                            avg_exam_score = total_exam_score / total_exams
                        else:
                            avg_exam_score = 0
                        
                        # Calculate attendance percentage
                        total_days = len(attendance_records)
                        if total_days > 0:
                            present_days = sum(1 for record in attendance_records if record.get('status') == 'Present')
                            attendance_rate = (present_days / total_days) * 100
                        else:
                            attendance_rate = 0

                        # Generate performance metrics
                        analysis_result = {
                            'avg_assignment_score': round(avg_assignment_score, 2),
                            'avg_exam_score': round(avg_exam_score, 2),
                            'attendance_rate': round(attendance_rate, 2),
                            'total_assignments': total_assignments,
                            'total_exams': total_exams,
                            'total_days': total_days
                        }

                        # Add performance indicators
                        analysis_result['performance_status'] = get_performance_status(
                            avg_assignment_score, 
                            avg_exam_score, 
                            attendance_rate
                        )
                        # Add suggestions
                        analysis_result['suggestions'] = generate_suggestions(
                            avg_assignment_score,
                            avg_exam_score,
                            attendance_rate
                        )

                    except Exception as e:
                        print(f"Error in analysis: {str(e)}")
                        analysis_result = {'error': str(e)}
        else:
            return redirect(url_for('parent.select_child'))

        # Print debug information
        print("Selected Student:", selected_student)
        print("Analysis Result:", analysis_result)
        print("Fees:", fees)

        return render_template('parent/index.html',
                            parent=parent_data,
                            selected_student=selected_student,
                            current_time=current_time,
                            fees=fees,
                            analysis_result=analysis_result,
                            total_children=total_children)
    else:
        flash('Please log in as a parent to access the dashboard.', 'warning')
        return redirect(url_for('home.index'))

def get_performance_status(assignment_score, exam_score, attendance_rate):
    # Calculate overall performance (simple weighted average)
    overall_score = (assignment_score * 0.3) + (exam_score * 0.4) + (attendance_rate * 0.3)
    
    if overall_score >= 80:
        return {'level': 'Excellent', 'color': 'success'}
    elif overall_score >= 65:
        return {'level': 'Good', 'color': 'info'}
    elif overall_score >= 50:
        return {'level': 'Average', 'color': 'warning'}
    else:
        return {'level': 'Needs Improvement', 'color': 'danger'}

def generate_suggestions(assignment_score, exam_score, attendance_rate):
    suggestions = []
    
    if attendance_rate < 85:
        suggestions.append("Regular attendance is crucial for academic success. Try to maintain above 85% attendance.")
    
    if assignment_score < 70:
        suggestions.append("Focus on completing assignments on time and maintaining quality work.")
    
    if exam_score < 70:
        suggestions.append("Consider additional study time and exam preparation strategies.")
    
    if len(suggestions) == 0:
        suggestions.append("Keep up the excellent work! Consider taking on additional academic challenges.")
    
    return suggestions

@parent_bp.route('/select_child')
@login_required
def select_child():
    if session.get('username') and session.get('role') == 'parent':
        parent_email = session.get('username')
        print(f"Select Child - Parent Email: {parent_email}")
        
        # Get parent data
        parent_data = db.parent_data.find_one({'email': parent_email})
        
        # Get all students associated with this parent's email
        parent_records = list(db.parent_data.find({
            'email': parent_email
        }))
        
        print(f"Select Child - Found {len(parent_records)} parent records")
        
        if not parent_records:
            print("No parent records found!")
            flash('No students found.', 'warning')
            return redirect(url_for('parent.parent_index'))
        
        # Get complete student details for each student
        children = []
        for parent_record in parent_records:
            print(f"Processing parent record: {parent_record}")
            student = db.student_data.find_one({'_id': ObjectId(parent_record['student_id'])})
            if student:
                student_info = {
                    'student_id': str(student['_id']),
                    'name': parent_record['student_name'],
                    'class': parent_record['student_class'],
                    'division': parent_record['student_division'],
                    'adm_no': student.get('adm_no', ''),
                    'profile_picture': student.get('profile_picture', 'default.jpg')
                }
                children.append(student_info)
                print(f"Added child: {student_info}")
        
        print(f"Total children processed: {len(children)}")
        
        return render_template('parent/select_child.html', 
                            children=children,
                            parent=parent_data,
                            current_time=datetime.now())
    
    flash('Please log in as a parent to access this feature.', 'warning')
    return redirect(url_for('home.index'))

@parent_bp.route('/parent_attendance/<student_id>')
@login_required
def parent_attendance(student_id):
    if session.get('username') and session.get('role') == 'parent':
        student = db.student_data.find_one({'_id': ObjectId(student_id)})
        if not student:
            flash('Student not found.', 'danger')
            return redirect(url_for('parent.parent_index'))

        attendance_reports = list(db.attendance.find({'adm_no': student['adm_no']}))

        if not attendance_reports:
            flash('No attendance records found.', 'info')

        current_time = datetime.now()
        return render_template('parent/parent_attendance.html', 
                            attendance_reports=attendance_reports, 
                            student=student,
                            current_time=current_time)
    else:
        flash('Please log in as a parent to access this page.', 'warning')
        return redirect(url_for('home.index'))

@parent_bp.route('/get_attendance_status/<student_id>')
@login_required
def get_attendance_status(student_id):
    date = request.args.get('date')
    
    student = db.student_data.find_one({'_id': ObjectId(student_id)})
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

@parent_bp.route('/get_attendance_report/<student_id>')
@login_required
def get_attendance_report(student_id):
    try:
        student = db.student_data.find_one({'_id': ObjectId(student_id)})
        if not student:
            return jsonify({'success': False, 'message': 'Student not found'})

        attendance_records = list(db.attendance.find({'adm_no': student['adm_no']}))
        
        if not attendance_records:
            return jsonify({'success': False, 'message': 'No attendance records found'})

        # Calculate attendance statistics
        total_days = len(attendance_records)
        present_days = sum(1 for record in attendance_records 
                         if record.get('fn_status') == 'X' or record.get('an_status') == 'X')

        # Get the date range
        dates = [datetime.strptime(record['date'], '%Y-%m-%d') for record in attendance_records]
        actual_start_date = min(dates).strftime('%Y-%m-%d')
        actual_end_date = max(dates).strftime('%Y-%m-%d')

        # Calculate attendance percentage
        attendance_percentage = (present_days / (total_days * 2)) * 100 if total_days > 0 else 0

        return jsonify({
            'success': True,
            'class': student['class'],
            'division': student['division'],
            'attendance_percentage': round(attendance_percentage, 2),
            'start_date': actual_start_date,
            'end_date': actual_end_date
        })
    except Exception as e:
        app.logger.error(f"Error loading attendance report: {str(e)}")
        return jsonify({
            'success': False, 
            'message': 'An error occurred while loading attendance report. Please try again.'
        })

@parent_bp.route('/download_attendance_pdf/<student_id>')
@login_required
def download_attendance_pdf(student_id):
    try:
        student = db.student_data.find_one({'_id': ObjectId(student_id)})
        if not student:
            flash('Student not found.', 'danger')
            return redirect(url_for('parent.parent_index'))

        attendance_records = list(db.attendance.find({'adm_no': student['adm_no']}))
        
        # Create PDF using ReportLab
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4)
        elements = []
        
        # Add title
        styles = getSampleStyleSheet()
        elements.append(Paragraph(f"Attendance Report - {student['name']}", styles['Title']))
        elements.append(Spacer(1, 12))
        
        # Add student details
        elements.append(Paragraph(f"Class: {student['class']} {student['division']}", styles['Normal']))
        elements.append(Paragraph(f"Admission Number: {student['adm_no']}", styles['Normal']))
        elements.append(Spacer(1, 12))
        
        # Create table data
        data = [['Date', 'Forenoon', 'Afternoon']]
        for record in attendance_records:
            data.append([
                record['date'],
                'Present' if record.get('fn_status') == 'X' else 'Absent',
                'Present' if record.get('an_status') == 'X' else 'Absent'
            ])
        
        # Create and style the table
        table = Table(data)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 14),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
            ('TEXTCOLOR', (0, 1), (-1, -1), colors.black),
            ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 1), (-1, -1), 12),
            ('GRID', (0, 0), (-1, -1), 1, colors.black)
        ]))
        elements.append(table)
        
        # Build PDF
        doc.build(elements)
        buffer.seek(0)
        
        return send_file(
            buffer,
            as_attachment=True,
            download_name=f'attendance_report_{student["name"]}.pdf',
            mimetype='application/pdf'
        )
        
    except Exception as e:
        app.logger.error(f"Error generating PDF: {str(e)}")
        flash('Error generating PDF report.', 'danger')
        return redirect(url_for('parent.parent_attendance', student_id=student_id))

@parent_bp.route('/parent_leave/<student_id>')
@login_required
def parent_leave(student_id):
    if session.get('username') and session.get('role') == 'parent':
        try:
            print(f"Debug: Fetching data for student_id: {student_id}")
            
            student = db.student_data.find_one({'_id': ObjectId(student_id)})
            print(f"Debug: Found student: {student}")
            
            if not student:
                flash('Student not found.', 'danger')
                return redirect(url_for('parent.parent_index'))

            # Convert student_id to ObjectId for querying
            student_id_obj = ObjectId(student_id)

            # Get all leave applications for this student using ObjectId
            pending_leaves = list(db.leave_applications.find({
                'student_id': student_id_obj,  # Changed from string to ObjectId
                'status': 'Approved'  # Your sample shows 'Approved' status
            }).sort('applied_on', -1))
            print(f"Debug: Pending leaves found: {len(pending_leaves)}")

            approved_leaves = list(db.leave_applications.find({
                'student_id': student_id_obj,  # Changed from string to ObjectId
                'status': 'Approved'
            }).sort('applied_on', -1))
            print(f"Debug: Approved leaves found: {len(approved_leaves)}")

            rejected_leaves = list(db.leave_applications.find({
                'student_id': student_id_obj,  # Changed from string to ObjectId
                'status': 'Rejected'
            }).sort('applied_on', -1))
            print(f"Debug: Rejected leaves found: {len(rejected_leaves)}")

            # Process dates and format leave types for all applications
            for leaves in [pending_leaves, approved_leaves, rejected_leaves]:
                for leave in leaves:
                    leave['_id'] = str(leave['_id'])  # Convert ObjectId to string
                    leave['student_id'] = str(leave['student_id'])  # Convert ObjectId to string
                    leave['leave_date'] = leave['leave_date'].strftime('%Y-%m-%d')
                    leave['applied_on'] = leave['applied_on'].strftime('%Y-%m-%d %H:%M')
                    leave['leave_type'] = 'Full Day' if leave['leave_type'] == 'full_day' else 'Half Day (FN)' if leave['leave_type'] == 'half_day_fn' else 'Half Day (AN)'
                    leave['remarks'] = leave.get('remarks', '')
                    if leave.get('reviewed_at'):
                        leave['reviewed_at'] = leave['reviewed_at'].strftime('%Y-%m-%d %H:%M')

            print(f"Debug: Rendering template with:")
            print(f"Debug: Pending leaves: {pending_leaves}")
            print(f"Debug: Approved leaves: {approved_leaves}")
            print(f"Debug: Rejected leaves: {rejected_leaves}")

            return render_template('parent/parent_leave.html',
                               student=student,
                               pending_leaves=pending_leaves,
                               approved_leaves=approved_leaves,
                               rejected_leaves=rejected_leaves,
                               current_time=datetime.now())

        except Exception as e:
            app.logger.error(f"Error in parent_leave: {str(e)}")
            print(f"Debug: Exception occurred: {str(e)}")
            flash('An error occurred while fetching leave applications.', 'danger')
            return redirect(url_for('parent.parent_index'))
    else:
        flash('Please log in as a parent to access this page.', 'warning')
        return redirect(url_for('home.index'))

@parent_bp.route('/get_leave_status/<student_id>')
@login_required
def get_leave_status(student_id):
    try:
        status_filter = request.args.get('status', 'all')
        student = db.student_data.find_one({'_id': ObjectId(student_id)})
        if not student:
            return jsonify({'success': False, 'message': 'Student not found'})

        # Build the query
        query = {'student_id': student_id}  # Using the string ID directly
        if status_filter != 'all':
            query['status'] = status_filter

        # Get filtered leave applications
        leave_applications = list(db.leave_applications.find(query).sort('leave_date', -1))

        processed_applications = []
        for app in leave_applications:
            processed_applications.append({
                '_id': str(app['_id']),
                'leave_date': app['leave_date'].strftime('%Y-%m-%d'),
                'leave_type': 'Full Day' if app['leave_type'] == 'full_day' else 'Half Day (FN)' if app['leave_type'] == 'half_day_fn' else 'Half Day (AN)',
                'reason': app['reason'].strip(),
                'status': app['status'],
                'applied_on': app['applied_on'].strftime('%Y-%m-%d %H:%M'),
                'remarks': app.get('remarks', '-'),
                'reviewed_at': app['reviewed_at'].strftime('%Y-%m-%d %H:%M') if app.get('reviewed_at') else '-',
                'student_name': app['student_name'],
                'adm_no': app['adm_no'],
                'class': app['class'],
                'division': app['division']
            })

        return jsonify({
            'success': True,
            'applications': processed_applications
        })

    except Exception as e:
        app.logger.error(f"Error fetching leave status: {str(e)}")
        return jsonify({
            'success': False,
            'message': 'An error occurred while fetching leave status'
        })

@parent_bp.route('/parent_fees_student/<student_id>')
@login_required
def parent_fees_student(student_id):
    if session.get('username') and session.get('role') == 'parent':
        parent_email = session.get('username')
        parent_data = db.parent_data.find_one({'email': parent_email})
        student = db.student_data.find_one({'_id': ObjectId(student_id)})
        current_time = datetime.now()
        
        # Fetch fee information for the student (unpaid fees)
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
        all_fees = list(fee_collection.find(fees_query))

        # Fetch paid fees for the current student
        paid_fees = list(db.fee_payment.find({'username': student['email'], 'status': 'paid'}))
        paid_fee_ids = [str(fee['fee_id']) for fee in paid_fees]

        # Filter out paid fees from unpaid fees
        fees = [fee for fee in all_fees if str(fee['_id']) not in paid_fee_ids]
        for fee in fees:
            fee['_id'] = str(fee['_id'])
        for fee in fees:
            if 'due_date' in fee:
                if isinstance(fee['due_date'], str):
                    fee['due_date'] = datetime.strptime(fee['due_date'], '%Y-%m-%d').date()
                fee['days_until_due'] = (fee['due_date'] - current_time.date()).days

        # Enrich paid_fees with fee details (category_name, amount, etc.)
        for paid_fee in paid_fees:
            fee_details = fee_collection.find_one({'_id': ObjectId(paid_fee['fee_id'])})
            paid_fee['_id'] = str(paid_fee['_id'])
            paid_fee['amount'] = paid_fee.get('amount') or (fee_details.get('amount') if fee_details else None)
            paid_fee['category_name'] = fee_details.get('category_name') if fee_details else paid_fee.get('fee_category', 'Unknown')
            paid_fee['description'] = fee_details.get('description') if fee_details else 'Fee details not found'
            if 'payment_date' not in paid_fee and 'date' in paid_fee:
                paid_fee['payment_date'] = paid_fee['date']

        return render_template('parent/parent_fees_student.html', 
                               parent=parent_data,
                               student=student, 
                               current_time=current_time, 
                               fees=fees,
                               paid_fees=paid_fees,
                               selected_student=student)
    else:
        flash('Please log in as a parent to access this page.', 'warning')
        return redirect(url_for('home.index'))

@parent_bp.route('/create_parent_checkout_session', methods=['POST'])
@login_required
def create_parent_checkout_session():
    try:
        data = request.get_json()
        amount = int(data.get('amount'))
        fee_category = data.get('fee_category')
        fee_id = data.get('fee_id')
        student_id = data.get('student_id')

        student = db.student_data.find_one({'_id': ObjectId(student_id)})
        if not student:
            return jsonify({'error': 'Student not found'}), 404

        checkout_session = stripe.checkout.Session.create(
            payment_method_types=['card'],
            line_items=[{
                'price_data': {
                    'currency': 'inr',
                    'unit_amount': amount,
                    'product_data': {
                        'name': f'Fee Payment - {fee_category}',
                        'description': f'Payment for {student["name"]} - {fee_category}',
                    },
                },
                'quantity': 1,
            }],
            mode='payment',
            success_url=url_for('parent.payment_success', fee_id=fee_id, student_id=student_id, _external=True),
            cancel_url=url_for('parent.payment_cancel', student_id=student_id, _external=True)
        )

        return jsonify({'checkout_url': checkout_session.url})

    except Exception as e:
        app.logger.error(f"Error creating checkout session: {str(e)}")
        return jsonify({'error': str(e)}), 500

@parent_bp.route('/payment_success')
@login_required
def payment_success():
    fee_id = request.args.get('fee_id')
    student_id = request.args.get('student_id')
    
    try:
        student = db.student_data.find_one({'_id': ObjectId(student_id)})
        if not student:
            flash('Student not found.', 'error')
            return redirect(url_for('parent.parent_index'))

        # Record the payment
        db.fee_payment.insert_one({
            'fee_id': fee_id,
            'student_id': student_id,
            'username': student['email'],
            'status': 'paid',
            'payment_date': datetime.now()
        })

        flash('Payment successful! The fee has been marked as paid.', 'success')
        return redirect(url_for('parent.parent_fees_student', student_id=student_id))

    except Exception as e:
        app.logger.error(f"Error processing payment success: {str(e)}")
        flash('An error occurred while processing your payment.', 'error')
        return redirect(url_for('parent.parent_fees_student', student_id=student_id))

@parent_bp.route('/payment_cancel')
@login_required
def payment_cancel():
    student_id = request.args.get('student_id')
    flash('Payment cancelled.', 'warning')
    return redirect(url_for('parent.parent_fees_student', student_id=student_id))

@parent_bp.route('/parent_exam_results/<student_id>')
@login_required
def parent_exam_results(student_id):
    if session.get('username') and session.get('role') == 'parent':
        student = db.student_data.find_one({'_id': ObjectId(student_id)})
        if not student:
            flash('Student not found.', 'danger')
            return redirect(url_for('parent.parent_index'))

        current_time = datetime.now()
        
        # Fetch exam marks for the student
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
        
        return render_template('parent/parent_exam_results.html', 
                             student=student, 
                             current_time=current_time, 
                             exam_marks=exam_marks)
    else:
        flash('Please log in as a parent to access this page.', 'warning')
        return redirect(url_for('home.index'))

@parent_bp.route('/parent_events/<student_id>')
@login_required
def parent_events(student_id):
    if session.get('username') and session.get('role') == 'parent':
        # Fetch the student
        student = db.student_data.find_one({'_id': ObjectId(student_id)})
        
        if not student:
            flash('Student data not found.', 'danger')
            return redirect(url_for('parent.parent_index'))

        # Fetch all events
        current_date = datetime.now().date()
        events = list(db.events.find({
            'date': {'$gte': current_date.strftime('%Y-%m-%d')}
        }).sort('date', 1))  # Sort events by date in ascending order

        # Convert string dates to datetime objects for comparison
        for event in events:
            event['date'] = datetime.strptime(event['date'], '%Y-%m-%d').date()

        current_time = datetime.now()
        
        return render_template('parent/parent_events.html', 
                           student=student,
                           events=events,
                           current_time=current_time,
                           selected_student=student)
    else:
        flash('Please log in as a parent to access this page.', 'warning')
        return redirect(url_for('home.index'))

@parent_bp.route('/parent_paid_fees_student/<student_id>')
@login_required
def parent_paid_fees_student(student_id):
    if session.get('username') and session.get('role') == 'parent':
        student = db.student_data.find_one({'_id': ObjectId(student_id)})
        current_time = datetime.now()
        # Fetch only paid fees for the current student
        paid_fees = list(db.fee_payment.find({
            'username': student['email'],
            'status': 'paid'
        }))
        # Fetch the corresponding fee details and add them to paid_fees
        for paid_fee in paid_fees:
            fee_details = fee_collection.find_one({'_id': ObjectId(paid_fee['fee_id'])})
            paid_fee['_id'] = str(paid_fee['_id'])  # Ensure _id is string for template
            paid_fee['amount'] = paid_fee.get('amount') or (fee_details.get('amount') if fee_details else None)
            paid_fee['category_name'] = fee_details.get('category_name') if fee_details else paid_fee.get('fee_category', 'Unknown')
            paid_fee['description'] = fee_details.get('description') if fee_details else 'Fee details not found'
            if 'payment_date' not in paid_fee and 'date' in paid_fee:
                paid_fee['payment_date'] = paid_fee['date']
        return render_template('parent/parent_paid_fees_student.html', 
                               student=student, 
                               current_time=current_time, 
                               paid_fees=paid_fees)
    else:
        flash('Please log in as a parent to access this page.', 'warning')
        return redirect(url_for('home.index'))

@parent_bp.route('/parent_generate_fee_report', methods=['POST'])
@login_required
def parent_generate_fee_report():
    if session.get('username') and session.get('role') == 'parent':
        try:
            fee_id = request.form.get('fee_id')
            student_id = request.form.get('student_id')
            student = db.student_data.find_one({'_id': ObjectId(student_id)})
            fee_payment = db.fee_payment.find_one({'_id': ObjectId(fee_id)})
            if not fee_payment:
                flash('Fee payment record not found.', 'error')
                return redirect(url_for('parent.parent_paid_fees_student', student_id=student_id))
            # Create PDF buffer
            buffer = io.BytesIO()
            doc = SimpleDocTemplate(
                buffer,
                pagesize=letter,
                rightMargin=50,
                leftMargin=50,
                topMargin=50,
                bottomMargin=30
            )
            elements = []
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
            elements.append(Paragraph("Scholarch", styles['SchoolTitle']))
            elements.append(Paragraph("Fee Payment Receipt", styles['ReceiptTitle']))
            elements.append(HRFlowable(
                width="90%",
                thickness=2,
                color=colors.HexColor('#1a237e'),
                spaceBefore=10,
                spaceAfter=20
            ))
            receipt_info = [
                ["Receipt No:", str(fee_payment['_id']), "Date:", fee_payment.get('payment_date', fee_payment.get('date')).strftime('%d %B %Y') if fee_payment.get('payment_date', fee_payment.get('date')) else 'N/A'],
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
            elements.append(Paragraph("Payment Details", styles['ReceiptTitle']))
            payment_details = [
                ["Fee Category", "Amount", "Payment Status", "Transaction ID"],
                [
                    fee_payment.get('fee_category', 'N/A'),
                    f"₹{fee_payment.get('amount', 0):,.2f}",
                    fee_payment.get('status', 'N/A').upper(),
                    (fee_payment.get('session_id', 'N/A')[:20] + '...') if len(str(fee_payment.get('session_id', 'N/A'))) > 20 else fee_payment.get('session_id', 'N/A')
                ]
            ]
            payment_table = Table(payment_details, colWidths=[2*inch, 1.5*inch, 1.5*inch, 2*inch])
            payment_table.setStyle(TableStyle([
                ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1a237e')),
                ('TEXTCOLOR', (0,0), (-1,0), colors.white),
                ('ALIGN', (0,0), (-1,-1), 'CENTER'),
                ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
                ('FONTSIZE', (0,0), (-1,0), 10),
                ('FONTNAME', (0,1), (-1,-1), 'Helvetica'),
                ('FONTSIZE', (0,1), (-1,-1), 9),
                ('BACKGROUND', (0,1), (-1,-1), colors.HexColor('#f3f4f6')),
                ('GRID', (0,0), (-1,-1), 1, colors.HexColor('#1a237e')),
                ('TOPPADDING', (0,0), (-1,-1), 8),
                ('BOTTOMPADDING', (0,0), (-1,-1), 8),
                ('WORDWRAP', (0,0), (-1,-1), True),
                ('LEFTPADDING', (0,0), (-1,-1), 5),
                ('RIGHTPADDING', (0,0), (-1,-1), 5),
            ]))
            elements.append(payment_table)
            elements.append(Spacer(1, 30))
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
            return redirect(url_for('parent.parent_paid_fees_student', student_id=request.form.get('student_id')))
    flash('Please log in as a parent to access this page.', 'warning')
    return redirect(url_for('home.index'))
