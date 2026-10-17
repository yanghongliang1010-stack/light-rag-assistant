"""生成公开源码中的测试定义索引，不读取运行数据库或测试输入正文。"""

import ast
import csv
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DESTINATION = ROOT / "docs/validation/TEST_CASE_CATALOG.csv"


def case_id(path, name):
    return hashlib.sha256(f"{path}:{name}".encode()).hexdigest()[:12]


def qualified_tests(node, prefix=()):
    if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
        prefix = (*prefix, node.name)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(
            "test_"
        ):
            yield ".".join(prefix), node.lineno
    for child in ast.iter_child_nodes(node):
        yield from qualified_tests(child, prefix)


def rows():
    for path in sorted((ROOT / "backend/tests").glob("test_*.py")):
        relative = path.relative_to(ROOT).as_posix()
        tree = ast.parse(path.read_text())
        for name, line in qualified_tests(tree):
            yield [case_id(relative, name), "后端单元／接口", path.stem, name, relative, line]
    for directory, category, pattern in [
        ("frontend/tests", "前端单元", "*.test.mjs"),
        ("frontend/e2e", "浏览器功能／布局", "*.spec.mjs"),
    ]:
        for path in sorted((ROOT / directory).glob(pattern)):
            relative = path.relative_to(ROOT).as_posix()
            source = path.read_text()
            source = re.sub(
                r"/\*.*?\*/", lambda match: "\n" * match.group().count("\n"), source, flags=re.S
            )
            source = re.sub(r"^[ \t]*//[^\n]*", "", source, flags=re.M)
            for match in re.finditer(r"\btest\(\s*([\"'`])(.+?)\1", source, re.S):
                name = match.group(2)
                yield [
                    case_id(relative, name),
                    category,
                    path.stem,
                    name,
                    relative,
                    source[: match.start()].count("\n") + 1,
                ]


def main():
    cases = list(rows())
    with DESTINATION.open("w", newline="", encoding="utf-8-sig") as output:
        writer = csv.writer(output)
        writer.writerow(["用例标识", "测试类型", "模块", "用例名称", "源码入口", "行号"])
        writer.writerows(cases)
    print(f"已索引{len(cases)}条源码测试定义。子用例与视口展开数量以实际执行报告为准。")


if __name__ == "__main__":
    main()
