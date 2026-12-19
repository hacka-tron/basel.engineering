import type { RefObject } from 'react'
import type { MobileView, OtherView } from '../lib/diagramNav'

type ViewSwitchProps = {
  view: MobileView
  onViewChange: (view: MobileView) => void
  /** The Diagram and Projects segments; focus returns to the one whose view closes. */
  toggleRefs: Record<OtherView, RefObject<HTMLButtonElement | null>>
  /** The current topic's panel: the switch is Chat | Projects or Chat | Diagram. */
  panel: OtherView
}

// The `portfolio` view is the project grid, labelled Projects (owner, 2026-10-09).
const LABELS: Record<MobileView, string> = { chat: 'Chat', diagram: 'Diagram', portfolio: 'Projects' }

/**
 * Below md, the topic's view switch (owner, 2026-10-09, option A), in the
 * floating header under the name (canvas of 2026-12-18; it used to sit above the
 * ask box beside the pipeline stages, which the pending answer now names). The
 * project grid and the diagram replace the conversation in place, so the ask box
 * stays usable while a request runs.
 */
function ViewSwitch({ view, onViewChange, toggleRefs, panel }: ViewSwitchProps) {
  return (
    <div role="group" aria-label="View" className="mx-4 flex rounded-full bg-canvas md:hidden">
      {(['chat', panel] as const).map((option) => (
        <button
          key={option}
          ref={option === 'chat' ? undefined : toggleRefs[option]}
          type="button"
          aria-pressed={view === option}
          onClick={() => onViewChange(option)}
          className={`min-h-11 min-w-0 flex-1 rounded-full text-[15px] font-semibold outline-none focus-visible:outline-2 focus-visible:-outline-offset-4 focus-visible:outline-accent ${view === option ? 'bg-primary text-panel' : 'text-primary'}`}
        >
          {LABELS[option]}
        </button>
      ))}
    </div>
  )
}

export default ViewSwitch
