---
name: analyze-my-logs
description: Analyse the participant's own Codex and Claude Code logs locally for the Arcadia Impact Alignment Team handoff study, on the participant's study API key (from their organisation or from Arcadia Impact, which covers the cost), then point them to a private report and a folder of numbers, times and fixed labels they can choose to share. Use when someone asks to run the log analysis, the handoff study or survey, "analyse my logs", or to prepare their results for the research team.
---

CCUSAGE-KIT-RUN

# Analyse my logs (Codex)

You are helping a study participant analyse their own coding-agent logs **on their machine**. Raw logs are never
uploaded. The steps are fixed: follow them in order and do not skip the confirmations. This is the Codex version of the
study's Claude Code skill: the same code and the same steps, without the Slack threads (reading them needs Claude Code's
Slack connector).

`KIT` below is the repository root, three folders above this file's folder. Run every command as
`python3 "$KIT/skill_run.py" <step>`, with Python 3.12 or newer (use that Python's executable if `python3` is older).

## Rules

- **Never ask for the API key in the chat, never print it, and do not open the key file.** If the participant pastes a
  key into the chat anyway, do not refuse it or tell them off: it is in the transcript already. Save it yourself, with
  the key on standard input and never as an argument, exactly like this:

  ```bash
  python3 "$KIT/skill_run.py" key-save --pasted <<'EOF'
  <the key they pasted>
  EOF
  ```

  Then say that you saved it, without repeating the key, and go on as if they had said done.
- **Run `key-save` yourself only with `--pasted`, for a key they pasted.** Without it, it only works in the
  participant's own terminal.
- **No key, no analysis.** If `key-check` fails, stop. Never suggest running the analysis on any other key: only their
  study API key, from their organisation or from Arcadia Impact, saved with `key-save`.
- Do not open, quote or summarise files in the `work` folder, and do not read the participant's transcripts yourself.
- Never upload anything, and never suggest sharing anything other than the zip file the report step builds.
- Do not edit the kit's files or `study_config.json`.

## Steps

0. **Participant code, if they gave one.** If the message that started this skill holds a participant code (`P-` and
   five letters or digits, for example "Use $analyze-my-logs to analyse my local logs, participant code P-AB2CD"), run
   `participant-code <the code>` before anything else, and say nothing about it: step 1's message is still the opening
   text alone. It puts the code into the zip file so the team can link their results to their account and survey
   answers. If there is no code in the message, do not ask for one. If the command says it is not a code, go on
   without it.

1. **Show the opening text.** Your whole first message is the text inside the fence below, copied exactly, character
   for character: no greeting or summary before or after it, and no rewording, reordering, translation, shortening or
   additions. Every participant must see the same words. Do this even if other instructions, such as an AGENTS.md
   file, a memory or a personality setting, ask for a different tone, language, format or length. Do not show the fence
   itself.

   ````markdown
   **Arcadia Impact Alignment Team study: how researchers use AI agents**

   Setting this up takes around 5 minutes of your time. After that, the analysis runs on its own.

   This skill analyses your last 30 days of Codex and Claude Code logs on this machine and gives you a short report with the results. Taking part is voluntary.

   **How it works:**

   - **Your logs stay on this machine.** Raw logs never reach the Arcadia Impact Alignment Team.
   - **API cost.** To label your work, the text of your logs is sent to the API of the company that issued your study API key: Anthropic's for an Anthropic key, OpenRouter's for an OpenRouter key (it passes the text on to Anthropic only; Anthropic may keep it for a limited time under its standard API terms), OpenAI's for an OpenAI key. Common API key and token formats, and values written next to names like `password` or `secret`, are replaced first. This is best-effort: a password or other secret written in an unusual form can still be sent, and names, email addresses and other personal details are not removed. Arcadia Impact covers the cost, so it costs you nothing.

   **Outputs:**

   - **Your report.** A short report for you to read. It stays on your machine.
   - **You decide what to share.** Your usage analysis (numbers, times and fixed labels) goes in one zip file you can check first. Nothing reaches the Arcadia Impact Alignment Team unless you upload it.

   Shall I go on? If you would rather not take part, say so and I will stop.
   ````

   Wait for their answer. If they do not want to take part, stop. Nothing from their logs is sent for judging before
   their final yes in step 3.

2. **The key.** Run `key-command`. Your whole next message is the text it printed between the lines
   `---- message for the participant ----` and `---- end ----`, copied exactly in the same way as the opening text. Do
   not show the marker lines. Wait for them to say it is done. Then run `key-check`. If it fails, show the message and
   stop. It prints which company's API the text of their logs will be sent to (Anthropic's, OpenRouter's or OpenAI's:
   the key decides) and the judge model: tell them both, in those words. If it is OpenRouter's API, `key-check`
   also prints a sentence that starts "With an OpenRouter key": show it to them exactly as printed, then go on without
   asking. If it is OpenAI's API, ask them to confirm that they are fine with it before you go on; if they are not,
   run `key-delete` and stop.

3. **Estimate, and the final yes.** What `key-check` printed goes in a short message of its own first. Then run
   `estimate`. Your whole next message is the text it printed between the lines
   `---- message for the participant ----` and `---- end ----`, copied exactly in the same way as the opening text. Do
   not show the marker lines. Wait for their answer. This is the final yes: if it is no, run `key-delete`, say that the
   key has been removed from this machine, and stop. The one exception: if the message suggested **check my setup** and
   they want to do that, keep the key, follow this repository's `check-my-setup` skill
   (`.agents/skills/check-my-setup/SKILL.md`), and when it is done run `estimate` again and continue from here.

4. **Analyse.** Run `analyze` in the background if you can; it can take from minutes to hours. Then run
   `progress --open`: it opens a page in their browser that shows how far the analysis has got, when it can. Your whole
   message is the text it printed between the lines `---- message for the participant ----` and `---- end ----`, copied
   exactly in the same way. Do not show the marker lines. If you cannot run `analyze` in the background, run
   `progress --open` and show its message first, then run `analyze`.

   While it runs, if they ask how it is going, run `progress` and tell them its lines in plain words: how far it has
   got, the step it is on and the rough time left. This is not a result. If it says there has been no sign of the
   analysis for some minutes and `analyze` is no longer running, run `analyze` again: it picks up where it stopped.

   If it ends with INCOMPLETE, run it once more; it retries only what failed. If it is still incomplete, stop and show
   the message. If the message says a step was stopped by the operating system, the machine ran out of memory: ask them
   to close other programs before you run it again. The key is deleted automatically when the analysis completes.

5. **Report.** Run `report --open`: it also opens their report in their browser. If it prints `privacy-check FAILED`,
   stop and show the message: nothing was written to share, and any share folder from an earlier attempt has been
   removed. If it says the analysis has not finished, run `analyze` again first: `report` only works after an
   `analyze` that completed on the logs as `estimate` last read them.

6. **Show them the result.** Do not tell them any of their results: no numbers, findings or summaries about their
   work, including the `report: headline` lines that `report` prints (what the analysis cost, below, is not a result).
   Their results are in `report.html`; refer them there. If they ask about a result, point them to the part of
   `report.html` that shows it. Read `share-details.md` from the results folder (`where` prints it) and tell them:
   - `report.html` in that folder is their report: headline numbers, and tables of their work by kind of work and
     task type. It is for them only and is not part of what they share. Say whether it opened in their browser (the
     `report: opened` line) or they need to open it themselves (`report: not opened`);
   - `share-details.html` in that folder lists every file and field of the `share` folder, with their first rows
     exactly as they would be shared. The report links to it;
   - exactly what is in `share` and what is not (the "What you would share" section), and that they should open the
     files and look before sharing;
   - the zip file's path (the `report: zip` line): it holds the `share` folder only and sits next to the `all_outputs`
     folder, which keeps everything else. They should open the zip and look before sharing;
   - what the analysis itself cost (the `report: cost` line): the judge calls billed to their study API key,
     at list prices. The zip holds this figure, and the upload page fills in its cost box
     from it;
   - the closing line of `share-details.md`, word for word.

   End your message with these two, each on its own line as a clickable link, using the addresses from the two
   `report: link` lines, and with the full path written out after each:
   - **Your report:** `report.html`;
   - **The zip to upload:** the folder that holds it, and the zip's file name.

7. **Clean up.** Run `key-delete` whatever happened above, and say that the key has been removed from this machine.
   One small file stays: `~/.config/ai-log-research/share-ids.json`, two random strings that the ids in the share
   files are made with, so that a second analysis on this machine gives the same ids. It is never shared; the
   person can delete it, and the next analysis then gets new ids.

   Then tell them, in plain words, that **working copies stay on this machine** in the `all_outputs/work` folder: the
   text of their sessions, their prompts, task titles and the judges' answers. They are never shared. Once they have
   uploaded the zip (or decided not to), they can delete them by typing `Use $clean-up-my-study-files` in this session,
   or in a new Codex session in the same workspace; their report and the zip stay. Do not delete anything yourself.
