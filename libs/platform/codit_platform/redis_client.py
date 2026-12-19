"""Redis bağlantısı: servislerin ortak havuzu.

redis-py'nin kendi havuzu 100 bağlantı dolunca beklemeden hata verir. Yüzlerce cevap aynı anda
akarken sağlam Redis de çökmüş sayılırdı. Bu havuzda istek boşalan bağlantıyı bekler.
"""

from redis.asyncio import BlockingConnectionPool, Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff

# Bir istemcinin açacağı en fazla bağlantı. Komutlar bir milisaniye kadar sürdüğü için az
# bağlantı çok isteğe yeter.
MAX_CONNECTIONS = 50


def create_redis(
    url: str, *, timeout_seconds: float, max_connections: int = MAX_CONNECTIONS
) -> Redis:
    """İstemciyi kurar, Redis'e ilk komutta bağlanır. Kapatınca havuzu da kapanır.

    timeout_seconds sıra beklemeyi, bağlanmayı ve cevabı ayrı ayrı sınırlar. Aşılırsa RedisError
    çıkar. Komut hiç tekrar denenmez, tekrar denemek güvenliyse çağıran dener.
    """
    pool = BlockingConnectionPool.from_url(
        url,
        max_connections=max_connections,
        timeout=timeout_seconds,
        socket_connect_timeout=timeout_seconds,
        socket_timeout=timeout_seconds,
        retry=Retry(NoBackoff(), 0),
    )
    return Redis.from_pool(pool)
