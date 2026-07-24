/** Match TUI `_fold_output`: show all if ≤limit lines, else first 8 + hidden count + last 2. */
export function foldOutput(value: string, limit = 12, raw = false): { text: string; folded: boolean; totalLines: number } {
  const lines = value.split(/\r?\n/);
  if (raw || lines.length <= limit) {
    return { text: value, folded: false, totalLines: lines.length };
  }
  const hidden = lines.length - 10;
  return {
    text: [...lines.slice(0, 8), `… ${hidden} lines hidden`, ...lines.slice(-2)].join("\n"),
    folded: true,
    totalLines: lines.length,
  };
}

export function firstLine(value: string, fallback = ""): string {
  const line = value.split(/\r?\n/).find((part) => part.trim());
  return line?.trim() || fallback;
}
