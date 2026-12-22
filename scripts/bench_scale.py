#!/usr/bin/env python3
"""Synthetic scale, peak RSS, L1 metrics, and three-tier search benchmark.

Usage:
    backend/.venv/bin/python scripts/bench_scale.py --counts 20000 --check-sla
    backend/.venv/bin/python scripts/bench_scale.py --counts 20000 100000 500000 1000000
"""

from __future__ import annotations

import argparse
import os
import resource
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import orjson

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import AppConfig  # noqa: E402
from app.container import build_container  # noqa: E402
from app.domain.enums import InteractionScope  # noqa: E402
from app.measure.context import MeasureFilter  # noqa: E402
from app.storage.search import SearchFilter  # noqa: E402
from tests.fixtures.qce_factory import (  # noqa: E402
    make_chat_info,
    make_message,
    make_metadata,
    make_sender,
)


def _rss_mib() -> float:
    unit = 1048576.0 if sys.platform == "darwin" else 1024.0
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / unit


def run_single_tier(
    count: int,
    workdir: Path,
    max_mib: float,
    *,
    check_sla: bool = False,
    bench_analytics: bool = False,
) -> None:
    """Benchmark streaming import + FTS5 index, full L1 metrics, and three-tier search."""
    json_path = workdir / f"scale_{count}.json"
    header = {
        "chatInfo": make_chat_info(),
        "metadata": make_metadata(),
        "statistics": {"totalMessages": count},
    }
    senders = [
        make_sender(f"u_scale_{i}", uin=str(10000 + i), group_card=f"压测成员{i}")
        for i in range(1, 11)
    ]
    with json_path.open("wb") as fh:
        fh.write(orjson.dumps(header)[:-1] + b',"messages":[')
        for i in range(count):
            sender = senders[i % len(senders)]
            if i % 500 == 0:
                text = "表情包传播测试 👨‍👩‍👧‍👦 DeepSeek"
            elif i % 10 == 0:
                text = f"讨论热词表情包第 {i} 条消息"
            else:
                text = "合成压测消息内容用于验证导入与检索性能"
            msg = make_message(
                str(i + 1),
                seq=str(i + 1),
                ts_ms=1760000000000 + i * 1000,
                sender=sender,
                elements=[{"type": "text", "data": {"text": text}}],
            )
            if i:
                fh.write(b",")
            fh.write(orjson.dumps(msg))
        fh.write(b"]}")

    container = build_container(AppConfig(data_dir=workdir / "db"))

    def watchdog() -> None:
        while True:
            rss = _rss_mib()
            if rss > max_mib:
                print(
                    f"[EXCEEDED] n={count:,} peak_rss={rss:.1f} MiB > {max_mib:.0f} MiB",
                    flush=True,
                )
                os._exit(75)
            time.sleep(0.05)

    threading.Thread(target=watchdog, daemon=True).start()

    # 1. Streaming import + three-tier FTS5 index build
    t0 = time.perf_counter()
    res = container.import_service.import_source(str(json_path))
    import_s = time.perf_counter() - t0
    assert res.counts.unique_message_count == count

    # 2. Full L1 metrics & three-tier search (on <= 100k tiers)
    l1_s: float | None = None
    search_ms_max: float | None = None
    if count <= 100_000:
        t_l1 = time.perf_counter()
        evaluated, _ = container.workbench_service.evaluate_metrics(
            res.dataset.dataset_id,
            filters=MeasureFilter(interaction_scope=InteractionScope.ALL),
            include_local_assets=True,
            use_cache=False,
        )
        l1_s = time.perf_counter() - t_l1
        assert len(evaluated) >= 10

        queries = ["表情包", "传播 👨‍👩‍👧‍👦", "DeepSeek", "合成压测"]
        timings: list[tuple[str, float]] = []
        for q in queries:
            t_q = time.perf_counter()
            sr = container.search_engine.search(res.dataset, SearchFilter(query=q, limit=50))
            timings.append((q, (time.perf_counter() - t_q) * 1000.0))
            assert sr.total > 0
        search_ms_max = max(ms for _, ms in timings)

    l1_str = f"l1={l1_s:5.2f}s" if l1_s is not None else "l1=  skip"
    if search_ms_max is not None:
        detail = ", ".join(f"{q}:{ms:.1f}ms" for q, ms in timings)
        sr_str = f"search_max={search_ms_max:5.1f}ms [{detail}]"
    else:
        sr_str = "search=skip"
    print(
        f"[OK] n={count:>9,}  import+fts={import_s:5.2f}s  {l1_str}  "
        f"{sr_str}  peak_rss={_rss_mib():6.1f} MiB",
        flush=True,
    )

    if check_sla and count == 20_000:
        assert import_s <= 3.0, f"SLA failed: import+fts {import_s:.2f}s > 3.0s"
        assert l1_s is not None and l1_s <= 2.0, f"SLA failed: L1 {l1_s:.2f}s > 2.0s"
        assert search_ms_max is not None and search_ms_max <= 100.0, (
            f"SLA failed: search {search_ms_max:.1f}ms > 100ms"
        )
        print("[SLA PASSED] 20k import+fts <= 3s, L1 <= 2s, search <= 100ms", flush=True)

    if bench_analytics and count == 20_000:
        t_nlp = time.perf_counter()
        container.workbench_service.evaluate_metrics(
            res.dataset.dataset_id, domain="word", use_cache=False
        )
        container.workbench_service.evaluate_metrics(
            res.dataset.dataset_id, domain="topic", use_cache=False
        )
        container.workbench_service.evaluate_metrics(
            res.dataset.dataset_id, domain="meme", use_cache=False
        )
        nlp_s = time.perf_counter() - t_nlp

        t_net = time.perf_counter()
        container.network_service.get_network(
            res.dataset.dataset_id, interaction_scope=InteractionScope.ALL
        )
        network_s = time.perf_counter() - t_net

        t_evt = time.perf_counter()
        container.events_media_service.get_events(res.dataset.dataset_id)
        container.events_media_service.get_highlight_candidates(res.dataset.dataset_id)
        events_s = time.perf_counter() - t_evt

        print(
            f"[ANALYTICS] n={count:,}  nlp={nlp_s:5.2f}s  network={network_s:5.2f}s  "
            f"events={events_s:5.2f}s  peak_rss={_rss_mib():6.1f} MiB",
            flush=True,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark QCE import, L1 metrics, and search.")
    parser.add_argument(
        "--counts",
        type=int,
        nargs="+",
        default=[20000, 100000, 500000, 1000000],
        help="Message counts to benchmark in isolated subprocesses.",
    )
    parser.add_argument("--max-mib", type=float, default=1024.0, help="RSS ceiling in MiB.")
    parser.add_argument(
        "--check-sla",
        action="store_true",
        help="Assert SLA thresholds on 20,000-message tier.",
    )
    parser.add_argument(
        "--bench-analytics",
        action="store_true",
        help="Also benchmark text, network, and event analytics on 20,000-message tier.",
    )
    parser.add_argument("--worker-count", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--worker-dir", type=str, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.worker_count is not None and args.worker_dir is not None:
        run_single_tier(
            args.worker_count,
            Path(args.worker_dir),
            args.max_mib,
            check_sla=args.check_sla,
            bench_analytics=args.bench_analytics,
        )
        return 0

    failed = False
    for n in args.counts:
        with tempfile.TemporaryDirectory() as tmp:
            cmd = [
                sys.executable,
                __file__,
                "--worker-count",
                str(n),
                "--worker-dir",
                tmp,
                "--max-mib",
                str(args.max_mib),
            ]
            if args.check_sla:
                cmd.append("--check-sla")
            if args.bench_analytics:
                cmd.append("--bench-analytics")
            code = subprocess.call(cmd)
            if code != 0:
                failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
