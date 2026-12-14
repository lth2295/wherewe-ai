import { useEffect, type ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useLocation, useParams } from 'react-router-dom'
import { STEP_MS, tick, useDB, useMeeting, useRole } from './data/store'
import { DevBar } from './components/DevBar'
import { Login, Signup } from './pages/Auth'
import { Home } from './pages/Home'
import { Prepare } from './pages/Prepare'
import { HostRoom } from './pages/HostRoom'
import { GuestRoom } from './pages/GuestRoom'
import { Drafting } from './pages/Drafting'
import { MinutesEdit } from './pages/MinutesEdit'
import { MinutesView } from './pages/MinutesView'
import { Board } from './pages/Board'
import { Templates } from './pages/Templates'
import { AgentLog } from './pages/AgentLog'

// 진행 중인 회의의 가짜 대본을 튼다. 탭이 여러 개여도 한 탭만 튼다 (store.tick).
function useScriptDriver() {
  useEffect(() => {
    const t = setInterval(tick, STEP_MS)
    return () => clearInterval(t)
  }, [])
}

function NeedLogin({ children }: { children: ReactNode }) {
  const { user } = useDB()
  const loc = useLocation()
  return user ? <>{children}</> : <Navigate to="/login" replace state={{ from: loc.pathname }} />
}

// 회의 주소 하나로 역할·상태에 맞는 화면을 고른다
function MeetingRoute() {
  const { id } = useParams()
  const m = useMeeting(id)
  const role = useRole()
  if (!m) return <Navigate to="/" replace />
  if (role === 'host') {
    if (m.status === 'new') return <Prepare m={m} />
    if (m.status === 'running') return <HostRoom m={m} />
    if (m.minutes === 'drafting') return <Drafting m={m} />
    if (m.minutes === 'draft') return <MinutesEdit m={m} />
    return <MinutesView m={m} />
  }
  if (m.status !== 'ended' || m.minutes !== 'confirmed') return <GuestRoom m={m} />
  return <MinutesView m={m} />
}

// E1 AI가 한 일 보기 (시연·평가용, 역할과 상관없이 연다)
function AgentLogRoute() {
  const { id } = useParams()
  const m = useMeeting(id)
  return m ? <AgentLog m={m} /> : <Navigate to="/" replace />
}

export default function App() {
  useScriptDriver()
  return (
    <BrowserRouter basename={import.meta.env.BASE_URL}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/signup" element={<Signup />} />
        <Route path="/board" element={<Board />} />
        <Route path="/" element={<NeedLogin><Home /></NeedLogin>} />
        <Route path="/meetings/new" element={<NeedLogin><Prepare /></NeedLogin>} />
        <Route path="/meetings/:id" element={<NeedLogin><MeetingRoute /></NeedLogin>} />
        <Route path="/meetings/:id/ai-log" element={<NeedLogin><AgentLogRoute /></NeedLogin>} />
        <Route path="/templates" element={<NeedLogin><Templates /></NeedLogin>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      <DevBar />
    </BrowserRouter>
  )
}
