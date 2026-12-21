// Satır farkının testleri.
import { expect, test } from "vitest";

import { aroundChanges, lineDiff } from "./line-diff";

const short = (before: string, after: string) =>
  lineDiff(before, after).map(
    ({ kind, text }) => `${{ same: " ", added: "+", removed: "-" }[kind]}${text}`,
  );

test("aynı metinde her satır ortaktır", () => {
  expect(short("a\nb", "a\nb")).toEqual([" a", " b"]);
});

test("değişen satır önce silinmiş, sonra eklenmiş görünür", () => {
  expect(short("a\nb\nc", "a\nB\nc")).toEqual([" a", "-b", "+B", " c"]);
});

test("araya giren ve sondan çıkan satırlar bulunur", () => {
  expect(short("a\nc\nd", "a\nb\nc")).toEqual([" a", "+b", " c", "-d"]);
});

test("boş metinle fark bütün satırlardır", () => {
  expect(short("", "a\nb")).toEqual(["+a", "+b"]);
  expect(short("a", "")).toEqual(["-a"]);
});

test("değişikliğin uzağındaki ortak satırlar tek satıra iner", () => {
  const diff = lineDiff("a\nb\nc\nd\ne\nf", "a\nb\nc\nd\ne\nF");

  expect(aroundChanges(diff, 1)).toEqual([
    { kind: "skipped", count: 4 },
    { kind: "same", text: "e" },
    { kind: "removed", text: "f" },
    { kind: "added", text: "F" },
  ]);
});
