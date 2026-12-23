<script setup lang="ts">
type RatingProvider = 'chesscom' | 'lichess' | 'manual'
type RatingCategory = 'rapid' | 'blitz' | 'bullet'

interface ProfileRating {
  provider: RatingProvider
  username: string
  category: RatingCategory
  rating: number
  provisional: boolean
  fetched_at: string
}

interface SparringState {
  player_color: 'white' | 'black'
  user_rating: number
  rating_offset: number
  target_rating: number
  engine: string
  profile: ProfileRating | null
  warning: string
}

interface GameState {
  id: string
  fen: string
  moves: string[]
  legal_moves: string[]
  turn: 'white' | 'black'
  status: string
  phase: 'opening' | 'middlegame' | 'endgame'
  sparring: SparringState | null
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
const ratingProvider = ref<RatingProvider>('chesscom')
const ratingCategory = ref<RatingCategory>('rapid')
const username = ref('')
const manualRating = ref(500)
const ratingOffset = ref(150)
const useCustomTarget = ref(false)
const customTarget = ref(650)
const importedProfile = ref<ProfileRating | null>(null)
const lookupBusy = ref(false)
const setupError = ref('')
const canRetryOpponent = computed(() => game.value?.sparring && game.value.status === 'active' && game.value.turn !== game.value.sparring.player_color)
const canUndo = computed(() => {
  if (!game.value) return false
  const count = game.value.sparring && game.value.turn === game.value.sparring.player_color ? 2 : 1
  return game.value.moves.length >= count
})
const targetPreview = computed(() => {
  if (useCustomTarget.value) return customTarget.value
  const rating = ratingProvider.value === 'manual' ? manualRating.value : importedProfile.value?.rating
  return rating == null ? null : rating + ratingOffset.value
})

watch([ratingProvider, ratingCategory, username], () => {
  importedProfile.value = null
  setupError.value = ''
})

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
  focusedSide.value = sideChoice.value
  setupError.value = ''
  await nextTick()
  sideButtons[sideChoice.value].value?.focus()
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
    const message = Array.isArray(detail?.detail) ? detail.detail.map((item: { msg: string }) => item.msg).join('; ') : detail?.detail
    throw new Error(message ?? `request failed (${res.status})`)
  }
  return res.json() as Promise<T>
}

async function lookupRating() {
  if (lookupBusy.value || ratingProvider.value === 'manual') return
  lookupBusy.value = true
  setupError.value = ''
  const provider = ratingProvider.value
  const name = username.value.trim()
  const category = ratingCategory.value
  try {
    const profile = await call<ProfileRating>(`/rating/${provider}/${encodeURIComponent(name)}?category=${category}`)
    if (ratingProvider.value === provider && username.value.trim() === name && ratingCategory.value === category) importedProfile.value = profile
  } catch (e) {
    setupError.value = (e as Error).message
  } finally {
    lookupBusy.value = false
  }
}

async function newGame() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const color = sideChoice.value === 'random'
      ? (Math.random() < 0.5 ? 'white' : 'black')
      : sideChoice.value
    const created = await call<GameState>('/game', 'POST', {
      white_player: color === 'white' ? 'You' : 'Opponent',
      black_player: color === 'black' ? 'You' : 'Opponent',
      sparring: {
        player_color: color,
        user_rating: Number(manualRating.value),
        rating_offset: Number(ratingOffset.value),
        target_override: useCustomTarget.value ? Number(customTarget.value) : null,
        provider: ratingProvider.value,
        username: ratingProvider.value === 'manual' ? null : username.value.trim(),
        category: ratingCategory.value,
      },
    })
    playerColor.value = color
    orientation.value = color
    game.value = created
    showSidePicker.value = false
    await respondForOpponent()
  } catch (e) {
    if (showSidePicker.value) setupError.value = (e as Error).message
    else error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}

async function startGame() {
  await newGame()
}

async function play(uci: string) {
  if (!game.value) return
  game.value = await call<GameState>(`/game/${game.value.id}/move`, 'POST', { move: uci })
}

async function respondForOpponent() {
  if (!game.value || game.value.status !== 'active' || game.value.turn === playerColor.value || !game.value.legal_moves.length) return
  if (game.value.sparring) {
    game.value = await call<GameState>(`/game/${game.value.id}/opponent`, 'POST')
    return
  }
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
    const sparring = !!game.value.sparring
    game.value = await call<GameState>(`/game/${game.value.id}/undo`, 'POST')
    if (!sparring && game.value.moves.length) {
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

function flip() {
  orientation.value = orientation.value === 'white' ? 'black' : 'white'
}

async function retryOpponent() {
  if (busy.value || !canRetryOpponent.value) return
  busy.value = true
  error.value = ''
  try {
    game.value = await call<GameState>(`/game/${game.value!.id}/state`)
    await respondForOpponent()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}

onMounted(() => { showSidePicker.value = true })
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
            <p class="text-sm text-stone-400">Practice against a human-like Maia opponent</p>
          </div>
        </div>

        <nav class="flex flex-wrap gap-2">
          <button class="btn-primary" :disabled="busy" @click="showSidePicker = true">New game</button>
          <button class="btn-secondary" :disabled="!canUndo || busy" @click="undo">Undo</button>
          <button class="btn-secondary" :disabled="!game || busy" @click="flip">Flip board</button>
          <button v-if="canRetryOpponent && !busy" class="btn-secondary" :disabled="busy" @click="retryOpponent">Retry opponent</button>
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
              :busy="busy"
              :last-move="game.moves.at(-1)"
              :legal-moves="busy || game.status !== 'active' || game.turn !== playerColor ? [] : game.legal_moves"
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
          <div v-if="game.sparring" class="panel space-y-3">
            <h2 class="font-semibold">{{ game.sparring.engine === 'maia3' ? 'Maia-3' : 'Stockfish' }} sparring</h2>
            <dl class="space-y-2 text-sm">
              <div class="flex justify-between gap-3">
                <dt class="text-stone-400">Your rating</dt>
                <dd>{{ game.sparring.user_rating }}</dd>
              </div>
              <div class="flex justify-between gap-3">
                <dt class="text-stone-400">Approx. model target</dt>
                <dd class="font-semibold text-amber-200">{{ game.sparring.target_rating }}</dd>
              </div>
            </dl>
            <p v-if="game.sparring.profile" class="text-xs text-stone-400">
              {{ game.sparring.profile.provider === 'chesscom' ? 'Chess.com' : 'Lichess' }} · {{ game.sparring.profile.username }} · {{ game.sparring.profile.category }}
              <span v-if="game.sparring.profile.provisional"> · provisional / high uncertainty</span>
            </p>
            <p class="text-xs leading-relaxed text-stone-500">{{ game.sparring.warning }}</p>
          </div>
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
          <h2 class="text-lg font-semibold">Set up your sparring game</h2>
          <p class="mt-1 text-sm text-stone-400">Choose a profile or enter a rating to get started.</p>
          <button class="btn-primary mt-4" @click="showSidePicker = true">Set up game</button>
        </div>
      </section>

      <div v-if="showSidePicker" class="fixed inset-0 z-50 grid place-items-center bg-black/70 p-4" @click.self="!busy && (showSidePicker = false)">
        <div
          class="panel max-h-[90vh] w-full max-w-md overflow-y-auto"
          role="dialog"
          aria-modal="true"
          aria-labelledby="side-picker-title"
          @keydown.esc="!busy && (showSidePicker = false)"
        >
          <h2 id="side-picker-title" class="mb-4 text-lg font-semibold">New sparring game</h2>
          <form class="space-y-4" @submit.prevent="startGame">
            <fieldset :disabled="busy || lookupBusy" class="space-y-4">
              <legend class="mb-2 text-sm text-stone-400">Choose your side</legend>
              <div class="grid grid-cols-3 gap-2" @keydown.left.prevent="moveSideSelection(-1)" @keydown.right.prevent="moveSideSelection(1)">
                <button ref="randomButton" type="button" class="btn-secondary side-option" :aria-pressed="sideChoice === 'random'" :class="{ selected: sideChoice === 'random' }" @focus="focusedSide = 'random'" @click="sideChoice = 'random'">Random</button>
                <button ref="whiteButton" type="button" class="btn-secondary side-option" :aria-pressed="sideChoice === 'white'" :class="{ selected: sideChoice === 'white' }" @focus="focusedSide = 'white'" @click="sideChoice = 'white'">White</button>
                <button ref="blackButton" type="button" class="btn-secondary side-option" :aria-pressed="sideChoice === 'black'" :class="{ selected: sideChoice === 'black' }" @focus="focusedSide = 'black'" @click="sideChoice = 'black'">Black</button>
              </div>
              <label class="block text-sm">Rating source
                <select v-model="ratingProvider" class="setup-input mt-1">
                  <option value="chesscom">Chess.com</option>
                  <option value="lichess">Lichess</option>
                  <option value="manual">Manual rating</option>
                </select>
              </label>
              <template v-if="ratingProvider !== 'manual'">
                <label class="block text-sm">Username
                  <input v-model="username" class="setup-input mt-1" required minlength="2" maxlength="25" pattern="[A-Za-z0-9_-]+" autocomplete="username" placeholder="Your username">
                </label>
                <label class="block text-sm">Rating category
                  <select v-model="ratingCategory" class="setup-input mt-1">
                    <option value="rapid">Rapid</option>
                    <option value="blitz">Blitz</option>
                    <option value="bullet">Bullet</option>
                  </select>
                </label>
                <button type="button" class="btn-secondary" :disabled="!username.trim()" @click="lookupRating">Fetch rating</button>
                <p v-if="importedProfile" class="text-sm text-amber-200" aria-live="polite">
                  {{ importedProfile.category }} rating: {{ importedProfile.rating }}
                  <span v-if="importedProfile.provisional"> (provisional / high uncertainty)</span>
                </p>
              </template>
              <label v-else class="block text-sm">Your approximate rating
                <input v-model.number="manualRating" class="setup-input mt-1" type="number" required min="0" max="4000" step="1">
              </label>
              <label class="block text-sm">Opponent offset: +{{ ratingOffset }}
                <input v-model.number="ratingOffset" class="mt-2 w-full accent-amber-400" type="range" min="100" max="200" step="25">
              </label>
              <label class="flex items-center gap-2 text-sm">
                <input v-model="useCustomTarget" type="checkbox" class="accent-amber-400">
                Override target (including easier settings)
              </label>
              <label v-if="useCustomTarget" class="block text-sm">Approximate model target
                <input v-model.number="customTarget" class="setup-input mt-1" type="number" required min="0" max="4000" step="1">
              </label>
            </fieldset>
            <p v-if="targetPreview !== null" class="text-sm text-amber-200">Approximate model target: {{ targetPreview }}</p>
            <p class="text-xs leading-relaxed text-stone-400">Maia models Lichess human moves, not a calibrated playing Elo. Chess.com ratings are not equivalent. If it feels too strong, lower the target manually.</p>
            <p v-if="lookupBusy" class="text-sm text-stone-400" role="status">Fetching public rating…</p>
            <p v-if="setupError" class="text-sm text-red-200" role="alert">{{ setupError }}</p>
            <div class="flex items-center justify-between gap-3">
              <button type="button" class="text-sm text-stone-400 hover:text-stone-200" :disabled="busy" @click="showSidePicker = false">Cancel</button>
              <button class="btn-primary" type="submit" :disabled="busy || lookupBusy">{{ busy ? 'Starting…' : 'Start game' }}</button>
            </div>
          </form>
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

.setup-input {
  display: block;
  width: 100%;
  border: 1px solid #57534e;
  border-radius: 0.75rem;
  background: #292524;
  padding: 0.625rem 0.75rem;
  color: #f5f5f4;
}

.setup-input:focus-visible {
  outline: 2px solid #fbbf24;
  outline-offset: 2px;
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
