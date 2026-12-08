// A7 회의록 초안 만드는 중. 끝나면 회의록 작성 화면으로 자동으로 넘어간다.
import { useEffect, useState } from 'react'
import { buildDraft } from '../data/store'
import type { Meeting } from '../data/types'
import { IconCheck, IconDot, IconSpark } from '../components/ui'
import { minutesOf } from '../data/format'

const STEP_MS = 1300

export function Drafting({ m }: { m: Meeting }) {
  const [step, setStep] = useState(0)
  const decisions = m.live.decisions.filter((d) => !d.canceled).length
  const steps = [
    `발언 기록 정리 · ${minutesOf(m) ?? 1}분`,
    `안건별 결정 모으기 · 결정 ${decisions}개 · 할 일 ${m.live.todos.length}개`,
    '양식 섹션에 맞춰 초안 쓰는 중',
    '미정 안건 이야기를 주제별로 나누고, 문장마다 근거 발언 연결',
  ]
  const waiting = !!m.server && !m.server.settled // 서버 회의: 팀 서버가 마지막 보드를 보낼 때까지 기다린다
  useEffect(() => {
    if (step >= steps.length) {
      if (waiting) return
      buildDraft(m.id) // 상태가 draft 로 바뀌면 회의록 작성 화면이 뜬다
      return
    }
    const t = setTimeout(() => setStep(step + 1), STEP_MS)
    return () => clearTimeout(t)
  }, [step, steps.length, m.id, waiting])

  return (
    <div className="page">
      <div className="row wrap" style={{ alignItems: 'baseline', gap: 12, minHeight: 44 }}>
        <h1 className="title">{m.title}</h1>
        <p className="muted" style={{ fontSize: 14 }}>회의록 작성 · {m.templateName}</p>
      </div>
      <div className="grow panel row center" style={{ justifyContent: 'center', padding: '40px 24px' }}>
        <div className="col" style={{ width: '100%', maxWidth: 520, gap: 22 }}>
          <div className="row center" style={{ gap: 14 }}>
            <span style={{ color: 'var(--accent-strong)' }}><IconSpark size={32} /></span>
            <p style={{ fontSize: 22, fontWeight: 900 }}>AI가 회의록 초안을 만들고 있어요</p>
          </div>
          <div className="progress"><div style={{ width: `${Math.min(100, 10 + (step / steps.length) * 90)}%` }} /></div>
          <div className="col" style={{ gap: 12, fontSize: 15 }} aria-live="polite">
            {steps.map((s, i) => {
              const [head, ...tail] = s.split(' · ')
              const state = i < step ? 'done' : i === step ? 'now' : 'todo'
              return (
                <div key={i} className="row center" style={{ gap: 10 }}>
                  <span style={{ width: 16, display: 'inline-flex', color: state === 'now' ? 'var(--accent-ink)' : 'var(--sub)' }}>
                    {state === 'done' ? <IconCheck /> : <IconDot />}
                  </span>
                  <p style={state === 'now' ? { fontWeight: 700, color: 'var(--accent-ink)' } : state === 'todo' ? { color: 'var(--sub)' } : undefined}>
                    {head}{tail.length > 0 && <span className="muted"> · {tail.join(' · ')}</span>}
                  </p>
                </div>
              )
            })}
          </div>
          {waiting && step >= steps.length && (
            <p className="small muted" aria-live="polite">서버가 회의 마지막 정리를 끝내길 기다리는 중이에요{m.server?.error ? ` · ${m.server.error}` : ''}</p>
          )}
        </div>
      </div>
    </div>
  )
}
