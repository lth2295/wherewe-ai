// alert_quiet_check.tsx 를 화면 개발 서버에서 불러 돌린다 (wherewe/docs/ALERT_FEEDBACK.md, 0원).
// 기대: 진행자는 카드 셋(조용한 알림 빼고)과 "조용히 둔 알림 1개", 참석자는 충돌 카드 하나와 안내 줄 없음(챙길 것은 진행자에게만).
import { chromium } from 'playwright-core'
const b = await chromium.launch({ executablePath: process.env.CHROME })
const p = await b.newPage()
const errors = []
p.on('pageerror', (e) => errors.push(String(e)))
await p.goto('http://localhost:5175/src/data/types.ts')   // 앱을 띄우지 않는 문서 (같은 출처에서 모듈만 불러온다)
const r = await p.evaluate(async () => {
  const { default: RefreshRuntime } = await import('/@react-refresh')   // 개발 서버의 React 모듈은 이 준비가 있어야 불린다 (index.html 이 하는 일)
  RefreshRuntime.injectIntoGlobalHook(window)
  Object.assign(window, { $RefreshReg$: () => {}, $RefreshSig$: () => (t) => t, __vite_plugin_react_preamble_installed__: true })
  return (await import('/scripts/alert_quiet_check.tsx')).run()
})
console.log(JSON.stringify({ ...r, errors }, null, 1))
await b.close()
