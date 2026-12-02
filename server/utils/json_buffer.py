import json, os, glob, re
from datetime import datetime

_UNSAFE_FILENAME_CHARS = re.compile(r"[^A-Za-z0-9_-]")


def _filename_part(value) -> str:
    # Defense in depth: even if a bad value reaches here, "/", "\" and "."
    # become "_", so the file can never land outside jsonlogs/.
    # The real values are still stored inside the JSON file itself.
    return _UNSAFE_FILENAME_CHARS.sub("_", str(value))

def get_json_dir():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    server_dir = os.path.dirname(base_dir)
    buffer_dir = os.path.join(server_dir, "jsonlogs")
    os.makedirs(buffer_dir, exist_ok=True)
    return buffer_dir

# ✅ ปรับแก้: รับ session_id มาตั้งชื่อไฟล์ให้ไม่ซ้ำกันในแต่ละรอบ
def get_buffer_file(camera_id: str, teacher_id: str, subject_id: str, group, session_id):
    buffer_dir = get_json_dir()
    # ใส่ session_id ลงไปในชื่อไฟล์
    parts = "_".join(_filename_part(p) for p in (teacher_id, subject_id, group, session_id))
    return os.path.join(buffer_dir, f"camera_{int(camera_id) + 1}_{parts}.json")

# ✅ ปรับแก้: รับ parameter session_id เพิ่ม
def save_buffer(camera_id: str, teacher_id, ATT, NON, class_json, subject_id: str, group, class_duration, session_id,
                recorded_seconds: float | None = None):
    path = get_buffer_file(camera_id, teacher_id=teacher_id, subject_id=subject_id, group=group, session_id=session_id)

    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    else:
        data = {
            "camera_id": int(camera_id) + 1,
            "teacher_id": teacher_id,
            "subject_id": subject_id,
            "group": group,
            "session_id": session_id, # เก็บ session_id ไว้ในไฟล์ด้วย
            "records": []   
        }
    
    data["records"].append({
        "created_at": datetime.now().astimezone().isoformat(),
        "Attention": round(ATT, 3),
        "Non_Attention": round(NON, 3),
        "class_json": class_json,
        "class_duration": class_duration
    })
    if recorded_seconds is not None:
        # Time spent detecting so far (same clock as the Record page timer).
        data["recorded_seconds"] = round(recorded_seconds, 1)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    # print(f"💾 Saved buffer → {os.path.basename(path)}")


def update_recorded_seconds(camera_id: str, teacher_id, subject_id: str, group, session_id, seconds: float) -> bool:
    """Set the session's final detection time. Does nothing if the session saved no file."""
    path = get_buffer_file(camera_id, teacher_id=teacher_id, subject_id=subject_id, group=group, session_id=session_id)
    if not os.path.exists(path):
        return False
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    data["recorded_seconds"] = round(seconds, 1)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return True

def get_all_pending_files():
    buffer_dir = get_json_dir()
    files = glob.glob(os.path.join(buffer_dir, "*.json"))
    return files