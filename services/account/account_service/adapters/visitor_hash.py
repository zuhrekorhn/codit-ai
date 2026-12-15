"""Ziyaretçinin IP'sini ve cihaz kimliğini gizli anahtarla hash'ler (HMAC).

Düz hash yetmezdi. IP adreslerinin sayısı sınırlı olduğu için biri hepsini deneyip hash'i geri
bulabilirdi. Anahtar değişirse o günkü sayaçlar sıfırlanır, başka bir şey bozulmaz.
"""

import hashlib
import hmac
import ipaddress
import uuid

from pydantic import SecretStr

from account_service.domain.trial import Visitor

# Bir IPv6 abonesi son 64 biti istediği gibi değiştirebilir.
IPV6_PREFIX = 64


class HmacVisitorHasher:
    def __init__(self, key: SecretStr) -> None:
        self._key = key.get_secret_value().encode()

    def visitor(self, ip: str, device_id: uuid.UUID) -> Visitor:
        return Visitor(self._hash("ip", _network(ip)), self._hash("device", str(device_id)))

    def _hash(self, kind: str, value: str) -> str:
        return hmac.new(self._key, f"{kind}:{value}".encode(), hashlib.sha256).hexdigest()


def _network(ip: str) -> str:
    address = ipaddress.ip_address(ip)
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is None:
            return str(ipaddress.ip_network((address, IPV6_PREFIX), strict=False))
        address = address.ipv4_mapped
    return str(address)
