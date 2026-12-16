// 팀 서버 정리가 기다림 상한보다 늦을 때 화면 동작 확인 (12-16, wherewe/docs/LATE_TEAM_FINISH.md).
// 진짜 화면 모듈(store.ts)을 브라우저에서 불러 서버 API 만 가짜로 바꾼다. 서버·모델 없음 (0원).
// 기대: 받은 데까지로 만든 초안이, 팀 서버가 끝나면 (안 고쳤으면) 마지막 보드로 다시 만들어지고, (고쳤으면) 그대로 두고 안내만 뜬다.
// 사용: 화면 개발 서버(5175)를 켠 뒤, playwright-core 를 설치한 폴더에서 CHROME=<chrome 경로> node late_board_check.mjs
import { chromium } from 'playwright-core'
const b = await chromium.launch({ executablePath: process.env.CHROME })
const p = await b.newPage()
await p.goto('http://localhost:5175/src/data/types.ts')   // 앱을 띄우지 않는 문서 (같은 출처에서 모듈만 불러온다)
const r = await p.evaluate(async () => {
  const A = await import('/src/data/api.ts')
  const todo = (id, task, seq) => ({ id, task, assigneeName: null, dueText: null, evidenceSeqs: [seq] })
  const board = (v, todos) => ({ version: v, updatedAt: new Date().toISOString(), board: { currentAgendaId: null,
    agendas: [{ agendaId: 1, status: 'DISCUSSING', decisionPoints: [], todos, summary: [] }] } })
  const st = { settled: false, board: board(1, [todo('t1', '앞쪽 할 일', 2)]) }
  for (const k of Object.keys(A.api)) A.api[k] = async () => ({})
  Object.assign(A.api, {
    listMeetings: async () => ({ meetings: [] }),
    board: async () => st.board, alerts: async () => ({ alerts: [] }), reviewItems: async () => ({ items: [] }),
    settled: async () => ({ settled: st.settled }), teamStatus: async () => ({ queued: 0 }),
    gapTodos: async () => ({ status: 'done', todos: [] }), runs: async () => ({ runs: [] }),
    putMinutes: async () => ({ version: 1, status: 'draft', ragStatus: null, ragError: null }),
  })
  const S = await import('/src/data/store.ts')
  for (let i = 0; i < 40 && !document.documentElement.dataset.on; i++) {   // checkServer 가 서버를 켠 것으로 볼 때까지
    await new Promise((r) => setTimeout(r, 50))
    const db = JSON.parse(Object.values(localStorage).find((v) => v.includes('"meetings"')) ?? '{}')
    if (db.meetings) break
  }
  await new Promise((r) => setTimeout(r, 300))
  const make = (title) => {
    const id = S.createMeeting(title, ['안건 하나'], '지수')
    S.update((db) => {
      const m = db.meetings.find((x) => x.id === id)
      m.status = 'ended'; m.minutes = 'drafting'; m.startedAt = Date.now() - 400_000; m.endedAt = Date.now() - 331_000
      m.utterances = [1, 2, 3, 4].map((seq) => ({ seq, at: '10:00', agendaId: m.agendas[0].id, text: `발언 ${seq}`, ms: seq * 1000 }))
      m.server = { id: 77, started: true, sent: 4, ended: true, settled: false, boardVersion: null, error: null }
    })
    return id
  }
  const get = (id) => JSON.parse(Object.values(localStorage).find((v) => v.includes(id))).meetings.find((x) => x.id === id)
  const todosOf = (id) => (get(id).doc ?? []).find((s) => s.title.includes('할 일'))?.items.map((i) => i.text) ?? []
  const out = {}
  for (const touched of [false, true]) {
    st.settled = false; st.board = board(1, [todo('t1', '앞쪽 할 일', 2)])
    const id = make(touched ? '고친 초안' : '안 고친 초안')
    await S.syncServer()                                     // 330초가 지났고 팀은 아직 → 받은 데까지로 정리
    const a = get(id).server
    S.buildDraft(id)                                         // 화면(Drafting)이 하는 일
    if (touched) S.addManualItem(id, 0)                      // 사람이 회의록을 고침
    const before = todosOf(id)
    st.board = board(2, [todo('t1', '앞쪽 할 일', 2), todo('t2', '늦게 온 할 일', 4)]); st.settled = true
    await S.syncServer()                                     // 팀 서버가 끝남
    const m = get(id)
    out[touched ? 'touched' : 'pristine'] = { lateBoardAfterLimit: a.lateBoard, settledAfterLimit: a.settled, before, after: todosOf(id),
      lateBoard: m.server.lateBoard, lateNote: m.server.lateNote }
  }
  return out
})
console.log(JSON.stringify(r, null, 1))
await b.close()
