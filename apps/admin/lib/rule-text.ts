// Yönlendirme kurallarının ekrandaki adı ve ne işe yaradığı.
type RuleText = { name: string; note: string };

const TEXT: Record<string, RuleText> = {
  default: {
    name: "Otomatik seçim",
    note: 'Kullanıcı model seçmeyip "Otomatik"te bırakınca cevabı bu model yazar.',
  },
  trial: {
    name: "Ücretsiz deneme",
    note: "Üye olmayan ziyaretçinin ücretsiz sorusunu bu model cevaplar.",
  },
  router: {
    name: "Yönlendirici",
    note: "Her mesajı önce bu model okur. Görsel istenip istenmediğini ve sorunun türünü söyler, aşağıdaki tür kuralları buna göre çalışır. Her mesajda çalıştığı için hızlı ve ucuz bir model seç. Sistem promptunun görsel bölümü boşsa çalışmaz.",
  },
  conversation_summary: {
    name: "Uzun sohbet özeti",
    note: "Sohbet çok uzayınca eski bölümünü bu model özetler. Sohbetin modeli başka bir firmanınsa özeti o model kendisi çıkarır. Yedek model yok, özet çıkmazsa sohbet özetsiz sürer.",
  },
  coding: {
    name: "Kod soruları",
    note: "Kod, formül ya da komut yazma, hata bulma, yazılım soruları.",
  },
  translation: { name: "Çeviri", note: "Bir metni başka dile çevirme." },
  summarization: {
    name: "Özetleme",
    note: "Verilen metni özetleme, sadeleştirme ya da içinden bilgi çıkarma.",
  },
  writing: { name: "Yazı yazma", note: "Metin yazma ve düzeltme." },
  math: { name: "Matematik", note: "Hesap ve matematik problemleri." },
  reasoning: { name: "Akıl yürütme", note: "Mantık soruları, karar verme, plan ve karşılaştırma." },
  knowledge: { name: "Bilgi soruları", note: "Bilgi sorma, konu anlattırma." },
  simple_chat: { name: "Günlük sohbet", note: "Selam, sohbet, teşekkür ve kısa günlük tavsiye." },
  image: {
    name: "Görsel",
    note: "Kullanıcı sohbette görsel istediğinde bu model çizer. Görselde yedek model yok, çizilemeyen görsel başka modelle tekrar denenmez.",
  },
};

// Yönlendiricinin verdiği görev türleri (services/model, domain/task_type.py). Kuralı olmayan türü
// "default" cevaplar, bu yüzden hepsi kapatılabilir.
export const TASK_RULES = [
  "coding",
  "translation",
  "summarization",
  "writing",
  "math",
  "reasoning",
  "knowledge",
  "simple_chat",
];

// Mesajın görsel isteyip istemediğine ve türüne bakan modelin kuralı. Yedeği olmaz, cevap gelmezse mesaj
// normal cevaplanır.
export const ROUTER_RULE = "router";

// Uzun sohbeti özetleyen modelin kuralı. Yedeği olmaz.
export const SUMMARY_RULE = "conversation_summary";

// Görselin kuralı. Servis onda yalnızca görsel modeline izin verir, yedek modele izin vermez.
export const IMAGE_RULE = "image";

// Kartların sayfadaki sırası.
export const RULE_ORDER = [
  "default",
  ROUTER_RULE,
  ...TASK_RULES,
  "trial",
  IMAGE_RULE,
  SUMMARY_RULE,
];

// Panelin tanımadığı görev türü kendi adıyla görünür.
export const ruleText = (taskType: string): RuleText =>
  TEXT[taskType] ?? { name: taskType, note: "Bu türdeki soruları bu model cevaplar." };

export const ruleName = (taskType: string) => ruleText(taskType).name;
