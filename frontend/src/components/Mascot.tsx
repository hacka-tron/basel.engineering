import { useEffect, useRef } from 'react'

// The site's mascot (canvas approved by the owner, 2026-12-18): a tiger that
// holds on to the ask box and watches the pointer, and turns into a bunny while
// a stress test runs. Decorative, so always aria-hidden: the page says in words
// whatever the animal shows.

const INK = 'var(--color-tiger-ink)'
const TIGER = 'var(--color-tiger)'
const BUNNY = 'var(--color-bunny)'
const EYES_Y = 80

function Eyes({ x }: { x: [number, number] }) {
  return (
    <>
      {x.map((cx) => <circle key={cx} cx={cx} cy={EYES_Y} r="15" fill="#fff" />)}
      <g data-pupils>
        {x.map((cx) => (
          <g key={cx}>
            <circle cx={cx} cy={EYES_Y} r="9" fill={INK} />
            <circle cx={cx + 3} cy={EYES_Y - 3} r="3" fill="#fff" />
          </g>
        ))}
      </g>
    </>
  )
}

const STRIPES = 'M25 78 Q44 80 52 88 Q38 90 24 90Z M25 102 Q42 102 50 108 Q38 112 28 113Z M62 31 Q68 44 80 52 Q70 52 52 38Z'

function TigerHead() {
  return (
    <>
      {[46, 154].map((cx) => (
        <g key={cx}>
          <circle cx={cx} cy="38" r="26" fill={TIGER} />
          <circle cx={cx} cy="38" r="14" fill={INK} />
        </g>
      ))}
      <rect x="22" y="22" width="156" height="134" rx="66" fill={TIGER} />
      <path d={`M94 22 H106 L100 54Z ${STRIPES}`} fill={INK} />
      <path d={STRIPES} transform="translate(200 0) scale(-1 1)" fill={INK} />
      <g fill="#fff6ea">
        <ellipse cx="80" cy="120" rx="30" ry="25" />
        <ellipse cx="120" cy="120" rx="30" ry="25" />
        <ellipse cx="100" cy="134" rx="26" ry="18" />
      </g>
      <Eyes x={[70, 130]} />
      <path d="M88 100 Q100 95 112 100 Q108 111 100 111 Q92 111 88 100Z" fill={INK} />
      <path d="M100 110 V118 M82 117 Q91 128 100 118 Q109 128 118 117" fill="none" stroke={INK} strokeWidth="4" strokeLinecap="round" />
    </>
  )
}

function BunnyHead() {
  return (
    <>
      {['rotate(-7 65 40)', 'translate(200 0) scale(-1 1) rotate(-7 65 40)'].map((transform) => (
        <g key={transform} transform={transform}>
          <rect x="44" y="-72" width="42" height="122" rx="21" fill={BUNNY} />
          <rect x="55" y="-58" width="20" height="90" rx="10" fill="#e8648a" />
        </g>
      ))}
      <rect x="22" y="26" width="156" height="130" rx="64" fill={BUNNY} />
      <ellipse cx="46" cy="108" rx="13" ry="9" fill="#f57f9f" />
      <ellipse cx="154" cy="108" rx="13" ry="9" fill="#f57f9f" />
      <rect x="89" y="120" width="11" height="17" rx="3" fill="#fff" />
      <rect x="100" y="120" width="11" height="17" rx="3" fill="#fff" />
      <ellipse cx="85" cy="114" rx="19" ry="14" fill="#fff1f4" />
      <ellipse cx="115" cy="114" rx="19" ry="14" fill="#fff1f4" />
      <Eyes x={[68, 132]} />
      <path d="M91 98 H109 L100 108Z" fill={INK} stroke={INK} strokeWidth="4" strokeLinejoin="round" />
    </>
  )
}

/** A worker pod on the diagram's Worker node: a tiger, or a bunny during a stress test. */
export function PodFace({ bunny, ready }: { bunny: boolean; ready: boolean }) {
  return (
    <svg aria-hidden="true" viewBox={bunny ? '14 -76 172 236' : '14 6 172 154'} className={`h-[18px] w-auto ${ready ? '' : 'opacity-40'}`}>
      {bunny ? <BunnyHead /> : <TigerHead />}
    </svg>
  )
}

function Paw({ bunny, side }: { bunny: boolean; side: 'left' | 'right' }) {
  return (
    <svg viewBox="0 0 46 30" className={`absolute top-[calc(100%-var(--mascot)*0.08)] w-[26%] ${side === 'left' ? 'left-[1%]' : 'right-[1%]'}`}>
      <rect x="1" y="1" width="44" height="28" rx="14" fill={bunny ? BUNNY : TIGER} />
      <path d="M16 17 V27 M30 17 V27" stroke={INK} strokeWidth="3" strokeLinecap="round" />
    </svg>
  )
}

type MascotProps = {
  bunny: boolean
  thinking: boolean
  /** Sets `--mascot` (the width, a length) and the visible height; the rest of the head is below the edge it holds. */
  className: string
}

/** Takes no taps. The bunny's ears rise above its box, over whatever is there. */
function Mascot({ bunny, thinking, className }: MascotProps) {
  const rootRef = useRef<HTMLDivElement>(null)

  // The eyes follow a mouse. Written straight to the DOM once a frame, so moving
  // the pointer never re-renders the chat. Thinking looks up instead.
  useEffect(() => {
    const root = rootRef.current
    if (!root) return
    const look = (x: number, y: number) => {
      root.querySelector('[data-pupils]')?.setAttribute('transform', `translate(${x.toFixed(1)} ${y.toFixed(1)})`)
    }
    if (thinking && !bunny) {
      look(0, -6)
      return
    }
    look(0, 0)
    if (!window.matchMedia('(hover: hover) and (prefers-reduced-motion: no-preference)').matches) return
    let frame = 0
    function onPointerMove(event: PointerEvent) {
      if (event.pointerType !== 'mouse') return
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        const box = root!.getBoundingClientRect()
        const dx = event.clientX - (box.left + box.width / 2)
        const dy = event.clientY - (box.top + box.height / 2)
        // Full deflection (6 units) is reached about 300px away.
        const reach = Math.min(1, Math.hypot(dx, dy) / 300) * 6
        const angle = Math.atan2(dy, dx)
        look(Math.cos(angle) * reach, Math.sin(angle) * reach)
      })
    }
    window.addEventListener('pointermove', onPointerMove, { passive: true })
    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('pointermove', onPointerMove)
    }
  }, [bunny, thinking])

  return (
    <div ref={rootRef} aria-hidden="true" className={`pointer-events-none relative w-[var(--mascot)] shrink-0 ${className}`}>
      {/* Keyed, so the swap replays the pop. */}
      <div key={bunny ? 'bunny' : 'tiger'} className="mascot-pop absolute inset-0">
        {/* Cut off at the edge it holds; open above for the ears and the hop. */}
        <div className="absolute inset-x-0 bottom-0 top-[calc(var(--mascot)*-0.5)] overflow-hidden">
          <svg viewBox="0 -80 200 240" className={`absolute inset-x-0 top-[calc(var(--mascot)*0.1)] w-full ${bunny ? 'mascot-hop' : thinking ? 'mascot-think' : ''}`}>
            {bunny ? <BunnyHead /> : <TigerHead />}
          </svg>
        </div>
        <Paw bunny={bunny} side="left" />
        <Paw bunny={bunny} side="right" />
      </div>
    </div>
  )
}

export default Mascot
