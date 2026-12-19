"""Run from the repository root with fonts-noto-cjk, fonttools and brotli installed."""

import re
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont


def main():
    source = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
    target = Path("htdocs/fonts/ReceiverSC.woff2")
    labels = "".join(path.read_text(encoding="utf-8") for path in Path("htdocs/lib").glob("*Locale.js"))
    characters = set(re.findall(r"[\u3000-\u303f\u3400-\u9fff\uff00-\uffef]", labels))
    font = TTFont(source, fontNumber=2, recalcTimestamp=False)
    if font["name"].getDebugName(1) != "Noto Sans CJK SC":
        raise ValueError("Expected the Simplified Chinese face at index 2")
    options = subset.Options()
    options.layout_features = []
    options.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14]
    subsetter = subset.Subsetter(options=options)
    subsetter.populate(text="".join(sorted(characters)))
    subsetter.subset(font)
    family = "OpenWebRX UI SC"
    for record in font["name"].names:
        if record.nameID in (1, 3, 4, 6):
            name = family.replace(" ", "-") if record.nameID == 6 else family
            record.string = name.encode(record.getEncoding())
    cff = font["CFF "].cff
    cff.fontNames = [family.replace(" ", "-")]
    cff[0].FamilyName = cff[0].FullName = family
    font.flavor = "woff2"
    font.save(target)
    missing = characters.difference(map(chr, TTFont(target).getBestCmap()))
    if missing:
        raise ValueError(f"Missing glyphs: {sorted(missing)}")
    print(f"{len(characters)} UI characters, {target.stat().st_size} bytes")


if __name__ == "__main__":
    main()
