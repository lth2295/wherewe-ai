// 여러 화면이 같이 쓰는 작은 조각들
import { useEffect, type ReactNode } from 'react'
import type { Meeting, Utterance } from '../data/types'
import { agendaChips, chipClass } from '../data/format'

// ---------- 아이콘 (선만 쓰는 단순한 모양) ----------
const Svg = ({ size = 20, children, sw = 2 }: { size?: number; children: ReactNode; sw?: number }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={sw}
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{children}</svg>
)
export const IconCheck = ({ size = 16 }: { size?: number }) => <Svg size={size} sw={3}><path d="M5 12l5 5 9-10" /></Svg>
export const IconMic = ({ size = 22 }: { size?: number }) => (
  <Svg size={size}><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></Svg>
)
export const IconDoc = ({ size = 16 }: { size?: number }) => (
  <Svg size={size}><path d="M14 3H6v18h12V7z" /><path d="M14 3v4h4M9 12h6M9 16h6" /></Svg>
)
export const IconUpload = ({ size = 40 }: { size?: number }) => (
  <Svg size={size} sw={1.6}><path d="M12 16V4M7 9l5-5 5 5" /><path d="M4 16v4h16v-4" /></Svg>
)
export const IconSpark = ({ size = 22 }: { size?: number }) => (
  <Svg size={size}><path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M6 18l2.5-2.5M15.5 8.5L18 6" /></Svg>
)
export const IconClose = ({ size = 14 }: { size?: number }) => <Svg size={size} sw={2.5}><path d="M6 6l12 12M18 6L6 18" /></Svg>
export const IconInbox = ({ size = 36 }: { size?: number }) => (
  <Svg size={size} sw={1.6}><path d="M4 13l2-8h12l2 8v6H4z" /><path d="M4 13h5l1 2h4l1-2h5" /></Svg>
)
export const IconDot = () => <span style={{ width: 16, display: 'inline-flex', justifyContent: 'center' }}>·</span>
export const IconAlert = ({ size = 40 }: { size?: number }) => (
  <Svg size={size} sw={1.6}><circle cx="12" cy="12" r="9" /><path d="M12 7v6M12 16.5v.5" /></Svg>
)

export function AgendaChips({ m, big = false }: { m: Meeting; big?: boolean }) {
  return (
    <div className="row wrap" style={{ gap: big ? 12 : 8 }}>
      {agendaChips(m).map((c) => (
        <p key={c.id} className={chipClass(c.state) + ' static'}
          style={big ? { height: 'auto', fontSize: 22, padding: '10px 20px', borderWidth: 2, borderRadius: 12 } : undefined}>
          {c.state === 'done' && <IconCheck size={big ? 20 : 14} />}{c.label}
        </p>
      ))}
    </div>
  )
}

// ---------- 근거 발언 ----------
export function EvidenceLines({ lines, main, size = 'normal' }: {
  lines: Utterance[]; main?: number; size?: 'normal' | 'compact' | 'tiny'
}) {
  return (
    <div className={`lines ${size === 'normal' ? '' : size}`}>
      {lines.map((u) => (
        <div key={u.seq} className={'line' + (u.seq === main ? ' main' : '')}>
          <p>{u.at}</p><p>{u.text}</p>
        </div>
      ))}
    </div>
  )
}

export function Modal({ children, onClose }: { children: ReactNode; onClose?: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose?.()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <div className="dim" onClick={(e) => e.target === e.currentTarget && onClose?.()}>
      <div className="modal" role="dialog" aria-modal="true">{children}</div>
    </div>
  )
}
