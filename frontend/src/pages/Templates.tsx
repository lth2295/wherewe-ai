// D3~D7 회의록 양식. PDF를 올리면 AI가 섹션을 뽑고, 저장하면 회의록 초안에 자동으로 쓰인다.
// 지금은 PDF를 실제로 읽지 않는다: 파일 이름만 보고 가짜 섹션 4개를 낸다 (PDF가 아니면 읽기 실패).
import { useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { saveTemplate, useDB } from '../data/store'
import { IconAlert, IconDoc, IconUpload } from '../components/ui'

type Step = 'idle' | 'reading' | 'fail' | 'preview'
const FAKE_SECTIONS = ['회의 개요', '결정 사항', '할 일', '미완료 안건']
const BASIC = '회의 개요 · 결정 사항 · 할 일 · 미완료 안건'

function Sample({ sections }: { sections: string[] }) {
  const body: Record<string, string[]> = {
    '회의 개요': ['모바일 앱 리뉴얼 방향 중 온보딩과 푸시 알림 정책을 논의함'],
    '결정 사항': ['· 온보딩 단계를 5단계에서 3단계로 줄임', '· 야간(22~8시)에는 푸시를 보내지 않음'],
    '할 일': ['· 온보딩 화면 시안 정리 — 담당 디자인 · 기한 11/6', '· 푸시 발송 시간 설정 반영 — 담당 개발 · 기한 11/10'],
    '미완료 안건': ['· 앱 리뷰 대응: 사례를 모아 다음 회의에서 다시 논의'],
  }
  return (
    <div className="main doc" style={{ flex: '999 1 640px', padding: '24px 32px' }}>
      <div className="row center between" style={{ gap: 12, paddingBottom: 12, borderBottom: '1px solid var(--line-soft)' }}>
        <div><p style={{ fontSize: 18, fontWeight: 900 }}>앱 리뉴얼 기획 회의</p><p className="small muted">2026.10.30 · 52분</p></div>
        <span className="tag">예시</span>
      </div>
      {sections.map((s, i) => (
        <div key={s} className="sec">
          <h2>{i + 1}. {s}</h2>
          {(body[s] ?? ['(이 칸은 회의 내용에 맞춰 AI가 채워요)']).map((t) => <p key={t}>{t}</p>)}
        </div>
      ))}
    </div>
  )
}

function SectionList({ title, sections, hot }: { title: string; sections: string[]; hot?: boolean }) {
  return (
    <div className="side panel soft col" style={{ flex: '1 1 240px', gap: 8 }}>
      <p className="small" style={{ fontWeight: 700, color: hot ? 'var(--accent-ink)' : 'var(--sub)' }}>{title}</p>
      {sections.map((s, i) => <p key={s} style={{ fontSize: 15, padding: '10px 12px', background: 'var(--white)', borderRadius: 8 }}>{i + 1}. {s}</p>)}
    </div>
  )
}

export function Templates() {
  const nav = useNavigate()
  const { template } = useDB()
  const [step, setStep] = useState<Step>('idle')
  const [file, setFile] = useState<{ name: string; pages: number } | null>(null)
  const [progress, setProgress] = useState(0)
  const input = useRef<HTMLInputElement>(null)
  const timer = useRef<number | undefined>(undefined)

  const choose = () => input.current?.click()
  const onFile = (f: File | undefined) => {
    if (!f) return
    setFile({ name: f.name, pages: Math.max(1, Math.round(f.size / 60000)) })
    setStep('reading')
    setProgress(10)
    let p = 10
    window.clearInterval(timer.current)
    timer.current = window.setInterval(() => {
      p += 15
      setProgress(Math.min(p, 95))
      if (p >= 100) {
        window.clearInterval(timer.current)
        setStep(/\.pdf$/i.test(f.name) ? 'preview' : 'fail')
      }
    }, 350)
  }
  const cancel = () => { window.clearInterval(timer.current); setStep('idle') }
  const save = () => {
    if (!file) return
    const name = file.name.replace(/\.pdf$/i, '').replace(/[_-]?회의록\s*양식$/, '').replace(/_/g, ' ').trim()
    saveTemplate({ name: `${name || '사내'} 회의록 양식`, fileName: file.name, sections: FAKE_SECTIONS })
    setStep('idle')
  }

  const crumbs = (extra?: string) => (
    <p style={{ fontSize: 14, fontWeight: 700, color: 'var(--sub)' }}>
      <button onClick={() => nav('/')} style={{ border: 'none', background: 'none', padding: 0, font: 'inherit', color: 'inherit' }}>홈</button> ›{extra}
    </p>
  )
  const picker = <input ref={input} type="file" accept="application/pdf,.pdf" hidden onChange={(e) => { onFile(e.target.files?.[0]); e.target.value = '' }} />
  const current = (
    <div className="side panel soft col" style={{ gap: 10, padding: 20 }}>
      <p className="small" style={{ fontWeight: 700, color: 'var(--sub)' }}>지금 쓰는 양식 · {template ? template.name : '기본 양식'}</p>
      <p style={{ fontSize: 15, lineHeight: 1.7 }}>{template ? template.sections.join(' · ') : BASIC}</p>
    </div>
  )

  // D6 미리보기
  if (step === 'preview' && file) {
    return (
      <div className="page gap16">
        {picker}
        <div className="row wrap center between" style={{ gap: 12, minHeight: 44 }}>
          <div className="row wrap" style={{ alignItems: 'baseline', gap: 12 }}>
            {crumbs(' 회의록 양식 ›')}
            <h1 className="title">미리보기</h1>
            <p className="small muted">{file.name}</p>
          </div>
          <div className="row" style={{ gap: 8 }}>
            <button className="btn" onClick={choose}>다른 PDF 올리기</button>
            <button className="btn primary" style={{ padding: '0 20px' }} onClick={save}>저장</button>
          </div>
        </div>
        <div className="split">
          <SectionList title={`AI가 읽은 섹션 ${FAKE_SECTIONS.length}개`} sections={FAKE_SECTIONS} hot />
          <Sample sections={FAKE_SECTIONS} />
        </div>
      </div>
    )
  }

  // D7 사내 양식 등록됨
  if (step === 'idle' && template) {
    return (
      <div className="page gap16">
        {picker}
        <div className="row wrap center between" style={{ gap: 12, minHeight: 44 }}>
          <div className="row wrap" style={{ alignItems: 'baseline', gap: 12 }}>
            {crumbs()}
            <h1 className="title">회의록 양식</h1>
            <p style={{ fontSize: 15, fontWeight: 700 }}>{template.name}</p>
            <p className="small muted">{template.fileName}</p>
          </div>
          <button className="btn outline" style={{ fontSize: 14 }} onClick={choose}>다른 PDF로 교체</button>
        </div>
        <div className="split">
          <SectionList title={`섹션 ${template.sections.length}개`} sections={template.sections} />
          <Sample sections={template.sections} />
        </div>
      </div>
    )
  }

  // D3 등록 전 · D4 읽는 중 · D5 읽기 실패
  return (
    <div className="page gap16">
      {picker}
      <div className="row wrap" style={{ alignItems: 'baseline', gap: 12, minHeight: 44 }}>
        {crumbs()}
        <h1 className="title">회의록 양식</h1>
      </div>
      <div className="split">
        {step === 'reading' && file ? (
          <div className="main panel col center" style={{ justifyContent: 'center', gap: 18, padding: '32px 24px', textAlign: 'center' }}>
            <span style={{ color: 'var(--accent-strong)' }}><IconDoc size={40} /></span>
            <p style={{ fontSize: 20, fontWeight: 700 }}>AI가 PDF에서 섹션을 읽고 있어요</p>
            <p className="row center muted" style={{ gap: 8, fontSize: 14, padding: '8px 14px', background: 'var(--bg-soft)', borderRadius: 8 }}>
              <IconDoc />{file.name} · {file.pages}쪽
            </p>
            <div className="progress" style={{ width: '100%', maxWidth: 360 }}><div style={{ width: `${progress}%` }} /></div>
            <button className="btn" onClick={cancel}>취소</button>
          </div>
        ) : step === 'fail' ? (
          <div className="main col center" style={{ justifyContent: 'center', gap: 14, padding: '32px 24px', textAlign: 'center', background: 'var(--accent-bg)', border: '2px dashed var(--accent)', borderRadius: 12 }}>
            <span style={{ color: 'var(--accent-ink)' }}><IconAlert /></span>
            <p style={{ fontSize: 20, fontWeight: 700, color: 'var(--accent-ink)' }}>섹션을 찾지 못했어요. 다른 PDF를 올려주세요</p>
            <button className="btn primary lg" onClick={choose}>다른 PDF 올리기</button>
          </div>
        ) : (
          <div className="main col center" style={{ justifyContent: 'center', gap: 14, padding: '32px 24px', textAlign: 'center', border: '2px dashed var(--dash)', borderRadius: 12 }}
            onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); onFile(e.dataTransfer.files[0]) }}>
            <span className="muted"><IconUpload /></span>
            <p style={{ fontSize: 20, fontWeight: 700 }}>사내 회의록 양식을 PDF로 올려주세요</p>
            <button className="btn primary lg" onClick={choose}>PDF 올리기</button>
          </div>
        )}
        {current}
      </div>
    </div>
  )
}
