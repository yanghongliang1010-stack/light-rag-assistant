"""Public, generated chunking properties and reproducible quality measurements."""

from __future__ import annotations

import argparse
import json
import sqlite3
import time
import unittest
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from app.knowledge_chunking import (
    ChunkingConfig,
    KnowledgeChunkingError,
    KnowledgeContentBlock,
    chunk_document,
    content_md5,
    deserialize_chunking_config,
    deserialize_content_blocks,
    normalize_chunking_config,
    normalize_content_blocks,
    render_content_text,
    serialize_chunking_config,
    serialize_content_blocks,
)
from app.retrieval import split_text, tokenize


@dataclass(frozen=True)
class Scenario:
    key: str
    family: str
    blocks: tuple[KnowledgeContentBlock, ...]
    config: ChunkingConfig


def generated_scenarios() -> tuple[Scenario, ...]:
    """Twelve different content shapes, each with fifteen independent public documents."""
    configs = (
        ChunkingConfig(200, 80, 0),
        ChunkingConfig(200, 80, 79),
        ChunkingConfig(240, 100, 30),
        ChunkingConfig(800, 160, 24),
        ChunkingConfig(1000, 1000, 0),
        ChunkingConfig(4000, 1000, 999),
    )
    scenarios = []
    for number in range(15):
        table = "| 批次 | 商品 | 数量 |\n| --- | --- | --- |\n" + "\n".join(
            f"| {number}-{row} | public-{row} | {row + number + 1} |" for row in range(8 + number)
        )
        image = f"第 {number} 张公开示意图：橙色标签表示待核对库存。" + "\n".join(
            f"区域 {row}：显示 {number + row + 1} 个完整包装。" for row in range(number + 4)
        )
        boundary = (80, 160, 200, 800, 4000)[number // 3] + (number % 3) - 1
        boundary_text = (f"边界{number:02d} " + "界" * boundary)[:boundary]
        shapes = {
            "chinese": (
                KnowledgeContentBlock(
                    "text",
                    "\n".join(
                        f"第 {row} 项规则：批次 {number} 的核对时限为 {row + number + 2} 天。"
                        for row in range(12 + number)
                    ),
                ),
            ),
            "english": (
                KnowledgeContentBlock(
                    "text",
                    "\n\n".join(
                        f"Public batch {number} has {row + 1} items.  Check shelf {row} before release!"
                        for row in range(8 + number)
                    ),
                ),
            ),
            "bilingual": (
                KnowledgeContentBlock(
                    "text",
                    "\n".join(
                        f"批次 {number}-{row}: SKU_{row:04d} uses cold-chain 冷链配送。 Verify stock={row + 7}."
                        for row in range(9 + number)
                    ),
                ),
            ),
            "markdown-table": (KnowledgeContentBlock("table", table, f"库存表 {number}"),),
            "image-description": (
                KnowledgeContentBlock(
                    "image", image, f"示意图 {number}", f"media-public-fixture-{number}"
                ),
            ),
            "mixed-blocks": (
                KnowledgeContentBlock("text", f"公开批次 {number}。\n\n先读说明，再核对表格。"),
                KnowledgeContentBlock("table", table, f"明细 {number}"),
                KnowledgeContentBlock("image", image, f"附图 {number}", f"asset:public-{number}"),
            ),
            "emoji": (
                KnowledgeContentBlock(
                    "text",
                    "\n".join(
                        f"区域 {number}-{row} 🟠 📦 👩‍🔬 e\u0301：核对包装，完成后登记 ✅。"
                        for row in range(8 + number)
                    ),
                ),
            ),
            "whitespace": (
                KnowledgeContentBlock(
                    "text",
                    f"  公开批次 {number}\r\n\r\n"
                    + "\t\n".join(
                        f"商品 {row}\t数量  {number + row}\t检查完成。 "
                        for row in range(10 + number)
                    )
                    + "\n  ",
                ),
            ),
            "long-chinese": (
                KnowledgeContentBlock(
                    "text",
                    f"长句第{number}项"
                    + "".join(f"区{row}核对库存和包装完整性" for row in range(60 + number * 3)),
                ),
            ),
            "long-english": (
                KnowledgeContentBlock(
                    "text",
                    f"public{number}_"
                    + "".join(f"inventory{row:04d}inspection" for row in range(45 + number)),
                ),
            ),
            "punctuation": (
                KnowledgeContentBlock(
                    "text",
                    "\n".join(
                        f'Batch {number}-{row}: value={row}.50; e.g. "check".  规则：“先核对！再登记？”'
                        for row in range(8 + number)
                    ),
                ),
            ),
            "length-boundary": (KnowledgeContentBlock("text", boundary_text),),
        }
        for family, blocks in shapes.items():
            scenarios.append(
                Scenario(f"{family}-{number:02d}", family, blocks, configs[number % len(configs)])
            )
    return tuple(scenarios)


def _reconstruct(children: list[str], overlap: int) -> str:
    if not children:
        return ""
    return children[0] + "".join(piece[overlap:] for piece in children[1:])


def _case_checks(case: Scenario) -> dict[str, tuple[bool, float]]:
    blocks = normalize_content_blocks(content_blocks=case.blocks)
    parents, children = chunk_document(
        document_version_id=case.key, content_blocks=blocks, chunking_config=case.config
    )
    source_texts = [render_content_text((block,)) for block in blocks]
    source_texts_lower = [text.lower() for text in source_texts]
    recovered = [
        "".join(parent.text for parent in parents if parent.block_position == position)
        for position in range(1, len(blocks) + 1)
    ]
    parents_by_id = {parent.chunk_id: parent for parent in parents}
    checks = {
        "source_character_coverage": lambda: all(
            Counter(left) == Counter(right) for left, right in zip(source_texts, recovered)
        ),
        "source_order_reconstruction": lambda: source_texts == recovered,
        "size_bounds": lambda: (
            all(0 < len(parent.text) <= case.config.parent_chunk_size for parent in parents)
            and all(0 < len(child.text) <= case.config.child_chunk_size for child in children)
        ),
        "parent_child_consistency": lambda: all(
            child.parent_chunk_id in parents_by_id
            and child.parent_text == parents_by_id[child.parent_chunk_id].text
            and child.text in child.parent_text
            and child.content_kind == parents_by_id[child.parent_chunk_id].content_kind
            and child.document_version_id == case.key
            for child in children
        ),
        "child_overlap_reconstruction": lambda: all(
            _reconstruct(
                [child.text for child in children if child.parent_chunk_id == parent.chunk_id],
                case.config.child_chunk_overlap,
            )
            == parent.text
            for parent in parents
        ),
        "stable_unique_ids": lambda: (
            (parents, children)
            == chunk_document(
                document_version_id=case.key, content_blocks=blocks, chunking_config=case.config
            )
            and len({item.chunk_id for item in parents}) == len(parents)
            and len({item.chunk_id for item in children}) == len(children)
            and [child.child_position for child in children] == list(range(1, len(children) + 1))
        ),
        "tokens_not_fabricated": lambda: all(
            token in source_texts_lower[parents_by_id[child.parent_chunk_id].block_position - 1]
            for child in children
            for token in tokenize(child.text)
        ),
        "legacy_split_reconstruction": lambda: all(
            "".join(split_text(text, case.config.child_chunk_size)) == text.strip()
            for text in source_texts
        ),
    }
    persisted = json.loads(
        json.dumps(
            {
                "blocks": serialize_content_blocks(blocks),
                "config": serialize_chunking_config(case.config),
            },
            ensure_ascii=False,
        )
    )
    restored = deserialize_content_blocks(persisted["blocks"])
    checks["json_round_trip"] = lambda: (
        blocks == restored
        and content_md5(blocks) == content_md5(restored)
        and (parents, children)
        == chunk_document(
            document_version_id=case.key,
            content_blocks=restored,
            chunking_config=deserialize_chunking_config(persisted["config"]),
        )
    )
    checks["asset_reference_not_rendered"] = lambda: all(
        block.asset_ref not in render_content_text(blocks)
        and all(block.asset_ref not in parent.text for parent in parents)
        and all(block.asset_ref not in child.text for child in children)
        for block in blocks
        if block.asset_ref
    )

    def persisted_json_matches() -> bool:
        with closing(sqlite3.connect(":memory:")) as database:
            database.execute("CREATE TABLE public_knowledge (body_json TEXT NOT NULL)")
            database.execute(
                "INSERT INTO public_knowledge VALUES (?)",
                (json.dumps(persisted, ensure_ascii=False),),
            )
            database.commit()
            stored = json.loads(
                database.execute("SELECT body_json FROM public_knowledge").fetchone()[0]
            )
        return (
            deserialize_content_blocks(stored["blocks"]) == blocks
            and deserialize_chunking_config(stored["config"]) == case.config
            and (parents, children)
            == chunk_document(
                document_version_id=case.key,
                content_blocks=deserialize_content_blocks(stored["blocks"]),
                chunking_config=deserialize_chunking_config(stored["config"]),
            )
        )

    checks["sqlite_json_round_trip"] = persisted_json_matches
    measurements = {}
    for name, check in checks.items():
        started = time.perf_counter()
        measurements[name] = (check(), (time.perf_counter() - started) * 1000)
    return measurements


def _token_boundary_cases() -> tuple[str, ...]:
    separators = ("。", "，", "\n", "\t", "  ", " public ", "📦", "\r\n\r\n")
    return tuple(
        f"第{number}组库存{separator}销量和金额{number + 1}项"
        for number in range(20)
        for separator in separators
    )


def _contiguous_tokens_match(text: str) -> bool:
    expected = Counter(
        text[index : index + 2]
        for index in range(len(text) - 1)
        if all("\u4e00" <= char <= "\u9fff" for char in text[index : index + 2])
    )
    actual = Counter(
        token
        for token in tokenize(text)
        if len(token) == 2 and all("\u4e00" <= char <= "\u9fff" for char in token)
    )
    return actual == expected


INVALID_ASSET_REFS = (
    "/private/tmp/public-fixture.png",
    "../public-fixture.png",
    "./public-fixture.png",
    "public/image.png",
    r"C:\public\image.png",
    r"\\public\image.png",
    "https://example.invalid/public.png",
    "http://example.invalid/public.png",
    "file:///public/image.png",
    "data:image/png;base64,cHVibGlj",
    "media public",
    "media\npublic",
    "media\tpublic",
    "media?public",
    "media#public",
    "media=public",
    "media;public",
    ".",
    "..",
    "m" * 129,
)


def _asset_rejected(reference: str) -> bool:
    try:
        normalize_content_blocks(
            content_blocks=(KnowledgeContentBlock("image", "公开图片说明", asset_ref=reference),)
        )
    except KnowledgeChunkingError:
        return True
    return False


def evaluate_quality() -> dict[str, object]:
    started = time.perf_counter()
    aggregates: dict[str, dict[str, object]] = {}
    failures = []
    cases = generated_scenarios()
    for case in cases:
        case_started = time.perf_counter()
        checks = _case_checks(case)
        for name, (passed, elapsed_ms) in checks.items():
            metric = aggregates.setdefault(
                name, {"samples": 0, "passed": 0, "failed": 0, "elapsed_ms": 0.0}
            )
            metric["samples"] += 1
            metric["passed"] += int(passed)
            metric["failed"] += int(not passed)
            metric["elapsed_ms"] += elapsed_ms
        failed = [name for name, (passed, _) in checks.items() if not passed]
        if failed:
            failures.append(
                {
                    "scenario": case.key,
                    "properties": failed,
                    "elapsed_ms": round((time.perf_counter() - case_started) * 1000, 3),
                }
            )
    token_started = time.perf_counter()
    token_cases = _token_boundary_cases()
    token_passes = sum(_contiguous_tokens_match(text) for text in token_cases)
    aggregates["tokenizer_contiguous_boundaries"] = {
        "samples": len(token_cases),
        "passed": token_passes,
        "failed": len(token_cases) - token_passes,
        "elapsed_ms": round((time.perf_counter() - token_started) * 1000, 3),
    }
    asset_started = time.perf_counter()
    asset_passes = sum(_asset_rejected(reference) for reference in INVALID_ASSET_REFS)
    aggregates["unsafe_asset_reference_rejection"] = {
        "samples": len(INVALID_ASSET_REFS),
        "passed": asset_passes,
        "failed": len(INVALID_ASSET_REFS) - asset_passes,
        "elapsed_ms": round((time.perf_counter() - asset_started) * 1000, 3),
    }
    for metric in aggregates.values():
        metric["coverage_percent"] = round(100 * metric["passed"] / metric["samples"], 3)
        metric["elapsed_ms"] = round(metric["elapsed_ms"], 3)
    boundary_metrics = {}
    for language in ("english_whitespace", "unseparated_chinese"):
        boundary_started = time.perf_counter()
        hits = 0
        for number in range(20):
            if language == "english_whitespace":
                text = "opening " * 24 + f"inventory{number:02d} inspection completed"
                term = f"inventory{number:02d}"
            else:
                text = "检" * 199 + "包邮" + "查" * (201 + number)
                term = "包邮"
            _, children = chunk_document(
                document_version_id=f"word-{language}-{number}",
                content_blocks=(KnowledgeContentBlock("text", text),),
                chunking_config=ChunkingConfig(200, 80, 24),
            )
            hits += int(any(term in tokenize(child.text) for child in children))
        boundary_metrics[language] = {
            "samples": 20,
            "matched": hits,
            "failed": 20 - hits,
            "coverage_percent": hits * 5.0,
            "elapsed_ms": round((time.perf_counter() - boundary_started) * 1000, 3),
            "scope": "individual stored chunks only; application-level boundary retrieval is evaluated separately",
        }
    return {
        "fixture_scope": "public_synthetic_only",
        "sqlite_json_scope": "isolated SQLite serialized-content/config table; application publisher is tested separately",
        "timing_scope": "each property elapsed_ms excludes shared chunk preparation; total includes all preparation",
        "document_scenarios": len(cases),
        "families": dict(Counter(case.family for case in cases)),
        "properties": aggregates,
        "failed_scenarios": failures,
        "parent_boundary_keyword_probes": boundary_metrics,
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 3),
    }


class ChunkingQualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.report = evaluate_quality()

    def test_generated_document_properties(self) -> None:
        self.assertEqual(self.report["document_scenarios"], 180)
        self.assertEqual(len({content_md5(case.blocks) for case in generated_scenarios()}), 180)
        for name, metric in self.report["properties"].items():
            with self.subTest(property=name, samples=metric["samples"]):
                self.assertEqual(
                    metric["failed"],
                    0,
                    f"{metric['failed']}/{metric['samples']} scenarios failed {name}",
                )

    def test_normal_english_words_survive_parent_and_child_boundaries(self) -> None:
        metric = self.report["parent_boundary_keyword_probes"]["english_whitespace"]
        self.assertEqual(metric["matched"], metric["samples"])

    def test_empty_and_blank_text_have_no_chunks(self) -> None:
        for text in ("", " ", "\r\n\t", "\u3000\n"):
            with self.subTest(text=repr(text)):
                self.assertEqual(split_text(text), [])
                with self.assertRaises(KnowledgeChunkingError):
                    chunk_document(
                        document_version_id="empty-public",
                        content_blocks=(KnowledgeContentBlock("text", text),),
                    )

    def test_invalid_configuration_types_and_ranges_fail_as_contract_errors(self) -> None:
        configurations = (
            ChunkingConfig(199, 80, 0),
            ChunkingConfig(4001, 80, 0),
            ChunkingConfig(200, 79, 0),
            ChunkingConfig(4000, 1001, 0),
            ChunkingConfig(200, 201, 0),
            ChunkingConfig(200, 80, -1),
            ChunkingConfig(200, 80, 80),
            ChunkingConfig(200.5, 80, 0),
            ChunkingConfig(200, 80.5, 0),
            ChunkingConfig(200, 80, 0.5),
            ChunkingConfig(200, 80, False),
        )
        for config in configurations:
            with self.subTest(config=config), self.assertRaises(KnowledgeChunkingError):
                normalize_chunking_config(config)

    def test_opaque_namespaced_asset_ids_round_trip_without_text_leakage(self) -> None:
        for reference in ("media-public", "asset:public-1", "public_asset.2", "public-3", "素材-4"):
            with self.subTest(reference=reference):
                blocks = normalize_content_blocks(
                    content_blocks=(
                        KnowledgeContentBlock("image", "公开图片说明", asset_ref=reference),
                    )
                )
                restored = deserialize_content_blocks(
                    json.loads(json.dumps(serialize_content_blocks(blocks)))
                )
                self.assertEqual(restored, blocks)
                self.assertNotIn(reference, render_content_text(blocks))


def _write_evaluation(stage: str, destination: Path) -> int:
    report = evaluate_quality()
    history = json.loads(destination.read_text()) if destination.is_file() else {"runs": {}}
    history["runs"][stage] = report
    history["command"] = (
        "isolated public-test environment; python backend/tests/test_chunking_quality.py --evaluate --stage <stage> --report /private/tmp/qa-core-chain-chunking.json"
    )
    history["commands"] = {
        "initial_baseline_tests": ".venv/bin/python backend/scripts/run_public_tests.py tests.test_chunking_quality -q",
        "isolated_regression": ".venv/bin/python backend/scripts/run_public_tests.py tests.test_chunking_quality tests.test_knowledge_chunking tests.test_retrieval -q",
        "evaluation": f".venv/bin/python /private/tmp/run_qa_core_chunking_quality.py {stage}",
    }
    destination.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps(
            {
                "stage": stage,
                "document_scenarios": report["document_scenarios"],
                "properties": report["properties"],
                "parent_boundary_keyword_probes": report["parent_boundary_keyword_probes"],
                "elapsed_ms": report["elapsed_ms"],
            },
            ensure_ascii=False,
        )
    )
    return int(any(metric["failed"] for metric in report["properties"].values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--evaluate", action="store_true")
    parser.add_argument("--stage", default="current")
    parser.add_argument(
        "--report", type=Path, default=Path("/private/tmp/qa-core-chain-chunking.json")
    )
    arguments, remaining = parser.parse_known_args()
    if arguments.evaluate:
        raise SystemExit(_write_evaluation(arguments.stage, arguments.report))
    unittest.main(argv=[__file__, *remaining])
