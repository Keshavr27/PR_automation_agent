# mcp-github-orchestrator/server.py
 
# from fastmcp import FastMCP
 
# mcp = FastMCP("MyServer")
 
# @mcp.tool
# def hello(name: str) -> str:
#     return f"Hello, {name}!"
 
# if __name__ == "__main__":
#     # Start an HTTP server on port 8000
#     mcp.run(transport="http", host="127.0.0.1", port=8000)
 
# server.py
from fastmcp import FastMCP
import httpx
from typing import List, Optional
import itertools
import re
 
# ============================================================
# Hardcoded GitHub Credentials (replace later if needed)
# ============================================================

GITHUB_BASE_URL = "https://api.github.com"
 
 
# ============================================================
# Create MCP Server (Exact format requested)
# ============================================================
mcp = FastMCP("GitHubOrchestrator")
 
 
# ============================================================
# Helper Function to call GitHub API
# ============================================================
async def github_request(method: str, path: str, params=None, json=None):
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
    }
 
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.request(
            method,
            f"{GITHUB_BASE_URL}{path}",
            params=params,
            json=json,
            headers=headers,
        )
 
        try:
            data = response.json()
        except Exception:
            data = {"error": response.text}
 
        if response.status_code >= 400:
            raise RuntimeError(f"GitHub Error {response.status_code}: {data}")
 
        return data
 
 
# ============================================================
#  MCP TOOLS (EXACT DECORATOR FORMAT YOU ASKED FOR)
# ============================================================
 
@mcp.tool
async def get_last_commit(owner: str, repo: str, branch: str = "main") -> dict:
    """Return the latest commit info from GitHub."""
    commits = await github_request(
        "GET",
        f"/repos/{owner}/{repo}/commits",
        params={"sha": branch, "per_page": 1},
    )
    c = commits[0]
 
    return {
        "sha": c["sha"],
        "message": c["commit"]["message"],
        "author": c["commit"]["author"]["name"],
        "date": c["commit"]["author"]["date"],
    }
 
 
@mcp.tool
async def compare_branches(owner: str, repo: str, base: str, head: str) -> dict:
    """Compare two branches in GitHub."""
    diff = await github_request(
        "GET",
        f"/repos/{owner}/{repo}/compare/{base}...{head}",
    )
 
    return {
        "status": diff.get("status"),
        "ahead_by": diff.get("ahead_by"),
        "behind_by": diff.get("behind_by"),
        "total_commits": len(diff.get("commits", [])),
        "files_changed": [
            {
                "filename": f["filename"],
                "status": f["status"],
                "additions": f["additions"],
                "deletions": f["deletions"],
            }
            for f in diff.get("files", [])
        ],
    }
 
 
# @mcp.tool
# async def suggest_pr_description(owner: str, repo: str, base: str, head: str) -> dict:
#     """Generate a simple PR title/body."""
#     title = f"Merge {head} → {base}"
#     body = f"""
# ### Auto-Generated Pull Request
# Merging `{head}` into `{base}`.
# """
 
#     return {"title": title, "body": body}
 
 
# Small language heuristics (used to extract names from patches)
_LANG_FN_RE = {
    "py": re.compile(r"^\s*def\s+([A-Za-z_]\w*)\s*\("),
    "js": re.compile(r"^\s*(?:function\s+([A-Za-z_]\w*)\s*\(|([A-Za-z_]\w*)\s*=\s*\(.*\)\s*=>)"),
    "ts": re.compile(r"^\s*(?:function\s+([A-Za-z_]\w*)\s*\(|([A-Za-z_]\w*)\s*=\s*\(.*\)\s*=>)"),
    "java": re.compile(r"^\s*(?:public|private|protected|static|\s)*\s*[\w\<\>\[\]]+\s+([A-Za-z_]\w*)\s*\(.*\)"),
    "go": re.compile(r"^\s*func\s+([A-Za-z_]\w*)\s*\("),
    "cpp": re.compile(r"^\s*(?:[\w\:\<\>\s]+)\s+([A-Za-z_]\w*)\s*\(.*\)\s*\{"),
}

_LANG_CLASS_RE = {
    "py": re.compile(r"^\s*class\s+([A-Za-z_]\w*)\s*[:\(]"),
    "js": re.compile(r"^\s*class\s+([A-Za-z_]\w*)\s*"),
    "ts": re.compile(r"^\s*class\s+([A-Za-z_]\w*)\s*"),
    "java": re.compile(r"^\s*(?:public|private|protected|\s)*\s*class\s+([A-Za-z_]\w*)"),
    "cpp": re.compile(r"^\s*class\s+([A-Za-z_]\w*)"),
}

def _ext_from_filename(filename: str) -> str:
    if not filename or "." not in filename:
        return ""
    return filename.lower().split(".")[-1]

def _extract_symbols_from_patch(patch: str, filename: str):
    """
    Return dict with added_functions, removed_functions, added_classes, removed_classes, todos
    """
    ext = _ext_from_filename(filename)
    fn_re = _LANG_FN_RE.get(ext)
    cls_re = _LANG_CLASS_RE.get(ext)

    added_lines = []
    removed_lines = []
    todos = []
    for ln in (patch or "").splitlines():
        if ln.startswith("+") and not ln.startswith("+++"):
            added_lines.append(ln[1:])
            if "TODO" in ln or "FIXME" in ln:
                todos.append(ln[1:].strip())
        elif ln.startswith("-") and not ln.startswith("---"):
            removed_lines.append(ln[1:])

    def _find_names(lines, regex):
        names = []
        if not regex:
            return names
        for line in lines:
            m = regex.search(line)
            if m:
                # pick first non-empty group
                name = next((g for g in m.groups() if g), None) if m.groups() else m.group(1)
                if name:
                    names.append(name)
        # dedupe while preserving order
        return list(dict.fromkeys(names))

    added_fns = _find_names(added_lines, fn_re)
    removed_fns = _find_names(removed_lines, fn_re)
    added_cls = _find_names(added_lines, cls_re)
    removed_cls = _find_names(removed_lines, cls_re)

    return {
        "added_functions": added_fns,
        "removed_functions": removed_fns,
        "added_classes": added_cls,
        "removed_classes": removed_cls,
        "todos": todos,
    }

# -------------------------
# Updated generator: inspects diffs and commit messages and returns concise 3-4 line title/body
# -------------------------
async def generate_short_description_from_commits(owner: str, repo: str, base: str, head: str) -> dict:
    owner = owner.strip(); repo = repo.strip(); base = base.strip(); head = head.strip()
    fallback_title = f"Merge {head} → {base}"
    fallback_body = f"Auto-generated PR merging `{head}` into `{base}`.\nSummary unavailable."

    try:
        comp = await github_request("GET", f"/repos/{owner}/{repo}/compare/{base}...{head}")
    except Exception:
        return {"title": fallback_title, "body": fallback_body}

    if not isinstance(comp, dict):
        return {"title": fallback_title, "body": fallback_body}

    commits = comp.get("commits") or []
    files = comp.get("files") or []
    total_commits = len(commits)
    total_files = len(files)
    total_additions = comp.get("ahead_by", 0)  # not exact additions; we'll sum file stats if present
    # better sum additions/deletions from files if available
    additions = sum((f.get("additions") or 0) for f in files)
    deletions = sum((f.get("deletions") or 0) for f in files)

    # Title: prefer a strong commit subject else fallback
    title = None
    if commits:
        first_msg = commits[0].get("commit", {}).get("message", "")
        if first_msg:
            subj = first_msg.splitlines()[0].strip()
            if subj:
                title = subj[:80]
    if not title:
        title = fallback_title

    # Analyze patches for notable symbols (scan up to first N files)
    notable = []
    todos_found = []
    scanned = 0
    for f in itertools.islice(files, 0, 10):  # limit scanning for speed
        scanned += 1
        fname = f.get("filename")
        patch = f.get("patch") or ""
        if not patch:
            continue
        symbols = _extract_symbols_from_patch(patch, fname)
        # prefer added/modified functions & classes
        for fn in (symbols["added_functions"][:2] if symbols["added_functions"] else []):
            notable.append(f"added `{fn}` in {fname}")
        for cls in (symbols["added_classes"][:1] if symbols["added_classes"] else []):
            notable.append(f"added class `{cls}` in {fname}")
        # removed items are important to surface
        for r in (symbols["removed_functions"][:1] + symbols["removed_classes"][:1]):
            notable.append(f"removed `{r}` in {fname}")
        if symbols["todos"]:
            todos_found.extend([{"file": fname, "todo": t} for t in symbols["todos"]])
        if len(notable) >= 3:
            break

    # Prepare lines (aim 3-4 lines)
    lines = []
    # 1) short summary line with counts
    lines.append(f"{total_commits} commit{'s' if total_commits!=1 else ''}, {total_files} file{'s' if total_files!=1 else ''} changed — +{additions}/-{deletions}")

    # 2) key code-level changes (if found) else first 1-2 commit messages
    if notable:
        lines.append("Key code changes: " + "; ".join(notable[:2]))
    else:
        # fallback to pick 1-2 short commit messages
        short_msgs = []
        for c in itertools.islice(commits, 0, 2):
            m = c.get("commit", {}).get("message", "").splitlines()[0].strip()
            if m:
                short_msgs.append(m if len(m) <= 100 else m[:97] + "...")
        if short_msgs:
            lines.append("Key changes: " + "; ".join(short_msgs))
        else:
            lines.append("Key changes: (no concise summary available)")

    # 3) top files changed
    top_files = [f.get("filename") for f in files[:3] if f.get("filename")]
    if top_files:
        lines.append("Top files: " + ", ".join(top_files))
    else:
        lines.append("Top files: (none)")

    # if we have TODOs, add a short note (merge into one line if space)
    if todos_found:
        # append inline if still within 4-line target; else ignore
        todo_items = [f"{t['todo']}" for t in todos_found[:2]]
        # try to place in same line as top files if len(lines) < 4
        if len(lines) < 4:
            lines[-1] = lines[-1] + " — TODOs: " + "; ".join(todo_items)
        elif len(lines) < 4:
            lines.append("TODOs: " + "; ".join(todo_items))

    # Ensure we only return up to 4 lines (the first is counts + at most 3 more)
    if len(lines) > 4:
        lines = lines[:4]

    body = "\n".join(lines)
    return {"title": title, "body": body}

# -------------------------
# Updated create_pull_request (uses the above generator)
# -------------------------
@mcp.tool
async def create_pull_request(
    owner: str,
    repo: str,
    base: str,
    head: str,
    title: Optional[str] = None,
    body: Optional[str] = None,
    reviewers: Optional[List[str]] = None,
) -> dict:
    """
    Create PR; if title/body missing generate a concise 3-4 line description based on diffs+commits.
    """
    owner = owner.strip(); repo = repo.strip(); base = base.strip(); head = head.strip()
    if not owner or not repo or not base or not head:
        raise RuntimeError("owner, repo, base and head are required")

    gen = None
    try:
        if not title or not body:
            gen = await generate_short_description_from_commits(owner, repo, base, head)
            if not title:
                title = gen.get("title")
            if not body:
                body = gen.get("body")
    except Exception:
        # fallback safe defaults
        if not title:
            title = f"Merge {head} → {base}"
        if not body:
            body = f"Auto-generated PR to merge `{head}` into `{base}`."

    # final trims
    title = title.strip() if isinstance(title, str) else title
    body = body.strip() if isinstance(body, str) else body

    # create the PR on GitHub
    pr = await github_request(
        "POST",
        f"/repos/{owner}/{repo}/pulls",
        json={"title": title, "body": body, "head": head, "base": base},
    )

    pr_number = pr.get("number")
    if not pr_number:
        raise RuntimeError(f"Failed to create PR: {pr}")

    # request reviewers if provided
    if reviewers:
        reviewers = [r.strip() for r in reviewers if isinstance(r, str) and r.strip()]
        if reviewers:
            await github_request(
                "POST",
                f"/repos/{owner}/{repo}/pulls/{pr_number}/requested_reviewers",
                json={"reviewers": reviewers},
            )

    return {
        "pr_url": pr.get("html_url"),
        "number": pr_number,
        "title": pr.get("title"),
        "generated_description_used": bool(gen),
    }
 
 
# ============================================================
# ENTRYPOINT — EXACT FORMAT YOU REQUESTED
# ============================================================
if __name__ == "__main__":
    print("🚀 Starting MCP Server at http://127.0.0.1:8000/mcp")
    mcp.run(transport="http", host="127.0.0.1", port=8000)
 
 