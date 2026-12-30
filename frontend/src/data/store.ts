// 화면 저장소. 브라우저 localStorage 에 두고 탭끼리 나눠 쓴다.
// 진행자 탭에서 회의를 시작하면 참석자·공용 보드 탭도 storage 이벤트로 같은 상태를 본다.
// WhereWe 서버가 켜져 있으면 새로 만든 회의는 서버로 진행한다 (아래 "서버와 주고받기").
//   대본 줄 → 발언 저장 + 팀 서버 줄 묶음, 안건 보드·① 알림·② 확인 목록 ← 서버, 질문 → POST /wherewe/ask
// 서버가 꺼져 있거나 서버 없이 만든 회의는 예전처럼 대본에 붙은 가짜 결과로 돈다.
// 서버 회의의 회의록은 서버가 원본이다. 고칠 때마다 PUT /wherewe/meetings/{id}/minutes 로 올리고,
// 다른 브라우저에서 만든 회의도 서버 목록에서 받아 온다 (아래 "회의록 서버 저장"). 이 저장소는 그 사본이다.
// 로그인·양식·질문 기록·회의 중 상태(안건 완료 표시 등)는 서버에 API 가 없어 계속 이 저장소에만 둔다.

import { useSyncExternalStore } from 'react'
import { SCRIPT, PAST_SOURCE } from './script'
import { api, ApiError, STATIC_DEMO } from './api'
import { alertsToNotices, answerToQA, askSteps, boardToLive, LINE_MS, repeatsDecision, teamAgendas, teamLine } from './server'
import { clock } from './format'
import type { ReviewItem, ServerMeeting, ServerMinutes } from './api'
import type { Agenda, AskSteps, CarryOver, DB, InputMode, Live, Meeting, MinutesSection, Notice, QA, ReviewNote, Role, ServerLink, Template, User } from './types'
import { MISC } from './types'

const KEY = 'wherewe-demo-v1'
const DRIVER_KEY = 'wherewe-demo-driver'
const TAB = Math.random().toString(36).slice(2)
export const STEP_MS = 2500 // 대본 한 줄을 트는 간격

const emptyLive = (): Live => ({
  step: 0, currentAgendaId: null, done: [], decisions: [], todos: [], notices: [],
  summaries: {}, issues: {}, aiAt: null, boardView: 'agenda',
})

const uid = () => Math.random().toString(36).slice(2, 10)

function pastMeeting(id: string, title: string, date: string, agendas: string[], doc: MinutesSection[]): Meeting {
  return {
    id, title, date, host: '김진', agendas: agendas.map((t, i) => ({ id: `${id}-a${i}`, title: t })),
    status: 'ended', minutes: 'confirmed', startedAt: null, endedAt: null, utterances: [],
    live: { ...emptyLive(), done: agendas.map((_, i) => `${id}-a${i}`) }, doc, templateName: '기본 양식',
  }
}

function seed(empty = false): DB {
  const today = new Date().toISOString().slice(0, 10)
  const year = today.slice(0, 4)
  const meetings: Meeting[] = empty ? [] : [
    {
      id: 'm-renewal', title: '앱 리뉴얼 기획 회의', date: today, host: '김OO',
      agendas: [
        { id: 'a1', title: '온보딩 개편' }, { id: 'a2', title: '푸시 알림 정책' }, { id: 'a3', title: '앱 리뷰 대응' },
      ],
      status: 'new', minutes: 'none', startedAt: null, endedAt: null, utterances: [], live: emptyLive(), doc: null,
      templateName: '기본 양식',
    },
    pastMeeting('m-design', '디자인 시스템 정리', `${year}-10-23`, ['색상 정리', '버튼 규칙'], [
      { title: '1. 회의 개요', items: [{ id: 'x1', text: '디자인 시스템의 색상과 버튼 규칙을 정리함', cites: [] }] },
      { title: '2. 결정 사항', items: [{ id: 'x2', text: '기본 색은 12개로 줄임', cites: [] }, { id: 'x3', text: '버튼 높이는 44px로 통일', cites: [] }] },
    ]),
    pastMeeting('m-push1', '푸시 알림 1차 논의', `${year}-10-16`, ['푸시 알림 정책'], [
      { title: '1. 회의 개요', items: [{ id: 'y1', text: '푸시 알림을 언제, 얼마나 보낼지 처음 논의함', cites: [] }] },
      { title: '2. 결정 사항', items: [{ id: 'y2', text: '야간(22~8시)에는 푸시를 보내지 않음', cites: [] }] },
      { title: '4. 미완료 안건', items: [{ id: 'y3', text: '발송 빈도는 다음 회의에서 정함', cites: [] }] },
    ]),
  ]
  return { user: null, meetings, template: null, chats: {} }
}

function load(): DB {
  try {
    const raw = localStorage.getItem(KEY)
    if (raw) return JSON.parse(raw) as DB
  } catch { /* 깨진 값이면 새로 만든다 */ }
  return seed()
}

let cache: DB = load()
const listeners = new Set<() => void>()
const emit = () => listeners.forEach((l) => l())

function save(next: DB) {
  cache = next
  localStorage.setItem(KEY, JSON.stringify(next))
  emit()
}

window.addEventListener('storage', (e) => {
  if (e.key === KEY) {
    cache = load()
    emit()
  }
})

function latest(): DB {
  try {
    const raw = localStorage.getItem(KEY)
    if (raw) return JSON.parse(raw) as DB
  } catch { /* 저장소를 못 읽으면 이 탭의 사본으로 */ }
  return structuredClone(cache)
}

// 탭 여러 개가 같은 저장소를 쓴다. 이 탭의 사본(cache)은 다른 탭의 저장을 storage 이벤트로 늦게 받으므로,
// 사본이 아니라 저장소의 지금 값에서 고친다. 사본에서 고치면 다른 탭이 방금 쓴 것(예: 참석자 탭의 답)을 덮는다 (E2E 9회째, 12-15)
export function update(fn: (db: DB) => void) {
  const next = latest()
  fn(next)
  save(next)
}

function subscribe(l: () => void) {
  listeners.add(l)
  return () => listeners.delete(l)
}

export function useDB(): DB {
  return useSyncExternalStore(subscribe, () => cache)
}

export function useMeeting(id: string | undefined): Meeting | undefined {
  const db = useDB()
  return db.meetings.find((m) => m.id === id)
}

function withMeeting(id: string, fn: (m: Meeting, db: DB) => void) {
  update((db) => {
    const m = db.meetings.find((x) => x.id === id)
    if (m) fn(m, db)
  })
}

// ---------- 로그인·데모 설정 ----------
export const login = (user: User) => update((db) => { db.user = user })
export const logout = () => update((db) => { db.user = null })
// 역할(진행자/참석자)은 탭마다 따로 둔다. 한 브라우저에서 진행자 탭과 참석자 탭을 같이 띄워 볼 수 있게.
const ROLE_KEY = 'wherewe-demo-role'
let role: Role = (sessionStorage.getItem(ROLE_KEY) as Role | null) ?? 'host'
export function setRole(next: Role) {
  role = next
  sessionStorage.setItem(ROLE_KEY, next)
  emit()
}
export function useRole(): Role {
  return useSyncExternalStore(subscribe, () => role)
}
export function resetDemo(empty = false) {
  const keepUser = cache.user
  const next = seed(empty)
  next.user = keepUser
  localStorage.removeItem(DRIVER_KEY)
  save(next)
  if (STATIC_DEMO) { staticPulled = false; void checkServer() } // 담아 둔 진짜 모델 회의는 다시 들여온다
}

// ---------- 회의 ----------
const newLink = (): ServerLink => ({ id: null, started: false, sent: 0, ended: false, settled: false, boardVersion: null, error: null })

export function createMeeting(title: string, agendas: string[], host: string, series = '', input: InputMode = 'script', carry?: CarryOver): string {
  const id = `m-${uid()}`
  update((db) => {
    db.meetings.unshift({
      id, title, date: new Date().toISOString().slice(0, 10), host, input,
      ...(series ? { series } : {}),
      ...(series && carry ? { carry } : {}),
      agendas: agendas.map((t) => ({ id: `a-${uid()}`, title: t })),
      status: 'new', minutes: 'none', startedAt: null, endedAt: null, utterances: [], live: emptyLive(), doc: null,
      templateName: db.template?.name ?? '기본 양식',
      ...(serverOn ? { server: newLink() } : {}), // 서버 번호는 대본을 트는 탭이 받아 온다 (syncServer)
    })
  })
  return id
}

export function saveAgendas(id: string, title: string, agendas: Agenda[], series = '', input: InputMode = 'script', carry?: CarryOver) {
  withMeeting(id, (m) => { m.title = title; m.agendas = agendas; m.series = series || undefined; m.input = input; m.carry = series && carry ? carry : undefined })
}

// 실제 회의: 진행자가 넣은 발언 한 줄. 지금 안건과 회의 시작부터 잰 시각을 붙인다.
// 서버 회의면 다음 tick 에 다른 줄과 같이 서버·팀 서버로 보낸다 (syncOne).
export function addUtterance(id: string, text: string) {
  const t = text.replace(/\s+/g, ' ').trim()
  if (!t) return
  withMeeting(id, (m) => {
    if (m.status !== 'running' || m.input !== 'live') return
    const now = new Date()
    const at = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`
    const seq = (m.utterances.at(-1)?.seq ?? 0) + 1
    m.utterances.push({ seq, at, agendaId: m.live.currentAgendaId ?? MISC, text: t, ms: Math.max(0, now.getTime() - (m.startedAt ?? now.getTime())) })
  })
}

// 지금까지 쓴 모임 이름 (최근 회의 순, 중복 없이). 회의 준비에서 고를 수 있게 보여 준다.
export function seriesNames(meetings: Meeting[]): string[] {
  return [...new Set(meetings.map((m) => m.series).filter((s): s is string => !!s))]
}

export function startMeeting(id: string) {
  withMeeting(id, (m) => {
    m.status = 'running'
    m.startedAt = Date.now()
    m.live = emptyLive()
    m.live.currentAgendaId = m.agendas[0]?.id ?? MISC
    m.utterances = []
  })
}

export function endMeeting(id: string) {
  withMeeting(id, (m, db) => {
    m.status = 'ended'
    m.endedAt = Date.now()
    m.minutes = 'drafting'
    m.templateName = db.template?.name ?? '기본 양식'
  })
}

export const setCurrentAgenda = (id: string, agendaId: string) =>
  withMeeting(id, (m) => { m.live.currentAgendaId = agendaId })

export const toggleDone = (id: string, agendaId: string) =>
  withMeeting(id, (m) => {
    const d = m.live.done
    m.live.done = d.includes(agendaId) ? d.filter((x) => x !== agendaId) : [...d, agendaId]
  })

export const setBoardView = (id: string, view: 'agenda' | 'all') =>
  withMeeting(id, (m) => { m.live.boardView = view })

export const toggleCancel = (id: string, decisionId: string) =>
  withMeeting(id, (m) => {
    const d = m.live.decisions.find((x) => x.id === decisionId)
    if (d) d.canceled = !d.canceled
  })

// ---------- 대본 틀기 ----------
// 진행 중인 회의는 탭 하나만 대본을 튼다 (driver 자리를 먼저 잡은 탭).
function agendaIdOf(m: Meeting, ref: number | typeof MISC): string {
  if (ref === MISC) return MISC
  return m.agendas[ref]?.id ?? MISC
}

function takeDriver(): boolean {
  const now = Date.now()
  try {
    const cur = JSON.parse(localStorage.getItem(DRIVER_KEY) ?? 'null') as { tab: string; t: number } | null
    if (cur && cur.tab !== TAB && now - cur.t < STEP_MS * 2.5) return false
  } catch { /* 없으면 잡는다 */ }
  localStorage.setItem(DRIVER_KEY, JSON.stringify({ tab: TAB, t: now }))
  return true
}

export function tick() {
  const running = cache.meetings.filter((m) => m.status === 'running' && m.input !== 'live' && m.live.step < SCRIPT.length)
  const toSync = serverOn && cache.meetings.some(needsSync)
  if ((!running.length && !toSync) || !takeDriver()) return
  if (running.length) {
    update((db) => {
      for (const r of running) {
        const m = db.meetings.find((x) => x.id === r.id)
        if (m) playLine(m)
      }
    })
  }
  if (toSync) void syncServer()
}

function playLine(m: Meeting) {
  const line = SCRIPT[m.live.step]
  const seq = m.live.step + 1
  const live = m.live
  const agendaId = agendaIdOf(m, line.agenda)
  m.utterances.push({ seq, at: line.at, agendaId, text: line.text })
  if (line.switchTo) live.currentAgendaId = agendaId
  if (line.markDone !== undefined) {
    const doneId = agendaIdOf(m, line.markDone)
    if (doneId !== MISC && !live.done.includes(doneId)) live.done.push(doneId)
  }
  if (m.server) { // 서버 회의: 결정·알림·요약은 대본이 아니라 서버가 낸다
    live.step += 1
    return
  }
  if (line.decision) {
    const main = line.decision.main ?? seq
    live.decisions.push({
      id: line.decision.id, agendaId, text: line.decision.text, at: SCRIPT[main - 1].at,
      mainSeq: main, evidenceSeqs: line.decision.evidence, canceled: false,
    })
  }
  if (line.todo) live.todos.push({ ...line.todo, agendaId, evidenceSeqs: line.todo.evidence })
  if (line.notice) live.notices.unshift({ ...line.notice, at: line.at, seq })
  if (line.summary) live.summaries[agendaId] = line.summary
  if (line.issue !== undefined) {
    if (line.issue) live.issues[agendaId] = line.issue
    else delete live.issues[agendaId]
  }
  if (line.aiAt) live.aiAt = line.aiAt
  live.step += 1
}

// ---------- 회의록 ----------
// 받침에 맞는 조사를 붙인다 ("질의와", "일정과", "질의를"). 한글이 아닌 끝 글자(숫자·괄호)는 받침 있는 쪽(과·을)으로 둔다
export function josa(word: string, withFinal: string, withoutFinal: string): string {
  const c = word.trim().replace(/[)\]」』"'\s]+$/u, '').at(-1) ?? ''
  const code = c.charCodeAt(0) - 0xac00
  const final = code >= 0 && code <= 11171 ? code % 28 !== 0 : true
  return word + (final ? withFinal : withoutFinal)
}

// 회의록에서 끝난 안건: 진행자가 완료로 표시했거나, 팀 서버 보드가 결정됨(DECIDED)으로 본 안건
export const agendaDone = (live: Live, agendaId: string) => live.done.includes(agendaId) || !!live.decided?.includes(agendaId)

// 회의가 끝나면 AI 초안을 만든다 (지금은 회의 중 결정·할 일에서 바로 만든다).
export function buildDraft(id: string) {
  withMeeting(id, (m, db) => {
    const live = m.live
    const decisions = live.decisions.filter((d) => !d.canceled)
    const agendaDecisions = decisions.filter((d) => d.agendaId !== MISC)
    const titled = m.agendas.filter((a) => m.utterances.some((u) => u.agendaId === a.id)).map((a) => a.title)
    const undone = m.agendas.filter((a) => !agendaDone(live, a.id)) // 완료 표시를 안 눌러도 보드가 결정됨으로 본 안건은 뺀다 (S5 12-09)
    const firstSeq = m.utterances.find((u) => u.agendaId !== MISC)?.seq
    const sections: MinutesSection[] = [
      {
        title: '회의 개요',
        items: [{
          id: uid(), cites: firstSeq ? [firstSeq + 1 <= m.utterances.length ? firstSeq + 1 : firstSeq] : [],
          text: titled.length
            ? `${m.title} 중 ${josa(titled.length > 1 ? `${josa(titled[0], '과', '와')} ${titled[1]}` : titled[0], '을', '를')} 논의함`
            : `${josa(m.title, '을', '를')} 진행함`,
        }],
      },
      { title: '결정 사항', items: agendaDecisions.map((d) => ({ id: uid(), text: d.text, cites: [d.mainSeq] })) },
      {
        title: '할 일',
        // 결정을 되풀이한 할 일은 뺀다 (팀 서버가 결정을 할 일로도 올림, S5 12-09). 결정 사항 칸에 이미 있다
        // 보드에 없던 할 일(회의 끝에 AI 가 발언에서 찾음, GAP_TODOS.md)도 발언 순서대로 함께 넣고 표시를 단다
        items: [...live.todos.filter((t) => !repeatsDecision(t, decisions)).map((t) => ({ t, found: false })),
          ...(live.gapTodos ?? []).map((t) => ({ t, found: true }))]
          .sort((a, b) => a.t.evidenceSeqs[0] - b.t.evidenceSeqs[0]).map(({ t, found }) => ({
          id: uid(), text: t.task, cites: [t.evidenceSeqs.at(-1)!], isTodo: true, owner: t.owner, due: t.due,
          ...(found ? { found: true } : {}),
        })),
      },
      {
        title: '미완료 안건',
        items: undone.map((a) => {
          const last = [...m.utterances].reverse().find((u) => u.agendaId === a.id)
          return {
            id: uid(), cites: last ? [last.seq] : [],
            text: last ? `${a.title}: 논의를 시작했으나 결정 없이 끝남` : `${a.title}: 다루지 못함`,
          }
        }),
      },
    ]
    const misc = m.utterances.filter((u) => u.agendaId === MISC)
    if (misc.length) {
      const miscDecisions = decisions.filter((d) => d.agendaId === MISC)
      const items = miscDecisions.map((d) => ({
        id: uid(), label: d.text.includes('회의') ? '다음 회의 일정' : '기타', text: d.text, cites: [d.mainSeq],
      }))
      const qa = misc.find((u) => u.text.includes('QA'))
      if (qa) items.push({ id: uid(), label: 'QA 일정', text: '결정 없이 다음 주 안에 정하자는 이야기만 나옴', cites: [qa.seq] })
      sections.push({ title: '이야기 중 나온 안건', items })
    }
    // 양식이 있으면 양식 섹션 순서를 따른다. 양식에 없는 섹션은 뒤에 붙인다.
    const order = db.template?.sections
    if (order) sections.sort((a, b) => rank(order, a.title) - rank(order, b.title))
    m.doc = sections.map((s, i) => ({ ...s, title: `${i + 1}. ${s.title}` }))
    m.minutes = 'draft'
    if (m.server) m.server.docTouched = false
    markDirty(m)
  })
  saveSoon(id)
}

const rank = (order: string[], title: string) => {
  const i = order.findIndex((o) => o.replace(/^\d+\.\s*/, '') === title)
  return i < 0 ? 99 : i
}

// 회의록을 고치는 함수는 모두 editDoc 을 거친다. 확정한 회의록은 고치지 않는다 (서버도 거절한다).
function editDoc(id: string, fn: (m: Meeting) => void) {
  withMeeting(id, (m) => {
    if (m.minutes === 'confirmed') return
    fn(m)
    if (m.server) m.server.docTouched = true
    markDirty(m)
  })
  saveSoon(id)
}

export function editItem(id: string, itemId: string, patch: Partial<{ text: string; owner: string; due: string }>) {
  editDoc(id, (m) => {
    for (const s of m.doc ?? []) {
      const it = s.items.find((x) => x.id === itemId)
      if (it) Object.assign(it, patch)
    }
  })
}

export function addManualItem(id: string, sectionIndex: number) {
  editDoc(id, (m) => {
    m.doc?.[sectionIndex]?.items.push({ id: uid(), text: '', cites: [], manual: true })
  })
}

export function removeItem(id: string, itemId: string) {
  editDoc(id, (m) => {
    for (const s of m.doc ?? []) s.items = s.items.filter((x) => x.id !== itemId)
  })
}

// 회의록 작성의 "확인이 필요해요" 한 줄을 확인함으로 표시한다 (서버 회의면 서버에도 남긴다). 확정은 하지 않는다.
export function checkReview(id: string, itemId: number, checked: boolean, resolution: string | null = null) {
  withMeeting(id, (m) => {
    const r = m.review?.find((x) => x.id === itemId)
    if (r) { r.checked = checked; r.resolution = checked ? resolution : null }
  })
  const sid = current(id)?.server?.id
  if (sid != null) {
    api.checkReview(sid, itemId, checked, resolution).catch((e) => {
      // 저장하지 못했으면 표시를 되돌리고, 그사이 ② 가 목록을 바꿨을 수 있으니 다시 읽는다
      withMeeting(id, (m) => {
        const r = m.review?.find((x) => x.id === itemId)
        if (r) { r.checked = !checked; r.resolution = null }
        if (m.server) m.server.error = `확인 표시를 저장하지 못함: ${e instanceof Error ? e.message : e}`
      })
      void refreshReview(id).catch(() => {})
    })
  }
}

// ② 는 회의가 끝난 뒤 따로 돈다. 위 동기화는 정리(settled)될 때까지만 목록을 읽어서, ② 가 그보다 늦게 끝나면 목록을 놓친다.
// 그래서 회의록 작성 화면이 열릴 때와 ② 가 도는 동안 다시 읽는다. ② 가 끝났으면 true (서버 회의가 아니어도 true)
export async function refreshReview(id: string): Promise<boolean> {
  const sid = current(id)?.server?.id
  if (sid == null) return true
  const [{ items }, { runs }] = await Promise.all([api.reviewItems(sid), api.runs(sid)])
  withMeeting(id, (m) => { m.review = items.map(toNote) })
  const last = runs.filter((r) => r.kind === 'review').at(-1)
  return last != null && last.status !== 'running'
}

// "미완료 안건에 넣기":회의록의 미완료 안건 절에 직접 쓴 줄로 넣는다 (절이 없으면 만든다)
export function addUnfinished(id: string, text: string) {
  editDoc(id, (m) => {
    if (!m.doc) return
    let s = m.doc.find((x) => x.title.includes('미완료'))
    if (!s) { s = { title: `${m.doc.length + 1}. 미완료 안건`, items: [] }; m.doc.push(s) }
    if (!s.items.some((x) => x.text === text)) s.items.push({ id: uid(), text, cites: [], manual: true })
  })
}

export function confirmMinutes(id: string) {
  editDoc(id, (m) => { m.minutes = 'confirmed' })
  void saveMinutes(id) // 확정은 바로 올린다
}

export function blankCount(doc: MinutesSection[] | null): number {
  let n = 0
  for (const s of doc ?? []) for (const it of s.items) {
    if (it.isTodo) n += (it.owner ? 0 : 1) + (it.due ? 0 : 1)
  }
  return n
}

// ---------- 회의록 양식 ----------
export const saveTemplate = (t: Template) => update((db) => { db.template = t })

// ---------- 더 물어보기 (세 칸 답변) ----------
// 서버 회의는 POST /wherewe/ask. 아니면 대본에 맞춘 가짜 답을 낸다.
export function ask(meetingId: string, question: string, quote?: string) {
  const m = cache.meetings.find((x) => x.id === meetingId)
  if (!m) return
  if (m.server?.id) {
    void askServer(meetingId, m.server.id, question, quote)
    return
  }
  const said = (n: number) => m.utterances.some((u) => u.seq === n)
  const q = `${quote ?? ''} ${question}`
  const qa: QA = { id: uid(), question, quote, status: 'answered', askedAt: Date.now() }
  if (/지난|처음|저번|전에/.test(question)) {
    qa.past = {
      text: '10/16 "푸시 알림 1차 논의" 회의에서 야간(22~8시)에는 푸시를 보내지 않기로 정했어요. 빈도는 다음 회의에서 정하기로 했어요',
      source: PAST_SOURCE,
    }
    // 빈도를 물었고 이 회의에서도 정했으면 "회의에서는" 칸도 채운다 (세 칸 답변)
    if (/빈도/.test(q) && said(16)) {
      qa.meeting = { text: '주 3회는 피로도가 높다는 이야기가 나와서 주 2회로 정했어요', cites: [14, 15, 16], mainSeq: 15 }
    }
  } else if (/리텐션/.test(q)) {
    qa.meeting = said(12)
      ? { text: '푸시를 줄이면 리텐션이 떨어질 수 있다는 걱정에서 나온 말이에요. 앱을 다시 여는 사용자가 줄어들까 봐 주 3회보다 주 2회를 골랐어요', cites: [12], mainSeq: 12 }
      : { text: '"리텐션"은 아직 이 회의에서 나오지 않았어요' }
    qa.general = { text: '리텐션은 처음 쓴 사용자 중 일정 기간 뒤에도 다시 쓰는 사람의 비율이에요' }
  } else if (/온보딩/.test(q) && /전환/.test(q)) {
    qa.meeting = { text: '전환율을 같이 보자는 이야기는 나오지 않았어요' }
    qa.general = { text: '온보딩을 바꿀 때는 보통 가입 완료율과 첫 주 재방문율을 함께 봐요' }
  } else if (/온보딩/.test(q)) {
    qa.meeting = said(2)
      ? { text: '지금 5단계라 길다는 의견이 나와서 3단계로 줄이기로 했어요', cites: [2, 3, 4], mainSeq: 4 }
      : { text: '온보딩 이야기는 아직 나오지 않았어요' }
    qa.general = { text: '온보딩은 처음 가입한 사용자가 앱 사용법을 익히는 단계예요' }
  } else if (/용어/.test(q)) {
    const term = m.live.notices.find((n) => n.kind === 'term')
    qa.meeting = term ? { text: term.text, cites: [term.seq], mainSeq: term.seq } : { text: '아직 새로 나온 용어가 없어요' }
  } else if (/빈도|방금|무슨 얘기|뭐라고/.test(q)) {
    // 빈도를 물었거나, 빈도 이야기 바로 뒤(대본 16~18줄)에 "방금"을 물으면 빈도 답. 그 뒤로는 마지막 발언을 짚는다
    if (said(16) && (/빈도/.test(q) || m.utterances.length <= 18)) {
      qa.meeting = { text: '주 3회는 피로도가 높다는 이야기가 나와서 주 2회로 정했어요. 반응을 보고 조정하기로 했어요', cites: [14, 15, 16], mainSeq: 15 }
    } else if (m.utterances.length) {
      const last = m.utterances.slice(-2)
      const cur = m.live.currentAgendaId
      const summary = cur ? m.live.summaries[cur] : undefined
      const title = m.agendas.find((a) => a.id === cur)?.title
      // 지금 안건 요약이 있으면 그것으로 답한다 (근거는 그 안건의 마지막 세 줄)
      const tail = summary ? m.utterances.filter((u) => u.agendaId === cur).slice(-3) : last
      qa.meeting = summary && title && tail.length
        ? { text: `「${title}」 이야기 중이에요. ${summary}`, cites: tail.map((u) => u.seq), mainSeq: tail.at(-1)!.seq }
        : { text: `방금은 "${last.at(-1)!.text}"라는 이야기가 나왔어요`, cites: last.map((u) => u.seq), mainSeq: last.at(-1)!.seq }
    } else {
      qa.meeting = { text: '아직 나온 이야기가 없어요' }
    }
  } else {
    qa.status = 'not_found' // 대본에도 지난 회의록 예시에도 없음 (B5-4)
  }
  update((db) => {
    db.chats[meetingId] = [...(db.chats[meetingId] ?? []), qa]
  })
}

const putQA = (meetingId: string, qa: QA) =>
  update((db) => {
    const list = db.chats[meetingId] ?? []
    const i = list.findIndex((x) => x.id === qa.id)
    db.chats[meetingId] = i < 0 ? [...list, qa] : list.map((x) => (x.id === qa.id ? qa : x))
  })

// 서버는 답을 다 만든 뒤에 응답한다. 기다리는 동안 이 회의의 새 답변 실행 기록을 읽어 단계를 보인다 (B5-2).
// 실행 기록은 단계마다 바로 DB 에 남는다 (autocommit). 보내기 전 마지막 답변 실행 번호보다 큰 첫 실행을 이 질문의 것으로 본다.
const STEP_POLL_MS = 700
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))
const lastAnswerRun = async (sid: number) =>
  (await api.runs(sid)).runs.filter((r) => r.kind === 'answer').reduce((n, r) => Math.max(n, r.id), 0)

async function askServer(meetingId: string, serverId: number, question: string, quote?: string, id = uid()) {
  const qa: QA = { id, question, quote, status: 'answering', steps: {}, askedAt: Date.now() }
  putQA(meetingId, qa)
  let done = false
  let steps: AskSteps = {}
  const watch = async (before: number) => {
    while (!done) {
      await sleep(STEP_POLL_MS)
      if (done) return
      try {
        const run = (await api.runs(serverId)).runs.filter((r) => r.kind === 'answer' && r.id > before).sort((a, b) => a.id - b.id)[0]
        if (!run) continue
        const next = askSteps((await api.run(run.id)).toolCalls)
        if (!done && JSON.stringify(next) !== JSON.stringify(steps)) { steps = next; putQA(meetingId, { ...qa, steps }) }
      } catch { /* 단계는 못 읽어도 답은 기다린다 */ }
    }
  }
  try {
    const before = await lastAnswerRun(serverId).catch(() => null)
    if (before != null) void watch(before)
    const full = quote ? `「${quote}」 ${question}` : question
    const { answerId, runId } = await api.ask(full, serverId)
    const [a, run] = await Promise.all([api.answer(answerId), api.run(runId).catch(() => null)])
    done = true
    putQA(meetingId, answerToQA({ ...qa, steps: run ? askSteps(run.toolCalls) : steps }, a))
  } catch (e) {
    done = true
    putQA(meetingId, { ...qa, steps, status: 'failed', error: errText(e) })
  }
}

// B5-3 [다시 시도]: 같은 질문·인용으로 그 자리에서 다시 묻는다
export function retryAsk(meetingId: string, qaId: string) {
  const m = cache.meetings.find((x) => x.id === meetingId)
  const qa = cache.chats[meetingId]?.find((x) => x.id === qaId)
  if (!m || !qa) return
  if (m.server?.id) void askServer(meetingId, m.server.id, qa.question, qa.quote, qa.id)
  else putQA(meetingId, { ...qa, status: 'failed', error: '서버 없이 진행한 회의라 다시 물을 곳이 없어요' })
}

// ---------- 서버와 주고받기 ----------
// 대본을 트는 탭(driver) 하나만 서버와 주고받는다. 어디까지 보냈는지는 회의 안(server)에 두어 탭이 바뀌어도 이어진다.
let serverOn = false
let staticPulled = false
let syncing = false
const quiet = new Map<string, number>() // 종료 뒤 팀 대기열이 연달아 빈 횟수 (/settled 가 없는 예전 서버일 때만 씀)
const SETTLE_LIMIT_MS = 330_000 // 종료 뒤 이 시간이 지나면 마지막 보드를 못 받아도 초안으로 넘어간다 (서버가 ② 전에 기다리는 300초보다 길게, 12-15)
const REVIEW_POLL_MS = 180_000 // 종료 뒤 ② 확인 목록을 기다리는 시간
const LATE_LIMIT_MS = 40 * 60_000 // 받은 데까지로 초안을 만든 뒤에도 팀 서버가 끝나길 기다리는 시간 (서버는 1800초 더 기다린다, LATE_TEAM_FINISH.md)
const PULL_MS = 30_000 // 서버 회의 목록·회의록을 다시 받아 오는 간격

export const useServerOn = () => useSyncExternalStore(subscribe, () => serverOn)

async function checkServer() {
  if (STATIC_DEMO) {
    // 정적 시연판: 담아 둔 회의를 읽기 전용으로 들여오고, 서버 연결로는 보지 않는다 (새 회의는 가짜 데이터로 돈다)
    if (!staticPulled) {
      staticPulled = true
      try { void pullMeetings((await api.listMeetings()).meetings) } catch { /* 담아 둔 기록이 없으면 가짜 데이터만 */ }
    }
    return
  }
  try {
    const { meetings } = await api.listMeetings()
    if (!serverOn) { serverOn = true; emit() }
    void pullMeetings(meetings)
  } catch {
    if (serverOn) { serverOn = false; emit() }
  }
}
void checkServer()
let lastPull = Date.now()
setInterval(() => {
  if (!serverOn) void checkServer()
  else {
    void saveAllMinutes()
    void refreshRag()
    if (Date.now() - lastPull > PULL_MS && document.visibilityState === 'visible') { lastPull = Date.now(); void checkServer() }
  }
}, 5000)
window.addEventListener('focus', () => { if (serverOn) { lastPull = Date.now(); void checkServer() } })

function needsSync(m: Meeting): boolean {
  const s = m.server
  if (!s || m.minutes === 'confirmed') return false
  if (m.status !== 'ended') return true
  if (s.lateBoard && m.endedAt !== null && Date.now() - m.endedAt < LATE_LIMIT_MS) return true
  if (s.lateAt && Date.now() - s.lateAt < REVIEW_POLL_MS) return true // 늦은 마지막 보드로 서버가 ② 를 다시 돈다
  return !s.settled || (m.endedAt !== null && Date.now() - m.endedAt < REVIEW_POLL_MS)
}

function errText(e: unknown): string {
  if (e instanceof ApiError) return e.message
  if (e instanceof Error) return e.name === 'AbortError' ? '시간 초과' : e.message
  return String(e)
}

const patchLink = (id: string, patch: Partial<ServerLink>) =>
  withMeeting(id, (m) => { if (m.server) Object.assign(m.server, patch) })

export async function syncServer() {
  if (syncing || !serverOn) return
  syncing = true
  try {
    for (const m of cache.meetings.filter(needsSync)) {
      try {
        await syncOne(m.id)
        if (cache.meetings.find((x) => x.id === m.id)?.server?.error) patchLink(m.id, { error: null })
      } catch (e) {
        patchLink(m.id, { error: errText(e) })
        if (!(e instanceof ApiError)) { serverOn = false; emit() } // 연결이 끊김
      }
    }
  } finally {
    syncing = false
  }
}

const current = (id: string) => cache.meetings.find((x) => x.id === id)
const toNote = (r: ReviewItem): ReviewNote => ({ id: r.id, kind: r.kind, target: r.target, why: r.why, evidenceSeqs: r.evidenceSeqs, checked: r.checked, resolution: r.resolution })

async function syncOne(id: string) {
  let m = current(id)
  if (!m?.server) return
  // 1) 서버 회의 만들기
  if (m.server.id === null) {
    const created = await api.createMeeting(m.title, m.date, m.series, m.host, m.agendas,
      m.carry ? { meetingId: m.carry.meetingId, done: m.carry.done } : undefined)
    patchLink(id, { id: created.id })
    m = current(id)!
  }
  const sid = m.server!.id!
  if (m.status === 'new') return
  // 1-1) 비서가 미리 만들어 둔 회의: 준비 화면에서 고친 이름·모임·안건으로 바꾸고 시작한 회의로 표시한다
  if (m.server!.planned) {
    await api.startPlanned(sid, { title: m.title, series: m.series, agendas: m.agendas, ...(m.carry ? { carryOver: { meetingId: m.carry.meetingId, done: m.carry.done } } : {}) })
    patchLink(id, { planned: false })
  }
  // 2) 시작 알림과 안건 목록
  if (!m.server!.started) {
    await api.event(sid, 'start', 0)
    await api.agendas(sid, teamAgendas(m))
    patchLink(id, { started: true })
  }
  // 3) 새 발언: WhereWe 발언 저장 + 팀 서버 줄 묶음 (한 줄 = 묶음 하나, 묶음 번호 = 줄 번호)
  const fresh = m.utterances.filter((u) => u.seq > m!.server!.sent)
  if (fresh.length) {
    await api.saveUtterances(sid, fresh.map(teamLine))
    for (const u of fresh) {
      await api.batch(sid, u.seq, [teamLine(u)])
      patchLink(id, { sent: u.seq })
    }
  }
  // 4) 종료 알림
  m = current(id)!
  if (m.status === 'ended' && !m.server!.ended) {
    const last = m.utterances.at(-1)
    await api.event(sid, 'end', (last?.ms ?? m.server!.sent * LINE_MS) + 1000)
    patchLink(id, { ended: true })
  }
  // 5) 결과 받기: 안건 보드, ① 알림, (종료 뒤) ② 확인 목록
  await pullResults(id, sid)
  m = current(id)!
  if (m.server!.ended && !m.server!.settled) {
    const done = await teamSettled(id, sid)
    const late = m.endedAt !== null && Date.now() - m.endedAt > SETTLE_LIMIT_MS
    if (done || late) { // 팀 서버가 종료 처리와 마지막 보드 전송까지 끝낸 뒤다 (보드 밖 할 일 찾기도 끝남)
      await pullResults(id, sid)
      await pullGapTodos(id, sid)
      patchLink(id, { settled: true, ...(late && !done ? { lateBoard: true, error: '팀 서버 정리가 늦어 받은 데까지로 초안을 만들어요' } : {}) })
    }
  } else if (m.server!.lateBoard && await teamSettled(id, sid)) {
    // 받은 데까지로 초안을 만든 뒤 팀 서버가 끝났다: 마지막 보드·보드 밖 할 일을 다시 받는다 (LATE_TEAM_FINISH.md)
    await pullResults(id, sid)
    await pullGapTodos(id, sid)
    m = current(id)!
    const pristine = m.minutes === 'draft' && !m.server!.docTouched
    const missing = m.minutes === 'draft' && !pristine ? lateTodoCount(m) : 0
    patchLink(id, { lateBoard: false, lateAt: Date.now(),
      lateNote: pristine ? '팀 서버 정리가 늦게 끝나 마지막 보드로 초안을 다시 만들었어요'
        : m.minutes === 'draft' ? `팀 서버 정리가 늦게 끝났어요 · 회의록에 없는 보드 할 일 ${missing}개 (고친 초안은 그대로 둬요)` : null })
    if (pristine) buildDraft(id)
  }
}

// 늦게 온 마지막 보드의 할 일 중 회의록 할 일 칸에 근거 줄이 없는 것 (사람이 고친 초안에 새로 생긴 할 일)
function lateTodoCount(m: Meeting): number {
  const cited = new Set((m.doc ?? []).flatMap((s) => s.items.filter((it) => it.isTodo).flatMap((it) => it.cites)))   // 할 일 칸만 (미완료 안건 줄도 마지막 발언을 근거로 씀)
  return m.live.todos.filter((t) => !t.evidenceSeqs.some((q) => cited.has(q))).length
}

// 회의 끝에 AI 가 발언에서 찾은, 보드에 없는 할 일. 서버에 없거나(예전 서버·꺼 둠) 실패했으면 비워 두고 보드 할 일만 쓴다
async function pullGapTodos(id: string, sid: number) {
  const g = await api.gapTodos(sid).catch(() => null)
  const todos = g?.status === 'done' ? g.todos : []
  withMeeting(id, (m) => {
    m.live.gapTodos = todos.map((t, i) => ({ id: `gap-${i}`, agendaId: MISC, task: t.task, owner: t.owner || null, due: t.due || null,
      evidenceSeqs: t.evidenceSeqs }))
  })
}

// 팀 서버가 종료 처리(요약·분류·보드 마무리)와 결과 전송을 끝냈나. 팀 /status 의 queued 는 처리 중인 일감을 세지 않아
// 종료 처리가 도는 30초 안팎 동안에도 0 이라, 그것만 보면 마지막 보드보다 먼저 초안을 만든다 (S5 12-09). 그래서 WhereWe 의 /settled 를 본다.
async function teamSettled(id: string, sid: number): Promise<boolean> {
  try {
    return (await api.settled(sid)).settled
  } catch (e) {
    if (!(e instanceof ApiError && e.status === 404)) return false
    const st = await api.teamStatus(sid).catch(() => ({ queued: 1 })) // /settled 가 없는 예전 서버: 대기열이 3번 연달아 비면 끝으로 본다
    const n = st.queued === 0 ? (quiet.get(id) ?? 0) + 1 : 0
    quiet.set(id, n)
    return n >= 3
  }
}

async function pullResults(id: string, sid: number) {
  const board = await api.board(sid).catch((e) => {
    if (e instanceof ApiError && e.status === 404) return null // 아직 보드가 없음
    throw e
  })
  const { alerts } = await api.alerts(sid)
  const ended = current(id)?.server?.ended
  const review = ended ? (await api.reviewItems(sid)).items : null
  withMeeting(id, (m) => {
    if (board && board.version !== m.server!.boardVersion) {
      Object.assign(m.live, boardToLive(m, board))
      m.server!.boardVersion = board.version
    }
    m.live.notices = alertsToNotices(m, alerts)
    if (review) m.review = review.map(toNote)
  })
}

// ---------- 회의록 서버 저장 ----------
// 고치면 minutesDirty 를 세우고 잠깐 뒤 올린다. 올리기 전에 탭을 닫아도 표시가 저장소에 남아 다음에 다시 올린다.
// 서버는 마지막으로 읽은 version 을 보고, 그사이 다른 곳에서 고쳤으면 거절한다 (409). 그때는 서버 쪽 회의록으로 바꾸고 알린다.
const SAVE_DELAY_MS = 800
const saveTimers = new Map<string, ReturnType<typeof setTimeout>>()
const saving = new Set<string>()
const stuck = new Set<string>() // 서버가 형식 오류(4xx)로 거절한 회의. 다시 고치기 전까지 자동으로 다시 보내지 않는다

function markDirty(m: Meeting) {
  if (!m.server) return
  m.server.minutesDirty = true
  stuck.delete(m.id)
}

function saveSoon(id: string) {
  clearTimeout(saveTimers.get(id))
  saveTimers.set(id, setTimeout(() => { saveTimers.delete(id); void saveMinutes(id) }, SAVE_DELAY_MS))
}

async function saveAllMinutes() {
  for (const m of cache.meetings) if (m.server?.minutesDirty && !saveTimers.has(m.id)) await saveMinutes(m.id)
}

// 서버 회의록을 이 브라우저의 회의에 그대로 넣는다
function applyServerMinutes(m: Meeting, mn: ServerMinutes) {
  m.doc = mn.doc
  m.minutes = mn.status
  if (mn.templateName) m.templateName = mn.templateName
  if (m.server) Object.assign(m.server, { minutesVersion: mn.version, minutesDirty: false, ragStatus: mn.ragStatus, ragError: mn.ragError })
}

export async function saveMinutes(id: string) {
  const m = current(id)
  const s = m?.server
  if (!m || !s?.minutesDirty || s.id === null || !m.doc || !serverOn || saving.has(id) || stuck.has(id)) return
  if (m.minutes !== 'draft' && m.minutes !== 'confirmed') return
  saving.add(id)
  const sent = JSON.stringify([m.doc, m.minutes])
  try {
    const saved = await api.putMinutes(s.id, {
      doc: m.doc, status: m.minutes, templateName: m.templateName, baseVersion: s.minutesVersion ?? null,
    })
    withMeeting(id, (x) => {
      if (!x.server) return
      x.server.minutesVersion = saved.version
      x.server.minutesError = null
      x.server.ragStatus = saved.ragStatus
      x.server.ragError = saved.ragError
      if (JSON.stringify([x.doc, x.minutes]) === sent) x.server.minutesDirty = false // 올리는 사이 또 고쳤으면 다음에 또 올린다
    })
  } catch (e) {
    const cur = e instanceof ApiError ? (e.body as { current?: ServerMinutes | null } | null)?.current : undefined
    if (e instanceof ApiError && e.status === 409 && cur) {
      const why = e.code === 'MINUTES_CONFIRMED'
        ? '다른 곳에서 이미 확정한 회의록이라 그 내용으로 바꿨어요. 이 화면에서 고친 내용은 저장되지 않았어요'
        : '다른 곳에서 먼저 고친 회의록으로 바꿨어요. 이 화면에서 방금 고친 내용은 저장되지 않았으니 다시 넣어 주세요'
      withMeeting(id, (x) => { applyServerMinutes(x, cur); if (x.server) x.server.minutesError = why })
    } else if (e instanceof ApiError && e.status === 409) {
      withMeeting(id, (x) => { if (x.server) x.server.minutesVersion = null }) // 서버에 회의록이 없음: 처음 저장으로 다시
    } else if (e instanceof ApiError && e.status < 500) {
      stuck.add(id)
      withMeeting(id, (x) => { if (x.server) x.server.minutesError = `서버가 회의록 저장을 거절했어요 (${errText(e)})` })
    } else {
      withMeeting(id, (x) => { if (x.server) x.server.minutesError = '서버에 저장하지 못했어요. 연결되면 다시 올려요' })
      if (!(e instanceof ApiError)) { serverOn = false; emit() }
    }
  } finally {
    saving.delete(id)
  }
  if (current(id)?.server?.minutesDirty && !stuck.has(id) && serverOn) saveSoon(id)
}

// 서버 목록을 이 브라우저에 맞춘다.
//  - 이 브라우저에 없는 서버 회의 중 회의록이 있는 것은 받아 온다 (다른 브라우저·기기에서 만든 회의)
//  - 비서가 미리 만들어 둔 회의(planned)는 시작 전인 회의로 받아 온다. 다른 브라우저가 시작했으면 목록에서 뺀다
//  - 이미 있는 회의는 서버 회의록 version 이 더 새로우면 받아 온다 (이 브라우저에 안 올린 고침이 없을 때만)
let pulling = false
async function pullMeetings(list: ServerMeeting[]) {
  if (pulling) return
  pulling = true
  try {
    for (const sm of list) {
      const local = cache.meetings.find((m) => m.server?.id === sm.id)
      if (sm.planned || (local?.server?.planned && local.status === 'new')) {
        pullPlanned(sm, local)
        continue
      }
      if (!sm.minutes_status) continue
      if (!local) {
        const meeting = await importMeeting(sm)
        update((db) => { if (!db.meetings.some((m) => m.server?.id === sm.id)) db.meetings.push(meeting) })
      } else if ((local.server!.minutesVersion ?? 0) < (sm.minutes_version ?? 0) && !local.server!.minutesDirty) {
        const mn = await api.minutes(sm.id)
        withMeeting(local.id, (m) => {
          if (!m.server || m.server.minutesDirty) return
          applyServerMinutes(m, mn)
          m.server.docTouched = true // 다른 곳(다른 브라우저·회의 비서)에서 고친 초안: 늦게 온 보드로 다시 만들지 않는다
        })
      }
    }
  } catch {
    /* 다음에 다시 받는다 */
  } finally {
    pulling = false
  }
}

function pullPlanned(sm: ServerMeeting, local: Meeting | undefined) {
  if (local && local.status !== 'new') return // 이 브라우저에서 막 시작함
  if (local && !sm.planned) return update((db) => { db.meetings = db.meetings.filter((m) => m.id !== local.id) })
  const plan = { title: sm.title, date: sm.meeting_date ?? sm.created_at.slice(0, 10), agendas: sm.agendas, series: sm.series ?? undefined }
  if (local) {
    if (JSON.stringify([local.title, local.date, local.agendas, local.series]) !== JSON.stringify([plan.title, plan.date, plan.agendas, plan.series])) {
      withMeeting(local.id, (m) => { Object.assign(m, plan) })
    }
    return
  }
  update((db) => {
    db.meetings.unshift({
      ...plan, id: `s-${sm.id}`, host: sm.host ?? db.user?.name ?? '나', status: 'new', minutes: 'none', startedAt: null, endedAt: null,
      utterances: [], live: emptyLive(), doc: null, templateName: db.template?.name ?? '기본 양식', server: { ...newLink(), id: sm.id, planned: true },
    })
  })
}

// 회의 비서가 저장한 뒤 바로 목록을 맞춘다
export async function refreshMeetings() {
  while (pulling) await new Promise((r) => setTimeout(r, 100))
  await pullMeetings((await api.listMeetings()).meetings)
}

async function importMeeting(sm: ServerMeeting): Promise<Meeting> {
  const lines = []
  for (let after = 0; ;) {
    const r = await api.utterances(sm.id, after)
    lines.push(...r.utterances)
    if (!r.more || !r.utterances.length) break
    after = r.utterances.at(-1)!.seq
  }
  const mn = await api.minutes(sm.id)
  const review = (await api.reviewItems(sm.id)).items
  const m: Meeting = {
    id: `s-${sm.id}`, title: sm.title, date: sm.meeting_date ?? sm.created_at.slice(0, 10), host: sm.host ?? '',
    ...(sm.series ? { series: sm.series } : {}),
    agendas: sm.agendas, status: 'ended', minutes: mn.status, startedAt: null, endedAt: null,
    // 서버에는 회의 시작부터 잰 시각만 있다 (대본의 벽시계 시각은 없다). 안건 나눔도 받아 오지 않는다
    utterances: lines.map((u) => ({ seq: u.seq, at: clock((u.startMs ?? 0) / 1000), agendaId: MISC, text: u.text })),
    live: emptyLive(), doc: null, templateName: '기본 양식',
    server: {
      ...newLink(), id: sm.id, started: true, sent: lines.at(-1)?.seq ?? 0, ended: true, settled: true, imported: true,
    },
    review: review.map(toNote),
  }
  applyServerMinutes(m, mn)
  return m
}

// ---------- 확정 회의록을 다음 회의 검색에 넣은 상태 ----------
// 확정하면 서버가 팀 RAG 에 넣는다. 넣는 중(sent)인 회의만 5초마다 상태를 다시 읽는다.
let refreshing = false
async function refreshRag() {
  if (refreshing) return
  refreshing = true
  try {
    for (const m of cache.meetings) {
      const s = m.server
      if (m.minutes !== 'confirmed' || !s?.id || s.ragStatus !== 'sent' || s.minutesDirty) continue
      const mn = await api.minutes(s.id)
      withMeeting(m.id, (x) => { if (x.server) Object.assign(x.server, { ragStatus: mn.ragStatus, ragError: mn.ragError }) })
    }
  } catch {
    /* 다음에 다시 읽는다 */
  } finally {
    refreshing = false
  }
}

export async function resendRag(id: string) {
  const sid = current(id)?.server?.id
  if (!sid) return
  try {
    const mn = await api.resendRag(sid)
    withMeeting(id, (x) => { if (x.server) Object.assign(x.server, { ragStatus: mn.ragStatus, ragError: mn.ragError }) })
  } catch (e) {
    withMeeting(id, (x) => { if (x.server) Object.assign(x.server, { ragStatus: 'not_sent', ragError: errText(e) }) })
  }
}

// ---------- ① 알림 [도움 안 됨] (S4) ----------
// 누른 사실만 남긴다. 서버 알림이면 서버에도 (브라우저마다 만든 viewer 로 같은 사람은 한 번만 센다)
const VIEWER_KEY = 'wherewe-viewer'
function viewerId(): string {
  try {
    const v = localStorage.getItem(VIEWER_KEY)
    if (v) return v
    const id = uid() + uid()
    localStorage.setItem(VIEWER_KEY, id)
    return id
  } catch {
    return 'anonymous'
  }
}

export function markNotHelpful(meetingId: string, n: Notice) {
  update((db) => {
    const mine = db.notHelpful?.[meetingId] ?? []
    if (!mine.includes(n.id)) db.notHelpful = { ...(db.notHelpful ?? {}), [meetingId]: [...mine, n.id] }
  })
  const sid = cache.meetings.find((x) => x.id === meetingId)?.server?.id
  if (sid != null && n.alertId != null) {
    api.notHelpful(sid, n.alertId, role, viewerId()).catch((e) =>
      withMeeting(meetingId, (m) => { if (m.server) m.server.error = `도움 안 됨을 저장하지 못함: ${errText(e)}` }))
  }
}
