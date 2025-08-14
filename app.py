from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import fitz  # PyMuPDF
import os
import json
import re
import random
from datetime import datetime
import uuid

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key-here-change-in-production'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///studymate.db'
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# Ensure upload directory exists
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(120), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    pdfs = db.relationship('PDF', backref='user', lazy=True)
    questions = db.relationship('Question', backref='user', lazy=True)
    reports = db.relationship('AnalysisReport', backref='user', lazy=True)
    quiz_results = db.relationship('QuizResult', backref='user', lazy=True)

class PDF(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    extracted_text = db.Column(db.Text)
    extracted_images = db.Column(db.Text)
    extracted_formulas = db.Column(db.Text)
    upload_date = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

class Question(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    question_text = db.Column(db.Text, nullable=False)
    answer_text = db.Column(db.Text)
    input_type = db.Column(db.String(20))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    pdf_id = db.Column(db.Integer, db.ForeignKey('pdf.id'), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

class AnalysisReport(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    report_data = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

class QuizResult(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    pdf_id = db.Column(db.Integer, db.ForeignKey('pdf.id'), nullable=False)
    score = db.Column(db.Integer, nullable=False)
    total_questions = db.Column(db.Integer, nullable=False)
    percentage = db.Column(db.Float, nullable=False)
    answers = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        
        if User.query.filter_by(username=username).first():
            flash('Username already exists!')
            return redirect(url_for('register'))
        
        if User.query.filter_by(email=email).first():
            flash('Email already registered!')
            return redirect(url_for('register'))
        
        user = User(
            username=username,
            email=email,
            password_hash=generate_password_hash(password)
        )
        db.session.add(user)
        db.session.commit()
        
        flash('Registration successful!')
        return redirect(url_for('login'))
    
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        user = User.query.filter_by(username=username).first()
        
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            return redirect(url_for('dashboard'))
        
        flash('Invalid username or password!')
    
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('index'))

@app.route('/dashboard')
@login_required
def dashboard():
    user_pdfs = PDF.query.filter_by(user_id=current_user.id).all()
    recent_questions = Question.query.filter_by(user_id=current_user.id).order_by(Question.timestamp.desc()).limit(5).all()
    return render_template('dashboard.html', pdfs=user_pdfs, questions=recent_questions)

@app.route('/upload', methods=['GET', 'POST'])
@login_required
def upload_pdf():
    if request.method == 'POST':
        if 'pdf_file' not in request.files:
            flash('No file selected!')
            return redirect(request.url)
        
        file = request.files['pdf_file']
        if file.filename == '':
            flash('No file selected!')
            return redirect(request.url)
        
        if file and file.filename.endswith('.pdf'):
            filename = secure_filename(file.filename)
            unique_filename = f"{uuid.uuid4()}_{filename}"
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], unique_filename)
            file.save(file_path)
            
            # Extract content from PDF
            extracted_text, extracted_images, extracted_formulas = extract_pdf_content(file_path)
            
            pdf = PDF(
                filename=unique_filename,
                original_filename=filename,
                file_path=file_path,
                extracted_text=extracted_text,
                extracted_images=json.dumps(extracted_images),
                extracted_formulas=json.dumps(extracted_formulas),
                user_id=current_user.id
            )
            db.session.add(pdf)
            db.session.commit()
            
            flash('PDF uploaded and processed successfully!')
            return redirect(url_for('view_pdf', pdf_id=pdf.id))
    
    return render_template('upload.html')

def extract_pdf_content(file_path):
    """Extract text, images, and formulas from PDF"""
    doc = fitz.open(file_path)
    text = ""
    images = []
    formulas = []
    
    for page_num in range(len(doc)):
        page = doc[page_num]
        
        # Extract text
        text += page.get_text()
        
        # Extract images
        image_list = page.get_images()
        for img_index, img in enumerate(image_list):
            xref = img[0]
            base_image = doc.extract_image(xref)
            image_bytes = base_image["image"]
            
            image_filename = f"page{page_num+1}_img{img_index+1}.png"
            image_path = os.path.join(app.config['UPLOAD_FOLDER'], image_filename)
            
            with open(image_path, "wb") as image_file:
                image_file.write(image_bytes)
            
            images.append(image_path)
        
        # Extract potential formulas
        blocks = page.get_text("dict")["blocks"]
        for block in blocks:
            if "lines" in block:
                for line in block["lines"]:
                    for span in line["spans"]:
                        text_content = span["text"]
                        if any(symbol in text_content for symbol in ['∫', '∑', '∏', '√', '∂', '∇', '=', '+', '-', '*', '/', '^']):
                            formulas.append(text_content)
    
    doc.close()
    return text, images, formulas

@app.route('/pdf/<int:pdf_id>')
@login_required
def view_pdf(pdf_id):
    pdf = PDF.query.get_or_404(pdf_id)
    if pdf.user_id != current_user.id:
        flash('Access denied!')
        return redirect(url_for('dashboard'))
    
    return render_template('view_pdf.html', pdf=pdf)

@app.route('/api/ask', methods=['POST'])
@login_required
def ask_question():
    data = request.get_json()
    question = data.get('question')
    pdf_id = data.get('pdf_id')
    
    # Get the PDF content
    pdf = PDF.query.get_or_404(pdf_id)
    if pdf.user_id != current_user.id:
        return jsonify({'error': 'Access denied'}), 403
    
    # Extract text content
    text_content = pdf.extracted_text
    
    # Enhanced question answering
    answer = extract_answer_from_text(question, text_content)
    
    # Save question to database
    new_question = Question(
        question_text=question,
        answer_text=answer,
        input_type='text',
        pdf_id=pdf_id,
        user_id=current_user.id
    )
    db.session.add(new_question)
    db.session.commit()
    
    return jsonify({'answer': answer})

def extract_answer_from_text(question, text_content):
    """Extract answer from text content based on question"""
    question_lower = question.lower()
    
    # Phone number extraction
    if 'phone' in question_lower or 'number' in question_lower:
        phone_pattern = r'\b(?:\+?1[-.\s]?)?\(?([0-9]{3})\)?[-.\s]?([0-9]{3})[-.\s]?([0-9]{4})\b'
        phone_matches = re.findall(phone_pattern, text_content)
        if phone_matches:
            return f"Phone number found: {''.join(phone_matches[0])}"
    
    # Email extraction
    if 'email' in question_lower:
        email_pattern = r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
        email_matches = re.findall(email_pattern, text_content)
        if email_matches:
            return f"Email found: {email_matches[0]}"
    
    # Name extraction
    if 'name' in question_lower:
        name_pattern = r'\b[A-Z][a-z]+ [A-Z][a-z]+\b'
        name_matches = re.findall(name_pattern, text_content)
        if name_matches:
            return f"Name found: {name_matches[0]}"
    
    # Address extraction
    if 'address' in question_lower:
        address_pattern = r'\d+\s+[A-Za-z]+\s+(?:Street|St|Avenue|Ave|Road|Rd|Lane|Ln|Drive|Dr|Court|Ct|Place|Pl|Way|Boulevard|Blvd)\b'
        address_matches = re.findall(address_pattern, text_content, re.IGNORECASE)
        if address_matches:
            return f"Address found: {address_matches[0]}"
    
    # Simple keyword search
    question_keywords = question_lower.split()
    for keyword in question_keywords:
        if len(keyword) > 3:  # Skip short words
            pattern = rf'{keyword}.*?(?:\n|$)'
            matches = re.findall(pattern, text_content, re.IGNORECASE)
            if matches:
                return f"Found information about '{keyword}': {matches[0].strip()}"
    
    # If no specific pattern found, return contextual answer
    sentences = text_content.split('.')
    for sentence in sentences:
        if any(keyword in sentence.lower() for keyword in question_lower.split()):
            return f"Based on the document: {sentence.strip()}"
    
    return "I couldn't find a specific answer to your question in the document. Please try rephrasing your question or check if the information exists in the document."

@app.route('/api/generate_report', methods=['POST'])
@login_required
def generate_report():
    data = request.get_json()
    pdf_id = data.get('pdf_id')
    
    # Get the PDF content
    pdf = PDF.query.get_or_404(pdf_id)
    if pdf.user_id != current_user.id:
        return jsonify({'error': 'Access denied'}), 403
    
    text_content = pdf.extracted_text
    
    # Generate 5 questions from the PDF
    quiz = generate_quiz_from_text(text_content, pdf_id)
    
    return jsonify({'status': 'success', 'quiz': quiz})

def generate_quiz_from_text(text_content, pdf_id):
    """Generate 5 questions from the PDF text"""
    sentences = text_content.split('.')
    sentences = [s.strip() for s in sentences if s.strip()]
    
    questions = []
    
    # Extract key information for questions
    keywords = ['phone', 'email', 'name', 'address', 'company', 'date', 'experience', 'skills', 'education']
    
    for i, keyword in enumerate(keywords[:5]):
        if keyword in text_content.lower():
            # Create question based on keyword
            if keyword == 'phone':
                question = "What is the phone number mentioned in the document?"
                answer = extract_phone_number(text_content)
                options = generate_options(answer, 'phone')
            elif keyword == 'email':
                question = "What is the email address mentioned in the document?"
                answer = extract_email(text_content)
                options = generate_options(answer, 'email')
            elif keyword == 'name':
                question = "What is the name mentioned in the document?"
                answer = extract_name(text_content)
                options = generate_options(answer, 'name')
            elif keyword == 'address':
                question = "What is the address mentioned in the document?"
                answer = extract_address(text_content)
                options = generate_options(answer, 'address')
            else:
                # Extract a fact from the text
                fact = extract_fact(text_content, i)
                question = f"What is mentioned about {keyword} in the document?"
                answer = fact
                options = generate_options(answer, 'fact')
            
            questions.append({
                'question': question,
                'options': options,
                'correct_answer': answer
            })
    
    return {'questions': questions}

def extract_phone_number(text):
    """Extract phone number from text"""
    phone_pattern = r'\b(?:\+?1[-.\s]?)?\(?([0-9]{3})\)?[-.\s]?([0-9]{3})[-.\s]?([0-9]{4})\b'
    matches = re.findall(phone_pattern, text)
    if matches:
        return ''.join(matches[0])
    return "123-456-7890"

def extract_email(text):
    """Extract email from text"""
    email_pattern = r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
    matches = re.findall(email_pattern, text)
    if matches:
        return matches[0]
    return "example@email.com"

def extract_name(text):
    """Extract name from text"""
    name_pattern = r'\b[A-Z][a-z]+ [A-Z][a-z]+\b'
    matches = re.findall(name_pattern, text)
    if matches:
        return matches[0]
    return "John Doe"

def extract_address(text):
    """Extract address from text"""
    address_pattern = r'\d+\s+[A-Za-z]+\s+(?:Street|St|Avenue|Ave|Road|Rd|Lane|Ln|Drive|Dr|Court|Ct|Place|Pl|Way|Boulevard|Blvd)\b'
    matches = re.findall(address_pattern, text, re.IGNORECASE)
    if matches:
        return matches[0]
    return "123 Main Street"

def extract_fact(text, index):
    """Extract a fact from text"""
    sentences = text.split('.')
    sentences = [s.strip() for s in sentences if s.strip()]
    if len(sentences) > index:
        return sentences[index][:50] + "..."
    return "This is a sample fact from the document"

def generate_options(correct_answer, type):
    """Generate multiple choice options"""
    options = [correct_answer]
    
    if type == 'phone':
        options.extend(["123-456-7890", "987-654-3210", "555-123-4567"])
    elif type == 'email':
        options.extend(["example@email.com", "test@domain.com", "user@company.com"])
    elif type == 'name':
        options.extend(["John Doe", "Jane Smith", "Alex Johnson"])
    elif type == 'address':
        options.extend(["123 Main Street", "456 Oak Avenue", "789 Pine Road"])
    else:
        options.extend(["Option A", "Option B", "Option C"])
    
    # Shuffle options
    random.shuffle(options)
    return options[:4]

@app.route('/api/submit_quiz', methods=['POST'])
@login_required
def submit_quiz():
    data = request.get_json()
    pdf_id = data.get('pdf_id')
    answers = data.get('answers')
    
    # Get the quiz data
    pdf = PDF.query.get_or_404(pdf_id)
    if pdf.user_id != current_user.id:
        return jsonify({'error': 'Access denied'}), 403
    
    quiz = generate_quiz_from_text(pdf.extracted_text, pdf_id)
    
    # Calculate score
    score = 0
    for i, answer in enumerate(answers):
        if i < len(quiz['questions']):
            correct_answer = quiz['questions'][i]['correct_answer']
            if str(answer) == str(quiz['questions'][i]['options'].index(correct_answer)):
                score += 1
    
    percentage = (score / 5) * 100
    
    # Save quiz result
    quiz_result = QuizResult(
        pdf_id=pdf_id,
        score=score,
        total_questions=5,
        percentage=percentage,
        answers=json.dumps(answers),
        user_id=current_user.id
    )
    db.session.add(quiz_result)
    db.session.commit()
    
    analysis = f"You scored {score}/5 ({percentage:.1f}%). "
    if percentage >= 80:
        analysis += "Excellent performance!"
    elif percentage >= 60:
        analysis += "Good job!"
    else:
        analysis += "Keep studying the material!"
    
    return jsonify({
        'score': score,
        'percentage': percentage,
        'analysis': analysis
    })

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True, host='0.0.0.0', port=5000)
