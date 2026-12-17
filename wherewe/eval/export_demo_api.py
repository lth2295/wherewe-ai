"""정적 시연판(GitHub Pages)에 담을 서버 응답을 JSON 파일로 뽑는다. 모델은 부르지 않는다 (0원, 읽기만).

진짜 모델로 돌린 실행(기본: E2E 12차 해커톤 회의 둘 + 긴 실제 회의 151줄 늦은 반영 확인, results/<실행>/ids.json.
12-15 에 7차 → 8차 → 10차, 12-16 에 11차와 실제 회의를 더함, 12-17 에 12차로 바꿈)의 회의를 개발 DB 에서 읽어,
화면이 부르는 GET 응답을 frontend/public/demo-api/ 아래에 그대로 저장한다.
정적 시연판(VITE_STATIC_DEMO=1)은 서버 대신 이 파일을 읽는다 (frontend/src/data/api.ts 의 staticPath 와 파일 이름 규칙이 같다).

실행: python -m wherewe.eval.export_demo_api            (RAG_DATABASE_URL = 개발 DB)
      python -m wherewe.eval.export_demo_api --run e2e_real_12 real_changwon_long_late
"""
import argparse
import json
import pathlib
import re
import shutil
from urllib.parse import quote, unquote

from fastapi import FastAPI
from fastapi.testclient import TestClient

from wherewe.api.routes import make_router
from wherewe.db.db import LazyPool

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "frontend" / "public" / "demo-api"


def encode_component(s: str) -> str:
    """브라우저 encodeURIComponent 와 같은 결과."""
    return quote(s, safe="-_.!~*'()")


def static_path(path: str) -> str:
    """api.ts staticPath 와 같은 규칙: % 인코딩을 풀고, 앞 / 를 떼고, ? 는 / 로, 영문·숫자·/_.- 밖의 글자는 _ + 코드포인트 16진수로."""
    p = unquote(path).lstrip("/").replace("?", "/", 1)
    return re.sub(r"[^A-Za-z0-9/_.-]", lambda m: "_" + format(ord(m.group(0)), "x"), p) + ".json"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", nargs="+", default=["e2e_real_12", "real_changwon_long_late"],
                    help="results 아래 실행 폴더들 (ids.json 이 있어야 함)")
    args = ap.parse_args(argv)
    runs = [json.loads((ROOT / "wherewe" / "eval" / "results" / r / "ids.json").read_text()) for r in args.run]
    meetings = [ids[k] for ids in runs for k in sorted(ids) if re.fullmatch(r"m\d+", k)]

    app = FastAPI()
    app.include_router(make_router(LazyPool()))
    client = TestClient(app)
    saved: dict[str, int] = {}

    def get(path: str):
        r = client.get(path)
        r.raise_for_status()
        data = r.json()
        f = OUT / static_path(path)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
        saved[path] = f.stat().st_size
        return data

    if OUT.exists():
        shutil.rmtree(OUT)
    # 회의 목록은 이 실행들의 회의만 남긴다 (개발 DB 의 다른 실행 회의는 싣지 않는다)
    r = client.get("/wherewe/meetings")
    r.raise_for_status()
    listed = [m for m in r.json()["meetings"] if m["id"] in meetings]
    assert len(listed) == len(meetings), f"개발 DB 에 회의 {meetings} 가 없다"
    f = OUT / static_path("/wherewe/meetings")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"meetings": listed}, ensure_ascii=False, indent=1) + "\n")
    saved["/wherewe/meetings"] = f.stat().st_size

    for mid in meetings:
        after = 0
        while True:
            page = get(f"/wherewe/meetings/{mid}/utterances?after={after}")
            if not page["more"] or not page["utterances"]:
                break
            after = page["utterances"][-1]["seq"]
        for tail in ("minutes", "review-items", "alerts", "assistant-decisions", "gap-todos", "board"):
            get(f"/wherewe/meetings/{mid}/{tail}")
        for run in get(f"/wherewe/meetings/{mid}/runs")["runs"]:
            get(f"/wherewe/runs/{run['id']}")
    # 다음 회의 준비에서 보일 "지난 회의에서 안 끝난 일" = 그 모임 마지막 회의의 할 일
    for ids in runs:
        get(f"/wherewe/previous-todos?series={encode_component(ids['series'])}")

    total = sum(saved.values())
    print(f"{len(saved)}개 파일, {total / 1024:.0f} KB → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
