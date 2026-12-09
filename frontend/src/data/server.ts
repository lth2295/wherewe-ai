// 서버 응답을 화면 데이터 모양으로 바꾸는 함수들 (부수 효과 없음).
// 안건 번호: 화면의 안건 순서(0, 1, 2) ↔ 서버 agendaId(1, 2, 3).

import type { BoardResponse, ServerAlert, ServerAnswer, TeamAgenda, TeamLine, ToolCall } from './api'
import type { AnswerBox, AskSteps, AskStatus, Decision, Live, Meeting, Notice, QA, Todo, Utterance } from './types'
import { MISC } from './types'

export const LINE_MS = 2500 // 대본 한 줄의 길이로 보는 시간 (팀 서버에 넣는 발언 시각)

export function teamAgendas(m: Meeting): TeamAgenda[] {
  // 화면에는 "결정할 사항"을 따로 받지 않아서, 안건 제목을 결정할 사항 하나로 보낸다.
  return m.agendas.map((a, i) => ({
    agendaId: i + 1,
    position: i + 1,
    title: a.title,
    decisionPoints: [{ decisionPointId: (i + 1) * 10 + 1, position: 1, text: a.title }],
  }))
}

// 실제 회의 줄은 넣은 시각(ms)을, 대본 줄은 줄 번호로 정한 시각을 쓴다
export const teamLine = (u: Utterance): TeamLine => {
  const start = u.ms ?? (u.seq - 1) * LINE_MS
  return { seq: u.seq, startMs: start, endMs: start + LINE_MS - 200, text: u.text }
}

function localAgendaId(m: Meeting, serverId: number | string | null | undefined): string {
  if (serverId === null || serverId === undefined) return MISC
  return m.agendas[Number(serverId) - 1]?.id ?? MISC
}

const atOf = (m: Meeting, seq: number | undefined) =>
  (seq !== undefined && m.utterances.find((u) => u.seq === seq)?.at) || ''

export function hhmm(iso: string): string {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '' : `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

// 안건 보드 → 결정·할 일·요약·지금 안건. 사람이 지운(canceled) 결정은 다시 살리지 않는다.
export function boardToLive(m: Meeting, res: BoardResponse): Partial<Live> {
  const canceled = new Set(m.live.decisions.filter((d) => d.canceled).map((d) => d.id))
  const decisions: Decision[] = []
  const todos: Todo[] = []
  const summaries: Record<string, string> = {}
  const decided: string[] = []
  for (const a of res.board.agendas ?? []) {
    const agendaId = localAgendaId(m, a.agendaId)
    if (a.status === 'DECIDED' && agendaId !== MISC) decided.push(agendaId)
    for (const p of a.decisionPoints ?? []) {
      if (p.status !== 'DECIDED' || !p.decisionText) continue
      const id = `dp-${a.agendaId}-${p.decisionPointId}`
      const ev = [...(p.evidenceSeqs ?? [])].sort((x, y) => x - y)
      const main = ev.at(-1) ?? 0
      decisions.push({ id, agendaId, text: p.decisionText, at: atOf(m, main), mainSeq: main, evidenceSeqs: ev, canceled: canceled.has(id) })
    }
    for (const t of a.todos ?? []) {
      todos.push({ id: t.id, agendaId, task: t.task, owner: t.assigneeName, due: t.dueText, evidenceSeqs: [...(t.evidenceSeqs ?? [])].sort((x, y) => x - y) })
    }
    const text = (a.summary ?? []).map((s) => s.text).join(' ').trim()
    if (text) summaries[agendaId] = text
  }
  decisions.sort((x, y) => x.mainSeq - y.mainSeq)
  const out: Partial<Live> = { decisions, todos, summaries, decided, aiAt: hhmm(res.updatedAt) || m.live.aiAt }
  if (res.board.currentAgendaId !== null && res.board.currentAgendaId !== undefined) {
    out.currentAgendaId = localAgendaId(m, res.board.currentAgendaId)
  }
  return out
}

// ① 알림 → "먼저 알려드려요". 최신이 맨 위.
const NOTICE_KIND: Record<string, Notice['kind']> = {
  missing_owner_or_due: 'missing',
  conflict: 'conflict',
  carry_over: 'past',
  weak_evidence: 'check',
}

export function alertsToNotices(m: Meeting, alerts: ServerAlert[]): Notice[] {
  return [...alerts].sort((a, b) => b.id - a.id).map((a) => {
    const seq = a.atSeq ?? a.evidenceSeqs.at(-1) ?? 0
    return { id: `al-${a.id}`, kind: NOTICE_KIND[a.kind] ?? 'check', at: atOf(m, seq) || hhmm(a.createdAt), text: a.text, seq,
      evidence: a.evidenceSeqs, ...(a.pastRef ? { pastRef: a.pastRef } : {}), alertId: a.id }
  })
}

// 세 칸 답변 → 질문 카드
export function answerToQA(qa: QA, a: ServerAnswer): QA {
  const box = (b: ServerAnswer['meeting']): AnswerBox | undefined =>
    b ? { text: b.text, cites: b.cites, mainSeq: b.cites?.at(-1) } : undefined
  const out: QA = { ...qa, pending: false, status: a.status, meeting: undefined, past: undefined, general: undefined, error: undefined }
  if (a.status === 'failed') return out
  out.meeting = box(a.meeting)
  out.past = a.past ? { text: a.past.text } : undefined // 지난 회의록 근거 번호는 그 답 안에서만 쓰는 번호라 회의 줄로 잇지 않는다
  out.general = a.general ? { text: a.general.text } : undefined
  return out
}

// 답변 실행 기록(도구 호출) → 지금까지 한 단계. wherewe/api/real_ai.py 의 ask 가 남기는 순서를 따른다
export function askSteps(calls: ToolCall[]): AskSteps {
  const st: AskSteps = {}
  for (const c of calls) {
    const r = (c.result ?? {}) as Record<string, unknown>
    if (c.tool === 'get_utterances') {
      if (typeof r.count === 'number') st.lines = r.count
      if (typeof r.pastDocs === 'number') st.pastDocs = r.pastDocs
    } else if (c.tool === 'search_past_minutes') {
      if (c.error) st.pastError = true
      else st.pastHits = (st.pastHits ?? 0) + (typeof r.count === 'number' ? r.count : 0)
    }
  }
  return st
}

// 저장된 질문의 지금 상태. 예전 질문(status 없음)과, 기다리는 중인 채로 남은 질문(답을 받기 전에 탭을 닫음)을 함께 다룬다
export const ASK_GIVE_UP_MS = 120_000
export function askStatus(qa: QA, now: number): AskStatus {
  const s = qa.status ?? (qa.pending ? 'answering' : 'answered')
  if (s === 'answering' && qa.askedAt && now - qa.askedAt > ASK_GIVE_UP_MS) return 'failed'
  return s
}
