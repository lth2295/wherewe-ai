-- S5 고침: ① 이 후보마다 판단할 때 받은 모델 답 원문. "안 함"인데 이유가 빈칸인 판단(S5 12-09 장소 변경)이
-- JSON 해석 실패인지 모델 판단인지 가릴 수 없었다. 보는 곳은 실행 기록 API 뿐이고 화면에는 내지 않는다. 앞 4000자만 둔다.
ALTER TABLE wherewe_assistant_decisions ADD COLUMN raw text CHECK (raw IS NULL OR length(raw) <= 4000);
