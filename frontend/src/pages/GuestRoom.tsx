// B3 시작 전 대기 · B4 참석자 회의 · B5 더 물어보기 · B6 종료 후
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { ask, retryAsk, useDB } from '../data/store'
import type { AnswerBox, AskSteps, Meeting, Notice, QA } from '../data/types'
import { MISC } from '../data/types'
import { askStatus } from '../data/server'
import { Notices } from '../components/Notices'
import { AgendaChips, EvidenceLines, IconClose, IconDoc } from '../components/ui'
import { linesOf, minutesOf, retryQuestions } from '../data/format'
import { RoomHead } from './HostRoom'

const SUGGEST = ['방금 무슨 얘기 했어?', '이 안건 지난 회의에서 뭐 정했어?', '방금 나온 용어 뜻이 뭐야?']

function CenterCard({ children }: { children: ReactNode }) {
  return (
    <div className="row center" style={{ minHeight: '100vh', padding: '48px 24px', justifyContent: 'center', background: 'var(--bg-soft)' }}>
      <div className="col center" style={{ width: '100%', maxWidth: 480, gap: 20, padding: '40px 32px', background: 'var(--white)', borderRadius: 16, textAlign: 'center' }}>
        {children}
      </div>
    </div>
  )
}

function Box({ m, label, box, general = false }: { m: Meeting; label: string; box: AnswerBox; general?: boolean }) {
  const [open, setOpen] = useState(false)
  const at = box.mainSeq ? m.utterances.find((u) => u.seq === box.mainSeq)?.at : undefined
  return (
    <>
      <p className={'k' + (general ? ' general' : '')}>{label}</p>
      <p className="v">
        {box.text}
        {at && (
          <button className={'cite' + (open ? ' on' : '')} style={{ height: 26 }} aria-expanded={open}
            onClick={() => setOpen(!open)}>{at}</button>
        )}
      </p>
      {open && box.cites && (
        <div style={{ padding: '10px 12px', background: 'var(--bg-soft)', borderRadius: 8 }}>
          <EvidenceLines lines={linesOf(m, box.cites)} main={box.mainSeq} size="tiny" />
        </div>
      )}
      {box.source && <p><span className="source"><IconDoc size={14} />{box.source}</span></p>}
    </>
  )
}

// B5-2 단계 하나: 끝남(✓) / 하는 중(점선 원) / 아직(빈 원) / 건너뜀
type StepState = 'done' | 'now' | 'wait' | 'skip'
function Step({ state, children }: { state: StepState; children: ReactNode }) {
  const icon = state === 'done'
    ? <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="var(--ink)" strokeWidth="2.5" aria-hidden="true"><path d="M5 12l5 5 9-10" /></svg>
    : state === 'now'
      ? <svg className="spin" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="var(--accent-strong)" strokeWidth="2" aria-hidden="true"><circle cx="12" cy="12" r="8" strokeDasharray="4 4" /></svg>
      : <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="var(--dash)" strokeWidth="2" aria-hidden="true"><circle cx="12" cy="12" r="8" /></svg>
  return (
    <div className="row center" style={{ gap: 10 }}>
      {icon}
      <p style={{ fontSize: 15, fontWeight: state === 'now' ? 700 : 400, color: state === 'now' ? 'var(--accent-ink)' : state === 'done' ? undefined : 'var(--sub)' }}>{children}</p>
    </div>
  )
}

function Answering({ steps, secs }: { steps: AskSteps; secs: number }) {
  const read = steps.lines != null
  const pastDone = steps.pastDocs === 0 || steps.pastHits != null || !!steps.pastError
  const past: [StepState, ReactNode] =
    steps.pastDocs === 0 ? ['skip', <>지난 회의록 <span className="muted">· 이 모임의 앞 회의록이 없어 건너뛰어요</span></>]
      : steps.pastError ? ['done', <>지난 회의록 <span className="muted">· 찾지 못해 이 회의 내용으로만 답해요</span></>]
        : steps.pastHits != null ? ['done', <>지난 회의록에서 찾기 <span className="muted">· 조각 {steps.pastHits}개</span></>]
          : read ? ['now', '지난 회의록에서 찾는 중'] : ['wait', '지난 회의록에서 찾기']
  return (
    <div className="answer" role="status" style={{ gap: 12 }}>
      <p className="k">답변을 만드는 중{secs >= 3 ? ` · ${secs}초` : ''}</p>
      <Step state={read ? 'done' : 'now'}>{read ? <>이 회의 발언에서 찾기 <span className="muted">· {steps.lines}줄</span></> : '이 회의 발언에서 찾는 중'}</Step>
      <Step state={past[0]}>{past[1]}</Step>
      <Step state={read && pastDone ? 'now' : 'wait'}>{read && pastDone ? '세 칸으로 정리하는 중' : '세 칸으로 정리'}</Step>
    </div>
  )
}

function Answer({ m, qa, now, onAsk }: { m: Meeting; qa: QA; now: number; onAsk: (q: string) => void }) {
  const status = askStatus(qa, now)
  const steps = qa.steps ?? {}
  const titles = m.agendas.filter((a) => a.id !== MISC).map((a) => a.title)
  return (
    <>
      <div className="bubble">
        {qa.quote && <p className="quote">인용 · {qa.quote}</p>}
        <p>{qa.question}</p>
      </div>
      {status === 'answering' && <Answering steps={steps} secs={qa.askedAt ? Math.max(0, Math.floor((now - qa.askedAt) / 1000)) : 0} />}
      {status === 'failed' && (
        <div className="answer" role="alert" style={{ gap: 10, background: 'var(--accent-bg)', borderColor: 'var(--accent)' }}>
          <p className="k">답변을 만들지 못했어요</p>
          <p className="v">AI 연결이 잠깐 불안정했어요. 질문과 인용은 그대로 남아 있어요</p>
          {qa.error && <p className="small muted">{qa.error}</p>}
          <div className="row"><button className="btn primary" onClick={() => retryAsk(m.id, qa.id)}>다시 시도</button></div>
        </div>
      )}
      {status === 'not_found' && (
        <>
          <div className="answer"><p className="k">회의에서는</p><p className="v">이 질문에 맞는 이야기는 이 회의에서 나오지 않았어요</p></div>
          <div className="answer">
            <p className="k">지난 회의록에서는</p>
            <p className="v">{steps.pastDocs === 0 ? '이 모임의 앞 회의록이 없어 찾아보지 못했어요' : '찾아봤지만 관련된 내용이 없어요'}</p>
          </div>
          {qa.general && <div className="answer"><Box m={m} label="일반 설명" box={qa.general} general /></div>}
          <div className="col" style={{ gap: 8, paddingTop: 4 }}>
            <p className="small muted" style={{ fontWeight: 700 }}>이렇게 물어보면 찾을 수 있을지도 몰라요</p>
            <div className="row wrap" style={{ gap: 8 }}>
              {retryQuestions(titles, qa.question).map((q) => <button key={q} className="suggest" onClick={() => onAsk(q)}>{q}</button>)}
            </div>
          </div>
        </>
      )}
      {status === 'answered' && (
        <div className="answer">
          {qa.meeting && <Box m={m} label="회의에서는" box={qa.meeting} />}
          {qa.past && <Box m={m} label="지난 회의록에서는" box={qa.past} />}
          {qa.general && <Box m={m} label="일반 설명" box={qa.general} general />}
        </div>
      )}
    </>
  )
}

// 기다리는 질문이 있는 동안만 1초마다 시계를 다시 읽는다 (걸린 초, 너무 오래 기다린 질문은 실패로)
function useNow(active: boolean) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!active) return
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [active])
  return now
}

function Room({ m }: { m: Meeting }) {
  const { chats } = useDB()
  const list = chats[m.id] ?? []
  const waiting = list.some((qa) => qa.status === 'answering' || (!qa.status && qa.pending))
  const now = useNow(waiting)
  const busy = list.some((qa) => askStatus(qa, now) === 'answering')
  const [text, setText] = useState('')
  const [quote, setQuote] = useState<Notice | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const box = useRef<HTMLDivElement>(null)
  const lastState = `${list.length}:${list.at(-1)?.status ?? ''}:${JSON.stringify(list.at(-1)?.steps ?? {})}`
  // 새 질문뿐 아니라 답이 도착하거나 단계가 바뀔 때도 맨 아래로 (없어요 아래의 예시 질문이 입력창에 가리지 않게)
  // 입력창은 아래에 붙어 있어(sticky) 입력창으로 스크롤하면 목록 끝이 가린다. 목록 칸을 맨 아래로 내린다
  useEffect(() => { const el = box.current; if (el) el.scrollTop = el.scrollHeight }, [lastState])

  const send = (q: string) => {
    if (!q.trim() || busy) return
    ask(m.id, q.trim(), quote ? `${quote.at} ${quote.text}` : undefined)
    setText('')
    setQuote(null)
  }
  const submit = (e: FormEvent) => { e.preventDefault(); send(text) }
  const pickQuote = (n: Notice) => {
    setQuote(quote?.id === n.id ? null : n)
    input.current?.focus()
  }

  return (
    <div className="page">
      <RoomHead m={m} />
      <AgendaChips m={m} />
      <div className="split">
        <Notices m={m} notices={m.live.notices} onAsk={pickQuote} asking={quote?.id} />
        <div ref={box} className="main panel col" style={{ gap: 12, maxHeight: 'calc(100vh - 150px)', overflow: 'auto' }}>
          {list.length === 0 ? (
            <div className="empty bare">
              <p style={{ fontSize: 18, fontWeight: 700 }}>회의 중에 궁금한 걸 물어보세요</p>
              <div className="row wrap" style={{ gap: 8, justifyContent: 'center', paddingTop: 4 }}>
                {SUGGEST.map((s) => <button key={s} className="suggest" onClick={() => send(s)}>{s}</button>)}
              </div>
            </div>
          ) : (
            <>
              {list.map((qa) => <Answer key={qa.id} m={m} qa={qa} now={now} onAsk={send} />)}
              <div className="grow" />
            </>
          )}
          <form className={'ask' + (quote ? ' quoting' : '')} onSubmit={submit} style={{ position: 'sticky', bottom: 0, background: 'var(--white)' }}>
            {quote && (
              <div className="row center" style={{ gap: 8 }}>
                <p className="pill hot" style={{ borderRadius: 6, fontSize: 12, padding: '4px 10px' }}>인용 · {quote.at} {quote.text}</p>
                <button type="button" aria-label="인용 빼기" onClick={() => setQuote(null)}
                  style={{ width: 28, height: 28, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', background: 'var(--white)', border: '1px solid var(--line)', borderRadius: 6 }}>
                  <IconClose />
                </button>
              </div>
            )}
            <div className="row center grow" style={{ gap: 8 }}>
              <label className="grow row"><span className="sr-only">질문 입력</span>
                <input ref={input} value={text} onChange={(e) => setText(e.target.value)} placeholder="궁금한 걸 물어보세요. 나에게만 보여요" />
              </label>
              <button className="send" type="submit" disabled={busy} title={busy ? '답을 만드는 동안은 기다려 주세요' : undefined}>보내기</button>
            </div>
          </form>
        </div>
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
