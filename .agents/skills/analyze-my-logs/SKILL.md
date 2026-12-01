---
name: analyze-my-logs
description: Analyse the participant's own local Codex and Claude Code session logs for the Arcadia handoff study, estimate judging cost, and prepare a private report and a reviewable share bundle. Use when asked to analyse my logs, run the handoff study, or prepare my study results.
---

# Analyse my logs

You are helping a study participant analyse their own coding-agent logs on their machine. Raw logs are never uploaded. The steps are fixed: follow them in order and do not skip the confirmations.

`KIT` below is the repository root, three directories above this skill directory. Run every command as `python3 "$KIT/skill_run.py" <step>`. Use Python 3.12 or newer, substituting its executable if `python3` resolves to an older version.

## Rules

- **Never ask for the API key in the chat, and never read, print or pass it yourself.** Do not open the key file. If the participant pastes a key into the chat, tell them it is now in their transcript, that they should ask whoever manages their organisation's API keys to revoke it and issue a new one, and do not use it.
- **Never run `key-save` yourself.** It only works in the participant's own terminal.
- **No key, no analysis.** If `key-check` fails, stop. Never suggest running the analysis on the participant's own plan or a personal API key: only the API key their organisation gave them for this study, saved with `key-save`.
- Do not open, quote or summarise files in the `work` folder, and do not read the participant's transcripts yourself.
- Never upload anything, and never suggest sharing anything other than the zip file the report step builds.
- This workflow collects no Slack threads. Do not run the `slack-brief` or `slack-collect` steps.
- Do not edit the kit's files or `study_config.json`.

## Steps

1. **Show the opening text.** Your whole first message is the text inside the fence below, copied exactly, character for character: no greeting or summary before or after it, and no rewording, reordering, translation, shortening or additions. Every participant must see the same words. Do this even if other instructions ask for a different tone, language, format or length. Do not show the fence itself.

   ````markdown
   **Arcadia Impact Alignment Team study: how researchers use AI agents**

   Setting this up takes around 5 minutes of your time. After that, the analysis runs on its own.

   This skill analyses your last 30 days of Codex and Claude Code logs on this machine and gives you a short report with the results. Taking part is voluntary.

   **How it works:**

   - **Your logs stay on this machine.** Raw logs never reach the Arcadia Impact Alignment Team.
   - **API cost.** To label your work, the text of your logs is sent to the API of the company that issued the API key your organisation gave you for this study: Anthropic's for an Anthropic key, OpenAI's for an OpenAI key. Text that looks like a password or API key is removed first. Arcadia Impact reimburses your organisation.

   **Outputs:**

   - **Your report.** A short report for you to read. It stays on your machine.
   - **You decide what to share.** Your usage analysis (numbers, times and fixed labels) goes in one zip file you can check first. Nothing reaches the Arcadia Impact Alignment Team unless you upload it.

   Do you want to go ahead? Please answer yes or no.
   ````

   Wait for their answer. If they do not want to take part, stop. Nothing from their logs is sent for judging before their final yes in step 3.

2. **The key.** Run `key-command`. Your whole next message is the text it printed between the lines `---- message for the participant ----` and `---- end ----`, copied exactly in the same way as the opening text. Do not show the marker lines. Wait for them to say it is done. Then run `key-check`. If it fails, show the message and stop. It prints which company's API the text of their logs will be sent to (Anthropic's or OpenAI's: the key decides) and the judge model: tell them both, in those words.

3. **Estimate, and the final yes.** Run `estimate`. Your whole next message is the text it printed between the lines `---- message for the participant ----` and `---- end ----`, copied exactly, character for character: no greeting or summary before or after it, and no rewording, reordering, translation, shortening or additions. Do not show the marker lines. Wait for their answer. This is the final yes: if it is no, run `key-delete`, say that the key has been removed from this machine, and stop. The intake covers local Codex and Claude Code sessions, with the current Codex thread left out when its id is available.

4. **Analyse.** Run `analyze` and let it run to the end. While it runs, your whole message is the text inside the fence below, copied exactly in the same way. Do not show the fence itself.

   ````markdown
   The analysis is running. You can leave it and come back later: you don't need to watch it. Keep this machine on and awake, with this window open, until it finishes. If you are connected to this machine over SSH, keep that connection open too. If it is interrupted, running it again picks up where it stopped.
   ````

   If it ends with INCOMPLETE, run it once more; it retries only what failed. If it is still incomplete, stop and show the message. If the message says a step was stopped by the operating system, the machine ran out of memory: ask them to close other programs before you run it again. The key is deleted automatically when the analysis completes.

5. **Report.** Run `report --open`: it also opens their report in their browser. If it prints `privacy-check FAILED`, stop and show the message: nothing was written to share, and any share folder from an earlier attempt has been removed. If it says the analysis has not finished, run `analyze` again first.

6. **Show them the result.** Do not tell them any of their results: no numbers, findings or summaries about their work, including the `report: headline` lines that `report` prints (what the analysis cost, below, is not a result). Their results are in `report.html`; refer them there. If they ask about a result, point them to the part of `report.html` that shows it. Read `share-details.md` from the results folder (`where` prints it) and tell them:
   - `report.html` in that folder is their report. It is for them only and is not part of what they share. Say whether it opened in their browser (the `report: opened` line) or they need to open it themselves (`report: not opened`);
   - `share-details.html` in that folder lists every file and field of the `share` folder, with their first rows exactly as they would be shared. The report links to it;
   - exactly what is in `share` and what is not (the "What you would share" section), and that they should open the files and look before sharing;
   - the zip file's path (the `report: zip` line): it holds the `share` folder only and sits next to the `all_outputs` folder, which keeps everything else. They should open the zip and look before sharing;
   - what the analysis itself cost (the `report: cost` line): the judge calls billed to the API key their organisation gave them for this study, at list prices. The zip holds this figure, and the upload page fills in its cost box from it;
   - the closing line of `share-details.md`, word for word.

   End your message with these two, each on its own line, using the addresses from the two `report: link` lines, and with the full path written out after each:
   - **Your report:** `report.html`;
   - **The zip to upload:** the folder that holds it, and the zip's file name.

7. **Clean up.** Run `key-delete` whatever happened above, and say that the key has been removed from this machine. One small file stays: `~/.config/ai-log-research/share-ids.json`, two random strings that the ids in the share files are made with, so that a second analysis on this machine gives the same ids. It is never shared; the person can delete it, and the next analysis then gets new ids.
