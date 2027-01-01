import { useEffect, useId, useRef, useState } from 'react'
import { useCopyEmail } from '../hooks/useCopyEmail'
import { COPIED_TEXT } from '../lib/contact'
import { closesOnFocusOut, closesOnPointerDown, takesEscape } from '../lib/popover'

// Owner-approved wording (spec 2026-10-02 §4). OpenToWork.test.ts pins it.
const LABEL = 'Open to work'
const HEADLINE = 'Open to full-time work and freelancing'
const BODY = 'Talking to teams about full-time roles and taking on freelance projects. Copy my email and say hi.'
const COPY_LABEL = 'Copy email'
const PROJECTS_LINK = 'See projects →'

/** Green "available" dot with a soft ping (none with reduced motion). */
function StatusDot() {
  return (
    <span aria-hidden="true" className="relative flex size-2 shrink-0">
      <span className="absolute inline-flex size-full animate-ping rounded-full bg-hit opacity-50 motion-reduce:hidden" />
      <span className="relative inline-flex size-2 rounded-full bg-hit" />
    </span>
  )
}

/** Copies the email; its label turns into the result, like the header envelope's toast. */
function CopyEmailButton() {
  const { result, copy } = useCopyEmail()
  return (
    <button
      type="button"
      onClick={() => { void copy() }}
      className="inline-flex min-h-11 max-w-full items-center gap-2 rounded-full bg-tiger px-4 text-left text-sm font-semibold text-tiger-ink outline-none focus-visible:ring-1 focus-visible:ring-accent md:min-h-0 md:py-1.5"
    >
      <span aria-hidden="true">{result === COPIED_TEXT ? '✓' : '@'}</span>
      <span className="min-w-0 break-all">{result || COPY_LABEL}</span>
      <span aria-live="polite" className="sr-only">{result}</span>
    </button>
  )
}

/**
 * Footer "Open to work" item: a green dot plus label that opens a small
 * non-modal popover above the footer with one Copy email button.
 *
 * - Widths: label from 360px, dot only below (accessible name unchanged),
 *   left out below 300px, where the header envelope still copies the email.
 *   The trigger has no side padding: the label is wider than 44px, and
 *   `min-w-11` keeps a 44px target in dot-only mode.
 * - The popover is positioned against the <footer> (StatsBar makes it
 *   `relative`). Below md it is as wide as the ask box and sits 0.5rem above
 *   it, so one tap still reaches the box (#297, owner's option B): `mb-[4.5rem]`
 *   is the ask box (3.5rem) and the padding under it (0.5rem) in Chat.tsx,
 *   plus that gap. From md it is a 288px card right above the footer.
 * - Closes on a second tap on the trigger, a pointerdown outside, focus
 *   moving to another control outside, or Escape (focus back to the
 *   trigger). Rules in lib/popover.ts; Escape order in lib/escapeKey.ts.
 * - It stays mounted (`hidden` while closed) so `aria-controls` always
 *   points at an element.
 * - "See projects →" (spec §5.7) closes it and hands focus to the project grid.
 */
function OpenToWork({ onSeeProjects }: {
  /** Selects About Basel and, on phones, opens its Projects view (spec §5.7). Omitted, the link is not shown. */
  onSeeProjects?: () => void
}) {
  const [open, setOpen] = useState(false)
  const popoverId = useId()
  const headlineId = useId()
  const itemRef = useRef<HTMLDivElement>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open) return
    function onPointerDown(event: PointerEvent) {
      if (closesOnPointerDown(event.target, itemRef.current)) setOpen(false)
    }
    // Observe where focus lands even when it started outside the item.
    function onFocusIn(event: FocusEvent) {
      if (!itemRef.current?.closest('[inert]') && closesOnFocusOut(event.target, itemRef.current)) setOpen(false)
    }
    // Window capture phase, after the footer tooltips' listeners (which
    // register at mount), before the diagram's document listeners.
    function onKeyDown(event: KeyboardEvent) {
      // The rotate screen may have registered its window listener after ours.
      if (itemRef.current?.closest('[inert]') || !takesEscape(event)) return
      event.preventDefault()
      setOpen(false)
      triggerRef.current?.focus()
    }
    document.addEventListener('pointerdown', onPointerDown)
    document.addEventListener('focusin', onFocusIn)
    window.addEventListener('keydown', onKeyDown, true)
    return () => {
      document.removeEventListener('pointerdown', onPointerDown)
      document.removeEventListener('focusin', onFocusIn)
      window.removeEventListener('keydown', onKeyDown, true)
    }
  }, [open])

  return (
    <div
      ref={itemRef}
      className="contents max-[299px]:hidden"
    >
      <button
        ref={triggerRef}
        type="button"
        aria-label={LABEL}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={popoverId}
        onClick={() => setOpen((value) => !value)}
        className="flex min-h-11 min-w-11 shrink-0 cursor-pointer touch-manipulation items-center justify-center gap-2 whitespace-nowrap text-primary outline-none focus-visible:ring-1 focus-visible:ring-accent aria-expanded:text-primary md:min-h-0"
      >
        <StatusDot />
        <span className="max-[359px]:hidden">{LABEL}</span>
      </button>
      <div
        id={popoverId}
        role="dialog"
        aria-labelledby={headlineId}
        hidden={!open}
        className="absolute bottom-full left-[max(1rem,env(safe-area-inset-left))] right-[max(1rem,env(safe-area-inset-right))] z-30 mb-[4.5rem] whitespace-normal rounded-2xl bg-canvas px-4 py-3 text-left font-normal text-primary shadow-xl on-sheet md:left-auto md:right-8 md:mb-1 md:w-72 md:p-4"
      >
        <p id={headlineId} className="flex items-center gap-2 text-sm font-medium text-primary">
          <StatusDot />
          {HEADLINE}
        </p>
        <p className="mt-1.5 text-sm leading-relaxed text-muted">{BODY}</p>
        <div className="mt-2 flex flex-wrap items-center gap-x-4 md:flex-col md:items-start">
          <CopyEmailButton />
          {onSeeProjects && (
            <button
              type="button"
              onClick={() => {
                // Close without returning focus to the trigger: focus moves to the project grid instead.
                setOpen(false)
                onSeeProjects()
              }}
              className="inline-flex min-h-11 items-center text-sm text-primary underline underline-offset-4 outline-none transition-colors hover:text-accent focus-visible:ring-1 focus-visible:ring-accent md:mt-2 md:min-h-0"
            >
              {PROJECTS_LINK}
            </button>
          )}
        </div>
      </div>
    </div>
  )
}

export default OpenToWork
