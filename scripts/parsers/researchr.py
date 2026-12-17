import re


def rows(lines, track, cycle):
    for line in lines:
        cells = [cell.strip() for cell in line.split("|")]
        if len(cells) != 3:
            continue
        when, name, what = cells
        if track and track.casefold() not in name.casefold():
            continue
        if cycle and cycle.casefold() not in what.casefold():
            continue
        yield re.sub(r"\s+new!?$", "", what, flags=re.I) + ": " + when, line
