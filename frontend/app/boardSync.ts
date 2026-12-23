import type { Config } from 'chessground/config'
import type { Key } from 'chessground/types'

interface BoardPosition {
  fen: string
  busy?: boolean
  lastMove?: string
}

export function boardPositionConfig(position: BoardPosition, previousFen: string | undefined, displayedFen: string): Config {
  if (position.busy && position.fen === previousFen) return {}
  const config: Config = {
    turnColor: position.fen.split(' ')[1] === 'b' ? 'black' : 'white',
    lastMove: position.lastMove
      ? [position.lastMove.slice(0, 2) as Key, position.lastMove.slice(2, 4) as Key]
      : undefined,
  }
  if (displayedFen !== position.fen.split(' ')[0]) config.fen = position.fen
  return config
}
