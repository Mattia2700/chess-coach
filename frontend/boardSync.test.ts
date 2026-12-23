import assert from 'node:assert/strict'
import { test } from 'node:test'
import { boardPositionConfig } from './app/boardSync.ts'

const start = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'
const e4 = 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1'
const e5 = 'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2'
const placement = (fen: string) => fen.split(' ')[0]!

test('busy input updates do not roll back an optimistic player move', () => {
  const config = boardPositionConfig({ fen: start, busy: true }, start, placement(e4))
  assert.deepEqual(config, {})
})

test('a confirmed local move updates metadata without replaying the position', () => {
  const config = boardPositionConfig({ fen: e4, busy: true, lastMove: 'e2e4' }, start, placement(e4))
  assert.equal(config.fen, undefined)
  assert.equal(config.turnColor, 'black')
  assert.deepEqual(config.lastMove, ['e2', 'e4'])
})

test('an opponent reply supplies one position update and its last-move squares', () => {
  const config = boardPositionConfig({ fen: e5, busy: true, lastMove: 'e7e5' }, e4, placement(e4))
  assert.equal(config.fen, e5)
  assert.equal(config.turnColor, 'white')
  assert.deepEqual(config.lastMove, ['e7', 'e5'])
})

test('unlocking input after an opponent reply does not resend its FEN', () => {
  const config = boardPositionConfig({ fen: e5, busy: false, lastMove: 'e7e5' }, e5, placement(e5))
  assert.equal(config.fen, undefined)
  assert.deepEqual(config.lastMove, ['e7', 'e5'])
})

test('a failed move rolls back to the authoritative position when input unlocks', () => {
  const config = boardPositionConfig({ fen: start, busy: false }, start, placement(e4))
  assert.equal(config.fen, start)
  assert.ok('lastMove' in config)
  assert.equal(config.lastMove, undefined)
})

test('undo restores the previous confirmed highlight', () => {
  const config = boardPositionConfig({ fen: e4, busy: true, lastMove: 'e2e4' }, e5, placement(e5))
  assert.equal(config.fen, e4)
  assert.deepEqual(config.lastMove, ['e2', 'e4'])
})

test('returning to a new board clears last-move highlighting', () => {
  const config = boardPositionConfig({ fen: start, busy: true }, e5, placement(e5))
  assert.equal(config.fen, start)
  assert.ok('lastMove' in config)
  assert.equal(config.lastMove, undefined)
})

test('promotion highlights use the destination square without its piece suffix', () => {
  const fen = 'Q6k/8/8/8/8/8/8/4K3 b - - 0 1'
  const config = boardPositionConfig({ fen, busy: false, lastMove: 'a7a8q' }, undefined, placement(fen))
  assert.deepEqual(config.lastMove, ['a7', 'a8'])
})
