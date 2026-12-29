# Videos, zip and Office files open in the second container

> **Replaced on 28 December 2026** by [a container of its own for the agent](0021-the-agent-has-a-container-of-its-own.md), which opens the attachments too. What Claude gets of a video is still the same, and there is still no speech model.

Claude takes images, PDFs and text, but no video, no sound and no zip or Office file. So a program must take these apart first, and ffmpeg and others like it have had many holes that a prepared file can use. In the container of the bot, one such file could reach the tokens and all chats.

So these files go to the second container, which has no network, no secret and no chat, and are opened in its sandbox. Only pictures of one kind and plain text come back, and the bot checks them. Of a video, Claude gets up to eight pictures from all over it.

There is no speech model. It would need more memory than a small host has, or another company that hears the voice messages.

**The price:** Raven can't listen, and it can miss what happens between two pictures. The image of the second container is about 400 MB larger.
