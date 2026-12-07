// 데모 도구. 진짜 서버 없이 화면을 돌려 볼 때만 쓴다 (공용 보드 화면에서는 숨긴다).
// 화면을 가리지 않게 평소에는 작은 버튼으로 접어 둔다.
import { useState } from 'react'
import { useLocation } from 'react-router-dom'
import { resetDemo, setRole, startMeeting, useDB, useRole } from '../data/store'

export function DevBar() {
  const role = useRole()
  const waiting = useDB().meetings.find((m) => m.status === 'new')
  const loc = useLocation()
  const [open, setOpen] = useState(false)
  if (loc.pathname.startsWith('/board')) return null
  if (!open) {
    return (
      <div className="devbar" style={{ padding: 6 }}>
        <button onClick={() => setOpen(true)} aria-expanded="false">데모 · {role === 'host' ? '진행자' : '참석자'}</button>
      </div>
    )
  }
  return (
    <div className="devbar" aria-label="데모 도구">
      <div className="row between center" style={{ gap: 8 }}>
        <p style={{ fontWeight: 700, color: 'var(--sub)' }}>데모 · 가짜 데이터</p>
        <button onClick={() => setOpen(false)} aria-expanded="true">접기</button>
      </div>
      <div className="row" style={{ gap: 4 }}>
        <button aria-pressed={role === 'host'} onClick={() => setRole('host')}>진행자로 보기</button>
        <button aria-pressed={role === 'guest'} onClick={() => setRole('guest')}>참석자로 보기</button>
      </div>
      <div className="row" style={{ gap: 4 }}>
        <button onClick={() => window.open('/board', '_blank')}>공용 보드 새 탭</button>
        <button onClick={() => resetDemo()}>처음으로</button>
        <button onClick={() => resetDemo(true)}>빈 목록</button>
      </div>
      {role === 'guest' && waiting && (
        <button onClick={() => startMeeting(waiting.id)}>진행자 대신 "{waiting.title}" 시작</button>
      )}
    </div>
  )
}
