// İçerik denetiminin kanalları, konuları ve kademeleri ekranda nasıl yazılır.
import type { ModerationTopic } from "@codit/api-client";

export const MODERATION_HREF = "/denetim";
export const BLOCKS_HREF = "/denetim/engellenenler";
export const MODERATION_TITLE = "İçerik denetimi";

export const MODERATION_TABS = [
  { href: MODERATION_HREF, name: "Ayarlar" },
  { href: BLOCKS_HREF, name: "Engellenen istekler" },
];

export type Channel = ModerationTopic["channel"];
export type Topic = ModerationTopic["topic"];
export type Level = ModerationTopic["level"];

export const CHANNEL_TEXT: Record<Channel, string> = {
  text: "Yazılan metin",
  image_input: "Yüklenen görsel",
};

export const TOPIC_TEXT: Record<Topic, string> = {
  sexual: "Cinsellik",
  child_sexual: "Çocukların istismarı",
  violence: "Şiddet",
  self_harm: "Kendine zarar verme",
  hate: "Nefret söylemi",
};

// Örneğin "Şiddet, yazılan metin".
export const topicName = (channel: Channel, topic: Topic) =>
  `${TOPIC_TEXT[topic]}, ${CHANNEL_TEXT[channel].toLocaleLowerCase("tr")}`;

// fixed yalnızca çocukların istismarında var, kademesi seçilemez.
export const LEVEL_TEXT: Record<Level, string> = {
  low: "Düşük",
  medium: "Orta",
  high: "Yüksek",
  fixed: "Sabit",
};

const THRESHOLD = new Intl.NumberFormat("tr", { minimumFractionDigits: 2 });

export const thresholdText = (value: number) => THRESHOLD.format(value);

// Engellenen isteklerin süzgeçleri. key adreste durur, value serviste kullanılır.
export const BLOCK_CHANNELS = [
  { key: "metin", name: CHANNEL_TEXT.text, value: "text" },
  { key: "gorsel", name: CHANNEL_TEXT.image_input, value: "image_input" },
] as const satisfies { key: string; name: string; value: Channel }[];

export const BLOCK_TOPICS = [
  { key: "cinsellik", name: TOPIC_TEXT.sexual, value: "sexual" },
  { key: "cocuk", name: TOPIC_TEXT.child_sexual, value: "child_sexual" },
  { key: "siddet", name: TOPIC_TEXT.violence, value: "violence" },
  { key: "kendine-zarar", name: TOPIC_TEXT.self_harm, value: "self_harm" },
  { key: "nefret", name: TOPIC_TEXT.hate, value: "hate" },
] as const satisfies { key: string; name: string; value: Topic }[];
