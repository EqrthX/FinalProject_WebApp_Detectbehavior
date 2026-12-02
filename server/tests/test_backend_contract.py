"""Regression checks for the existing API, using no real camera or database.

Run from server/: python -X utf8 -B -m unittest discover -s tests -v
"""

import importlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from postgrest.exceptions import APIError
from supabase_auth.errors import AuthApiError
from starlette.websockets import WebSocketDisconnect


class BackendContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        database = ModuleType("config.bn_supabase")
        database.supabase_client = MagicMock()
        database.supabase_admin = MagicMock()
        database.SUPABASE_URL = "http://supabase.test"
        database.SUPABASE_KEY = "test-anon-key"
        torch = ModuleType("torch")
        torch.cuda = SimpleNamespace(is_available=lambda: False)
        ultralytics = ModuleType("ultralytics")
        ultralytics.YOLO = MagicMock(side_effect=AssertionError("Do not load real models in these tests"))
        cv2 = ModuleType("cv2")
        cv2.CAP_DSHOW = 700
        cv2.CAP_MSMF = 1400
        cv2.CAP_ANY = 0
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
        cls.verify_token = staticmethod(importlib.import_module("utils.auth").verify_token)
        cls.database = database
        cls.cv2 = cv2
        cls.required_admin = staticmethod(importlib.import_module("utils.auth").required_admin)

    def setUp(self):
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.camera.camera_threads.clear()
        self.camera.available_cameras.clear()
        self.app.dependency_overrides.clear()
        self.addCleanup(self.app.dependency_overrides.clear)
        # Every endpoint now needs a login; act as a logged-in admin by default.
        self.app.dependency_overrides[self.verify_token] = lambda: {"id": "user-1", "email": "t@example.invalid"}
        self.app.dependency_overrides[self.required_admin] = lambda: {"id": "admin-1", "email": "a@example.invalid"}
        self.core.camera_backends.clear()
        self.database.supabase_client.reset_mock(return_value=True, side_effect=True)
        self.database.supabase_admin.reset_mock(return_value=True, side_effect=True)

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
            "/api/admin/teachers/{user_id}": "delete",
            "/health": "get",
        }
        self.assertEqual(set(paths), set(expected))
        for path, method in expected.items():
            self.assertIn(method, paths[path])
        login_body = paths["/api/auth/login-by-id"]["post"]["requestBody"]["content"]
        self.assertIn("application/x-www-form-urlencoded", login_body)
        self.assertEqual(self.client.post("/api/auth/login-by-id", data={}).status_code, 422)
        self.assertEqual(self.client.post("/api/admin/create-teacher", json={}).status_code, 422)
        # Bad subject/group names are rejected before any code runs.
        self.assertEqual(self.client.post("/api/camera/start-all?group=../x").status_code, 422)

    def test_camera_scan_returns_existing_payload_and_releases_handles(self):
        handles = []

        def open_device(index, backend):
            handle = MagicMock()
            # camera 0 works with DirectShow; camera 2 only with Media Foundation
            handle.isOpened.return_value = (index, backend) in ((0, 700), (2, 1400))
            handles.append(handle)
            return handle

        with patch.object(self.cv2, "VideoCapture", side_effect=open_device):
            response = self.client.post("/api/camera/list-camera")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([cam["id"] for cam in response.json()["cameras"]], [0, 2])
        self.assertEqual(self.camera.available_cameras, [{"id": 0}, {"id": 2}])
        self.assertEqual(self.core.camera_backends, {0: 700, 2: 1400})
        for handle in handles:  # every probe handle is released
            handle.release.assert_called_once()

    def test_start_passes_session_data_and_shares_state_with_websocket(self):
        self.app.dependency_overrides[self.verify_token] = lambda: {"id": "user-1"}
        self.database.supabase_client.table.return_value.select.return_value.eq.return_value.execute.return_value = SimpleNamespace(data=[{"teacher_id": "teacher-1"}])
        self.camera.available_cameras.append({"id": 0})
        thread = MagicMock()
        with patch.object(self.camera, "CameraThread", return_value=thread) as constructor:
            response = self.client.post("/api/camera/start-all?subject_id=CS101&group=1")
        self.assertEqual(response.json(), {"message": "Started 1 cameras", "started": ["0"]})
        constructor.assert_called_once_with("0", teacher_id="teacher-1", subject_id="CS101", group="1")
        thread.start.assert_called_once()
        self.assertTrue(thread.detecting)
        self.assertIs(self.camera.camera_threads, self.stream.camera_threads)
        self.assertIs(self.camera.camera_threads, self.core.camera_threads)
        self.assertIs(self.stream.camera_threads["0"], thread)

    def test_stop_and_close_keep_existing_partial_summary_sequence(self):
        thread = MagicMock()
        thread.interval_results = ["Looking at the board"]
        thread.is_alive.return_value = False
        self.camera.camera_threads["0"] = thread
        self.assertEqual(self.client.post("/api/camera/stop-all").json(), {"message": "Stopped detection for all cameras"})
        thread.pause_detecting.assert_called_once()  # stop = pause the clock, not reset it
        thread.reset_mock()
        response = self.client.post("/api/camera/close-all")
        self.assertEqual(response.json(), {"message": "All camera threads closed"})
        calls = [call[0] for call in thread.mock_calls if call[0] != "is_alive"]
        self.assertEqual(calls, ["pause_detecting", "stop", "save_summary", "save_final_duration", "reset_state"])
        self.assertEqual(self.camera.camera_threads, {})

    def test_login_returns_existing_teacher_fields(self):
        db = self.database.supabase_admin
        teacher = {"id": "user-1", "teacher_id": "T001", "first_name": "Test", "last_name": "Teacher", "major_id": "CS"}
        db.table.return_value.select.return_value.eq.return_value.execute.side_effect = [
            SimpleNamespace(data=[teacher]),                     # teacher by teacher_id
            SimpleNamespace(data=[]),                            # not an admin
            SimpleNamespace(data=[teacher]),                     # teacher by user id
            SimpleNamespace(data=[{"major_name": "Computing"}]),
        ]
        db.auth.admin.get_user_by_id.return_value = SimpleNamespace(user=SimpleNamespace(email="test@example.invalid"))
        sign_in = MagicMock()
        sign_in.auth.sign_in_with_password.return_value = SimpleNamespace(session=SimpleNamespace(
            access_token="fake-access", refresh_token="fake-refresh", user=SimpleNamespace(id="user-1")))
        with patch.object(self.auth, "create_client", return_value=sign_in):
            response = self.client.post("/api/auth/login-by-id", data={"teacher_id": "T001", "password": "test-password"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "status": "success", "role": "teacher", "teacher_id": "T001",
            "fullname": "Test Teacher", "major": "Computing",
            "access_token": "fake-access", "refresh_token": "fake-refresh",
        })

    def test_login_failure_keeps_existing_error(self):
        db = self.database.supabase_admin
        db.table.return_value.select.return_value.eq.return_value.execute.return_value = SimpleNamespace(data=[])
        sign_in = MagicMock()
        sign_in.auth.sign_in_with_password.side_effect = AuthApiError("bad", 400, "invalid_credentials")
        with patch.object(self.auth, "create_client", return_value=sign_in):
            response = self.client.post("/api/auth/login-by-id", data={"teacher_id": "x@example.invalid", "password": "wrong"})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "รหัสประจำตัว / อีเมล หรือรหัสผ่านไม่ถูกต้อง")

    def test_create_teacher_preserves_profile_mapping(self):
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

    def test_delete_teacher_removes_profile_and_login_account(self):
        db = self.database.supabase_admin
        user_id = "11111111-2222-3333-4444-555555555555"
        response = self.client.delete(f"/api/admin/teachers/{user_id}")
        self.assertEqual(response.status_code, 200)
        db.table.assert_called_with("teacher")
        db.table.return_value.delete.return_value.eq.assert_called_once_with("id", user_id)
        db.auth.admin.delete_user.assert_called_once_with(user_id)

    def test_delete_teacher_with_schedules_returns_409_and_keeps_account(self):
        db = self.database.supabase_admin
        db.table.return_value.delete.return_value.eq.return_value.execute.side_effect = APIError(
            {"message": "fk", "code": "23503"})
        response = self.client.delete("/api/admin/teachers/11111111-2222-3333-4444-555555555555")
        self.assertEqual(response.status_code, 409)
        db.auth.admin.delete_user.assert_not_called()

    def test_delete_teacher_needs_admin_and_a_real_id(self):
        self.assertEqual(self.client.delete("/api/admin/teachers/not-a-uuid").status_code, 422)
        del self.app.dependency_overrides[self.required_admin]
        self.database.supabase_admin.table.return_value.select.return_value.eq.return_value.execute.return_value = SimpleNamespace(data=[])
        response = self.client.delete("/api/admin/teachers/11111111-2222-3333-4444-555555555555")
        self.assertEqual(response.status_code, 403)

    def test_upload_skips_session_that_is_still_recording(self):
        data = {"camera_id": 1, "teacher_id": "T001", "subject_id": "CS101", "group": "1", "session_id": 777,
                "records": [{"created_at": "2026-10-16T10:00:00+07:00", "Attention": 1.0, "Non_Attention": 0.0,
                             "class_json": {}, "class_duration": {}}]}
        live = MagicMock()
        live.is_alive.return_value = True
        live.session_id = 777
        self.camera.camera_threads["0"] = live
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "buffer.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            db = MagicMock()
            with patch.object(self.summary, "supabase_client", db), patch.object(self.summary, "get_all_pending_files", return_value=[str(path)]):
                response = self.client.post("/api/camera/summary-to-supabase")
            self.assertEqual(response.json()["inserted"], 0)
            db.table.assert_not_called()
            self.assertTrue(path.exists())  # kept for upload after the session ends

    # ---------- detection clock: Record timer == saved duration ----------

    def _thread_with_fake_clock(self):
        clock = {"now": 100.0}
        patcher = patch.object(self.core.time, "monotonic", side_effect=lambda: clock["now"])
        patcher.start()
        self.addCleanup(patcher.stop)
        th = self.core.CameraThread("0", teacher_id="T001", subject_id="CS101", group="1")
        return th, clock

    def test_clock_counts_only_detecting_time(self):
        th, clock = self._thread_with_fake_clock()
        th.start_detecting()            # 100
        clock["now"] = 160.0
        th.pause_detecting()            # +60, paused
        clock["now"] = 400.0            # 4 minutes paused: must NOT count
        self.assertEqual(th.recorded_seconds(), 60.0)
        th.start_detecting()            # resume at 400
        th.start_detecting()            # pressing start twice must not reset the stretch
        clock["now"] = 430.0
        self.assertEqual(th.recorded_seconds(), 90.0)

    def test_realtime_timer_shows_the_same_clock(self):
        th, clock = self._thread_with_fake_clock()
        th.start_detecting()
        clock["now"] = 175.4
        published = []
        th.publish_summary = published.append
        th.handle_interval()
        self.assertEqual(published[-1]["total_duration_sec"], 75)

    def test_end_writes_exact_final_duration_to_session_file(self):
        th, clock = self._thread_with_fake_clock()
        buffer = importlib.import_module("utils.json_buffer")
        with tempfile.TemporaryDirectory() as directory, patch.object(buffer, "get_json_dir", return_value=directory):
            th.start_detecting()
            clock["now"] = 160.0  # one record saved after 1 minute
            buffer.save_buffer("0", "T001", 1.0, 0.0, {}, "CS101", "1", {}, th.session_id,
                               recorded_seconds=th.recorded_seconds())
            clock["now"] = 205.0  # "end" pressed 45 s later, before the next record
            th.pause_detecting()
            th.save_final_duration()
            saved = json.loads(Path(buffer.get_buffer_file("0", "T001", "CS101", "1", th.session_id)).read_text(encoding="utf-8"))
        self.assertEqual(saved["recorded_seconds"], 105.0)

    def test_upload_sends_recorded_seconds(self):
        data = {"camera_id": 1, "teacher_id": "T001", "subject_id": "CS101", "group": "1", "session_id": 5,
                "recorded_seconds": 125.0,
                "records": [{"created_at": "2026-10-16T10:00:00+07:00", "Attention": 1.0, "Non_Attention": 0.0,
                             "class_json": {}, "class_duration": {}}]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "buffer.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            db = MagicMock()
            logs, summaries = MagicMock(), MagicMock()
            db.table.side_effect = lambda name: logs if name == "camera_logs" else summaries
            with patch.object(self.summary, "supabase_client", db), patch.object(self.summary, "get_all_pending_files", return_value=[str(path)]):
                self.client.post("/api/camera/summary-to-supabase")
            self.assertEqual(summaries.insert.call_args.args[0]["recorded_seconds"], 125.0)
            self.assertFalse(path.exists())

    def test_upload_still_works_before_column_migration(self):
        data = {"camera_id": 1, "teacher_id": "T001", "subject_id": "CS101", "group": "1", "session_id": 6,
                "recorded_seconds": 30.0,
                "records": [{"created_at": "2026-10-16T10:00:00+07:00", "Attention": 1.0, "Non_Attention": 0.0,
                             "class_json": {}, "class_duration": {}}]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "buffer.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            db = MagicMock()
            logs, summaries = MagicMock(), MagicMock()
            db.table.side_effect = lambda name: logs if name == "camera_logs" else summaries
            summaries.insert.return_value.execute.side_effect = [
                APIError({"message": "Could not find the 'recorded_seconds' column", "code": "PGRST204"}),
                SimpleNamespace(data=[{}]),
            ]
            with patch.object(self.summary, "supabase_client", db), patch.object(self.summary, "get_all_pending_files", return_value=[str(path)]):
                self.client.post("/api/camera/summary-to-supabase")
            self.assertNotIn("recorded_seconds", summaries.insert.call_args.args[0])  # retried without it
            self.assertEqual(logs.insert.call_count, 1)  # camera_logs not inserted twice
            self.assertFalse(path.exists())

    def test_health(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})

    def test_empty_upload_preserves_response(self):
        with patch.object(self.summary, "get_all_pending_files", return_value=[]):
            response = self.client.post("/api/camera/summary-to-supabase")
        self.assertEqual(response.json(), {"message": "ไม่มีข้อมูลค้างอยู่", "inserted": 0})

    def test_upload_preserves_rows_and_only_removes_completed_buffer(self):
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
        # Characterize the current formula; changing weighting is a separate change.
        records = [
            {"created_at": "2026-10-16T10:00:00+07:00", "Attention": 1.0, "class_duration": {"board": 60}},
            {"created_at": "2026-10-16T10:00:06+07:00", "Attention": 0.0, "class_duration": {"phone": 6}},
        ]
        date, attention, _, _, durations = self.summary._calculate_summary(records, 2)
        self.assertEqual(date, "2026-10-16")
        self.assertEqual(attention, 0.5)
        self.assertEqual(durations, {"board": 60.0, "phone": 6.0})

    def test_summary_websocket_keeps_existing_path_and_missing_camera_close(self):
        with self.client.websocket_connect("/api/camera/ws/camera/summary/999") as websocket:
            with self.assertRaises(WebSocketDisconnect):
                websocket.receive_json()


if __name__ == "__main__":
    unittest.main()
