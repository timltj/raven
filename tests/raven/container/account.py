"""Which account the images of the tests have: the same as `./raven` and `./raven-import` choose. On Linux, only the owner
of a file can open `.env`, so an image with another account can't read the one that a test writes."""

import os
import sys

UID = 1000 if sys.platform == "darwin" or os.getuid() == 0 else os.getuid()
SAME_ACCOUNT = ("--build-arg", f"RAVEN_UID={UID}")
