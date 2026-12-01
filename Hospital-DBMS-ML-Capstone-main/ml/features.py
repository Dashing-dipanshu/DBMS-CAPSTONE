"""Feature extraction: the ML model reads its inputs straight from SQL."""
import pandas as pd

FEATURES = ["age", "bmi", "systolic", "diastolic", "heart_rate", "glucose",
            "cholesterol", "smoker", "n_conditions", "n_admissions"]

FEATURE_SQL = """
SELECT p.patient_id,
       CAST((julianday('now') - julianday(p.dob)) / 365.25 AS INTEGER)               AS age,
       v.bmi, v.systolic, v.diastolic, v.heart_rate, v.glucose, v.cholesterol, v.smoker,
       (SELECT COUNT(*) FROM patient_condition pc WHERE pc.patient_id = p.patient_id) AS n_conditions,
       (SELECT COUNT(*) FROM admission a        WHERE a.patient_id  = p.patient_id)   AS n_admissions
FROM patient p
JOIN v_patient_latest_vitals v ON v.patient_id = p.patient_id
"""


def load_features(conn, patient_id=None):
    sql = FEATURE_SQL + (" WHERE p.patient_id = ?" if patient_id else "")
    return pd.read_sql_query(sql, conn, params=(patient_id,) if patient_id else None)


def load_training_data(conn):
    df = pd.read_sql_query(FEATURE_SQL.replace("FROM patient p",
                           ", o.complication_1yr AS label FROM patient p JOIN outcome o ON o.patient_id = p.patient_id"), conn)
    return df
