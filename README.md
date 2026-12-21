# Arcadia handoff study for Codex

You need Codex, Python 3.12 or later, and your study API key: your organisation gives it to you or, if you signed up on your own, you get it from Arcadia Impact on the study website. Arcadia Impact covers the cost.

1. Clone this repository and open the checkout as your Codex workspace. You can ask Codex to clone `https://github.com/ArcadiaImpact/agent-logs-analysis-codex` and give you the local folder path.
2. Start a new Codex session in that workspace and type:

   > Use $analyze-my-logs to run the Arcadia handoff study on my local logs.

3. Setting up takes around 5 minutes. When Codex gives you the `key-save` command, run it in a separate terminal window and paste the key at the hidden prompt. Keep the key out of chat. When it says Saved, return to Codex and type “done”.
4. Codex then shows how long the analysis will take and what it will cost. Your final yes starts it. You don't need to watch it, but keep the machine on and awake, with the Codex window open, until it finishes. While it runs, a page in your browser shows roughly how far it has got and how long is left, and you can ask Codex how it is going.

Run the skill on the machine where your logs are stored, including the remote machine if you ran Codex there over SSH (ideally inside `tmux` or `screen`, so the analysis keeps running if your connection drops). The default intake covers 30 days of local Codex and Claude Code logs.

The private report and share ZIP are saved under `~/ai-log-research-codex/` by default. Inspect the ZIP before sharing it using the study team's instructions.

If your instructions mostly reach your agents some other way than by typing into them (a message board, a chat bridge, an orchestrator or scripts, or another setup), first type `Use $check-my-setup` in a new Codex session in the same workspace. It takes 5 to 10 minutes, costs nothing, and saves a few rules on this machine so that the study counts your messages as yours.

**Optional: clean up.** After uploading (or deciding not to), type `Use $clean-up-my-study-files` in the Codex session where you ran the analysis, or in a new one in the same workspace. The skill shows you a list of the working copies it left in `~/ai-log-research-codex` (the text of your sessions, your prompts, task titles and the judges' answers) and deletes them only after your yes. Your report and the zip stay. Afterwards Codex can no longer go through your results with you task by task, and analysing the same logs again would be a full new run. When you are done with the study you can also delete the cloned repository folder.

[Skill instructions](.agents/skills/analyze-my-logs/SKILL.md) · [Check my setup](.agents/skills/check-my-setup/SKILL.md) · [Clean up my study files](.agents/skills/clean-up-my-study-files/SKILL.md)
