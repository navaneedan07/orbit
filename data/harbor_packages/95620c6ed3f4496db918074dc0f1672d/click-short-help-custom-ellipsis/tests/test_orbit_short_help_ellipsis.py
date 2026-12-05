"""ORBIT automated test suite for click-short-help-custom-ellipsis."""

import pytest

from click.utils import _make_default_short_help


# Criterion: AC-1
@pytest.mark.parametrize("bad_ellipsis", ["", None, 123])
def test_short_help_invalid_ellipsis_raises_value_error(bad_ellipsis):
    with pytest.raises(ValueError, match="ellipsis must be a non-empty string"):
        _make_default_short_help("Some help text", ellipsis=bad_ellipsis)


# Criterion: AC-2
def test_short_help_custom_ellipsis_truncation():
    text = "Deploy container images to production clusters quickly"
    out_unicode = _make_default_short_help(text, max_length=20, ellipsis="…")
    assert out_unicode.endswith("…")
    assert len(out_unicode) <= 20

    out_tag = _make_default_short_help(text, max_length=25, ellipsis=" [more]")
    assert out_tag.endswith(" [more]")
    assert len(out_tag) <= 25


# Criterion: AC-3
def test_short_help_tight_max_length_never_overflows():
    assert _make_default_short_help("Hello world", max_length=0) == ""
    assert _make_default_short_help("Hello world", max_length=-5) == ""
    assert _make_default_short_help("Hello world", max_length=2, ellipsis="...") == ".."
    assert _make_default_short_help("Hello world", max_length=4, ellipsis=" [more]") == " [mo"
    # Short text fitting inside max_length is returned unmodified
    assert _make_default_short_help("Hi", max_length=2, ellipsis="...") == "Hi"


# Criterion: AC-4
def test_short_help_preserves_default_sentence_and_raw_behavior():
    assert _make_default_short_help("First sentence. Second sentence.") == "First sentence."
    assert _make_default_short_help("Compare a vs. b in detail.") == "Compare a vs. b in detail."
    assert _make_default_short_help("\b\nRaw block line.") == "Raw block line."
