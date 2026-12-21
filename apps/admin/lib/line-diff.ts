// İki metnin satır satır farkı. Ortak satırlar en uzun ortak alt dizi (LCS) ile bulunur.
// Prompt en fazla birkaç yüz satırdır, iki boyutlu tablo bu boyda hızlıdır.
export type DiffLine = { kind: "same" | "added" | "removed"; text: string };

export function lineDiff(before: string, after: string): DiffLine[] {
  const old = lines(before);
  const next = lines(after);
  // common[i][j]: old[i..] ile next[j..] arasındaki en uzun ortak satır dizisinin uzunluğu.
  const common = Array.from({ length: old.length + 1 }, () =>
    new Array<number>(next.length + 1).fill(0),
  );
  for (let i = old.length - 1; i >= 0; i--) {
    for (let j = next.length - 1; j >= 0; j--) {
      common[i]![j] =
        old[i] === next[j]
          ? common[i + 1]![j + 1]! + 1
          : Math.max(common[i + 1]![j]!, common[i]![j + 1]!);
    }
  }
  const diff: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < old.length || j < next.length) {
    if (i < old.length && j < next.length && old[i] === next[j]) {
      diff.push({ kind: "same", text: old[i++]! });
      j++;
    } else if (i < old.length && (j === next.length || common[i + 1]![j]! >= common[i]![j + 1]!)) {
      // Eşitlikte önce silinen satır yazılır, değişen satır eski ve yeni haliyle alt alta durur.
      diff.push({ kind: "removed", text: old[i++]! });
    } else {
      diff.push({ kind: "added", text: next[j++]! });
    }
  }
  return diff;
}

function lines(text: string) {
  return text === "" ? [] : text.replaceAll("\r\n", "\n").split("\n");
}

export type ShownLine = DiffLine | { kind: "skipped"; count: number };

// Değişikliğin çevresinde context kadar ortak satır bırakır, uzun ortak bölümleri tek satıra indirir.
// Değişiklik uzun metnin sonundaysa da ilk bakışta görünür.
export function aroundChanges(diff: DiffLine[], context: number): ShownLine[] {
  const isNear = (index: number) =>
    diff
      .slice(Math.max(0, index - context), index + context + 1)
      .some(({ kind }) => kind !== "same");
  const shown: ShownLine[] = [];
  diff.forEach((line, index) => {
    if (line.kind !== "same" || isNear(index)) return shown.push(line);
    const last = shown.at(-1);
    if (last?.kind === "skipped") last.count++;
    else shown.push({ kind: "skipped", count: 1 });
  });
  return shown;
}
