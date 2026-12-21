"""Yalnızca silme isteklerini kaydeden sahte depo. Silme döngülerinin testleri kullanır."""

from media_jobs_service.ports.file_store import FileStoreBusyError


class Store:
    def __init__(self, *, failing: frozenset[str] = frozenset()) -> None:
        self.failing = failing
        self.deleted: list[str] = []

    async def put(self, key: str, data: bytes, *, wait: float) -> None:
        raise NotImplementedError

    async def get(self, key: str, expected_size: int, *, wait: float) -> bytes:
        raise NotImplementedError

    async def delete(self, key: str, *, wait: float) -> None:
        if key in self.failing:
            raise FileStoreBusyError()
        self.deleted.append(key)
