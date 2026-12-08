// ① 먼저 알려드려요. 가장 최근 알림은 흰 카드로, 나머지는 아래 목록으로 보여 준다.
import { useState } from 'react'
import type { Notice } from '../data/types'
import { IconInbox } from './ui'

const KIND: Record<Notice['kind'], string> = { term: '용어', past: '지난 회의', missing: '빈 칸', conflict: '달라 보여요', check: '확인' }

export function Notices({ notices, onAsk, asking }: {
  notices: Notice[]
  onAsk?: (n: Notice) => void // 참석자만: 더 물어보기
  asking?: string | null // 지금 인용 중인 알림
}) {
  const [on, setOn] = useState(true)
  const [top, ...rest] = notices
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
          <div className="notice-top">
            <p className="tiny" style={{ fontWeight: 700, color: 'var(--sub)' }}>{top.at} · {KIND[top.kind]}</p>
            <p style={{ fontSize: 15, lineHeight: 1.6 }}>{top.text}</p>
            {onAsk && (
              <div className="row" style={{ gap: 6 }}>
                {asking === top.id ? (
                  <button className="btn sm hot" aria-pressed="true" onClick={() => onAsk(top)}>더 물어보는 중</button>
                ) : (
                  <button className="btn sm primary" onClick={() => onAsk(top)}>더 물어보기</button>
                )}
              </div>
            )}
          </div>
          {rest.map((n) => (
            <div key={n.id} className="notice-row">
              <p className="tiny muted">{n.at} · {KIND[n.kind]}</p>
              <p style={{ fontSize: 14, lineHeight: 1.6 }}>{n.text}</p>
            </div>
          ))}
        </>
      )}
    </div>
  )
}
