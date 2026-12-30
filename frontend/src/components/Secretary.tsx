// 회의 비서 (wherewe/docs/ASSISTANT_AGENT.md): 말로 시키면 여러 회의에 흩어진 일을 모아 다음 회의를 제안한다.
// 제안은 저장된 것이 아니다. 사람이 고른 것만 [저장하기]로 저장한다.
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ApiError } from '../data/api'
import type { SecretaryChange, SecretaryRun } from '../data/api'
import { secretaryStep } from '../data/agentlog'
import { shortDate } from '../data/format'
import { refreshMeetings, useDB } from '../data/store'

const POLL_MS = 1000
const KEY = 'wherewe-secretary-run' // 새로고침해도 하던 부탁을 이어 본다 (탭마다)
const EXAMPLES = ['모임마다 담당이 비어 있는 할 일을 모아서 이번 주 금요일에 회의 하나 만들어 줘', '지난 회의에서 안 끝난 일만 모아서 다음 주 회의를 만들어 줘']
const RESULT: Record<string, string> = {
  saved: '저장했어요', changed: '그사이 다른 곳에서 바뀌어 저장하지 않았어요', confirmed: '그사이 회의록이 확정돼 저장하지 않았어요',
  exists: '같은 날 회의가 이미 생겨 만들지 않았어요', started: '이미 시작한 회의라 넣지 않았어요', gone: '그 할 일이 없어져 저장하지 않았어요',
}

export function Secretary() {
  const nav = useNavigate()
  const { meetings } = useDB()
  const [text, setText] = useState('')
  const [id, setId] = useState<number | null>(() => Number(sessionStorage.getItem(KEY)) || null)
  const [run, setRun] = useState<SecretaryRun | null>(null)
  const [off, setOff] = useState<string[]>([]) // 체크를 뺀 제안
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const close = () => { sessionStorage.removeItem(KEY); setId(null); setRun(null); setOff([]); setErr('') }
  const running = id !== null && (run === null || run.status === 'running')

  useEffect(() => {
    if (id === null || !running) return
    let alive = true
    const t = setTimeout(() => {
      api.secretary(id).then((r) => { if (alive) { setRun(r); setErr('') } })
        .catch((e) => {
          if (!alive) return
          if (e instanceof ApiError && e.status === 404) close()
          else { setErr('진행을 읽지 못했어요. 다시 읽고 있어요'); setRun((r) => (r ? { ...r } : r)) }
        })
    }, run ? POLL_MS : 0)
    return () => { alive = false; clearTimeout(t) }
  }, [id, run, running])

  const start = async () => {
    if (!text.trim() || busy) return
    setBusy(true)
    setErr('')
    try {
      const { runId } = await api.runSecretary(text.trim())
      sessionStorage.setItem(KEY, String(runId))
      setRun(null)
      setOff([])
      setId(runId)
      setText('')
    } catch (e) {
      setErr(e instanceof ApiError && e.status === 409 ? '앞서 시킨 일을 아직 하고 있어요. 끝난 뒤 다시 시켜 주세요' : '시작하지 못했어요. 잠시 뒤 다시 눌러 주세요')
    } finally {
      setBusy(false)
    }
  }
  const save = async () => {
    if (!run || busy) return
    setBusy(true)
    setErr('')
    try {
      const { applied } = await api.applySecretary(run.runId, left.filter((c) => !off.includes(c.id)).map((c) => c.id))
      setRun({ ...run, applied })
      await refreshMeetings()
    } catch {
      setErr('저장하지 못했어요. 다시 눌러 주세요')
    } finally {
      setBusy(false)
    }
  }
  const nameOf = (mid: string) => run?.meetings[mid]?.title ?? meetings.find((m) => String(m.server?.id) === mid)?.title ?? (mid.startsWith('new') ? '새 회의' : `${mid}번 회의`)
  const left = run?.changes.filter((c) => !run.applied[c.id]) ?? []
  const picked = left.filter((c) => !off.includes(c.id)).length

  return (
    <section className="panel col" style={{ gap: 12 }} aria-label="회의 비서" aria-busy={running}>
      <div className="col" style={{ gap: 4 }}>
        <p className="label">회의 비서</p>
        {id === null && <p className="small muted">여러 회의에 흩어진 일을 모아 다음 회의를 제안해요. 저장은 확인한 뒤에 해요</p>}
      </div>
      {id === null ? (
        <>
          <form className="row wrap" style={{ gap: 8 }} onSubmit={(e) => { e.preventDefault(); void start() }}>
            <input className="input" style={{ flex: '1 1 260px', minWidth: 0 }} aria-label="비서에게 시킬 일" maxLength={500} value={text}
              placeholder="예: 안 끝난 일만 모아서 다음 회의 만들어 줘" onChange={(e) => setText(e.target.value)} />
            <button className="btn primary" style={{ height: 48, padding: '0 20px' }} disabled={!text.trim() || busy}>시키기</button>
          </form>
          <div className="row wrap" style={{ gap: 8 }}>
            {EXAMPLES.map((x) => <button key={x} className="btn" style={{ height: 'auto', minHeight: 36, fontSize: 13, whiteSpace: 'normal', textAlign: 'left' }} onClick={() => setText(x)}>{x}</button>)}
          </div>
        </>
      ) : (
        <>
          {run && <p style={{ fontSize: 16, fontWeight: 700 }}>{run.request}</p>}
          {running && <p style={{ fontSize: 15 }} role="status">{run?.steps.length ? secretaryStep(run.steps.at(-1)!, nameOf) : '회의 기록을 보고 있어요'}</p>}
          {run?.status === 'failed' && <p style={{ fontSize: 15 }} role="alert">끝내지 못했어요. 바뀐 것은 없어요. 다시 시켜 주세요</p>}
          {run?.status === 'done' && (
            <>
              {run.final && <p style={{ fontSize: 15 }}>{run.final}</p>}
              {!run.final && <p style={{ fontSize: 15 }} role="alert">{run.changes.length ? '끝까지 하지 못하고 멈췄어요. 빠진 것이 있을 수 있으니 확인해 주세요' : '무엇을 할지 정하지 못했어요. 조금 더 자세히 시켜 주세요'}</p>}
              {!run.changes.length && run.final && <p className="small muted">제안한 변경이 없어요</p>}
              {run.changes.map((c) => {
                const done = run.applied[c.id]
                const made = done?.result === 'saved' && c.do === 'create_meeting' ? meetings.find((m) => m.server?.id === done.meetingId) : undefined
                return (
                  <div key={c.id} className="row" style={{ gap: 10, paddingTop: 10, borderTop: '1px solid var(--line)', alignItems: 'flex-start' }}>
                    {!done && <input type="checkbox" id={`sc-${c.id}`} style={{ marginTop: 4, width: 18, height: 18, flex: 'none' }} checked={!off.includes(c.id)}
                      onChange={(e) => setOff((o) => (e.target.checked ? o.filter((x) => x !== c.id) : [...o, c.id]))} />}
                    <div className="col grow" style={{ gap: 4, minWidth: 0 }}>
                      <label htmlFor={`sc-${c.id}`}><Change c={c} where={nameOf} /></label>
                      {done && <p className="small" style={{ fontWeight: 700, color: done.result === 'saved' ? undefined : 'var(--accent-ink)' }}>{RESULT[done.result]}</p>}
                      {made && <button className="btn" style={{ height: 36, alignSelf: 'flex-start' }} onClick={() => nav(`/meetings/${made.id}`)}>회의 준비 열기</button>}
                    </div>
                  </div>
                )
              })}
            </>
          )}
          {run && run.steps.length > 0 && (
            <details>
              <summary className="small muted" style={{ cursor: 'pointer' }}>어떻게 찾았나요 · {run.steps.length}단계</summary>
              <ol style={{ margin: '6px 0 0', paddingLeft: 20 }}>{run.steps.map((s) => <li key={s.step} className="small muted">{secretaryStep(s, nameOf)}</li>)}</ol>
            </details>
          )}
          {!running && (
            <div className="row wrap" style={{ gap: 8 }}>
              {left.length > 0 && <button className="btn primary" style={{ padding: '0 18px' }} disabled={!picked || busy} onClick={() => void save()}>고른 {picked}개 저장하기</button>}
              <button className="btn" onClick={close}>{left.length ? '저장하지 않고 닫기' : '다른 일 시키기'}</button>
            </div>
          )}
        </>
      )}
      {err && <p className="small" role="alert" style={{ color: 'var(--accent-ink)' }}>{err}</p>}
    </section>
  )
}

function Change({ c, where }: { c: SecretaryChange; where: (mid: string) => string }) {
  const day = (d: string | null | undefined) => (d && /^\d{4}-\d\d-\d\d$/.test(d) ? shortDate(d) : d || '없음')
  const line = { fontSize: 15, overflowWrap: 'anywhere' } as const
  if (c.do === 'create_meeting') {
    return (
      <>
        <p style={line}><b>새 회의 · {c.title}</b> · {day(c.date)}{c.series && <span className="muted"> · {c.series}</span>}</p>
        <ol style={{ margin: '4px 0 0', paddingLeft: 20 }}>{c.agendas!.map((a) => <li key={a} style={line}>{a}</li>)}</ol>
      </>
    )
  }
  if (c.do === 'add_agenda') return <p style={line}><b>안건 넣기 · {c.title}</b><span className="muted"> · {where(c.meeting)}</span></p>
  if (c.do === 'add_todo') return <p style={line}><b>할 일 더하기 · {c.text}</b> · 담당 {c.owner ?? '없음'} · 기한 {day(c.due)}<span className="muted"> · {where(c.meeting)}</span></p>
  return (
    <p style={line}><b>할 일 고치기 · {c.text}</b>
      {c.owner && <> · 담당 {c.before!.owner ?? '없음'} → <b>{c.owner}</b></>}
      {c.due && <> · 기한 {day(c.before!.due)} → <b>{day(c.due)}</b></>}
      <span className="muted"> · {where(c.meeting)}</span>
    </p>
  )
}
