<script setup lang="ts">
interface GameState {
  id: string
  fen: string
  moves: string[]
  legal_moves: string[]
  turn: 'white' | 'black'
  status: string
  phase: 'opening' | 'middlegame' | 'endgame'
  is_check: boolean
  white_player: string | null
  black_player: string | null
  created_at: string
  updated_at: string
}

const api = useRuntimeConfig().public.apiBase as string

const game = ref<GameState | null>(null)
const orientation = ref<'white' | 'black'>('white')
const playerColor = ref<'white' | 'black'>('white')
const sideChoice = ref<'white' | 'black' | 'random'>('random')
const showSidePicker = ref(false)
const randomButton = ref<HTMLButtonElement>()
const whiteButton = ref<HTMLButtonElement>()
const blackButton = ref<HTMLButtonElement>()
const focusedSide = ref<'white' | 'black' | 'random'>('random')
const sideButtons = { random: randomButton, white: whiteButton, black: blackButton }
const error = ref('')
const busy = ref(false)

const movePairs = computed(() => {
  const pairs: { number: number; white: string; black?: string }[] = []
  const moves = game.value?.moves ?? []
  for (let i = 0; i < moves.length; i += 2) {
    const white = moves[i]
    if (white) pairs.push({ number: i / 2 + 1, white, black: moves[i + 1] })
  }
  return pairs
})

const statusLabel = computed(() => {
  if (!game.value) return ''
  if (game.value.status !== 'active') return game.value.status
  return game.value.is_check ? 'check' : `${game.value.turn} to move`
})

const statusTone = computed(() => {
  if (!game.value || game.value.status !== 'active') return 'status-ended'
  return game.value.is_check ? 'status-check' : 'status-active'
})

const topColor = computed(() => (orientation.value === 'white' ? 'black' : 'white'))
const bottomColor = computed(() => orientation.value)

function playerLabel(color: 'white' | 'black') {
  return playerColor.value === color ? 'You' : 'Opponent'
}

watch(showSidePicker, async (show) => {
  if (!show) return
  focusedSide.value = 'random'
  await nextTick()
  randomButton.value?.focus()
})

function moveSideSelection(direction: 1 | -1) {
  const options = ['random', 'white', 'black'] as const
  const index = options.indexOf(focusedSide.value)
  const nextIndex = (index + direction + options.length) % options.length
  const next = options[nextIndex] ?? 'random'
  focusedSide.value = next
  sideButtons[next].value?.focus()
}

async function call<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const res = await fetch(`${api}${path}`, {
    method,
    headers: body ? { 'content-type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })
  if (!res.ok) {
    const detail = await res.json().catch(() => null)
    throw new Error(detail?.detail ?? `request failed (${res.status})`)
  }
  return res.json() as Promise<T>
}

async function newGame() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    playerColor.value = sideChoice.value === 'random'
      ? (Math.random() < 0.5 ? 'white' : 'black')
      : sideChoice.value
    orientation.value = playerColor.value
    game.value = await call<GameState>('/game', 'POST', {
      white_player: playerColor.value === 'white' ? 'You' : 'Opponent',
      black_player: playerColor.value === 'black' ? 'You' : 'Opponent',
    })
    await respondForOpponent()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}

async function startGame(choice: 'white' | 'black' | 'random') {
  sideChoice.value = choice
  showSidePicker.value = false
  await newGame()
}

async function play(uci: string) {
  if (!game.value) return
  game.value = await call<GameState>(`/game/${game.value.id}/move`, 'POST', { move: uci })
}

async function respondForOpponent() {
  if (!game.value || game.value.status !== 'active' || game.value.turn === playerColor.value || !game.value.legal_moves.length) return
  // Placeholder opponent until the engine lands (M2): random legal reply
  const reply = game.value.legal_moves[Math.floor(Math.random() * game.value.legal_moves.length)]
  if (reply) await play(reply)
}

async function onMove(orig: string, dest: string) {
  if (!game.value || busy.value) return
  busy.value = true
  error.value = ''
  try {
    // Promotion: pick queen when several suffix variants exist
    const uci = game.value.legal_moves.find((m) => m.startsWith(orig + dest) && m.length === 5 && m.endsWith('q'))
      ?? game.value.legal_moves.find((m) => m === orig + dest)
    if (!uci) return
    await play(uci)
    await respondForOpponent()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}

async function undo() {
  if (!game.value || busy.value) return
  busy.value = true
  error.value = ''
  try {
    game.value = await call<GameState>(`/game/${game.value.id}/undo`, 'POST')
    if (game.value.moves.length) {
      game.value = await call<GameState>(`/game/${game.value.id}/undo`, 'POST')
    }
    game.value = await call<GameState>(`/game/${game.value.id}/state`)
    await respondForOpponent()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}

async function flip() {
  if (busy.value) return
  orientation.value = orientation.value === 'white' ? 'black' : 'white'
  playerColor.value = orientation.value
  busy.value = true
  error.value = ''
  try {
    await respondForOpponent()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}

onMounted(() => newGame().catch((e) => (error.value = (e as Error).message)))
</script>

<template>
  <main class="min-h-screen bg-[#15120f] text-stone-100">
    <div class="mx-auto flex min-h-screen w-full max-w-6xl flex-col px-4 py-5 sm:px-6 lg:px-8">
      <header class="mb-5 flex flex-wrap items-center justify-between gap-4">
        <div class="flex items-center gap-3">
          <div class="grid size-11 place-items-center rounded-xl bg-amber-400 text-2xl font-black text-stone-950 shadow-lg shadow-amber-950/40">
            ♞
          </div>
          <div>
            <h1 class="text-2xl font-semibold tracking-tight">Chess Coach</h1>
            <p class="text-sm text-stone-400">Practice against a live opponent simulation</p>
          </div>
        </div>

        <nav class="flex flex-wrap gap-2">
          <button class="btn-primary" :disabled="busy" @click="showSidePicker = true">New game</button>
          <button class="btn-secondary" :disabled="!game || game.moves.length === 0 || busy" @click="undo">Undo</button>
          <button class="btn-secondary" :disabled="busy" @click="flip">Switch side</button>
        </nav>
      </header>

      <section v-if="error" class="mb-5 rounded-2xl border border-red-400/30 bg-red-500/10 px-4 py-3 text-sm text-red-100 shadow-lg shadow-red-950/20" role="alert">
        <strong class="font-semibold">Something went wrong.</strong>
        <span class="ml-2">{{ error }}</span>
      </section>

      <section v-if="game" class="grid flex-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div class="board-shell">
          <div class="mb-4 flex items-center justify-between gap-3">
            <div class="player-card" :class="{ active: game.turn === topColor }">
              <span class="piece" :class="topColor === 'black' ? 'black-piece' : 'white-piece'">{{ topColor === 'black' ? '♟' : '♙' }}</span>
              <div>
                <p class="text-sm capitalize text-stone-400">{{ topColor }}</p>
                <p class="font-medium">{{ playerLabel(topColor) }}</p>
              </div>
            </div>
            <p class="rounded-full border border-stone-700 bg-stone-900/80 px-3 py-1 text-xs font-medium uppercase tracking-[0.2em] text-stone-400">
              {{ busy && game.turn !== playerColor ? 'thinking' : playerLabel(topColor) }}
            </p>
          </div>

          <ClientOnly>
            <ChessBoard
              :fen="game.fen"
              :legal-moves="game.legal_moves"
              :orientation="orientation"
              :player-color="playerColor"
              @move="onMove"
            />
            <template #fallback>
              <div class="grid aspect-square place-items-center rounded-xl bg-stone-800 text-stone-400">Loading board…</div>
            </template>
          </ClientOnly>

          <div class="mt-4 flex items-center justify-between gap-3">
            <div class="player-card" :class="{ active: game.turn === bottomColor }">
              <span class="piece" :class="bottomColor === 'black' ? 'black-piece' : 'white-piece'">{{ bottomColor === 'black' ? '♟' : '♙' }}</span>
              <div>
                <p class="text-sm capitalize text-stone-400">{{ bottomColor }}</p>
                <p class="font-medium">{{ playerLabel(bottomColor) }}</p>
              </div>
            </div>
            <p class="text-sm text-stone-400">Legal moves: <span class="font-semibold text-stone-100">{{ game.legal_moves.length }}</span></p>
          </div>
        </div>

        <aside class="space-y-4">
          <div class="panel">
            <div class="flex items-start justify-between gap-4">
              <div>
                <p class="text-xs font-semibold uppercase tracking-[0.2em] text-stone-500">Position</p>
                <h2 class="mt-2 text-xl font-semibold capitalize">{{ statusLabel }}</h2>
              </div>
              <span class="status-pill" :class="statusTone">
                <span class="status-dot" />
                {{ game.status === 'active' ? `${game.turn} turn` : game.status }}
              </span>
            </div>
            <div class="mt-4 flex items-center justify-between gap-3 border-t border-stone-800 pt-3" aria-live="polite" aria-atomic="true">
              <span class="text-sm text-stone-400">Game phase</span>
              <span class="rounded-full border border-amber-400/20 bg-amber-400/10 px-3 py-1 text-xs font-semibold capitalize text-amber-200">
                {{ game.phase }}
              </span>
            </div>
            <p class="mt-2 text-xs text-stone-500">Estimated from minor-piece development and remaining knights, bishops, rooks, and queens.</p>
          </div>

          <div class="panel">
            <div class="mb-4 flex items-center justify-between">
              <h2 class="font-semibold">Move history</h2>
              <span class="text-xs text-stone-500">{{ game.moves.length }} plies</span>
            </div>
            <div v-if="movePairs.length" class="move-list">
              <div v-for="pair in movePairs" :key="pair.number" class="move-row">
                <span class="w-8 text-stone-500">{{ pair.number }}.</span>
                <span class="move-chip">{{ pair.white }}</span>
                <span class="move-chip" :class="{ empty: !pair.black }">{{ pair.black || '…' }}</span>
              </div>
            </div>
            <div v-else class="rounded-xl border border-dashed border-stone-700 p-5 text-center text-sm text-stone-400">
              Make the first move to start the game.
            </div>
          </div>
        </aside>
      </section>

      <section v-else class="grid flex-1 place-items-center">
        <div class="panel w-full max-w-md text-center">
          <div class="mx-auto mb-4 grid size-12 animate-pulse place-items-center rounded-full bg-amber-400/10 text-amber-300">♞</div>
          <h2 class="text-lg font-semibold">Preparing your board</h2>
          <p class="mt-1 text-sm text-stone-400">Connecting to the game server…</p>
        </div>
      </section>

      <div v-if="showSidePicker" class="fixed inset-0 z-50 grid place-items-center bg-black/70 p-4" @click.self="showSidePicker = false">
        <div
          class="panel w-full max-w-xs"
          role="dialog"
          aria-modal="true"
          aria-labelledby="side-picker-title"
          @keydown.up.prevent="moveSideSelection(-1)"
          @keydown.down.prevent="moveSideSelection(1)"
        >
          <h2 id="side-picker-title" class="mb-4 text-lg font-semibold">Choose your side</h2>
          <div class="grid gap-2">
            <button ref="randomButton" class="btn-secondary side-option" :class="{ selected: focusedSide === 'random' }" @focus="focusedSide = 'random'" @click="startGame('random')">Random</button>
            <button ref="whiteButton" class="btn-secondary side-option" :class="{ selected: focusedSide === 'white' }" @focus="focusedSide = 'white'" @click="startGame('white')">White</button>
            <button ref="blackButton" class="btn-secondary side-option" :class="{ selected: focusedSide === 'black' }" @focus="focusedSide = 'black'" @click="startGame('black')">Black</button>
          </div>
          <button class="mt-4 text-sm text-stone-400 transition hover:text-stone-200" @click="showSidePicker = false">Cancel</button>
        </div>
      </div>
    </div>
  </main>
</template>

<style>
body {
  margin: 0;
  background: #15120f;
}

.btn-primary,
.btn-secondary {
  border-radius: 999px;
  padding: 0.625rem 1rem;
  font-size: 0.875rem;
  font-weight: 600;
  transition: 150ms ease;
  cursor: pointer;
}

.btn-primary {
  border: 1px solid #fbbf24;
  background: #fbbf24;
  color: #1c1917;
  box-shadow: 0 10px 30px rgb(251 191 36 / 16%);
}

.btn-primary:hover:not(:disabled) {
  background: #fcd34d;
  transform: translateY(-1px);
}

.btn-secondary {
  border: 1px solid #44403c;
  background: rgb(41 37 36 / 70%);
  color: #e7e5e4;
}

.btn-secondary:hover:not(:disabled) {
  border-color: #78716c;
  background: #44403c;
}

.side-option.selected,
.side-option:focus-visible {
  border-color: #f59e0b;
  background: rgb(245 158 11 / 12%);
  color: #fcd34d;
  outline: none;
  box-shadow: 0 0 0 2px rgb(245 158 11 / 24%);
}

.btn-primary:disabled,
.btn-secondary:disabled {
  cursor: not-allowed;
  opacity: 0.45;
}

.board-shell {
  width: 100%;
  max-width: 760px;
  margin-inline: auto;
  border: 1px solid rgb(255 255 255 / 8%);
  border-radius: 1.5rem;
  background: linear-gradient(145deg, #292524, #1c1917);
  padding: clamp(0.75rem, 2vw, 1.25rem);
  box-shadow: 0 24px 80px rgb(0 0 0 / 35%);
}

.player-card {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 0.75rem;
  border: 1px solid transparent;
  border-radius: 1rem;
  padding: 0.5rem 0.75rem;
  transition: 150ms ease;
}

.player-card.active {
  border-color: rgb(251 191 36 / 30%);
  background: rgb(251 191 36 / 8%);
}

.piece {
  display: grid;
  width: 2.5rem;
  height: 2.5rem;
  flex: none;
  place-items: center;
  border-radius: 999px;
  font-size: 1.35rem;
}

.black-piece {
  background: #0c0a09;
  color: #e7e5e4;
  box-shadow: inset 0 0 0 1px #57534e;
}

.white-piece {
  background: #f5f5f4;
  color: #292524;
}

.panel {
  border: 1px solid rgb(255 255 255 / 8%);
  border-radius: 1.25rem;
  background: rgb(28 25 23 / 86%);
  padding: 1rem;
  box-shadow: 0 16px 50px rgb(0 0 0 / 22%);
}

.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  white-space: nowrap;
  border-radius: 999px;
  padding: 0.375rem 0.75rem;
  font-size: 0.75rem;
  font-weight: 700;
  text-transform: capitalize;
}

.status-dot {
  width: 0.5rem;
  height: 0.5rem;
  border-radius: 999px;
  background: currentColor;
}

.status-active {
  background: rgb(34 197 94 / 12%);
  color: #86efac;
}

.status-check {
  background: rgb(245 158 11 / 14%);
  color: #fcd34d;
}

.status-ended {
  background: rgb(120 113 108 / 18%);
  color: #d6d3d1;
}

.move-list {
  display: grid;
  max-height: 24rem;
  gap: 0.375rem;
  overflow: auto;
  padding-right: 0.25rem;
}

.move-row {
  display: grid;
  grid-template-columns: 2rem 1fr 1fr;
  align-items: center;
  gap: 0.5rem;
  border-radius: 0.75rem;
  padding: 0.25rem;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 0.8rem;
}

.move-row:hover {
  background: rgb(255 255 255 / 4%);
}

.move-chip {
  overflow: hidden;
  border-radius: 0.5rem;
  background: rgb(255 255 255 / 5%);
  padding: 0.375rem 0.5rem;
  text-overflow: ellipsis;
  color: #e7e5e4;
}

.move-chip.empty {
  color: #78716c;
}

@media (min-width: 1024px) {
  .board-shell {
    margin-inline: 0;
  }
}
</style>
