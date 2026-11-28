import assert from 'node:assert/strict'
import test from 'node:test'

import { dropIndex, moveId, reconcile, shownIds } from '../plugin.js'

test('reconcile keeps stored order, drops gone ids, appends new ones', () => {
  assert.deepEqual(reconcile(['cron', 'skills', 'gone'], ['new-session', 'skills', 'cron', 'orch']),
    ['cron', 'skills', 'new-session', 'orch'])
  assert.deepEqual(reconcile(null, ['a', 'b']), ['a', 'b'])
  assert.deepEqual(reconcile(['a', 'a', 'b'], ['b', 'a']), ['a', 'b'])
})

test('shownIds: first three when collapsed, plus the active row; all when expanded', () => {
  const order = ['a', 'b', 'c', 'd', 'e']
  assert.deepEqual([...shownIds(order, false, null)], ['a', 'b', 'c'])
  assert.deepEqual([...shownIds(order, false, 'e')].sort(), ['a', 'b', 'c', 'e'])
  assert.equal(shownIds(order, true, null).size, 5)
})

test('moveId clamps and keeps every id once', () => {
  assert.deepEqual(moveId(['a', 'b', 'c'], 'c', 0), ['c', 'a', 'b'])
  assert.deepEqual(moveId(['a', 'b', 'c'], 'a', 99), ['b', 'c', 'a'])
  assert.deepEqual(moveId(['a', 'b', 'c'], 'a', -1), ['a', 'b', 'c'])
  assert.deepEqual(moveId(['a'], 'zz', 0), ['a'])
})

test('dropIndex counts midpoints above the pointer', () => {
  assert.equal(dropIndex([10, 30, 50], 0), 0)
  assert.equal(dropIndex([10, 30, 50], 31), 2)
  assert.equal(dropIndex([10, 30, 50], 99), 3)
})
