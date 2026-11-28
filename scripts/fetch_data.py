"""Fetch the contribution calendar and featured-repo details into data/contributions.json.

Needs GITHUB_TOKEN (or GH_TOKEN) in the environment. Run from the repository root.
"""
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
OUT = ROOT / "data" / "contributions.json"


def graphql(query, variables):
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        sys.exit("GITHUB_TOKEN is not set")
    body = json.dumps({"query": query, "variables": variables}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json", "User-Agent": "profile-cards"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
    if payload.get("errors"):
        sys.exit("GraphQL error: " + "; ".join(e.get("message", "?") for e in payload["errors"]))
    return payload["data"]


def main():
    login = CONFIG["login"]
    repo_fields = "name description url stargazerCount forkCount pushedAt primaryLanguage { name color }"
    aliases = "\n".join(
        f'r{i}: repository(owner: $login, name: "{f["repo"]}") {{ {repo_fields} }}'
        for i, f in enumerate(CONFIG["featured"])
    )
    query = f"""
    query($login: String!) {{
      user(login: $login) {{
        contributionsCollection {{
          contributionCalendar {{
            totalContributions
            weeks {{ contributionDays {{ date contributionCount }} }}
          }}
        }}
      }}
      {aliases}
    }}"""
    data = graphql(query, {"login": login})
    cal = data["user"]["contributionsCollection"]["contributionCalendar"]
    days = [
        {"date": d["date"], "count": d["contributionCount"]}
        for w in cal["weeks"]
        for d in w["contributionDays"]
    ]
    repos = []
    for i, f in enumerate(CONFIG["featured"]):
        r = data.get(f"r{i}")
        if not r:
            print(f"warning: repository {f['repo']} not found or not visible", file=sys.stderr)
            continue
        repos.append({
            "name": r["name"],
            "description": r["description"],
            "url": r["url"],
            "stars": r["stargazerCount"],
            "forks": r["forkCount"],
            "pushedAt": r["pushedAt"],
            "language": (r["primaryLanguage"] or {}).get("name"),
            "languageColor": (r["primaryLanguage"] or {}).get("color"),
        })
    OUT.parent.mkdir(exist_ok=True)
    out = {
        "login": login,
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total": cal["totalContributions"],
        "days": days,
        "repos": repos,
    }
    OUT.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(days)} days, {cal['totalContributions']} contributions, {len(repos)} repos")


if __name__ == "__main__":
    main()
