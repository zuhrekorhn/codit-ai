// Arayüz sunucusunun ayarları ortam değişkenlerinden gelir. Derleme sırasında gerekmezler,
// bu yüzden ilk istek geldiğinde okunurlar.
function required(name: string) {
  const value = process.env[name];
  if (!value) throw new Error(`Ortam değişkeni eksik: ${name}. Örneği .env.example dosyasında.`);
  return value;
}

// Her uygulamanın kendi adresi ve sırları var. Onları tutan değişkenlerin adını uygulama verir.
type Names = { appUrl: string; sessionSecret: string; clientSecret: string };

export type Config = ReturnType<typeof createConfig>;

export function createConfig(names: Names) {
  return {
    // Tarayıcının gördüğü adres. Dönüş adresi istekten değil buradan üretilir, çünkü
    // istekteki Host başlığını gönderen taraf değiştirebilir.
    appUrl: () => new URL(required(names.appUrl)).origin,
    gatewayUrl: () => required("GATEWAY_URL"),
    sessionSecret: () => required(names.sessionSecret),
    issuer: () => new URL(required("KEYCLOAK_ISSUER")),
    clientSecret: () => required(names.clientSecret),
  };
}
