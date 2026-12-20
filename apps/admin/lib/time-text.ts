// Zamanı Türkiye saatiyle yazar. Bölge yazılmasaydı sunucu kendi saatini kullanırdı.
const TIME = new Intl.DateTimeFormat("tr", {
  dateStyle: "long",
  timeStyle: "short",
  timeZone: "Europe/Istanbul",
});

const DAY = new Intl.DateTimeFormat("tr", { dateStyle: "long", timeZone: "Europe/Istanbul" });

export const timeText = (value: string) => TIME.format(new Date(value));
export const dayText = (value: string) => DAY.format(new Date(value));
