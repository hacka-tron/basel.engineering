import { planRetry, withoutFailedAttempt, type RetryPlan } from './chatRetry.ts'
import { historyForRequest, MAX_DISPLAY_MESSAGES, newMessageId, type ChatMessage } from './conversation.ts'
import type { AskCallbacks, askQuestion } from './sse.ts'
import { apiCorpus, type Corpus } from './topics.ts'

export type ReplyTarget = { corpus: Corpus; messageId: string }
export type ChatReply = {
  target: ReplyTarget
  update: (change: (message: ChatMessage) => ChatMessage) => void
  finish: () => void
}

type Ask = { question: string; corpus: Corpus }

type ChatRequestDeps = {
  getMessages: (corpus: Corpus) => ChatMessage[]
  setConversations: (update: (current: Record<Corpus, ChatMessage[]>) => Record<Corpus, ChatMessage[]>) => void
  askQuestion: typeof askQuestion
  selectionQuestions: ReadonlySet<string>
  beginReply: (reply: ChatReply) => Required<AskCallbacks>
  takeUnrevealedReply: () => { text: string; finalize: (() => void) | null }
  takePendingSelection: () => Ask | null
  onFinish: () => void
}

export function createChatRequests(deps: ChatRequestDeps) {
  let active: { controller: AbortController; question: string; target: ReplyTarget; retry: boolean } | null = null
  let queuedAsk: Ask | null = null

  function updateReply(update: (message: ChatMessage) => ChatMessage) {
    const target = active?.target
    if (!target) return
    deps.setConversations((current) => ({
      ...current,
      [target.corpus]: current[target.corpus].map((message) => message.id === target.messageId ? update(message) : message),
    }))
  }

  function ask(question: string, corpus: Corpus, { sendHistory = true, retry }: { sendHistory?: boolean; retry?: RetryPlan } = {}) {
    if (active) return
    const controller = new AbortController()
    const now = Date.now()
    const assistant: ChatMessage = {
      id: newMessageId(), role: 'assistant', content: '', state: 'pending', createdAt: now,
    }
    // Keep writing to this conversation and reply even if the visitor switches topics.
    const target = { corpus, messageId: assistant.id }
    active = { controller, question, target, retry: !!retry }
    // Read settled turns before appending the new one. A retry sends the turns
    // before the failed question. Selection questions are self-contained and
    // skip history to stay cache-eligible, but are recorded for later follow-ups.
    const history = sendHistory ? historyForRequest(retry ? retry.before : deps.getMessages(corpus)) : []
    deps.setConversations((current) => ({
      ...current,
      // Retry keeps the original user turn and replaces its failed answer.
      [corpus]: (retry ? [
        ...withoutFailedAttempt(current[corpus], retry.userMessageId),
        assistant,
      ] : [
        ...current[corpus],
        { id: newMessageId(), role: 'user', content: question, createdAt: now } satisfies ChatMessage,
        assistant,
      ]).slice(-MAX_DISPLAY_MESSAGES),
    }))
    const callbacks = deps.beginReply({ target, update: updateReply, finish })
    // A stopped request can still deliver callbacks when the next request
    // already owns the shared reply state.
    const isCurrent = () => active?.controller === controller
    void deps.askQuestion(question, apiCorpus(corpus), {
      onStage: (event) => { if (isCurrent()) callbacks.onStage(event) },
      onRetrieval: (event) => { if (isCurrent()) callbacks.onRetrieval(event) },
      onToken: (event) => { if (isCurrent()) callbacks.onToken(event) },
      onDone: (event) => { if (isCurrent()) callbacks.onDone(event) },
      onError: (event) => { if (isCurrent()) callbacks.onError(event) },
    }, controller.signal, history)
  }

  function finish() {
    active = null
    deps.onFinish()
    const pending = deps.takePendingSelection()
    if (pending) ask(pending.question, pending.corpus, { sendHistory: false })
  }

  // Stop (DESIGN-002 §6.2) aborts the fetch so the server cancels generation.
  // Keep the partial answer for saving and for the next question's history.
  function stop() {
    if (!active) return
    const { controller } = active
    const { text, finalize } = deps.takeUnrevealedReply()
    if (finalize) {
      // The server already finished. Reveal the rest and settle normally.
      if (text) updateReply((message) => ({ ...message, content: message.content + text }))
      finalize()
      return
    }
    controller.abort()
    updateReply((message) => ({ ...message, content: message.content + text, state: 'stopped' }))
    finish()
  }

  // Sending mid-answer (DESIGN-002 §6.4) uses the same Stop path. The new
  // question takes precedence over a selection waiting behind that answer.
  function send(question: string, corpus: Corpus) {
    if (!active) {
      ask(question, corpus)
      return
    }
    queuedAsk = { question, corpus }
    deps.takePendingSelection()
    stop()
  }

  // Wait for the stop to render so the next request reads the stopped answer
  // exactly as it was saved.
  function flushQueuedAsk(isStreaming: boolean) {
    if (!queuedAsk || isStreaming || active) return
    const { question, corpus } = queuedAsk
    queuedAsk = null
    ask(question, corpus)
  }

  function retry(corpus: Corpus) {
    if (active) return
    const plan = planRetry(deps.getMessages(corpus))
    if (!plan) return
    ask(plan.question, corpus, { sendHistory: !deps.selectionQuestions.has(plan.question), retry: plan })
  }

  return {
    ask, send, stop, retry, flushQueuedAsk,
    abort: () => active?.controller.abort(),
    get inFlight() { return active !== null },
    get activeQuestion() { return active?.question ?? null },
    get target() { return active?.target ?? null },
    get retryTarget() { return active?.retry ? active.target : null },
  }
}
