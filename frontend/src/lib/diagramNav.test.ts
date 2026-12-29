import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createViewNav, viewFromHistoryState, type MobileView, type OtherView } from './diagramNav.ts'
import { initialTopic } from './topics.ts'

// A fake browser: a history stack, a focused element, and a frame queue.
function setup(initialState: unknown = null, views?: readonly OtherView[]) {
  const stack: unknown[] = [initialState]
  let index = 0
  let view: MobileView = 'chat'
  let focused = 'chat-segment'
  let returns = 0
  const frames: Array<() => void> = []
  const log: string[] = []
  const history = {
    get state() { return stack[index] },
    pushState(state: unknown) { stack.splice(index + 1); stack.push(state); index++; log.push('push') },
    replaceState(state: unknown) { stack[index] = state; log.push('replace') },
    back() { log.push('back') },
  }
  const nav = createViewNav({
    history,
    views,
    setView: (next) => { view = next },
    afterRender: (cb) => frames.push(cb),
    focusViewToggle: (toggle) => { focused = `${toggle}-toggle` },
    onReturnToChat: () => { returns++ },
  })
  return {
    nav, log,
    get view() { return view },
    get focused() { return focused },
    get returns() { return returns },
    focus(id: string) { focused = id },
    flush() { frames.splice(0).forEach((cb) => cb()) },
    // What the browser does for Back and Forward: move and fire popstate.
    back() { index--; nav.handlePopState(stack[index]) },
    forward() { index++; nav.handlePopState(stack[index]) },
  }
}

function openDiagram(t: ReturnType<typeof setup>) {
  t.nav.showView('diagram')
  assert.equal(t.view, 'diagram')
  t.flush()
}

test('opening the diagram pushes one history entry, not two', () => {
  const t = setup()
  openDiagram(t)
  t.nav.showView('diagram')
  assert.deepEqual(t.log, ['push'])
})

test('Chat segment returns to chat and focuses the Diagram toggle even though the Chat segment has focus', () => {
  const t = setup()
  openDiagram(t)
  t.focus('chat-segment')
  t.nav.showView('chat')
  t.back()
  t.flush()
  assert.equal(t.view, 'chat')
  assert.equal(t.focused, 'diagram-toggle')
})

test('Escape returns to chat and focuses the Diagram toggle', () => {
  const t = setup()
  openDiagram(t)
  t.focus('diagram-node')
  t.nav.handleKeyDown({ key: 'Escape', defaultPrevented: false })
  t.back()
  t.flush()
  assert.equal(t.view, 'chat')
  assert.equal(t.focused, 'diagram-toggle')
})

test('Escape is ignored when something already handled it, or for other keys', () => {
  const t = setup()
  openDiagram(t)
  t.nav.handleKeyDown({ key: 'Escape', defaultPrevented: true })
  t.nav.handleKeyDown({ key: 'Enter', defaultPrevented: false })
  assert.equal(t.view, 'diagram')
  assert.deepEqual(t.log, ['push'])
})

test('Back (popstate) returns to chat and focuses the Diagram toggle from body focus', () => {
  const t = setup()
  openDiagram(t)
  t.focus('body')
  t.back()
  t.flush()
  assert.equal(t.view, 'chat')
  assert.equal(t.focused, 'diagram-toggle')
})

test('Continue in chat returns to chat and focuses the Diagram toggle', () => {
  const t = setup()
  openDiagram(t)
  t.focus('continue-in-chat')
  t.nav.showView('chat')
  t.back()
  t.flush()
  assert.equal(t.view, 'chat')
  assert.equal(t.focused, 'diagram-toggle')
})

test('returning to chat without a diagram history entry (after a reload) still moves focus', () => {
  const t = setup()
  t.focus('chat-segment')
  t.nav.showView('chat')
  t.flush()
  assert.equal(t.view, 'chat')
  assert.equal(t.focused, 'diagram-toggle')
  assert.deepEqual(t.log, [])
})

test('going back via history.back() does not set the view until popstate fires', () => {
  const t = setup()
  openDiagram(t)
  t.nav.showView('chat')
  assert.equal(t.view, 'diagram')
  assert.deepEqual(t.log, ['push', 'back'])
})

test('revealDiagram opens the diagram on mobile once, and does nothing on desktop', () => {
  const t = setup()
  t.nav.revealDiagram(true)
  assert.equal(t.view, 'chat')
  assert.deepEqual(t.log, [])
  t.nav.revealDiagram(false)
  t.nav.revealDiagram(false)
  assert.equal(t.view, 'diagram')
  assert.deepEqual(t.log, ['push'])
  t.back()
  assert.equal(t.view, 'chat')
})

test('every way back to chat closes the details sheet exactly once', () => {
  for (const leave of ['chat-segment', 'escape', 'back'] as const) {
    const t = setup()
    openDiagram(t)
    assert.equal(t.returns, 0)
    if (leave === 'chat-segment') t.nav.showView('chat')
    if (leave === 'escape') t.nav.handleKeyDown({ key: 'Escape', defaultPrevented: false })
    t.back()
    assert.equal(t.view, 'chat')
    assert.equal(t.returns, 1, leave)
  }
  const reloaded = setup()
  reloaded.nav.showView('chat')
  assert.equal(reloaded.returns, 1)
})

test('opening Projects from Chat pushes one entry and switching panels replaces it', () => {
  const t = setup()
  t.nav.showView('projects')
  t.nav.showView('diagram')
  t.nav.showView('projects')
  assert.equal(t.view, 'projects')
  assert.deepEqual(t.log, ['push', 'replace', 'replace'])
})

test('Back always returns to chat and focuses the segment of the view that was left', () => {
  const t = setup()
  t.nav.showView('diagram')
  t.nav.showView('projects')
  t.back()
  t.flush()
  assert.equal(t.view, 'chat')
  assert.equal(t.focused, 'projects-toggle')
  assert.equal(t.returns, 1)
})

test('Forward reopens the last non-Chat view', () => {
  const t = setup()
  t.nav.showView('diagram')
  t.nav.showView('projects')
  t.back()
  t.forward()
  assert.equal(t.view, 'projects')
})

test('Escape from Projects goes back to chat and focuses the Projects toggle', () => {
  const t = setup()
  t.nav.showView('projects')
  t.nav.handleKeyDown({ key: 'Escape', defaultPrevented: false })
  t.back()
  t.flush()
  assert.equal(t.view, 'chat')
  assert.equal(t.focused, 'projects-toggle')
})

test('a reload inside Projects returns focus to the Projects toggle', () => {
  // After a reload the Projects entry is the first one the app knows about;
  // the browser's Back fires popstate with the Chat entry's (null) state.
  const t = setup({ glassboxView: 'projects' })
  t.focus('chat-segment')
  t.nav.showView('chat')
  assert.deepEqual(t.log, ['back'])
  t.nav.handlePopState(null)
  t.flush()
  assert.equal(t.view, 'chat')
  assert.equal(t.focused, 'projects-toggle')
})

test('a stress tap from Projects opens the Diagram without a second history entry', () => {
  const t = setup()
  t.nav.showView('projects')
  t.nav.revealDiagram(false)
  assert.equal(t.view, 'diagram')
  assert.deepEqual(t.log, ['push', 'replace'])
  t.back()
  assert.equal(t.view, 'chat')
})

test('unknown history states read as chat', () => {
  const t = setup({ glassboxView: 'settings' })
  t.nav.showView('chat')
  assert.equal(t.view, 'chat')
  assert.deepEqual(t.log, [])
})

test('a legacy Projects history entry restores the Projects view under About Basel', () => {
  const state = { glassboxView: 'portfolio' }
  const view = viewFromHistoryState(state)
  assert.equal(view, 'projects')
  assert.equal(initialTopic(null, view, true), 'basel')
  const t = setup()
  t.nav.handlePopState(state)
  assert.equal(t.view, 'projects')
})

test('with Projects hidden, current and legacy Projects history states read as Chat', () => {
  assert.equal(viewFromHistoryState({ glassboxView: 'projects' }, ['diagram']), 'chat')
  assert.equal(viewFromHistoryState({ glassboxView: 'portfolio' }, ['diagram']), 'chat')
  assert.equal(viewFromHistoryState({ glassboxView: 'diagram' }, ['diagram']), 'diagram')
})

test('with Projects hidden, Forward onto a legacy Projects entry returns to Chat', () => {
  const t = setup({ glassboxView: 'portfolio' }, ['diagram'])
  t.nav.handlePopState({ glassboxView: 'portfolio' })
  t.flush()
  assert.equal(t.view, 'chat')
  assert.equal(t.focused, 'diagram-toggle')
  t.nav.showView('projects')
  assert.equal(t.view, 'chat')
})
