import { describe, expect, it } from 'vitest'
import { pickExpression, SHORT_ANSWER_LENGTH, type ExpressionState } from '../storyExpression'

const base: ExpressionState = {
  waiting: false,
  goalReached: false,
  remaining: 4,
  maxTurns: 5,
  lastStudentText: '我覺得勇敢是明明很害怕還是去做。',
}

describe('pickExpression', () => {
  it('開場（還沒回答過）和一般情況是正常', () => {
    expect(pickExpression({ ...base, lastStudentText: null })).toBe('normal')
    expect(pickExpression(base)).toBe('normal')
  })

  it('等回覆（送出後到收到第一段字、串流中）是思考', () => {
    expect(pickExpression({ ...base, waiting: true })).toBe('thinking')
  })

  it('達成目標是開心', () => {
    expect(pickExpression({ ...base, goalReached: true })).toBe('happy')
  })

  it('剩 1 回合是嘟嘴；題目沒設回合上限時不會', () => {
    expect(pickExpression({ ...base, remaining: 1 })).toBe('pout')
    expect(pickExpression({ ...base, remaining: 2 })).toBe('normal')
    expect(pickExpression({ ...base, remaining: 0 })).toBe('normal')
    expect(pickExpression({ ...base, maxTurns: 0, remaining: 0 })).toBe('normal')
  })

  it('學生上一個回答很短（去掉空白後少於 8 個字）是無奈', () => {
    expect(pickExpression({ ...base, lastStudentText: '不知道' })).toBe('helpless')
    expect(pickExpression({ ...base, lastStudentText: '  一二三四五六七  ' })).toBe('helpless')
    expect(pickExpression({ ...base, lastStudentText: '一二三四五六七八' })).toBe('normal')
    expect(SHORT_ANSWER_LENGTH).toBe(8)
  })

  it('字數照顯示的字算，表情符號和英文字母各算一個', () => {
    expect(pickExpression({ ...base, lastStudentText: '😀😀😀😀😀😀😀' })).toBe('helpless')
    expect(pickExpression({ ...base, lastStudentText: '😀😀😀😀😀😀😀😀' })).toBe('normal')
    expect(pickExpression({ ...base, lastStudentText: 'idk' })).toBe('helpless')
  })

  it('優先順序：思考 > 開心 > 嘟嘴 > 無奈 > 正常', () => {
    const all = { ...base, goalReached: true, remaining: 1, lastStudentText: '嗯' }
    expect(pickExpression({ ...all, waiting: true })).toBe('thinking')
    expect(pickExpression(all)).toBe('happy')
    expect(pickExpression({ ...all, goalReached: false })).toBe('pout')
    expect(pickExpression({ ...all, goalReached: false, remaining: 3 })).toBe('helpless')
    expect(
      pickExpression({ ...all, goalReached: false, remaining: 3, lastStudentText: null }),
    ).toBe('normal')
  })

  it('反應演完了（settled）就回到正常；等回覆時還是思考', () => {
    const all = { ...base, goalReached: true, remaining: 1, lastStudentText: '嗯', settled: true }
    expect(pickExpression(all)).toBe('normal')
    expect(pickExpression({ ...all, waiting: true })).toBe('thinking')
  })
})
