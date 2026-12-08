// A8 회의록 작성 (+ A9 전체 발언 기록) + A10 확정 확인
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { blankCount, confirmMinutes } from '../data/store'
import type { Meeting } from '../data/types'
import { Modal } from '../components/ui'
import { AgendaResult, MinutesBody, SaveState } from '../components/MinutesDoc'

export function MinutesEdit({ m }: { m: Meeting }) {
  const nav = useNavigate()
  const [asking, setAsking] = useState(false)
  const doc = m.doc ?? []
  const count = (word: string) => doc.find((s) => s.title.includes(word))?.items.length ?? 0
  const blanks = blankCount(m.doc)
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
      {m.review && m.review.length > 0 && (
        <section className="panel soft col" style={{ gap: 8 }} aria-label="마무리 확인">
          <p className="label">확인해 볼 곳 {m.review.length}개</p>
          {m.review.map((r) => (
            <div key={r.id}>
              <p style={{ fontWeight: 700 }}>{r.target}</p>
              <p className="small muted">{r.why}{r.evidenceSeqs.length > 0 && ` · 발언 ${r.evidenceSeqs.join(', ')}번`}</p>
            </div>
          ))}
        </section>
      )}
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
