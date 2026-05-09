from __future__ import annotations

import argparse
import math
import re
import sys
from dataclasses import dataclass
from itertools import cycle, islice
from pathlib import Path
from typing import Sequence

from reportlab.lib.units import inch
from reportlab.pdfgen import canvas


MM_PER_IN = 25.4


@dataclass(frozen=True)
class Size:
    width_in: float
    height_in: float


@dataclass(frozen=True)
class Layout:
    paper: Size
    card: Size


# 3x3 grid positions, measured from the top-left of the page in inches.
CARD_POSITIONS_IN = (
    (0.50, 0.42),
    (3.09, 0.42),
    (5.68, 0.42),
    (0.50, 3.81),
    (3.09, 3.81),
    (5.68, 3.81),
    (0.50, 7.20),
    (3.09, 7.20),
    (5.68, 7.20),
)

CARD_SIZE_PRESETS = {
    # 59 mm x 86 mm.
    "yo": Size(59 / MM_PER_IN, 86 / MM_PER_IN),
    # 63 mm x 88 mm, a common larger trading-card size.
    "mp": Size(63 / MM_PER_IN, 88 / MM_PER_IN),
}

PAPER_SIZE_PRESETS = {
    "na": Size(8.5, 11.0),
    "a4": Size(210 / MM_PER_IN, 297 / MM_PER_IN),
}

SUPPORTED_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg"})
DEFAULT_FRONTS_DIR = Path("fronts")
DEFAULT_BACK_FILE = Path("back.png")
DEFAULT_OUTPUT = Path("cardsheet_print.pdf")
DEFAULT_CARD_SIZE = "yo"
DEFAULT_PAPER_SIZE = "na"
CARDS_PER_SHEET = len(CARD_POSITIONS_IN)


class CliError(Exception):
    """User-facing error raised for invalid CLI inputs."""


class HelpOnErrorArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        self.print_help(sys.stderr)
        self.exit(2, f"\nerror: {message}\n")


def positive_float(value: str) -> float:
    try:
        parsed = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"invalid float value: {value}") from error

    if parsed <= 0:
        raise argparse.ArgumentTypeError("value must be greater than 0")
    return parsed


def lowercase(value: str) -> str:
    return value.lower()


def natural_sort_key(path: Path) -> list[int | str]:
    return [
        int(text) if text.isdigit() else text.lower()
        for text in re.split(r"(\d+)", path.as_posix())
    ]


def is_supported_image(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS


def format_size(size: Size) -> str:
    return (
        f"{size.width_in:.3f} x {size.height_in:.3f} in "
        f"({size.width_in * MM_PER_IN:.1f} x {size.height_in * MM_PER_IN:.1f} mm)"
    )


def top_left_to_pdf_xy(
    x_in: float,
    y_in: float,
    *,
    page_height_in: float,
    rect_height_in: float,
) -> tuple[float, float]:
    """Convert top-left inch coordinates to ReportLab bottom-left points."""
    x = x_in * inch
    y = (page_height_in - y_in - rect_height_in) * inch
    return x, y


def mirror_x_for_long_edge_duplex(
    x_in: float,
    *,
    page_width_in: float,
    card_width_in: float,
) -> float:
    """Mirror a card slot horizontally for portrait long-edge duplex backs."""
    return page_width_in - x_in - card_width_in


def back_slot_position(
    x_in: float,
    y_in: float,
    *,
    layout: Layout,
    mirror_backs: bool,
    offset_x_in: float,
    offset_y_in: float,
) -> tuple[float, float]:
    if mirror_backs:
        x_in = mirror_x_for_long_edge_duplex(
            x_in,
            page_width_in=layout.paper.width_in,
            card_width_in=layout.card.width_in,
        )

    # Printer alignment offsets are applied after duplex mirroring.
    return x_in + offset_x_in, y_in + offset_y_in


def iter_image_files(directory: Path, *, recursive: bool = False) -> list[Path]:
    pattern = "**/*" if recursive else "*"
    return sorted(
        (path for path in directory.glob(pattern) if is_supported_image(path)),
        key=natural_sort_key,
    )


def validate_directory(path: Path, label: str) -> None:
    if not path.exists():
        raise CliError(f"{label} does not exist: {path}")
    if not path.is_dir():
        raise CliError(f"{label} is not a directory: {path}")


def validate_supported_file(path: Path, label: str) -> None:
    if not path.exists():
        raise CliError(f"{label} does not exist: {path}")
    if not path.is_file():
        raise CliError(f"{label} is not a file: {path}")
    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        extensions = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise CliError(f"{label} must use one of these extensions: {extensions}")


def validate_layout(layout: Layout) -> None:
    for index, (x_in, y_in) in enumerate(CARD_POSITIONS_IN, start=1):
        right_in = x_in + layout.card.width_in
        bottom_in = y_in + layout.card.height_in
        if right_in > layout.paper.width_in or bottom_in > layout.paper.height_in:
            raise CliError(
                f"Card slot {index} does not fit on the selected paper. "
                f"Slot ends at {right_in:.3f} x {bottom_in:.3f} in, while paper is "
                f"{layout.paper.width_in:.3f} x {layout.paper.height_in:.3f} in."
            )


def resolve_size(
    *,
    preset_name: str,
    presets: dict[str, Size],
    custom_width_in: float | None,
    custom_height_in: float | None,
    label: str,
) -> tuple[Size, str]:
    if (custom_width_in is None) != (custom_height_in is None):
        raise CliError(
            f"Custom {label} sizing requires both width and height. "
            f"Provide both --{label}-width-in and --{label}-height-in."
        )

    if custom_width_in is not None and custom_height_in is not None:
        custom_size = Size(custom_width_in, custom_height_in)
        return custom_size, f"custom {format_size(custom_size)}"

    preset = presets[preset_name]
    return preset, f"{preset_name} {format_size(preset)}"


def select_fronts(fronts_dir: Path, count: int | None, *, repeat: bool, recursive: bool) -> list[Path]:
    validate_directory(fronts_dir, "Fronts directory")
    available_fronts = iter_image_files(fronts_dir, recursive=recursive)

    if not available_fronts:
        extensions = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        mode = "recursively" if recursive else "non-recursively"
        raise CliError(
            f"No supported front images found {mode} in {fronts_dir}. "
            f"Supported extensions: {extensions}"
        )

    total = len(available_fronts) if count is None else count
    if total <= 0:
        raise CliError("Count must be at least 1.")

    if total > len(available_fronts) and not repeat:
        raise CliError(
            f"Requested {total} front cards, but only {len(available_fronts)} "
            f"supported image files were found in {fronts_dir}. Use --repeat to "
            "cycle through them."
        )

    if total > len(available_fronts):
        return list(islice(cycle(available_fronts), total))
    return available_fronts[:total]


def select_backs(
    *,
    back_file: Path,
    backs_dir: Path | None,
    front_count: int,
    repeat: bool,
) -> tuple[list[Path], str]:
    if backs_dir is None:
        validate_supported_file(back_file, "Back image")
        return [back_file] * front_count, str(back_file)

    validate_directory(backs_dir, "Backs directory")
    available_backs = iter_image_files(backs_dir, recursive=False)

    if not available_backs:
        extensions = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise CliError(
            f"No supported back images found in {backs_dir}. "
            f"Supported extensions: {extensions}"
        )

    if front_count > len(available_backs) and not repeat:
        raise CliError(
            f"Need {front_count} back images for {front_count} fronts, but only "
            f"{len(available_backs)} supported back images were found in "
            f"{backs_dir}. Use --repeat to cycle through them."
        )

    if front_count > len(available_backs):
        backs = list(islice(cycle(available_backs), front_count))
    else:
        backs = available_backs[:front_count]

    return backs, str(backs_dir)


def ensure_output_parent(output_path: Path) -> None:
    parent = output_path.expanduser().resolve().parent
    if not parent.exists():
        raise CliError(f"Output directory does not exist: {parent}")


def draw_card(
    c: canvas.Canvas,
    image_path: Path,
    x_in: float,
    y_in: float,
    *,
    layout: Layout,
) -> None:
    x, y = top_left_to_pdf_xy(
        x_in,
        y_in,
        page_height_in=layout.paper.height_in,
        rect_height_in=layout.card.height_in,
    )
    c.drawImage(
        str(image_path),
        x,
        y,
        width=layout.card.width_in * inch,
        height=layout.card.height_in * inch,
        preserveAspectRatio=True,
        anchor="c",
        mask="auto",
    )


def draw_crop_marks(c: canvas.Canvas, x_in: float, y_in: float, *, layout: Layout) -> None:
    x, y = top_left_to_pdf_xy(
        x_in,
        y_in,
        page_height_in=layout.paper.height_in,
        rect_height_in=layout.card.height_in,
    )
    w = layout.card.width_in * inch
    h = layout.card.height_in * inch
    gap = 0.035 * inch
    length = 0.12 * inch

    c.saveState()
    c.setStrokeGray(0.68)
    c.setLineWidth(0.25)

    # Marks sit outside the card rectangle so they do not cover artwork.
    corners = (
        (x, y, -1, -1),
        (x, y + h, -1, 1),
        (x + w, y, 1, -1),
        (x + w, y + h, 1, 1),
    )
    for cx, cy, x_dir, y_dir in corners:
        c.line(cx + x_dir * gap, cy, cx + x_dir * (gap + length), cy)
        c.line(cx, cy + y_dir * gap, cx, cy + y_dir * (gap + length))

    c.restoreState()


def draw_slot(
    c: canvas.Canvas,
    image_path: Path,
    x_in: float,
    y_in: float,
    *,
    layout: Layout,
    crop_marks: bool,
) -> None:
    draw_card(c, image_path, x_in, y_in, layout=layout)
    if crop_marks:
        draw_crop_marks(c, x_in, y_in, layout=layout)


def make_pdf(
    *,
    fronts_dir: Path,
    back_file: Path,
    backs_dir: Path | None,
    output_path: Path,
    count: int | None,
    repeat: bool,
    recursive: bool,
    crop_marks: bool,
    offset_x_in: float,
    offset_y_in: float,
    mirror_backs: bool,
    layout: Layout,
    card_size_label: str,
    paper_size_label: str,
) -> None:
    validate_layout(layout)
    fronts = select_fronts(fronts_dir, count, repeat=repeat, recursive=recursive)
    backs, back_source = select_backs(
        back_file=back_file,
        backs_dir=backs_dir,
        front_count=len(fronts),
        repeat=repeat,
    )
    ensure_output_parent(output_path)

    c = canvas.Canvas(
        str(output_path),
        pagesize=(layout.paper.width_in * inch, layout.paper.height_in * inch),
    )

    for sheet_start in range(0, len(fronts), CARDS_PER_SHEET):
        sheet_fronts = fronts[sheet_start : sheet_start + CARDS_PER_SHEET]
        sheet_backs = backs[sheet_start : sheet_start + CARDS_PER_SHEET]
        sheet_positions = CARD_POSITIONS_IN[: len(sheet_fronts)]

        for front_path, (x_in, y_in) in zip(sheet_fronts, sheet_positions):
            draw_slot(c, front_path, x_in, y_in, layout=layout, crop_marks=crop_marks)
        c.showPage()

        for back_path, (front_x_in, front_y_in) in zip(sheet_backs, sheet_positions):
            x_in, y_in = back_slot_position(
                front_x_in,
                front_y_in,
                layout=layout,
                mirror_backs=mirror_backs,
                offset_x_in=offset_x_in,
                offset_y_in=offset_y_in,
            )
            draw_slot(c, back_path, x_in, y_in, layout=layout, crop_marks=crop_marks)
        c.showPage()

    c.save()

    sheet_count = math.ceil(len(fronts) / CARDS_PER_SHEET)
    print_summary(
        output_path=output_path,
        fronts_dir=fronts_dir,
        back_source=back_source,
        cards_printed=len(fronts),
        sheets=sheet_count,
        repeat=repeat,
        mirror_backs=mirror_backs,
        offset_x_in=offset_x_in,
        offset_y_in=offset_y_in,
        card_size_label=card_size_label,
        paper_size_label=paper_size_label,
    )


def print_summary(
    *,
    output_path: Path,
    fronts_dir: Path,
    back_source: str,
    cards_printed: int,
    sheets: int,
    repeat: bool,
    mirror_backs: bool,
    offset_x_in: float,
    offset_y_in: float,
    card_size_label: str,
    paper_size_label: str,
) -> None:
    print("PDF created successfully")
    print(f"Output path: {output_path}")
    print(f"Fronts directory: {fronts_dir}")
    print(f"Back source: {back_source}")
    print(f"Cards printed: {cards_printed}")
    print(f"Sheets: {sheets}")
    print(f"Total pages: {sheets * 2}")
    print(f"Repeat enabled: {'yes' if repeat else 'no'}")
    print(f"Backs mirrored: {'yes' if mirror_backs else 'no'}")
    print(f"Back offset: x={offset_x_in:g} in, y={offset_y_in:g} in")
    print(f"Card size: {card_size_label}")
    print(f"Paper size: {paper_size_label}")


def parse_optional_count(value: str) -> int | None:
    try:
        return int(value)
    except ValueError:
        return None


def normalize_positionals(
    positionals: list[str],
    parser: argparse.ArgumentParser,
) -> tuple[int | None, Path, Path]:
    if len(positionals) > 3:
        parser.error("Expected at most 3 positional arguments: [count] [fronts_dir] [back_file]")

    count: int | None = None
    fronts_dir = DEFAULT_FRONTS_DIR
    back_file = DEFAULT_BACK_FILE

    if not positionals:
        return count, fronts_dir, back_file

    first_as_count = parse_optional_count(positionals[0])
    if first_as_count is not None:
        count = first_as_count
        remaining = positionals[1:]
    else:
        if len(positionals) > 2:
            parser.error("When count is omitted, expected at most: [fronts_dir] [back_file]")
        remaining = positionals

    if len(remaining) >= 1:
        fronts_dir = Path(remaining[0])
    if len(remaining) == 2:
        back_file = Path(remaining[1])

    return count, fronts_dir, back_file


def add_custom_size_args(
    parser: argparse.ArgumentParser,
    *,
    prefix: str,
    label: str,
) -> None:
    parser.add_argument(
        f"--{prefix}-width-in",
        f"--{prefix}-width",
        dest=f"{prefix}_width_in",
        type=positive_float,
        default=None,
        help=f"Custom {label} width in inches. Must be used with --{prefix}-height-in.",
    )
    parser.add_argument(
        f"--{prefix}-height-in",
        f"--{prefix}-height",
        dest=f"{prefix}_height_in",
        type=positive_float,
        default=None,
        help=f"Custom {label} height in inches. Must be used with --{prefix}-width-in.",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = HelpOnErrorArgumentParser(
        description=(
            "Generate a print-ready duplex PDF from card front and back images. "
            "Positionals may be: [count] [fronts_dir] [back_file]."
        )
    )
    parser.add_argument(
        "positionals",
        nargs="*",
        metavar="ARGS",
        help="Optional count, fronts directory, and back image path.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Output PDF filename. Defaults to {DEFAULT_OUTPUT}.",
    )
    parser.add_argument(
        "--repeat",
        action="store_true",
        help="Cycle front/back images when the requested count exceeds available images.",
    )
    parser.add_argument(
        "--recursive",
        action="store_true",
        help="Search fronts_dir recursively for supported image files.",
    )
    parser.add_argument(
        "--crop-marks",
        action="store_true",
        help="Draw light crop marks outside each card boundary.",
    )
    parser.add_argument(
        "--offset-x",
        type=float,
        default=0.0,
        help="Horizontal back-page adjustment in inches. Defaults to 0.",
    )
    parser.add_argument(
        "--offset-y",
        type=float,
        default=0.0,
        help="Vertical back-page adjustment in inches. Defaults to 0.",
    )
    parser.add_argument(
        "--no-mirror-backs",
        action="store_true",
        help="Disable horizontal mirroring of back slots for long-edge duplex printing.",
    )
    parser.add_argument(
        "--backs-dir",
        type=Path,
        default=None,
        help="Directory of per-card back images. If set, back_file is ignored.",
    )
    parser.add_argument(
        "--card-size",
        type=lowercase,
        choices=sorted(CARD_SIZE_PRESETS),
        default=DEFAULT_CARD_SIZE,
        help="Card size preset: yo=59x86mm, mp=63x88mm. Defaults to yo.",
    )
    add_custom_size_args(parser, prefix="card", label="card")
    parser.add_argument(
        "--paper-size",
        type=lowercase,
        choices=sorted(PAPER_SIZE_PRESETS),
        default=DEFAULT_PAPER_SIZE,
        help="Paper size preset: na=US Letter 8.5x11in, a4=210x297mm. Defaults to na.",
    )
    add_custom_size_args(parser, prefix="paper", label="paper")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    count, fronts_dir, back_file = normalize_positionals(args.positionals, parser)

    try:
        card_size, card_size_label = resolve_size(
            preset_name=args.card_size,
            presets=CARD_SIZE_PRESETS,
            custom_width_in=args.card_width_in,
            custom_height_in=args.card_height_in,
            label="card",
        )
        paper_size, paper_size_label = resolve_size(
            preset_name=args.paper_size,
            presets=PAPER_SIZE_PRESETS,
            custom_width_in=args.paper_width_in,
            custom_height_in=args.paper_height_in,
            label="paper",
        )
    except CliError as error:
        parser.error(str(error))

    try:
        make_pdf(
            fronts_dir=fronts_dir,
            back_file=back_file,
            backs_dir=args.backs_dir,
            output_path=args.out,
            count=count,
            repeat=args.repeat,
            recursive=args.recursive,
            crop_marks=args.crop_marks,
            offset_x_in=args.offset_x,
            offset_y_in=args.offset_y,
            mirror_backs=not args.no_mirror_backs,
            layout=Layout(paper=paper_size, card=card_size),
            card_size_label=card_size_label,
            paper_size_label=paper_size_label,
        )
    except CliError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
