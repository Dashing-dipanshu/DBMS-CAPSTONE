"""Create the database and fill it with realistic synthetic data."""
import math
import random
from datetime import date, timedelta

from db import DB_PATH, get_conn, init_schema

random.seed(42)
TODAY = date.today()

DEPARTMENTS = ["Cardiology", "Endocrinology", "General Medicine", "Orthopedics", "Neurology"]
DOCTORS = [  # name, specialization, dept index, fee
    ("Dr. Anita Sharma", "Cardiologist", 0, 900), ("Dr. Rohit Verma", "Interventional Cardiologist", 0, 1200),
    ("Dr. Meera Iyer", "Endocrinologist", 1, 800), ("Dr. Sanjay Gupta", "Diabetologist", 1, 700),
    ("Dr. Priya Nair", "General Physician", 2, 400), ("Dr. Karan Malhotra", "General Physician", 2, 450),
    ("Dr. Farhan Ali", "Orthopedic Surgeon", 3, 1000), ("Dr. Neha Kapoor", "Sports Medicine", 3, 850),
    ("Dr. Vikram Rao", "Neurologist", 4, 1100), ("Dr. Sunita Joshi", "Neurophysician", 4, 950),
]
CONDITIONS = [("Hypertension", 1), ("Type 2 Diabetes", 1), ("Coronary Artery Disease", 1), ("Asthma", 1),
              ("Hyperlipidemia", 1), ("Arthritis", 1), ("Migraine", 0), ("Thyroid Disorder", 1)]
MEDICINES = [("Metformin 500mg", 3.5), ("Amlodipine 5mg", 4.0), ("Atorvastatin 10mg", 6.5),
             ("Aspirin 75mg", 1.5), ("Paracetamol 500mg", 1.2), ("Losartan 50mg", 5.0),
             ("Salbutamol Inhaler", 120), ("Levothyroxine 50mcg", 3.0), ("Ibuprofen 400mg", 2.0),
             ("Insulin Glargine", 450)]
ROOMS = [("G-101", "General", 1500), ("G-102", "General", 1500), ("G-103", "General", 1500),
         ("S-201", "Semi-Private", 2800), ("S-202", "Semi-Private", 2800),
         ("P-301", "Private", 4500), ("P-302", "Private", 4500),
         ("ICU-1", "ICU", 9000), ("ICU-2", "ICU", 9000)]
FIRST_M = ["Aarav", "Vivaan", "Arjun", "Rahul", "Rohan", "Aditya", "Kabir", "Ishaan", "Manish", "Suresh", "Amit", "Deepak"]
FIRST_F = ["Ananya", "Diya", "Priya", "Sneha", "Kavya", "Pooja", "Neha", "Riya", "Sunita", "Meena", "Anjali", "Divya"]
LAST = ["Sharma", "Verma", "Singh", "Yadav", "Gupta", "Kumar", "Mehta", "Chauhan", "Rawat", "Joshi", "Patel", "Reddy"]
CITIES = ["Gurugram", "Sohna", "Faridabad", "Delhi", "Noida", "Rewari", "Palwal"]
BLOODS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
BLOOD_W = [22, 3, 30, 3, 8, 1, 30, 3]
PAY = ["Cash", "Card", "UPI", "Insurance"]


def sigmoid(x):
    return 1 / (1 + math.exp(-x))


def build(n_patients=400):
    DB_PATH.parent.mkdir(exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()
    conn = get_conn()
    init_schema(conn)
    c = conn.cursor()

    c.executemany("INSERT INTO department(name) VALUES (?)", [(d,) for d in DEPARTMENTS])
    for i, (n, s, d, f) in enumerate(DOCTORS, 1):
        c.execute("INSERT INTO doctor(name,specialization,dept_id,phone,email,consultation_fee) VALUES (?,?,?,?,?,?)",
                  (n, s, d + 1, f"98{random.randint(10000000, 99999999)}",
                   n.lower().replace("dr. ", "").replace(" ", ".") + "@citycare.in", f))
    c.executemany("INSERT INTO medical_condition(name,is_chronic) VALUES (?,?)", CONDITIONS)
    c.executemany("INSERT INTO medicine(name,unit_price) VALUES (?,?)", MEDICINES)
    c.executemany("INSERT INTO room(room_no,room_type,daily_rate) VALUES (?,?,?)", ROOMS)

    used_phones = set()
    for pid in range(1, n_patients + 1):
        g = random.choice(["M", "F"])
        name = f"{random.choice(FIRST_M if g == 'M' else FIRST_F)} {random.choice(LAST)}"
        age = int(min(90, max(18, random.gauss(48, 16))))
        dob = TODAY - timedelta(days=age * 365 + random.randint(0, 364))
        while True:
            phone = f"9{random.randint(100000000, 999999999)}"
            if phone not in used_phones:
                used_phones.add(phone)
                break
        reg = TODAY - timedelta(days=random.randint(30, 900))
        c.execute("INSERT INTO patient(name,gender,dob,blood_group,phone,address,registered_on) VALUES (?,?,?,?,?,?,?)",
                  (name, g, dob.isoformat(), random.choices(BLOODS, BLOOD_W)[0], phone,
                   random.choice(CITIES), reg.isoformat()))

        # latent health -> vitals
        frailty = random.gauss(0, 1) + (age - 48) / 25
        bmi = round(min(55, max(16, random.gauss(26 + 1.2 * frailty, 4))), 1)
        sys_ = int(min(220, max(95, random.gauss(122 + 8 * frailty + (bmi - 26), 12))))
        dia = int(min(130, max(55, sys_ * 0.62 + random.gauss(0, 6))))
        hr = int(min(130, max(50, random.gauss(76 + 2 * frailty, 9))))
        glu = round(min(380, max(70, random.gauss(98 + 14 * frailty + 1.5 * (bmi - 26), 22))), 1)
        chol = round(min(380, max(110, random.gauss(190 + 12 * frailty, 32))), 1)
        smoker = int(random.random() < 0.18 + 0.05 * max(frailty, 0))
        c.execute("INSERT INTO vitals(patient_id,recorded_on,systolic,diastolic,heart_rate,bmi,glucose,cholesterol,smoker) "
                  "VALUES (?,?,?,?,?,?,?,?,?)",
                  (pid, (TODAY - timedelta(days=random.randint(1, 60))).isoformat(), sys_, dia, hr, bmi, glu, chol, smoker))

        # conditions (driven by vitals)
        conds = set()
        if sys_ > 138 and random.random() < .7: conds.add(1)
        if glu > 126 and random.random() < .7: conds.add(2)
        if chol > 240 and random.random() < .6: conds.add(5)
        if (1 in conds or 5 in conds) and age > 50 and random.random() < .25: conds.add(3)
        for cid in (4, 6, 7, 8):
            if random.random() < 0.06: conds.add(cid)
        for cid in conds:
            c.execute("INSERT INTO patient_condition VALUES (?,?,?)",
                      (pid, cid, (TODAY - timedelta(days=random.randint(60, 2000))).isoformat()))

        # admissions
        n_adm = 0
        p_adm = sigmoid(-2.2 + 0.9 * frailty + 0.4 * len(conds))
        while random.random() < p_adm and n_adm < 3:
            n_adm += 1
            ad = TODAY - timedelta(days=random.randint(30, 700))
            c.execute("INSERT INTO admission(patient_id,room_id,admit_date,discharge_date) VALUES (?,?,?,?)",
                      (pid, random.randint(1, 4 if random.random() < .8 else 9),
                       ad.isoformat(), (ad + timedelta(days=random.randint(1, 9))).isoformat()))
            p_adm *= .5

        # synthetic ground truth label
        z = (-3.0 + 0.035 * (age - 40) + 0.05 * (bmi - 25) + 0.022 * (sys_ - 120) + 0.014 * (glu - 100)
             + 0.005 * (chol - 180) + 0.7 * smoker + 0.55 * len(conds) + 0.45 * n_adm + random.gauss(0, .5))
        c.execute("INSERT INTO outcome VALUES (?,?)", (pid, int(random.random() < sigmoid(z))))

    # appointments: past (completed/cancelled) and upcoming
    taken = set()
    n_appt = 0
    while n_appt < 900:
        pid, did = random.randint(1, n_patients), random.randint(1, len(DOCTORS))
        past = random.random() < 0.8
        d = TODAY - timedelta(days=random.randint(1, 365)) if past else TODAY + timedelta(days=random.randint(0, 30))
        t = f"{random.randint(9, 16):02d}:{random.choice(['00', '15', '30', '45'])}"
        if (did, d, t) in taken:
            continue
        taken.add((did, d, t))
        status = random.choices(["Completed", "Cancelled", "No-Show"], [82, 10, 8])[0] if past else "Scheduled"
        c.execute("INSERT INTO appointment(patient_id,doctor_id,appt_date,appt_time,status,reason) VALUES (?,?,?,?,?,?)",
                  (pid, did, d.isoformat(), t, status,
                   random.choice(["Routine check-up", "Chest pain", "High BP follow-up", "Diabetes review",
                                  "Joint pain", "Headache", "Fever", "Lab report review"])))
        aid = c.lastrowid
        n_appt += 1
        if status == "Completed":
            fee = DOCTORS[did - 1][3]
            paid = random.random() < .88
            c.execute("INSERT INTO billing(appt_id,amount,paid,payment_method,billed_on) VALUES (?,?,?,?,?)",
                      (aid, fee, int(paid), random.choice(PAY) if paid else None, d.isoformat()))
            if random.random() < .6:
                c.execute("INSERT INTO prescription(appt_id,notes) VALUES (?,?)", (aid, "Follow up in 4 weeks"))
                prid = c.lastrowid
                for mid in random.sample(range(1, len(MEDICINES) + 1), random.randint(1, 3)):
                    c.execute("INSERT INTO prescription_item VALUES (?,?,?,?)",
                              (prid, mid, random.choice(["1-0-1", "0-0-1", "1-1-1", "1-0-0"]), random.choice([5, 7, 14, 30])))
    conn.commit()
    conn.close()
    print(f"Database built at {DB_PATH}")


if __name__ == "__main__":
    build()
