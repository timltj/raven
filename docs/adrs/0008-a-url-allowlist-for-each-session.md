# A URL allowlist for each session

> **Replaced on 28 December 2026** by [a standard proxy](0022-a-standard-proxy-is-the-only-way-out.md) with an allowlist of whole sites, which the owner writes.

An address can carry private words out: a page at `example.com/?q=…` gets whatever stands behind the question mark. So each session of the Assistant had an allowlist of whole URLs: those that the owner typed, those that a search found, and links from a chat to which the owner said yes. The program compared the whole URL, and Claude couldn't make up or extend one.

We didn't allow whole sites, because even a good site can show its visitors' addresses to others. And no link of a stranger opened without a tap: the site sees each visit, so a stranger could make the bot visit any page by sending a link.

**The price:** Claude couldn't follow a link on a page, or a short link to another site. A link with a private detail in it, such as a long number, needed a way of its own.
