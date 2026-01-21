# github_client.py
import os
from dotenv import load_dotenv
from github import Github
from github import GithubException

load_dotenv()

class AuthError(Exception):
    pass

class GitHubClient:
    def __init__(self):
        token = os.getenv("GITHUB_PAT")
        if not token:
            raise AuthError("GITHUB_PAT is required in environment")
        base_url = os.getenv("GITHUB_API_URL")  # e.g. https://github.company.com/api/v3
        if base_url:
            # PyGithub expects base_url like "https://github.company.com/api/v3"
            self.gh = Github(token, base_url=base_url)
        else:
            self.gh = Github(token)

    def get_last_commit(self, owner: str, repo: str, branch: str):
        r = self.gh.get_repo(f"{owner}/{repo}")
        b = r.get_branch(branch)
        c = r.get_commit(b.commit.sha)
        return {
            "sha": c.sha,
            "message": c.commit.message,
            "author": c.author.login if c.author else None,
            "date": c.commit.author.date.isoformat(),
        }

    def compare_branches(self, owner: str, repo: str, base: str, head: str):
        r = self.gh.get_repo(f"{owner}/{repo}")
        comp = r.compare(base, head)
        return {
            "status": comp.status,
            "ahead_by": comp.ahead_by,
            "behind_by": comp.behind_by,
            "files": [
                {
                    "filename": f.filename,
                    "status": f.status,
                    "additions": f.additions,
                    "deletions": f.deletions,
                    "patch_preview": f.patch[:800] if f.patch else None,
                }
                for f in comp.files
            ],
            "commits": [
                {
                    "sha": c.sha,
                    "message": c.commit.message,
                    "author": c.author.login if c.author else None,
                }
                for c in comp.commits
            ],
        }

    def generate_description_from_commits(self, owner, repo, base, head):
        comp = self.compare_branches(owner, repo, base, head)
        out = [
            f"PR: {head} → {base}",
            f"Commits: {len(comp['commits'])}",
            "",
            "Commit Summary:",
        ]
        for c in comp["commits"]:
            out.append(f"- {c['message'].split('\\n')[0]} ({c['sha'][:7]})")
        out.append("\nFiles Changed:")
        for f in comp["files"]:
            out.append(f"- {f['filename']} — {f['status']} (+{f['additions']}/-{f['deletions']})")
        return "\n".join(out)

    def create_pull_request(self, owner, repo, title, head, base, body):
        r = self.gh.get_repo(f"{owner}/{repo}")
        pr = r.create_pull(title=title, body=body, head=head, base=base)
        return {"number": pr.number, "url": pr.html_url, "title": pr.title}

    def suggest_approvers(self, owner, repo, base, head):
        r = self.gh.get_repo(f"{owner}/{repo}")
        comp = r.compare(base, head)
        commit_authors = [c.author.login for c in comp.commits if c.author]
        collabs = [c.login for c in r.get_collaborators()]
        final = list(dict.fromkeys(commit_authors + collabs))
        return final[:10]
