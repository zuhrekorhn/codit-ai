# infra

Yerel geliştirme ortamının altyapı parçaları. Parçaların listesi repo kökündeki `compose.yaml` dosyasındadır. Bu klasörde onların ayar dosyaları durur (veritabanı başlangıç betikleri, kuyruk tanımları gibi).

## Profiller

Her parça bilgisayarda bellek kullanır, o yüzden yalnızca o an gerekenler açılır. Profil, bir parçanın hangi grupta olduğunu söyler.

| Profil | Parçalar | Ne zaman gerekir |
|---|---|---|
| (profilsiz) | PostgreSQL, Redis, RabbitMQ | Her zaman. Profili olmayan parça her `up` komutunda açılır. |
| `auth` | Keycloak | Giriş ve token gereken işlerde (Faz 3'ten itibaren) |
| `obs` | Grafana, Prometheus, Loki, Tempo | Log, metrik ve iz bakarken (Faz 6'dan itibaren) |

Parçalar kendi işlerinde eklenir: PostgreSQL ve Redis #28, RabbitMQ #29.

## Komutlar

Repo kökünde çalıştırılır.

```
docker compose up -d                          # profilsiz parçaları arka planda açar
docker compose --profile auth up -d           # Keycloak'ı da açar
docker compose --profile auth --profile obs up -d
docker compose ps                             # çalışanları ve sağlık durumlarını gösterir
docker compose logs -f <parça>                # bir parçanın logunu izler
docker compose down                           # durdurur, veriler kalır
docker compose down -v                        # durdurur ve verileri de siler
docker compose config                         # dosyanın geçerli olup olmadığını gösterir
```

`--profile` ile açılan bir parçayı durdurmak için `down` komutuna da aynı profil verilir.

## Bellek

Docker Desktop, Windows'ta WSL 2 sanal makinesinin içinde çalışır. Sanal makinenin kullanabileceği bellek `C:\Users\<kullanıcı>\.wslconfig` dosyasında sınırlanır. Bu dosya repoda değildir, her geliştirici kendi bilgisayarında ayarlar.

Önerilen ayar (16 GB bellekli bilgisayar için):

```ini
[wsl2]
memory=6GB
processors=8
```

Dosyayı değiştirdikten sonra Docker Desktop kapatılır, PowerShell'de `wsl --shutdown` çalıştırılır ve Docker Desktop yeniden açılır. Ayarın geçtiğini görmek için:

```
docker info --format "{{.MemTotal}}"
```

Bütün profiller birden açıkken 6 GB yetmezse önce `obs` kapatılır.
