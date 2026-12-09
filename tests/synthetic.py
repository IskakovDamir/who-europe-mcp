"""Synthetic raw files in the layout of the WHO Mortality Database: invented numbers, never WHO's data."""

import csv
import io
import zipfile

HEADER = (
    ["Country", "Admin1", "SubDiv", "Year", "List", "Cause", "Sex", "Frmat", "IM_Frmat"]
    + [f"Deaths{n}" for n in range(1, 27)]
    + [f"IM_Deaths{n}" for n in range(1, 5)]
)


def row(
    country, year, icd_list, cause, sex, frmat, by_column, infant=("", "", "", ""), im_frmat="01", admin1="", total=None
):
    """Build one raw row; ``by_column`` maps Deaths column numbers (2 to 26) to counts, Deaths1 is their sum.

    ``total`` sets Deaths1 directly for rows in age format 09, which have no columns by age.
    """
    deaths = [""] * 26
    for n, value in by_column.items():
        deaths[n - 1] = str(value)
    deaths[0] = str(sum(by_column.values()) if total is None else total)
    return [country, admin1, "", str(year), icd_list, cause, str(sex), frmat, im_frmat, *deaths, *infant]


def zipped(name, rows):
    text = io.StringIO()
    writer = csv.writer(text)
    writer.writerow(HEADER)
    writer.writerows(rows)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, text.getvalue())
    return buffer.getvalue()
