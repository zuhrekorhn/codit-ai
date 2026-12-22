// Metni bloklara bölen kodun testleri. Bölmek metnin anlamını değiştirmemeli.
import { expect, test } from "vitest";

import { blocksOf } from "./markdown-text";

test("paragraf, başlık, kod ve tablo ayrı bloklardır", () => {
  const blocks = ["Bir\niki\n", "# Başlık\n", "```js\na\n\nb\n```\n", "| a |\n| --- |\n| 1 |"];

  expect(blocksOf(blocks.join("\n"))).toEqual(blocks);
});

test.each([
  ["arasında boş satır olan liste", "1. bir\n\n2. iki\n\n- üç\n\n* dört"],
  ["maddenin ikinci paragrafı", "- bir\n\n  devamı\n\n      kod"],
  ["kod bloğunun içi", "~~~\na\n\nb\n```\n\nc\n~~~"],
  ["kapanmamış kod bloğu", "```\na\n\nb"],
  ["bağlantı tanımı", "[site][1]\n\nara\n\n[1]: https://a.com"],
])("%s bölünmez", (_, text) => {
  expect(blocksOf(text)).toEqual([text]);
});
