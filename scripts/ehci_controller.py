"""Select reviewed controller C bodies for the approved PowerPC guest build."""

import hashlib
from pathlib import Path


def excerpts(data, name, digest, ranges):
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"unexpected controller source: {name}")
    lines = data.splitlines(keepends=True)
    for first, last in ranges:
        if not 1 <= first <= last <= len(lines):
            raise ValueError(f"incomplete controller source: {name}")
        yield f'#line {first} "d2x/{name}"\n'.encode("ascii")
        yield from lines[first - 1 : last]
        yield b"\n"


def emit_controller(stock: Path, replacement: Path, output: Path):
    """Write guest includes from verified controller and card sources in the two trees."""
    sources = (
        (
            replacement,
            "tinyehci/ehci-mem.c",
            "449c50fae67d38193dc46d2b3dc093f0c32175e8f169584b98a46c33a27b438f",
            ((43, 85),),
        ),
        (
            replacement,
            "tinyehci/ehci.c",
            "2f711720b0cac23fc772b3c314a54ba5bf9aaa7cea883a821eaa59ef78049600",
            ((260, 297),),
        ),
        # Acquisition, reset, descriptor retries, first discovery, companion
        # handoff, VID/PID and list operations execute the stock branches.
        (
            stock,
            "tinyehci/ehci.c",
            "ad2869b2ff5e1c0b2a8cc5277fa00dbf12716bd0b4c927a8e7396576ad018eca",
            ((794, 992), (1014, 1079), (1081, 1099)),
        ),
        (
            stock,
            "tinyehci/usb.c",
            "d46bd3823c37dd6c4ea89474c4e45e603bfbcf4cece43456ce654e5a590a13d1",
            ((7, 7), (229, 233)),
        ),
        (
            stock,
            "tinyehci.c",
            "4984eb854955536895e5447ce50356f5e8c29ba5046d3b660bbe17a04a41ae9c",
            ((60, 83),),
        ),
    )
    parts = []
    for root, name, digest, ranges in sources:
        path = root / "source/ehci-module" / name
        parts.extend(excerpts(path.read_bytes(), name, digest, ranges))
    with (output / "controller_stock.inc").open("xb") as stream:
        stream.writelines(parts)

    # Keep the public SD entry points and the complete private retry loop.
    # Both fixtures mock the card below select, transfer and deselect.
    name = "sdio_local.c"
    data = (replacement / "source/ehci-module" / name).read_bytes()
    with (output / "sd_retries.inc").open("xb") as stream:
        stream.writelines(
            excerpts(
                data,
                name,
                "5650fe1c8fe858975928ddac036c5f03c4661a8f4fa3c8ffbc3ca58bd4d3327a",
                ((42, 42), (72, 72), (76, 76), (95, 95), (97, 97), (622, 654)),
            )
        )
