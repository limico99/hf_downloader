## 소개

**HF Downloader Pro**는 Hugging Face(huggingface.co)에 올라온 모델·데이터셋 저장소의 파일을
GUI에서 손쉽게 내려받을 수 있도록 만든 도구입니다. 대용량 모델 파일 다운로드 중 자주
발생하는 문제(끊김, 이어받기 실패, 느린 속도)를 해결하는 데 초점을 맞췄습니다.

- **PySide6(Qt6)** 기반의 모던 다크 테마 GUI
- IDM 스타일의 **멀티파트 병렬 다운로드**로 대용량 파일도 빠르게
- 끊긴 지점부터 정확히 이어받는 **Range 기반 이어받기**
- 완료된 파일은 **자동으로 건너뛰는 이력 관리**

## 스크린샷

> `app_icon.png` 를 참고하세요. (실행 화면 스크린샷은 저장소에 별도로 추가해 주세요)

## 주요 기능

- **3가지 다운로드 모드**
  - `Normal` — 파일을 하나씩 순차적으로 다운로드 (가장 안정적)
  - `Fast` — 여러 파일을 동시에(최대 4개) 병렬 다운로드
  - `Multipart` — 50MB 이상, Range를 지원하는 큰 파일을 8개 조각으로 나눠 동시에
    받은 뒤 하나로 합치는 IDM 방식 다운로드
- **안전한 이어받기** — 다운로드 중단 후 재실행 시 `Accept-Ranges` 및 `206 Partial
  Content` 응답을 확인해, 서버가 Range를 지원하지 않으면 손상 없이 처음부터 다시 받습니다.
- **완료 이력 자동 스킵** — 동일 저장소를 다시 받을 때 이미 완료된 파일은 건너뜁니다
  (`hf_completed_files.json`).
- **미러 서버 선택** — `huggingface.co` 또는 `hf-mirror.com` 중 선택 가능.
- **파일 필터 / 속도 제한** — 확장자 필터(`.safetensors,.bin` 등)와 다운로드 속도
  제한(MB/s) 지원.
- **파일별 진행률 패널** — 전체 진행률과 별개로 각 파일의 다운로드 진행 상황을
  개별적으로 확인할 수 있습니다.
- **일시정지 / 재개 / 중지** 지원.
- **토큰 안전 저장** — `keyring`이 설치되어 있으면 OS 키체인에 토큰을 저장하고,
  없으면 설정 파일(JSON)에 평문으로 저장합니다.
- **OS 알림** — `plyer`가 설치되어 있으면 다운로드 완료/중단 시 시스템 알림을 띄웁니다.
- **창 자석(스냅) 기능** — 창을 화면 가장자리로 드래그하면 자동으로 달라붙습니다.
- **도킹된 사용법 창** — 메인 창 옆에 자동으로 붙는 사용법 가이드 창 (설정에서 켜고 끌 수 있음).
- **설정 자동 저장** — 마지막 저장소 ID, 저장 경로, 필터, 미러, 창 위치 등을 다음
  실행 시에도 그대로 복원합니다.

## 요구 사항

- Windows 10 / 11
- Python 3.9 이상
- 필수 패키지: `PySide6`, `requests`, `huggingface_hub`
- 선택 패키지: `keyring`(토큰 안전 저장), `plyer`(OS 알림)

## 설치 및 실행

### 방법 1 — 배치 파일로 실행 (권장)

`hf_downloader.bat` 을 더블클릭하면 Python 설치 여부와 필수 패키지를 자동으로
확인하고, 없으면 `requirements.txt` 기준으로 설치한 뒤 프로그램을 실행합니다.

```bat
hf_downloader.bat
```

### 방법 2 — 직접 실행

```bash
pip install -r requirements.txt
python hf_downloader.py
```

## 사용법

1. **Hugging Face Repository ID** 에 다운로드할 저장소를 입력합니다.
   예) `ACE-Step/acestep-v15-xl-sft`
2. 비공개 저장소이거나 접근 제한이 있다면 **HuggingFace Token** 을 입력합니다.
3. **Save Destination Path** 에서 저장할 폴더를 지정합니다.
4. 필요하면 **File Filter** 에 확장자를 쉼표로 구분해 입력합니다.
5. **Download Mode** 를 선택하고 **▶ DOWNLOAD START** 버튼을 누릅니다.

더 자세한 사용법은 앱 실행 후 메뉴에서 **도움말 → 사용법** 을 확인하세요.

## 프로젝트 구조

```
.
├── hf_downloader.py             # 메인 애플리케이션 (PySide6 GUI + 다운로드 엔진)
├── hf_downloader.bat            # Windows 실행/의존성 설치 스크립트
├── requirements.txt             # 필수/선택 패키지 목록
├── app_icon.ico / app_icon.png  # 애플리케이션 아이콘
├── hf_downloader_config.json    # 실행 시 자동 생성되는 설정 파일 (Git 추적 제외 권장)
└── hf_completed_files.json      # 실행 시 자동 생성되는 다운로드 완료 이력 (Git 추적 제외 권장)
```

## .gitignore 권장 항목

설정 파일과 완료 이력, 캐시 파일은 사용자별 로컬 상태이므로 저장소에 커밋하지 않는
것을 권장합니다.

```gitignore
hf_downloader_config.json
hf_completed_files.json
__pycache__/
*.pyc
```

## 라이선스

이 저장소에는 아직 라이선스가 지정되어 있지 않습니다. 배포 전 원하는 라이선스
(MIT, Apache-2.0 등)를 선택해 `LICENSE` 파일을 추가하세요.
