"""สแกน เริ่ม หยุด และปิดกล้อง โดยใช้ CameraThread และ state ชุดเดิม."""

import asyncio
import time
from typing import Optional

import cv2

from core.camera_thread import CameraThread, available_cameras, camera_threads

MAX_CAMERA_INDEX = 10


def can_control(th: CameraThread, actor: dict) -> bool:
    """แอดมินคุมได้ทุกกล้อง อาจารย์คุมได้เฉพาะกล้องที่ว่างหรือเป็นของตัวเอง."""
    if actor.get("is_admin"):
        return True
    owner = getattr(th, "teacher_id", None)
    return owner is None or owner == actor.get("teacher_code")


def _scan_cameras() -> list[dict]:
    cams = []
    for i in range(MAX_CAMERA_INDEX):
        cap = None
        try:
            cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
            if cap.isOpened():
                cams.append({
                    "id": i,
                    "name": f"กล้องตัวที่ {i}",
                    "status": "ใช้ได้",
                })
        except Exception as e:
            print(f"quick_scan_camera index {i} error: {e}")
        finally:
            if cap and cap.isOpened():
                cap.release()
    return cams


async def list_camera(user: dict):
    # การเปิดกล้องเป็นงาน blocking จึงย้ายไปทำใน thread เพื่อไม่ให้ server ค้าง
    cams = await asyncio.to_thread(_scan_cameras)

    available_cameras.clear()
    available_cameras.extend({"id": cam["id"]} for cam in cams)

    if not cams:
        return {"message": "ไม่เจอ USB ที่กำลังเชื่อมต่อกล้อง"}

    return {"cameras": cams}


async def start_all_detections(
    subject_id: Optional[str] = None,
    group: Optional[str] = None,
    *,
    user: dict,
):
    loop = asyncio.get_running_loop()

    t_id = user.get("teacher_code")
    started = []
    skipped = []
    cam_ids = [str(cam["id"]) for cam in available_cameras]

    for cid in cam_ids:
        if cid not in camera_threads or not camera_threads[cid].is_alive():
            th = CameraThread(cid, teacher_id=t_id, subject_id=subject_id, group=group)

            th.loop = loop
            th.summary_ready_event = asyncio.Event()
            th.detecting = True

            th.start_time = time.time()

            th.start()
            camera_threads[cid] = th
        else:
            th = camera_threads[cid]
            # ไม่ยึดกล้องที่อาจารย์คนอื่นกำลังตรวจจับอยู่
            if th.detecting and not can_control(th, user):
                skipped.append(cid)
                continue

            th.detecting = True
            if th.start_time is None:
                th.start_time = time.time()
            th.loop = loop

            if th.summary_ready_event is None:
                th.summary_ready_event = asyncio.Event()

            if t_id:
                th.teacher_id = t_id
                if not th.subject_id:
                    th.subject_id = subject_id or "DEFAULT_SUB"

        started.append(cid)

    result = {"message": f"Started {len(started)} cameras", "started": started}
    if skipped:
        result["skipped"] = skipped
    return result


async def stop_all_detections(user: dict):
    for th in camera_threads.values():
        if can_control(th, user):
            th.detecting = False
    return {"message": "Stopped detection for all cameras"}


async def close_all_cameras(user: dict):
    for cid, th in list(camera_threads.items()):
        if not can_control(th, user):
            continue

        th.detecting = False

        if len(th.interval_results) > 0:
            print(f"💾 Force saving partial data for Cam {cid} ({len(th.interval_results)} items)")
            th.save_summary()

        th.reset_state()
        th.stop()
        del camera_threads[cid]

    return {"message": "All camera threads closed"}
