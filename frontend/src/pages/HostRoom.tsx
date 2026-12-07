// A5 진행자 회의 (시작 직후 · 진행 중) + A6 마무리 확인
import { useState, type ReactNode } from 'react'
import { endMeeting, setBoardView, setCurrentAgenda, toggleCancel, toggleDone } from '../data/store'
import type { Decision, Meeting } from '../data/types'
import { MISC } from '../data/types'
import { Notices } from '../components/Notices'
import { EvidenceLines, IconCheck, IconSpark, Modal } from '../components/ui'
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
    <div className="panel strong grow col" style={{ gap: 14, padding: 20, opacity: d.canceled ? 0.6 : 1 }}>
      <div className="row wrap between" style={{ gap: 12, alignItems: 'flex-start' }}>
        <div className="col" style={{ gap: 4 }}>
          <p className="small muted">{title} · {latest ? '방금' : d.at}{d.canceled && ' · 취소함'}</p>
          <p style={{ fontSize: 22, fontWeight: 700, textDecoration: d.canceled ? 'line-through' : undefined }}>{d.text}</p>
        </div>
        <button className="btn" style={{ padding: '0 20px' }} onClick={onCancel}>{d.canceled ? '되돌리기' : '취소'}</button>
      </div>
      <div className="grow col" style={{ gap: 8, padding: '14px 16px', background: 'var(--bg-soft)', borderRadius: 10 }}>
        <p className="small" style={{ fontWeight: 700, color: 'var(--sub)' }}>근거 발언 {d.at}</p>
        <EvidenceLines lines={linesOf(m, d.evidenceSeqs)} main={d.mainSeq} />
      </div>
    </div>
  )
}

export function HostRoom({ m }: { m: Meeting }) {
  const [ending, setEnding] = useState(false)
  const [picked, setPicked] = useState<string | null>(null)
  const live = m.live
  const chips = agendaChips(m)
  const decisions = [...live.decisions].reverse()
  const focus = decisions.find((d) => d.id === picked) ?? decisions[0]
  const others = decisions.filter((d) => d !== focus)
  const doneCount = m.agendas.filter((a) => live.done.includes(a.id)).length

  return (
    <div className="page">
      <div className="row wrap center between" style={{ gap: 12 }}>
        <RoomHead m={m}><p className="rec">녹음 중</p></RoomHead>
        <div className="row center" style={{ gap: 12 }}>
          <div className="row center" style={{ gap: 8 }}>
            <p className="label">공용 보드</p>
            <div className="toggle" role="group" aria-label="공용 보드 보기">
              <button aria-pressed={live.boardView === 'agenda'} onClick={() => setBoardView(m.id, 'agenda')}>지금 안건</button>
              <button aria-pressed={live.boardView === 'all'} onClick={() => setBoardView(m.id, 'all')}>전체 정리</button>
            </div>
          </div>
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
        <Notices notices={live.notices} />
        <div className="main panel col" style={{ gap: 12 }}>
          <p className="label">AI가 정리한 결정</p>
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
      </div>

      {ending && (
        <Modal onClose={() => setEnding(false)}>
          <h2>회의를 마무리할까요?</h2>
          <p className="body">마무리하면 녹음이 멈추고 회의가 끝나요. 회의로 돌아갈 수 없어요.</p>
          <div className="box">
            <p>안건은 지금 표시한 대로 저장돼요 · 완료 {doneCount}개, 미완료 {m.agendas.length - doneCount}개</p>
            <p>끝나면 바로 회의록 작성으로 넘어가요. AI가 정리한 결정은 거기서 최종 확인해요</p>
          </div>
          <div className="row" style={{ gap: 8, justifyContent: 'flex-end' }}>
            <button className="btn" onClick={() => setEnding(false)}>취소</button>
            <button className="btn primary" style={{ padding: '0 18px' }} onClick={() => endMeeting(m.id)}>마무리하고 종료</button>
          </div>
        </Modal>
      )}
    </div>
  )
}
