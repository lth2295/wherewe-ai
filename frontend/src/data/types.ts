// 화면이 쓰는 데이터 모양.
// 회의 중 데이터(결정·할 일·알림)는 wherewe API(안건 보드, /alerts, /review-items, /ask)와 맞춰 두었다.
// 서버가 켜져 있으면 새로 만든 회의는 서버(wherewe/api)가 채우고, 아니면 가짜 저장소(store.ts)가 채운다.

export type Role = 'host' | 'guest'

export const MISC = 'misc' // 미정 안건 (안건에 없는 이야기)

export interface Agenda {
  id: string
  title: string
}

export interface Utterance {
  seq: number
  at: string // 발언 시각 "14:31"
  agendaId: string
  text: string
  ms?: number // 회의 시작부터 잰 시각(밀리초). 실제 회의만 있다 (대본은 줄 번호로 정한다)
}

// 회의 진행 방식. script: 데모 대본을 틀어 준다, live: 진행자가 발언을 직접 넣는다 (입력 또는 브라우저 음성 인식)
export type InputMode = 'script' | 'live'

export interface Decision {
  id: string
  agendaId: string
  text: string
  at: string
  mainSeq: number // 결정이 나온 줄
  evidenceSeqs: number[]
  canceled: boolean
}

export interface Todo {
  id: string
  agendaId: string
  task: string
  owner: string | null
  due: string | null
  evidenceSeqs: number[]
}

// ① 먼저 알려드려요
export type NoticeKind = 'term' | 'past' | 'missing' | 'conflict' | 'check'
export interface Notice {
  id: string
  kind: NoticeKind
  at: string
  text: string
  seq: number
  evidence?: number[] // 근거 발언 줄 (없으면 seq 한 줄)
  pastRef?: string // 지난 결정과 달라 보일 때 근거가 된 지난 회의록 줄
  alertId?: number // 서버 ① 알림 번호 ([도움 안 됨]을 서버에 남길 때)
  quiet?: boolean // 진행자가 같은 종류 알림 둘에 [도움 안 됨]을 누른 뒤 생긴 알림: 카드로 안 띄우고 회의 끝 확인 목록으로만
}

export interface Live {
  step: number // 대본을 어디까지 틀었는지
  currentAgendaId: string | null
  done: string[] // 진행자가 완료로 표시한 안건
  decided?: string[] // 팀 서버 보드가 결정됨(DECIDED)으로 본 안건. 완료 표시를 안 눌러도 회의록에서 미완료로 쓰지 않는다
  decisions: Decision[]
  todos: Todo[]
  gapTodos?: Todo[] // 회의 끝에 AI가 발언에서 찾은, 보드에 없는 할 일 (wherewe/docs/GAP_TODOS.md). 초안 할 일 칸에 보드 할 일과 함께 넣는다
  notices: Notice[]
  summaries: Record<string, string>
  issues: Record<string, string>
  aiAt: string | null // 마지막 AI 정리 시각
  boardView: 'agenda' | 'all'
}

// 회의록 한 줄. cites 는 근거 발언 번호, blanks 는 비어 있는 칸
export interface MinutesItem {
  id: string
  text: string
  label?: string // "다음 회의 일정" 같은 굵은 머리말
  cites: number[]
  manual?: boolean // 사람이 직접 쓴 줄
  owner?: string | null
  due?: string | null
  isTodo?: boolean
  found?: boolean // AI가 발언에서 찾은 할 일 (안건 보드에 없던 것)
}

export interface MinutesSection {
  title: string
  items: MinutesItem[]
}

export interface Meeting {
  id: string
  title: string
  date: string // YYYY-MM-DD
  host: string
  agendas: Agenda[]
  status: 'new' | 'running' | 'ended'
  minutes: 'none' | 'drafting' | 'draft' | 'confirmed'
  startedAt: number | null
  endedAt: number | null
  utterances: Utterance[]
  live: Live
  doc: MinutesSection[] | null
  templateName: string
  series?: string // 이어지는 모임 이름. 서버는 같은 모임의 앞 회의에서 할 일·회의록을 이어서 본다
  input?: InputMode // 없으면 script (예전에 만든 회의)
  server?: ServerLink // 서버로 진행하는 회의만 있다
  review?: ReviewNote[] // ② 마무리 확인 목록 (서버 회의만)
  carry?: CarryOver // 앞 회의 할 일 고르기 (서버 회의, 같은 모임에 앞 회의가 있을 때만)
}

// 서버와 어디까지 주고받았는지. 탭끼리 나눠 쓰도록 회의 안에 둔다.
export interface ServerLink {
  id: number | null // 서버 회의 번호 (만들기 전이면 null)
  started: boolean // 시작 알림·안건 목록을 보냈는지
  sent: number // 팀 서버에 보낸 마지막 줄 번호
  ended: boolean // 종료 알림을 보냈는지
  settled: boolean // 종료 뒤 팀 처리가 끝나 마지막 보드까지 받았는지
  boardVersion: number | null
  error: string | null // 마지막 오류 (화면에 짧게 보인다)
  // 회의록 서버 저장 (예전에 만든 회의에는 없을 수 있다)
  minutesVersion?: number | null // 서버 회의록 version (마지막으로 저장하거나 받아 온 것)
  minutesDirty?: boolean // 아직 서버에 올리지 못한 고침이 있음
  minutesError?: string | null
  planned?: boolean // 회의 비서가 서버에 미리 만들어 둔 회의 (시작하면 지운다)
  imported?: boolean // 다른 브라우저에서 만든 회의를 서버에서 받아 옴 (회의 중 상태는 없다)
  // 팀 서버 정리가 기다림 상한보다 늦을 때 (12-16, wherewe/docs/LATE_TEAM_FINISH.md)
  lateBoard?: boolean // 받은 데까지로 초안을 만들었고, 팀 서버가 끝나길 계속 기다리는 중
  lateAt?: number | null // 늦게 끝난 팀 서버의 마지막 보드를 받은 때 (그 뒤 ② 를 다시 기다린다)
  lateNote?: string | null // 회의록 작성 화면에 보일 안내
  docTouched?: boolean // AI 초안을 만든 뒤 사람이 회의록을 고쳤는지 (안 고쳤으면 늦게 온 보드로 초안을 다시 만든다)
  ragStatus?: RagStatus | null // 확정 회의록을 다음 회의 검색(팀 RAG)에 넣은 상태
  ragError?: string | null
}

// sent: 넣는 중, ready: 다음 회의에서 찾을 수 있음, failed: 팀 처리 실패, not_sent: 보내지 못함
export type RagStatus = 'sent' | 'ready' | 'failed' | 'not_sent'

export interface ReviewNote {
  id: number
  kind: string // conflict | open_todo | carry_over | held | citation | weak (② 가 정한 종류)
  target: string
  why: string
  evidenceSeqs: number[]
  checked?: boolean // 사람이 확인함 (서버에 남는다)
  resolution?: string | null // 고른 버튼 이름 (예: 바뀐 결정이에요)
}

// 회의 준비(A4)에서 본 앞 회의 할 일과 [끝남]으로 고른 것. 나머지는 [이어서] (② 가 오늘 어떻게 됐는지 본다)
export interface CarryOver {
  meetingId: number // 서버의 앞 회의 번호
  title: string
  todos: string[]
  done: string[]
}

export interface Template {
  name: string
  fileName: string
  sections: string[]
}

export interface User {
  name: string
  email: string
}

// 세 칸 답변 (wherewe /ask 의 meeting / past / general 칸)
export interface AnswerBox {
  text: string
  cites?: number[]
  mainSeq?: number
  source?: string // 지난 회의록 출처
}

export interface QA {
  id: string
  question: string
  quote?: string
  meeting?: AnswerBox
  past?: AnswerBox
  general?: AnswerBox
  pending?: boolean // 예전에 저장한 질문의 "기다리는 중" 표시. 지금은 status 를 쓴다
  status?: AskStatus
  steps?: AskSteps
  askedAt?: number // 보낸 시각 (ms). 기다리는 중인 채로 너무 오래되면 실패로 본다 (탭을 닫아 답을 놓친 경우)
  error?: string // 서버에 닿지 못했을 때의 오류 글
}

// B5-1~4: 답변 중 / 답함 / 어디에도 없음 / 만들지 못함
export type AskStatus = 'answering' | 'answered' | 'not_found' | 'failed'

// 서버가 답을 만드는 동안 실행 기록에 쌓은 단계 (B5-2). 모르는 칸은 비워 둔다
export interface AskSteps {
  lines?: number // 읽은 이 회의 발언 줄 수
  pastDocs?: number // 찾아볼 앞 회의록 수 (0 이면 지난 회의록 찾기를 건너뜀)
  pastHits?: number // 지난 회의록에서 찾은 조각 수
  pastError?: boolean // 지난 회의록 검색이 실패함 (회의 내용으로만 답함)
}

export interface DB {
  user: User | null
  meetings: Meeting[]
  template: Template | null
  chats: Record<string, QA[]> // 회의별 내 질문 (나에게만 보임)
  notHelpful?: Record<string, string[]> // 회의별로 내가 [도움 안 됨]을 누른 알림 id
}
