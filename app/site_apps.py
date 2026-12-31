"""How each AI app adds Spotter: the words of Set up (/setup). The one place they are.

{address} stands for this server's own MCP address wherever it is said, and app/site.py fills it in. A web address inside a
step is drawn as a link to it (site.linked). LAST_CHECKED is the day every step was last read against its app's own guide,
which Set up says at its foot: move it each time that is done.

key, name      the app: its place on the page (/setup#claude) and its name.
steps          its steps, each with the pictures it shows (PICTURES). An app with none stands with the others of its kind, and
               its maker's guide has the steps.
after          what to know once it is added.
guide          its maker's own page: (what the link says, its address)."""
from datetime import date

LAST_CHECKED = date(2026, 12, 29)

# name: (what the picture shows, its width and height, and those of the smaller one a phone gets, when it has one)
PICTURES = {
    "claude-new": ("Claude's New menu, with New and \"Add custom connector\" ringed.", (235, 278), None),
    "claude-form": ("Claude's form, called Add custom connector. The Server URL box and Continue are ringed.", (698, 418), (450, 55)),
    "chatgpt-side": ("The top of ChatGPT's sidebar, with Plugins ringed.", (340, 245), None),
    "chatgpt-add": ("ChatGPT's Add menu, with \"Add custom MCP server\" ringed.", (360, 200), None),
    "chatgpt-form": ("ChatGPT's form: the name is Spotter, the address is ringed, and Authentication says OAuth.", (589, 320), (373, 320)),
    "chatgpt-tick": ("The end of ChatGPT's form, with the tick box and \"Create as a plugin\" ringed.", (589, 175), None),
    "antigravity-side": ("The top of Antigravity's sidebar, with Plugins ringed.", (259, 170), None),
    "antigravity-tab": ("The top of Antigravity's Plugins page, with Installed ringed beside Marketplace.", (275, 47), None),
}

APPS = (
    {"key": "claude", "name": "Claude",
     "steps": (("Open claude.ai/customize/connectors on a computer.",),
               ('Press "Add", then "Add custom connector". Some screens say "New".', "claude-new"),
               ('Paste the address and press "Continue", then "Add".', "claude-form"),
               ('Press "Connect" if you see it, and sign in.',),
               ('In a chat, press "+", then "Connectors", and switch Spotter on. Some screens say "Plugins" first.',)),
     "after": "After that it works in the phone app too.",
     "guide": ("Claude's guide",
               "https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp")},
    {"key": "chatgpt", "name": "ChatGPT",
     "steps": (('Open ChatGPT in your browser and go to "Plugins".', "chatgpt-side"),
               ('Press the plus button, then "Add custom MCP server".', "chatgpt-add"),
               ('Enter a name and paste the address. Leave the sign-in on "OAuth", which means you sign in with Google.', "chatgpt-form"),
               ('Tick "I understand and want to continue", then press "Create as a plugin".', "chatgpt-tick"),
               ('Press "Install" and sign in with Google.',),
               ('In a chat, type "@" and pick Spotter.',)),
     "after": "ChatGPT's Free and Go plans do not allow this. At work or school, an admin may have to add it or allow it first.",
     "guide": ("ChatGPT's guide", "https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt")},
    {"key": "gemini", "name": "Gemini",
     "steps": (('On gemini.google.com, open Settings, then "Connected Apps". If you cannot see it, open "Personal Intelligence" first.',),
               ('Under "Custom apps", add a new one and paste the address.',),
               ('Press "Next" and follow the steps.',)),
     "after": "Google offers this only in the US, if you are 18 or over. After that it works in the phone app too.",
     "guide": ("Gemini's guide", "https://support.google.com/gemini/answer/17209137")},
    {"key": "antigravity", "name": "Antigravity",
     "steps": (('In the desktop app, open "Plugins", then "Installed".', "antigravity-side", "antigravity-tab"),
               ('Press "+" next to "MCP Servers", then "+ Custom".',),
               ('Paste the address, press "Continue", then "Add".',),
               ('Press "Authenticate" and sign in. The browser shows a code. Copy it and paste it into Antigravity.',)),
     "after": 'No "MCP Servers" there? In Settings, General, set "Interface Layout" to "Software Engineering".',
     "guide": ("Antigravity's guide, and the way through a file", "https://antigravity.google/docs/mcp/")},
    {"key": "grok", "name": "Grok",
     "steps": (("Open grok.com/connectors.",), ('Press "New Connector", then "Custom".',), ("Paste the address and sign in.",)),
     "guide": ("Grok's guide", "https://docs.grok.com/grok/connectors")},
    {"key": "mistral", "name": "Mistral",
     "guide": ("Mistral's guide", "https://docs.mistral.ai/vibe/work/web/connectors/mcp-connectors")},
    {"key": "perplexity", "name": "Perplexity",
     "guide": ("Perplexity's guide", "https://www.perplexity.ai/help-center/en/articles/13915507-adding-custom-remote-connectors")},
    {"key": "vscode", "name": "VS Code",
     "guide": ("VS Code's guide", "https://code.visualstudio.com/docs/agent-customization/mcp-servers")},
    {"key": "cursor", "name": "Grok Build (was Cursor)",
     "guide": ("Grok Build (was Cursor) guide", "https://docs.grok.com/build/agents-window/mcp")},
    {"key": "zed", "name": "Zed",
     "guide": ("Zed's guide", "https://zed.dev/docs/ai/mcp")},
)

# One line for each command line, from each tool's own help: (key, the tool, the line).
LINES = (("claude-code", "Claude Code", "claude mcp add --transport http --scope user spotter {address}"),
         ("codex", "Codex", "codex mcp add spotter --url {address}"),
         ("agy", "Antigravity", "agy mcp add spotter {address}"))
