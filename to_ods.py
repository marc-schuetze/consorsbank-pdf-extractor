#!/usr/bin/env python3
"""Convert an extractor CSV to .ods and force 2 decimals on the amount column.

LibreOffice imports the CSV amounts as numbers but formats them "Standard",
which hides trailing zeros: -300,00 is displayed as -300 and looks rounded.
The values are exact either way; only the display is patched here.

Usage: python3 to_ods.py transactions.csv [output.ods]
"""
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

# Import filter: ';' separator, '"' text delimiter, UTF-8 (76), from line 1,
# no per-column types, German locale (1031) so "-13,73" is read as a number.
INFILTER = "Text - txt - csv (StarCalc):59,34,76,1,,1031"

AMOUNT_COLUMN = 8  # 1-based position of the `amount` column in the CSV

NUMBER_STYLE = (
    '<number:number-style style:name="Namount">'
    '<number:number number:decimal-places="2" number:min-decimal-places="2" '
    'number:min-integer-digits="1" number:grouping="true"/>'
    "</number:number-style>"
    '<style:style style:name="ceAmount" style:family="table-cell" '
    'style:parent-style-name="Default" style:data-style-name="Namount"/>'
)


def csv_to_ods(csv_path, ods_path):
    csv_path, ods_path = Path(csv_path), Path(ods_path)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            [
                "soffice",
                f"-env:UserInstallation=file://{tmp}/profile",
                "--headless",
                f"--infilter={INFILTER}",
                "--convert-to", "ods",
                "--outdir", tmp,
                str(csv_path),
            ],
            check=True,
            capture_output=True,
        )
        produced = Path(tmp) / (csv_path.stem + ".ods")
        _patch_amount_format(produced, ods_path)
    return ods_path


def _patch_amount_format(src_ods, dst_ods):
    """Copy src_ods to dst_ods, giving the amount column a 0,00 cell format."""
    with zipfile.ZipFile(src_ods) as zin:
        items = [(i, zin.read(i.filename)) for i in zin.infolist()]

    columns = []

    def number_column(match):
        columns.append(match.group(0))
        if len(columns) == AMOUNT_COLUMN:
            return re.sub(
                r'table:default-cell-style-name="[^"]*"',
                'table:default-cell-style-name="ceAmount"',
                match.group(0),
            )
        return match.group(0)

    out = []
    for info, data in items:
        if info.filename == "content.xml":
            xml = data.decode("utf-8")
            xml = xml.replace(
                "<office:automatic-styles>",
                "<office:automatic-styles>" + NUMBER_STYLE,
                1,
            )
            xml = re.sub(r"<table:table-column[^>]*/>", number_column, xml)
            if len(columns) < AMOUNT_COLUMN:
                raise SystemExit(
                    f"only {len(columns)} columns in sheet, expected at least "
                    f"{AMOUNT_COLUMN}"
                )
            data = xml.encode("utf-8")
        out.append((info, data))

    with zipfile.ZipFile(dst_ods, "w", zipfile.ZIP_DEFLATED) as zout:
        for info, data in out:
            # mimetype must stay the first, uncompressed entry
            compress = zipfile.ZIP_STORED if info.filename == "mimetype" else zipfile.ZIP_DEFLATED
            zout.writestr(info, data, compress_type=compress)


def _self_check():
    """Round-trip a tiny CSV and assert the format actually landed."""
    if not shutil.which("soffice"):
        raise SystemExit("soffice not found")
    with tempfile.TemporaryDirectory() as tmp:
        csv_path = Path(tmp) / "check.csv"
        csv_path.write_text(
            "booking_date;value_date;type;pnnr;name;bic;iban;amount;purpose;source_file\n"
            "02.01.2024;02.01.2024;LASTSCHRIFT;8421;ACME;;;-300,00;miete;x.pdf\n",
            encoding="utf-8-sig",
        )
        ods = csv_to_ods(csv_path, Path(tmp) / "check.ods")
        xml = zipfile.ZipFile(ods).read("content.xml").decode("utf-8")
        assert 'office:value="-300"' in xml, "amount not imported as a number"
        assert 'style:name="Namount"' in xml, "number style missing"
        cols = re.findall(r"<table:table-column[^>]*/>", xml)
        assert 'ceAmount' in cols[AMOUNT_COLUMN - 1], "format on the wrong column"
    print("self-check ok")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--self-check":
        _self_check()
    elif len(sys.argv) in (2, 3):
        source = Path(sys.argv[1])
        target = Path(sys.argv[2]) if len(sys.argv) == 3 else source.with_suffix(".ods")
        print(csv_to_ods(source, target))
    else:
        raise SystemExit(__doc__)
