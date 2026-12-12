/**
 * 沉浸模式對話框的分頁：一句話放不下就切成好幾頁，學生按一下翻下一頁。
 * 都是純函式，不碰畫面。
 */

/** 一頁最多幾個字（對話框約 3 行，中文一行約 40 字；英文字比較窄，所以留一點餘裕） */
export const PAGE_MAX_CHARS = 110
/** 一頁最多幾行（文字裡的換行；對話框高度大約放得下 4 行） */
export const PAGE_MAX_LINES = 4

const SENTENCE_END = '。！？!?'
const CLOSERS = '」』”’）)"\''
const CLAUSE_END = '，、；：,;:'

function count(text: string): number {
  return Array.from(text).length
}

/**
 * 切成一句一句：句尾是 。！？（英文句點要後面接空白）或換行。
 * 句尾後面接著的結尾符號和右引號（」』”）跟著前一句；換行字元留在句尾。
 */
export function splitSentences(text: string): string[] {
  const chars = Array.from(text)
  const out: string[] = []
  let current = ''
  for (let i = 0; i < chars.length; i++) {
    const c = chars[i]!
    current += c
    if (c === '\n') {
      out.push(current)
      current = ''
      continue
    }
    const next = chars[i + 1]
    const isEnd = SENTENCE_END.includes(c) || (c === '.' && (next === undefined || /\s/.test(next)))
    if (!isEnd) continue
    while (
      i + 1 < chars.length &&
      (SENTENCE_END.includes(chars[i + 1]!) || CLOSERS.includes(chars[i + 1]!))
    )
      current += chars[++i]
    out.push(current)
    current = ''
  }
  if (current) out.push(current)
  return out
}

function isComplete(sentence: string): boolean {
  return sentence.endsWith('\n') || /(?:[。！？!?]|\.)[」』”’）)"']*$/.test(sentence)
}

/**
 * 串流中的文字只取到「最後一個完整句子」為止。
 * 最後一句還沒收完就先不顯示，這樣分頁的位置不會因為後面又來了字而改變。
 */
export function completedPrefix(text: string): string {
  const sentences = splitSentences(text)
  const last = sentences[sentences.length - 1]
  if (last !== undefined && !isComplete(last)) sentences.pop()
  return sentences.join('')
}

/** 單一句子超過一頁時：先在逗號、頓號處切，還是太長就硬切 */
function splitLong(sentence: string, maxChars: number): string[] {
  if (count(sentence) <= maxChars) return [sentence]
  const clauses: string[] = []
  let current = ''
  for (const c of Array.from(sentence)) {
    current += c
    if (CLAUSE_END.includes(c)) {
      clauses.push(current)
      current = ''
    }
  }
  if (current) clauses.push(current)
  return clauses.flatMap((clause) => {
    const chars = Array.from(clause)
    const pieces: string[] = []
    for (let i = 0; i < chars.length; i += maxChars)
      pieces.push(chars.slice(i, i + maxChars).join(''))
    return pieces
  })
}

function lineCount(text: string): number {
  return (text.match(/\n/g)?.length ?? 0) + 1
}

/**
 * 把文字分頁：盡量在句尾（。！？）和換行處切開，一頁不超過 maxChars 個字、maxLines 行。
 * 每頁頭尾的空白和換行會去掉；沒有文字時回傳一頁空字串。
 * 已經完整的前幾頁不會因為後面多了文字而改變（串流時靠這個維持穩定）。
 */
export function paginate(
  text: string,
  { maxChars = PAGE_MAX_CHARS, maxLines = PAGE_MAX_LINES } = {},
): string[] {
  const pieces = splitSentences(text).flatMap((s) => splitLong(s, maxChars))
  const pages: string[] = []
  let current = ''
  for (const piece of pieces) {
    if (current === '' && piece.trim() === '') continue
    const merged = current + piece
    const trimmed = merged.trimEnd()
    if (current !== '' && (count(trimmed) > maxChars || lineCount(trimmed) > maxLines)) {
      pages.push(current.trimEnd())
      current = piece.trimStart()
    } else current = merged
  }
  if (current.trim() !== '') pages.push(current.trimEnd())
  return pages.length ? pages : ['']
}
