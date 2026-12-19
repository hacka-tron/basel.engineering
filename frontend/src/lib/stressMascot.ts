// When the mascot is a bunny (owner, 2026-12-18: the tiger turns into a bunny
// while a stress test runs), and how the page says which kind of test it is
// now that the footer's tiger/rabbit capacity icon is gone.

export type StressKind = 'real' | 'simulated'

/** A real run shows for at least this long, so a burst drained at once still reads as a run. */
const MIN_MS = 8_500
/** No backlog ever reported (no cluster view, or drained between two snapshots): stop waiting. */
const NO_BACKLOG_MS = 20_000
/** The cluster stream dropped mid-run: never leave the bunny up for good. */
const MAX_MS = 180_000

/**
 * Whether a real burst has finished, from what the cluster stream showed since
 * it started. `sawBacklog` is true once any queued job was reported. (A
 * simulated run ends with its own animation, in App.tsx.)
 */
export function realTestOver(elapsedMs: number, sawBacklog: boolean, backlog: number | null): boolean {
  if (elapsedMs < MIN_MS) return false
  if (elapsedMs >= MAX_MS) return true
  return sawBacklog ? backlog === 0 : elapsedMs >= NO_BACKLOG_MS
}

/** The line under the diagram during a test. Counts are left out when unknown, never guessed. */
export function stressStatus(kind: StressKind | null, workers?: number, backlog?: number | null): string | null {
  if (kind === null) return null
  if (kind === 'simulated') return 'Simulated stress test. No jobs are queued and nothing scales.'
  const parts = [
    ...(workers ? [`${workers} ${workers === 1 ? 'worker' : 'workers'}`] : []),
    ...(backlog ? [`${backlog} ${backlog === 1 ? 'job' : 'jobs'} left`] : []),
  ]
  return parts.length > 0 ? `Real stress test. ${parts.join(', ')}.` : 'Real stress test running.'
}
