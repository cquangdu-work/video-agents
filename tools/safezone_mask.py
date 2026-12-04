"""Phủ mặt nạ giao diện YouTube Shorts lên khung 1080x1920 rồi ghép thành một ảnh để soát bằng mắt.

Dùng khi làm cảnh mới (05/12/2026): dựng khung tĩnh bằng `remotion still` (xem CLAUDE.md), rồi
    python tools/safezone_mask.py <thư mục> <tên1> <tên2> ...   (tên = file PNG không đuôi)
-> <thư mục>/sheet.png. Vùng đỏ = bị giao diện che trên điện thoại: đáy ~470 px (tên kênh, tiêu đề, nhạc), cột nút
bên phải ~175 px từ y ~1000 (Thích / Bình luận / Chia sẻ), đỉnh ~144 px (tìm kiếm). Số đo theo các mẫu vùng an toàn
phổ biến (faceless.so, aicarousels) — mỗi máy lệch một chút, YouTube không công bố số chính thức.
Thứ gì quan trọng (số, tên nước, Hoàng Sa / Trường Sa, 독도) phải nằm ngoài vùng đỏ; mốc x = web_map.SAFE_X_MAX.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

W, H = 1080, 1920
BOTTOM_Y = 1450          # tên kênh + nút đăng ký, tiêu đề, dòng nhạc
RIGHT_X, RIGHT_Y = 905, 1000
TOP_Y = 144


def masked(path: Path) -> Image.Image:
    im = Image.open(path).convert("RGBA").resize((W, H))
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    g = ImageDraw.Draw(ov)
    g.rectangle([0, BOTTOM_Y, W, H], fill=(255, 0, 0, 90))
    g.rectangle([RIGHT_X, RIGHT_Y, W, BOTTOM_Y], fill=(255, 0, 0, 90))
    g.rectangle([0, 0, W, TOP_Y], fill=(255, 160, 0, 70))
    out = Image.alpha_composite(im, ov).convert("RGB").resize((W // 2, H // 2))
    ImageDraw.Draw(out).text((10, TOP_Y // 2 + 6), path.stem, fill=(255, 255, 0))
    return out


def main(argv: list) -> Path:
    folder, names = Path(argv[0]), argv[1:]
    frames = [masked(folder / f"{n}.png") for n in names]
    sheet = Image.new("RGB", (W // 2 * len(frames), H // 2), "black")
    for i, fr in enumerate(frames):
        sheet.paste(fr, (W // 2 * i, 0))
    dest = folder / "sheet.png"
    sheet.save(dest)
    return dest


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    print(main(sys.argv[1:]))
