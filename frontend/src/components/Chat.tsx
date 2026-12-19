import { useEffect, useLayoutEffect, useRef, useState, type FormEvent, type KeyboardEvent, type MouseEvent, type ReactNode } from 'react'
import Mascot from './Mascot'
import type { ChatMessage } from '../lib/conversation'
import type { Corpus } from '../lib/topics'
import { searchedForText } from '../lib/searchedFor'
import { DESKTOP_QUERY } from '../lib/layout'
import { askButtonMode, lastSentQuestion, shouldRecallQuestion } from '../lib/askInput'
import { planRetry, retryableReplyId, retryWaitSeconds } from '../lib/chatRetry'
import { chatAnnouncement } from '../lib/chatAnnouncement'
import suggestedQuestions from '../suggested-questions.json'

// One list shared with the backend: `python -m services.glassbox.warm` asks
// these same questions to keep their answers cached (DESIGN.md §7.3).
const questions: Record<Corpus, string[]> = {
  basel: suggestedQuestions.about_me,
  system: suggestedQuestions.about_system,
}

type ChatProps = {
  corpus: Corpus
  messages: ChatMessage[]
  isStreaming: boolean
  onAsk: (question: string) => void
  onStop: () => void
  /** Re-asks the failed question of the latest failure reply. */
  onRetry: () => void
  onNewChat: () => void
  /** Below md in Chat view, the topic chips; rendered directly above the ask box. */
  inputTopic?: ReactNode
  /**
   * Shown in place of the messages (mobile diagram view). The messages stay
   * mounted underneath, so their scroll position survives the switch.
   */
  replacement?: ReactNode
  onInputFocusChange?: (focused: boolean) => void
  /** The pipeline stage running now, named under "Thinking…" while an answer is pending. */
  stage?: string
  /** A stress test is running: the tiger is a bunny. */
  stressTesting?: boolean
}

// Within this distance of the bottom counts as "at the bottom" (DESIGN-002 §6.3).
const FOLLOW_THRESHOLD_PX = 80
// Send turns into Stop in place; a double-click on Send must not stop the
// answer it just asked for.
const STOP_GUARD_MS = 400

function Chat({ corpus, messages, isStreaming, onAsk, onStop, onRetry, onNewChat, inputTopic, replacement, onInputFocusChange, stage, stressTesting = false }: ChatProps) {
  const [question, setQuestion] = useState('')
  const messagesRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  // After Up-arrow recall, put the caret at the end of the recalled text.
  const caretToEndRef = useRef(false)
  useLayoutEffect(() => {
    if (!caretToEndRef.current) return
    caretToEndRef.current = false
    const input = inputRef.current
    if (input) input.setSelectionRange(input.value.length, input.value.length)
  }, [question])
  const askedAtRef = useRef(0)
  // Smart auto-scroll (DESIGN-002 §6.3): follow new content only while the
  // visitor is at the bottom; scrolling up pauses it and offers a pill back.
  const [following, setFollowing] = useState(true)
  const [followedCorpus, setFollowedCorpus] = useState(corpus)
  if (followedCorpus !== corpus) {
    // Each tab's conversation opens at its latest message.
    setFollowedCorpus(corpus)
    setFollowing(true)
  }

  useLayoutEffect(() => {
    const container = messagesRef.current
    // An empty chat opens at its greeting, also where the questions don't all fit.
    if (container && following) container.scrollTop = messages.length === 0 ? 0 : container.scrollHeight
  }, [messages, following])

  // The list also changes height without new messages: focus mode sliding the
  // header and footer away, the keyboard, rotating, or coming back from the
  // diagram view. Stay pinned to the latest message through all of them.
  const followingRef = useRef(following)
  useEffect(() => {
    followingRef.current = following && messages.length > 0
  }, [following, messages.length])
  useEffect(() => {
    const container = messagesRef.current
    if (!container) return
    const observer = new ResizeObserver(() => {
      if (followingRef.current) container.scrollTop = container.scrollHeight
    })
    observer.observe(container)
    return () => observer.disconnect()
  }, [])

  function handleScroll() {
    const container = messagesRef.current
    if (!container) return
    setFollowing(container.scrollHeight - container.scrollTop - container.clientHeight <= FOLLOW_THRESHOLD_PX)
  }

  function handleStop() {
    if (performance.now() - askedAtRef.current < STOP_GUARD_MS) return
    onStop()
  }

  // The message list mutates on every streamed token; a live region on the
  // whole list would re-announce (or re-read) on each mutation. Instead, a
  // separate off-screen live region holds one short settled text — it's
  // empty for the whole duration of a stream (so no per-token announcements)
  // and changes in a single mutation once `isStreaming` flips false, which a
  // screen reader announces once. Stop says "Answer stopped."; an answer
  // interrupted by sending a new question says nothing (the new one is
  // already on its way); a rate-limit countdown ending on Retry says so
  // (lib/chatAnnouncement.ts).
  const lastMessage = messages[messages.length - 1]
  const [silencedReplyId, setSilencedReplyId] = useState<string | null>(null)
  const [retryReadyReplyId, setRetryReadyReplyId] = useState<string | null>(null)
  const announcement = chatAnnouncement(messages, { isStreaming, silencedReplyId, retryReadyReplyId })

  // A suggested question is asked straight away, the same way as Send.
  function handleSuggestionClick(event: MouseEvent<HTMLButtonElement>) {
    const suggestion = event.currentTarget.value
    if (isStreaming || !suggestion) return
    askedAtRef.current = performance.now()
    setFollowing(true)
    onAsk(suggestion)
  }

  // Up arrow in an empty ask box recalls this topic's last question (§6.4).
  // Never during IME composition (Up picks a candidate there; keyCode 229 is
  // Safari's composition signal), with a modifier, or once there is text.
  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    const recall = shouldRecallQuestion({
      key: event.key,
      value: event.currentTarget.value,
      caret: event.currentTarget.selectionStart,
      composing: event.nativeEvent.isComposing || event.keyCode === 229,
      modified: event.shiftKey || event.altKey || event.ctrlKey || event.metaKey,
    })
    if (!recall) return
    const last = lastSentQuestion(messages)
    if (!last) return
    event.preventDefault()
    caretToEndRef.current = true
    setQuestion(last)
  }

  // Retry shows only under the latest failure reply, never mid-request.
  const retryId = isStreaming ? null : retryableReplyId(messages)

  function handleRetry() {
    if (isStreaming) return
    const retriedQuestionId = planRetry(messages)?.userMessageId
    askedAtRef.current = performance.now()
    setFollowing(true)
    onRetry()
    // The Retry button goes away with the failure reply. On desktop keyboard
    // focus moves to the ask box. On a phone that would pop up the keyboard,
    // so focus moves to the retried question instead (focusable, tabIndex
    // -1): keyboard and screen-reader users keep their place, and the new
    // answer appears right below it.
    if (window.matchMedia(DESKTOP_QUERY).matches) {
      inputRef.current?.focus({ preventScroll: true })
    } else if (retriedQuestionId) {
      messagesRef.current?.querySelector<HTMLElement>(`[data-message-id="${CSS.escape(retriedQuestionId)}"]`)?.focus({ preventScroll: true })
    }
  }

  // While an answer streams the box stays usable: with text in it the button
  // sends (stopping the current answer first), empty it is Stop (§6.4).
  const buttonMode = askButtonMode(isStreaming, question)

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmedQuestion = question.trim()
    if (!trimmedQuestion) return
    askedAtRef.current = performance.now()
    setFollowing(true)
    // Stop-and-send: the interrupted reply is never announced.
    if (buttonMode === 'stop-and-send' && lastMessage?.role === 'assistant') setSilencedReplyId(lastMessage.id)
    onAsk(trimmedQuestion)
    setQuestion('')
  }

  return (
    <section aria-label="Chat" className="flex min-h-0 min-w-0 flex-col bg-panel md:overflow-hidden md:rounded-[2.25rem]">
      <div aria-live="polite" className="sr-only">{announcement}</div>
      {replacement}
      <div className={`relative min-h-0 flex-1 flex-col ${replacement ? 'hidden' : 'flex'}`}>
        {/* Below md the floating header covers the top --chrome-top of this list
            (App.tsx), so the top padding starts the first message below it, and
            scroll-padding keeps keyboard/screen-reader focus out from under it. */}
        <div ref={messagesRef} onScroll={handleScroll} aria-label="Messages" aria-live="off" className="flex min-h-0 flex-1 flex-col overflow-y-auto scroll-pt-[var(--chrome-top,0rem)] px-4 pb-4 pt-[calc(var(--chrome-top,0rem)+1rem)] transition-[padding-top] duration-200 ease-out motion-reduce:transition-none md:px-7 md:pb-4 md:pt-8">
          <div className="flex shrink-0 flex-col gap-4">
            {messages.map((message) => {
              const pending = message.state === 'pending'
              const stopped = message.role === 'assistant' && message.state === 'stopped'
              // A reply stopped before its first token keeps only the label.
              if (message.role === 'assistant' && !message.content && !pending && !stopped) return null
              return (
                <div
                  key={message.id}
                  data-message-id={message.id}
                  // Questions take focus after Retry on a phone (handleRetry), so
                  // they get a role and name for predictable screen-reader output
                  // and a focus ring for keyboard users (focus-visible only).
                  {...(message.role === 'user' ? { tabIndex: -1, role: 'group', 'aria-label': questionLabel(message.content) } : {})}
                  className={`flex min-w-0 max-w-[90%] flex-col gap-1.5 ${message.role === 'user' ? 'self-end rounded-[1.375rem] outline-hidden focus-visible:outline-solid focus-visible:outline-1 focus-visible:outline-offset-2 focus-visible:outline-accent' : 'self-start'}`}
                >
                  {(message.content || pending) && <div
                    // Failure replies and text cut off by a failure get a dashed border.
                    // Questions are bubbles; answers are plain text on the sheet.
                    className={`max-w-[65ch] whitespace-pre-wrap break-words text-[15px] leading-[1.6] md:text-base md:leading-[1.6] ${message.role === 'user'
                      ? 'rounded-[1.375rem] rounded-br-md bg-bubble px-4 py-2.5 text-bubble-ink'
                      : message.state === 'error' ? 'rounded-[1.375rem] border border-dashed border-muted px-4 py-3 text-muted' : 'text-primary'}`}
                  >
                    {message.content || <span className="text-muted">Thinking…{stage && <span className="block text-sm">{stage}</span>}</span>}
                  </div>}
                  {stopped && <p className="px-1 text-xs leading-relaxed text-muted">Stopped</p>}
                  {message.id === retryId && <RetryButton retryAt={message.retryAt} onRetry={handleRetry} onReady={() => setRetryReadyReplyId(message.id)} />}
                  {/* Follow-ups show the standalone query retrieval actually used (DESIGN-002 §5.2), in About This System only. */}
                  {!pending && searchedForText(corpus, message.rewrittenQuery) && (
                    <p className="break-words px-1 text-xs leading-relaxed text-muted">Searched for: {searchedForText(corpus, message.rewrittenQuery)}</p>
                  )}
                </div>
              )
            })}
          </div>
          {/* Suggested questions return whenever this tab's conversation is empty. */}
          {messages.length === 0 && <div className="shrink-0 pt-3 md:pt-0">
            <h2 className="mb-5 font-display text-[clamp(2.5rem,2rem+2vw,3.5rem)] leading-none md:mb-7">Hi, I’m Basel.</h2>
            {/* Chips wrap so every question is fully visible; 44px min tap height on mobile. */}
            <div role="group" aria-label="Suggested questions" className="flex flex-col items-start gap-2 md:gap-2.5">
              {questions[corpus].map((suggestion) => (
                <button
                  key={suggestion}
                  type="button"
                  value={suggestion}
                  onClick={handleSuggestionClick}
                  disabled={isStreaming}
                  className="boop min-h-11 max-w-full whitespace-normal rounded-[1.375rem] bg-canvas px-4 py-2 text-left text-[15px] font-medium leading-snug text-primary disabled:cursor-not-allowed disabled:text-muted md:text-base md:leading-snug"
                >
                  {suggestion}
                </button>
              ))}
            </div>
            {/* Below md the New chat control is in the footer; this keeps the
                privacy note discoverable without a row under the ask box. */}
            <p className="mt-3 text-xs leading-relaxed text-muted md:hidden">Chats are saved in this browser. New chat, at the bottom, clears this topic.</p>
          </div>}
        </div>

        {!following && messages.length > 0 && (
          <button
            type="button"
            onClick={() => setFollowing(true)}
            className="absolute bottom-3 left-1/2 inline-flex min-h-11 -translate-x-1/2 items-center rounded-full bg-canvas px-4 text-sm font-medium text-primary shadow-md transition-colors hover:text-primary md:min-h-0 md:py-1.5"
          >
            Jump to latest ↓
          </button>
        )}
      </div>

      <div className={`shrink-0 px-4 md:px-7 md:pb-5 md:pt-0 ${inputTopic ? 'pb-2' : 'py-2'}`}>
        {/* The mascot holds on to the ask box's top edge. It is full size in an
            empty chat with room to spare and peeks over the edge otherwise, so it
            never takes the conversation's space; below md it shares the topic
            chips' row. In a phone panel it only drops in for a stress test. */}
        {(!replacement || stressTesting) && (
          <div className={replacement ? 'relative flex h-0 items-end justify-end' : 'relative flex min-h-11 items-end justify-between gap-2'}>
            {!replacement && <div className="min-w-0 pb-1 md:hidden">{inputTopic}</div>}
            <Mascot
              bunny={stressTesting}
              thinking={isStreaming}
              className={`z-10 ${replacement
                ? 'h-[calc(var(--mascot)*0.5)] [--mascot:4.5rem]'
                : messages.length === 0
                  ? 'ml-auto mr-12 h-[calc(var(--mascot)*0.5)] [--mascot:5.5rem] max-[340px]:[--mascot:4rem] md:mr-[4.5rem] [@media(height>=740px)]:h-[calc(var(--mascot)*0.64)] [@media(height>=740px)]:[--mascot:8.25rem] md:[@media(height>=740px)]:[--mascot:11rem]'
                  : 'ml-auto mr-12 h-[calc(var(--mascot)*0.5)] [--mascot:5.5rem] max-[340px]:[--mascot:4rem] md:mr-[4.5rem] md:[--mascot:7.5rem]'}`}
            />
          </div>
        )}
        <form onSubmit={handleSubmit} className="flex items-center gap-2 rounded-[1.75rem] bg-canvas p-1.5 pl-5 focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-accent md:p-2.5 md:pl-6">
          <input
            ref={inputRef}
            onKeyDown={handleKeyDown}
            onFocus={() => onInputFocusChange?.(true)}
            onBlur={() => onInputFocusChange?.(false)}
            aria-label="Ask anything"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="Ask anything..."
            className="min-w-0 flex-1 bg-transparent py-2.5 text-[15px] leading-[1.6] text-primary outline-none placeholder:text-muted md:text-base md:leading-[1.6]"
          />
          {buttonMode === 'stop' ? (
            // Replaces Send while an answer streams (DESIGN-002 §6.1/§6.2).
            <button
              type="button"
              onClick={handleStop}
              aria-label="Stop answer"
              className="min-h-11 shrink-0 rounded-full bg-tiger px-4 text-sm font-semibold text-tiger-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              Stop
            </button>
          ) : (
            <button
              type="submit"
              aria-label={buttonMode === 'stop-and-send' ? 'Stop answer and send question' : 'Send question'}
              className="boop flex size-11 shrink-0 items-center justify-center rounded-full bg-tiger text-tiger-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              <svg viewBox="0 0 24 24" className="size-[22px]" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 19V5M6 11l6-6 6 6" /></svg>
            </button>
          )}
        </form>
        {/* Desktop only; below md New chat sits in the footer after the stats. */}
        <p className="mt-3 hidden flex-wrap items-center gap-x-1 pl-2 text-sm text-muted md:flex">
          Chats are saved in this browser.{' '}
          <button
            type="button"
            onClick={onNewChat}
            disabled={isStreaming || messages.length === 0}
            className="-my-2.5 inline-flex min-h-11 items-center rounded-xl px-1 text-sm font-semibold text-primary underline underline-offset-2 transition-colors hover:text-primary disabled:cursor-not-allowed disabled:font-normal disabled:text-muted disabled:no-underline md:my-0 md:min-h-0 md:px-0"
          >
            New chat
          </button>{' '}
          clears it.
        </p>
      </div>
    </section>
  )
}

// Accessible name of a question in the message list ("Your question: ..."),
// shortened so a long question is not read twice in full.
const QUESTION_LABEL_MAX_CHARS = 80
function questionLabel(content: string): string {
  const text = content.replace(/\s+/g, ' ').trim()
  const short = text.length > QUESTION_LABEL_MAX_CHARS ? `${text.slice(0, QUESTION_LABEL_MAX_CHARS - 1).trimEnd()}…` : text
  return `Your question: ${short}`
}

/**
 * Retry under a failure reply. After a rate limit it stays disabled, counting
 * down, until the server's retry-after has passed, so it never re-hits the
 * limit. Mounted with the failure reply, so its clock starts fresh.
 */
function RetryButton({ retryAt, onRetry, onReady }: { retryAt?: number; onRetry: () => void; onReady: () => void }) {
  const [now, setNow] = useState(() => Date.now())
  const wait = retryWaitSeconds(retryAt, now)
  const onReadyRef = useRef(onReady)
  useEffect(() => {
    onReadyRef.current = onReady
  }, [onReady])
  useEffect(() => {
    // Counts down only while there is a wait; its end is announced once.
    if (retryAt === undefined || retryAt <= Date.now()) return
    const timer = window.setInterval(() => {
      const current = Date.now()
      setNow(current)
      if (current >= retryAt) {
        window.clearInterval(timer)
        onReadyRef.current()
      }
    }, 1000)
    return () => window.clearInterval(timer)
  }, [retryAt])
  return (
    <button
      type="button"
      onClick={() => { if (wait === 0) onRetry() }}
      disabled={wait > 0}
      aria-label={wait > 0 ? `Retry question, available in ${wait} seconds` : 'Retry question'}
      className="inline-flex min-h-11 items-center gap-1.5 self-start rounded-full bg-canvas px-4 text-sm font-medium text-primary transition-colors hover:text-primary focus-visible:text-primary disabled:cursor-not-allowed disabled:hover:text-muted md:min-h-0 md:py-1.5"
    >
      <span aria-hidden="true">↻</span>
      {wait > 0 ? `Retry in ${wait}s` : 'Retry'}
    </button>
  )
}

export default Chat
