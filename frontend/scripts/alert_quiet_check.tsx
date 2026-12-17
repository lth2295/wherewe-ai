// [도움 안 됨] 반영의 화면 쪽 확인 (12-17, wherewe/docs/ALERT_FEEDBACK.md). 서버·모델 없음 (0원).
// 진짜 alertsToNotices·Notices 를 브라우저에서 그려, 서버가 quiet 로 준 알림이 회의 중 카드에 안 나오고 안내 줄만 나오는지 본다.
// 사용: 화면 개발 서버(5175)를 켠 뒤 playwright-core 를 설치한 폴더에서 CHROME=<chrome 경로> node alert_quiet_check.mjs
import { createElement } from 'react'
import { createRoot } from 'react-dom/client'
import { flushSync } from 'react-dom'
import { Notices } from '../src/components/Notices'
import { alertsToNotices } from '../src/data/server'
import { setRole } from '../src/data/store'
import type { ServerAlert } from '../src/data/api'
import type { Meeting } from '../src/data/types'

export function run() {
  const m = { id: 'm-check', utterances: [1, 2, 3, 4].map((seq) => ({ seq, at: '10:00', text: `발언 ${seq}`, ms: seq * 1000 })),
    startedAt: Date.now() } as unknown as Meeting
  const al = (id: number, kind: string, text: string, quiet = false): ServerAlert =>
    ({ id, kind, text, evidenceSeqs: [id], atSeq: id, createdAt: new Date().toISOString(), quiet })
  const alerts = [al(1, 'missing_owner_or_due', '첫 담당 없음'), al(2, 'missing_owner_or_due', '둘째 담당 없음'),
    al(3, 'missing_owner_or_due', '조용한 기한 없음', true), al(4, 'conflict', '지난 결정과 달라 보여요 (장소)')]
  const notices = alertsToNotices(m, alerts)
  const out: Record<string, unknown> = { quietNotices: notices.filter((n) => n.quiet).map((n) => n.text) }
  for (const r of ['host', 'guest'] as const) {
    setRole(r)
    const el = document.createElement('div')
    document.body.appendChild(el)
    flushSync(() => createRoot(el).render(createElement(Notices, { m, notices })))
    const t = el.textContent ?? ''
    out[r] = { cards: ['첫 담당 없음', '둘째 담당 없음', '조용한 기한 없음', '지난 결정과 달라 보여요 (장소)'].filter((x) => t.includes(x)),
      note: (t.match(/조용히 둔 알림 \d+개/) ?? [null])[0] }
  }
  return out
}
