"""Photos, videos, PDFs, zip and Office files with made-up words, that Claude can really read. They are made here, so that no file
whose content nobody can review is in the repository."""

import io
import struct
import zipfile
import zlib

# Five columns of dots for each sign from " " to "Z", the lowest bit on top.
FONT = bytes.fromhex(
    "0000000000 00005f0000 0007000700 147f147f14 242a7f2a12 2313086462 3649562050 0008070300 001c224100 0041221c00"
    "2a1c7f1c2a 08083e0808 0080703000 0808080808 0000606000 2010080402 3e5149453e 00427f4000 7249494946 2141494d33"
    "1814127f10 2745454539 3c4a494931 4121110907 3649494936 464949291e 0000140000 0040340000 0008142241 1414141414"
    "0041221408 0201590906 3e415d594e 7c1211127c 7f49494936 3e41414122 7f4141413e 7f49494941 7f09090901 3e41415173"
    "7f0808087f 00417f4100 2040413f01 7f08142241 7f40404040 7f021c027f 7f0408107f 3e4141413e 7f09090906 3e4151215e"
    "7f09192946 2649494932 03017f0103 3f4040403f 1f2040201f 3f4038403f 6314081463 0304780403 6159494d43"
)
SCALE, MARGIN, LINE = 5, 40, 12
MOMENT = 500  # Milliseconds between two pictures of a video.


def photo(*lines: str) -> bytes:
    """A PNG with these lines, in capital letters."""
    width = max(len(line) for line in lines) * 6 * SCALE + 2 * MARGIN
    rows = [b"\xff" * width] * MARGIN
    for line in lines:
        signs = [FONT[(ord(sign) - 32) * 5 :][:5] + b"\0" for sign in line.upper()]
        columns = b"".join(signs)
        for bit in range(LINE):
            dots = b"".join((b"\0" if bit < 8 and column >> bit & 1 else b"\xff") * SCALE for column in columns)
            rows += [(b"\xff" * MARGIN + dots).ljust(width, b"\xff")] * SCALE
    rows += [b"\xff" * width] * MARGIN

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    head = struct.pack(">IIBBBBB", width, len(rows), 8, 0, 0, 0, 0)
    pixels = zlib.compress(b"".join(b"\0" + row for row in rows))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def video(*pictures: str) -> bytes:
    """A video without sound that shows a `photo` of each text for three seconds. It is in the form of a phone, with a
    PNG for each moment, so that nothing has to encode it."""
    lines = [each.splitlines() for each in pictures]
    high, wide = max(map(len, lines)), max(len(line) for each in lines for line in each)
    images = [photo(*(line.ljust(wide) for line in [*each, *[""] * (high - len(each))])) for each in lines]
    width, height = struct.unpack(">II", images[0][16:24])
    moments = [number for number in range(len(images)) for _ in range(3000 // MOMENT)]
    length = len(moments) * MOMENT

    def box(kind: bytes, *parts: bytes) -> bytes:
        content = b"".join(parts)
        return struct.pack(">I", len(content) + 8) + kind + content

    def table(kind: bytes, *numbers: int, head: tuple[int, ...]) -> bytes:
        return box(kind, bytes(4), struct.pack(f">{len(head) + len(numbers)}I", *head, *numbers))

    begins = box(b"ftyp", b"qt  ", bytes(4), b"qt  ")
    places = [len(begins) + 8 + sum(map(len, images[:number])) for number in range(len(images))]
    turned = struct.pack(">9I", 1 << 16, 0, 0, 0, 1 << 16, 0, 0, 0, 1 << 30)  # Not at all.
    size, one = struct.pack(">HH", width, height), struct.pack(">I", 1 << 16)
    looks = box(
        b"png ", bytes(6), b"\0\1", bytes(16), size, b"\0\x48\0\0" * 2, bytes(4), b"\0\1", bytes(32), b"\0\x18\xff\xff"
    )
    samples = box(
        b"stbl",
        box(b"stsd", bytes(4), struct.pack(">I", 1), looks),
        table(b"stts", len(moments), MOMENT, head=(1,)),
        table(b"stsc", 1, 1, 1, head=(1,)),
        table(b"stsz", *(len(images[number]) for number in moments), head=(0, len(moments))),
        table(b"stco", *(places[number] for number in moments), head=(len(moments),)),
    )
    here = box(b"dinf", box(b"dref", bytes(4), struct.pack(">I", 1), box(b"url ", b"\0\0\0\1")))
    media = box(
        b"mdia",
        box(b"mdhd", bytes(12), struct.pack(">II", 1000, length), bytes(4)),
        box(b"hdlr", bytes(4), b"mhlrvide", bytes(13)),
        box(b"minf", box(b"vmhd", b"\0\0\0\1", bytes(8)), here, samples),
    )
    track = struct.pack(">IIIII", 7, 0, 0, 1, 0) + struct.pack(">I", length) + bytes(16)
    about = bytes(12) + struct.pack(">II", 1000, length) + one + b"\1\0" + bytes(10) + turned + bytes(24)
    shown = box(b"tkhd", track, turned, struct.pack(">II", width << 16, height << 16))
    whole = box(b"moov", box(b"mvhd", about, struct.pack(">I", 2)), box(b"trak", shown, media))
    return begins + box(b"mdat", *images) + whole


def pdf(*pages: str) -> bytes:
    """A PDF with a page for each text."""
    count = len(pages)
    kids = " ".join(f"{4 + 2 * number} 0 R" for number in range(count))
    parts = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {count} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for number, page in enumerate(pages):
        lines = [line.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)") for line in page.splitlines()]
        words = "BT /F1 14 Tf 60 760 Td 20 TL " + " ".join(f"({line}) Tj T*" for line in lines) + " ET"
        font = "/Resources << /Font << /F1 3 0 R >> >>"
        parts += [
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] {font} /Contents {5 + 2 * number} 0 R >>",
            f"<< /Length {len(words)} >>\nstream\n{words}\nendstream",
        ]
    text, places = "%PDF-1.4\n", []
    for number, part in enumerate(parts, 1):
        places.append(len(text))
        text += f"{number} 0 obj\n{part}\nendobj\n"
    table = "".join(f"{place:010} 00000 n \n" for place in places)
    size = len(parts) + 1
    end = f"xref\n0 {size}\n0000000000 65535 f \n{table}trailer\n<< /Size {size} /Root 1 0 R >>\n"
    return f"{text}{end}startxref\n{len(text)}\n%%EOF\n".encode("latin-1")


def small_jpeg(width: int = 90, height: int = 60) -> bytes:
    """The outside of a JPEG with this size. No picture is in it."""
    size = struct.pack(">HH", height, width)
    return b"\xff\xd8\xff\xe0\x00\x04XY\xff\xc0\x00\x0b\x08" + size + b"\x01\x01\x11\x00" + b"MADE-UP" + b"\xff\xd9"


def zipped(files: dict[str, bytes | str]) -> bytes:
    made = io.BytesIO()
    with zipfile.ZipFile(made, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return made.getvalue()


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
S = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
P = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _links(**parts: str) -> str:
    """What stands beside a part: the parts that it names. `rId1` is the first."""
    links = "".join(f'<Relationship Id="{own}" Type="{R}/x" Target="{part}"/>' for own, part in parts.items())
    return (
        f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{links}</Relationships>'
    )


def word(*paragraphs: str, table: tuple[tuple[str, ...], ...] = (), pictures: tuple[bytes, ...] = ()) -> bytes:
    rows = ("".join(f"<w:tc><w:p><w:r><w:t>{cell}</w:t></w:r></w:p></w:tc>" for cell in row) for row in table)
    tables = f"<w:tbl>{''.join(f'<w:tr>{row}</w:tr>' for row in rows)}</w:tbl>" if table else ""
    texts = "".join(f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for text in paragraphs)
    return zipped(
        {
            "[Content_Types].xml": "<Types/>",
            "word/document.xml": f"<w:document {W}><w:body>{texts}{tables}</w:body></w:document>",
            **{f"word/media/image{number}.png": each for number, each in enumerate(pictures)},
        }
    )


def excel(**sheets: str) -> bytes:
    """`sheets` has the XML of the rows. The texts 0 and 1 are "Rent" and "Food", and the style 1 is a day."""
    names = "".join(f'<sheet name="{name}" r:id="r{at}"/>' for at, name in enumerate(sheets))
    links = {f"r{at}": f"worksheets/sheet{at}.xml" for at in range(len(sheets))}
    return zipped(
        {
            "xl/workbook.xml": f'<workbook {S} xmlns:r="{R}"><sheets>{names}</sheets></workbook>',
            "xl/_rels/workbook.xml.rels": _links(**links),
            "xl/sharedStrings.xml": f"<sst {S}><si><t>Rent</t></si><si><r><t>Fo</t></r><r><t>od</t></r></si></sst>",
            "xl/styles.xml": f'<styleSheet {S}><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>',
            **{
                f"xl/worksheets/sheet{at}.xml": f"<worksheet {S}><sheetData>{rows}</sheetData></worksheet>"
                for at, rows in enumerate(sheets.values())
            },
        }
    )


def powerpoint(*slides: str) -> bytes:
    """The slides are in the file in another order than they are shown."""
    names = {f"r{at}": f"slides/slide{len(slides) - at}.xml" for at in range(len(slides))}
    shown = "".join(f'<p:sldId id="{256 + at}" r:id="r{at}"/>' for at in range(len(slides)))
    texts = [f"<p:sld {P} {A}><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:sld>" for text in slides]
    return zipped(
        {
            "ppt/presentation.xml": f'<p:presentation {P} xmlns:r="{R}"><p:sldIdLst>{shown}</p:sldIdLst></p:presentation>',
            "ppt/_rels/presentation.xml.rels": _links(**names),
            **{f"ppt/{name}": text for name, text in zip(names.values(), texts, strict=True)},
        }
    )


# Files that nobody opens in most tests, so only their first bytes are real.
PNG = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR\0\0\0\x08\0\0\0\x08MADE-UP"
JPG = b"\xff\xd8\xff\xe0\0\x04XY\xff\xc0\0\x0b\x08\0\x08\0\x08MADE-UP"
WEBP = b"RIFF\x10\0\0\0WEBPVP8 \x10\0\0\0\0\0\0\x9d\x01\x2a\x08\0\x08\0MADE-UP"
PDF = b"%PDF-1.7\nMADE-UP"
MP4 = b"\x00\x00\x00\x18ftypisomMADE-UP"
TGS = b"\x1f\x8b\x08MADE-UP"
