"""색인할 때 LLM 으로 회의 구조를 뽑는다 (v3). 회의마다 LLM 1~2번, 결과는 캐시한다.

  보고 (ReportLinker)   지난 회의의 할 일 → 이번 회의에서 그 일의 진행을 말한 발언
  이유 (MeetingReader)  이번 회의의 결정 → 그 결정의 이유·근거를 말한 발언
  미결 (MeetingReader)  이야기했지만 정하지 않고 넘어간 주제 → 요약 한 줄 + 그 논의 발언
  바뀜 (DecisionLinker, v4) 이번 회의의 결정 → 그 결정이 바꾸거나 없앤 지난 회의의 결정·할 일

왜 필요한가 (v2 final 에서 본 것)
- "컬러 토큰 정리 다 됐어?"의 답은 다음 회의의 "끝났어요" 발언인데, 질문과 거의 같은 글인 옛 할 일 줄이 이기고
  보고 발언은 7~9위에 머물렀다. 보고 발언은 "끝났어요", "올렸어요"처럼 일 이름을 다시 말하지 않는 경우가 많다.
  임베딩 유사도만으로 잇기도 재 봤지만 v2 회의 정답 13개 중 7개만 잇고 틀린 연결이 더 많았다.
- 이유 발언은 같은 안건의 제안·동의 발언과 글이 비슷해서 벡터 순위로는 가려지지 않는다 (6~8위).
- "앱 이름은 정했어?"처럼 정하지 않은 것을 물으면 비슷한 결정 줄이 상위를 차지한다. 회의록에는 미결 주제가 없다.

모델이 지어낸 번호·상태는 버린다 (parse). 요약 글(미결 주제)만 모델이 쓴 글이고, 발언 번호를 같이 붙인다.
"""
import hashlib, json, pathlib, re, threading
from dataclasses import dataclass

REPORT_SYSTEM = """너는 회의 기록 정리 도우미다. 지난 회의들에서 정한 할 일 목록과 이번 회의 발언을 받는다.
이번 회의 발언 가운데, 지난 할 일 하나의 진행 상황을 말한 발언을 찾는다.
- 상태: done(끝남), ongoing(진행 중이거나 아직 못 함), assigned(담당이나 기한이 새로 정해짐), cancelled(하지 않기로 함)
- 그 할 일을 가리킨다는 것이 발언과 앞뒤 흐름에서 분명할 때만 잇는다. 주제만 비슷한 새 논의는 잇지 않는다.
- 한 할 일에 발언이 여러 개면 상태를 가장 직접 말한 발언을 앞에 둔다. 최대 2개.
- 받은 번호만 쓴다.
JSON 만 답한다. 형식: {"links": [{"todo": "t번호", "utterances": ["u번호"], "status": "done"}]}
이을 것이 없으면 {"links": []}"""

READ_SYSTEM = """너는 회의 기록 정리 도우미다. 한 회의의 결정 목록과 발언을 받아 두 가지를 찾는다.
1. reasons: 결정마다, 왜 그렇게 정했는지 이유·근거·사정을 말한 발언. 제안·동의·확정만 한 발언은 넣지 않는다.
   결정마다 최대 3개. 이유를 말한 발언이 없으면 그 결정은 넣지 않는다.
2. topics: 이 회의에서 이야기했지만 정하지 않고 넘어간 주제 (보류함, 다음에 다시 보기로 함, 후보만 나옴).
   결정 목록에 있는 것과 회의 진행 일정은 넣지 않는다.
   title 은 주제 이름(20자 안쪽), summary 는 무엇이 나왔고 어떻게 남았는지 한 문장(60자 안쪽, 발언에 없는 내용은 쓰지 않는다),
   utterances 는 그 논의 발언 번호 최대 4개.
받은 번호만 쓴다. JSON 만 답한다.
형식: {"reasons": [{"decision": "d번호", "utterances": ["u번호"]}], "topics": [{"title": "", "summary": "", "utterances": ["u번호"]}]}"""

SUPERSEDE_SYSTEM = """너는 회의 기록 정리 도우미다. 지난 회의들에서 정한 결정·할 일 목록과 이번 회의의 결정 목록을 받는다.
이번 회의 결정 가운데, 지난 결정을 다른 내용으로 바꾸거나 지난 결정·할 일을 필요 없게 만든 것을 찾는다.
- 같은 것(같은 항목·같은 값의 대상)에 대해 내용이 달라졌을 때만 잇는다. 주제만 비슷하거나, 지난 결정에 새 내용을 덧붙이기만 한 것은 잇지 않는다.
- 받은 번호만 쓴다.
JSON 만 답한다. 형식: {"replaces": [{"new": "d번호", "old": "p번호"}]}
없으면 {"replaces": []}"""

ALIAS_SYSTEM = """너는 회의 기록 검색을 돕는다. 한 회의에서 정한 결정·할 일 목록과 그 회의 발언을 받는다.
항목마다, 사람들이 그 대상을 다르게 부를 수 있는 말을 찾는다. 나중에 다른 말로 물어도 이 항목을 찾게 하려는 것이다.
- 넣는 것: 같은 대상을 가리키는 일상 말, 줄임말, 회의 발언에서 그 대상을 다르게 부른 말.
- 이름이 외래어·영어·업무 용어·상품 이름이면, 사람들이 흔히 쓰는 우리말 이름을 꼭 하나 넣는다 (예: 키오스크 → 무인 주문기).
- 그 대상이 무엇인지 모르는 사람이 부를 법한, 짧게 풀어 쓴 말도 넣는다 (예: 키오스크 → 가게 입구 주문 기계).
- 넣지 않는 것: 넓은 범주 말(음료, 행사, 준비 같은 말 하나만), 좋다·싸다 같은 평가 말, 다른 대상, 항목 글에 이미 있는 말.
- 항목마다 최대 3개, 하나에 15자 안쪽. 다르게 부를 말이 없으면 그 항목은 넣지 않는다.
- 받은 번호만 쓴다.
JSON 만 답한다. 형식: {"aliases": [{"item": "i번호", "names": ["다른 말"]}]}
없으면 {"aliases": []}"""

REPORT_PROMPT_ID = "ln1-" + hashlib.sha1(REPORT_SYSTEM.encode("utf-8")).hexdigest()[:8]
READ_PROMPT_ID = "rd1-" + hashlib.sha1(READ_SYSTEM.encode("utf-8")).hexdigest()[:8]
ALIAS_PROMPT_ID = "al2-" + hashlib.sha1(ALIAS_SYSTEM.encode("utf-8")).hexdigest()[:8]
SUPERSEDE_PROMPT_ID = "sp1-" + hashlib.sha1(SUPERSEDE_SYSTEM.encode("utf-8")).hexdigest()[:8]
PROMPT_ID = REPORT_PROMPT_ID + "+" + READ_PROMPT_ID       # 연결 표에 남기는 값 (v3)
STATUSES = ("done", "ongoing", "assigned", "cancelled")


@dataclass
class Link:
    src: str            # 할 일·결정 열쇠 (호출한 쪽이 정한 것)
    utterances: list    # 발언 id
    status: str | None = None


@dataclass
class Topic:
    title: str
    summary: str
    utterances: list


class _Cached:
    """LLM 답을 (모델, 지시문, 입력) 열쇠로 파일에 저장한다. 같은 입력이면 다시 부르지 않는다."""

    def __init__(self, llm, timeout_s, cache_path, max_calls=50):
        self.llm, self.timeout_s, self.max_calls = llm, timeout_s, max_calls
        self.path = pathlib.Path(cache_path) if cache_path else None      # None 이면 파일에 남기지 않는다 (서버)
        self.cache = json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else {}
        self.calls = self.input_tokens = self.output_tokens = 0
        self._lock = threading.Lock()

    def _ask(self, system, prompt_id, user):
        k = f"{getattr(self.llm, 'model', None) or self.llm.name}|{prompt_id}|" + hashlib.sha1(user.encode("utf-8")).hexdigest()
        if k not in self.cache:
            if self.max_calls is not None and self.calls >= self.max_calls:
                raise RuntimeError(f"색인 LLM 호출 상한 {self.max_calls}번에 도달")
            r = self.llm.generate(system, user, self.timeout_s)
            with self._lock:
                self.calls += 1
                self.input_tokens += r.input_tokens or 0
                self.output_tokens += r.output_tokens or 0
                self.cache[k] = r.text
                if self.path:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    self.path.write_text(json.dumps(self.cache, ensure_ascii=False, indent=1), encoding="utf-8")
        return self.cache[k]


def _utt_block(utterances):
    umap = {f"u{i}": u["id"] for i, u in enumerate(utterances, 1)}
    return umap, "\n".join(f"u{i} {u['speaker']}: {u['text']}" for i, u in enumerate(utterances, 1))


class ReportLinker(_Cached):
    def __call__(self, todos: list[tuple[str, str]], utterances: list[dict]) -> list[Link]:
        """todos: [(열쇠, "할 일 이름 (담당, 기한) (N월 N일 회의)")], utterances: [{"id", "speaker", "text"}] 이번 회의 순서대로"""
        if not todos or not utterances:
            return []
        tmap = {f"t{i}": key for i, (key, _) in enumerate(todos, 1)}
        umap, ublock = _utt_block(utterances)
        user = "지난 할 일\n" + "\n".join(f"t{i}: {d}" for i, (_, d) in enumerate(todos, 1)) + "\n\n이번 회의 발언\n" + ublock
        data = _json(self._ask(REPORT_SYSTEM, REPORT_PROMPT_ID, user))
        out = []
        for it in _list(data.get("links")):
            t, st = tmap.get(str(it.get("todo", ""))), str(it.get("status", "")).strip()
            us = _ids(it.get("utterances"), umap, 2)
            if t and us and st in STATUSES:
                out.append(Link(t, us, st))
        return out


class MeetingReader(_Cached):
    def __call__(self, decisions: list[tuple[str, str]], utterances: list[dict]) -> tuple[list[Link], list[Topic]]:
        """decisions: [(열쇠, 결정 글)] 이번 회의. 돌려주는 것: (결정 → 이유 발언, 미결 주제)"""
        if not utterances:
            return [], []
        dmap = {f"d{i}": key for i, (key, _) in enumerate(decisions, 1)}
        umap, ublock = _utt_block(utterances)
        user = ("결정\n" + ("\n".join(f"d{i}: {d}" for i, (_, d) in enumerate(decisions, 1)) or "(없음)") +
                "\n\n발언\n" + ublock)
        data = _json(self._ask(READ_SYSTEM, READ_PROMPT_ID, user))
        reasons = []
        for it in _list(data.get("reasons")):
            d, us = dmap.get(str(it.get("decision", ""))), _ids(it.get("utterances"), umap, 3)
            if d and us:
                reasons.append(Link(d, us))
        topics = []
        for it in _list(data.get("topics")):
            title, summary = str(it.get("title", "")).strip()[:40], str(it.get("summary", "")).strip()[:100]
            us = _ids(it.get("utterances"), umap, 4)
            if title and us:
                topics.append(Topic(title, summary, us))
        return reasons, topics


class DecisionLinker(_Cached):
    def __call__(self, earlier: list[tuple[str, str]], decisions: list[tuple[str, str]]) -> list[Link]:
        """earlier: [(열쇠, "결정|할 일: 글 (N월 N일 회의)")] 지난 회의들, decisions: [(열쇠, 결정 글)] 이번 회의.
        돌려주는 Link 는 src=이번 결정 열쇠, utterances=[바뀐 지난 항목 열쇠] (발언이 아니라 단위 열쇠)"""
        if not earlier or not decisions:
            return []
        pmap = {f"p{i}": key for i, (key, _) in enumerate(earlier, 1)}
        dmap = {f"d{i}": key for i, (key, _) in enumerate(decisions, 1)}
        user = ("지난 결정·할 일\n" + "\n".join(f"p{i}: {d}" for i, (_, d) in enumerate(earlier, 1)) +
                "\n\n이번 회의 결정\n" + "\n".join(f"d{i}: {d}" for i, (_, d) in enumerate(decisions, 1)))
        data = _json(self._ask(SUPERSEDE_SYSTEM, SUPERSEDE_PROMPT_ID, user))
        out = {}
        for it in _list(data.get("replaces")):
            new, old = dmap.get(str(it.get("new", ""))), pmap.get(str(it.get("old", "")))
            if new and old and old not in out.setdefault(new, []):
                out[new].append(old)
        return [Link(k, v) for k, v in out.items()]


class AliasReader(_Cached):
    """(v6) 결정·할 일마다 다른 이름을 받는다. 회의록과 다른 말로 물어도 찾게 임베딩 글에 붙인다 (docs/SERIES_F_EVAL.md 2절)."""
    MAX_NAMES, MAX_CHARS = 3, 15

    def __call__(self, items: list[tuple[str, str]], utterances: list[dict]) -> dict[str, list[str]]:
        """items: [(열쇠, 항목 글)]. 돌려주는 것: {열쇠: [다른 말]} (다른 말이 없는 항목은 없다)"""
        if not items:
            return {}
        imap = {f"i{i}": (key, text) for i, (key, text) in enumerate(items, 1)}
        _, ublock = _utt_block(utterances)
        user = ("항목\n" + "\n".join(f"i{i}: {t}" for i, (_, t) in enumerate(items, 1)) +
                "\n\n발언\n" + (ublock or "(없음)"))
        data = _json(self._ask(ALIAS_SYSTEM, ALIAS_PROMPT_ID, user))
        out = {}
        for it in _list(data.get("aliases")):
            hit = imap.get(str(it.get("item", "")))
            if not hit:
                continue
            key, text = hit
            names = clean_aliases(it.get("names"), text, self.MAX_NAMES, self.MAX_CHARS)
            if names:
                out[key] = names
        return out


def clean_aliases(names, item_text, most=3, max_chars=15):
    """글자로 받은 것만, 앞뒤 빈칸·따옴표를 떼고, 너무 긴 것·항목 글에 이미 있는 것·겹치는 것을 뺀다."""
    out, bare = [], re.sub(r"\s+", "", item_text)
    for n in names if isinstance(names, list) else []:
        if not isinstance(n, str):
            continue
        n = n.strip().strip("\"'「」“”‘’")
        if not n or len(n) > max_chars or re.sub(r"\s+", "", n) in bare or n in out:
            continue
        out.append(n)
    return out[:most]


def _json(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        d = json.loads(m[0]) if m else {}
    except json.JSONDecodeError:
        return {}
    return d if isinstance(d, dict) else {}


def _list(x):
    return [i for i in x if isinstance(i, dict)] if isinstance(x, list) else []


def _ids(xs, umap, most):
    """받은 번호만, 순서 유지, 중복 없이"""
    out = []
    for u in xs if isinstance(xs, list) else []:
        if isinstance(u, str) and u in umap and umap[u] not in out:
            out.append(umap[u])
    return out[:most]
