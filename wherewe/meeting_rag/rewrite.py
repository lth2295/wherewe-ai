"""질문을 회의 기록에 쓰였을 법한 말로 다시 써서 같이 찾는다 (LLM 1번).

말바꿈 질문("PC 버전은 언제 나와?")은 회의록 낱말("웹은 이후로 미룬다")과 겹치지 않아 벡터 검색이 놓친다.
LLM 이 다른 표현 2개를 만들고, 검색은 원래 질문과 두 표현 중 가장 가까운 쪽의 유사도를 쓴다 (index.search).

지시문에는 예시 낱말을 넣지 않는다. 평가 질문의 정답과 겹치는 예시를 넣으면 정답을 미리 알려 주는 셈이다.
결과는 캐시 파일에 저장해서 같은 질문·모델·지시문이면 다시 부르지 않는다.
"""
import hashlib, json, pathlib, re, threading

SYSTEM = """너는 회의 기록 검색을 돕는다. 사용자의 질문을 보고, 그 답이 회의록이나 회의 발언에 적혀 있다면 쓰였을 법한 표현으로 검색 문장을 2개 만든다.
- 질문의 낱말을 회의에서 흔히 쓰는 다른 낱말(같은 뜻의 말, 더 넓은 말, 더 좁은 말)로 바꿔 본다.
- 답을 지어내지 않는다. 질문에 없는 숫자·이름·날짜를 새로 넣지 않는다.
- 한 줄에 하나씩, 각 60자 안쪽. 번호·따옴표·설명 없이 문장만 쓴다."""
PROMPT_ID = "rw1-" + hashlib.sha1(SYSTEM.encode("utf-8")).hexdigest()[:8]
MAX_REWRITES = 2


class QueryRewriter:
    def __init__(self, llm, timeout_s, cache_path, max_calls=200):
        self.llm, self.timeout_s, self.max_calls = llm, timeout_s, max_calls
        self.path = pathlib.Path(cache_path)
        self.cache = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        self.calls = self.input_tokens = self.output_tokens = 0
        self._lock = threading.Lock()

    def key(self, question):
        return f"{getattr(self.llm, 'model', None) or self.llm.name}|{PROMPT_ID}|{question}"

    def __call__(self, question: str) -> list[str]:
        k = self.key(question)
        if k not in self.cache:
            if self.calls >= self.max_calls:
                raise RuntimeError(f"질문 다시 쓰기 호출 상한 {self.max_calls}번에 도달")
            r = self.llm.generate(SYSTEM, question, self.timeout_s)
            with self._lock:
                self.calls += 1
                self.input_tokens += r.input_tokens or 0
                self.output_tokens += r.output_tokens or 0
                self.cache[k] = r.text                 # 원문을 저장하고, 꺼낼 때 정리한다 (정리 규칙을 고쳐도 캐시가 그대로 쓰이게)
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(self.cache, ensure_ascii=False, indent=1), encoding="utf-8")
        return clean(self.cache[k])


_BULLET = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+")      # 줄 앞 "- ", "1. ", "2) " 만 지운다 ("10월" 은 그대로)


def clean(text: str) -> list[str]:
    out = []
    for line in (text or "").splitlines():
        s = _BULLET.sub("", line).strip().strip('"\'「」')
        if s and s not in out:
            out.append(s[:80])
    return out[:MAX_REWRITES]
