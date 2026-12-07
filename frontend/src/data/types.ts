// 화면이 쓰는 데이터 모양.
// 회의 중 데이터(결정·할 일·알림)는 wherewe API(안건 보드, /alerts, /review-items, /ask)와 맞춰 두었다.
// 지금은 모두 가짜 저장소(store.ts)가 채운다.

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
}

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
export type NoticeKind = 'term' | 'past' | 'missing' | 'conflict'
export interface Notice {
  id: string
  kind: NoticeKind
  at: string
  text: string
  seq: number
}

export interface Live {
  step: number // 대본을 어디까지 틀었는지
  currentAgendaId: string | null
  done: string[] // 진행자가 완료로 표시한 안건
  decisions: Decision[]
  todos: Todo[]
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
}

export interface DB {
  user: User | null
  meetings: Meeting[]
  template: Template | null
  chats: Record<string, QA[]> // 회의별 내 질문 (나에게만 보임)
}
