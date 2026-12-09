/** Drop a leading emoji (and its trailing space) from a server message; the UI shows state with icons. */
export function stripLeadingEmoji(text: string): string {
  return text.replace(/^(?:[\p{Extended_Pictographic}⏹⚠]️?\s*)+/u, '')
}
