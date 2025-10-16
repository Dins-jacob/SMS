import pandas as pd
from sklearn.preprocessing import StandardScaler
from sklearn.ensemble import RandomForestRegressor
import matplotlib.pyplot as plt
import seaborn as sns
import numpy as np
from app.student import db

def preprocess_data(df):
    # Handle missing values
    df = df.fillna(0)
    
    # Ensure all columns are numeric
    for col in df.columns:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    
    return df

def train_model(data):
    X = data[['assignment_marks', 'exam_marks', 'attendance_percentage']]
    y = data['final_grade']
    
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)
    
    model = RandomForestRegressor(n_estimators=100, random_state=42)
    model.fit(X_scaled, y)
    
    return model, scaler

def analyze_student_performance(data, model, scaler):
    required_columns = ['assignment_marks', 'exam_marks', 'attendance_percentage', 'exam_category_id']
    
    # Check if all required columns are present in the data
    missing_columns = [col for col in required_columns if col not in data.columns]
    if missing_columns:
        return {
            'error': f"Missing required columns: {', '.join(missing_columns)}. Please ensure all required data is available."
        }

    # Fetch total marks for each exam from the assigned_exams collection
    exam_totals = {}
    for exam_category_id in data['exam_category_id'].unique():
        assigned_exam = db.assigned_exams.find_one({'exam_category_id': exam_category_id})
        if assigned_exam:
            exam_totals[exam_category_id] = assigned_exam['total_marks']
        else:
            return {
                'error': f"Could not find total marks for exam category {exam_category_id}."
            }

    # Calculate exam scores as percentages
    data['exam_score_percentage'] = data.apply(
        lambda row: (row['exam_marks'] / exam_totals[row['exam_category_id']]) * 100 
        if row['exam_category_id'] in exam_totals else 0, 
        axis=1
    )

    X = data[['assignment_marks', 'exam_score_percentage', 'attendance_percentage']]
    X_scaled = scaler.transform(X)
    
    predicted_performance = model.predict(X_scaled).mean()
    
    avg_assignment_score = data['assignment_marks'].mean()
    avg_exam_score = data['exam_score_percentage'].mean()
    attendance_rate = data['attendance_percentage'].mean()
    
    suggestions = []
    if avg_assignment_score < 60:
        suggestions.append("Focus on improving assignment scores.")
    if avg_exam_score < 60:
        suggestions.append("Work on exam preparation strategies.")
    if attendance_rate < 80:
        suggestions.append("Improve class attendance for better overall performance.")
    
    return {
        'predicted_performance': predicted_performance,
        'avg_assignment_score': avg_assignment_score,
        'avg_exam_score': avg_exam_score,
        'attendance_rate': attendance_rate,
        'suggestions': suggestions
    }

# # Sample metrics from your model
# metrics = {
#     'Training Score': 0.85,  # Your actual training score
#     'Test Score': 0.82,     # Your actual test score
#     'Feature Importance': {
#         'Assignment Scores': 0.35,
#         'Exam Marks': 0.45,
#         'Attendance': 0.20
#     }
# }

# # Create a figure with two subplots
# fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 6))

# # Plot 1: Model Accuracy Scores
# scores = [metrics['Training Score'], metrics['Test Score']]
# labels = ['Training Score', 'Test Score']
# colors = ['#2ecc71', '#3498db']

# ax1.bar(labels, scores, color=colors)
# ax1.set_ylim(0, 1)
# ax1.set_title('Model Performance Scores', fontsize=12, pad=15)
# ax1.set_ylabel('Accuracy Score')
# for i, v in enumerate(scores):
#     ax1.text(i, v + 0.01, f'{v:.2%}', ha='center', fontsize=10)

# # Plot 2: Feature Importance
# features = list(metrics['Feature Importance'].keys())
# importance = list(metrics['Feature Importance'].values())

# ax2.pie(importance, labels=features, autopct='%1.1f%%', 
#         colors=['#e74c3c', '#f1c40f', '#9b59b6'])
# ax2.set_title('Feature Importance Distribution', fontsize=12, pad=15)

# plt.tight_layout()
# plt.savefig('model_performance_metrics.png', dpi=300, bbox_inches='tight')
# plt.show()