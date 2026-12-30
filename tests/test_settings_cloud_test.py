"""Regression: connection tests must target the visible local/cloud tab config."""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="shici_cloud_test_")
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import requests
from PySide6.QtWidgets import QApplication

from core.database import Database
from ui import theme
from ui.settings import SettingsPage


class _Resp:
    headers = {"Content-Type": "application/json"}
    encoding = "utf-8"
    content = b""

    def __init__(self, status: int = 200, payload: dict | None = None):
        self.status_code = status
        self._payload = payload or {
            "choices": [{"message": {"content": "Improved translated output."}}]
        }

    def json(self) -> dict:
        return self._payload

    def close(self) -> None:
        pass

    def raise_for_status(self) -> None:
        pass


def main() -> int:
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(theme.stylesheet())
    db = Database()
    page = SettingsPage(db)
    page.load()

    calls: list[tuple[str, dict]] = []
    state = {"status": 200, "payload": None}
    original_post = requests.Session.post

    def fake_post(self, url, **kwargs):
        calls.append((url, kwargs.get("headers", {})))
        if state["payload"] is not None:
            return _Resp(state["status"], state["payload"])
        return _Resp(state["status"])

    requests.Session.post = fake_post
    try:
        def run_test(tab: int, mode: str) -> str:
            page._switch_llm_tab(tab)
            page._test(mode)
            deadline = time.time() + 5
            while page._test_thread is not None and time.time() < deadline:
                app.processEvents()
                time.sleep(0.01)
            app.processEvents()
            assert page._test_thread is None, "test thread did not finish"
            return page.test_status.text()

        # Saved provider points to local, but the cloud tab is active.
        db.set_setting("provider", "local")
        db.set_setting("polish_provider", "local")
        db.set_setting("local_base_url", "http://127.0.0.1:8081/v1")
        db.set_setting("local_model", "local-model")
        page._switch_llm_tab(1)
        page.base_edit.setText("https://api.example.test/v1")
        page.model_edit.setText("cloud-model")
        page.openai_key_edit.setText("sk-cloud")

        calls.clear()
        status = run_test(1, "translate")
        assert calls[-1][0] == "https://api.example.test/v1/chat/completions", calls
        assert calls[-1][1].get("Authorization") == "Bearer sk-cloud", calls
        assert "连接成功" in status and "云端 API" in status, status

        calls.clear()
        status = run_test(1, "polish")
        assert calls[-1][0] == "https://api.example.test/v1/chat/completions", calls
        assert "连接成功" in status and "云端 API" in status, status

        # Local tab still tests the local endpoint even after using the cloud tab.
        page.local_base_edit.setText("http://127.0.0.1:8081/v1")
        page.local_model_edit.setText("local-model")
        calls.clear()
        status = run_test(0, "translate")
        assert calls[-1][0] == "http://127.0.0.1:8081/v1/chat/completions", calls
        assert "连接成功" in status and "本地模型" in status, status

        # Missing cloud key fails inline without any network request.
        page._switch_llm_tab(1)
        page.openai_key_edit.setText("")
        calls.clear()
        status = run_test(1, "translate")
        assert not calls and "API Key" in status, (calls, status)

        # Cloud API errors include the server-provided detail.
        page.openai_key_edit.setText("sk-bad")
        state["status"] = 401
        state["payload"] = {"error": {"message": "Invalid API key provided"}}
        calls.clear()
        status = run_test(1, "translate")
        assert "401" in status and "Invalid API key" in status, status
    finally:
        requests.Session.post = original_post
        page.close()
        db.close()
    print("CLOUD_TEST_BUTTON_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
