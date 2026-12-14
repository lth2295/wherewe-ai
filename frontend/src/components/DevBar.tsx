// 데모 도구. 역할 바꾸기·공용 보드·처음으로 (공용 보드 화면에서는 숨긴다). 서버에 붙었는지도 여기서 보인다.
// 화면을 가리지 않게 평소에는 작은 버튼으로 접어 둔다.
import { useState } from 'react'
import { useLocation } from 'react-router-dom'
import { STATIC_DEMO } from '../data/api'
import { resetDemo, setRole, startMeeting, useDB, useRole, useServerOn } from '../data/store'

export function DevBar() {
  const role = useRole()
  const { meetings } = useDB()
  const waiting = meetings.find((m) => m.status === 'new')
  const serverOn = useServerOn()
  const failing = meetings.find((m) => m.server?.error)
  const loc = useLocation()
  const [open, setOpen] = useState(false)
  if (loc.pathname.startsWith('/board')) return null
  if (!open) {
    return (
      <div className="devbar" style={{ padding: 6 }}>
        <button onClick={() => setOpen(true)} aria-expanded="false">
          {serverOn ? '서버' : '데모'} · {role === 'host' ? '진행자' : '참석자'}
        </button>
      </div>
    )
  }
  return (
    <div className="devbar" aria-label="데모 도구">
      <div className="row between center" style={{ gap: 8 }}>
        <p style={{ fontWeight: 700, color: 'var(--sub)' }}>{serverOn ? '서버 연결됨 · 새 회의는 서버로' : STATIC_DEMO ? '정적 시연판 · 새 회의는 가짜 데이터' : '데모 · 가짜 데이터 (서버 꺼짐)'}</p>
        <button onClick={() => setOpen(false)} aria-expanded="true">접기</button>
      </div>
      <div className="row" style={{ gap: 4 }}>
        <button aria-pressed={role === 'host'} onClick={() => setRole('host')}>진행자로 보기</button>
        <button aria-pressed={role === 'guest'} onClick={() => setRole('guest')}>참석자로 보기</button>
      </div>
      <div className="row" style={{ gap: 4 }}>
        <button onClick={() => window.open(`${import.meta.env.BASE_URL}board`, '_blank')}>공용 보드 새 탭</button>
        <button onClick={() => resetDemo()}>처음으로</button>
        <button onClick={() => resetDemo(true)}>빈 목록</button>
      </div>
      {failing && <p className="small" role="status">서버 오류 · {failing.title} · {failing.server!.error}</p>}
      {role === 'guest' && waiting && (
        <button onClick={() => startMeeting(waiting.id)}>진행자 대신 "{waiting.title}" 시작</button>
      )}
    </div>
  )
}
