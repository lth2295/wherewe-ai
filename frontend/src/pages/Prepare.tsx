// A4 회의 준비. 새 회의(/meetings/new)와 아직 시작 안 한 회의가 같이 쓴다.
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { createMeeting, saveAgendas, seriesNames, startMeeting, useDB } from '../data/store'
import type { Meeting, InputMode } from '../data/types'
import { IconClose, IconMic } from '../components/ui'

type Mic = 'idle' | 'asking' | 'ok' | 'quiet' | 'denied'

function useMicLevel() {
  const [state, setState] = useState<Mic>('idle')
  const [level, setLevel] = useState(0)
  const stop = useRef<() => void>(() => {})
  useEffect(() => () => stop.current(), [])
  const check = async () => {
    setState('asking')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const ctx = new AudioContext()
      const an = ctx.createAnalyser()
      an.fftSize = 512
      ctx.createMediaStreamSource(stream).connect(an)
      const buf = new Uint8Array(an.fftSize)
      let peak = 0
      const timer = setInterval(() => {
        an.getByteTimeDomainData(buf)
        let sum = 0
        for (const v of buf) sum += ((v - 128) / 128) ** 2
        const lv = Math.min(1, Math.sqrt(sum / buf.length) * 6)
        peak = Math.max(peak * 0.97, lv)
        setLevel(lv)
        setState(peak > 0.12 ? 'ok' : 'quiet')
      }, 120)
      stop.current = () => { clearInterval(timer); stream.getTracks().forEach((t) => t.stop()); ctx.close() }
    } catch {
      setState('denied')
    }
  }
  return { state, level, check }
}

const MIC_TEXT: Record<Mic, string> = {
  idle: '시작 전에 마이크를 확인해 주세요',
  asking: '마이크 사용을 허용해 주세요',
  ok: '소리가 들려요. 회의를 시작할 수 있어요',
  quiet: '소리가 들리지 않아요. 말을 해 보세요',
  denied: '마이크를 쓸 수 없어요. 브라우저 설정에서 허용해 주세요',
}

export function Prepare({ m }: { m?: Meeting }) {
  const nav = useNavigate()
  const { user, meetings } = useDB()
  const [title, setTitle] = useState(m?.title ?? '')
  const [series, setSeries] = useState(m?.series ?? '')
  const known = seriesNames(meetings)
  const [agendas, setAgendas] = useState(m?.agendas.map((a) => ({ ...a })) ?? [{ id: 'n0', title: '' }])
  const [err, setErr] = useState('')
  const [input, setInput] = useState<InputMode>(m?.input ?? 'live')
  const mic = useMicLevel()

  const set = (i: number, t: string) => setAgendas(agendas.map((a, j) => (j === i ? { ...a, title: t } : a)))
  const start = () => {
    const list = agendas.map((a) => ({ ...a, title: a.title.trim() })).filter((a) => a.title)
    if (!title.trim()) return setErr('회의 이름을 넣어 주세요')
    if (!list.length) return setErr('안건을 하나 이상 넣어 주세요')
    let id = m?.id
    if (id) saveAgendas(id, title.trim(), list, series.trim(), input)
    else id = createMeeting(title.trim(), list.map((a) => a.title), user?.name ?? '나', series.trim(), input)
    startMeeting(id)
    nav(`/meetings/${id}`, { replace: true })
  }

  return (
    <div className="page gap16">
      <div className="row wrap center between" style={{ gap: 12 }}>
        <div className="row" style={{ alignItems: 'baseline', gap: 14 }}>
          <button className="brand" onClick={() => nav('/')} style={{ border: 'none', background: 'none', padding: 0 }}>WhereWe</button>
          <p style={{ fontSize: 17, fontWeight: 700, color: 'var(--sub)' }}>회의 준비</p>
        </div>
        <div className="row wrap center" style={{ gap: 12 }}>
          {err ? <p className="small" style={{ color: 'var(--accent-ink)', fontSize: 14 }} role="alert">{err}</p>
            : <p className="muted" style={{ fontSize: 14 }}>시작하면 안건을 바꿀 수 없어요</p>}
          <button className="btn primary lg" style={{ padding: '0 20px' }} onClick={start}><IconMic size={20} />회의 시작</button>
        </div>
      </div>
      <div className="split">
        <div className="main panel col" style={{ gap: 16, padding: '20px 24px' }}>
          <label className="field" style={{ color: 'var(--sub)' }}>회의 이름
            <input className="input thin" style={{ fontSize: 17 }} value={title} placeholder="예: 앱 리뉴얼 기획 회의"
              onChange={(e) => setTitle(e.target.value)} />
          </label>
          <label className="field" style={{ color: 'var(--sub)' }}>이어지는 모임 · 선택
            <input className="input thin" style={{ fontSize: 16 }} value={series} list="series-names" placeholder="예: 앱 리뉴얼 주간 회의"
              onChange={(e) => setSeries(e.target.value)} />
            <span className="small muted">같은 모임의 앞 회의에서 정한 할 일을 이번 회의가 끝난 뒤 이어서 확인해요</span>
          </label>
          <datalist id="series-names">{known.map((s) => <option key={s} value={s} />)}</datalist>
          <div className="grow col" style={{ gap: 8 }}>
            <p className="label">안건 · 1개 이상 · 순서대로 진행</p>
            {agendas.map((a, i) => (
              <div key={a.id} className="row center" style={{ gap: 12, height: 52, padding: '0 14px', border: '1px solid var(--line)', borderRadius: 10 }}>
                <p style={{ fontSize: 15, fontWeight: 700, color: 'var(--sub)', width: 18 }}>{i + 1}</p>
                <input aria-label={`안건 ${i + 1}`} value={a.title} placeholder="안건 이름" onChange={(e) => set(i, e.target.value)}
                  style={{ flex: 1, fontSize: 16, border: 'none', outline: 'none', background: 'transparent' }} />
                <button aria-label={`안건 ${i + 1} 빼기`} onClick={() => setAgendas(agendas.filter((_, j) => j !== i))}
                  style={{ border: 'none', background: 'none', color: 'var(--sub)', display: 'inline-flex' }}><IconClose /></button>
              </div>
            ))}
            <button className="btn dashed lg" style={{ fontSize: 15 }}
              onClick={() => setAgendas([...agendas, { id: `n${Date.now()}`, title: '' }])}>+ 안건 추가</button>
          </div>
        </div>
        <div className="side col" style={{ gap: 16 }}>
          <div className="panel col" style={{ gap: 10, padding: 20 }} role="radiogroup" aria-label="진행 방식">
            <p className="label">진행 방식</p>
            {([['live', '실제 회의', '발언을 직접 넣거나 마이크로 받아요'], ['script', '데모 대본', '준비된 가짜 회의를 2.5초에 한 줄씩 틀어 줘요']] as const).map(([v, name, desc]) => (
              <label key={v} className="row" style={{ gap: 10, alignItems: 'flex-start', cursor: 'pointer' }}>
                <input type="radio" name="input" checked={input === v} onChange={() => setInput(v)} style={{ marginTop: 4 }} />
                <span className="col" style={{ gap: 2 }}>
                  <span style={{ fontSize: 15, fontWeight: 700 }}>{name}</span>
                  <span className="small muted">{desc}</span>
                </span>
              </label>
            ))}
          </div>
          <div className="panel grow col" style={{ gap: 12, padding: 20 }}>
            <p className="label">마이크 확인</p>
            <div className="row center" style={{ gap: 12 }}>
              <IconMic size={26} />
              <div className="grow" style={{ display: 'grid', gridTemplateColumns: 'repeat(10, minmax(0, 1fr))', gap: 4 }}>
                {Array.from({ length: 10 }, (_, i) => (
                  <div key={i} style={{ height: 10, borderRadius: 3, background: i < Math.round(mic.level * 10) ? 'var(--ink)' : 'var(--line-soft)' }} />
                ))}
              </div>
            </div>
            <p style={{ fontSize: 15, fontWeight: 700 }}>{MIC_TEXT[mic.state]}</p>
            {(mic.state === 'idle' || mic.state === 'denied') && (
              <button className="btn" style={{ alignSelf: 'flex-start' }} onClick={mic.check}>마이크 확인</button>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
