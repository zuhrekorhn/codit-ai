"""Yük denemesi: çok sayıda sahte kullanıcı aynı anda yavaş sahte modele mesaj gönderir.

Deneme kurulumunun içinde, konteynerde çalışır. Kurulumu ve komutları infra/load-test/README.md
anlatır. Gerçek modele istek gitmez.

    load_test.py --check                 iki kopyayla cevap, durdurma ve sayfa yenileme
    load_test.py --users 250 --ramp 10   250 kullanıcı 10 saniyeye yayılarak yazar
"""

import argparse
import asyncio
import json
import time
import uuid
from collections import Counter
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Any

import httpx2

GATEWAY = "http://traefik"
COPIES = ("http://codit-yuk-chat-1:8000", "http://codit-yuk-chat-2:8000")
IDENTITY = "http://keycloak:8080"
# Yeni üyenin hoş geldin kredisi, milikredi.
WELCOME = 500_000
# Olaylar kuyruktan geçer. Son cevaptan sonra kredilerin kesinleşmesi en fazla bu kadar beklenir.
SETTLE_SECONDS = 60
# model_service/seed.py'deki fake-slow. Cevabı 40 saniye sürer ve 80 kelimedir.
SLOW_MODEL = "5e1d0000-0000-4000-8000-000000000005"
WORDS = 80
TIMEOUT = httpx2.Timeout(90.0)
NO_LIMITS = httpx2.Limits(max_connections=None, max_keepalive_connections=None)


@dataclass(frozen=True)
class Answer:
    """Bir isteğin sonucu. outcome "ok" ya da hatanın kısa adıdır."""

    outcome: str
    first_word: float | None = None
    # İki kelime arasındaki en uzun bekleme. Sahte model yarım saniyede bir kelime gönderir.
    longest_gap: float = 0.0


def percentile(values: Sequence[float], percent: int) -> float:
    """Değerlerin yüzde kaçı bu sayının altında ya da ona eşit? Boş listede 0."""
    ordered = sorted(values)
    return ordered[max(0, -(-len(ordered) * percent // 100) - 1)] if ordered else 0.0


def summary(answers: Sequence[Answer], reads: Sequence[float], peak: int) -> list[str]:
    outcomes = Counter(answer.outcome for answer in answers)
    failed = len(answers) - outcomes["ok"]
    first = [answer.first_word for answer in answers if answer.first_word is not None]
    gaps = [answer.longest_gap for answer in answers if answer.outcome == "ok"]
    return [
        f"istek {len(answers)}, aynı anda akan en çok {peak}",
        f"hata {failed} (%{100 * failed / len(answers):.1f}) {dict(outcomes)}",
        f"ilk kelime: yarısı {percentile(first, 50):.2f} sn, %95'i {percentile(first, 95):.2f} sn",
        f"en uzun ara: yarısı {percentile(gaps, 50):.2f} sn, %95'i {percentile(gaps, 95):.2f} sn",
        f"okuma isteği: yarısı {percentile(reads, 50):.2f} sn, "
        f"%95'i {percentile(reads, 95):.2f} sn, en uzunu {max(reads, default=0):.2f} sn",
    ]


@dataclass(frozen=True)
class Balance:
    """Bir kullanıcının kredisi, milikredi. answered: cevabını sonuna kadar aldı."""

    answered: bool
    available: int
    reserved: int

    @property
    def is_right(self) -> bool:
        was_charged = self.available < WELCOME
        return self.reserved == 0 and was_charged == self.answered


def credit_summary(balances: Sequence[Balance]) -> str:
    charged = sum(balance.available < WELCOME for balance in balances)
    held = sum(balance.reserved > 0 for balance in balances)
    wrong = sum(not balance.is_right for balance in balances)
    return f"kredi: düşen {charged}, ayrılmış kalan {held}, yanlış {wrong}"


async def events(lines: AsyncIterator[str]) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    name = ""
    async for line in lines:
        if line.startswith("event: "):
            name = line.removeprefix("event: ")
        elif line.startswith("data: "):
            yield name, json.loads(line.removeprefix("data: "))


class User:
    def __init__(self, http: httpx2.AsyncClient, number: int, account: dict[str, str]) -> None:
        self._http = http
        self.path = f"/v1/workspaces/{account['workspace_id']}"
        # Her kullanıcı ayrı bir IP'den gelir, yoksa hepsi Traefik'in tek IP sınırına takılırdı.
        address = f"198.18.{number // 250}.{number % 250 + 1}"
        self._headers = {"Authorization": f"Bearer {account['token']}", "X-Forwarded-For": address}

    def ask(self, base: str = GATEWAY) -> Any:
        body = {
            "content": [{"type": "text", "text": "Yük denemesi"}],
            "selection_mode": "manual",
            "selected_model_id": SLOW_MODEL,
        }
        headers = self._headers | {"Idempotency-Key": str(uuid.uuid4())}
        url = f"{base}{self.path}/conversations"
        return self._http.stream("POST", url, json=body, headers=headers)

    async def call(self, method: str, path: str, base: str = GATEWAY) -> httpx2.Response:
        return await self._http.request(method, f"{base}{self.path}{path}", headers=self._headers)


class Load:
    def __init__(self) -> None:
        self.streaming = 0
        self.peak = 0

    async def answer(self, user: User, delay: float) -> Answer:
        await asyncio.sleep(delay)
        started = time.monotonic()
        try:
            async with user.ask() as response:
                if response.status_code != 200:
                    code = json.loads(await response.aread() or b"{}").get("code", "")
                    return Answer(f"{response.status_code} {code}".strip())
                return await self._follow(response, started)
        except (httpx2.HTTPError, ValueError) as error:
            return Answer(type(error).__name__)

    async def _follow(self, response: httpx2.Response, started: float) -> Answer:
        self.streaming += 1
        self.peak = max(self.peak, self.streaming)
        first, last, gap, words, outcome = None, 0.0, 0.0, 0, "yarıda kaldı"
        try:
            async for name, data in events(response.aiter_lines()):
                now = time.monotonic()
                if name == "delta":
                    words += len(data["text"].split())
                    gap = max(gap, now - last) if first is not None else 0.0
                    first, last = now - started if first is None else first, now
                elif name == "error":
                    outcome = f"akışta {data.get('code')}"
                elif name == "done":
                    outcome = "ok" if words == WORDS else f"{words} kelime"
        finally:
            self.streaming -= 1
        return Answer(outcome, first, gap)


async def read_every_second(user: User, times: list[float]) -> None:
    """Yük sürerken sohbet listesini açan biri ne kadar bekliyor?"""
    while True:
        started = time.monotonic()
        try:
            (await user.call("GET", "/conversations")).raise_for_status()
            times.append(time.monotonic() - started)
        except httpx2.HTTPError:
            times.append(TIMEOUT.read or 0.0)
        await asyncio.sleep(1)


async def read_balances(users: Sequence[User], answers: Sequence[Answer]) -> list[Balance]:
    """Krediler kesinleşene kadar bekler, sonra herkesin kredisini döner."""

    async def read(user: User, answer: Answer) -> Balance:
        body = (await user.call("GET", "/credits")).raise_for_status().json()
        left, held = body["available_millicredits"], body["reserved_millicredits"]
        return Balance(answer.outcome == "ok", left, held)

    deadline = time.monotonic() + SETTLE_SECONDS
    while True:
        balances = [await read(*pair) for pair in zip(users, answers, strict=True)]
        if all(balance.is_right for balance in balances) or time.monotonic() > deadline:
            return balances
        await asyncio.sleep(2)


async def run_load(accounts: list[dict[str, str]], ramp: float) -> None:
    async with httpx2.AsyncClient(timeout=TIMEOUT, limits=NO_LIMITS) as http:
        users = [User(http, number, account) for number, account in enumerate(accounts)]
        reader, *writers = users
        load, reads = Load(), list[float]()
        reading = asyncio.create_task(read_every_second(reader, reads))
        step = ramp / len(writers)
        answers = await asyncio.gather(
            *(load.answer(user, number * step) for number, user in enumerate(writers))
        )
        reading.cancel()
        balances = await read_balances(writers, answers)
    lines = [*summary(answers, reads, load.peak), credit_summary(balances)]
    print("\n".join(lines))  # noqa: T201 (betiğin çıktısı)


async def first_words(
    response: httpx2.Response, stream: AsyncIterator[tuple[str, dict[str, Any]]]
) -> str:
    """Üç kelime gelene kadar okur, mesajın kimliğini döner."""
    if response.status_code != 200:
        raise RuntimeError(f"{response.status_code} {(await response.aread()).decode()}")
    message_id, words = "", 0
    async for name, data in stream:
        message_id = data["message_id"] if name == "meta" else message_id
        words += name == "delta"
        if words == 3:
            return message_id
    raise RuntimeError("Cevap başlamadı.")


def expect(passed: bool, message: dict[str, Any]) -> None:
    if not passed:
        raise RuntimeError(f"Beklenmeyen mesaj: {message}")


async def check_stop(user: User, writer: str, other: str) -> str:
    """Cevabı bir kopya üretirken durdurma isteği diğer kopyaya gider."""
    async with user.ask(writer) as response:
        stream = events(response.aiter_lines())
        message_id = await first_words(response, stream)
        stopped = await user.call("POST", f"/messages/{message_id}/cancel", other)
        started = time.monotonic()
        last = [name async for name, _ in stream][-1]
    message = (await user.call("GET", f"/messages/{message_id}", other)).json()
    took = time.monotonic() - started
    expect(stopped.status_code == 202 and message["status"] == "cancelled", message)
    return f"durdurma: {took:.1f} sn sonra {last}, kayıt {message['status']}"


async def check_refresh(user: User, writer: str, other: str) -> str:
    """Sayfa yenilenince akış kopar ve mesaj diğer kopyadan okunur."""
    async with user.ask(writer) as response:
        message_id = await first_words(response, events(response.aiter_lines()))
    message = (await user.call("GET", f"/messages/{message_id}", other)).json()
    expect(message["status"] == "streaming", message)
    async with asyncio.timeout(60):
        while message["status"] == "streaming":
            await asyncio.sleep(2)
            message = (await user.call("GET", f"/messages/{message_id}", other)).json()
    words = len(message["content"][0]["text"].split())
    expect(message["status"] == "completed" and words == WORDS, message)
    return f"yenileme: cevap arkada bitti, {words} kelime"


async def run_check(accounts: list[dict[str, str]]) -> None:
    first, second = COPIES
    pairs = [(first, second), (second, first)]
    checks = [(check, pair) for check in (check_stop, check_refresh) for pair in pairs]
    async with httpx2.AsyncClient(timeout=TIMEOUT, limits=NO_LIMITS) as http:
        users = [User(http, number, account) for number, account in enumerate(accounts)]
        results = await asyncio.gather(
            *(check(user, *pair) for user, (check, pair) in zip(users, checks, strict=True))
        )
    print("\n".join(results))  # noqa: T201 (betiğin çıktısı)


def main() -> None:
    parser = argparse.ArgumentParser(description="Sahte modelle yük denemesi")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--users", type=int, default=250)
    parser.add_argument("--ramp", type=float, default=10.0)
    options = parser.parse_args()
    # Fazladan bir kullanıcı yük sürerken sohbet listesini okur.
    count = 4 if options.check else options.users + 1
    accounts = httpx2.get(f"{IDENTITY}/users", params={"count": count}, timeout=60).json()
    asyncio.run(run_check(accounts) if options.check else run_load(accounts, options.ramp))


if __name__ == "__main__":
    main()
