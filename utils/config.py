from collections.abc import Callable, Iterable, Mapping
import contextlib
import dataclasses
from dataclasses import Field, dataclass
import operator
from pathlib import Path
import sys
import types
import typing
from typing import Any, Self, cast

import click
from extra_types.type_utils import strict_cast
import more_itertools as mit

if sys.version_info >= (3, 15):
    from typing import TypeForm
else:
    from typing_extensions import TypeForm


@dataclass(frozen=True)
class FromDict:
    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> Self:
        """
        Convert a flat dictionary to a nested dataclass.

        Any subclasses of `FromDict` will call this method recursively.
        For all other fields, it will look up the value in the given mapping.
        All subclasses must also be frozen dataclasses.

        If a value is not found, either the default will be used or it will raise a `KeyError`.
        Fields with `default_factory` are currently treated as having no default.

        If two fields have the same name, they are given the same value from the mapping.
        Unused keys are ignored.

        To override the behavior for a field, change the `_field_from_dict` method.
        """
        return cls(
            **{field.name: cls._field_from_dict(field, d) for field in dataclasses.fields(cls)}
        )

    @classmethod
    def from_kwargs(cls, **kwargs: Any) -> Self:
        """
        Build a nested object from its kwargs.
        This calls `from_dict` internally.
        """
        return cls.from_dict(kwargs)

    @classmethod
    def _field_from_dict(cls, field: Field, d: Mapping[str, Any]) -> Any:
        typ = strict_cast(TypeForm[Any], field.type)
        if isinstance(typ, type) and issubclass(typ, FromDict):
            return typ.from_dict(d)
        if field.name not in d and field.default != dataclasses.MISSING:
            return field.default
        return strict_cast(typ, d[field.name])


@dataclass(frozen=True)
class ToFlatDict:
    def to_flat_dict(self) -> dict[str, Any]:
        """
        Convert an object to a dictionary without nested values.

        If a field contains a `ToFlatDict`, this method is called recursively.
        Otherwise, it is possible to have nesting with fields that contain dictionaries.
        Sequences currently not expanded or flattened.
        If there are keys with the same name, they are expected to have the same value (or a `ValueError` is raised).

        To override the behavior for a key, change the `_get_json_value` method.
        """
        d: dict[str, Any] = {}
        for field in dataclasses.fields(self):
            value = self._get_json_value(field.name)
            extra = value.to_flat_dict() if isinstance(value, ToFlatDict) else {field.name: value}
            for key, value in extra.items():
                if d.get(key, value) != value:
                    raise ValueError(
                        f"Conflicting values for key {key!r} ({value!r} and {d[key]!r})"
                    )
                d[key] = value
        return d

    def _get_json_value(self, key: str) -> object:
        return getattr(self, key)


class ClickDecorator(FromDict):
    @classmethod
    def click_decorator(cls, command: Callable[[Self], None]) -> click.Command:
        """
        Decorate a function accepting a `ClickDecorator` as a click command.

        Example:
        ```python

        class MainConfig(ClickDecorator):
            ...

        @MainConfig.click_decorator
        def main(config: MainConfig) -> None:
            ...

        if __name__ == "__main__":
            main()
        ```

        This feature is not complete, and will hopefully support more patterns in the future.

        It is possible to override the options given for a field by overriding `_option_overrides`.
        These are passed into `click.option`.
        To override the argument names, override `_get_arg_names`, and ensure that the first long argument name is `ClickDecorator.to_long_arg_name(name).`
        The new options take precedence over existing ones, but both are combined.

        If two fields have the same name, only the overrides for the first one are used and they receive the same value.
        """

        def decorated_run_command(**kwargs: Any) -> None:
            return command(cls.from_dict(kwargs))

        run_command = decorated_run_command

        for option in map(
            operator.itemgetter(1), mit.unique_everseen(cls._options(), key=operator.itemgetter(0))
        ):
            run_command = option(run_command)

        return click.command(context_settings=dict(show_default=True))(run_command)

    @classmethod
    def _options(cls) -> Iterable[tuple[str, Callable[[Callable], Callable]]]:
        return mit.flatten(cls._options_for_field(field) for field in dataclasses.fields(cls))

    @classmethod
    def _options_for_field(
        cls, field: Field
    ) -> Iterable[tuple[str, Callable[[Callable], Callable]]]:
        typ = strict_cast(TypeForm[Any], field.type)
        if isinstance(typ, type) and issubclass(typ, Config):
            yield from typ._options()
        else:
            option_kwargs: dict[str, Any] = cls._options_for_type(typ)
            if field.default == dataclasses.MISSING:
                if "required" not in option_kwargs and not option_kwargs.get("is_flag"):
                    option_kwargs["required"] = True
            else:
                option_kwargs["default"] = field.default
            option_kwargs |= cls._option_overrides(field)
            arg_names = cls._get_arg_names(field.name)
            yield (field.name, click.option(*arg_names, **option_kwargs))

    @classmethod
    def _resolve_type(cls, typ: TypeForm[Any]) -> TypeForm[Any]:
        while isinstance(typ, typing.TypeAliasType):
            typ = strict_cast(TypeForm[Any], typ.__value__)  # type: ignore[unreachable]
        if (origin := typing.get_origin(typ)) is not None and (
            args := typing.get_args(typ)
        ) is not None:
            args = tuple(cls._resolve_type(arg) for arg in args)
            typ = (
                cast(TypeForm[Any], typing.Union[args])  # ruff: ignore[non-pep604-annotation-union]
                if origin is types.UnionType
                else origin[args]
            )
        return typ

    @classmethod
    def _options_for_type(cls, typ: TypeForm[Any]) -> dict[str, Any]:
        typ = cls._resolve_type(typ)
        option_kwargs: dict[str, Any] = dict()
        if (
            typing.get_origin(typ) is tuple
            and len(typing.get_args(typ)) == 2
            and typing.get_args(typ)[1] is ...
        ):
            with contextlib.suppress(ValueError):
                [typ, ellipsis] = typing.get_args(typ)
                if ellipsis is ...:
                    option_kwargs["multiple"] = True
        if (none_union := cls._get_none_union(typ)) is not None:
            typ = none_union
            option_kwargs["required"] = False
        if typing.get_origin(typ) is typing.Literal:
            typ = cast(TypeForm[Any], click.Choice(typing.get_args(typ)))
        if typ is Path:
            typ = cast(TypeForm[Any], click.Path(path_type=Path))
        if typ is bool:
            option_kwargs["is_flag"] = True
        else:
            option_kwargs["type"] = typ
        return option_kwargs

    @classmethod
    def _get_none_union[T](cls, t: TypeForm[T]) -> TypeForm[T] | None:
        origin = typing.get_origin(t)
        args = typing.get_args(t)
        if origin is typing.Union and types.NoneType in args:
            return typing.Union[tuple(arg for arg in args if arg != types.NoneType)]  # ruff: ignore[non-pep604-annotation-union]
        return None

    @classmethod
    def _option_overrides(cls, field: Field) -> dict[str, Any]:
        return {}

    @classmethod
    def _get_arg_names(cls, name: str) -> tuple[str, ...]:
        return (cls.to_long_arg_name(name),)

    @classmethod
    def to_long_arg_name(cls, name: str) -> str:
        """
        Convert a variable name to a long arg name.
        For example, `mutation_prob` becomes `--mutation-prob`.
        """
        return "--" + name.replace("_", "-")

    @classmethod
    def to_short_arg_name(cls, name: str) -> str:
        """
        Convert a variable name to a short arg name.
        For example, `mutation_prob` becomes `-m`.
        """
        return "-" + name[:1]


@dataclass(frozen=True)
class Config(ClickDecorator, FromDict, ToFlatDict):
    """
    A parent class for configurations.
    It supports: argument parsing with click; building from a dictionary (or mapping); converting to a flat dictionary.
    All `Config` subclasses must be frozen dataclasses.
    """


@dataclass(frozen=True)
class UnitConfig(Config): ...
