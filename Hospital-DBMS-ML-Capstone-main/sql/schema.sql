-- =====================================================================
-- Hospital Management + Risk Prediction  |  DBMS Capstone
-- Engine: SQLite 3   |  Normal form: 3NF
-- =====================================================================
PRAGMA foreign_keys = ON;

DROP VIEW  IF EXISTS v_patient_latest_vitals;
DROP VIEW  IF EXISTS v_doctor_workload;
DROP VIEW  IF EXISTS v_department_revenue;
DROP VIEW  IF EXISTS v_high_risk_patients;
DROP TABLE IF EXISTS audit_log;
DROP TABLE IF EXISTS risk_prediction;
DROP TABLE IF EXISTS outcome;
DROP TABLE IF EXISTS billing;
DROP TABLE IF EXISTS prescription_item;
DROP TABLE IF EXISTS prescription;
DROP TABLE IF EXISTS medicine;
DROP TABLE IF EXISTS admission;
DROP TABLE IF EXISTS room;
DROP TABLE IF EXISTS vitals;
DROP TABLE IF EXISTS patient_condition;
DROP TABLE IF EXISTS medical_condition;
DROP TABLE IF EXISTS appointment;
DROP TABLE IF EXISTS patient;
DROP TABLE IF EXISTS doctor;
DROP TABLE IF EXISTS department;

-- ---------------------------------------------------------------- core
CREATE TABLE department (
    dept_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL UNIQUE
);

CREATE TABLE doctor (
    doctor_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name             TEXT NOT NULL,
    specialization   TEXT NOT NULL,
    dept_id          INTEGER NOT NULL REFERENCES department(dept_id) ON UPDATE CASCADE ON DELETE RESTRICT,
    phone            TEXT NOT NULL,
    email            TEXT NOT NULL UNIQUE,
    consultation_fee REAL NOT NULL CHECK (consultation_fee > 0)
);

CREATE TABLE patient (
    patient_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    gender        TEXT NOT NULL CHECK (gender IN ('M','F','O')),
    dob           DATE NOT NULL,
    blood_group   TEXT CHECK (blood_group IN ('A+','A-','B+','B-','AB+','AB-','O+','O-')),
    phone         TEXT NOT NULL UNIQUE,
    address       TEXT,
    registered_on DATE NOT NULL DEFAULT (DATE('now'))
);

CREATE TABLE appointment (
    appt_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id INTEGER NOT NULL REFERENCES patient(patient_id) ON DELETE CASCADE,
    doctor_id  INTEGER NOT NULL REFERENCES doctor(doctor_id)   ON DELETE RESTRICT,
    appt_date  DATE NOT NULL,
    appt_time  TEXT NOT NULL CHECK (appt_time GLOB '[0-2][0-9]:[0-5][0-9]'),
    status     TEXT NOT NULL DEFAULT 'Scheduled'
               CHECK (status IN ('Scheduled','Completed','Cancelled','No-Show')),
    reason     TEXT,
    UNIQUE (doctor_id, appt_date, appt_time)          -- no double booking
);

-- M:N  patient <-> medical_condition
CREATE TABLE medical_condition (
    condition_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL UNIQUE,
    is_chronic   INTEGER NOT NULL DEFAULT 0 CHECK (is_chronic IN (0,1))
);

CREATE TABLE patient_condition (
    patient_id   INTEGER NOT NULL REFERENCES patient(patient_id) ON DELETE CASCADE,
    condition_id INTEGER NOT NULL REFERENCES medical_condition(condition_id),
    diagnosed_on DATE NOT NULL,
    PRIMARY KEY (patient_id, condition_id)
);

CREATE TABLE vitals (
    vital_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id  INTEGER NOT NULL REFERENCES patient(patient_id) ON DELETE CASCADE,
    recorded_on DATE NOT NULL DEFAULT (DATE('now')),
    systolic    INTEGER NOT NULL CHECK (systolic  BETWEEN 70 AND 260),
    diastolic   INTEGER NOT NULL CHECK (diastolic BETWEEN 40 AND 160),
    heart_rate  INTEGER NOT NULL CHECK (heart_rate BETWEEN 30 AND 220),
    bmi         REAL    NOT NULL CHECK (bmi BETWEEN 10 AND 70),
    glucose     REAL    NOT NULL CHECK (glucose BETWEEN 40 AND 600),   -- mg/dL fasting
    cholesterol REAL    NOT NULL CHECK (cholesterol BETWEEN 80 AND 500),
    smoker      INTEGER NOT NULL DEFAULT 0 CHECK (smoker IN (0,1))
);

-- ------------------------------------------------------------ inpatient
CREATE TABLE room (
    room_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    room_no    TEXT NOT NULL UNIQUE,
    room_type  TEXT NOT NULL CHECK (room_type IN ('General','Semi-Private','Private','ICU')),
    daily_rate REAL NOT NULL CHECK (daily_rate > 0)
);

CREATE TABLE admission (
    admission_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id     INTEGER NOT NULL REFERENCES patient(patient_id) ON DELETE CASCADE,
    room_id        INTEGER NOT NULL REFERENCES room(room_id),
    admit_date     DATE NOT NULL,
    discharge_date DATE,
    CHECK (discharge_date IS NULL OR discharge_date >= admit_date)
);

-- ------------------------------------------------------- pharmacy/billing
CREATE TABLE medicine (
    medicine_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    unit_price  REAL NOT NULL CHECK (unit_price >= 0)
);

CREATE TABLE prescription (
    presc_id INTEGER PRIMARY KEY AUTOINCREMENT,
    appt_id  INTEGER NOT NULL UNIQUE REFERENCES appointment(appt_id) ON DELETE CASCADE,
    notes    TEXT
);

CREATE TABLE prescription_item (
    presc_id    INTEGER NOT NULL REFERENCES prescription(presc_id) ON DELETE CASCADE,
    medicine_id INTEGER NOT NULL REFERENCES medicine(medicine_id),
    dosage      TEXT NOT NULL,
    days        INTEGER NOT NULL CHECK (days > 0),
    PRIMARY KEY (presc_id, medicine_id)
);

CREATE TABLE billing (
    bill_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    appt_id        INTEGER NOT NULL UNIQUE REFERENCES appointment(appt_id) ON DELETE CASCADE,
    amount         REAL NOT NULL CHECK (amount >= 0),
    paid           INTEGER NOT NULL DEFAULT 0 CHECK (paid IN (0,1)),
    payment_method TEXT CHECK (payment_method IN ('Cash','Card','UPI','Insurance')),
    billed_on      DATE NOT NULL DEFAULT (DATE('now'))
);

-- --------------------------------------------------------- ML integration
-- Ground-truth label used to TRAIN the model (synthetic in this demo).
CREATE TABLE outcome (
    patient_id        INTEGER PRIMARY KEY REFERENCES patient(patient_id) ON DELETE CASCADE,
    complication_1yr  INTEGER NOT NULL CHECK (complication_1yr IN (0,1))
);

-- Model output stored back in the database.
CREATE TABLE risk_prediction (
    pred_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id    INTEGER NOT NULL REFERENCES patient(patient_id) ON DELETE CASCADE,
    predicted_on  DATETIME NOT NULL DEFAULT (DATETIME('now')),
    risk_score    REAL NOT NULL CHECK (risk_score BETWEEN 0 AND 1),
    risk_level    TEXT NOT NULL CHECK (risk_level IN ('Low','Medium','High')),
    model_version TEXT NOT NULL
);

CREATE TABLE audit_log (
    log_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    table_name TEXT NOT NULL,
    action     TEXT NOT NULL,
    record_id  INTEGER,
    details    TEXT,
    logged_at  DATETIME NOT NULL DEFAULT (DATETIME('now'))
);

-- ------------------------------------------------------------- indexes
CREATE INDEX idx_appt_patient ON appointment(patient_id);
CREATE INDEX idx_appt_date    ON appointment(appt_date);
CREATE INDEX idx_vitals_pat   ON vitals(patient_id, recorded_on);
CREATE INDEX idx_pred_pat     ON risk_prediction(patient_id, predicted_on);

-- ------------------------------------------------------------ triggers
-- 1. Audit every patient update / delete
CREATE TRIGGER trg_patient_update AFTER UPDATE ON patient
BEGIN
    INSERT INTO audit_log(table_name, action, record_id, details)
    VALUES ('patient','UPDATE',OLD.patient_id,
            'name: '||OLD.name||' -> '||NEW.name||'; phone: '||OLD.phone||' -> '||NEW.phone);
END;

CREATE TRIGGER trg_patient_delete BEFORE DELETE ON patient
BEGIN
    INSERT INTO audit_log(table_name, action, record_id, details)
    VALUES ('patient','DELETE',OLD.patient_id,'Deleted '||OLD.name);
END;

-- 2. Block booking new appointments in the past
CREATE TRIGGER trg_no_past_appointment BEFORE INSERT ON appointment
WHEN NEW.appt_date < DATE('now') AND NEW.status = 'Scheduled'
BEGIN
    SELECT RAISE(ABORT, 'Cannot schedule an appointment in the past');
END;

-- 3. Auto-create a bill when an appointment is marked Completed
CREATE TRIGGER trg_auto_bill AFTER UPDATE OF status ON appointment
WHEN NEW.status = 'Completed' AND OLD.status <> 'Completed'
BEGIN
    INSERT OR IGNORE INTO billing(appt_id, amount)
    SELECT NEW.appt_id, d.consultation_fee FROM doctor d WHERE d.doctor_id = NEW.doctor_id;
END;

-- 4. Room must be free before admission
CREATE TRIGGER trg_room_free BEFORE INSERT ON admission
WHEN EXISTS (SELECT 1 FROM admission WHERE room_id = NEW.room_id AND discharge_date IS NULL)
BEGIN
    SELECT RAISE(ABORT, 'Room is already occupied');
END;

-- --------------------------------------------------------------- views
CREATE VIEW v_patient_latest_vitals AS
SELECT v.*
FROM vitals v
WHERE v.vital_id = (SELECT vital_id FROM vitals
                    WHERE patient_id = v.patient_id
                    ORDER BY recorded_on DESC, vital_id DESC LIMIT 1);

CREATE VIEW v_doctor_workload AS
SELECT d.doctor_id, d.name AS doctor, dp.name AS department,
       COUNT(a.appt_id)                                    AS total_appointments,
       COALESCE(SUM(a.status = 'Completed'), 0)            AS completed,
       COALESCE(SUM(a.status IN ('Cancelled','No-Show')), 0) AS missed
FROM doctor d
JOIN department dp ON dp.dept_id = d.dept_id
LEFT JOIN appointment a ON a.doctor_id = d.doctor_id
GROUP BY d.doctor_id;

CREATE VIEW v_department_revenue AS
SELECT dp.name AS department,
       COUNT(b.bill_id)        AS bills,
       ROUND(SUM(b.amount), 2) AS total_billed,
       ROUND(SUM(CASE WHEN b.paid = 1 THEN b.amount ELSE 0 END), 2) AS collected
FROM department dp
JOIN doctor d      ON d.dept_id = dp.dept_id
JOIN appointment a ON a.doctor_id = d.doctor_id
JOIN billing b     ON b.appt_id = a.appt_id
GROUP BY dp.dept_id;

CREATE VIEW v_high_risk_patients AS
SELECT p.patient_id, p.name, p.phone, rp.risk_score, rp.predicted_on
FROM patient p
JOIN risk_prediction rp ON rp.patient_id = p.patient_id
WHERE rp.risk_level = 'High'
  AND rp.pred_id = (SELECT MAX(pred_id) FROM risk_prediction WHERE patient_id = p.patient_id);
