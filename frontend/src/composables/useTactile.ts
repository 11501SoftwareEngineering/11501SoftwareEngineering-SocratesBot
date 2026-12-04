/**
 * 介面手感動畫（按鈕按下回彈、送出漣漪、里程表數字、彈出對話框）共用的工具。
 * 動畫用 motion-v（Motion for Vue）的 animate()。
 *
 * 用法：
 *   <button v-press>…</button>                      按下縮小、放開彈回；disabled 的按鈕不會動
 *   playSendEffect(buttonEl)                        送出鈕的白色漣漪＋圖示飛出再飛回
 *   rollNumber(wrapEl, numEl, oldValue)             數字往上翻成新的
 *   popIn(dialogContentEl)                          對話框帶彈性彈出
 *   scrollChatToEnd(listEndEl)                      對話頁捲到最底（不被底部輸入列擋住）
 *   <TransitionGroup :css="false" @before-enter="messageEnter.beforeEnter" @enter="messageEnter.enter">
 *                                                   對話頁新訊息進場
 *
 * - 使用者設定「減少動態效果」（prefers-reduced-motion: reduce）時，這裡的動畫一律略過，直接是最後的樣子
 * - 沒有 matchMedia 的環境（單元測試的 jsdom）也當成減少動態，所以測試不會跑動畫
 * - 動畫只動 transform／opacity 這類行內樣式，不會擋住點擊；元素被移除時動畫自己結束
 */
import type { Directive } from 'vue'
import { animate } from 'motion-v'

/** 使用者是否要求減少動態效果；每次都重新問，因為使用者可能中途改設定 */
export function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || !window.matchMedia) return true
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

// ── 對話頁捲到最底 ─────────────────────────────────────────

/** 要求捲到底之後這段時間內頁面被鎖住（對話框打開），就等解除鎖定後再捲一次 */
const RESCROLL_WINDOW_MS = 3000

const seenAnchors = new WeakSet<Element>()
let lastAnchor: Element | null = null
let lastRequestAt = 0
let lockedAt = 0
let lockObserver: MutationObserver | null = null

/** 對話框（reka-ui）打開時會在 body 加 overflow: hidden 鎖住頁面捲動 */
function pageScrollLocked() {
  return document.body.style.overflow === 'hidden'
}

/** 距離底部這麼近就直接跳過去（AI 回覆每收到一段只長一行，平滑捲動反而會跟不上） */
const JUMP_DISTANCE_PX = 120
/** 一次平滑捲動大約的時間；這段時間內再被要求捲到底不重來，結束後再補一次 */
const SMOOTH_SCROLL_MS = 450
let smoothUntil = 0
let followUpTimer: ReturnType<typeof setTimeout> | undefined

function scrollPageToEnd(smooth: boolean) {
  const root = document.scrollingElement ?? document.documentElement
  const distance = root.scrollHeight - root.clientHeight - root.scrollTop
  if (distance <= 1) return
  if (!smooth || distance <= JUMP_DISTANCE_PX) {
    root.scrollTop = root.scrollHeight
    return
  }
  // 平滑捲動進行中又要求一次（串流每收到一段就會要求）：重新開始的話會一直從頭加速、越捲越落後，
  // 所以先不動，等這次捲完再補到最底
  const now = Date.now()
  if (now < smoothUntil) return
  smoothUntil = now + SMOOTH_SCROLL_MS
  window.scrollTo({ top: root.scrollHeight, behavior: 'smooth' })
  clearTimeout(followUpTimer)
  followUpTimer = setTimeout(() => {
    if (lastAnchor?.isConnected && !pageScrollLocked()) scrollPageToEnd(true)
  }, SMOOTH_SCROLL_MS + 50)
}

function watchScrollLock() {
  if (lockObserver || typeof MutationObserver === 'undefined') return
  let wasLocked = pageScrollLocked()
  lockObserver = new MutationObserver(() => {
    const locked = pageScrollLocked()
    if (locked === wasLocked) return
    wasLocked = locked
    if (locked) {
      lockedAt = Date.now()
      return
    }
    if (lastAnchor?.isConnected && lockedAt - lastRequestAt < RESCROLL_WINDOW_MS) {
      requestAnimationFrame(() => scrollPageToEnd(!prefersReducedMotion()))
    }
  })
  lockObserver.observe(document.body, { attributes: true, attributeFilter: ['style'] })
}

/**
 * 對話頁捲到最底（新訊息、AI 回覆每收到一段時呼叫），anchor 是訊息列表最後面的元素。
 * - 捲到整頁最底，不是把 anchor 對齊視窗底部：底部輸入列是 sticky，會蓋住視窗最下面約 80px，
 *   對齊視窗底部的話，最新一則訊息會被輸入列擋住，看不到進場動畫
 * - 同一個 anchor（每次進入對話頁）第一次直接跳到底，之後才用平滑捲動
 * - 平滑捲動途中跳出對話框（例如達成目標）會鎖住頁面捲動，捲動停在半路：
 *   等對話框關掉、解除鎖定後再捲一次
 */
export function scrollChatToEnd(anchor: Element | null | undefined) {
  if (!anchor || typeof window === 'undefined') return
  const first = !seenAnchors.has(anchor)
  seenAnchors.add(anchor)
  lastAnchor = anchor
  lastRequestAt = Date.now()
  watchScrollLock()
  scrollPageToEnd(!first && !prefersReducedMotion())
}

/** 彈簧動畫設定：bounce 越大越彈，duration 是秒數 */
export function spring(bounce: number, duration: number) {
  return { type: 'spring' as const, bounce, duration }
}

type PressEl = HTMLElement & { __pressCleanup?: () => void }

/** 按鈕按下手感：按下 0.08 秒縮到 0.92，放開用彈簧彈回 1 */
export const vPress: Directive<PressEl> = {
  mounted(el) {
    let pressed = false
    const release = () => {
      if (!pressed) return
      pressed = false
      void animate(el, { scale: 1 }, spring(0.6, 0.45))
    }
    const down = () => {
      if (prefersReducedMotion() || el.matches(':disabled, [aria-disabled="true"]')) return
      pressed = true
      void animate(el, { scale: 0.92 }, { duration: 0.08 })
    }
    el.addEventListener('pointerdown', down)
    el.addEventListener('pointerup', release)
    el.addEventListener('pointerleave', release)
    el.addEventListener('pointercancel', release)
    el.__pressCleanup = () => {
      el.removeEventListener('pointerdown', down)
      el.removeEventListener('pointerup', release)
      el.removeEventListener('pointerleave', release)
      el.removeEventListener('pointercancel', release)
    }
  },
  unmounted(el) {
    el.__pressCleanup?.()
  },
}

/**
 * 送出動畫：從按鈕中心擴散一圈白色漣漪（0.5 秒後移除），
 * 圖示往右上飛出去，再從左下彈回來。按鈕需要 relative overflow-hidden 才不會漣漪跑出去。
 */
export function playSendEffect(button: HTMLElement | null | undefined) {
  if (!button || prefersReducedMotion()) return
  const ripple = document.createElement('span')
  ripple.setAttribute('aria-hidden', 'true')
  // 用 margin 置中而不是 translate，因為 animate 的 scale 會蓋掉 transform
  ripple.style.cssText =
    'position:absolute;left:50%;top:50%;width:10px;height:10px;margin:-5px 0 0 -5px;border-radius:50%;background:rgb(255 255 255 / 0.6);pointer-events:none'
  button.appendChild(ripple)
  const remove = () => ripple.remove()
  animate(ripple, { scale: [0, 8], opacity: [1, 0] }, { duration: 0.5 }).then(remove, remove)

  const icon = button.querySelector<HTMLElement>('img, svg')
  if (!icon) return
  const restore = () => {
    icon.style.opacity = ''
    icon.style.transform = ''
  }
  animate(icon, { x: [0, 28], y: [0, -28], opacity: [1, 0] }, { duration: 0.22, ease: 'easeIn' })
    .then(() =>
      animate(icon, { x: [-20, 0], y: [20, 0], opacity: [0, 1] }, spring(0.3, 0.4)).then(restore),
    )
    .catch(restore)
}

/**
 * 里程表式換數字：numEl 的文字已經換成新數字，這裡在 wrap 裡放一個「舊數字」的複本往上滑出去，
 * 新數字從下面滑上來。舊數字複本是 aria-hidden，螢幕報讀器只會唸新的那個。
 * wrap 需要 relative overflow-hidden。
 */
export function rollNumber(
  wrap: HTMLElement | null | undefined,
  numEl: HTMLElement | null | undefined,
  oldValue: string,
) {
  if (!wrap || !numEl || prefersReducedMotion()) return
  const ghost = document.createElement('span')
  ghost.setAttribute('aria-hidden', 'true')
  ghost.textContent = oldValue
  ghost.style.cssText = 'position:absolute;left:0;top:0'
  wrap.appendChild(ghost)
  const remove = () => ghost.remove()
  const clear = () => {
    numEl.style.transform = ''
  }
  animate(ghost, { y: ['0%', '-100%'] }, spring(0.3, 0.5)).then(remove, remove)
  animate(numEl, { y: ['100%', '0%'] }, spring(0.3, 0.5)).then(clear, clear)
}

/** 對話框彈出：scale 0.85→1、往上 20px，彈簧 bounce 0.45／0.6 秒（不碰 transform，因為對話框靠它置中） */
export function popIn(el: HTMLElement | null | undefined) {
  if (!el || prefersReducedMotion()) return
  // Tailwind v3 的置中（-translate-x/y-1/2）和縮放都是用 --tw-* 變數組成 transform，所以改變數與 margin
  const pop = spring(0.45, 0.6)
  void animate(el, { opacity: [0, 1] }, { duration: 0.2 })
  void animate(el, { '--tw-scale-x': [0.85, 1], '--tw-scale-y': [0.85, 1] }, pop)
  void animate(el, { marginTop: ['20px', '0px'] }, pop)
}

/**
 * 對話頁新訊息進場（給 TransitionGroup 的 @before-enter／@enter 用）：
 * 頭像列從側邊滑入（導魷從左、學生從右），泡泡帶彈性浮上來，原點在尖角那一側。
 * - 一開始就在畫面上的歷史訊息不會觸發 enter
 * - 找不到 ChatBubble 的 data-chat-head／data-chat-bubble（例如結束分隔線）就直接放行
 * - 一定會呼叫 done()；動畫結束或被中斷都把行內樣式清掉，不會留下看不見的元素
 */
function messageParts(el: Element) {
  const head = el.querySelector<HTMLElement>('[data-chat-head]')
  const bubble = el.querySelector<HTMLElement>('[data-chat-bubble]')
  return head && bubble && !prefersReducedMotion() ? { head, bubble } : null
}

export const messageEnter = {
  /** 進場前先藏起來，避免動畫開始前閃一下完整的訊息 */
  beforeEnter(el: Element) {
    const parts = messageParts(el)
    if (!parts) return
    parts.head.style.opacity = '0'
    parts.bubble.style.opacity = '0'
  },
  enter(el: Element, done: () => void) {
    const parts = messageParts(el)
    if (!parts) return done()
    const { head, bubble } = parts
    const fromAi = head.dataset.chatFrom === 'ai'
    bubble.style.transformOrigin = fromAi ? 'top left' : 'top right'
    const finish = () => {
      head.style.cssText = ''
      bubble.style.opacity = ''
      bubble.style.transform = ''
      bubble.style.transformOrigin = ''
      done()
    }
    void animate(head, { opacity: [0, 1], x: [fromAi ? -8 : 8, 0] }, { duration: 0.3 })
    animate(bubble, { opacity: [0, 1], y: [16, 0], scale: [0.94, 1] }, spring(0.35, 0.55)).then(
      finish,
      finish,
    )
  },
}
