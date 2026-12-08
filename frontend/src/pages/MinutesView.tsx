// A12 · B8 회의록 열람 (읽기 전용)
import { useNavigate } from 'react-router-dom'
import type { Meeting } from '../data/types'
import { minutesOf } from '../data/format'
import { AgendaResult, MinutesBody, RagState, SaveState } from '../components/MinutesDoc'

export function MinutesView({ m }: { m: Meeting }) {
  const nav = useNavigate()
  const [, mm, dd] = m.date.split('-')
  const mins = minutesOf(m)
  return (
    <div className="page">
      <div className="row wrap center between" style={{ gap: 12, minHeight: 44 }}>
        <div className="row wrap" style={{ alignItems: 'baseline', gap: 12 }}>
          <h1 className="title">{m.title}</h1>
          <p className="muted" style={{ fontSize: 14 }}>{mm}/{dd}{mins ? ` · ${mins}분` : ''} · {m.templateName} · 확정됨{m.server && <> · <SaveState m={m} /></>}</p>
        </div>
        <div className="row" style={{ gap: 8 }}>
          {m.server && <button className="btn" onClick={() => nav(`/meetings/${m.id}/ai-log`)}>AI가 한 일 보기</button>}
          <button className="btn" onClick={() => nav('/')}>홈으로</button>
        </div>
      </div>
      <RagState m={m} />
      <AgendaResult m={m} />
      <MinutesBody m={m} edit={false} />
    </div>
  )
}
