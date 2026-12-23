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
    name: "Görsel isteği kontrolü",
    note: "Kullanıcının mesajı görsel istiyor mu diye bu model bakar. Her mesajdan önce çalıştığı için hızlı ve ucuz bir model seç. Talimatı sistem promptunun görsel bölümünde yazar, o bölüm boşsa bakılmaz.",
  },
  conversation_summary: {
    name: "Uzun sohbet özeti",
    note: "Sohbet çok uzayınca eski bölümünü bu model özetler. Sohbetin modeli başka bir firmanınsa özeti o model kendisi çıkarır. Yedek model yok, özet çıkmazsa sohbet özetsiz sürer.",
  },
  image: {
    name: "Görsel",
    note: "Kullanıcı sohbette görsel istediğinde bu model çizer. Görselde yedek model yok, çizilemeyen görsel başka modelle tekrar denenmez.",
  },
};

// Mesajın görsel isteyip istemediğine bakan modelin kuralı. Yedeği olmaz, cevap gelmezse mesaj
// normal cevaplanır.
export const ROUTER_RULE = "router";

// Uzun sohbeti özetleyen modelin kuralı. Yedeği olmaz.
export const SUMMARY_RULE = "conversation_summary";

// Görselin kuralı. Servis onda yalnızca görsel modeline izin verir, yedek modele izin vermez.
export const IMAGE_RULE = "image";

// Panelin tanımadığı görev türü kendi adıyla görünür.
export const ruleText = (taskType: string): RuleText =>
  TEXT[taskType] ?? { name: taskType, note: "Bu türdeki soruları bu model cevaplar." };

export const ruleName = (taskType: string) => ruleText(taskType).name;
