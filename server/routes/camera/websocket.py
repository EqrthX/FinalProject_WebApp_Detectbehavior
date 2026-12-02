"""WebSockets for live video (binary JPEG frames) and live summaries (JSON).

Protocol for both sockets:
  1. Browser connects (no token in the URL: URLs end up in server logs).
  2. Browser sends its first message: {"token": "<supabase access token>"}.
  3. Server checks the token, finds the teacher, checks the camera, then streams.
  Any failed check closes the socket with code 1008 (policy violation).
"""

import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status

from config.bn_supabase import supabase_admin
from core.camera_thread import CameraThread, camera_threads
from utils.validation import is_safe_name, is_valid_camera_id

router = APIRouter()

AUTH_TIMEOUT_SECONDS = 5   # how long we wait for the {"token": ...} message
FRAME_POLL_SECONDS = 0.03  # how often we look for a new frame (~33 checks/s)


def _lookup_teacher_code(token: str) -> str | None:
    """Blocking network calls to Supabase; run with asyncio.to_thread."""
    try:
        user = supabase_admin.auth.get_user(token).user
        if not user or not user.id:
            return None
        rows = supabase_admin.table("teacher").select("teacher_id").eq("id", user.id).execute().data
        return rows[0]["teacher_id"] if rows else None
    except Exception:
        return None


async def _authenticate(websocket: WebSocket) -> str | None:
    """Read the first message and return the teacher code, or None if not allowed."""
    try:
        message = await asyncio.wait_for(websocket.receive_json(), AUTH_TIMEOUT_SECONDS)
    except Exception:
        return None
    token = message.get("token") if isinstance(message, dict) else None
    if not isinstance(token, str) or not token:
        return None
    return await asyncio.to_thread(_lookup_teacher_code, token)


async def _reject(websocket: WebSocket) -> None:
    await websocket.close(code=status.WS_1008_POLICY_VIOLATION)


def _owned_by_someone_else(th, teacher_code: str) -> bool:
    return bool(th.teacher_id) and th.teacher_id != teacher_code


# WebSocket สำหรับสตรีมภาพสดจากกล้อง
@router.websocket("/ws/camera/{camera_id}")
async def ws_camera(websocket: WebSocket, camera_id: str):
    await websocket.accept()

    teacher_code = await _authenticate(websocket)
    subject_id = websocket.query_params.get("subject_id")
    group = websocket.query_params.get("group")
    if (
        not teacher_code
        or not is_valid_camera_id(camera_id)
        or (subject_id is not None and not is_safe_name(subject_id))
        or (group is not None and not is_safe_name(group))
    ):
        await _reject(websocket)
        return

    loop = asyncio.get_running_loop()

    # No "await" between reading and writing camera_threads below, so two
    # connections can't both decide "no thread yet" and open the camera twice.
    th = camera_threads.get(camera_id)
    if th is not None and th.is_alive():
        if _owned_by_someone_else(th, teacher_code):
            await _reject(websocket)
            return
        th.teacher_id = teacher_code
        if subject_id:
            th.subject_id = subject_id
        if group:
            th.group = group
    else:
        th = CameraThread(camera_id, teacher_id=teacher_code, subject_id=subject_id, group=group)
        th.loop = loop
        th.detecting = False
        th.start()
        camera_threads[camera_id] = th

    th.loop = loop
    last_sent_seq = None

    try:
        while th.is_alive():
            with th.lock:
                seq, frame = th.frame_seq, th.jpeg_buffer

            # Send only NEW frames, as raw bytes. Base64 text was 33% bigger,
            # and the old loop re-sent the same frame 25 times a second.
            if frame and seq != last_sent_seq:
                await websocket.send_bytes(frame)
                last_sent_seq = seq

            await asyncio.sleep(FRAME_POLL_SECONDS)
        print(f"⚠️ Thread กล้อง {camera_id} ตายแล้ว ปิด WebSocket")

    except WebSocketDisconnect:
        print(f"🔌 WS camera disconnected: {camera_id}")
    except Exception as e:
        print(f"WS camera {camera_id} send error: {e}")
    finally:
        try:
            await websocket.close()
        except Exception:
            pass


async def _wait_for_disconnect(websocket: WebSocket) -> None:
    """Finishes when the browser closes the socket (we ignore anything it sends)."""
    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return
    except Exception:
        return


# WebSocket สำหรับส่งข้อมูลสรุป (Summary) แบบ Real-time
@router.websocket("/ws/camera/summary/{camera_id}")
async def ws_summary(websocket: WebSocket, camera_id: str):
    await websocket.accept()

    teacher_code = await _authenticate(websocket)
    if not teacher_code or not is_valid_camera_id(camera_id):
        await _reject(websocket)
        return

    th = camera_threads.get(camera_id)
    if not th:
        await websocket.close()
        return
    if _owned_by_someone_else(th, teacher_code):
        await _reject(websocket)
        return

    th.loop = asyncio.get_running_loop()
    queue = th.subscribe()
    disconnected = asyncio.create_task(_wait_for_disconnect(websocket))

    try:
        while True:
            # Wait for EITHER a new summary OR the browser leaving. Waiting only on
            # the queue would leave this coroutine stuck forever after the browser
            # closes while no summaries are coming (detection stopped).
            next_payload = asyncio.create_task(queue.get())
            done, _ = await asyncio.wait(
                {next_payload, disconnected}, return_when=asyncio.FIRST_COMPLETED
            )
            if disconnected in done:
                next_payload.cancel()
                break
            await websocket.send_json(next_payload.result())

    except WebSocketDisconnect:
        print(f"🔌 WS summary disconnected: {camera_id}")
    except Exception as e:
        print(f"WS summary {camera_id} send error: {e}")
    finally:
        th.unsubscribe(queue)
        disconnected.cancel()
        try:
            await websocket.close()
        except Exception:
            pass
