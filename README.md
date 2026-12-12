# 제조 현장 품질 판단 지원 AI Agent

Manufacturing Quality Decision Support AI Agent

국민대학교 경영대학원 AI빅데이터 MBA
AI Agent 기말 개인 프로젝트

- 개발자: 홍대훈
- 웹서비스: https://agent.dhailab.com

## 프로젝트 목적

반도체 제조 현장에서 품질 이상 발생 시
계측 데이터, 불량률, 설비 알람, 과거 RCA 사례를
종합적으로 분석하고 담당자의 판단을 지원합니다.

모든 데이터는 교육용 가상데이터입니다.

## 주요 기능

- 자연어 기반 품질 분석
- LLM 기반 분석 도구 선택 및 실행
- PostgreSQL 데이터 조회
- 설비별 품질 및 불량률 비교
- 품질 추세 시각화
- 과거 RCA 사례 검색
- 근거 데이터 검토 및 분석 보고서 생성
- 미등록 공정 조회 차단

## 시스템 구성

사용자 -> Streamlit -> AI Agent -> OpenAI API
                         |
                  Python 분석 도구
                         |
                     PostgreSQL

## 기술 스택

- Python
- Streamlit
- OpenAI API
- PostgreSQL 16
- Pandas / Altair
- AWS EC2
- Cloudflare

## Quick Start

Ubuntu 또는 Windows WSL 환경을 기준으로 합니다.

### 1. Python 환경 구성

    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt

### 2. PostgreSQL 설치

PostgreSQL 16을 설치하고 실행합니다.

### 3. 교육용 데이터베이스 생성

아래 명령은 신규 실습 환경에서만 실행합니다.
기존 운영 데이터베이스에서는 실행하지 않습니다.

    sudo -u postgres createdb quality_agent
    sudo -u postgres createuser --pwprompt agent_reader

### 4. 데이터 초기화

    sudo -u postgres psql -d quality_agent -v ON_ERROR_STOP=1 < sql/01_demo_database.sql
    sudo -u postgres psql -d quality_agent -v ON_ERROR_STOP=1 < sql/02_refresh_demo_dates.sql

### 5. 읽기 전용 조회 권한 설정

    sudo -u postgres psql -d quality_agent -c "GRANT CONNECT ON DATABASE quality_agent TO agent_reader;"
    sudo -u postgres psql -d quality_agent -c "GRANT USAGE ON SCHEMA public TO agent_reader;"
    sudo -u postgres psql -d quality_agent -c "GRANT SELECT ON ALL TABLES IN SCHEMA public TO agent_reader;"

### 6. 환경변수 설정

    cp .env.example .env

.env 파일에 본인의 OpenAI API Key와
agent_reader의 DB 비밀번호를 입력합니다.

필요하면 LLM_MODEL에 사용 가능한
도구 호출 지원 모델명을 지정합니다.

    set -a
    source .env
    set +a

API 사용에 따른 비용이 발생할 수 있습니다.

### 7. 웹서비스 실행

    streamlit run app.py --server.address 127.0.0.1 --server.port 8501

브라우저에서 http://localhost:8501 접속

## 시연 질문

1. 최근 7일간 산화 공정(FUR)의 품질 이상 현황과
   원인을 종합적으로 분석해 줘.

2. 최근 7일간 식각 공정(ETCH)의
   설비별 불량률을 비교해 줘.

3. 최근 7일간 포토 공정(PHOTO)의
   품질 이상 현황을 분석해 줘.

## 분석 안전장치

- 등록된 공정 범위 내 데이터 조회
- 품질 집계 결과 일치 여부 확인
- 조회하지 않은 데이터를 정상 또는 0으로 판단하지 않음
- 관측 사실과 원인 후보 구분
- 최종 품질 판단은 현장 담당자가 수행

## 한계 및 향후 개선

현재 교육용 가상데이터 기반의 PoC입니다.
실제 제조 현장 적용 전 데이터 연계,
접근권한 검증 및 분석 신뢰성 평가가 필요합니다.

본 프로젝트는 자동 설비 제어가 아닌
전문가의 의사결정 지원을 목적으로 합니다.
