#!/usr/bin/env python3
"""静态检查启元 Q1/T1 交付用 RPK 包。

该脚本不连接机器人、不调用网络，只检查包结构、元数据和明显不符合交付约定的内容。
"""
from __future__ import annotations

import argparse
import json
import re
import zipfile
from pathlib import Path

EXPECTED = {"cfg/pkg.yaml", "skill.md", "README.md", "src/__init__.py"}
FORBIDDEN = ("urllib", "import sys", "sys.path")
SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def read_yaml_like(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in text.splitlines():
        if ":" not in line or not line.strip():
            continue
        key, value = line.split(":", 1)
        value = value.strip()
        try:
            result[key.strip()] = json.loads(value)
        except json.JSONDecodeError:
            result[key.strip()] = value
    return result


def check(path: Path) -> list[str]:
    errors: list[str] = []
    python_text = ""
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        missing = EXPECTED - names
        if missing:
            errors.append(f"缺少文件: {sorted(missing)}")
        if "readme.md" in names:
            errors.append("存在小写 readme.md，启元包要求 README.md")
        if "cfg/pkg.yaml" in names:
            meta = read_yaml_like(archive.read("cfg/pkg.yaml").decode("utf-8"))
            if meta.get("pkg_type") != "app":
                errors.append(f"pkg_type 不是 app: {meta.get('pkg_type')!r}")
            package_name = str(meta.get("package_name", ""))
            if not SLUG.fullmatch(package_name):
                errors.append(f"package_name 不是英文 slug: {package_name!r}")
        if "skill.md" in names:
            head = archive.read("skill.md").decode("utf-8", errors="replace").split("---", 2)
            if len(head) < 3:
                errors.append("skill.md 缺少 front matter")
            else:
                match = re.search(r"(?m)^name:\s*([^\s]+)\s*$", head[1])
                if not match or not SLUG.fullmatch(match.group(1)):
                    errors.append("skill.md 的 name 不是英文 slug")
        for name in names:
            if not name.endswith((".py", ".md", ".yaml", ".json")):
                continue
            text = archive.read(name).decode("utf-8", errors="replace")
            if name.endswith(".py"):
                python_text += text + "\n"
            for token in FORBIDDEN:
                if token in text:
                    errors.append(f"{name} 含禁止项 {token!r}")
        if "http_post" not in python_text:
            errors.append("包内 Python 模块未发现注入式 http_post 调用")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", nargs="?", type=Path, default=Path(__file__).parents[1] / "dist")
    args = parser.parse_args()
    packages = sorted(args.directory.glob("*.rpk"))
    if len(packages) != 7:
        print(f"FAIL: expected 7 .rpk files, found {len(packages)}")
        return 1
    failures = 0
    for package in packages:
        errors = check(package)
        if errors:
            failures += 1
            print(f"FAIL {package.name}")
            for error in errors:
                print(f"  - {error}")
        else:
            print(f"OK   {package.name}")
    if failures:
        print(f"\nStatic check failed: {failures} package(s)")
        return 1
    print(f"\nStatic check passed: {len(packages)} package(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

