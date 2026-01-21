from fastapi import FastAPI, Depends, HTTPException
from pydantic import BaseModel
import os
from github_client import GitHubClient
from dotenv import load_dotenv
import logging


load_dotenv()


logging.basicConfig(level=os.getenv("LOGLEVEL", "INFO"))


app = FastAPI(title="MCP GitHub Orchestrator (PAT Only)")


def get_client():
    return GitHubClient()


class CreatePRRequest(BaseModel):
    owner: str
    repo: str
    head: str
    base: str
    title: str | None = None
    body: str | None = None
    approvers: list[str] | None = None


class ApproverRequest(BaseModel):
    owner: str
    repo: str
    head: str
    base: str


@app.get("/last-commit")
async def last_commit(owner: str, repo: str, branch: str, client: GitHubClient = Depends(get_client)):
    return client.get_last_commit(owner, repo, branch)


@app.get("/compare")
async def compare(owner: str, repo: str, base: str, head: str, client: GitHubClient = Depends(get_client)):
    return client.compare_branches(owner, repo, base, head)


@app.post("/create-pr")
async def create_pr(req: CreatePRRequest, client: GitHubClient = Depends(get_client)):
    body = req.body or client.generate_description_from_commits(req.owner, req.repo, req.base, req.head)
    title = req.title or f"Merge {req.head} → {req.base}"
    pr = client.create_pull_request(req.owner, req.repo, title, req.head, req.base, body)
    return {"pr": pr, "approvers": req.approvers or []}


@app.post("/request-approvers")
async def request_approvers(req: ApproverRequest, client: GitHubClient = Depends(get_client)):
    return {"suggested_approvers": client.suggest_approvers(req.owner, req.repo, req.base, req.head)}