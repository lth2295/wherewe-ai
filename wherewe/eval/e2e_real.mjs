// S5 진짜 모델로 처음부터 끝까지 (wherewe/docs/E2E_REAL.md 의 대본·순서).
// 준비: 아무 폴더에서 npm i playwright-core@1.49.1 뒤 그 폴더로 이 파일을 복사해 돌린다 (Chrome 을 그대로 씀).
// 사용: WEB=http://localhost:5175 API=http://127.0.0.1:8002 GAP_MS=4000 node e2e_real.mjs <결과 폴더> <모임 이름>
// Chrome 경로: CHROME (없으면 macOS 기본 위치). Linux 는 playwright 가 받은 chromium 의 chrome-linux64/chrome 도 된다
// 대본 파일: SCRIPT=<json> 이면 그 회의들을 차례로 돈다 (wherewe/data/real/*.json 모양, docs/REAL_MEETING.md). 없으면 아래 해커톤 대본 두 회의
// 늦은 반영(LATE_TEAM_FINISH.md): LATE_WAIT=<초> 면 회의록 화면에서 늦은 반영 안내를 그만큼 기다린 뒤 확인 목록·확정으로 간다
// 캡처용(9절): VW=1440 VH=900 FRAMES=1 을 더하면 보이는 부분 캡처와 진행자 탭 2초 간격 그림(frames_m<n>/)을 남긴다
import { chromium } from 'playwright-core'
import fs from 'node:fs'

const B = process.env.WEB ?? 'http://localhost:5175'
const A = process.env.API ?? 'http://127.0.0.1:8002'
const OUT = process.argv[2]
const SERIES = process.argv[3] ?? '사내 해커톤 준비'
const GAP = Number(process.env.GAP_MS ?? 4000)
fs.mkdirSync(OUT, { recursive: true })
const log = (...a) => { const s = a.map((x) => (typeof x === 'string' ? x : JSON.stringify(x))).join(' '); console.log(s); fs.appendFileSync(OUT + '/log.txt', s + '\n') }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

const M1 = {
  title: '해커톤 준비 1차', agendas: ['일정과 장소', '심사 방식'],
  lines: [
    [0, '지수: 오늘은 해커톤 일정이랑 장소부터 정할게요.'], [0, '민지: 12월 셋째 주 금요일이 다들 일정이 비어요.'],
    [0, '지수: 그럼 해커톤은 12월 19일 금요일에 해요.'], [0, '준호: 좋아요.'],
    [0, '민지: 장소는 3층 대회의실이 서른 명까지 들어가요.'], [0, '지수: 그럼 장소는 3층 대회의실로 할게요.'], [0, '준호: 네.'],
    [1, '지수: 다음은 심사 방식이요.'], [1, '준호: 참가자 투표만 하면 인기투표가 될 수 있어요.'],
    [1, '민지: 심사위원 점수랑 반반 섞으면 어때요?'], [1, '지수: 그럼 심사는 참가자 투표 50%, 심사위원 50%로 할게요.'], [1, '준호: 좋아요.'],
    [1, '지수: 할 일 정리할게요. 참가 신청 폼은 민지님이 수요일까지 만들어 주세요.'], [1, '민지: 네.'],
    [1, '준호: 상품 예산은 제가 알아볼게요.'], [1, '지수: 언제까지 될까요?'], [1, '준호: 견적이 와 봐야 해서 날짜는 아직 모르겠어요.'],
    [1, '지수: 심사위원 섭외도 금요일까지는 해야 해요.'], [1, '민지: 그건 누가 하죠?'], [1, '지수: 일단 올려 두고 담당은 다음에 정해요.'],
  ],
  asks: { 12: '심사 방식은 어떻게 정했어?', 20: '해커톤 심사 기준은 보통 어떤 게 있어?' },
}
const M2 = {
  title: '해커톤 준비 2차', agendas: ['지난 일 점검', '장소 다시 보기'], done: '신청',
  lines: [
    [0, '지수: 지난주 할 일부터 볼게요.'], [0, '민지: 참가 신청 폼 열었어요. 벌써 스무 명 신청했어요.'],
    [0, '준호: 상품 예산은 견적 두 곳 중 한 곳만 왔어요. 이번 주 안에 나머지도 받을게요.'],
    [0, '지수: 심사위원 섭외는 제가 맡을게요. 다음 주 월요일까지 연락할게요.'],
    [1, '민지: 그런데 3층 대회의실이 그 주에 공사래요.'], [1, '준호: 2층 라운지는 비어 있고 서른 명은 들어가요.'],
    [1, '지수: 그럼 장소는 2층 라운지로 바꿀게요.'], [1, '민지: 좋아요.'],
    [1, '지수: 라운지 예약은 준호님이 목요일까지 해 주세요.'], [1, '준호: 네.'],
    [1, '민지: 당일 간식도 주문해야 해요. 행사 전날까지는 와야 하고요.'], [1, '준호: 간식은 누가 하죠?'], [1, '지수: 일단 올려 두고 정해요.'],
  ],
  asks: { 8: '지난 회의에서 장소 어디로 정했었지?', 13: '상품 예산은 누가 알아보고 있어?' },
}

const browser = await chromium.launch({ executablePath: process.env.CHROME ?? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: true })
const ctx = await browser.newContext({ viewport: { width: Number(process.env.VW ?? 1280), height: Number(process.env.VH ?? 900) } })
const FRAMES = process.env.FRAMES === '1'
// 진행자 탭을 2초마다 찍는다 (GIF 재료). 진행 순서·시간은 바꾸지 않는다
const startFrames = (page, dir) => {
  if (!FRAMES) return () => {}
  fs.mkdirSync(dir, { recursive: true })
  let on = true, k = 0
  ;(async () => { while (on) { try { await page.screenshot({ path: `${dir}/${String(k++).padStart(4, '0')}.png` }) } catch { /* 페이지 바뀌는 중 */ } await sleep(2000) } })()
  return () => { on = false }
}
const errors = []
const watch = (p, who) => {
  p.on('pageerror', (e) => errors.push(`${who} pageerror ${e}`))
  p.on('console', (m) => { if (m.type() === 'error') errors.push(`${who} console ${m.text()}`) })
}
const host = await ctx.newPage(); watch(host, 'host')
await host.goto(B + '/login')
await host.fill('input[type=email]', 'demo@example.com')
await host.fill('input[type=password]', 'x')
await host.click('button[type=submit]')
await host.waitForURL(B + '/')

const texts = async (page, sel) => (await page.locator(sel).allInnerTexts()).map((t) => t.replace(/\s*\n\s*/g, ' | '))
const serverId = async (title) => {
  const r = await (await fetch(A + '/wherewe/meetings')).json()
  const list = Array.isArray(r) ? r : r.meetings ?? r.items ?? []
  return list.filter((m) => m.title === title && m.series === SERIES).map((m) => m.id).sort((a, b) => b - a)[0]
}

async function runMeeting(M, n) {
  log(`\n=== 회의 ${n}: ${M.title}`)
  await host.goto(B + '/meetings/new')
  await host.fill('input[placeholder="예: 앱 리뉴얼 기획 회의"]', M.title)
  await host.fill('input[placeholder="예: 앱 리뉴얼 주간 회의"]', SERIES)
  for (let i = 0; i < M.agendas.length; i++) {
    if (i > 0) await host.getByRole('button', { name: '+ 안건 추가' }).click()
    await host.fill(`input[aria-label="안건 ${i + 1}"]`, M.agendas[i])
  }
  await host.getByText('실제 회의', { exact: true }).click()
  // 지난 회의에서 안 끝난 일
  const carry = host.locator('section[aria-label="지난 회의에서 안 끝난 일"]')
  if (await carry.waitFor({ timeout: 8000 }).then(() => true).catch(() => false)) {
    log('지난 할 일', await carry.innerText())
    if (M.done) {
      const groups = host.locator('section[aria-label="지난 회의에서 안 끝난 일"] [role=radiogroup]')
      for (let i = 0; i < await groups.count(); i++) {
        const label = await groups.nth(i).getAttribute('aria-label')
        if (label.includes(M.done)) { await groups.nth(i).getByRole('radio', { name: '끝남' }).click(); log('끝남으로 고름', label) }
      }
    }
    await host.screenshot({ path: `${OUT}/m${n}_prepare.png`, fullPage: true })
  } else log('지난 할 일 칸 없음')
  await host.getByRole('button', { name: '회의 시작' }).click()
  await host.getByLabel('발언', { exact: true }).waitFor({ timeout: 15000 })
  const stopFrames = startFrames(host, `${OUT}/frames_m${n}`)
  const url = host.url()
  log('url', url)

  const guest = await ctx.newPage(); watch(guest, 'guest')
  await guest.addInitScript(() => sessionStorage.setItem('wherewe-demo-role', 'guest'))
  await guest.goto(url)
  const q = guest.getByPlaceholder('궁금한 걸 물어보세요. 나에게만 보여요')
  await q.waitFor({ timeout: 15000 })

  let agenda = 0
  for (let i = 0; i < M.lines.length; i++) {
    const [ag, text] = M.lines[i]
    if (ag !== agenda) { await host.getByLabel('지금 안건').selectOption({ label: M.agendas[ag] }); agenda = ag; await sleep(500) }
    await host.getByLabel('발언', { exact: true }).fill(text)
    await host.getByLabel('발언', { exact: true }).press('Enter')
    await sleep(GAP)
    const ask = M.asks[i + 1]
    if (ask) {
      await q.fill(ask); await guest.getByRole('button', { name: '보내기' }).click()
      log(`질문 (줄 ${i + 1} 뒤)`, ask)
      // 답을 기다리지 않고 회의를 이어 간다. 답은 마무리 전에 모아 읽는다
    }
  }
  log('발언 다 넣음, 팀 서버·① 이 따라오길 기다림 60초')
  await sleep(60000)
  log('진행자 알림', await texts(host, '.notice-row'))
  log('참석자 알림', await texts(guest, '.notice-row'))
  // 질문 답이 다 올 때까지 (최대 120초)
  for (let t = 0; t < 60; t++) { if (!(await guest.getByText('답변을 만드는 중').count())) break; await sleep(2000) }
  log('참석자 질문', await texts(guest, '.bubble'))
  log('참석자 답변', await texts(guest, '.answer'))
  await host.screenshot({ path: `${OUT}/m${n}_host.png`, fullPage: true })
  await guest.screenshot({ path: `${OUT}/m${n}_guest.png`, fullPage: true })
  if (FRAMES) {
    await host.screenshot({ path: `${OUT}/m${n}_host_view.png` })
    await guest.screenshot({ path: `${OUT}/m${n}_guest_view.png` })
  }
  stopFrames()
  fs.writeFileSync(`${OUT}/m${n}_host.txt`, await host.locator('body').innerText())
  fs.writeFileSync(`${OUT}/m${n}_guest.txt`, await guest.locator('body').innerText())
  await guest.close()

  // 마무리
  await host.getByRole('button', { name: '회의 마무리' }).click()
  await host.getByRole('button', { name: '마무리하고 종료' }).click()
  const t0 = Date.now()
  await host.getByRole('button', { name: '확정', exact: true }).first().waitFor({ timeout: 400000 }) // 화면은 끝난 뒤 최대 330초 기다린다 (12-16, 긴 실제 회의에서 240초로 멈춤)
  log('회의록 작성 화면까지', Math.round((Date.now() - t0) / 1000) + '초')
  if (process.env.LATE_WAIT) {
    // 팀 서버 정리가 상한보다 늦으면 화면은 받은 데까지로 초안을 만들고, 팀이 끝나면 다시 만든다 (LATE_TEAM_FINISH.md). 그 안내를 기다린다
    await host.screenshot({ path: `${OUT}/m${n}_minutes_early.png`, fullPage: true })
    fs.writeFileSync(`${OUT}/m${n}_minutes_early.txt`, await host.locator('body').innerText())
    const note = host.getByText('팀 서버 정리가 늦게 끝나', { exact: false })
    const got = await note.first().waitFor({ timeout: Number(process.env.LATE_WAIT) * 1000 }).then(() => true, () => false)
    log('늦은 반영 안내', got ? await note.first().innerText() : '안 뜸', Math.round((Date.now() - t0) / 1000) + '초')
    await sleep(20000)                                       // 서버가 ② 를 다시 도는 동안
  }
  // ② 확인 목록 (최대 180초)
  const review = host.locator('section[aria-label="확인이 필요해요"]')
  for (let t = 0; t < 90; t++) { if (await review.count()) break; await sleep(2000) }
  await sleep(3000)
  log('확인 목록', await texts(host, 'section[aria-label="확인이 필요해요"]'))
  await host.screenshot({ path: `${OUT}/m${n}_minutes.png`, fullPage: true })
  fs.writeFileSync(`${OUT}/m${n}_minutes.txt`, await host.locator('body').innerText())
  // AI가 한 일 보기
  await host.getByRole('button', { name: 'AI가 한 일 보기' }).click()
  await host.locator('section[aria-label="② 회의 마무리 확인"]').waitFor({ timeout: 20000 })
  await sleep(2000)
  await host.screenshot({ path: `${OUT}/m${n}_ailog.png`, fullPage: true })
  fs.writeFileSync(`${OUT}/m${n}_ailog.txt`, await host.locator('body').innerText())
  log('AI가 한 일 ②', await texts(host, 'section[aria-label="② 회의 마무리 확인"]'))
  log('AI가 한 일 ①', await texts(host, 'section[aria-label="① 회의 중 진행 도우미"]'))
  await host.goBack()
  // 확정
  await host.getByRole('button', { name: '확정', exact: true }).first().click()
  await host.locator('.modal').getByRole('button', { name: '확정', exact: true }).click()
  await host.waitForURL(B + '/', { timeout: 20000 })
  const sid = await serverId(M.title)
  log('서버 회의 번호', sid)
  // 다음 회의 검색에 들어갔나 (최대 120초)
  let rag = null
  for (let t = 0; t < 60; t++) {
    const r = await (await fetch(`${A}/wherewe/meetings/${sid}/minutes`)).json()
    rag = r.ragStatus ?? r.minutes?.ragStatus
    if (rag === 'ready' || rag === 'failed' || rag === 'not_sent') break
    await sleep(2000)
  }
  log('ragStatus', rag)
  return sid
}

const MEETINGS = process.env.SCRIPT ? JSON.parse(fs.readFileSync(process.env.SCRIPT, 'utf8')).meetings : [M1, M2]
const ids = { series: SERIES }
for (let n = 1; n <= MEETINGS.length; n++) ids[`m${n}`] = await runMeeting(MEETINGS[n - 1], n)
fs.writeFileSync(`${OUT}/ids.json`, JSON.stringify(ids))
log('errors', errors)
await browser.close()
