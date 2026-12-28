import assert from 'node:assert/strict'
import { test, type TestContext } from 'node:test'
import { Window } from 'happy-dom'
import { act, createElement, useLayoutEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import type { ChatReply } from '../lib/chatRequests.ts'
import { retryableReplyId } from '../lib/chatRetry.ts'
import { loadConversation, serializeConversation, storageKey, writeConversation, type ChatMessage, type HistoryTurn } from '../lib/conversation.ts'
import type { AskCallbacks, askQuestion } from '../lib/sse.ts'
import { useChatRequests } from './useChatRequests.ts'

const selectionQuestions = new Set<string>()
const takeUnrevealedReply = () => ({ text: '', finalize: null })
const stopRevealLoop = () => {}
const question: ChatMessage = { id: 'u1', role: 'user', content: 'What is Glassbox?', createdAt: 1 }
const failed: ChatMessage[] = [
  question,
  { id: 'a1', role: 'assistant', content: 'The connection dropped.', state: 'error', createdAt: 2 },
]

function mount(t: TestContext, saved: ChatMessage[] = []) {
  const window = new Window()
  const restoreGlobals = Object.entries({ window, document: window.document, IS_REACT_ACT_ENVIRONMENT: true })
    .map(([key, value]) => {
      const previous = Object.getOwnPropertyDescriptor(globalThis, key)
      Object.defineProperty(globalThis, key, { configurable: true, writable: true, value })
      return () => {
        if (previous) Object.defineProperty(globalThis, key, previous)
        else Reflect.deleteProperty(globalThis, key)
      }
    })
  const root = createRoot(document.createElement('div'))
  t.after(async () => {
    try {
      act(() => root.unmount())
      await window.happyDOM.close()
    } finally {
      for (const restore of restoreGlobals) restore()
    }
  })

  writeConversation('about_me', serializeConversation(saved))
  const requests: { question: string; callbacks: AskCallbacks; history: HistoryTurn[] }[] = []
  const fakeAsk: typeof askQuestion = async (question, _corpus, callbacks, _signal, history = []) => {
    requests.push({ question, callbacks, history })
  }
  let current: ReturnType<typeof useChatRequests> & { messages: ChatMessage[] }

  function Harness() {
    const [conversations, setConversations] = useState(() => ({
      basel: loadConversation('about_me'), system: loadConversation('about_system'),
    }))
    const conversationsRef = useRef(conversations)
    const pendingSelectionRef = useRef(null)
    const [isStreaming, setIsStreaming] = useState(false)
    // New functions on every render, on purpose: that must not cut off an answer.
    const onFinish = () => setIsStreaming(false)
    const beginReply = ({ update }: ChatReply): Required<AskCallbacks> => {
      setIsStreaming(true)
      return {
        onStage: () => {}, onRetrieval: () => {}, onDone: () => {}, onError: () => {},
        onToken: ({ text }) => update((message) => ({ ...message, content: message.content + text })),
      }
    }
    const chat = useChatRequests({
      corpus: 'basel', conversations, conversationsRef, setConversations, isStreaming,
      selectionQuestions, pendingSelectionRef, beginReply, takeUnrevealedReply,
      onFinish, stopRevealLoop, askQuestion: fakeAsk,
    })
    useLayoutEffect(() => {
      current = { ...chat, messages: conversations.basel }
    })
    return null
  }

  act(() => root.render(createElement(Harness)))

  function receiveStorage(messages: ChatMessage[]) {
    const key = storageKey('about_me')
    // Give the other tab's save an older timestamp so an echo changes its bytes.
    const newValue = serializeConversation(messages, Date.now() - 60_000)
    assert.ok(newValue)
    writeConversation('about_me', newValue)
    act(() => window.dispatchEvent(new window.StorageEvent('storage', { key, newValue })))
    return { received: newValue, stored: window.localStorage.getItem(key) }
  }

  return { requests, receiveStorage, get chat() { return current } }
}

test('the hook flushes a mid-answer send with the stopped answer in history', (t) => {
  const page = mount(t)
  act(() => page.chat.send(question.content))
  act(() => page.requests[0].callbacks.onToken?.({ text: 'A system that' }))
  act(() => page.chat.send('How does it work?'))

  assert.equal(page.requests.length, 2)
  assert.equal(page.requests[1].question, 'How does it work?')
  assert.deepEqual(page.requests[1].history, [
    { role: 'user', content: question.content },
    { role: 'assistant', content: 'A system that' },
  ])
})

test('the hook retries the failed question and keeps Retry available on reload', (t) => {
  const page = mount(t, failed)
  act(() => page.chat.onRetry())

  assert.deepEqual(page.requests.map((request) => request.question), [question.content])
  assert.equal(page.chat.messages.at(-1)?.state, 'pending')
  assert.equal(retryableReplyId(loadConversation('about_me')), 'a1')
})

test('the hook ignores a storage change to the conversation receiving an answer', (t) => {
  const page = mount(t)
  act(() => page.chat.send('My question'))
  act(() => page.requests[0].callbacks.onToken?.({ text: 'My answer' }))
  page.receiveStorage([question])

  assert.deepEqual(page.chat.messages.map(({ content }) => content), ['My question', 'My answer'])
})

test('the hook loads another tab’s conversation without writing it back', (t) => {
  const page = mount(t)
  const { received, stored } = page.receiveStorage([question])

  assert.equal(page.chat.messages[0]?.id, question.id)
  assert.equal(stored, received)
})

test('the hook asks a selection without history, queuing it behind a running answer', (t) => {
  const page = mount(t, [question, { id: 'a0', role: 'assistant', content: 'A system.', state: 'done', createdAt: 2 }])
  act(() => page.chat.askAboutSelection('Tell me about Glassbox', 'basel'))
  assert.deepEqual(page.requests[0].history, [])

  act(() => page.chat.askAboutSelection('Tell me about Buildpair', 'basel'))
  assert.equal(page.requests.length, 1)
  act(() => page.chat.stop())
  assert.deepEqual(page.requests.map((request) => request.question), ['Tell me about Glassbox', 'Tell me about Buildpair'])
  assert.deepEqual(page.requests[1].history, [])
})
