// A3 홈 · 빈 목록 / A11 확정 후 / B2 회의 목록 / B7 회의록 준비 중
import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useDB, useRole, useServerOn } from '../data/store'
import type { Meeting, Role } from '../data/types'
import { IconCheck, IconInbox } from '../components/ui'
import { shortDate } from '../data/format'
import { Secretary } from '../components/Secretary'

export function Header({ title }: { title?: string }) {
  const nav = useNavigate()
  return (
    <div className="row wrap center between" style={{ gap: 12 }}>
      <div className="row" style={{ alignItems: 'baseline', gap: 14 }}>
        <button className="brand" onClick={() => nav('/')} style={{ border: 'none', background: 'none', padding: 0 }}>WhereWe</button>
        {title && <p style={{ fontSize: 17, fontWeight: 700, color: 'var(--sub)' }}>{title}</p>}
      </div>
      <div className="row wrap" style={{ gap: 8 }}>
        <button className="btn" onClick={() => nav('/templates')}>회의록 양식</button>
        <button className="btn primary" style={{ padding: '0 18px' }} onClick={() => nav('/meetings/new')}>새 회의</button>
      </div>
    </div>
  )
}

function Status({ m, role, onOpen }: { m: Meeting; role: Role; onOpen: () => void }) {
  if (m.status !== 'ended') {
    const label = role === 'guest' ? '참여' : m.status === 'running' ? '회의로 돌아가기' : '회의 준비'
    return <button className="btn primary" style={{ height: 40, fontSize: 14, padding: '0 18px' }} onClick={onOpen}>{label}</button>
  }
  if (m.minutes === 'confirmed') return <span className="pill dark">확정</span>
  if (role === 'host') return <button className="btn" style={{ height: 40, fontSize: 14 }} onClick={onOpen}>회의록 작성</button>
  return <span className="pill grey">회의록 준비 중</span>
}

export function Home() {
  const { meetings } = useDB()
  const role = useRole()
  const serverOn = useServerOn()
  const nav = useNavigate()
  const loc = useLocation()
  const [toast, setToast] = useState<string | null>((loc.state as { toast?: string } | null)?.toast ?? null)
  useEffect(() => {
    if (!toast) return
    nav('.', { replace: true, state: null })
    const t = setTimeout(() => setToast(null), 6000)
    return () => clearTimeout(t)
  }, [toast, nav])

  const live = meetings.filter((m) => m.status !== 'ended')
  const ended = meetings.filter((m) => m.status === 'ended').sort((a, b) => b.date.localeCompare(a.date))
  const rows = [...live, ...ended]
  const open = (m: Meeting) => nav(`/meetings/${m.id}`)
  const clickable = (m: Meeting) => m.status === 'ended' && (m.minutes === 'confirmed' || role === 'host')

  return (
    <div className="page gap16">
      <Header />
      {toast && <div className="toast" role="status"><IconCheck size={20} /><p>{toast}</p></div>}
      {serverOn && role === 'host' && rows.length > 0 && <Secretary />}
      {rows.length === 0 ? (
        <div className="empty" style={{ gap: 16, padding: '40px 24px' }}>
          <span className="muted"><IconInbox size={48} /></span>
          <h1 style={{ fontSize: 24, fontWeight: 900 }}>아직 회의가 없어요</h1>
          <button className="btn primary lg" onClick={() => nav('/meetings/new')}>새 회의 만들기</button>
        </div>
      ) : (
        <div className="table">
          <div className="tr th"><p>{live.length ? '회의' : '회의록'}</p><p>날짜</p><p>상태</p></div>
          {rows.map((m) => {
            const isLive = m.status !== 'ended'
            const preparing = m.status === 'ended' && m.minutes !== 'confirmed' && role === 'guest'
            return (
              <div key={m.id} className={'tr' + (isLive ? ' hot' : '') + (clickable(m) ? ' link' : '')}
                onClick={clickable(m) ? () => open(m) : undefined}>
                <p style={{ fontSize: 16, fontWeight: isLive ? 700 : 400, color: preparing ? 'var(--sub)' : undefined }}>
                  {m.series && <span style={{ fontWeight: 400, fontSize: 14, color: 'var(--sub)' }}>{m.series} · </span>}
                  {m.title}
                  {isLive && (
                    <span style={{ fontWeight: 400, fontSize: 14, color: 'var(--sub)' }}>
                      {' '}· 진행자 {m.host} · {m.status === 'running' ? '진행 중' : m.date > new Date().toISOString().slice(0, 10) ? '예정' : '곧 시작'}
                    </span>
                  )}
                </p>
                <p className="muted" style={{ fontSize: 14 }}>{shortDate(m.date)}</p>
                <div onClick={(e) => e.stopPropagation()}><Status m={m} role={role} onOpen={() => open(m)} /></div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
