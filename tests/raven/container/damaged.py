"""Attachments that are damaged, endless or huge. Whoever opens one must be left as before."""

from tests.raven.made_up_files import S, excel, photo, zipped


def damaged(video: bytes, sound: bytes) -> dict[str, bytes]:
    zeros = b"\x00" * (300 << 20)
    laughs = "".join(f'<!ENTITY a{at} "{f"&a{at - 1};" * 10}">' for at in range(1, 10))
    bomb = f'<!DOCTYPE x [<!ENTITY a0 "ha">{laughs}]><w:document xmlns:w="x"><w:p><w:t>&a9;</w:t></w:p></w:document>'
    huge = photo("X").replace(b"IHDR" + photo("X")[16:24], b"IHDR" + b"\x00\x00\xff\xff" * 2)
    many = "".join(f'<row r="{at}"><c r="A{at}"><v>1</v></c></row>' for at in range(600_000))
    return {
        "half a video": video[: len(video) // 2],
        "a video without its middle": video[:5000] + video[-200_000:],
        "a video with noise": video[:40] + bytes(range(256)) * 4000,
        "only sound": sound,
        "a begin and nothing more": b"\x1a\x45\xdf\xa3",
        "half a zip": zipped({"a.txt": "x" * 9999})[:60],
        "huge when unpacked": zipped({f"{at}.txt": zeros for at in range(4)}),
        "a huge word file": zipped({"word/document.xml": zeros}),
        "XML that grows": zipped({"word/document.xml": bomb}),
        "a huge picture": zipped({"a.png": huge}),
        "a sheet without end": excel(A=many),
        "very many files": zipped({f"{at}": "" for at in range(150_000)}),
        "a sheet that is no sheet": zipped({"xl/workbook.xml": f"<workbook {S}><sheets><sheet/></sheets></workbook>"}),
    }
