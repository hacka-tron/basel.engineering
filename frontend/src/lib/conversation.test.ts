import assert from 'node:assert/strict'
import { test } from 'node:test'
import { questionForComponent } from '../architecture.ts'
import { BUDGET_REPLIES, LEGACY_BUDGET_ERROR_REPLY } from './budgetReplies.ts'
import { planRetry } from './chatRetry.ts'
import { dropRetiredConversations, historyForRequest, latestQuestionAnswered, loadConversation, serializeConversation, type ChatMessage } from './conversation.ts'
import { selectionAnswer, WAITING_FOR_ANSWER } from './selection.ts'

const now = 1_700_000_000_000
const messages: ChatMessage[] = [
  { id: 'u1', role: 'user', content: 'What did Basel build?', createdAt: now },
  { id: 'a1', role: 'assistant', content: 'A partial ans', state: 'stopped', createdAt: now },
  { id: 'u2', role: 'user', content: 'Stop this one early', createdAt: now },
  { id: 'a2', role: 'assistant', content: '', state: 'stopped', createdAt: now },
]

function withStorage(values: Record<string, string>, run: () => void) {
  const storage = {
    getItem: (key: string) => values[key] ?? null,
    setItem: (key: string, value: string) => { values[key] = value },
    removeItem: (key: string) => { delete values[key] },
  }
  const global = globalThis as { window?: unknown }
  const previous = global.window
  global.window = { localStorage: storage }
  try { run() } finally { global.window = previous }
}

test('a restored component answer with older wording prompts a fresh answer', () => {
  const question = questionForComponent('api')
  const old = question.replace('a request.', 'a request and cite the relevant sources.')
  const saved = serializeConversation([
    { id: 'u1', role: 'user', content: old, createdAt: now },
    { id: 'a1', role: 'assistant', content: 'Saved answer', state: 'done', createdAt: now },
  ], now)
  assert.ok(saved)
  withStorage({ 'glassbox:conv:v1:about_system': saved }, () => {
    const restored = loadConversation('about_system', now)
    // The sheet looks for today's wording, so it would wait, but selecting the
    // component asks right away: askAboutSelection skips only an answered question.
    assert.equal(selectionAnswer(restored, question), WAITING_FOR_ANSWER)
    assert.equal(latestQuestionAnswered(restored, question), false)
    restored.push(
      { id: 'u2', role: 'user', content: question, createdAt: now },
      { id: 'a2', role: 'assistant', content: '', state: 'pending', createdAt: now },
    )
    assert.equal(selectionAnswer(restored, question), '')
    restored[3] = { ...restored[3], content: 'Fresh answer', state: 'done' }
    assert.equal(selectionAnswer(restored, question), 'Fresh answer')
  })
})

test('a reply stopped before its first token survives a reload as stopped', () => {
  const serialized = serializeConversation(messages, now)
  assert.ok(serialized)
  withStorage({ 'glassbox:conv:v1:about_me': serialized }, () => {
    const restored = loadConversation('about_me', now)
    assert.deepEqual(restored.map((message) => [message.id, message.content, message.state]), [
      ['u1', 'What did Basel build?', undefined],
      ['a1', 'A partial ans', 'stopped'],
      ['u2', 'Stop this one early', undefined],
      ['a2', '', 'stopped'],
    ])
  })
})

test('an empty stopped reply is not sent as history (nor its question), but partial stopped text is', () => {
  assert.deepEqual(historyForRequest(messages), [
    { role: 'user', content: 'What did Basel build?' },
    { role: 'assistant', content: 'A partial ans' },
  ])
})

test('a stopped reply with empty or blank text drops its whole turn from history', () => {
  const turn = (id: string, text: string): ChatMessage[] => [
    { id: `u${id}`, role: 'user', content: `Question ${id}`, createdAt: now },
    { id: `a${id}`, role: 'assistant', content: text, state: 'stopped', createdAt: now },
  ]
  const chat = [
    ...turn('1', 'partial'),
    ...turn('2', ''),
    ...turn('3', '  \n '),
    { id: 'u4', role: 'user', content: 'Question 4', createdAt: now } as ChatMessage,
  ]
  assert.deepEqual(historyForRequest(chat), [
    { role: 'user', content: 'Question 1' },
    { role: 'assistant', content: 'partial' },
  ])
})

test('pending and empty errored replies are never saved', () => {
  const serialized = serializeConversation([
    { id: 'u', role: 'user', content: 'q', createdAt: now },
    { id: 'p', role: 'assistant', content: 'half an ans', state: 'pending', createdAt: now },
    { id: 'e', role: 'assistant', content: '', state: 'error', createdAt: now },
  ], now)
  assert.deepEqual(JSON.parse(serialized!).messages.map((message: { id: string }) => message.id), ['u'])
})

test('error replies are persisted as error but never sent as history', () => {
  const chat: ChatMessage[] = [
    { id: 'u1', role: 'user', content: 'First question', createdAt: now },
    { id: 'a1', role: 'assistant', content: 'A real answer.', state: 'done', createdAt: now },
    { id: 'u2', role: 'user', content: 'Second question', createdAt: now },
    { id: 'a2', role: 'assistant', content: 'Partial text cut', state: 'error', createdAt: now },
    { id: 'r2', role: 'assistant', content: 'Oops — something broke. Try again?', state: 'error', createdAt: now },
  ]
  const serialized = serializeConversation(chat, now)!
  withStorage({ 'glassbox:conv:v1:about_system': serialized }, () => {
    const restored = loadConversation('about_system', now)
    assert.deepEqual(restored.map((message) => [message.id, message.state]), [
      ['u1', undefined], ['a1', 'done'], ['u2', undefined], ['a2', 'error'], ['r2', 'error'],
    ])
    // The failed question is left out too, so re-sending it can't duplicate it.
    assert.deepEqual(historyForRequest(restored), [
      { role: 'user', content: 'First question' },
      { role: 'assistant', content: 'A real answer.' },
    ])
  })
})

test('re-sending a failed question (Up-arrow and Enter) never puts it in history twice', () => {
  const chat: ChatMessage[] = [
    { id: 'u1', role: 'user', content: 'First question', createdAt: now },
    { id: 'a1', role: 'assistant', content: 'A real answer.', state: 'done', createdAt: now },
    { id: 'u2', role: 'user', content: 'Tell me more', createdAt: now },
    { id: 'r2', role: 'assistant', content: 'Oops — something broke.', state: 'error', createdAt: now },
  ]
  // History for re-sending "Tell me more" is what the failed request sent.
  assert.deepEqual(historyForRequest(chat), [
    { role: 'user', content: 'First question' },
    { role: 'assistant', content: 'A real answer.' },
  ])
  // A question with no settled reply yet (still pending) is left out as well.
  assert.deepEqual(historyForRequest([...chat.slice(0, 3), { id: 'p', role: 'assistant', content: '', state: 'pending', createdAt: now }]), historyForRequest(chat))
})

test('a quirky "I don\'t know" reply is shown and saved, but history carries the canonical sentence', () => {
  const convo: ChatMessage[] = [
    { id: 'u1', role: 'user', content: 'What is his shoe size?', createdAt: now },
    { id: 'a1', role: 'assistant', content: 'Basel forgot to write that part down. Classic Basel.', state: 'done', idk: true, createdAt: now },
    { id: 'u2', role: 'user', content: 'ok what about projects', createdAt: now },
  ]
  // u2 has no reply yet, so it isn't history (it is the question being asked).
  assert.deepEqual(historyForRequest(convo), [
    { role: 'user', content: 'What is his shoe size?' },
    { role: 'assistant', content: "I don't know from what I have." },
  ])
  const serialized = serializeConversation(convo, now)!
  withStorage({ 'glassbox:conv:v1:about_me': serialized }, () => {
    const restored = loadConversation('about_me', now)
    assert.equal(restored[1].content, 'Basel forgot to write that part down. Classic Basel.')
    assert.equal(restored[1].idk, true)
    assert.equal(historyForRequest(restored)[1].content, "I don't know from what I have.")
  })
})

test('a budget reply is shown and saved, but its whole turn is left out of history', () => {
  const quirky = BUDGET_REPLIES[0]
  const convo: ChatMessage[] = [
    { id: 'u0', role: 'user', content: 'Who is Basel?', createdAt: now },
    { id: 'a0', role: 'assistant', content: 'An engineer.', state: 'done', createdAt: now },
    { id: 'u1', role: 'user', content: 'What did Basel build?', createdAt: now },
    { id: 'a1', role: 'assistant', content: quirky, state: 'retrieval_only', budget: true, createdAt: now },
    { id: 'u2', role: 'user', content: 'Tell me more', createdAt: now },
    { id: 'e2', role: 'assistant', content: BUDGET_REPLIES[1], state: 'error', budget: true, createdAt: now },
    { id: 'u3', role: 'user', content: 'And his hobbies?', createdAt: now },
    { id: 'a3', role: 'assistant', content: 'Climbing.', state: 'done', createdAt: now },
  ]
  const history = historyForRequest(convo)
  // Neither the budget question nor the invented/joke reply is sent; alternation holds.
  assert.deepEqual(history, [
    { role: 'user', content: 'Who is Basel?' },
    { role: 'assistant', content: 'An engineer.' },
    { role: 'user', content: 'And his hobbies?' },
    { role: 'assistant', content: 'Climbing.' },
  ])
  history.forEach((turn, i) => assert.equal(turn.role, i % 2 === 0 ? 'user' : 'assistant'))
  // What is shown and saved is unchanged.
  const serialized = serializeConversation(convo, now)!
  withStorage({ 'glassbox:conv:v1:about_me': serialized }, () => {
    const restored = loadConversation('about_me', now)
    assert.equal(restored[3].content, quirky)
    assert.equal(restored[3].budget, true)
    assert.equal(restored[3].state, 'retrieval_only')
    assert.equal(restored[5].content, BUDGET_REPLIES[1])
    assert.equal(restored[5].budget, true)
    assert.deepEqual(historyForRequest(restored), history)
    assert.equal(planRetry(restored.slice(0, 6)), null)
  })
})

test('a conversation whose only turn hit the budget sends no history', () => {
  const convo: ChatMessage[] = [
    { id: 'u1', role: 'user', content: 'Hi', createdAt: now },
    { id: 'a1', role: 'assistant', content: BUDGET_REPLIES[2], state: 'retrieval_only', budget: true, createdAt: now },
  ]
  assert.deepEqual(historyForRequest(convo), [])
  // A saved retrieval_only note without the flag (older saves) is left out too.
  assert.deepEqual(historyForRequest([convo[0], { ...convo[1], budget: undefined }]), [])
})

// The sentence older versions showed (and sent as history) for a retrieval_only turn.
const LEGACY_NOTE = "I can't write a full answer right now, but the sources I found for this are below — they should point you the right way."

test('the old fixed budget failure reply loads as a budget reply, so Retry stays off it', () => {
  const old = JSON.stringify({
    version: 1,
    updatedAt: now,
    messages: [
      { id: 'u', role: 'user', content: 'Hi', createdAt: now },
      { id: 'b', role: 'assistant', content: LEGACY_BUDGET_ERROR_REPLY, state: 'error', createdAt: now },
      { id: 'r', role: 'assistant', content: LEGACY_NOTE, state: 'retrieval_only', createdAt: now },
    ],
  })
  withStorage({ 'glassbox:conv:v1:about_me': old }, () => {
    const restored = loadConversation('about_me', now)
    assert.equal(restored[1].budget, true)
    assert.equal(planRetry(restored.slice(0, 2)), null)
    // An old retrieval_only note keeps its text, and history leaves its turn out.
    assert.equal(restored[2].budget, undefined)
    assert.equal(restored[2].content, LEGACY_NOTE)
    assert.deepEqual(historyForRequest(restored), [])
  })
})

test('budget and idk flags are honoured only on assistant replies', () => {
  const stored = JSON.stringify({
    version: 1,
    updatedAt: now,
    messages: [
      { id: 'u', role: 'user', content: 'Hi', budget: true, idk: true, createdAt: now },
      { id: 'u2', role: 'user', content: LEGACY_BUDGET_ERROR_REPLY, createdAt: now },
    ],
  })
  withStorage({ 'glassbox:conv:v1:about_me': stored }, () => {
    const restored = loadConversation('about_me', now)
    assert.equal(restored[0].budget, undefined)
    assert.equal(restored[0].idk, undefined)
    assert.equal(restored[1].budget, undefined)
  })
})

test('a non-boolean budget flag is rejected as corrupt', () => {
  const bad = JSON.stringify({
    version: 1,
    updatedAt: now,
    messages: [{ id: 'a', role: 'assistant', content: 'x', state: 'retrieval_only', budget: 'yes', createdAt: now }],
  })
  withStorage({ 'glassbox:conv:v1:about_me': bad }, () => {
    assert.deepEqual(loadConversation('about_me', now), [])
  })
})

test('conversations saved before the idk flag existed still load', () => {
  const old = JSON.stringify({
    version: 1,
    updatedAt: now,
    messages: [
      { id: 'a', role: 'assistant', content: "I don't know from what I have.", state: 'done', createdAt: now },
    ],
  })
  withStorage({ 'glassbox:conv:v1:about_me': old }, () => {
    const restored = loadConversation('about_me', now)
    assert.equal(restored.length, 1)
    assert.equal(restored[0].idk, undefined)
    assert.equal(historyForRequest(restored)[0].content, "I don't know from what I have.")
  })
})

test('latestQuestionAnswered: a settled answer to the latest question means re-selecting does not ask again', () => {
  const q = 'How does the Queue component work?'
  const turn = (state: ChatMessage['state'], extra: ChatMessage[] = []): ChatMessage[] => [
    { id: 'u', role: 'user', content: q, createdAt: now },
    { id: 'a', role: 'assistant', content: 'Answer', state, createdAt: now },
    ...extra,
  ]
  assert.equal(latestQuestionAnswered(turn('done'), q), true)
  assert.equal(latestQuestionAnswered(turn('retrieval_only'), q), true)
  // Failed (Retry exists), stopped early, or still streaming: ask again.
  assert.equal(latestQuestionAnswered(turn('error'), q), false)
  assert.equal(latestQuestionAnswered(turn('stopped'), q), false)
  assert.equal(latestQuestionAnswered(turn('pending'), q), false)
  // Partial text cut off by a failure, followed by the friendly failure reply.
  assert.equal(latestQuestionAnswered(turn('error', [{ id: 'e', role: 'assistant', content: 'Oops', state: 'error', createdAt: now }]), q), false)
  // Another question came after it, or there is no conversation yet.
  assert.equal(latestQuestionAnswered([...turn('done'), { id: 'u2', role: 'user', content: 'Other', createdAt: now }, { id: 'a2', role: 'assistant', content: 'x', state: 'done', createdAt: now }], q), false)
  assert.equal(latestQuestionAnswered([], q), false)
  assert.equal(latestQuestionAnswered(turn('done'), 'A different question'), false)
})

test('the retired Portfolio conversation is dropped, never merged into About Basel', () => {
  const serialized = serializeConversation(messages.slice(0, 2), now)
  assert.ok(serialized)
  const values: Record<string, string> = { 'glassbox:conv:v1:portfolio': serialized, 'glassbox:conv:v1:about_me': serialized }
  withStorage(values, () => {
    dropRetiredConversations()
    assert.deepEqual(Object.keys(values), ['glassbox:conv:v1:about_me'])
    assert.deepEqual(loadConversation('about_me', now).map((message) => message.id), ['u1', 'a1'])
  })
})

test('sources saved by older versions are dropped on load and never written back', () => {
  const old = JSON.stringify({
    version: 1,
    updatedAt: now,
    messages: [
      { id: 'u', role: 'user', content: 'Hi', createdAt: now },
      { id: 'a', role: 'assistant', content: 'Hello.', state: 'done', sources: [{ source_path: 'private/x.md', title: 'X' }], createdAt: now },
    ],
  })
  withStorage({ 'glassbox:conv:v1:about_me': old }, () => {
    const restored = loadConversation('about_me', now)
    assert.equal(restored.length, 2)
    assert.equal('sources' in restored[1], false)
    assert.doesNotMatch(serializeConversation(restored, now)!, /private\/x\.md/)
  })
})
