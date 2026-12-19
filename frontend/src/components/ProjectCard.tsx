import { useId } from 'react'
import type { Project } from '../lib/portfolio'
import { initials, placeholderColors, stackPreview } from '../lib/portfolioView'

/** The project's cover, else its first visual, else a generated placeholder (decorative: the card's text names it). */
function ProjectThumb({ project, className }: { project: Project; className: string }) {
  // A cover's width/height are only intrinsic-size hints: both thumb boxes are fixed-aspect with object-cover.
  const first = project.cover ? { src: project.cover, width: 1600, height: 1000 } : project.visuals[0]
  if (first) {
    return <img src={first.src} alt="" width={first.width} height={first.height} loading="lazy" decoding="async" className={`block bg-canvas object-cover ${className}`} />
  }
  const { from, to } = placeholderColors(project.slug)
  return (
    <span
      aria-hidden="true"
      className={`flex items-center justify-center font-display text-[clamp(1.5rem,1rem+2vw,3rem)] text-white/85 ${className}`}
      style={{ backgroundImage: `linear-gradient(135deg, ${from}, ${to} 75%)` }}
    >
      {initials(project.title)}
    </span>
  )
}

type ProjectCardProps = {
  project: Project
  selected: boolean
  onPress: () => void
  /** Set on the first card so "See projects →" can focus it. */
  buttonRef?: (element: HTMLButtonElement | null) => void
}

/**
 * A grid card (a toggle button). From 390px it is a column: thumbnail, title
 * and year, the one-liner (3 lines at most), the stack in words. Below 390px (one
 * column) it is a row with a 96px wide thumbnail on the left.
 */
function ProjectCard({ project, selected, onPress, buttonRef }: ProjectCardProps) {
  const descriptionId = useId()
  const { shown, rest } = stackPreview(project.stack)
  return (
    <button
      ref={buttonRef}
      type="button"
      aria-pressed={selected}
      aria-label={`${project.title}, ${project.year}`}
      aria-describedby={descriptionId}
      onClick={onPress}
      className={`boop group flex h-full w-full min-w-0 flex-row gap-3 rounded-[1.75rem] text-left text-primary outline-none min-[390px]:flex-col min-[390px]:gap-3`}
    >
      <ProjectThumb project={project} className={`aspect-[16/10] w-24 shrink-0 self-start rounded-2xl outline-offset-2 outline-accent group-focus-visible:outline-3 min-[390px]:w-full min-[390px]:rounded-3xl md:rounded-[1.75rem] ${selected ? 'outline-3' : ''}`} />
      <span className="flex min-w-0 flex-1 flex-col gap-1.5">
        <span className="flex min-w-0 items-baseline justify-between gap-2">
          <span className={`min-w-0 break-words font-display text-[clamp(1.125rem,1rem+0.6vw,1.5rem)] leading-tight ${selected ? 'text-accent' : ''}`}>{project.title}</span>
          <span className="shrink-0 text-xs text-muted">{project.year}</span>
        </span>
        <span id={descriptionId} className="line-clamp-3 break-words text-sm leading-snug md:text-base md:leading-snug">{project.oneLiner}</span>
        <span className="break-words text-xs leading-snug text-muted md:text-sm md:leading-snug">
          {shown.join(', ')}{rest > 0 && <> <span className="whitespace-nowrap">and {rest} more</span></>}
        </span>
      </span>
    </button>
  )
}

export default ProjectCard
