// 화면 여러 곳에서 쓰는 계산 함수 (컴포넌트 아님)
import { useEffect, useState } from 'react'
import type { Live, Meeting } from './types'
import { MISC } from './types'

// ---------- 시간 ----------
export function useNow(ms = 1000) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), ms)
    return () => clearInterval(t)
  }, [ms])
  return now
}

export function clock(sec: number) {
  const s = Math.max(0, Math.floor(sec))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const pad = (n: number) => String(n).padStart(2, '0')
  return h ? `${h}:${pad(m)}:${pad(s % 60)}` : `${pad(m)}:${pad(s % 60)}`
}

export const minutesOf = (m: Meeting) =>
  m.startedAt && m.endedAt ? Math.max(1, Math.round((m.endedAt - m.startedAt) / 60000)) : null

export function shortDate(iso: string) {
  const today = new Date().toISOString().slice(0, 10)
  if (iso === today) return '오늘'
  const [, mm, dd] = iso.split('-')
  return `${mm}/${dd}`
}

// ---------- 안건 칩 ----------
export interface ChipInfo {
  id: string
  label: string
  state: 'done' | 'now' | 'idle' | 'misc'
}

export function agendaChips(m: Meeting, live: Live = m.live): ChipInfo[] {
  const count = (id: string) => live.decisions.filter((d) => d.agendaId === id && !d.canceled).length
  const withCount = (title: string, id: string) => (count(id) ? `${title} · 결정 ${count(id)}` : title)
  const chips: ChipInfo[] = m.agendas.map((a) => ({
    id: a.id,
    label: withCount(a.title, a.id),
    state: live.done.includes(a.id) ? 'done' : live.currentAgendaId === a.id ? 'now' : 'idle',
  }))
  chips.push({ id: MISC, label: withCount('미정 안건', MISC), state: 'misc' })
  return chips
}

export function chipClass(state: ChipInfo['state']) {
  return state === 'done' ? 'chip done' : state === 'now' ? 'chip now' : state === 'misc' ? 'chip misc' : 'chip'
}

export const linesOf = (m: Meeting, seqs: number[]) => m.utterances.filter((u) => seqs.includes(u.seq))
export const atOf = (m: Meeting, seq: number) => m.utterances.find((u) => u.seq === seq)?.at ?? ''

// 근거 줄 앞뒤로 한 줄씩 더 보여 준다 (회의록 화면의 근거 패널)
export function around(m: Meeting, seq: number) {
  return m.utterances.filter((u) => u.seq >= seq - 2 && u.seq <= seq + 1)
}


// B5-4 "이렇게 물어보면 찾을 수 있을지도 몰라요": 안건 제목으로 다시 물어볼 질문 두 개 (모델 호출 없음).
// 질문에 이미 들어 있는 안건은 빼고, 안건이 모자라면 기본 질문으로 채운다. 조사는 받침에 기대지 않는 꼴만 쓴다
export function retryQuestions(titles: string[], question = ''): string[] {
  const t = titles.map((s) => s.trim()).filter((s) => s && !question.includes(s))
  const out: string[] = []
  if (t[0]) out.push(`${t[0]}에서 정한 것만 알려줘`)
  if (t[1]) out.push(`${t[1]} 이야기는 어디까지 했어?`)
  else if (t[0]) out.push(`${t[0]} 이야기는 어디까지 했어?`)
  for (const d of ['방금 무슨 얘기 했어?', '이 안건 지난 회의에서 뭐 정했어?']) if (out.length < 2 && !out.includes(d)) out.push(d)
  return out.slice(0, 2)
}
