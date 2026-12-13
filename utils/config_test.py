from collections.abc import Mapping
from dataclasses import Field, dataclass, field
import json
import os
from pathlib import Path
from typing import Any, Literal

import click
from click.testing import CliRunner
from extra_types.types import Nat, Prob
import pytest

from . import Config
from .config import ClickDecorator, FromDict, UnitConfig
from .test_utils import check_for_errors


@dataclass(frozen=True, kw_only=True)
class CustomFieldFromDict(FromDict):
    x: Nat
    y: Nat

    @classmethod
    def _field_from_dict(cls, field: Field, d: Mapping[str, Any]) -> Any:
        if field.name == "x":
            return abs(d["x"])
        return super()._field_from_dict(field, d)


@dataclass(frozen=True, kw_only=True)
class RequiredConfig(Config):
    required: Nat


@dataclass(frozen=True, kw_only=True)
class MutationConfig(Config):
    mutation_prob: Prob = field(default=0.5)


@dataclass(frozen=True, kw_only=True)
class ReproductionConfig(Config):
    crossover_rate: Prob = field(default=0.75)
    mutation_config: MutationConfig = field(default_factory=MutationConfig)


@dataclass(frozen=True, kw_only=True)
class RepeatedTypeConfig(Config):
    config1: MutationConfig
    config2: ReproductionConfig


type LiteralAlias = Literal["x", "y", "z"]


@dataclass(frozen=True)
class LiteralConfig(Config):
    value: Literal["a", "b", "c"]


@dataclass(frozen=True)
class LiteralAliasConfig(Config):
    value: LiteralAlias


@dataclass(frozen=True)
class FlagConfig(Config):
    flag: bool


@dataclass(frozen=True)
class OptionalConfig(Config):
    optional: int | None


@dataclass(frozen=True)
class MultipleConfig(Config):
    multiple: tuple[int, ...]


@dataclass(frozen=True, kw_only=True)
class LoggingConfig(Config):
    db_path: Path = Path("default_path")

    @classmethod
    def _get_arg_names(cls, name: str) -> tuple[str, ...]:
        if name == "db_path":
            return (cls.to_short_arg_name(name), cls.to_long_arg_name(name))
        return super()._get_arg_names(name)

    def _get_json_value(self, key: str) -> object:
        if key == "db_path":
            return os.fspath(self.db_path)
        return super()._get_json_value(key)


@dataclass(frozen=True)
class MultipleNameConfig(ClickDecorator):
    name: int

    @classmethod
    def _get_arg_names(cls, name: str) -> tuple[str, ...]:
        if name == "name":
            return ("-o", cls.to_long_arg_name(name), cls.to_long_arg_name("other_name"))
        return super()._get_arg_names(name)


@pytest.mark.parametrize(
    "typ, d, expected",
    [
        # Empty dict.
        (RequiredConfig, {}, KeyError),
        # Wrong type.
        (LoggingConfig, dict(db_path="string"), TypeError),
        # Exactly correct.
        (LoggingConfig, dict(db_path=Path("path")), LoggingConfig(db_path=Path("path"))),
        # Extra keys.
        (
            LoggingConfig,
            dict(db_path=Path("db_path"), extra_path=Path("extra_path")),
            LoggingConfig(db_path=Path("db_path")),
        ),
        # Wrong keys.
        (RequiredConfig, dict(wrong_path=Path("oops")), KeyError),
        # One layer of nesting.
        (MutationConfig, dict(mutation_prob=0.5), MutationConfig(mutation_prob=0.5)),
        # Incorrect subtype.
        (ReproductionConfig, dict(mutation_prob=1.25), TypeError),
        # Default value.
        (MutationConfig, dict(), MutationConfig()),
        # Extra key.
        (MutationConfig, dict(mutation_prob=0.1, unused=None), MutationConfig(mutation_prob=0.1)),
        # Custom field from dict.
        (CustomFieldFromDict, dict(x=3, y=4), CustomFieldFromDict(x=3, y=4)),
        (CustomFieldFromDict, dict(x=-3, y=4), CustomFieldFromDict(x=3, y=4)),
        (CustomFieldFromDict, dict(x=-3, y=-4), TypeError),
    ],
)
def test_config_from_dict[T: FromDict](
    typ: type[T], d: dict[str, Any], expected: T | type[Exception]
) -> None:
    with check_for_errors(expected):
        assert typ.from_dict(d) == expected


@pytest.mark.parametrize(
    "typ, args, expected",
    [
        # Single argument.
        (MutationConfig, ["--mutation-prob", "0.5"], MutationConfig(mutation_prob=0.5)),
        # Type error.
        (MutationConfig, ["--mutation-prob", "oops"], click.exceptions.BadParameter),
        # Prob invalid.
        (MutationConfig, ["--mutation-prob", "1.1"], TypeError),
        # Missing.
        (MutationConfig, [], MutationConfig()),
        # Unknown option.
        (MutationConfig, ["--unknown"], click.exceptions.NoSuchOption),
        # Path handling.
        (LoggingConfig, ["--db-path", "tmp.sqlite"], LoggingConfig(db_path=Path("tmp.sqlite"))),
        # Default path.
        (LoggingConfig, [], LoggingConfig(db_path=Path("default_path"))),
        # Short name.
        (LoggingConfig, ["-d", "path"], LoggingConfig(db_path=Path("path"))),
        # Single nested config default.
        (ReproductionConfig, [], ReproductionConfig()),
        # Single nested config override all.
        (
            ReproductionConfig,
            ["--mutation-prob", "0.1", "--crossover-rate", "0.5"],
            ReproductionConfig.from_kwargs(mutation_prob=0.1, crossover_rate=0.5),
        ),
        # Missing option.
        (RequiredConfig, [], click.exceptions.MissingParameter),
        # Extra argument.
        (RequiredConfig, ["arg", "--required", "15"], click.exceptions.UsageError),
        # Required option.
        (RequiredConfig, ["--required", "10"], RequiredConfig(required=10)),
        # Flag present.
        (FlagConfig, ["--flag"], FlagConfig(True)),
        # Flag absent.
        (FlagConfig, [], FlagConfig(flag=False)),
        # Invalid short flag.
        (FlagConfig, ["--f"], click.exceptions.NoSuchOption),
        # Literal config valid.
        (LiteralConfig, ["--value", "a"], LiteralConfig("a")),
        # Literal config invalid.
        (LiteralConfig, ["--value", "d"], click.exceptions.BadParameter),
        # Literal config miscased.
        (LiteralConfig, ["--value", "A"], click.exceptions.BadParameter),
        # Literal alias config valid.
        (LiteralAliasConfig, ["--value", "x"], LiteralAliasConfig("x")),
        # Literal alias config invalid.
        (LiteralAliasConfig, ["--value", "w"], click.exceptions.BadParameter),
        # Optional config omitted.
        (OptionalConfig, [], OptionalConfig(None)),
        # Optional config valid.
        (OptionalConfig, ["--optional", "7"], OptionalConfig(7)),
        # Optional config invalid.
        (OptionalConfig, ["--optional", "nan"], click.exceptions.BadParameter),
        # Multiple config omitted.
        (MultipleConfig, [], click.exceptions.BadParameter),
        # Multiple config single.
        (MultipleConfig, ["--multiple", "1"], MultipleConfig((1,))),
        # Multiple config one wrong.
        (
            MultipleConfig,
            ["--multiple", "1", "--multiple", "2", "--multiple", "three"],
            click.exceptions.BadParameter,
        ),
        # Multiple config all wrong.
        (
            MultipleConfig,
            ["--multiple", "one", "--multiple", "two", "--multiple", "three"],
            click.exceptions.BadParameter,
        ),
        # Multiple config multiple.
        (
            MultipleConfig,
            ["--multiple", "1", "--multiple", "2", "--multiple", "3"],
            MultipleConfig((1, 2, 3)),
        ),
        # Multiple names.
        (MultipleNameConfig, ["--name", "1"], MultipleNameConfig(name=1)),
        (MultipleNameConfig, ["--other-name", "2"], MultipleNameConfig(name=2)),
        (MultipleNameConfig, ["-o", "3"], MultipleNameConfig(name=3)),
        (MultipleNameConfig, ["--o", "4"], click.exceptions.NoSuchOption),
    ],
)
def test_config_from_cli[T: ClickDecorator](
    typ: type[T], args: list[str], expected: T | type[Exception]
) -> None:
    runner = CliRunner(catch_exceptions=False)
    recorded: T | None = None

    @typ.click_decorator
    def record_config(config: T) -> None:
        nonlocal recorded
        recorded = config

    with check_for_errors(expected):
        result = runner.invoke(record_config, args=args, standalone_mode=False)
        assert result.exit_code == 0
        assert recorded == expected


@pytest.mark.parametrize(
    "config, expected",
    [
        # Flat class.
        (MutationConfig, dict(mutation_prob=0.5)),
        # Repeated key.
        (RepeatedTypeConfig, dict(crossover_rate=0.75, mutation_prob=0.1)),
        # Custom value.
        (LoggingConfig(db_path=Path("db_path")), dict(db_path="db_path")),
        # Conflicting values.
        pytest.param(
            RepeatedTypeConfig(
                config1=MutationConfig.from_kwargs(mutation_prob=0.5),
                config2=ReproductionConfig.from_kwargs(mutation_prob=0.25),
            ),
            dict(),
            marks=pytest.mark.xfail(raises=ValueError),
        ),
        # Unit.
        (UnitConfig(), dict()),
    ],
)
def test_config_to_flat_dict[T: Config](config: T | type[T], expected: dict[str, Any]) -> None:
    if isinstance(config, type):
        config = config.from_dict(expected)
    assert config.to_flat_dict() == expected
    # Check this works.
    json.dumps(config.to_flat_dict())
