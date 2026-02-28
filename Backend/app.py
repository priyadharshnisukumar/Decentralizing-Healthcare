from flask import Flask, request, send_file
import sqlite3
import os
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)   

# ---------------------------
# CONFIG
# ---------------------------

UPLOAD_FOLDER = "uploads"
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

DATABASE = "database.db"


# ---------------------------
# DATABASE INIT
# ---------------------------

def init_db():
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    # Users table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL
        )
    """)

    # Patients table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS patients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            age INTEGER,
            blood_group TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    # Doctors table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS doctors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            specialization TEXT,
            hospital TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    # Medical Records table (IMPORTANT)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS medical_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER,
            doctor_id INTEGER,
            document_path TEXT,
            FOREIGN KEY (patient_id) REFERENCES patients(id),
            FOREIGN KEY (doctor_id) REFERENCES doctors(id)
        )
    """)

    conn.commit()
    conn.close()


init_db()


# ---------------------------
# PATIENT SIGNUP
# ---------------------------

@app.route("/signup/patient", methods=["POST"])
def signup_patient():

    name = request.form["name"]
    email = request.form["email"]
    password = generate_password_hash(request.form["password"])
    age = request.form.get("age")
    blood_group = request.form.get("blood_group")

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute(
        "INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, ?)",
        (name, email, password, "patient")
    )

    user_id = cursor.lastrowid

    cursor.execute(
        "INSERT INTO patients (user_id, age, blood_group) VALUES (?, ?, ?)",
        (user_id, age, blood_group)
    )

    conn.commit()
    conn.close()

    return {"message": "Patient registered successfully"}


# ---------------------------
# DOCTOR SIGNUP
# ---------------------------

@app.route("/signup/doctor", methods=["POST"])
def signup_doctor():

    name = request.form["name"]
    email = request.form["email"]
    password = generate_password_hash(request.form["password"])
    specialization = request.form.get("specialization")
    hospital = request.form.get("hospital")

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute(
        "INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, ?)",
        (name, email, password, "doctor")
    )

    user_id = cursor.lastrowid

    cursor.execute(
        "INSERT INTO doctors (user_id, specialization, hospital) VALUES (?, ?, ?)",
        (user_id, specialization, hospital)
    )

    conn.commit()
    conn.close()

    return {"message": "Doctor registered successfully"}


# ---------------------------
# LOGIN
# ---------------------------

@app.route("/login", methods=["POST"])
def login():

    email = request.form["email"]
    password = request.form["password"]

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute(
        "SELECT id, password, role FROM users WHERE email = ?",
        (email,)
    )

    user = cursor.fetchone()
    conn.close()

    if user and check_password_hash(user[1], password):
        return {
            "message": "Login successful",
            "user_id": user[0],
            "role": user[2]
        }
    else:
        return {"message": "Invalid credentials"}, 401


# ---------------------------
# DOCTOR UPLOAD DOCUMENT
# ---------------------------

@app.route("/upload_record", methods=["POST"])
def upload_record():

    patient_id = request.form["patient_id"]
    doctor_id = request.form["doctor_id"]
    document = request.files["document"]

    filename = secure_filename(document.filename)
    filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)
    document.save(filepath)

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute(
        "INSERT INTO medical_records (patient_id, doctor_id, document_path) VALUES (?, ?, ?)",
        (patient_id, doctor_id, filepath)
    )

    conn.commit()
    conn.close()

    return {"message": "Medical record uploaded successfully"}


# ---------------------------
# PATIENT VIEW DOCUMENT
# ---------------------------

@app.route("/view_record/<int:record_id>", methods=["GET"])
def view_record(record_id):

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute(
        "SELECT document_path FROM medical_records WHERE id = ?",
        (record_id,)
    )

    record = cursor.fetchone()
    conn.close()

    if record:
        return send_file(record[0])
    else:
        return {"message": "Record not found"}, 404


# ---------------------------
# RUN APP
# ---------------------------

if __name__ == "__main__":
    app.run(debug=True)