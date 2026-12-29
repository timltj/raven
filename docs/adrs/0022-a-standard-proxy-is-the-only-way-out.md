# A standard proxy is the only way out

Replaces [8](0008-a-url-allowlist-for-each-session.md).

The agent has a shell and reads what strangers write. The `auto` mode of the SDK checks what Claude does, but it is a model too, and can be fooled. So the network follows [Anthropic's guide](https://code.claude.com/docs/en/agent-sdk/secure-deployment): the agent's container has no internet, only the bot and a proxy in a container of its own. The proxy adds the token of Claude, so the agent never has it. It lets through only requests for messages to Claude, and the sites that the owner put on a list in `.env`. If it is down, nothing gets out.

One more thing was needed: a request to Claude can ask Anthropic itself to open an address, and that gets around any list. So a small script in Envoy's own Lua filter refuses such requests.

It is Envoy, one of the proxies that the guide names, and it does both parts with its own filters. LiteLLM is only for the requests to Claude. Squid is made for lists of sites, not for adding a login. We first chose the open internet with only the `auto` mode, and then a firewall that closed the way to the owner's computer. Both left the whole internet open to a planted instruction.

**The price:** Raven searches the web, but it reads a page only if its site is on the list. Each allowed site is also a way out, and so is a web search. The proxy sees the name of a site, not what goes there. The script is code of ours, and an update of the SDK can need a change in it. And Envoy refuses a private address only if it is the first one that a name has, so the owner of an allowed site could lead Claude to something in the network of the host.
