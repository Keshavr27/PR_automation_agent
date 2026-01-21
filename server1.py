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
 
 
@mcp.tool
async def suggest_pr_description(owner: str, repo: str, base: str, head: str) -> dict:
    """Generate a simple PR title/body."""
    title = f"Merge {head} → {base}"
    body = f"""
### Auto-Generated Pull Request
Merging `{head}` into `{base}`.
"""
 
    return {"title": title, "body": body}
 
 

async def generate_short_description_from_commits(owner: str, repo: str, base: str, head: str) -> dict:
    """
    Generate a 3-4 line title/body based on commits present between base...head.
    Returns {"title": title, "body": body}
    """
    # sanitize minimal
    owner = owner.strip()
    repo = repo.strip()
    base = base.strip()
    head = head.strip()

    # call compare endpoint to get commits + files
    comp = await github_request("GET", f"/repos/{owner}/{repo}/compare/{base}...{head}")

    # Fallback if compare returned error-like
    if not isinstance(comp, dict):
        # fallback simple title/body
        title = f"Merge {head} → {base}"
        body = f"Auto-generated PR to merge `{head}` into `{base}`.\n\n(Unable to fetch commits for summary.)"
        return {"title": title, "body": body}

    commits = comp.get("commits", []) or []
    files = comp.get("files", []) or []
    ahead_by = comp.get("ahead_by", 0)
    total_commits = len(commits)
    total_files = len(files)

    # Compose title: prefer first commit's first line, otherwise generic
    title = None
    if commits:
        first_msg = commits[0].get("commit", {}).get("message", "").splitlines()
        if first_msg:
            cand = first_msg[0].strip()
            if cand:
                # keep title short (<= 80 chars)
                title = (cand if len(cand) <= 80 else cand[:77] + "...")
    if not title:
        title = f"Merge {head} → {base}"

    # Compose 3-4 line body
    lines = []
    lines.append(f"Auto-generated summary: {total_commits} commit{'s' if total_commits!=1 else ''}, {total_files} file{'s' if total_files!=1 else ''} changed.")
    
    # Pick up to 2 short commit summaries (first line of commits)
    short_msgs = []
    for c in itertools.islice(commits, 3):  # take up to 3, we'll include 2 max in sentence
        msg = c.get("commit", {}).get("message", "").splitlines()[0].strip() if c.get("commit") else ""
        if msg:
            # sanitize and shorten each message to 100 chars
            if len(msg) > 100:
                msg = msg[:97] + "..."
            short_msgs.append(msg.replace("\n", " ").replace("\r", " "))

    if short_msgs:
        # join 1-2 of them into a short "Key changes" line
        key = "; ".join(short_msgs[:2])
        lines.append(f"Key changes: {key}")
    else:
        lines.append("Key changes: (commit messages unavailable)")

    # Top files changed (by order returned) - show up to 3
    top_files = [f.get("filename") for f in files[:3] if f.get("filename")]
    if top_files:
        lines.append("Top files: " + ", ".join(top_files))
    else:
        lines.append("Top files: (no file list)")

    # Helpful final line
    lines.append("Full commit list and file diffs are available in the PR for reviewers.")

    # Build body (3-4 lines; we already have 4 lines)
    # Ensure body lines are trimmed and safe
    body = "\n".join([ln.strip() for ln in lines if ln is not None])

    return {"title": title, "body": body}


# Drop-in replacement for your create_pull_request tool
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
    Create a pull request. If title or body are omitted/empty, auto-generate a 3-4 line
    description based on the commits between base...head.
    Returns PR metadata.
    """
    # sanitize inputs
    owner = owner.strip()
    repo = repo.strip()
    base = base.strip()
    head = head.strip()

    if not owner or not repo or not base or not head:
        raise RuntimeError("owner, repo, base and head are required")

    # If title/body missing, generate short description from commits
    try:
        if not title or not body:
            gen = await generate_short_description_from_commits(owner, repo, base, head)
            if not title:
                title = gen.get("title")
            if not body:
                body = gen.get("body")
    except Exception:
        # If generation fails, fall back to safe defaults
        if not title:
            title = f"Merge {head} → {base}"
        if not body:
            body = f"Auto-generated PR to merge `{head}` into `{base}`."

    # final safety trims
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
        "generated_description_used": True if gen else False,
    }

 
 
# ============================================================
# ENTRYPOINT — EXACT FORMAT YOU REQUESTED
# ============================================================
if __name__ == "__main__":
    print("🚀 Starting MCP Server at http://127.0.0.1:8000/mcp")
    mcp.run(transport="http", host="127.0.0.1", port=8000)
 
 