// WhereWe 서버(wherewe/api) 호출. 개발 서버는 /wherewe, /internal 을 서버로 넘긴다 (vite.config.ts).
// 서버 모양은 wherewe/api/routes.py, 팀 서버 입력 모양은 summary/input_adapter.py 를 따른다.
import type { MinutesSection, RagStatus } from './types'

export class ApiError extends Error {
  status: number
  code: string
  body: unknown // 오류 응답 본문 전체 (회의록 409 는 current 에 서버 쪽 회의록이 있다)
  constructor(status: number, code: string, detail: string, body: unknown = null) {
    super(`${status} ${code}: ${detail}`)
    this.status = status
    this.code = code
    this.body = body
  }
}

// 정적 시연판 (GitHub Pages, VITE_STATIC_DEMO=1): 서버 대신 미리 뽑아 둔 응답 파일(public/demo-api)을 읽는다.
// 파일은 진짜 모델로 돌린 E2E 실행의 회의 두 개다 (wherewe/eval/export_demo_api.py). 쓰기는 하지 않는다.
export const STATIC_DEMO = import.meta.env.VITE_STATIC_DEMO === '1'

// export_demo_api.static_path 와 같은 규칙: % 인코딩을 풀고, 앞 / 를 떼고, ? 는 / 로, 영문·숫자·/_.- 밖의 글자는 _ + 코드포인트 16진수로
export function staticPath(path: string): string {
  const p = decodeURIComponent(path).replace(/^\/+/, '').replace('?', '/')
  return [...p].map((c) => (/[A-Za-z0-9/_.-]/.test(c) ? c : `_${c.codePointAt(0)!.toString(16)}`)).join('') + '.json'
}

async function staticCall<T>(method: string, path: string): Promise<T> {
  if (method !== 'GET') throw new ApiError(403, 'STATIC_DEMO', '정적 시연판은 서버에 저장하지 않아요')
  const res = await fetch(`${import.meta.env.BASE_URL}demo-api/${staticPath(path)}`)
  if (!res.ok) throw new ApiError(404, 'NOT_RECORDED', '이 시연판에 담지 않은 기록이에요')
  return (await res.json()) as T
}

async function call<T>(method: string, path: string, body?: unknown, timeoutMs = 15000): Promise<T> {
  if (STATIC_DEMO) return staticCall<T>(method, path)
  const ctrl = new AbortController()
  const t = setTimeout(() => ctrl.abort(), timeoutMs)
  try {
    const res = await fetch(path, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: ctrl.signal,
    })
    const text = await res.text()
    const data = text ? JSON.parse(text) : null
    if (!res.ok) throw new ApiError(res.status, data?.error ?? 'HTTP', data?.detail ?? res.statusText, data)
    return data as T
  } finally {
    clearTimeout(t)
  }
}

// ---------- 서버가 돌려주는 모양 ----------
export interface ServerMeeting {
  id: number
  title: string
  status: string
  meeting_date: string | null
  series: string | null
  host: string | null
  agendas: { id: string; title: string }[]
  created_at: string
  minutes_status?: 'draft' | 'confirmed' | null // 목록에서만 온다
  minutes_version?: number | null
  planned?: boolean // 시작 전에 회의 비서가 만들어 둔 회의
}
export interface ServerUtterance { seq: number; startMs: number | null; endMs: number | null; speaker: string | null; text: string }
export interface ServerMinutes {
  status: 'draft' | 'confirmed'
  templateName: string | null
  doc: MinutesSection[]
  version: number
  updatedAt: string
  confirmedAt: string | null
  ragStatus: RagStatus | null // 확정 회의록을 팀 RAG 에 넣은 상태 (null: 아직 안 보냄·RAG 꺼짐)
  ragError: string | null
}

export interface EvidenceItem { id?: string; text: string; evidenceSeqs: number[] }
export interface BoardDecisionPoint { decisionPointId: number; status: string; decisionText: string | null; evidenceSeqs: number[] }
export interface BoardTodo { id: string; task: string; assigneeName: string | null; dueText: string | null; evidenceSeqs: number[] }
export interface BoardAgenda {
  agendaId: number | string
  status: string
  summary?: EvidenceItem[]
  todos?: BoardTodo[]
  decisionPoints?: BoardDecisionPoint[]
}
export interface Board { basedOnSeq?: number; currentAgendaId: number | string | null; agendas: BoardAgenda[] }
export interface BoardResponse { version: number; board: Board; updatedAt: string }

export interface ServerAlert { id: number; kind: string; text: string; evidenceSeqs: number[]; atSeq: number | null; createdAt: string; pastRef?: string | null; notHelpful?: number
  notHelpfulHost?: number // 그중 진행자가 누른 수 (진행자가 누르면 ② 확인 목록에 다시 안 올라감)
  quiet?: boolean // 진행자가 같은 종류 둘에 [도움 안 됨]을 누른 뒤 생김 → 회의 중 카드로 안 띄움 (wherewe/docs/ALERT_FEEDBACK.md)
}
export interface ReviewItem { id: number; kind: string; target: string; why: string; evidenceSeqs: number[]; checked: boolean; resolution: string | null }
export interface PreviousTodos { meetingId: number | null; title: string | null; source: 'minutes' | 'board' | null; todos: string[] }
export interface ServerBox { text: string; cites?: number[]; mark?: string }
export interface ServerAnswer {
  id: number
  status: 'answered' | 'not_found' | 'failed'
  meeting: ServerBox | null
  past: ServerBox | null
  general: ServerBox | null
}
export interface GapTodos {
  status: 'none' | 'running' | 'done' | 'failed'
  runId: number | null
  todos: { task: string; owner: string | null; due: string | null; evidenceSeqs: number[] }[]
}
// 회의 비서 (wherewe/docs/ASSISTANT_AGENT.md). 회의 번호는 글자이고, 이번에 새로 만들자고 한 회의는 new1 처럼 온다
export interface SecretaryChange {
  id: string
  do: 'create_meeting' | 'add_agenda' | 'edit_todo' | 'add_todo'
  meeting: string
  title?: string
  series?: string | null
  date?: string
  agendas?: string[]
  text?: string
  before?: { owner: string | null; due: string | null }
  owner?: string | null
  due?: string | null
}
export interface SecretaryRun {
  runId: number
  status: 'running' | 'done' | 'failed'
  request: string
  steps: ToolCall[]
  final: string | null
  changes: SecretaryChange[]
  meetings: Record<string, { title: string; series: string; date: string }>
  applied: Record<string, { result: 'saved' | 'changed' | 'confirmed' | 'exists' | 'started' | 'gone'; meetingId?: number }>
}
// 회의 준비 조사 (wherewe/docs/PREP_AGENT.md)
export interface PrepStep { tool: string; input: Record<string, unknown>; result?: Record<string, unknown> | null; error?: string }
export interface PrepItem {
  key: string
  kind: 'todo' | 'topic'
  text: string
  meeting: number // meetings 의 n
  owner: string | null
  due: string | null
  status: '끝남' | '안 끝남' | '바뀜' | '말 없음' | '확인 필요' | '처음 확인'
  evidence: { meeting: number; seq: number; text: string }[]
  reason: string
  steps: PrepStep[]
}
export interface Prep {
  status: 'none' | 'running' | 'done' | 'failed'
  runId: number | null
  mode?: 'agent' | 'fixed'
  progress?: { done: number; total: number | null }
  items?: PrepItem[]
  agendas?: { key: string; title: string; tags: string[] }[]
  left?: number
  meetings?: { n: number; id: number; title: string; date: string }[]
  stale?: boolean
}
// AI가 한 일 보기 (E1)
export interface RunSummary {
  id: number
  kind: 'assistant_agent' | 'assistant_fixed' | 'review' | 'answer' | 'gap_todos' | 'prep_agent' | 'prep_fixed' | 'prep_all' | 'secretary'
  status: 'running' | 'done' | 'failed'
  model: string | null
  llmCalls: number
  toolCalls: number
  stopReason: string | null
  error: string | null
  startedAt: string
  finishedAt: string | null
}
export interface ToolCall { step: number; tool: string; input: Record<string, unknown>; result: Record<string, unknown> | null; error: string | null }
export interface RunDetail { id: number; kind: string; status: string; tool_calls: number; llm_calls: number; stop_reason: string | null; toolCalls: ToolCall[] }
export interface AssistantDecision {
  id: number
  runId: number | null
  itemKey: string
  itemType: 'todo' | 'decision' | 'scan' | 'other'
  itemText: string | null
  decision: '알림' | '보류' | '안 함'
  reason: string
  atSeq: number | null
  final: boolean
  toolCalls: number
  modelError: boolean
}
export interface TeamStatus { queued: number }

// 팀 서버에 넣는 줄 (팀 입력 형식)
export interface TeamLine { seq: number; startMs: number; endMs: number; text: string }
export interface TeamAgenda {
  agendaId: number
  position: number
  title: string
  decisionPoints: { decisionPointId: number; position: number; text: string }[]
}

// ---------- 호출 ----------
export const api = {
  listMeetings: () => call<{ meetings: ServerMeeting[] }>('GET', '/wherewe/meetings', undefined, 4000),
  createMeeting: (title: string, meetingDate: string, series: string | undefined, host: string, agendas: { id: string; title: string }[],
    carryOver?: { meetingId: number; done: string[] }) =>
    call<ServerMeeting>('POST', '/wherewe/meetings', {
      title, meetingDate, agendas, ...(series ? { series } : {}), ...(host.trim() ? { host } : {}), ...(carryOver ? { carryOver } : {}),
    }),
  previousTodos: (series: string) =>
    call<PreviousTodos>('GET', `/wherewe/previous-todos?series=${encodeURIComponent(series)}`, undefined, 4000),
  prep: (series: string) => call<Prep>('GET', `/wherewe/prep?series=${encodeURIComponent(series)}`, undefined, 8000),
  runPrep: (series: string) => call<{ runId: number; started: boolean }>('POST', '/wherewe/prep/run', { series }),
  secretary: (runId: number) => call<SecretaryRun>('GET', `/wherewe/secretary/${runId}`, undefined, 8000),
  runSecretary: (request: string) => call<{ runId: number }>('POST', '/wherewe/secretary/run', { request }),
  applySecretary: (runId: number, accept: string[]) => call<Pick<SecretaryRun, 'applied'>>('POST', `/wherewe/secretary/${runId}/apply`, { accept }),
  startPlanned: (id: number, m: { title: string; series?: string; agendas: { id: string; title: string }[]; carryOver?: { meetingId: number; done: string[] } }) =>
    call<ServerMeeting>('PUT', `/wherewe/meetings/${id}/plan`, { ...m, start: true }),
  checkReview: (id: number, itemId: number, checked: boolean, resolution: string | null) =>
    call<ReviewItem>('PUT', `/wherewe/meetings/${id}/review-items/${itemId}`, { checked, ...(resolution ? { resolution } : {}) }),
  utterances: (id: number, after = 0) =>
    call<{ utterances: ServerUtterance[]; more: boolean }>('GET', `/wherewe/meetings/${id}/utterances?after=${after}`),
  minutes: (id: number) => call<ServerMinutes>('GET', `/wherewe/meetings/${id}/minutes`),
  // baseVersion: 마지막으로 읽거나 저장한 version (처음이면 null). 그사이 다른 곳에서 고쳤으면 409
  putMinutes: (id: number, body: { doc: MinutesSection[]; status: 'draft' | 'confirmed'; templateName: string; baseVersion: number | null }) =>
    call<ServerMinutes>('PUT', `/wherewe/meetings/${id}/minutes`, body),
  resendRag: (id: number) => call<ServerMinutes>('POST', `/wherewe/meetings/${id}/minutes/rag`),
  saveUtterances: (id: number, lines: TeamLine[]) =>
    call<{ added: number }>('POST', `/wherewe/meetings/${id}/utterances`, { lines }),
  board: (id: number) => call<BoardResponse>('GET', `/wherewe/meetings/${id}/board`),
  alerts: (id: number) => call<{ alerts: ServerAlert[] }>('GET', `/wherewe/meetings/${id}/alerts`),
  notHelpful: (id: number, alertId: number, role: 'host' | 'guest', viewer: string) =>
    call<{ alertId: number; notHelpful: number }>('POST', `/wherewe/meetings/${id}/alerts/${alertId}/not-helpful`, { role, viewer }),
  reviewItems: (id: number) => call<{ items: ReviewItem[] }>('GET', `/wherewe/meetings/${id}/review-items`),
  ask: (question: string, meetingId: number) =>
    call<{ answerId: number; runId: number; status: string }>('POST', '/wherewe/ask', { question, meetingId }, 120000),
  answer: (answerId: number) => call<ServerAnswer>('GET', `/wherewe/answers/${answerId}`),
  runs: (id: number) => call<{ runs: RunSummary[] }>('GET', `/wherewe/meetings/${id}/runs`),
  run: (runId: number) => call<RunDetail>('GET', `/wherewe/runs/${runId}`),
  decisions: (id: number) => call<{ decisions: AssistantDecision[] }>('GET', `/wherewe/meetings/${id}/assistant-decisions`),
  // 회의 끝에 AI 가 발언에서 찾은, 안건 보드에 없는 할 일 (wherewe/docs/GAP_TODOS.md)
  gapTodos: (id: number) => call<GapTodos>('GET', `/wherewe/meetings/${id}/gap-todos`),

  // 팀 서버 (회의 진행)
  event: (id: number, event: 'start' | 'end', atMs: number) =>
    call('POST', `/internal/meetings/${id}/events`, { meetingId: id, event, atMs, wall: new Date().toISOString() }),
  agendas: (id: number, agendas: TeamAgenda[]) =>
    call('PUT', `/internal/meetings/${id}/agendas`, { meetingId: id, version: 1, agendas }),
  batch: (id: number, batch: number, lines: TeamLine[]) =>
    call('POST', `/internal/meetings/${id}/batches`, { meetingId: id, batch, lines, edits: [] }),
  teamStatus: (id: number) => call<TeamStatus>('GET', `/internal/meetings/${id}/status`),
  settled: (id: number) => call<{ settled: boolean }>('GET', `/wherewe/meetings/${id}/settled`),
}
