/**
 * v0.2 頁面共用的 Tailwind class，對應 Figma 的卡片與頁面版型。
 * 注意：根目錄 .gitignore 有 Python 範本的 `lib/`，這個資料夾的新檔案要用 `git add -f` 才會被加進去。
 */

/** 白色圓角卡片（細邊框＋陰影） */
export const cardClass = 'rounded-2xl border-thin border-border bg-card shadow-elevated'

/** 頁面內容區：最寬 1200px、置中 */
export const pageClass = 'mx-auto w-full max-w-[1200px] px-4 pt-[30px] pb-12'

/**
 * 管理頁的資料表格（帳號、課程、AI 用量都用同一套）：放在 cardClass 的卡片裡，
 * 外面包 `-mx-3 overflow-x-auto`：窄螢幕可以橫向捲動，-mx-3 抵掉儲存格左右的 px-3，文字跟卡片裡其他東西對齊。
 *   <table :class="tableClass.table"><thead :class="tableClass.head"><tr><th :class="tableClass.th">…
 *   <tbody><tr :class="tableClass.row"><td :class="tableClass.td">…
 */
export const tableClass = {
  table: 'w-full text-left text-body text-foreground',
  head: 'text-muted-foreground',
  th: 'px-3 py-2 font-normal whitespace-nowrap',
  /** 滑過整列時底色變深，比較好對齊同一列的欄位 */
  row: 'border-t border-border transition-colors hover:bg-muted',
  td: 'px-3 py-3 align-middle',
}

/** 表格裡的連結（帳號、課程名稱）：平常沒有底線，hover 才有 */
export const tableLinkClass =
  'rounded underline-offset-4 outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50'

export const markdownProseClass =
  '[overflow-wrap:anywhere] [&_a]:underline [&_blockquote]:border-l-2 [&_blockquote]:pl-3 [&_h1]:font-semibold [&_h2]:font-semibold [&_h3]:font-semibold [&_li+li]:mt-1 [&_ol]:list-decimal [&_ol]:pl-6 [&_p+p]:mt-3 [&_strong]:font-semibold [&_table]:my-2 [&_table]:block [&_table]:overflow-x-auto [&_td]:border [&_td]:border-border [&_td]:px-2 [&_th]:border [&_th]:border-border [&_th]:px-2 [&_th]:font-semibold [&_ul]:list-disc [&_ul]:pl-6'
