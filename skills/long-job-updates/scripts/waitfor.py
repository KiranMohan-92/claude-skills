#!/usr/bin/env python3
"""Bounded wait for a long job (Linux, macOS or Windows). Returns within --max seconds (default 570).

Usage:
  python waitfor.py --gone <process-pattern>   wait until no non-ancestor process matches regex
  python waitfor.py --file <path>              wait until the file exists and is non-empty
  python waitfor.py --log <file> <regex>       wait until the log matches the regex
  --status "<shell cmd>"                       printed after the wait (timeout 30s)
  --max <seconds>                              cap (default 570)

Exit 0 = condition met (prints DONE), 10 = still running at the cap (prints RUNNING), 2 = usage or bad pattern.
"""
from __future__ import annotations

import argparse
import datetime
import os
import re
import subprocess
import sys
import time
from pathlib import Path


def _proc_table_linux() -> dict[int, tuple[int, str]]:
    table: dict[int, tuple[int, str]] = {}
    proc = Path("/proc")
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        try:
            stat = (entry / "stat").read_text(encoding="utf-8", errors="replace")
            rparen = stat.rfind(")")
            ppid = int(stat[rparen + 2 :].split()[1]) if rparen != -1 else 1
            cmd = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace").strip()
            table[pid] = (ppid, cmd)
        except (OSError, ValueError, IndexError):
            continue
    return table


def _proc_table_windows() -> dict[int, tuple[int, str]]:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ntdll = ctypes.WinDLL("ntdll")
    TH32CS_SNAPPROCESS = 0x00000002
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    ProcessCommandLineInformation = 60

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_void_p),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    class UNICODE_STRING(ctypes.Structure):
        _fields_ = [
            ("Length", wintypes.USHORT),
            ("MaximumLength", wintypes.USHORT),
            ("Buffer", ctypes.c_void_p),
        ]

    def get_cmdline(pid: int) -> str:
        h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return ""
        try:
            buf_size = 4096
            buf = ctypes.create_string_buffer(buf_size)
            ret_len = wintypes.ULONG(0)
            status = ntdll.NtQueryInformationProcess(
                h, ProcessCommandLineInformation, buf, buf_size, ctypes.byref(ret_len)
            )
            if status != 0:
                return ""
            us = UNICODE_STRING.from_buffer(buf)
            if not us.Buffer or us.Length == 0:
                return ""
            return ctypes.wstring_at(us.Buffer, us.Length // 2)
        finally:
            kernel32.CloseHandle(h)

    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == -1:
        return {}
    pe = PROCESSENTRY32W()
    pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
    table: dict[int, tuple[int, str]] = {}
    try:
        if kernel32.Process32FirstW(snap, ctypes.byref(pe)):
            while True:
                pid = int(pe.th32ProcessID)
                ppid = int(pe.th32ParentProcessID)
                table[pid] = (ppid, get_cmdline(pid) or pe.szExeFile)
                if not kernel32.Process32NextW(snap, ctypes.byref(pe)):
                    break
    finally:
        kernel32.CloseHandle(snap)
    return table


def _ancestors(table: dict[int, tuple[int, str]], start_pid: int) -> set[int]:
    skip = {start_pid}
    cur = start_pid
    for _ in range(64):
        info = table.get(cur)
        if not info or info[0] <= 1 or info[0] in skip:
            break
        cur = info[0]
        skip.add(cur)
    return skip


def _is_alive(rx: re.Pattern[str]) -> bool:
    table = _proc_table_linux() if Path("/proc/self/stat").exists() else _proc_table_windows()
    skip = _ancestors(table, os.getpid())
    for pid, (_, cmd) in table.items():
        if pid in skip or not cmd:
            continue
        # On Windows, skip the transient Get-CimInstance PowerShell child if any, though it's already exited.
        if rx.search(cmd):
            return True
    return False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--gone")
    ap.add_argument("--file")
    ap.add_argument("--log", nargs=2)
    ap.add_argument("--status")
    ap.add_argument("--max", dest="max_sec", default="570")
    try:
        args, unknown = ap.parse_known_args(argv)
    except SystemExit:
        print("usage: waitfor.py --gone PAT | --file PATH | --log FILE REGEX [--status CMD] [--max S]", file=sys.stderr)
        return 2

    modes = sum(x is not None for x in (args.gone, args.file, args.log))
    if unknown or modes != 1:
        print("usage: waitfor.py --gone PAT | --file PATH | --log FILE REGEX [--status CMD] [--max S]", file=sys.stderr)
        return 2
    if not str(args.max_sec).isdigit():
        print("--max must be whole seconds", file=sys.stderr)
        return 2
    max_sec = int(args.max_sec)

    rx: re.Pattern[str] | None = None
    if args.gone is not None:
        try:
            rx = re.compile(args.gone)
        except re.error as exc:
            print(f"ERROR: bad pattern ({exc})", file=sys.stderr)
            return 2
    elif args.log is not None:
        try:
            rx = re.compile(args.log[1])
        except re.error as exc:
            print(f"ERROR: bad regex ({exc})", file=sys.stderr)
            return 2

    def met() -> bool:
        if args.gone is not None:
            assert rx is not None
            return not _is_alive(rx)
        if args.file is not None:
            p = Path(args.file)
            return p.is_file() and p.stat().st_size > 0
        assert rx is not None and args.log is not None
        lp = Path(args.log[0])
        if not lp.is_file():
            return False
        return bool(rx.search(lp.read_text(encoding="utf-8", errors="replace")))

    t0 = time.monotonic()
    state = "RUNNING"
    while True:
        if met():
            state = "DONE"
            break
        elapsed = time.monotonic() - t0
        left = max_sec - elapsed
        if left <= 0:
            break
        time.sleep(min(left, 10.0))

    elapsed_int = int(time.monotonic() - t0)
    now_hm = datetime.datetime.now().strftime("%H:%M")
    print(f"{state} after {elapsed_int}s at {now_hm}")
    if args.status:
        try:
            subprocess.run(args.status, shell=True, timeout=30, check=False)
        except subprocess.TimeoutExpired:
            pass
    return 0 if state == "DONE" else 10


if __name__ == "__main__":
    sys.exit(main())
