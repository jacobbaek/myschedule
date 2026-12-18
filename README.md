# myschedule

Flask + SQLite 기반의 개인용 주간 일정 / 할 일 웹앱입니다.

## 주요 기능

- Google 캘린더 스타일의 월~일 주간 달력과 24시간 시간표
- 접속한 브라우저의 현지 날짜·시간대 기준으로 이번 주 표시
- 오늘 / 이전 주 / 다음 주 / 날짜 선택으로 이동
- 날짜 또는 30분 단위 시간 칸을 클릭해 등록, 분 단위 시작·종료 시간 지정
- 일정 / 할 일 구분, 6가지 색상, 메모, 할 일 완료 처리
- 등록한 항목 클릭으로 수정·삭제, 겹치는 일정 나란히 표시
- SQLite 영구 저장, 작은 화면에서는 달력 가로 스크롤

**실제 Google 계정 연결이나 Google Calendar API 동기화는 하지 않습니다.**
시간은 선택한 날짜의 현지 시각으로 저장됩니다. 시간대 변경 시 자동 변환하지 않습니다.
자정을 넘는 일정은 날짜별로 나누어 등록하세요.
글꼴은 Google Fonts에서 불러오며, 네트워크가 없어도 기본 시스템 글꼴로 동작합니다.

## Docker 실행 (권장)

Docker와 Docker Compose가 설치된 환경에서:

```sh
docker compose up --build -d
```

<http://localhost:8000> 에 접속하세요.

```sh
docker compose down
```

컨테이너를 재생성해도 `schedule-data` 볼륨에 일정이 유지됩니다.
`docker compose down -v`는 저장된 일정까지 삭제하므로 주의하세요.
컨테이너는 비루트 사용자와 Gunicorn으로 실행됩니다.
기본 포트는 로컬 컴퓨터에서만 접근할 수 있도록 바인딩되어 있습니다.

## 로컬 개발

Python 3.11 이상을 권장합니다.

```sh
python -m venv .venv
```

가상환경 활성화:

```sh
# Linux / macOS
source .venv/bin/activate
# Windows PowerShell
.venv\Scripts\Activate.ps1
```

```sh
pip install -r requirements.txt
python app.py
```

Windows에서는 Gunicorn을 사용할 수 없으므로 로컬 개발 시 `pip install "Flask>=3.1,<4"`로 Flask만 설치하세요.
<http://localhost:8000> 에서 확인할 수 있습니다. 기본 DB는 `instance/myschedule.db`입니다.
환경 변수 `DATABASE_PATH`로 다른 저장 경로를 지정할 수 있습니다.

## 테스트

```sh
python -m unittest discover -s tests -v
```

등록·수정·삭제, 서버 재생성 후 저장 유지, 조회 범위, 입력 유효성 검사를 검증합니다.

## 사용 범위

로그인·사용자별 분리 기능이 없는 **개인용 / 신뢰할 수 있는 로컬 환경용** 앱입니다.
접속 가능한 사용자는 모든 일정을 조회·수정·삭제할 수 있으므로 인터넷에 직접 공개하지 마세요.
외부 공개에는 별도 인증과 HTTPS 구성이 필요합니다.
DB 백업은 실행 중인 DB 파일만 복사하지 말고 SQLite backup 기능 또는 서버 중지 후 복사를 사용하세요.
