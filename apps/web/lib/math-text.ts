// Modelin \(..\) ve \[..\] ile yazdığı formülleri remark-math'in tanıdığı $$..$$ biçimine çevirir.
// Formülün içi kodlanır (encodeURIComponent), içinde boşluk, satır sonu, "|" ve "$" kalmaz.
// Bu yüzden formül ne tabloyu ne listeyi ne de paragrafı böler.
import { codeLines } from "./markdown-text";

// Bizim yazdığımız $$, modelin yazdığından bu görünmez karakterle ayrılır.
const MARK = "\uE000";
const ENCODED = new RegExp(String.raw`\$\$${MARK}([([])([^$\s]+)\$\$`, "g");

const SAME_PARAGRAPH = String.raw`(?!\n[ \t]*\n)`;
// "\\" bir bütündür, "\\[4pt]" bu yüzden formül başı sayılmaz. Satır içi formül paragrafı aşmaz.
const INLINE = String.raw`(?:\\(?![()])[^]|${SAME_PARAGRAPH}[^\\])`;
const DISPLAY = String.raw`(?:\\(?![[\]])[^]|[^\\])`;
const TICKS = "`+(?!`)";

// Metin soldan sağa okunur, her yerde ilk uyan satır alınır. Bu yüzden sıra önemli.
const FINISHED = [
  String.raw`\\\((?<inline>${INLINE}+)\\\)`,
  String.raw`\\\[(?<display>${DISPLAY}+)\\\]`,
  String.raw`\\[^]`,
  `(?<ticks>${TICKS})(?:${SAME_PARAGRAPH}[^])*?(?<!\`)\\k<ticks>(?!\`)`,
  TICKS,
  // Modelin yazdığı $$ ya da formüle bitişik $ bizim işaretimizle karışmamalı.
  String.raw`(?<dollars>\${2,}|\$(?=\\[([])|(?<=\\[)\]])\$)`,
];
// Akan metnin sonunda formül ya da satır içi kod yarım kalmış olabilir.
const GROWING = [
  ...FINISHED.slice(0, 2),
  String.raw`(?<open>(?:\\\(${INLINE}*|\\\[${DISPLAY}*)\\?$|\\$)`,
  ...FINISHED.slice(2, 4),
  `${TICKS}(?:${SAME_PARAGRAPH}[^\`])*$`,
  ...FINISHED.slice(4),
];
const FINISHED_PARTS = new RegExp(FINISHED.join("|"), "g");
const GROWING_PARTS = new RegExp(GROWING.join("|"), "g");

// Akan cevapta yarım formül tamamlanana kadar hiç gösterilmez.
export function encodeMath(text: string, isStreaming: boolean) {
  const segments = splitCode(text.replaceAll(MARK, ""));
  return segments
    .map(({ isCode, lines }, i) => {
      const segment = lines.join("\n");
      if (isCode) return segment;
      const isGrowing = isStreaming && i === segments.length - 1;
      return segment.replace(isGrowing ? GROWING_PARTS : FINISHED_PARTS, encodePart);
    })
    .join("\n");
}

export const hasMath = (text: string) => text.includes(MARK);

// Formülün çizilemediği yerde, örneğin kodun içinde, modelin yazdığı hali görünür.
export function decodeMath(text: string) {
  return text.replace(ENCODED, (_, open: string, source: string) =>
    open === "(" ? `\\(${decodeURIComponent(source)}\\)` : `\\[${decodeURIComponent(source)}\\]`,
  );
}

// remark-math'in bulduğu formülün kendisi ve ayrı satırda mı çizileceği.
export function parseMath(value: string) {
  return { isDisplay: value[1] === "[", source: decodeURIComponent(value.slice(2)).trim() };
}

type Groups = Record<"inline" | "display" | "open" | "dollars", string | undefined>;

// replace() eşleşen yazıdan sonra grupları, yerini, bütün metni ve adlı grupları verir.
function encodePart(part: string, ...rest: unknown[]) {
  const [offset, segment, groups] = rest.slice(-3) as [number, string, Groups];
  const source = groups.inline ?? groups.display;
  if (source?.trim()) {
    const open = groups.inline ? "(" : "[";
    const formula = withoutQuoteMarks(source, segment, offset);
    // Yarısı gelmiş bir emoji encodeURIComponent'e hata verdirir.
    const encoded = encodeURIComponent(formula.replace(/\p{Surrogate}/gu, "\uFFFD"));
    return `$$${MARK}${open}${encoded}$$`;
  }
  if (groups.open) return "";
  return groups.dollars ? part.replaceAll("$", "\\$") : part;
}

// Alıntıda her satırın başında ">" olur. O işaret formüle ait değildir.
function withoutQuoteMarks(source: string, segment: string, offset: number) {
  const line = segment.slice(segment.lastIndexOf("\n", offset) + 1, offset);
  return /^\s*>/.test(line) ? source.replace(/\n\s*(?:> ?)+/g, "\n") : source;
}

// Metni kod bloğu olan ve olmayan parçalara ayırır.
function splitCode(text: string) {
  const lines = text.split("\n");
  const { isCode } = codeLines(lines);
  const segments: { isCode: boolean; lines: string[] }[] = [];
  lines.forEach((line, i) => {
    if (segments.at(-1)?.isCode !== isCode[i]) segments.push({ isCode: isCode[i]!, lines: [] });
    segments.at(-1)!.lines.push(line);
  });
  return segments;
}
