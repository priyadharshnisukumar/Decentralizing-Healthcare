from flask import Flask, render_template, request, redirect, url_for,flash
import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "supersecretkey123" 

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

    error = None   # ✅ define error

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
                conn.close()
                return redirect(url_for('patient_dashboard'))

        elif role == "doctor":
            cursor.execute("SELECT * FROM doctors WHERE email=?", (email,))
            user = cursor.fetchone()

            if user and check_password_hash(user[3], password):
                conn.close()
                return redirect(url_for('doctor_dashboard'))

        elif role == "pharmacy":
            cursor.execute("SELECT * FROM pharmacies WHERE email=?", (email,))
            user = cursor.fetchone()

            if user and check_password_hash(user[3], password):
                conn.close()
                return redirect(url_for('pharmacy_dashboard'))

        conn.close()
        error = "Invalid email or password"

    return render_template('login.html', error=error)

# -----------------------------
# Dashboards
# -----------------------------
@app.route('/patient')
def patient_dashboard():
    return render_template('Patient1.html')


@app.route('/doctor')
def doctor_dashboard():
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


# -----------------------------
# Patient Sub Pages
# -----------------------------

@app.route('/patient/grant')
def patient_grant():
    return render_template('patient2.html')


@app.route('/patient/revoke')
def patient_revoke():
    return render_template('patient3.html')


@app.route('/patient/records')
def patient_records():
    return render_template('patient4.html')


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