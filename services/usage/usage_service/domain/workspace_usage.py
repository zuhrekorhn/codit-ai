"""Kullanımın kimden geldiği: üyeler, misafirler ve silinmiş hesaplar."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

# Panel sahiplerin adını account'a tek istekte sorar, orada sınır 100.
MAX_MEMBERS = 50

Who = Literal["member", "trial", "deleted"]


@dataclass(frozen=True)
class Counts:
    """Tutar USD mikro-cent."""

    request_count: int = 0
    failed_count: int = 0
    total_cost: int = 0


@dataclass(frozen=True, kw_only=True)
class MemberUsage(Counts):
    workspace_id: uuid.UUID


@dataclass(frozen=True)
class WorkspaceRows:
    """Veritabanından gelen hali. Kaydı olmayan tür groups'ta yoktur."""

    groups: Mapping[Who, Counts]
    # Bütün üyelerin sayısı, listeye girmeyenler dahil.
    member_count: int
    # En çok istek yapanlar.
    members: tuple[MemberUsage, ...]


@dataclass(frozen=True, kw_only=True)
class OtherMembers(Counts):
    member_count: int


@dataclass(frozen=True)
class WorkspaceUsage:
    members: tuple[MemberUsage, ...]
    other_members: OtherMembers
    trial: Counts
    deleted: Counts


def with_others(rows: WorkspaceRows) -> WorkspaceUsage:
    """Listeye girmeyen üyeleri tek satırda toplar. Böylece satırların toplamı özete eşit kalır."""
    every, listed = rows.groups.get("member", Counts()), rows.members
    return WorkspaceUsage(
        members=listed,
        other_members=OtherMembers(
            member_count=rows.member_count - len(listed),
            request_count=every.request_count - sum(one.request_count for one in listed),
            failed_count=every.failed_count - sum(one.failed_count for one in listed),
            total_cost=every.total_cost - sum(one.total_cost for one in listed),
        ),
        trial=rows.groups.get("trial", Counts()),
        deleted=rows.groups.get("deleted", Counts()),
    )
