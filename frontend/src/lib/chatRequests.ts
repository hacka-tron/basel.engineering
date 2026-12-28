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
    const target = { corpus, messageId: assistant.id }
    active = { controller, question, target, retry: !!retry }
    // Read the rendered conversation before appending the new turn. Retry
    // uses the turns before the failed question, and selections skip history.
    const history = sendHistory ? historyForRequest(retry ? retry.before : deps.getMessages(corpus)) : []
    deps.setConversations((current) => ({
      ...current,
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
    // A stopped request can still deliver callbacks after another one starts.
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

  // Stop closes the fetch and keeps the partial answer as settled history.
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

  function send(question: string, corpus: Corpus) {
    if (!active) {
      ask(question, corpus)
      return
    }
    queuedAsk = { question, corpus }
    deps.takePendingSelection()
    stop()
  }

  // Called after the stopped answer has rendered, so it is in the history.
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
