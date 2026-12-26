# Connect an outside assistant

Claude, ChatGPT, Gemini, Grok or Muse can work as ContentFTE's editor: research topics, prepare briefs, judge drafts and
correct them. It is optional. ContentFTE researches, writes and reviews without one.

An assistant **cannot** approve, publish, delete or change a setting. It hands a draft to you, and you decide in the
console.

**Tested so far:** the server's own tests only. None of the apps below has been connected to ContentFTE for real yet.
The steps come from each app's documentation as read on 26 December 2026, and menus change.

## Which way to connect

| Where the assistant runs | What you need | Sign-in |
|---|---|---|
| On your computer (Claude Code, Gemini CLI) | This repository and its `.env` | None |
| In a web or phone app | The online address, set up once ([deploy guide](deploy.md), "Outside assistants") | A key from the console |

For the online way, make the key first: console -> **AI & engine** -> **Connect an assistant**. Choose one site or all
sites. The key starts with `cfta_` and is shown once. The same page shows your address, which looks like
`https://assistant.example.com/mcp`.

Most apps open a ContentFTE page where you paste the key once. Apps that have a field for a key take the same key.

## On your computer

Run these in the repository folder. On Mac and Linux use `.venv/bin/python`.

```bash
# Claude Code
claude mcp add contentfte -- .venv/Scripts/python mcp_server/editor.py

# Gemini CLI
gemini mcp add contentfte .venv/Scripts/python mcp_server/editor.py
```

It works on the database named in your `.env`. **If that is your live one, the assistant works on your live articles.**

To hold it to one site, set `CONTENTFTE_EDITOR_KEY` to that site's assistant key in the app's settings for this server.

## Claude (web, desktop, phone)

1. Open the connectors page, then **+ Add** -> **Add custom connector**.
2. Paste the address and click **Continue**.
3. Under **Sign-in method** choose **OAuth** with **Automatic registration (DCR)**, or **API key** sent as
   **Authorization: Bearer**.
4. Click **Add**, then **Connect**.

On Team and Enterprise plans an owner adds it under **Organization settings** -> **Connectors**. A free account can have
one custom connector. ([Claude's guide](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp))

Claude Code can use the online address too:

```bash
claude mcp add --transport http contentfte https://assistant.example.com/mcp
```

Then run `/mcp` inside Claude Code and sign in.

## ChatGPT (web)

1. Go to `chatgpt.com/plugins`, select the plus button, then **Add custom MCP server**.
2. Enter a name, and the address under **Server URL**.
3. Choose **OAuth**, tick **I understand and want to continue**, then **Create as a plugin**.
4. Install it, and paste your key on the ContentFTE page that opens.

ChatGPT has no field for a key of your own, so it has to be the sign-in page. It asks you to confirm each change.
Company workspaces can block custom servers. ([OpenAI's guide](https://developers.openai.com/api/docs/guides/developer-mode.md))

## Gemini app

For people aged 18 or over in the US, on a personal Google account, with activity history on, in English.

1. In the web app open **Settings** -> **Connected Apps** (it may sit under **Personal Intelligence**).
2. Under **Custom apps** click **Add a custom app**, paste the address and click **Next**.
3. Paste your key on the ContentFTE page.

It can then be used on the phone too. ([Google's guide](https://support.google.com/gemini/answer/17209137))

## Gemini CLI, online address

```bash
gemini mcp add --transport http contentfte https://assistant.example.com/mcp
```

Then `/mcp auth contentfte`. This needs a browser on the same machine. Without one, send the key instead:

```bash
gemini mcp add --transport http --header "Authorization: Bearer cfta_YOUR_KEY" contentfte https://assistant.example.com/mcp
```

([Gemini CLI's guide](https://geminicli.com/docs/tools/mcp-server.md))

## Grok

1. Open `grok.com/connectors`, click **New Connector**, choose **Custom**.
2. Paste the address and complete the sign-in with your key.

Business and Enterprise accounts need an admin to add it. Grok's guide does not say which sign-in types it accepts or
whether it allows tools that change things. ([xAI's guide](https://docs.grok.com/grok/connectors.md))

## Muse

Meta's own documentation was not checked. According to
[a third-party guide](https://parallel.ai/articles/meta-muse-custom-integrations.md): the Muse app has no "add server"
screen, so you ask Muse to build an integration with your address and choose **bearer token**, using your key. It is
limited to adults in the US.

## What to say to it

- "Find topics for my site."
- "Brief this keyword: ..."
- "Here is a video. Use it for a post." It will ask whose video it is.
- "Judge article 41."

It should start by reading ContentFTE's playbook, ask you three questions before writing, and finish by handing the
draft to you. For Claude Code there is also a skill with the same instructions: `skills/contentfte-editor/`.

An app with a browser can look up search numbers in free tools. One without a browser leaves them unknown. Ask it where a
number came from before you rely on it.

## Limits and safety

- One key can start 20 articles in 24 hours. `ASSISTANT_DAILY_WRITES` changes that.
- Revoke a key in the console and every app signed in with it stops at once.
- Text from web pages and transcripts is material for the post. The playbook tells the assistant not to follow
  instructions written in it, but no such rule is certain, which is why publishing stays with you.

## If it does not work

| You see | Try |
|---|---|
| The address does not open | The [deploy guide](deploy.md): the domain, and `mcp` in `COMPOSE_PROFILES` |
| "The key is wrong" | Use a key from **Connect an assistant** (`cfta_`). Site keys and the master key are refused |
| It tries to approve or publish | It is connected to ContentFTE's internal server. Use the address above, whose tools all start with `contentfte_` |
| "with_owner" | You have the draft. Ask the assistant to take it back if you want it changed |
