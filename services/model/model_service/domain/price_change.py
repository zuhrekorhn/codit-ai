"""Listedeki yeni fiyat kendiliğinden kaydedilir mi, yoksa yöneticiye mi sorulur? (ADR 0019)"""

import dataclasses
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from model_service.domain.managed_model import PriceAmounts

# İkinci kaynak yeni fiyatı bu süre boyunca doğrulamazsa yöneticiye sorulur.
ASK_AFTER = timedelta(hours=24)
# Bir ücret bir seferde en çok bu kadar katına çıkarsa ya da bu kadarda birine inerse olağandır.
USUAL_RATIO = 2

# same: fiyatımız listeyle aynı. ignore: yönetici bu fiyatı reddetti. check: ikinci kaynağa
# bakılmalı.
FirstLook = Literal["same", "ignore", "apply", "check", "ask"]
Verdict = Literal["apply", "wait", "ask"]


@dataclass(frozen=True)
class PriceCase:
    """Bir modelin bizdeki ve listedeki fiyatı."""

    current: PriceAmounts
    listed: PriceAmounts
    # current daha önce listeyle aynı görüldü. False ise yönetici fiyatı bilerek farklı girmiştir.
    was_same: bool
    # Bir insanın ya da ikinci kaynağın doğruladığı son fiyat. Art arda gelen küçük artışlar
    # toplamda sınırı aşarsa bununla fark edilir.
    confirmed: PriceAmounts
    # Kaydedilmiş ama henüz başlamamış fiyat.
    upcoming: PriceAmounts | None = None
    # Yöneticinin current geçerliyken reddettiği son liste fiyatı.
    rejected: PriceAmounts | None = None


def first_look(case: PriceCase) -> FirstLook:
    if case.listed == (case.upcoming or case.current):
        return "same"
    if case.listed == case.rejected:
        return "ignore"
    if case.upcoming is not None or not case.was_same:
        return "ask"
    is_usual = _is_usual(case.current, case.listed) and _is_usual(case.confirmed, case.listed)
    return "apply" if is_usual else "check"


def after_check(case: PriceCase, second: PriceAmounts | None, waited: timedelta) -> Verdict:
    """İkinci kaynağa bakıldıktan sonraki karar. second, kaynak fiyatı vermediyse None."""
    if second is not None and _confirms(case, second):
        return "apply"
    return "ask" if waited >= ASK_AFTER else "wait"


def _confirms(case: PriceCase, second: PriceAmounts) -> bool:
    """İkinci kaynak giriş, çıkış ve değişen ücretlerin hepsinde aynı tutarı mı söylüyor?

    Orada da boş olan bir ücret doğrulanmış sayılmaz, kaynak o ücreti hiç yazmıyor olabilir.
    """
    current, listed, other = (
        dataclasses.asdict(price) for price in (case.current, case.listed, second)
    )
    names = {"input_per_mtok", "output_per_mtok"}
    names |= {name for name, value in listed.items() if value != current[name]}
    return all(listed[name] is not None and listed[name] == other[name] for name in names)


def _is_usual(old: PriceAmounts, new: PriceAmounts) -> bool:
    if _lost_a_price(old, new) or _changed_shape(old, new):
        return False
    before, after = _charged(old), _charged(new)
    return all(_is_near(before[name], after[name]) for name in before)


def _is_near(old: int, new: int) -> bool:
    """Sıfır yalnızca sıfıra yakındır. Ücretin bedavaya dönmesi olağan dışıdır."""
    if old == 0 or new == 0:
        return old == new
    return new <= old * USUAL_RATIO and old <= new * USUAL_RATIO


def _lost_a_price(old: PriceAmounts, new: PriceAmounts) -> bool:
    after = dataclasses.asdict(new)
    return any(
        value is not None and after[name] is None for name, value in dataclasses.asdict(old).items()
    )


def _changed_shape(old: PriceAmounts, new: PriceAmounts) -> bool:
    """Oranla ölçülemeyen değişiklikler: zam sınırı, yeni arama ücreti ve fiyatın birimi."""
    moved_limit = old.long_above_tokens not in (None, new.long_above_tokens)
    new_search = old.web_search_per_call is None and new.web_search_per_call is not None
    return moved_limit or new_search or old.unit != new.unit


def _charged(price: PriceAmounts) -> dict[str, int]:
    """Bugün gerçekten alınan ücretler.

    Önbellek ücreti boşsa giriş ücreti, uzun girişin zammı yoksa normal ücret alınır
    (domain/usage.py). Listeye yeni eklenen ücret bu yüzden onlarla karşılaştırılır.
    """
    long_input = _or(price.long_input_per_mtok, price.input_per_mtok)
    has_long = price.long_above_tokens is not None
    cache_read = _or(price.cache_read_per_mtok, price.input_per_mtok)
    cache_write = _or(price.cache_write_per_mtok, price.input_per_mtok)
    charged = {
        "input": price.input_per_mtok,
        "output": price.output_per_mtok,
        "cache_read": cache_read,
        "cache_write": cache_write,
        "long_input": long_input,
        "long_output": _or(price.long_output_per_mtok, price.output_per_mtok),
        "long_cache_read": _or(
            price.long_cache_read_per_mtok, long_input if has_long else cache_read
        ),
        "long_cache_write": _or(
            price.long_cache_write_per_mtok, long_input if has_long else cache_write
        ),
        "unit": price.unit_price,
        "web_search": price.web_search_per_call,
    }
    return {name: value or 0 for name, value in charged.items()}


def _or(value: int | None, fallback: int | None) -> int | None:
    # 0 geçerli bir fiyattır, bu yüzden "or" değil None kontrolü.
    return fallback if value is None else value
