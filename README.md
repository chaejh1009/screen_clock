# 풍경 시계

사진 위에 24시간제 현재 시각과 날짜를 표시합니다. 풍경 사진과 블로그 회고 안내, 5기 환영 사진, 캠퍼스 운영시간 안내, 직접 등록한 사진이 20초 간격으로 순환합니다. 시간과 영문 지역명에는 주황색 Jost 글꼴을 사용합니다. [Jost 글꼴](https://github.com/indestructible-type/Jost)

## 사진과 멘트 등록

PC나 Mac에서 프로젝트 폴더를 열고 다음 명령을 실행합니다. 파이썬 표준 라이브러리만 사용합니다.

```sh
python3 start.py --serve
```

[사진 관리](http://127.0.0.1:8000/manage.html)에서 **새 사진 업로드**를 선택하고 JPG, PNG, WebP 파일과 멘트를 입력합니다. 사진은 한 장당 10MB까지, 멘트는 240자까지 등록할 수 있습니다. 미리보기에서 시계를 끌거나 원하는 위치를 누릅니다. 가로·세로 슬라이더로도 위치를 정할 수 있습니다.

**슬라이드 추가**를 누르면 사진이 재생 목록에 들어갑니다. **이 사진으로 시계 보기**를 누르면 해당 사진부터 재생합니다. 기존 사진은 **편집할 사진**에서 골라 멘트와 위치를 바꾸고 **변경 저장**을 누릅니다. **기본 위치로**를 누르면 사진의 기본 배치를 복원합니다.

업로드한 사진 원본과 설정은 서버의 `data/slides.sqlite3`에 저장됩니다. 서버를 다시 시작해도 유지되며, 다른 폴더를 쓰려면 `--data-dir`로 지정합니다. 열려 있는 시계는 20초마다 목록을 갱신합니다.

## 라즈베리파이에서 실행

Raspberry Pi OS Lite에서 모니터와 키보드를 연결하고 텍스트 콘솔에 로그인합니다. 처음 한 번은 Cage와 Chromium을 설치합니다.

```sh
sudo apt update && sudo apt install cage chromium
```

프로젝트 폴더를 라즈베리파이에 복사한 뒤, 그 폴더에서 일반 사용자로 실행합니다.

```sh
python3 start.py
```

이 명령으로 Cage가 Chromium에 전체 화면 시계를 띄우고 사진 관리 서버가 8000번 포트에서 같은 네트워크의 접속을 받습니다. [Cage 실행 방식](https://github.com/cage-kiosk/cage)

`Esc`를 누르거나 화면 오른쪽 위의 **종료** 버튼을 누르면 브라우저와 웹 서버가 닫히고 콘솔로 돌아갑니다.

시각은 브라우저를 실행한 기기의 시스템 시각과 시간대를 따릅니다. 사진과 글꼴, 기본 회고 안내가 포함되어 인터넷 연결 없이도 화면이 표시됩니다.

## 회고 안내 동기화

GitHub `main`의 `public/review.json`을 수정하면 키오스크 서버가 시작할 때와 실행 중 10분마다 새 안내를 가져옵니다. 시작 직후에는 동봉된 안내를 사용할 수 있고, 갱신에 실패하면 현재 안내를 계속 표시합니다. 새 안내는 다음 회고 장면에서 표시됩니다.

`project`에 작성 항목을, `publication`에 발행 기준을 적습니다. 제목 예시를 표시하려면 `publication.title`에 문구를 넣습니다.

## 같은 네트워크에서 접속

라즈베리파이에서 `python3 start.py`를 실행한 뒤 `hostname -I`로 IP 주소를 확인합니다. 같은 네트워크의 휴대폰이나 PC에서 `http://라즈베리파이_IP:8000/manage.html`을 열면 사진을 등록하고 편집할 수 있습니다.

키오스크 없이 웹 서버만 같은 네트워크에 열려면 다음과 같이 실행합니다.

```sh
python3 start.py --serve --host 0.0.0.0
```

다른 포트를 사용하려면 실행 명령에 `--port 8080`처럼 포트를 지정합니다.

## 사진과 전환 간격 변경

배포본에 포함할 기본 사진과 촬영지, 사진 순서는 `public/slides.json`에서 정합니다. `public/clock.js`의 `photoInterval`은 밀리초 단위입니다.

## 사진 출처

- 모레인 호수 · [Joshua Woroniecki](https://unsplash.com/photos/o5nOR7XVPZw)
- 로카곶 · [Ivan Jenic](https://unsplash.com/photos/mEIOTXJdcuQ)
- 소수스블레이 · [Jules Bassoleil](https://unsplash.com/photos/fZ7yYZIJcqA)
- 프로젝트 회고 노트 · [Clay Banks](https://unsplash.com/photos/n9AaeihA9HI)
- 취리히호 · [Christopher Politano](https://unsplash.com/photos/b3tCTbTfqdY)
- 제주 성산의 해안 · [N Riazi](https://unsplash.com/photos/RjD376jWJXQ)
- 키르큐펠의 오로라 · [Landon Arnold](https://unsplash.com/photos/PMdiRXbAbhY)
- 레드우드 숲 · [Zetong Li](https://unsplash.com/photos/iFTqbA-TGhs)
- 블로그 회고 작업 책상 · [Yen Vu](https://unsplash.com/photos/WroKnBdKWSI)

위 풍경과 회고 안내 사진은 [Unsplash 라이선스](https://unsplash.com/license)를 따릅니다. 글꼴 라이선스는 `public/fonts/`에 있습니다.

5기 환영 사진은 내장 ImageGen으로 만든 AI 오케스트레이션 실습 장면입니다. [실습 사진](public/photos/cohort-welcome.webp)

> 참조 사진의 넓은 구도와 따뜻한 창빛을 살린 16:9 AI 오케스트레이션 실습 현장 사진. 왼쪽 45%는 환영 문구를 올릴 차분한 그늘진 벽면으로 비워 둔다. 오른쪽 아래에는 두 성인 수강생이 노트북으로 실습하며 대형 모니터의 실행 결과를 함께 짚어 보는 모습을 담는다. 오른쪽 위를 채우는 모니터에는 ‘Orchestrator’가 ‘Research Agent’, ‘Code Agent’, ‘Review Agent’에 작업을 나누고 세 경로가 다시 ‘Result’로 모이는 흐름도를 큼직하게 표시한다. 짙은 남색 화면에 청록과 호박색 연결선, 또렷한 영문 라벨 다섯 개만 사용한다. 모니터와 흐름도가 잘 보이는 생생한 교육 현장 사진.

12월 11일 운영시간 안내는 내장 ImageGen으로 제작했습니다. [캠퍼스 운영시간 안내 이미지](public/photos/campus-hours-dec-11.png)

<details><summary>캠퍼스 운영시간 안내 이미지 생성 프롬프트</summary>

> 가로 16:9, 국내 캠퍼스 복도 모니터와 단체 채팅에 게시할 한국어 운영시간 공지 포스터 한 장. 왼쪽 약 57%에 따뜻한 아이보리 바탕과 짙은 남색 활자. 오른쪽은 12월 오후 창빛이 들어오는 현대적인 한국 교육 캠퍼스의 조용한 스터디 라운지 실사 사진. 오른쪽 아래는 어두운 남색 그림자로 차분하게 비워 나중에 주황색 실시간 시계가 들어갈 여백을 확보한다. 인쇄물처럼 정렬과 간격이 정돈된 편집 디자인. 제목과 본문 모두 화면 가장자리에서 넉넉히 띄운다. 제목은 굵은 한글 고딕, 날짜는 작은 주황색 강조, 운영시간 숫자는 가장 크고 진하게. 다음 문구만 오탈자 없이 정확하게 한 번씩 표기한다. 제목: ‘캠퍼스 운영시간 변경 안내’. 날짜: ‘12월 11일 (금요일)’. 시간: ‘08:30 – 18:00’. 본문: ‘이날은 방과 후 학습 및 프로젝트를 캠퍼스 안에서 진행하기 어렵습니다. 일정에 참고해 주세요.’ 본문은 읽기 좋게 여러 줄로 나눈다. 제목, 날짜, 시간, 본문이라는 지시용 라벨은 쓰지 않는다. 로고, 워터마크, 영문 장식 문구, 별도의 시계, 인물은 넣지 않는다.

</details>
