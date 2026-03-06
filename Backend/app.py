from flask import Flask, render_template, request, redirect, url_for,flash, session, send_from_directory
import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash
import os
from datetime import datetime
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = "your_secret_key"
UPLOAD_FOLDER = "uploads/prescriptions"
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
os.makedirs(UPLOAD_FOLDER, exist_ok=True)


DATABASE = 'healthcare.db'


# -----------------------------
# Create Database Tables
# -----------------------------
def create_tables():
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    # Patients Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS patients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)

    # Doctors Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS doctors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)
    # Request Access Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS access_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doctor_id INTEGER,
            patient_id TEXT,
            status TEXT DEFAULT 'pending'
        )
    """)

    # Pharmacies Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS pharmacies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)

    # Access Requests Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS access_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            requester TEXT,
            role TEXT,
            patient_email TEXT,
            status TEXT
        )
    """)

    # Medical Records Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS medical_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_email TEXT,
            doctor_email TEXT,
            record_name TEXT,
            file_path TEXT,
            upload_date TEXT
        )
    """)
    
    #prescription
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS prescriptions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        patient_id INTEGER,
        doctor_name TEXT,
        file_name TEXT,
        file_size TEXT,
        hash TEXT
    )
    """)

    conn.commit()
    conn.close()


create_tables()


# -----------------------------
# Register Route
# -----------------------------
@app.route('/register', methods=['GET', 'POST'])
def register():

    if request.method == 'POST':

        role = request.form['role']
        name = request.form['name']
        email = request.form['email']
        password = generate_password_hash(request.form['password'])

        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()

        if role == "patient":
            cursor.execute(
                "INSERT INTO patients (name, email, password) VALUES (?, ?, ?)",
                (name, email, password)
            )

        elif role == "doctor":
            cursor.execute(
                "INSERT INTO doctors (name, email, password) VALUES (?, ?, ?)",
                (name, email, password)
            )

        elif role == "pharmacy":
            cursor.execute(
                "INSERT INTO pharmacies (name, email, password) VALUES (?, ?, ?)",
                (name, email, password)
            )

        conn.commit()
        conn.close()

        return redirect(url_for('login'))

    return render_template('register.html')


# -----------------------------
# Login Route
# -----------------------------
@app.route('/login', methods=['GET', 'POST'])
def login():

    error = None

    if request.method == 'POST':

        role = request.form['role']
        email = request.form['email']
        password = request.form['password']

        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()

        if role == "patient":
            cursor.execute("SELECT * FROM patients WHERE email=?", (email,))
            user = cursor.fetchone()

            if user and check_password_hash(user[3], password):
                session["email"] = email
                session["role"] = "patient"
                session["patient_id"] = user[0]
                conn.close()
                return redirect(url_for('patient_dashboard'))

        elif role == "doctor":
            cursor.execute("SELECT * FROM doctors WHERE email=?", (email,))
            user = cursor.fetchone()

            if user and check_password_hash(user[3], password):
                session["email"] = email
                session["role"] = "doctor"
                conn.close()
                return redirect(url_for('doctor_dashboard'))

        elif role == "pharmacy":
            cursor.execute("SELECT * FROM pharmacies WHERE email=?", (email,))
            user = cursor.fetchone()

            if user and check_password_hash(user[3], password):
                session["email"] = email
                session["role"] = "pharmacy"
                conn.close()
                return redirect(url_for('pharmacy_dashboard'))

        conn.close()
        error = "Invalid email or password"

    return render_template('login.html', error=error)
# -----------------------------
# Dashboards
# -----------------------------


@app.route('/doctor')
def doctor_dashboard():

    if session.get("role") != "doctor":
        return redirect(url_for("login"))

    return render_template('doctor1.html')

@app.route('/pharmacy')
def pharmacy_dashboard():
    return render_template('pharmacy1.html')

@app.route('/pharmacy/home')
def pharmacy_home():
    return render_template('pharmacy1.html')


@app.route('/pharmacy/patients')
def pharmacy_patients():
    return render_template('pharmacy2.html')


@app.route('/pharmacy/logs')
def pharmacy_logs():
    return render_template('pharmacy3.html')

@app.route('/patient_requests')
def patient_requests():

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute(
    "SELECT * FROM access_requests WHERE patient_email=? AND status='pending'",
    (patient_email,)
    )

    conn.close()

    return render_template('patient2.html', requests=requests)
@app.route('/approve/<int:req_id>', methods=['POST'])
def approve_request(req_id):

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute(
        "UPDATE access_requests SET status='approved' WHERE id=?",
        (req_id,)
    )

    conn.commit()
    conn.close()

    return redirect(url_for('patient_requests'))
@app.route('/decline/<int:req_id>', methods=['POST'])
def decline_request(req_id):

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute(
        "DELETE FROM access_requests WHERE id=?",
        (req_id,)
    )

    conn.commit()
    conn.close()

    return redirect(url_for('patient_requests'))
@app.route("/patient_revoke")
def patient_revoke():

    patient_email = session.get("email")

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, requester, role
        FROM access_requests
        WHERE patient_email=? AND status='approved'
    """, (patient_email,))

    granted = cursor.fetchall()

    conn.close()

    return render_template("patient3.html", granted=granted)

@app.route("/upload_record", methods=["POST"])
def upload_record():

    patient_email = request.form["patient_email"]
    doctor_email = session.get("email")

    file = request.files["file"]

    if file:

        filename = secure_filename(file.filename)

        filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)

        file.save(filepath)

        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO medical_records
            (patient_email, doctor_email, record_name, file_path, upload_date)
            VALUES (?, ?, ?, ?, ?)
        """, (
            patient_email,
            doctor_email,
            filename,
            filepath,
            datetime.now().strftime("%Y-%m-%d")
        ))

        conn.commit()
        conn.close()

    return "Record Uploaded"

@app.route('/patient')
def patient_dashboard():

    patient_email = session.get("email")

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT record_name, upload_date
        FROM medical_records
        WHERE patient_email=?
        ORDER BY id DESC
        LIMIT 3
    """, (patient_email,))

    records = cursor.fetchall()

    conn.close()

    return render_template("Patient1.html", records=records)

@app.route('/patient/prescriptions')
def patient_prescriptions():

    if 'patient_id' not in session:
        return redirect(url_for('login'))

    patient_id = session['patient_id']

    conn = sqlite3.connect('healthcare.db')
    cursor = conn.cursor()

    cursor.execute("""
        SELECT file_name, doctor_name, file_size, hash
        FROM prescriptions
        WHERE patient_id = ?
        ORDER BY id DESC
    """, (patient_id,))

    prescriptions = cursor.fetchall()

    conn.close()

    return render_template(
        "patient5.html",
        prescriptions=prescriptions
    )

# -----------------------------
# Patient Sub Pages
# -----------------------------

@app.route('/patient/grant')
def patient_grant():
    return render_template('patient2.html')


@app.route('/patient/records')
def patient_records():

    patient_email = session.get("email")

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT record_name, upload_date
        FROM medical_records
        WHERE patient_email=?
        ORDER BY id DESC
    """, (patient_email,))

    records = cursor.fetchall()

    conn.close()

    return render_template("patient4.html", records=records)

@app.route('/download/<filename>')
def download_file(filename):
    return send_from_directory("uploads/prescriptions", filename)


@app.route('/patient/prescriptions')
def patient_prescriptions():
    return render_template('patient5.html')


@app.route('/request_access', methods=['POST'])
def request_access():

    patient_id = request.form['patient_id']
    
    doctor_id = 1   # temporary (later from login session)

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute("""
    INSERT INTO access_requests (doctor_id, patient_id)
    VALUES (?, ?)
    """, (doctor_id, patient_id))

    conn.commit()
    conn.close()
    flash("Access request sent successfully")

    return redirect(url_for('doctor_dashboard'))

@app.route('/doctor/patients')
def doctor_patients():

    doctor_id = 1   # temporary (later from login session)

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT patient_id
        FROM access_requests
        WHERE doctor_id = ? AND status = 'approved'
    """, (doctor_id,))

    patients = cursor.fetchall()

    conn.close()

    return render_template('doctor2.html', patients=patients)


# -----------------------------
# Run App
# -----------------------------
if __name__ == '__main__':
    app.run(debug=True)