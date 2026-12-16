// A8 회의록 작성 (+ A9 전체 발언 기록) + A10 확정 확인
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { blankCount, confirmMinutes, refreshReview } from '../data/store'
import type { Meeting } from '../data/types'
import { Modal } from '../components/ui'
import { AgendaResult, MinutesBody, SaveState } from '../components/MinutesDoc'
import { ReviewList } from '../components/ReviewList'

export function MinutesEdit({ m }: { m: Meeting }) {
  const nav = useNavigate()
  const [asking, setAsking] = useState(false)
  const sid = m.server?.id
  useEffect(() => {
    // 확인 목록을 서버에서 다시 읽는다. ② 가 아직 돌면 4초마다 (② 를 끄고 띄운 서버라도 3분이면 그만 읽는다)
    if (sid == null) return
    let alive = true
    let n = 0
    let t: ReturnType<typeof setTimeout> | undefined
    const tick = () => {
      refreshReview(m.id)
        .catch(() => false)
        .then((done) => { if (alive && !done && ++n < 45) t = setTimeout(tick, 4000) })
    }
    tick()
    return () => { alive = false; clearTimeout(t) }
  }, [m.id, sid, m.server?.lateAt])     // 늦게 끝난 팀 서버 정리 뒤 ② 를 다시 기다린다
  const doc = m.doc ?? []
  const count = (word: string) => doc.find((s) => s.title.includes(word))?.items.length ?? 0
  const blanks = blankCount(m.doc)
  const unchecked = (m.review ?? []).filter((r) => !r.checked).length
  const confirm = () => {
    confirmMinutes(m.id)
    nav('/', { replace: true, state: { toast: '회의록을 확정했어요' } })
  }
  return (
    <div className="page">
      <div className="row wrap center between" style={{ gap: 12 }}>
        <div className="row wrap" style={{ alignItems: 'baseline', gap: 12 }}>
          <h1 className="title">{m.title}</h1>
          <p className="muted" style={{ fontSize: 14 }}>회의록 작성 · {m.templateName} · <SaveState m={m} /></p>
        </div>
        <div className="row" style={{ gap: 8 }}>
          {m.server && <button className="btn" onClick={() => nav(`/meetings/${m.id}/ai-log`)}>AI가 한 일 보기</button>}
          <button className="btn primary" style={{ padding: '0 22px' }} onClick={() => setAsking(true)}>확정</button>
        </div>
      </div>
      {m.server?.lateNote && <p className="small muted" role="status">{m.server.lateNote}</p>}
      <ReviewList m={m} />
      <AgendaResult m={m} />
      <MinutesBody m={m} edit />
      {asking && (
        <Modal onClose={() => setAsking(false)}>
          <h2>회의록을 확정할까요?</h2>
          <p className="body">확정하면 수정할 수 없어요. 참석자 모두 읽을 수 있고, 다음 회의부터 AI가 이 회의록을 찾아볼 수 있어요.</p>
          <div className="box">
            <p>
              결정 {count('결정')}개 · 할 일 {count('할 일')}개 · 미완료 안건 {count('미완료')}개
              {count('이야기 중') > 0 && ` · 이야기 중 나온 안건 ${count('이야기 중')}개`}
            </p>
            {blanks > 0 && <p>비어 있는 칸 {blanks}개는 빈 채로 저장돼요</p>}
            {unchecked > 0 && <p>확인이 필요한 항목 {m.review!.length}개 중 {unchecked}개를 아직 확인하지 않았어요. 확인하지 않아도 확정할 수 있어요</p>}
          </div>
          <div className="row" style={{ gap: 8, justifyContent: 'flex-end' }}>
            <button className="btn" onClick={() => setAsking(false)}>더 고치기</button>
            <button className="btn primary" style={{ padding: '0 18px' }} onClick={confirm}>확정</button>
          </div>
        </Modal>
      )}
    </div>
  )
}
