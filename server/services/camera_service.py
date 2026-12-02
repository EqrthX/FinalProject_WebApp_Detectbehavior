"""สแกน เริ่ม หยุด และปิดกล้อง โดยใช้ CameraThread และ state ชุดเดิม."""

import asyncio
import threading
import time
from typing import Optional

import cv2

from config.bn_supabase import supabase_client
from core.camera_thread import (
    CAMERA_BACKENDS,
    CameraThread,
    available_cameras,
    camera_backends,
    camera_threads,
)

# Only one start/close may change camera_threads at a time.
# Without it, the Record page's "end" button and its unmount cleanup both call
# close-all at once, and the same thread gets stopped and saved twice.
camera_lock = asyncio.Lock()


# OpenCV's DirectShow backend is not safe to use from two threads at once:
# parallel scans (React StrictMode calls list-camera twice) can crash the whole
# Python process with no traceback. Only one scan may touch the devices at a time.
_scan_device_lock = threading.Lock()


def _scan_devices() -> list[int]:
    """Find devices 0-9 with any backend. Slow (can take seconds), so it runs in a worker thread."""
    with _scan_device_lock:
        # Check which cameras are in use NOW, after getting the lock, not when the
        # request arrived: a CameraThread may have started while we were waiting.
        in_use = {int(cid) for cid, th in list(camera_threads.items()) if th.is_alive()}
        return _scan_devices_locked(in_use)


MAX_CAMERA_INDEX = 10        # check device indexes 0-9
MAX_EMPTY_IN_A_ROW = 2       # Windows numbers cameras 0, 1, 2... with no gaps, so
                             # 2 empty indexes in a row means there are no more
SCAN_TIME_BUDGET_SEC = 7.0   # stay under the frontend's 10 s axios timeout


def _probe_index(i: int) -> int | None:
    """Return the first backend that can open device i, or None if none can."""
    for backend in CAMERA_BACKENDS:
        cap = None
        try:
            cap = cv2.VideoCapture(i, backend)
            if cap.isOpened():
                return backend
        except Exception as e:
            print(f"quick_scan_camera index {i} backend {backend} error: {e}")
        finally:
            if cap is not None:
                cap.release()
    return None


def _scan_devices_locked(in_use: set[int]) -> list[int]:
    found = []
    empty_in_a_row = 0
    deadline = time.monotonic() + SCAN_TIME_BUDGET_SEC
    for i in range(MAX_CAMERA_INDEX):
        if i in in_use:
            # A CameraThread is streaming from it: it exists, and opening it a
            # second time from this thread is another DirectShow conflict.
            found.append(i)
            empty_in_a_row = 0
            continue
        if time.monotonic() > deadline:
            print(f"⚠️ camera scan stopped at index {i}: over {SCAN_TIME_BUDGET_SEC}s")
            break

        # Try DSHOW, then MSMF, then ANY, so cameras that only work with
        # Media Foundation (some laptop / Surface / Windows Hello cameras) are found too.
        backend = _probe_index(i)
        if backend is None:
            camera_backends.pop(i, None)
            empty_in_a_row += 1
            if empty_in_a_row >= MAX_EMPTY_IN_A_ROW:
                break
            continue

        # Remember what worked so CameraThread tries that backend first.
        camera_backends[i] = backend
        found.append(i)
        empty_in_a_row = 0
    return found


# The scan that is running right now, if any. A request that arrives during a
# scan waits for that scan's result instead of starting a second one. (React
# StrictMode sends list-camera twice; a second scan could open camera 0 while
# the CameraThread is opening it, which blocks DirectShow and kills the stream.)
_running_scan: asyncio.Task | None = None


async def list_camera(user: dict):
    global _running_scan
    if _running_scan is None or _running_scan.done():
        # asyncio.to_thread: the scan blocks, and blocking the event loop would
        # freeze every live video WebSocket until it finishes.
        _running_scan = asyncio.create_task(asyncio.to_thread(_scan_devices))
    # shield: if one waiting request is cancelled, the scan keeps going for the others.
    found = await asyncio.shield(_running_scan)

    available_cameras.clear()
    available_cameras.extend({"id": i} for i in found)

    if not found:
        return {"message": "ไม่เจอ USB ที่กำลังเชื่อมต่อกล้อง"}

    return {"cameras": [{"id": i, "name": f"กล้องตัวที่ {i}", "status": "ใช้ได้"} for i in found]}


async def start_all_detections(
    subject_id: Optional[str] = None,
    group: Optional[str] = None,
    *,
    user: dict,
):
    loop = asyncio.get_running_loop()

    teacher_res = await asyncio.to_thread(
        supabase_client.table("teacher").select("teacher_id").eq("id", user["id"]).execute
    )
    t_id = teacher_res.data[0]["teacher_id"] if teacher_res.data else None

    started = []
    async with camera_lock:
        for cid in [str(cam["id"]) for cam in available_cameras]:
            th = camera_threads.get(cid)
            if th is None or not th.is_alive():
                th = CameraThread(cid, teacher_id=t_id, subject_id=subject_id, group=group)
                th.loop = loop
                th.start_detecting()
                th.start()
                camera_threads[cid] = th
            else:
                th.loop = loop
                th.start_detecting()  # resume: continues from the paused time
                if t_id:
                    th.teacher_id = t_id
                    if not th.subject_id:
                        th.subject_id = subject_id or "DEFAULT_SUB"
            started.append(cid)

    return {"message": f"Started {len(started)} cameras", "started": started}


async def stop_all_detections(user: dict):
    for th in camera_threads.values():
        th.pause_detecting()  # the Record timer stops; resuming continues from here
    return {"message": "Stopped detection for all cameras"}


async def close_all_cameras(user: dict):
    async with camera_lock:
        for cid, th in list(camera_threads.items()):
            th.pause_detecting()  # stops the clock at the moment "end" is pressed

            # 1) Stop the thread FIRST and wait for it (in a worker thread, so the
            #    event loop keeps serving other clients while we wait).
            await asyncio.to_thread(th.stop)

            # 2) Only now is it safe to read interval_results / class_durations:
            #    the camera thread is no longer writing to them.
            if th.is_alive():
                print(f"⚠️ Cam {cid} did not stop in time; partial data not saved to avoid a race")
            else:
                if len(th.interval_results) > 0:
                    print(f"💾 Force saving partial data for Cam {cid} ({len(th.interval_results)} items)")
                    th.save_summary()
                # Exact final time, even if the last record was up to a minute ago.
                th.save_final_duration()

            th.reset_state()
            camera_threads.pop(cid, None)

    return {"message": "All camera threads closed"}
