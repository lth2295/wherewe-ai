// 가짜 저장소. 브라우저 localStorage 에 두고 탭끼리 나눠 쓴다.
// 진행자 탭에서 회의를 시작하면 참석자·공용 보드 탭도 storage 이벤트로 같은 상태를 본다.
// 진짜 서버를 붙일 때는 이 파일의 함수들을 API 호출로 바꾸면 된다.

import { useSyncExternalStore } from 'react'
import { SCRIPT, PAST_SOURCE } from './script'
import type { Agenda, DB, Live, Meeting, MinutesSection, QA, Role, Template, User } from './types'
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

export function update(fn: (db: DB) => void) {
  const next = structuredClone(cache)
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
}

// ---------- 회의 ----------
export function createMeeting(title: string, agendas: string[], host: string): string {
  const id = `m-${uid()}`
  update((db) => {
    db.meetings.unshift({
      id, title, date: new Date().toISOString().slice(0, 10), host,
      agendas: agendas.map((t) => ({ id: `a-${uid()}`, title: t })),
      status: 'new', minutes: 'none', startedAt: null, endedAt: null, utterances: [], live: emptyLive(), doc: null,
      templateName: db.template?.name ?? '기본 양식',
    })
  })
  return id
}

export function saveAgendas(id: string, title: string, agendas: Agenda[]) {
  withMeeting(id, (m) => { m.title = title; m.agendas = agendas })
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
  const running = cache.meetings.filter((m) => m.status === 'running' && m.live.step < SCRIPT.length)
  if (!running.length || !takeDriver()) return
  update((db) => {
    for (const r of running) {
      const m = db.meetings.find((x) => x.id === r.id)
      if (m) playLine(m)
    }
  })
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
// 회의가 끝나면 AI 초안을 만든다 (지금은 회의 중 결정·할 일에서 바로 만든다).
export function buildDraft(id: string) {
  withMeeting(id, (m, db) => {
    const live = m.live
    const decisions = live.decisions.filter((d) => !d.canceled)
    const agendaDecisions = decisions.filter((d) => d.agendaId !== MISC)
    const titled = m.agendas.filter((a) => m.utterances.some((u) => u.agendaId === a.id)).map((a) => a.title)
    const undone = m.agendas.filter((a) => !live.done.includes(a.id))
    const firstSeq = m.utterances.find((u) => u.agendaId !== MISC)?.seq
    const sections: MinutesSection[] = [
      {
        title: '회의 개요',
        items: [{
          id: uid(), cites: firstSeq ? [firstSeq + 1 <= m.utterances.length ? firstSeq + 1 : firstSeq] : [],
          text: titled.length ? `${m.title} 중 ${titled.slice(0, 2).join('과 ')}을 논의함` : `${m.title}을 진행함`,
        }],
      },
      { title: '결정 사항', items: agendaDecisions.map((d) => ({ id: uid(), text: d.text, cites: [d.mainSeq] })) },
      {
        title: '할 일',
        items: [...live.todos].sort((a, b) => a.evidenceSeqs[0] - b.evidenceSeqs[0]).map((t) => ({
          id: uid(), text: t.task, cites: [t.evidenceSeqs.at(-1)!], isTodo: true, owner: t.owner, due: t.due,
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
  })
}

const rank = (order: string[], title: string) => {
  const i = order.findIndex((o) => o.replace(/^\d+\.\s*/, '') === title)
  return i < 0 ? 99 : i
}

export function editItem(id: string, itemId: string, patch: Partial<{ text: string; owner: string; due: string }>) {
  withMeeting(id, (m) => {
    for (const s of m.doc ?? []) {
      const it = s.items.find((x) => x.id === itemId)
      if (it) Object.assign(it, patch)
    }
  })
}

export function addManualItem(id: string, sectionIndex: number) {
  withMeeting(id, (m) => {
    m.doc?.[sectionIndex]?.items.push({ id: uid(), text: '', cites: [], manual: true })
  })
}

export function removeItem(id: string, itemId: string) {
  withMeeting(id, (m) => {
    for (const s of m.doc ?? []) s.items = s.items.filter((x) => x.id !== itemId)
  })
}

export const confirmMinutes = (id: string) => withMeeting(id, (m) => { m.minutes = 'confirmed' })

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
// 진짜는 POST /wherewe/ask. 지금은 대본에 맞춘 가짜 답을 낸다.
export function ask(meetingId: string, question: string, quote?: string) {
  const m = cache.meetings.find((x) => x.id === meetingId)
  if (!m) return
  const said = (n: number) => m.utterances.some((u) => u.seq === n)
  const q = `${quote ?? ''} ${question}`
  const qa: QA = { id: uid(), question, quote }
  if (/지난|처음|저번|전에/.test(question)) {
    qa.past = {
      text: '10/16 "푸시 알림 1차 논의" 회의에서 야간(22~8시)에는 푸시를 보내지 않기로 정했어요. 빈도는 다음 회의에서 정하기로 했어요',
      source: PAST_SOURCE,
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
    if (said(16)) {
      qa.meeting = { text: '주 3회는 피로도가 높다는 이야기가 나와서 주 2회로 정했어요. 반응을 보고 조정하기로 했어요', cites: [14, 15, 16], mainSeq: 15 }
    } else if (m.utterances.length) {
      const last = m.utterances.slice(-2)
      qa.meeting = { text: `방금은 "${last.at(-1)!.text}"라는 이야기가 나왔어요`, cites: last.map((u) => u.seq), mainSeq: last.at(-1)!.seq }
    } else {
      qa.meeting = { text: '아직 나온 이야기가 없어요' }
    }
  } else {
    qa.meeting = { text: '이 질문에 맞는 이야기는 회의에서 나오지 않았어요' }
  }
  update((db) => {
    db.chats[meetingId] = [...(db.chats[meetingId] ?? []), qa]
  })
}
