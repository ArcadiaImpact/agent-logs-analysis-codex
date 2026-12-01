---
name: analyze-my-logs
description: Analyse the participant's own local Codex and Claude Code session logs for the Arcadia handoff study, estimate judging cost, and prepare a private report and a reviewable share bundle. Use when asked to analyse my logs, run the handoff study, or prepare my study results.
---

# Analyse my logs

The kit is at the repository root, three directories above this skill directory. Run commands as `python3 "<kit>/skill_run.py" <command>`. Use Python 3.12 or newer, substituting its executable if `python3` resolves to an older version. The workflow uses the local Python driver and the study's existing Anthropic API judges.

1. Explain the 30-day local log collection and ask consent to proceed. The driver sends transcript excerpts to Anthropic for judging after scrubbing strings that resemble credentials. Judging is billed to the API key their organisation gave them for this study, and Arcadia Impact reimburses their organisation. The private report stays on the machine. The share ZIP contains fixed labels, counts and timings for inspection before the participant chooses whether to share it.
2. Give the participant the full command path for `key-save` to run in their own terminal. It prompts for the API key their organisation gave them for this study, with hidden input. Keep credentials out of chat and tool output. After they confirm it is saved, run `key-check`. Stop if it fails. This check makes a small test API call.
3. Run `estimate` and report the log window, session and turn counts, estimated cost range and time. Ask for confirmation before `analyze` sends transcript excerpts. The default intake covers both local Codex and Claude Code sessions, with the current Codex thread excluded when its ID is available.
4. Run `analyze` and monitor it through completion. If it reports incomplete judging, retry once using its cached results. If the retry fails, surface the failure and stop before reporting.
5. Run `report --no-slack`. If the privacy check fails, stop and surface the error. Use the printed headline metrics and paths to point the participant to their private `report.html`, the `share-details.html` field guide and the `share-*.zip` file. Ask them to inspect the ZIP before sharing it themselves using the study team's upload instructions.
6. Run `key-delete` when finished or if the participant stops after saving the key. A successful `analyze` already deletes it, so cleanup can safely be repeated.

Use driver output and the generated share details for summaries. Keep raw transcripts, the private report contents and the `work` directory out of the conversation. This workflow performs no Slack collection or uploads.
