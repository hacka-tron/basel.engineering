import assert from 'node:assert/strict'
import { test } from 'node:test'
import { realTestOver, stressStatus } from './stressMascot.ts'

test('a real test lasts until its backlog is drained', () => {
  assert.equal(realTestOver(10_000, true, 120), false)
  assert.equal(realTestOver(10_000, true, 0), true)
})

test('a burst drained at once still shows for the minimum time', () => {
  assert.equal(realTestOver(2_000, true, 0), false)
})

test('a backlog that has not been reported yet is waited for, then given up on', () => {
  assert.equal(realTestOver(10_000, false, 0), false)
  assert.equal(realTestOver(20_000, false, 0), true)
  assert.equal(realTestOver(20_000, false, null), true)
})

test('a stream lost mid-run ends at the cap, not before', () => {
  assert.equal(realTestOver(60_000, true, null), false)
  assert.equal(realTestOver(180_000, true, null), true)
})

test('the status says which kind of test it is and never guesses counts', () => {
  assert.equal(stressStatus(null, 3, 100), null)
  assert.match(stressStatus('simulated', 3, 100) ?? '', /^Simulated .*No jobs are queued/)
  assert.equal(stressStatus('real', 3, 120), 'Real stress test. 3 workers, 120 jobs left.')
  assert.equal(stressStatus('real', 1, 1), 'Real stress test. 1 worker, 1 job left.')
  assert.equal(stressStatus('real', undefined, null), 'Real stress test running.')
})
