"""Bağımlılık cevap vermedi. API bunu 503 service_unavailable olarak döner."""


class UnavailableError(Exception):
    """Servis, veritabanı ya da depo şu an cevap vermiyor. Mesaj yalnızca bağımlılığın adıdır."""

    def __init__(self, dependency: str) -> None:
        super().__init__(dependency)
        self.dependency = dependency
