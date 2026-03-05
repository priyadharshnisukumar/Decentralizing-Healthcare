from flask import Flask, render_template, request, redirect, url_for
import sqlite3

app = Flask(__name__)

DATABASE = 'healthcare.db'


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

    # Pharmacy Table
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
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':

        role = request.form['role']
        name = request.form['name']
        email = request.form['email']
        password = request.form['password']

        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()

        if role == "patient":
            cursor.execute("INSERT INTO patients (name, email, password) VALUES (?, ?, ?)",
                           (name, email, password))

        elif role == "doctor":
            cursor.execute("INSERT INTO doctors (name, email, password) VALUES (?, ?, ?)",
                           (name, email, password))

        elif role == "pharmacy":
            cursor.execute("INSERT INTO pharmacies (name, email, password) VALUES (?, ?, ?)",
                           (name, email, password))

        conn.commit()
        conn.close()

        return redirect(url_for('login'))

    return render_template('register.html')
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':

        role = request.form['role']
        email = request.form['email']
        password = request.form['password']

        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()

        if role == "patient":
            cursor.execute("SELECT * FROM patients WHERE email=? AND password=?",
                           (email, password))
            user = cursor.fetchone()
            if user:
                return redirect(url_for('patient_dashboard'))

        elif role == "doctor":
            cursor.execute("SELECT * FROM doctors WHERE email=? AND password=?",
                           (email, password))
            user = cursor.fetchone()
            if user:
                return redirect(url_for('doctor_dashboard'))

        elif role == "pharmacy":
            cursor.execute("SELECT * FROM pharmacies WHERE email=? AND password=?",
                           (email, password))
            user = cursor.fetchone()
            if user:
                return redirect(url_for('pharmacy_dashboard'))

        conn.close()

    return render_template('login.html')
@app.route('/patient')
def patient_dashboard():
    return render_template('patient1.html')


@app.route('/doctor')
def doctor_dashboard():
    return render_template('doctor1.html')


@app.route('/pharmacy')
def pharmacy_dashboard():
    return render_template('pharmacy1.html')
if __name__ == '__main__':
    app.run(debug=True)