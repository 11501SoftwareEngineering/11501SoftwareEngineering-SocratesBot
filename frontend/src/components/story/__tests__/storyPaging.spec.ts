import { describe, expect, it } from 'vitest'
import { completedPrefix, paginate, splitSentences } from '../storyPaging'

describe('splitSentences', () => {
  it('在 。！？ 和換行處切開，結尾符號和右引號跟著前一句', () => {
    expect(splitSentences('你好。你覺得呢？！「真的」。\n再說一次')).toEqual([
      '你好。',
      '你覺得呢？！',
      '「真的」。',
      '\n',
      '再說一次',
    ])
  })

  it('英文句點後面接空白才算句尾（3.5 不切）', () => {
    expect(splitSentences('It is 3.5 now. Why? ok')).toEqual(['It is 3.5 now.', ' Why?', ' ok'])
  })
})

describe('completedPrefix', () => {
  it('只留到最後一個完整句子', () => {
    expect(completedPrefix('第一句。第二句還沒')).toBe('第一句。')
    expect(completedPrefix('第一句。第二句。')).toBe('第一句。第二句。')
    expect(completedPrefix('還沒有句尾')).toBe('')
    expect(completedPrefix('')).toBe('')
  })
})

describe('paginate', () => {
  it('短文字只有一頁；空字串回傳一頁空字串', () => {
    expect(paginate('你覺得勇敢是什麼？')).toEqual(['你覺得勇敢是什麼？'])
    expect(paginate('')).toEqual([''])
  })

  it('放不下時在句尾分頁，不會把句子切半', () => {
    const pages = paginate('甲甲甲甲。乙乙乙乙。丙丙丙丙。', { maxChars: 10, maxLines: 4 })
    expect(pages).toEqual(['甲甲甲甲。乙乙乙乙。', '丙丙丙丙。'])
  })

  it('依行數分頁，並去掉每頁頭尾的換行', () => {
    const pages = paginate('一\n二\n三\n四\n五\n六', { maxChars: 100, maxLines: 4 })
    expect(pages).toEqual(['一\n二\n三\n四', '五\n六'])
    expect(paginate('\n\n一。\n\n', { maxChars: 100, maxLines: 4 })).toEqual(['一。'])
  })

  it('一句話比一頁還長：先在逗號處切，再不行就硬切', () => {
    expect(paginate('甲甲甲，乙乙乙，丙丙丙。', { maxChars: 8, maxLines: 4 })).toEqual([
      '甲甲甲，乙乙乙，',
      '丙丙丙。',
    ])
    const hard = paginate('甲'.repeat(25), { maxChars: 10, maxLines: 4 })
    expect(hard.map((p) => p.length)).toEqual([10, 10, 5])
  })

  it('所有頁串起來等於原文（除了頭尾空白）', () => {
    const text =
      '嗯，這是一個很有意思的想法。那你覺得，為什麼人會害怕？\n再想想看：如果沒有人害怕呢！'
    const pages = paginate(text, { maxChars: 15, maxLines: 4 })
    expect(pages.length).toBeGreaterThan(1)
    expect(pages.join('').replace(/\s/g, '')).toBe(text.replace(/\s/g, ''))
  })

  it('串流時前面完整的頁不會因為後面多了文字而改變', () => {
    const full = '甲甲甲甲。乙乙乙乙。丙丙丙丙。丁丁丁丁。'
    const options = { maxChars: 10, maxLines: 4 }
    const before = paginate(completedPrefix(full.slice(0, 13)), options)
    const after = paginate(completedPrefix(full), options)
    expect(after.slice(0, before.length - 1)).toEqual(before.slice(0, -1))
    expect(after[0]).toBe(before[0])
  })
})
