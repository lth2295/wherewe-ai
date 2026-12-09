// 회의록 문서와 오른쪽 근거 패널. 작성(A8)과 열람(A12, B8)이 같이 쓴다.
import { useState } from 'react'
import { addManualItem, agendaDone, blankCount, editItem, removeItem, resendRag } from '../data/store'
import type { Meeting, MinutesItem } from '../data/types'
import { EvidenceLines } from './ui'
import { around, atOf } from '../data/format'
import { Transcript } from './Transcript'

export function AgendaResult({ m }: { m: Meeting }) {
  if (m.server?.imported) return null // 다른 브라우저에서 받아 온 회의: 안건 완료 표시는 그 브라우저에만 있어 보여 주지 않는다
  return (
    <div className="row wrap" style={{ gap: 8 }}>
      {m.agendas.map((a) => {
        const done = agendaDone(m.live, a.id)
        return (
          <p key={a.id} className="small" style={{
            fontWeight: done ? 700 : 500, padding: '6px 12px', borderRadius: 8,
            color: done ? 'var(--white)' : 'var(--sub)', background: done ? 'var(--ink)' : undefined,
            border: `1px solid ${done ? 'var(--ink)' : 'var(--line)'}`,
          }}>{done && '✓ '}{a.title} · {done ? '완료' : '미완료'}</p>
        )
      })}
    </div>
  )
}

function Item({ m, it, edit, sel, onCite, plain }: {
  m: Meeting; it: MinutesItem; edit: boolean; sel: number | null; onCite: (seq: number) => void; plain: boolean
}) {
  const bullet = plain || it.label ? '' : '· '
  const cite = it.cites[0]
  const citeBtn = cite && atOf(m, cite) ? (
    <button className={'cite' + (sel === cite ? ' on' : '')} onClick={() => onCite(cite)}>{atOf(m, cite)}</button>
  ) : null
  const manual = it.manual ? <span className="tag">직접 작성</span>
    : it.found ? <span className="tag" title="안건 보드에 없던 할 일을 회의가 끝난 뒤 AI가 발언에서 찾았어요. 맞는지 확인해 주세요">AI가 발언에서 찾음</span> : null
  const field = (key: 'owner' | 'due', v: string | null | undefined) =>
    edit ? (
      <input className="blank" aria-label={key === 'owner' ? '담당' : '기한'} placeholder="비어 있음" value={v ?? ''}
        onChange={(e) => editItem(m.id, it.id, { [key]: e.target.value })} />
    ) : v ? <span>{v}</span> : <span className="muted">비어 있음</span>

  const todoTail = it.isTodo && (
    <span style={{ whiteSpace: 'nowrap' }}> — 담당 {field('owner', it.owner)} · 기한 {field('due', it.due)}</span>
  )

  if (!edit) {
    return (
      <p id={`mi-${it.id}`}>
        {bullet}{it.label && <><b>{it.label}</b> · </>}{it.text}{todoTail}{citeBtn}{manual}
      </p>
    )
  }
  return (
    <div className="item" id={`mi-${it.id}`}>
      <span>{bullet}</span>
      {it.label && <><b>{it.label}</b><span>&nbsp;·&nbsp;</span></>}
      <input className="edit" aria-label="회의록 문장" value={it.text} placeholder="직접 써 넣기"
        onChange={(e) => editItem(m.id, it.id, { text: e.target.value })} />
      {todoTail}{citeBtn}{manual}
      {it.manual && <button className="x" aria-label="이 줄 지우기" onClick={() => removeItem(m.id, it.id)}>지우기</button>}
    </div>
  )
}

export function MinutesBody({ m, edit }: { m: Meeting; edit: boolean }) {
  const firstCite = m.doc?.flatMap((s) => s.items).find((it) => it.cites.length)?.cites[0] ?? null
  const decided = m.live.decisions.filter((d) => !d.canceled).at(-1)?.mainSeq
  const [sel, setSel] = useState<number | null>(decided ?? firstCite)
  const [showAll, setShowAll] = useState(false)
  const evidence = sel ? around(m, sel) : []

  return (
    <div className="split">
      <div className={'main doc' + (edit ? '' : ' read')}>
        {m.doc?.map((s, i) => (
          <div key={s.title} className="sec">
            <h2>{s.title}</h2>
            {s.items.length === 0 && !edit && <p className="muted">없음</p>}
            {s.items.map((it) => <Item key={it.id} m={m} it={it} edit={edit} sel={sel} onCite={setSel} plain={s.title.endsWith('회의 개요')} />)}
            {edit && <button className="add" onClick={() => addManualItem(m.id, i)}>+ 직접 쓰기</button>}
          </div>
        ))}
      </div>
      <div className="side col" style={{ gap: 10 }}>
        <div className={'grow col panel' + (edit ? ' soft' : '')} style={{ gap: 8 }}>
          {sel && evidence.length ? (
            <>
              <p className="small" style={{ fontWeight: 700, color: 'var(--sub)' }}>근거 발언 · {atOf(m, sel)}</p>
              <EvidenceLines lines={evidence} main={sel} size="compact" />
            </>
          ) : (
            <p className="small muted">시각 버튼을 누르면 근거 발언이 여기에 나와요</p>
          )}
        </div>
        {m.utterances.length > 0 && <button className="btn" style={{ fontSize: 14 }} onClick={() => setShowAll(true)}>전체 발언 기록 보기</button>}
        {edit && <BlankNote m={m} />}
      </div>
      {showAll && <Transcript m={m} highlight={sel ?? undefined} onClose={() => setShowAll(false)} />}
    </div>
  )
}

// 회의록 저장 상태 한 줄. 서버 회의는 서버에 올렸는지, 아니면 이 브라우저에만 저장된다는 것을 보여 준다.
export function SaveState({ m }: { m: Meeting }) {
  const s = m.server
  if (!s) return <>이 브라우저에 자동 저장됨</>
  if (s.minutesError) return <span style={{ color: 'var(--accent-ink)' }} role="status">{s.minutesError}</span>
  if (s.minutesDirty) return <>서버에 저장하는 중</>
  return <>서버에 저장됨</>
}

// 확정 회의록을 다음 회의 검색(팀 RAG)에 넣은 상태. 서버가 넣기를 꺼 두었으면(상태 없음) 보이지 않는다.
export function RagState({ m }: { m: Meeting }) {
  const s = m.server
  if (!s || m.minutes !== 'confirmed' || !s.ragStatus) return null
  if (s.ragStatus === 'ready') return <p className="small muted" role="status">다음 회의에서 AI가 이 회의록을 찾아볼 수 있어요</p>
  if (s.ragStatus === 'sent') return <p className="small muted" role="status">다음 회의에서 찾아볼 수 있게 정리하는 중이에요</p>
  return (
    <p className="small" role="status" style={{ color: 'var(--accent-ink)' }}>
      다음 회의 검색에 넣지 못했어요{s.ragError ? ` (${s.ragError})` : ''}{' '}
      <button className="btn" style={{ fontSize: 13, minHeight: 28, padding: '0 10px' }} onClick={() => void resendRag(m.id)}>다시 넣기</button>
    </p>
  )
}

function BlankNote({ m }: { m: Meeting }) {
  const n = blankCount(m.doc)
  return <p className="small muted">{n ? `비어 있는 칸 ${n}개` : '비어 있는 칸 없음'}</p>
}
