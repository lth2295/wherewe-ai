// B3 시작 전 대기 · B4 참석자 회의 · B5 더 물어보기 · B6 종료 후
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { ask, useDB } from '../data/store'
import type { AnswerBox, Meeting, Notice, QA } from '../data/types'
import { Notices } from '../components/Notices'
import { AgendaChips, EvidenceLines, IconClose, IconDoc } from '../components/ui'
import { linesOf, minutesOf } from '../data/format'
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

function Answer({ m, qa }: { m: Meeting; qa: QA }) {
  return (
    <>
      <div className="bubble">
        {qa.quote && <p className="quote">인용 · {qa.quote}</p>}
        <p>{qa.question}</p>
      </div>
      <div className="answer">
        {qa.pending && <p className="muted">답을 찾는 중이에요…</p>}
        {qa.meeting && <Box m={m} label="회의에서는" box={qa.meeting} />}
        {qa.past && <Box m={m} label="지난 회의록에서는" box={qa.past} />}
        {qa.general && <Box m={m} label="일반 설명" box={qa.general} general />}
      </div>
    </>
  )
}

function Room({ m }: { m: Meeting }) {
  const { chats } = useDB()
  const list = chats[m.id] ?? []
  const [text, setText] = useState('')
  const [quote, setQuote] = useState<Notice | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const end = useRef<HTMLFormElement>(null)
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }) }, [list.length])

  const send = (q: string) => {
    if (!q.trim()) return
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
        <Notices notices={m.live.notices} onAsk={pickQuote} asking={quote?.id} />
        <div className="main panel col" style={{ gap: 12, maxHeight: 'calc(100vh - 150px)', overflow: 'auto' }}>
          {list.length === 0 ? (
            <div className="empty bare">
              <p style={{ fontSize: 18, fontWeight: 700 }}>회의 중에 궁금한 걸 물어보세요</p>
              <div className="row wrap" style={{ gap: 8, justifyContent: 'center', paddingTop: 4 }}>
                {SUGGEST.map((s) => <button key={s} className="suggest" onClick={() => send(s)}>{s}</button>)}
              </div>
            </div>
          ) : (
            <>
              {list.map((qa) => <Answer key={qa.id} m={m} qa={qa} />)}
              <div className="grow" />
            </>
          )}
          <form className={'ask' + (quote ? ' quoting' : '')} onSubmit={submit} ref={end} style={{ position: 'sticky', bottom: 0, background: 'var(--white)' }}>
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
              <button className="send" type="submit">보내기</button>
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
