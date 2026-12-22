// Türkçe Excel'in çift tıklayınca doğru açtığı CSV. Ayıracı noktalı virgül, ondalığı virgüldür.
export type Cell = string | number | null;

// Excel bu işaretlerle başlayan hücreyi formül sayar. Kullanıcı adına yazılan formül çalışmasın.
const FORMULA = /^[=+\-@\t\r]/;

function cellText(cell: Cell) {
  if (cell === null) return "";
  if (typeof cell === "number") return String(cell).replace(".", ",");
  const safe = FORMULA.test(cell) ? `'${cell}` : cell;
  return /[";\r\n]/.test(safe) ? `"${safe.replaceAll('"', '""')}"` : safe;
}

// Baştaki işaret (BOM) olmazsa Excel Türkçe harfleri bozar.
export const toCsv = (rows: Cell[][]) =>
  `\uFEFF${rows.map((row) => row.map(cellText).join(";")).join("\r\n")}\r\n`;
