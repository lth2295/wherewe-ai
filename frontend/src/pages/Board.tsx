// C1~C5 공용 보드. 회의실 TV용이라 로그인 없이 열고, 진행자가 시작·종료하면 저절로 넘어간다.
// 설계 크기(1600x900)대로 그리고 화면에 맞춰 줄인다.
import { useEffect, useState, type CSSProperties, type ReactNode } from 'react'
import { useDB } from '../data/store'
import type { Meeting } from '../data/types'
import { MISC } from '../data/types'
import { AgendaChips, IconSpark } from '../components/ui'
import { clock, minutesOf, useNow } from '../data/format'

function Stage({ children }: { children: ReactNode }) {
  const [scale, setScale] = useState(1)
  useEffect(() => {
    const fit = () => setScale(Math.min(window.innerWidth / 1600, window.innerHeight / 900))
    fit()
    window.addEventListener('resize', fit)
    return () => window.removeEventListener('resize', fit)
  }, [])
  return (
    <div style={{ width: '100vw', height: '100vh', overflow: 'hidden', background: 'var(--white)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div style={{ width: 1600 * scale, height: 900 * scale }}>
        <div className="col" style={{ width: 1600, height: 900, transform: `scale(${scale})`, transformOrigin: 'top left', padding: '40px 56px', gap: 24 }}>
          {children}
        </div>
      </div>
    </div>
  )
}

// 지금 보여 줄 회의: 진행 중 > 곧 시작 > 방금 끝난 회의
function pick(meetings: Meeting[]) {
  return meetings.find((m) => m.status === 'running')
    ?? meetings.find((m) => m.status === 'new')
    ?? [...meetings].filter((m) => m.status === 'ended' && m.endedAt).sort((a, b) => b.endedAt! - a.endedAt!)[0]
}

function Top({ m, extra }: { m: Meeting; extra?: string }) {
  const now = useNow()
  return (
    <div className="row center between">
      <div className="row" style={{ alignItems: 'baseline', gap: 20 }}>
        <p style={{ fontSize: 26, fontWeight: 900 }}>WhereWe</p>
        <p style={{ fontSize: 26, fontWeight: 500, color: 'var(--sub)' }}>{m.title}{extra}</p>
      </div>
      <div className="row center" style={{ gap: 28 }}>
        <div className="row center" style={{ gap: 12, padding: '8px 18px', background: 'var(--accent-bg)', borderRadius: 999, color: 'var(--accent-ink)' }}>
          <IconSpark size={24} />
          <p style={{ fontSize: 22, fontWeight: 700 }}>{m.live.aiAt ? 'AI가 듣고 정리하는 중' : 'AI가 듣는 중'}</p>
          <p style={{ fontSize: 20 }}>· {m.live.aiAt ? `${m.live.aiAt} 정리` : '첫 정리 전'}</p>
        </div>
        <p style={{ fontSize: 24, fontWeight: 700 }}>{clock(m.startedAt ? (now - m.startedAt) / 1000 : 0)}</p>
      </div>
    </div>
  )
}

const dashed: CSSProperties = { border: '2px dashed var(--line)', borderRadius: 12 }
const decisionsOf = (m: Meeting, agendaId: string) => m.live.decisions.filter((d) => d.agendaId === agendaId && !d.canceled)
const titleOf = (m: Meeting, id: string) => (id === MISC ? '미정 안건' : m.agendas.find((a) => a.id === id)?.title ?? '')

function NowAgenda({ m }: { m: Meeting }) {
  const id = m.live.currentAgendaId ?? MISC
  const since = m.utterances.find((u) => u.agendaId === id)?.at ?? '00:00'
  const summary = m.live.summaries[id]
  const issue = m.live.issues[id]
  const decided = decisionsOf(m, id)
  return (
    <>
      <Top m={m} />
      <AgendaChips m={m} big />
      <div className="grow" style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1.5fr) minmax(0, 1fr)', gap: 28, minHeight: 0 }}>
        <div className="col" style={{ gap: 22, padding: '36px 44px', background: 'var(--bg-soft)', borderRadius: 20 }}>
          <p style={{ fontSize: 22, fontWeight: 700, color: 'var(--accent-ink)' }}>
            지금 논의 중 · {since}부터 <span style={{ fontWeight: 500, color: 'var(--sub)' }}>· AI 요약</span>
          </p>
          <h1 style={{ fontSize: 56, fontWeight: 900, lineHeight: 1.2 }}>{titleOf(m, id)}</h1>
          {summary && <p style={{ fontSize: 28, lineHeight: 1.6 }}>{summary}</p>}
          <div className="grow" />
          <div className="col" style={{ gap: 12 }}>
            <p style={{ fontSize: 22, fontWeight: 700, color: 'var(--sub)' }}>남은 쟁점</p>
            {issue
              ? <p style={{ fontSize: 26, fontWeight: 700, background: 'var(--white)', borderRadius: 12, padding: '14px 22px' }}>{issue}</p>
              : <p style={{ fontSize: 24, color: 'var(--sub)', padding: '14px 22px', ...dashed }}>아직 없음 · 의견이 갈리면 여기에 나와요</p>}
          </div>
        </div>
        <div className="col" style={{ gap: 16, padding: 36, border: '2px solid var(--line-soft)', borderRadius: 20, minHeight: 0, overflow: 'hidden' }}>
          <p style={{ fontSize: 22, fontWeight: 700, color: 'var(--sub)' }}>이 안건에서 정한 것 <span style={{ fontWeight: 500 }}>· AI 정리</span></p>
          {decided.length === 0 ? (
            <div className="grow col center" style={{ justifyContent: 'center', padding: 24, ...dashed, borderRadius: 14 }}>
              <p style={{ fontSize: 26, fontWeight: 700, color: 'var(--sub)' }}>아직 정한 것이 없어요</p>
            </div>
          ) : decided.map((d) => (
            <div key={d.id} className="row" style={{ gap: 14, alignItems: 'flex-start', padding: '18px 22px', background: 'var(--ink)', borderRadius: 14 }}>
              <p style={{ fontSize: 26, fontWeight: 700, color: 'var(--white)', lineHeight: 1.5, flex: 1 }}>{d.text}</p>
              <p style={{ fontSize: 20, color: 'var(--line)', paddingTop: 4 }}>{d.at}</p>
            </div>
          ))}
        </div>
      </div>
    </>
  )
}

const ellipsis: CSSProperties = { whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }

function AllSoFar({ m }: { m: Meeting }) {
  const live = m.live
  const ids = [...m.agendas.map((a) => a.id), MISC]
  const cards = ids.filter((id) => decisionsOf(m, id).length || (id !== MISC && live.currentAgendaId === id))
  const nothing = m.agendas.filter((a) => !cards.includes(a.id)).map((a) => a.title)
  return (
    <>
      <Top m={m} extra={` · 안건 ${m.agendas.length}개`} />
      <h1 style={{ fontSize: 44, fontWeight: 900 }}>지금까지 정한 것</h1>
      <div className="grow" style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gridAutoRows: 'minmax(0, 1fr)', gap: 14, minHeight: 0 }}>
        {cards.map((id) => {
          const ds = decisionsOf(m, id)
          const now = live.currentAgendaId === id && id !== MISC
          const misc = id === MISC
          const todos = live.todos.filter((t) => t.agendaId === id && t.owner)
          const rows = [...ds.map((d) => d.text), ...todos.map((t) => `${t.task} — ${t.owner}${t.due ? ` · ${t.due}까지` : ""} · 할 일`)]
          const badge: CSSProperties = misc
            ? { color: 'var(--sub)', border: '2px dashed var(--dash)', padding: '1px 10px' }
            : now ? { color: 'var(--accent-ink)', background: 'var(--white)', border: '2px solid var(--accent)', padding: '1px 10px' }
              : { color: 'var(--white)', background: 'var(--ink)', padding: '3px 12px' }
          return (
            <div key={id} className="col" style={{
              minWidth: 0, gap: 10, padding: '18px 24px', borderRadius: 16,
              ...(misc ? { border: '2px dashed var(--dash)' } : now ? { background: 'var(--accent-bg)', border: '2px solid var(--accent)' } : { background: 'var(--bg-soft)' }),
            }}>
              <div className="row center" style={{ gap: 12 }}>
                <span style={{ fontSize: 16, fontWeight: 700, borderRadius: 999, ...badge }}>
                  {misc ? '미정' : now ? '지금 논의 중' : live.done.includes(id) ? '✓ 완료' : '논의함'}
                </span>
                <p style={{ fontSize: 24, fontWeight: 900 }}>{titleOf(m, id)}</p>
                {misc && <p style={{ fontSize: 18, color: 'var(--sub)' }}>· 안건에 없던 이야기</p>}
              </div>
              <div className="col" style={{ gap: 4, fontSize: 21, lineHeight: 1.4 }}>
                {rows.slice(0, 3).map((r) => <p key={r} style={ellipsis}>· {r}</p>)}
                {rows.length > 3 && <p style={{ color: 'var(--accent-ink)', fontWeight: 700, fontSize: 18 }}>외 {rows.length - 3}개</p>}
                {rows.length === 0 && <p style={{ color: 'var(--sub)' }}>아직 정한 것 없음</p>}
              </div>
            </div>
          )
        })}
      </div>
      {nothing.length > 0 && (
        <div className="row center" style={{ gap: 14, padding: '14px 24px', ...dashed, borderRadius: 14 }}>
          <p style={{ fontSize: 20, fontWeight: 700, color: 'var(--sub)' }}>아직 정한 것 없음</p>
          <p style={{ fontSize: 22 }}>{nothing.join(' · ')}</p>
        </div>
      )}
    </>
  )
}

function Ended({ m }: { m: Meeting }) {
  const mins = minutesOf(m)
  const rows = [...m.agendas.map((a) => a.id), MISC].filter((id) => id !== MISC || decisionsOf(m, MISC).length)
  return (
    <>
      <div className="row between" style={{ alignItems: 'baseline' }}>
        <div className="row" style={{ alignItems: 'baseline', gap: 20 }}>
          <p style={{ fontSize: 26, fontWeight: 900 }}>WhereWe</p>
          <p style={{ fontSize: 26, fontWeight: 500, color: 'var(--sub)' }}>{m.title}{mins ? ` · ${mins}분` : ''}</p>
        </div>
        <p style={{ fontSize: 22, color: 'var(--sub)' }}>회의록은 진행자가 확정하면 홈에서 볼 수 있어요</p>
      </div>
      <h1 style={{ fontSize: 52, fontWeight: 900 }}>회의가 끝났어요</h1>
      <div className="grow col" style={{ border: '2px solid var(--line-soft)', borderRadius: 20, overflow: 'hidden' }}>
        {rows.map((id) => {
          const ds = decisionsOf(m, id)
          const misc = id === MISC
          const done = m.live.done.includes(id)
          const talked = m.utterances.some((u) => u.agendaId === id)
          const pill: CSSProperties = misc
            ? { color: 'var(--sub)', border: '2px dashed var(--dash)', padding: '2px 14px' }
            : done ? { color: 'var(--white)', background: 'var(--ink)', padding: '4px 18px' }
              : { color: 'var(--sub)', border: '2px solid var(--sub)', padding: '2px 14px' }
          const text = ds.slice(0, 2).map((d) => d.text).join(' · ')
          return (
            <div key={id} style={{
              display: 'grid', gridTemplateColumns: '140px 340px minmax(0, 1fr)', gap: 24, alignItems: 'center',
              padding: '0 32px', height: 84, borderBottom: '2px solid var(--line-soft)', background: !misc && !done ? 'var(--bg-soft)' : undefined,
            }}>
              <p><span style={{ fontSize: 20, fontWeight: 700, borderRadius: 999, ...pill }}>{misc ? '미정' : done ? '완료' : '미완료'}</span></p>
              <p style={{ fontSize: 28, fontWeight: !misc && !done ? 700 : 900, color: !misc && !done ? 'var(--sub)' : undefined }}>{titleOf(m, id)}</p>
              <p style={{ fontSize: 24, ...ellipsis, color: ds.length ? undefined : 'var(--sub)' }}>
                {ds.length ? text : talked ? '정한 것 없음' : '다루지 못함'}
                {ds.length > 2 && <span style={{ color: 'var(--accent-ink)', fontWeight: 700 }}> 외 {ds.length - 2}개</span>}
              </p>
            </div>
          )
        })}
      </div>
    </>
  )
}

export function Board() {
  const { meetings } = useDB()
  const m = pick(meetings)
  if (!m) {
    return (
      <Stage>
        <p style={{ fontSize: 26, fontWeight: 900 }}>WhereWe</p>
        <div className="grow col center" style={{ justifyContent: 'center', gap: 28, textAlign: 'center' }}>
          <p style={{ fontSize: 28, fontWeight: 700, color: 'var(--sub)' }}>예정된 회의가 없어요</p>
          <p style={{ fontSize: 26, color: 'var(--sub)' }}>진행자가 회의를 만들면 이 화면에 나와요</p>
        </div>
      </Stage>
    )
  }
  if (m.status === 'new') {
    return (
      <Stage>
        <div style={{ padding: '16px 0 0' }}><p style={{ fontSize: 26, fontWeight: 900 }}>WhereWe</p></div>
        <div className="grow col center" style={{ justifyContent: 'center', gap: 28, textAlign: 'center' }}>
          <p style={{ fontSize: 28, fontWeight: 700, color: 'var(--sub)' }}>곧 시작해요</p>
          <h1 style={{ fontSize: 64, fontWeight: 900 }}>{m.title}</h1>
          <p style={{ fontSize: 26, color: 'var(--sub)' }}>진행자가 회의를 시작하면 이 화면이 공용 보드로 바뀌어요</p>
        </div>
        <div className="row wrap" style={{ gap: 12, justifyContent: 'center', paddingBottom: 16 }}>
          {m.agendas.map((a, i) => (
            <p key={a.id} style={{ fontSize: 22, fontWeight: 700, padding: '10px 20px', border: '2px solid var(--line-soft)', borderRadius: 12 }}>{i + 1} {a.title}</p>
          ))}
        </div>
      </Stage>
    )
  }
  if (m.status === 'ended') return <Stage><Ended m={m} /></Stage>
  return <Stage>{m.live.boardView === 'all' ? <AllSoFar m={m} /> : <NowAgenda m={m} />}</Stage>
}
