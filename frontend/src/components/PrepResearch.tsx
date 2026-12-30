// 회의 준비 조사 (wherewe/docs/PREP_AGENT.md): 같은 모임의 지난 할 일·미룬 주제가 지금 어떻게 됐는지 AI 가 찾아 읽고, 다음 회의 안건을 제안한다.
// 안건에 넣는 것은 사람이 누른다.
import { useCallback, useEffect, useState } from 'react'
import { api, STATIC_DEMO } from '../data/api'
import type { Prep, PrepItem } from '../data/api'
import { prepSteps } from '../data/agentlog'

const POLL_MS = 2000
const CLOSED = ['끝남', '바뀜']

export function PrepResearch({ series, on, added, onAdd }: { series: string; on: boolean; added: string[]; onAdd: (title: string) => void }) {
  const name = series.trim()
  const [got, setGot] = useState<{ series: string; prep: Prep | null } | null>(null)
  const [err, setErr] = useState('')
  const prep = got && got.series === name ? got.prep : null
  const load = useCallback(async () => {
    try {
      setGot({ series: name, prep: await api.prep(name) })
    } catch {
      setGot({ series: name, prep: null })
    }
  }, [name])

  // 모임 이름을 치는 동안은 기다렸다가 한 번 읽고, 조사 중이면 끝날 때까지 이어 읽는다
  const running = prep?.status === 'running'
  useEffect(() => {
    if (!on || !name) return
    const t = setTimeout(() => void load(), running ? POLL_MS : 400)
    return () => clearTimeout(t)
  }, [on, name, load, running, running ? got : null]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!on || !name || !prep) return null
  const start = async () => {
    setErr('')
    try {
      await api.runPrep(name)
      await load()
    } catch {
      setErr('조사를 시작하지 못했어요. 잠시 뒤 다시 눌러 주세요')
    }
  }
  const items = prep.items ?? []
  const byKey = new Map(items.map((i) => [i.key, i]))
  const closed = items.filter((i) => CLOSED.includes(i.status))
  const where = (n: number) => prep.meetings?.find((m) => m.n === n)?.title ?? `${n}번째 회의`

  return (
    <section className="panel soft col" style={{ gap: 12 }} aria-label="지난 회의 조사" aria-busy={running}>
      <div className="row wrap center between" style={{ gap: 8 }}>
        <p className="label">지난 회의 조사</p>
        {!running && !STATIC_DEMO && (
          <button className="btn" style={{ height: 36 }} onClick={() => void start()}>{prep.status === 'none' ? '지난 회의 조사하기' : '다시 조사하기'}</button>
        )}
      </div>
      {prep.status === 'none' && <p className="small muted">이 모임의 지난 할 일과 미룬 주제가 지금 어떻게 됐는지 AI가 회의 기록을 찾아 읽고 안건을 제안해요</p>}
      {running && <p style={{ fontSize: 15 }} role="status">{prep.progress?.total ? `${prep.progress.total}건 중 ${prep.progress.done}건을 알아봤어요` : '지난 회의 기록을 모으고 있어요'}</p>}
      {prep.status === 'failed' && <p style={{ fontSize: 15 }} role="alert">조사를 끝내지 못했어요. 다시 조사하기를 눌러 주세요</p>}
      {err && <p className="small" role="alert" style={{ color: 'var(--accent-ink)' }}>{err}</p>}
      {prep.status === 'done' && (
        <>
          {prep.stale && <p className="small" style={{ color: 'var(--accent-ink)' }}>조사한 뒤에 회의록이 바뀌었어요. 다시 조사하면 새 기록까지 봐요</p>}
          {!items.length && <p className="small muted">확인할 지난 할 일이나 미룬 주제가 없어요</p>}
          {(prep.agendas ?? []).map((a) => {
            const it = byKey.get(a.key)
            const isIn = added.includes(a.title)
            return it && (
              <div key={a.key} className="col" style={{ gap: 6, paddingTop: 10, borderTop: '1px solid var(--line)' }}>
                <div className="row wrap center between" style={{ gap: 8 }}>
                  <p style={{ fontSize: 15, fontWeight: 700, flex: '1 1 200px' }}>{a.title}
                    <span className="tag">{it.status}</span>{a.tags.map((t) => <span key={t} className="tag">{t}</span>)}</p>
                  <button className="btn" style={{ height: 36 }} disabled={isIn} onClick={() => onAdd(a.title)} aria-label={`${a.title} 안건에 넣기`}>{isIn ? '넣었어요' : '안건에 넣기'}</button>
                </div>
                <Why it={it} where={where} />
              </div>
            )
          })}
          {closed.length > 0 && (
            <details style={{ paddingTop: 10, borderTop: '1px solid var(--line)' }}>
              <summary style={{ fontSize: 15, cursor: 'pointer' }}>안건에서 빼도 되어 보이는 것 {closed.length}건</summary>
              <div className="col" style={{ gap: 12, paddingTop: 10 }}>
                {closed.map((it) => (
                  <div key={it.key} className="col" style={{ gap: 4 }}>
                    <p style={{ fontSize: 15 }}>{it.text.split(' — ')[0]}<span className="tag">{it.status}</span></p>
                    <Why it={it} where={where} />
                  </div>
                ))}
              </div>
            </details>
          )}
          {!!prep.left && <p className="small muted">최근 회의 것부터 {items.length}건만 봤어요. {prep.left}건은 보지 않았어요</p>}
        </>
      )}
    </section>
  )
}

function Why({ it, where }: { it: PrepItem; where: (n: number) => string }) {
  return (
    <div className="col" style={{ gap: 4 }}>
      <p className="small muted">{where(it.meeting)}에서 나온 {it.kind === 'topic' ? '미룬 주제' : `할 일 · 담당 ${it.owner ?? '없음'} · 기한 ${it.due ?? '없음'}`}</p>
      {it.reason && <p className="small">{it.reason}</p>}
      {it.evidence.map((e) => (
        <p key={`${e.meeting}-${e.seq}`} className="small" style={{ color: 'var(--sub)' }}>{where(e.meeting)} {e.seq}번 줄 · {e.text}</p>
      ))}
      {it.steps.length > 0 && (
        <details>
          <summary className="small muted" style={{ cursor: 'pointer' }}>어떻게 알아봤나요 · {it.steps.length}단계</summary>
          <ol style={{ margin: '6px 0 0', paddingLeft: 20 }}>
            {prepSteps(it.steps, where).map((s, i) => <li key={i} className="small muted">{s}</li>)}
          </ol>
        </details>
      )}
    </div>
  )
}
