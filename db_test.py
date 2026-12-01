import pymysql

try:
    connection = pymysql.connect(
        host="localhost",
        user="root",
        password="",
        database="qr_attendance_db",
        port=3306
    )

    print("MySQL Database Connected Successfully!")

    connection.close()

except Exception as e:
    print("Database Connection Error:", e)