
from flask import Flask, render_template, render_template_string, request, redirect, url_for, session
import pymysql
import os
import qrcode
import uuid
from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "local-development-key-change-later")



def get_db():
    db_host = os.environ.get("DB_HOST", "localhost")

    connection_settings = {
        "host": db_host,
        "user": os.environ.get("DB_USER", "root"),
        "password": os.environ.get("DB_PASSWORD", ""),
        "database": os.environ.get("DB_NAME", "qr_attendance_db"),
        "port": int(os.environ.get("DB_PORT", "3306")),
        "cursorclass": pymysql.cursors.DictCursor
    }

    # TiDB Cloud requires SSL
    if db_host != "localhost":
        connection_settings["ssl"] = {"ssl": True}

    return pymysql.connect(**connection_settings)



def create_tables():
    connection = get_db()
    cursor = connection.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INT AUTO_INCREMENT PRIMARY KEY,
            username VARCHAR(100) UNIQUE NOT NULL,
            password VARCHAR(255) NOT NULL,
            role ENUM('admin', 'student') NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id INT AUTO_INCREMENT PRIMARY KEY,
            student_name VARCHAR(100) NOT NULL,
            enrollment VARCHAR(50) UNIQUE NOT NULL,
            email VARCHAR(100) UNIQUE NOT NULL,
            username VARCHAR(100) UNIQUE NOT NULL,
            password VARCHAR(255) NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS attendance (
            id INT AUTO_INCREMENT PRIMARY KEY,
            student_id INT NOT NULL,
            session_id VARCHAR(100) NOT NULL,
            attendance_date DATE NOT NULL,
            attendance_time TIME NOT NULL,
            UNIQUE KEY unique_attendance (student_id, session_id),
            FOREIGN KEY (student_id) REFERENCES students(id)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS qr_sessions (
            id INT AUTO_INCREMENT PRIMARY KEY,
            session_id VARCHAR(100) UNIQUE NOT NULL,
            created_at DATETIME NOT NULL,
            expires_at DATETIME NOT NULL
        )
    """)
    
    cursor.execute(
        "SELECT id FROM users WHERE username=%s AND role=%s",
        ("admin", "admin")
    )

    if not cursor.fetchone():
        cursor.execute(
            "INSERT INTO users (username, password, role) VALUES (%s, %s, %s)",
            ("admin", generate_password_hash("Admin@123"), "admin")
        )

    connection.commit()
    cursor.close()
    connection.close()


@app.route("/")
def home():
    return render_template_string("""
    <h1>QR Code Attendance System</h1>
    <a href="/login">Login</a> |
    <a href="/register">Student Registration</a>
    """)


@app.route("/register", methods=["GET", "POST"])
def register():
    message = ""

    if request.method == "POST":
        name = request.form["student_name"].strip()
        enrollment = request.form["enrollment"].strip()
        email = request.form["email"].strip()
        username = request.form["username"].strip()
        password = request.form["password"]

        if not all([name, enrollment, email, username, password]):
            message = "All fields are required."
        elif len(password) < 8 or not any(c.isupper() for c in password) or not any(c.islower() for c in password) or not any(c.isdigit() for c in password) or not any(not c.isalnum() for c in password):
            message = "Password must have uppercase, lowercase, number and special character (minimum 8 characters)."
        else:
            connection = get_db()
            cursor = connection.cursor()

            try:
                hashed_password = generate_password_hash(password)

                cursor.execute("""
                    INSERT INTO students
                    (student_name, enrollment, email, username, password)
                    VALUES (%s, %s, %s, %s, %s)
                """, (name, enrollment, email, username, hashed_password))

                cursor.execute("""
                    INSERT INTO users (username, password, role)
                    VALUES (%s, %s, %s)
                """, (username, hashed_password, "student"))

                connection.commit()
                message = "Student registered successfully!"

            except pymysql.err.IntegrityError:
                connection.rollback()
                message = "Username, email or enrollment already exists."

            finally:
                cursor.close()
                connection.close()

    return render_template_string("""
    <h2>Student Registration</h2>
    <p style="color:green;">{{ message }}</p>
    <form method="POST">
        Student Name: <input name="student_name" required><br><br>
        Enrollment: <input name="enrollment" required><br><br>
        Email: <input type="email" name="email" required><br><br>
        Username: <input name="username" required><br><br>
        Password: <input type="password" name="password" required><br><br>
        <button type="submit">Register</button>
    </form>
    <a href="/">Home</a>
    """, message=message)


@app.route("/login", methods=["GET", "POST"])
def login():
    message = ""

    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]
        role = request.form["role"]

        connection = get_db()
        cursor = connection.cursor()

        cursor.execute(
            "SELECT * FROM users WHERE username=%s AND role=%s",
            (username, role)
        )
        user = cursor.fetchone()

        cursor.close()
        connection.close()

        if user and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            return redirect(url_for("dashboard"))

        message = "Invalid username or password."

    return render_template_string("""
    <h2>Login</h2>
    <p style="color:red;">{{ message }}</p>
    <form method="POST">
        Username: <input name="username" required><br><br>
        Password: <input type="password" name="password" required><br><br>
        Role:
        <select name="role">
            <option value="student">Student</option>
            <option value="admin">Admin</option>
        </select><br><br>
        <button type="submit">Login</button>
    </form>
    <a href="/register">Student Registration</a>
    """, message=message)


@app.route("/generate_qr", methods=["GET", "POST"])
def generate_qr():
    if "user_id" not in session or session.get("role") != "admin":
        return redirect(url_for("login"))

    message = ""

    if request.method == "POST":
        session_id = str(uuid.uuid4())
        created_at = datetime.now()
        expires_at = created_at + timedelta(minutes=5)

        connection = get_db()
        cursor = connection.cursor()

        cursor.execute("""
            INSERT INTO qr_sessions (session_id, created_at, expires_at)
            VALUES (%s, %s, %s)
        """, (session_id, created_at, expires_at))

        connection.commit()
        cursor.close()
        connection.close()

        qr = qrcode.make(session_id)
        os.makedirs("static", exist_ok=True)
        qr.save("static/attendance_qr.png")

        message = "QR Code Generated Successfully!"

    return render_template_string("""
        <h1>Generate Attendance QR Code</h1>
        <p style="color:green;">{{ message }}</p>

        <form method="POST">
            <button type="submit">Generate QR Code</button>
        </form>

        {% if message %}
            <br>
            <img src="/static/attendance_qr.png" width="250">
            <p>QR Code expires in 5 minutes.</p>
        {% endif %}

        <br><a href="/dashboard">Back to Dashboard</a>
    """, message=message)


@app.route("/scan_qr")
def scan_qr():
    if "user_id" not in session or session.get("role") != "student":
        return redirect(url_for("login"))

    return render_template("scan_qr.html")


@app.route("/mark_attendance")
def mark_attendance():
    if "user_id" not in session or session.get("role") != "student":
        return redirect(url_for("login"))

    session_id = request.args.get("session_id", "").strip()

    if not session_id:
        return "Invalid QR Code!"

    connection = get_db()
    cursor = connection.cursor()

    try:
        cursor.execute("""
            SELECT session_id FROM qr_sessions
            WHERE session_id = %s AND expires_at > %s
        """, (session_id, datetime.now()))

        qr_session = cursor.fetchone()

        if not qr_session:
            return "QR Code Expired or Invalid!"

        cursor.execute("""
            SELECT id FROM students WHERE username = %s
        """, (session["username"],))

        student = cursor.fetchone()

        if not student:
            return "Student record not found!"

        now = datetime.now()

        cursor.execute("""
            INSERT INTO attendance
            (student_id, session_id, attendance_date, attendance_time)
            VALUES (%s, %s, %s, %s)
        """, (student["id"], session_id, now.date(), now.time()))

        connection.commit()
        return "Attendance Marked Successfully!"

    except pymysql.err.IntegrityError:
        connection.rollback()
        return "Attendance Already Marked!"

    finally:
        cursor.close()
        connection.close()


@app.route("/attendance_report")
def attendance_report():
    if "user_id" not in session or session.get("role") != "admin":
        return redirect(url_for("login"))

    connection = get_db()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT
            students.student_name,
            students.enrollment,
            students.username,
            attendance.attendance_date,
            attendance.attendance_time,
            attendance.session_id
        FROM attendance
        INNER JOIN students
        ON attendance.student_id = students.id
        ORDER BY attendance.id DESC
    """)

    records = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template_string("""
        <h1>Attendance Report</h1>

        <table border="1" cellpadding="10">
            <tr>
                <th>Student Name</th>
                <th>Enrollment</th>
                <th>Username</th>
                <th>Date</th>
                <th>Time</th>
            </tr>

            {% for record in records %}
            <tr>
                <td>{{ record.student_name }}</td>
                <td>{{ record.enrollment }}</td>
                <td>{{ record.username }}</td>
                <td>{{ record.attendance_date }}</td>
                <td>{{ record.attendance_time }}</td>
            </tr>
            {% endfor %}
        </table>

        {% if not records %}
            <p>No Attendance Records Found.</p>
        {% endif %}

        <br>
        <a href="/dashboard">Back to Dashboard</a>
    """, records=records)


@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("login"))

    if session["role"] == "admin":
        connection = get_db()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT student_name, enrollment, email, username
            FROM students
            ORDER BY id DESC
        """)

        students = cursor.fetchall()
        cursor.close()
        connection.close()

        return render_template_string("""
        <h1>Admin Dashboard</h1>
        <p>Welcome, {{ username }}!</p>

        <h2>Registered Students</h2>
        <br><br>
        <a href="/generate_qr">Generate Attendance QR Code</a>

        <table border="1" cellpadding="10">
            <tr>
                <th>Student Name</th>
                <th>Enrollment</th>
                <th>Email</th>
                <th>Username</th>
            </tr>

            {% for student in students %}
            <tr>
                <td>{{ student.student_name }}</td>
                <td>{{ student.enrollment }}</td>
                <td>{{ student.email }}</td>
                <td>{{ student.username }}</td>
            </tr>
            {% endfor %}
        </table>
         <br><br>
            <a href="/attendance_report">
                View Attendance Report
            </a>

        <br>
        <a href="/logout">Logout</a>
        """, username=session["username"], students=students)

   
    return render_template_string("""
    <h1>Student Dashboard</h1>
    <h2>Welcome, {{ username }}!</h2>

    <p>Your Role: Student</p>

    <br>
    <a href="/scan_qr">
        <button>Scan QR Attendance</button>
    </a>

    <br><br>
    <a href="/logout">Logout</a>
    """, username=session["username"])




@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


create_tables()

if __name__ == "__main__":
    app.run(debug=True)