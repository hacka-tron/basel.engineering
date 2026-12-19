import { useCallback, useEffect, useRef, useState } from 'react'
import Chat from './components/Chat'
import ArchitecturePanel, { type WorkerPod } from './components/ArchitecturePanel'
import Collapsible from './components/Collapsible'
import ContactReveal from './components/ContactReveal'
import ViewSwitch from './components/ViewSwitch'
import TopicChips from './components/TopicChips'
import { createViewNav, OTHER_VIEWS, viewFromHistoryState, type MobileView } from './lib/diagramNav'
import StatsBar from './components/StatsBar'
import { useFullNameFits } from './hooks/useFullNameFits'
import { FULL_NAME, SHORT_NAME } from './lib/headerName'
import { useMediaQuery } from './hooks/useMediaQuery'
import { DESKTOP_QUERY } from './lib/layout'
import { useRotateScreen } from './hooks/useRotateScreen'
import RotateScreen from './components/RotateScreen'
import { useStressTest } from './hooks/useStressTest'
import { realTestOver, stressStatus, type StressKind } from './lib/stressMascot'
import { architectureNodes, questionForComponent, type NodeId } from './architecture'
import { askQuestion, type RetrievalChunk } from './lib/sse'
import type { LastStats } from './lib/lastStats'
import { pickBudgetReply, retrievalOnlyReply } from './lib/budgetReplies'
import { errorReplyFor } from './lib/errorReplies'
import { holdSaveDuringRetry, planRetry, withoutFailedAttempt, type RetryPlan } from './lib/chatRetry'
import { isCanonicalIdk, pickIdkReply } from './lib/idkReplies'
import { connectClusterStream, podMapFromSnapshot } from './lib/clusterStream'
import {
  dropRetiredConversations,
  historyForRequest,
  latestQuestionAnswered,
  loadConversation,
  MAX_DISPLAY_MESSAGES,
  newMessageId,
  serializeConversation,
  storageKey,
  writeConversation,
  type ChatMessage,
} from './lib/conversation'
import { apiCorpus, CORPORA, idkCorpus, initialTopic, panelView, topicForView, topicLabel, TOPICS, type Corpus } from './lib/topics'
import projects from 'virtual:portfolio'
import PortfolioPanel from './components/PortfolioPanel'
import { questionForProject } from './lib/portfolioView'
import { selectionAnswer, selectionQuestions } from './lib/selection'
import { linkSearch, parseDeepLink } from './lib/deepLink'

const NAME_TEXT = 'font-display text-[clamp(1.375rem,1.2rem+0.6vw,1.75rem)] leading-none'

// Component and project questions are sent without history (they stay
// answer-cache eligible); Retry recognises them by their exact wording.
const SELECTION_QUESTIONS = selectionQuestions(projects.map((project) => project.title))

// Two topics (owner, 2026-10-09): About Basel, whose panel is the project grid
// ("Projects"), and About This System, whose panel is the diagram. A phone
// view belongs to its topic (option A): the switch is Chat | Projects or
// Chat | Diagram, and opening a view by any route (the switch, Back/Forward, a
// reload, a link, the stress test) also picks its topic. With no published
// project, About Basel falls back to the diagram and "See projects →" is left
// out (owner, 2026-10-02); a saved Projects history entry then reads as Chat.
const HAS_PROJECTS = projects.length > 0
const SHOWN_VIEWS = HAS_PROJECTS ? OTHER_VIEWS : OTHER_VIEWS.filter((view) => view !== 'portfolio')
// A shareable link (?project=<slug> or ?topic=...), read at load; the address bar then follows the view (lib/deepLink.ts).
const DEEP_LINK = parseDeepLink(window.location.search, projects.map((project) => project.slug))
// A reload inside a phone view restores it from its history entry; the topic
// comes from the address bar, else from that view (initialTopic).
const INITIAL_VIEW = viewFromHistoryState(window.history.state, SHOWN_VIEWS)
// The Portfolio topic's saved conversation is dropped, not merged (lib/conversation.ts).
dropRetiredConversations()

function App() {
  const [corpus, setCorpus] = useState<Corpus>(() => initialTopic(DEEP_LINK.corpus, INITIAL_VIEW, HAS_PROJECTS))
  // For callbacks created once (the view nav): the topic shown now.
  const corpusRef = useRef(corpus)
  corpusRef.current = corpus
  // Below md the topic's panel replaces the conversation in place (no overlay).
  // A reload while in a panel keeps it (its history entry survives).
  const [mobileView, setMobileView] = useState<MobileView>(INITIAL_VIEW)
  // Focus mode: below md, the header and footer slide away while the ask box
  // has focus, so the conversation keeps its room with the keyboard up.
  const [askFocused, setAskFocused] = useState(false)
  const [activeNode, setActiveNode] = useState<NodeId | null>(null)
  const [selectedNode, setSelectedNode] = useState<NodeId | null>(null)
  const [selectedProject, setSelectedProject] = useState<string | null>(DEEP_LINK.project)
  // The deep-linked project, until the visitor asks about it: a link never asks,
  // so its sheet leaves out the phone answer section instead of waiting forever.
  const [unaskedProject, setUnaskedProject] = useState<string | null>(() => {
    // A reload keeps the link; an answer already saved for it still shows.
    const project = projects.find((candidate) => candidate.slug === DEEP_LINK.project)
    return project && !latestQuestionAnswered(loadConversation('about_me'), questionForProject(project.title)) ? project.slug : null
  })
  const [nodeCacheStatus, setNodeCacheStatus] = useState<Partial<Record<NodeId, 'hit' | 'miss'>>>({})
  const [retrievedChunks, setRetrievedChunks] = useState<RetrievalChunk[]>([])
  // One conversation per corpus tab (DESIGN-002 §5.1): switching the toggle
  // swaps which conversation is shown instead of mixing the two. Restored
  // from localStorage on load; the architecture panel still starts idle.
  const [conversations, setConversations] = useState<Record<Corpus, ChatMessage[]>>(() => ({
    basel: loadConversation('about_me'),
    system: loadConversation('about_system'),
  }))
  const messages = conversations[corpus]
  const conversationsRef = useRef(conversations)
  const [isStreaming, setIsStreaming] = useState(false)
  const [lastStats, setLastStats] = useState<LastStats | null>(null)
  const [queriesServed, setQueriesServed] = useState(0)
  // The last friendly failure reply shown, so the next one is never the same.
  const lastErrorReplyRef = useRef<string | null>(null)
  const lastIdkReplyRef = useRef<string | null>(null)
  const lastBudgetReplyRef = useRef<string | null>(null)
  // Which conversation and assistant message the in-flight request writes to;
  // it stays fixed even if the visitor switches tabs mid-answer.
  const streamTargetRef = useRef<{ corpus: Corpus; messageId: string } | null>(null)
  // Last persisted form per corpus, so writes happen only when the settled
  // conversation changes (after a user message or a settled answer), never
  // per streamed token.
  const savedSignatureRef = useRef<Partial<Record<Corpus, string | null>>>({})
  const requestInFlightRef = useRef(false)
  // The question of the request in flight, so re-selecting its component does
  // not queue the same question again.
  const inFlightQuestionRef = useRef<string | null>(null)
  // The in-flight retry's reply: until it settles, the saved conversation keeps
  // the failure reply it replaces, so a reload mid-retry still offers Retry.
  const retryTargetRef = useRef<{ corpus: Corpus; messageId: string } | null>(null)
  // A component or project question asked while another answer streams: it
  // is asked (without history) once that answer finishes, unless the visitor
  // moves on first (deselects, types a question, switches topic).
  const pendingSelectionRef = useRef<{ question: string; corpus: Corpus } | null>(null)
  // A question sent while an answer streams (DESIGN-002 §6.4): the current
  // answer is stopped first, and this is asked once that stop has rendered, so
  // its history includes the stopped answer exactly as it was saved.
  const queuedAskRef = useRef<{ question: string; corpus: Corpus } | null>(null)
  const abortControllerRef = useRef<AbortController | null>(null)
  // `done.total_ms` (server-measured) spans the entire request, including
  // however long the LLM took to generate and stream the whole answer -
  // display latency should instead reflect just how fast the server started
  // responding, not how long the answer was. Measured client-side as
  // time-to-first-token, which also naturally excludes the reveal
  // animation's pacing (captured the instant a token event arrives over the
  // network, not when it's drawn on screen).
  const requestStartRef = useRef<number | null>(null)
  const firstTokenLatencyRef = useRef<number | null>(null)

  // Stress test: pod dots + backlog counter (DESIGN.md §9.4), fed by a
  // standing /api/cluster/stream connection — kept simple and always-on
  // rather than opened/closed around each stress-test click, since the
  // cluster can also scale from real (non-synthetic) traffic. The server
  // caps concurrent streams; when a connection is refused or drops,
  // lib/clusterStream.ts retries with backoff and the last pods and backlog
  // stay on screen until the next snapshot replaces them. `podsById`
  // undefined means "no cluster view available" (e.g. local dev without a
  // live Kubernetes API); ArchitecturePanel only renders pod dots when it's
  // defined, so this degrades to today's plain worker node rather than
  // showing a stuck/fake pod count.
  const [podsById, setPodsById] = useState<Record<string, WorkerPod> | undefined>(undefined)
  const [backlog, setBacklog] = useState<number | null>(null)
  const [shaking, setShaking] = useState(false)
  const shakeTimeoutRef = useRef<number | null>(null)
  const [simulatedPodCount, setSimulatedPodCount] = useState<number | null>(null)
  const [simulatedBacklog, setSimulatedBacklog] = useState<number | null>(null)
  const simulationTimerRef = useRef<number | null>(null)
  // Which stress test is running, if any: the mascot and the worker pods are
  // bunnies meanwhile, and the line under the diagram says which kind it is.
  const [stressKind, setStressKind] = useState<StressKind | null>(null)

  const playWorkers = useCallback(() => {
    if (simulationTimerRef.current !== null) window.clearInterval(simulationTimerRef.current)
    const podCounts = [1, 2, 3, 3, 3, 3, 3, 2, 2, 1]
    let frame = 0
    setSimulatedPodCount(podCounts[0])
    setSimulatedBacklog(300)
    simulationTimerRef.current = window.setInterval(() => {
      frame += 1
      if (frame >= podCounts.length) {
        if (simulationTimerRef.current !== null) window.clearInterval(simulationTimerRef.current)
        simulationTimerRef.current = null
        setSimulatedPodCount(null)
        setSimulatedBacklog(null)
        setStressKind((kind) => kind === 'simulated' ? null : kind)
        return
      }
      setSimulatedPodCount(podCounts[frame])
      setSimulatedBacklog(Math.max(0, 300 - frame * 35))
    }, 850)
  }, [])
  const stressKindRef = useRef(stressKind)
  stressKindRef.current = stressKind
  const startVisualStressTest = useCallback(() => {
    // The button is back after 9s, often before a real burst has drained. A
    // press then only shakes the screen: the real run stays on show, so the page
    // never says "nothing scales" over workers that are scaling (#227 review).
    if (stressKindRef.current === 'real') return
    setStressKind('simulated')
    playWorkers()
  }, [playWorkers])

  // A real run ends when the cluster stream shows its backlog drained
  // (lib/stressMascot.ts). A ref, so each snapshot doesn't restart the clock.
  const backlogRef = useRef(backlog)
  backlogRef.current = backlog
  useEffect(() => {
    if (stressKind !== 'real') return
    const startedAt = performance.now()
    let sawBacklog = false
    const timer = window.setInterval(() => {
      if ((backlogRef.current ?? 0) > 0) sawBacklog = true
      if (realTestOver(performance.now() - startedAt, sawBacklog, backlogRef.current)) setStressKind(null)
    }, 250)
    return () => window.clearInterval(timer)
  }, [stressKind])

  useEffect(() => {
    const disconnect = connectClusterStream({
      onSnapshot: (pods) => setPodsById(podMapFromSnapshot(pods)),
      onPod: (event) => {
        setPodsById((current) => {
          const next = { ...(current ?? {}) }
          if (event.type === 'DELETED') {
            delete next[event.pod]
          } else {
            next[event.pod] = { name: event.pod, ready: event.ready }
          }
          return next
        })
      },
      onBacklog: (event) => setBacklog(event.backlog),
      onUnavailable: () => {
        setPodsById(undefined)
        setBacklog(null)
      },
    })
    return disconnect
  }, [])

  useEffect(() => () => {
    if (shakeTimeoutRef.current !== null) window.clearTimeout(shakeTimeoutRef.current)
    if (simulationTimerRef.current !== null) window.clearInterval(simulationTimerRef.current)
  }, [])

  // The "earthquake" wow-moment: a brief, tasteful-but-noticeable screen
  // shake on every press, including a locked/cooldown one, since pressing
  // the button is the fun feedback moment regardless of whether this
  // particular click is the one that starts a new burst.
  const triggerShake = useCallback(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    if (shakeTimeoutRef.current !== null) window.clearTimeout(shakeTimeoutRef.current)
    setShaking(false)
    // Force a reflow-driven restart so back-to-back clicks each re-trigger
    // the CSS animation instead of the class no-op'ing because it's already
    // applied.
    requestAnimationFrame(() => {
      setShaking(true)
      shakeTimeoutRef.current = window.setTimeout(() => setShaking(false), 500)
    })
  }, [])

  // A real burst's pods come from the cluster stream. Where there's no
  // cluster view (local dev, or the stream is down), play the same worker
  // animation as the simulated run so a real click never looks like nothing
  // happened.
  const clusterViewRef = useRef(false)
  clusterViewRef.current = podsById !== undefined
  const startRealStressTest = useCallback(() => {
    setStressKind('real')
    if (!clusterViewRef.current) playWorkers()
  }, [playWorkers])

  // Every stress-test tap shows the diagram on mobile at once: one that starts
  // a run, and one ignored while a run is in flight or counting down (the
  // animation is still playing there). It runs before any request, so a
  // later Chat tap while the request is pending wins. A long press only shows
  // details and never taps. Refs: the nav is created further down.
  const isDesktopRef = useRef(false)
  const revealDiagramRef = useRef<(isDesktop: boolean) => void>(() => {})
  // Opening a view picks its topic and drops the other topic's selection,
  // including a selection question queued behind a streaming answer (#210
  // review: else it was asked on the topic just left). Refs and setters only,
  // so the view nav (created once) can call it.
  const followView = useCallback((view: Exclude<MobileView, 'chat'>) => {
    const topic = topicForView(view, corpusRef.current, HAS_PROJECTS)
    setCorpus(topic)
    if (topic !== 'system') setSelectedNode(null)
    if (topic !== 'basel') setSelectedProject(null)
    if (pendingSelectionRef.current && pendingSelectionRef.current.corpus !== topic) pendingSelectionRef.current = null
  }, [])
  // The stress test jumps to About This System and its diagram (owner,
  // 2026-10-09), on desktop too, where the diagram is that topic's pane.
  const onStressTap = useCallback(() => {
    if (isDesktopRef.current) followView('diagram')
    else revealDiagramRef.current(false)
  }, [followView])
  const stressTest = useStressTest(startVisualStressTest, startRealStressTest)
  const shownWorkerPods = simulatedPodCount === null
    ? podsById && Object.values(podsById)
    : Array.from({ length: simulatedPodCount }, (_, index) => ({ name: `demo-worker-${index}`, ready: true }))
  const shownBacklog = simulatedPodCount === null ? backlog : simulatedBacklog
  // Counts only from the cluster itself, never from the played animation.
  const stressText = stressStatus(stressKind, simulatedPodCount === null ? shownWorkerPods?.length : undefined, simulatedPodCount === null ? backlog : undefined)

  function handleStressTestClick() {
    // Shake on every press, immediately — the click itself is the wow
    // moment, whether or not this particular click is the one that starts a
    // new burst (a cooldown click still gets the same satisfying jolt).
    triggerShake()
    void stressTest.trigger()
  }

  // Real per-token SSE events are the source of truth for *content*, but
  // nothing paces how fast they're *shown*. A short/cached answer (or the
  // local `fake` provider, which has no artificial latency at all) can have
  // its entire text arrive within a single network read, which React can
  // even coalesce into one paint — the answer then appears all at once
  // instead of reading out like a typewriter. This buffer decouples arrival
  // from reveal: tokens land here immediately, and a fixed-cadence timer
  // drains them into the visible message a little at a time. It never
  // fabricates content — it only paces real text that has already arrived —
  // and it self-adjusts (revealing a larger fraction of a bigger backlog per
  // tick) so a genuinely slow, naturally-paced real stream is shown at
  // essentially the same speed it arrives, while a burst reads out visibly.
  useEffect(() => {
    conversationsRef.current = conversations
    for (const key of CORPORA) {
      const signature = serializeConversation(conversations[key], 0)
      if (!(key in savedSignatureRef.current)) {
        // First run: this is what was just loaded; rewriting it would only
        // push its expiry forward without any new activity.
        savedSignatureRef.current[key] = signature
        continue
      }
      if (savedSignatureRef.current[key] === signature) continue
      // A retry in flight: keep the saved copy (failed question plus its
      // failure reply) until the new reply settles; then the change is saved.
      const retry = retryTargetRef.current
      if (retry?.corpus === key && holdSaveDuringRetry(conversations[key], retry.messageId)) continue
      savedSignatureRef.current[key] = signature
      writeConversation(apiCorpus(key), signature === null ? null : serializeConversation(conversations[key]))
    }
  }, [conversations])

  // Runs after the effect above has refreshed conversationsRef, so a question
  // sent mid-answer sees the stopped answer in its history.
  useEffect(() => {
    const queued = queuedAskRef.current
    if (!queued || isStreaming || requestInFlightRef.current) return
    queuedAskRef.current = null
    handleAsk(queued.question, queued.corpus)
  })

  // Multiple browser tabs: last write wins, and a change saved in another
  // tab refreshes that conversation here unless this tab is streaming into it.
  useEffect(() => {
    function handleStorage(event: StorageEvent) {
      const changed = CORPORA.find((key) => event.key === storageKey(apiCorpus(key)))
      if (!changed || streamTargetRef.current?.corpus === changed) return
      const loaded = loadConversation(apiCorpus(changed))
      savedSignatureRef.current[changed] = serializeConversation(loaded, 0)
      setConversations((current) => ({ ...current, [changed]: loaded }))
    }
    window.addEventListener('storage', handleStorage)
    return () => window.removeEventListener('storage', handleStorage)
  }, [])

  // A random budget reply (lib/budgetReplies.ts), never the last one shown in
  // this session nor the latest one saved in this conversation.
  function nextBudgetReply(targetCorpus: Corpus, retrievalOnly = false): string {
    const saved = conversationsRef.current[targetCorpus]
      .findLast((message) => message.role === 'assistant' && message.budget)?.content
    const avoid = [lastBudgetReplyRef.current, saved]
    // A retrieval_only turn has chunks; a budget_exhausted error has none.
    const reply = retrievalOnly ? retrievalOnlyReply(targetCorpus, avoid) : pickBudgetReply(avoid)
    lastBudgetReplyRef.current = reply
    return reply
  }

  function updateStreamingMessage(update: (message: ChatMessage) => ChatMessage | null) {
    const target = streamTargetRef.current
    if (!target) return
    setConversations((current) => ({
      ...current,
      [target.corpus]: current[target.corpus].flatMap((message) => {
        if (message.id !== target.messageId) return [message]
        const next = update(message)
        return next ? [next] : []
      }),
    }))
  }

  const revealBufferRef = useRef('')
  const revealTimerRef = useRef<number | null>(null)
  const revealFinalizeRef = useRef<(() => void) | null>(null)
  const REVEAL_TICK_MS = 30

  function stopRevealLoop() {
    if (revealTimerRef.current !== null) {
      window.clearInterval(revealTimerRef.current)
      revealTimerRef.current = null
    }
  }

  function ensureRevealLoop() {
    if (revealTimerRef.current !== null) return
    revealTimerRef.current = window.setInterval(() => {
      const pending = revealBufferRef.current
      if (pending.length > 0) {
        const take = Math.max(2, Math.ceil(pending.length / 12))
        revealBufferRef.current = pending.slice(take)
        updateStreamingMessage((message) => ({ ...message, content: message.content + pending.slice(0, take) }))
        return
      }
      if (revealFinalizeRef.current) {
        const finalize = revealFinalizeRef.current
        revealFinalizeRef.current = null
        stopRevealLoop()
        finalize()
      }
    }, REVEAL_TICK_MS)
  }

  useEffect(() => () => {
    abortControllerRef.current?.abort()
    if (revealTimerRef.current !== null) window.clearInterval(revealTimerRef.current)
  }, [])

  function finishRequest() {
    setIsStreaming(false)
    setActiveNode(null)
    requestInFlightRef.current = false
    inFlightQuestionRef.current = null
    abortControllerRef.current = null
    streamTargetRef.current = null
    retryTargetRef.current = null
    const pending = pendingSelectionRef.current
    pendingSelectionRef.current = null
    if (pending) handleAsk(pending.question, pending.corpus, { sendHistory: false })
  }

  function handleAsk(question: string, targetCorpus: Corpus = corpus, { sendHistory = true, retry }: { sendHistory?: boolean; retry?: RetryPlan } = {}) {
    if (requestInFlightRef.current) return
    requestInFlightRef.current = true
    inFlightQuestionRef.current = question
    const controller = new AbortController()
    abortControllerRef.current = controller
    // Recent settled turns of this tab's conversation, read before the new
    // question is appended. Component questions are self-contained, so they
    // skip history (and so keep their answer-cache eligibility), but they are
    // still recorded in About This System's conversation for later follow-ups.
    // A retry sends what the failed request sent: the turns before its question.
    const history = sendHistory ? historyForRequest(retry ? retry.before : conversationsRef.current[targetCorpus]) : []
    const now = Date.now()
    const assistantId = newMessageId()
    streamTargetRef.current = { corpus: targetCorpus, messageId: assistantId }
    retryTargetRef.current = retry ? { corpus: targetCorpus, messageId: assistantId } : null
    setNodeCacheStatus({})
    setRetrievedChunks([])
    setActiveNode(null)
    setConversations((current) => ({
      ...current,
      // A retry keeps the failed question in place and replaces its failure
      // reply with the new answer; otherwise the question is appended.
      [targetCorpus]: (retry ? [
        ...withoutFailedAttempt(current[targetCorpus], retry.userMessageId),
        { id: assistantId, role: 'assistant', content: '', state: 'pending', createdAt: now },
      ] : [
        ...current[targetCorpus],
        { id: newMessageId(), role: 'user', content: question, createdAt: now },
        { id: assistantId, role: 'assistant', content: '', state: 'pending', createdAt: now },
      ]).slice(-MAX_DISPLAY_MESSAGES) as ChatMessage[],
    }))
    setIsStreaming(true)
    revealBufferRef.current = ''
    revealFinalizeRef.current = null
    requestStartRef.current = performance.now()
    firstTokenLatencyRef.current = null

    // Callbacks from a request the visitor already stopped are ignored; the
    // next request owns the shared refs by then.
    const isCurrent = () => abortControllerRef.current === controller

    void askQuestion(question, apiCorpus(targetCorpus), {
      onStage: (event) => {
        if (!isCurrent()) return
        setActiveNode((current) => event.status === 'start'
          ? event.node
          : current === event.node ? null : current)
        if (event.cache) {
          setNodeCacheStatus((current) => ({ ...current, [event.node]: event.cache }))
        }
      },
      onRetrieval: (event) => {
        if (!isCurrent()) return
        setRetrievedChunks(event.chunks)
        updateStreamingMessage((message) => ({
          ...message,
          ...(event.rewritten_query ? { rewrittenQuery: event.rewritten_query } : {}),
        }))
      },
      onToken: (event) => {
        if (!isCurrent()) return
        if (firstTokenLatencyRef.current === null && requestStartRef.current !== null) {
          firstTokenLatencyRef.current = Math.round(performance.now() - requestStartRef.current)
        }
        revealBufferRef.current += event.text
        ensureRevealLoop()
      },
      onDone: (event) => {
        if (!isCurrent()) return
        revealFinalizeRef.current = () => {
          // The sources didn't cover the question: swap the plain sentence for a
          // playful one (not the last shown here, nor the latest saved above).
          let idkReply: string | null = null
          if (event.abstained && event.mode === 'full') {
            const savedIdk = conversationsRef.current[targetCorpus]
              .findLast((message) => message.role === 'assistant' && message.idk)?.content
            idkReply = pickIdkReply([lastIdkReplyRef.current, savedIdk], Math.random, idkCorpus(targetCorpus))
            lastIdkReplyRef.current = idkReply
          }
          // Budget reached or LLM switched off: a budget reply replaces the answer
          // (picked once, then stored); About This System points to the chunk list.
          // Picked only when it will be shown: no answer token ever arrived.
          const noText = firstTokenLatencyRef.current === null
          const budgetReply = event.mode === 'retrieval_only' && noText ? nextBudgetReply(targetCorpus, true) : null
          updateStreamingMessage((message) => ({
            ...message,
            // Only the bare canonical sentence is swapped (never a real answer).
            ...(idkReply && isCanonicalIdk(message.content) ? { content: idkReply, idk: true } : {}),
            ...(budgetReply && !message.content ? { content: budgetReply, budget: true } : {}),
            state: event.mode === 'retrieval_only' || event.mode === 'stopped' ? event.mode : 'done',
          }))
          // No token (no answer text): keep firstTokenMs null so the footer
          // labels the whole-request time as total, not as a time to first token.
          setLastStats({
            firstTokenMs: firstTokenLatencyRef.current,
            totalMs: event.total_ms,
            cacheStatus: event.answer_cache,
          })
          setQueriesServed((current) => current + 1)
          finishRequest()
        }
        ensureRevealLoop()
      },
      onError: (event) => {
        if (!isCurrent()) return
        revealFinalizeRef.current = () => {
          // The technical detail is for developers; visitors get a chat reply.
          console.warn(`Ask request failed (${event.code}): ${event.message}`)
          // Avoid the last reply shown in this session and the latest one saved
          // in this tab (it may be right above after a reload).
          const savedReply = conversationsRef.current[targetCorpus]
            .findLast((message) => message.role === 'assistant' && message.state === 'error')?.content
          // The daily-budget failure gets a playful budget reply, marked `budget`
          // so Retry leaves it alone (retrying fails the same way until later).
          const budget = event.code === 'budget_exhausted'
          const reply = budget ? nextBudgetReply(targetCorpus) : errorReplyFor(event, [lastErrorReplyRef.current, savedReply])
          if (!budget) lastErrorReplyRef.current = reply
          // The failure becomes an assistant message marked `error`: saved with
          // the conversation, but never sent as history or counted as an answer.
          // Partial text stays visible and is marked `error` too.
          const target = streamTargetRef.current
          if (target) {
            const errorReply: ChatMessage = {
              id: newMessageId(),
              role: 'assistant',
              content: reply,
              state: 'error',
              ...(budget ? { budget: true } : {}),
              // Retry waits out the rate limit instead of hitting it again.
              ...(event.code === 'rate_limited' && event.retry_after_s && event.retry_after_s > 0
                ? { retryAt: Date.now() + event.retry_after_s * 1000 }
                : {}),
              createdAt: Date.now(),
            }
            setConversations((current) => ({
              ...current,
              [target.corpus]: current[target.corpus].flatMap((message) => {
                if (message.id !== target.messageId) return [message]
                return message.content ? [{ ...message, state: 'error' as const }, errorReply] : [errorReply]
              }).slice(-MAX_DISPLAY_MESSAGES),
            }))
          }
          finishRequest()
        }
        ensureRevealLoop()
      },
    }, controller.signal, history)
  }

  // Stop button (DESIGN-002 §6.2): aborting the fetch closes the connection,
  // which makes the server cancel generation. The partial answer is kept,
  // marked `stopped` (so it is saved and sent as history like any settled
  // answer), and the chat is immediately free for the next question.
  function handleStop() {
    const controller = abortControllerRef.current
    if (!requestInFlightRef.current || !controller) return
    const pendingText = revealBufferRef.current
    revealBufferRef.current = ''
    const finalize = revealFinalizeRef.current
    revealFinalizeRef.current = null
    stopRevealLoop()
    if (finalize) {
      // The answer already finished arriving and is only still being revealed:
      // show the rest now and settle it normally instead of calling it stopped.
      if (pendingText) updateStreamingMessage((message) => ({ ...message, content: message.content + pendingText }))
      finalize()
      return
    }
    controller.abort()
    updateStreamingMessage((message) => ({ ...message, content: message.content + pendingText, state: 'stopped' }))
    finishRequest()
  }

  // Sending while an answer streams stops that answer first (DESIGN-002 §6.4),
  // through the same path as the Stop button. The new question is asked by
  // the queued-ask effect once the stop has rendered. A component question queued
  // behind the stopped answer is dropped: the visitor's newer question wins.
  function handleSend(question: string) {
    setSelectedNode(null)
    setSelectedProject(null)
    if (!requestInFlightRef.current) {
      handleAsk(question)
      return
    }
    queuedAskRef.current = { question, corpus }
    pendingSelectionRef.current = null
    handleStop()
  }

  // Retry (DESIGN-002 §6.1 `error`): re-ask the failed question in place of its
  // failure reply. Never while a request is in flight, so it can't stack calls.
  function handleRetry() {
    if (requestInFlightRef.current) return
    const plan = planRetry(conversationsRef.current[corpus])
    if (!plan) return
    handleAsk(plan.question, corpus, { sendHistory: !SELECTION_QUESTIONS.has(plan.question), retry: plan })
  }

  // Empty diagram space, Escape, or (phones) the details panel's close
  // chevron. Only the selection clears: an answer still streaming for the
  // component keeps streaming into Chat and keeps lighting up its stages
  // (activeNode is separate). A component question queued behind that answer
  // is dropped, since the visitor just let go of it.
  const handleDeselectComponent = useCallback(() => {
    setSelectedNode(null)
    pendingSelectionRef.current = null
  }, [])

  function handleNewChat() {
    if (requestInFlightRef.current) return
    setConversations((current) => ({ ...current, [corpus]: [] }))
    setRetrievedChunks([])
    setNodeCacheStatus({})
    if (corpus === 'system') setSelectedNode(null)
    if (corpus === 'basel') setSelectedProject(null)
  }

  // Asks about a selected component or project, unless its answer is already
  // streaming (no second request) or is the topic's latest finished answer
  // (re-selecting shows it again, with no duplicate turn and no rate-limited
  // request). A failed answer is asked again (Retry also exists). Mid-answer,
  // it is queued.
  function askAboutSelection(question: string, target: Corpus) {
    if (requestInFlightRef.current) {
      pendingSelectionRef.current = inFlightQuestionRef.current === question ? null : { question, corpus: target }
    } else if (!latestQuestionAnswered(conversationsRef.current[target], question)) {
      handleAsk(question, target, { sendHistory: false })
    }
  }

  function handleInspectComponent(id: NodeId) {
    setSelectedNode(id)
    setSelectedProject(null)
    setCorpus('system')
    askAboutSelection(questionForComponent(id), 'system')
  }

  // Picking a project switches the topic to About Basel and asks
  // "Tell me about <title>", like a component tap does for About This System.
  function handleSelectProject(slug: string) {
    const project = projects.find((candidate) => candidate.slug === slug)
    if (!project) return
    setSelectedProject(slug)
    setUnaskedProject(null)
    setSelectedNode(null)
    setCorpus('basel')
    askAboutSelection(questionForProject(project.title), 'basel')
  }

  // The chevron, Escape or a tap in the strip. An answer still streaming
  // keeps streaming into Chat; only the selection clears.
  const handleDeselectProject = useCallback(() => {
    setSelectedProject(null)
    pendingSelectionRef.current = null
  }, [])
  // Matches Tailwind's `md` breakpoint (redefined in index.css so a phone held
  // sideways keeps the phone layout under the rotate screen). Drives which ArchitecturePanel / React
  // Flow instance is mounted so only one ever exists at a time — see the
  // comment above the desktop panel render below.
  const isDesktop = useMediaQuery(DESKTOP_QUERY)
  // A phone held sideways shows "turn your phone upright" instead of the app.
  // The app stays mounted underneath (hidden and inert, not unmounted), so a
  // streaming answer, the conversation and the selection survive the turn.
  const showRotateScreen = useRotateScreen()
  const showDiagramView = !isDesktop && mobileView === 'diagram'
  const showPortfolioView = !isDesktop && mobileView === 'portfolio'
  // The topic's own panel: the desktop right pane and the phone switch's second segment.
  const topicPanel = panelView(corpus, HAS_PROJECTS)
  const showOtherView = showDiagramView || showPortfolioView
  const focusMode = !isDesktop && askFocused

  // Each phone view is a history entry, so the browser's Back button (and
  // Escape, "Chat", or "Continue in chat") returns to the conversation.
  const diagramButtonRef = useRef<HTMLButtonElement | null>(null)
  const portfolioButtonRef = useRef<HTMLButtonElement | null>(null)
  const mobileViewRef = useRef(mobileView)
  mobileViewRef.current = mobileView
  const [viewNav] = useState(() => createViewNav({
    history: window.history,
    views: SHOWN_VIEWS,
    setView: (view) => {
      setMobileView(view)
      if (view !== 'chat') followView(view)
    },
    afterRender: (callback) => { requestAnimationFrame(callback) },
    focusViewToggle: (view) => (view === 'portfolio' ? portfolioButtonRef : diagramButtonRef).current?.focus(),
    // Leaving a view closes its details sheet (spec §5.5: Back closes the sheet).
    onReturnToChat: () => { setSelectedNode(null); setSelectedProject(null); pendingSelectionRef.current = null },
  }))
  const showMobileView = viewNav.showView
  isDesktopRef.current = isDesktop
  revealDiagramRef.current = viewNav.revealDiagram
  useEffect(() => {
    function handlePopState(event: PopStateEvent) {
      viewNav.handlePopState(event.state)
    }
    window.addEventListener('popstate', handlePopState)
    return () => window.removeEventListener('popstate', handlePopState)
  }, [viewNav])
  // The address bar follows the view (owner, 2026-10-08): the open project, else
  // the topic. Replaced in place, so Back doesn't step through every click; a
  // reload or a copied link opens the same view.
  // Back/Forward also re-syncs: a view entry may hold an older URL than what
  // is shown (a topic picked inside the Diagram view, then Back to Chat).
  const shownLinkRef = useRef({ corpus, project: selectedProject })
  shownLinkRef.current = { corpus, project: selectedProject }
  useEffect(() => {
    function syncAddressBar() {
      const search = linkSearch(window.location.search, shownLinkRef.current)
      if (search !== window.location.search) {
        window.history.replaceState(window.history.state, '', window.location.pathname + search + window.location.hash)
      }
    }
    syncAddressBar()
    window.addEventListener('popstate', syncAddressBar)
    return () => window.removeEventListener('popstate', syncAddressBar)
  }, [corpus, selectedProject])
  // On load, a project link (or an old ?topic=portfolio link) on a phone opens
  // the Projects view as its own history entry, so Back returns to Chat;
  // showView adds no entry when that view is already shown (a reload there, or
  // StrictMode's rerun). A topic link only picks the topic: the URL can't tell
  // Chat from a panel, and a reload keeps whichever view was shown through its
  // history entry.
  useEffect(() => {
    if (DEEP_LINK.projects && !isDesktopRef.current) viewNav.showView('portfolio')
  }, [viewNav])
  // Safety net for option A: a phone panel always belongs to the current
  // topic. Every route keeps them together; this catches the rest (say, a topic
  // picked on desktop with a panel's history entry, then the window narrowed)
  // by switching to the topic's panel in place (no extra history entry).
  useEffect(() => {
    if (!isDesktop && mobileView !== 'chat' && mobileView !== topicPanel) viewNav.showView(topicPanel)
  }, [isDesktop, mobileView, topicPanel, viewNav])
  useEffect(() => {
    if (!showOtherView) return
    document.addEventListener('keydown', viewNav.handleKeyDown)
    return () => document.removeEventListener('keydown', viewNav.handleKeyDown)
  }, [showOtherView, viewNav])

  // Leaving the ask box restores the header and footer. If a tap caused the
  // blur, wait until it is released: restoring mid-tap would slide the button
  // being tapped out from under the finger and the tap would miss it.
  const pointerDownRef = useRef(false)
  const restorePendingRef = useRef(false)
  useEffect(() => {
    function handlePointerDown() {
      pointerDownRef.current = true
    }
    function handlePointerUp() {
      pointerDownRef.current = false
      if (!restorePendingRef.current) return
      // After this gesture's click has been dispatched.
      window.setTimeout(() => {
        if (!restorePendingRef.current) return
        restorePendingRef.current = false
        setAskFocused(false)
      }, 0)
    }
    document.addEventListener('pointerdown', handlePointerDown, true)
    document.addEventListener('pointerup', handlePointerUp, true)
    document.addEventListener('pointercancel', handlePointerUp, true)
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown, true)
      document.removeEventListener('pointerup', handlePointerUp, true)
      document.removeEventListener('pointercancel', handlePointerUp, true)
    }
  }, [])
  const handleAskFocusChange = useCallback((focused: boolean) => {
    restorePendingRef.current = false
    if (focused || !pointerDownRef.current) {
      setAskFocused(focused)
    } else {
      restorePendingRef.current = true
    }
  }, [])

  // Focus rescue when the chips unmount while holding focus: on a switch to
  // Diagram or Projects view it goes to that view's toggle segment (a ref:
  // the chips call this from a commit, before any later view change); when the window widens past md
  // (chips replaced by the desktop topic nav) it goes to the nav button for the
  // current topic. Runs after the commit, so isDesktopRef and the nav are current.
  const rescueChipFocus = () => {
    const target = isDesktopRef.current
      ? navRef.current?.querySelector<HTMLButtonElement>('button[aria-pressed="true"]')
      : (mobileViewRef.current === 'portfolio' ? portfolioButtonRef : diagramButtonRef).current
    target?.focus()
  }

  const selectedAnswer = selectionAnswer(conversations.system, selectedNode ? questionForComponent(selectedNode) : null)
  const selectedProjectData = projects.find((project) => project.slug === selectedProject)
  const projectAnswer = selectionAnswer(conversations.basel, selectedProjectData ? questionForProject(selectedProjectData.title) : null)
  // Receives the first card (or the empty-state text) for "See projects →".
  const portfolioFocusRef = useRef<HTMLElement | null>(null)
  // Phones show the answer in the sheet ("Ask about this"); desktop shows it
  // in the chat column beside the pane.
  const portfolioPanel = (phone: boolean) => (
    <PortfolioPanel
      projects={projects}
      phone={phone}
      selectedSlug={selectedProject}
      answerText={phone && selectedProject !== unaskedProject ? projectAnswer : undefined}
      onSelect={handleSelectProject}
      onDeselect={handleDeselectProject}
      onContinueInChat={phone ? () => showMobileView('chat') : undefined}
      focusTargetRef={portfolioFocusRef}
    />
  )

  const headerRef = useRef<HTMLElement>(null)
  const nameMeasureRef = useRef<HTMLSpanElement>(null)
  const actionsRef = useRef<HTMLDivElement>(null)
  const navRef = useRef<HTMLElement>(null)
  // One handler for the desktop nav and the mobile topic chips. Leaving About
  // This System drops the diagram selection (only it belongs to that topic).
  const selectTopic = (next: Corpus) => {
    if (next === corpus) return
    setCorpus(next)
    if (next !== 'system') setSelectedNode(null)
    if (next !== 'basel') setSelectedProject(null)
    pendingSelectionRef.current = null
  }
  // Footer popover "See projects →" (spec §5.7): About Basel and, on phones,
  // its Projects view; an open project sheet closes, and focus moves to the
  // first card (or the empty state) once the panel has rendered.
  function handleSeeProjects() {
    selectTopic('basel')
    setSelectedProject(null)
    pendingSelectionRef.current = null
    if (!isDesktopRef.current) showMobileView('portfolio')
    requestAnimationFrame(() => portfolioFocusRef.current?.focus())
  }
  const showFullName = useFullNameFits(headerRef, nameMeasureRef, isDesktop ? [actionsRef, navRef] : [actionsRef])

  // md+ only; below md the topic is chosen with the chips above the ask box
  // (Chat view only; the Projects and Diagram views belong to their topics).
  const topicNav = (
      <nav ref={navRef} aria-label="Question topic" className="order-2 ml-6 flex items-center rounded-full bg-canvas text-[15px]">
        {TOPICS.map((topic) => (
          <button
            key={topic.value}
            type="button"
            aria-pressed={corpus === topic.value}
            onClick={() => selectTopic(topic.value)}
            className={`inline-flex min-h-11 items-center whitespace-nowrap rounded-full px-[1.125rem] font-semibold outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${corpus === topic.value ? 'bg-primary text-panel' : 'text-primary'}`}
          >
            {topic.label}
          </button>
        ))}
      </nav>
  )

  return (
    <>
    <div
      inert={showRotateScreen}
      aria-hidden={showRotateScreen || undefined}
      // --chrome-top: below md, how much of the page's top the floating header
      // covers (its 44px row plus py-2, then the 44px view switch plus 8px), so the message list and the diagram
      // start below it. 0 in focus mode, when the header slides away; the
      // paddings that use it animate with the slide.
      className={`flex h-dvh min-h-0 flex-col overflow-hidden bg-[var(--ground-panel)] font-sans text-primary on-sheet max-md:relative ${focusMode ? '' : 'max-md:[--chrome-top:7rem]'} ${shaking ? 'earthquake-shake' : ''} ${showRotateScreen ? 'invisible' : ''}`}
    >
      {/*
        Below md the header floats over the page (owner, 2026-10-01): the
        messages scroll under it. It is opaque in the ground colour and takes
        taps (nothing hidden under it can be tapped or long-pressed); below it
        hang the sheet's rounded corners (owner, 2026-12-18), pass-through.
      */}
      <Collapsible
        open={!focusMode}
        className="max-md:absolute max-md:inset-x-0 max-md:top-0 max-md:z-20"
        // Outside the clipped wrapper, so the corners ride on the closing edge
        // while the header slides away instead of being cut off.
        after={<div aria-hidden="true" className="sheet-corners pointer-events-none absolute inset-x-0 top-[calc(100%-1px)] md:hidden" />}
      >
      <div className="bg-panel pb-2 text-primary on-ground md:contents">
      <header ref={headerRef} className="relative flex shrink-0 flex-nowrap items-center gap-x-4 gap-y-0 px-4 py-2 text-primary on-ground md:min-h-[72px] md:gap-0 md:px-8 md:py-0">
        {/*
          Below md: one row, [h1 ... envelope (Copy email), GitHub] (the topic
          chips sit above the ask box in Chat view). The envelope sits directly
          left of the GitHub icon as one right-aligned pair at every width. At
          md+ the row is [h1, nav ... envelope, GitHub] (visual order via
          `order-*`).
        */}
        <h1 className={`order-1 flex min-h-11 shrink-0 items-center whitespace-nowrap md:min-h-0 ${NAME_TEXT}`}>
          {/* Screen readers always get the full name; the visible text swaps to
              the short form only when the full one would push Contact/GitHub
              off the first row (measured, see useFullNameFits). */}
          <span className="sr-only">{FULL_NAME}</span>
          <span aria-hidden="true">{showFullName ? FULL_NAME : SHORT_NAME}</span>
        </h1>
        <span ref={nameMeasureRef} aria-hidden="true" className={`pointer-events-none invisible absolute left-0 top-0 whitespace-nowrap ${NAME_TEXT}`}>{FULL_NAME}</span>
          {isDesktop && topicNav}

        <div ref={actionsRef} data-auto-margin className="order-2 ml-auto flex items-center max-md:shrink-0 md:order-3">
          <ContactReveal />
          <a
            href="https://github.com/hacka-tron/basel.engineering"
            target="_blank"
            rel="noopener noreferrer"
            aria-label="View source on GitHub"
            className="boop -mr-2.5 flex size-11 items-center justify-center rounded-full md:mr-0"
          >
            <svg viewBox="0 0 16 16" className="size-6 sm:size-7 md:size-6" fill="currentColor" aria-hidden="true">
              <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8z" />
            </svg>
          </a>
        </div>
      </header>
      <ViewSwitch
        view={mobileView}
        onViewChange={showMobileView}
        toggleRefs={{ diagram: diagramButtonRef, portfolio: portfolioButtonRef }}
        panel={topicPanel}
      />
      </div>
      </Collapsible>

      <main className="grid min-h-0 flex-1 grid-cols-1 md:grid-cols-[2fr_3fr] md:gap-6 md:px-5">
        <Chat
          corpus={corpus}
          messages={messages}
          isStreaming={isStreaming}
          onAsk={handleSend}
          onStop={handleStop}
          onRetry={handleRetry}
          onNewChat={handleNewChat}
          onInputFocusChange={handleAskFocusChange}
          stage={architectureNodes.find((node) => node.id === activeNode)?.data.label}
          stressTesting={stressKind !== null}
          replacement={showOtherView ? (
            <div className={`flex min-h-0 flex-1 flex-col overflow-hidden bg-[var(--ground-panel)] ${selectedNode || selectedProject ? '' : 'rounded-b-[1.75rem]'} pt-[var(--chrome-top,0rem)] transition-[padding-top] duration-200 ease-out motion-reduce:transition-none [&>section]:flex-1`}>
              {showPortfolioView ? portfolioPanel(true) : (
                <ArchitecturePanel
                  portrait
                  fitMinZoom={0.75}
                  activeNode={activeNode}
                  nodeCacheStatus={nodeCacheStatus}
                  retrievedChunks={retrievedChunks}
                  selectedNode={selectedNode}
                  answerText={selectedAnswer}
                  onContinueInChat={() => showMobileView('chat')}
                  onInspect={handleInspectComponent}
                  onDeselect={handleDeselectComponent}
                  workerPods={shownWorkerPods}
                  backlog={shownBacklog}
                  stressStatus={stressText}
                />
              )}
            </div>
          ) : undefined}
          inputTopic={isDesktop || showOtherView ? undefined : (
            <TopicChips value={corpus} options={TOPICS} onChange={selectTopic} onUnmountWithFocus={rescueChipFocus} />
          )}
        />
        {/*
          Each React Flow instance is mounted only where it is shown instead
          of CSS-hidden: it sets up a ResizeObserver, zoom/pan handlers, and an
          internal store on mount. Desktop mounts this one; below md the
          portrait diagram above mounts only in the diagram view. Only one
          ArchitecturePanel ever exists at a time.
        */}
        {/* The right pane follows the topic (spec 2026-10-02 §5.2; owner,
            2026-10-09): the project grid for About Basel, the diagram for About
            This System; no tabs. Only one ArchitecturePanel is ever mounted, and
            it unmounts while the grid shows (a stress test switches to About
            This System, so its workers show). */}
        {isDesktop && (topicPanel === 'portfolio'
          ? portfolioPanel(false)
          : <ArchitecturePanel fitMinZoom={0.65} activeNode={activeNode} nodeCacheStatus={nodeCacheStatus} retrievedChunks={retrievedChunks} selectedNode={selectedNode} onInspect={handleInspectComponent} onDeselect={handleDeselectComponent} workerPods={shownWorkerPods} backlog={shownBacklog} stressStatus={stressText} />)}
      </main>

      <Collapsible open={!focusMode}>
      <StatsBar
        lastStats={lastStats}
        queriesServed={queriesServed}
        onStressTest={handleStressTestClick}
        onStressTap={onStressTap}
        stressTestCooldownSeconds={stressTest.cooldownSeconds}
        stressTestSubmitting={stressTest.isSubmitting}
        stressTestCapacity={stressTest.capacity}
        stressTestRealCooldownSeconds={stressTest.realCooldownSeconds}
        onSeeProjects={HAS_PROJECTS ? handleSeeProjects : undefined}
        {...(isDesktop ? {} : {
          onNewChat: handleNewChat,
          newChatDisabled: isStreaming || messages.length === 0,
          topicLabel: topicLabel(corpus),
        })}
      />
      </Collapsible>
    </div>
    {showRotateScreen && <RotateScreen />}
    </>
  )
}

export default App
