<script setup lang="ts">
import { Chessground } from 'chessground'
import type { Api } from 'chessground/api'
import type { Key } from 'chessground/types'
import { boardPositionConfig } from '../boardSync'
import 'chessground/assets/chessground.base.css'
import 'chessground/assets/chessground.brown.css'
import 'chessground/assets/chessground.cburnett.css'

const props = defineProps<{
  fen: string
  busy?: boolean
  lastMove?: string
  legalMoves: string[]
  orientation: 'white' | 'black'
  playerColor: 'white' | 'black'
}>()
const emit = defineEmits<{
  move: [orig: string, dest: string]
}>()

const el = ref<HTMLElement>()
let cg: Api | null = null
let previousFen: string | undefined

const dests = computed(() => {
  const map = new Map<Key, Key[]>()
  for (const uci of props.legalMoves) {
    const orig = uci.slice(0, 2) as Key
    map.set(orig, [...(map.get(orig) ?? []), uci.slice(2, 4) as Key])
  }
  return map
})

function apply() {
  if (!cg) return
  cg.state.dom.bounds.clear()
  cg.set({
    orientation: props.orientation,
    movable: { color: props.playerColor, dests: dests.value },
    ...boardPositionConfig(props, previousFen, cg.getFen()),
  })
  previousFen = props.fen
}

onMounted(() => {
  cg = Chessground(el.value!, {
    fen: props.fen,
    orientation: props.orientation,
    movable: {
      free: false,
      color: props.playerColor,
      dests: dests.value,
      events: {
        after: (orig, dest) => emit('move', orig, dest),
      },
    },
    premovable: { enabled: false },
    highlight: { lastMove: true, check: true },
  })
  apply()
})

watch(() => [props.fen, props.lastMove, props.busy, props.orientation, props.playerColor, props.legalMoves], apply, { flush: 'post' })
onUnmounted(() => cg?.destroy())
</script>

<template>
  <div class="board-frame">
    <div ref="el" class="board" />
  </div>
</template>

<style>
.board-frame {
  overflow: hidden;
  border: 1px solid rgb(255 255 255 / 12%);
  border-radius: 1rem;
  background: #57534e;
  box-shadow:
    inset 0 0 0 1px rgb(0 0 0 / 24%),
    0 14px 40px rgb(0 0 0 / 24%);
}

.board {
  width: 100%;
  aspect-ratio: 1;
}

.board cg-board {
  border-radius: 0.9rem;
}
</style>
