# Drafts see the attachments of their chat

At first, drafts knew only text. A photo was only the word "[photo]", and the reply to "look at this!!" was a guess, or a question to the owner.

Now the latest five attachments since the owner last wrote are opened as they arrive, and go into the prompt of the [side session](0023-a-persons-message-gets-a-side-session.md) that writes the draft. This gives a stranger another way to say something to Claude, but no way to do more: an order in a photo is like an order in a text.

An attachment could also keep a card away. So if the session fails with them, it runs once more without, and the card says so.

The conversation asks for a file when it needs one. A draft gets them at once, because a second run for each photo would cost more time than a download.

**The price:** in one measurement on 27 December 2026, a reply to a message with a photo cost $0.015, and the same without it $0.005, at list prices with Claude Sonnet 5.6. It took 4.0 seconds and not 2.5. An attachment goes to Claude as it is, so a phone number or a surname in a photo isn't removed.
