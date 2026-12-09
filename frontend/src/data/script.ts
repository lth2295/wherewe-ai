// 가짜 회의 대본. 화면 설계의 "앱 리뉴얼 기획 회의"를 그대로 옮겼다.
// 진행 중인 회의는 이 대본을 한 줄씩 틀고, 줄마다 붙은 AI 결과(결정·알림·요약)를 함께 낸다.
// agenda 는 회의 안건의 순서(0, 1, 2)이거나 미정 안건(MISC)이다.

import { MISC } from './types'

type AgendaRef = number | typeof MISC

export interface ScriptLine {
  at: string
  agenda: AgendaRef
  text: string
  switchTo?: boolean // 이 줄에서 지금 안건이 바뀐다
  markDone?: AgendaRef // 앞 안건을 완료로 표시
  decision?: { id: string; text: string; evidence: number[]; main?: number } // main: 결정이 나온 줄 (기본은 이 줄)
  todo?: { id: string; task: string; owner: string | null; due: string | null; evidence: number[] }
  notice?: { id: string; kind: 'term' | 'past' | 'missing' | 'conflict'; text: string }
  summary?: string
  issue?: string | null
  aiAt?: string
}

export const SCRIPT: ScriptLine[] = [
  { at: '11:00', agenda: 0, text: '오늘은 앱 리뉴얼 방향부터 볼게요. 먼저 온보딩이요', switchTo: true },
  {
    at: '11:02', agenda: 0, text: '온보딩 단계가 지금 5단계라 너무 길다는 의견이 많아요',
    notice: { id: 'n1', kind: 'term', text: '"온보딩"은 처음 가입 후 앱 사용법을 익히는 단계예요' },
  },
  { at: '11:20', agenda: 0, text: '3단계로 줄이면 어떨까요' },
  {
    at: '11:40', agenda: 0, text: '좋아요, 온보딩은 3단계로 줄이죠. 화면 시안은 디자인팀이 월요일까지 주세요',
    decision: { id: 'd1', text: '온보딩은 3단계로 줄임', evidence: [2, 3, 4] },
    todo: { id: 't0', task: '새 가입 흐름 화면 시안', owner: '디자인팀', due: '11/3(월)', evidence: [4] },
    summary: '온보딩 단계를 5단계에서 3단계로 줄이기로 함', aiAt: '11:42',
  },
  { at: '12:10', agenda: 0, text: '첫 화면에서 회원가입을 건너뛸 수 있게 하자는 얘기도 있었어요' },
  {
    at: '12:15', agenda: 0, text: '그건 허용하죠. 먼저 둘러보고 가입하게요',
    decision: { id: 'd2', text: '첫 화면에서 회원가입 생략 허용', evidence: [5, 6] },
    summary: '온보딩을 3단계로 줄이고, 첫 화면에서 회원가입을 건너뛸 수 있게 하기로 함', aiAt: '12:17',
  },
  { at: '13:55', agenda: MISC, text: '잠깐, 다음 회의 날짜부터 정할까요', markDone: 0 },
  {
    at: '13:58', agenda: MISC, text: '다음 회의는 11/6 목요일 10시로 하죠',
    decision: { id: 'd5', text: '다음 회의는 11/6(목) 10시', evidence: [7, 8] }, aiAt: '14:00',
  },
  {
    at: '14:05', agenda: 1, text: '이제 푸시 알림 정책으로 넘어가죠', switchTo: true,
    summary: '푸시 알림 정책 논의를 시작함',
  },
  {
    at: '14:11', agenda: 1, text: '지난번에 야간 푸시는 안 하기로 했죠',
    notice: { id: 'n2', kind: 'past', text: '10/16 회의에서 야간 푸시 제외로 결정함' },
  },
  {
    at: '14:12', agenda: 1, text: '네, 그건 그대로 가고 빈도만 정하면 될 것 같아요',
    decision: { id: 'd3', text: '야간(22~8시) 발송 안 함', evidence: [10, 11] },
    summary: '야간 발송 제외는 지난 회의 결정대로 유지하기로 함. 지금은 발송 빈도를 이야기하는 중',
    issue: '발송 빈도 (주 2회 / 주 3회)', aiAt: '14:14',
  },
  {
    at: '14:20', agenda: 1, text: '푸시를 줄이면 리텐션이 떨어질까 걱정이에요',
    notice: { id: 'n3', kind: 'term', text: '"리텐션"이 처음 나왔어요. 앱을 다시 찾는 사용자 비율이에요' },
  },
  { at: '14:29', agenda: 1, text: '빈도는 주 2회랑 3회 중에 골라야 할 것 같아요' },
  { at: '14:30', agenda: 1, text: '주 3회는 피로도가 높다는 데이터가 있었어요' },
  { at: '14:31', agenda: 1, text: '그럼 일단 주 2회로 가고 반응 보고 조정하죠' },
  {
    at: '14:31', agenda: 1, text: '좋아요, 마케팅 쪽엔 제가 공유할게요',
    decision: { id: 'd4', text: '발송 빈도 주 2회', evidence: [13, 14, 15, 16], main: 15 },
    todo: { id: 't2', task: '주 2회 발송 반응 공유', owner: null, due: null, evidence: [15, 16] },
    summary: '야간 발송 제외는 지난 회의 결정대로 유지하고, 발송 빈도는 주 2회로 정함',
    issue: null, aiAt: '14:33',
  },
  {
    at: '14:44', agenda: 1, text: '수신 동의 문구는 마케팅에서 초안 잡아주세요',
    todo: { id: 't1', task: '수신 동의 문구 초안 작성', owner: '마케팅', due: null, evidence: [17] },
    notice: { id: 'n4', kind: 'missing', text: '"수신 동의 문구 초안 작성" 할 일에 기한이 비어 있어요' },
    summary: '야간 발송 제외는 지난 회의 결정대로 유지하고, 발송 빈도는 주 2회로 정함. 지금은 수신 동의 문구를 누가 정할지 이야기하는 중',
    issue: '마케팅 푸시 수신 동의 문구', aiAt: '14:47',
  },
  { at: '14:50', agenda: MISC, text: 'QA 일정은 다음 주 안에 정하죠', markDone: 1 },
  {
    at: '15:02', agenda: 2, text: '리뷰 대응은 시간이 없으니 사례만 모아 오죠', switchTo: true,
    summary: '시간이 부족해 리뷰 유형별 사례만 모아 오기로 함', aiAt: '15:04',
  },
  { at: '15:03', agenda: 2, text: '별점 낮은 리뷰부터 유형별로 나눠 주세요. 지은님이 맡아 줄 수 있어요?' },
  {
    at: '15:04', agenda: 2, text: '네, 금요일까지 정리할게요',
    todo: { id: 't3', task: '낮은 별점 리뷰 사례를 유형별로 모으기', owner: '지은', due: '11/7(금)', evidence: [20, 21] },
    summary: '시간이 부족해 리뷰 유형별 사례만 모아 오기로 함. 지은님이 금요일까지 정리함', aiAt: '15:05',
  },
  { at: '15:06', agenda: 2, text: '답변 템플릿 초안도 있으면 좋겠어요' },
  {
    at: '15:07', agenda: 2, text: '그건 CS팀에 부탁하죠. 다음 회의 전까지요',
    todo: { id: 't4', task: '리뷰 답변 템플릿 초안', owner: 'CS팀', due: '11/5(수)', evidence: [22, 23] },
    summary: '리뷰 유형별 사례(지은, 금요일)와 답변 템플릿 초안(CS팀, 다음 회의 전)을 준비해 다음 회의에서 정하기로 함',
    issue: '리뷰 답변 기준 (사례를 보고 다음 회의에서 정함)', aiAt: '15:08',
  },
  { at: '15:09', agenda: 2, text: '네, 오늘은 여기까지 하죠' },
]

// 지난 회의록 (10/16 "푸시 알림 1차 논의") 에서 찾은 줄. 세 칸 답변의 "지난 회의록에서는" 칸이 쓴다.
export const PAST_SOURCE = '푸시 알림 1차 논의 · 10/16 · 결정 사항'
