/**
 * 沉浸模式裡導魷的表情。現在用 5 種，之後有立繪圖片時每種表情對應一張圖。
 * 表情完全由對話狀態決定（pickExpression），畫面元件只負責畫出來。
 *
 * 平常是「正常」。開心、嘟嘴、無奈是對某一句話的「反應」：只在那一句打字時和打完後幾秒出現
 * （settled 之後回到正常），不會整段對話都卡在同一個表情。等回覆時的「思考」不受影響。
 */
export type StoryExpression = 'normal' | 'thinking' | 'happy' | 'pout' | 'helpless'

/** 學生的回答（去掉前後空白）少於這麼多字，下一句 AI 的表情是「無奈」；回合照算 */
export const SHORT_ANSWER_LENGTH = 8

export interface ExpressionState {
  /** 在等導魷回覆：已送出還沒收到第一段字，或回覆還在串流中 */
  waiting: boolean
  /** 這一句是剛達成目標後導魷說的（學生再回答一次就不算了） */
  goalReached: boolean
  /** 剩餘回合；題目沒設定上限時 maxTurns 是 0 */
  remaining: number
  maxTurns: number
  /** 學生最近一次的回答；還沒回答過（開場）是 null */
  lastStudentText: string | null
  /** 這一句的反應演完了（打完字後過了幾秒），回到正常表情 */
  settled?: boolean
}

/**
 * 依狀態挑表情。多個條件同時成立時的優先順序：
 * 思考（等回覆）> 正常（反應演完了）> 開心（剛達成目標）> 嘟嘴（剩 1 回合）> 無奈（上一個回答很短）> 正常
 */
export function pickExpression(state: ExpressionState): StoryExpression {
  if (state.waiting) return 'thinking'
  if (state.settled) return 'normal'
  if (state.goalReached) return 'happy'
  if (state.maxTurns > 0 && state.remaining === 1) return 'pout'
  if (
    state.lastStudentText !== null &&
    Array.from(state.lastStudentText.trim()).length < SHORT_ANSWER_LENGTH
  )
    return 'helpless'
  return 'normal'
}

/** 表情 → 導魷 Live2D 模型（public/live2d/daoyu）裡的表情 id。「無奈」用模型的 sq_sigh */
export const LIVE2D_EXPRESSIONS: Record<StoryExpression, string> = {
  normal: 'sq_normal',
  thinking: 'sq_thinking',
  happy: 'sq_happy',
  pout: 'sq_pout',
  helpless: 'sq_sigh',
}
