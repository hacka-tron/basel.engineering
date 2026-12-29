import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import {
  askQuestion,
  CONNECTION_LOST_MESSAGE,
  RELEASE_GAP_RETRY_WINDOW_MS,
  type AskCallbacks,
  type RetryClock,
} from './sse.ts'

const realFetch = globalThis.fetch
afterEach(() => { globalThis.fetch = realFetch })

type Reply = () => Response

const proxy503: Reply = () => new Response('no available server', { status: 503 })
const proxy502: Reply = () => new Response('error code: 502', { status: 502 })
const refused: Reply = () => { throw new TypeError('fetch failed') }

function sse(...frames: [string, object][]): Reply {
  const body = frames.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join('')
  return () => new Response(body, { status: 200 })
}
const answer = sse(['token', { text: 'Hi' }], ['done', { total_ms: 1, mode: 'full', answer_cache: 'miss' }])

/** Serves the replies in order, repeating the last one. Returns the call count. */
function serve(...replies: Reply[]): () => number {
  let calls = 0
  globalThis.fetch = (async () => replies[Math.min(calls++, replies.length - 1)]()) as typeof fetch
  return () => calls
}

/** Time that only moves when the client waits. */
function fakeClock(): RetryClock & { waits: number[] } {
  let time = 0
  const waits: number[] = []
  return {
    waits,
    now: () => time,
    sleep: async (ms) => { waits.push(ms); time += ms },
  }
}

function recorder() {
  const seen = { tokens: '', done: 0, errors: [] as { code: string; message: string }[] }
  const callbacks: AskCallbacks = {
    onToken: (event) => { seen.tokens += event.text },
    onDone: () => { seen.done += 1 },
    onError: (event) => { seen.errors.push(event) },
  }
  return { seen, callbacks }
}

function ask(callbacks: AskCallbacks, clock?: RetryClock, signal?: AbortSignal) {
  return askQuestion('q', 'about_me', callbacks, signal, [], 1000, clock)
}

test('the retry window is 60 seconds, three times the measured gap', () => {
  assert.equal(RELEASE_GAP_RETRY_WINDOW_MS, 60_000)
})

for (const [name, failure] of [['a proxy 502', proxy502], ['a proxy 503', proxy503], ['a failed connection', refused]] as const) {
  test(`${name} is retried with growing waits, then answers`, async () => {
    const calls = serve(failure, failure, failure, answer)
    const clock = fakeClock()
    const { seen, callbacks } = recorder()
    await ask(callbacks, clock)
    assert.equal(calls(), 4)
    assert.deepEqual(clock.waits, [1000, 2000, 4000])
    assert.deepEqual(seen, { tokens: 'Hi', done: 1, errors: [] })
  })
}

for (const [name, failure, message] of [
  ['a proxy 503', proxy503, 'Request failed (503)'],
  ['a failed connection', refused, CONNECTION_LOST_MESSAGE],
] as const) {
  test(`gives up on ${name} once the window has passed`, async () => {
    const calls = serve(failure)
    const clock = fakeClock()
    const { seen, callbacks } = recorder()
    await ask(callbacks, clock)
    // The waits fill the window exactly, so the last attempt is made at its end.
    assert.equal(clock.waits.reduce((sum, ms) => sum + ms, 0), RELEASE_GAP_RETRY_WINDOW_MS)
    assert.equal(Math.max(...clock.waits), 10_000)
    assert.equal(calls(), clock.waits.length + 1)
    assert.deepEqual(seen.errors, [{ code: 'internal', message }])
  })
}

const notRetried: [string, Reply][] = [
  ['a rate limit', sse(['error', { code: 'rate_limited', message: 'slow down', retry_after_s: 5 }])],
  ['a spent budget', sse(['error', { code: 'budget_exhausted', message: 'spent' }])],
  ['an internal error event', sse(['error', { code: 'internal', message: 'no' }])],
  ['a validation error', () => Response.json({ detail: [] }, { status: 422 })],
  ["the API's own 502", () => Response.json({ detail: 'bad' }, { status: 502 })],
  ["the API's own 503", () => Response.json({ detail: 'unavailable' }, { status: 503 })],
  ['another HTTP error', () => new Response('bad gateway', { status: 500 })],
  ['a stream cut off before any text', sse(['stage', { node: 'api' }])],
  ['a stream cut off mid-answer', sse(['token', { text: 'Hi' }])],
]

for (const [name, reply] of notRetried) {
  test(`${name} is not retried`, async () => {
    const calls = serve(reply, answer)
    const clock = fakeClock()
    const { seen, callbacks } = recorder()
    await ask(callbacks, clock)
    assert.equal(calls(), 1)
    assert.deepEqual(clock.waits, [])
    assert.equal(seen.errors.length, 1)
  })
}

test('a visitor who is offline hears so at once', async (t) => {
  t.mock.getter(globalThis, 'navigator', () => ({ onLine: false }))
  const calls = serve(refused, answer)
  const { seen, callbacks } = recorder()
  await ask(callbacks, fakeClock())
  assert.equal(calls(), 1)
  assert.deepEqual(seen.errors, [{ code: 'internal', message: CONNECTION_LOST_MESSAGE }])
})

test('Stop while waiting ends at once: no further request and no error', async () => {
  const calls = serve(proxy503)
  const stop = new AbortController()
  const { seen, callbacks } = recorder()
  // The real clock: a 1 s wait that Stop must cut short.
  const started = Date.now()
  setTimeout(() => stop.abort(), 20)
  await ask(callbacks, undefined, stop.signal)
  assert.ok(Date.now() - started < 500)
  assert.equal(calls(), 1)
  assert.deepEqual(seen, { tokens: '', done: 0, errors: [] })
})

test('time spent waiting does not count against the idle watchdog', async () => {
  const calls = serve(proxy503, answer)
  const { seen, callbacks } = recorder()
  await askQuestion('q', 'about_me', callbacks, undefined, [], 100)
  assert.equal(calls(), 2)
  assert.deepEqual(seen, { tokens: 'Hi', done: 1, errors: [] })
})
