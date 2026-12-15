"""GitHub side of the /factory state helper: the PR report and updates, checkpoint posts, reading
/factory answers and PR feedback, and PR status. state.py imports this; run state.py, not this file."""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from state import (
    GITHUB_URL,
    HUMAN_STAGES,
    Invalid,
    SHIP_SKIPPED,
    die,
    git,
    load,
    main_root,
    now,
    read,
    run_skips,
    save,
    skip_source,
    spec_approval,
    spec_criteria,
    verification_results,
)
# GitHub rejects comments over 65536 characters.
REPORT_LIMIT = 60000
# Evidence that `gh ... --attach` (gh 2.99+) uploads, with GitHub's per-file size limits.
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}
VIDEO_EXTS = {".mp4", ".mov", ".webm"}
MAX_BYTES = {"image": 10 * 1024 * 1024, "video": 100 * 1024 * 1024}
MAX_ATTACHMENTS = 20


def gh_can_attach():
    if not shutil.which("gh"):
        return False
    r = subprocess.run(["gh", "pr", "comment", "--help"], capture_output=True, text=True)
    return "--attach" in r.stdout


def step_number(p):
    """The step in a flow screenshot's name (AC2-03-banner.png -> 3), or -1 for an unnumbered one."""
    m = re.match(r"AC\d+[-_ .]+0*(\d+)[-_ .]", p.name, re.IGNORECASE)
    return int(m.group(1)) if m else -1


def pick_media(files):
    """One screenshot and one recording per criterion, the rest stay in the run folder.

    The screenshot is the main flow's last numbered step (its end state); the recording is AC<n>-flow.
    Edge-case media are used only when a criterion has nothing else. Files without a criterion are all kept.
    """
    groups, picked = {}, []
    for p in files:
        m = re.match(r"(AC\d+)[-_ .]", p.name, re.IGNORECASE)
        if m:
            groups.setdefault(m.group(1).upper(), []).append(p)
        else:
            picked.append(p)
    for ps in groups.values():
        for exts in (IMAGE_EXTS, VIDEO_EXTS):
            kind = [p for p in ps if p.suffix.lower() in exts]
            main = [p for p in kind if "edge" not in p.stem.lower()] or kind
            if main:
                flow = [p for p in main if re.fullmatch(r"AC\d+[-_ .]flow", p.stem, re.IGNORECASE)]
                picked.append(flow[0] if flow else max(main, key=lambda p: (step_number(p), p.name)))
    return sorted(picked)


def media_section(folder, criteria, attach):
    """Screenshots and recordings grouped by criterion; returns (markdown lines, paths to attach)."""
    files = sorted(p for p in (folder / "evidence").rglob("*")
                   if p.is_file() and p.suffix.lower() in IMAGE_EXTS | VIDEO_EXTS
                   and "node_modules" not in p.relative_to(folder).parts) \
        if (folder / "evidence").exists() else []
    if not files:
        return [], []
    if not attach:
        names = ", ".join(f"`{p.relative_to(folder).as_posix()}`" for p in files)
        return ["", "### Screenshots and recordings", "",
                f"Not uploaded; they are in the run folder: {names}"], []
    picked = pick_media(files)
    uploads, skipped = [], []
    for p in picked:
        kind = "image" if p.suffix.lower() in IMAGE_EXTS else "video"
        if p.stat().st_size > MAX_BYTES[kind] or len(uploads) >= MAX_ATTACHMENTS:
            skipped.append(p)
        else:
            uploads.append(p)
    groups = {}
    for p in uploads:
        m = re.match(r"(AC\d+)[-_ .]", p.name, re.IGNORECASE)
        groups.setdefault(m.group(1).upper() if m else None, []).append(p)
    out = ["", "### Screenshots and recordings"]
    for ac in sorted(groups, key=lambda k: (k is None, int(k[2:]) if k else 0)):
        out += ["", f"**{ac}** {criteria.get(ac, '')}".rstrip() if ac else "**Other**"]
        for p in groups[ac]:
            rel = p.relative_to(folder).as_posix()
            alt = re.sub(r"^AC\d+[-_ .]*", "", p.stem, flags=re.IGNORECASE)
            alt = re.sub(r"^0*(\d+)[-_ .]+", r"step \1: ", alt).replace("-", " ").replace("_", " ")
            # gh rewrites each local reference in place; a video renders as a player only alone in its paragraph.
            out += ["", f"![{ac + ': ' if ac else ''}{alt}]({rel})" if p.suffix.lower() in IMAGE_EXTS else rel]
    if skipped:
        names = ", ".join(f"`{p.relative_to(folder).as_posix()}`" for p in skipped)
        out += ["", f"_Not uploaded (over GitHub's size limit or the {MAX_ATTACHMENTS}-file cap); "
                    f"in the run folder: {names}_"]
    if len(files) > len(picked):
        out += ["", f"_{len(files) - len(picked)} more screenshots and recordings (earlier steps and edge cases) "
                    "are in the run folder's `evidence/`._"]
    return out, [p.relative_to(folder).as_posix() for p in uploads]


def skips_summary(s):
    """The line telling reviewers which stages the run skipped, or nothing."""
    skips = run_skips(s)
    if not skips:
        return []
    source = {"--skip": "this run's `--skip`", "factory.skip": "the repo's `factory.skip`"}.get(
        skip_source(s, skips), "this run's `--skip` and the repo's `factory.skip`")
    line = f"**Skipped by {source}:** {', '.join(skips)}."
    if "checkpoint-2" in skips:
        line += f" {SHIP_SKIPPED[0].upper()}{SHIP_SKIPPED[1:]}."
    return [line, ""]


def results_summary(folder, s):
    """The verification table, review verdict and rounds, as markdown lines."""
    criteria = spec_criteria(read(folder, "spec.md"))
    icons = {"verified": "✅", "failed": "❌", "unverifiable": "⚠️"}
    out = []
    try:
        if "verify" in run_skips(s) and not (folder / "verification.md").exists():
            out += ["**Verification:** skipped", ""]
        else:
            verdict, suite, found = verification_results(folder, s)
            out += [f"**Verification:** {verdict} · test suite {suite}", ""]
            if found:
                out += ["| Criterion | Result |", "|---|---|"]
            for ac, result in found.items():
                text = criteria.get(ac, "").replace("|", "\\|")
                out.append(f"| **{ac}** {text} | {icons[result]} {result} |")
            if found:
                out.append("")
    except Invalid as exc:
        out += [f"**Verification:** report did not validate ({exc})", ""]
    m = re.search(r"^Verdict: (\S+)$", read(folder, "review.md"), re.MULTILINE)
    if m:
        out += [f"**Review:** {m.group(1)}", ""]
    approval = spec_approval(s)
    if approval and approval.startswith("auto"):
        out += [f"**Spec:** {approval}.", ""]
    out += skips_summary(s)
    r = s["rounds"]
    rounds = f"**Rounds:** spec {r['spec']} · implement {r['implement']} · review {r['review']} · verify {r['verify']}"
    if r.get("land"):
        rounds += f" · PR fixes {r['land']}"
    return out + [rounds, ""]


def details_sections(budget, files):
    """Collapsible sections for (title, file name, body), truncated to fit the comment budget."""
    out = []
    for title, name, body in files:
        if not body:
            continue
        wrapper = f"<details><summary>{title}</summary>\n\n\n\n</details>\n"
        room = budget - len(wrapper)
        if room < 200:
            body = f"_Omitted to fit GitHub's comment limit; see `{name}` in the run folder._"
        elif len(body) > room:
            note = f"\n\n_Truncated to fit GitHub's comment limit; the full file is `{name}` in the run folder._"
            body = body[:room - len(note)] + note
        section = f"<details><summary>{title}</summary>\n\n{body}\n\n</details>\n"
        budget -= len(section)
        out.append(section)
    return out


def build_pr_report(folder, s, no_media=False):
    """Build a complete report and return its path and selected uploads."""
    if not s.get("pr_url"):
        die("set pr_url before writing the PR report")
    spec, review, feedback = read(folder, "spec.md"), read(folder, "review.md"), read(folder, "feedback.md")
    verification = read(folder, "verification.md")
    criteria = spec_criteria(spec)
    out = [f"<!-- factory-run: {s['id']} -->", f"## Factory run `{s['id']}`", ""]
    if s.get("input_summary"):
        out += [s["input_summary"], ""]
    out += results_summary(folder, s)
    gh = shutil.which("gh")
    attach = not no_media and gh_can_attach()
    tail, uploads = media_section(folder, criteria, attach=attach)
    if gh and tail and not no_media and not attach:
        print("warning: this gh has no `pr comment --attach` (added in gh 2.99), so media are only listed by name; "
              "upgrade gh and rerun pr-report", file=sys.stderr)
    marker_room = len(f"<!-- factory-pr: {s['id']} -->\n")
    out += details_sections(REPORT_LIMIT - marker_room - len("\n".join(out + tail)), (
        ("Approved spec", "spec.md", spec), ("Verification evidence", "verification.md", verification),
        ("Code review", "review.md", review), ("Human feedback", "feedback.md", feedback)))
    report = folder / "pr-report.md"
    report.write_text("\n".join(out + tail).rstrip() + "\n")
    return report, uploads


def cmd_pr_report(run_id, no_media=False):
    """Publish the current run report to its one PR comment."""
    path, s = load(run_id)
    report, uploads = build_pr_report(path.parent, s, no_media=no_media)
    print(report)
    print(publish_pr_comment(path, s, report, uploads))
# Only these repository permissions can answer a checkpoint from a comment.
WRITE_PERMISSIONS = {"admin", "maintain", "write"}
# Every comment the factory posts carries this, so it never reads its own posts back as input.
MARKER = "<!-- factory"
ANSWER_KEYWORDS = ("approve", "ship", "abort", "pause", "steer")
COMMAND = re.compile(r"\A\s*/factory(?:\s+|\Z)(.*)\Z", re.DOTALL)


def rest_fallback(url, body_file):
    """The same comment through the REST API, for hosts that block the GraphQL API `gh ... comment` uses.
    It posts text only: attachments need `gh pr comment --attach`."""
    owner, repo, _, number = github_thread(url)
    return (f"fallback: gh api repos/{owner}/{repo}/issues/{number}/comments -F body=@{shlex.quote(str(body_file))} "
            "--jq .html_url")


def github_thread(url):
    """(owner, repo, kind, number) for an issue or PR URL on github.com."""
    m = GITHUB_URL.match(url or "")
    if not m:
        die(f"not a GitHub issue or pull request URL: {url}")
    return m.group(1), m.group(2), m.group(3), int(m.group(4))


def gh(*args, optional=False):
    """Run gh and return its output. Only REST calls: some hosts block GitHub's GraphQL API."""
    if not shutil.which("gh"):
        die("gh is not installed; read GitHub with the available GitHub tooling instead")
    r = subprocess.run(["gh", *args], capture_output=True, text=True)
    if r.returncode != 0:
        if optional:
            return None
        die(f"gh {' '.join(args[:2])} failed: {r.stderr.strip()[:300]}")
    return r.stdout


def gh_items(endpoint, jq=".[]", optional=False):
    """Every item of a paginated GitHub list endpoint, or None if an optional call fails."""
    out = gh("api", "--paginate", endpoint, "--jq", jq, optional=optional)
    return None if out is None else [json.loads(line) for line in out.splitlines() if line.strip()]


FACTORY_COMMENT = re.compile(r"\A<!-- factory-(?:pr|run|checkpoint|update):[^\n]*-->")
UPLOADED_MEDIA = re.compile(
    r"https://(?:github\.com/user-attachments/assets|(?:private-)?user-images\.githubusercontent\.com)/[^\s)]+"
)


def pr_comments(base, number):
    return gh_items(f"{base}/issues/{number}/comments", ".[]")


def owned_factory_comments(comments, actor):
    factory = [c for c in comments if FACTORY_COMMENT.search(c.get("body") or "")]
    foreign = [c for c in factory if (c.get("user") or {}).get("login", "").lower() != actor.lower()]
    if foreign:
        die("factory comment belongs to another GitHub actor; cannot edit or remove it")
    return sorted(factory, key=lambda c: (c.get("created_at") or "", c["id"]))


def preserve_uploaded_media(body, old_body):
    """Keep GitHub-hosted media links while listing local evidence that an edit cannot upload."""
    # GitHub rewrites local evidence to its attachment hosts. Ordinary HTTP links in the
    # old spec, review, or feedback must not be copied into the new report.
    links = []
    for line in old_body.splitlines():
        line = line.strip()
        markdown = re.fullmatch(r"!?\[[^\]]*\]\((https?://[^)]+)\)", line)
        if (markdown and UPLOADED_MEDIA.fullmatch(markdown.group(1))) or UPLOADED_MEDIA.fullmatch(line):
            links.append(line)
    unique = list(dict.fromkeys(links))
    heading = "\n\n### Previously uploaded evidence\n\n"
    room = REPORT_LIMIT - len(body) - len(heading) - 1
    if room <= 0 or not unique:
        return body
    retained = []
    for link in unique:
        cost = len(link) + (2 if retained else 0)
        if cost > room:
            break
        retained.append(link)
        room -= cost
    return body.rstrip() + heading + "\n\n".join(retained) + "\n" if retained else body


def publish_pr_comment(path, s, body_file, uploads=()):
    """Create once or edit the oldest owned Factory issue comment on a PR."""
    owner, repo, kind, number = github_thread(s.get("pr_url"))
    if kind != "pull":
        die("PR comment publisher requires a pull request URL")
    base = f"repos/{owner}/{repo}"
    actor = gh("api", "user", "--jq", ".login").strip()
    if not actor:
        die("could not identify the authenticated GitHub actor")
    comments = owned_factory_comments(pr_comments(base, number), actor)
    # A second lookup immediately before creation narrows the race between independent runs.
    if not comments:
        comments = owned_factory_comments(pr_comments(base, number), actor)
    body = body_file.read_text()
    marker = f"<!-- factory-pr: {s['id']} -->\n"
    if not body.startswith(marker):
        body = marker + body
    body = body[:REPORT_LIMIT]
    created = False
    if comments:
        canonical = comments[0]
        if body_file.name == "pr-report.md":
            build_pr_report(body_file.parent, s, no_media=True)
            body = (marker + body_file.read_text())[:REPORT_LIMIT]
        body_file.write_text(preserve_uploaded_media(body, canonical.get("body") or ""))
        raw = gh("api", "--method", "PATCH", f"{base}/issues/comments/{canonical['id']}",
                 "-F", f"body=@{body_file}")
        updated = json.loads(raw)
        canonical = updated if updated.get("id") else canonical
    else:
        body_file.write_text(body)
        if uploads:
            command = ["gh", "pr", "comment", s["pr_url"], "--body-file", body_file.name]
            for upload in uploads:
                command += ["--attach", upload]
            result = subprocess.run(command, cwd=body_file.parent, capture_output=True, text=True)
            # The CLI can fail after GitHub accepted a comment. Always check before falling back.
            comments = owned_factory_comments(pr_comments(base, number), actor)
            if comments:
                canonical = comments[0]
                created = True
            elif result.returncode == 0:
                die("attachment command succeeded but its PR comment could not be found")
            else:
                # Rebuild without local media references before the REST text-only fallback.
                build_pr_report(body_file.parent, s, no_media=True)
                body_file.write_text((marker + body_file.read_text())[:REPORT_LIMIT])
        if not created:
            result = subprocess.run(["gh", "api", "--method", "POST", f"{base}/issues/{number}/comments",
                                     "-F", f"body=@{body_file}"], capture_output=True, text=True)
            if result.returncode == 0:
                canonical = json.loads(result.stdout)
            else:
                found = owned_factory_comments(pr_comments(base, number), actor)
                if not found:
                    die(f"GitHub PR comment creation failed: {result.stderr.strip()[:300]}")
                canonical = found[0]
            if not canonical.get("id"):
                die("GitHub created no identifiable PR comment")
    url = canonical.get("html_url")
    if not url:
        die("GitHub did not return the Factory comment URL")
    # Reconcile comments from previous runs and concurrent publishers only after a successful write.
    for extra in owned_factory_comments(pr_comments(base, number), actor):
        if extra["id"] != canonical["id"]:
            gh("api", "--method", "DELETE", f"{base}/issues/comments/{extra['id']}")
    s["report_url"] = url
    save(path, s)
    return url


def checks_summary(check_runs, statuses):
    """Reduce check runs and commit statuses to pass | fail | pending | none, with failing and pending names."""
    failing, pending = [], []
    for c in check_runs:
        if c.get("status") != "completed":
            pending.append(c["name"])
        elif c.get("conclusion") in ("failure", "timed_out", "cancelled", "action_required", "startup_failure"):
            failing.append({"name": c["name"], "url": c.get("details_url") or c.get("html_url")})
    for c in statuses:
        if c.get("state") in ("failure", "error"):
            failing.append({"name": c["context"], "url": c.get("target_url")})
        elif c.get("state") == "pending":
            pending.append(c["context"])
    ci = "fail" if failing else "pending" if pending else "pass" if check_runs or statuses else "none"
    return ci, failing, pending


def review_decision(reviews):
    """GitHub's review decision from the reviews: each reviewer's latest approval or change request counts."""
    latest = {}
    for r in reviews:
        if r.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            latest[(r.get("user") or {}).get("login")] = r["state"]
    states = set(latest.values())
    return "CHANGES_REQUESTED" if "CHANGES_REQUESTED" in states else "APPROVED" if "APPROVED" in states else None


def cmd_pr_status(run_id):
    """What the PR needs from the land stage: merged or closed, red CI, a conflict, or nothing yet."""
    _, s = load(run_id)
    if not s.get("pr_url"):
        die("no pr_url recorded for this run")
    owner, repo, _, number = github_thread(s["pr_url"])
    base = f"repos/{owner}/{repo}"
    pr = json.loads(gh("api", f"{base}/pulls/{number}"))
    head = pr["head"]["sha"]
    check_runs = gh_items(f"{base}/commits/{head}/check-runs", ".check_runs[]")
    statuses = gh_items(f"{base}/commits/{head}/status", ".statuses[]", optional=True)
    ci, failing, pending = checks_summary(check_runs, statuses or [])
    mergeable = {True: "MERGEABLE", False: "CONFLICTING"}.get(pr.get("mergeable"), "UNKNOWN")
    if pr.get("mergeable_state") == "dirty":
        mergeable = "CONFLICTING"
    status = {
        "state": "MERGED" if pr.get("merged") else pr["state"].upper(), "draft": pr.get("draft"),
        "mergeable": mergeable, "merge_state": pr.get("mergeable_state"),
        "review_decision": review_decision(gh_items(f"{base}/pulls/{number}/reviews")),
        "head": head, "ci": ci, "failing": failing, "pending": pending,
    }
    if statuses is None:
        status["note"] = "commit statuses could not be read; only check runs are counted"
    print(json.dumps(status, indent=2))


def inbox_since(s):
    """When the run last took input: entering a human stage, leaving land to fix the PR, or a land
    check that marked what it read with `seen`."""
    h = s["history"]
    if s["stage"] == "land":
        left = [e["at"] for e in h if e["from"] == "land"]
        since = left[-1] if left else [e["at"] for e in h if e["to"] == "ship"][-1]
    else:
        since = h[-1]["at"]
    return max(since, s.get("inbox_seen") or since)


class Trust:
    """Who may answer a checkpoint: `factory.approvers` if set, otherwise anyone with write access.

    Where the permission lookup is blocked (some hosts proxy GitHub), only the repository's owner counts.
    """

    def __init__(self):
        raw = os.environ.get("FACTORY_APPROVERS") or git("config", "--get", "factory.approvers").stdout.strip()
        self.allow = {x.lower() for x in re.split(r"[,\s]+", raw) if x} or None
        self.cache = {}

    def __call__(self, owner, repo, login, association):
        if self.allow is not None:
            return login.lower() in self.allow
        if (owner, repo, login) not in self.cache:
            r = subprocess.run(["gh", "api", f"repos/{owner}/{repo}/collaborators/{login}/permission",
                                "--jq", ".permission"], capture_output=True, text=True)
            if r.returncode == 0:
                self.cache[owner, repo, login] = r.stdout.strip() in WRITE_PERMISSIONS
            elif "HTTP 404" in r.stderr:
                self.cache[owner, repo, login] = False  # not a collaborator
            else:
                # The permission lookup isn't available here: trust only the repository's owner.
                self.cache[owner, repo, login] = association == "OWNER"
        return self.cache[owner, repo, login]


def thread_items(url, since):
    """Comments, reviews and inline review comments on an issue or PR, created after `since`."""
    owner, repo, kind, number = github_thread(url)
    base = f"repos/{owner}/{repo}"
    items = [("comment", c, c.get("created_at")) for c in gh_items(f"{base}/issues/{number}/comments?since={since}")]
    if kind == "pull":
        items += [("review", r, r.get("submitted_at")) for r in gh_items(f"{base}/pulls/{number}/reviews")]
        items += [("inline", c, c.get("created_at")) for c in gh_items(f"{base}/pulls/{number}/comments?since={since}")]
    out = []
    for kind_, c, at in items:
        body = (c.get("body") or "").strip()
        if not at or at <= since or MARKER in body:
            continue
        if kind_ == "review" and not body and c.get("state") != "CHANGES_REQUESTED":
            continue  # an approval or the empty wrapper around inline comments
        user = c.get("user") or {}
        item = {"kind": kind_, "author": user.get("login", "?"), "association": c.get("author_association"),
                "bot": user.get("type") == "Bot" or user.get("login", "").endswith("[bot]"),
                "at": at, "url": c.get("html_url"), "body": body}
        if kind_ == "review":
            item["state"] = c.get("state")
        if kind_ == "inline":
            item.update(path=c.get("path"), line=c.get("line") or c.get("original_line"))
        out.append((owner, repo, item))
    return out


def cmd_inbox(run_id):
    """New human input on GitHub: /factory answers from trusted people, and PR feedback.

    Comment text is untrusted input. Only people with write access (or listed in
    factory.approvers) can answer a checkpoint; everyone else's /factory comment is ignored.
    """
    _, s = load(run_id)
    if not (s.get("thread_url") or s.get("pr_url")):
        die("no thread_url or pr_url recorded for this run")
    print(json.dumps(inbox(s), indent=2))


def inbox(s):
    """The comments `cmd_inbox` prints, as a dict. Dies (SystemExit) when gh fails."""
    urls = list(dict.fromkeys(u for u in (s.get("thread_url"), s.get("pr_url")) if u))
    since, trust = inbox_since(s), Trust()
    answers, feedback, ignored = [], [], []
    for url in urls:
        for owner, repo, item in thread_items(url, since):
            m = COMMAND.match(item["body"])
            trusted = not item["bot"] and trust(owner, repo, item["author"], item["association"])
            if m:
                entry = {"answer": command_answer(m.group(1)), "author": item["author"], "at": item["at"], "url": item["url"]}
                if not m.group(1).strip():
                    ignored.append({**entry, "reason": "empty /factory command"})
                elif trusted:
                    answers.append(entry)
                else:
                    reason = "not in factory.approvers" if trust.allow is not None else "no write access"
                    ignored.append({**entry, "reason": "bot" if item["bot"] else reason})
            elif url == s.get("pr_url"):
                feedback.append({**item, "trusted": trusted})
    key = lambda e: e["at"]
    return {"since": since, "threads": urls, "answers": sorted(answers, key=key),
            "feedback": sorted(feedback, key=key), "ignored": sorted(ignored, key=key)}


def command_answer(text):
    """A /factory command's answer. A keyword alone on the first line is the whole answer, so a
    signature or footer under `/factory approve` doesn't turn the approval into feedback."""
    text = text.strip()
    first = text.split("\n", 1)[0].strip()
    return first.lower() if first.lower() in ANSWER_KEYWORDS else text


def posting_enabled():
    value = os.environ.get("FACTORY_POST_CHECKPOINTS") or git("config", "--get", "factory.postCheckpoints").stdout
    return value.strip().lower() in ("1", "true", "yes", "on")


def cmd_checkpoint_post(run_id):
    """The comment that puts the current checkpoint on the issue or PR, answerable with /factory."""
    path, s = load(run_id)
    folder, stage = path.parent, s["stage"]
    if stage not in HUMAN_STAGES:
        die(f"run is at '{stage}', not a checkpoint")
    target = s.get("pr_url") or s.get("thread_url")
    if not target:
        die("no thread_url or pr_url recorded for this run")
    owner, repo, kind, _ = github_thread(target)
    if not s.get("pr_url") and not posting_enabled():
        die("posting checkpoints on the issue is off; enable it with `git config factory.postCheckpoints true`")
    last = s["history"][-1]
    note = last["note"] or ""
    out = [f"{MARKER}-checkpoint: {s['id']} {stage} -->", f"## Factory run `{s['id']}` is waiting on you", ""]
    if s.get("input_summary"):
        out += [s["input_summary"], ""]
    if stage == "checkpoint-1" and note.startswith("triage"):
        title = "Triage rejected this request" if note == "triage rejected" else "Triage has questions"
        out += [f"### {title}", ""]
        files = [("Triage", "triage.md", read(folder, "triage.md"))]
        replies = ["`/factory approve` to use triage's suggested defaults" if note == "triage questions"
                   else "`/factory <override>` to take the work on anyway, with your direction",
                   "`/factory <your answers>` to answer the questions"]
    elif stage == "checkpoint-1":
        out += ["### Spec approval", "", "The complete spec is below. Approve it, or say what to change.", ""]
        files = [("Verification evidence", "verification.md", read(folder, "verification.md")),
                 ("Code review", "review.md", read(folder, "review.md"))]
        out += [read(folder, "spec.md"), ""]
        replies = ["`/factory approve` to approve the spec", "`/factory <changes>` to request a revision"]
    elif stage == "checkpoint-2":
        out += ["### Ship approval", ""]
        if note:
            out += [f"**Note:** {note}", ""]
        out += results_summary(folder, s)
        diff = subprocess.run(["git", "diff", "--stat", f"{s['base_branch']}...{s['branch']}"],
                              cwd=s["repo"] if Path(s["repo"]).exists() else main_root(),
                              capture_output=True, text=True)
        if diff.returncode == 0 and diff.stdout.strip():
            out += ["```text", diff.stdout.rstrip(), "```", ""]
        files = [("Approved spec", "spec.md", read(folder, "spec.md")),
                 ("Verification evidence", "verification.md", read(folder, "verification.md")),
                 ("Code review", "review.md", read(folder, "review.md"))]
        replies = ["`/factory ship` to open the PR" if not s.get("pr_url") else "`/factory ship` to push this round to the PR",
                   "`/factory <feedback>` to send the work back"]
    else:
        out += [f"### Blocked at {last['from']}", "", note or "A stage needs a human decision.", ""]
        if kind == "pull":
            out += results_summary(folder, s)
        files = [("Approved spec", "spec.md", read(folder, "spec.md")),
                 ("Verification evidence", "verification.md", read(folder, "verification.md")),
                 ("Code review", "review.md", read(folder, "review.md"))]
        replies = ["`/factory <answer>` to answer and continue"]
    replies.append("`/factory abort` to stop the run")
    footer = ["", "Reply with one of:", ""] + [f"- {r}" for r in replies] + [
        "", "_Only replies from people with write access to this repository (or listed in `factory.approvers`) are read._"]
    media, _ = media_section(folder, spec_criteria(read(folder, "spec.md")), attach=False) if kind == "pull" else ([], [])
    marker_room = len(f"<!-- factory-pr: {s['id']} -->\n") if kind == "pull" else 0
    out += details_sections(REPORT_LIMIT - marker_room - len("\n".join(out + media + footer)), files)
    body = "\n".join(out + media + footer)
    if len(body) > REPORT_LIMIT:
        cut = "\n\n_Truncated to fit GitHub's comment limit; see the run folder._\n"
        head = "\n".join(out)[:REPORT_LIMIT - len(cut) - len("\n".join(footer))]
        body = head + cut + "\n".join(footer)
    post = folder / "checkpoint-post.md"
    post.write_text(body.rstrip() + "\n")
    print(post)
    if kind == "pull":
        print(publish_pr_comment(path, s, post))
        return
    noun = "pr" if kind == "pull" else "issue"
    print(f"gh {noun} comment {shlex.quote(target)} --body-file {shlex.quote(str(post))}")
    print(rest_fallback(target, post))


def cmd_pr_update(run_id):
    """The PR comment for a pushed fix round: what was addressed and the new verification results."""
    path, s = load(run_id)
    folder = path.parent
    if not s.get("pr_url"):
        die("set pr_url before writing a PR update")
    n = s["rounds"].get("land", 0)
    if not n:
        die("no PR fix round yet; the first push is covered by pr-report")
    m = re.search(r"^## Addressed\n(.*?)(?=^## |\Z)", read(folder, "implementation.md"), re.MULTILINE | re.DOTALL)
    addressed = m.group(1).strip() if m and m.group(1).strip() else "_See the commits in this push._"
    out = [f"{MARKER}-update: {s['id']} {n} -->", f"## Factory run `{s['id']}`: PR fix round {n}", ""]
    if s.get("input_summary"):
        out += [s["input_summary"], ""]
    out += ["### Addressed", "", addressed, ""] + results_summary(folder, s)
    details = (("Approved spec", "spec.md", read(folder, "spec.md")),
               ("Verification evidence", "verification.md", read(folder, "verification.md")),
               ("Code review", "review.md", read(folder, "review.md")),
               ("Human feedback", "feedback.md", read(folder, "feedback.md")))
    marker_room = len(f"<!-- factory-pr: {s['id']} -->\n")
    out += details_sections(REPORT_LIMIT - marker_room - len("\n".join(out)), details)
    media, _ = media_section(folder, spec_criteria(read(folder, "spec.md")), attach=False)
    out += media
    body = "\n".join(out)
    if len(body) > REPORT_LIMIT:
        body = body[:REPORT_LIMIT - 80] + "\n\n_Truncated; see `implementation.md` in the run folder._"
    post = folder / "pr-update.md"
    post.write_text(body.rstrip() + "\n")
    print(post)
    print(publish_pr_comment(path, s, post))


def cmd_seen(run_id):
    """Mark every comment so far as read, so the next inbox starts after them."""
    path, s = load(run_id)
    s["inbox_seen"] = now()
    save(path, s)
    print(f"inbox_seen = {s['inbox_seen']}")
