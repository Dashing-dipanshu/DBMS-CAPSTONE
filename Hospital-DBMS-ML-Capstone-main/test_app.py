"""Smoke test: every page renders without exceptions + DB rules behave."""
from streamlit.testing.v1 import AppTest
import sqlite3
from db import DB_PATH, get_conn

pages = ["Dashboard", "Patients", "Appointments", "Vitals & Risk Prediction", "Billing", "SQL Explorer", "Model Performance", "Audit Log"]
for pg in pages:
    at = AppTest.from_file("app.py", default_timeout=60).run()
    at.sidebar.radio[0].set_value(pg).run()
    assert not at.exception, (pg, at.exception)
    print("OK page:", pg)

c = get_conn()
def expect_fail(sql, params=()):
    try:
        c.execute(sql, params); c.commit(); print("NOT BLOCKED:", sql[:50])
    except sqlite3.Error as e:
        c.rollback(); print("blocked ->", e)
expect_fail("INSERT INTO appointment(patient_id,doctor_id,appt_date,appt_time) VALUES (1,1,'2020-01-01','10:00')")
expect_fail("INSERT INTO patient(name,gender,dob,phone) VALUES ('X','Z','2000-01-01','1')")
expect_fail("INSERT INTO vitals(patient_id,systolic,diastolic,heart_rate,bmi,glucose,cholesterol) VALUES (1,500,80,70,22,90,180)")
# double-booking
c.execute("INSERT INTO appointment(patient_id,doctor_id,appt_date,appt_time) VALUES (1,1,date('now','+60 day'),'09:00')")
expect_fail("INSERT INTO appointment(patient_id,doctor_id,appt_date,appt_time) VALUES (2,1,date('now','+60 day'),'09:00')")
# auto-bill trigger
aid = c.execute("SELECT MAX(appt_id) FROM appointment").fetchone()[0]
c.execute("UPDATE appointment SET status='Completed' WHERE appt_id=?", (aid,))
print("auto-bill created:", c.execute("SELECT amount FROM billing WHERE appt_id=?", (aid,)).fetchone()[0])
c.rollback()
