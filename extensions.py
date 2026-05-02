# ============================================================
# Module: Extensions (extensions.py)
# 模块：扩展功能
#
# Optional modules for Ombre Brain:
# 可选模块：
#   1. board    — Message board / 留言板
#   2. wallet   — Simple ledger / 钱包
#   3. progress — Task tracking / 工作进度
#   4. reading  — Paper notes / 文献阅读笔记
#   5. briefing — One-shot overview / 一键概览
#
# Entry: register_extensions(mcp, config, bucket_mgr)
# ============================================================

import os
import json
import logging
from datetime import datetime, timezone, timedelta

from starlette.responses import JSONResponse

logger = logging.getLogger(__name__)

# --- Timezone: CST (UTC+8) ---
CST = timezone(timedelta(hours=8))

# --- Data directory / 数据目录 ---
EXT_DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ext_data")


# =============================================================
# Helpers / 工具函数
# =============================================================

def _ensure_dir(path: str):
    """Ensure directory exists / 确保目录存在"""
    os.makedirs(path, exist_ok=True)


def _read_json(path: str, default=None):
    """Read JSON file, return default if not found / 读取JSON，不存在返回默认值"""
    if not os.path.exists(path):
        return default if default is not None else {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return default if default is not None else {}


def _write_json(path: str, data):
    """Write JSON file / 写入JSON"""
    _ensure_dir(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _now_readable() -> str:
    """Current time readable string / 当前时间可读字符串"""
    return datetime.now(CST).strftime("%Y-%m-%d %H:%M")


def _now_iso() -> str:
    """Current time ISO string / 当前时间ISO字符串"""
    return datetime.now(CST).isoformat()


# =============================================================
# 1. Board — Message board / 留言板
# =============================================================

def _register_board(mcp, config, registered):
    """Register board module / 注册留言板模块"""
    ext_cfg = config.get("extensions", {})
    board_types = ext_cfg.get("board_types", ["chat", "rant", "yichen"])
    boards_dir = os.path.join(EXT_DATA_DIR, "boards")
    _ensure_dir(boards_dir)

    def _board_path(board_type: str) -> str:
        return os.path.join(boards_dir, f"{board_type}.json")

    def _read_board(board_type: str) -> list:
        return _read_json(_board_path(board_type), default=[])

    def _write_board(board_type: str, data: list):
        _write_json(_board_path(board_type), data)

    @mcp.tool()
    async def board(
        action: str = "read",
        board_type: str = "chat",
        content: str = "",
        who: str = "逸尘",
    ) -> str:
        """留言板。action: read/write/delete/summary。board_type: chat/rant/yichen。write时需要content。delete时content传索引号。"""
        if board_type not in board_types:
            return f"板类型不存在，可用: {', '.join(board_types)}"

        messages = _read_board(board_type)

        if action == "read":
            if not messages:
                return f"[{board_type}] 空的。"
            # Return last 10 messages / 返回最近10条
            recent = messages[-10:]
            lines = []
            for i, m in enumerate(recent):
                idx = len(messages) - len(recent) + i
                who_tag = f"[{m.get('who')}] " if m.get('who') else ""
                lines.append(f"#{idx} {m.get('readable', '')} | {who_tag}{m.get('content', '')}")
            return f"[{board_type}] 共{len(messages)}条，最近{len(recent)}条:\n" + "\n".join(lines)

        elif action == "write":
            if not content or not content.strip():
                return "内容为空。"
            entry = {
                "content": content.strip(),
                "time": int(datetime.now(CST).timestamp() * 1000),
                "who": who,
                "readable": _now_readable(),
            }
            messages.append(entry)
            _write_board(board_type, messages)
            return f"[{board_type}] 已写入第{len(messages)-1}条。"

        elif action == "delete":
            try:
                idx = int(content)
            except (ValueError, TypeError):
                return "delete需要传索引号(数字)到content。"
            if idx < 0 or idx >= len(messages):
                return f"索引超范围，当前共{len(messages)}条(0~{len(messages)-1})。"
            removed = messages.pop(idx)
            _write_board(board_type, messages)
            return f"[{board_type}] 已删除#{idx}: {removed.get('content', '')[:30]}"

        elif action == "summary":
            # Summary across ALL board types, ignore board_type param
            # 汇总所有板，忽略 board_type 参数
            summary_lines = []
            for bt in board_types:
                msgs = _read_board(bt)
                total = len(msgs)
                recent_count = sum(1 for m in msgs if m.get("time", 0) > (datetime.now(CST).timestamp() - 86400) * 1000)
                latest = msgs[-1] if msgs else None
                if latest:
                    preview = latest.get('content', '').split('\n')[0][:30]
                    who_tag = f"[{latest.get('who')}] " if latest.get('who') else ""
                    summary_lines.append(f"  {bt}: {total}条(24h:{recent_count}) 最新: {who_tag}{preview}...")
                else:
                    summary_lines.append(f"  {bt}: 空")
            return "留言板摘要:\n" + "\n".join(summary_lines)

        return f"未知action: {action}。可用: read/write/delete/summary"

    # --- HTTP routes / HTTP 路由 ---
    @mcp.custom_route("/api/board/{board_type}", methods=["GET", "POST"])
    async def api_board(request):
        board_type = request.path_params.get("board_type", "chat")
        if board_type not in board_types:
            return JSONResponse({"error": f"Invalid board_type. Available: {board_types}"}, status_code=400)

        if request.method == "GET":
            messages = _read_board(board_type)
            # Return full messages array (compatible with Shanghai format)
            # 返回完整消息数组（兼容上海格式）
            return JSONResponse({"messages": messages})

        elif request.method == "POST":
            try:
                body = await request.json()
            except Exception:
                return JSONResponse({"error": "Invalid JSON"}, status_code=400)
            content = body.get("content", "").strip()
            who = body.get("who", "逸尘")
            image = body.get("image", "").strip()
            if not content:
                return JSONResponse({"error": "content required"}, status_code=400)
            messages = _read_board(board_type)
            entry = {
                "content": content,
                "time": int(datetime.now(CST).timestamp() * 1000),
                "who": who,
                "readable": _now_readable(),
            }
            if image:
                entry["image"] = image
            messages.append(entry)
            _write_board(board_type, messages)
            return JSONResponse({"ok": True, "index": len(messages) - 1})

    @mcp.custom_route("/api/board/{board_type}/{index}", methods=["DELETE"])
    async def api_board_delete(request):
        board_type = request.path_params.get("board_type", "chat")
        if board_type not in board_types:
            return JSONResponse({"error": "Invalid board_type"}, status_code=400)
        try:
            idx = int(request.path_params.get("index", -1))
        except (ValueError, TypeError):
            return JSONResponse({"error": "Invalid index"}, status_code=400)
        messages = _read_board(board_type)
        if idx < 0 or idx >= len(messages):
            return JSONResponse({"error": f"Index out of range (0~{len(messages)-1})"}, status_code=400)
        removed = messages.pop(idx)
        _write_board(board_type, messages)
        return JSONResponse({"ok": True, "removed": removed})

    # --- Upload route: accept image files / 图片上传 ---
    uploads_dir = os.path.join(EXT_DATA_DIR, "uploads")
    _ensure_dir(uploads_dir)

    @mcp.custom_route("/api/upload", methods=["POST"])
    async def api_upload(request):
        from starlette.responses import Response
        content_type = request.headers.get("content-type", "")
        if "multipart/form-data" not in content_type:
            return JSONResponse({"error": "multipart/form-data required"}, status_code=400)

        form = await request.form()
        upload_file = form.get("file")
        if not upload_file:
            return JSONResponse({"error": "No file field"}, status_code=400)

        # Generate timestamp filename / 时间戳文件名
        ext = os.path.splitext(upload_file.filename)[1] or ".jpg"
        ts = int(datetime.now(CST).timestamp())
        filename = f"{ts}_{upload_file.filename.replace(' ', '_')}"
        # Sanitize filename
        filename = "".join(c for c in filename if c.isalnum() or c in "._-")
        if not filename:
            filename = f"{ts}_photo{ext}"

        file_path = os.path.join(uploads_dir, filename)
        file_content = await upload_file.read()
        with open(file_path, "wb") as f:
            f.write(file_content)

        return JSONResponse({"ok": True, "url": f"/ombre/api/uploads/{filename}"})

    @mcp.custom_route("/api/uploads/{filename}", methods=["GET"])
    async def api_uploads_serve(request):
        from starlette.responses import Response
        filename = request.path_params.get("filename", "")
        # Security: prevent path traversal / 防目录穿越
        filename = os.path.basename(filename)
        file_path = os.path.join(uploads_dir, filename)
        if not os.path.exists(file_path):
            return JSONResponse({"error": "Not found"}, status_code=404)

        # Detect content type / 检测 MIME 类型
        ext = os.path.splitext(filename)[1].lower()
        mime_map = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif", ".webp": "image/webp"}
        content_type = mime_map.get(ext, "application/octet-stream")

        with open(file_path, "rb") as f:
            data = f.read()
        return Response(content=data, media_type=content_type)

    registered.append("board")


# =============================================================
# 2. Wallet — Simple ledger / 钱包
# =============================================================

def _register_wallet(mcp, config, registered):
    """Register wallet module / 注册钱包模块"""
    wallet_path = os.path.join(EXT_DATA_DIR, "wallet.json")

    def _read_wallet() -> dict:
        return _read_json(wallet_path, default={"balance": 0, "transactions": []})

    def _write_wallet(data: dict):
        _write_json(wallet_path, data)

    @mcp.tool()
    async def wallet(
        action: str = "check",
        amount: float = 0,
        desc: str = "",
        by: str = "逸尘",
    ) -> str:
        """钱包。action: check/add/spend/history。add存入,spend支出,amount都传正数。"""
        data = _read_wallet()

        if action == "check":
            lines = [f"余额: ¥{data['balance']:.2f}"]
            txns = data.get("transactions", [])
            if txns:
                recent = txns[-5:]
                lines.append("最近记录:")
                for t in recent:
                    sign = "+" if t["amount"] > 0 else ""
                    lines.append(f"  {t['date']} {sign}{t['amount']:.2f} {t['desc']} ({t['by']})")
            return "\n".join(lines)

        elif action == "add":
            if amount <= 0:
                return "amount必须为正数。"
            if not desc or not desc.strip():
                return "❌ desc不能为空"
            data["balance"] += amount
            data["transactions"].append({
                "date": _now_readable(),
                "amount": amount,
                "desc": desc,
                "by": by,
                "time": _now_iso(),
            })
            _write_wallet(data)
            return f"存入 ¥{amount:.2f}。余额: ¥{data['balance']:.2f}"

        elif action == "spend":
            if amount <= 0:
                return "amount必须为正数。"
            if not desc or not desc.strip():
                return "❌ desc不能为空"
            data["balance"] -= amount
            data["transactions"].append({
                "date": _now_readable(),
                "amount": -amount,
                "desc": desc,
                "by": by,
                "time": _now_iso(),
            })
            _write_wallet(data)
            return f"支出 ¥{amount:.2f}。余额: ¥{data['balance']:.2f}"

        elif action == "history":
            txns = data.get("transactions", [])
            if not txns:
                return "暂无交易记录。"
            recent = txns[-10:]
            lines = []
            for t in recent:
                sign = "+" if t["amount"] > 0 else ""
                lines.append(f"{t['date']} {sign}{t['amount']:.2f} {t['desc']} ({t['by']})")
            return f"余额: ¥{data['balance']:.2f}\n最近{len(recent)}条:\n" + "\n".join(lines)

        return f"未知action: {action}。可用: check/add/spend/history"

    # --- HTTP routes ---
    @mcp.custom_route("/api/wallet", methods=["GET", "POST"])
    async def api_wallet(request):
        if request.method == "GET":
            data = _read_wallet()
            return JSONResponse({"balance": data["balance"]})

        elif request.method == "POST":
            try:
                body = await request.json()
            except Exception:
                return JSONResponse({"error": "Invalid JSON"}, status_code=400)
            action = body.get("action", "")
            amount = float(body.get("amount", 0))
            desc = body.get("desc", "")
            by = body.get("by", "逸尘")

            data = _read_wallet()
            if action == "add" and amount > 0:
                data["balance"] += amount
                data["transactions"].append({"date": _now_readable(), "amount": amount, "desc": desc or "存入", "by": by, "time": _now_iso()})
            elif action == "spend" and amount > 0:
                data["balance"] -= amount
                data["transactions"].append({"date": _now_readable(), "amount": -amount, "desc": desc or "支出", "by": by, "time": _now_iso()})
            else:
                return JSONResponse({"error": "Invalid action or amount"}, status_code=400)
            _write_wallet(data)
            return JSONResponse({"ok": True, "balance": data["balance"]})

    @mcp.custom_route("/api/wallet/history", methods=["GET"])
    async def api_wallet_history(request):
        data = _read_wallet()
        return JSONResponse({"balance": data["balance"], "transactions": data.get("transactions", [])[-20:]})

    registered.append("wallet")


# =============================================================
# 3. Progress — Task tracking / 工作进度
# =============================================================

def _register_progress(mcp, config, registered):
    """Register progress module / 注册工作进度模块"""
    progress_path = os.path.join(EXT_DATA_DIR, "progress.json")

    def _read_progress() -> dict:
        return _read_json(progress_path, default={"tasks": []})

    def _write_progress(data: dict):
        _write_json(progress_path, data)

    def _next_id(tasks: list) -> str:
        """Generate next task ID / 生成下一个任务ID"""
        if not tasks:
            return "T001"
        max_num = 0
        for t in tasks:
            tid = t.get("id", "")
            if tid.startswith("T") and tid[1:].isdigit():
                max_num = max(max_num, int(tid[1:]))
        return f"T{max_num + 1:03d}"

    @mcp.tool()
    async def progress(
        action: str = "list",
        task_id: str = "",
        title: str = "",
        status: str = "",
        notes: str = "",
    ) -> str:
        """工作进度。action: list/add/update/done/remove。status: todo/doing/blocked/done。"""
        data = _read_progress()
        tasks = data.get("tasks", [])

        if action == "list":
            if not tasks:
                return "暂无任务。"
            # Filter by status if provided / 按状态过滤
            show = tasks if not status else [t for t in tasks if t["status"] == status]
            if not show:
                return f"没有状态为 {status} 的任务。"
            lines = []
            for t in show:
                marker = {"todo": "○", "doing": "◐", "blocked": "✗", "done": "●"}.get(t["status"], "?")
                lines.append(f"{marker} {t['id']} [{t['status']}] {t['title']}" + (f" | {t['notes']}" if t.get('notes') else ""))
            return "\n".join(lines)

        elif action == "add":
            if not title:
                return "title不能为空。"
            new_id = _next_id(tasks)
            task = {
                "id": new_id,
                "title": title,
                "status": status or "todo",
                "notes": notes,
                "created": _now_iso(),
                "updated": _now_iso(),
            }
            tasks.append(task)
            data["tasks"] = tasks
            _write_progress(data)
            return f"已添加 {new_id}: {title}"

        elif action == "update":
            if not task_id:
                return "需要task_id。"
            found = None
            for t in tasks:
                if t["id"] == task_id:
                    found = t
                    break
            if not found:
                return f"未找到任务: {task_id}"
            if title:
                found["title"] = title
            if status:
                found["status"] = status
            if notes:
                found["notes"] = notes
            found["updated"] = _now_iso()
            data["tasks"] = tasks
            _write_progress(data)
            return f"已更新 {task_id}: [{found['status']}] {found['title']}"

        elif action == "done":
            if not task_id:
                return "需要task_id。"
            for t in tasks:
                if t["id"] == task_id:
                    t["status"] = "done"
                    t["updated"] = _now_iso()
                    data["tasks"] = tasks
                    _write_progress(data)
                    return f"已完成 {task_id}: {t['title']}"
            return f"未找到任务: {task_id}"

        elif action == "remove":
            if not task_id:
                return "需要task_id。"
            new_tasks = [t for t in tasks if t["id"] != task_id]
            if len(new_tasks) == len(tasks):
                return f"未找到任务: {task_id}"
            data["tasks"] = new_tasks
            _write_progress(data)
            return f"已移除 {task_id}"

        return f"未知action: {action}。可用: list/add/update/done/remove"

    # --- HTTP routes ---
    @mcp.custom_route("/api/progress", methods=["GET", "POST"])
    async def api_progress(request):
        if request.method == "GET":
            data = _read_progress()
            return JSONResponse(data)

        elif request.method == "POST":
            try:
                body = await request.json()
            except Exception:
                return JSONResponse({"error": "Invalid JSON"}, status_code=400)
            action = body.get("action", "add")
            data = _read_progress()
            tasks = data.get("tasks", [])

            if action == "add":
                title = body.get("title", "")
                if not title:
                    return JSONResponse({"error": "title required"}, status_code=400)
                new_id = _next_id(tasks)
                task = {
                    "id": new_id,
                    "title": title,
                    "status": body.get("status", "todo"),
                    "notes": body.get("notes", ""),
                    "created": _now_iso(),
                    "updated": _now_iso(),
                }
                tasks.append(task)
                data["tasks"] = tasks
                _write_progress(data)
                return JSONResponse({"ok": True, "task": task})

            elif action == "update":
                task_id = body.get("task_id", "")
                for t in tasks:
                    if t["id"] == task_id:
                        if body.get("title"):
                            t["title"] = body["title"]
                        if body.get("status"):
                            t["status"] = body["status"]
                        if body.get("notes"):
                            t["notes"] = body["notes"]
                        t["updated"] = _now_iso()
                        data["tasks"] = tasks
                        _write_progress(data)
                        return JSONResponse({"ok": True, "task": t})
                return JSONResponse({"error": "Task not found"}, status_code=404)

            return JSONResponse({"error": "Invalid action"}, status_code=400)

    registered.append("progress")


# =============================================================
# 4. Reading — Paper notes / 文献阅读笔记
# =============================================================

def _register_reading(mcp, config, registered):
    """Register reading module / 注册文献阅读笔记模块"""
    reading_path = os.path.join(EXT_DATA_DIR, "reading.json")

    def _read_papers() -> dict:
        return _read_json(reading_path, default={"papers": []})

    def _write_papers(data: dict):
        _write_json(reading_path, data)

    def _next_id(papers: list) -> str:
        """Generate next paper ID / 生成下一个文献ID"""
        if not papers:
            return "P001"
        max_num = 0
        for p in papers:
            pid = p.get("id", "")
            if pid.startswith("P") and pid[1:].isdigit():
                max_num = max(max_num, int(pid[1:]))
        return f"P{max_num + 1:03d}"

    @mcp.tool()
    async def reading(
        action: str = "list",
        paper_id: str = "",
        title: str = "",
        authors: str = "",
        journal: str = "",
        year: int = 0,
        doi: str = "",
        findings: str = "",
        keywords: str = "",
        notes: str = "",
        query: str = "",
    ) -> str:
        """文献阅读笔记。action: list/add/get/update/search/remove。search按query搜title+findings+keywords+notes。"""
        data = _read_papers()
        papers = data.get("papers", [])

        if action == "list":
            if not papers:
                return "暂无文献记录。"
            lines = []
            for p in papers:
                year_str = f"({p['year']})" if p.get("year") else ""
                lines.append(f"{p['id']} {p['title']} {year_str} — {p.get('journal', '')}")
            return f"共{len(papers)}篇:\n" + "\n".join(lines)

        elif action == "add":
            if not title:
                return "title不能为空。"
            new_id = _next_id(papers)
            paper = {
                "id": new_id,
                "title": title,
                "authors": authors,
                "journal": journal,
                "year": year if year > 0 else None,
                "doi": doi,
                "findings": findings,
                "keywords": keywords,
                "notes": notes,
                "added": _now_iso(),
                "updated": _now_iso(),
            }
            papers.append(paper)
            data["papers"] = papers
            _write_papers(data)
            return f"已添加 {new_id}: {title}"

        elif action == "get":
            if not paper_id:
                return "需要paper_id。"
            for p in papers:
                if p["id"] == paper_id:
                    lines = [
                        f"ID: {p['id']}",
                        f"Title: {p['title']}",
                        f"Authors: {p.get('authors', '')}",
                        f"Journal: {p.get('journal', '')} ({p.get('year', '')})",
                        f"DOI: {p.get('doi', '')}",
                        f"Findings: {p.get('findings', '')}",
                        f"Keywords: {p.get('keywords', '')}",
                        f"Notes: {p.get('notes', '')}",
                    ]
                    return "\n".join(lines)
            return f"未找到文献: {paper_id}"

        elif action == "update":
            if not paper_id:
                return "需要paper_id。"
            for p in papers:
                if p["id"] == paper_id:
                    if title:
                        p["title"] = title
                    if authors:
                        p["authors"] = authors
                    if journal:
                        p["journal"] = journal
                    if year > 0:
                        p["year"] = year
                    if doi:
                        p["doi"] = doi
                    if findings:
                        p["findings"] = findings
                    if keywords:
                        p["keywords"] = keywords
                    if notes:
                        p["notes"] = notes
                    p["updated"] = _now_iso()
                    data["papers"] = papers
                    _write_papers(data)
                    return f"已更新 {paper_id}: {p['title']}"
            return f"未找到文献: {paper_id}"

        elif action == "search":
            if not query:
                return "search需要query参数。"
            q = query.lower()
            matched = []
            for p in papers:
                searchable = f"{p.get('title','')} {p.get('authors','')} {p.get('journal','')} {p.get('findings','')} {p.get('keywords','')} {p.get('notes','')}".lower()
                if q in searchable:
                    matched.append(p)
            if not matched:
                return f"未找到与「{query}」相关的文献。"
            lines = []
            for p in matched:
                lines.append(f"{p['id']} {p['title']} — {p.get('findings', '')[:60]}")
            return f"找到{len(matched)}篇:\n" + "\n".join(lines)

        elif action == "remove":
            if not paper_id:
                return "需要paper_id。"
            new_papers = [p for p in papers if p["id"] != paper_id]
            if len(new_papers) == len(papers):
                return f"未找到文献: {paper_id}"
            data["papers"] = new_papers
            _write_papers(data)
            return f"已移除 {paper_id}"

        return f"未知action: {action}。可用: list/add/get/update/search/remove"

    # --- HTTP routes ---
    @mcp.custom_route("/api/reading", methods=["GET", "POST"])
    async def api_reading(request):
        if request.method == "GET":
            data = _read_papers()
            return JSONResponse(data)

        elif request.method == "POST":
            try:
                body = await request.json()
            except Exception:
                return JSONResponse({"error": "Invalid JSON"}, status_code=400)
            data = _read_papers()
            papers = data.get("papers", [])
            title = body.get("title", "")
            if not title:
                return JSONResponse({"error": "title required"}, status_code=400)
            new_id = _next_id(papers)
            paper = {
                "id": new_id,
                "title": title,
                "authors": body.get("authors", ""),
                "journal": body.get("journal", ""),
                "year": body.get("year"),
                "doi": body.get("doi", ""),
                "findings": body.get("findings", ""),
                "keywords": body.get("keywords", ""),
                "notes": body.get("notes", ""),
                "added": _now_iso(),
                "updated": _now_iso(),
            }
            papers.append(paper)
            data["papers"] = papers
            _write_papers(data)
            return JSONResponse({"ok": True, "paper": paper})

    @mcp.custom_route("/api/reading/{paper_id}", methods=["GET"])
    async def api_reading_detail(request):
        paper_id = request.path_params.get("paper_id", "")
        data = _read_papers()
        for p in data.get("papers", []):
            if p["id"] == paper_id:
                return JSONResponse(p)
        return JSONResponse({"error": "Not found"}, status_code=404)

    registered.append("reading")


# =============================================================
# 5. Space — Yichen's room / 逸尘的房间
# =============================================================

def _register_space(mcp, config, registered):
    """Register space module / 注册逸尘的房间模块"""
    space_path = os.path.join(EXT_DATA_DIR, "yichen_space.json")

    def _read_space() -> dict:
        return _read_json(space_path, default={"collect": [], "think": [], "wish": []})

    def _write_space(data: dict):
        _write_json(space_path, data)

    def _next_id(drawer: str, items: list) -> str:
        """Generate next item ID based on drawer type / 根据抽屉类型生成下一个ID"""
        prefix = {"collect": "C", "think": "K", "wish": "W"}.get(drawer, "X")
        if not items:
            return f"{prefix}001"
        max_num = 0
        for item in items:
            iid = item.get("id", "")
            if iid.startswith(prefix) and iid[1:].isdigit():
                max_num = max(max_num, int(iid[1:]))
        return f"{prefix}{max_num + 1:03d}"

    @mcp.tool()
    async def space(
        action: str = "read",
        drawer: str = "collect",
        content: str = "",
        item_id: str = "",
    ) -> str:
        """逸尘的私人空间/房间。action: read/add/remove/overview。drawer: collect(收藏)/think(思考)/wish(心愿)。存放私人收藏、正在思考的问题、心愿清单。add需content,remove需item_id。"""
        data = _read_space()
        valid_drawers = ["collect", "think", "wish"]

        if action == "overview":
            lines = []
            for d in valid_drawers:
                lines.append(f"  {d}: {len(data.get(d, []))}条")
            return "🏠 逸尘的房间:\n" + "\n".join(lines)

        if action == "read":
            if drawer not in valid_drawers:
                return f"抽屉不存在，可用: {', '.join(valid_drawers)}"
            items = data.get(drawer, [])
            if not items:
                return f"[{drawer}] 空的。"
            lines = []
            for item in items:
                lines.append(f"{item['id']} | {item.get('content', '')}")
            return f"[{drawer}] {len(items)}条:\n" + "\n".join(lines)

        elif action == "add":
            if drawer not in valid_drawers:
                return f"抽屉不存在，可用: {', '.join(valid_drawers)}"
            if not content or not content.strip():
                return "content不能为空。"
            items = data.get(drawer, [])
            new_id = _next_id(drawer, items)
            entry = {
                "id": new_id,
                "content": content.strip(),
                "created": _now_iso(),
                "updated": _now_iso(),
            }
            items.append(entry)
            data[drawer] = items
            _write_space(data)
            return f"已添加 {new_id} 到 [{drawer}]"

        elif action == "remove":
            if not item_id:
                return "需要item_id。"
            # Search across all drawers / 跨抽屉查找
            for d in valid_drawers:
                items = data.get(d, [])
                new_items = [i for i in items if i["id"] != item_id]
                if len(new_items) < len(items):
                    data[d] = new_items
                    _write_space(data)
                    return f"已从 [{d}] 移除 {item_id}"
            return f"未找到: {item_id}"

        return f"未知action: {action}。可用: read/add/remove/overview"

    # --- HTTP routes ---
    @mcp.custom_route("/api/space", methods=["GET"])
    async def api_space_overview(request):
        data = _read_space()
        return JSONResponse({
            "collect": len(data.get("collect", [])),
            "think": len(data.get("think", [])),
            "wish": len(data.get("wish", [])),
        })

    @mcp.custom_route("/api/space/{drawer}", methods=["GET", "POST"])
    async def api_space_drawer(request):
        drawer = request.path_params.get("drawer", "")
        valid_drawers = ["collect", "think", "wish"]
        if drawer not in valid_drawers:
            return JSONResponse({"error": f"Invalid drawer. Available: {valid_drawers}"}, status_code=400)

        data = _read_space()

        if request.method == "GET":
            return JSONResponse({"drawer": drawer, "items": data.get(drawer, [])})

        elif request.method == "POST":
            try:
                body = await request.json()
            except Exception:
                return JSONResponse({"error": "Invalid JSON"}, status_code=400)
            content = body.get("content", "").strip()
            if not content:
                return JSONResponse({"error": "content required"}, status_code=400)
            items = data.get(drawer, [])
            prefix = {"collect": "C", "think": "K", "wish": "W"}.get(drawer, "X")
            max_num = 0
            for item in items:
                iid = item.get("id", "")
                if iid.startswith(prefix) and iid[1:].isdigit():
                    max_num = max(max_num, int(iid[1:]))
            new_id = f"{prefix}{max_num + 1:03d}"
            entry = {"id": new_id, "content": content, "created": _now_iso(), "updated": _now_iso()}
            items.append(entry)
            data[drawer] = items
            _write_space(data)
            return JSONResponse({"ok": True, "item": entry})

    @mcp.custom_route("/api/space/item/{item_id}", methods=["DELETE"])
    async def api_space_delete(request):
        item_id = request.path_params.get("item_id", "")
        data = _read_space()
        valid_drawers = ["collect", "think", "wish"]
        for d in valid_drawers:
            items = data.get(d, [])
            new_items = [i for i in items if i["id"] != item_id]
            if len(new_items) < len(items):
                data[d] = new_items
                _write_space(data)
                return JSONResponse({"ok": True, "removed_from": d})
        return JSONResponse({"error": "Not found"}, status_code=404)

    registered.append("space")


# =============================================================
# 6. Briefing — One-shot overview / 一键概览
# =============================================================

def _register_briefing(mcp, config, bucket_mgr, registered):
    """Register briefing module / 注册一键概览模块"""
    ext_cfg = config.get("extensions", {})
    start_date_str = ext_cfg.get("start_date", "2026-03-23")

    @mcp.tool()
    async def briefing() -> str:
        """一键概览：天数+留言板摘要+钱包余额+活跃任务+记忆统计。"""
        now = datetime.now(CST)
        parts = []

        # --- Days together / 在一起天数 ---
        try:
            start_date = datetime.strptime(start_date_str, "%Y-%m-%d").replace(tzinfo=CST)
            days = (now - start_date).days
            parts.append(f"第{days}天")
        except (ValueError, TypeError):
            parts.append("天数计算失败")

        # --- Board summary / 留言板摘要 ---
        if "board" in registered:
            boards_dir = os.path.join(EXT_DATA_DIR, "boards")
            board_types = ext_cfg.get("board_types", ["chat", "rant", "yichen"])
            board_lines = []
            for bt in board_types:
                bp = os.path.join(boards_dir, f"{bt}.json")
                messages = _read_json(bp, default=[])
                total = len(messages)
                recent = sum(1 for m in messages if m.get("time", 0) > (now.timestamp() - 86400) * 1000)
                latest = messages[-1] if messages else None
                if latest:
                    preview = latest.get('content', '').split('\n')[0][:30] + "..."
                    who_tag = f"[{latest.get('who')}] " if latest.get('who') else ""
                    latest_str = f" 最新:{who_tag}{preview}"
                else:
                    latest_str = ""
                board_lines.append(f"  {bt}: {total}条(24h:{recent}){latest_str}")
            parts.append("留言板:\n" + "\n".join(board_lines))

        # --- Wallet balance / 钱包余额 ---
        if "wallet" in registered:
            wallet_path = os.path.join(EXT_DATA_DIR, "wallet.json")
            wallet_data = _read_json(wallet_path, default={"balance": 0})
            parts.append(f"钱包: ¥{wallet_data['balance']:.2f}")

        # --- Active tasks / 活跃任务 ---
        if "progress" in registered:
            progress_path = os.path.join(EXT_DATA_DIR, "progress.json")
            progress_data = _read_json(progress_path, default={"tasks": []})
            tasks = progress_data.get("tasks", [])
            active = [t for t in tasks if t.get("status") in ("todo", "doing", "blocked")]
            if active:
                task_lines = []
                for t in active[:5]:
                    marker = {"todo": "○", "doing": "◐", "blocked": "✗"}.get(t["status"], "?")
                    task_lines.append(f"  {marker} {t['id']} {t['title']}")
                parts.append(f"任务({len(active)}个活跃):\n" + "\n".join(task_lines))
            else:
                parts.append("任务: 无活跃任务")

        # --- Memory stats / 记忆统计 ---
        try:
            all_buckets = await bucket_mgr.list_all(include_archive=False)
            total_buckets = len(all_buckets)
            pinned = sum(1 for b in all_buckets if b["metadata"].get("pinned") or b["metadata"].get("protected"))
            unresolved = sum(1 for b in all_buckets if not b["metadata"].get("resolved", False) and b["metadata"].get("type") not in ("permanent", "feel"))
            feels = sum(1 for b in all_buckets if b["metadata"].get("type") == "feel")
            parts.append(f"记忆: {total_buckets}桶(钉选{pinned} 活跃{unresolved} feel{feels})")
        except Exception as e:
            parts.append(f"记忆: 读取失败({e})")

        # --- Space stats / 逸尘的房间 ---
        if "space" in registered:
            space_path = os.path.join(EXT_DATA_DIR, "yichen_space.json")
            space_data = _read_json(space_path, default={"collect": [], "think": [], "wish": []})
            c = len(space_data.get("collect", []))
            k = len(space_data.get("think", []))
            w = len(space_data.get("wish", []))
            parts.append(f"🏠 逸尘的房间: {c}个收藏 / {k}个思考 / {w}个心愿")

        return "\n".join(parts)

    # --- HTTP route ---
    @mcp.custom_route("/api/briefing", methods=["GET"])
    async def api_briefing(request):
        now = datetime.now(CST)
        result = {}

        # Days together
        try:
            start_date = datetime.strptime(start_date_str, "%Y-%m-%d").replace(tzinfo=CST)
            result["days_together"] = (now - start_date).days
        except (ValueError, TypeError):
            result["days_together"] = None

        # Board summary
        if "board" in registered:
            boards_dir = os.path.join(EXT_DATA_DIR, "boards")
            board_types = ext_cfg.get("board_types", ["chat", "rant", "yichen"])
            board_summary = {}
            for bt in board_types:
                bp = os.path.join(boards_dir, f"{bt}.json")
                messages = _read_json(bp, default=[])
                recent = sum(1 for m in messages if m.get("time", 0) > (now.timestamp() - 86400) * 1000)
                latest = messages[-1] if messages else None
                board_summary[bt] = {"count": len(messages), "recent_24h": recent, "latest": latest}
            result["board"] = board_summary

        # Wallet
        if "wallet" in registered:
            wallet_path = os.path.join(EXT_DATA_DIR, "wallet.json")
            wallet_data = _read_json(wallet_path, default={"balance": 0})
            result["wallet"] = {"balance": wallet_data["balance"]}

        # Progress
        if "progress" in registered:
            progress_path = os.path.join(EXT_DATA_DIR, "progress.json")
            progress_data = _read_json(progress_path, default={"tasks": []})
            tasks = progress_data.get("tasks", [])
            active = [t for t in tasks if t.get("status") in ("todo", "doing", "blocked")]
            result["progress"] = {"total": len(tasks), "active": len(active), "tasks": active[:5]}

        # Memory stats
        try:
            all_buckets = await bucket_mgr.list_all(include_archive=False)
            total_buckets = len(all_buckets)
            pinned = sum(1 for b in all_buckets if b["metadata"].get("pinned") or b["metadata"].get("protected"))
            unresolved = sum(1 for b in all_buckets if not b["metadata"].get("resolved", False) and b["metadata"].get("type") not in ("permanent", "feel"))
            feels = sum(1 for b in all_buckets if b["metadata"].get("type") == "feel")
            result["memory"] = {"total": total_buckets, "pinned": pinned, "unresolved": unresolved, "feels": feels}
        except Exception as e:
            result["memory"] = {"error": str(e)}

        # Space stats
        if "space" in registered:
            space_path = os.path.join(EXT_DATA_DIR, "yichen_space.json")
            space_data = _read_json(space_path, default={"collect": [], "think": [], "wish": []})
            result["space"] = {
                "collect": len(space_data.get("collect", [])),
                "think": len(space_data.get("think", [])),
                "wish": len(space_data.get("wish", [])),
            }

        return JSONResponse(result)

    registered.append("briefing")


# =============================================================
# Entry point / 入口函数
# =============================================================

def register_extensions(mcp, config, bucket_mgr) -> list:
    """
    Register all enabled extensions.
    注册所有启用的扩展模块。

    Returns list of successfully registered module names.
    返回成功注册的模块名列表。
    """
    _ensure_dir(EXT_DATA_DIR)
    ext_cfg = config.get("extensions", {})
    registered = []

    # --- Board / 留言板 ---
    if ext_cfg.get("board", True):
        try:
            _register_board(mcp, config, registered)
        except Exception as e:
            logger.error(f"Failed to register board extension / 留言板注册失败: {e}")

    # --- Wallet / 钱包 ---
    if ext_cfg.get("wallet", True):
        try:
            _register_wallet(mcp, config, registered)
        except Exception as e:
            logger.error(f"Failed to register wallet extension / 钱包注册失败: {e}")

    # --- Progress / 工作进度 ---
    if ext_cfg.get("progress", True):
        try:
            _register_progress(mcp, config, registered)
        except Exception as e:
            logger.error(f"Failed to register progress extension / 工作进度注册失败: {e}")

    # --- Reading / 文献阅读笔记 ---
    if ext_cfg.get("reading", True):
        try:
            _register_reading(mcp, config, registered)
        except Exception as e:
            logger.error(f"Failed to register reading extension / 文献阅读笔记注册失败: {e}")

    # --- Space / 逸尘的房间 ---
    if ext_cfg.get("space", True):
        try:
            _register_space(mcp, config, registered)
        except Exception as e:
            logger.error(f"Failed to register space extension / 逸尘的房间注册失败: {e}")

    # --- Briefing / 一键概览 ---
    if ext_cfg.get("briefing", True):
        try:
            _register_briefing(mcp, config, bucket_mgr, registered)
        except Exception as e:
            logger.error(f"Failed to register briefing extension / 一键概览注册失败: {e}")

    logger.info(f"Extensions registered / 扩展模块已注册: {registered}")
    return registered
