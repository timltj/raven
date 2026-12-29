class RefusedError(Exception):
    """A step stops, and nothing of it counts. The text is safe to print, so it never quotes a file or its name.

    Raise it `from None`: the error before it can quote a chat.
    """
