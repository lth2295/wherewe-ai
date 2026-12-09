// A8 회의록 작성 오른쪽 "확인이 필요해요" (② 마무리 확인 목록). AI는 알려 주기만 하고, 확인·확정은 사람이 한다.
import type { Meeting, ReviewNote } from '../data/types'
import { addUnfinished, checkReview } from '../data/store'
import { atOf } from '../data/format'

const TITLE: Record<string, string> = {
  open_todo: '담당·기한이 비어 있어요',
  conflict: '지난 결정과 달라 보여요',
  carry_over: '지난 회의에서 이어진 일',
  held: '회의 중에 판단을 미룬 것',
  citation: '근거를 확인해 주세요',
  weak: '합의가 약해 보여요',
}

// ② 의 이유 글에 안건 상태 코드가 그대로 붙어 온다 (예: "합의가 약함(NOT_STARTED)"). 사람이 읽는 말로 바꾼다
const STATUS: Record<string, string> = {
  NOT_STARTED: '아직 논의 전', DISCUSSING: '논의 중', UNDECIDED: '정하지 못함', DECISION_CHECK: '결정 확인 필요', DECIDED: '결정됨',
}
const whyText = (why: string) => why.replace(/\(([A-Z_]+)\)/g, (_, s: string) => (STATUS[s] ? ` · ${STATUS[s]}` : ''))

// 확인 항목이 가리키는 회의록 줄 (글이 겹치는 첫 줄). 없으면 null
function findItemId(m: Meeting, target: string): string | null {
  const norm = (s: string) => s.replace(/\s+/g, ' ').trim()
  const t = norm(target)
  if (!t) return null
  for (const s of m.doc ?? []) for (const it of s.items) {
    const x = norm(it.text)
    if (x.length >= 2 && (x.includes(t.slice(0, 20)) || t.includes(x))) return it.id
  }
  return null
}

function goTo(itemId: string) {
  const el = document.getElementById(`mi-${itemId}`)
  if (!el) return
  el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  el.animate?.([{ background: 'var(--accent-bg)' }, { background: 'transparent' }], { duration: 1600 })
  el.querySelector('input')?.focus({ preventScroll: true })
}

export function ReviewList({ m }: { m: Meeting }) {
  const list = m.review ?? []
  if (!list.length) return null
  const done = list.filter((r) => r.checked).length
  return (
    <section className="panel soft col" style={{ gap: 10 }} aria-label="확인이 필요해요">
      <p className="label">확인이 필요해요 · {done}/{list.length} 확인함</p>
      <p className="small muted">AI가 회의록에서 사람이 볼 곳을 골랐어요. 확인하지 않아도 확정할 수 있어요</p>
      {list.map((r) => <Row key={r.id} m={m} r={r} />)}
    </section>
  )
}

function Row({ m, r }: { m: Meeting; r: ReviewNote }) {
  const itemId = findItemId(m, r.target)
  const mark = (resolution: string | null) => checkReview(m.id, r.id, true, resolution)
  const goBtn = itemId && <button className="btn" style={{ height: 34 }} onClick={() => goTo(itemId)}>칸으로 가기</button>
  let actions
  if (r.kind === 'conflict') {
    actions = <>
      <button className="btn" style={{ height: 34 }} onClick={() => mark('바뀐 결정이에요')}>바뀐 결정이에요</button>
      <button className="btn" style={{ height: 34 }} onClick={() => { mark('고칠게요'); if (itemId) goTo(itemId) }}>고칠게요</button>
    </>
  } else if (r.kind === 'carry_over') {
    actions = <>
      <button className="btn" style={{ height: 34 }} onClick={() => { addUnfinished(m.id, r.target); mark('미완료 안건에 넣음') }}>미완료 안건에 넣기</button>
      <button className="btn" style={{ height: 34 }} onClick={() => mark('끝난 일이에요')}>끝난 일이에요</button>
    </>
  } else {
    actions = <>{goBtn}<button className="btn" style={{ height: 34 }} onClick={() => mark(null)}>확인함</button></>
  }
  const at = r.evidenceSeqs.map((s) => atOf(m, s)).filter(Boolean)
  return (
    <div className="panel col" style={{ gap: 6, background: 'var(--white)', opacity: r.checked ? 0.7 : 1 }}>
      <p className="tiny" style={{ fontWeight: 700, color: 'var(--accent-ink)' }}>{TITLE[r.kind] ?? '확인해 볼 곳'}</p>
      <p style={{ fontWeight: 700 }}>{r.target}</p>
      <p className="small muted">{whyText(r.why)}{at.length > 0 && ` · 근거 ${at.join(', ')}`}</p>
      {r.checked ? (
        <div className="row wrap center" style={{ gap: 8 }}>
          <span className="pill grey">✓ 확인함{r.resolution ? ` · ${r.resolution}` : ''}</span>
          <button className="btn" style={{ height: 30, fontSize: 13 }} onClick={() => checkReview(m.id, r.id, false)}>되돌리기</button>
        </div>
      ) : (
        <div className="row wrap" style={{ gap: 6 }}>{actions}</div>
      )}
    </div>
  )
}
