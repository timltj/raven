"""The names of the tools that both programs must know: the agent gives them to Claude, and the bot finds them in a trace."""

SERVER = "raven"  # Of our own tools.
CARD, GET_FILE = f"mcp__{SERVER}__card", f"mcp__{SERVER}__get_file"
GET_STICKERS, SHOW_STICKERS = f"mcp__{SERVER}__get_stickers", f"mcp__{SERVER}__show_stickers"
FIND_STICKERS = f"mcp__{SERVER}__find_stickers"
READ, GREP, ASKS = "Read", "Grep", "AskUserQuestion"
# These give nothing of a chat or a file: what is on the web, what the app says about a card or a sticker, and what the owner answers.
READS_NO_CHAT = frozenset(
    {
        "WebFetch",
        "WebSearch",
        "web_fetch",
        "web_search",
        "ToolSearch",
        CARD,
        ASKS,
        GET_STICKERS,
        SHOW_STICKERS,
        FIND_STICKERS,
    }
)
