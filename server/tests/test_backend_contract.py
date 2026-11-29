"""Regression and security checks for the API, using no real camera or database.

Run from server/: python -X utf8 -B -m unittest discover -s tests -v
"""

import importlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

TEACHER_A = {"id": "user-a", "email": "a@example.invalid", "teacher_code": "T001", "is_admin": False}
TEACHER_B = {"id": "user-b", "email": "b@example.invalid", "teacher_code": "T002", "is_admin": False}
ADMIN = {"id": "admin-1", "email": "admin@example.invalid", "teacher_code": None, "is_admin": True}


class BackendContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        database = ModuleType("config.bn_supabase")
        database.supabase_client = MagicMock()
        database.supabase_admin = MagicMock()
        database.SUPABASE_URL = "https://example.invalid"
        database.SUPABASE_KEY = "fake-anon-key"
        torch = ModuleType("torch")
        torch.cuda = SimpleNamespace(is_available=lambda: False)
        ultralytics = ModuleType("ultralytics")
        ultralytics.YOLO = MagicMock(side_effect=AssertionError("Do not load real models in these tests"))
        cv2 = ModuleType("cv2")
        cv2.CAP_DSHOW = 700
        cv2.VideoCapture = MagicMock()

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
        cls.summary = importlib.import_module("services.summary_service")
        cls.auth = importlib.import_module("services.auth_service")
        cls.teachers = importlib.import_module("services.teacher_service")
        cls.stream = importlib.import_module("routes.camera.websocket")
        cls.core = importlib.import_module("core.camera_thread")
        cls.json_buffer = importlib.import_module("utils.json_buffer")
        auth_utils = importlib.import_module("utils.auth")
        cls.verify_token = staticmethod(auth_utils.verify_token)
        cls.camera_actor = staticmethod(auth_utils.camera_actor)
        cls.required_admin = staticmethod(auth_utils.required_admin)
        cls.database = database
        cls.cv2 = cv2

    def setUp(self):
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.camera.camera_threads.clear()
        self.camera.available_cameras.clear()
        self.app.dependency_overrides.clear()
        self.addCleanup(self.app.dependency_overrides.clear)
        self.database.supabase_client.reset_mock(return_value=True, side_effect=True)
        self.database.supabase_admin.reset_mock(return_value=True, side_effect=True)
        # reset_mock(return_value=True) ล้างค่า __bool__ ด้วย ทำให้ `if not supabase_admin` พัง
        self.database.supabase_admin.__bool__.return_value = True

    def act_as(self, actor):
        self.app.dependency_overrides[self.verify_token] = lambda: {"id": actor["id"], "email": actor["email"]}
        self.app.dependency_overrides[self.camera_actor] = lambda: actor

    @staticmethod
    def fake_thread(owner, detecting=True):
        thread = MagicMock()
        thread.teacher_id = owner
        thread.detecting = detecting
        thread.interval_results = []
        thread.is_alive.return_value = True
        return thread

    # ---------------------------------------------------------------- contract

    def test_existing_urls_methods_and_request_shapes(self):
        paths = self.app.openapi()["paths"]
        expected = {
            "/api/camera/list-camera": "post",
            "/api/camera/start-all": "post",
            "/api/camera/stop-all": "post",
            "/api/camera/close-all": "post",
            "/api/camera/summary-to-supabase": "post",
            "/api/auth/login-by-id": "post",
            "/api/auth/logout": "post",
            "/api/admin/create-teacher": "post",
            "/api/admin/teacher/{user_id}": "delete",
        }
        self.assertEqual(set(paths), set(expected))
        for path, method in expected.items():
            self.assertIn(method, paths[path])
        login_body = paths["/api/auth/login-by-id"]["post"]["requestBody"]["content"]
        self.assertIn("application/x-www-form-urlencoded", login_body)
        self.assertEqual(self.client.post("/api/auth/login-by-id", data={}).status_code, 422)

    def test_camera_routes_require_login(self):
        for path in ("list-camera", "start-all", "stop-all", "close-all", "summary-to-supabase"):
            with self.subTest(path=path):
                self.assertEqual(self.client.post(f"/api/camera/{path}").status_code, 401)

    def test_camera_scan_returns_existing_payload_and_releases_handles(self):
        self.act_as(TEACHER_A)
        handles = []
        for camera_id in range(10):
            handle = MagicMock()
            handle.isOpened.return_value = camera_id in (0, 2)
            handles.append(handle)
        with patch.object(self.cv2, "VideoCapture", side_effect=handles):
            response = self.client.post("/api/camera/list-camera")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([cam["id"] for cam in response.json()["cameras"]], [0, 2])
        self.assertEqual(self.camera.available_cameras, [{"id": 0}, {"id": 2}])
        handles[0].release.assert_called_once()
        handles[2].release.assert_called_once()

    def test_start_uses_teacher_from_token_and_shares_state_with_websocket(self):
        self.act_as(TEACHER_A)
        self.camera.available_cameras.append({"id": 0})
        thread = MagicMock()
        with patch.object(self.camera, "CameraThread", return_value=thread) as constructor:
            response = self.client.post("/api/camera/start-all?subject_id=CS101&group=1")
        self.assertEqual(response.json(), {"message": "Started 1 cameras", "started": ["0"]})
        constructor.assert_called_once_with("0", teacher_id="T001", subject_id="CS101", group="1")
        thread.start.assert_called_once()
        self.assertTrue(thread.detecting)
        self.assertIs(self.camera.camera_threads, self.stream.camera_threads)
        self.assertIs(self.camera.camera_threads, self.core.camera_threads)
        self.assertIs(self.stream.camera_threads["0"], thread)

    def test_stop_and_close_keep_existing_partial_summary_sequence(self):
        self.act_as(TEACHER_A)
        thread = self.fake_thread("T001")
        thread.interval_results = ["Looking at the board"]
        self.camera.camera_threads["0"] = thread
        self.assertEqual(self.client.post("/api/camera/stop-all").json(), {"message": "Stopped detection for all cameras"})
        self.assertFalse(thread.detecting)
        response = self.client.post("/api/camera/close-all")
        self.assertEqual(response.json(), {"message": "All camera threads closed"})
        self.assertEqual([call[0] for call in thread.method_calls if call[0] in ("save_summary", "reset_state", "stop")],
                         ["save_summary", "reset_state", "stop"])
        self.assertEqual(self.camera.camera_threads, {})

    # ---------------------------------------------------------------- ownership

    def test_teacher_cannot_stop_close_or_take_another_teachers_camera(self):
        self.act_as(TEACHER_B)
        thread = self.fake_thread("T001")
        self.camera.camera_threads["0"] = thread
        self.camera.available_cameras.append({"id": 0})

        self.client.post("/api/camera/stop-all")
        self.assertTrue(thread.detecting)

        self.client.post("/api/camera/close-all")
        self.assertIn("0", self.camera.camera_threads)
        thread.stop.assert_not_called()

        response = self.client.post("/api/camera/start-all").json()
        self.assertEqual(response["skipped"], ["0"])
        self.assertEqual(thread.teacher_id, "T001")

    def test_admin_can_close_any_camera(self):
        self.act_as(ADMIN)
        self.camera.camera_threads["0"] = self.fake_thread("T001")
        self.client.post("/api/camera/close-all")
        self.assertEqual(self.camera.camera_threads, {})

    def test_summary_upload_only_takes_own_sessions(self):
        self.act_as(TEACHER_B)
        record = {"created_at": "2026-10-16T10:00:00+07:00", "Attention": 1.0, "Non_Attention": 0.0,
                  "class_json": {}, "class_duration": {}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "buffer.json"
            path.write_text(json.dumps({"camera_id": 1, "teacher_id": "T001", "subject_id": "CS", "group": "1",
                                        "session_id": 1, "records": [record]}), encoding="utf-8")
            db = MagicMock()
            with patch.object(self.summary, "supabase_client", db), \
                    patch.object(self.summary, "get_all_pending_files", return_value=[str(path)]):
                response = self.client.post("/api/camera/summary-to-supabase")
            self.assertEqual(response.json()["inserted"], 0)
            db.table.assert_not_called()
            self.assertTrue(path.exists())

    # ---------------------------------------------------------------- websocket

    def test_websocket_rejects_bad_token_and_bad_camera_id(self):
        with patch.object(self.stream, "get_user_from_token", return_value=None):
            with self.assertRaises(WebSocketDisconnect):
                with self.client.websocket_connect("/api/camera/ws/camera/0?token=bad") as ws:
                    ws.receive_text()
        for bad in ("abc", "999", "-1"):
            with self.subTest(camera_id=bad), self.assertRaises(WebSocketDisconnect):
                with self.client.websocket_connect(f"/api/camera/ws/camera/{bad}?token=x") as ws:
                    ws.receive_text()

    def test_websocket_ignores_teacher_id_from_query_string(self):
        thread = MagicMock()
        thread.is_alive.return_value = False  # ปิด loop ทันทีหลังสร้าง
        with patch.object(self.stream, "get_user_from_token", return_value={"id": "user-a", "email": None}), \
                patch.object(self.stream, "get_teacher_code", return_value="T001"), \
                patch.object(self.stream, "is_admin", return_value=False), \
                patch.object(self.stream, "CameraThread", return_value=thread) as constructor:
            with self.client.websocket_connect("/api/camera/ws/camera/0?token=x&teacher_id=EVIL&subject_id=CS&group=1"):
                pass
        constructor.assert_called_once_with("0", teacher_id="T001", subject_id="CS", group="1")

    def test_websocket_blocks_other_teachers_active_camera(self):
        self.camera.camera_threads["0"] = self.fake_thread("T001")
        with patch.object(self.stream, "get_user_from_token", return_value={"id": "user-b", "email": None}), \
                patch.object(self.stream, "get_teacher_code", return_value="T002"), \
                patch.object(self.stream, "is_admin", return_value=False):
            for path in ("/api/camera/ws/camera/0", "/api/camera/ws/camera/summary/0"):
                with self.subTest(path=path), self.assertRaises(WebSocketDisconnect):
                    with self.client.websocket_connect(f"{path}?token=x") as ws:
                        ws.receive_text()

    def test_summary_websocket_closes_for_missing_camera(self):
        with patch.object(self.stream, "get_user_from_token", return_value={"id": "user-a", "email": None}), \
                patch.object(self.stream, "get_teacher_code", return_value="T001"), \
                patch.object(self.stream, "is_admin", return_value=False):
            with self.client.websocket_connect("/api/camera/ws/camera/summary/9?token=x") as websocket:
                with self.assertRaises(WebSocketDisconnect):
                    websocket.receive_json()

    # ---------------------------------------------------------------- buffer files

    def test_buffer_filename_cannot_escape_directory(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(self.json_buffer, "get_json_dir", return_value=directory):
            path = self.json_buffer.get_buffer_file("0", "T001", "../../evil", "..\\..\\x/../y", 1)
        self.assertEqual(os.path.dirname(path), directory)
        self.assertNotIn("..", os.path.basename(path).replace("_", ""))

    # ---------------------------------------------------------------- auth

    def test_login_returns_existing_teacher_fields(self):
        db = self.database.supabase_admin
        teacher = {"id": "user-1", "teacher_id": "T001", "first_name": "Test", "last_name": "Teacher", "major_id": "CS"}
        db.table.return_value.select.return_value.eq.return_value.execute.side_effect = [
            SimpleNamespace(data=[teacher]),               # หา teacher จากรหัส
            SimpleNamespace(data=[]),                      # ไม่ใช่ admin
            SimpleNamespace(data=[teacher]),               # profile อาจารย์
            SimpleNamespace(data=[{"major_name": "Computing"}]),
        ]
        db.auth.admin.get_user_by_id.return_value = SimpleNamespace(user=SimpleNamespace(email="test@example.invalid"))
        session = SimpleNamespace(access_token="fake-access", refresh_token="fake-refresh", user=SimpleNamespace(id="user-1"))
        login_client = MagicMock()
        login_client.auth.sign_in_with_password.return_value = SimpleNamespace(session=session)
        with patch.object(self.auth, "create_client", return_value=login_client):
            response = self.client.post("/api/auth/login-by-id", data={"teacher_id": "T001", "password": "test-password"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "status": "success", "role": "teacher", "teacher_id": "T001",
            "fullname": "Test Teacher", "major": "Computing",
            "access_token": "fake-access", "refresh_token": "fake-refresh",
        })

    def test_login_unknown_auth_user_does_not_reveal_account_exists(self):
        db = self.database.supabase_admin
        db.table.return_value.select.return_value.eq.return_value.execute.return_value = SimpleNamespace(data=[{"id": "user-1"}])
        db.auth.admin.get_user_by_id.return_value = SimpleNamespace(user=None)
        response = self.client.post("/api/auth/login-by-id", data={"teacher_id": "T001", "password": "x"})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], self.auth.INVALID_LOGIN)

    def test_login_failure_hides_internal_error(self):
        self.database.supabase_admin.table.side_effect = RuntimeError("fake database failure")
        response = self.client.post("/api/auth/login-by-id", data={"teacher_id": "T001", "password": "test-password"})
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("fake database failure", response.text)

    # ---------------------------------------------------------------- admin

    def test_admin_routes_require_admin(self):
        self.app.dependency_overrides[self.verify_token] = lambda: {"id": "user-a", "email": None}
        self.database.supabase_admin.table.return_value.select.return_value.eq.return_value.execute.return_value = SimpleNamespace(data=[])
        self.assertEqual(self.client.post("/api/admin/create-teacher", json={}).status_code, 403)
        self.assertEqual(
            self.client.delete("/api/admin/teacher/00000000-0000-0000-0000-000000000001").status_code, 403)

    def test_create_teacher_preserves_profile_mapping(self):
        self.app.dependency_overrides[self.required_admin] = lambda: ADMIN
        db = self.database.supabase_admin
        db.auth.admin.create_user.return_value = SimpleNamespace(user=SimpleNamespace(id="new-user"))
        db.table.return_value.insert.return_value.execute.return_value = SimpleNamespace(data=[{"id": "new-user"}])
        response = self.client.post("/api/admin/create-teacher", json={
            "email": "test@example.invalid", "password": "test-password", "teacher_id": "T001",
            "fullname": "Test Teacher Name", "major_id": "CS",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "success", "detail": "เพิ่มอาจารย์เสร็จสิ้น"})
        db.table.return_value.insert.assert_called_once_with({
            "id": "new-user", "teacher_id": "T001", "first_name": "Test",
            "last_name": "Teacher Name", "major_id": "CS",
        })

    def test_create_teacher_hides_internal_error(self):
        self.app.dependency_overrides[self.required_admin] = lambda: ADMIN
        self.database.supabase_admin.auth.admin.create_user.side_effect = RuntimeError("secret internal detail")
        response = self.client.post("/api/admin/create-teacher", json={
            "email": "test@example.invalid", "password": "test-password", "teacher_id": "T001",
            "fullname": "Test", "major_id": "CS",
        })
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("secret internal detail", response.text)

    def test_delete_teacher_removes_row_and_auth_user(self):
        self.app.dependency_overrides[self.required_admin] = lambda: ADMIN
        db = self.database.supabase_admin
        user_id = "00000000-0000-0000-0000-000000000001"
        response = self.client.delete(f"/api/admin/teacher/{user_id}")
        self.assertEqual(response.status_code, 200)
        db.table.return_value.delete.return_value.eq.assert_called_once_with("id", user_id)
        db.auth.admin.delete_user.assert_called_once_with(user_id)

    def test_delete_teacher_with_schedule_returns_conflict(self):
        self.app.dependency_overrides[self.required_admin] = lambda: ADMIN
        db = self.database.supabase_admin
        db.table.return_value.delete.return_value.eq.return_value.execute.side_effect = RuntimeError("code 23503 fk")
        response = self.client.delete("/api/admin/teacher/00000000-0000-0000-0000-000000000001")
        self.assertEqual(response.status_code, 409)
        db.auth.admin.delete_user.assert_not_called()

    # ---------------------------------------------------------------- summary math

    def test_upload_preserves_rows_and_only_removes_completed_buffer(self):
        self.act_as(TEACHER_A)
        data = {
            "camera_id": 1, "teacher_id": "T001", "subject_id": " CS101 ", "group": "1", "session_id": 123,
            "records": [{"created_at": "2026-10-16T10:00:00+07:00", "Attention": 0.75, "Non_Attention": 0.25,
                         "class_json": {"Looking at the board": 0.75, "Using Phone": 0.25},
                         "class_duration": {"Looking at the board": 45.0, "Using Phone": 15.0}}],
        }
        for fails in (False, True):
            with self.subTest(summary_insert_fails=fails), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "buffer.json"
                path.write_text(json.dumps(data), encoding="utf-8")
                db = MagicMock()
                logs, summaries = MagicMock(), MagicMock()
                db.table.side_effect = lambda name: logs if name == "camera_logs" else summaries
                if fails:
                    summaries.insert.return_value.execute.side_effect = RuntimeError("fake summary failure")
                with patch.object(self.summary, "supabase_client", db), patch.object(self.summary, "get_all_pending_files", return_value=[str(path)]):
                    response = self.client.post("/api/camera/summary-to-supabase")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["inserted"], 1)
                self.assertEqual(path.exists(), fails)
                self.assertEqual(logs.insert.call_args.args[0][0]["subject_id"], "CS101")
                daily = summaries.insert.call_args.args[0]
                self.assertEqual(daily["session_id"], 123)
                self.assertEqual(daily["avg_attention"], 0.75)
                self.assertEqual(daily["class_duration_summary"], data["records"][0]["class_duration"])

    def test_summary_math_keeps_current_record_average(self):
        records = [
            {"created_at": "2026-10-16T10:00:00+07:00", "Attention": 1.0, "class_duration": {"board": 60}},
            {"created_at": "2026-10-16T10:00:06+07:00", "Attention": 0.0, "class_duration": {"phone": 6}},
        ]
        date, attention, _, _, durations = self.summary._calculate_summary(records, 2)
        self.assertEqual(date, "2026-10-16")
        self.assertEqual(attention, 0.5)
        self.assertEqual(durations, {"board": 60.0, "phone": 6.0})


if __name__ == "__main__":
    unittest.main()
