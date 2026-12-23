"""字幕資料庫：適用範圍判斷、從 GitHub 同步（三方合併）。只用標準函式庫，updater 也能用。

合併規則（以每一列的「鍵」比對）：
- GitHub 有、本機沒有、上次同步也沒有 → 新增。
- 本機沒改過（和上次同步時一樣），GitHub 改了 → 換成 GitHub 的。
- 本機改過 → 保留本機的。
- 本機刪掉的（上次同步有、本機沒有）→ 不再加回來。
- 本機自己新增的 → 保留。
"""
import csv
import io
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

FILES = ("programs.csv", "teachers.csv", "glossary.csv", "asr_fixes.csv")
KEYS = {
    "programs.csv": ("節目",),
    "teachers.csv": ("老師",),
    "glossary.csv": ("適用節目", "繁體中文慣用語"),
    "asr_fixes.csv": ("節目", "尋找（Regex）"),
}


# ---------- 適用範圍 ----------
def applies(scope, show, teachers=()):
    """scope 可以是「共通」、節目名、「老師:名字」，多個用「、」分開。"""
    for s in (x.strip() for x in (scope or "").split("、")):
        if s == "共通" or (show and s == show):
            return True
        if s.startswith("老師:") and s[3:].strip() in teachers:
            return True
    return False


# ---------- CSV ----------
def read_rows(text):
    r = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    return list(r.fieldnames or []), list(r)


def write_rows(path, fields, rows):
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})
    tmp.replace(path)


def key_of(name, row):
    return tuple((row.get(k) or "").strip() for k in KEYS.get(name, ()))


def norm(row, fields):
    return tuple((row.get(k) or "").strip() for k in fields)


def merge(name, local_text, remote_text, base_text):
    """回傳 (欄位, 合併後的列, 統計)。local/base 可以是 None。"""
    rf, remote = read_rows(remote_text)
    if local_text is None:
        return rf, remote, {"added": len(remote), "updated": 0}
    lf, local = read_rows(local_text)
    bf, base = read_rows(base_text) if base_text else ([], [])
    fields = lf + [f for f in rf if f not in lf]
    L = {key_of(name, r): r for r in local}
    B = {key_of(name, r): r for r in base}
    out, added, updated = [], 0, 0
    rkeys = set()
    for r in remote:
        k = key_of(name, r)
        rkeys.add(k)
        if k in L:
            l = L[k]
            if k in B and norm(l, fields) == norm(B[k], fields) and norm(r, fields) != norm(l, fields):
                L[k] = dict(l, **{f: r.get(f, "") for f in rf})      # 本機沒改過 → 用 GitHub 的新版
                updated += 1
        elif k not in B:                                            # 本機刪掉的不加回來
            L[k] = r
            added += 1
    for r in local:                                                 # 本機原本的順序
        k = key_of(name, r)
        if k not in L:
            continue
        row = L.pop(k)
        if k in B and k not in rkeys and norm(r, fields) == norm(B[k], fields):
            continue                                                # GitHub 刪掉、本機也沒改 → 跟著刪
        out.append(row)
    out += list(L.values())                                         # GitHub 新增的放最後
    return fields, out, {"added": added, "updated": updated}


def sync_dir(data_dir, fetch, base_dir=None):
    """把 fetch(檔名)→文字 拿到的詞庫合併進 data_dir。base_dir 存上次同步的 GitHub 版本。"""
    data_dir = Path(data_dir)
    base_dir = Path(base_dir or data_dir / ".上次同步")
    base_dir.mkdir(parents=True, exist_ok=True)
    report = {}
    for name in FILES:
        try:
            remote = fetch(name)
        except Exception:
            continue
        if remote is None:
            continue
        p, b = data_dir / name, base_dir / name
        local = p.read_text(encoding="utf-8-sig") if p.exists() else None
        base = b.read_text(encoding="utf-8-sig") if b.exists() else None
        if local is not None and base is None:
            base = local if local.strip() == remote.lstrip("\ufeff").strip() else None
        fields, rows, st = merge(name, local, remote, base)
        if local is None or st["added"] or st["updated"] or [f for f in fields if f not in read_rows(local)[0]]:
            write_rows(p, fields, rows)
        b.write_text(remote.lstrip("\ufeff"), encoding="utf-8")
        report[name] = st
    return report


def github_fetcher(repo, branch="main", timeout=8, ssl_ctx=None):
    base = f"https://raw.githubusercontent.com/{repo}/{branch}/data/"

    def fetch(name):
        url = base + urllib.parse.quote(name) + f"?t={int(time.time())}"
        try:
            with urllib.request.urlopen(url, timeout=timeout, context=ssl_ctx) as r:
                return r.read().decode("utf-8-sig")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise
    return fetch


def save_status(data_dir, report, error=""):
    st = {"when": time.strftime("%Y-%m-%d %H:%M"), "report": report, "error": error}
    (Path(data_dir) / ".同步狀態.json").write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    return st
