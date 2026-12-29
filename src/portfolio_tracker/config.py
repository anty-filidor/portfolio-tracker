"""Load the application's version-controlled JSON settings."""

import json
from decimal import Decimal
from pathlib import Path
from re import Pattern
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, PositiveInt, StrictBool, ValidationError

_Name = Annotated[str, Field(min_length=1)]
_Colour = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]
_Precision = Annotated[int, Field(strict=True, ge=0, le=28)]
_Share = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
_Tolerance = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _Reconciliation(_Config):
    import_tolerance_pln: _Tolerance
    brokerage_cash_flow_tolerance_pln: _Tolerance
    brokerage_account_categories: Annotated[tuple[_Name, ...], Field(min_length=1)]


class _FundExposure(_Config):
    exposure: _Name
    pattern: Pattern[str]


class _Securities(_Config):
    stock_sectors_filename: Annotated[str, Field(pattern=r"^[^/\\]+\.json$")]
    gics_exposures: dict[Annotated[str, Field(pattern=r"^([0-9]{2}){1,4}$")], _Name]
    exposure_aliases: dict[_Name, _Name]
    fund_exposures: tuple[_FundExposure, ...]


class _BarChart(_Config):
    minimum_height_px: PositiveInt
    row_height_px: PositiveInt
    bar_band: Annotated[float, Field(gt=0, le=1, allow_inf_nan=False)]
    bar_corner_radius_px: Annotated[int, Field(ge=0)]


class _CashChart(_BarChart):
    in_bar_label_minimum_share: _Share
    label_offset_px: int
    colours: Annotated[tuple[_Colour, ...], Field(min_length=1)]


class _SecuritiesChart(_BarChart):
    label_width_px: PositiveInt
    gain_colour: _Colour
    loss_colour: _Colour
    colour_scheme: _Name


class _SecuritiesTable(_Config):
    instrument_width_px: PositiveInt
    type_width_px: PositiveInt
    exposure_width_px: PositiveInt
    value_width_px: PositiveInt
    gain_width_px: PositiveInt
    share_width_px: PositiveInt
    account_width_px: PositiveInt


class _Display(_Config):
    default_language: Literal["pl", "en"]
    default_currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
    include_ikze: StrictBool
    money_fraction_digits: _Precision
    chart_percent_fraction_digits: _Precision
    cash_chart: _CashChart
    securities_chart: _SecuritiesChart
    securities_table: _SecuritiesTable
    bond_value_height_px: PositiveInt
    bond_maturities_height_px: PositiveInt
    bond_colour_scheme: _Name
    geoportal_rcn_url: HttpUrl


class AppConfig(_Config):
    """Local paths, calculation rules and presentation settings."""

    database_path: Path
    reconciliation: _Reconciliation
    securities: _Securities
    display: _Display


def read_config(path: Path) -> AppConfig:
    """
    Load application settings from JSON and report the invalid fields.

    :param path: The application configuration file.

    :returns: The validated application settings.
    """
    try:
        content = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
        return AppConfig.model_validate(content)
    except ValidationError as error:
        issues = [
            f"{'.'.join(map(str, issue['loc'])) or 'document'}: {issue['msg']}"
            for issue in error.errors(include_input=False, include_context=False, include_url=False)
        ]
        raise ValueError(f"{path.name}\n" + "\n".join(issues)) from None
    except (OSError, ValueError):
        raise ValueError(f"{path.name}: unable to read the application JSON settings.") from None


CONFIG = read_config(Path(__file__).with_name("config.json"))
