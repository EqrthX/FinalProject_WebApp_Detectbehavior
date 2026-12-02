"""Security, race-condition and traffic tests for the camera API and video stream.

No real camera, model or database is used.
Run from server/:  python -X utf8 -B -m unittest tests.test_streaming -v
"""

import asyncio
import importlib
import os
import sys
import threading
import time
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

PROJECT_PACKAGES = ("main", "routes", "services", "core", "utils", "config", "schemas")


class FakeNumber:
    """Stands in for a one-value tensor from YOLO (supports int(), float(), .item())."""

    def __init__(self, value):
        self.value = value

    def __int__(self):
        return int(self.value)

    def __float__(self):
        return float(self.value)

    def item(self):
        return self.value


class FakeStreamThread:
    """A camera thread that is 'running' and already holds one encoded frame."""

    def __init__(self, camera_id, teacher_id=None, subject_id=None, group=None):
        self.camera_id = camera_id
        self.teacher_id = teacher_id
        self.subject_id = subject_id
        self.group = group
        self.lock = threading.Lock()
        self.jpeg_buffer = b"frame-1"
        self.frame_seq = 1
        self.loop = None
        self.detecting = False
        self.started = False

    def start(self):
        self.started = True

    def is_alive(self):
        return True

    def set_frame(self, data):
        with self.lock:
            self.jpeg_buffer = data
            self.frame_seq += 1


class StreamingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Forget any project modules another test file imported with different stubs.
        for name in list(sys.modules):
            if name.split(".")[0] in PROJECT_PACKAGES:
                del sys.modules[name]

        database = ModuleType("config.bn_supabase")
        database.SUPABASE_URL = "http://supabase.invalid"
        database.SUPABASE_KEY = "fake-anon-key"
        database.supabase_client = MagicMock()
        database.supabase_admin = MagicMock()
        torch = ModuleType("torch")
        torch.cuda = SimpleNamespace(is_available=lambda: False)
        ultralytics = ModuleType("ultralytics")
        ultralytics.YOLO = MagicMock(side_effect=AssertionError("Do not load real models in tests"))
        cv2 = MagicMock(name="cv2")

        cls.modules = patch.dict(sys.modules, {
            "config.bn_supabase": database,
            "torch": torch,
            "ultralytics": ultralytics,
            "cv2": cv2,
        })
        cls.modules.start()
        cls.addClassCleanup(cls.modules.stop)
        cls.app = importlib.import_module("main").app
        cls.camera = importlib.import_module("services.camera_service")
        cls.stream = importlib.import_module("routes.camera.websocket")
        cls.core = importlib.import_module("core.camera_thread")
        cls.buffer = importlib.import_module("utils.json_buffer")
        cls.verify_token = staticmethod(importlib.import_module("utils.auth").verify_token)
        cls.database = database
        cls.cv2 = cv2

    def setUp(self):
        self.client = TestClient(self.app, raise_server_exceptions=False)
        self.addCleanup(self.client.close)
        self.camera.camera_threads.clear()
        self.camera.available_cameras.clear()
        self.app.dependency_overrides.clear()
        self.addCleanup(self.app.dependency_overrides.clear)
        self.database.supabase_client.reset_mock(return_value=True, side_effect=True)
        self.database.supabase_admin.reset_mock(return_value=True, side_effect=True)
        self.cv2.reset_mock(return_value=True, side_effect=True)

        self.loop_thread_ids = []

        async def logged_in_user():
            # Async dependencies run on the event-loop thread, so this records its id.
            self.loop_thread_ids.append(threading.get_ident())
            return {"id": "user-1", "email": "teacher@example.invalid"}

        self.app.dependency_overrides[self.verify_token] = logged_in_user

    # ---------- helpers ----------

    def accept_token(self, teacher_code="T001"):
        """'good-token' belongs to user-1, whose teacher code is teacher_code."""
        admin = self.database.supabase_admin

        def get_user(token):
            if token != "good-token":
                raise ValueError("invalid token")
            return SimpleNamespace(user=SimpleNamespace(id="user-1"))

        admin.auth.get_user.side_effect = get_user
        admin.table.return_value.select.return_value.eq.return_value.execute.return_value = (
            SimpleNamespace(data=[{"teacher_id": teacher_code}])
        )

    def assert_closed_with_policy_violation(self, url, first_message):
        with self.assertRaises(WebSocketDisconnect) as caught:
            with self.client.websocket_connect(url) as ws:
                ws.send_json(first_message)
                ws.receive_bytes()
        self.assertEqual(caught.exception.code, 1008)

    # ---------- REST: camera control ----------

    def test_camera_control_routes_work_for_logged_in_user(self):
        for path in ("list-camera", "stop-all", "close-all"):
            with self.subTest(path=path):
                response = self.client.post(f"/api/camera/{path}")
                self.assertEqual(response.status_code, 200, response.text)

    def test_camera_scan_runs_off_the_event_loop(self):
        scan_thread_ids = []

        def open_device(*args):
            scan_thread_ids.append(threading.get_ident())
            handle = MagicMock()
            handle.isOpened.return_value = False
            return handle

        self.cv2.VideoCapture.side_effect = open_device
        self.client.post("/api/camera/list-camera")
        self.assertTrue(scan_thread_ids)
        self.assertNotIn(self.loop_thread_ids[0], scan_thread_ids)

    def test_close_all_waits_for_thread_off_the_event_loop(self):
        stop_thread_ids = []
        thread = MagicMock()
        thread.is_alive.return_value = False
        thread.interval_results = []
        thread.stop.side_effect = lambda: stop_thread_ids.append(threading.get_ident())
        self.camera.camera_threads["0"] = thread

        self.client.post("/api/camera/close-all")
        self.assertEqual(len(stop_thread_ids), 1)
        self.assertNotEqual(stop_thread_ids[0], self.loop_thread_ids[0])

    def test_close_all_stops_thread_before_saving_partial_summary(self):
        thread = MagicMock()
        thread.is_alive.return_value = False
        thread.interval_results = ["Looking at the board"]
        self.camera.camera_threads["0"] = thread

        response = self.client.post("/api/camera/close-all")
        self.assertEqual(response.status_code, 200, response.text)
        order = [c[0] for c in thread.mock_calls if c[0] in ("stop", "save_summary", "reset_state")]
        self.assertEqual(order, ["stop", "save_summary", "reset_state"])
        self.assertEqual(self.camera.camera_threads, {})

    def test_start_all_rejects_unsafe_group_name(self):
        response = self.client.post("/api/camera/start-all?subject_id=CS101&group=../../x")
        self.assertEqual(response.status_code, 422)

    # ---------- file buffer ----------

    def test_buffer_file_stays_inside_jsonlogs_for_malicious_names(self):
        path = self.buffer.get_buffer_file("0", "T001", "../../CS101", "../../../evil", 1)
        self.assertEqual(
            os.path.dirname(os.path.realpath(path)),
            os.path.realpath(self.buffer.get_json_dir()),
        )

    # ---------- WebSocket: video stream ----------

    def test_stream_authenticates_with_first_message_not_url(self):
        self.accept_token()
        with patch.object(self.stream, "CameraThread", FakeStreamThread):
            with self.client.websocket_connect("/api/camera/ws/camera/0?subject_id=CS101&group=1") as ws:
                ws.send_json({"token": "good-token"})
                self.assertEqual(ws.receive_bytes(), b"frame-1")

    def test_stream_rejects_bad_token(self):
        self.accept_token()
        with patch.object(self.stream, "CameraThread", FakeStreamThread):
            self.assert_closed_with_policy_violation("/api/camera/ws/camera/0", {"token": "stolen"})

    def test_stream_takes_teacher_from_token_not_url(self):
        self.accept_token(teacher_code="T001")
        with patch.object(self.stream, "CameraThread", FakeStreamThread):
            with self.client.websocket_connect(
                "/api/camera/ws/camera/0?teacher_id=SPOOFED&subject_id=CS101&group=1"
            ) as ws:
                ws.send_json({"token": "good-token"})
                ws.receive_bytes()
        self.assertEqual(self.camera.camera_threads["0"].teacher_id, "T001")

    def test_stream_rejects_non_numeric_camera_id(self):
        self.accept_token()
        with patch.object(self.stream, "CameraThread", FakeStreamThread):
            # The URL token is only there so the OLD code gets past its auth check;
            # the new code ignores it. Either way this must be rejected by the id check.
            self.assert_closed_with_policy_violation(
                "/api/camera/ws/camera/abc?token=good-token", {"token": "good-token"}
            )

    def test_stream_rejects_camera_owned_by_another_teacher(self):
        self.accept_token(teacher_code="T001")
        self.camera.camera_threads["0"] = FakeStreamThread("0", teacher_id="T999")
        # URL token only lets the OLD code past its auth check (see above).
        self.assert_closed_with_policy_violation(
            "/api/camera/ws/camera/0?token=good-token", {"token": "good-token"}
        )

    def test_stream_sends_each_frame_once(self):
        self.accept_token()
        thread = FakeStreamThread("0", teacher_id="T001")
        self.camera.camera_threads["0"] = thread
        with self.client.websocket_connect("/api/camera/ws/camera/0") as ws:
            ws.send_json({"token": "good-token"})
            self.assertEqual(ws.receive_bytes(), b"frame-1")
            time.sleep(0.2)  # old code re-sent frame-1 every 40 ms during this wait
            thread.set_frame(b"frame-2")
            self.assertEqual(ws.receive_bytes(), b"frame-2")

    # ---------- summary fan-out ----------

    def test_summary_reaches_every_subscriber(self):
        thread = self.core.CameraThread("0", teacher_id="T001")
        payload = {"type": "realtime", "total_duration_sec": 5}

        async def scenario():
            thread.loop = asyncio.get_running_loop()
            first, second = thread.subscribe(), thread.subscribe()
            thread.publish_summary(payload)
            return await asyncio.wait_for(first.get(), 1), await asyncio.wait_for(second.get(), 1)

        self.assertEqual(asyncio.run(scenario()), (payload, payload))

    def test_summary_socket_receives_published_payload(self):
        self.accept_token()
        thread = self.core.CameraThread("0", teacher_id="T001")
        self.camera.camera_threads["0"] = thread
        payload = {"type": "summary", "CameraId": 1, "Time": "10:00:00"}
        with self.client.websocket_connect("/api/camera/ws/camera/summary/0") as ws:
            ws.send_json({"token": "good-token"})
            deadline = time.time() + 2
            while not thread.subscribers and time.time() < deadline:
                time.sleep(0.01)
            thread.publish_summary(payload)
            self.assertEqual(ws.receive_json(), payload)

    # ---------- camera thread: drawing and encoding ----------

    def run_camera_for_frames(self, frame_count):
        """Run CameraThread.run() over fake frames with one detected student."""
        frames = [MagicMock(name=f"frame-{i}") for i in range(frame_count)]
        cap = MagicMock()
        cap.read.side_effect = [(True, f) for f in frames] + [(False, None)]

        box = SimpleNamespace(
            cls=FakeNumber(0), conf=FakeNumber(0.9), id=FakeNumber(7), xyxy=[[10, 20, 110, 220]],
        )
        result = SimpleNamespace(boxes=[box])
        model = MagicMock()
        model.names = {0: "Looking at the board"}
        model.track.return_value = [result]

        encoded = MagicMock()
        encoded.tobytes.return_value = b"jpeg"
        self.cv2.imencode.return_value = (True, encoded)
        self.cv2.getTextSize.return_value = ((50, 10), 0)

        thread = self.core.CameraThread("0", teacher_id="T001")
        thread.detecting = True

        def open_camera():
            thread.cap = cap
            return True

        thread.open_camera = open_camera
        with patch.object(self.core, "YOLO", return_value=model):
            thread.run()
        return frames

    def test_frames_between_detections_keep_the_boxes(self):
        frames = self.run_camera_for_frames(5)  # YOLO runs on frame 3; frames 4 and 5 are skipped
        self.assertEqual(self.cv2.imencode.call_count, 5)
        drawn_on = {id(c.args[0]) for c in self.cv2.rectangle.call_args_list}
        last_two_encoded = [c.args[1] for c in self.cv2.imencode.call_args_list[-2:]]
        for image in last_two_encoded:
            self.assertIn(id(image), drawn_on, "frame was streamed without detection boxes")
        self.assertNotIn(id(frames[3]), {id(c.args[1]) for c in self.cv2.imencode.call_args_list})

    def test_frames_are_encoded_at_reduced_jpeg_quality(self):
        self.run_camera_for_frames(1)
        args = self.cv2.imencode.call_args.args
        self.assertEqual(args[2], [self.cv2.IMWRITE_JPEG_QUALITY, 70])


if __name__ == "__main__":
    unittest.main()
