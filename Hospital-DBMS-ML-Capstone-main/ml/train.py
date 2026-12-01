"""Train + evaluate models using data pulled from the database; save the best."""
import json
import sys
from datetime import datetime
from pathlib import Path

import joblib
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from db import get_conn  # noqa: E402
from ml.features import FEATURES, load_training_data  # noqa: E402

OUT = Path(__file__).parent


def train():
    conn = get_conn()
    df = load_training_data(conn)
    conn.close()
    X, y = df[FEATURES], df["label"]
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25, stratify=y, random_state=42)

    candidates = {
        "LogisticRegression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)),
        "RandomForest": RandomForestClassifier(n_estimators=300, max_depth=6, random_state=42),
    }
    results, best_name, best_auc = {}, None, -1
    for name, model in candidates.items():
        model.fit(Xtr, ytr)
        proba = model.predict_proba(Xte)[:, 1]
        pred = (proba >= 0.5).astype(int)
        results[name] = {"roc_auc": round(roc_auc_score(yte, proba), 4),
                         "accuracy": round(accuracy_score(yte, pred), 4),
                         "f1": round(f1_score(yte, pred), 4),
                         "confusion_matrix": confusion_matrix(yte, pred).tolist()}
        if results[name]["roc_auc"] > best_auc:
            best_name, best_auc = name, results[name]["roc_auc"]

    best = candidates[best_name]
    version = f"{best_name}-{datetime.now():%Y%m%d}"
    importance = None
    if best_name == "RandomForest":
        importance = dict(zip(FEATURES, map(float, best.feature_importances_)))
    else:
        importance = dict(zip(FEATURES, map(float, abs(best[-1].coef_[0]))))
    joblib.dump({"model": best, "version": version, "features": FEATURES}, OUT / "model.joblib")
    (OUT / "metrics.json").write_text(json.dumps(
        {"best": best_name, "version": version, "n_rows": len(df),
         "positive_rate": round(float(y.mean()), 3), "results": results, "importance": importance}, indent=2))
    print(json.dumps(results, indent=2), "\nBest:", version)


if __name__ == "__main__":
    train()
