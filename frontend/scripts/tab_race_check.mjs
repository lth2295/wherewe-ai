// 탭 간 저장 경합 확인 (12-15, E2E 9회째에서 찾음, wherewe/docs/LIVE_SCAN_WAIT.md 7절).
// 다른 탭이 방금 저장한 값을 이 탭이 아직 못 들은 때 이 탭이 저장하면 다른 탭의 값이 사라지는가. 고친 뒤 기대: kept true
// 사용: 화면 개발 서버(5175)를 켠 뒤, playwright-core 를 설치한 폴더에서 CHROME=<chrome 경로> node tab_race_check.mjs
import { chromium } from 'playwright-core'
const b = await chromium.launch({ executablePath: process.env.CHROME })
const p = await b.newPage()
await p.goto('http://localhost:5175/login')
const r = await p.evaluate(async () => {
  const s = await import('/src/data/store.ts')
  s.update((db) => { db.chats['race'] = [] })                  // 저장소 키를 만든다
  const key = Object.keys(localStorage).find((k) => localStorage.getItem(k)?.includes('"race"'))
  const other = JSON.parse(localStorage.getItem(key))           // 다른 탭이 쓴 것처럼: 저장소에만 쓰고 이 탭 사본은 그대로
  other.chats['race'] = [{ id: 'q1', question: '다른 탭', status: 'answered' }]
  localStorage.setItem(key, JSON.stringify(other))              // 같은 탭의 setItem 은 storage 이벤트가 안 온다 = 아직 못 들음
  s.update((db) => { db.chats['host'] = [] })                   // 이 탭(진행자)이 낡은 사본으로 저장
  const after = JSON.parse(localStorage.getItem(key))
  return { key, kept: (after.chats['race'] ?? []).length === 1, host: 'host' in after.chats }
})
console.log(JSON.stringify(r))
await b.close()
