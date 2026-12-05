"""ORBIT automated test suite for click-int-range-step-validation."""

import pytest

import click
from click.testing import CliRunner


# Criterion: AC-1
@pytest.mark.parametrize("bad_step", [0, -1, -5, True, False, 1.5, "2"])
def test_int_range_step_invalid_init_values(bad_step):
    with pytest.raises(ValueError, match="step must be a positive integer"):
        click.IntRange(0, 10, step=bad_step)


# Criterion: AC-2
def test_int_range_step_valid_conversions_and_anchor():
    even_range = click.IntRange(0, 10, step=2)
    assert even_range.convert("0", None, None) == 0
    assert even_range.convert("4", None, None) == 4
    assert even_range.convert("10", None, None) == 10

    # Anchor defaults to min (1) when min is given
    offset_range = click.IntRange(1, 10, step=3)
    assert offset_range.convert("1", None, None) == 1
    assert offset_range.convert("4", None, None) == 4
    assert offset_range.convert("7", None, None) == 7
    assert offset_range.convert("10", None, None) == 10

    # Anchor defaults to 0 when min is None
    unbounded_min = click.IntRange(max=12, step=4)
    assert unbounded_min.convert("-8", None, None) == -8
    assert unbounded_min.convert("0", None, None) == 0
    assert unbounded_min.convert("12", None, None) == 12


# Criterion: AC-3
def test_int_range_step_unaligned_fails_with_bad_parameter():
    param_type = click.IntRange(0, 10, step=2)
    with pytest.raises(click.BadParameter, match="step 2"):
        param_type.convert("3", None, None)

    @click.command()
    @click.option("--workers", type=click.IntRange(2, 16, step=2))
    def cli(workers):
        click.echo(f"workers={workers}")

    runner = CliRunner()
    ok_res = runner.invoke(cli, ["--workers", "6"])
    assert ok_res.exit_code == 0
    assert "workers=6" in ok_res.output

    bad_res = runner.invoke(cli, ["--workers", "5"])
    assert bad_res.exit_code != 0
    assert "step 2" in bad_res.output


# Criterion: AC-4
def test_int_range_step_clamping_snaps_within_bounds():
    clamped = click.IntRange(0, 10, step=3, clamp=True)
    # 8 is closer to 9 (dist 1) than 6 (dist 2)
    assert clamped.convert("8", None, None) == 9
    # 7 is closer to 6 (dist 1) than 9 (dist 2)
    assert clamped.convert("7", None, None) == 6
    # Out of bounds above max=10 clamps to 10 then snaps to 9
    assert clamped.convert("50", None, None) == 9
    # Tie breaking favors closer to base=0: for step=2, value 3 -> 2
    tie_range = click.IntRange(0, 10, step=2, clamp=True)
    assert tie_range.convert("3", None, None) == 2

    # Impossible open range with step should still fail cleanly
    impossible = click.IntRange(0, 3, min_open=True, max_open=True, step=5, clamp=True)
    with pytest.raises(click.BadParameter):
        impossible.convert("2", None, None)


# Criterion: AC-5
def test_int_range_step_info_dict_and_repr_compat():
    default_range = click.IntRange(0, 10, clamp=True)
    assert "step" not in default_range.to_info_dict()
    assert "step=" not in repr(default_range)

    stepped = click.IntRange(0, 10, step=2)
    info = stepped.to_info_dict()
    assert info["step"] == 2
    assert "step=2" in repr(stepped)
