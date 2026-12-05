"""ORBIT automated test suite for click-choice-prefix-matching."""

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
