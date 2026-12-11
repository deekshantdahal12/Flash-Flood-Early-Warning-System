"""
FFEWS - train a Decision Tree Classifier and export it to MicroPython.

    pip install numpy pandas scikit-learn       (Thonny: Tools > Manage packages)
    python train_tree.py            # trains on EVERY .csv inside 2_ML_training/data/
                                    # (built-in starter data if data/ is empty)
    python train_tree.py a.csv b.csv   # or name the CSV files yourself

A CSV needs these columns (names exactly as the firmware/website export them):
    water_level_cm, rate_of_rise_cm_s, rise_10min_cm, flow_l_min, rain_pct, soil_pct,
    contact_water, label            (label = Normal / Watch / Warning / Danger, or 0-3)

Output: ../0_Firmware_source/dtree_model.py -> then run 0_Firmware_source/build_mpy.py and upload 1_ESP32_board/dtree_model.mpy
The tree becomes plain if/else code: no TensorFlow, no libraries, < 1 ms on the ESP32.
"""
import sys
import glob
import os
import numpy as np
import pandas as pd
from sklearn.tree import DecisionTreeClassifier, export_text
from sklearn.model_selection import train_test_split, GroupShuffleSplit
from sklearn.metrics import classification_report, confusion_matrix, recall_score

FEATURES = ["water_level_cm", "rate_of_rise_cm_s", "rise_10min_cm", "flow_l_min",
            "rain_pct", "soil_pct", "contact_water"]
CLASSES = ["Normal", "Watch", "Warning", "Danger"]
HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "data")
OUT_FILE = os.path.join(HERE, "..", "0_Firmware_source", "dtree_model.py")
MAX_DEPTH = 6
MIN_LEAF = 20

# Thresholds used to label the built-in starter data (same as config.py)
WATCH_LVL, WARN_LVL, DANGER_LVL = 1.0, 3.0, 5.0
WATCH_RATE, WARN_RATE, DANGER_RATE = 0.10, 0.20, 1.0
MAX_LVL = 15.43


# ---------------------------------------------------------------------------
#  Built-in starter dataset (simplified physics of the riverbed model)
# ---------------------------------------------------------------------------
def truth_label(lvl, rate, rain, soil):
    if lvl >= DANGER_LVL or rate >= DANGER_RATE:
        return 3
    if lvl >= WARN_LVL or rate >= WARN_RATE:
        return 2
    if lvl >= WATCH_LVL or rate >= WATCH_RATE or (rain >= 80 and soil >= 85):
        return 1
    return 0


def episode(rng, kind, secs):
    t = np.arange(secs)
    rain = np.zeros(secs)
    soil = np.full(secs, rng.uniform(20, 50))
    lvl = np.zeros(secs)
    if kind == "calm":
        pass
    elif kind == "light_rain":
        rain[:] = rng.uniform(15, 45)
        soil = np.minimum(100, soil + t * rng.uniform(0.005, 0.02))
        lvl[:] = rng.uniform(0, 0.4)
    elif kind in ("slow_rise", "flash", "corroded_contact", "fast_from_low"):
        peak = {"slow_rise": rng.uniform(1.5, 4.5), "flash": rng.uniform(6, 14),
                "corroded_contact": rng.uniform(6, 13), "fast_from_low": rng.uniform(3, 4.8)}[kind]
        rise = {"slow_rise": rng.uniform(300, 900), "flash": rng.uniform(40, 150),
                "corroded_contact": rng.uniform(40, 150), "fast_from_low": rng.uniform(2, 4)}[kind]
        start = int(secs * 0.25)
        x = np.clip((t - start) / rise, 0, 1)
        lvl = peak * x ** 1.5
        hold = start + int(rise) + int(rng.uniform(60, 240))
        lvl[t > hold] = peak * np.exp(-(t[t > hold] - hold) / rng.uniform(120, 400))
        rain[:] = np.where(t > start * 0.4, rng.uniform(55, 98), rng.uniform(0, 20))
        soil = np.minimum(100, soil + np.cumsum(rain) * rng.uniform(0.0004, 0.0012))
    elif kind == "receding":
        lvl = rng.uniform(5, 12) * np.exp(-t / rng.uniform(150, 500))
        rain[:] = rng.uniform(10, 50)
        soil[:] = rng.uniform(80, 98)
    true_lvl = np.clip(lvl, 0, MAX_LVL)
    true_rate = np.gradient(true_lvl)
    meas = np.clip(true_lvl + rng.normal(0, 0.12, secs), 0, MAX_LVL)
    meas[meas < 0.2] = 0
    label = np.array([truth_label(a, b, c, d) for a, b, c, d in zip(true_lvl, true_rate, rain, soil)])

    if kind == "object":              # board under the ultrasonic: fake level, nothing else agrees
        on = (t > secs * 0.3) & (t < secs * 0.3 + rng.uniform(20, 90))
        meas[on] = rng.uniform(8, 12)
        label[:] = 0
    if kind == "splash":
        idx = rng.choice(secs, size=max(1, secs // 120), replace=False)
        meas[idx] += rng.uniform(1.5, 4, len(idx))
        label[:] = 0

    # sensor-side features (what the ESP32 actually sees)
    s = pd.Series(meas)
    rate = np.gradient(s.rolling(3, min_periods=1).median().values)   # cm/s, smoothed like the 3 s slope
    rise10 = meas - np.concatenate([np.full(min(600, secs), meas[0]), meas[:-600]])[:secs]
    flow = np.clip(np.interp(t - rng.uniform(5, 15), t, true_lvl) * rng.uniform(1.5, 2.5), 0, 25)
    flow = np.round(flow * 7.5) / 7.5
    contact = (true_lvl >= 1.0).astype(int)
    if kind == "corroded_contact":
        contact[:] = 0
    return pd.DataFrame({"water_level_cm": meas, "rate_of_rise_cm_s": rate, "rise_10min_cm": rise10,
                         "flow_l_min": flow, "rain_pct": np.clip(rain + rng.normal(0, 3, secs), 0, 100).round(),
                         "soil_pct": np.clip(soil, 0, 100).round(), "contact_water": contact, "label": label})


def starter_dataset(seed=42):
    rng = np.random.default_rng(seed)
    plan = {"calm": 25, "light_rain": 20, "slow_rise": 25, "flash": 25, "fast_from_low": 10,
            "receding": 15, "object": 15, "splash": 15, "corroded_contact": 8}
    frames = [episode(rng, k, int(rng.uniform(600, 1800))) for k, n in plan.items() for _ in range(n)]
    return pd.concat(frames, ignore_index=True)


# ---------------------------------------------------------------------------
#  Export the fitted tree as MicroPython source
# ---------------------------------------------------------------------------
def to_micropython(clf, path):
    tr = clf.tree_
    lines = []

    def rec(node, depth):
        ind = "    " * depth
        if tr.children_left[node] == -1:
            counts = tr.value[node][0]
            proba = counts / counts.sum()
            k = int(np.argmax(proba))
            cls = int(clf.classes_[k])
            lines.append(f"{ind}return {cls}, {proba[k]:.3f}")
            return
        f = tr.feature[node]
        lines.append(f"{ind}if x[{f}] <= {tr.threshold[node]:.4f}:  # {FEATURES[f]}")
        rec(tr.children_left[node], depth + 1)
        lines.append(f"{ind}else:")
        rec(tr.children_right[node], depth + 1)

    rec(0, 1)
    src = ['# AUTO-GENERATED by train_tree.py - Decision Tree Classifier for FFEWS',
           f'# depth={clf.get_depth()} leaves={clf.get_n_leaves()}',
           f'FEATURES = {tuple(FEATURES)!r}',
           f'CLASSES = {tuple(CLASSES)!r}',
           '',
           'def predict(x):',
           '    """x = tuple in FEATURES order. Returns (class 0-3, confidence 0-1)."""',
           *lines, '']
    open(path, "w").write("\n".join(src))


def main(paths):
    if not paths:
        paths = sorted(glob.glob(os.path.join(DATA_DIR, "*.csv")))
    if paths:
        df = pd.concat([pd.read_csv(p) for p in paths], ignore_index=True)
        if not pd.api.types.is_numeric_dtype(df["label"]):
            df["label"] = df["label"].map({c: i for i, c in enumerate(CLASSES)})
        print(f"Loaded {len(df)} rows from {len(paths)} file(s)")
    else:
        df = starter_dataset()
        print(f"No CSV given -> built-in starter dataset: {len(df)} rows")
    df["contact_water"] = df["contact_water"].astype(str).str.lower().isin(["1", "true"]).astype(int)
    df = df.dropna(subset=FEATURES + ["label"])
    X, y = df[FEATURES].values, df["label"].astype(int).values
    print("Class counts:", {c: int(n) for c, n in zip(CLASSES, np.bincount(y, minlength=4))})

    if "episode_id" in df.columns and df["episode_id"].nunique() >= 8:
        # honest test: whole episodes the tree has never seen (neighbouring seconds are near-duplicates)
        tr, te = next(GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=1).split(X, y, df["episode_id"]))
        Xtr, Xte, ytr, yte = X[tr], X[te], y[tr], y[te]
        print(f"Test set = {df['episode_id'].iloc[te].nunique()} unseen episodes ({len(te)} rows)")
    else:
        Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25, random_state=1, stratify=y)
    clf = DecisionTreeClassifier(max_depth=MAX_DEPTH, min_samples_leaf=MIN_LEAF,
                                 class_weight="balanced", random_state=1).fit(Xtr, ytr)
    pred = clf.predict(Xte)
    print(classification_report(yte, pred, labels=[0, 1, 2, 3], target_names=CLASSES, digits=3, zero_division=0))
    print("Confusion matrix (rows = truth):\n", confusion_matrix(yte, pred, labels=[0, 1, 2, 3]))
    print(f"DANGER RECALL: {recall_score(yte, pred, labels=[3], average='macro', zero_division=0):.3f}  <- most important number")
    print("\nFeature importance:")
    for n, v in sorted(zip(FEATURES, clf.feature_importances_), key=lambda a: -a[1]):
        print(f"  {n:20s} {v:.3f}")
    print("\n" + export_text(clf, feature_names=FEATURES, max_depth=3))
    clf.fit(X, y)                                  # final model on all data
    to_micropython(clf, OUT_FILE)
    print("Wrote", os.path.normpath(OUT_FILE), "-> now run 0_Firmware_source/build_mpy.py to compile it to .mpy")


if __name__ == "__main__":
    main(sys.argv[1:])