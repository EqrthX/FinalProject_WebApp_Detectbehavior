import os
import re
import pandas as pd
from collections import Counter

# ==================================================
# PATH หลัก (โฟลเดอร์ที่ไฟล์สคริปต์นี้อยู่)
# ผลลัพธ์ (csv / txt) จะถูกเขียนไว้ที่เดียวกัน
# ==================================================
BASE_PATH = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = BASE_PATH

# ==================================================
# CLASS MAPPING (ใช้แปลง status ที่อ่านจากในไฟล์ log)
# ==================================================
CLASS_MAPPING = {

    # Looking at the board
    "front": "Looking at the board",
    "looking at the board": "Looking at the board",
    "looking at t": "Looking at the board",

    # Looking Away
    "looking away": "Looking Away",
    "look left": "Looking Away",
    "look right": "Looking Away",

    # Looking down to write
    "sleeping": "Looking down to write",
    "looking down to write": "Looking down to write",
    "looking down": "Looking down to write",
    
    # Using Phone
    "using phone": "Using Phone"
}

# ==================================================
# CLASS จริง
# ==================================================
CLASSES = [
    "Looking at the board",
    "Looking Away",
    "Looking down to write",
    "Using Phone"
]

# ==================================================
# คำที่ใช้เดา Ground Truth จากชื่อไฟล์
# (เช็กแบบ "มีคำนี้อยู่ในชื่อไฟล์" หลังลบช่องว่าง/_ ออกแล้ว)
# ==================================================
KEYWORDS = {
    "Looking at the board": ["board", "borad", "baord", "front", "fron"],
    "Looking Away": ["away", "lookleft"],
    "Looking down to write": ["down", "note", "tanking"],
    "Using Phone": ["phone", "using", "useing"],
}

# รหัสย่อ ต้องตรงทั้งคำ (token) เช่น 011_la -> "la"
SHORT_CODES = {
    "fn": "Looking at the board",
    "la": "Looking Away",
    "tn": "Looking down to write",
    "up": "Using Phone",
    "pu": "Using Phone",
    "pn": "Using Phone",
    "ph": "Using Phone",
}


def detect_class(filename):
    name = os.path.splitext(filename)[0].lower()
    compact = re.sub(r"[^a-z]", "", name)   # "Look aways" -> "lookaways"
    tokens = re.findall(r"[a-z]+", name)    # "011_la" -> ["la"]

    for cls, words in KEYWORDS.items():
        if any(w in compact for w in words):
            return cls

    for t in tokens:
        if t in SHORT_CODES:
            return SHORT_CODES[t]

    return None


# ==================================================
# สร้างไฟล์ Report
# ==================================================
report_file = open(
    os.path.join(OUT_DIR, "summary_report.txt"),
    "w",
    encoding="utf-8"
)

# ==================================================
# ฟังก์ชัน print + save
# ==================================================
def log_print(text=""):
    print(text)
    report_file.write(text + "\n")

# ==================================================
# เก็บผลลัพธ์ทั้งหมด
# ==================================================
results = []

# ==================================================
# วนทุก MODEL
# ==================================================
for model_name in sorted(os.listdir(BASE_PATH)):

    model_path = os.path.join(BASE_PATH, model_name)

    # ข้ามถ้าไม่ใช่ folder
    if not os.path.isdir(model_path):
        continue

    # ข้ามเฉพาะ folder ที่ไม่ใช่ Model (เช่น __pycache__, venv)
    if not model_name.lower().startswith("model"):
        continue

    log_print("\n")
    log_print("=" * 70)
    log_print(f"MODEL : {model_name}")
    log_print("=" * 70)

    # ==================================================
    # วนทุก PERSON
    # ==================================================
    for person_name in sorted(os.listdir(model_path)):

        person_path = os.path.join(
            model_path,
            person_name
        )

        if not os.path.isdir(person_path):
            continue

        log_print("\n")
        log_print(f"PERSON : {person_name}")
        log_print("-" * 70)

        # ==================================================
        # วนทุกไฟล์
        # ==================================================
        for file in sorted(os.listdir(person_path)):

            # อ่านเฉพาะ .txt
            if not file.lower().endswith(".txt"):
                continue

            file_path = os.path.join(
                person_path,
                file
            )

            # ==================================================
            # หา Ground Truth จากชื่อไฟล์
            # ==================================================
            ground_truth = detect_class(file)

            # ==================================================
            # ถ้าไม่เจอ class
            # ==================================================
            if ground_truth is None:

                log_print(
                    f"❌ หา class ไม่เจอในไฟล์: {file}"
                )
                continue

            log_print(f"\n📄 File : {file}")

            log_print(
                f"Detected Ground Truth : "
                f"{ground_truth}"
            )

            predictions = []
            unmapped = Counter()

            total_confidence = 0
            confidence_count = 0

            # ==================================================
            # อ่านไฟล์
            # ==================================================
            with open(
                file_path,
                "r",
                encoding="utf-8",
                errors="ignore"
            ) as f:

                lines = f.readlines()

                for line in lines:

                    # ==================================================
                    # รองรับ:
                    #
                    # 14:00 | ID:1 | Looking Away | 98%
                    # 14:00 | Looking Away | 98%
                    # ==================================================
                    match = re.search(
                        r"""
                        \|
                        \s*

                        (?:ID:\d+\s*\|)?

                        \s*
                        (.+?)

                        \s*\|
                        \s*

                        (\d+)%
                        """,
                        line,
                        re.IGNORECASE | re.VERBOSE
                    )

                    if match:

                        # ดึง status
                        raw_status = (
                            match.group(1)
                            .strip()
                            .lower()
                        )

                        # ลบสัญลักษณ์พิเศษ
                        raw_status = re.sub(
                            r"[^\w\s]",
                            "",
                            raw_status
                        )

                        # ลบช่องว่างเกิน
                        raw_status = " ".join(
                            raw_status.split()
                        )

                        # confidence
                        confidence = int(
                            match.group(2)
                        )

                        # map class
                        if raw_status in CLASS_MAPPING:

                            mapped_class = (
                                CLASS_MAPPING[
                                    raw_status
                                ]
                            )

                            predictions.append(
                                mapped_class
                            )

                            # ==================================================
                            # เก็บ confidence ของ Front
                            # สำหรับ Model C + Using Phone
                            # ==================================================
                            if (
                                model_name.lower()
                                == "model c"

                                and ground_truth
                                == "Using Phone"

                                and raw_status
                                == "front"
                            ):

                                total_confidence += (
                                    confidence
                                )

                                confidence_count += 1

                        else:
                            # status ที่ไม่อยู่ใน CLASS_MAPPING
                            unmapped[raw_status] += 1

            # ==================================================
            # แจ้ง status ที่ map ไม่ได้ (ไว้เติมเข้า CLASS_MAPPING)
            # ==================================================
            if unmapped:

                log_print(
                    f"⚠️ status ที่ไม่อยู่ใน CLASS_MAPPING : "
                    f"{dict(unmapped)}"
                )

            # ==================================================
            # ถ้าไม่มี prediction
            # - ไม่มีบรรทัด log เลย -> ข้าม
            # - มี log แต่เป็น Unknown ทั้งหมด (เช่น note / lookdown ที่โมเดลตรวจไม่เจอ)
            #   -> ไม่ข้าม นับเป็น 0% (Total Logs = จำนวนบรรทัด Unknown)
            # ==================================================
            no_detection_total = 0

            if len(predictions) == 0:

                if sum(unmapped.values()) == 0:

                    log_print(
                        "⚠️ ไม่มีข้อมูลที่อ่านได้"
                    )
                    continue

                no_detection_total = sum(unmapped.values())

                log_print(
                    "⚠️ โมเดลตรวจไม่เจอเลย (Unknown ทั้งไฟล์) "
                    "-> นับเป็น 0%"
                )

            # ==================================================
            # นับจำนวน class
            # ==================================================
            counter = Counter(predictions)

            total = len(predictions) or no_detection_total

            correct = counter.get(
                ground_truth,
                0
            )

            wrong = total - correct

            accuracy = (
                correct / total
            ) * 100

            # ==================================================
            # ค่าเฉลี่ย confidence
            # ==================================================
            avg_front_conf = 0

            if confidence_count > 0:

                avg_front_conf = (
                    total_confidence
                    / confidence_count
                )

            # ==================================================
            # แสดงผล
            # ==================================================
            log_print(
                f"\nClass : {ground_truth}"
            )

            log_print("-" * 40)

            log_print(
                f"Total Logs : {total}"
            )

            log_print(
                f"Correct    : {correct}"
            )

            log_print(
                f"Wrong      : {wrong}"
            )

            # Model C + Using Phone -> ใช้ Avg Front Confidence
            if (
                model_name.lower() == "model c"
                and ground_truth == "Using Phone"
            ):

                log_print(
                    f"Avg Front Confidence : "
                    f"{avg_front_conf:.2f}%"
                )

            # อื่นๆ -> ใช้ Accuracy
            else:

                log_print(
                    f"Accuracy   : "
                    f"{accuracy:.2f}%"
                )

            log_print("\nDetected Results:")

            for c in CLASSES:

                log_print(
                    f" - {c:<25} : "
                    f"{counter.get(c, 0)}"
                )

            # ==================================================
            # คะแนนสุดท้าย
            # ==================================================
            if (
                model_name.lower() == "model c"
                and ground_truth == "Using Phone"
            ):

                final_score = round(
                    avg_front_conf,
                    2
                )

            else:

                final_score = round(
                    accuracy,
                    2
                )

            # ==================================================
            # เก็บผลลัพธ์
            # ==================================================
            row = {

                "Model": model_name,

                "Person": person_name,

                "Class": ground_truth,

                "File": file,

                "Total Logs": total,

                "Correct": correct,

                "Wrong": wrong,

                "Score (%)": final_score
            }

            # เพิ่ม Avg Front Confidence
            if (
                model_name.lower() == "model c"
                and ground_truth == "Using Phone"
            ):

                row[
                    "Avg Front Confidence"
                ] = round(
                    avg_front_conf,
                    2
                )

            else:

                row[
                    "Avg Front Confidence"
                ] = ""

            # เพิ่มจำนวนแต่ละ class
            for c in CLASSES:

                row[c] = counter.get(c, 0)

            results.append(row)

# ==================================================
# DataFrame
# ==================================================
df = pd.DataFrame(results)

# ==================================================
# กันโปรแกรมพังเมื่อไม่มีข้อมูลเลย
# ==================================================
if df.empty:

    log_print("\n")
    log_print(
        "⚠️ ไม่พบข้อมูลเลย ตรวจสอบ BASE_PATH / "
        "โครงสร้างโฟลเดอร์ / ชื่อไฟล์"
    )
    report_file.close()
    raise SystemExit

# ==================================================
# Export CSV
# ==================================================
df.to_csv(
    os.path.join(OUT_DIR, "person_class_summary.csv"),
    index=False,
    encoding="utf-8-sig"
)

# ==================================================
# MODEL SUMMARY
# ==================================================
log_print("\n")
log_print("=" * 70)
log_print("MODEL SUMMARY")
log_print("=" * 70)

model_summary = df.groupby(
    "Model"
)["Score (%)"].mean()

for model, acc in model_summary.items():

    log_print(
        f"{model:<25} : {acc:.2f}%"
    )

# ==================================================
# PERSON SUMMARY
# ==================================================
log_print("\n")
log_print("=" * 70)
log_print("PERSON SUMMARY")
log_print("=" * 70)

person_summary = df.groupby(
    "Person"
)["Score (%)"].mean()

for person, acc in person_summary.items():

    log_print(
        f"{person:<25} : {acc:.2f}%"
    )

# ==================================================
# CLASS SUMMARY
# ==================================================
log_print("\n")
log_print("=" * 70)
log_print("CLASS SUMMARY")
log_print("=" * 70)

class_summary = df.groupby(
    "Class"
)["Score (%)"].mean()

for cls, acc in class_summary.items():

    log_print(
        f"{cls:<30} : {acc:.2f}%"
    )

# ==================================================
# Export Summary CSV
# ==================================================
model_summary.to_csv(
    os.path.join(OUT_DIR, "model_summary.csv"),
    encoding="utf-8-sig"
)

person_summary.to_csv(
    os.path.join(OUT_DIR, "person_summary.csv"),
    encoding="utf-8-sig"
)

class_summary.to_csv(
    os.path.join(OUT_DIR, "class_summary.csv"),
    encoding="utf-8-sig"
)

# ==================================================
# COMPLETE
# ==================================================
log_print("\n")
log_print("=" * 70)
log_print("✅ EXPORT SUCCESS")
log_print("=" * 70)

log_print("Generated Files:")
log_print("1. person_class_summary.csv")
log_print("2. model_summary.csv")
log_print("3. person_summary.csv")
log_print("4. class_summary.csv")
log_print("5. summary_report.txt")

log_print("=" * 70)

# ==================================================
# ปิดไฟล์
# ==================================================
report_file.close()