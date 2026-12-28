import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react'
import { createChatPersistence } from '../lib/chatPersistence.ts'
import { createChatRequests } from '../lib/chatRequests.ts'
import { latestQuestionAnswered, loadConversation, storageKey, writeConversation, type ChatMessage } from '../lib/conversation.ts'
import { askQuestion as streamQuestion } from '../lib/sse.ts'
import { apiCorpus, CORPORA, type Corpus } from '../lib/topics.ts'

type RequestDeps = Parameters<typeof createChatRequests>[0]
type Options = Pick<RequestDeps, 'setConversations' | 'selectionQuestions' | 'beginReply' | 'takeUnrevealedReply' | 'onFinish'> & {
  corpus: Corpus
  conversations: Record<Corpus, ChatMessage[]>
  conversationsRef: RefObject<Record<Corpus, ChatMessage[]>>
  isStreaming: boolean
  pendingSelectionRef: RefObject<ReturnType<RequestDeps['takePendingSelection']>>
  stopRevealLoop: () => void
  askQuestion?: RequestDeps['askQuestion']
}

export function useChatRequests({
  corpus, conversations, conversationsRef, setConversations, isStreaming,
  selectionQuestions, pendingSelectionRef, beginReply, takeUnrevealedReply,
  onFinish, stopRevealLoop, askQuestion = streamQuestion,
}: Options) {
  const chatRef = useRef<ReturnType<typeof createChatRequests> | null>(null)
  // The request object lives as long as the page: building a new one would cut
  // off the running answer. So it reads the page's callbacks when they are
  // called, and a callback that changes between renders is harmless.
  const latest = useRef({ beginReply, takeUnrevealedReply, onFinish, stopRevealLoop })
  useLayoutEffect(() => {
    latest.current = { beginReply, takeUnrevealedReply, onFinish, stopRevealLoop }
  })
  // Set up before the first interaction. Each request receives its topic from
  // its caller.
  useLayoutEffect(() => {
    const chat = createChatRequests({
      getMessages: (topic) => conversationsRef.current[topic],
      setConversations,
      askQuestion,
      selectionQuestions,
      beginReply: (reply) => latest.current.beginReply(reply),
      takeUnrevealedReply: () => latest.current.takeUnrevealedReply(),
      takePendingSelection: () => {
        const pending = pendingSelectionRef.current
        pendingSelectionRef.current = null
        return pending
      },
      onFinish: () => latest.current.onFinish(),
    })
    chatRef.current = chat
    return () => {
      chatRef.current = null
      chat.abort()
      latest.current.stopRevealLoop()
    }
  }, [conversationsRef, setConversations, askQuestion, selectionQuestions, pendingSelectionRef])

  const [chatPersistence] = useState(() => createChatPersistence(writeConversation))
  useEffect(() => {
    conversationsRef.current = conversations
    chatPersistence.save(conversations, chatRef.current?.retryTarget ?? null)
  }, [chatPersistence, conversations, conversationsRef])

  // Runs after the effect above has refreshed conversationsRef, so a question
  // sent mid-answer sees the stopped answer in its history.
  useEffect(() => {
    chatRef.current?.flushQueuedAsk(isStreaming)
  })

  // Multiple browser tabs: last write wins, and a change saved in another
  // tab refreshes that conversation here unless this tab is streaming into it.
  useEffect(() => {
    function handleStorage(event: StorageEvent) {
      const changed = CORPORA.find((key) => event.key === storageKey(apiCorpus(key)))
      if (!changed || chatRef.current?.target?.corpus === changed) return
      const loaded = loadConversation(apiCorpus(changed))
      chatPersistence.remember(changed, loaded)
      setConversations((current) => ({ ...current, [changed]: loaded }))
    }
    window.addEventListener('storage', handleStorage)
    return () => window.removeEventListener('storage', handleStorage)
  }, [chatPersistence, setConversations])

  // Asks about a selected component or project, unless its answer is already
  // streaming (no second request) or is the topic's latest finished answer
  // (re-selecting shows it again, with no duplicate turn and no rate-limited
  // request). A failed answer is asked again (Retry also exists). Mid-answer,
  // it is queued.
  function askAboutSelection(question: string, target: Corpus) {
    const chat = chatRef.current
    if (!chat) return
    if (chat.inFlight) {
      pendingSelectionRef.current = chat.activeQuestion === question ? null : { question, corpus: target }
    } else if (!latestQuestionAnswered(conversationsRef.current[target], question)) {
      chat.ask(question, target, { sendHistory: false })
    }
  }

  return {
    askAboutSelection,
    send: (question: string) => chatRef.current?.send(question, corpus),
    stop: () => chatRef.current?.stop(),
    onRetry: () => chatRef.current?.retry(corpus),
    isInFlight: () => chatRef.current?.inFlight ?? false,
  }
}
