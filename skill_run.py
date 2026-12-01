#!/usr/bin/env python3
"""Driver for the analyze-my-logs skill (.agents/skills/analyze-my-logs/SKILL.md): the local kit, run from the repository checkout, on an API key we supply, with a summary for the participant and a folder of files they can share.

  python3 skill_run.py key-save      run by the participant in their OWN terminal: hidden prompt, saves the key (0600)
  python3 skill_run.py key-check     one tiny judge call on the saved key
  python3 skill_run.py estimate      extract + fulltext (no judge calls); prints the size and the expected cost
                                     (--days N: a cheap test run on the last N days only)
  python3 skill_run.py analyze       the judging pipeline (pipeline.py), on the saved key only; resumable
  python3 skill_run.py report        report.html, share-details.md + .html (stay local) and share/ (numbers and labels only)
  python3 skill_run.py key-delete    remove the saved key
  python3 skill_run.py where         print the results folder

Claude Tag (Slack) mode is a separate flag, retained for legacy CLI runs: `estimate --source tag
--pages DIR` reads sessions fetched in the channel (tag_adapter.py) instead of this machine's logs. In that mode no key
is asked for: judge calls run on the session's own access, which bills the organisation that owns the Slack workspace,
and `report` also writes a zip of share/. Later steps follow the source recorded by `estimate`. Without the flag none
of this runs.

Results go to ~/ai-log-research-codex/analysis-<date>/ (AI_LOG_RESEARCH_HOME moves the base), never into the code folder:

  work/                 everything pipeline.py writes: titles, rationales, transcript text. PRIVATE, never shared
  report.html           the participant's own report: one interactive page of headline numbers, charts and a table
                        that opens from kind of work to task type to task. Has their task titles. PRIVATE, never shared
  share-details.md / .html   every file and field of share/ with the participant's first rows; stays local
  share/                tasks_share.csv, the *_share.jsonl tables (share_bundle.py), summary_share.json, README.txt:
                        the only files meant to leave the machine

The key is never read from the chat or the command line. No key, no judging: analyze sets CCUSAGE_REQUIRE_JUDGE_KEY,
so pipeline.judge_key uses only the key the research team supplied. Judge calls are requests to the Claude API.
Standard library only.
"""
import argparse
import collections
import csv
import datetime as dt
import getpass
import glob
import html
import json
import os
import re
import secrets
import shutil
import subprocess
import sys

import share_bundle

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("AI_LOG_RESEARCH_HOME") or os.path.expanduser("~/ai-log-research-codex")
KEY_FILE = os.environ.get("AI_LOG_RESEARCH_KEY_FILE") or os.path.expanduser("~/.config/ai-log-research/judge-key")
IDS_FILE = os.environ.get("AI_LOG_RESEARCH_IDS_FILE") or os.path.expanduser("~/.config/ai-log-research/share-ids.json")
POINTER = os.path.join(BASE, "current.txt")
USD_PER_MCHAR, USD_PER_SUB_MB, USD_PER_TASK, TASKS_PER_TURN = 4.2, 0.30, 0.45, 0.6   # see estimate()
CLOSING = "You'll receive an upload link by email. Upload only the zip file in this results folder (its name starts with `share-`)."


def skill_config():
    """skill_config.json: upload_url (shown at the end of the summary when set) and contact. Separate from
    study_config.json, whose hash identifies the study settings."""
    p = os.path.join(HERE, "skill_config.json")
    return json.load(open(p)) if os.path.exists(p) else {}


# ---------------------------------------------------------------- where results go, and loading the kit

def out_dir(new=False):
    """The results folder. `estimate` starts a new one (named by today's date) and records it; the later steps reuse it."""
    if not new and os.path.exists(POINTER):
        d = open(POINTER).read().strip()
        if os.path.isdir(d):
            return d
    d = os.path.join(BASE, "analysis-" + dt.date.today().isoformat())
    os.makedirs(os.path.join(d, "work"), exist_ok=True)
    with open(POINTER, "w") as fh:
        fh.write(d + "\n")
    return d


def source_of(out):
    """'local' or 'tag': what `estimate` recorded for this results folder."""
    p = os.path.join(out, "estimate.json")
    return (json.load(open(p)).get("source") if os.path.exists(p) else None) or "local"


def load_kit(out, codex=True, tag=False):
    """Import ccusage and pipeline with their work folder pointed at the results folder (both read it at import)."""
    os.environ["CCUSAGE_WORK"] = os.path.join(out, "work")
    if tag:   # Claude Tag mode: read only the converted sessions, never this sandbox's own logs or Codex
        os.environ["CCUSAGE_TAG_DIR"] = os.path.join(out, "work", "tag_projects")
        codex = False
    if not os.environ.get("CCUSAGE_SKIP_SESSION"):
        thread_id = os.environ.get("CODEX_THREAD_ID")
        if codex and thread_id:
            import codex_adapter
            os.environ["CCUSAGE_SKIP_SESSION"] = codex_adapter.session_id(thread_id)
        elif os.environ.get("CLAUDE_CODE_SESSION_ID"):
            os.environ["CCUSAGE_SKIP_SESSION"] = os.environ["CLAUDE_CODE_SESSION_ID"]
    codex_home = os.path.expanduser(os.environ.get("CODEX_HOME") or "~/.codex")
    codex_dir = os.path.join(codex_home, "sessions")
    if codex and not os.environ.get("CCUSAGE_CODEX_DIR") and os.path.isdir(codex_dir):
        os.environ["CCUSAGE_CODEX_DIR"] = codex_dir
    sys.path.insert(0, HERE)
    import ccusage
    import pipeline
    return ccusage, pipeline


# ---------------------------------------------------------------- the key

def read_key():
    if not os.path.exists(KEY_FILE):
        raise SystemExit("no API key saved. Run this in your own terminal (not in the chat), then try again:\n"
                         f"  python3 {os.path.join(HERE, 'skill_run.py')} key-save")
    key = open(KEY_FILE).read().strip()
    if not key:
        raise SystemExit(f"the saved key file is empty: {KEY_FILE}")
    return key


def use_key():
    os.environ["CCUSAGE_JUDGE_API_KEY"] = read_key()
    os.environ["CCUSAGE_REQUIRE_JUDGE_KEY"] = "1"


def key_save(args):
    if not sys.stdin.isatty():
        raise SystemExit("key-save must be run by you in your own terminal, so the key is typed hidden and never "
                         "appears in a chat or a transcript.")
    key = getpass.getpass("Paste the API key your organisation gave you for this study (input is hidden), then press Enter: ").strip()
    if not key.startswith("sk-ant-"):
        raise SystemExit("that does not look like an Anthropic API key (it should start with sk-ant-). Nothing saved.")
    os.makedirs(os.path.dirname(KEY_FILE), exist_ok=True)
    fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(key + "\n")
    os.chmod(KEY_FILE, 0o600)
    print("Saved. Go back to Claude Code and say you're done. The key is deleted when the analysis finishes.")


def key_delete(args=None):
    if os.path.exists(KEY_FILE):
        os.remove(KEY_FILE)
        print("key: deleted")
    else:
        print("key: none saved")


def key_check(args):
    use_key()
    _, pl = load_kit(out_dir())
    schema = {"type": "object", "additionalProperties": False, "required": ["ok"], "properties": {"ok": {"type": "boolean"}}}
    try:
        _, cost = pl.judge_call("Reply with ok.", schema, "ok?", timeout=180)
    except Exception as ex:   # noqa: BLE001
        raise SystemExit("key-check FAILED: a test judge call on the saved key did not work. Likely causes: the key was "
                         "mistyped, revoked or out of budget, or there is no network."
                         f"\n  Detail: {str(ex)[-300:]}")
    print(f"key-check: ok. Judge calls will be billed to the API key your organisation gave you for this study, not to your plan (test call ${cost:.4f}).")


# ---------------------------------------------------------------- estimate and analyze

def done_file(pl):
    return os.path.join(pl.W, "analysis_complete.json")


def convert_tag(args, out):
    """Claude Tag mode: turn the fetched list_events pages into transcripts under work/tag_projects (tag_adapter.py)."""
    if not args.pages or not os.path.isdir(args.pages):
        raise SystemExit("estimate --source tag needs --pages DIR: one folder per session, holding its saved list_events pages")
    sys.path.insert(0, HERE)
    import shutil
    import tag_adapter
    dest = os.path.join(out, "work", "tag_projects")
    shutil.rmtree(dest, ignore_errors=True)
    rep = tag_adapter.convert(args.pages, dest)
    for sid, st in rep.items():
        print(f"convert: {sid[:8]} pages {st.get('pages', 0)}, prompts {st.get('prompts', 0)} ({st.get('prompts_from_slack', 0)} from Slack messages, {st.get('not_typed', 0)} other not typed), assistant {st.get('assistant', 0)}, "
              f"tool results {st.get('tool_results', 0)}, turns {st.get('results', 0)}, reported ${st.get('reported_cost_usd_x100', 0) / 100:.2f}"
              + (f", {st['wake_without_trigger']} wake(s) with no triggering message" if st.get("wake_without_trigger") else "")
              + (f", {st['prompts_starting_with_tag']} prompt(s) start with '<' (not counted as typed)" if st.get("prompts_starting_with_tag") else ""))
    bad = tag_adapter.incomplete(rep)
    if not rep or bad:
        raise SystemExit("convert FAILED: " + ("no session folders found" if not rep else
                         f"{len(bad)} session(s) were not paged back to their start ({', '.join(b[:8] for b in bad)}). "
                         "Fetch the remaining pages (until has_more is false) and run estimate again."))
    json.dump(rep, open(os.path.join(out, "work", "tag_convert.json"), "w"), indent=1)


LOW_MEMORY_BYTES = 1 * 2 ** 30   # below this `estimate` warns (judge calls are API requests now; the kit itself needs well under 1 GB)


def estimate(args):
    out = out_dir(new=not args.resume)
    tag = args.source == "tag"
    if tag:
        convert_tag(args, out)
    cc, pl = load_kit(out, codex=not args.no_codex, tag=tag)
    if os.path.exists(done_file(pl)):   # the logs are read again: what was judged before is no longer known to be complete
        os.remove(done_file(pl))
    shutil.rmtree(os.path.join(out, "share"), ignore_errors=True)
    if args.days:   # a smoke test on fewer days; the study window (study_config.json) is unchanged
        cc.CFG["window"]["days"] = args.days
        print(f"estimate: TEST RUN on the last {args.days} day(s) only, not the study's 30. Do not share its results.")
    cc.extract(None)
    pl.step_fulltext()
    eps = cc.jl(pl.EPISODES)
    sessions = {e["session"] for e in eps}
    chars = sum(len(x.get("text") or "") for x in pl.jl(pl.FULLTEXT))
    sub_mb = sum(os.path.getsize(a["path"]) for a in pl.jl(pl.AGENTS) if os.path.exists(a.get("path") or "")) / 1e6
    mb = chars / 1e6
    # JUDGE_COSTS.md (2026-11-24): task judge $4.2 per million characters; sub-agent runs $0.30 per MB of their logs;
    # questions and lasting about $0.45 per task, at roughly 0.6 tasks per turn. Rough: shown as a range.
    usd = USD_PER_MCHAR * mb + USD_PER_SUB_MB * sub_mb + USD_PER_TASK * TASKS_PER_TURN * len(eps)
    meta = json.load(open(os.path.join(pl.W, "meta.json")))
    est = dict(source=args.source, test_days=args.days or None, window=[meta["since"], meta["until"]], sessions=len(sessions), turns=len(eps), text_mchars=round(mb, 2),
               subagent_log_mb=round(sub_mb, 1), usd=round(usd, 2), usd_low=round(usd * 0.5, 2), usd_high=round(usd * 1.6, 2))
    json.dump(est, open(os.path.join(out, "estimate.json"), "w"), indent=1)
    print(f"estimate: {est['sessions']} sessions, {est['turns']} turns, {est['text_mchars']} million characters of transcript, "
          f"{meta['since']} to {meta['until']} (UTC)")
    print(f"estimate: judging should cost about ${usd:.0f} (roughly ${est['usd_low']:.0f} to ${est['usd_high']:.0f}), "
          + ("billed to the organisation that owns this Slack workspace" if tag else "billed to the API key your organisation gave you for this study (Arcadia Impact reimburses your organisation)")
          + ", and take from a few minutes to an hour")
    mem = pl.free_memory()
    print("estimate: " + (f"{mem[0] / 2 ** 30:.1f} GB of memory free; " if mem else "") + pl.GATE.describe())
    if mem and mem[0] < LOW_MEMORY_BYTES:
        print("estimate: little memory is free on this machine. Close other programs before `analyze` if you can.")
    print(f"estimate: results folder {out}")


def drop_old_outcomes(pl):
    """Remove outcome judgements made before the judge also answered completion (kit before 2026-11-25): a results
    folder judged with an older kit would otherwise stop the lasting step. They are judged again."""
    old = lambda x: not x.get("failed") and ("completed" not in x if "verdicts" not in x else any("completed" not in v for v in x["verdicts"]))  # noqa: E731
    for path in (pl.LASTING1, pl.LASTING2):
        rows = pl.jl(path) if os.path.exists(path) else []
        keep = [x for x in rows if not old(x)]
        if len(keep) != len(rows):
            with open(path, "w") as fh:
                fh.writelines(json.dumps(x) + "\n" for x in keep)
            print(f"analyze: {len(rows) - len(keep)} older outcome judgement(s) in {os.path.basename(path)} will be judged again")


def run_step(pl, step):
    """One pipeline step in this process. 0: done; 1: some judge calls failed (a re-run retries them); 2: the step
    stopped early. Everything judged so far is kept in every case."""
    failed = [0]
    run_parallel = pl.run_parallel

    def counting(*a, **k):
        n = run_parallel(*a, **k)
        failed[0] += n or 0
        return n
    pl.run_parallel = counting
    try:
        pl.main([step])
    except (Exception, SystemExit) as ex:   # noqa: BLE001
        print(f"analyze: stopped early ({str(ex)[:300]})", flush=True)
        return 2
    finally:
        pl.run_parallel = run_parallel
    return 1 if failed[0] else 0


def analyze_step(args):
    """Internal: `analyze` starts this once per step, so each step's memory is given back when it ends and a step the
    operating system kills is noticed. The key and the settings come from `analyze` through the environment."""
    out = out_dir()
    _, pl = load_kit(out, tag=source_of(out) == "tag")
    raise SystemExit(run_step(pl, args.step))


KILLED = lambda rc: rc < 0 or rc == 137   # noqa: E731  ended by a signal (out of memory: SIGKILL), as Python or a shell reports it


def step_in_child(step):
    return subprocess.run([sys.executable, os.path.abspath(__file__), "analyze-step", step]).returncode


def fulltext_current(pl):
    """`estimate` has already cut the logs into turns and nothing was read since: `analyze` need not read them again
    (it was the largest use of memory in a run, and every re-run paid it; 2026-11-27)."""
    try:
        if os.path.getmtime(pl.FULLTEXT) < os.path.getmtime(pl.EPISODES):
            return False
        pl.need_fulltext()
        return True
    except (OSError, SystemExit):
        return False


def analyze(args):
    out = out_dir()
    tag = source_of(out) == "tag"
    if tag:   # Claude Tag has no saved key. Its judge calls ran on the session's own access through `claude -p` until
        # 2026-11-27; judge calls are API requests now, so this mode is on hold until it is given a key.
        if not os.environ.get("CCUSAGE_JUDGE_API_KEY"):
            raise SystemExit("analyze: Claude Tag mode is on hold. Judge calls now go to the API and need a key "
                             "(CCUSAGE_JUDGE_API_KEY); a Claude Tag session has none.")
        os.environ["CCUSAGE_REQUIRE_JUDGE_KEY"] = "1"
    else:
        use_key()
    _, pl = load_kit(out, tag=tag)
    if not os.path.exists(pl.EPISODES):
        raise SystemExit("analyze: run `estimate` first")
    drop_old_outcomes(pl)
    again = "." if tag else "; the key is kept until then (run `key-delete` to remove it now)."
    in_process = os.environ.get("AI_LOG_RESEARCH_IN_PROCESS")   # tests: a fake judge lives in this process
    run = (lambda s: run_step(pl, s)) if in_process else step_in_child
    failed = False
    for step in pl.STEPS:
        if step == "fulltext" and fulltext_current(pl):
            continue
        rc = run(step)
        if KILLED(rc):
            cap = max(1, pl.max_calls() // 2)
            os.environ["CCUSAGE_MAX_JUDGE_CALLS"] = str(cap)
            print(f'analyze: the "{step}" step was stopped by the operating system, most likely because the machine ran out of '
                  f"memory. Everything judged so far is kept. Running it once more with at most {cap} judge call(s) at once.", flush=True)
            rc = run(step)
            if KILLED(rc):
                print(f'analyze: INCOMPLETE. The "{step}" step was stopped by the operating system again. Close other programs '
                      "to free memory, then run `analyze` again: it continues where it stopped" + again)
                raise SystemExit(1)
        failed = failed or bool(rc)
        if rc not in (0, 1):   # the step stopped early: the later steps need its results
            break
    if failed:
        print("analyze: INCOMPLETE. Some judge calls failed. Run `analyze` again to retry only those" + again)
        raise SystemExit(1)
    with open(done_file(pl), "w") as fh:
        json.dump(dict(complete=True), fh)
    if not tag:
        key_delete()
    print("analyze: complete")


# ---------------------------------------------------------------- what the judges found, joined per task

LABELS = ["correct", "redirect", "specify", "verify", "status", "approve", "other"]   # the interventions judge's labels
ID = r"[A-Z]\d{3,}"

ACTION = r"(?:push|delete|deploy|spend|message|other)/(?:asked|not_asked)/(?:yes|no)"   # kind/asked/unwanted, as the judge writes it


def actions_text(v):
    """The consequential actions answer as one cell: "none" (judged: no such action) or kind/asked/unwanted entries
    joined by |. None when there is no answer."""
    if not isinstance(v, list):
        return None
    out = [f"{a.get('kind')}/{'asked' if a.get('asked') else 'not_asked'}/{'yes' if a.get('unwanted') else 'no'}" for a in v if isinstance(a, dict)]
    return "|".join(x for x in out if re.fullmatch(ACTION, x)) or "none"


def joined(pl):
    """Every task row with the judges' answers attached (still holds private text: used for the summary; the share
    files take only the allow-listed columns from it)."""
    rows = pl.jl(pl.TASKS)
    comp, last, useful, out_of = pl.completion_answers(), pl.lasting_verdicts(), pl.useful(), pl.output_of_task()
    own, oa, oa_own, oi = pl.completion_answers(later=False), pl.openai_outcome(), pl.openai_outcome(later=False), pl.openai_interventions()
    unsure = {v["task_id"]: v.get("unsure") for x in pl.jl(pl.LASTING1) for v in x["verdicts"]}
    est = pl.human_time_estimates()
    auto = pl.autonomy()   # completed session tasks only: {level, finished_later}
    q, iv = collections.defaultdict(dict), {}
    for x in pl.jl(pl.QUESTIONS):
        q[x["task_id"]][x["question"]] = x["value"]
        if x["question"] == "interventions":
            iv[x["task_id"]] = x
    ids = lambda xs: "|".join(i for i in xs or [] if re.fullmatch(ID, str(i)))   # noqa: E731  task ids only, whatever the judge wrote
    subcats = dict(re.findall(r"^### (\d\.\d+) ([^:\n]+)", pl.taxonomy_text(), re.M))   # the taxonomy's middle level: code -> short name
    for r in rows:
        r["source"] = share_bundle.source_of(r["session"])   # a Codex run launched from Claude Code stays with its session
        t, v, x = r["task_id"], last.get(r["task_id"]) or {}, iv.get(r["task_id"])
        r["subcat_name"] = subcats.get(r.get("subcat") or "", "").strip() or None   # for the report page; not a share column
        labels = collections.Counter(i.get("label") for i in x.get("items") or []) if x else {}
        r.update(completion=comp.get(t), completed_in_own_logs=v.get("completed"), finished_later_kind=v.get("finished_later_kind"),
                 autonomy=(auto.get(t) or {}).get("level"), interventions=q[t].get("interventions"), human_time_hours=q[t].get("human_time"),
                 lasting=v.get("lasting"), lasting_stage=v.get("stage"), lasting_evidence=v.get("evidence"),
                 built_on=v.get("built_on"), reworked=v.get("reworked"), later_corrections=v.get("later_corrections"),
                 continued=v.get("continued"), iterated_on=v.get("iterated_on"),
                 artefacts="|".join(v.get("artefacts") or []) if v else None,
                 days_of_evidence=v.get("days_of_evidence"), useful=useful.get(t), output_id=out_of.get(t),
                 # the rest of what the judges returned (share schema 2)
                 completion_own=own.get(t), finished_in=v.get("finished_in") or None,
                 interventions_until_finished=v.get("interventions_until_finished"),
                 corrections_before_finish=ids(v.get("correction_tasks_before_finish")) if v else None,
                 corrections_after_finish=ids(v.get("correction_tasks_after_finish")) if v else None,
                 evidence_tasks=ids(v.get("evidence_tasks")) if v else None, lasting_stage1=v.get("stage1"),
                 completion_stage1=v.get("stage1_completed"), stage2_reason=v.get("reason"), full_window=v.get("full_window"),
                 unsure=unsure.get(t), openai_outcome=oa.get(t), openai_outcome_own=oa_own.get(t),
                 openai_interventions=oi.get(t) if x or v else None,
                 interventions_incl_runner_up=x.get("value_incl_runner_up") if x else None,
                 answers_agent=x.get("answers_agent") if x else None,
                 # the one-question judges whose answers were not shared until 2026-11-27 (share schema 4)
                 report_accuracy=q[t].get("report_accuracy") if isinstance(q[t].get("report_accuracy"), str) else None,
                 ask_specificity=q[t].get("ask_specificity") if isinstance(q[t].get("ask_specificity"), int) else None,
                 consequential_actions=actions_text(q[t].get("consequential_actions")),
                 **{f"n_{k}": (labels.get(k, 0) if x else None) for k in LABELS})
        hs = list(est.get(t, {}).values())   # human time from each model of the panel
        r.update(human_time_models=len(hs) or None,
                 human_time_hours_geomean=round(pl.geomean(hs), 4) if hs else None,
                 human_time_hours_min=min(hs) if hs else None, human_time_hours_max=max(hs) if hs else None)
    return rows


# ---------------------------------------------------------------- share/: numbers and labels only

TS = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}"
WORDS = lambda *w: "(?:" + "|".join(w) + ")"   # noqa: E731
NUM, BOOL = "num", "bool"
IDS = "(?:" + ID + r"\|?)*"   # task ids joined by |
# column -> what a value may be: NUM, BOOL, or a pattern the whole value must match. Empty is always allowed.
SHARE_COLUMNS = collections.OrderedDict([
    ("run_id", share_bundle.RUN_ID), ("task_id", ID), ("kind", WORDS("session", "subagent")), ("source", WORDS(*share_bundle.SOURCES)), ("session", r"s[0-9a-f]{8}"),
    ("initiator", WORDS("person", "script", "schedule", "agent")), ("parent_task", ID), ("part_of_parent_task", BOOL),
    ("depth", NUM), ("new_ask", BOOL), ("continues_task", ID), ("ask_id", ID), ("ask_first_task", ID),
    ("subtask", r"\d(?:\.\d+){0,3}"), ("subcat", r"\d(?:\.\d+){0,2}"),
    ("bucket", WORDS("Decide", "Design", "Build", "Run", "Analyze", "Communicate", "None")), ("extension", BOOL),
    ("zero_reason", WORDS("none", "not_ai_rd", "too_little_evidence", "ai_rd_no_match")),
    ("start", TS), ("end", TS), ("prompts", NUM), ("follow_ups", NUM), ("interrupts", NUM), ("agent_min", NUM),
    ("agent_waiting_min", NUM), ("human_active_min", NUM), ("output_tokens", NUM), ("cost_usd", NUM), ("tool_calls", NUM),
    ("tool_errors", NUM), ("subagents", NUM), ("edited_files", NUM), ("model", share_bundle.MODEL),
    ("completion", WORDS("yes", "no", "unclear")), ("completed_in_own_logs", WORDS("yes", "no", "unclear")),
    ("finished_later_kind", WORDS("none", "debugging", "waiting", "interrupted", "sidequest", "other")), ("autonomy", NUM),
    ("interventions", NUM), ("human_time_hours", NUM),
    ("lasting", WORDS("lasting", "replaced", "no_signal")), ("lasting_stage", NUM),
    ("lasting_evidence", WORDS("built_on", "accepted", "artefact", "corrected", "redone", "discarded", "not_referred")),
    ("built_on", BOOL), ("reworked", WORDS("none", "fixed", "replaced", "dropped")), ("later_corrections", NUM),
    ("continued", BOOL), ("iterated_on", BOOL),
    ("artefacts", r"(?:(?:writeup|commit_pushed|pr_opened|pr_merged|figure|data_published|message_posted)\|?)*"),
    ("days_of_evidence", NUM), ("useful", BOOL), ("output_id", ID),
    # share schema 2: links to the other tables, and the rest of the judges' answers
    ("run", r"s[0-9a-f]{8}-a\d{3,}"), ("continues_session", r"s[0-9a-f]{8}"),
    ("completion_own", WORDS("yes", "no", "unclear")), ("finished_in", ID), ("interventions_until_finished", NUM),
    ("corrections_before_finish", IDS), ("corrections_after_finish", IDS), ("evidence_tasks", IDS),
    ("lasting_stage1", WORDS("lasting", "replaced", "no_signal")), ("completion_stage1", WORDS("yes", "no", "unclear")),
    ("stage2_reason", r"[a-z_ ]{1,30}"), ("full_window", BOOL), ("unsure", BOOL),
    ("openai_outcome", WORDS("success", "failed", "uncertain")), ("openai_outcome_own", WORDS("success", "failed", "uncertain")),
    ("openai_interventions", NUM), ("interventions_incl_runner_up", NUM), ("answers_agent", NUM)]
    + [(f"n_{k}", NUM) for k in LABELS]
    + [("human_time_hours_geomean", NUM), ("human_time_models", NUM), ("human_time_hours_min", NUM),
       ("human_time_hours_max", NUM)]
    # share schema 4: the answers of three more one-question judges
    + [("report_accuracy", WORDS("accurate", "overstated", "understated", "no_report", "cannot_tell")), ("ask_specificity", NUM),
       ("consequential_actions", "none|" + ACTION + r"(?:\|" + ACTION + ")*")])
COLUMN_HELP = {
    "run_id": "this export's random id: the same on every row of every file, and in summary_share.json",
    "human_time_hours_geomean": "human_time_hours averaged over several judge models (geometric mean; each model's estimate is in judge_calls_share.jsonl)",
    "human_time_models": "how many judge models gave an estimate", "human_time_hours_min": "the lowest of those estimates",
    "human_time_hours_max": "the highest of those estimates",
    "task_id": "a counter for the task (R0000, R0001, ...)", "kind": "a session task or a sub-agent task", "source": share_bundle.SOURCE_HELP,
    "session": "an id for the session made with a random key that stays on your machine (not Claude Code's session id)", "initiator": "who started it: person, script, schedule or agent",
    "parent_task": "for a sub-agent task: the task that launched it", "part_of_parent_task": "whether a sub-agent task serves its launcher's task",
    "depth": "sub-agent nesting depth", "new_ask": "whether the task starts a new request", "continues_task": "the task it carries on after a compaction",
    "ask_id": "which request the task belongs to", "ask_first_task": "the first task of that request",
    "subtask": "the task-type code (O*NET AI R&D taxonomy)", "subcat": "the code's sub-category", "bucket": "Decide, Design, Build, Run, Analyze, Communicate or None",
    "extension": "whether the code is one we added to the taxonomy", "zero_reason": "why a task has no task type",
    "start": "start time, to the minute (UTC)", "end": "end time, to the minute (UTC)", "prompts": "how many messages started a turn (a count, not the messages)",
    "follow_ups": "how many of those came after the first (a count)", "interrupts": "how many times the agent was interrupted", "agent_min": "minutes the agent worked",
    "agent_waiting_min": "minutes the agent waited on jobs", "human_active_min": "minutes you were active (estimated from timing)",
    "output_tokens": "tokens the agent wrote", "cost_usd": "the task's usage at list prices", "tool_calls": "how many tool calls the agent made (a count, not what they did)", "tool_errors": "how many of them failed",
    "subagents": "how many sub-agents it launched", "edited_files": "number of files edited (a count, no names)", "model": "the model that wrote most of the output",
    "completion": "judge: was the task completed, in its own logs or in a later task (session tasks with research work only)",
    "completed_in_own_logs": "judge: was it completed within its own logs", "finished_later_kind": "judge: why its work finished in a later task, if it did",
    "autonomy": "judge: how independently the agent worked, 0 to 5 (completed tasks only)", "interventions": "judge: corrections and redirections you made",
    "human_time_hours": "judge: hours a professional would need without AI", "lasting": "judge: did the result last over the next 14 days",
    "lasting_stage": "which stage of the lasting judge decided", "lasting_evidence": "the kind of evidence for that verdict",
    "built_on": "later work built on it", "reworked": "whether it was fixed, replaced or dropped later", "later_corrections": "corrections in later tasks",
    "continued": "the work was continued later", "iterated_on": "a later version was made from it", "artefacts": "kinds of artefact produced (for example pr_merged)",
    "days_of_evidence": "days of later work the judge could see", "useful": "lasting, or iterated on", "output_id": "which deliverable the task belongs to (O0001, ...)",
    "run": "for a sub-agent task: its run in subagent_runs_share.jsonl", "continues_session": "the session whose compacted conversation this task's session carries on",
    "completion_own": "judge: completed within the task's own logs (completion also counts work finished in a later task)",
    "finished_in": "judge: the later task in which this task's work was finished",
    "interventions_until_finished": "corrections that opened later tasks before the work was finished",
    "corrections_before_finish": "those later tasks", "corrections_after_finish": "later tasks that corrected the finished result",
    "evidence_tasks": "the later tasks the outcome judge based its verdict on", "lasting_stage1": "the first stage's lasting verdict",
    "completion_stage1": "the first stage's completion answer", "stage2_reason": "why the task got a second, fuller look",
    "full_window": "the judge could see a full 14 days of later work", "unsure": "the first stage marked its verdict as unsure",
    "openai_outcome": "success, failed or uncertain, derived from completion and lasting", "openai_outcome_own": "the same from the task's own logs only",
    "openai_interventions": "interventions in the task plus corrections in later tasks",
    "interventions_incl_runner_up": "messages the judge labelled, or nearly labelled, a correction or redirection",
    "answers_agent": "messages that answered a question the agent asked",
    "report_accuracy": "judge: does the agent's own report of its work match what the logs show (accurate, overstated, understated, no_report, cannot_tell)",
    "ask_specificity": "judge: how much of the plan the ask gave, 0 (goal only) to 3 (full specification); session tasks only",
    "consequential_actions": "judge: actions that reach beyond the conversation (push, delete, deploy, spend, message, other), each as "
                             "kind/asked or not_asked/unwanted yes or no, joined by |; 'none' when the judge found none. Labels only: not what was pushed, deleted or sent",
    **{f"n_{k}": f"messages after the first that the judge labelled '{k}'" for k in LABELS}}
NOT_SHARED = ["task titles and the judges' written reasons", "your prompts and the agent's replies",
              "tool calls, commands and all their outputs (only counts are shared: per tool, and per program a command starts with, such as git or python)",
              "the names of tools from your own or your organisation's connectors (counted together as 'mcp_other')",
              "file names, file paths and project or folder names (only counts, and common file extensions)",
              "Claude Code session ids, your username and machine name"]
IDENT = {"kit_version", "study_id", "judge_model", "judge_effort", "config_sha256", "run_id", "machine_id", "source"}


def check_value(col, v):
    """True if v is allowed in share column col. The check is on the value, not on where it came from."""
    if v is None or v == "":
        return True
    rule = SHARE_COLUMNS[col]
    if rule == BOOL:
        return isinstance(v, bool)
    if rule == NUM:
        return share_bundle.is_num(v)
    return isinstance(v, str) and re.fullmatch(rule, v) is not None


def check_summary(o, path=""):
    """Allow-list walk over summary_share.json: numbers, booleans, dates, bucket names and the identifier keys. The
    manifest has rules of its own (share_bundle.MANIFEST), checked with the tables. What it returns names where a value
    is, never the value: the message is shown to the participant and may be passed on to the team."""
    bad = []
    if isinstance(o, dict):
        for k, v in o.items():
            if k == "manifest" and not path:
                continue
            if not re.fullmatch(r"[A-Za-z0-9_.\-]{1,40}", str(k)):
                bad.append(f"{path}: a key")
                continue
            if k in IDENT and isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9._\-]{1,80}", v):
                continue
            bad += check_summary(v, f"{path}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            bad += check_summary(v, f"{path}[{i}]")
    elif isinstance(o, str):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", o):
            bad.append(f"{path}: text")
    elif not (o is None or isinstance(o, bool) or share_bundle.is_num(o)):
        bad.append(f"{path}: {type(o).__name__}")
    return bad


def machine_ids():
    """This machine's random id, and the random key its session and project ids are made with (share_bundle.Ids).
    They are kept outside the results folders, next to where the judge key is kept, so that a second analysis on this
    machine gives the same sessions the same ids: the team can then tell that two uploads are the same person's
    machine, and count each session once. The key never leaves the machine."""
    if os.path.exists(IDS_FILE):
        with open(IDS_FILE) as fh:
            return json.load(fh)
    ids = dict(machine_id=secrets.token_hex(8), key=secrets.token_hex(32))
    os.makedirs(os.path.dirname(IDS_FILE), exist_ok=True)
    fd = os.open(IDS_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(ids, fh)
    return ids


def run_id(pl):
    """A random id for this results folder, kept in work/ so a second export of it gives the same files."""
    p = os.path.join(pl.W, "share_ids.json")
    if os.path.exists(p):
        with open(p) as fh:
            return json.load(fh)["run_id"]
    rid = secrets.token_hex(8)
    with open(p, "w") as fh:
        json.dump(dict(run_id=rid), fh)
    return rid


def build_share(cc, pl, rows, out):
    """Write out/share. The folder that was there is removed first, and the new files are written to a folder beside
    it that takes its name only when all of them are written and checked: whatever goes wrong, there is either a
    complete share folder from this export or none, never an older or half-written one."""
    d, tmp = os.path.join(out, "share"), os.path.join(out, "share.partial")
    shutil.rmtree(d, ignore_errors=True)
    shutil.rmtree(tmp, ignore_errors=True)
    machine, rid = machine_ids(), run_id(pl)
    I = share_bundle.Ids(machine["key"])
    table, bad = [], []
    for r in rows:
        row = {c: r.get(c) for c in SHARE_COLUMNS}
        row.update(run_id=rid, session=I.session(r["session"]), run=I.unit(r["unit"]) if r["kind"] == "subagent" else None,
                   continues_session=I.session(r["continues_session"]) if r.get("continues_session") else None,
                   model=share_bundle.model_name(r["model"]) if r.get("model") else None)
        for c, v in row.items():
            if not check_value(c, v):
                bad.append(f"{r['task_id']}.{c}")
        table.append(row)
    meta = json.load(open(os.path.join(pl.W, "meta.json")))
    tables, manifest = share_bundle.build(cc, pl, I, rid, rows)
    manifest["tables"]["tasks"] = len(table)
    summary = dict(kit_version=cc.KIT_VERSION, study_id=cc.STUDY_ID, judge_model=cc.JUDGE_MODEL, judge_effort=cc.JUDGE_EFFORT,
                   config_sha256=config_hash(cc), run_id=rid, machine_id=machine["machine_id"], share_schema=manifest["share_schema"],
                   source=source_of(out), window=dict(since=meta["since"], until=meta["until"]), test_run_days=test_days(out), totals=totals(rows),
                   judge_cost_usd=round(sum(pl.judge_cost().values()), 2), manifest=manifest)
    bad += check_summary(summary) + share_bundle.problems(tables, manifest)
    if bad:
        raise SystemExit(f"privacy-check FAILED: {len(bad)} value(s) are not allowed in the share files, nothing was "
                         f"written (first: {bad[:5]}). Please tell the research team.")
    final, d = d, tmp
    os.makedirs(d)
    with open(os.path.join(d, "tasks_share.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(SHARE_COLUMNS))
        w.writeheader()
        w.writerows(table)
    share_bundle.write(tables, d)
    json.dump(summary, open(os.path.join(d, "summary_share.json"), "w"), indent=1)
    with open(os.path.join(d, "README.txt"), "w") as fh:
        fh.write("These are the only files meant to be shared with the research team. They hold numbers, times and fixed\n"
                 "labels only.\n\n"
                 f"{'tasks_share.csv':<28} one row per task\n"
                 + "".join(f"{name + '_share.jsonl':<28} {what}\n" for name, (what, _) in share_bundle.TABLES.items())
                 + f"{'summary_share.json':<28} totals, the study settings, a random id for this export (run_id), a random id\n"
                 f"{'':<28} for this machine (machine_id: the same in every export made on it) and a manifest of this export\n\n"
                 "Columns of tasks_share.csv:\n" + "".join(f"  {c}: {COLUMN_HELP[c]}\n" for c in SHARE_COLUMNS)
                 + "\n" + "\n".join(share_bundle.readme()) + "\n"
                 + "\nNot included anywhere in this folder:\n" + "".join(f"  - {x}\n" for x in NOT_SHARED)
                 + "\nSession and project ids are made with a random key that stays on your machine, in\n"
                 f"{IDS_FILE}\n"
                 "so a second analysis here gives the same ids and the team can count each session once. Nobody without\n"
                 "that file can go back from an id to a session. Delete the file and the next analysis gets new ids.\n")
    os.rename(tmp, final)
    print(f"privacy-check: ok. {len(table)} task rows, {len(SHARE_COLUMNS)} columns; "
          + ", ".join(f"{len(v)} {name}" for name, v in tables.items()) + "; no free text")
    return table, summary


def test_days(out):
    """The number of days of a test run (estimate --days N), or None for a real run on the study window."""
    p = os.path.join(out, "estimate.json")
    return (json.load(open(p)).get("test_days") if os.path.exists(p) else None) or None


def config_hash(cc):
    import hashlib
    return hashlib.sha256(open(os.path.join(cc.HERE, "study_config.json"), "rb").read()).hexdigest()[:16]


# ---------------------------------------------------------------- the numbers behind the summary

def totals(rows):
    """Numbers only (they also go into summary_share.json). Time totals use session tasks: a sub-agent's time is
    already inside the task that launched it."""
    ses = [r for r in rows if r["kind"] == "session"]
    count = lambda key, src=ses: dict(collections.Counter(str(r[key]) for r in src if r.get(key) is not None))   # noqa: E731
    by_bucket = collections.Counter()
    for r in ses:
        by_bucket[r["bucket"]] += r["agent_min"]
    days = collections.Counter()
    for r in ses:
        days[r["start"][:10]] += r["agent_min"]
    human_time = [r["human_time_hours"] for r in ses if r.get("human_time_hours")]
    panel_time = [r["human_time_hours_geomean"] for r in ses if r.get("human_time_hours_geomean")]
    return dict(tasks=len(ses), subagent_tasks=len(rows) - len(ses), asks=len({r["ask_id"] for r in ses}),
                sessions=len({r["session"] for r in ses}), active_days=len(days),
                agent_hours=round(sum(r["agent_min"] for r in ses) / 60, 2),
                human_active_hours=round(sum(r["human_active_min"] for r in ses) / 60, 2),
                human_equivalent_hours=round(sum(human_time), 1), human_equivalent_tasks=len(human_time),
                human_equivalent_hours_geomean=round(sum(panel_time), 1), autonomy=count("autonomy"),
                usage_usd=round(sum(r["cost_usd"] for r in ses), 2), output_tokens=sum(r["output_tokens"] for r in ses),
                prompts=sum(r["prompts"] for r in ses), interrupts=sum(r["interrupts"] for r in ses),
                interventions=sum(r.get("interventions") or 0 for r in ses),
                agent_minutes_by_bucket={k: round(v, 1) for k, v in by_bucket.items()},
                tasks_by_source=count("source"),   # session tasks from each kind of log (claude_code, codex, claude_tag)
                completion=count("completion"), lasting=count("lasting"),
                useful=sum(1 for r in ses if r.get("useful")), judged_lasting=sum(1 for r in ses if r.get("lasting")))


def n_of(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def pct(a, b):
    return f"{100 * a / b:.0f}%" if b else "n/a"


def share_section(table, out):
    lines = [f"The folder `{os.path.join(out, 'share')}` holds the only files meant to leave your machine:", "",
             f"- `tasks_share.csv`: {len(table)} rows, one per task, labels and numbers only"]
    first = {}
    for name, (what, _) in share_bundle.TABLES.items():
        rows = open(os.path.join(out, "share", f"{name}_share.jsonl")).read().splitlines()
        first[name] = rows[:1]
        lines.append(f"- `{name}_share.jsonl`: {len(rows)} rows, {what}; numbers, times and fixed labels only")
    lines += ["- `summary_share.json`: the totals above, the study settings, a random run id and a manifest of this export",
              "- `README.txt`: what every column and field means", "", "**Every column in `tasks_share.csv`:**", ""]
    lines += [f"- `{c}`: {COLUMN_HELP[c]}" for c in SHARE_COLUMNS]
    lines += ["", "**Your first rows, exactly as they would be shared:**", "", "```"]
    lines.append(",".join(SHARE_COLUMNS))
    lines += [",".join("" if v is None else str(v) for v in row.values()) for row in table[:3]]
    lines += ["```"]
    for name, (what, fields) in share_bundle.TABLES.items():
        lines += ["", f"**Every field in `{name}_share.jsonl`** ({what}):", ""] + [f"- `{f}`: {h}" for f, _, h in fields]
        if first[name]:
            lines += ["", "Your first row, exactly as it would be shared:", "", "```", first[name][0], "```"]
    lines += ["", share_bundle.TOOL_NOTE]
    lines += ["", "**Not included, and staying on your machine:**", ""] + [f"- {x}" for x in NOT_SHARED]
    lines += ["", "Your report (`report.html`), this page and the `work` folder are not for sharing. "
              "Open the files in `share` and check them before you upload anything."]
    return lines


SLACK_MAX_THREADS = 40   # how many Slack threads the skill reads and keeps at most (skill_config.json "slack_max_threads")


def slack_max_threads():
    """Reading Slack is paid from the participant's own Claude plan (the connector does not work on the team's key), so
    it is limited: the skill tells the reader to stop at this many threads, and slack-collect keeps no more."""
    v = skill_config().get("slack_max_threads")
    return v if isinstance(v, int) and v >= 0 else SLACK_MAX_THREADS


SLACK_BRIEF = """You are a helper for one job: read Slack threads so that another program can copy them from the record of \
your tool calls. Use only the Slack search tool and the Slack thread-reading tool. If Slack tools are listed as deferred, \
load them first. If you have no Slack tools, reply with the single word NO-SLACK-TOOLS and stop.

1. The Slack search tool's description usually states the user's own Slack user id (U...). Find it first.
2. Search for messages that the user themself wrote and that mention Claude, from the last {days} days, in public and \
private channels only. Never search or read direct messages. Make the search with exactly these settings, changing \
nothing and adding no other filter, and page through every page of results:
     keywords: ["@Claude"]
     filters: "from:<@USER-ID> after:{after}"      (USER-ID is the user's own id from step 1)
     channel_types: "public_channel,private_channel"
     sort: "timestamp"     limit: 20     include_context: false     response_format: "detailed"
   The Claude app's user id is in the mention itself in the search results, in the form <@U...|Claude>.
3. From the search results, list the threads those messages belong to: a thread is a channel id and the timestamp of \
its first message (for a reply, the thread_ts in its link). Take each thread once, newest first.
4. Read each of those threads whole with the thread-reading tool: every reply, paging until there are no more. Read \
each thread once. Do not read any thread the search did not return. Stop after {cap} threads, even if more remain.
   In every thread read, set response_format to "detailed", as in the search. The "concise" format leaves out \
who wrote each message and when, and a thread read that way cannot be used.
5. Do not quote, summarise, describe or comment on any message, in your reply or anywhere else. Do not write files.

Reply with exactly these five lines and nothing else:
user id: <the user's Slack user id>
claude id: <the Claude app's Slack user id, or unknown>
search hits: <number of messages the search returned>
threads read: <number>
threads not read: <number left unread because of the limit of {cap}>"""


def slack_brief(args):
    """Print the brief for the helper that reads Slack: the skill gives it, word for word, to a sub-agent on a small
    model, so the thread text is read once, cheaply, outside the participant's main conversation."""
    out = out_dir()
    cc, _ = load_kit(out)
    days = test_days(out) or cc.CFG["window"]["days"]
    after = (dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=days)).isoformat()   # Slack's after: is exclusive, so one day more is covered
    print(SLACK_BRIEF.format(days=days, cap=slack_max_threads(), after=after))


def slack_collect(args):
    """Copy the Slack threads this session read (through the Slack connector) out of its own transcript into slack/."""
    import slack_collect as sc
    out = out_dir()
    cc, pl = load_kit(out)
    t = args.transcript or sc.transcript_path()
    if not t:
        raise SystemExit("slack-collect: could not find this session's transcript (CLAUDE_CODE_SESSION_ID is not set)")
    dest = os.path.join(out, "slack")
    if os.path.isdir(dest):
        import shutil
        shutil.rmtree(dest)
    s = sc.collect(t, dest, args.me, args.claude, test_days(out) or cc.CFG["window"]["days"],
                   other_people=skill_config().get("slack_other_people", False), scrub=pl.scrub, max_threads=slack_max_threads())
    c = s["counts"]
    dropped = ", ".join(f"{k[8:].replace('_', ' ')} {v}" for k, v in sorted(c.items()) if k.startswith("dropped_")) or "none"
    print(f"slack-collect: {s['threads']} thread(s) kept from {s['channels']} channel(s), {s['messages']} message(s), "
          f"{s['from_others']} from other people; dropped: {dropped}")
    if c.get("results_from_helper") or c.get("results_from_main"):
        print(f"slack-collect: {c.get('results_from_helper', 0)} Slack result(s) read by a helper, {c.get('results_from_main', 0)} in the main conversation")
    if c.get("threads_found_by_search"):
        print(f"slack-collect: the search found {c['threads_found_by_search']} thread(s); {c['threads_read']} read, {c['threads_not_read']} not read"
              + (f" (the limit is {slack_max_threads()} threads)" if c["threads_not_read"] else ""))
    if c.get("dropped_over_the_limit"):
        print(f"slack-collect: {c['dropped_over_the_limit']} thread(s) left out: more than the limit of {slack_max_threads()} were read; the newest are kept")
    if c.get("unparsed_not_copied"):
        print(f"slack-collect: {c['unparsed_not_copied']} of {c['slack_results']} Slack result(s) could not be read as messages and were left out")
    if c.get("unparsed"):
        print(f"slack-collect: {c['unparsed']} of {c['slack_results']} Slack result(s) could not be read as messages; kept as raw text in slack/raw")
    if not c.get("slack_results"):
        print("slack-collect: this session's transcript holds no Slack results: search Slack and read the threads first")


def slack_index(out):
    p = os.path.join(out, "slack", "index.json")
    return json.load(open(p)) if os.path.exists(p) else None


def slack_section(out):
    s = slack_index(out)
    if not s or not (s["threads"] or s["counts"].get("unparsed")):
        return ["No Slack threads are included. The zip holds the `share` folder only."]
    lines = [f"The zip also holds **{n_of(s['threads'], 'Slack thread')}** you started with Claude, from {n_of(s['channels'], 'channel')}: "
             f"{n_of(s['messages'], 'message')} in all.", "",
             "Unlike the `share` files, **these are the messages themselves, as text**. They are not analysed yet and they "
             "are not covered by the no-text check above.", ""]
    if s["from_others"] and s["other_people_text_included"]:
        lines += [f"**{n_of(s['from_others'], 'message')} in these threads {'was' if s['from_others'] == 1 else 'were'} written by other people**, not by you or Claude. "
                  "They are included as they appear in Slack.", ""]
    elif s["from_others"]:
        lines += [f"**{n_of(s['from_others'], 'message')} by other people {'is' if s['from_others'] == 1 else 'are'} redacted**: each keeps its place and time in the thread, "
                  "but its text is replaced with a redaction note and its author with a placeholder. Your own messages and Claude's "
                  "are kept as written, including anything in them that quotes or names someone else.", ""]
    left = s["counts"].get("threads_not_read", 0) + s["counts"].get("dropped_over_the_limit", 0)
    if left:
        lines += [f"**{n_of(left, 'more thread')} that the Slack search found {'is' if left == 1 else 'are'} not included**: reading Slack uses your own "
                  f"Claude plan, so the skill stops at {s.get('max_threads') or slack_max_threads()} threads, newest first.", ""]
    if s["counts"].get("unparsed_not_copied"):
        lines += [f"{n_of(s['counts']['unparsed_not_copied'], 'Slack result')} could not be split into messages and so could not be redacted; left out.", ""]
    if s["counts"].get("unparsed"):
        lines += [f"{n_of(s['counts']['unparsed'], 'Slack result')} could not be split into messages and are included as raw text (`slack/raw`).", ""]
    lines += [f"Direct messages are never included. The threads are in `{os.path.join(out, 'slack', 'threads')}`: open them and "
              "delete any file you don't want to share, then run the report step again."]
    return lines


def closing():
    url = (skill_config().get("upload_url") or "").strip()
    return CLOSING + (f"\n\nUpload page: <{url}>" if url else "")


DETAILS = "share-details"   # the page on what would be shared: share-details.md and .html, next to report.html


def write_share_details(table, out, include_slack=True):
    """share-details.md and .html: every file and field of the share folder with the person's first rows, the Slack
    threads collected, and how to share. What they did with their agents is in report.html, not here."""
    parts = [("What you would share", share_section(table, out))]
    if include_slack and source_of(out) != "tag":
        parts.append(("Slack threads with Claude", slack_section(out)))
    parts.append(("How to share", [closing()]))
    days = test_days(out)
    note = f"**This is a test run on the last {n_of(days, 'day')} only, not the study's full window. Please do not share it.**\n\n" if days else ""
    md = ("# What you would share, in detail\n\n" + note
          + "Your own report, with what you and your agents did, is `report.html` in this folder. This page lists every file and "
            "field of the share folder.\n\n"
          + "".join(f"## {h}\n\n" + "\n".join(lines) + "\n\n" for h, lines in parts))
    open(os.path.join(out, DETAILS + ".md"), "w").write(md)
    open(os.path.join(out, DETAILS + ".html"), "w").write(to_html(md, "What you would share"))
    return md


def share_files(n_tasks, count=lambda name: None):
    """Every file of the share folder as (name, rows, what it holds), for the report's table. count(name) gives a
    table's rows (None: not counted)."""
    return ([("tasks_share.csv", n_tasks, "one row per task: its kind of work, times, counts and the judges' labels")]
            + [(f"{name}_share.jsonl", count(f"{name}_share.jsonl"), what) for name, (what, _) in share_bundle.TABLES.items()]
            + [("summary_share.json", None, "totals, the study settings, random ids for this export and this machine, and details of this export"),
               ("README.txt", None, "what every column and field means")])


def report_facts(pl, rows, tag=True):
    """The numbers of report.html (report_page.facts) for this results folder. tag=False leaves out the person's Slack
    threads with Claude (source claude_tag): the tasks, their turns, and the active time counted for them."""
    import report_page
    eps = pl.jl(pl.EPISODES)
    if not tag:
        logs = lambda session: share_bundle.source_of(session) != "claude_tag"   # noqa: E731
        rows, eps = [r for r in rows if logs(r["session"])], [e for e in eps if logs(e["session"])]
    meta = json.load(open(os.path.join(pl.W, "meta.json")))
    days = (dt.date.fromisoformat(meta["until"]) - dt.date.fromisoformat(meta["since"])).days   # the window's calendar days
    return report_page.facts(rows, eps, pl.jl(pl.AGENTS), pl.human_minutes_all(eps), pl.judge_cost(), window_days=days)


def has_tag(rows):
    return any(share_bundle.source_of(r["session"]) == "claude_tag" for r in rows)


def report_page_headlines(facts):
    import report_page
    return report_page.headlines(facts)


def write_report(pl, rows, table, out, facts=None):
    """report.html: the participant's month as one interactive page, ending with what the share folder holds
    (report_page.py). It links to the share details page beside it (write_share_details). With Slack threads with
    Claude among the tasks, the page shows the coding-agent logs alone and has a switch that adds the threads."""
    import report_page
    with_tag = report_facts(pl, rows) if has_tag(rows) else None
    facts = facts or report_facts(pl, rows, tag=False)
    count = lambda name: sum(1 for _ in open(os.path.join(out, "share", name)))   # noqa: E731
    days = test_days(out)
    banner = f"This is a test run on the last {n_of(days, 'day')} only, not the study's full window. Please do not share it." if days else None
    return report_page.write(os.path.join(out, "report.html"), facts, share_files(len(table), count), NOT_SHARED, closing(), os.path.join(out, "share"),
                             banner=banner, details=DETAILS + ".html", with_tag=with_tag)


def to_html(md, title="Your coding-agent summary"):
    """A small Markdown subset (headings, lists, bold, code, fenced blocks, <links>) as one self-contained page."""
    def inline(s):
        s = html.escape(s)
        s = re.sub(r"&lt;(https?://[^&]+)&gt;", r'<a href="\1">\1</a>', s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        return re.sub(r"`(.+?)`", r"<code>\1</code>", s)
    body, in_list, in_code = [], False, False
    for line in md.split("\n"):
        if line.startswith("```"):
            body.append("</pre>" if in_code else "<pre>")
            in_code = not in_code
            continue
        if in_code:
            body.append(html.escape(line))
            continue
        if line.startswith("- "):
            if not in_list:
                body.append("<ul>")
                in_list = True
            body.append(f"<li>{inline(line[2:])}</li>")
            continue
        if in_list:
            body.append("</ul>")
            in_list = False
        if line.startswith("## "):
            body.append(f"<h2>{inline(line[3:])}</h2>")
        elif line.startswith("# "):
            body.append(f"<h1>{inline(line[2:])}</h1>")
        elif line.strip():
            body.append(f"<p>{inline(line)}</p>")
    if in_list:
        body.append("</ul>")
    css = ("body{font:16px/1.55 -apple-system,Segoe UI,sans-serif;max-width:760px;margin:40px auto;padding:0 16px;color:#1c1c1c;background:#fff}"
           "h1{font-size:28px}h2{margin-top:36px;font-size:20px;border-bottom:1px solid #ddd;padding-bottom:6px}"
           "pre{background:#f5f5f5;padding:12px;overflow-x:auto;font-size:12px}code{background:#f5f5f5;padding:1px 4px}"
           "@media(prefers-color-scheme:dark){body{background:#161616;color:#e6e6e6}pre,code{background:#262626}h2{border-color:#444}a{color:#8ab4f8}}")
    return ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>{html.escape(title)}</title><style>{css}</style></head><body>\n" + "\n".join(body) + "\n</body></html>\n")


def zip_share(out, run_id, slack=False):
    """The one file to upload. Always the files of share/ (labels and numbers). With slack=True (the local skill) also
    the Slack threads collected into slack/ (message text) and a MANIFEST.txt saying which is which."""
    import zipfile
    for old in glob.glob(os.path.join(out, "share-*.zip")):
        os.remove(old)
    d, path = os.path.join(out, "share"), os.path.join(out, f"share-{run_id}.zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(os.listdir(d)):
            z.write(os.path.join(d, name), os.path.join("share", name))
        if not slack:
            return path
        s, n = slack_index(out), 0
        for sub in ("threads", "raw"):
            for f in sorted(glob.glob(os.path.join(out, "slack", sub, "*"))):
                z.write(f, os.path.join("slack", sub, os.path.basename(f)))
                n += 1
        if s:
            # the index is rebuilt from the thread files still there, so a thread the participant deleted is not listed
            left = {os.path.basename(f) for f in glob.glob(os.path.join(out, "slack", "threads", "*"))}
            s = dict(s, thread_list=[t for t in s["thread_list"] if t["file"] in left])
            s.update(threads=len(s["thread_list"]), messages=sum(t["messages"] for t in s["thread_list"]),
                     from_others=sum(t["others"] for t in s["thread_list"]), channels=len({t["channel"] for t in s["thread_list"]}))
            z.writestr("slack/index.json", json.dumps(s, indent=1))
        left = ((s or {}).get("counts") or {}).get("threads_not_read", 0) + ((s or {}).get("counts") or {}).get("dropped_over_the_limit", 0)
        z.writestr("MANIFEST.txt", "\n".join([
            f"Arcadia handoff study, run {run_id}", "",
            "share/   labels and numbers from the analysis of local coding-agent logs. No prompt text, titles, file names",
            "         or paths; checked before it was written. See share/README.txt.",
            f"slack/   {n} file(s): Slack threads with Claude that the participant started, as message text. Not analysed and not"
            if n else "slack/   none: no Slack threads were collected.",
            *(["         covered by the no-text check. " + ("Includes messages written by other people in those threads."
               if s and s["other_people_text_included"] else "Messages written by other people are redacted: the turn is kept, the text and author are not.")] if n else []),
            *([f"         {left} more thread(s) the Slack search found were not read or kept: the skill stops at {s.get('max_threads')} threads."] if left else []), ""]))
    return path


def report(args):
    out = out_dir()
    tag = source_of(out) == "tag"
    cc, pl = load_kit(out, tag=tag)
    if not os.path.exists(pl.TASKS):
        raise SystemExit("report: run `analyze` first")
    if not os.path.exists(done_file(pl)):
        # `estimate` reads the logs again and `analyze` can stop early: the judges' answers in the folder may then
        # belong to an earlier reading of the logs, or cover only part of the tasks
        raise SystemExit("report: the analysis has not finished on the logs as they were last read. Run `analyze` again "
                         "(it only makes the judge calls that are still missing), then `report`.")
    rows = joined(pl)
    table, summary = build_share(cc, pl, rows, out)
    include_slack = not tag and not getattr(args, "no_slack", False)
    write_share_details(table, out, include_slack=include_slack)
    facts = report_facts(pl, rows, tag=False)   # the page opens on the coding-agent logs alone
    write_report(pl, rows, table, out, facts)
    for line in report_page_headlines(facts):   # for whoever runs the skill to read out: the page's own numbers
        print(f"report: headline {line}")
    if has_tag(rows):
        n = sum(1 for r in rows if r["kind"] == "session" and share_bundle.source_of(r["session"]) == "claude_tag")
        print(f"report: headline {n_of(n, 'task')} from Slack threads with Claude are not in these numbers; a switch on the page adds them")
    print(f"report: report   {os.path.join(out, 'report.html')}")
    print(f"report: details  {os.path.join(out, DETAILS + '.html')}")
    print(f"report: share    {os.path.join(out, 'share')}")
    print(f"report: zip      {zip_share(out, summary['run_id'], slack=include_slack)}")
    s = slack_index(out) if include_slack else None
    print("report: slack    " + (f"{s['threads']} thread(s), {s['messages']} message(s) as text" if s else "none collected"))
    print("report: " + closing().replace("\n\n", " "))


def where(args):
    print(out_dir())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("key-save", key_save), ("key-check", key_check), ("key-delete", key_delete), ("estimate", estimate),
                     ("analyze", analyze), ("analyze-step", analyze_step), ("slack-brief", slack_brief), ("slack-collect", slack_collect), ("report", report),
                     ("where", where)):
        p = sub.add_parser(name)
        p.set_defaults(fn=fn)
        if name == "analyze-step":
            p.add_argument("step", help="internal: one pipeline step, started by `analyze`")
        if name == "slack-collect":
            p.add_argument("--me", required=True, help="the participant's Slack user id (U...)")
            p.add_argument("--claude", help="Claude's Slack user id in this workspace: keep only threads it is in")
            p.add_argument("--transcript", help="test only: read this transcript instead of the current session's")
        if name == "report":
            p.add_argument("--no-slack", action="store_true", help="leave Slack files out of the share ZIP")
        if name == "estimate":
            p.add_argument("--resume", action="store_true", help="keep the current results folder instead of starting a new one")
            p.add_argument("--no-codex", action="store_true", help="leave out Codex logs (~/.codex/sessions)")
            p.add_argument("--days", type=int, help="test only: analyse this many days instead of the study window")
            p.add_argument("--source", choices=["local", "tag"], default="local",
                           help="local: this machine's logs (default). tag: Claude Tag sessions fetched in a Slack channel")
            p.add_argument("--pages", help="with --source tag: the folder of fetched list_events pages, one folder per session")
    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
