export function toStoredMarkdown(markdown: string): string {
  return markdown
    .replace(/^<br \/>$/gm, '')
    .replace(/\n{3,}/g, '\n\n')
    .trimEnd()
}
