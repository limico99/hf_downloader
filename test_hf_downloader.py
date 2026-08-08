# 다운로드 재실행과 파일 무결성 검사를 검증하는 단위 테스트

import pytest
from PySide6.QtWidgets import QApplication, QScrollArea

import hf_downloader as app


class FakeResponse:
    def __init__(self, payload: bytes):
        self.headers = {
            "Content-Length": str(len(payload)),
        }

    def raise_for_status(self):
        return None


class FakeSession:
    def __init__(self, payload: bytes):
        self.payload = payload

    def head(self, *args, **kwargs):
        return FakeResponse(self.payload)


def test_completed_history_forces_a_new_download(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    filename = "weights.bin"
    completed = {f"org/repo/{filename}"}
    worker = app.DownloadWorker(
        "org/repo", str(tmp_path), "normal", "", "huggingface.co",
        [], 0, completed, selected_files=[filename])
    downloaded = []
    worker._get_file_sizes = lambda files: {name: 4 for name in files}
    worker._download_and_verify = lambda name, multipart: downloaded.append(name)

    worker.run()

    assert downloaded == [filename]
    assert filename in worker._force_redownload_files
    assert f"org/repo/{filename}" in completed


def test_integrity_check_compares_remote_size(tmp_path):
    payload = b"valid download"
    filename = "weights.bin"
    (tmp_path / filename).write_bytes(payload)
    worker = app.DownloadWorker(
        "org/repo", str(tmp_path), "normal", "", "huggingface.co", [], 0, set())
    worker._session = FakeSession(payload)

    worker._verify_file_integrity(filename)


def test_integrity_check_rejects_checksum_mismatch(tmp_path):
    filename = "weights.bin"
    (tmp_path / filename).write_bytes(b"damaged")
    worker = app.DownloadWorker(
        "org/repo", str(tmp_path), "normal", "", "huggingface.co", [], 0, set())
    worker._session = FakeSession(b"correct-data")

    with pytest.raises(RuntimeError, match="크기 불일치"):
        worker._verify_file_integrity(filename)


def test_redownload_retry_allows_range_resume_after_first_failure(monkeypatch, tmp_path):
    worker = app.DownloadWorker(
        "org/repo", str(tmp_path), "normal", "", "huggingface.co", [], 0, set())
    worker._force_redownload_files.add("weights.bin")
    attempts = []

    def fail_then_succeed(filename):
        attempts.append(filename in worker._force_redownload_files)
        if len(attempts) == 1:
            raise RuntimeError("connection dropped")

    monkeypatch.setattr(app.time, "sleep", lambda seconds: None)
    worker.download_file = fail_then_succeed

    worker.download_file_with_retry("weights.bin")

    assert attempts == [True, False]


def test_download_buttons_are_the_last_content_row():
    qt_app = QApplication.instance() or QApplication([])
    window = app.MainWindow()
    scroll = window.centralWidget().findChild(QScrollArea)
    content_layout = scroll.widget().layout()

    last_item = content_layout.itemAt(content_layout.count() - 1)

    assert last_item.spacerItem() is None
    assert last_item.layout().itemAt(0).widget().objectName() == "startBtn"
    window.close()


def test_download_mode_persists_in_config(tmp_path, monkeypatch):
    qt_app = QApplication.instance() or QApplication([])
    config_path = tmp_path / "config.json"
    monkeypatch.setattr(app, "CONFIG_FILE", str(config_path))

    first_window = app.MainWindow()
    first_window.mode_group.button(2).setChecked(True)
    first_window.save_config()
    first_window.close()

    second_window = app.MainWindow()

    assert second_window.mode_group.checkedId() == 2
    second_window.close()
