
from flask import Flask, render_template, render_template_string, request, redirect, url_for, session
import pymysql
import os
import qrcode
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from werkzeug.security import generate_password_hash, check_password_hash

def get_ist_time():
    return datetime.now(ZoneInfo("Asia/Kolkata"))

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
            role ENUM('admin', 'student','teacher') NOT NULL
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS classrooms (
            id INT AUTO_INCREMENT PRIMARY KEY,
            classroom_name VARCHAR(100) UNIQUE NOT NULL
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id INT AUTO_INCREMENT PRIMARY KEY,
            student_name VARCHAR(100) NOT NULL,
            enrollment VARCHAR(50) UNIQUE NOT NULL,
            email VARCHAR(100) UNIQUE NOT NULL,
            username VARCHAR(100) UNIQUE NOT NULL,
            password VARCHAR(255) NOT NULL,
            classroom_id INT NULL,
            FOREIGN KEY (classroom_id) REFERENCES classrooms(id)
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
            expires_at DATETIME NOT NULL,
            classroom_id INT NULL,
            teacher_username VARCHAR(100) NULL
        )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS teachers (
        id INT AUTO_INCREMENT PRIMARY KEY,
        teacher_name VARCHAR(100) NOT NULL,
        username VARCHAR(100) UNIQUE NOT NULL,
        password VARCHAR(255) NOT NULL,
        classroom_id INT NOT NULL,
        FOREIGN KEY (classroom_id) REFERENCES classrooms(id)
    )
""")
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS lectures (
            id INT AUTO_INCREMENT PRIMARY KEY,
            lecture_name VARCHAR(100) NOT NULL,
            classroom_id INT NOT NULL,
            teacher_username VARCHAR(100) NOT NULL,
            lecture_date DATE NOT NULL,
            created_at DATETIME NOT NULL,
            FOREIGN KEY (classroom_id) REFERENCES classrooms(id)
        )
    """)
    
    # Add missing columns to existing students table
    cursor.execute("SHOW COLUMNS FROM students LIKE 'classroom_id'")
    if not cursor.fetchone():
        cursor.execute("""
            ALTER TABLE students
            ADD COLUMN classroom_id INT NULL
        """)
    # Add missing columns to existing qr_sessions table
    cursor.execute("SHOW COLUMNS FROM qr_sessions LIKE 'classroom_id'")
    if not cursor.fetchone():
        cursor.execute("""
            ALTER TABLE qr_sessions
            ADD COLUMN classroom_id INT NULL
        """)

    cursor.execute("SHOW COLUMNS FROM qr_sessions LIKE 'teacher_username'")
    if not cursor.fetchone():
        cursor.execute("""
            ALTER TABLE qr_sessions
            ADD COLUMN teacher_username VARCHAR(100) NULL
        """)
    
    cursor.execute("SHOW COLUMNS FROM qr_sessions LIKE 'lecture_id'")
    if not cursor.fetchone():
        cursor.execute("""
            ALTER TABLE qr_sessions
            ADD COLUMN lecture_id INT NULL
        """)
    cursor.execute("SHOW COLUMNS FROM attendance LIKE 'lecture_id'")
    if not cursor.fetchone():
        cursor.execute("""
            ALTER TABLE attendance
            ADD COLUMN lecture_id INT NULL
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
    <!DOCTYPE html>
    <html>
    <head>
        <title>QR Attendance System</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
    </head>
    <body>
        <div class="container">
            <h1>QR Code Attendance System</h1>
            <a href="/login">Login</a> |
            <a href="/register">Student Registration</a>
        </div>
    </body>
    </html>
    """)



@app.route("/register", methods=["GET", "POST"])
def register():
    message = ""

    connection = get_db()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT id, classroom_name
        FROM classrooms
        ORDER BY classroom_name
    """)

    classrooms = cursor.fetchall()

    cursor.close()
    connection.close()

    if request.method == "POST":
        name = request.form["student_name"].strip()
        enrollment = request.form["enrollment"].strip()
        email = request.form["email"].strip()
        username = request.form["username"].strip()
        password = request.form["password"]
        classroom_id = request.form.get("classroom_id")

        if not all([name, enrollment, email, username, password, classroom_id]):
            message = "All fields are required."

        elif (len(password) < 8 or
              not any(c.isupper() for c in password) or
              not any(c.islower() for c in password) or
              not any(c.isdigit() for c in password) or
              not any(not c.isalnum() for c in password)):
            message = "Password must have uppercase, lowercase, number and special character."

        else:
            connection = get_db()
            cursor = connection.cursor()

            try:
                cursor.execute(
                    "SELECT id FROM classrooms WHERE id=%s",
                    (classroom_id,)
                )

                if not cursor.fetchone():
                    message = "Invalid Classroom selected."
                else:
                    hashed_password = generate_password_hash(password)

                    cursor.execute("""
                        INSERT INTO students
                        (student_name, enrollment, email, username, password, classroom_id)
                        VALUES (%s, %s, %s, %s, %s, %s)
                    """, (name, enrollment, email, username, hashed_password, classroom_id))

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
<!DOCTYPE html>
<html>
<head>
    <title>Student Registration</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
</head>
<body>
    <div class="container">
        <h2>Student Registration</h2>

        <p style="color:green;">{{ message }}</p>

        <form method="POST">
            Student Name:
            <input name="student_name" required>

            Enrollment:
            <input name="enrollment" required>

            Email:
            <input type="email" name="email" required>

            Username:
            <input name="username" required>

            Password:
            <input type="password" name="password" required>

            Select Classroom:
            <select name="classroom_id" required>
                <option value="">Select Classroom</option>
                {% for room in classrooms %}
                <option value="{{ room.id }}">{{ room.classroom_name }}</option>
                {% endfor %}
            </select>

            <button type="submit">Register</button>
        </form>

        <br>
        <a href="/">Home</a>
        <br><br>
        <a href="/login">Login</a>
    </div>
</body>
</html>
""", message=message, classrooms=classrooms)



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
<!DOCTYPE html>
<html>
<head>
    <title>Login - QR Attendance</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
</head>
<body>
    <div class="container">
        <h2>Login</h2>

        <p style="color:red;">{{ message }}</p>

        <form method="POST">
            Username:
            <input name="username" required>

            Password:
            <input type="password" name="password" required>

            Role:
            <select name="role">
                <option value="student">Student</option>
                <option value="admin">Admin</option>
                <option value="teacher">Teacher</option>
            </select>

            <button type="submit">Login</button>
        </form>

        <br>
        <a href="/register">Student Registration</a>
    </div>
</body>
</html>
""", message=message)



@app.route("/admin_teacher_report")
def admin_teacher_report():
    if "user_id" not in session or session.get("role") != "admin":
        return redirect(url_for("login"))

    connection = get_db()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT
            teachers.teacher_name,
            teachers.username,
            classrooms.classroom_name
        FROM teachers
        JOIN classrooms
        ON teachers.classroom_id = classrooms.id
        ORDER BY teachers.teacher_name
    """)

    teachers = cursor.fetchall()

    cursor.close()
    connection.close()

    
    return render_template_string("""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Teacher Report</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
    </head>
    <body>
        <div class="container">
            <h1>Teacher Report</h1>

            <table>
                <tr>
                    <th>Teacher Name</th>
                    <th>Username</th>
                    <th>Assigned Classroom</th>
                </tr>

                {% for teacher in teachers %}
                <tr>
                    <td>{{ teacher.teacher_name }}</td>
                    <td>{{ teacher.username }}</td>
                    <td>{{ teacher.classroom_name }}</td>
                </tr>
                {% endfor %}
            </table>

            {% if not teachers %}
                <p>No teachers found.</p>
            {% endif %}

            <br>
            <a href="/dashboard">Back to Dashboard</a>
        </div>
    </body>
    </html>
    """, teachers=teachers)


@app.route("/add_classroom", methods=["GET", "POST"])
def add_classroom():
    if "user_id" not in session or session.get("role") != "admin":
        return redirect(url_for("login"))

    message = ""

    if request.method == "POST":
        classroom_name = request.form["classroom_name"].strip()

        connection = get_db()
        cursor = connection.cursor()

        try:
            cursor.execute("""
                INSERT INTO classrooms (classroom_name)
                VALUES (%s)
            """, (classroom_name,))

            connection.commit()
            message = "Classroom Added Successfully!"

        except pymysql.err.IntegrityError:
            connection.rollback()
            message = "Classroom already exists!"

        finally:
            cursor.close()
            connection.close()

    
    return render_template_string("""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Add Classroom</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
    </head>
    <body>
        <div class="container">
            <h1>Add Classroom</h1>

            <p>{{ message }}</p>

            <form method="POST">
                Classroom Name:
                <input name="classroom_name"
                       placeholder="Example: Room 101"
                       required>

                <button type="submit">Add Classroom</button>
            </form>

            <br>
            <a href="/dashboard">Back to Dashboard</a>
        </div>
    </body>
    </html>
    """, message=message)




@app.route("/add_teacher", methods=["GET", "POST"])
def add_teacher():
    if "user_id" not in session or session.get("role") != "admin":
        return redirect(url_for("login"))

    message = ""

    connection = get_db()
    cursor = connection.cursor()

    cursor.execute("SELECT id, classroom_name FROM classrooms")
    classrooms = cursor.fetchall()

    if request.method == "POST":
        teacher_name = request.form["teacher_name"].strip()
        username = request.form["username"].strip()
        password = request.form["password"]
        classroom_id = request.form["classroom_id"]

        try:
            hashed_password = generate_password_hash(password)

            cursor.execute("""
                INSERT INTO teachers
                (teacher_name, username, password, classroom_id)
                VALUES (%s, %s, %s, %s)
            """, (teacher_name, username, hashed_password, classroom_id))

            cursor.execute("""
                INSERT INTO users (username, password, role)
                VALUES (%s, %s, %s)
            """, (username, hashed_password, "teacher"))

            connection.commit()
            message = "Teacher Added Successfully!"

        except pymysql.err.IntegrityError:
            connection.rollback()
            message = "Username already exists!"

    cursor.close()
    connection.close()

    
    return render_template_string("""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Add Teacher</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
    </head>
    <body>
        <div class="container">
            <h1>Add Teacher</h1>

            <p>{{ message }}</p>

            <form method="POST">
                Teacher Name:
                <input name="teacher_name" required>

                Username:
                <input name="username" required>

                Password:
                <input type="password" name="password" required>

                Classroom:
                <select name="classroom_id" required>
                    {% for room in classrooms %}
                    <option value="{{ room.id }}">
                        {{ room.classroom_name }}
                    </option>
                    {% endfor %}
                </select>

                <button type="submit">Add Teacher</button>
            </form>

            <br>
            <a href="/dashboard">Back to Dashboard</a>
        </div>
    </body>
    </html>
    """, message=message, classrooms=classrooms)




@app.route("/generate_qr", methods=["GET", "POST"])
def generate_qr():
    if "user_id" not in session or session.get("role") != "admin":
        return redirect(url_for("login"))

    message = ""

    if request.method == "POST":
        session_id = str(uuid.uuid4())
        created_at = get_ist_time().replace(tzinfo=None)
        expires_at = created_at + timedelta(minutes=2)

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
    <!DOCTYPE html>
    <html>
    <head>
        <title>Generate Attendance QR Code</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
    </head>
    <body>
        <div class="container">
            <h1>Generate Attendance QR Code</h1>

            <p style="color:green;">{{ message }}</p>

            <form method="POST">
                <button type="submit">Generate QR Code</button>
            </form>

            {% if message %}
                <br>
                <img src="/static/attendance_qr.png"
                     width="250"
                     alt="Attendance QR Code">
            {% endif %}

            <br>
            <a href="/dashboard">Back to Dashboard</a>
        </div>
    </body>
    </html>
    """, message=message)


@app.route("/scan_qr")
def scan_qr():
    if "user_id" not in session or session.get("role") != "student":
        return redirect(url_for("login"))

    return render_template("scan_qr.html")



@app.route("/teacher_attendance_report")
def teacher_attendance_report():
    if "user_id" not in session or session.get("role") != "teacher":
        return redirect(url_for("login"))

    connection = get_db()
    cursor = connection.cursor()

    cursor.execute("""
               SELECT
            s.student_name,
            s.enrollment,
            c.classroom_name,
            l.lecture_name,
            a.attendance_date,
            a.attendance_time
        FROM attendance a
        JOIN students s ON a.student_id = s.id
        JOIN qr_sessions q ON a.session_id = q.session_id
        JOIN classrooms c ON q.classroom_id = c.id
        LEFT JOIN lectures l ON a.lecture_id = l.id
        WHERE q.teacher_username = %s
        ORDER BY a.attendance_date DESC, a.attendance_time DESC
    """, (session["username"],))

    records = cursor.fetchall()

    cursor.close()
    connection.close()

    
    return render_template_string("""
    <!DOCTYPE html>
    <html>
    <head>
        <title>My Attendance Report</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
    </head>
    <body>
        <div class="container">
            <h1>My Attendance Report</h1>

            <table>
                <tr>
                    <th>Student Name</th>
                    <th>Enrollment</th>
                    <th>Classroom</th>
                    <th>Lecture Name</th>
                    <th>Date</th>
                    <th>Time</th>
                    
                </tr>

                {% for record in records %}
                <tr>
                    <td>{{ record.student_name }}</td>
                    <td>{{ record.enrollment }}</td>
                    <td>{{ record.classroom_name }}</td>
                    <td>{{ record.lecture_name or 'N/A' }}</td>
                    <td>{{ record.attendance_date }}</td>
                    <td>{{ record.attendance_time }}</td>
                </tr>
                {% endfor %}
            </table>

            {% if not records %}
                <p>No attendance records found.</p>
            {% endif %}

            <br>
            <a href="/dashboard">Back to Dashboard</a>
        </div>
    </body>
    </html>
    """, records=records)





@app.route("/teacher_generate_qr", methods=["GET", "POST"])
def teacher_generate_qr():
    if "user_id" not in session or session.get("role") != "teacher":
        return redirect(url_for("login"))

    connection = get_db()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT id, classroom_name
        FROM classrooms
        ORDER BY classroom_name
    """)
    classrooms = cursor.fetchall()

    cursor.execute("""
        SELECT id, lecture_name, classroom_id, lecture_date
        FROM lectures
        WHERE teacher_username = %s
        ORDER BY id DESC
    """, (session["username"],))
    lectures = cursor.fetchall()

    message = ""
    qr_image = ""
    
    allowed_lecture_names = [
    "Java",
    "Python",
    "CNS",
    "AI & ML",
    "DM"
    ]

    if request.method == "POST":
        action = request.form.get("action")
        created_at = get_ist_time().replace(tzinfo=None)
        expires_at = created_at + timedelta(minutes=2)

        if action == "new_lecture":
            classroom_id = request.form.get("classroom_id")
            lecture_name = request.form.get("lecture_name", "").strip()

            cursor.execute("""
                SELECT id FROM classrooms WHERE id = %s
            """, (classroom_id,))
            classroom = cursor.fetchone()

            if not classroom or lecture_name not in allowed_lecture_names:
                message = "Please select a valid classroom and lecture name."
            else:
                cursor.execute("""
                    INSERT INTO lectures
                    (lecture_name, classroom_id, teacher_username,
                     lecture_date, created_at)
                    VALUES (%s, %s, %s, %s, %s)
                """, (
                    lecture_name,
                    classroom_id,
                    session["username"],
                    created_at.date(),
                    created_at
                ))

                lecture_id = cursor.lastrowid
                session_id = str(uuid.uuid4())

                cursor.execute("""
                    INSERT INTO qr_sessions
                    (session_id, created_at, expires_at,
                     classroom_id, teacher_username, lecture_id)
                    VALUES (%s, %s, %s, %s, %s, %s)
                """, (
                    session_id,
                    created_at,
                    expires_at,
                    classroom_id,
                    session["username"],
                    lecture_id
                ))

                connection.commit()

                qr = qrcode.make(session_id)
                os.makedirs("static", exist_ok=True)
                filename = f"static/teacher_qr_{session_id}.png"
                qr.save(filename)

                qr_image = "/" + filename
                message = "New Lecture Started! QR Generated."

        elif action == "regenerate_qr":
            lecture_id = request.form.get("lecture_id")

            cursor.execute("""
                SELECT id, classroom_id
                FROM lectures
                WHERE id = %s AND teacher_username = %s
            """, (lecture_id, session["username"]))

            lecture = cursor.fetchone()

            if not lecture:
                message = "Please select a valid lecture."
            else:
                session_id = str(uuid.uuid4())

                cursor.execute("""
                    INSERT INTO qr_sessions
                    (session_id, created_at, expires_at,
                     classroom_id, teacher_username, lecture_id)
                    VALUES (%s, %s, %s, %s, %s, %s)
                """, (
                    session_id,
                    created_at,
                    expires_at,
                    lecture["classroom_id"],
                    session["username"],
                    lecture["id"]
                ))

                connection.commit()

                qr = qrcode.make(session_id)
                os.makedirs("static", exist_ok=True)
                filename = f"static/teacher_qr_{session_id}.png"
                qr.save(filename)

                qr_image = "/" + filename
                message = "New QR Generated for Existing Lecture!"

    cursor.close()
    connection.close()

    return render_template_string("""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Teacher Lecture QR</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <link rel="stylesheet"
              href="{{ url_for('static', filename='style.css') }}">
    </head>
    <body>
        <div class="container">
            <h1>Teacher Lecture Attendance</h1>

            <p style="color:green;">{{ message }}</p>

            <h2>Start New Lecture</h2>

            <form method="POST">
                <input type="hidden" name="action" value="new_lecture">

                <label>Select Classroom:</label>
                <select name="classroom_id" required>
                    <option value="">Select Classroom</option>
                    {% for room in classrooms %}
                    <option value="{{ room.id }}">
                        {{ room.classroom_name }}
                    </option>
                    {% endfor %}
                </select>

                <label>Lecture Name:</label>
                    <select name="lecture_name" required>
                        <option value="">Select Lecture Name</option>
                        <option value="Java">Java</option>
                        <option value="Python">Python</option>
                        <option value="CNS">CNS</option>
                        <option value="AI & ML">AI & ML</option>
                        <option value="DM">DM</option>
                    </select>

                <button type="submit">Start New Lecture & Generate QR</button>
            </form>

            <hr>

            <h2>Generate QR for Existing Lecture</h2>

            <form method="POST">
                <input type="hidden" name="action" value="regenerate_qr">

                <label>Select Existing Lecture:</label>
                <select name="lecture_id" required>
                    <option value="">Select Lecture</option>
                    {% for lecture in lectures %}
                    <option value="{{ lecture.id }}">
                        {{ lecture.lecture_name }}
                        ({{ lecture.lecture_date }})
                    </option>
                    {% endfor %}
                </select>

                <button type="submit">Regenerate QR</button>
            </form>

            {% if qr_image %}
                <br>
                <h2>Your Attendance QR Code</h2>
                <img src="{{ qr_image }}" width="250"
                     alt="Attendance QR Code">
            {% endif %}

            <br><br>
            <a href="/dashboard">Back to Dashboard</a>
        </div>
    </body>
    </html>
    """, message=message, qr_image=qr_image,
       classrooms=classrooms, lectures=lectures)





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
            SELECT session_id, classroom_id, teacher_username, lecture_id
            FROM qr_sessions
            WHERE session_id = %s AND expires_at > %s
        """, (session_id, get_ist_time().replace(tzinfo=None)))

        qr_session = cursor.fetchone()

        if not qr_session:
            return "QR Code Expired or Invalid!"

        if not qr_session["classroom_id"]:
            return "Invalid Classroom QR Code!"

        if not qr_session["lecture_id"]:
            return "Invalid Lecture QR Code!"

        cursor.execute("""
            SELECT id, classroom_id
            FROM students
            WHERE username = %s
        """, (session["username"],))

        student = cursor.fetchone()

        if not student:
            return "Student record not found!"

        if student["classroom_id"] != qr_session["classroom_id"]:
            return "This QR Code belongs to another classroom!"

        # Check attendance for this lecture
        cursor.execute("""
            SELECT id FROM attendance
            WHERE student_id = %s
            AND lecture_id = %s
            LIMIT 1
        """, (student["id"], qr_session["lecture_id"]))

        if cursor.fetchone():
            return "Attendance Already Marked for This Lecture!"

        # Insert attendance
        now = get_ist_time().replace(tzinfo=None)

        cursor.execute("""
            INSERT INTO attendance
            (student_id, session_id, lecture_id,
             attendance_date, attendance_time)
            VALUES (%s, %s, %s, %s, %s)
        """, (
            student["id"],
            session_id,
            qr_session["lecture_id"],
            now.date(),
            now.time()
        ))

        connection.commit()
        return "Attendance Marked Successfully!"

    except pymysql.err.IntegrityError:
        connection.rollback()
        return "Attendance Already Marked for This Lecture!"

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
            s.student_name,
            s.enrollment,
            s.username,
            c.classroom_name,
            t.teacher_name,
            a.attendance_date,
            a.attendance_time
        FROM attendance a
        INNER JOIN students s
            ON a.student_id = s.id
        LEFT JOIN qr_sessions q
            ON a.session_id = q.session_id
        LEFT JOIN classrooms c
            ON q.classroom_id = c.id
        LEFT JOIN teachers t
            ON q.teacher_username = t.username
        ORDER BY a.id DESC
    """)

    records = cursor.fetchall()

    cursor.close()
    connection.close()

    
    return render_template_string("""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Attendance Report</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
    </head>
    <body>
        <div class="container">
            <h1>Attendance Report</h1>

            <table>
                <tr>
                    <th>Student Name</th>
                    <th>Enrollment</th>
                    <th>Username</th>
                    <th>Classroom</th>
                    <th>Teacher Name</th>
                    <th>Date</th>
                    <th>Time</th>
                </tr>

                {% for record in records %}
                <tr>
                    <td>{{ record.student_name }}</td>
                    <td>{{ record.enrollment }}</td>
                    <td>{{ record.username }}</td>
                    <td>{{ record.classroom_name or 'N/A' }}</td>
                    <td>{{ record.teacher_name or 'N/A' }}</td>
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
        </div>
    </body>
    </html>
    """, records=records)




@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("login"))

    # ADMIN DASHBOARD
    if session["role"] == "admin":
        connection = get_db()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                s.student_name,
                s.enrollment,
                s.email,
                s.username,
                c.classroom_name
            FROM students s
            LEFT JOIN classrooms c
                ON s.classroom_id = c.id
            ORDER BY s.id DESC
        """)

        students = cursor.fetchall()

        cursor.close()
        connection.close()

        
        return render_template_string("""
            <!DOCTYPE html>
            <html>
            <head>
                <title>Admin Dashboard</title>
                <meta name="viewport" content="width=device-width, initial-scale=1">
                <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
            </head>
            <body>
                <div class="container">
                    <h1>Admin Dashboard</h1>
                    <p>Welcome, {{ username }}!</p>

                    <br>
                    <a href="/add_classroom">Add Classroom</a>

                    <br><br>
                    <a href="/classroom_report">
                        <button>View Classroom Report</button>
                    </a>

                    <br><br>
                    <a href="/add_teacher">Add Teacher</a>

                    <br><br>
                    <a href="/admin_teacher_report">
                        <button>View Teacher Report</button>
                    </a>

                    <br><br>
                    <a href="/generate_qr">Generate Attendance QR Code</a>

                    <h2>Registered Students</h2>

                    <table>
                        <tr>
                            <th>Student Name</th>
                            <th>Enrollment</th>
                            <th>Email</th>
                            <th>Username</th>
                            <th>Classroom</th>
                        </tr>

                        {% for student in students %}
                        <tr>
                            <td>{{ student.student_name }}</td>
                            <td>{{ student.enrollment }}</td>
                            <td>{{ student.email }}</td>
                            <td>{{ student.username }}</td>
                            <td>{{ student.classroom_name or 'Not Assigned' }}</td>
                        </tr>
                        {% endfor %}
                    </table>

                    <br><br>
                    <a href="/attendance_report">View Attendance Report</a>

                    <br><br>
                    <a href="/logout">Logout</a>
                </div>
            </body>
            </html>
            """, username=session["username"], students=students)


    # TEACHER DASHBOARD
    if session["role"] == "teacher":
        connection = get_db()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT teachers.teacher_name, classrooms.classroom_name
            FROM teachers
            JOIN classrooms
                ON teachers.classroom_id = classrooms.id
            WHERE teachers.username = %s
        """, (session["username"],))

        teacher = cursor.fetchone()

        cursor.close()
        connection.close()

        if not teacher:
            return "Teacher record not found!"

        
        return render_template_string("""
        <!DOCTYPE html>
        <html>
        <head>
            <title>Teacher Dashboard</title>
            <meta name="viewport" content="width=device-width, initial-scale=1">
            <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
        </head>
        <body>
            <div class="container">
                <h1>Teacher Dashboard</h1>
                <h2>Welcome, {{ teacher.teacher_name }}!</h2>
                <p>Classroom: {{ teacher.classroom_name }}</p>

                <br>
                <a href="/teacher_generate_qr">
                    <button>Start Attendance</button>
                </a>

                <br><br>
                <a href="/teacher_attendance_report">
                    <button>View Attendance Report</button>
                </a>

                <br><br>
                <a href="/logout">Logout</a>
            </div>
        </body>
        </html>
        """, teacher=teacher)

    # STUDENT DASHBOARD
    
    return render_template_string("""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Student Dashboard</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
    </head>
    <body>
        <div class="container">
            <h1>Student Dashboard</h1>
            <h2>Welcome, {{ username }}!</h2>
            <p>Your Role: Student</p>

            <br>
            <a href="/scan_qr">
                <button>Scan QR Attendance</button>
            </a>

            <br><br>
            <a href="/logout">Logout</a>
        </div>
    </body>
    </html>
    """, username=session["username"])


@app.route("/classroom_report")
def classroom_report():
    if "user_id" not in session or session.get("role") != "admin":
        return redirect(url_for("login"))

    connection = get_db()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT
            c.id,
            c.classroom_name,
            COUNT(s.id) AS total_students
        FROM classrooms c
        LEFT JOIN students s
            ON c.id = s.classroom_id
        GROUP BY c.id, c.classroom_name
        ORDER BY c.classroom_name
    """)

    classrooms = cursor.fetchall()

    cursor.close()
    connection.close()

    
    return render_template_string("""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Classroom Report</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
    </head>
    <body>
        <div class="container">
            <h1>Classroom Report</h1>

            <table>
                <tr>
                    <th>Classroom ID</th>
                    <th>Classroom Name</th>
                    <th>Total Students</th>
                </tr>

                {% for classroom in classrooms %}
                <tr>
                    <td>{{ classroom.id }}</td>
                    <td>{{ classroom.classroom_name }}</td>
                    <td>{{ classroom.total_students }}</td>
                </tr>
                {% endfor %}
            </table>

            {% if not classrooms %}
                <p>No Classrooms Found.</p>
            {% endif %}

            <br><br>
            <a href="/dashboard">Back to Dashboard</a>
        </div>
    </body>
    </html>
    """, classrooms=classrooms)



@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


create_tables()

if __name__ == "__main__":
    app.run(debug=True)
