// A1 로그인 · A2 회원가입 (B1, D1 도 같은 화면)
import { useState, type FormEvent, type ReactNode } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { login } from '../data/store'
import { STATIC_DEMO } from '../data/api'

function Layout({ children }: { children: ReactNode }) {
  return (
    <div className="row wrap" style={{ minHeight: '100vh' }}>
      <div className="col" style={{ flex: '1 1 360px', minHeight: 240, justifyContent: 'flex-end', gap: 16, padding: 56, background: 'var(--accent)' }}>
        <p style={{ fontSize: 40, fontWeight: 900 }}>WhereWe</p>
        <p style={{ fontSize: 18, fontWeight: 700, lineHeight: 1.6 }}>
          흐름을 놓쳐도 회의를 끊지 않고,<br />회의 발언을 근거로 바로 묻고 답을 받음
        </p>
      </div>
      <div className="col center" style={{ flex: '2 1 480px', justifyContent: 'center', padding: '48px 28px' }}>
        <div className="col" style={{ width: '100%', maxWidth: 400, gap: 18 }}>{children}</div>
      </div>
    </div>
  )
}

function useAfterLogin() {
  const nav = useNavigate()
  const from = (useLocation().state as { from?: string } | null)?.from
  return () => nav(from && from !== '/login' ? from : '/', { replace: true })
}

// 정적 시연판(GitHub Pages)에는 계정이 없다. 이메일·비밀번호 칸을 두지 않고 바로 들어간다.
function StaticDemoIntro({ onEnter }: { onEnter: () => void }) {
  return (
    <div className="col" style={{ gap: 16 }}>
      <h1 style={{ fontSize: 26, fontWeight: 900 }}>정적 시연판</h1>
      <p style={{ lineHeight: 1.7 }}>
        서버와 모델 없이 브라우저에서만 돌아요. 계정도 없어서 로그인 없이 들어가요.
      </p>
      <ul className="col small" style={{ gap: 8, lineHeight: 1.6, paddingLeft: 18 }}>
        <li><b>해커톤 준비 1차·2차</b>는 진짜 모델로 처음부터 끝까지 돌린 실행(12-16)의 기록이에요. 회의록, 확인 목록, AI가 한 일을 읽기만 할 수 있어요.</li>
        <li><b>2024 행정사무감사 기획조정실 (151줄)</b>은 공개된 실제 지방의회 회의록(이름은 역할로 바꿈)을 같은 경로로 돌린 기록이에요. 팀 서버 정리가 늦어 받은 데까지로 먼저 만든 초안을, 마지막 보드가 온 뒤 다시 만들었어요.</li>
        <li>새 회의 준비에서 모임 이름에 <b>사내 해커톤 준비 (열두째)</b>를 넣으면 2차 회의에서 안 끝난 일을 [끝남]/[이어서]로 고를 수 있어요.</li>
        <li>새로 만든 회의는 가짜 대본과 가짜 AI 답으로 돌아요. 고친 것은 이 브라우저에만 남아요.</li>
      </ul>
      <button className="btn primary xl" onClick={onEnter}>바로 둘러보기</button>
    </div>
  )
}

export function Login() {
  const [email, setEmail] = useState('')
  const [pw, setPw] = useState('')
  const [err, setErr] = useState('')
  const done = useAfterLogin()
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!email.trim() || !pw) return setErr('이메일과 비밀번호를 넣어 주세요')
    login({ name: email.split('@')[0], email: email.trim() })
    done()
  }
  if (STATIC_DEMO) return <Layout><StaticDemoIntro onEnter={() => { login({ name: '방문자', email: 'visitor@demo' }); done() }} /></Layout>
  return (
    <Layout>
      <form className="col" style={{ gap: 18 }} onSubmit={submit}>
        <h1 style={{ fontSize: 26, fontWeight: 900 }}>로그인</h1>
        <label className="field">이메일
          <input className="input" type="email" placeholder="name@company.com" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" />
        </label>
        <label className="field">비밀번호
          <input className="input" type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" />
        </label>
        {err && <p className="small" style={{ color: 'var(--accent-ink)' }} role="alert">{err}</p>}
        <button className="btn primary xl" type="submit">로그인</button>
        <div className="row between" style={{ fontSize: 14 }}><Link to="/signup">회원가입</Link></div>
      </form>
      <div style={{ height: 1, background: 'var(--line-soft)', margin: '8px 0' }} />
      <div className="col" style={{ gap: 6, padding: '16px 18px', background: 'var(--bg-soft)', borderRadius: 12 }}>
        <p style={{ fontSize: 14, fontWeight: 700 }}>회의실 TV에서 여나요?</p>
        <p className="small muted" style={{ lineHeight: 1.6 }}>공용 화면은 로그인 없이 열어요</p>
        <Link to="/board" style={{ fontSize: 14, fontWeight: 700 }}>공용 화면 열기</Link>
      </div>
    </Layout>
  )
}

export function Signup() {
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [pw, setPw] = useState('')
  const [err, setErr] = useState('')
  const done = useAfterLogin()
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!name.trim() || !email.trim() || !pw) return setErr('이름, 이메일, 비밀번호를 모두 넣어 주세요')
    login({ name: name.trim(), email: email.trim() })
    done()
  }
  return (
    <Layout>
      <form className="col" style={{ gap: 18 }} onSubmit={submit}>
        <h1 style={{ fontSize: 26, fontWeight: 900 }}>회원가입</h1>
        <label className="field">이름
          <input className="input" placeholder="김진" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" />
        </label>
        <label className="field">이메일
          <input className="input" type="email" placeholder="name@company.com" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
        </label>
        <label className="field">비밀번호
          <input className="input" type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" />
        </label>
        {err && <p className="small" style={{ color: 'var(--accent-ink)' }} role="alert">{err}</p>}
        <button className="btn primary xl" type="submit">가입하기</button>
        <div className="row muted" style={{ gap: 6, fontSize: 14 }}><p>이미 계정이 있나요?</p><Link to="/login">로그인</Link></div>
      </form>
    </Layout>
  )
}
