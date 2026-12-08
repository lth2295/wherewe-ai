// 브라우저 음성 인식 (Web Speech API). Chrome·Edge 에 있고, 소리는 브라우저 회사(Chrome 은 Google) 서버로 가서 글로 바뀐다.
// 그래서 켜기 전에 사용자에게 알리고 동의를 받는다 (pages/HostRoom.tsx). 끝난 문장(final)만 발언 한 줄로 넘긴다.
import { useEffect, useRef, useState } from 'react'

// 표준 타입 정의에 없어서 쓰는 만큼만 적는다
interface RecResult { isFinal: boolean; 0: { transcript: string } }
interface RecEvent { resultIndex: number; results: ArrayLike<RecResult> }
interface Recognition {
  lang: string
  continuous: boolean
  interimResults: boolean
  onresult: ((e: RecEvent) => void) | null
  onerror: ((e: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
}
type RecCtor = new () => Recognition

function ctor(): RecCtor | null {
  const w = window as unknown as { SpeechRecognition?: RecCtor; webkitSpeechRecognition?: RecCtor }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null
}

export const speechSupported = () => ctor() !== null

const ERRORS: Record<string, string> = {
  'not-allowed': '마이크 권한이 없어요. 주소창의 마이크 설정을 확인해 주세요',
  'service-not-allowed': '이 브라우저에서는 음성 인식을 쓸 수 없어요',
  'audio-capture': '마이크를 찾지 못했어요',
  network: '음성 인식 서버에 연결하지 못했어요',
}

// on: 켜져 있는지, interim: 아직 끝나지 않은 문장, error: 마지막 오류. onFinal 은 끝난 문장마다 부른다.
export function useSpeech(onFinal: (text: string) => void) {
  const [on, setOn] = useState(false)
  const [interim, setInterim] = useState('')
  const [error, setError] = useState('')
  const rec = useRef<Recognition | null>(null)
  const want = useRef(false)          // 사용자가 켜 둔 상태. 브라우저가 조용하면 스스로 끄므로 다시 켠다
  const final = useRef(onFinal)
  useEffect(() => { final.current = onFinal }, [onFinal])

  const stop = () => {
    want.current = false
    rec.current?.stop()
    rec.current = null
    setOn(false)
    setInterim('')
  }

  const start = () => {
    const C = ctor()
    if (!C) return setError('이 브라우저는 음성 인식을 지원하지 않아요 (Chrome 에서 돼요)')
    const r = new C()
    r.lang = 'ko-KR'
    r.continuous = true
    r.interimResults = true
    r.onresult = (e) => {
      let wait = ''
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i]
        const text = res[0].transcript.trim()
        if (res.isFinal) { if (text) final.current(text) } else wait += text
      }
      setInterim(wait)
    }
    r.onerror = (e) => {
      if (e.error === 'no-speech' || e.error === 'aborted') return
      setError(ERRORS[e.error] ?? `음성 인식 오류 (${e.error})`)
      if (e.error === 'not-allowed' || e.error === 'service-not-allowed' || e.error === 'audio-capture') want.current = false
    }
    r.onend = () => {
      if (want.current && rec.current === r) {
        try { r.start() } catch { stop() }
      } else setOn(false)
    }
    want.current = true
    rec.current = r
    setError('')
    try {
      r.start()
      setOn(true)
    } catch {
      stop()
      setError('음성 인식을 시작하지 못했어요')
    }
  }

  useEffect(() => () => { want.current = false; rec.current?.stop() }, [])
  return { on, interim, error, start, stop }
}
