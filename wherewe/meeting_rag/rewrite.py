"""질문을 회의 기록에 쓰였을 법한 말로 다시 써서 같이 찾는다 (LLM 1번).

말바꿈 질문("PC 버전은 언제 나와?")은 회의록 낱말("웹은 이후로 미룬다")과 겹치지 않아 벡터 검색이 놓친다.
LLM 이 다른 표현 2개를 만들고, 검색은 원래 질문과 두 표현 중 가장 가까운 쪽의 유사도를 쓴다 (index.search).

지시문에는 예시 낱말을 넣지 않는다. 평가 질문의 정답과 겹치는 예시를 넣으면 정답을 미리 알려 주는 셈이다.
결과는 캐시 파일에 저장해서 같은 질문·모델·지시문이면 다시 부르지 않는다.
"""
import hashlib, json, pathlib, re, threading
from dataclasses import dataclass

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


# ── v4: 질문 종류도 같은 호출에서 읽는다 ──
# v3 final 에서 상태·이유 질문 규칙(낱말 목록)이 처음 보는 말투("냈어?", "무엇 때문이었어?")를 못 읽었다.
# 회의 순서·날짜·사람·빈칸은 형식이 정해진 말이라 규칙(query.parse)으로 두고, 종류만 LLM 으로 읽는다.
# 지시문의 정의는 일반적인 말로만 쓴다. 평가 질문의 말투를 예시로 넣지 않는다.

READ_SYSTEM = """너는 회의 기록 검색을 돕는다. 사용자의 질문을 읽고 JSON 하나로만 답한다.
1. type: 질문이 묻는 것 하나를 고른다
   - "fact": 회의에서 정한 내용 (무엇을, 언제, 어디서, 얼마나, 어떻게 하기로 했는지, 하기로 했는지 안 했는지)
   - "todo": 해야 할 일, 그 일을 맡은 사람, 끝낼 기한
   - "progress": 맡긴 일을 실제로 해 놨는지, 진행 중인지, 끝났는지
   - "reason": 왜 그렇게 정했는지, 어떤 이유·사정·근거가 있었는지
2. past: 나중에 바뀌기 전의 처음·예전 내용을 묻는다면 true
3. rewrites: 그 답이 회의록이나 회의 발언에 적혀 있다면 쓰였을 법한 표현으로 검색 문장 2개.
   질문의 낱말을 회의에서 흔히 쓰는 다른 낱말(같은 뜻의 말, 더 넓은 말, 더 좁은 말)로 바꿔 본다.
   답을 지어내지 않는다. 질문에 없는 숫자·이름·날짜를 새로 넣지 않는다. 각 60자 안쪽.
형식: {"type": "fact", "past": false, "rewrites": ["", ""]}"""
READ_PROMPT_ID = "qr2-" + hashlib.sha1(READ_SYSTEM.encode("utf-8")).hexdigest()[:8]
FLAGS = ("todo", "status", "reason", "past")
TYPES = {"fact": None, "todo": "todo", "progress": "status", "reason": "reason"}     # 모델이 고른 종류 → 검색이 쓰는 표시


@dataclass
class Read:
    rewrites: list
    flags: dict | None = None        # None 이면 모델 답이 깨진 것. 검색은 규칙(query.parse)으로 읽는다


class QueryReader(QueryRewriter):
    """질문 하나에 LLM 1번: 다시 쓴 문장 2개 + 질문 종류. 캐시는 QueryRewriter 와 같은 방식 (원문 저장)."""

    def key(self, question):
        return f"{getattr(self.llm, 'model', None) or self.llm.name}|{READ_PROMPT_ID}|{question}"

    def __call__(self, question: str) -> Read:
        k = self.key(question)
        if k not in self.cache:
            if self.calls >= self.max_calls:
                raise RuntimeError(f"질문 읽기 호출 상한 {self.max_calls}번에 도달")
            r = self.llm.generate(READ_SYSTEM, question, self.timeout_s)
            with self._lock:
                self.calls += 1
                self.input_tokens += r.input_tokens or 0
                self.output_tokens += r.output_tokens or 0
                self.cache[k] = r.text
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(self.cache, ensure_ascii=False, indent=1), encoding="utf-8")
        return parse_read(self.cache[k])


def parse_read(text: str) -> Read:
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        d = json.loads(m[0]) if m else None
    except json.JSONDecodeError:
        d = None
    if not isinstance(d, dict):
        return Read([], None)
    rws = d.get("rewrites")
    rws = clean("\n".join(x for x in rws if isinstance(x, str))) if isinstance(rws, list) else []
    t = d.get("type")
    if t not in TYPES:
        return Read(rws, None)
    flags = {f: TYPES[t] == f for f in FLAGS}
    flags["past"] = d.get("past") is True
    return Read(rws, flags)
