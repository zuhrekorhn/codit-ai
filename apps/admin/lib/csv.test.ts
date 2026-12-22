// İndirilen dosyanın biçimi.
import { expect, test } from "vitest";

import { toCsv } from "./csv";

test("Türkçe Excel'in açtığı biçimde yazar", () => {
  expect(
    toCsv([
      ["Gün", "Süre (sn)"],
      ["2026-12-18", 4.7],
      ["2026-12-19", null],
    ]),
  ).toBe("\uFEFFGün;Süre (sn)\r\n2026-12-18;4,7\r\n2026-12-19;\r\n");
});

test("ayıraç, tırnak ve satır sonu hücreyi bölmez", () => {
  expect(toCsv([['Ali "A"; Veli\nCan']])).toBe('\uFEFF"Ali ""A""; Veli\nCan"\r\n');
});

test("formül gibi başlayan ad yazı olarak kalır, eksi sayı bozulmaz", () => {
  for (const name of ["=1+1", "+90", "-2", "@SUM(A1)", "\t=1"])
    expect(toCsv([[name]])).toBe(`\uFEFF'${name}\r\n`);
  expect(toCsv([['=HYPERLINK("x";"y")']])).toBe(`\uFEFF"'=HYPERLINK(""x"";""y"")"\r\n`);
  expect(toCsv([[-2]])).toBe("\uFEFF-2\r\n");
});
