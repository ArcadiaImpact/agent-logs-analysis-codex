# Arcadia handoff study for Codex

You need Codex, Python 3.12 or later, and the API key your organisation gave you for this study (an Anthropic or an OpenAI key; Arcadia Impact reimburses your organisation).

1. Clone this repository and open the checkout as your Codex workspace. You can ask Codex to clone `https://github.com/ArcadiaImpact/agent-logs-analysis-codex` and give you the local folder path.
2. Start a new Codex session in that workspace and type:

   > Use $analyze-my-logs to run the Arcadia handoff study on my local logs.

3. Answer yes to go ahead. When Codex gives you the `key-save` command, run it in your own terminal and enter the key at the hidden prompt. Keep the key out of chat. Return to Codex and say “done”.
4. Review the session count, estimated cost and runtime. Confirm when ready: the text of your logs, with anything that looks like a password or API key removed, is then sent for judging to the company that issued your key. Keep the machine awake until the analysis finishes.

Run the skill on the machine where your logs are stored, including the remote machine if you ran Codex there over SSH. The default intake covers 30 days of local Codex and Claude Code logs.

The private report and share ZIP are saved under `~/ai-log-research-codex/` by default. Inspect the ZIP before sharing it using the study team's instructions.

To get a newer version of the skill later, run `git pull` in this folder before you start.

[Skill instructions](.agents/skills/analyze-my-logs/SKILL.md)
