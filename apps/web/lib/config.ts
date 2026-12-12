// Sunucunun ayarları ortam değişkenlerinden gelir. Derleme sırasında gerekmezler,
// bu yüzden ilk istek geldiğinde okunurlar.
function required(name: string) {
  const value = process.env[name];
  if (!value) throw new Error(`Ortam değişkeni eksik: ${name}. Örneği .env.example dosyasında.`);
  return value;
}

export const config = {
  // Tarayıcının gördüğü adres. Dönüş adresi istekten değil buradan üretilir, çünkü
  // istekteki Host başlığını gönderen taraf değiştirebilir.
  webUrl: () => new URL(required("WEB_URL")).origin,
  gatewayUrl: () => required("GATEWAY_URL"),
  sessionSecret: () => required("WEB_SESSION_SECRET"),
  issuer: () => new URL(required("KEYCLOAK_ISSUER")),
  clientSecret: () => required("KEYCLOAK_WEB_CLIENT_SECRET"),
};
