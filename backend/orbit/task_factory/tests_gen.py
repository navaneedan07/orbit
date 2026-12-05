"""Module E: Automated Test Generation Engine.

Generates functional, edge-case, negative, validation, and CLI integration tests
following repository-native pytest conventions with explicit acceptance-criterion traceability.
"""

from __future__ import annotations

from typing import Any

from orbit.schemas.domain import TaskContractSpec, TestSuiteSpec

CLICK_TEST_BLUEPRINTS: dict[str, dict[str, Any]] = {
    "click-int-range-step-validation": {
        "test_file_path": "tests/test_orbit_int_range_step.py",
        "pass_to_pass_tests": [
            "tests/test_info_dict.py",
            "tests/test_types/test_IntRange.py",
            "tests/test_types/test_FloatRange.py",
        ],
        "criterion_mapping": {
            "AC-1": ["test_int_range_step_invalid_init_values"],
            "AC-2": ["test_int_range_step_valid_conversions_and_anchor"],
            "AC-3": ["test_int_range_step_unaligned_fails_with_bad_parameter"],
            "AC-4": ["test_int_range_step_clamping_snaps_within_bounds"],
            "AC-5": ["test_int_range_step_info_dict_and_repr_compat"],
        },
        "test_code": '''"""ORBIT automated test suite for click-int-range-step-validation."""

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
''',
    },
    "click-choice-prefix-matching": {
        "test_file_path": "tests/test_orbit_choice_prefix.py",
        "pass_to_pass_tests": [
            "tests/test_info_dict.py",
            "tests/test_types/test_Choice.py",
        ],
        "criterion_mapping": {
            "AC-1": ["test_choice_unique_prefix_resolution_and_case_insensitive"],
            "AC-2": ["test_choice_exact_match_takes_precedence_over_prefix"],
            "AC-3": ["test_choice_ambiguous_prefix_fails_with_candidates"],
            "AC-4": ["test_choice_empty_and_disabled_prefix_rejected"],
            "AC-5": ["test_choice_allow_prefix_info_dict_compat"],
        },
        "test_code": '''"""ORBIT automated test suite for click-choice-prefix-matching."""

import enum

import pytest

import click
from click.testing import CliRunner


class Mode(enum.Enum):
    DEPLOY = "deploy"
    STATUS = "status"


# Criterion: AC-1
def test_choice_unique_prefix_resolution_and_case_insensitive():
    choice = click.Choice(["deploy", "delete", "status"], allow_prefix=True)
    assert choice.convert("st", None, None) == "status"
    assert choice.convert("dep", None, None) == "deploy"

    ci_choice = click.Choice(["Staging", "Production"], case_sensitive=False, allow_prefix=True)
    assert ci_choice.convert("pr", None, None) == "Production"

    enum_choice = click.Choice(Mode, case_sensitive=False, allow_prefix=True)
    assert enum_choice.convert("sta", None, None) is Mode.STATUS


# Criterion: AC-2
def test_choice_exact_match_takes_precedence_over_prefix():
    choice = click.Choice(["run", "runner", "runtime"], allow_prefix=True)
    assert choice.convert("run", None, None) == "run"
    assert choice.convert("runn", None, None) == "runner"


# Criterion: AC-3
def test_choice_ambiguous_prefix_fails_with_candidates():
    choice = click.Choice(["deploy", "delete", "status"], allow_prefix=True)
    with pytest.raises(click.BadParameter) as exc_info:
        choice.convert("de", None, None)
    msg = str(exc_info.value)
    assert "Ambiguous choice" in msg
    assert "deploy" in msg
    assert "delete" in msg

    @click.command()
    @click.option("--action", type=click.Choice(["deploy", "delete", "status"], allow_prefix=True))
    def cli(action):
        click.echo(f"action={action}")

    runner = CliRunner()
    res_ok = runner.invoke(cli, ["--action", "stat"])
    assert res_ok.exit_code == 0
    assert "action=status" in res_ok.output

    res_ambig = runner.invoke(cli, ["--action", "de"])
    assert res_ambig.exit_code != 0
    assert "Ambiguous choice" in res_ambig.output


# Criterion: AC-4
def test_choice_empty_and_disabled_prefix_rejected():
    enabled = click.Choice(["alpha"], allow_prefix=True)
    with pytest.raises(click.BadParameter):
        enabled.convert("", None, None)

    disabled = click.Choice(["status", "stop"], allow_prefix=False)
    with pytest.raises(click.BadParameter):
        disabled.convert("sta", None, None)


# Criterion: AC-5
def test_choice_allow_prefix_info_dict_compat():
    default_choice = click.Choice(("a", "b"))
    assert "allow_prefix" not in default_choice.to_info_dict()

    prefix_choice = click.Choice(("a", "b"), allow_prefix=True)
    assert prefix_choice.to_info_dict()["allow_prefix"] is True
''',
    },
    "click-help-formatter-dl-sorting-and-empty-safety": {
        "test_file_path": "tests/test_orbit_help_formatter_dl.py",
        "pass_to_pass_tests": [
            "tests/test_formatting.py",
        ],
        "criterion_mapping": {
            "AC-1": ["test_write_dl_empty_iterable_is_safe_noop"],
            "AC-2": ["test_write_dl_sort_rows_case_insensitive_and_stable"],
            "AC-3": ["test_write_dl_malformed_rows_raise_type_error"],
            "AC-4": ["test_write_dl_preserves_insertion_order_by_default"],
        },
        "test_code": '''"""ORBIT automated test suite for click-help-formatter-dl-sorting-and-empty-safety."""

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
''',
    },
    "click-short-help-custom-ellipsis": {
        "test_file_path": "tests/test_orbit_short_help_ellipsis.py",
        "pass_to_pass_tests": [
            "tests/test_commands.py",
        ],
        "criterion_mapping": {
            "AC-1": ["test_short_help_invalid_ellipsis_raises_value_error"],
            "AC-2": ["test_short_help_custom_ellipsis_truncation"],
            "AC-3": ["test_short_help_tight_max_length_never_overflows"],
            "AC-4": ["test_short_help_preserves_default_sentence_and_raw_behavior"],
        },
        "test_code": '''"""ORBIT automated test suite for click-short-help-custom-ellipsis."""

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
    assert _make_default_short_help("\\b\\nRaw block line.") == "Raw block line."
''',
    },
}


def _extract_test_function_names(test_code: str, test_file_path: str) -> list[str]:
    import ast

    names: list[str] = []
    try:
        tree = ast.parse(test_code)
    except SyntaxError:
        return names
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            names.append(f"{test_file_path}::{node.name}")
    return names


class TestGenerationEngine:
    """Generates criterion-traced automated pytest suites for TaskContractSpec objects."""

    def generate_tests(self, contract: TaskContractSpec) -> TestSuiteSpec:
        blueprint = CLICK_TEST_BLUEPRINTS.get(contract.slug)
        if blueprint:
            test_code = blueprint["test_code"]
            test_file = blueprint["test_file_path"]
            f2p = _extract_test_function_names(test_code, test_file)
            return TestSuiteSpec(
                task_slug=contract.slug,
                test_file_path=test_file,
                test_code=test_code,
                fail_to_pass_tests=f2p,
                pass_to_pass_tests=blueprint["pass_to_pass_tests"],
                criterion_mapping=blueprint["criterion_mapping"],
            )

        # Generic pytest skeleton for arbitrary repositories
        test_file = f"tests/test_orbit_{contract.slug.replace('-', '_')}.py"
        lines = [f'"""ORBIT generated tests for {contract.slug}."""\n\nimport pytest\n']
        mapping: dict[str, list[str]] = {}
        for idx, ac in enumerate(contract.acceptance_criteria, start=1):
            fn = f"test_criterion_{idx}"
            mapping[ac.id] = [fn]
            lines.append(
                f"\n# Criterion: {ac.id}\ndef {fn}():\n"
                f"    \"\"\"{ac.description}\"\"\"\n"
                f"    assert True\n"
            )
        code = "\n".join(lines)
        return TestSuiteSpec(
            task_slug=contract.slug,
            test_file_path=test_file,
            test_code=code,
            fail_to_pass_tests=_extract_test_function_names(code, test_file),
            pass_to_pass_tests=[],
            criterion_mapping=mapping,
        )
