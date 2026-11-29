import base64
import asyncio
import re

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status
from starlette.concurrency import run_in_threadpool

from core.camera_thread import CameraThread, camera_threads
from services.camera_service import MAX_CAMERA_INDEX, can_control
from utils.auth import get_teacher_code, get_user_from_token, is_admin

router = APIRouter()

_CAMERA_ID = re.compile(r"^\d{1,2}$")


def _valid_camera_id(camera_id: str) -> bool:
    return bool(_CAMERA_ID.match(camera_id)) and int(camera_id) < MAX_CAMERA_INDEX


async def authenticate_ws(token: str | None) -> dict | None:
    """ตรวจ token แล้วคืนข้อมูลผู้ใช้ พร้อมรหัสอาจารย์ที่ผูกกับบัญชีนั้นจริง ๆ."""

    def _lookup():
        user = get_user_from_token(token)
        if not user:
            return None
        return {
            **user,
            "teacher_code": get_teacher_code(user["id"]),
            "is_admin": is_admin(user["id"]),
        }

    try:
        return await run_in_threadpool(_lookup)
    except Exception:
        return None


# WebSocket สำหรับสตรีมภาพสดจากกล้อง
@router.websocket("/ws/camera/{camera_id}")
async def ws_camera(websocket: WebSocket, camera_id: str):
    if not _valid_camera_id(camera_id):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    actor = await authenticate_ws(websocket.query_params.get("token"))
    if not actor:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    # ใช้รหัสอาจารย์จาก token เสมอ ไม่เชื่อค่า teacher_id ที่ส่งมาใน URL
    teacher_id = actor["teacher_code"]
    subject_id = websocket.query_params.get("subject_id")
    group = websocket.query_params.get("group")

    existing = camera_threads.get(camera_id)
    if existing and existing.is_alive() and existing.detecting and not can_control(existing, actor):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()
    loop = asyncio.get_running_loop()

    if camera_id not in camera_threads or not camera_threads[camera_id].is_alive():
        th = CameraThread(camera_id, teacher_id=teacher_id, subject_id=subject_id, group=group)
        th.loop = loop
        th.summary_ready_event = asyncio.Event()
        th.detecting = False
        th.start()

        camera_threads[camera_id] = th
    else:
        th = camera_threads[camera_id]
        if teacher_id:
            th.teacher_id = teacher_id
        if subject_id:
            th.subject_id = subject_id

    th = camera_threads[camera_id]
    th.loop = loop

    try:
        while True:
            # เช็คว่า thread กล้องตายยัง
            if not th.is_alive():
                print(f"⚠️ Thread กล้อง {camera_id} ตายแล้ว ปิด WebSocket")
                break

            with th.lock:
                frame = th.jpeg_buffer

            if frame:
                await websocket.send_text(base64.b64encode(frame).decode())

            await asyncio.sleep(0.04)

    except WebSocketDisconnect:
        print(f"🔌 WS camera disconnected: {camera_id}")
    finally:
        try:
            await websocket.close()
        except Exception:
            pass

# WebSocket สำหรับส่งข้อมูลสรุป (Summary) แบบ Real-time
@router.websocket("/ws/camera/summary/{camera_id}")
async def ws_summary(websocket: WebSocket, camera_id: str):
    if not _valid_camera_id(camera_id):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    actor = await authenticate_ws(websocket.query_params.get("token"))
    if not actor:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    th = camera_threads.get(camera_id)
    if th and not can_control(th, actor):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()

    if not th:
        await websocket.close()
        return

    th.loop = asyncio.get_running_loop()

    if th.summary_ready_event is None:
        th.summary_ready_event = asyncio.Event()

    try:
        while True:
            await th.summary_ready_event.wait()
            th.summary_ready_event.clear()

            with th.lock:
                payload = th.latest_summary.copy()

            if payload:
                await websocket.send_json(payload)

    except WebSocketDisconnect:
        print(f"🔌 WS summary disconnected: {camera_id}")
    finally:
        try:
            await websocket.close()
        except Exception:
            pass
