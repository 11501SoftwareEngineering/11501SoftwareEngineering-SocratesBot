/** 列印時只留下副本，隱藏頁面其他部分；A4、留白，背景色（標籤、紅框）照樣印出來 */
const PRINT_STYLE = `
@page { size: A4; margin: 16mm }
@media screen { .print-copy { display: none } }
@media print {
  html, body { background: #fff !important }
  body { -webkit-print-color-adjust: exact; print-color-adjust: exact }
  body > :not(.print-copy) { display: none !important }
}`

let cleanup: (() => void) | undefined

/**
 * 把畫面上的一個區塊印出來（瀏覽器的列印視窗可以選「另存為 PDF」）。
 *
 * 做法：把這個區塊複製到 body 最外層，列印時只顯示副本，這樣不會印到導覽列、按鈕或對話框外面的頁面。
 * 不用 iframe：Android 的 Chrome 對 iframe 呼叫 print() 會印出外面的整個網頁。
 * - 文字保持可以選取、搜尋，中日韓文字用的是頁面本來的字型，不用另外打包 PDF 字型
 * - 預設的 PDF 檔名是 title（Chrome、Edge、Safari 都用文件標題當檔名）
 * - 區塊裡加上 print:hidden 的元素（例如匯出按鈕）不會印出來；hidden print:block 的元素只在 PDF 裡出現
 */
export async function printElement(element: HTMLElement, title: string) {
  cleanup?.()
  const style = document.createElement('style')
  style.textContent = PRINT_STYLE
  const copy = document.createElement('div')
  copy.className = 'print-copy'
  copy.append(element.cloneNode(true))
  document.head.append(style)
  document.body.append(copy)
  await document.fonts?.ready

  const pageTitle = document.title
  document.title = title
  const restoreTitle = () => {
    if (document.title === title) document.title = pageTitle
  }
  const listeners = new AbortController()
  const { signal } = listeners
  cleanup = () => {
    listeners.abort()
    restoreTitle()
    style.remove()
    copy.remove()
    cleanup = undefined
  }
  window.addEventListener('afterprint', restoreTitle, { signal })
  // Android 的 Chrome 在 afterprint 之後才排版，換印表機還會重排，所以副本留到使用者回到頁面操作時才清掉
  window.addEventListener('pointerdown', cleanup, { signal })
  window.addEventListener('keydown', cleanup, { signal })
  window.print()
}
