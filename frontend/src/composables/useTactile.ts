/**
 * 介面手感動畫（按鈕按下回彈、送出漣漪、里程表數字、彈出對話框）共用的工具。
 * 動畫用 motion-v（Motion for Vue）的 animate()。
 *
 * 用法：
 *   <button v-press>…</button>                      按下縮小、放開彈回；disabled 的按鈕（或包著 disabled 輸入框的外框）不會動
 *   playSendEffect(buttonEl)                        送出鈕的白色漣漪＋圖示飛出再飛回
 *   rollNumber(wrapEl, numEl, oldValue)             數字往上翻成新的
 *   popIn(dialogContentEl, bouncy)                  對話框彈出；bouncy=false 是所有對話框用的溫和版
 *   shake(el)                                       左右搖一下（表單欄位出現錯誤）
 *   popIcon(el)                                     圖示轉一下彈出來（複製完成的勾、勾選方塊）
 *   <dd v-count-up>{{ value }}</dd>                 文字裡第一個整數從 0 數上去（報告的統計數字）
 *   tween(seconds, (progress) => …)                 自己畫的數值動畫（甜甜圈圖），回傳停止函式
 *   scrollChatToEnd(listEndEl)                      對話頁捲到最底（不被底部輸入列擋住）
 *   followChatToEnd(listEndEl)                      同上，但使用者往上捲去看舊訊息時不動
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

function pageRoot() {
  return document.scrollingElement ?? document.documentElement
}

function distanceToEnd(root: Element) {
  return root.scrollHeight - root.clientHeight - root.scrollTop
}

/** 往下捲到離底部這麼近，就當成回到最底，繼續跟著新內容 */
const RESUME_DISTANCE_PX = 40
/** 要不要跟著新內容捲到底；使用者往上捲就停，捲回最底再繼續 */
let following = true
let lastTop = 0
let watchingScroll = false

/**
 * 看捲動的方向，而不是離底部多遠：自動捲動只會往下，所以往上一定是使用者捲的；
 * 平滑捲動途中或內容剛變長時離底部也很遠，用距離判斷會誤會成使用者往上捲。
 */
function onPageScroll() {
  const root = pageRoot()
  const top = root.scrollTop
  const distance = distanceToEnd(root)
  // 內容變短時瀏覽器也會把位置往上移，但還是在最底（distance <= 1），不算使用者往上捲
  if (top < lastTop && distance > 1) {
    following = false
    // 平滑捲動和它的補捲都取消，不然半秒後還是會被拉回去
    clearTimeout(followUpTimer)
    smoothUntil = 0
  } else if (distance <= 1 || (top > lastTop && distance <= RESUME_DISTANCE_PX)) {
    following = true
  }
  lastTop = top
}

function watchPageScroll() {
  if (watchingScroll) return
  watchingScroll = true
  window.addEventListener('scroll', onPageScroll, { passive: true })
}

function scrollPageToEnd(smooth: boolean) {
  const root = pageRoot()
  const distance = distanceToEnd(root)
  if (distance <= 1) return
  if (!smooth || distance <= JUMP_DISTANCE_PX) {
    root.scrollTop = root.scrollHeight
    lastTop = root.scrollTop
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
    if (following && lastAnchor?.isConnected && lockedAt - lastRequestAt < RESCROLL_WINDOW_MS) {
      requestAnimationFrame(() => scrollPageToEnd(!prefersReducedMotion()))
    }
  })
  lockObserver.observe(document.body, { attributes: true, attributeFilter: ['style'] })
}

/**
 * 對話頁捲到最底（進入對話頁、多一則新訊息時呼叫），anchor 是訊息列表最後面的元素。
 * 不管使用者捲到哪裡都會捲；AI 回覆變長時用 followChatToEnd。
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
  following = true
  lastTop = pageRoot().scrollTop
  watchPageScroll()
  watchScrollLock()
  scrollPageToEnd(!first && !prefersReducedMotion())
}

/**
 * 內容變長時跟著捲到最底（AI 回覆每顯示一段時呼叫）。
 * 使用者往上捲去看之前的訊息時不動，等他捲回最底（或送出新訊息）才繼續跟。
 */
export function followChatToEnd(anchor: Element | null | undefined) {
  // 使用者剛捲、scroll 事件還沒發出來時，先自己看一次，才不會搶先把他拉回去
  if (watchingScroll) onPageScroll()
  if (following) scrollChatToEnd(anchor)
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
      if (
        prefersReducedMotion() ||
        el.matches(':disabled, [aria-disabled="true"], :has(> input:disabled)')
      )
        return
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

/**
 * 對話框彈出（不碰 transform，因為對話框靠它置中）：
 * - bouncy（值得慶祝的時刻，例如達成學習目標）：scale 0.85→1、往上 20px，彈簧 bounce 0.45／0.6 秒
 * - 溫和版（其他所有對話框）：scale 0.94→1、往上 8px，彈簧 bounce 0.3／0.45 秒
 */
export function popIn(el: HTMLElement | null | undefined, bouncy = true) {
  if (!el || prefersReducedMotion()) return
  // Tailwind v3 的置中（-translate-x/y-1/2）和縮放都是用 --tw-* 變數組成 transform，所以改變數與 margin
  const pop = bouncy ? spring(0.45, 0.6) : spring(0.3, 0.45)
  const from = bouncy ? 0.85 : 0.94
  void animate(el, { opacity: [0, 1] }, { duration: 0.2 })
  void animate(el, { '--tw-scale-x': [from, 1], '--tw-scale-y': [from, 1] }, pop)
  void animate(el, { marginTop: [bouncy ? '20px' : '8px', '0px'] }, pop)
}

/*
 * shake、popIcon 用瀏覽器原生的 Element.animate，動的是 CSS 的 translate／scale／rotate 屬性，不是 transform：
 * - 跟元素自己的 Tailwind transform class（例如卡片滑過時的 -translate-y-0.5）疊在一起，不會互相蓋掉
 * - 結束後不留下任何行內樣式（motion 的 x／scale 結束後會留下 transform: none，把 class 的位移蓋掉）
 */
/** 彈一下的緩動曲線：稍微超過終點再回來 */
const OVERSHOOT = 'cubic-bezier(0.34, 1.56, 0.64, 1)'

/** 左右搖一下（0.4 秒） */
export function shake(el: Element | null | undefined) {
  if (!el || typeof el.animate !== 'function' || prefersReducedMotion()) return
  el.animate(
    ['0', '-6px', '6px', '-4px', '4px', '-2px', '0'].map((x) => ({ translate: `${x} 0` })),
    { duration: 400, easing: 'ease-out' },
  )
}

/** 圖示從 0.3 倍、轉 -30 度彈出來（0.5 秒） */
export function popIcon(el: Element | null | undefined) {
  if (!el || typeof el.animate !== 'function' || prefersReducedMotion()) return
  el.animate(
    [
      { scale: '0.3', rotate: '-30deg' },
      { scale: '1', rotate: '0deg' },
    ],
    { duration: 500, easing: OVERSHOOT },
  )
}

/**
 * 從 0 到 1 的數值動畫（先快後慢），每一格呼叫 onUpdate(progress)，最後一定會呼叫 onUpdate(1)。
 * 回傳停止函式（停止時不會再呼叫 onUpdate）。減少動態時直接 onUpdate(1)。
 */
export function tween(seconds: number, onUpdate: (progress: number) => void): () => void {
  if (prefersReducedMotion() || typeof requestAnimationFrame === 'undefined') {
    onUpdate(1)
    return () => {}
  }
  // 先畫出起點，避免第一格之前閃一下完成的樣子
  onUpdate(0)
  let frame = 0
  let start: number | undefined
  const step = (now: number) => {
    start ??= now
    const t = Math.min((now - start) / (seconds * 1000), 1)
    onUpdate(1 - (1 - t) ** 3)
    if (t < 1) frame = requestAnimationFrame(step)
  }
  frame = requestAnimationFrame(step)
  return () => cancelAnimationFrame(frame)
}

type CountEl = HTMLElement & { __countStop?: () => void; __counted?: boolean }

/** 找出元素裡第一個含有整數的文字節點 */
function firstNumberText(el: Element) {
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT)
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const match = /\d+/.exec(node.nodeValue ?? '')
    if (match) return { node, match }
  }
  return null
}

/** 開始數；文字裡還沒有大於 0 的整數（例如載入中的「—」）就先不數 */
function startCount(el: CountEl) {
  if (el.__counted || prefersReducedMotion()) return
  const found = firstNumberText(el)
  const target = Number(found?.match[0] ?? 0)
  if (!found || !target) return
  el.__counted = true
  const { node, match } = found
  const original = node.nodeValue ?? ''
  const before = original.slice(0, match.index)
  const after = original.slice(match.index + match[0].length)
  const stop = tween(0.8, (p) => {
    node.nodeValue = p >= 1 ? original : `${before}${Math.round(target * p)}${after}`
  })
  el.__countStop = () => {
    stop()
    node.nodeValue = original
    el.__countStop = undefined
  }
}

/**
 * 數字往上數：文字裡第一個整數從 0 數到原本的值（約 0.8 秒），其他文字不動（例如「3/12」只數 3）。
 * - 掛上時就有數字：馬上數；一開始是載入中的「—」：第一次出現數字時才數。每個元素只數一次
 * - 只改畫面上的文字節點；元素要更新（數字變了）或移除前先停下來、把原文字還回去，Vue 才比對得到
 */
export const vCountUp: Directive<CountEl> = {
  mounted: startCount,
  updated: startCount,
  beforeUpdate(el) {
    el.__countStop?.()
  },
  beforeUnmount(el) {
    el.__countStop?.()
  },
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
