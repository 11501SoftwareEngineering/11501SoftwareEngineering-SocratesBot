/** @type {import('tailwindcss').Config} */
// Typography values follow the Figma inspector screenshots.
export default {
  darkMode: ['class'],
  // hover: 只在有滑鼠的裝置生效。手機點一下會留下「滑過」的樣子（卡片浮起、按鈕變暗）一直不消失
  future: { hoverOnlyWhenSupported: true },
  content: ['./index.html', './src/**/*.{vue,js,ts,jsx,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['var(--font-sans)'],
        heading: ['var(--font-heading)'],
      },
      // 字級在手機上縮小：寬度 768px 以上維持 Figma 的大小（設計稿刻意用大字，不要改），
      // 375px（一般手機）縮到右邊註解的大小，中間依螢幕寬度線性變化（clamp）。
      // Figma 只有電腦版，手機版的大小是依實際畫面調的：頁面大標題原本會折成兩三行、麵包屑和按鈕字太大。
      fontSize: {
        'body-lg': [
          'clamp(16px, 14.1px + 0.51vw, 18px)', // 手機 16px
          { lineHeight: '1.6', fontWeight: '400', letterSpacing: '0em' },
        ],
        header: [
          'clamp(18px, 14.2px + 1.02vw, 22px)', // 手機 18px
          {
            lineHeight: '22px',
            fontWeight: '500',
            letterSpacing: '0em',
          },
        ],
        // Figma 文字樣式「H1」：頁面大標題，例如「探索結果報告」
        'page-title': [
          'clamp(28px, 16.55px + 3.05vw, 40px)', // 手機 28px
          {
            lineHeight: '1.3',
            fontWeight: '700',
            letterSpacing: '0.02em',
          },
        ],
        'h1-title': [
          'clamp(24px, 16.4px + 2.04vw, 32px)', // 手機 24px
          {
            lineHeight: '1.4',
            fontWeight: '700',
            letterSpacing: '0.01em',
          },
        ],
        footer: [
          'clamp(18px, 14.2px + 1.02vw, 22px)', // 手機 18px
          {
            lineHeight: '22px',
            fontWeight: '500',
            letterSpacing: '0em',
          },
        ],
        'h2-title': [
          '20px',
          {
            lineHeight: '20px',
            fontWeight: '500',
            letterSpacing: '0em',
          },
        ],
        body: [
          '16px',
          {
            lineHeight: '1.6',
            fontWeight: '400',
            letterSpacing: '0em',
          },
        ],
        // Figma 文字樣式「Caption」：14px / 行高 1.5（2026-10 依元件頁 Card_News 核對，原本誤寫成 12px）
        caption: [
          '14px',
          {
            lineHeight: '1.5',
            fontWeight: '400',
            letterSpacing: '0em',
          },
        ],
      },
      boxShadow: {
        lift: '0 6px 14px -4px rgb(0 0 0 / 0.14), 0 2px 4px 0 rgb(0 0 0 / 0.06)',
        elevated: '0px 2px 3px 0px rgba(0,0,0,0.1), 0px 2px 2px -1px rgba(0,0,0,0.1)',
        input: 'inset 1.5px 1.5px 4px 0px rgba(0,0,0,0.25)',
      },
      borderRadius: {
        lg: 'var(--radius)',
        md: 'calc(var(--radius) - 2px)',
        sm: 'calc(var(--radius) - 4px)',
      },
      colors: {
        background: 'hsl(var(--background))',
        foreground: 'hsl(var(--foreground))',
        card: {
          DEFAULT: 'hsl(var(--card))',
          foreground: 'hsl(var(--card-foreground))',
        },
        popover: {
          DEFAULT: 'hsl(var(--popover))',
          foreground: 'hsl(var(--popover-foreground))',
        },
        primary: {
          DEFAULT: 'hsl(var(--primary))',
          foreground: 'hsl(var(--primary-foreground))',
        },
        // Figma「主色_淺」（主色＋20% 白）：語言按鈕、已發布標籤、學生泡泡
        'primary-light': '#A5C6C1',
        // Figma「主色_深」（主色＋20% 黑）：卡片上的文字連結（檢視觀點↗、進入課程↗）
        'primary-dark': '#72938E',
        // Figma「輔色_淺」（輔色＋20% 白）：草稿標籤
        'secondary-light': '#DDD4C8',
        secondary: {
          DEFAULT: 'hsl(var(--secondary))',
          foreground: 'hsl(var(--secondary-foreground))',
        },
        muted: {
          DEFAULT: 'hsl(var(--muted))',
          foreground: 'hsl(var(--muted-foreground))',
        },
        accent: {
          DEFAULT: 'hsl(var(--accent))',
          foreground: 'hsl(var(--accent-foreground))',
        },
        destructive: {
          DEFAULT: 'hsl(var(--destructive))',
          foreground: 'hsl(var(--destructive-foreground))',
          // Figma「點綴色_深」（點綴色＋20% 黑）：欄位下方的錯誤文字
          dark: '#A87E79',
        },
        border: 'hsl(var(--border))',
        input: 'hsl(var(--input))',
        ring: 'hsl(var(--ring))',
        chart: {
          1: 'hsl(var(--chart-1))',
          2: 'hsl(var(--chart-2))',
          3: 'hsl(var(--chart-3))',
          4: 'hsl(var(--chart-4))',
          5: 'hsl(var(--chart-5))',
        },
      },
      borderWidth: { thin: '0.8px' },
      spacing: {
        'course-top': '47px',
        'site-header': '66px',
        'site-logo': '42px',
        navigation: '34px',
        'announcement-top': '54px',
        'announcement-gap': '22px',
        'announcement-inset': '21px',
        'announcement-content': '13px',
      },
      maxWidth: {
        page: '1000px',
        'course-search': '804px',
        account: '83px',
        announcements: '1000px',
      },
      minHeight: {
        'site-header': '66px',
        'course-panel': '797px',
        'course-topic': '96.3px',
        announcement: '98px',
      },
    },
  },
  plugins: [],
}
