"""How each AI app adds Spotter: the words of Set up (/setup) and of the list at the end of Home. The one place they are.

{address} stands for this server's own MCP address wherever it is said, and app/site.py fills it in. `Backticks` mark what a
person types or a file's name. LAST_CHANGED is the day the steps were last changed, which Set up says at its foot.

name, label    the app, as Set up and as Home name it. early: what to know before opening it.
limit, steps   Set up's short line and its short steps, with the pictures a step shows (PICTURES) or "lines", the lines to paste.
needs, long    Home's longer line and steps, for an app opened there.
tried          how far it was tried with Spotter: "web" (on its website), "yes", "no", or "docs" (its steps are its maker's own).
open, filled   where Set up's button leads, and the link Home gives with the address filled in.
code, tool     lines to paste into a file, and the app's command line: what it is called, what to do before and after, its line."""
from datetime import date

LAST_CHANGED = date(2026, 12, 25)

# name: (what the picture shows, its width and height, and those of the smaller one a phone gets, when it has one)
PICTURES = {
    "claude-menu": ("Claude's chat box. The plus menu is open at Plugins, and \"Add or manage plugins\" is ringed.", (473, 264), None),
    "claude-new": ("Claude's New menu, with New and \"Add custom connector\" ringed.", (235, 278), None),
    "claude-form": ("Claude's form, called Add custom connector. The Server URL box and Continue are ringed.", (698, 418), (450, 55)),
    "chatgpt-side": ("The top of ChatGPT's sidebar, with Plugins ringed.", (340, 245), None),
    "chatgpt-add": ("ChatGPT's Add menu, with \"Add custom MCP server\" ringed.", (360, 200), None),
    "chatgpt-form": ("ChatGPT's form: the name is Spotter, the address is ringed, and Authentication says OAuth.", (589, 320), (373, 320)),
    "chatgpt-tick": ("The end of ChatGPT's form, with the tick box and \"Create as a plugin\" ringed.", (589, 175), None),
    "antigravity-side": ("The top of Antigravity's sidebar, with Plugins ringed.", (259, 170), None),
    "antigravity-tab": ("The top of Antigravity's Plugins page, with Installed ringed beside Marketplace.", (275, 47), None),
    "antigravity-row": ("The 2 ends of the MCP Servers row on that page: its name, and its 2 icons with the left one ringed.", (300, 49), None),
}

SIGN_IN = ("Sign in with Google when it asks. In your first chat your AI gives you a link: tick all 3 boxes there. You're 18 or over and agree to the Terms, "
           "Spotter keeps the health data you log, and shares it with your AI.")

APPS = (
    {"key": "claude", "name": "Claude", "label": "Claude", "tried": "web",
     "link": "https://support.claude.com/en/articles/11175166-getting-started-with-custom-connectors-using-remote-mcp",
     "limit": "Added on a computer, it's on your phone too. Free plans get 1 connector.",
     "steps": (('In a chat: "+", "Plugins", "Add or manage plugins".', "claude-menu"),
               ('Press "New", then "Add custom connector".', "claude-new"),
               ('Paste the address. "Continue", "Add", then sign in.', "claude-form"),
               ('Switch it on under "+", "Plugins", "Connectors".',)),
     "open": ("Open Claude's plugins", "https://claude.ai/plugins"),
     "needs": "Add it on the website or the desktop app, once. Then it works in the phone app too. The free plan has room for "
              "one add-on like this. On Team and Enterprise, an owner adds it.",
     "long": ('In a chat, press "+", then "Plugins", then "Add or manage plugins". There, press "New", then "Add custom connector".',
              'Paste the address, then "Continue". Check the name, then "Add".', SIGN_IN,
              'In a chat, press "+", then "Plugins", then "Connectors", and switch Spotter on, then say hello.'),
     "filled": "https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=Spotter&connectorUrl={address_in_a_link}",
     "tool": {"label": "Claude Code", "before": "Run this once in your terminal.",
              "code": "claude mcp add --transport http --scope user spotter {address}",
              "after": "Then type `/mcp`, pick spotter and sign in.", "link": "https://code.claude.com/docs/en/mcp"}},
    {"key": "chatgpt", "name": "ChatGPT", "label": "ChatGPT", "early": "Work or school plan", "tried": "no",
     "link": "https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt",
     "limit": "On the web, for Business, Enterprise and Edu. Plus has the form too.",
     "steps": (('Open "Plugins".', "chatgpt-side"), ('Press "Add", then "Add custom MCP server".', "chatgpt-add"),
               ("Name it, paste the address.", "chatgpt-form"), ('Tick the box, then "Create as a plugin".', "chatgpt-tick"),
               ("Install it and sign in. Type \"@\" to pick it.",)),
     "open": ("Open ChatGPT's plugins", "https://chatgpt.com/plugins"),
     "needs": "Do this on the website, not in the phone app. OpenAI lists it for Business, Enterprise or Edu plans. We saw the "
              "same form on Plus.",
     "long": ('On the web: "Plugins", then the "Add" button, then "Add custom MCP server".',
              'Enter a name and the address, leave "OAuth" as it is, tick the risk box, then "Create as a plugin".', SIGN_IN,
              "Install it, then type \"@\" in a chat and pick it, then say hello."),
     "tool": {"label": "Codex", "before": "Add this to `~/.codex/config.toml`.",
              "code": '[mcp_servers.spotter]\nurl = "{address}"', "after": "Then sign in with `codex mcp login spotter`.",
              "link": "https://learn.chatgpt.com/docs/extend/mcp?surface=cli"}},
    {"key": "antigravity", "name": "Antigravity", "label": "Antigravity", "early": "Added on a computer", "tried": "no",
     "link": "https://antigravity.google/docs/mcp/",
     "limit": "Added on a computer. 18 or over.",
     "steps": (('Open "Plugins", then "Installed".', "antigravity-side", "antigravity-tab"),
               ('On "MCP Servers", press the left icon to copy a path.', "antigravity-row"),
               ("Open that path in Notepad or TextEdit, paste this, save.", "lines"),
               ('Restart. Press "Authenticate", sign in, paste the code it shows.',)),
     "needs": ("Do this on a computer. You must be 18 or over. Antigravity's phone app, where Google offers it, then works "
               "through that computer while it is on."),
     "long": ("In the desktop app: \"Plugins\", then \"Installed\". On \"MCP Servers\", press the left icon. It copies a file's path.",
              "Open that file, paste the lines below and save.",
              'Restart the app. Press "Authenticate" and sign in with Google. Paste the code it gives you, then "Submit". In '
              "your first chat your AI gives you a link: tick all 3 of Spotter's boxes there.", "Start a new conversation and say hello."),
     "code": '{"mcpServers": {"spotter": {\n  "serverUrl": "{address}"\n}}}',
     "tool": {"label": "Antigravity CLI", "before": "Run this once. It is added for all your projects.",
              "code": "agy mcp add --type http spotter {address}",
              "after": "Then type `/mcp`, pick spotter, marked Auth Needed, and choose Authenticate. Sign in in the browser, then "
                       "paste the code it gives you into the terminal.", "link": "https://antigravity.google/docs/mcp/"}},
    {"key": "grok", "name": "Grok", "label": "Grok", "tried": "no", "link": "https://docs.x.ai/grok/connectors",
     "steps": (("Open grok.com/connectors.",), ('Press "New Connector", then "Custom".',), ("Enter the address and sign in.",)),
     "long": ('At grok.com/connectors: "New Connector", then "Custom".', "Enter the address and sign in.")},
    {"key": "mistral", "name": "Mistral", "label": "Mistral", "tried": "yes",
     "link": "https://docs.mistral.ai/vibe/work/web/connectors/mcp-connectors",
     "limit": "On Free, Pro and Student plans, the account owner adds it.",
     "steps": (('Open Work, then Connectors. Press "+ Add Connector".',), ('Pick the "Custom MCP Connector" tab.',),
               ('Enter a name with no spaces, such as spotter, and the address. Press "Connect".',), ("Sign in and approve.",)),
     "needs": "On Free, Pro and Student plans, the account owner adds it.",
     "long": ('In Work: Connectors, then "+ Add Connector", then the "Custom MCP Connector" tab.',
              'Enter a name with no spaces, such as spotter, and the address, then "Connect".', "Sign in and approve.")},
    {"key": "perplexity", "name": "Perplexity", "label": "Perplexity", "tried": "no",
     "link": "https://www.perplexity.ai/help-center/en/articles/13915507-adding-custom-remote-connectors",
     "limit": "In an organization, an admin must let members add connectors.",
     "steps": (('Open Plugins in the sidebar. Press "Add custom", "Add MCP connector", then "Remote".',),
               ("Enter a name and the address.",), ("Under Advanced, set Authentication to OAuth and Transport to Streamable HTTP.",),
               ("Tick the box, press \"Add\", then Spotter's card to sign in.",)),
     "needs": "In an organization, an admin must let members add connectors.",
     "long": ('Plugins in the sidebar, then "Add custom", then "Add MCP connector", then "Remote".', "Enter a name and the address.",
              "Under Advanced, set Authentication to OAuth and Transport to Streamable HTTP.",
              'Tick the box, then "Add", then press the card to sign in.')},
    {"key": "vscode", "name": "VS Code", "label": "VS Code", "tried": "no",
     "link": "https://code.visualstudio.com/docs/agent-customization/mcp-servers", "limit": "With GitHub Copilot.",
     "steps": (('In the Command Palette, run "MCP: Add Server". Choose HTTP and enter the address.',),
               ("Or add these lines to .vscode/mcp.json or your user mcp.json.",)),
     "long": ('Run "MCP: Add Server", choose HTTP, and enter the address.',
              "Or add the lines below to `.vscode/mcp.json` or your user `mcp.json`."),
     "code": '{\n  "servers": {\n    "spotter": {\n      "type": "http",\n      "url": "{address}"\n    }\n  }\n}'},
    {"key": "cursor", "name": "Cursor", "label": "Cursor", "tried": "no", "link": "https://cursor.com/docs/mcp",
     "steps": (("Add these lines to ~/.cursor/mcp.json.",), ("Sign in when Cursor asks.",)),
     "long": ("Add the lines below to `~/.cursor/mcp.json`, then sign in.",),
     "code": '{\n  "mcpServers": {\n    "spotter": {\n      "url": "{address}"\n    }\n  }\n}'},
    {"key": "zed", "name": "Zed", "label": "Zed", "tried": "docs", "link": "https://zed.dev/docs/ai/mcp",
     "steps": (("Add these lines to Zed's settings file.",), ("Sign in when Zed asks.",)),
     "long": ("Add the lines below to its settings file.", "With no Authorization header, Zed asks you to sign in."),
     "code": '{\n  "context_servers": {\n    "spotter": {\n      "url": "{address}"\n    }\n  }\n}'},
    {"key": "other", "name": "Other apps", "label": "Any other app", "steps": (),
     "long": ("Look for a place to add a custom connector. The app must support sign-in.", "Enter a name and the address, then sign in."),
     "after": "Microsoft Copilot, the consumer app, cannot add Spotter today.",
     "tool": {"label": "mcp-remote", "before": "Give it this command.", "code": "npx mcp-remote {address}", "after": "",
              "link": "https://www.npmjs.com/package/mcp-remote"}},
)

# One line for each command line, from each tool's own help: (key, what it is for, the line).
LINES = (("claude", "Claude, on all your devices", "claude mcp add --web spotter {address}"),
         ("codex", "Codex and the ChatGPT desktop app", "codex mcp add spotter --url {address}"),
         ("antigravity", "Antigravity", "agy mcp add spotter {address}"))
