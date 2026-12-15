// Ziyaretçinin IP'si. Servisler istekleri arayüzün sunucusundan aldığı için IP'yi ancak buradan
// öğrenebilir. Traefik IP başına hız sınırını, account ücretsiz mesaj sınırını buna göre koyar.
import { isIP } from "node:net";

// CLIENT_IP_HEADER, önümüzdeki sunucunun yazdığı başlığın adıdır (ör. Cloudflare'de
// cf-connecting-ip). Önümüzde sunucu yoksa boş kalır, çünkü başlığı tarayıcı uydurabilir.
export function isVisitorIpKnown() {
  return Boolean(process.env.CLIENT_IP_HEADER);
}

export function visitorIp(headers: Headers) {
  const name = process.env.CLIENT_IP_HEADER;
  if (!name) return undefined;
  const address = headers.get(name)?.split(",").at(-1)?.trim() ?? "";
  return isIP(address) ? address : undefined;
}
