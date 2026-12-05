"""ORBIT automated test suite for click-help-formatter-dl-sorting-and-empty-safety."""

import pytest

import click


# Criterion: AC-1
def test_write_dl_empty_iterable_is_safe_noop():
    fmt = click.HelpFormatter(width=80)
    fmt.write_dl([])
    assert fmt.getvalue() == ""

    fmt.write_dl(row for row in [])
    assert fmt.getvalue() == ""


# Criterion: AC-2
def test_write_dl_sort_rows_case_insensitive_and_stable():
    fmt = click.HelpFormatter(width=80)
    rows = [
        ("--zeta", "Last alphabetically"),
        ("-b, --beta", "Second entry"),
        ("/Alpha", "First entry with slash prefix"),
        ("--BETA", "Second entry tie"),
    ]
    fmt.write_dl(rows, sort_rows=True)
    output = fmt.getvalue()
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    assert lines[0].startswith("/Alpha")
    assert lines[1].startswith("-b, --beta")
    assert lines[2].startswith("--BETA")
    assert lines[3].startswith("--zeta")


# Criterion: AC-3
@pytest.mark.parametrize(
    "bad_rows",
    [
        [("only_one",)],
        [("--ok", "fine"), ("too", "many", "cols")],
        [()],
    ],
)
def test_write_dl_malformed_rows_raise_type_error(bad_rows):
    fmt = click.HelpFormatter(width=80)
    with pytest.raises(TypeError, match="Expected two columns for definition list"):
        fmt.write_dl(bad_rows)


# Criterion: AC-4
def test_write_dl_preserves_insertion_order_by_default():
    fmt = click.HelpFormatter(width=80)
    fmt.write_dl([("--zeta", "z desc"), ("--alpha", "a desc")])
    lines = [line.strip() for line in fmt.getvalue().splitlines() if line.strip()]
    assert lines[0].startswith("--zeta")
    assert lines[1].startswith("--alpha")
