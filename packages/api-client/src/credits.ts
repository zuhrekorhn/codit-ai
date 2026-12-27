// Servisin sabit birimini (milikredi) ekrandaki krediye çevirir. Site de panel de yalnızca bunu
// kullanır, oran değişince her yer birlikte değişir (billing.yaml, credits_per_usd).
const MILLICREDITS_PER_USD = 1_000_000;

export const creditsOf = (millicredits: number, creditsPerUsd: number) =>
  (millicredits * creditsPerUsd) / MILLICREDITS_PER_USD;

// Kredi yazılan formlar için. Seçilebilen her oranda tam kredi tam sayı milikredidir.
export const millicreditsOf = (credits: number, creditsPerUsd: number) =>
  (credits * MILLICREDITS_PER_USD) / creditsPerUsd;
