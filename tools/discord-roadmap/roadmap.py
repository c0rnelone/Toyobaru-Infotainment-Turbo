"""Build the public roadmap from reviewed labels and GitHub Projects."""
import json
from pathlib import Path
import subprocess
import sys

CONFIG = Path(__file__).with_name("milestones.json")
PROJECT_STATUSES = {"Completed", "In Progress", "In Review", "Blocked", "Planned"}


# Project #1. Pin the node ID so an unrelated board cannot supply statuses.
PROJECT = "PVT_kwHOCq_XUs4BwPhX"
QUERY = """
query($number:Int!, $project:ID!, $endCursor:String) {
  node(id:$project) { ... on ProjectV2 { id public } }
  repository(owner:"c0rnelone", name:"Toyobaru-Infotainment-Turbo") {
    isPrivate
    milestone(number:$number) {
      state
      issues(first:100, after:$endCursor, states:[OPEN,CLOSED]) {
        totalCount
        pageInfo { hasNextPage endCursor }
        nodes {
          id number title stateReason
          labels(first:100) { nodes { name } }
          projectItems(first:20, includeArchived:true) {
            membership: pageInfo { more: hasNextPage }
            nodes {
              project { id }
              fieldValueByName(name:"Status") {
                ... on ProjectV2ItemFieldSingleSelectValue { name }
              }
            }
          }
        }
      }
    }
  }
}
"""


def fetch(number):
    result = subprocess.run([
        "gh", "api", "graphql", "-f", "query=" + QUERY,
        "-F", f"number={number}", "-f", "project=" + PROJECT,
        "--paginate", "--slurp",
    ], capture_output=True, timeout=30, check=True)
    pages = json.loads(result.stdout)
    issues = []
    state = total = None
    for i, page in enumerate(pages):
        if page.get("errors") or page["data"]["node"] != {"id": PROJECT, "public": True}:
            raise ValueError("Partial GraphQL response.")
        if page["data"]["repository"]["isPrivate"] is not False:
            raise ValueError("Repository is not public.")
        milestone = page["data"]["repository"]["milestone"]
        batch = milestone["issues"]
        if i and (state != milestone["state"] or total != batch["totalCount"]):
            raise ValueError("Milestone changed during pagination.")
        state, total = milestone["state"], batch["totalCount"]
        if batch["pageInfo"]["hasNextPage"] != (i < len(pages) - 1):
            raise ValueError("Incomplete pagination.")
        issues.extend(batch["nodes"])
    if len(issues) != total or len({issue["id"] for issue in issues}) != total:
        raise ValueError("Incomplete issue list.")
    return state, issues


def summarize(issues):
    statuses = []
    for issue in issues:
        if issue["stateReason"] in ("NOT_PLANNED", "DUPLICATE"):
            continue
        if issue["number"] in (97, 99) or issue["title"].lstrip().upper().startswith("[TEMP]"):
            continue
        if any(label["name"].casefold() == "duplicate" for label in issue["labels"]["nodes"]):
            continue
        projects = issue["projectItems"]
        if projects["membership"]["more"]:
            raise ValueError("Incomplete project membership.")
        matches = [item for item in projects["nodes"] if item["project"]["id"] == PROJECT]
        if len(matches) != 1:
            raise ValueError("Missing or ambiguous project membership.")
        status = (matches[0]["fieldValueByName"] or {}).get("name")
        if status not in PROJECT_STATUSES:
            raise ValueError("Unknown project status.")
        statuses.append(status)

    total = len(statuses)
    completed = statuses.count("Completed")
    if not total:
        return "Planned", None
    if completed == total:
        return "Completed", 100
    if "Blocked" in statuses:
        status = "Blocked"
    elif completed or "In Progress" in statuses or "In Review" in statuses:
        status = "In Progress"
    else:
        status = "Planned"
    return status, min(99, (200 * completed + total) // (2 * total))


def rows(config):
    if list(config) != [f"M{i:02}" for i in range(1, 12)]:
        raise ValueError("Check milestone order and completeness.")
    if len({c["number"] for c in config.values()}) != 11:
        raise ValueError("Duplicate milestone.")
    result = []
    for code, spec in config.items():
        state, issues = fetch(spec["number"])
        if state not in ("OPEN", "CLOSED"):
            raise ValueError("Unknown milestone state.")
        status, percent = summarize(issues)
        if (state == "CLOSED") != (status == "Completed"):
            print(f"::warning::{code} is {state} on GitHub but {status} in Projects.", file=sys.stderr)
        result.append((code, spec["label"], status, percent))
    return result
