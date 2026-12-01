"""CityCare Hospital Management + Risk Prediction  (DBMS capstone demo)."""
import json
import sqlite3
from datetime import date, time

import joblib
import pandas as pd
import plotly.express as px
import streamlit as st

from db import DB_PATH, ROOT, get_conn
from ml.features import FEATURES, load_features

st.set_page_config(page_title="CityCare HMS", page_icon="🏥", layout="wide")

if not DB_PATH.exists():
    import seed
    seed.build()
if not (ROOT / "ml" / "model.joblib").exists():
    from ml import train
    train.train()


@st.cache_resource
def load_model():
    return joblib.load(ROOT / "ml" / "model.joblib")


def q(sql, params=()):
    with get_conn() as conn:
        return pd.read_sql_query(sql, conn, params=params)


def run(sql, params=()):
    """Execute a write; returns (ok, message). DB constraints/triggers report their own errors."""
    conn = get_conn()
    try:
        cur = conn.execute(sql, params)
        conn.commit()
        return True, cur.lastrowid
    except sqlite3.Error as e:
        conn.rollback()
        return False, str(e)
    finally:
        conn.close()


def level(score):
    return "Low" if score < 0.33 else "Medium" if score < 0.66 else "High"


def save_prediction(pid, score, version):
    return run("INSERT INTO risk_prediction(patient_id,risk_score,risk_level,model_version) VALUES (?,?,?,?)",
               (pid, round(float(score), 4), level(score), version))


# ---------------------------------------------------------------- sidebar
st.sidebar.title("🏥 CityCare HMS")
page = st.sidebar.radio("Module", ["Dashboard", "Patients", "Appointments", "Vitals & Risk Prediction",
                                   "Billing", "SQL Explorer", "Model Performance", "Audit Log"])
st.sidebar.caption("SQLite · 3NF · triggers · views · scikit-learn")

# -------------------------------------------------------------- dashboard
if page == "Dashboard":
    st.title("Dashboard")
    k = q("""SELECT (SELECT COUNT(*) FROM patient) patients,
                    (SELECT COUNT(*) FROM doctor) doctors,
                    (SELECT COUNT(*) FROM appointment WHERE status='Scheduled') upcoming,
                    (SELECT COUNT(*) FROM admission WHERE discharge_date IS NULL) admitted,
                    (SELECT ROUND(SUM(amount),0) FROM billing WHERE paid=0) unpaid""").iloc[0]
    c = st.columns(5)
    for col, (label, val) in zip(c, [("Patients", k.patients), ("Doctors", k.doctors),
                                     ("Upcoming appts", k.upcoming), ("Currently admitted", k.admitted),
                                     ("Unpaid (₹)", f"{int(k.unpaid or 0):,}")]):
        col.metric(label, val)

    a, b = st.columns(2)
    wl = q("SELECT doctor, department, total_appointments, completed, missed FROM v_doctor_workload ORDER BY total_appointments DESC")
    a.plotly_chart(px.bar(wl, x="doctor", y=["completed", "missed"], title="Doctor workload (view: v_doctor_workload)"),
                   width='stretch')
    rev = q("SELECT * FROM v_department_revenue")
    b.plotly_chart(px.bar(rev, x="department", y=["total_billed", "collected"], barmode="group",
                          title="Revenue by department (view: v_department_revenue)"), width='stretch')
    pr = q("""SELECT risk_level, COUNT(*) patients FROM risk_prediction rp
              WHERE pred_id=(SELECT MAX(pred_id) FROM risk_prediction WHERE patient_id=rp.patient_id)
              GROUP BY risk_level""")
    if pr.empty:
        st.info("No predictions saved yet. Open **Vitals & Risk Prediction** and click *Score all patients*.")
    else:
        st.plotly_chart(px.pie(pr, names="risk_level", values="patients", title="Latest risk level distribution",
                               color="risk_level", color_discrete_map={"Low": "#2e9e5b", "Medium": "#e8a33d", "High": "#d64545"}),
                        width='stretch')

# --------------------------------------------------------------- patients
elif page == "Patients":
    st.title("Patients")
    search = st.text_input("Search by name or phone")
    df = q("""SELECT patient_id, name, gender, dob, blood_group, phone, address, registered_on FROM patient
              WHERE name LIKE ? OR phone LIKE ? ORDER BY patient_id DESC LIMIT 200""", (f"%{search}%", f"%{search}%"))
    st.dataframe(df, width='stretch', hide_index=True)

    t1, t2, t3 = st.tabs(["➕ Register", "✏️ Update", "🗑️ Delete"])
    with t1, st.form("add_patient", clear_on_submit=True):
        c = st.columns(3)
        name = c[0].text_input("Full name")
        gender = c[1].selectbox("Gender", ["M", "F", "O"])
        dob = c[2].date_input("Date of birth", date(2000, 1, 1), min_value=date(1920, 1, 1), max_value=date.today())
        c = st.columns(3)
        bg = c[0].selectbox("Blood group", ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"])
        phone = c[1].text_input("Phone")
        addr = c[2].text_input("Address")
        if st.form_submit_button("Register patient"):
            if not name or not phone:
                st.error("Name and phone are required.")
            else:
                ok, msg = run("INSERT INTO patient(name,gender,dob,blood_group,phone,address) VALUES (?,?,?,?,?,?)",
                              (name, gender, dob.isoformat(), bg, phone, addr))
                st.success(f"Registered with ID {msg}") if ok else st.error(f"Database rejected this: {msg}")
    with t2:
        pid = st.number_input("Patient ID to update", min_value=1, step=1, key="upd")
        row = q("SELECT name, phone FROM patient WHERE patient_id=?", (int(pid),))
        if row.empty:
            st.caption("No such patient.")
        else:
            nn = st.text_input("Name", row.name[0])
            npn = st.text_input("Phone", row.phone[0])
            if st.button("Update"):
                ok, msg = run("UPDATE patient SET name=?, phone=? WHERE patient_id=?", (nn, npn, int(pid)))
                st.success("Updated. A row was written to audit_log by trigger `trg_patient_update`.") if ok else st.error(msg)
    with t3:
        pid = st.number_input("Patient ID to delete", min_value=1, step=1, key="del")
        st.warning("Deleting cascades to appointments, vitals, conditions, admissions and predictions (ON DELETE CASCADE).")
        if st.button("Delete patient"):
            ok, msg = run("DELETE FROM patient WHERE patient_id=?", (int(pid),))
            st.success("Deleted (logged by `trg_patient_delete`).") if ok else st.error(msg)

# ----------------------------------------------------------- appointments
elif page == "Appointments":
    st.title("Appointments")
    with st.form("book"):
        pats = q("SELECT patient_id, name FROM patient ORDER BY name")
        docs = q("SELECT d.doctor_id, d.name, dp.name dept, d.consultation_fee fee FROM doctor d JOIN department dp USING(dept_id)")
        c = st.columns(4)
        p = c[0].selectbox("Patient", pats.patient_id, format_func=lambda i: f"{i} · {pats.set_index('patient_id').name[i]}")
        d = c[1].selectbox("Doctor", docs.doctor_id,
                           format_func=lambda i: f"{docs.set_index('doctor_id').name[i]} ({docs.set_index('doctor_id').dept[i]})")
        dt = c[2].date_input("Date", date.today())
        tm = c[3].time_input("Time", time(10, 0), step=900)
        reason = st.text_input("Reason")
        if st.form_submit_button("Book appointment"):
            ok, msg = run("INSERT INTO appointment(patient_id,doctor_id,appt_date,appt_time,reason) VALUES (?,?,?,?,?)",
                          (int(p), int(d), dt.isoformat(), tm.strftime("%H:%M"), reason))
            if ok:
                st.success(f"Booked, appointment #{msg}")
            else:
                st.error(f"Rejected by the database → {msg}")
                st.caption("(UNIQUE constraint prevents double-booking; trigger `trg_no_past_appointment` blocks past dates.)")

    st.subheader("Update status")
    c = st.columns([1, 1, 1])
    aid = c[0].number_input("Appointment ID", min_value=1, step=1)
    status = c[1].selectbox("New status", ["Scheduled", "Completed", "Cancelled", "No-Show"])
    if c[2].button("Update status"):
        ok, msg = run("UPDATE appointment SET status=? WHERE appt_id=?", (status, int(aid)))
        st.success("Updated. Marking *Completed* auto-creates a bill via `trg_auto_bill`.") if ok else st.error(msg)

    st.subheader("Upcoming appointments")
    st.dataframe(q("""SELECT a.appt_id, a.appt_date, a.appt_time, p.name patient, d.name doctor, dp.name department, a.reason
                      FROM appointment a JOIN patient p USING(patient_id) JOIN doctor d USING(doctor_id)
                      JOIN department dp USING(dept_id)
                      WHERE a.status='Scheduled' ORDER BY a.appt_date, a.appt_time LIMIT 100"""),
                 width='stretch', hide_index=True)

# ------------------------------------------------ vitals & risk prediction
elif page == "Vitals & Risk Prediction":
    st.title("Vitals & Risk Prediction")
    bundle = load_model()
    st.caption(f"Model in use: **{bundle['version']}** — inputs are pulled from the database with a SQL query, "
               "and results are written back to `risk_prediction`.")

    pats = q("SELECT patient_id, name FROM patient ORDER BY patient_id")
    pid = st.selectbox("Select patient", pats.patient_id,
                       format_func=lambda i: f"{i} · {pats.set_index('patient_id').name[i]}")
    feats = load_features(get_conn(), int(pid))
    left, right = st.columns([1, 1])

    with left:
        st.subheader("Record new vitals")
        cur = feats.iloc[0] if not feats.empty else None
        with st.form("vitals"):
            c = st.columns(3)
            sy = c[0].number_input("Systolic", 70, 260, int(cur.systolic) if cur is not None else 120)
            di = c[1].number_input("Diastolic", 40, 160, int(cur.diastolic) if cur is not None else 80)
            hr = c[2].number_input("Heart rate", 30, 220, int(cur.heart_rate) if cur is not None else 75)
            c = st.columns(3)
            bmi = c[0].number_input("BMI", 10.0, 70.0, float(cur.bmi) if cur is not None else 24.0)
            gl = c[1].number_input("Glucose (mg/dL)", 40.0, 600.0, float(cur.glucose) if cur is not None else 95.0)
            ch = c[2].number_input("Cholesterol", 80.0, 500.0, float(cur.cholesterol) if cur is not None else 180.0)
            sm = st.checkbox("Smoker", bool(cur.smoker) if cur is not None else False)
            if st.form_submit_button("Save vitals"):
                ok, msg = run("INSERT INTO vitals(patient_id,systolic,diastolic,heart_rate,bmi,glucose,cholesterol,smoker) "
                              "VALUES (?,?,?,?,?,?,?,?)", (int(pid), sy, di, hr, bmi, gl, ch, int(sm)))
                st.success("Vitals saved.") if ok else st.error(msg)
                st.rerun() if ok else None

    with right:
        st.subheader("Predict risk")
        if feats.empty:
            st.info("No vitals on record for this patient yet.")
        else:
            X = feats[FEATURES]
            score = float(bundle["model"].predict_proba(X)[0, 1])
            lv = level(score)
            colour = {"Low": "🟢", "Medium": "🟠", "High": "🔴"}[lv]
            st.metric("Probability of complication within 1 year", f"{score:.1%}")
            st.markdown(f"### {colour} {lv} risk")
            st.dataframe(X.T.rename(columns={0: "value"}), width='stretch')
            if st.button("💾 Save prediction to database"):
                ok, msg = save_prediction(int(pid), score, bundle["version"])
                st.success("Saved to risk_prediction.") if ok else st.error(msg)

    st.subheader("Prediction history")
    st.dataframe(q("SELECT predicted_on, risk_score, risk_level, model_version FROM risk_prediction "
                   "WHERE patient_id=? ORDER BY pred_id DESC", (int(pid),)), width='stretch', hide_index=True)

    st.divider()
    if st.button("⚡ Score all patients (batch)"):
        allf = load_features(get_conn())
        probs = bundle["model"].predict_proba(allf[FEATURES])[:, 1]
        conn = get_conn()
        conn.executemany("INSERT INTO risk_prediction(patient_id,risk_score,risk_level,model_version) VALUES (?,?,?,?)",
                         [(int(i), round(float(s), 4), level(s), bundle["version"]) for i, s in zip(allf.patient_id, probs)])
        conn.commit(); conn.close()
        st.success(f"Scored {len(allf)} patients.")
    st.subheader("High-risk watchlist (view: v_high_risk_patients)")
    st.dataframe(q("SELECT * FROM v_high_risk_patients ORDER BY risk_score DESC LIMIT 50"),
                 width='stretch', hide_index=True)

# ---------------------------------------------------------------- billing
elif page == "Billing":
    st.title("Billing")
    f = st.radio("Show", ["Unpaid", "Paid", "All"], horizontal=True)
    where = {"Unpaid": "WHERE b.paid=0", "Paid": "WHERE b.paid=1", "All": ""}[f]
    df = q(f"""SELECT b.bill_id, p.name patient, d.name doctor, b.amount, b.paid, b.payment_method, b.billed_on
               FROM billing b JOIN appointment a USING(appt_id) JOIN patient p USING(patient_id)
               JOIN doctor d USING(doctor_id) {where} ORDER BY b.billed_on DESC LIMIT 200""")
    st.dataframe(df, width='stretch', hide_index=True)
    c = st.columns(3)
    bid = c[0].number_input("Bill ID", min_value=1, step=1)
    method = c[1].selectbox("Payment method", ["Cash", "Card", "UPI", "Insurance"])
    if c[2].button("Mark as paid"):
        ok, msg = run("UPDATE billing SET paid=1, payment_method=? WHERE bill_id=?", (method, int(bid)))
        st.success("Payment recorded.") if ok else st.error(msg)

# ------------------------------------------------------------ SQL explorer
elif page == "SQL Explorer":
    st.title("SQL Explorer")
    st.caption("Showcase queries for your viva: joins, aggregates, subqueries, window functions, views. Read-only.")
    QUERIES = {
        "Top 10 patients by number of appointments (JOIN + GROUP BY)":
            "SELECT p.patient_id, p.name, COUNT(*) AS visits FROM patient p JOIN appointment a USING(patient_id) GROUP BY p.patient_id ORDER BY visits DESC LIMIT 10",
        "Patients with diabetes AND hypertension (INTERSECT)":
            "SELECT p.patient_id, p.name FROM patient p JOIN patient_condition pc USING(patient_id) JOIN medical_condition mc USING(condition_id) WHERE mc.name='Type 2 Diabetes' INTERSECT SELECT p.patient_id, p.name FROM patient p JOIN patient_condition pc USING(patient_id) JOIN medical_condition mc USING(condition_id) WHERE mc.name='Hypertension'",
        "Doctors above average workload (subquery)":
            "SELECT doctor, total_appointments FROM v_doctor_workload WHERE total_appointments > (SELECT AVG(total_appointments) FROM v_doctor_workload)",
        "Rank doctors within department by revenue (window function)":
            "SELECT dp.name AS department, d.name AS doctor, ROUND(SUM(b.amount),0) AS revenue, RANK() OVER (PARTITION BY dp.name ORDER BY SUM(b.amount) DESC) AS rnk FROM billing b JOIN appointment a USING(appt_id) JOIN doctor d USING(doctor_id) JOIN department dp USING(dept_id) GROUP BY d.doctor_id",
        "Most prescribed medicines (multi-table JOIN)":
            "SELECT m.name, COUNT(*) AS times_prescribed FROM prescription_item pi JOIN medicine m USING(medicine_id) GROUP BY m.medicine_id ORDER BY times_prescribed DESC",
        "Patients never admitted but with 3+ conditions (NOT EXISTS)":
            "SELECT p.patient_id, p.name, (SELECT COUNT(*) FROM patient_condition WHERE patient_id=p.patient_id) AS conds FROM patient p WHERE NOT EXISTS (SELECT 1 FROM admission a WHERE a.patient_id=p.patient_id) AND (SELECT COUNT(*) FROM patient_condition WHERE patient_id=p.patient_id) >= 3",
        "Average length of stay by room type (aggregate)":
            "SELECT r.room_type, ROUND(AVG(julianday(a.discharge_date)-julianday(a.admit_date)),1) AS avg_days, COUNT(*) AS stays FROM admission a JOIN room r USING(room_id) WHERE a.discharge_date IS NOT NULL GROUP BY r.room_type",
        "Monthly appointment trend (date functions)":
            "SELECT strftime('%Y-%m', appt_date) AS month, COUNT(*) AS appointments FROM appointment GROUP BY month ORDER BY month",
        "Outstanding payments per patient (HAVING)":
            "SELECT p.name, ROUND(SUM(b.amount),0) AS due FROM billing b JOIN appointment a USING(appt_id) JOIN patient p USING(patient_id) WHERE b.paid=0 GROUP BY p.patient_id HAVING due > 0 ORDER BY due DESC LIMIT 15",
        "Current high-risk patients (view)": "SELECT * FROM v_high_risk_patients ORDER BY risk_score DESC LIMIT 20",
    }
    name = st.selectbox("Pick a query", list(QUERIES))
    sql = st.text_area("SQL (editable, SELECT only)", QUERIES[name], height=140)
    if st.button("Run query"):
        if not sql.strip().lower().startswith(("select", "with")):
            st.error("Only SELECT / WITH queries are allowed here.")
        else:
            try:
                conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
                st.dataframe(pd.read_sql_query(sql, conn), width='stretch', hide_index=True)
                with st.expander("Query plan (EXPLAIN QUERY PLAN)"):
                    st.dataframe(pd.read_sql_query("EXPLAIN QUERY PLAN " + sql, conn), hide_index=True)
                conn.close()
            except Exception as e:
                st.error(e)

# ------------------------------------------------------ model performance
elif page == "Model Performance":
    st.title("Model Performance")
    m = json.loads((ROOT / "ml" / "metrics.json").read_text())
    st.write(f"Trained on **{m['n_rows']}** patients read from the database · positive rate **{m['positive_rate']:.0%}** "
             f"· selected model: **{m['best']}**")
    st.dataframe(pd.DataFrame({k: {x: v[x] for x in ("roc_auc", "accuracy", "f1")} for k, v in m["results"].items()}).T)
    imp = pd.Series(m["importance"]).sort_values()
    st.plotly_chart(px.bar(imp, orientation="h", title="Feature importance"), width='stretch')
    st.caption("⚠️ Demo data is synthetic. This model is for academic demonstration only, not clinical use.")
    if st.button("🔁 Retrain model now"):
        from ml import train
        train.train(); load_model.clear(); st.success("Retrained."); st.rerun()

# -------------------------------------------------------------- audit log
elif page == "Audit Log":
    st.title("Audit Log (populated by triggers)")
    st.dataframe(q("SELECT * FROM audit_log ORDER BY log_id DESC LIMIT 200"), width='stretch', hide_index=True)
