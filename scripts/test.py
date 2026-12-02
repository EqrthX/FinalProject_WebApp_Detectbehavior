"""ประเมิน Model A กับชุดทดสอบ (Test Set 499 ภาพ) จาก Roboflow
รันจากโฟลเดอร์ไหนก็ได้:  python scripts/test.py
ผลลัพธ์: ตัวเลขในหน้าจอ + test_metrics.json + กราฟ/Confusion Matrix ใน scripts/runs/test_eval/
"""
import json
from pathlib import Path

from ultralytics import YOLO

SCRIPTS_DIR = Path(__file__).resolve().parent
ROOT = SCRIPTS_DIR.parent

# best.pt ตัวเดียวกับที่เว็บแอปใช้ (server/utils/model_loader.py)
MODEL_PATH = ROOT / "datasetnew_boundingbox" / "datasetnew_boundingbox" / "detect" / "train" / "weights" / "best.pt"
DATA_YAML = SCRIPTS_DIR / "project_detection_Changes 2.v4-new-bounding-2.yolov11" / "data.yaml"
OUT_JSON = SCRIPTS_DIR / "test_metrics.json"


def main():
    model = YOLO(str(MODEL_PATH))
    metrics = model.val(
        data=str(DATA_YAML),
        split="test",
        imgsz=640,
        batch=16,
        workers=0,  # กันปัญหา multiprocessing บน Windows
        plots=True,
        project=str(SCRIPTS_DIR / "runs"),
        name="test_eval",
        exist_ok=True,
    )

    box = metrics.box
    names = model.names
    result = {
        "model": str(MODEL_PATH),
        "data": str(DATA_YAML),
        "split": "test",
        "overall": {
            "precision": float(box.mp),
            "recall": float(box.mr),
            "mAP50": float(box.map50),
            "mAP50_95": float(box.map),
        },
        "per_class": [],
        # แถว = Predicted, คอลัมน์ = True (ตัวสุดท้ายคือ background) แบบเดียวกับรูปของ Ultralytics
        "confusion_matrix_labels": [names[i] for i in range(len(names))] + ["background"],
        "confusion_matrix": metrics.confusion_matrix.matrix.astype(int).tolist(),
    }

    for idx, cls in enumerate(box.ap_class_index):
        result["per_class"].append({
            "class": names[int(cls)],
            "precision": float(box.p[idx]),
            "recall": float(box.r[idx]),
            "AP50": float(box.ap50[idx]),
            "AP50_95": float(box.ap[idx]),
        })

    OUT_JSON.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result["overall"], indent=2))
    print(f"Saved -> {OUT_JSON}")


if __name__ == "__main__":
    main()
