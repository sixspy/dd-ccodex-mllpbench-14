"""运行配置。"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = ROOT / "data" / "mllpbench.sqlite"
DEFAULT_FIXTURES = ROOT / "fixtures"

MLLPBENCH_DB = Path(os.environ.get("MLLPBENCH_DB", str(DEFAULT_DB)))
MLLPBENCH_FIXTURES = Path(os.environ.get("MLLPBENCH_FIXTURES", str(DEFAULT_FIXTURES)))
SESSION_TTL_SECONDS = int(os.environ.get("MLLPBENCH_SESSION_TTL", "28800"))
STATIC_DIR = ROOT / "static"
HOST_PORT = 15426
QUEUE_SOFT_LIMIT = int(os.environ.get("MLLPBENCH_QUEUE_SOFT", "500"))
QUEUE_HARD_LIMIT = int(os.environ.get("MLLPBENCH_QUEUE_HARD", "800"))
# 解码接收缓冲字节上限：单条无界超长畸形流（缺失结束定界字节）一旦顶破即硬熔断。
DECODE_BUFFER_BYTE_LIMIT = int(os.environ.get("MLLPBENCH_DECODE_BYTE_LIMIT", str(64 * 1024)))
# 急诊信息预算：爆深风暴下单条拒收耗时中位数不得越过该阈值。
REJECT_LATENCY_BUDGET_MS = float(os.environ.get("MLLPBENCH_REJECT_BUDGET_MS", "250"))