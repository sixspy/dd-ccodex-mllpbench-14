"""接收管线：MLLP 解帧 → HL7 扫描 → 路由 → 落册。

路径甲（硬背压 / 入口硬熔断）：解码接收缓冲深度（在途深度或单条无界
超长畸形流的字节深度）一旦顶破上限，入口立即硬熔断——健康灯熄灭、
后续超限字节流即刻丢弃且不建缓冲草稿、落地册停增。闸门判定与落册
写在同一把锁内，两路并发爆深洪峰不会双双写进落地册。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from mllpbench.framing.mllp_codec import MllpFrameError, unwrap_lenient, wrap_hl7_body
from mllpbench.framing.stream_scanner import scan_stream
from mllpbench.hl7.scanner import Hl7ScanError, scan_message
from mllpbench.hl7.validators import (
    validate_ack_code,
    validate_obr_chain,
    validate_pid_registered,
    validate_structure,
    validate_version,
)
from mllpbench import settings
from mllpbench.ledger.book import LandingBook
from mllpbench.ledger.status_codes import IN_TRANSIT, LANDED, REJECTED
from mllpbench.router.engine import RouterEngine
from mllpbench.store.repos import BreakerRepo, PatientRepo, QueueStatsRepo, RejectRepo, dumps_issues

# 拒收/熔断原因码（拒收廊 reason 字段，供验收对照）。
REASON_QUEUE_HARD_BREAK = "queue_hard_break"
REASON_DECODE_BUFFER_OVERRUN = "decode_buffer_overrun"


@dataclass
class IngestReport:
    frames: int = 0
    message_id: int | None = None
    control_id: str = ""
    status: str = ""
    issues: list[str] = field(default_factory=list)
    route_profile: str = ""
    next_hop: str = ""


class IngestPipeline:
    def __init__(self, store) -> None:
        self.store = store
        self.book = LandingBook(store)
        self.patients = PatientRepo(store)
        self.rejects = RejectRepo(store)
        self.queue = QueueStatsRepo(store)
        self.breaker = BreakerRepo(store)
        self.router = RouterEngine()

    # ---- 硬熔断闸门 -----------------------------------------------------

    def _blown_report(self, reason: str, *, control_id: str = "", detail: str = "") -> IngestReport:
        """爆深拒收：即刻丢弃、不建缓冲草稿、落地册停增，仅留拒收廊审计。"""
        report = IngestReport(control_id=control_id, status=REJECTED, issues=[reason])
        self.rejects.add(control_id, reason, detail)
        return report

    def _entrance_blown(self) -> tuple[bool, str]:
        """快速探闸（锁外读熔断标志）：已熔断则入口即刻拒收，不再解帧。"""
        state = self.breaker.state()
        if state.get("tripped"):
            return True, str(state.get("reason") or REASON_QUEUE_HARD_BREAK)
        return False, ""

    def _gate_locked(self, *, byte_depth: int = 0) -> tuple[bool, int, str]:
        """锁内权威闸门：熔断闩锁 / 在途深度硬上限 / 单条字节深度硬上限。"""
        state = self.breaker.state()
        depth = self.book.messages.count_in_transit()
        if state.get("tripped"):
            return True, depth, str(state.get("reason") or REASON_QUEUE_HARD_BREAK)
        if depth >= settings.QUEUE_HARD_LIMIT:
            self.breaker.trip(REASON_QUEUE_HARD_BREAK, depth)
            return True, depth, REASON_QUEUE_HARD_BREAK
        if byte_depth > settings.DECODE_BUFFER_BYTE_LIMIT:
            self.breaker.trip(REASON_DECODE_BUFFER_OVERRUN, depth)
            return True, depth, REASON_DECODE_BUFFER_OVERRUN
        return False, depth, ""

    # ---- 入口 -----------------------------------------------------------

    def ingest_bytes(self, blob: bytes, *, source_facility: str = "LAB") -> list[IngestReport]:
        blown, reason = self._entrance_blown()
        if blown:
            # 已熔断：整条字节流即刻丢弃，不解帧、不建缓冲草稿。
            return [self._blown_report(reason, detail=f"入口硬熔断，丢弃 {len(blob)} 字节")]
        scan = scan_stream(blob)
        leftover_depth = len(scan.leftover)
        with self.store.locked():
            blown, depth, reason = self._gate_locked(byte_depth=leftover_depth)
            if blown:
                return [
                    self._blown_report(
                        reason,
                        detail=f"解码接收缓冲爆深（在途 {depth}，残帧字节 {leftover_depth}），整流丢弃",
                    )
                ]
        reports: list[IngestReport] = []
        for frame in scan.frames:
            reports.append(self.ingest_text(frame.text(), source_facility=source_facility))
        if scan.issues and not reports:
            for issue in scan.issues:
                self.rejects.add("", "mllp_scan", issue)
            rep = IngestReport(issues=scan.issues, status=REJECTED)
            reports.append(rep)
        return reports

    def ingest_text(self, text: str, *, source_facility: str = "LAB") -> IngestReport:
        blown, reason = self._entrance_blown()
        if blown:
            return self._blown_report(reason, detail="入口硬熔断，文本帧即刻丢弃")
        report = IngestReport()
        try:
            msg = scan_message(text)
        except Hl7ScanError as err:
            report.issues.append(str(err))
            self.rejects.add("", "hl7_scan", str(err))
            report.status = REJECTED
            return report
        control_id = msg.control_id()
        report.control_id = control_id
        report.issues.extend(msg.issues)
        report.issues.extend(validate_structure(msg))
        report.issues.extend(validate_version(msg))
        report.issues.extend(validate_pid_registered(msg, self.patients.all_ids()))
        report.issues.extend(validate_obr_chain(msg))
        decision = self.router.decide(msg, source_facility=source_facility)
        report.route_profile = decision.profile_code
        report.next_hop = decision.next_hop
        report.issues.extend(decision.issues)
        with self.store.locked():
            blown, depth, reason = self._gate_locked()
            if blown:
                return self._blown_report(
                    reason,
                    control_id=control_id,
                    detail=f"在途深度 {depth} 顶破硬上限 {settings.QUEUE_HARD_LIMIT}，落册闸已断",
                )
            self.queue.bump_depth(depth + 1)
            if depth >= settings.QUEUE_SOFT_LIMIT:
                report.issues.append("quota_soft")
            status = IN_TRANSIT if decision.accepted else REJECTED
            if decision.accepted and not report.issues:
                status = LANDED
            message_id = self.book.record_inbound(
                control_id=control_id or f"anon-{len(text)}",
                message_type=msg.message_type(),
                payload_text=text,
                route_profile=decision.profile_code,
                status=status,
                issues_json=dumps_issues(report.issues),
            )
            report.message_id = message_id
            report.status = status
            if status == REJECTED:
                self.rejects.add(control_id, "route_or_validate", json.dumps(report.issues, ensure_ascii=False))
            return report

    def ingest_ack_only(self, text: str) -> IngestReport:
        report = IngestReport()
        try:
            msg = scan_message(text)
        except Hl7ScanError as err:
            report.issues.append(str(err))
            return report
        msa = msg.segment("MSA")
        if msa is None:
            report.issues.append("ack_without_msa")
        else:
            code = msa.fields[1] if len(msa.fields) > 1 else ""
            report.issues.extend(validate_ack_code(code))
        control_id = msg.control_id()
        report.control_id = control_id
        parent = self.book.by_control(control_id)
        if parent is None:
            report.issues.append("ack_without_msg")
        return report

    def wrap_preview(self, text: str) -> dict:
        try:
            raw = wrap_hl7_body(text)
        except MllpFrameError as err:
            return {"ok": False, "error": str(err)}
        frame, rest, warnings = unwrap_lenient(raw)
        return {
            "ok": True,
            "byte_length": len(raw),
            "warnings": warnings,
            "rest_length": len(rest),
            "frame_bytes": len(frame.payload) if frame else 0,
        }
