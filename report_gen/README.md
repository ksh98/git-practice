# 로컬 LLM 기반 연간 보고서 자동 생성기

작년 발표 자료(PPT)와 최종 보고서(HWP/PDF), 그리고 올해 발표 PPT를 입력받아,
**작년 보고서의 문체·구조를 계승한 올해 보고서 초안**(`.md` → `.docx`)을
로컬 LLM(LM Studio)으로 생성하는 PySide6 데스크톱 프로그램입니다.

HWP 최종 변환은 사용자가 한컴오피스에서 수행하며, 프로그램은 DOCX까지 생성합니다.

---

## 화면 미리보기

| 메인 창 (Step 1) | Step 4 목차 편집기 | Step 5 섹션 목록 |
|---|---|---|
| ![main](docs/screenshot_main.png) | ![toc](docs/screenshot_toc.png) | ![sections](docs/screenshot_sections.png) |

---

## 요구 환경

- **OS**: Windows 10/11 (권장). Linux/macOS에서도 기동·테스트 가능.
- **Python**: 3.10 이상
- **LLM 서빙**: [LM Studio](https://lmstudio.ai/) — OpenAI 호환 API
  (기본 `http://localhost:1234/v1`)
- **주 사용 모델**: Qwen2.5-32B-Instruct Q6_K 등 (LM Studio에서 사전 로드)
- **한컴오피스**: HWP↔PDF 변환용 (선택). 없으면 LibreOffice 또는 수동 변환.
- **Pandoc**: DOCX 변환용 (선택). 없으면 `final_report.md`까지 생성.

---

## 설치 (30분 이내 목표)

```bash
# 1) 저장소를 받은 뒤 report_gen 폴더로 이동
cd report_gen

# 2) 가상환경 (권장)
python -m venv .venv
# Windows:  .venv\Scripts\activate
# Linux/mac: source .venv/bin/activate

# 3) 의존성 설치
pip install -r requirements.txt

# (선택) DOCX 변환용 pandoc
#   Windows:  choco install pandoc   또는 https://pandoc.org/installing.html
#   Linux:    sudo apt install pandoc
#   macOS:    brew install pandoc
```

### LM Studio 설정

1. LM Studio를 실행하고 원하는 모델(예: `qwen2.5-32b-instruct`)을 로드합니다.
2. **Local Server** 탭에서 서버를 시작합니다 (기본 포트 1234).
3. 프로그램 좌측 사이드바의 **Base URL / Model** 을 LM Studio에 표시된 값과 맞춘 뒤
   **연결 테스트** 버튼으로 확인합니다.

> LM Studio가 실행 중이 아니어도 프로그램은 정상 기동합니다. 연결 실패 시 상태
> 라벨에만 "연결 실패"가 표시됩니다.

---

## 실행

```bash
# report_gen의 상위 폴더(저장소 루트)에서:
python -m report_gen.main
```

---

## 사용 순서

1. **좌측 사이드바** 에서 프로젝트명·워크스페이스 경로·LM Studio 설정을 입력하고,
   입력 파일 3개(작년 PPT / 작년 HWP·PDF / 올해 PPT)를 선택합니다.
2. 상단 **전체 파이프라인 실행** 을 누르면 Step 1→7이 순차 실행됩니다.
   개별 단계만 실행하려면 각 탭의 **실행** 버튼을 사용합니다.
3. **Step 4 (목차 설계)** 완료 후 트리에서 목차를 검토·수정하고
   **"검토 완료, 다음 단계 진행"** 을 눌러야 Step 5로 넘어갑니다.
4. **Step 5** 에서 각 섹션 초안이 생성됩니다. 문제가 있는 섹션은 옆의 **재생성**
   버튼으로 개별 재생성할 수 있습니다.
5. **Step 6** 에서 각 섹션의 환각·연도 혼동·스타일 이탈이 검증되어
   "문제 없음 / N개 이슈" 로 표시됩니다.
6. **Step 7** 통합 후 `output/final_report.md` (및 pandoc이 있으면 `.docx`)가
   생성됩니다. **워크스페이스 열기** 로 결과 폴더를 확인하세요.

### 재개 / 부분 재실행

- 각 단계 산출물이 파일로 저장되므로 프로그램을 껐다 켜도 다음 단계부터 이어서
  실행할 수 있습니다.
- Step 5는 섹션 단위로 재생성됩니다.

---

## 파이프라인 7단계

| 단계 | 이름 | 산출물 |
|---|---|---|
| 1 | 파싱 | `input/*`, 파싱 캐시 JSON |
| 2 | 마크다운 정규화 | `work/last_ppt.md`, `work/last_hwp.md`, `work/this_ppt.md` |
| 3 | 작년 매핑 | `work/last_mapping.json` |
| 4 | 올해 목차 설계 | `work/this_toc.json` (사용자 검토·확정) |
| 5 | 섹션별 생성 | `drafts/{section_id}.md` |
| 6 | 자체 검증 | `verify/{section_id}.md` |
| 7 | 통합 | `output/final_report.md` / `.docx` |

---

## 워크스페이스 구조

```
{workspace_root}/{project_name}/
├── input/     # 원본 3파일 복사본 + HWP→PDF 변환본
├── work/      # 정규화 마크다운, 매핑 JSON, 목차 JSON
├── drafts/    # 섹션별 초안
├── verify/    # 섹션별 검증 결과
├── output/    # final_report.md / .docx
├── logs/      # {timestamp}.log
└── config.json
```

---

## 코드 구조

```
report_gen/
├── main.py                 # 엔트리 포인트
├── gui/                    # PySide6 GUI (pipeline을 import하지 않는 계층)
│   ├── main_window.py      #   메인 창 (툴바/탭/상태바/워커 관리)
│   ├── sidebar.py          #   좌측 사이드바
│   ├── step_panel.py       #   단계 공통 위젯
│   ├── toc_editor.py       #   Step 4 목차 트리 편집기
│   ├── section_list.py     #   Step 5/6 섹션 목록
│   ├── worker.py           #   QThread 워커 + Qt 로그 핸들러
│   └── fonts.py            #   한글 폰트 자동 감지
├── pipeline/               # Qt-free 코어 (mock LLM으로 완전 테스트됨)
│   ├── llm_client.py       #   LM Studio 래퍼 (재시도/JSON/컨텍스트/취소)
│   ├── parsers.py          #   Step 1: PPT/PDF/HWP 파싱
│   ├── normalize.py        #   Step 2: 청킹 정규화
│   ├── mapping.py          #   Step 3·4: 매핑 / 목차
│   ├── generator.py        #   Step 5
│   ├── verifier.py         #   Step 6
│   ├── integrator.py       #   Step 7
│   └── runner.py           #   7단계 오케스트레이터
├── prompts/                # 8개 프롬프트 .txt (사용자가 직접 수정 가능)
├── utils/                  # config / workspace / logger / prompt_loader / md_utils
├── tests/                  # pytest (fixtures는 코드로 생성)
├── docs/                   # 스크린샷 + pytest 출력 + 캡처 스크립트
├── requirements.txt
└── pyproject.toml          # black/ruff/pytest 설정
```

**설계 원칙**: `pipeline`/`utils`는 PySide6를 import하지 않습니다. 덕분에 LM Studio나
디스플레이 없이도 전체 파이프라인을 mock LLM으로 테스트할 수 있습니다
(`tests/test_integration.py`).

---

## 프롬프트 수정

모든 LLM 프롬프트는 `prompts/*.txt`에 있으며 `str.format()`으로 변수를 치환합니다.
규칙(자료 밖 금지, 스타일 계승, 연도 병기, JSON 형식 등)을 그대로 반영했으며,
사용자가 파일만 수정해 튜닝할 수 있습니다. (첫 줄 `[TASK:...]` 표식은 라우팅용이며
그대로 두는 것을 권장합니다.)

---

## 테스트

```bash
cd report_gen
pytest tests/        # 또는 pytest -v
```

- 실제 LM Studio 없이 mock으로 전체 파이프라인을 검증합니다.
- 픽스처(PPT/PDF)는 `tests/fixtures/generate.py`가 실행 시점에 생성합니다.
- 최신 실행 결과: `docs/pytest_output.txt` (**34 passed**).
- DOCX 변환 테스트는 pandoc이 설치된 환경에서만 실행되고, 없으면 자동으로 건너뜁니다
  (실제 pandoc 환경에서 유효한 OOXML 패키지 생성까지 검증함).

### 코드 스타일 검사 (ruff / black)

```bash
pip install ruff black          # 개발 도구
ruff check report_gen           # 린트 (통과)
black --check report_gen        # 포맷 (통과). 라인 길이 100, pyproject.toml에 설정
```

---

## 트러블슈팅

| 증상 | 원인 / 해결 |
|---|---|
| 연결 테스트 "연결 실패" | LM Studio 서버 미실행 또는 Base URL 불일치. 포트/모델명 확인. |
| HWP 변환 실패 다이얼로그 | 한컴오피스·LibreOffice 모두 없음 → 한컴에서 직접 PDF 저장 후 재선택. |
| DOCX가 안 생김 | pandoc 미설치. `pip install pypandoc_binary`(pandoc 내장) 또는 시스템 pandoc 설치. 그래도 `final_report.md`는 항상 생성됨 → 워드/한컴에서 수동 변환 가능. |
| 한글이 네모(□)로 표시 | 한글 폰트 없음. Windows 맑은 고딕 / Linux `fonts-nanum` 설치. |
| "컨텍스트 초과" 경고 | 입력이 모델 컨텍스트보다 큼. 사이드바 Context len을 모델에 맞게 조정하면 |
|  | Step 2가 자동으로 더 잘게 청킹합니다. |
| 긴 LLM 호출 취소 | 상단 **중단** 버튼 → 다음 재시도 지점에서 협조적으로 취소됩니다. |
| `ModuleNotFoundError: report_gen` | 저장소 루트(= `report_gen`의 상위)에서 실행하세요. |

---

## 주요 설계 결정 (판단 사유)

- **`--reference-doc` 스타일 계승**: 작년 HWP를 미리 DOCX로 변환해 두고 사이드바
  `reference_docx_path`에 지정하면 Step 7에서 pandoc `--reference-doc`으로 서식을
  계승합니다.
- **JSON만 넣는 매핑/목차**: Step 3·4는 전체 문서가 아니라 *인덱스*(id+제목+키워드)만
  LLM에 전달해 토큰을 아끼고 환각을 줄입니다.
- **연도 병기·자료 밖 금지**: 생성 프롬프트에 (2024년 자료)/(2025년 자료) 병기와
  `[추가 조사 필요]` 규칙을 명시했습니다.
- **재개 가능성 우선**: 단계 간 통신은 항상 파일을 경유합니다. 이로써 중단/재시작이
  자연스럽게 지원됩니다.
