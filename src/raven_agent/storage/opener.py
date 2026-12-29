"""Opens one attachment. It can be from anyone.

`attachments.py` runs this file as a process of its own for each one, in a new folder with the attachment in it. So an
attachment that takes too long or too much ends only this process. The pictures and texts of it go into the folder `out`,
and what is printed is one line of JSON about them. A script is a text like any other here, and nothing starts it.
"""

import json
import posixpath
import re
import resource
import subprocess
import sys
import time
import zipfile
from collections.abc import Iterator
from datetime import datetime, timedelta
from itertools import chain
from pathlib import Path
from typing import IO, Any
from xml.etree import ElementTree

from raven_agent.storage.pictures import is_small_enough

GIVEN, OUT = Path("given"), Path("out")
MEMORY = 1 << 30  # Bytes of addresses for each process. ffmpeg needs many.
SECONDS = 9  # After that it begins nothing new. The agent stops it a little later.
SIDE, FRAME_SIDE = 1568, 1024  # Pixels. Claude sees no more of a picture, and a frame of a video needs less.
FRAMES, FRAMES_INSIDE = 8, 3  # Of a video, and of one in a zip.
MOST_PICTURES = 24
MOST_OUTPUT = 12 << 20  # Bytes of all pictures and texts.
MOST_TEXT = 1 << 20  # Characters of one text.
MOST_INSIDE = 20 << 20  # Bytes of one file in a zip. It can say that it is smaller than it is.
MOST_FILE = 3 * MOST_INSIDE  # Of a file that this writes. An old text is longer in UTF-8.
MOST_LISTED, MOST_OPENED = 200, 20  # Files in a zip.
PAGES = 5  # Of a PDF in a zip. Its text comes whole.
BEGINS = (
    (b"\xff\xd8\xff", "image", "jpg"),
    (b"\x89PNG\r\n\x1a\n", "image", "png"),
    (b"%PDF-", "pdf", "pdf"),
    (b"GIF87a", "video", "gif"),
    (b"GIF89a", "video", "gif"),
    (b"\x1a\x45\xdf\xa3", "video", "webm"),
    (b"PK\x03\x04", "zip", "zip"),
    (b"PK\x05\x06", "zip", "zip"),  # An empty one.
)
PHOTOS = {b"heic", b"heix", b"heim", b"heis", b"mif1", b"msf1", b"avif", b"avis"}  # They look like an MP4.
OFFICE = {"word/document.xml": "word", "xl/workbook.xml": "excel", "ppt/presentation.xml": "powerpoint"}
# ffmpeg knows hundreds of formats, and some of them open other files. These are all that it may try.
FORMATS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,gif,png_pipe,jpeg_pipe,webp_pipe"
DECODERS = "h264,hevc,av1,libdav1d,vp8,vp9,libvpx,libvpx-vp9,mpeg4,h263,mjpeg,gif,png,webp"
# Nobody hears the sound, but without its decoder ffprobe gives up on the whole file.
DECODERS += ",aac,aac_fixed,mp3,mp3float,opus,libopus,vorbis,ac3,eac3,flac,alac,amrnb,amrwb,pcm_s16le,pcm_s16be"
SAFE = ["-v", "error", "-protocol_whitelist", "file", "-format_whitelist", FORMATS, "-codec_whitelist", DECODERS]
# On white, because a sticker has no background.
LOOKS = (
    "scale=w='min({0},iw)':h='min({0},ih)':force_original_aspect_ratio=decrease,format=rgba,split[a][b];"
    "[a]lutrgb=r=maxval:g=maxval:b=maxval:a=maxval[white];[white][b]overlay=format=rgb,format=yuvj420p"
)
SKIPPED = {"Fallback", "tabs", "tabLst", "rPh"}  # The same words once more, or no words.
DATES = {*range(14, 23), *range(45, 48)}  # The formats of Excel for a day or a time that have a fixed number.
NO_CODE = re.compile(r'"[^"]*"|\[[^\]]*\]|\\.')  # Parts of a format that are only shown.

Json = dict[str, Any]


class NotOpenedError(Exception):
    """Its text is one of the words of `NotOpenedError` in the bot."""


def what_is(content: bytes) -> tuple[str, str] | None:
    """What a file is, by its content and never by its name, and an ending for it."""
    for begin, is_a, ending in BEGINS:
        if content.startswith(begin):
            return is_a, ending
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image", "webp"
    if content[4:8] == b"ftyp":
        return None if content[8:12] in PHOTOS else ("video", "mp4")
    return ("text", "txt") if text_of(content) else None


def text_of(content: bytes) -> str:
    """Empty if it is no text. UTF-16 says so in its first two bytes. A text that is neither that nor UTF-8 is mostly an
    older one of Windows."""
    encodings = ("utf-16",) if content[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8", "cp1252")
    for encoding in encodings:
        try:
            text = content.decode(encoding)
        except ValueError:
            continue
        is_text = text.strip() and not any(sign < " " and sign not in "\t\n\r\f" for sign in text)
        return text if is_text else ""
    return ""


class Found:
    """What comes out, until there is no room or no time."""

    def __init__(self) -> None:
        self.is_a = ""
        self.parts: list[Json] = []
        self.size = 0
        self.inside: list[Json] = []
        self.left = 0  # Files in a zip that aren't in the list.
        self.is_cut = False
        self._end = time.monotonic() + SECONDS

    @property
    def seconds_left(self) -> float:
        return self._end - time.monotonic()

    def _add(self, kind: str, content: bytes, at: float | None = None) -> bool:
        if self.size + len(content) > MOST_OUTPUT:
            self.is_cut = True
            return False
        self.size += len(content)
        self._note(kind, "jpg" if kind == "image" else "txt", at).write_bytes(content)
        return True

    def _note(self, kind: str, ending: str, at: float | None = None) -> Path:
        name = f"{len(self.parts) + 1}.{ending}"
        inside = len(self.inside) if self.is_a == "zip" else None  # The number of the file that is open now.
        self.parts.append({"kind": kind, "name": name, "at": at, "inside": inside})
        return OUT / name

    def keep(self, content: bytes, ending: str) -> None:
        """Claude gets the attachment as it is."""
        self._note(self.is_a, ending).write_bytes(content)

    def has_room(self) -> bool:
        has_room = self.seconds_left > 0 and sum(part["kind"] == "image" for part in self.parts) < MOST_PICTURES
        self.is_cut |= not has_room
        return has_room

    def add_picture(self, content: bytes, at: float | None = None) -> bool:
        return self._add("image", content, at)

    def add_text(self, text: str) -> bool:
        """Without the signs that no text needs."""
        self.is_cut |= len(text) > MOST_TEXT
        clean = "".join(sign for sign in text[:MOST_TEXT] if sign >= " " or sign in "\t\n")
        content = clean.encode("utf-8", "replace")
        return bool(clean.strip()) and self._add("text", content)

    def write(self, why: str) -> None:
        about: Json = {"is_a": self.is_a, "why": why, "parts": self.parts, "inside": self.inside}
        print(json.dumps(about | {"left": self.left, "is_cut": self.is_cut}), flush=True)


def limit() -> None:
    """Also for the programs that this starts."""
    if sys.platform == "linux":
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
        resource.setrlimit(resource.RLIMIT_FSIZE, (MOST_FILE, MOST_FILE))
        # If the container has no memory left, the system ends this one, and not the conversation.
        Path("/proc/self/oom_score_adj").write_text("1000")


def main() -> None:
    limit()
    OUT.mkdir()
    found, why = Found(), ""
    try:
        content = GIVEN.read_bytes()
        found.is_a, ending = what_is(content) or ("", "")
        match found.is_a:
            case "image":
                if not is_small_enough(content):
                    raise NotOpenedError("damaged")
                found.keep(content, ending)
            case "pdf":
                found.keep(content, ending)
            case "text":
                found.keep(text_of(content).encode(), ending)  # Claude reads only UTF-8.
            case "video":
                open_video(GIVEN, FRAMES, found)
            case "zip":
                open_archive(found)
            case _:
                why = "other_kind"
    except NotOpenedError as error:
        why = str(error)
    except Exception:  # Whatever is wrong with it. An error could quote it, so nothing prints one.
        why = "damaged"
    found.write(why)


def run(found: Found, *command: str) -> bytes:
    """What a program prints. It has the same limits."""
    if (left := found.seconds_left) <= 0:
        raise NotOpenedError("damaged")
    return subprocess.run(command, stdout=subprocess.PIPE, timeout=left + 1, check=False).stdout


# --- pictures and videos ---


def draw(path: Path, side: int, found: Found, at: float | None = None, decoder: str = "") -> bytes:
    """One picture as a JPEG. Empty if there is none."""
    begin = [*(["-ss", f"{at:.3f}"] if at else []), *(["-c:v", decoder] if decoder else [])]
    return run(
        found,
        *("ffmpeg", "-nostdin", "-threads", "1", "-filter_threads", "1", *SAFE, "-max_pixels", "50000000", *begin),
        *("-i", f"file:{path}", "-map", "0:V:0", "-frames:v", "1", "-filter_complex_threads", "1"),
        *("-vf", LOOKS.format(side), "-map_metadata", "-1", "-c:v", "mjpeg", "-q:v", "4", "-f", "image2pipe", "-"),
    )


def open_video(path: Path, most: int, found: Found) -> None:
    """Pictures from all over it. The times come from what is in it, because it can say any length."""
    about = run(
        found,
        *("ffprobe", *SAFE, "-select_streams", "V:0", "-of", "compact"),
        *("-show_entries", "packet=pts_time:stream=codec_name:stream_tags=alpha_mode", "-i", f"file:{path}"),
    ).decode("utf-8", "replace")
    times = sorted(float(each) for each in re.findall(r"^packet\|pts_time=(\d+(?:\.\d+)?)", about, re.MULTILINE))
    if not times:
        raise NotOpenedError("damaged")
    length = times[-1] - times[0]
    count = min(most, len(times), max(3, round(length / 2)))
    # The usual decoder doesn't see which parts of a sticker are empty.
    decoder = "libvpx-vp9" if "codec_name=vp9" in about and "alpha_mode=1" in about else ""
    drawn = 0
    for number in range(count):
        if not found.has_room():
            break
        at = length * (number + 0.5) / count
        if picture := draw(path, FRAME_SIDE, found, at, decoder):
            drawn += found.add_picture(picture, round(at, 1))
    if not drawn:
        raise NotOpenedError("damaged")


# --- zip files ---


def open_archive(found: Found) -> None:
    with zipfile.ZipFile(GIVEN) as archive:
        if office := is_office(archive):
            found.is_a = office
            open_office(archive, office, found)
            return
        found.is_a = "zip"
        files = [each for each in archive.infolist() if not each.is_dir() and not each.filename.startswith("__MACOSX/")]
        found.left = len(files[MOST_LISTED:])
        for number, each in enumerate(files[:MOST_LISTED]):
            name = each.filename.encode("utf-8", "replace").decode()[-200:]
            try:
                why = "not_tried" if number >= MOST_OPENED or not found.has_room() else ""
                if not why:
                    open_inside(archive, each, found)
            except NotOpenedError as error:
                why = str(error)
            except Exception:
                why = "damaged"
            found.inside.append({"name": name, "size": each.file_size, "why": why})


def open_inside(archive: zipfile.ZipFile, each: zipfile.ZipInfo, found: Found) -> None:
    content = read(archive, each)
    begins = what_is(content)
    path = Path("inside")
    path.write_bytes(content)
    before = len(found.parts)
    match begins[0] if begins else "":
        case "image":
            if picture := draw(path, SIDE, found):
                found.add_picture(picture)
        case "video":
            open_video(path, FRAMES_INSIDE, found)
        case "text":
            found.add_text(text_of(content))
        case "pdf":
            open_pdf(path, found)
        case "zip":
            with zipfile.ZipFile(path) as inner:
                if not (office := is_office(inner)):
                    raise NotOpenedError("zip")
                open_office(inner, office, found)
        case _:
            raise NotOpenedError("other_kind")
    if len(found.parts) == before:
        raise NotOpenedError("damaged" if found.has_room() else "not_tried")


def read(archive: zipfile.ZipFile, each: zipfile.ZipInfo) -> bytes:
    if each.flag_bits & 1:
        raise NotOpenedError("locked")
    if each.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):  # Others have no limit for a part.
        raise NotOpenedError("other_kind")
    with archive.open(each) as file:
        content = file.read(MOST_INSIDE + 1)
    if len(content) > MOST_INSIDE:
        raise NotOpenedError("too_large")
    return content


def open_pdf(path: Path, found: Found) -> None:
    found.add_text(run(found, "pdftotext", "-layout", str(path), "-").decode("utf-8", "replace"))
    if found.has_room():
        run(found, "pdftoppm", "-jpeg", "-scale-to", str(SIDE), "-l", str(PAGES), str(path), "page")
    for page in sorted(Path().glob("page-*.jpg")):
        if found.has_room():
            found.add_picture(page.read_bytes())
        page.unlink()


# --- Office files. They are zip files with XML in them ---


def is_office(archive: zipfile.ZipFile) -> str:
    return next((office for name, office in OFFICE.items() if name in archive.NameToInfo), "")


def open_office(archive: zipfile.ZipFile, office: str, found: Found) -> None:
    before, lines = len(found.parts), {"word": of_word, "excel": of_excel, "powerpoint": of_powerpoint}[office](archive)
    text, size = [], 0
    try:
        for line in lines:
            text.append(line)
            size += len(line)
            if size > MOST_TEXT or found.seconds_left < SECONDS / 3:  # The rest is for the pictures.
                found.is_cut = True
                break
    except Exception:  # What came before the damage still counts.
        found.is_cut = True
    found.add_text("".join(text))
    for name in sorted(each for each in archive.namelist() if "/media/" in each):
        if not found.has_room():
            break
        try:
            content = read(archive, archive.getinfo(name))
            if (begins := what_is(content)) and begins[0] == "image":
                (path := Path("media")).write_bytes(content)
                if picture := draw(path, SIDE, found):
                    found.add_picture(picture)
        except Exception:
            found.is_cut = True
    if len(found.parts) == before:
        raise NotOpenedError("damaged" if found.is_cut else "empty")


def tag(element: ElementTree.Element) -> str:
    return element.tag.rpartition("}")[2]


def stream(archive: zipfile.ZipFile, name: str) -> IO[bytes]:
    each = archive.getinfo(name)
    if each.flag_bits & 1 or each.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise NotOpenedError("damaged")
    return archive.open(each)


def words(archive: zipfile.ZipFile, name: str) -> Iterator[str]:
    """The text of a part of Word or PowerPoint. The cells of a table are on one line."""
    skipped = cells = 0
    with stream(archive, name) as file:
        for event, each in ElementTree.iterparse(file, ("start", "end")):
            kind, begins = tag(each), event == "start"
            if kind in SKIPPED:
                skipped += 1 if begins else -1
            elif kind == "tc":
                cells += 1 if begins else -1
                if not begins:
                    yield " | "
            elif skipped or begins:
                continue
            elif kind == "t":
                yield each.text or ""
            elif kind in ("tab", "br", "cr", "tr"):
                yield "\t" if kind == "tab" else "\n"
            elif kind == "p":
                yield " " if cells else "\n"
                each.clear()


def of_word(archive: zipfile.ZipFile) -> Iterator[str]:
    yield from words(archive, "word/document.xml")
    for name in sorted(archive.namelist()):
        more = re.fullmatch(r"word/(header|footer|footnotes|endnotes|comments)\d*\.xml", name)
        if more and (text := "".join(words(archive, name)).strip()):
            yield f"\n--- {more[1]} ---\n{text}\n"


def linked(archive: zipfile.ZipFile, name: str) -> dict[str, str]:
    """The parts that a part names, by the id that it uses."""
    folder, _, own = name.rpartition("/")
    if (rels := f"{folder}/_rels/{own}.rels") not in archive.NameToInfo:
        return {}
    with stream(archive, rels) as file:
        links = ElementTree.parse(file).getroot()
    return {
        each.get("Id", ""): posixpath.normpath(posixpath.join("/", folder, each.get("Target", ""))).lstrip("/")
        for each in links
        if each.get("TargetMode") != "External"
    }


def id_of(element: ElementTree.Element) -> str:
    return next((value for name, value in element.attrib.items() if name.endswith("}id")), "")


def of_powerpoint(archive: zipfile.ZipFile) -> Iterator[str]:
    parts = linked(archive, "ppt/presentation.xml")
    with stream(archive, "ppt/presentation.xml") as file:
        slides = [parts[id_of(each)] for each in ElementTree.parse(file).iter() if tag(each) == "sldId"]
    for number, slide in enumerate(slides, 1):
        yield f"--- slide {number} ---\n"
        yield from words(archive, slide)
        for notes in (each for each in linked(archive, slide).values() if "/notesSlides/" in each):
            yield "\n--- notes ---\n"
            yield from words(archive, notes)
        yield "\n"


def of_excel(archive: zipfile.ZipFile) -> Iterator[str]:
    """Each row as its cells, such as "3: A=Rent, B=900 (=SUM(B1:B2))"."""
    shared = shared_texts(archive) if "xl/sharedStrings.xml" in archive.NameToInfo else []
    dates = date_styles(archive) if "xl/styles.xml" in archive.NameToInfo else set()
    parts = linked(archive, "xl/workbook.xml")
    with stream(archive, "xl/workbook.xml") as file:
        book = [*ElementTree.parse(file).iter()]
    later = 1462 if any(tag(each) == "workbookPr" and each.get("date1904") in ("1", "true") for each in book) else 0
    for sheet in (each for each in book if tag(each) == "sheet"):
        yield f"--- sheet {sheet.get('name')} ---\n"
        with stream(archive, parts[id_of(sheet)]) as file:
            for _, row in ElementTree.iterparse(file):
                if tag(row) != "row":
                    continue
                cells = []
                for cell in row:
                    has = {tag(each): "".join(each.itertext()) for each in cell}
                    value = has.get("is") or has.get("v", "")
                    if cell.get("t") == "s" and value:
                        value = shared[int(value)]
                    elif cell.get("t") == "b":
                        value = "TRUE" if value == "1" else "FALSE"
                    elif cell.get("t", "n") == "n" and value and int(cell.get("s", 0)) in dates:
                        value = as_date(float(value) + later)
                    formula = f" (={has['f']})" if has.get("f") else ""
                    if value or formula:
                        cells.append(f"{cell.get('r', '').rstrip('0123456789')}={value}{formula}")
                if cells:
                    yield f"{row.get('r', '')}: {', '.join(cells)}\n"
                row.clear()


def shared_texts(archive: zipfile.ZipFile) -> list[str]:
    found = []
    with stream(archive, "xl/sharedStrings.xml") as file:
        for _, each in ElementTree.iterparse(file):
            if tag(each) == "si":
                runs = chain([each], (part for part in each if tag(part) == "r"))
                found.append("".join(text.text or "" for run in runs for text in run if tag(text) == "t"))
                each.clear()
    return found


def date_styles(archive: zipfile.ZipFile) -> set[int]:
    """The styles that show a number as a day or a time."""
    with stream(archive, "xl/styles.xml") as file:
        root = ElementTree.parse(file).getroot()
    own = {
        int(each.get("numFmtId", 0))
        for each in root.iter()
        if tag(each) == "numFmt" and re.search("[dmyhs]", NO_CODE.sub("", each.get("formatCode", "")).lower())
    }
    styles: Any = next((each for each in root if tag(each) == "cellXfs"), [])
    return {number for number, each in enumerate(styles) if int(each.get("numFmtId", 0)) in DATES | own}


def as_date(number: float) -> str:
    found = datetime(1899, 12, 30) + timedelta(seconds=round(number * 86400))
    if number < 1:
        return f"{found:%H:%M}"
    return f"{found:%Y-%m-%d}" if number == int(number) else f"{found:%Y-%m-%d %H:%M}"


if __name__ == "__main__":
    main()
