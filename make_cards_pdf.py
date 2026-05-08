from pathlib import Path
import argparse
import re
import math
from itertools import cycle, islice
from reportlab.pdfgen import canvas
from reportlab.lib.units import inch

# US Letter paper
PAGE_W_IN = 8.5
PAGE_H_IN = 11

# Card size: 59mm x 86mm ≈ 2.323in x 3.386in
CARD_W_IN = 2.323
CARD_H_IN = 3.386

# 3x3 grid positions, measured from top-left of page
FRONT_POSITIONS_IN = [
    (0.50, 0.42), (3.09, 0.42), (5.68, 0.42),
    (0.50, 3.81), (3.09, 3.81), (5.68, 3.81),
    (0.50, 7.20), (3.09, 7.20), (5.68, 7.20),
]

SUPPORTED_EXTENSIONS = {".png", ".jpg", ".jpeg"}


def natural_sort_key(path):
    return [
        int(text) if text.isdigit() else text.lower()
        for text in re.split(r"(\d+)", path.name)
    ]


def top_left_to_pdf_xy(x_in, y_in):
    """
    Convert top-left coordinates (inches) to ReportLab bottom-left coordinates.
    """
    x = x_in * inch
    y = (PAGE_H_IN - y_in - CARD_H_IN) * inch
    return x, y


def mirror_for_long_edge_duplex(x_in, y_in):
    """
    For portrait duplex printing with 'flip on long edge',
    mirror the card position horizontally on the back page.
    """
    mirrored_x = PAGE_W_IN - x_in - CARD_W_IN
    return mirrored_x, y_in


def draw_card(c, img_path, x_in, y_in):
    x, y = top_left_to_pdf_xy(x_in, y_in)

    c.drawImage(
        str(img_path),
        x,
        y,
        width=CARD_W_IN * inch,
        height=CARD_H_IN * inch,
        preserveAspectRatio=True,
        mask="auto",
    )


def get_front_images(fronts_dir):
    fronts_dir = Path(fronts_dir)

    if not fronts_dir.exists():
        raise FileNotFoundError(f"Fronts directory does not exist: {fronts_dir}")

    if not fronts_dir.is_dir():
        raise NotADirectoryError(f"Fronts path is not a directory: {fronts_dir}")

    fronts = sorted(
        [
            p for p in fronts_dir.iterdir()
            if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
        ],
        key=natural_sort_key,
    )

    return fronts


def make_pdf(fronts_dir, back_path, output_path, count=None, repeat=False):
    fronts = get_front_images(fronts_dir)

    if not fronts:
        raise ValueError(
            f"No supported front images found in '{fronts_dir}'. "
            f"Supported extensions: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )

    if count is None:
        count = len(fronts)

    if count <= 0:
        raise ValueError("Count must be at least 1.")

    if count > len(fronts):
        if not repeat:
            raise ValueError(
                f"Requested {count} front cards, but only {len(fronts)} supported image files "
                f"were found in '{fronts_dir}'. Use --repeat to cycle through them."
            )

        fronts = list(islice(cycle(fronts), count))
    else:
        fronts = fronts[:count]

    fronts = fronts[:count]

    back_path = Path(back_path)
    if not back_path.exists():
        raise FileNotFoundError(f"Back image file does not exist: {back_path}")

    if back_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Back image must be one of: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )

    c = canvas.Canvas(
        str(output_path),
        pagesize=(PAGE_W_IN * inch, PAGE_H_IN * inch),
    )

    for sheet_start in range(0, len(fronts), 9):
        sheet_fronts = fronts[sheet_start:sheet_start + 9]

        # Front page
        for img_path, pos in zip(sheet_fronts, FRONT_POSITIONS_IN):
            draw_card(c, img_path, *pos)
        c.showPage()

        # Back page
        for _img_path, front_pos in zip(sheet_fronts, FRONT_POSITIONS_IN):
            back_pos = mirror_for_long_edge_duplex(*front_pos)
            draw_card(c, back_path, *back_pos)
        c.showPage()

    c.save()

    sheet_count = math.ceil(len(fronts) / 9)

    print(f"Created: {output_path}")
    print(f"Fronts directory: {fronts_dir}")
    print(f"Back image: {back_path}")
    print(f"Cards printed: {len(fronts)}")
    print(f"Sheets: {sheet_count}")
    print(f"Pages in PDF: {sheet_count * 2}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Create a print-ready PDF for cards with alternating front/back pages."
    )

    parser.add_argument(
        "count",
        nargs="?",
        type=int,
        default=None,
        help="Total number of card fronts to print. Defaults to number of supported image files in the fronts directory.",
    )

    parser.add_argument(
        "fronts_dir",
        nargs="?",
        default="fronts",
        help="Directory containing front card images. Defaults to 'fronts'.",
    )

    parser.add_argument(
        "back_file",
        nargs="?",
        default="back.png",
        help="Back image file to use for all cards. Defaults to 'back.png'.",
    )

    parser.add_argument(
        "--out",
        default="cards_print.pdf",
        help="Output PDF filename. Defaults to 'cards_print.pdf'.",
    )

    parser.add_argument(
        "--repeat",
        action="store_true",
        help="Repeat/cycle through front images if count is greater than the number of available images.",
    )

    args = parser.parse_args()

    make_pdf(
        fronts_dir=args.fronts_dir,
        back_path=args.back_file,
        output_path=args.out,
        count=args.count,
        repeat=args.repeat
    )