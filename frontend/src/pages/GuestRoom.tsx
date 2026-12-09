// B3 시작 전 대기 · B4 참석자 회의 · B5 더 물어보기 · B6 종료 후
import { useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import type { Meeting, Notice } from '../data/types'
import { Notices } from '../components/Notices'
import { AskPanel } from '../components/Ask'
import { AgendaChips } from '../components/ui'
import { minutesOf } from '../data/format'
import { RoomHead } from './HostRoom'

function CenterCard({ children }: { children: ReactNode }) {
  return (
    <div className="row center" style={{ minHeight: '100vh', padding: '48px 24px', justifyContent: 'center', background: 'var(--bg-soft)' }}>
      <div className="col center" style={{ width: '100%', maxWidth: 480, gap: 20, padding: '40px 32px', background: 'var(--white)', borderRadius: 16, textAlign: 'center' }}>
        {children}
      </div>
    </div>
  )
}

function Room({ m }: { m: Meeting }) {
  const [quote, setQuote] = useState<Notice | null>(null)
  const pickQuote = (n: Notice) => setQuote(quote?.id === n.id ? null : n)
  return (
    <div className="page">
      <RoomHead m={m} />
      <AgendaChips m={m} />
      <div className="split">
        <Notices m={m} notices={m.live.notices} onAsk={pickQuote} asking={quote?.id} />
        <AskPanel m={m} quote={quote} onQuote={setQuote} className="main panel" style={{ maxHeight: 'calc(100vh - 150px)' }} />
      </div>
    </div>
  )
}

export function GuestRoom({ m }: { m: Meeting }) {
  const nav = useNavigate()
  if (m.status === 'new') {
    return (
      <CenterCard>
        <h1 style={{ fontSize: 28, fontWeight: 900 }}>{m.title}</h1>
        <div className="dots" aria-hidden="true"><span /><span /><span /></div>
        <p style={{ fontSize: 18, fontWeight: 700 }}>진행자가 회의를 시작하면 열려요</p>
        <button className="btn" onClick={() => nav('/')}>나가기</button>
      </CenterCard>
    )
  }
  if (m.status === 'ended') {
    const mins = minutesOf(m)
    return (
      <CenterCard>
        <p className="label">{m.title}{mins ? ` · ${mins}분` : ''}</p>
        <h1 style={{ fontSize: 28, fontWeight: 900 }}>회의가 끝났어요</h1>
        <button className="btn primary lg" onClick={() => nav('/')}>홈으로</button>
      </CenterCard>
    )
  }
  return <Room m={m} />
}
