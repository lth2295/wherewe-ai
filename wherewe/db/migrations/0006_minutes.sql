-- 회의 목록·회의록을 서버에 둔다. 전에는 화면의 브라우저 저장소에만 있어서 다른 브라우저·기기에서 안 보였다.
-- 번호 0005 는 다른 작업(회의 RAG 서버 색인)이 쓰므로 0006 을 쓴다. migrate.py 는 빠진 것만 적용하므로 순서가 바뀌어도 된다.

-- 회의를 만들 때 화면이 정한 진행자와 안건 목록. 안건은 [{"id": "a1", "title": "..."}] 모양.
ALTER TABLE wherewe_meetings
  ADD COLUMN host    text,
  ADD COLUMN agendas jsonb NOT NULL DEFAULT '[]';

-- 회의록 본문. 회의마다 하나. doc 은 화면의 MinutesSection[] 를 그대로 둔다.
-- version 은 저장할 때마다 1 씩 오른다. 화면은 읽은 version 을 같이 보내고, 그사이 다른 곳에서 고쳤으면 저장을 거절한다.
-- 확정(confirmed)한 뒤에는 고치지 않는다.
CREATE TABLE wherewe_minutes (
  meeting_id    bigint      PRIMARY KEY REFERENCES wherewe_meetings (id) ON DELETE CASCADE,
  status        text        NOT NULL CHECK (status IN ('draft', 'confirmed')),
  template_name text,
  doc           jsonb       NOT NULL,
  version       int         NOT NULL,
  updated_at    timestamptz NOT NULL DEFAULT now(),
  confirmed_at  timestamptz
);
