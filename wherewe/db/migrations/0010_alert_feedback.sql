-- S4 회의 중 카드: ① 알림에 [도움 안 됨]을 누른 기록. 누른 사실만 남기고 이유·글은 받지 않는다.
-- viewer 는 브라우저마다 화면이 만든 임의 문자열 (로그인은 아직 브라우저에만 있어 사람을 알 수 없다). 같은 사람이 여러 번 눌러도 한 번으로 센다.
CREATE TABLE wherewe_alert_feedback (
  id          bigserial   PRIMARY KEY,
  alert_id    bigint      NOT NULL REFERENCES wherewe_alerts (id) ON DELETE CASCADE,
  role        text        NOT NULL CHECK (role IN ('host', 'guest')),
  viewer      text        NOT NULL CHECK (length(viewer) BETWEEN 1 AND 64),
  created_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (alert_id, viewer)
);
