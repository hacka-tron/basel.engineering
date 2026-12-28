import assert from 'node:assert/strict'
import { test } from 'node:test'
import { questionForComponent } from '../architecture.ts'
import { createChatPersistence } from './chatPersistence.ts'
import { createChatRequests } from './chatRequests.ts'
import { retryableReplyId } from './chatRetry.ts'
import { serializeConversation, type ApiCorpus, type ChatMessage, type HistoryTurn } from './conversation.ts'
import { questionForProject } from './portfolioView.ts'
import { selectionQuestions } from './selection.ts'
import type { AskCallbacks } from './sse.ts'
import type { Corpus } from './topics.ts'

const settled: ChatMessage[] = [
  { id: 'u1', role: 'user', content: 'What did Basel build?', createdAt: 1 },
  { id: 'a1', role: 'assistant', content: 'Glassbox.', state: 'done', createdAt: 2 },
]
const failed: ChatMessage[] = [
  ...settled,
  { id: 'u2', role: 'user', content: 'Tell me more', createdAt: 3 },
  { id: 'a2', role: 'assistant', content: 'A partial answer', state: 'error', createdAt: 4 },
  { id: 'e2', role: 'assistant', content: 'The connection dropped.', state: 'error', createdAt: 5 },
]
const done = { mode: 'full', total_ms: 20, answer_cache: 'miss' } as const

function setup(initial: Partial<Record<Corpus, ChatMessage[]>> = {}) {
  let conversations: Record<Corpus, ChatMessage[]> = { basel: [], system: [], ...initial }
  let rendered = conversations
  let bufferedText = ''
  let finalizeReply: (() => void) | null = null
  let pendingSelection: { question: string; corpus: Corpus } | null = null
  const calls: { question: string; corpus: ApiCorpus; callbacks: AskCallbacks; signal?: AbortSignal; history: HistoryTurn[] }[] = []
  const writes: { corpus: ApiCorpus; value: string | null }[] = []
  const persisted = new Map<ApiCorpus, string | null>([
    ['about_me', serializeConversation(conversations.basel)],
    ['about_system', serializeConversation(conversations.system)],
  ])
  const persistence = createChatPersistence((corpus, value) => {
    writes.push({ corpus, value })
    persisted.set(corpus, value)
  })
  const events: string[] = []
  const chat = createChatRequests({
    getMessages: (corpus) => rendered[corpus],
    setConversations: (update) => { conversations = update(conversations) },
    askQuestion: async (question, corpus, callbacks, signal, history = []) => {
      calls.push({ question, corpus, callbacks, signal, history })
    },
    selectionQuestions: selectionQuestions(['Glassbox']),
    beginReply: ({ update, finish }) => ({
      onStage: () => { events.push('stage') },
      onRetrieval: ({ rewritten_query }) => {
        events.push('retrieval')
        update((message) => ({ ...message, rewrittenQuery: rewritten_query }))
      },
      onToken: ({ text }) => {
        events.push('token')
        update((message) => ({ ...message, content: message.content + text }))
      },
      onDone: () => {
        events.push('done')
        const finalize = () => {
          update((message) => ({ ...message, state: 'done' }))
          finish()
        }
        if (bufferedText) finalizeReply = finalize
        else finalize()
      },
      onError: () => { events.push('error') },
    }),
    takeUnrevealedReply: () => {
      const reply = { text: bufferedText, finalize: finalizeReply }
      bufferedText = ''
      finalizeReply = null
      return reply
    },
    takePendingSelection: () => {
      const pending = pendingSelection
      pendingSelection = null
      return pending
    },
    onFinish: () => {},
  })

  // State updates are visible to effects only after a render, as in App.
  function render(isStreaming = chat.inFlight) {
    rendered = conversations
    persistence.save(rendered, chat.retryTarget)
    chat.flushQueuedAsk(isStreaming)
  }
  render()

  return {
    chat, calls, writes, persisted, events, render,
    messages: (corpus: Corpus) => conversations[corpus],
    setBufferedText: (text: string) => { bufferedText = text },
    queueSelection: (question: string, corpus: Corpus) => { pendingSelection = { question, corpus } },
  }
}

test('sending mid-stream queues the question until the stopped answer renders, then asks once', () => {
  const { chat, calls, messages, render, setBufferedText, queueSelection } = setup()
  chat.send('What did Basel build?', 'basel')
  render()
  calls[0].callbacks.onToken?.({ text: 'He built ' })
  setBufferedText('Glassbox.')
  queueSelection(questionForComponent('queue'), 'system')

  chat.send('How did it work?', 'basel')
  assert.equal(calls[0].signal?.aborted, true)
  assert.equal(messages('basel').at(-1)?.state, 'stopped')
  chat.flushQueuedAsk(true)
  assert.equal(calls.length, 1)

  render()
  assert.equal(calls.length, 2)
  assert.equal(calls[1].question, 'How did it work?')
  assert.equal(calls[1].corpus, 'about_me')
  assert.deepEqual(calls[1].history, [
    { role: 'user', content: 'What did Basel build?' },
    { role: 'assistant', content: 'He built Glassbox.' },
  ])
  calls[1].callbacks.onDone?.(done)
  render()
  render()
  assert.equal(calls.length, 2)
})

test('late callbacks from an aborted answer cannot write into a new conversation', () => {
  const { chat, calls, events, messages, render } = setup()
  chat.send('What did Basel build?', 'basel')
  render()
  const previous = calls[0].callbacks
  chat.send('How does the queue work?', 'system')
  render()
  assert.equal(calls[1].corpus, 'about_system')

  previous.onStage?.({ request_id: 'old', seq: 1, node: 'queue', status: 'start', t_ms: 10 })
  previous.onRetrieval?.({ chunks: [], rewritten_query: 'Old rewrite' })
  previous.onToken?.({ text: 'Late Basel answer' })
  previous.onDone?.(done)
  previous.onError?.({ code: 'internal', message: 'Old failure' })
  assert.equal(messages('system').at(-1)?.content, '')
  assert.deepEqual(events, [])
  assert.equal(chat.inFlight, true)

  calls[1].callbacks.onToken?.({ text: 'It uses Redis Streams.' })
  calls[1].callbacks.onDone?.(done)
  assert.equal(messages('system').at(-1)?.content, 'It uses Redis Streams.')
  assert.equal(messages('basel').at(-1)?.state, 'stopped')
})

test('a component question queued during an answer starts after it finishes, without history', () => {
  const { chat, calls, render, queueSelection } = setup({ system: settled })
  chat.send('How does the system work?', 'system')
  render()
  const question = questionForComponent('queue')
  queueSelection(question, 'system')
  assert.equal(calls.length, 1)

  calls[0].callbacks.onDone?.(done)
  assert.equal(calls.length, 2)
  assert.equal(calls[1].question, question)
  assert.equal(calls[1].corpus, 'about_system')
  assert.deepEqual(calls[1].history, [])
})

test('stopping during reveal shows the full answer and settles it as done', () => {
  const { chat, calls, messages, setBufferedText } = setup()
  chat.send('What did Basel build?', 'basel')
  calls[0].callbacks.onToken?.({ text: 'He built ' })
  setBufferedText('Glassbox.')
  calls[0].callbacks.onDone?.(done)
  assert.equal(messages('basel').at(-1)?.state, 'pending')

  chat.stop()
  assert.equal(messages('basel').at(-1)?.state, 'done')
  assert.equal(messages('basel').at(-1)?.content, 'He built Glassbox.')
  assert.equal(calls[0].signal?.aborted, false)
  assert.equal(chat.inFlight, false)
})

test('retry sends the failed question once with its prior history and keeps the original user turn', () => {
  const { chat, calls, messages } = setup({ basel: failed })
  chat.retry('basel')
  chat.retry('basel') // A second click before React renders the pending reply.

  assert.equal(calls.length, 1)
  assert.equal(calls[0].question, 'Tell me more')
  assert.equal(calls[0].corpus, 'about_me')
  assert.deepEqual(calls[0].history, [
    { role: 'user', content: 'What did Basel build?' },
    { role: 'assistant', content: 'Glassbox.' },
  ])
  assert.deepEqual(messages('basel').slice(0, -1), failed.slice(0, 3))
  assert.equal(messages('basel').at(-1)?.state, 'pending')
})

test('component and project questions retry without history despite earlier turns', () => {
  const selections = [
    { corpus: 'system', question: questionForComponent('queue') },
    { corpus: 'basel', question: questionForProject('Glassbox') },
  ] as const
  for (const { corpus, question } of selections) {
    const { chat, calls } = setup({
      [corpus]: [...settled, { ...failed[2], content: question }, failed[4]],
    })
    chat.retry(corpus)
    assert.equal(calls.length, 1)
    assert.equal(calls[0].question, question)
    assert.deepEqual(calls[0].history, [])
  }
})

test('saving during a retry keeps the old failure until the replacement answer settles', () => {
  const { chat, calls, persisted, writes, render } = setup({ basel: failed })
  chat.retry('basel')
  render()
  calls[0].callbacks.onToken?.({ text: 'The new answer.' })
  render()
  assert.equal(writes.length, 0)
  const saved = () => JSON.parse(persisted.get('about_me')!).messages as ChatMessage[]
  assert.equal(retryableReplyId(saved()), 'e2')

  calls[0].callbacks.onDone?.(done)
  render()
  render()
  assert.equal(writes.length, 1)
  assert.equal(writes[0].corpus, 'about_me')
  const messages = saved()
  assert.deepEqual(messages.slice(0, -1), failed.slice(0, 3))
  assert.equal(messages.at(-1)?.content, 'The new answer.')
  assert.equal(messages.at(-1)?.state, 'done')
})
