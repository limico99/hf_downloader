import sys
import os
import json
import time
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed

# ── 필수 의존성 ──────────────────────────────────────────────────────────────
# PySide6(Qt6) / requests / huggingface_hub 는 이 프로그램 동작에 반드시 필요.
# 누락 시 원시 Traceback 대신 설치 안내를 보여주고 정상 종료한다.
_MISSING = []
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    _MISSING.append("PySide6")
try:
    import requests
except ImportError:
    _MISSING.append("requests")
try:
    from huggingface_hub import HfApi
except ImportError:
    _MISSING.append("huggingface_hub")

if _MISSING:
    msg = (
        "다음 필수 패키지가 설치되어 있지 않습니다:\n"
        f"  {', '.join(_MISSING)}\n\n"
        "아래 명령으로 설치 후 다시 실행하세요:\n"
        f"  pip install {' '.join(_MISSING)}\n\n"
        "또는 hf_downloader.bat 을 실행하면 자동으로 설치를 시도합니다."
    )
    print(msg)
    try:
        # tkinter 는 표준 라이브러리이므로 PySide6 가 없어도 GUI 팝업을 시도해본다.
        import tkinter as _tk
        from tkinter import messagebox as _mb
        _root = _tk.Tk()
        _root.withdraw()
        _mb.showerror("HF Downloader Pro — 의존성 누락", msg)
        _root.destroy()
    except Exception:
        pass
    sys.exit(1)

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QRadioButton, QButtonGroup, QProgressBar,
    QScrollArea, QFileDialog, QMessageBox, QDialog, QTextEdit, QFrame,
    QListWidget, QListWidgetItem,
)
from PySide6.QtCore import Qt, QObject, Signal, QThread, QTimer
from PySide6.QtGui import QFont, QAction, QIcon

# ── 선택적 의존성 ────────────────────────────────────────────────────────────
# [Fix 8] keyring — 없으면 config JSON fallback
try:
    import keyring as _keyring
    KEYRING_AVAILABLE = True
except ImportError:
    KEYRING_AVAILABLE = False

# [Fix 12] plyer — 없으면 알림 생략
try:
    from plyer import notification as _plyer
    PLYER_AVAILABLE = True
except ImportError:
    PLYER_AVAILABLE = False

# ── 상수 ─────────────────────────────────────────────────────────────────────
CONFIG_FILE          = "hf_downloader_config.json"
COMPLETED_LOG_FILE   = "hf_completed_files.json"   # [Fix 10]

CHUNK_SIZE           = 1024 * 256        # 256 KB
MAX_RETRIES          = 3
MULTIPART_THRESHOLD  = 50 * 1024 * 1024  # 50 MB
MULTIPART_PARTS      = 8
PROGRESS_INTERVAL_MS = 500               # 진행바 갱신 주기 (ms)
SPEED_WINDOW_SECS    = 5.0               # [Fix 11] 이동 평균 윈도우 (초)
KEYRING_SERVICE      = "hf_downloader"
KEYRING_USER         = "hf_token"

SNAP_THRESHOLD_PX    = 24    # [Fix 18] 자석 기능 — 화면/창 가장자리 감지 거리(px)
SNAP_DEBOUNCE_MS     = 120   # [Fix 18] 드래그 종료 판정용 디바운스(ms)

MAIN_W, MAIN_H = 680, 1130
USAGE_W        = 420

ICON_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "app_icon.ico")

USAGE_TEXT = """\
HF Downloader Pro — 사용법

■ 기본 사용 순서
  1) "Hugging Face Repository ID" 에 다운로드할 저장소를 입력합니다.
     예) ACE-Step/acestep-v15-xl-sft
  2) 비공개(private) 저장소이거나 접근 제한이 있는 경우
     "HuggingFace Token" 에 본인의 토큰을 입력합니다.
     (공개 저장소는 비워두어도 됩니다)
  3) "Save Destination Path" 에서 저장할 폴더를 지정합니다.
     "찾아보기" 버튼으로 폴더를 선택할 수 있습니다.
  4) 필요하면 "File Filter" 에 확장자를 쉼표로 구분해 입력합니다.
     예) .safetensors,.bin  →  해당 확장자 파일만 받습니다.
     비워두면 저장소의 모든 파일을 받습니다.
  4-1) 특정 파일만 골라 받고 싶다면 "📋 파일 목록 불러오기" 버튼을 눌러
       저장소의 파일 목록(+크기)을 불러온 뒤, 원하는 파일만 체크하세요.
       불러오지 않으면 기존처럼 전체(또는 필터 적용) 파일을 받습니다.
  5) "▶ DOWNLOAD START" 버튼을 눌러 다운로드를 시작합니다.

■ 항목별 설명
  • HuggingFace Token
      OS 키체인(keyring)이 설치되어 있으면 토큰이 키체인에 안전하게
      저장됩니다. keyring 이 없으면 설정 파일(JSON)에 평문으로 저장되니
      공용 PC에서는 주의하세요. 👁 버튼으로 입력값을 표시/숨김할 수
      있습니다.

  • Mirror Server
      huggingface.co(기본) 또는 hf-mirror.com(한국에서 더 빠를 수 있음)
      중 선택합니다.

  • 파일 선택
      "📋 파일 목록 불러오기"를 누르면 저장소의 모든 파일명과 크기를
      가져와 체크박스 목록으로 보여줍니다. 기본은 전체 선택 상태이며,
      "전체 선택/전체 해제"로 일괄 조정하거나 개별 항목을 직접
      체크/해제할 수 있습니다. 이 상태에서 다운로드를 시작하면 체크된
      파일만 받습니다. "목록 지우기"를 누르면 선택 목록이 사라지고
      다음 다운로드부터는 다시 전체(또는 File Filter 적용) 방식으로
      돌아갑니다.

  • Speed Limit (MB/s)
      다운로드 속도를 제한합니다. 0 을 입력하면 제한이 없습니다.

  • Download Mode
      - Normal   : 파일을 하나씩 순서대로 받습니다. 가장 안정적입니다.
      - Fast     : 여러 파일을 동시에(최대 4개) 병렬로 받습니다.
      - Multipart: 큰 파일(50MB 이상, 서버가 Range 를 지원하는 경우)을
                   8개 조각으로 나누어 동시에 받은 뒤 하나로 합칩니다
                   (IDM 방식). 대용량 모델 파일에 가장 빠릅니다.

■ 다운로드 중 조작
  • ⏸ 버튼: 일시정지 / 재개를 전환합니다.
  • ⏹ 버튼: 다운로드를 중지합니다. 지금까지 받은 파일은 그대로 남고,
            이어서 실행하면 이어받기를 시도합니다.
  • 파일별 진행 상황 패널에서 각 파일의 진행률을 개별적으로 볼 수
    있습니다.

■ 이어받기 / 재실행 시 자동 스킵
  • 프로그램을 종료했다가 같은 저장소를 다시 다운로드하면, 완료 이력이
    있어도 파일을 새로 받습니다 (완료 이력은 hf_completed_files.json
    에 저장됩니다).
  • 받다가 중단된 파일은 서버가 Range 요청을 지원하는 경우 이어받기를
    시도하고, 지원하지 않으면 처음부터 다시 받습니다.
  • 각 파일은 다운로드 직후 원격 파일 크기와 비교해 무결성을 검사합니다.

■ 창 자석 기능
  • 메인 창을 화면 가장자리 가까이(약 24px 이내)로 드래그하면 화면
    끝에 자동으로 딱 달라붙습니다 (좌/우/상/하 모서리 모두 지원).
  • 도움말 → 사용법 창은 열릴 때 메인 창 왼쪽에 자동으로 붙으며,
    이후 메인 창을 옮기면 사용법 창도 함께 따라 이동합니다. 사용법
    창을 직접 드래그해 메인 창의 반대쪽(오른쪽)에 옮겨 붙일 수도
    있습니다. 세로 길이는 항상 메인 창과 같습니다.
  • "설정 → 창 자석 기능" 메뉴에서 켜고 끌 수 있으며, 설정값은
    다음 실행 시에도 유지됩니다.

■ 기타
  • 다운로드가 끝나면(성공/중지 모두) OS 알림을 시도합니다
    (plyer 패키지가 설치되어 있는 경우에만 동작합니다).
  • 마지막으로 사용한 저장소 ID, 저장 경로, 필터, 미러, 창 위치는
    자동으로 저장되어 다음 실행 시 복원됩니다. 토큰은 위에서 설명한
    방식대로 별도 저장됩니다.
"""


# ─────────────────────────────────────────────────────────────────────────────
# 모던 다크 테마 스타일시트
# ─────────────────────────────────────────────────────────────────────────────
ACCENT       = "#2fa572"
ACCENT_HOVER = "#279160"
ORANGE       = "#d0903b"
ORANGE_HOVER = "#b47a2e"
RED          = "#d04040"
RED_HOVER    = "#b13333"
BG           = "#1e1f22"
PANEL_BG     = "#26282c"
FIELD_BG     = "#2d2f34"
BORDER       = "#3a3d42"
TEXT         = "#e6e6e6"
SUBTEXT      = "#9a9ea6"
BLUE         = "#3b8ed0"

STYLE_SHEET = f"""
QWidget {{
    background-color: {BG};
    color: {TEXT};
    font-family: "Segoe UI", "Malgun Gothic", sans-serif;
    font-size: 13px;
}}
QMainWindow {{ background-color: {BG}; }}
QLabel[role="title"] {{
    font-size: 20px; font-weight: 700; color: {TEXT}; padding: 4px 0 8px 0;
}}
QLabel[role="field"] {{ color: {SUBTEXT}; font-size: 12px; padding-top: 6px; }}
QLabel[role="status"] {{ color: {BLUE}; font-weight: 600; font-size: 13px; }}
QLabel[role="info"] {{ color: {BLUE}; font-size: 12px; }}
QLabel[role="currentfile"] {{ color: {SUBTEXT}; font-size: 11px; }}
QLineEdit {{
    background-color: {FIELD_BG}; border: 1px solid {BORDER};
    border-radius: 8px; padding: 7px 10px; color: {TEXT};
}}
QLineEdit:focus {{ border: 1px solid {ACCENT}; }}
QPushButton {{
    background-color: {FIELD_BG}; border: 1px solid {BORDER};
    border-radius: 8px; padding: 7px 14px; color: {TEXT};
}}
QPushButton:hover {{ background-color: {BORDER}; }}
QPushButton#startBtn {{
    background-color: {ACCENT}; border: none; font-weight: 700;
    font-size: 15px; border-radius: 10px; padding: 14px;
}}
QPushButton#startBtn:hover {{ background-color: {ACCENT_HOVER}; }}
QPushButton#startBtn:disabled {{ background-color: #3a4a44; color: #7c8a85; }}
QPushButton#pauseBtn {{
    background-color: {ORANGE}; border: none; font-size: 16px; border-radius: 10px;
}}
QPushButton#pauseBtn:hover {{ background-color: {ORANGE_HOVER}; }}
QPushButton#pauseBtn:disabled {{ background-color: #4a4237; color: #7c766a; }}
QPushButton#stopBtn {{
    background-color: {RED}; border: none; font-size: 16px; border-radius: 10px;
}}
QPushButton#stopBtn:hover {{ background-color: {RED_HOVER}; }}
QPushButton#stopBtn:disabled {{ background-color: #4a3737; color: #7c6a6a; }}
QRadioButton {{ spacing: 6px; padding: 2px; }}
QRadioButton::indicator {{
    width: 14px; height: 14px; border-radius: 8px; border: 2px solid {BORDER};
}}
QRadioButton::indicator:checked {{
    border: 2px solid {ACCENT}; background-color: {ACCENT};
}}
QProgressBar {{
    background-color: {FIELD_BG}; border: none; border-radius: 6px;
    height: 12px; text-align: center; color: transparent;
}}
QProgressBar::chunk {{ background-color: {ACCENT}; border-radius: 6px; }}
QFrame#panel {{
    background-color: {PANEL_BG}; border-radius: 12px; border: 1px solid {BORDER};
}}
QScrollArea {{ border: none; background-color: transparent; }}
QMenuBar {{ background-color: {PANEL_BG}; color: {TEXT}; border-bottom: 1px solid {BORDER}; }}
QMenuBar::item:selected {{ background-color: {FIELD_BG}; }}
QMenu {{ background-color: {PANEL_BG}; color: {TEXT}; border: 1px solid {BORDER}; }}
QMenu::item:selected {{ background-color: {FIELD_BG}; }}
QTextEdit {{
    background-color: {FIELD_BG}; border: 1px solid {BORDER};
    border-radius: 8px; padding: 10px;
}}
QListWidget {{
    background-color: {FIELD_BG}; border: 1px solid {BORDER};
    border-radius: 8px; padding: 4px; color: {TEXT};
}}
QListWidget::item {{ padding: 4px 2px; border-radius: 4px; }}
QListWidget::item:hover {{ background-color: {BORDER}; }}
QListWidget::indicator {{
    width: 14px; height: 14px; border-radius: 3px; border: 2px solid {BORDER};
}}
QListWidget::indicator:checked {{
    border: 2px solid {ACCENT}; background-color: {ACCENT};
}}
"""


# ─────────────────────────────────────────────────────────────────────────────
# threading.Event 기반 제어 클래스
# ─────────────────────────────────────────────────────────────────────────────
class DownloadControl:
    """일시정지 / 중지 제어를 thread-safe Event로 관리."""

    def __init__(self):
        self._stop = threading.Event()
        self._resume = threading.Event()
        self._resume.set()

    def request_stop(self):
        self._stop.set()
        self._resume.set()

    def reset(self):
        self._stop.clear()
        self._resume.set()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    def pause(self):
        self._resume.clear()

    def resume(self):
        self._resume.set()

    @property
    def paused(self) -> bool:
        return not self._resume.is_set()

    def wait_if_paused(self):
        self._resume.wait()

    def interruptible_sleep(self, seconds: float):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self.stopped:
                return
            time.sleep(min(0.05, deadline - time.monotonic()))


# ─────────────────────────────────────────────────────────────────────────────
# 다운로드 워커 — QThread 에서 실행되며 시그널로만 메인 스레드와 통신한다.
# 진행률 바이트 카운터는 락으로 보호된 일반 속성이며, 메인 스레드의 QTimer 가
# 주기적으로 스냅샷을 읽어 UI 를 갱신한다 (신호를 청크마다 보내지 않아 가볍다).
# ─────────────────────────────────────────────────────────────────────────────
class DownloadWorker(QObject):
    file_list_ready       = Signal(list)
    status_changed        = Signal(str)
    current_file_changed  = Signal(str)
    finished              = Signal(bool, str)

    def __init__(self, repo_id, local_dir, mode, token, mirror,
                 filter_ext, speed_limit_mb, completed_log: set,
                 selected_files: list | None = None):
        super().__init__()
        self.repo_id        = repo_id
        self.local_dir      = local_dir
        self.mode           = mode
        self.token          = token
        self.mirror         = mirror
        self.filter_ext     = filter_ext
        self.speed_limit_mb = speed_limit_mb
        self._completed_log = completed_log   # 참조 공유 (완료 시 add)
        # [파일 선택] "파일 목록 불러오기" 후 체크한 파일만 받고 싶을 때 사용.
        # None 이면 기존 방식대로 저장소 전체 파일 목록 + 확장자 필터를 적용한다.
        self.selected_files = selected_files

        self.ctrl = DownloadControl()

        self._bytes_lock      = threading.Lock()
        self.downloaded_bytes = 0
        self.total_bytes      = 0
        self.file_sizes: dict[str, int] = {}
        self.file_downloaded: dict[str, int] = {}
        self._force_redownload_files: set[str] = set()

        self._session = requests.Session()
        _adp = requests.adapters.HTTPAdapter(pool_connections=16, pool_maxsize=32)
        self._session.mount("https://", _adp)
        self._session.mount("http://", _adp)

    # ── 완료 이력 저장 ───────────────────────────────────────────────────────
    def _mark_completed(self, filename: str):
        self._completed_log.add(f"{self.repo_id}/{filename}")
        self._save_completed_log()

    def _is_completed(self, filename: str) -> bool:
        return f"{self.repo_id}/{filename}" in self._completed_log

    def _save_completed_log(self):
        try:
            with open(COMPLETED_LOG_FILE, "w", encoding="utf-8") as f:
                json.dump(sorted(self._completed_log), f,
                          indent=2, ensure_ascii=False)
        except Exception:
            pass

    # =========================================================================
    # 다운로드 메인 로직
    # =========================================================================

    def run(self):
        try:
            if self.selected_files is not None:
                # 사용자가 "파일 목록 불러오기" 로 직접 선택한 파일만 받는다.
                files = list(self.selected_files)
            else:
                api       = HfApi()
                all_files = list(api.list_repo_files(self.repo_id, token=self.token or None))
                files     = ([f for f in all_files if any(f.endswith(e) for e in self.filter_ext)]
                             if self.filter_ext else all_files)

            if not files:
                self.finished.emit(False, "다운로드할 파일이 없습니다.\n필터 설정을 확인하세요.")
                return

            self.file_list_ready.emit(files)

            # 완료 이력은 재다운로드를 막지 않는다. 이전에 완료된 파일은
            # 이어받기/로컬 스킵 없이 새로 받도록 이력만 먼저 비운다.
            self._force_redownload_files = {f for f in files if self._is_completed(f)}
            if self._force_redownload_files:
                for f in self._force_redownload_files:
                    self._completed_log.discard(f"{self.repo_id}/{f}")
                self._save_completed_log()
                self.status_changed.emit(
                    f"완료 이력 {len(self._force_redownload_files)}개를 새로 다운로드합니다…")

            self.file_sizes = self._get_file_sizes(files)

            self.total_bytes = sum(self.file_sizes.values())

            total_files = len(files)
            self.status_changed.emit(
                f"{total_files}개 파일 다운로드 시작…")

            # ── 모드별 실행 ──────────────────────────────────────────────────
            failures: list[str] = []
            if self.mode == "fast":
                with ThreadPoolExecutor(max_workers=4) as pool:
                    future_to_file = {
                        pool.submit(self._download_and_verify, f, False): f
                        for f in files
                    }
                    try:
                        for fut in as_completed(future_to_file):
                            if self.ctrl.stopped:
                                pool.shutdown(wait=False, cancel_futures=True)
                                break
                            fname = future_to_file[fut]
                            try:
                                fut.result()
                                if not self.ctrl.stopped:
                                    self._mark_completed(fname)
                            except Exception as e:
                                failures.append(f"{fname}: {e}")
                                print(f"[오류] {fname}: {e}")
                    except Exception:
                        pass

            elif self.mode == "multipart":
                for f in files:
                    if self.ctrl.stopped:
                        break
                    self._download_and_verify(f, True)
                    if not self.ctrl.stopped:
                        self._mark_completed(f)

            else:  # normal
                for f in files:
                    if self.ctrl.stopped:
                        break
                    self._download_and_verify(f, False)
                    if not self.ctrl.stopped:
                        self._mark_completed(f)

            if self.ctrl.stopped:
                self.finished.emit(False, "다운로드가 중지되었습니다.")
            elif failures:
                self.finished.emit(False, f"{len(failures)}개 파일 다운로드 또는 무결성 검사 실패\n{failures[0]}")
            else:
                self.finished.emit(
                    True, f"✅ 완료!  {total_files}개 파일 (무결성 검사 완료)")

        except Exception as e:
            self.finished.emit(False, str(e))

    # =========================================================================
    # [Fix 4] HEAD 요청 병렬 처리
    # =========================================================================

    def _get_file_sizes(self, files) -> dict:
        sizes   = {}
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}

        def _head(filename: str):
            url = f"https://{self.mirror}/{self.repo_id}/resolve/main/{filename}"
            try:
                r = self._session.head(url, headers=headers,
                                        timeout=10, allow_redirects=True)
                return filename, int(r.headers.get("Content-Length", 0))
            except Exception:
                return filename, 0

        with ThreadPoolExecutor(max_workers=16) as pool:
            for filename, size in pool.map(_head, files):
                sizes[filename] = size
        return sizes

    # =========================================================================
    # 자동 재시도 래퍼
    # =========================================================================

    def download_file_with_retry(self, filename):
        for attempt in range(MAX_RETRIES):
            try:
                self.download_file(filename)
                return
            except Exception:
                if self.ctrl.stopped:
                    return
                # 재다운로드는 첫 시도만 기존 완료 파일을 덮어쓴다. 전송 중
                # 끊겼다면 다음 시도부터는 방금 기록된 부분 파일을 Range로 잇는다.
                self._force_redownload_files.discard(filename)
                if attempt < MAX_RETRIES - 1:
                    self.status_changed.emit(
                        f"재시도 {attempt + 1}/{MAX_RETRIES}  ↩  "
                        f"{os.path.basename(filename)}")
                    time.sleep(2 ** attempt)
                else:
                    raise

    def _download_and_verify(self, filename: str, multipart: bool):
        if multipart:
            self.download_multipart(filename)
        else:
            self.download_file_with_retry(filename)
        if not self.ctrl.stopped:
            self._verify_file_integrity(filename)

    def _verify_file_integrity(self, filename: str):
        """원격 Content-Length와 내려받은 파일 크기를 비교한다."""
        local_path = os.path.join(self.local_dir, filename)
        if not os.path.isfile(local_path):
            raise RuntimeError(f"무결성 검사 실패: 파일이 없습니다 ({filename})")

        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        url = f"https://{self.mirror}/{self.repo_id}/resolve/main/{filename}"
        try:
            response = self._session.head(url, headers=headers,
                                          timeout=15, allow_redirects=True)
            response.raise_for_status()
            content_length = response.headers.get("Content-Length")
            if content_length is None:
                raise ValueError("Content-Length 헤더가 없습니다")
            remote_size = int(content_length)
        except Exception as e:
            raise RuntimeError(f"무결성 검사 실패: 원격 정보 조회 오류 ({filename}: {e})") from e

        local_size = os.path.getsize(local_path)
        if local_size != remote_size:
            raise RuntimeError(
                f"무결성 검사 실패: 크기 불일치 ({filename}: {local_size} / {remote_size} bytes)")

        self.current_file_changed.emit(f"✅ 크기 확인  {os.path.basename(filename)}")

    # =========================================================================
    # 단일 파일 다운로드 (이어받기 + 속도 제한)
    # =========================================================================

    def download_file(self, filename, known_size: int = 0):
        url        = f"https://{self.mirror}/{self.repo_id}/resolve/main/{filename}"
        local_path = os.path.join(self.local_dir, filename)
        parent     = os.path.dirname(local_path)
        if parent:
            os.makedirs(parent, exist_ok=True)

        if known_size == 0:
            known_size = self.file_sizes.get(filename, 0)

        headers        = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        remote_size    = known_size
        accepts_ranges = "unknown"
        content_length_header = None
        existing_size = os.path.getsize(local_path) if os.path.exists(local_path) else 0

        # [Fix 14] Range 지원 여부는 항상 HEAD 로 확인한다.
        try:
            r = self._session.head(url, headers=headers,
                                    timeout=10, allow_redirects=True)
            content_length_header = r.headers.get("Content-Length")
            if remote_size == 0:
                remote_size = int(content_length_header or 0)
            accepts_ranges = r.headers.get("Accept-Ranges", "none")
        except Exception:
            pass

        # [Fix 16] "크기 미상(헤더 없음)"과 "실제로 0바이트인 파일"을 구분한다.
        if content_length_header == "0":
            if not os.path.exists(local_path):
                open(local_path, "wb").close()
            self.current_file_changed.emit(f"⏭  Skip (0B)  {os.path.basename(filename)}")
            with self._bytes_lock:
                self.file_downloaded[filename] = self.file_downloaded.get(filename, 0)
            return

        # 완료 이력이 있던 파일은 사용자가 다시 시작한 것이므로 새로 받는다.
        force_redownload = filename in self._force_redownload_files

        # 이미 완료된 파일
        if not force_redownload and remote_size > 0 and existing_size == remote_size:
            self.current_file_changed.emit(f"⏭  Skip  {os.path.basename(filename)}")
            with self._bytes_lock:
                self.downloaded_bytes         += remote_size
                self.file_downloaded[filename] = remote_size
            return

        # [Fix 14] 서버가 Range 를 지원하지 않으면 이어받기를 포기하고 처음부터 다시 받는다.
        can_resume = (not force_redownload and existing_size > 0 and remote_size > 0
                      and accepts_ranges == "bytes")

        file_mode = "wb"
        if can_resume:
            headers["Range"] = f"bytes={existing_size}-"
            file_mode         = "ab"
            with self._bytes_lock:
                self.downloaded_bytes         += existing_size
                self.file_downloaded[filename] = existing_size
        elif existing_size > 0:
            file_mode = "wb"

        self.current_file_changed.emit(f"📥  {os.path.basename(filename)}")

        limit_bps = self.speed_limit_mb * 1024 * 1024 if self.speed_limit_mb > 0 else 0

        with self._session.get(url, stream=True, headers=headers, timeout=30) as r:
            r.raise_for_status()
            # [Fix 14] Range 요청 후 서버가 206 이 아닌 200 으로 응답하면
            # 전체 본문을 새로 보낸 것이므로 이어쓰기 대신 새로 쓰기로 전환한다.
            if file_mode == "ab" and r.status_code != 206:
                file_mode = "wb"
                with self._bytes_lock:
                    self.downloaded_bytes         -= existing_size
                    self.file_downloaded[filename] = 0

            with open(local_path, file_mode) as f:
                bytes_window = 0
                window_start = time.monotonic()

                for chunk in r.iter_content(chunk_size=CHUNK_SIZE):
                    self.ctrl.wait_if_paused()
                    if self.ctrl.stopped:
                        return
                    if not chunk:
                        continue

                    f.write(chunk)
                    size = len(chunk)
                    with self._bytes_lock:
                        self.downloaded_bytes += size
                        self.file_downloaded[filename] = (
                            self.file_downloaded.get(filename, 0) + size)
                    bytes_window += size

                    if limit_bps > 0:
                        elapsed = time.monotonic() - window_start
                        if elapsed > 0 and bytes_window / elapsed > limit_bps:
                            sleep_t = bytes_window / limit_bps - elapsed
                            if sleep_t > 0:
                                self.ctrl.interruptible_sleep(sleep_t)
                            bytes_window = 0
                            window_start = time.monotonic()

    # =========================================================================
    # 멀티파트 다운로드 (IDM 방식)
    # =========================================================================

    def download_multipart(self, filename):
        known_size = self.file_sizes.get(filename, 0)
        url        = f"https://{self.mirror}/{self.repo_id}/resolve/main/{filename}"
        local_path = os.path.join(self.local_dir, filename)
        parent     = os.path.dirname(local_path)
        if parent:
            os.makedirs(parent, exist_ok=True)

        headers        = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        remote_size    = known_size
        accepts_ranges = "none"

        if remote_size == 0:
            try:
                head_r         = self._session.head(url, headers=headers,
                                                     timeout=10, allow_redirects=True)
                remote_size    = int(head_r.headers.get("Content-Length", 0))
                accepts_ranges = head_r.headers.get("Accept-Ranges", "none")
            except Exception:
                pass
        else:
            try:
                head_r         = self._session.head(url, headers=headers,
                                                     timeout=10, allow_redirects=True)
                accepts_ranges = head_r.headers.get("Accept-Ranges", "none")
            except Exception:
                accepts_ranges = "bytes"

        # 이미 완료된 파일
        if (filename not in self._force_redownload_files and remote_size > 0 and os.path.exists(local_path)
                and os.path.getsize(local_path) == remote_size):
            self.current_file_changed.emit(f"⏭  Skip  {os.path.basename(filename)}")
            with self._bytes_lock:
                self.downloaded_bytes         += remote_size
                self.file_downloaded[filename] = remote_size
            return

        # Range 미지원 or 소용량 → 일반 다운로드 폴백
        if accepts_ranges == "none" or remote_size < MULTIPART_THRESHOLD or remote_size == 0:
            self.download_file_with_retry(filename)
            return

        self.current_file_changed.emit(
            f"⚡  Multipart ({MULTIPART_PARTS} parts)  {os.path.basename(filename)}")

        part_size  = remote_size // MULTIPART_PARTS
        ranges     = [
            (i * part_size,
             (i + 1) * part_size - 1 if i < MULTIPART_PARTS - 1 else remote_size - 1)
            for i in range(MULTIPART_PARTS)
        ]
        part_files = [f"{local_path}.part{i}" for i in range(MULTIPART_PARTS)]

        def _download_part(idx: int, start: int, end: int):
            bytes_counted = 0

            for attempt in range(MAX_RETRIES):
                try:
                    ph        = dict(headers)
                    part_done = (os.path.getsize(part_files[idx])
                                 if os.path.exists(part_files[idx]) else 0)
                    actual_start = start + part_done

                    if actual_start > end:
                        delta = (end - start + 1) - bytes_counted
                        if delta > 0:
                            with self._bytes_lock:
                                self.downloaded_bytes += delta
                                self.file_downloaded[filename] = (
                                    self.file_downloaded.get(filename, 0) + delta)
                            bytes_counted += delta
                        return

                    uncounted = part_done - bytes_counted
                    if uncounted > 0:
                        with self._bytes_lock:
                            self.downloaded_bytes += uncounted
                            self.file_downloaded[filename] = (
                                self.file_downloaded.get(filename, 0) + uncounted)
                        bytes_counted += uncounted

                    ph["Range"] = f"bytes={actual_start}-{end}"
                    file_mode   = "ab" if part_done > 0 else "wb"

                    with self._session.get(url, stream=True, headers=ph, timeout=60) as r:
                        r.raise_for_status()
                        with open(part_files[idx], file_mode) as pf:
                            for chunk in r.iter_content(chunk_size=CHUNK_SIZE):
                                self.ctrl.wait_if_paused()
                                if self.ctrl.stopped:
                                    return
                                if chunk:
                                    pf.write(chunk)
                                    size = len(chunk)
                                    with self._bytes_lock:
                                        self.downloaded_bytes += size
                                        self.file_downloaded[filename] = (
                                            self.file_downloaded.get(filename, 0) + size)
                                    bytes_counted += size
                    return

                except Exception:
                    if self.ctrl.stopped:
                        return
                    if attempt < MAX_RETRIES - 1:
                        self.status_changed.emit(
                            f"파트 재시도 {attempt + 1}/{MAX_RETRIES}  "
                            f"[{os.path.basename(filename)} part{idx}]")
                        time.sleep(2 ** attempt)
                    else:
                        raise

        with ThreadPoolExecutor(max_workers=MULTIPART_PARTS) as pool:
            futs = [pool.submit(_download_part, i, s, e)
                    for i, (s, e) in enumerate(ranges)]
            for fut in as_completed(futs):
                fut.result()

        if self.ctrl.stopped:
            return

        # ── [Fix 7][Fix 15] 원자적 파트 합치기 (스트리밍 복사) ────────────────
        tmp_path = local_path + ".assembling"
        try:
            with open(tmp_path, "wb") as out:
                for pf in part_files:
                    if os.path.exists(pf):
                        with open(pf, "rb") as inp:
                            while True:
                                buf = inp.read(CHUNK_SIZE)
                                if not buf:
                                    break
                                out.write(buf)
                        os.remove(pf)
            os.replace(tmp_path, local_path)
        except Exception:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            raise


# ─────────────────────────────────────────────────────────────────────────────
# 파일 목록 조회 워커 — "파일 목록 불러오기" 버튼용. 저장소의 파일명 + 크기를
# 가져와 체크박스 목록으로 보여준다. 다운로드 워커와 별개로 QThread 에서 실행.
# ─────────────────────────────────────────────────────────────────────────────
class FileListFetchWorker(QObject):
    fetched = Signal(list)   # list[tuple[str filename, int size]]
    failed  = Signal(str)

    def __init__(self, repo_id, token, mirror, filter_ext):
        super().__init__()
        self.repo_id    = repo_id
        self.token      = token
        self.mirror     = mirror
        self.filter_ext = filter_ext

    def run(self):
        try:
            api       = HfApi()
            all_files = list(api.list_repo_files(self.repo_id, token=self.token or None))
            files     = ([f for f in all_files if any(f.endswith(e) for e in self.filter_ext)]
                         if self.filter_ext else all_files)

            if not files:
                self.failed.emit("불러올 파일이 없습니다.\n필터 설정을 확인하세요.")
                return

            headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
            session = requests.Session()

            def _head(filename: str):
                url = f"https://{self.mirror}/{self.repo_id}/resolve/main/{filename}"
                try:
                    r = session.head(url, headers=headers, timeout=10, allow_redirects=True)
                    return filename, int(r.headers.get("Content-Length", 0))
                except Exception:
                    return filename, 0

            results: list = []
            with ThreadPoolExecutor(max_workers=16) as pool:
                for filename, size in pool.map(_head, files):
                    results.append((filename, size))

            # list_repo_files 순서를 그대로 유지 (HEAD 는 병렬이라 순서가 섞일 수 있음)
            order = {f: i for i, f in enumerate(files)}
            results.sort(key=lambda t: order.get(t[0], 0))

            self.fetched.emit(results)
        except Exception as e:
            self.failed.emit(str(e))


# ─────────────────────────────────────────────────────────────────────────────
# 사용법 창 — 메인 창 왼쪽(또는 오른쪽)에 자석처럼 부착되고, 세로 길이는
# 항상 메인 창과 같다. 화면 가장자리 및 메인 창 가장자리에 스냅한다.
# ─────────────────────────────────────────────────────────────────────────────
class UsageDialog(QDialog):
    def __init__(self, main_window):
        super().__init__(main_window, Qt.Window)
        self.main_window = main_window
        self.docked_side = None   # None | "left" | "right"
        self._snap_timer = QTimer(self)
        self._snap_timer.setSingleShot(True)
        self._snap_timer.timeout.connect(self._apply_snap)

        self.setWindowTitle("사용법")
        if os.path.exists(ICON_PATH):
            self.setWindowIcon(QIcon(ICON_PATH))
        self.setStyleSheet(STYLE_SHEET)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)

        text = QTextEdit()
        text.setReadOnly(True)
        text.setPlainText(USAGE_TEXT)
        layout.addWidget(text)

        close_btn = QPushButton("닫기")
        close_btn.setFixedWidth(100)
        close_btn.clicked.connect(self.close)
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_row.addWidget(close_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

    def moveEvent(self, event):
        super().moveEvent(event)
        if self.main_window.magnet_enabled:
            self._snap_timer.start(SNAP_DEBOUNCE_MS)

    def dock_to_main(self):
        """메인 창 왼쪽에 부착 (공간이 없으면 오른쪽).

        타이틀바/테두리를 포함한 frameGeometry() 기준으로 정렬해야
        두 창의 실제 세로 크기와 위치가 정확히 맞는다. 이 창이 아직
        화면에 표시(show)되기 전에는 frameGeometry() 가 부정확하므로
        반드시 show() 이후에 호출해야 한다.
        """
        mw         = self.main_window
        main_frame = mw.frameGeometry()

        # 이 창의 프레임(타이틀바+테두리) 두께 = frameGeometry - geometry 차이
        frame_extra_h = self.frameGeometry().height() - self.height()
        target_height = main_frame.height() - frame_extra_h
        if target_height > 0 and target_height != self.height():
            self.resize(self.width(), target_height)

        my_frame = self.frameGeometry()
        screen   = self.screen() or QApplication.primaryScreen()
        avail    = screen.availableGeometry()

        x      = main_frame.x() - my_frame.width()
        docked = "left"
        if x < avail.x():
            x      = main_frame.x() + main_frame.width()
            docked = "right"
        self.docked_side = docked

        # frameGeometry 기준 좌표를 geometry() 기준 move() 좌표로 변환
        off_x = self.x() - my_frame.x()
        off_y = self.y() - my_frame.y()
        self.move(x + off_x, main_frame.y() + off_y)

    def follow_main(self):
        """메인 창이 이동했을 때, 붙어있던 쪽을 유지하며 따라간다."""
        if self.docked_side is None:
            return
        mw         = self.main_window
        main_frame = mw.frameGeometry()
        my_frame   = self.frameGeometry()

        if self.docked_side == "left":
            x = main_frame.x() - my_frame.width()
        else:
            x = main_frame.x() + main_frame.width()

        off_x = self.x() - my_frame.x()
        off_y = self.y() - my_frame.y()
        self.move(x + off_x, main_frame.y() + off_y)

    def _apply_snap(self):
        if not self.main_window.magnet_enabled:
            return

        screen = self.screen() or QApplication.primaryScreen()
        avail  = screen.availableGeometry()

        frame = self.frameGeometry()
        x, y, w, h = frame.x(), frame.y(), frame.width(), frame.height()
        offset_x = self.x() - x
        offset_y = self.y() - y

        main_frame = self.main_window.frameGeometry()
        mx, my = main_frame.x(), main_frame.y()
        mw_, mh_ = main_frame.width(), main_frame.height()

        new_x, new_y = x, y
        docked = None

        # 메인 창 가장자리에 자석처럼 부착 (화면 가장자리보다 우선)
        if abs((x + w) - mx) <= SNAP_THRESHOLD_PX:
            new_x  = mx - w
            docked = "left"
        elif abs(x - (mx + mw_)) <= SNAP_THRESHOLD_PX:
            new_x  = mx + mw_
            docked = "right"

        if docked is not None and abs(y - my) <= SNAP_THRESHOLD_PX * 2:
            new_y = my

        # 메인 창에 붙지 않았다면 화면 가장자리에 스냅
        if docked is None:
            if abs(x - avail.x()) <= SNAP_THRESHOLD_PX:
                new_x = avail.x()
            elif abs((x + w) - (avail.x() + avail.width())) <= SNAP_THRESHOLD_PX:
                new_x = avail.x() + avail.width() - w

        if abs(y - avail.y()) <= SNAP_THRESHOLD_PX:
            new_y = avail.y()
        elif abs((y + h) - (avail.y() + avail.height())) <= SNAP_THRESHOLD_PX:
            new_y = avail.y() + avail.height() - h

        self.docked_side = docked
        if (new_x, new_y) != (x, y):
            self.move(new_x + offset_x, new_y + offset_y)

    def closeEvent(self, event):
        self.main_window.on_usage_dialog_closed()
        super().closeEvent(event)


# ─────────────────────────────────────────────────────────────────────────────
# 메인 윈도우
# ─────────────────────────────────────────────────────────────────────────────
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("HF Downloader Pro")
        self.setFixedSize(MAIN_W, MAIN_H)
        if os.path.exists(ICON_PATH):
            self.setWindowIcon(QIcon(ICON_PATH))

        # ── 상태 ─────────────────────────────────────────────────────────────
        self.is_downloading  = False
        self.magnet_enabled  = True
        self.usage_dialog: UsageDialog | None = None

        self.thread  = None
        self.worker  = None

        self.file_widgets: dict[str, tuple] = {}   # filename -> (progressbar, pct_label)
        self.file_sizes:   dict[str, int]   = {}

        # [파일 선택] "파일 목록 불러오기" 결과 보관 + 백그라운드 조회 스레드
        self.available_file_sizes: dict[str, int] = {}
        self._flist_thread = None
        self._flist_worker = None

        self.start_time     = 0.0
        self._speed_samples: deque = deque()

        self._completed_log: set = self._load_completed_log()

        self._snap_timer = QTimer(self)
        self._snap_timer.setSingleShot(True)
        self._snap_timer.timeout.connect(self._apply_magnet_snap)

        self._progress_timer = QTimer(self)
        self._progress_timer.setInterval(PROGRESS_INTERVAL_MS)
        self._progress_timer.timeout.connect(self._tick_progress)

        self._build_menu()
        self._build_ui()
        self.load_config()

    # =========================================================================
    # [Fix 10] 완료 이력 관리
    # =========================================================================

    def _load_completed_log(self) -> set:
        try:
            with open(COMPLETED_LOG_FILE, "r", encoding="utf-8") as f:
                return set(json.load(f))
        except Exception:
            return set()

    # =========================================================================
    # 메뉴 (설정 / 도움말)
    # =========================================================================

    def _build_menu(self):
        menubar = self.menuBar()

        settings_menu = menubar.addMenu("설정")
        self.magnet_action = QAction("창 자석 기능 (화면 가장자리에 붙기)", self)
        self.magnet_action.setCheckable(True)
        self.magnet_action.setChecked(True)
        self.magnet_action.toggled.connect(self._on_magnet_toggle)
        settings_menu.addAction(self.magnet_action)

        help_menu = menubar.addMenu("도움말")
        usage_action = QAction("사용법", self)
        usage_action.triggered.connect(self._show_usage)
        help_menu.addAction(usage_action)
        help_menu.addSeparator()
        about_action = QAction("정보", self)
        about_action.triggered.connect(self._show_about)
        help_menu.addAction(about_action)

    def _on_magnet_toggle(self, checked: bool):
        self.magnet_enabled = checked
        self.save_config()

    def _show_usage(self):
        if self.usage_dialog is not None and self.usage_dialog.isVisible():
            self.usage_dialog.raise_()
            self.usage_dialog.activateWindow()
            return

        dlg = UsageDialog(self)
        dlg.resize(USAGE_W, self.height())
        # [Fix 21] dock_to_main() 은 frameGeometry() 로 정렬하므로
        # 창이 실제로 화면에 표시(show)된 뒤에 호출해야 정확하다.
        dlg.show()
        dlg.dock_to_main()
        QTimer.singleShot(0, dlg.dock_to_main)   # 창 매니저가 배치 조정 후 재보정
        self.usage_dialog = dlg

    def on_usage_dialog_closed(self):
        self.usage_dialog = None

    def _show_about(self):
        QMessageBox.information(
            self, "HF Downloader Pro — 정보",
            "HF Downloader Pro\n\n"
            "Hugging Face 저장소 파일을 손쉽게 다운로드하기 위한 도구입니다.\n"
            "이어받기, 병렬/멀티파트 다운로드, 완료 이력 관리를 지원합니다.\n\n"
            "도움말 메뉴 → 사용법 에서 자세한 사용 방법을 확인할 수 있습니다.")

    # =========================================================================
    # 창 자석(스냅) 기능
    # =========================================================================

    def moveEvent(self, event):
        super().moveEvent(event)
        if self.magnet_enabled:
            self._snap_timer.start(SNAP_DEBOUNCE_MS)
        if self.usage_dialog is not None and self.usage_dialog.isVisible():
            self.usage_dialog.follow_main()

    def _apply_magnet_snap(self):
        if not self.magnet_enabled:
            return
        screen = self.screen() or QApplication.primaryScreen()
        avail  = screen.availableGeometry()

        frame = self.frameGeometry()
        x, y, w, h = frame.x(), frame.y(), frame.width(), frame.height()
        offset_x = self.x() - x
        offset_y = self.y() - y
        new_x, new_y = x, y

        if abs(x - avail.x()) <= SNAP_THRESHOLD_PX:
            new_x = avail.x()
        elif abs((x + w) - (avail.x() + avail.width())) <= SNAP_THRESHOLD_PX:
            new_x = avail.x() + avail.width() - w

        if abs(y - avail.y()) <= SNAP_THRESHOLD_PX:
            new_y = avail.y()
        elif abs((y + h) - (avail.y() + avail.height())) <= SNAP_THRESHOLD_PX:
            new_y = avail.y() + avail.height() - h

        if (new_x, new_y) != (x, y):
            self.move(new_x + offset_x, new_y + offset_y)
        if self.usage_dialog is not None and self.usage_dialog.isVisible():
            self.usage_dialog.follow_main()

    # =========================================================================
    # UI 구성
    # =========================================================================

    def _field_label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setProperty("role", "field")
        return lbl

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        content = QWidget()
        scroll.setWidget(content)
        v = QVBoxLayout(content)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(4)

        title = QLabel("HF Model Downloader Pro")
        title.setProperty("role", "title")
        v.addWidget(title)

        # Repo ID
        v.addWidget(self._field_label("Hugging Face Repository ID"))
        self.repo_id_edit = QLineEdit("ACE-Step/acestep-v15-xl-sft")
        v.addWidget(self.repo_id_edit)

        # 토큰
        token_hint = ("HuggingFace Token  (OS 키체인 저장)" if KEYRING_AVAILABLE
                      else "HuggingFace Token  (⚠ keyring 미설치 — config 평문 저장)")
        v.addWidget(self._field_label(token_hint))
        token_row = QHBoxLayout()
        self.token_edit = QLineEdit()
        self.token_edit.setEchoMode(QLineEdit.Password)
        token_row.addWidget(self.token_edit)
        self.eye_btn = QPushButton("👁")
        self.eye_btn.setFixedWidth(42)
        self.eye_btn.clicked.connect(self.toggle_token_visibility)
        token_row.addWidget(self.eye_btn)
        v.addLayout(token_row)

        # 저장 경로
        v.addWidget(self._field_label("Save Destination Path"))
        path_row = QHBoxLayout()
        self.save_dir_edit = QLineEdit(os.path.join(os.path.expanduser("~"), "Downloads"))
        path_row.addWidget(self.save_dir_edit)
        browse_btn = QPushButton("찾아보기")
        browse_btn.setFixedWidth(90)
        browse_btn.clicked.connect(self.browse_folder)
        path_row.addWidget(browse_btn)
        v.addLayout(path_row)

        # 미러
        v.addWidget(self._field_label("Mirror Server"))
        mirror_row = QHBoxLayout()
        self.mirror_group = QButtonGroup(self)
        rb_hf = QRadioButton("huggingface.co (기본)")
        rb_hf.setChecked(True)
        rb_mirror = QRadioButton("hf-mirror.com (한국 빠름)")
        self.mirror_group.addButton(rb_hf, 0)
        self.mirror_group.addButton(rb_mirror, 1)
        mirror_row.addWidget(rb_hf)
        mirror_row.addWidget(rb_mirror)
        mirror_row.addStretch()
        v.addLayout(mirror_row)

        # 파일 필터
        v.addWidget(self._field_label(
            "File Filter  (쉼표 구분, 예: .safetensors,.bin — 비우면 전체)"))
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText(".safetensors,.bin")
        v.addWidget(self.filter_edit)

        # ── [파일 선택] 특정 파일만 골라 받기 ──────────────────────────────────
        v.addWidget(self._field_label(
            "파일 선택  (불러온 뒤 원하는 파일만 체크 — 불러오지 않으면 전체/필터 그대로 다운로드)"))
        select_row = QHBoxLayout()
        self.load_files_btn = QPushButton("📋  파일 목록 불러오기")
        self.load_files_btn.clicked.connect(self.load_file_list)
        select_row.addWidget(self.load_files_btn)
        self.file_select_status = QLabel("")
        self.file_select_status.setProperty("role", "info")
        select_row.addWidget(self.file_select_status)
        select_row.addStretch()
        v.addLayout(select_row)

        self.file_select_list = QListWidget()
        self.file_select_list.setFixedHeight(150)
        self.file_select_list.setVisible(False)
        v.addWidget(self.file_select_list)

        sel_btn_row = QHBoxLayout()
        self.select_all_btn = QPushButton("전체 선택")
        self.select_all_btn.clicked.connect(lambda: self._set_all_file_checked(True))
        self.deselect_all_btn = QPushButton("전체 해제")
        self.deselect_all_btn.clicked.connect(lambda: self._set_all_file_checked(False))
        self.clear_selection_btn = QPushButton("목록 지우기")
        self.clear_selection_btn.clicked.connect(self._clear_file_selection)
        for b in (self.select_all_btn, self.deselect_all_btn, self.clear_selection_btn):
            b.setVisible(False)
            sel_btn_row.addWidget(b)
        sel_btn_row.addStretch()
        v.addLayout(sel_btn_row)

        # 속도 제한
        self.speed_limit_edit = QLineEdit("0")
        self.speed_limit_edit.setPlaceholderText("Speed Limit  MB/s  (0 = unlimited)")
        v.addWidget(self.speed_limit_edit)

        # 모드
        v.addWidget(self._field_label("Download Mode"))
        mode_row = QHBoxLayout()
        self.mode_group = QButtonGroup(self)
        rb_normal    = QRadioButton("Normal")
        rb_normal.setChecked(True)
        rb_fast      = QRadioButton("Fast  (파일 병렬)")
        rb_multipart = QRadioButton("⚡ Multipart  (IDM Style)")
        self.mode_group.addButton(rb_normal, 0)
        self.mode_group.addButton(rb_fast, 1)
        self.mode_group.addButton(rb_multipart, 2)
        mode_row.addWidget(rb_normal)
        mode_row.addWidget(rb_fast)
        mode_row.addWidget(rb_multipart)
        v.addLayout(mode_row)

        # 현재 파일
        self.current_file_label = QLabel("")
        self.current_file_label.setProperty("role", "currentfile")
        v.addWidget(self.current_file_label)

        # 속도 / 시간 정보
        info_row = QHBoxLayout()
        self.speed_label = QLabel("")
        self.speed_label.setProperty("role", "info")
        self.time_label = QLabel("")
        self.time_label.setProperty("role", "info")
        info_row.addWidget(self.speed_label)
        info_row.addStretch()
        info_row.addWidget(self.time_label)
        v.addLayout(info_row)

        # 상태
        self.status_label = QLabel("준비 완료")
        self.status_label.setProperty("role", "status")
        self.status_label.setAlignment(Qt.AlignCenter)
        v.addWidget(self.status_label)

        # 전체 진행바
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        v.addWidget(self.progress_bar)

        # ── 파일별 진행바 패널 ────────────────────────────────────────────────
        v.addWidget(self._field_label("파일별 진행 상황"))
        self.file_panel = QFrame()
        self.file_panel.setObjectName("panel")
        self.file_panel_layout = QVBoxLayout(self.file_panel)
        self.file_panel_layout.setContentsMargins(10, 10, 10, 10)
        self.file_panel_layout.setSpacing(4)

        self.file_scroll = QScrollArea()
        self.file_scroll.setWidgetResizable(True)
        self.file_scroll.setFixedHeight(190)
        self.file_scroll.setWidget(self.file_panel)
        v.addWidget(self.file_scroll)

        self._file_list_placeholder = QLabel("다운로드를 시작하면 파일 목록이 표시됩니다.")
        self._file_list_placeholder.setProperty("role", "field")
        self._file_list_placeholder.setAlignment(Qt.AlignCenter)
        self.file_panel_layout.addWidget(self._file_list_placeholder)

        # ── 버튼 ─────────────────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        self.download_btn = QPushButton("▶  DOWNLOAD  START")
        self.download_btn.setObjectName("startBtn")
        self.download_btn.setMinimumHeight(52)
        self.download_btn.clicked.connect(self.start_download)
        btn_row.addWidget(self.download_btn, stretch=1)

        self.pause_btn = QPushButton("⏸")
        self.pause_btn.setObjectName("pauseBtn")
        self.pause_btn.setFixedSize(52, 52)
        self.pause_btn.setEnabled(False)
        self.pause_btn.clicked.connect(self.toggle_pause)
        btn_row.addWidget(self.pause_btn)

        self.stop_btn = QPushButton("⏹")
        self.stop_btn.setObjectName("stopBtn")
        self.stop_btn.setFixedSize(52, 52)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_download)
        btn_row.addWidget(self.stop_btn)

        v.addLayout(btn_row)

    # =========================================================================
    # 파일 목록 패널 초기화 / 업데이트
    # =========================================================================

    def _init_file_list(self, files: list):
        # 기존 위젯 제거
        while self.file_panel_layout.count():
            item = self.file_panel_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self.file_widgets.clear()

        for fname in files:
            row = QFrame()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(2, 2, 2, 2)

            base = os.path.basename(fname)
            disp = (base[:28] + "…") if len(base) > 28 else base
            name_lbl = QLabel(disp)
            name_lbl.setFixedWidth(155)
            row_layout.addWidget(name_lbl)

            pbar = QProgressBar()
            pbar.setFixedHeight(13)
            pbar.setValue(0)
            row_layout.addWidget(pbar, stretch=1)

            pct_lbl = QLabel("0%")
            pct_lbl.setFixedWidth(38)
            row_layout.addWidget(pct_lbl)

            self.file_panel_layout.addWidget(row)
            self.file_widgets[fname] = (pbar, pct_lbl)

        self.file_panel_layout.addStretch()

    def _update_file_rows(self, file_snap: dict):
        for fname, (pbar, pct_lbl) in self.file_widgets.items():
            total = self.file_sizes.get(fname, 0)
            done  = file_snap.get(fname, 0)
            pct   = min(done / total, 1.0) if total > 0 else 0.0
            pbar.setValue(int(pct * 100))
            pct_lbl.setText(f"{int(pct * 100)}%")

    # =========================================================================
    # OS 네이티브 알림
    # =========================================================================

    def _notify(self, title: str, message: str):
        if not PLYER_AVAILABLE:
            return
        try:
            _plyer.notify(title=title, message=message,
                          app_name="HF Downloader Pro", timeout=6)
        except Exception:
            pass

    # =========================================================================
    # [파일 선택] 파일 목록 불러오기 — 체크박스로 원하는 파일만 골라 받기
    # =========================================================================

    def load_file_list(self):
        repo_id = self.repo_id_edit.text().strip()
        if not repo_id:
            QMessageBox.warning(self, "입력 오류", "Repository ID 를 입력하세요.")
            return
        if self._flist_thread is not None and self._flist_thread.isRunning():
            return   # 이미 조회 중

        token      = self.token_edit.text().strip()
        mirror     = "huggingface.co" if self.mirror_group.checkedId() == 0 else "hf-mirror.com"
        filter_ext = [x.strip() for x in self.filter_edit.text().split(",") if x.strip()]

        self.load_files_btn.setEnabled(False)
        self.load_files_btn.setText("불러오는 중...")
        self.file_select_status.setText("")

        self._flist_thread = QThread(self)
        self._flist_worker = FileListFetchWorker(repo_id, token, mirror, filter_ext)
        self._flist_worker.moveToThread(self._flist_thread)

        self._flist_thread.started.connect(self._flist_worker.run)
        self._flist_worker.fetched.connect(self._on_file_list_fetched)
        self._flist_worker.failed.connect(self._on_file_list_failed)
        self._flist_worker.fetched.connect(self._flist_thread.quit)
        self._flist_worker.failed.connect(self._flist_thread.quit)
        self._flist_thread.finished.connect(self._flist_thread.deleteLater)

        self._flist_thread.start()

    def _on_file_list_fetched(self, results: list):
        self.load_files_btn.setEnabled(True)
        self.load_files_btn.setText("📋  파일 목록 불러오기")

        self.file_select_list.clear()
        self.available_file_sizes = {}
        total_size = 0

        for filename, size in results:
            self.available_file_sizes[filename] = size
            total_size += size
            size_txt = (f"{size / (1024 * 1024):.1f} MB" if size > 0 else "크기 미상")
            item = QListWidgetItem(f"{filename}   ({size_txt})")
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            item.setData(Qt.UserRole, filename)
            self.file_select_list.addItem(item)

        self.file_select_list.setVisible(True)
        for b in (self.select_all_btn, self.deselect_all_btn, self.clear_selection_btn):
            b.setVisible(True)

        total_gb = total_size / (1024 ** 3)
        self.file_select_status.setText(
            f"{len(results)}개 파일 · 총 {total_gb:.2f} GB  (기본: 전체 선택됨)")

    def _on_file_list_failed(self, msg: str):
        self.load_files_btn.setEnabled(True)
        self.load_files_btn.setText("📋  파일 목록 불러오기")
        QMessageBox.critical(self, "파일 목록 불러오기 실패", msg)

    def _set_all_file_checked(self, checked: bool):
        state = Qt.Checked if checked else Qt.Unchecked
        for i in range(self.file_select_list.count()):
            self.file_select_list.item(i).setCheckState(state)

    def _clear_file_selection(self):
        """선택 목록을 지워 다음 다운로드부터는 다시 전체/필터 방식으로 받는다."""
        self.file_select_list.clear()
        self.file_select_list.setVisible(False)
        self.available_file_sizes = {}
        self.file_select_status.setText("")
        for b in (self.select_all_btn, self.deselect_all_btn, self.clear_selection_btn):
            b.setVisible(False)

    def _get_selected_files(self):
        """체크된 파일명 리스트. 목록을 불러온 적이 없으면 None
        (기존 방식대로 저장소 전체 + 확장자 필터 적용)."""
        if self.file_select_list.count() == 0:
            return None
        return [
            self.file_select_list.item(i).data(Qt.UserRole)
            for i in range(self.file_select_list.count())
            if self.file_select_list.item(i).checkState() == Qt.Checked
        ]

    # =========================================================================
    # 다운로드 시작 / 중지 / 일시정지
    # =========================================================================

    def start_download(self):
        repo_id    = self.repo_id_edit.text().strip()
        local_dir  = self.save_dir_edit.text().strip()
        mode_idx   = self.mode_group.checkedId()
        mode       = {0: "normal", 1: "fast", 2: "multipart"}.get(mode_idx, "normal")
        token      = self.token_edit.text().strip()
        mirror     = "huggingface.co" if self.mirror_group.checkedId() == 0 else "hf-mirror.com"
        filter_ext = [x.strip() for x in self.filter_edit.text().split(",") if x.strip()]
        try:
            speed_limit_mb = float(self.speed_limit_edit.text())
        except Exception:
            speed_limit_mb = 0

        if not repo_id:
            QMessageBox.warning(self, "입력 오류", "Repository ID 를 입력하세요.")
            return

        # [파일 선택] 목록을 불러온 상태라면 체크된 파일만, 아니면 기존 방식(전체+필터)
        selected_files = self._get_selected_files()
        if selected_files is not None and len(selected_files) == 0:
            QMessageBox.warning(self, "선택 오류", "최소 하나의 파일을 선택하세요.")
            return

        self.is_downloading = True
        self.file_sizes     = {}
        self.file_widgets   = {}
        self.start_time     = time.monotonic()
        self._speed_samples.clear()

        self.download_btn.setEnabled(False)
        self.pause_btn.setEnabled(True)
        self.pause_btn.setText("⏸")
        self.stop_btn.setEnabled(True)
        self.load_files_btn.setEnabled(False)
        self.progress_bar.setValue(0)
        if selected_files is not None:
            self.status_label.setText(f"선택한 {len(selected_files)}개 파일 다운로드 준비 중...")
        else:
            self.status_label.setText("파일 목록 가져오는 중...")

        self.thread = QThread(self)
        self.worker = DownloadWorker(
            repo_id, local_dir, mode, token, mirror,
            filter_ext, speed_limit_mb, self._completed_log,
            selected_files=selected_files)
        self.worker.moveToThread(self.thread)

        self.thread.started.connect(self.worker.run)
        self.worker.file_list_ready.connect(self._on_file_list_ready)
        self.worker.status_changed.connect(self.status_label.setText)
        self.worker.current_file_changed.connect(self.current_file_label.setText)
        self.worker.finished.connect(self._on_download_finished)
        self.worker.finished.connect(self.thread.quit)
        self.thread.finished.connect(self.thread.deleteLater)

        self.thread.start()
        self._progress_timer.start()

    def _on_file_list_ready(self, files: list):
        self._init_file_list(files)

    def toggle_pause(self):
        if self.worker is None:
            return
        if self.worker.ctrl.paused:
            self.worker.ctrl.resume()
            self.pause_btn.setText("⏸")
            self.status_label.setText("재개 중...")
        else:
            self.worker.ctrl.pause()
            self.pause_btn.setText("▶")
            self.status_label.setText("⏸  일시정지")

    def stop_download(self):
        if self.worker is None:
            return
        self.worker.ctrl.request_stop()
        self.status_label.setText("⏹  중지 중...")

    def _on_download_finished(self, success: bool, message: str):
        self.is_downloading = False
        self._progress_timer.stop()

        if success:
            self._notify("HF Downloader — 완료", message)
        else:
            self._notify("HF Downloader — 중지/실패", message)

        self.download_btn.setEnabled(True)
        self.pause_btn.setEnabled(False)
        self.pause_btn.setText("⏸")
        self.stop_btn.setEnabled(False)
        self.load_files_btn.setEnabled(True)
        self.current_file_label.setText("")
        self.status_label.setText("✅ 완료" if success else "⛔ 중지 / 실패")

        if success:
            QMessageBox.information(self, "완료", message)
        else:
            QMessageBox.critical(self, "중지 / 오류", message)

    # =========================================================================
    # 진행 tick — 이동 평균 속도 + 파일별 진행바 갱신 (QTimer, 메인 스레드)
    # =========================================================================

    def _tick_progress(self):
        if self.worker is None:
            return
        now     = time.monotonic()
        elapsed = now - self.start_time
        if elapsed <= 0:
            return

        with self.worker._bytes_lock:
            downloaded = self.worker.downloaded_bytes
            total      = self.worker.total_bytes
            file_snap  = dict(self.worker.file_downloaded)

        self.file_sizes = self.worker.file_sizes

        self._speed_samples.append((now, downloaded))
        while (len(self._speed_samples) > 1
               and now - self._speed_samples[0][0] > SPEED_WINDOW_SECS):
            self._speed_samples.popleft()

        if len(self._speed_samples) >= 2:
            t0, b0 = self._speed_samples[0]
            t1, b1 = self._speed_samples[-1]
            w_elapsed = t1 - t0
            speed     = (b1 - b0) / w_elapsed if w_elapsed > 0 else 0
        else:
            speed = downloaded / elapsed

        if total > 0:
            progress  = min(downloaded / total, 1.0)
            remaining = max(total - downloaded, 0)
            eta       = remaining / speed if speed > 0 else 0
        else:
            progress = 0
            eta      = 0

        recv_mb  = downloaded / (1024 * 1024)
        total_mb = total      / (1024 * 1024)
        spd_mb   = speed      / (1024 * 1024)

        self.progress_bar.setValue(int(progress * 100))
        self.speed_label.setText(f"⬇  {spd_mb:.2f} MB/s   {recv_mb:.1f} / {total_mb:.1f} MB")
        self.time_label.setText(f"경과 {int(elapsed)}s  |  ETA {int(eta)}s")
        self._update_file_rows(file_snap)

    # =========================================================================
    # 기타 UI 헬퍼
    # =========================================================================

    def browse_folder(self):
        d = QFileDialog.getExistingDirectory(self, "저장 폴더 선택", self.save_dir_edit.text())
        if d:
            self.save_dir_edit.setText(d)

    def toggle_token_visibility(self):
        if self.token_edit.echoMode() == QLineEdit.Password:
            self.token_edit.setEchoMode(QLineEdit.Normal)
            self.eye_btn.setText("🙈")
        else:
            self.token_edit.setEchoMode(QLineEdit.Password)
            self.eye_btn.setText("👁")

    # =========================================================================
    # 설정 로드 / 저장 — 토큰은 keyring 우선
    # =========================================================================

    def load_config(self):
        cfg = {}
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
            except Exception:
                pass

        self.repo_id_edit.setText(cfg.get("repo_id", ""))
        self.save_dir_edit.setText(cfg.get(
            "save_dir", os.path.join(os.path.expanduser("~"), "Downloads")))
        self.filter_edit.setText(cfg.get("filter", ""))

        if cfg.get("mirror", "huggingface.co") == "hf-mirror.com":
            self.mirror_group.button(1).setChecked(True)
        else:
            self.mirror_group.button(0).setChecked(True)

        saved_mode = cfg.get("download_mode", 0)
        if isinstance(saved_mode, int) and self.mode_group.button(saved_mode) is not None:
            self.mode_group.button(saved_mode).setChecked(True)

        magnet_enabled = cfg.get("magnet_enabled", True)
        self.magnet_enabled = magnet_enabled
        self.magnet_action.setChecked(magnet_enabled)

        if "pos_x" in cfg and "pos_y" in cfg:
            self.move(cfg["pos_x"], cfg["pos_y"])

        if KEYRING_AVAILABLE:
            token = _keyring.get_password(KEYRING_SERVICE, KEYRING_USER) or ""
        else:
            token = cfg.get("token", "")
        self.token_edit.setText(token)

    def save_config(self):
        token = self.token_edit.text()

        if KEYRING_AVAILABLE:
            try:
                _keyring.set_password(KEYRING_SERVICE, KEYRING_USER, token)
            except Exception:
                pass

        mirror = "hf-mirror.com" if self.mirror_group.checkedId() == 1 else "huggingface.co"
        cfg = {
            "repo_id":         self.repo_id_edit.text(),
            "save_dir":        self.save_dir_edit.text(),
            "filter":          self.filter_edit.text(),
            "mirror":          mirror,
            "download_mode":   self.mode_group.checkedId(),
            "pos_x":           self.x(),
            "pos_y":           self.y(),
            "magnet_enabled":  self.magnet_enabled,
        }
        if not KEYRING_AVAILABLE:
            cfg["token"] = token

        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=4, ensure_ascii=False)

    def closeEvent(self, event):
        self.save_config()
        super().closeEvent(event)


def main():
    # [Fix 22] Windows 는 python.exe 로 실행된 창의 작업표시줄 아이콘을
    # 인터프리터 기본 아이콘으로 묶어버린다. 별도의 AppUserModelID 를
    # 지정하면 창 아이콘(app_icon.ico)이 작업표시줄에 올바르게 표시된다.
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "hf_downloader_pro.gui.1")
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setStyleSheet(STYLE_SHEET)
    if os.path.exists(ICON_PATH):
        app.setWindowIcon(QIcon(ICON_PATH))

    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
