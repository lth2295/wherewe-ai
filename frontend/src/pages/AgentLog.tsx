// E1 AI가 한 일 보기 (시연·평가용). 서비스 사용자용 화면이 아니다.
// ② 마무리 확인의 도구 호출 순서와, ① 회의 중 도우미가 후보마다 알림 / 보류 / 안 함을 정한 이유를 보여 준다.
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import type { Meeting } from '../data/types'
import { api, type AssistantDecision, type RunDetail, type RunSummary, type ServerAlert } from '../data/api'
import { atOf, minutesOf } from '../data/format'
import { CAP, TRIGGER, decisionCounts, seconds, stepText, stopText } from '../data/agentlog'

interface Loaded { runs: RunSummary[]; review: RunDetail | null; decisions: AssistantDecision[]; alerts: ServerAlert[] }

async function fetchLog(sid: number): Promise<Loaded> {
  const [{ runs }, { decisions }, { alerts }] = await Promise.all([api.runs(sid), api.decisions(sid), api.alerts(sid)])
  const last = [...runs].reverse().find((r) => r.kind === 'review')
  const review = last ? await api.run(last.id) : null
  return { runs, review, decisions, alerts }
}

const PILL: Record<AssistantDecision['decision'], string> = { 알림: 'pill hot', 보류: 'pill dark', '안 함': 'pill grey' }

export function AgentLog({ m }: { m: Meeting }) {
  const nav = useNavigate()
  const sid = m.server?.id ?? null
  const [data, setData] = useState<Loaded | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(sid != null)
  const [round, setRound] = useState(0) // [다시 읽기]를 누를 때마다 1씩

  useEffect(() => {
    if (sid == null) return
    let alive = true
    fetchLog(sid)
      .then((d) => { if (alive) { setData(d); setError(null) } })
      .catch((e: unknown) => { if (alive) setError(e instanceof Error ? e.message : String(e)) })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [sid, round])
  const reload = () => { setLoading(true); setRound((n) => n + 1) }

  const [, mm, dd] = m.date.split('-')
  const mins = minutesOf(m)
  const at = (seq: number | null) => (seq == null ? '-' : atOf(m, seq) || `${seq}번 줄`)

  return (
    <div className="page">
      <div className="row wrap center between" style={{ gap: 12 }}>
        <div className="row wrap" style={{ alignItems: 'baseline', gap: 12 }}>
          <h1 className="title">AI가 한 일</h1>
          <p className="muted" style={{ fontSize: 14 }}>{m.title} · {mm}/{dd}{mins ? ` · ${mins}분` : ''}</p>
          <span className="pill grey">시연·평가용</span>
        </div>
        <div className="row" style={{ gap: 8 }}>
          {sid != null && <button className="btn" onClick={reload} disabled={loading}>{loading ? '읽는 중…' : '다시 읽기'}</button>}
          <button className="btn" onClick={() => nav(`/meetings/${m.id}`)}>회의록으로 돌아가기</button>
        </div>
      </div>
      <p className="small muted">
        서비스를 쓰는 사람을 위한 화면이 아니에요. 시연할 때 AI가 무엇을 어떤 순서로 했는지 보여 주고, 평가 숫자를 읽을 때 써요.
        발언 원문은 싣지 않고 시각으로만 가리켜요.
      </p>

      {sid == null ? (
        <div className="empty"><p>서버로 진행한 회의만 AI 실행 기록이 있어요</p><p className="small muted">데모 대본으로 서버 없이 진행한 회의는 기록이 남지 않아요</p></div>
      ) : error ? (
        <div className="empty"><p role="alert">기록을 읽지 못했어요</p><p className="small muted">{error}</p></div>
      ) : !data ? (
        <div className="empty bare"><p className="muted">기록을 읽는 중이에요…</p></div>
      ) : (
        <>
          <Review review={data.review} summary={data.runs.filter((r) => r.kind === 'review').at(-1) ?? null} />
          <Assistant runs={data.runs.filter((r) => r.kind.startsWith('assistant'))} decisions={data.decisions} alerts={data.alerts} at={at} />
        </>
      )}
    </div>
  )
}

function Review({ review, summary }: { review: RunDetail | null; summary: RunSummary | null }) {
  return (
    <section className="panel col" style={{ gap: 12 }} aria-label="② 회의 마무리 확인">
      <div className="row wrap center" style={{ gap: 10 }}>
        <h2 style={{ fontSize: 18 }}>② 회의 마무리 확인</h2>
        <p className="small muted">이번 실행의 도구 호출 순서 · 순서가 고정된 파이프라인이에요</p>
      </div>
      {!review || !summary ? (
        <p className="muted">아직 ② 를 돌린 기록이 없어요. 회의를 마무리하면 돌아요</p>
      ) : (
        <>
          <ol className="col" style={{ gap: 8, margin: 0, paddingLeft: 0, listStyle: 'none' }}>
            {review.toolCalls.map((c) => (
              <li key={c.step} className="row" style={{ gap: 12, alignItems: 'baseline' }}>
                <span className="pill grey" style={{ minWidth: 28, textAlign: 'center' }}>{c.step}</span>
                <code style={{ fontSize: 13, fontWeight: 700, minWidth: 170 }}>{c.tool}</code>
                <span style={{ fontSize: 15, color: c.error ? 'var(--accent-ink)' : undefined }}>{stepText(c)}</span>
              </li>
            ))}
          </ol>
          <div className="row wrap" style={{ gap: 24, paddingTop: 8, borderTop: '1px solid var(--line-soft)' }}>
            <Stat k="도구 호출" v={`${summary.toolCalls}번 (상한 ${CAP.review}번)`} />
            <Stat k="모델 호출" v={`${summary.llmCalls}번`} />
            <Stat k="걸린 시간" v={seconds(summary) == null ? '-' : `${seconds(summary)}초`} />
            <Stat k="끝난 이유" v={stopText(summary)} />
          </div>
        </>
      )}
    </section>
  )
}

function Assistant({ runs, decisions, alerts, at }: { runs: RunSummary[]; decisions: AssistantDecision[]; alerts: ServerAlert[]; at: (s: number | null) => string }) {
  const c = decisionCounts(decisions)
  const flagged = alerts.filter((a) => (a.notHelpful ?? 0) > 0).length // [도움 안 됨]을 한 사람이라도 누른 알림
  const quiet = alerts.filter((a) => a.quiet).length // 진행자가 같은 종류 둘을 누른 뒤 카드로 안 띄운 알림
  const mode = runs.some((r) => r.kind === 'assistant_agent') ? '에이전트 방식 (도구를 스스로 골라 씀)' : '고정 순서 방식'
  const llm = runs.reduce((n, r) => n + r.llmCalls, 0)
  return (
    <section className="panel col" style={{ gap: 12 }} aria-label="① 회의 중 진행 도우미">
      <div className="row wrap center" style={{ gap: 10 }}>
        <h2 style={{ fontSize: 18 }}>① 회의 중 진행 도우미</h2>
        <p className="small muted">알릴지 말지 정한 기록{runs.length ? ` · ${mode} · 실행 ${runs.length}번 · 모델 호출 ${llm}번 · 후보마다 도구 상한 ${CAP.assistant}번` : ''}</p>
      </div>
      {decisions.length === 0 ? (
        <p className="muted">판단 기록이 없어요. 회의 중 도우미가 꺼져 있었거나, 판단할 결정·할 일이 없었어요</p>
      ) : (
        <div className="table" role="table" aria-label="① 판단 기록">
          <div className="tr th" role="row" style={{ gridTemplateColumns: '72px minmax(0, 1.2fr) 72px minmax(0, 1.6fr)' }}>
            <span>시각</span><span>계기</span><span>판단</span><span>이유</span>
          </div>
          {decisions.map((d) => (
            <div key={d.id} className="tr" role="row" style={{ gridTemplateColumns: '72px minmax(0, 1.2fr) 72px minmax(0, 1.6fr)', padding: '12px 20px' }}>
              <span className="small" style={{ fontWeight: 700 }}>{at(d.atSeq)}</span>
              <span className="small">{TRIGGER[d.itemType]}{d.itemText ? ` "${d.itemText}"` : ''}</span>
              <span><span className={PILL[d.decision]}>{d.decision}</span></span>
              <span className="small">
                {d.reason || '-'}
                {d.final && <span className="tag">회의가 끝난 뒤</span>}
                {d.modelError && <span className="tag">모델 오류</span>}
              </span>
            </div>
          ))}
        </div>
      )}
      <div className="row wrap" style={{ gap: 24 }}>
        <Stat k="알림" v={String(c['알림'])} />
        <Stat k="보류" v={String(c['보류'])} />
        <Stat k="안 함" v={String(c['안 함'])} />
        <Stat k="도움 안 됨이 눌린 알림" v={alerts.length ? `${flagged}개 / 알림 ${alerts.length}개` : '-'} />
        {quiet > 0 && <Stat k="조용히 둔 알림" v={`${quiet}개 (확인 목록으로만)`} />}
      </div>
      <p className="small muted">"안 함"과 "보류"는 회의 화면에는 보이지 않는 판단이에요. 너무 자주 끼어드는지, 놓치는지를 이 기록으로 재요. 진행자가 [도움 안 됨]을 누른 알림은 확인 목록에 다시 올리지 않고, 같은 종류 둘을 누르면 그 뒤 그 종류는 확인 목록으로만 보내요</p>
    </section>
  )
}

function Stat({ k, v }: { k: string; v: string }) {
  return (
    <div className="col" style={{ gap: 2 }}>
      <span className="tiny muted" style={{ fontWeight: 700 }}>{k}</span>
      <span style={{ fontSize: 16, fontWeight: 700 }}>{v}</span>
    </div>
  )
}
