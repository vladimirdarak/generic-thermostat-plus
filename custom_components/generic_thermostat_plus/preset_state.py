"""Helpers for restoring persisted preset values safely."""

from collections.abc import Mapping, Sequence


def restore_unchanged_presets(
    modes: Sequence[str],
    current_values: Sequence[float | None],
    saved_modes: Sequence[str] | None,
    saved_values: Sequence[float | None] | None,
    saved_configuration: Mapping[str, float | None] | None,
    current_configuration: Mapping[str, float | None],
) -> list[float | None]:
    """Restore runtime overrides only for presets whose config did not change."""
    values = list(current_values)
    if saved_modes is None or saved_values is None or saved_configuration is None:
        return values

    for mode, value in zip(saved_modes, saved_values):
        if (
            value is not None
            and mode in modes
            and saved_configuration.get(mode) == current_configuration.get(mode)
        ):
            values[modes.index(mode)] = float(value)

    return values
