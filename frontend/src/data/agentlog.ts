// E1 AI가 한 일 보기: 서버 실행 기록(도구 호출)과 ① 판단 기록을 사람이 읽는 문장으로 바꾼다. 부수 효과 없음.
// 도구 이름과 기록 모양은 wherewe/api/real_ai.py(②), live_assistant.py(①), slots.py(시험용 가짜)를 따른다.
import type { AssistantDecision, PrepStep, RunSummary, ToolCall } from './api'

type Obj = Record<string, unknown>
const num = (v: unknown) => (typeof v === 'number' ? v : 0)
const arr = (v: unknown) => (Array.isArray(v) ? v : [])

export const REVIEW_KIND: Record<string, string> = {
  conflict: '지난 결정과 달라 보임',
  open_todo: '담당·기한 없음',
  carry_over: '지난 회의에서 이어진 일',
  held: '①이 끝까지 보류한 것',
  citation: '근거 확인 필요',
  weak: '합의가 약함',
  weak_evidence: '근거가 약함',
}

const RECORD_WHY: Record<string, string> = {
  no_assistant: '①이 돌지 않았어요',
  not_finished: '①이 회의 마무리를 하지 않았어요',
  assistant_errors: '①에 오류가 있었어요',
}

// 도구 호출 한 줄 → 무엇을 했는지 한 문장
export function stepText(c: ToolCall): string {
  const i = (c.input ?? {}) as Obj
  const r = (c.result ?? {}) as Obj
  let s: string
  switch (c.tool) {
    case 'get_board':
      s = r.found === false ? '안건 보드가 아직 없었어요' : '안건 보드를 가져왔어요'
      break
    case 'get_utterances':
      s = typeof r.count === 'number' ? `발언 ${r.count}줄을 읽었어요` : `발언 ${arr(r.lines).length || arr(i.seqs).length}줄을 읽었어요`
      break
    case 'get_assistant_record':
      s = r.used ? `①이 남긴 기록을 넘겨받았어요 (알림 ${num(r.alerts)} · 보류 ${num(r.held)})` : `①의 기록은 쓰지 않았어요 · ${RECORD_WHY[String(r.why)] ?? String(r.why ?? '')}`
      if (r.used && num(r.notHelpfulDropped) > 0) s += ` · 진행자가 [도움 안 됨]을 누른 알림 ${num(r.notHelpfulDropped)}개는 뺐어요`
      if (r.used && num(r.quiet) > 0) s += ` · 회의 중 조용히 둔 알림 ${num(r.quiet)}개도 넘겨받았어요`
      break
    case 'get_previous_todos':
      s = r.meetingId ? `앞 회의의 할 일 ${num(r.count)}개를 가져왔어요 (${r.source === 'minutes' ? '확정 회의록' : '안건 보드'})` : '이어 볼 앞 회의가 없어요'
      break
    case 'verify_citation': {
      const weak = arr(r.weak) as Obj[]
      const where = weak.map((w) => arr(w.evidenceSeqs).join('·')).filter(Boolean)
      s = `문장 ${num(i.sentences)}개의 근거 발언을 확인했어요 → 통과 ${num(r.supported)}개${weak.length ? `, 근거가 약한 문장 ${weak.length}개 (${where.map((x) => `${x}번 줄`).join(', ')})` : ''}`
      break
    }
    case 'search_past_minutes':
      if (typeof i.calls === 'number') {
        const hits = arr(r.hitCounts) as number[]
        s = `지난 회의록을 ${i.calls}번 찾아봤어요${hits.length ? ` (찾은 조각 ${hits.join('·')}개)` : ''}`
      } else s = `지난 회의록을 찾아봤어요${i.query ? ` · "${String(i.query).slice(0, 30)}"` : ''}`
      break
    case 'save_review_list': {
      const kinds = Object.entries((r.kinds ?? {}) as Record<string, number>).map(([k, n]) => `${REVIEW_KIND[k] ?? k} ${n}`)
      s = `확인이 필요한 항목 ${num(r.count ?? i.items)}개를 저장했어요${kinds.length ? ` (${kinds.join(' · ')})` : ''}`
      break
    }
    case 'check_answer': {
      const names: Record<string, string> = { meeting: '회의', past: '지난 회의록', general: '일반 설명' }
      const kept = arr(r.kept).map((k) => names[String(k)] ?? String(k))
      const dropped = arr(r.dropped).length
      s = `답의 근거를 확인했어요 → ${kept.length ? `${kept.join('·')} 칸` : '남은 칸 없음'}${dropped ? `, 버린 칸 ${dropped}개` : ''}`
      break
    }
    case 'emit_alert':
      s = '알림 카드를 띄웠어요'
      break
    case 'schedule_recheck':
      s = `보류했어요 · ${num(i.after_seq)}번 줄 뒤에 다시 봐요`
      break
    case 'end_of_meeting':
      s = `회의가 끝나 남은 보류를 마무리했어요${arr(r.held).length ? ` (끝까지 보류 ${arr(r.held).length}개)` : ''}`
      break
    default:
      s = c.tool
  }
  return c.error ? `${s} · 오류: ${c.error}` : s
}

// 회의 준비 조사 한 항목의 단계 (wherewe/agents/prep_agent.py). where: 회의 번호 → 회의 이름
export function prepSteps(steps: PrepStep[], where: (n: number) => string): string[] {
  return steps.map((c) => {
    const i = c.input, r = c.result ?? {}
    switch (c.tool) {
      case 'search_meetings':
        return c.error ? `"${String(i.query ?? '')}"로 찾아보려 했지만 실패했어요` : `"${String(i.query ?? '')}"로 찾아봤어요 → ${num(r.count)}건`
      case 'read_lines':
        return `${where(num(i.meeting))} ${num(i.from)}~${num(i.to)}번 줄을 읽었어요`
      case 'get_minutes':
        return `${where(num(i.meeting))} 회의록을 읽었어요`
      case 'conclude':
        return c.error ? `'${String(i.status ?? '')}' 결론을 돌려보냈어요 · ${c.error}` : `'${String(i.status ?? '')}'으로 결론 냈어요`
      default:
        return c.tool
    }
  })
}

// 회의 비서 한 단계 (wherewe/agents/desk.py 의 도구). where: 회의 번호 → 회의 이름
export function secretaryStep(c: ToolCall, where: (mid: string) => string): string {
  const i = (c.input ?? {}) as Obj
  const rows = arr((c.result ?? {} as Obj)['rows'] as unknown).length
  const at = where(String(i.meeting ?? ''))
  const say: Record<string, string> = {
    list_meetings: '회의 목록을 봤어요',
    get_meeting: `${at} 기록을 읽었어요`,
    search: `"${String(i.query ?? '').slice(0, 40)}"로 찾아봤어요`,
    read_lines: `${at} ${num(i.from)}~${num(i.to)}번 줄을 읽었어요`,
    open_items: `${String(i.series ?? '')}의 지난 일이 지금 어떻게 됐는지 알아봤어요`,
    create_meeting: `새 회의 '${String(i.title ?? '')}'을 제안에 넣었어요 (안건 ${arr(i.agendas).length}개)`,
    add_agenda: `${at}에 안건 '${String(i.title ?? '')}'을 제안에 넣었어요`,
    edit_todo: `${at}의 할 일 고치기를 제안에 넣었어요`,
    add_todo: `${at}에 할 일 '${String(i.text ?? '')}'을 제안에 넣었어요`,
    cancel_change: '제안 하나를 뺐어요',
  }
  const s = say[c.tool] ?? c.tool
  return c.error ? `${s.replace(/(봤|읽었|알아봤|넣었|뺐)어요/, (_, v: string) => ({ 봤: '보려', 읽었: '읽으려', 알아봤: '알아보려', 넣었: '넣으려', 뺐: '빼려' })[v] + ' 했어요')} · 안 된 까닭: ${c.error}`
    : c.tool === 'search' ? `${s} → ${rows}건` : s
}

export function stopText(run: Pick<RunSummary, 'status' | 'stopReason'>): string {
  if (run.status === 'running') return '아직 도는 중'
  const m: Record<string, string> = { finished: '스스로 마침', fake: '시험용 가짜', error: '오류로 멈춤', call_limit: '호출 상한에 걸려 멈춤' }
  return m[run.stopReason ?? ''] ?? run.stopReason ?? (run.status === 'failed' ? '실패' : '-')
}

export function seconds(run: Pick<RunSummary, 'startedAt' | 'finishedAt'>): number | null {
  if (!run.finishedAt) return null
  return Math.max(0, Math.round((Date.parse(run.finishedAt) - Date.parse(run.startedAt)) / 1000))
}

export const TRIGGER: Record<AssistantDecision['itemType'], string> = {
  todo: '할 일 후보',
  decision: '새 결정',
  scan: '새 발언 묶음',
  other: '후보',
}

export function decisionCounts(ds: AssistantDecision[]) {
  const c = { 알림: 0, 보류: 0, '안 함': 0 } as Record<AssistantDecision['decision'], number>
  for (const d of ds) c[d.decision] += 1
  return c
}

// ① 의 도구 호출 상한은 후보마다 6번, ② 는 12번 (wherewe/agents/tools.py 의 Caps)
export const CAP = { assistant: 6, review: 12 }
