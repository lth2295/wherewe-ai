// ① 먼저 알려드려요 (A5-1·B4-1). 가장 최근 알림과 "챙길 것"·"지난 결정과 달라 보여요"는 카드로, 나머지는 아래 목록으로 보여 준다.
// "챙길 것"(담당·기한 없음)은 진행자에게만 보인다. 카드마다 근거 발언을 펼쳐 볼 수 있다.
// [도움 안 됨]: 진행자가 누른 알림은 회의 끝 확인 목록에 다시 안 올라가고, 같은 종류 둘을 누르면 그 뒤 그 종류는 카드 대신
// 확인 목록으로만 간다(quiet, 서버가 정함. wherewe/docs/ALERT_FEEDBACK.md).
import { useState } from 'react'
import type { Meeting, Notice } from '../data/types'
import { markNotHelpful, useDB, useRole } from '../data/store'
import { linesOf } from '../data/format'
import { EvidenceLines, IconInbox } from './ui'

const KIND: Record<Notice['kind'], string> = { term: '용어', past: '지난 회의', missing: '챙길 것', conflict: '지난 결정과 달라 보여요', check: '확인' }

// 진행자에게만 보이는 알림 (참석자 탭에는 나오지 않는다)
const hostOnly = (n: Notice) => n.kind === 'missing'

function NoticeCard({ m, n, top, onAsk, asking }: {
  m: Meeting; n: Notice; top: boolean; onAsk?: (n: Notice) => void; asking?: string | null
}) {
  const { notHelpful } = useDB()
  const [open, setOpen] = useState(false)
  const off = (notHelpful?.[m.id] ?? []).includes(n.id)
  const seqs = n.evidence?.length ? n.evidence : [n.seq]
  const lines = linesOf(m, seqs)
  const flagged = n.kind === 'missing' || n.kind === 'conflict'
  return (
    <div className="notice-top" style={flagged && !top ? { padding: '12px 14px' } : undefined}>
      <p className="tiny" style={{ fontWeight: 700, color: flagged ? 'var(--accent-ink)' : 'var(--sub)' }}>
        {n.at} · {KIND[n.kind]}{hostOnly(n) ? ' · 진행자에게만 보여요' : ''}
      </p>
      <p style={{ fontSize: top ? 15 : 14, lineHeight: 1.6 }}>{n.text}</p>
      {n.pastRef && <p className="tiny muted">근거 · 지난 회의록 「{n.pastRef}」</p>}
      {open && lines.length > 0 && (
        <div style={{ padding: '10px 12px', background: 'var(--bg-soft)', borderRadius: 8 }}>
          <EvidenceLines lines={lines} main={n.seq} size="tiny" />
        </div>
      )}
      <div className="row wrap" style={{ gap: 6 }}>
        {lines.length > 0 && (
          <button className="btn sm" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? '근거 접기' : `근거 발언 ${lines.length}줄`}
          </button>
        )}
        {onAsk && (asking === n.id
          ? <button className="btn sm hot" aria-pressed="true" onClick={() => onAsk(n)}>더 물어보는 중</button>
          : <button className="btn sm primary" onClick={() => onAsk(n)}>더 물어보기</button>)}
        {off
          ? <button className="btn sm" disabled aria-pressed="true">도움 안 됨으로 남겼어요</button>
          : <button className="btn sm" onClick={() => markNotHelpful(m.id, n)}>도움 안 됨</button>}
      </div>
    </div>
  )
}

export function Notices({ m, notices, onAsk, asking }: {
  m: Meeting
  notices: Notice[]
  onAsk?: (n: Notice) => void // 참석자만: 더 물어보기
  asking?: string | null // 지금 인용 중인 알림
}) {
  const role = useRole()
  const [on, setOn] = useState(true)
  const mine = role === 'host' ? notices : notices.filter((n) => !hostOnly(n))
  const shown = mine.filter((n) => !n.quiet)
  const quiet = mine.length - shown.length
  const [top, ...rest] = shown
  return (
    <div className="side panel soft col" style={{ gap: 10 }}>
      <div className="row center between">
        <p className="label">먼저 알려드려요</p>
        <label className="row center small muted" style={{ gap: 6 }}>
          {on ? '켜짐' : '꺼짐'}
          <input type="checkbox" checked={on} onChange={(e) => setOn(e.target.checked)}
            style={{ width: 18, height: 18, accentColor: 'var(--ink)' }} />
        </label>
      </div>
      {!on ? (
        <div className="empty bare"><p className="small muted">안내를 꺼 두었어요</p></div>
      ) : !top ? (
        <div className="empty bare" style={{ gap: 10 }}>
          <span className="muted"><IconInbox /></span>
          <p style={{ fontSize: 15, fontWeight: 700 }}>아직 안내가 없어요</p>
        </div>
      ) : (
        <>
          <NoticeCard m={m} n={top} top onAsk={onAsk} asking={asking} />
          {rest.map((n) => (n.kind === 'missing' || n.kind === 'conflict'
            ? <NoticeCard key={n.id} m={m} n={n} top={false} onAsk={onAsk} asking={asking} />
            : (
              <div key={n.id} className="notice-row">
                <p className="tiny muted">{n.at} · {KIND[n.kind]}</p>
                <p style={{ fontSize: 14, lineHeight: 1.6 }}>{n.text}</p>
              </div>
            )))}
        </>
      )}
      {on && quiet > 0 && (
        <p className="tiny muted">조용히 둔 알림 {quiet}개 · [도움 안 됨]을 두 번 누른 종류라 회의 끝 확인 목록에서 봐요</p>
      )}
    </div>
  )
}
