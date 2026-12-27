"""Generate a clean multi-size Windows .ico icon for OneClick Organizer."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw


def create_icon(output_path: Path) -> None:
    size = 512
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded blue background badge
    pad = 24
    radius = 104
    draw.rounded_rectangle(
        (pad, pad, size - pad, size - pad),
        radius=radius,
        fill=(37, 99, 235, 255),
    )

    # Subtle bottom-right shading band
    draw.rounded_rectangle(
        (pad, size // 2, size - pad, size - pad),
        radius=radius,
        fill=(29, 78, 216, 120),
    )

    # Stacked clean white/light-blue folder shapes
    # Back folder tab
    draw.rounded_rectangle((106, 138, 240, 200), radius=24, fill=(147, 197, 253, 255))
    draw.rounded_rectangle((106, 168, 406, 376), radius=34, fill=(191, 219, 254, 255))

    # Front main folder body
    draw.rounded_rectangle((106, 208, 406, 386), radius=34, fill=(255, 255, 255, 255))

    # Stylized horizontal "sorted category" bars inside the folder
    bar_colors = [(37, 99, 235, 255), (16, 185, 129, 255), (245, 158, 11, 255)]
    bar_widths = [196, 156, 118]
    y_positions = [254, 296, 338]
    for y, w, color in zip(y_positions, bar_widths, bar_colors):
        draw.rounded_rectangle((158, y, 158 + w, y + 22), radius=11, fill=color)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(
        output_path,
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )


if __name__ == "__main__":
    create_icon(Path(__file__).resolve().parent / "assets" / "app_icon.ico")
    print("Icon generated successfully.")
