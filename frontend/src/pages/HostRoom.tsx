// A5 진행자 회의 (시작 직후 · 진행 중) + A6 마무리 확인
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { addUtterance, endMeeting, setBoardView, setCurrentAgenda, toggleCancel, toggleDone, useServerOn } from '../data/store'
import { speechSupported, useSpeech } from '../data/speech'
import type { Decision, Meeting, Todo } from '../data/types'
import { MISC } from '../data/types'
import { Notices } from '../components/Notices'
import { Transcript } from '../components/Transcript'
import { AskPanel } from '../components/Ask'
import { repeatsDecision } from '../data/server'
import { EvidenceLines, IconCheck, IconMic, IconSpark, Modal } from '../components/ui'
import { agendaChips, clock, linesOf, useNow } from '../data/format'

export function RoomHead({ m, children }: { m: Meeting; children?: ReactNode }) {
  const now = useNow()
  const elapsed = m.startedAt ? (now - m.startedAt) / 1000 : 0
  return (
    <div className="row wrap center" style={{ gap: 14, minHeight: 44 }}>
      <p style={{ fontSize: 20, fontWeight: 900 }}>{m.title}</p>
      <p className="muted" style={{ fontSize: 15 }}>{clock(elapsed)}</p>
      {children}
      <p className="pill hot">{m.live.aiAt ? `AI 정리 ${m.live.aiAt}` : 'AI가 듣는 중 · 첫 정리 전'}</p>
    </div>
  )
}

function DecisionCard({ m, d, latest, onCancel }: { m: Meeting; d: Decision; latest: boolean; onCancel: () => void }) {
  const title = d.agendaId === MISC ? '미정 안건' : m.agendas.find((a) => a.id === d.agendaId)?.title
  return (
    <div className="panel strong col" style={{ gap: 14, padding: 20, opacity: d.canceled ? 0.6 : 1 }}>
      <div className="row wrap between" style={{ gap: 12, alignItems: 'flex-start' }}>
        <div className="col" style={{ gap: 4 }}>
          <p className="small muted">{title} · {latest ? '방금' : d.at}{d.canceled && ' · 취소함'}</p>
          <p style={{ fontSize: 22, fontWeight: 700, textDecoration: d.canceled ? 'line-through' : undefined }}>{d.text}</p>
        </div>
        <button className="btn" style={{ padding: '0 20px' }} onClick={onCancel}>{d.canceled ? '되돌리기' : '취소'}</button>
      </div>
      <div className="col" style={{ gap: 8, padding: '14px 16px', background: 'var(--bg-soft)', borderRadius: 10 }}>
        <p className="small" style={{ fontWeight: 700, color: 'var(--sub)' }}>근거 발언 {d.at}</p>
        <EvidenceLines lines={linesOf(m, d.evidenceSeqs)} main={d.mainSeq} />
      </div>
    </div>
  )
}

// 회의 중 나온 할 일. 담당·기한이 빈 칸은 주황으로 두어 마무리 전에 눈에 띄게 한다. 근거 시각을 누르면 그 발언을 펼친다
function TodoRow({ m, t }: { m: Meeting; t: Todo }) {
  const [open, setOpen] = useState(false)
  const main = t.evidenceSeqs.at(-1)
  const at = m.utterances.find((u) => u.seq === main)?.at
  const slot = (v: string | null, empty: string) => (
    <span className={'slot' + (v ? '' : ' blank-slot')}>{v ?? empty}</span>
  )
  return (
    <div className="todo-row">
      <p style={{ fontSize: 15, fontWeight: 700, lineHeight: 1.5 }}>{t.task}</p>
      <div className="row wrap center" style={{ gap: 6, marginTop: 6 }}>
        {slot(t.owner, '담당 없음')}
        {slot(t.due, '기한 없음')}
        {at && <button className={'cite' + (open ? ' on' : '')} aria-expanded={open} onClick={() => setOpen(!open)}>{at}</button>}
      </div>
      {open && (
        <div style={{ marginTop: 8, padding: '10px 12px', background: 'var(--bg-soft)', borderRadius: 8 }}>
          <EvidenceLines lines={linesOf(m, t.evidenceSeqs)} main={main} size="tiny" />
        </div>
      )}
    </div>
  )
}

function TodoPanel({ m }: { m: Meeting }) {
  const decisions = m.live.decisions.filter((d) => !d.canceled)
  const todos = m.live.todos.filter((t) => !repeatsDecision(t, decisions))
  const blank = todos.filter((t) => !t.owner || !t.due).length
  return (
    <section className="panel col" style={{ gap: 10 }} aria-label="할 일">
      <div className="row wrap center between" style={{ gap: 8 }}>
        <p className="label">할 일 {todos.length}</p>
        {blank > 0 && <p className="small" style={{ color: 'var(--accent-ink)', fontWeight: 700 }}>담당·기한 빈 칸 {blank}개</p>}
      </div>
      {todos.length === 0
        ? <p className="small muted" style={{ padding: '8px 0' }}>누가 무엇을 언제까지 할지 나오면 여기에 모여요</p>
        : <div className="col">{todos.map((t) => <TodoRow key={t.id} m={m} t={t} />)}</div>}
    </section>
  )
}

// 대본 회의: 방금 나온 발언 몇 줄. 실제 회의는 발언 넣기 칸이 같은 일을 한다
function RecentLines({ m, onAll }: { m: Meeting; onAll: () => void }) {
  const recent = m.utterances.slice(-4)
  return (
    <section className="panel col" style={{ gap: 8 }} aria-label="방금 나온 발언">
      <div className="row center between">
        <p className="label">방금 나온 발언 · {m.utterances.length}줄</p>
        <button className="btn sm" onClick={onAll} disabled={!m.utterances.length}>전체 보기</button>
      </div>
      {recent.length === 0
        ? <p className="small muted" style={{ padding: '8px 0' }}>회의가 시작되면 발언이 여기에 쌓여요</p>
        : <div className="lines compact" aria-live="polite">
            {recent.map((u, i) => (
              <div key={u.seq} className={'line' + (i === recent.length - 1 ? ' main' : '')}><p className="muted" style={{ fontWeight: 400 }}>{u.at}</p><p>{u.text}</p></div>
            ))}
          </div>}
    </section>
  )
}

// 진행자도 회의 중에 물어볼 수 있다. 오른쪽에서 여는 창 (참석자 회의실과 같은 세 칸 답변)
function AskDrawer({ m, onClose }: { m: Meeting; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <div className="dim light" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="drawer" role="dialog" aria-modal="true" aria-label="더 물어보기" style={{ maxWidth: 560, overflow: 'hidden' }}>
        <div className="row center between">
          <div>
            <p style={{ fontSize: 20, fontWeight: 700 }}>더 물어보기</p>
            <p className="small muted">이 회의 발언과 지난 회의록에서 찾아 답해요. 나에게만 보여요</p>
          </div>
          <button className="btn" onClick={onClose}>닫기</button>
        </div>
        <AskPanel m={m} style={{ flex: 1, minHeight: 0 }} />
      </div>
    </div>
  )
}

const SPEECH_OK = 'wherewe-speech-ok' // 음성 인식 안내에 동의했는지 (이 브라우저에만)
const speechAgreed = () => { try { return localStorage.getItem(SPEECH_OK) === '1' } catch { return false } }

// 실제 회의: 발언을 한 줄씩 넣는다. 직접 입력하거나, 동의하면 브라우저 음성 인식으로 받는다.
function LiveInput({ m, speech }: { m: Meeting; speech: ReturnType<typeof useSpeech> }) {
  const [text, setText] = useState('')
  const [asking, setAsking] = useState(false)
  const serverOn = useServerOn()
  const recent = m.utterances.slice(-3)
  const titleOf = (id: string) => (id === MISC ? '미정 안건' : m.agendas.find((a) => a.id === id)?.title ?? '')
  const send = () => { addUtterance(m.id, text); setText('') }
  const mic = () => {
    if (speech.on) return speech.stop()
    if (speechAgreed()) return speech.start()
    setAsking(true)
  }
  const agree = () => {
    try { localStorage.setItem(SPEECH_OK, '1') } catch { /* 저장 못 해도 이번에는 켠다 */ }
    setAsking(false)
    speech.start()
  }
  return (
    <section className="panel col" style={{ gap: 10 }} aria-label="발언 넣기">
      <div className="row wrap center between" style={{ gap: 8 }}>
        <p className="label">발언 {m.utterances.length}줄 · 지금 안건 「{titleOf(m.live.currentAgendaId ?? MISC)}」에 붙어요</p>
        {!m.server && <p className="small muted">{serverOn ? '서버 없이 만든 회의라 AI 정리 없이 발언만 남아요' : '서버가 꺼져 있어 AI 정리 없이 발언만 남아요'}</p>}
      </div>
      {recent.length > 0 && (
        <div className="col" style={{ gap: 4 }}>
          {recent.map((u) => <p key={u.seq} className="small"><span className="muted">{u.at} · </span>{u.text}</p>)}
        </div>
      )}
      {speech.on && <p className="small muted" aria-live="polite">듣는 중{speech.interim ? ` · ${speech.interim}` : ''}</p>}
      {speech.error && <p className="small" role="alert" style={{ color: 'var(--accent-ink)' }}>{speech.error}</p>}
      <div className="row center" style={{ gap: 8 }}>
        <input className="input thin grow" aria-label="발언" value={text} placeholder="누가 한 말을 적고 Enter (예: 장소는 시청 앞 광장으로 해요)"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) { e.preventDefault(); send() } }} />
        <button className="btn primary" onClick={send} disabled={!text.trim()}>넣기</button>
        <button className={'btn' + (speech.on ? ' outline' : '')} onClick={mic} disabled={!speechSupported()}
          title={speechSupported() ? undefined : '이 브라우저는 음성 인식을 지원하지 않아요 (Chrome 에서 돼요)'}>
          <IconMic size={18} />{speech.on ? '마이크 끄기' : '마이크로 받기'}
        </button>
      </div>
      {asking && (
        <Modal onClose={() => setAsking(false)}>
          <h2>마이크로 발언을 받을까요?</h2>
          <p className="body">브라우저의 음성 인식을 써요. 회의 소리가 브라우저 회사(Chrome 은 Google)의 서버로 가서 글로 바뀌어요.
            바뀐 글만 이 회의에 남고, 소리는 WhereWe 가 저장하지 않아요.</p>
          <div className="box"><p>말한 사람은 구분하지 못해요. 잘못 알아들은 줄은 회의록에서 고칠 수 있어요</p></div>
          <div className="row" style={{ gap: 8, justifyContent: 'flex-end' }}>
            <button className="btn" onClick={() => setAsking(false)}>직접 입력할게요</button>
            <button className="btn primary" style={{ padding: '0 18px' }} onClick={agree}>동의하고 켜기</button>
          </div>
        </Modal>
      )}
    </section>
  )
}

export function HostRoom({ m }: { m: Meeting }) {
  const onFinal = useCallback((t: string) => addUtterance(m.id, t), [m.id])
  const speech = useSpeech(onFinal)
  const live_ = m.input === 'live'
  const [ending, setEnding] = useState(false)
  const [picked, setPicked] = useState<string | null>(null)
  const [showAll, setShowAll] = useState(false)
  const [asking, setAsking] = useState(false)
  const live = m.live
  const chips = agendaChips(m)
  const decisions = [...live.decisions].reverse()
  const focus = decisions.find((d) => d.id === picked) ?? decisions[0]
  const others = decisions.filter((d) => d !== focus)
  const doneCount = m.agendas.filter((a) => live.done.includes(a.id)).length

  return (
    <div className="page">
      <div className="row wrap center between" style={{ gap: 12 }}>
        <RoomHead m={m}>{(!live_ || speech.on) && <p className="rec">{live_ ? '듣는 중' : '녹음 중'}</p>}</RoomHead>
        <div className="row center" style={{ gap: 12 }}>
          <div className="row center" style={{ gap: 8 }}>
            <p className="label">공용 보드</p>
            <div className="toggle" role="group" aria-label="공용 보드 보기">
              <button aria-pressed={live.boardView === 'agenda'} onClick={() => setBoardView(m.id, 'agenda')}>지금 안건</button>
              <button aria-pressed={live.boardView === 'all'} onClick={() => setBoardView(m.id, 'all')}>전체 정리</button>
            </div>
          </div>
          <button className="btn" onClick={() => setShowAll(true)} disabled={!m.utterances.length}>발언 기록</button>
          <button className="btn" onClick={() => setAsking(true)}><IconSpark size={18} />더 물어보기</button>
          <button className="btn outline" style={{ padding: '0 18px' }} onClick={() => setEnding(true)}>회의 마무리</button>
        </div>
      </div>

      <div className="row wrap center" style={{ gap: 16 }}>
        <label className="row center label" style={{ gap: 8 }}>지금 안건
          <select className="select" value={live.currentAgendaId ?? ''} onChange={(e) => setCurrentAgenda(m.id, e.target.value)}>
            {m.agendas.map((a) => <option key={a.id} value={a.id}>{a.title}</option>)}
            <option value={MISC}>미정 안건 (안건에 없는 이야기)</option>
          </select>
        </label>
        <div className="vr" />
        <div className="row wrap center" style={{ gap: 8 }}>
          <p className="label">완료 표시</p>
          {chips.map((c) => c.state === 'misc' ? (
            <p key={c.id} className="chip misc static" title="안건에 없는 이야기. 회의록 초안에서 AI가 주제별로 나눠요">{c.label}</p>
          ) : (
            <button key={c.id} className={c.state === 'done' ? 'chip done' : c.state === 'now' ? 'chip now' : 'chip'}
              aria-pressed={c.state === 'done'} onClick={() => toggleDone(m.id, c.id)}>
              {c.state === 'done' && <IconCheck />}{c.label}
            </button>
          ))}
        </div>
      </div>

      <div className="split">
        <Notices m={m} notices={live.notices} />
        <div className="main panel col" style={{ gap: 12 }}>
          <p className="label">AI가 정리한 결정{decisions.length ? ` ${decisions.filter((d) => !d.canceled).length}` : ''}</p>
          {!focus ? (
            <div className="empty">
              <span className="muted"><IconSpark size={36} /></span>
              <p style={{ fontSize: 18, fontWeight: 700 }}>아직 정리한 결정이 없어요</p>
            </div>
          ) : (
            <>
              <DecisionCard m={m} d={focus} latest={focus === decisions[0]} onCancel={() => toggleCancel(m.id, focus.id)} />
              {others.map((d) => (
                <div key={d.id} className="row center between" onClick={() => setPicked(d.id)}
                  style={{ gap: 12, padding: '12px 16px', border: `1px ${d.agendaId === MISC ? 'dashed var(--dash)' : 'solid var(--line)'}`, borderRadius: 10, cursor: 'pointer' }}>
                  <div style={{ opacity: d.canceled ? 0.6 : 1 }}>
                    <p className="tiny muted">
                      {d.agendaId === MISC ? '미정 안건' : m.agendas.find((a) => a.id === d.agendaId)?.title} · {d.at}{d.canceled && ' · 취소함'}
                    </p>
                    <p style={{ fontSize: 15, textDecoration: d.canceled ? 'line-through' : undefined }}>{d.text}</p>
                  </div>
                  <button className="btn sm" onClick={(e) => { e.stopPropagation(); toggleCancel(m.id, d.id) }}>
                    {d.canceled ? '되돌리기' : '취소'}
                  </button>
                </div>
              ))}
            </>
          )}
        </div>
        <div className="side col" style={{ gap: 16, flex: '1 1 360px' }}>
          <TodoPanel m={m} />
          {!live_ && <RecentLines m={m} onAll={() => setShowAll(true)} />}
        </div>
      </div>

      {live_ && <LiveInput m={m} speech={speech} />}
      {showAll && <Transcript m={m} onClose={() => setShowAll(false)} />}
      {asking && <AskDrawer m={m} onClose={() => setAsking(false)} />}

      {ending && (
        <Modal onClose={() => setEnding(false)}>
          <h2>회의를 마무리할까요?</h2>
          <p className="body">마무리하면 녹음이 멈추고 회의가 끝나요. 회의로 돌아갈 수 없어요.</p>
          <div className="box">
            <p>안건은 지금 표시한 대로 저장돼요 · 완료 {doneCount}개, 미완료 {m.agendas.length - doneCount}개</p>
            <p>끝나면 바로 회의록 작성으로 넘어가요. AI가 정리한 결정은 거기서 최종 확인해요</p>
          </div>
          <WrapupChecks m={m} />
          <div className="row" style={{ gap: 8, justifyContent: 'flex-end' }}>
            <button className="btn" onClick={() => setEnding(false)}>취소</button>
            <button className="btn primary" style={{ padding: '0 18px' }} onClick={() => { speech.stop(); endMeeting(m.id) }}>마무리하고 종료</button>
          </div>
        </Modal>
      )}
    </div>
  )
}

// A6 마무리 전에 챙길 것. 마무리를 막지 않는다. 담당·기한은 지금 보드 기준, 이어서 볼 일은 회의 준비에서 [이어서]로 둔 것
function WrapupChecks({ m }: { m: Meeting }) {
  const blank = m.live.todos.filter((t) => !t.owner || !t.due).length
  const carry = m.carry ? m.carry.todos.length - m.carry.done.length : 0
  if (!blank && !carry) return null
  return (
    <div className="panel col" style={{ gap: 6, borderColor: 'var(--accent)' }} aria-label="회의록에서 확인할 것">
      <p style={{ fontWeight: 700 }}>회의록에서 확인할 것 · {blank + carry}개</p>
      {blank > 0 && <p className="small">· 담당이나 기한이 없는 할 일 {blank}개</p>}
      {carry > 0 && <p className="small">· 지난 회의에서 이어서 볼 일 {carry}개 (오늘 어떻게 됐는지는 마무리 뒤 AI가 확인해요)</p>}
      <p className="small muted">마무리한 뒤 회의록 작성에서 하나씩 확인해요. 지금 마무리해도 돼요</p>
    </div>
  )
}
