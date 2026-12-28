// İçerik denetiminin kanalları, konuları ve kademeleri ekranda nasıl yazılır.
import type { ModerationTopic } from "@codit/api-client";

export const MODERATION_HREF = "/denetim";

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
