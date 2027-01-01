from __future__ import annotations

import re
from dataclasses import dataclass

from pydantic import ValidationError

from dros.config_objects import (
    FirewallConfig,
    FwMarkConfig,
    GatewayConfig,
    RouteRuleSetConfig,
    RouteTableConfig,
)
from dros.plugins.base import UpdateContext

SYMMETRIC_RETURN_MASK = 0x0000FF00
SYMMETRIC_RETURN_CLEAR_MASK = (~SYMMETRIC_RETURN_MASK) & 0xFFFFFFFF
SYMMETRIC_RETURN_PRIORITY_START = 2800
SYMMETRIC_RETURN_PRIORITY_END = 2899
SYMMETRIC_RETURN_TABLE_BASE = 1000
SYMMETRIC_RETURN_MAX_SLOTS = 99

_RT_TABLE_SAFE_RE = re.compile(r"[^A-Za-z0-9_.-]+")


@dataclass(frozen=True)
class SymmetricReturnEntry:
    slot: int
    dev: str
    gateway_name: str
    gateway: GatewayConfig
    mark: int
    table: int
    table_name: str
    rule_priority: int

    @property
    def mark_hex(self) -> str:
        return f"0x{self.mark:08x}"

    @property
    def mask_hex(self) -> str:
        return f"0x{SYMMETRIC_RETURN_MASK:08x}"

    @property
    def clear_mask_hex(self) -> str:
        return f"0x{SYMMETRIC_RETURN_CLEAR_MASK:08x}"


def is_symmetric_return_enabled(context: UpdateContext) -> bool:
    firewalls = context.configs.by_kind("Firewall")
    if not firewalls:
        return False
    selected = None
    for obj in sorted(firewalls, key=lambda item: item.name):
        if obj.name == "main":
            selected = obj
            break
    if selected is None:
        selected = sorted(firewalls, key=lambda item: item.name)[0]
    try:
        config = context.configs.resolve_object(selected, FirewallConfig)
    except ValidationError:
        return False
    return bool(config.defaults.get("symmetricReturn", False))


def collect_symmetric_return_entries(context: UpdateContext) -> list[SymmetricReturnEntry]:
    by_dev: dict[str, tuple[str, GatewayConfig]] = {}
    for obj in sorted(context.configs.by_kind("Gateway"), key=lambda item: item.name):
        try:
            gateway = context.configs.resolve_object(obj, GatewayConfig)
        except ValidationError:
            continue
        if not gateway.dev or gateway.nexthops or gateway.dev == "lo":
            continue
        by_dev.setdefault(gateway.dev, (obj.name, gateway))

    entries: list[SymmetricReturnEntry] = []
    for slot, dev in enumerate(sorted(by_dev), start=1):
        gw_name, gateway = by_dev[dev]
        safe_dev = _RT_TABLE_SAFE_RE.sub("-", dev).strip("-") or f"gw{slot}"
        entries.append(
            SymmetricReturnEntry(
                slot=slot,
                dev=dev,
                gateway_name=gw_name,
                gateway=gateway,
                mark=slot << 8,
                table=SYMMETRIC_RETURN_TABLE_BASE + slot,
                table_name=f"dros-ret-{safe_dev}",
                rule_priority=SYMMETRIC_RETURN_PRIORITY_START + slot,
            )
        )
    return entries


def validate_symmetric_return(context: UpdateContext, errors: list[str]) -> None:
    if not is_symmetric_return_enabled(context):
        return

    entries = collect_symmetric_return_entries(context)
    if len(entries) > SYMMETRIC_RETURN_MAX_SLOTS:
        errors.append(
            f"Firewall symmetricReturn supports at most {SYMMETRIC_RETURN_MAX_SLOTS} unique gateway devices, "
            f"found {len(entries)}"
        )

    reserved_tables = {entry.table for entry in entries}

    for obj in context.configs.by_kind("FwMark"):
        try:
            fw = context.configs.resolve_object(obj, FwMarkConfig)
            mask = int(str(fw.mask), 0) if not isinstance(fw.mask, int) else fw.mask
        except (ValidationError, ValueError):
            continue
        if mask & SYMMETRIC_RETURN_MASK:
            errors.append(
                f"FwMark/{obj.name}: spec.mask overlaps reserved symmetricReturn mask "
                f"0x{SYMMETRIC_RETURN_MASK:08x}"
            )

    for obj in context.configs.by_kind("RouteTable"):
        try:
            rt = context.configs.resolve_object(obj, RouteTableConfig)
        except ValidationError:
            continue
        table_id = int(rt.table) if isinstance(rt.table, int) or str(rt.table).isdigit() else None
        if table_id is not None and table_id in reserved_tables:
            errors.append(
                f"RouteTable/{obj.name}: spec.table {table_id} conflicts with reserved "
                f"symmetricReturn table range {SYMMETRIC_RETURN_TABLE_BASE + 1}-"
                f"{SYMMETRIC_RETURN_TABLE_BASE + len(entries)}"
            )

    for obj in context.configs.by_kind("RouteRuleSet"):
        try:
            rs = context.configs.resolve_object(obj, RouteRuleSetConfig)
        except ValidationError:
            continue
        if rs.family != "ipv4":
            continue
        start = rs.managed_priority.start
        end = rs.managed_priority.end
        if not (end < SYMMETRIC_RETURN_PRIORITY_START or start > SYMMETRIC_RETURN_PRIORITY_END):
            errors.append(
                f"RouteRuleSet/{obj.name}: spec.managedPriority {start}-{end} overlaps reserved "
                f"symmetricReturn priority range {SYMMETRIC_RETURN_PRIORITY_START}-"
                f"{SYMMETRIC_RETURN_PRIORITY_END}"
            )
