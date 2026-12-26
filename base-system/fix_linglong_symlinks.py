#!/usr/bin/env python3
# ruff: noqa: CPY001, RUF001, RUF002, RUF003, T201
# RUF001-003: 中文全角标点; T201: CLI 输出; CPY001: 不添加版权头.
"""扫描并修复玲珑（linglong）entries 目录下损坏的相对软链接.

背景:
    /var/lib/linglong/entries 下的软链接通常指向上级 layers 目录，例如:
        ../../../layers/<hash>/entries/share/applications/foo.desktop
    但玲珑有时会多写一层 "../"，变成:
        ../../../../layers/<hash>/entries/share/applications/foo.desktop
    于是链接失效.

本脚本会:
    1. 检查 entries/apps 是否存在; 不存在时报告，--fix 时创建为指向 entries 的软链接;
    2. 递归扫描 entries 目录（不跟随软链接，避免 apps -> entries 造成的循环）;
    3. 找出所有断链;
    4. 尝试去掉多余的 "../"（也兼容少写 "../" 的情况），确认新目标确实存在;
    5. 使用 --fix 时原子替换为正确的相对软链接.

用法:
    sudo python3 fix_linglong_symlinks.py                 # 只扫描，不修改
    sudo python3 fix_linglong_symlinks.py --fix           # 扫描并修复

默认扫描 /var/lib/linglong/entries. 也可以指定其他路径:
    python3 fix_linglong_symlinks.py /path/to/linglong/entries --fix
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence


DEFAULT_ENTRIES = "/var/lib/linglong/entries"


def _normalize(path: Path) -> Path:
    """规范化路径中的 "." 和 ".."，不解析软链接."""
    return Path(os.path.normpath(path))


def is_within_root(path: Path, root: Path) -> bool:
    """判断 path 是否位于 root 目录内（仅做路径规范化，不解析软链接）."""
    path = _normalize(path)
    root = _normalize(root)
    return path == root or root in path.parents


def is_broken_symlink(path: Path) -> bool:
    """只把“链接本身存在、但目标不存在”的链接视为断链.

    权限不足等错误不误判为断链，避免误改.
    """
    if not path.is_symlink():
        return False
    try:
        path.stat()
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:
        return False
    return False


def iter_broken_symlinks(entries_root: Path) -> Iterable[Path]:
    """递归遍历 entries_root，产出所有断链，不跟随目录软链接."""
    for dirpath, dirnames, filenames in os.walk(entries_root, followlinks=False):
        # 指向目录的软链接会出现在 dirnames 中；断链的目录链接则会出现在 filenames 中
        for name in dirnames + filenames:
            path = Path(dirpath) / name
            if is_broken_symlink(path):
                yield path


def find_fixed_target(link_path: Path, linglong_root: Path) -> str | None:
    """为断链计算修复后的目标；找不到可用目标时返回 None.

    返回的是写回软链接的字符串（尽量保持相对路径）.
    """
    try:
        target = str(link_path.readlink())
    except OSError:
        return None

    link_dir = link_path.parent

    if Path(target).is_absolute():
        return _fix_absolute_target(target, link_dir, linglong_root)

    # 拆分路径，去掉空段和 "."，保留 ".."
    parts = [part for part in target.split("/") if part not in ("", ".")]
    if not parts:
        return None

    leading_dotdots = 0
    while leading_dotdots < len(parts) and parts[leading_dotdots] == "..":
        leading_dotdots += 1

    # 情况一：多写了一层或多层 "../".
    # 从少到多尝试删除，优先只删一层（也就是最常见的“多了一个 ../”）.
    for remove_count in range(1, leading_dotdots + 1):
        tail = parts[remove_count:]
        if not tail:
            continue
        candidate_target = "/".join(tail)
        candidate_abs = _normalize(link_dir / candidate_target)
        if is_within_root(candidate_abs, linglong_root) and candidate_abs.exists():
            return candidate_target

    # 情况二：按玲珑根目录解释目标路径.
    # 例如尾部是 layers/<hash>/entries/...，正确的绝对路径就是
    # <linglong_root>/layers/<hash>/entries/...。
    # 这样既能修“多写 ../”，也能修“少写 ../”或普通相对路径写错的情况.
    tail = parts[leading_dotdots:]
    if tail:
        candidate_abs = _normalize(linglong_root.joinpath(*tail))
        if is_within_root(candidate_abs, linglong_root) and candidate_abs.exists():
            return os.path.relpath(candidate_abs, link_dir)

    return None


def _fix_absolute_target(
    target: str,
    link_dir: Path,
    linglong_root: Path,
) -> str | None:
    """处理损坏的绝对路径链接；尝试把路径尾部挂到玲珑根目录下."""
    parts = [part for part in target.split("/") if part]
    for start in range(len(parts)):
        candidate_abs = _normalize(linglong_root.joinpath(*parts[start:]))
        if is_within_root(candidate_abs, linglong_root) and candidate_abs.exists():
            return os.path.relpath(candidate_abs, link_dir)
    return None


def replace_symlink(link_path: Path, new_target: str) -> None:
    """在同一目录创建临时链接再原子替换，避免出现半成品."""
    tmp_path = link_path.with_name(
        f".{link_path.name}.linglong-fix-{os.getpid()}",
    )

    try:
        with contextlib.suppress(FileNotFoundError):
            tmp_path.unlink()

        tmp_path.symlink_to(new_target)
        tmp_path.replace(link_path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            tmp_path.unlink()


def _report_existing_apps(apps_path: Path, expected_target: Path) -> bool:
    """报告已存在的 apps 路径；不存在时返回 False."""
    if not apps_path.exists():
        return False

    if apps_path.is_symlink():
        actual_target = apps_path.resolve()
        if actual_target == expected_target:
            print(f"[检查] {apps_path} 正常 -> {expected_target}")
        else:
            print(
                f"[检查] {apps_path} 已存在，但指向 {actual_target}"
                f"（预期 {expected_target}），未修改",
            )
    else:
        print(f"[检查] {apps_path} 已存在（非软链接），未修改")
    return True


def _create_apps_link(
    apps_path: Path,
    expected_target: Path,
    *,
    apply_fix: bool,
) -> bool:
    """报告缺失的 apps 路径，并在 --fix 时创建软链接."""
    is_link = apps_path.is_symlink()
    if is_link:
        try:
            current_target = str(apps_path.readlink())
        except OSError:
            current_target = "?"
        print(f"[检查] {apps_path} 是断链 -> {current_target}")
    else:
        print(f"[检查] {apps_path} 不存在")

    if not apply_fix:
        print(f"    处理: 仅报告；使用 --fix 创建软链接 -> {expected_target}")
        return False

    try:
        if is_link:
            # 已存在但断链：原子替换为正确目标
            replace_symlink(apps_path, str(expected_target))
        else:
            apps_path.symlink_to(expected_target)
    except OSError as exc:
        if exc.errno in (errno.EACCES, errno.EPERM):
            print("    处理: 创建失败：权限不足，请用 sudo 运行")
        else:
            print(f"    处理: 创建失败：{exc}")
        return False

    print(f"    处理: 已创建 -> {expected_target}")
    return True


def ensure_apps_link(entries_root: Path, *, apply_fix: bool) -> bool:
    """检查 entries/apps 是否存在；--fix 时创建/修复为指向 entries 的软链接."""
    apps_path = entries_root / "apps"
    expected_target = _normalize(entries_root)

    if _report_existing_apps(apps_path, expected_target):
        return True
    return _create_apps_link(
        apps_path,
        expected_target,
        apply_fix=apply_fix,
    )


def resolve_roots(path_arg: str) -> tuple[Path, Path]:
    """支持传入 entries 目录，或传入玲珑根目录."""
    root = _normalize(Path(path_arg).expanduser().absolute())

    if root.name == "entries":
        return root, root.parent

    entries = root / "entries"
    if entries.is_dir():
        return entries, root

    # 用户传了别的目录时，仍把它当作 entries 目录，玲珑根目录取父目录
    return root, root.parent


def repair_broken_links(
    links: Sequence[Path],
    linglong_root: Path,
    *,
    apply_fix: bool,
) -> tuple[int, int, int, int]:
    """遍历断链并报告/修复，返回可修复、已修复、无法修复、失败的数量."""
    fixable = 0
    fixed = 0
    unfixable = 0
    failed = 0

    for link_path in links:
        try:
            old_target = str(link_path.readlink())
        except OSError as exc:
            print(f"[跳过] {link_path}（读取失败：{exc}）")
            continue

        new_target = find_fixed_target(link_path, linglong_root)

        print(f"[断链] {link_path}")
        print(f"    当前: {old_target}")

        if new_target is None:
            unfixable += 1
            print("    修复: 未找到存在的目标，跳过")
            print()
            continue

        fixable += 1
        print(f"    修正: {new_target}")

        if not apply_fix:
            print("    处理: 仅扫描，未修改")
            print()
            continue

        try:
            replace_symlink(link_path, new_target)
        except OSError as exc:
            failed += 1
            if exc.errno in (errno.EACCES, errno.EPERM):
                print("    处理: 修复失败：权限不足，请用 sudo 运行")
            else:
                print(f"    处理: 修复失败：{exc}")
        else:
            fixed += 1
            if link_path.exists():
                print("    处理: 已修复")
            else:
                print("    处理: 已替换，但目标仍无法访问（请检查目标文件）")
        print()

    return fixable, fixed, unfixable, failed


def main(argv: Sequence[str] | None = None) -> int:
    """扫描、报告并可选修复玲珑 entries 目录下的断链."""
    parser = argparse.ArgumentParser(
        description="扫描并修复玲珑 entries 目录下损坏的相对软链接.",
    )
    parser.add_argument(
        "root",
        nargs="?",
        default=DEFAULT_ENTRIES,
        help="entries 目录或玲珑根目录（默认：%(default)s）",
    )
    parser.add_argument(
        "--fix",
        action="store_true",
        help="实际修改软链接；不加此参数时只扫描和报告",
    )
    args = parser.parse_args(argv)

    entries_root, linglong_root = resolve_roots(args.root)

    if not entries_root.is_dir():
        print(f"错误：目录不存在：{entries_root}", file=sys.stderr)
        return 2

    print(f"扫描目录: {entries_root}")
    print(f"玲珑根目录: {linglong_root}")
    mode = "扫描并修复 (--fix)" if args.fix else "仅扫描（加 --fix 才会修改）"
    print(f"模式: {mode}")

    apps_ok = ensure_apps_link(entries_root, apply_fix=args.fix)
    print()

    broken = sorted(iter_broken_symlinks(entries_root))
    fixable, fixed, unfixable, failed = repair_broken_links(
        broken,
        linglong_root,
        apply_fix=args.fix,
    )

    print(
        f"汇总: 损坏软链接 {len(broken)} 个；可修复 {fixable} 个；"
        f"已修复 {fixed} 个；无法修复 {unfixable} 个；修复失败 {failed} 个。",
    )

    if broken and not args.fix:
        print("提示: 使用 --fix 应用修复；修改 /var/lib 通常需要 sudo。")

    # 还有未解决的问题时返回非零，方便脚本判断
    if not apps_ok:
        return 1
    if not broken:
        return 0
    if args.fix and fixed == len(broken):
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
