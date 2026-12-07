# WhereWe 화면

`WhereWe 화면 설계 v2` 의 37개 화면을 React + TypeScript + Vite 로 옮긴 것. 지금은 **가짜 데이터로만** 돈다.

## 실행

```bash
cd frontend
npm install
npm run dev   # http://localhost:5173
```

아무 이메일·비밀번호로 로그인된다. 왼쪽 아래 **데모** 버튼으로 진행자 / 참석자를 바꾸고, 공용 보드를 새 탭으로 연다.

- 역할은 탭마다 따로다. 진행자 탭, 참석자 탭, 공용 보드 탭을 같이 띄우면 진행자가 시작·종료할 때 나머지가 따라 넘어간다.
- 회의를 시작하면 가짜 대본(`src/data/script.ts`)이 2.5초에 한 줄씩 나오고, 줄에 붙은 결정·알림·요약이 같이 뜬다.

## 화면과 파일

| 설계 | 파일 |
|---|---|
| A1·A2 로그인·가입 | `pages/Auth.tsx` |
| A3·A11·B2·B7 홈 | `pages/Home.tsx` |
| A4 회의 준비 | `pages/Prepare.tsx` |
| A5·A6 진행자 회의·마무리 확인 | `pages/HostRoom.tsx` |
| B3~B6 참석자 대기·회의·더 물어보기·종료 | `pages/GuestRoom.tsx` |
| A7 초안 만드는 중 | `pages/Drafting.tsx` |
| A8~A10 회의록 작성·전체 발언·확정 | `pages/MinutesEdit.tsx`, `components/MinutesDoc.tsx`, `components/Transcript.tsx` |
| A12·B8 회의록 열람 | `pages/MinutesView.tsx` |
| C2~C5 공용 보드 | `pages/Board.tsx` |
| D3~D7 회의록 양식 | `pages/Templates.tsx` |

## 아직 가짜인 것

- 저장소: `src/data/store.ts` 가 브라우저 localStorage 에 둔다. 진짜 서버를 붙일 때 이 파일의 함수를 API 호출로 바꾼다.
- 회의 중 데이터 모양(결정·할 일·알림·세 칸 답변)은 `wherewe/api` 의 안건 보드, `/alerts`, `/review-items`, `/ask` 와 맞춰 두었다. 로그인·회의 목록·회의록 저장은 아직 붙일 API가 없다.
- 마이크 확인은 진짜 마이크를 쓰지만, 녹음·STT 는 하지 않는다.
- 양식 PDF는 읽지 않는다. 파일 이름이 `.pdf` 면 섹션 4개를 가짜로 내고, 아니면 읽기 실패 화면을 보여 준다.
