# The pictures

| File | What it is |
|---|---|
| [`draw.py`](draw.py) | Draws all pictures, each for a light and for a dark page |
| [`mascot.py`](mascot.py) | The raven |
| [`icons/`](icons) | The logos of Telegram, Claude, Docker, Envoy and MLflow, from [Simple Icons](https://simpleicons.org). They belong to their owners |
| `*.svg` | What came out. Don't change these by hand |

After a change to the code, draw them again and look at them. A test fails if a picture doesn't match the code.

```sh
uv run python docs/art/draw.py
```
