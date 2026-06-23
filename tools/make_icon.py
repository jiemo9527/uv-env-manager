from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "uv-env-manager.ico"


def main() -> None:
    size = 256
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    draw.rounded_rectangle((12, 12, 244, 244), radius=46, fill=(24, 34, 56, 255))
    draw.rounded_rectangle((28, 28, 228, 228), radius=34, outline=(80, 114, 255, 255), width=6)
    draw.ellipse((150, 28, 220, 98), fill=(70, 221, 180, 255))

    try:
        font = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 94)
        small = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 24)
    except OSError:
        font = ImageFont.load_default()
        small = ImageFont.load_default()

    text = "uv"
    bbox = draw.textbbox((0, 0), text, font=font)
    x = (size - (bbox[2] - bbox[0])) // 2
    y = 74
    draw.text((x, y), text, font=font, fill=(255, 255, 255, 255))

    sub = "ENV"
    bbox = draw.textbbox((0, 0), sub, font=small)
    x = (size - (bbox[2] - bbox[0])) // 2
    draw.text((x, 180), sub, font=small, fill=(184, 199, 224, 255))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(OUT, sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    print(OUT)


if __name__ == "__main__":
    main()
