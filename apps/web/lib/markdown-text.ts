// Cevabın metnini ekrana çizilmeden önce hazırlar: yarım satırı bekletir ve metni bloklara böler.

// Yalnızca işaretlerden oluşan satır: "-", "##", "1.", "```" gibi.
const ONLY_MARKS = /^\s*(?:[-=*_+#>|:`~\s]+|\d{1,9}[.)])$/;
// Kod bloğu listenin ya da alıntının içinde de başlayabilir.
const FENCE = /^(?:[\s>]|[-*+]\s|\d{1,9}[.)]\s)*(`{3,}|~{3,})/;
// Boş satırdan sonra en baştan başlayan ve liste olmayan satır her zaman yeni bir bloktur.
const BLOCK_START = /^(?![-*+]\s|\d{1,9}[.)]\s)\S/;
// "[1]: adres" gibi tanımlar metnin başka yerindeki bağlantıları tamamlar.
const DEFINITION = /^ {0,3}\[[^\]]+\]:/m;

// Markdown'da bir satırın ne olduğu çoğu zaman devamından anlaşılır: "| Ad |" önce düz yazı,
// sonraki satır gelince tablo olur. Akan cevapta ekran zıplamasın diye böyle bir satır, ne olduğu
// belli olana kadar gösterilmez.
export function withoutPartialEnd(text: string) {
  const lines = text.split("\n");
  // Metin satır sonuyla bitiyorsa son satır daha yazılmamıştır.
  if (lines.at(-1) === "" || ONLY_MARKS.test(lines.at(-1)!)) lines.pop();
  if (!codeLines(lines).isOpen) {
    dropTableStart(lines);
    hideAddress(lines);
  }
  return lines.join("\n");
}

// Birbirinden bağımsız çizilebilecek parçalar. Akan cevapta yalnızca sonuncusu değişir, böylece
// uzun bir cevap her yeni kelimede baştan işlenmez.
export function blocksOf(text: string) {
  if (DEFINITION.test(text)) return [text];
  const lines = text.split("\n");
  const { isCode } = codeLines(lines);
  const blocks: string[][] = [[]];
  lines.forEach((line, i) => {
    const isStart = i > 0 && !isCode[i] && lines[i - 1]!.trim() === "" && BLOCK_START.test(line);
    if (isStart) blocks.push([]);
    blocks.at(-1)!.push(line);
  });
  return blocks.map((block) => block.join("\n"));
}

// Hangi satırların kod bloğunun içinde olduğu. Bloğu açan satır içeride sayılmaz.
export function codeLines(lines: string[]) {
  let open: string | null = null;
  const isCode = lines.map((line) => {
    const wasOpen = open !== null;
    const fence = FENCE.exec(line)?.[1];
    if (fence && !open) open = fence;
    else if (fence && open && fence[0] === open[0] && fence.length >= open.length) open = null;
    return wasOpen;
  });
  return { isCode, isOpen: open !== null };
}

// Bağlantının adresi tamamlanana kadar yalnızca yazısı görünür, görselin hiçbir şeyi görünmez.
function hideAddress(lines: string[]) {
  const last = lines.pop();
  if (last === undefined) return;
  lines.push(
    last
      // Kaynağın parantezi kapanana kadar hiçbir şeyi görünmez (lib/citations.ts).
      .replace(/\s*\(\[[^\]]*(?:\](?:\([^)]*\)?)?)?$/, "")
      .replace(/!\[[^\]]*(?:\](?:\([^)]*)?)?$/, "")
      .replace(/\[([^\]]*)\]\([^)]*$/, "$1"),
  );
}

// Tablo, başlığının altındaki ayırıcı satır tamamlanınca başlar. Ondan önceki tek satır bekletilir.
function dropTableStart(lines: string[]) {
  const isHeader = lines.at(-1)?.trimStart().startsWith("|");
  if (isHeader && !lines.at(-2)?.trimStart().startsWith("|")) lines.pop();
}
