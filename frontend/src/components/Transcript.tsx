// A9 전체 발언 기록. 오른쪽에서 열리고 안건별로 나눠 보여 준다.
import { useEffect, useRef, useState } from 'react'
import type { Meeting } from '../data/types'
import { MISC } from '../data/types'
import { minutesOf } from '../data/format'

export function Transcript({ m, highlight, onClose }: { m: Meeting; highlight?: number; onClose: () => void }) {
  const [q, setQ] = useState('')
  const mark = useRef<HTMLDivElement>(null)
  useEffect(() => { mark.current?.scrollIntoView({ block: 'center' }) }, [])
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const title = (id: string) => (id === MISC ? '미정 안건' : m.agendas.find((a) => a.id === id)?.title ?? '')
  const shown = m.utterances.filter((u) => !q.trim() || u.text.includes(q.trim()))
  const mins = minutesOf(m)
  return (
    <div className="dim light" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="drawer" role="dialog" aria-modal="true" aria-label="전체 발언 기록">
        <div className="row center between">
          <div>
            <p style={{ fontSize: 20, fontWeight: 700 }}>전체 발언 기록</p>
            {mins && <p className="small muted">{mins}분</p>}
          </div>
          <button className="btn" onClick={onClose}>닫기</button>
        </div>
        <label className="row">
          <span className="sr-only">발언 검색</span>
          <input className="input thin grow" style={{ height: 44 }} placeholder="발언에서 찾기" value={q}
            onChange={(e) => setQ(e.target.value)} />
        </label>
        <div className="col" style={{ gap: 2, paddingTop: 4, borderTop: '1px solid var(--line-soft)' }}>
          {shown.length === 0 && <p className="small muted" style={{ padding: '12px 0' }}>찾는 발언이 없어요</p>}
          {shown.map((u, i) => (
            <div key={u.seq}>
              {(i === 0 || shown[i - 1].agendaId !== u.agendaId) && (
                <p className="tiny" style={{ fontWeight: 700, color: 'var(--sub)', padding: '10px 0 4px' }}>{title(u.agendaId)}</p>
              )}
              <div ref={u.seq === highlight ? mark : undefined} className="line"
                style={{
                  padding: '6px 8px', fontSize: 14, color: 'var(--ink)', borderRadius: 6,
                  ...(u.seq === highlight ? { background: 'var(--accent-bg)', fontWeight: 700 } : {}),
                }}>
                <p className="muted">{u.at}</p><p>{u.text}</p>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
