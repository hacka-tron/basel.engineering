import { useId } from 'react'
import type { DemoCapacity } from '../hooks/useStressTest'
import { useLongPressTooltip } from '../hooks/useLongPressTooltip'
import { lastStatsDetails, lastStatsParts, type LastStats } from '../lib/lastStats'
import OpenToWork from './OpenToWork'

type StatsBarProps = {
  lastStats?: LastStats | null
  queriesServed?: number
  onStressTest?: () => void
  /** Called on every stress-test tap, including ones ignored while disabled (a run in flight or counting down). */
  onStressTap?: () => void
  stressTestCooldownSeconds?: number | null
  stressTestSubmitting?: boolean
  stressTestCapacity?: DemoCapacity
  stressTestRealCooldownSeconds?: number | null
  /** Below md the New chat control lives here, right-aligned beside the stress test. */
  onNewChat?: () => void
  newChatDisabled?: boolean
  /** Topic whose conversation New chat clears, e.g. "About Basel". */
  topicLabel?: string
  /** The Open to work popover's "See projects →". */
  onSeeProjects?: () => void
}

/** Opens upward out of the footer, on the sheet's colours at every width. */
const TOOLTIP = 'pointer-events-none absolute bottom-full z-20 mb-2 whitespace-normal rounded-2xl bg-canvas p-3 text-left text-sm font-normal leading-snug text-primary shadow-xl on-sheet'

function StatsBar({
  lastStats,
  queriesServed = 0,
  onStressTest,
  onStressTap,
  stressTestCooldownSeconds = null,
  stressTestSubmitting = false,
  stressTestCapacity = { sufficient: false, reason: 'Checking cluster capacity…' },
  stressTestRealCooldownSeconds = null,
  onNewChat,
  newChatDisabled = false,
  topicLabel = 'this',
  onSeeProjects,
}: StatsBarProps) {
  const onCooldown = stressTestCooldownSeconds !== null
  // The API's `reason` (memory estimate vs. node allocatable) is for
  // debugging/logs; visitors only need to know which kind of demo they'll get.
  const realCooldownMinutes = stressTestRealCooldownSeconds === null
    ? null
    : Math.max(1, Math.ceil(stressTestRealCooldownSeconds / 60))
  const capacityLabel = stressTestCapacity.sufficient
    ? 'Ready for a real stress test. Clicking queues 300 jobs on the live cluster, and KEDA scales the retrieval workers from 1 up to 3 to drain them. Watch the pods and backlog on the Worker node.'
    : stressTestCapacity.realCooldown
      ? `A real stress test just ran, so the cluster is cooling down. For the next ${realCooldownMinutes} min, clicking plays a simulated version; no new jobs are queued.`
      : "There isn't enough cluster capacity for a real stress test right now, so clicking plays a simulated version instead. No jobs are queued and nothing scales."
  const disabled = !onStressTest || onCooldown || stressTestSubmitting
  const latency = lastStatsParts(lastStats ?? null)

  const tooltipId = useId()
  const { open: stressPressOpen, ref: stressPressRef, ...stressPressHandlers } = useLongPressTooltip<HTMLButtonElement>(() => { onStressTap?.(); if (!disabled) onStressTest?.() })
  const latencyTooltipId = useId()
  const { open: latencyPressOpen, ref: latencyPressRef, ...latencyPressHandlers } = useLongPressTooltip<HTMLButtonElement>()
  const { open: newChatPressOpen, ref: newChatPressRef, ...newChatPressHandlers } = useLongPressTooltip<HTMLButtonElement>(() => { if (!newChatDisabled) onNewChat?.() })

  const newChatTooltipId = useId()

  return (
    // Below md, gaps/padding/font are tightened (rather than left at the
    // desktop md: values) so this row fits from 280px with the Open to work
    // item. It must not scroll (overflow-x-auto would clip the
    // absolutely-positioned tooltips, which open upward out of the footer).
    // Below `sm` "queries served" drops to "queries" and the latency shows
    // its short form (at most 5 characters). `relative` anchors the Open to
    // work popover to the footer so it can span the screen at 280px.
    <footer className="relative flex min-h-[58px] shrink-0 items-center justify-between gap-2 bg-panel pb-[env(safe-area-inset-bottom)] pl-[max(1rem,env(safe-area-inset-left))] pr-[max(1rem,env(safe-area-inset-right))] text-xs text-muted sm:px-4 sm:text-sm md:gap-0 md:px-8 md:text-[15px] md:on-ground">
      <div className="flex shrink-0 items-center gap-2 whitespace-nowrap sm:gap-3 md:gap-5">
        {/* Always one line: the stats are never wrapped or squeezed. The
            timing is a focusable control so hover, focus, and a long press
            (touch) explain what the number is; a tap does nothing. It brightens from muted on hover, keyboard focus,
            and press. */}
        <button
          type="button"
          ref={latencyPressRef}
          aria-label={`${latency.description}: ${latency.timing}`}
          aria-describedby={latencyTooltipId}
          onClick={latencyPressHandlers.onClick}
          onPointerDown={latencyPressHandlers.onPointerDown}
          onPointerMove={latencyPressHandlers.onPointerMove}
          onPointerUp={latencyPressHandlers.onPointerUp}
          onPointerCancel={latencyPressHandlers.onPointerCancel}
          onContextMenu={latencyPressHandlers.onContextMenu}
          className="group relative -mx-2 flex min-h-11 min-w-11 cursor-help touch-manipulation select-none items-center px-2 leading-normal outline-none transition-colors [-webkit-touch-callout:none] hover:text-primary focus-visible:text-primary active:text-primary focus-visible:ring-1 focus-visible:ring-accent md:min-h-0 md:min-w-0 md:px-0 md:mx-0"
        >
          {/* Phones (below sm) get the at-most-5-character reading so the
              row fits at 280px; the aria-label keeps the full description. */}
          <span className="sm:hidden">{latency.short}</span>
          <span className="hidden sm:inline">{latency.timing}</span>
          <span
            id={latencyTooltipId}
            role="tooltip"
            className={`${TOOLTIP} left-0 w-64 max-w-[calc(100vw-2rem)] space-y-1 [@media(hover:hover)]:group-hover:block group-focus-visible:block ${latencyPressOpen ? 'block' : 'hidden'}`}
          >
            {lastStatsDetails(lastStats ?? null).map((line) => <span key={line} className="block">{line}</span>)}
          </span>
        </button>
        <span className="border-l border-hairline pl-2 sm:pl-3 md:pl-5">
          {queriesServed} <span className="hidden sm:inline">{queriesServed === 1 ? 'query' : 'queries'} served</span><span className="sm:hidden">{queriesServed === 1 ? 'query' : 'queries'}</span>
        </span>
      </div>
      <div className="flex shrink-0 items-center gap-1 sm:gap-2">
        {/* First in the right group: left of New chat (phones) or Stress
            test (desktop), and before them in focus order. */}
        <OpenToWork onSeeProjects={onSeeProjects} />
        {/* Below md: the "+" New chat icon sits at the right, in the same
            group as the stress test, so it comes after the stats in DOM and
            focus order. At md+ New chat lives under the ask box. */}
      {onNewChat && (
        // Same behaviour as the stress test: tap acts, press-and-hold shows
        // the details without acting. Always the "+" icon (no width switching).
        <button
          type="button"
          ref={newChatPressRef}
          aria-label="New chat"
          aria-disabled={newChatDisabled}
          aria-describedby={newChatTooltipId}
          onClick={newChatPressHandlers.onClick}
          onPointerDown={newChatPressHandlers.onPointerDown}
          onPointerMove={newChatPressHandlers.onPointerMove}
          onPointerUp={newChatPressHandlers.onPointerUp}
          onPointerCancel={newChatPressHandlers.onPointerCancel}
          onContextMenu={newChatPressHandlers.onContextMenu}
          className={`group relative flex size-11 shrink-0 touch-manipulation select-none items-center justify-center rounded-full outline-none [-webkit-touch-callout:none] focus-visible:ring-1 focus-visible:ring-accent md:hidden ${newChatDisabled ? 'cursor-not-allowed' : 'cursor-pointer'}`}
        >
          <span
            aria-hidden="true"
            className={`flex items-center justify-center text-muted transition-colors group-hover:text-primary group-focus-visible:text-primary group-active:text-primary ${newChatDisabled ? 'opacity-40' : ''}`}
          >
            <svg viewBox="0 0 16 16" className="size-6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M8 3v10M3 8h10" /></svg>
          </span>
          <span
            id={newChatTooltipId}
            role="tooltip"
            className={`${TOOLTIP} right-0 w-56 max-w-[calc(100vw-2rem)] group-hover:block group-focus-visible:block ${newChatPressOpen ? 'block' : 'hidden'}`}
          >
            New chat: clears the {topicLabel} conversation only. Chats are saved in this browser.
          </span>
        </button>
      )}

        {/* One control at every width: a tap or click runs it; hover, keyboard
            focus, or press-and-hold says first whether the run will be real or
            simulated. Below `sm` it is a bolt instead of the label. */}
        <button
          type="button"
          aria-disabled={disabled}
          aria-label={onCooldown
            ? `Stress test on cooldown, ${stressTestCooldownSeconds}s remaining`
            : `Run stress test (${stressTestCapacity.sufficient ? 'real' : 'simulated'})`}
          aria-describedby={tooltipId}
          ref={stressPressRef}
          onClick={stressPressHandlers.onClick}
          onPointerDown={stressPressHandlers.onPointerDown}
          onPointerMove={stressPressHandlers.onPointerMove}
          onPointerUp={stressPressHandlers.onPointerUp}
          onPointerCancel={stressPressHandlers.onPointerCancel}
          onContextMenu={stressPressHandlers.onContextMenu}
          className={`group relative flex h-11 min-w-11 shrink-0 touch-manipulation select-none items-center justify-center whitespace-nowrap rounded-full text-sm font-bold tabular-nums outline-none [-webkit-touch-callout:none] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent sm:px-5 md:text-[15px] ${
            disabled ? 'cursor-not-allowed bg-canvas text-muted' : 'cursor-pointer bg-tiger text-tiger-ink'
          }`}
        >
          <span className="hidden sm:inline">{onCooldown ? `Stress test (${stressTestCooldownSeconds}s)` : 'Stress test'}</span>
          <span aria-hidden="true" className="sm:hidden">
            {onCooldown ? `${stressTestCooldownSeconds}s` : <svg viewBox="0 0 24 24" className="size-6" fill="currentColor"><path d="M13.5 2 4.5 13.5h6L9.5 22l10-12.5h-6.5z" /></svg>}
          </span>
          <span
            id={tooltipId}
            role="tooltip"
            className={`${TOOLTIP} right-0 w-72 max-w-[calc(100vw-2rem)] [@media(hover:hover)]:group-hover:block group-focus-visible:block ${stressPressOpen ? 'block' : 'hidden'}`}
          >
            {capacityLabel}
          </span>
        </button>
      </div>
    </footer>
  )
}

export default StatsBar
