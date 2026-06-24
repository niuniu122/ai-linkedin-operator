#!/usr/bin/env python3
"""Local OKKI helper for launch and read-only CRM mail operations.

The script uses only the Python standard library. It may read local OKKI
Chromium cookies to make authenticated requests, but it never prints cookie
values or auth tokens.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from typing import Any


APP_ID = "git.xiaoman.co.Irelia"
DEFAULT_EXE = r"D:\OKKI\OKKI.exe"
DEFAULT_APP_DATA = r"D:\OKKI\appData"
API_BASE = "https://crm.xiaoman.cn/api/"
MAX_DISCOVERY_CANDIDATES = 50
MAX_SEARCH_DEPTH = 5
EXCLUDED_DISCOVERY_DIRS = {
    "$recycle.bin",
    ".git",
    "cache",
    "caches",
    "node_modules",
    "temp",
    "tmp",
}
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) OKKI/1.0 Chrome Safari/537.36"
)
SECRET_KEY_RE = re.compile(r"(cookie_header|cookie_value|auth|token|secret|session|pskey|password)", re.I)
DANGER_PATH_RE = re.compile(
    r"(send|reply|delete|remove|save|create|update|upload|edit|mark|set|add|assign|bind)",
    re.I,
)


class TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if data:
            self.parts.append(data)

    def text(self) -> str:
        return " ".join(self.parts)


def desktop_shortcut() -> str:
    return os.path.join(os.path.expanduser("~"), "Desktop", "OKKI.lnk")


def public_desktop_shortcut() -> str:
    public_dir = os.environ.get("PUBLIC", r"C:\Users\Public")
    return os.path.join(public_dir, "Desktop", "OKKI.lnk")


def cookie_db_path(app_data: str) -> str:
    return os.path.join(app_data, "Network", "Cookies")


def normalize_path(path: str) -> str:
    return os.path.abspath(os.path.expandvars(os.path.expanduser(path)))


def add_candidate(candidates: list[dict[str, str]], *, kind: str, path: str, source: str) -> None:
    normalized = normalize_path(path)
    if not os.path.isfile(normalized):
        return
    key = (kind, os.path.normcase(normalized))
    existing = {(item["kind"], os.path.normcase(item["path"])) for item in candidates}
    if key not in existing:
        candidates.append({"kind": kind, "path": normalized, "source": source})


def search_roots() -> dict[str, list[str]]:
    user_start_menu = os.path.join(
        os.environ.get("APPDATA", ""),
        "Microsoft",
        "Windows",
        "Start Menu",
        "Programs",
    )
    system_start_menu = os.path.join(
        os.environ.get("ProgramData", r"C:\ProgramData"),
        "Microsoft",
        "Windows",
        "Start Menu",
        "Programs",
    )
    shortcut_roots = [
        os.path.join(os.path.expanduser("~"), "Desktop"),
        os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop"),
        user_start_menu,
        system_start_menu,
    ]
    exe_roots = [
        os.path.dirname(DEFAULT_EXE),
        r"C:\OKKI",
        r"D:\OKKI",
        r"E:\OKKI",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs"),
        os.environ.get("LOCALAPPDATA", ""),
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
    ]
    return {
        "shortcut_roots": sorted({normalize_path(root) for root in shortcut_roots if root}),
        "exe_roots": sorted({normalize_path(root) for root in exe_roots if root}),
    }


def walk_limited(root: str, *, max_depth: int = MAX_SEARCH_DEPTH) -> list[str]:
    normalized_root = normalize_path(root)
    if not os.path.isdir(normalized_root):
        return []
    found: list[str] = []
    base_depth = normalized_root.rstrip("\\/").count(os.sep)
    for current_dir, dir_names, file_names in os.walk(normalized_root):
        depth = current_dir.rstrip("\\/").count(os.sep) - base_depth
        if depth >= max_depth:
            dir_names[:] = []
        else:
            dir_names[:] = [
                name
                for name in dir_names
                if name.lower() not in EXCLUDED_DISCOVERY_DIRS and not name.startswith(".")
            ]
        for file_name in file_names:
            found.append(os.path.join(current_dir, file_name))
            if len(found) >= 5000:
                return found
    return found


def candidate_rank(candidate: dict[str, str]) -> tuple[int, str]:
    path = candidate["path"]
    basename = os.path.basename(path).lower()
    source = candidate.get("source", "")
    kind = candidate["kind"]
    if kind == "shortcut" and basename == "okki.lnk" and source == "current-user-desktop":
        return (0, path)
    if kind == "shortcut" and basename == "okki.lnk":
        return (1, path)
    if kind == "executable" and basename == "okki.exe" and os.path.normcase(path) == os.path.normcase(DEFAULT_EXE):
        return (2, path)
    if kind == "executable" and basename == "okki.exe":
        return (3, path)
    if kind == "shortcut":
        return (4, path)
    return (5, path)


def is_launchable_okki_exe(file_name: str) -> bool:
    name = file_name.lower()
    if not name.endswith(".exe"):
        return False
    if any(blocked in name for blocked in ("uninstall", "update", "installer", "setup")):
        return False
    return name == "okki.exe" or "okki" in name


def discover_okki() -> tuple[list[dict[str, str]], dict[str, list[str]]]:
    roots = search_roots()
    candidates: list[dict[str, str]] = []

    add_candidate(candidates, kind="shortcut", path=desktop_shortcut(), source="current-user-desktop")
    add_candidate(candidates, kind="shortcut", path=public_desktop_shortcut(), source="public-desktop")
    for path in (
        DEFAULT_EXE,
        r"C:\OKKI\OKKI.exe",
        r"E:\OKKI\OKKI.exe",
        r"%LOCALAPPDATA%\Programs\OKKI\OKKI.exe",
        r"%ProgramFiles%\OKKI\OKKI.exe",
        r"%ProgramFiles(x86)%\OKKI\OKKI.exe",
    ):
        add_candidate(candidates, kind="executable", path=path, source="known-path")

    for name in ("OKKI.exe", "okki.exe"):
        which = shutil.which(name)
        if which:
            add_candidate(candidates, kind="executable", path=which, source="PATH")

    for root in roots["shortcut_roots"]:
        for path in walk_limited(root, max_depth=8):
            name = os.path.basename(path).lower()
            if "okki" in name and name.endswith(".lnk"):
                add_candidate(candidates, kind="shortcut", path=path, source=f"shortcut-search:{root}")

    for root in roots["exe_roots"]:
        for path in walk_limited(root):
            name = os.path.basename(path).lower()
            if is_launchable_okki_exe(name):
                add_candidate(candidates, kind="executable", path=path, source=f"exe-search:{root}")
                if len(candidates) >= MAX_DISCOVERY_CANDIDATES:
                    break
        if len(candidates) >= MAX_DISCOVERY_CANDIDATES:
            break

    candidates.sort(key=candidate_rank)
    return candidates[:MAX_DISCOVERY_CANDIDATES], roots


def emit(data: Any, indent: int = 2) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(sanitize(data), ensure_ascii=False, indent=indent))


def fail(message: str, *, code: int = 1, indent: int = 2, **extra: Any) -> None:
    emit({"ok": False, "error": message, **extra}, indent=indent)
    raise SystemExit(code)


def sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            if SECRET_KEY_RE.search(str(key)):
                out[str(key)] = "[redacted]"
            else:
                out[str(key)] = sanitize(item)
        return out
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    return value


def strip_markup(value: Any, max_chars: int | None = None) -> str:
    if value is None:
        return ""
    text = str(value)
    if "<" in text and ">" in text:
        parser = TextExtractor()
        try:
            parser.feed(text)
            text = parser.text()
        except Exception:
            pass
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    if max_chars and len(text) > max_chars:
        return text[: max_chars - 1].rstrip() + "..."
    return text


def tasklist_okki() -> list[dict[str, str]]:
    try:
        result = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq OKKI.exe", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return []
    rows: list[dict[str, str]] = []
    for row in csv.reader(result.stdout.splitlines()):
        if len(row) >= 2 and row[0].lower() == "okki.exe":
            rows.append({"image": row[0], "pid": row[1]})
    return rows


def copy_cookie_db(app_data: str) -> str:
    source = cookie_db_path(app_data)
    if not os.path.exists(source):
        fail(
            "OKKI cookie database was not found.",
            app_data=app_data,
            cookie_db=source,
        )
    handle = tempfile.NamedTemporaryFile(prefix="okki-cookies-", suffix=".sqlite", delete=False)
    handle.close()
    try:
        shutil.copy2(source, handle.name)
    except Exception as exc:
        try:
            os.unlink(handle.name)
        except OSError:
            pass
        fail("Could not copy OKKI cookie database.", detail=str(exc), cookie_db=source)
    return handle.name


def load_cookie_header(app_data: str) -> tuple[str, list[str]]:
    temp_db = copy_cookie_db(app_data)
    try:
        conn = sqlite3.connect(temp_db)
        try:
            rows = conn.execute(
                """
                SELECT host_key, name, value
                FROM cookies
                WHERE host_key LIKE '%xiaoman.cn'
                ORDER BY host_key, name
                """
            ).fetchall()
        finally:
            conn.close()
    finally:
        try:
            os.unlink(temp_db)
        except OSError:
            pass

    cookies: list[str] = []
    names: list[str] = []
    for _host, name, value in rows:
        if value:
            cookies.append(f"{name}={value}")
            names.append(str(name))
    if not cookies:
        fail(
            "No readable xiaoman.cn cookie values were found. Open OKKI, confirm login, then retry.",
            cookie_names=names,
        )
    return "; ".join(cookies), names


def api_get(path: str, params: dict[str, str], app_data: str) -> Any:
    clean_path = path.strip().lstrip("/")
    if clean_path.startswith("http://") or clean_path.startswith("https://"):
        fail("Pass an API path, not a full URL.")
    if DANGER_PATH_RE.search(clean_path):
        fail("Refusing a potentially mutating OKKI endpoint.", path=clean_path)

    first_segment = clean_path.split("/", 1)[0].lower()
    if not (first_segment.endswith("read") or first_segment in {"common", "config", "dict"}):
        fail("Refusing a non-read OKKI endpoint by default.", path=clean_path)

    cookie_header, _names = load_cookie_header(app_data)
    query = urllib.parse.urlencode(params, doseq=True)
    url = urllib.parse.urljoin(API_BASE, clean_path)
    if query:
        url = f"{url}?{query}"
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Cookie": cookie_header,
            "Referer": "https://crm.xiaoman.cn/",
            "User-Agent": USER_AGENT,
            "X-Requested-With": "XMLHttpRequest",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read().decode(response.headers.get_content_charset() or "utf-8", errors="replace")
            content_type = response.headers.get("content-type", "")
    except Exception as exc:
        fail("OKKI API request failed.", path=clean_path, detail=str(exc))
    if "json" in content_type.lower() or body.lstrip().startswith(("{", "[")):
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            return {"raw": strip_markup(body, 4000)}
    return {"raw": strip_markup(body, 4000)}


def nested_values(data: Any) -> list[list[Any]]:
    """Return candidate lists nested in common API envelopes."""
    candidates: list[list[Any]] = []

    def walk(value: Any, depth: int = 0) -> None:
        if depth > 5:
            return
        if isinstance(value, list):
            candidates.append(value)
            return
        if isinstance(value, dict):
            for key in ("list", "rows", "items", "data", "result", "records"):
                if key in value:
                    walk(value[key], depth + 1)
            for item in value.values():
                if isinstance(item, (dict, list)):
                    walk(item, depth + 1)

    walk(data)
    candidates.sort(key=len, reverse=True)
    return candidates


def first_list(data: Any) -> list[Any]:
    for candidate in nested_values(data):
        if candidate and all(isinstance(item, dict) for item in candidate[: min(len(candidate), 3)]):
            return candidate
    return []


def pick(item: dict[str, Any], names: tuple[str, ...]) -> Any:
    lower_map = {str(key).lower(): key for key in item.keys()}
    for name in names:
        if name in item and item[name] not in (None, ""):
            return item[name]
        key = lower_map.get(name.lower())
        if key is not None and item[key] not in (None, ""):
            return item[key]
    return ""


def summarize_mail_item(item: dict[str, Any], *, max_chars: int = 280) -> dict[str, Any]:
    mail_id = pick(item, ("mail_id", "mailId", "id", "email_id", "emailId", "conversation_id", "conversationId"))
    sender = pick(item, ("from_name", "fromName", "sender_name", "senderName", "from", "sender", "mail_from", "email"))
    subject = pick(item, ("subject", "title", "mail_subject", "mailSubject", "conversation_subject"))
    received_at = pick(item, ("send_time", "sendTime", "receive_time", "receiveTime", "date", "time", "created_at", "createdAt"))
    snippet = pick(item, ("summary", "snippet", "abstract", "content", "text", "body", "mail_content", "mailContent"))
    return {
        "mail_id": mail_id,
        "sender": strip_markup(sender, 160),
        "subject": strip_markup(subject, 220),
        "received_at": received_at,
        "snippet": strip_markup(snippet, max_chars),
    }


def detail_payload(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        return {}
    current: Any = data
    for key in ("data", "result", "info", "mail", "detail"):
        if isinstance(current, dict) and isinstance(current.get(key), dict):
            current = current[key]
    if isinstance(current, dict):
        return current
    return data


def summarize_mail_detail(data: Any, *, mail_id: str, max_chars: int) -> dict[str, Any]:
    detail = detail_payload(data)
    summary = summarize_mail_item(detail, max_chars=180) if isinstance(detail, dict) else {}
    body = ""
    if isinstance(detail, dict):
        body = pick(
            detail,
            (
                "content",
                "html",
                "body",
                "text",
                "mail_content",
                "mailContent",
                "email_content",
                "emailContent",
            ),
        )
    return {
        "mail_id": summary.get("mail_id") or mail_id,
        "sender": summary.get("sender", ""),
        "subject": summary.get("subject", ""),
        "received_at": summary.get("received_at", ""),
        "body_excerpt": strip_markup(body, max_chars),
    }


def command_status(args: argparse.Namespace) -> None:
    candidates, roots = discover_okki()
    db_path = cookie_db_path(args.app_data)
    cookie_names: list[str] = []
    has_xiaoman_cookies = False
    if os.path.exists(db_path):
        temp_db = copy_cookie_db(args.app_data)
        try:
            conn = sqlite3.connect(temp_db)
            try:
                rows = conn.execute(
                    "SELECT name, value FROM cookies WHERE host_key LIKE '%xiaoman.cn' ORDER BY name"
                ).fetchall()
            finally:
                conn.close()
            cookie_names = [str(name) for name, _value in rows]
            has_xiaoman_cookies = any(bool(value) for _name, value in rows)
        finally:
            try:
                os.unlink(temp_db)
            except OSError:
                pass

    emit(
        {
            "ok": True,
            "app_id": APP_ID,
            "discovery": {
                "count": len(candidates),
                "best_candidate": candidates[0] if candidates else None,
                "candidates": candidates,
                "searched_roots": roots,
            },
            "shortcut": desktop_shortcut(),
            "shortcut_exists": os.path.exists(desktop_shortcut()),
            "public_shortcut": public_desktop_shortcut(),
            "public_shortcut_exists": os.path.exists(public_desktop_shortcut()),
            "exe": args.exe,
            "exe_exists": os.path.exists(args.exe),
            "app_data": args.app_data,
            "app_data_exists": os.path.exists(args.app_data),
            "cookie_db_exists": os.path.exists(db_path),
            "has_xiaoman_cookies": has_xiaoman_cookies,
            "cookie_names": sorted(set(cookie_names)),
            "processes": tasklist_okki(),
        },
        indent=args.indent,
    )


def command_discover(args: argparse.Namespace) -> None:
    candidates, roots = discover_okki()
    emit(
        {
            "ok": True,
            "found": bool(candidates),
            "count": len(candidates),
            "best_candidate": candidates[0] if candidates else None,
            "candidates": candidates,
            "searched_roots": roots,
        },
        indent=args.indent,
    )


def start_candidate(candidate: dict[str, str], *, indent: int) -> str:
    path = candidate["path"]
    kind = candidate["kind"]
    if hasattr(os, "startfile"):
        os.startfile(path)  # type: ignore[attr-defined]
        return path
    if kind == "executable":
        subprocess.Popen([path], cwd=os.path.dirname(path) or None)
        return path
    fail("Cannot launch a Windows shortcut without os.startfile.", shortcut=path, indent=indent)
    return path


def command_launch(args: argparse.Namespace) -> None:
    candidates, roots = discover_okki()
    if args.exe and os.path.exists(args.exe):
        add_candidate(candidates, kind="executable", path=args.exe, source="--exe")
        candidates.sort(key=candidate_rank)
    if not candidates:
        fail(
            "Could not find an OKKI shortcut or executable.",
            searched_roots=roots,
            known_shortcuts=[desktop_shortcut(), public_desktop_shortcut()],
            known_exe=args.exe,
            indent=args.indent,
        )
    target_candidate = candidates[0]
    target = start_candidate(target_candidate, indent=args.indent)
    if args.wait:
        time.sleep(args.wait)
    emit(
        {
            "ok": True,
            "launched": target,
            "candidate": target_candidate,
            "processes": tasklist_okki(),
        },
        indent=args.indent,
    )


def command_unread_list(args: argparse.Namespace) -> None:
    page_size = max(args.page_size, args.limit)
    data = api_get(
        "mailRead/conversationList",
        {
            "type": "unread",
            "page": str(args.page),
            "tag_id": "0",
            "folder_id": "",
            "todo_completed_flag": "0",
            "page_size": str(page_size),
            "unread": "1",
        },
        args.app_data,
    )
    items = first_list(data)
    summaries = [summarize_mail_item(item) for item in items[: args.limit]]
    emit({"ok": True, "count": len(summaries), "mail": summaries}, indent=args.indent)


def command_mail_info(args: argparse.Namespace) -> None:
    data = api_get("mailRead/info", {"mail_id": args.mail_id}, args.app_data)
    emit(
        {"ok": True, "mail": summarize_mail_detail(data, mail_id=args.mail_id, max_chars=args.max_chars)},
        indent=args.indent,
    )


def command_unread_top(args: argparse.Namespace) -> None:
    page_size = max(args.page_size, args.limit)
    data = api_get(
        "mailRead/conversationList",
        {
            "type": "unread",
            "page": str(args.page),
            "tag_id": "0",
            "folder_id": "",
            "todo_completed_flag": "0",
            "page_size": str(page_size),
            "unread": "1",
        },
        args.app_data,
    )
    items = [summarize_mail_item(item) for item in first_list(data)[: args.limit]]
    if args.details:
        detailed = []
        for item in items:
            mail_id = str(item.get("mail_id") or "")
            if not mail_id:
                detailed.append({**item, "detail_error": "missing mail_id"})
                continue
            detail = api_get("mailRead/info", {"mail_id": mail_id}, args.app_data)
            detailed.append(summarize_mail_detail(detail, mail_id=mail_id, max_chars=args.max_chars))
        items = detailed
    emit({"ok": True, "count": len(items), "mail": items}, indent=args.indent)


def parse_param(values: list[str]) -> dict[str, str]:
    params: dict[str, str] = {}
    for value in values:
        if "=" not in value:
            fail("API params must use key=value format.", param=value)
        key, item = value.split("=", 1)
        params[key] = item
    return params


def command_api_get(args: argparse.Namespace) -> None:
    data = api_get(args.path, parse_param(args.param), args.app_data)
    emit({"ok": True, "path": args.path, "response": data}, indent=args.indent)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local OKKI launcher and read-only CRM helper.")
    parser.add_argument("--app-data", default=os.environ.get("OKKI_APP_DATA", DEFAULT_APP_DATA))
    parser.add_argument("--exe", default=os.environ.get("OKKI_EXE", DEFAULT_EXE))
    parser.add_argument("--indent", type=int, default=2)
    subparsers = parser.add_subparsers(dest="command", required=True)

    discover = subparsers.add_parser("discover", help="Find local OKKI shortcuts and executables.")
    discover.set_defaults(func=command_discover)

    status = subparsers.add_parser("status", help="Check local OKKI executable, app data, cookies, and process state.")
    status.set_defaults(func=command_status)

    launch = subparsers.add_parser("launch", help="Launch OKKI from the desktop shortcut or executable.")
    launch.add_argument("--wait", type=float, default=2.0, help="Seconds to wait before reporting process state.")
    launch.set_defaults(func=command_launch)

    unread = subparsers.add_parser("unread-list", help="List unread OKKI mail metadata.")
    unread.add_argument("--limit", type=int, default=5)
    unread.add_argument("--page", type=int, default=1)
    unread.add_argument("--page-size", type=int, default=100)
    unread.set_defaults(func=command_unread_list)

    info = subparsers.add_parser("mail-info", help="Fetch and summarize a single OKKI mail by mail id.")
    info.add_argument("--mail-id", required=True)
    info.add_argument("--max-chars", type=int, default=1200)
    info.set_defaults(func=command_mail_info)

    top = subparsers.add_parser("unread-top", help="List top unread OKKI mail, optionally with body details.")
    top.add_argument("--limit", type=int, default=5)
    top.add_argument("--page", type=int, default=1)
    top.add_argument("--page-size", type=int, default=100)
    top.add_argument("--details", action="store_true")
    top.add_argument("--max-chars", type=int, default=1200)
    top.set_defaults(func=command_unread_top)

    api = subparsers.add_parser("api-get", help="Call a read-oriented OKKI API path with GET.")
    api.add_argument("--path", required=True)
    api.add_argument("--param", action="append", default=[], help="Query parameter in key=value form.")
    api.set_defaults(func=command_api_get)
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
