// Kredinin ve kredi hareketlerinin ekrandaki yazıları. rate, 1 doların kaç kredi olduğudur.
import { type CreditEntry, creditsOf } from "@codit/api-client";

// En düşük oranda 1 milikredi 0,0001 kredidir.
const NUMBER = new Intl.NumberFormat("tr", { maximumFractionDigits: 4 });
const SIGNED = new Intl.NumberFormat("tr", {
  maximumFractionDigits: 4,
  signDisplay: "exceptZero",
});

// Site aşağı yuvarlar. Yönetici defterin kendisini görür, bu yüzden burada yuvarlanmaz.
export const creditNumber = (millicredits: number, rate: number) =>
  NUMBER.format(creditsOf(millicredits, rate));
export const creditText = (millicredits: number, rate: number) =>
  `${creditNumber(millicredits, rate)} kredi`;
export const changeText = (millicredits: number, rate: number) =>
  SIGNED.format(creditsOf(millicredits, rate));

const SOURCE_TEXT: Record<CreditEntry["source"], string> = {
  trial: "Hoş geldin kredisi",
  adjustment: "Elle verilen kredi",
  subscription: "Abonelik kredisi",
  pack: "Kredi paketi",
};

const SPENT_ON_TEXT: Record<NonNullable<CreditEntry["spent_on"]>, string> = {
  chat: "Sohbet cevabı",
  media: "Görsel ya da video",
};

// title hareketin adıdır. Düşüşlerde kredinin hangi girişten gittiği detail'de yazar.
export function entryText({ type, source, spent_on: spentOn }: CreditEntry) {
  const name = SOURCE_TEXT[source];
  if (type === "grant") return { title: name };
  const detail = `Kaynağı: ${name.toLocaleLowerCase("tr")}`;
  if (type === "spend") return { title: (spentOn && SPENT_ON_TEXT[spentOn]) ?? "Harcama", detail };
  return { title: type === "expire" ? "Süresi doldu" : "Geri alındı", detail };
}
