export function withinLimit(before: string, after: string, max: number): boolean {
  return after.length <= max || after.length < before.length
}
