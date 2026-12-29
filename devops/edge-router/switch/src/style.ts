export const STYLE = `
:root {
	--background: #f7f6f2; --foreground: #4f595d; --muted-text: #787973; --card: #fff;
	--primary: #8eb8b1; --primary-light: #a5c6c1; --secondary: #d4c9ba; --secondary-light: #ddd4c8;
	--accent: #d29e97; --border: #ebe9e1;
	--shadow: 0 2px 3px rgba(0,0,0,.1), 0 2px 2px -1px rgba(0,0,0,.1);
	color-scheme: light;
}
* { box-sizing: border-box; }
body {
	margin: 0; padding: 0 16px 48px; background: var(--background); color: var(--foreground);
	font: 16px/1.6 "Gen Jyuu GothicX", "Noto Sans TC", "PingFang TC", "Microsoft JhengHei", sans-serif;
}
.site { display: flex; align-items: center; gap: 12px; max-width: 1000px; height: 66px; margin: 0 auto; }
.site svg { width: auto; height: 42px; }
.site strong { font-size: 22px; font-weight: 500; }
.site form, .site a { margin-left: auto; }
.site a + form { margin-left: 0; }
main { display: grid; gap: 24px; max-width: 1000px; margin: 30px auto 0; }
h1 { margin: 0; font-size: clamp(24px, 16.4px + 2.04vw, 32px); font-weight: 500; line-height: 1.4; }
h2 { margin: 0; font-size: clamp(18px, 14.2px + 1.02vw, 22px); font-weight: 500; }
p { margin: 0; }
a { color: inherit; }
.muted { color: var(--muted-text); }
.cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 24px; }
.card {
	display: grid; align-content: start; gap: 16px; padding: 30px;
	background: var(--card); border: .8px solid var(--border); border-radius: 16px; box-shadow: var(--shadow);
}
.stack { display: grid; gap: 16px; }
.row { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
.tag { padding: 4px 16px; border-radius: 16px; background: var(--secondary-light); font-weight: 700; }
.tag.primary { background: var(--primary-light); }
.tag.accent { background: var(--accent); }
.stages { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin: 0; padding: 0; list-style: none; color: var(--muted-text); }
.stages li { padding-top: 8px; border-top: 8px solid var(--border); }
.stages .done { border-color: var(--primary); }
.stages .current { border-color: var(--foreground); color: var(--foreground); font-weight: 700; }
dl { display: grid; grid-template-columns: auto 1fr; gap: 8px 16px; margin: 0; }
dt { color: var(--muted-text); }
dd { margin: 0; text-align: right; }
.button, main button {
	padding: 6px 16px; border: 0; border-radius: 8px; background: var(--primary); color: var(--foreground);
	font: inherit; font-size: 18px; font-weight: 500; cursor: pointer; text-decoration: none;
}
.button.secondary, button.secondary { background: var(--secondary); }
button.danger { background: var(--accent); }
.button:hover, main button:hover { filter: brightness(.8); }
button.text { padding: 6px; border: 0; background: none; color: var(--muted-text); font: inherit; cursor: pointer; }
:focus-visible { outline: 3px solid var(--primary); outline-offset: 2px; }
input[type="checkbox"] { width: 20px; height: 20px; accent-color: var(--primary); }
select { padding: 6px 12px; border: 1px solid var(--border); border-radius: 8px; background: var(--background); color: inherit; font: inherit; }
`;

export const PATTERN_STYLE = `
html:root { color-scheme: light; font-family: "Gen Jyuu GothicX", "Noto Sans TC", "PingFang TC", sans-serif;
	--line: #ebe9e1; --muted: #787973; --radius: 8px; }
html body { background: #f7f6f2; color: #4f595d; line-height: 1.6; }
html body button { background: #8eb8b1; border: .8px solid #ebe9e1; color: #4f595d; font-weight: 500; }
html body button:hover { filter: brightness(.8); }
html body :is(input, textarea, select) { background: #fff; border: 1px solid #d4c9ba; color: #4f595d; }
html body :focus-visible { outline: 3px solid #8eb8b1; outline-offset: 2px; }
`;
