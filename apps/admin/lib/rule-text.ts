// Yönlendirme kurallarının ekrandaki adı ve ne işe yaradığı.
type RuleText = { name: string; note: string };

const TEXT: Record<string, RuleText> = {
  default: {
    name: "Otomatik seçim",
    note: 'Kullanıcı model seçmeyip "Otomatik"te bırakınca cevabı bu model yazar.',
  },
  trial: {
    name: "Ücretsiz deneme",
    note: "Üye olmayan ziyaretçinin ilk sorusunu bu model cevaplayacak. Ücretsiz deneme henüz açık değil.",
  },
};

// Panelin tanımadığı görev türü kendi adıyla görünür.
export const ruleText = (taskType: string): RuleText =>
  TEXT[taskType] ?? { name: taskType, note: "Bu türdeki soruları bu model cevaplar." };

export const ruleName = (taskType: string) => ruleText(taskType).name;
