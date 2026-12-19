import type { ReactNode } from 'react'
import type { Kind, Project } from '../lib/portfolio'
import { questionForProject } from '../lib/portfolioView'
import { ContinueInChat, SheetSection, SHEET_BODY, SHEET_TITLE } from './DetailsSheet'
import MarkdownBody from './MarkdownBody'

function KindBadge({ kind }: { kind: Kind }) {
  return (
    <span className={`shrink-0 rounded-lg border px-1.5 text-xs leading-[1.6] ${kind === 'freelance' ? 'border-hit/50 text-hit' : 'border-hairline text-muted'}`}>
      {kind}
    </span>
  )
}

const LINK_BUTTON = 'inline-flex min-h-11 items-center rounded-full px-5 text-[15px] font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

type ProjectDetailsProps = {
  project: Project
  /** Phones only: the streamed answer. Desktop shows it in the chat column, so the section is left out. */
  answerText?: string | null
  onContinueInChat?: () => void
  /** The Visuals section's content (the gallery); left out when the project has none. */
  visuals?: ReactNode
}

/** The portfolio sheet's sections, in the spec's order (§5.5). */
function ProjectDetails({ project, answerText, onContinueInChat, visuals }: ProjectDetailsProps) {
  const { live, code } = project.links
  return (
    <>
      <header>
        <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
          <h2 className={SHEET_TITLE}>{project.title}</h2>
          <KindBadge kind={project.kind} />
          <span className="text-[15px] text-muted">{project.year}</span>
        </div>
        <p className={`mt-2 break-words text-accent ${SHEET_BODY}`}>{project.oneLiner}</p>
      </header>

      {visuals && project.visuals.length > 0 && <SheetSection heading="Visuals">{visuals}</SheetSection>}

      <SheetSection heading="Stack & links">
        <ul aria-label="Stack" className="flex min-w-0 flex-wrap gap-1.5">
          {project.stack.map((tag, index) => (
            <li key={`${index}:${tag}`} className="max-w-full break-words rounded-xl bg-canvas px-2 py-0.5 text-[15px] text-primary">{tag}</li>
          ))}
        </ul>
        {(live || code) && (
          <div className="mt-3 flex flex-wrap gap-2">
            {live && (
              <a href={live} target="_blank" rel="noopener noreferrer" aria-label="Live site, opens in a new tab" className={`${LINK_BUTTON} boop bg-tiger text-tiger-ink`}>
                ↗ Live site
              </a>
            )}
            {code && (
              <a href={code} target="_blank" rel="noopener noreferrer" aria-label="Code, opens in a new tab" className={`${LINK_BUTTON} boop bg-canvas text-primary`}>
                {'</>'} Code
              </a>
            )}
          </div>
        )}
      </SheetSection>

      {project.body.length > 0 && (
        <SheetSection heading="About the project">
          <MarkdownBody blocks={project.body} />
        </SheetSection>
      )}

      {answerText !== undefined && (
        <SheetSection heading="Ask about this">
          <div className="max-w-[70ch] rounded-xl bg-canvas px-4 py-3">
            <p className="break-words text-sm text-accent">{questionForProject(project.title)}</p>
            <p aria-live="polite" className={`mt-2 whitespace-pre-wrap break-words text-primary ${SHEET_BODY}`}>{answerText || 'Working…'}</p>
          </div>
          {onContinueInChat && answerText && <ContinueInChat onClick={onContinueInChat} />}
        </SheetSection>
      )}
    </>
  )
}

export default ProjectDetails
