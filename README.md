# CardSheet PDF Generator

Generate print-ready duplex PDF sheets from card front and back images.

## Install

```powershell
python -m pip install reportlab
```

## Basic Usage

```powershell
python make_cards_pdf.py [count] [fronts_dir] [back_file] [options]
```

Defaults:

- `fronts_dir`: `fronts/`
- `back_file`: `back.png`
- output PDF: `cardsheet_print.pdf`
- card size: `yo` preset, 59 x 86 mm
- paper size: `na` preset, US Letter 8.5 x 11 in
- backs are mirrored for portrait duplex printing with flip on long edge

## Examples

```powershell
# default behavior
python make_cards_pdf.py

# print first 40 cards
python make_cards_pdf.py 40

# repeat 10 images to print 40 cards
python make_cards_pdf.py 40 fronts_10 back.png --repeat

# search fronts recursively
python make_cards_pdf.py --recursive

# draw crop marks
python make_cards_pdf.py --crop-marks

# alignment offsets for back pages, in inches
python make_cards_pdf.py --offset-x 0.03 --offset-y -0.02

# disable mirrored backs
python make_cards_pdf.py --no-mirror-backs

# larger 63 x 88 mm card preset on A4 paper
python make_cards_pdf.py --card-size mp --paper-size a4

# custom card size, in inches
python make_cards_pdf.py --card-width-in 2.5 --card-height-in 3.5

# custom paper size, in inches
python make_cards_pdf.py --paper-width-in 8.5 --paper-height-in 14

# multiple back images, naturally sorted
python make_cards_pdf.py --backs-dir backs
```

## CLI Help

```powershell
python make_cards_pdf.py --help
```

Invalid argument usage prints the same help text before the error message.

## Presets

Card sizes:

- `yo`: 59 x 86 mm
- `mp`: 63 x 88 mm

Paper sizes:

- `na`: US Letter, 8.5 x 11 in
- `a4`: 210 x 297 mm

Custom sizes override presets when both width and height are provided:

```powershell
python make_cards_pdf.py --card-width-in 2.323 --card-height-in 3.386
python make_cards_pdf.py --paper-width-in 8.27 --paper-height-in 11.69
```

## Print Testing

Before printing a full deck, generate one sheet:

```powershell
python make_cards_pdf.py 9 --out test_sheet.pdf --crop-marks
```

Print only pages `1-2` at `100%` or `Actual Size`, with duplex enabled and flip on long edge. Check front/back alignment, adjust with `--offset-x` and `--offset-y`, regenerate, then print the full PDF once the first sheet is aligned.

## Notes

Supported image extensions are `.png`, `.jpg`, and `.jpeg`. Unsupported files are ignored. Front and back images are naturally sorted, so `card2.png` comes before `card10.png`.
