/**
 * p2l.js（PSD2Live 網頁播放器，MIT）用到的部分的型別。p2l.js 是 PSD2Live 匯出的原檔，不要改它；
 * 換新版時整個檔案蓋掉，這裡只描述我們有呼叫的方法。
 */
export class P2LPlayer {
  /** 下載 runtime（wasm）和模型（.p2lrt），開始在 canvas 上畫 */
  static create(canvas: HTMLCanvasElement, wasmUrl: string, rigUrl: string): Promise<P2LPlayer>
  /** 模型裡的表情 id（例如 sq_happy） */
  readonly expressions: string[]
  /** 淡入一個表情（上一個淡出）；null 回到沒有表情 */
  expression(id: string | null): void
  /** 眼睛和臉看向哪裡，兩個軸都是 -1～1（x 往右、y 往上） */
  lookAt(x: number, y: number): void
  /** 自動行為：1 眨眼、2 呼吸、4 視線、8 對嘴 */
  behaviors(flags: number): void
  start(): void
  stop(): void
  /** 釋放模型和 GPU 資源，之後不能再用 */
  dispose(): void
}
