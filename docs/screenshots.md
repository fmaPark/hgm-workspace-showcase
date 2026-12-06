# hgm_workspace 화면

운영 중인 서비스 화면입니다. 회원 이름과 이메일은 가렸습니다.

![hgm_workspace 소개: 회의록 목록, 학습, 전자결재 화면](images/hgm-cover.webp)

## 권한 제어

관련 코드: [README 3. 권한 제어](../README.md#3-권한-제어)

![권한 세트 관리 화면](images/hgm-perm-set.webp)

권한 세트 관리 · 기능 권한을 세트 단위로 묶어 역할에 할당

![역할 상세 화면](images/hgm-role.webp)

역할 상세 · 소속 · 직무 · 직책 · 회원 상태 조건에 맞는 회원에게 권한 자동 배정

![조직도 관리 화면](images/hgm-org.webp)

조직도 관리 · 팀 · 파트별 Google Drive 폴더와 Plane 프로젝트 연결, 구성원 배정 시 외부 도구 권한 자동 부여

## 전자결재

관련 코드: [README 5. 전자결재](../README.md#5-전자결재)

![기안 작성 화면](images/hgm-form.webp)

기안 작성 · JSON Schema 양식 기반 입력 폼과 필수 항목 검증

![결재선 양식 수정 화면](images/hgm-approval-line.webp)

결재선 양식 · 기안자 기준 동적 결재권자(팀장 · 본부장)와 고정 직책(부회장 · 회장) 구분

## 회의록

관련 코드: [README 6. 회의록](../README.md#6-회의록)

![회의록 서비스 흐름: Discord 녹음, AI 요약, 할 일 등록](images/hgm-card-2.webp)

서비스 흐름 · Discord 음성 회의 녹음 → AI 요약(세 줄 요약 · 핵심 결정사항) → 업무 도구 할 일 등록(캡처 당시 Asana, 현재 Plane)

![회의록 목록 화면](images/hgm-meeting-list.jpg)

회의록 목록 · 본부 · 팀 · 파트 필터, 처리 상태(대기 · 처리중 · 변환완료 · 요약완료 · 실패)별 실행 버튼, 열람 범위 안의 회의록만 표시

![요약 설정 1단계 화면](images/hgm-meeting-stt.jpg)

요약 설정 1단계 · STT 모델 선택과 변환, 완료 후 재변환

![요약 설정 2 · 3단계 화면](images/hgm-meeting-summary-step.jpg)

요약 설정 2 · 3단계 · 프롬프트 선택 · 저장 후 AI 요약, 요약 완료 후 Plane 업로드 활성화 (프롬프트 내용은 가림)

![회의록 요약 설정 창](images/hgm-meeting.webp)

실패 처리 · 1단계 STT 변환 완료, 실패한 2단계 AI 요약만 재실행
