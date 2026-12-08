-- 회의 준비(A4)에서 앞 회의 할 일마다 [끝남] / [이어서]를 고른 결과. {"meetingId": 앞 회의 id, "done": ["할 일 글", ...]}
-- ② 는 "done" 에 든 할 일을 빼고 넘겨받는다 (앞 회의가 그사이 바뀌었으면 고른 것을 쓰지 않는다). 없으면 전부 이어서 본다.
ALTER TABLE wherewe_meetings ADD COLUMN carry_over jsonb;

-- 회의록 작성(A8)의 "확인이 필요해요" 목록에서 사람이 확인한 표시. resolution 은 고른 버튼 이름 (예: 바뀐 결정이에요)
ALTER TABLE wherewe_review_items
  ADD COLUMN checked    boolean NOT NULL DEFAULT false,
  ADD COLUMN resolution text,
  ADD COLUMN checked_at timestamptz;
