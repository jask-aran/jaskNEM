from __future__ import annotations

from typing import Iterable

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


DEFAULT_DISPATCH_COLORS = [
    "#1f77b4",
    "#ff7f0e",
    "#2ca02c",
    "#d62728",
    "#9467bd",
    "#8c564b",
    "#e377c2",
    "#7f7f7f",
    "#bcbd22",
    "#17becf",
]

OUTCOME_TYPE_COLORS = {
    "solar": "#f2c94c",
    "brown_coal": "#8c564b",
    "black_coal": "#4e79a7",
    "ccgt": "#e15759",
    "ocgt": "#f28e2b",
    "scarcity": "#b07aa1",
    "bess": "#59a14f",
}


def _snapshot_hours(network) -> pd.Series:
    weights = network.snapshot_weightings.objective
    if not isinstance(weights, pd.Series):
        weights = pd.Series(weights, index=network.snapshots, dtype=float)
    else:
        weights = weights.astype(float)
    return weights


def _shade_price_windows(axes, price_series: pd.Series, threshold: float) -> None:
    mask = (price_series <= threshold).astype(bool)
    starts = mask & ~mask.shift(1, fill_value=False)
    stops = mask & ~mask.shift(-1, fill_value=False)
    freq = price_series.index.freq
    if freq is None and len(price_series.index) > 1:
        freq = price_series.index[1] - price_series.index[0]
    if freq is None:
        return

    for start, stop in zip(price_series.index[starts], price_series.index[stops], strict=False):
        start_dt = start.to_pydatetime()
        stop_dt = (stop + freq).to_pydatetime()
        for axis in axes:
            axis.axvspan(start_dt, stop_dt, color="#d62728", alpha=0.08, lw=0)


def _plot_dispatch_panel(
    dispatch_ax,
    *,
    network,
    x,
    dispatch_order,
    storage_name,
    dispatch_colors,
    dispatch_title,
    legend_title,
    legend_ncols,
    legend_loc,
    legend_bbox,
    figure_legend,
    fig,
):
    dispatch = network.generators_t.p[dispatch_order].clip(lower=0.0).copy()
    legend_handles = None
    legend_labels = None

    if storage_name is not None and storage_name in network.storage_units.index:
        dispatch["BESS discharge"] = network.storage_units_t.p_dispatch[storage_name].clip(lower=0.0)

    stack_handles = dispatch_ax.stackplot(
        x,
        *[dispatch[column].to_numpy() for column in dispatch.columns],
        labels=dispatch.columns,
        colors=list(dispatch_colors or DEFAULT_DISPATCH_COLORS)[: len(dispatch.columns)],
        alpha=0.95,
    )
    legend_handles = list(stack_handles)
    legend_labels = list(dispatch.columns)

    if storage_name is not None and storage_name in network.storage_units.index:
        charge = network.storage_units_t.p_store[storage_name].clip(lower=0.0)
        charge_handle = dispatch_ax.fill_between(
            x,
            0.0,
            -charge.to_numpy(),
            color="#4c78a8",
            alpha=0.30,
            label="BESS charge",
        )
        legend_handles.append(charge_handle)
        legend_labels.append("BESS charge")

    dispatch_ax.axhline(0.0, color="black", linewidth=0.8, alpha=0.6)
    dispatch_ax.set_title(dispatch_title or "Dispatch")
    dispatch_ax.set_ylabel("Dispatch (MW)")
    dispatch_ax.grid(axis="y", alpha=0.2)

    if figure_legend:
        fig.legend(
            legend_handles,
            legend_labels,
            title=legend_title,
            ncols=legend_ncols,
            loc=legend_loc,
            bbox_to_anchor=legend_bbox,
            frameon=True,
        )
    else:
        dispatch_ax.legend(
            title=legend_title,
            ncols=legend_ncols,
            loc=legend_loc,
            bbox_to_anchor=legend_bbox,
        )


def _plot_price_panel(
    price_ax,
    *,
    x,
    price_series,
    price_title,
    price_color,
    price_plot_style,
    price_ylim,
):
    if price_plot_style == "step":
        price_ax.step(x, price_series.to_numpy(), where="post", color=price_color, linewidth=1.8)
    else:
        price_ax.plot(x, price_series.to_numpy(), color=price_color, linewidth=1.5)
    price_ax.set_title(price_title or "Shadow Price")
    price_ax.set_ylabel("Price ($/MWh)")
    if price_ylim is not None:
        price_ax.set_ylim(*price_ylim)
    price_ax.grid(axis="y", alpha=0.2)


def _format_time_axis(axis, *, date_tick_interval_hours, date_format):
    axis.set_xlabel("Snapshot")
    if date_tick_interval_hours is not None:
        axis.xaxis.set_major_locator(mdates.HourLocator(interval=date_tick_interval_hours))
    axis.xaxis.set_major_formatter(mdates.DateFormatter(date_format))
    axis.tick_params(axis="x", labelrotation=0)


def build_dispatch_price_figure(
    network,
    *,
    dispatch_order=None,
    panels: tuple[str, ...] = ("dispatch", "price"),
    layout: str = "stacked",
    storage_name: str | None = None,
    price_bus: str = "NEM",
    near_zero_price_threshold: float | None = None,
    title: str | None = None,
    dispatch_title: str | None = None,
    price_title: str | None = None,
    price_title_full: str | None = None,
    price_title_zoom: str | None = None,
    soc_title: str | None = None,
    dispatch_colors: Iterable[str] | None = None,
    price_color: str = "#b22222",
    price_plot_style: str = "line",
    price_ylim: tuple[float, float] | None = None,
    price_ylim_zoom: tuple[float, float] | None = None,
    legend_title: str = "Asset",
    legend_ncols: int = 4,
    legend_loc: str = "upper center",
    legend_bbox: tuple[float, float] | None = None,
    figure_legend: bool = False,
    figsize: tuple[float, float] | None = None,
    date_tick_interval_hours: int | None = None,
    date_format: str = "%d\n%H",
):
    panel_list = list(panels)
    axes_count = len(panel_list)
    if axes_count == 0:
        raise ValueError("panels must include at least one of dispatch, price, soc")

    if "soc" in panel_list:
        if storage_name is None or storage_name not in network.storage_units.index:
            raise ValueError("storage_name must reference an existing StorageUnit when soc panel is requested")

    if "price" in panel_list and price_bus not in network.buses_t.marginal_price.columns:
        raise ValueError(f"price_bus={price_bus!r} not found in network.buses_t.marginal_price")

    if "dispatch" in panel_list and dispatch_order is None:
        raise ValueError("dispatch_order is required when a dispatch panel is requested")

    x = network.snapshots.to_pydatetime()
    price_series = network.buses_t.marginal_price[price_bus] if "price" in panel_list else None

    if layout == "stacked":
        fig, axes = plt.subplots(
            axes_count,
            1,
            figsize=figsize or (16, 3 + 2.6 * axes_count),
            sharex=True,
        )
        axes = np.atleast_1d(axes)
        axis_by_panel = dict(zip(panel_list, axes, strict=False))

        if "dispatch" in axis_by_panel:
            _plot_dispatch_panel(
                axis_by_panel["dispatch"],
                network=network,
                x=x,
                dispatch_order=dispatch_order,
                storage_name=storage_name,
                dispatch_colors=dispatch_colors,
                dispatch_title=dispatch_title,
                legend_title=legend_title,
                legend_ncols=legend_ncols,
                legend_loc=legend_loc,
                legend_bbox=legend_bbox,
                figure_legend=figure_legend,
                fig=fig,
            )

        if "price" in axis_by_panel:
            _plot_price_panel(
                axis_by_panel["price"],
                x=x,
                price_series=price_series,
                price_title=price_title,
                price_color=price_color,
                price_plot_style=price_plot_style,
                price_ylim=price_ylim,
            )

        if "soc" in axis_by_panel:
            soc_ax = axis_by_panel["soc"]
            soc = network.storage_units_t.state_of_charge[storage_name]
            soc_ax.plot(x, soc.to_numpy(), color="#1f77b4", linewidth=2.2)
            soc_ax.fill_between(x, soc.to_numpy(), 0.0, color="#1f77b4", alpha=0.08)
            soc_ax.set_title(soc_title or "State of Charge")
            soc_ax.set_ylabel("SOC (MWh)")
            soc_ax.set_ylim(
                0,
                max(
                    float(network.storage_units.at[storage_name, "p_nom"])
                    * float(network.storage_units.at[storage_name, "max_hours"]),
                    1.0,
                ),
            )
            soc_ax.grid(axis="y", alpha=0.2)

        if near_zero_price_threshold is not None and price_series is not None:
            _shade_price_windows(axes, price_series, near_zero_price_threshold)

        _format_time_axis(
            axes[-1],
            date_tick_interval_hours=date_tick_interval_hours,
            date_format=date_format,
        )
    elif layout == "dispatch_price_zoom":
        if tuple(panel_list) != ("dispatch", "price"):
            raise ValueError("layout='dispatch_price_zoom' requires panels=('dispatch', 'price')")
        if storage_name is not None:
            raise ValueError("layout='dispatch_price_zoom' does not support storage panels")

        fig = plt.figure(figsize=figsize or (18, 8.2))
        grid = fig.add_gridspec(2, 2, height_ratios=[2.3, 1.5], hspace=0.28, wspace=0.18)
        dispatch_ax = fig.add_subplot(grid[0, :])
        price_ax_full = fig.add_subplot(grid[1, 0], sharex=dispatch_ax)
        price_ax_zoom = fig.add_subplot(grid[1, 1], sharex=dispatch_ax)
        axes = np.array([dispatch_ax, price_ax_full, price_ax_zoom], dtype=object)

        _plot_dispatch_panel(
            dispatch_ax,
            network=network,
            x=x,
            dispatch_order=dispatch_order,
            storage_name=None,
            dispatch_colors=dispatch_colors,
            dispatch_title=dispatch_title,
            legend_title=legend_title,
            legend_ncols=legend_ncols,
            legend_loc=legend_loc,
            legend_bbox=legend_bbox,
            figure_legend=figure_legend,
            fig=fig,
        )
        _plot_price_panel(
            price_ax_full,
            x=x,
            price_series=price_series,
            price_title=price_title_full or price_title or "Shadow Price — Full",
            price_color=price_color,
            price_plot_style=price_plot_style,
            price_ylim=price_ylim,
        )
        _plot_price_panel(
            price_ax_zoom,
            x=x,
            price_series=price_series,
            price_title=price_title_zoom or "Shadow Price — Zoom",
            price_color=price_color,
            price_plot_style=price_plot_style,
            price_ylim=price_ylim_zoom,
        )
        price_ax_zoom.tick_params(axis="y", labelleft=True)

        if near_zero_price_threshold is not None and price_series is not None:
            _shade_price_windows(axes, price_series, near_zero_price_threshold)

        _format_time_axis(
            price_ax_full,
            date_tick_interval_hours=date_tick_interval_hours,
            date_format=date_format,
        )
        _format_time_axis(
            price_ax_zoom,
            date_tick_interval_hours=date_tick_interval_hours,
            date_format=date_format,
        )
        dispatch_ax.tick_params(axis="x", labelbottom=False)
    else:
        raise ValueError(f"Unsupported layout={layout!r}")

    if title is not None:
        fig.suptitle(title, y=0.98)
        if layout == "dispatch_price_zoom":
            fig.subplots_adjust(top=0.90)
        else:
            fig.subplots_adjust(top=0.90, hspace=0.22)
    else:
        if layout == "dispatch_price_zoom":
            fig.subplots_adjust(left=0.07, right=0.98, bottom=0.08)
        else:
            fig.tight_layout()

    return fig


def build_market_outcomes_tables(
    network,
    *,
    dispatch_order,
    thermal_units=None,
    storage_name: str | None = None,
    demand_name: str = "Demand",
    price_bus: str = "NEM",
):
    weights = _snapshot_hours(network)
    price = network.buses_t.marginal_price[price_bus]
    demand = network.loads_t.p[demand_name]
    total_demand_mwh = (demand * weights).sum()

    def safe_div(num, den):
        return num / den if den and abs(den) > 1e-12 else float("nan")

    asset_rows = []
    for asset in dispatch_order:
        dispatch_mw = network.generators_t.p[asset].clip(lower=0.0)
        dispatched_mwh = (dispatch_mw * weights).sum()
        capacity_mw = float(network.generators.at[asset, "p_nom"])
        gross_revenue = (dispatch_mw * price * weights).sum()
        marginal_cost = float(network.generators.at[asset, "marginal_cost"])
        variable_cost = (dispatch_mw * marginal_cost * weights).sum()
        gross_margin = gross_revenue - variable_cost
        asset_rows.append(
            {
                "asset": asset,
                "type": network.generators.at[asset, "carrier"],
                "capacity_mw": capacity_mw,
                "dispatched_mwh": dispatched_mwh,
                "charge_mwh": float("nan"),
                "share_of_total_demand_pct": safe_div(dispatched_mwh, total_demand_mwh) * 100.0,
                "active_hours": (dispatch_mw > 0).mul(weights, axis=0).sum(),
                "charge_hours": float("nan"),
                "average_dispatch_mw": dispatch_mw.mean(),
                "average_loading": safe_div(dispatch_mw.mean(), capacity_mw),
                "realized_sell_price_aud_per_mwh": safe_div(gross_revenue, dispatched_mwh),
                "gross_revenue_aud": gross_revenue,
                "variable_cost_aud": variable_cost,
                "charging_cost_aud": float("nan"),
                "gross_margin_aud": gross_margin,
                "margin_aud_per_mwh": safe_div(gross_margin, dispatched_mwh),
            }
        )

    if storage_name is not None and storage_name in network.storage_units.index:
        charge = network.storage_units_t.p_store[storage_name].clip(lower=0.0)
        discharge = network.storage_units_t.p_dispatch[storage_name].clip(lower=0.0)
        dispatched_mwh = (discharge * weights).sum()
        charge_mwh = (charge * weights).sum()
        gross_revenue = (discharge * price * weights).sum()
        charging_cost = (charge * price * weights).sum()
        gross_margin = gross_revenue - charging_cost
        capacity_mw = float(network.storage_units.at[storage_name, "p_nom"])
        asset_rows.append(
            {
                "asset": storage_name,
                "type": "bess",
                "capacity_mw": capacity_mw,
                "dispatched_mwh": dispatched_mwh,
                "charge_mwh": charge_mwh,
                "share_of_total_demand_pct": safe_div(dispatched_mwh, total_demand_mwh) * 100.0,
                "active_hours": (discharge > 0).mul(weights, axis=0).sum(),
                "charge_hours": (charge > 0).mul(weights, axis=0).sum(),
                "average_dispatch_mw": discharge.mean(),
                "average_loading": safe_div(discharge.mean(), capacity_mw),
                "realized_sell_price_aud_per_mwh": safe_div(gross_revenue, dispatched_mwh),
                "gross_revenue_aud": gross_revenue,
                "variable_cost_aud": 0.0,
                "charging_cost_aud": charging_cost,
                "gross_margin_aud": gross_margin,
                "margin_aud_per_mwh": safe_div(gross_margin, dispatched_mwh),
            }
        )

    dispatch_outcomes = pd.DataFrame(asset_rows).sort_values(
        "gross_margin_aud", ascending=False
    ).reset_index(drop=True)

    generator_cols = [f"{name.lower().replace(' ', '_')}_mw" for name in dispatch_order]
    results = pd.concat(
        [
            demand.rename("demand_mw"),
            price.rename("shadow_price_per_mwh"),
            network.generators_t.p[dispatch_order].rename(columns=lambda name: f"{name.lower().replace(' ', '_')}_mw"),
        ],
        axis=1,
    )

    market_totals = pd.DataFrame(
        {
            "metric": [
                "Total demand (MWh)",
                "Total generator supply (MWh)",
                "Total BESS discharge (MWh)",
                "Total BESS charge (MWh)",
                "Average shadow price ($/MWh)",
                "Peak shadow price ($/MWh)",
            ],
            "value": [
                total_demand_mwh,
                (results[generator_cols].multiply(weights, axis=0)).sum().sum(),
                dispatch_outcomes.loc[dispatch_outcomes["type"] == "bess", "dispatched_mwh"].sum(),
                dispatch_outcomes.loc[dispatch_outcomes["type"] == "bess", "charge_mwh"].sum(),
                price.mean(),
                price.max(),
            ],
        }
    )
    return dispatch_outcomes, market_totals


def build_storage_diagnostics(
    network,
    *,
    storage_name: str,
    price_bus: str = "NEM",
    high_price_threshold: float | None = None,
) -> pd.DataFrame:
    if storage_name not in network.storage_units.index:
        raise ValueError("storage_name must reference an existing StorageUnit")

    weights = _snapshot_hours(network)
    charge = network.storage_units_t.p_store[storage_name].clip(lower=0.0)
    discharge = network.storage_units_t.p_dispatch[storage_name].clip(lower=0.0)
    soc = network.storage_units_t.state_of_charge[storage_name]
    price = network.buses_t.marginal_price[price_bus]

    total_charged = (charge * weights).sum()
    total_discharged = (discharge * weights).sum()
    rt_efficiency = total_discharged / total_charged if total_charged > 0 else 0.0
    arbitrage_value = (discharge * price * weights).sum() - (charge * price * weights).sum()

    power_capacity = float(network.storage_units.at[storage_name, "p_nom"])
    energy_capacity = power_capacity * float(network.storage_units.at[storage_name, "max_hours"])
    full_cycles = total_discharged / energy_capacity if energy_capacity > 0 else 0.0
    near_full_hours = (soc >= 0.95 * energy_capacity).mul(weights, axis=0).sum()
    high_discharge_hours = (discharge >= 0.75 * power_capacity).mul(weights, axis=0).sum()

    threshold = (
        high_price_threshold
        if high_price_threshold is not None
        else max(120.0, float(price.quantile(0.95)))
    )
    discharge_high_price_mwh = (discharge[price >= threshold] * weights[price >= threshold]).sum()
    high_price_discharge_share = (
        discharge_high_price_mwh / total_discharged if total_discharged > 0 else 0.0
    )

    return pd.DataFrame(
        [
            {
                "storage": storage_name,
                "total_charged_mwh": round(total_charged, 1),
                "total_discharged_mwh": round(total_discharged, 1),
                "rt_efficiency_realised": round(rt_efficiency, 4),
                "arbitrage_value_aud": round(arbitrage_value, 0),
                "full_equivalent_cycles": round(full_cycles, 3),
                "hours_near_full_soc": round(near_full_hours, 2),
                "hours_high_discharge": round(high_discharge_hours, 2),
                "high_price_threshold_aud_per_mwh": round(threshold, 2),
                "discharge_mwh_above_high_price_threshold": round(discharge_high_price_mwh, 1),
                "share_of_discharge_above_high_price_threshold": round(high_price_discharge_share, 4),
            }
        ]
    )


def build_scenario_kpi_summary(
    *,
    status: str,
    condition: str,
    demand_series: pd.Series,
    market_totals: pd.DataFrame,
    extra_metrics: list[tuple[str, object]] | None = None,
) -> pd.DataFrame:
    totals_lookup = market_totals.set_index("metric")["value"].to_dict()
    rows: list[dict[str, object]] = [
        {"metric": "Solve status", "value": status},
        {"metric": "Termination condition", "value": condition},
        {"metric": "Average demand (MW)", "value": float(demand_series.mean())},
        {
            "metric": "Average shadow price ($/MWh)",
            "value": float(totals_lookup.get("Average shadow price ($/MWh)", float("nan"))),
        },
        {
            "metric": "Peak shadow price ($/MWh)",
            "value": float(totals_lookup.get("Peak shadow price ($/MWh)", float("nan"))),
        },
    ]

    for metric, value in extra_metrics or []:
        rows.append({"metric": metric, "value": value})

    summary = pd.DataFrame(rows)
    numeric_mask = summary["value"].map(lambda value: isinstance(value, (int, float, np.floating)))
    summary.loc[numeric_mask, "value"] = summary.loc[numeric_mask, "value"].astype(float).round(1)
    return summary


def build_market_outcomes_dashboard(
    dispatch_outcomes_df: pd.DataFrame,
    *,
    title: str | None = None,
    figsize: tuple[float, float] = (18, 6),
):
    asset_order = dispatch_outcomes_df["asset"].tolist()
    y = list(range(len(asset_order)))
    bar_colors = [OUTCOME_TYPE_COLORS.get(asset_type, "#7f7f7f") for asset_type in dispatch_outcomes_df["type"]]

    def fmt_money(value: float) -> str:
        abs_value = abs(value)
        if abs_value >= 1_000_000:
            return f"${value / 1_000_000:.2f}m"
        if abs_value >= 1_000:
            return f"${value / 1_000:.1f}k"
        return f"${value:.0f}"

    fig, (margin_ax, share_ax, activity_ax) = plt.subplots(1, 3, figsize=figsize, sharey=True)

    margin = dispatch_outcomes_df["gross_margin_aud"]
    margin_colors = ["#2f7d32" if value >= 0 else "#c73e1d" for value in margin]
    margin_ax.barh(y, margin, color=margin_colors, alpha=0.9)
    margin_ax.set_title("Gross Margin by Asset")
    margin_ax.set_xlabel("Gross Margin (AUD)")
    margin_ax.grid(axis="x", alpha=0.2)
    for idx, value in enumerate(margin):
        offset = max(abs(margin).max() * 0.01, 5_000)
        x_text = value + offset if value >= 0 else value - offset
        margin_ax.text(
            x_text,
            idx,
            fmt_money(value),
            va="center",
            ha="left" if value >= 0 else "right",
            fontsize=9,
        )

    share = dispatch_outcomes_df["share_of_total_demand_pct"]
    share_ax.barh(y, share, color=bar_colors, alpha=0.9)
    share_ax.set_title("Dispatch Share of Demand")
    share_ax.set_xlabel("Share of Total Demand (%)")
    share_ax.grid(axis="x", alpha=0.2)
    for idx, (share_pct, mwh) in enumerate(zip(share, dispatch_outcomes_df["dispatched_mwh"], strict=False)):
        share_ax.text(
            share_pct + 0.35,
            idx,
            f"{mwh:.0f} MWh",
            va="center",
            ha="left",
            fontsize=9,
        )

    active = dispatch_outcomes_df["active_hours"].fillna(0.0)
    charge_hours = dispatch_outcomes_df["charge_hours"].fillna(0.0)
    bar_height = 0.36
    activity_ax.barh(
        [value - bar_height / 2 for value in y],
        active,
        height=bar_height,
        color="#4e79a7",
        label="Active hours",
        alpha=0.9,
    )
    activity_ax.barh(
        [value + bar_height / 2 for value in y],
        charge_hours,
        height=bar_height,
        color="#76b7b2",
        label="Charge hours",
        alpha=0.9,
    )
    activity_ax.set_title("Activity and Price Capture")
    activity_ax.set_xlabel("Hours")
    activity_ax.grid(axis="x", alpha=0.2)
    activity_ax.legend(loc="upper left")

    price_ax = activity_ax.twiny()
    price_ax.scatter(
        dispatch_outcomes_df["realized_sell_price_aud_per_mwh"],
        y,
        color="#222222",
        marker="o",
        s=36,
        zorder=3,
    )
    price_ax.set_xlabel("Realized Sell Price ($/MWh)")

    activity_ax.set_yticks(y)
    activity_ax.set_yticklabels(asset_order)
    activity_ax.invert_yaxis()

    fig.suptitle(title or "Market Outcomes by Asset", y=0.98)
    fig.subplots_adjust(top=0.86, wspace=0.28)
    return fig


def build_two_region_figure(
    network,
    *,
    vic_dispatch_order,
    sa_dispatch_order,
    line_name: str = "VIC-SA Interconnector",
    storage_name: str = "SA BESS",
    vic_price_bus: str = "VIC",
    sa_price_bus: str = "SA",
    figsize: tuple[float, float] = (18, 15),
    title: str | None = None,
):
    x = network.snapshots.to_pydatetime()
    fig, axes = plt.subplots(5, 1, figsize=figsize, sharex=True)

    vic_dispatch = network.generators_t.p[vic_dispatch_order].clip(lower=0.0)
    axes[0].stackplot(
        x,
        *[vic_dispatch[col].to_numpy() for col in vic_dispatch.columns],
        labels=vic_dispatch.columns,
        alpha=0.95,
    )
    axes[0].set_title("VIC dispatch")
    axes[0].set_ylabel("MW")
    axes[0].grid(axis="y", alpha=0.2)
    axes[0].legend(ncols=4, loc="upper center", bbox_to_anchor=(0.5, 1.24))

    sa_dispatch = network.generators_t.p[sa_dispatch_order].clip(lower=0.0).copy()
    sa_dispatch[f"{storage_name} discharge"] = network.storage_units_t.p_dispatch[storage_name].clip(lower=0.0)
    axes[1].stackplot(
        x,
        *[sa_dispatch[col].to_numpy() for col in sa_dispatch.columns],
        labels=sa_dispatch.columns,
        alpha=0.95,
    )
    sa_charge = network.storage_units_t.p_store[storage_name].clip(lower=0.0)
    axes[1].fill_between(x, 0.0, -sa_charge.to_numpy(), color="#4c78a8", alpha=0.28, label=f"{storage_name} charge")
    axes[1].axhline(0.0, color="black", linewidth=0.8, alpha=0.6)
    axes[1].set_title("SA dispatch")
    axes[1].set_ylabel("MW")
    axes[1].grid(axis="y", alpha=0.2)
    axes[1].legend(ncols=4, loc="upper center", bbox_to_anchor=(0.5, 1.24))

    line_flow = network.lines_t.p0[line_name]
    axes[2].plot(x, line_flow.to_numpy(), color="#6f4e7c", linewidth=1.7)
    axes[2].axhline(0.0, color="black", linewidth=0.8, alpha=0.6)
    axes[2].set_title("Interconnector flow (positive = VIC → SA)")
    axes[2].set_ylabel("MW")
    axes[2].grid(axis="y", alpha=0.2)

    axes[3].plot(x, network.buses_t.marginal_price[vic_price_bus].to_numpy(), color="#1f77b4", linewidth=1.7, label=vic_price_bus)
    axes[3].plot(x, network.buses_t.marginal_price[sa_price_bus].to_numpy(), color="#d62728", linewidth=1.7, label=sa_price_bus)
    axes[3].set_title("Regional shadow prices")
    axes[3].set_ylabel("$/MWh")
    axes[3].grid(axis="y", alpha=0.2)
    axes[3].legend(loc="upper right")

    soc = network.storage_units_t.state_of_charge[storage_name]
    axes[4].plot(x, soc.to_numpy(), color="#2a6f97", linewidth=2.0)
    axes[4].fill_between(x, soc.to_numpy(), 0.0, color="#2a6f97", alpha=0.10)
    axes[4].set_title(f"{storage_name} state of charge")
    axes[4].set_ylabel("MWh")
    axes[4].set_xlabel("Snapshot")
    axes[4].grid(axis="y", alpha=0.2)

    fig.suptitle(title or "Two-region dispatch, flows, prices, and storage", y=0.995)
    fig.subplots_adjust(hspace=0.32, top=0.93)
    return fig


def build_multiscenario_comparison_dashboard(
    comparison_df: pd.DataFrame,
    *,
    scenario_col: str = "scenario",
    figsize: tuple[float, float] = (18, 10),
    title: str | None = None,
):
    df = comparison_df.copy()
    scenario_labels = df[scenario_col].tolist()
    x = np.arange(len(df))

    fig, axes = plt.subplots(2, 2, figsize=figsize)
    ax1, ax2, ax3, ax4 = axes.ravel()

    width = 0.36
    ax1.bar(x - width / 2, df["avg_price_vic"], width=width, color="#4e79a7", label="VIC")
    ax1.bar(x + width / 2, df["avg_price_sa"], width=width, color="#e15759", label="SA")
    ax1.set_title("Average regional prices")
    ax1.set_ylabel("$/MWh")
    ax1.set_xticks(x)
    ax1.set_xticklabels(scenario_labels, rotation=20)
    ax1.grid(axis="y", alpha=0.2)
    ax1.legend()

    ax2.bar(x, df["peak_price_system"], color="#b07aa1")
    ax2.set_title("Peak system price")
    ax2.set_ylabel("$/MWh")
    ax2.set_xticks(x)
    ax2.set_xticklabels(scenario_labels, rotation=20)
    ax2.grid(axis="y", alpha=0.2)

    ax3.bar(x, df["binding_hours"], color="#76b7b2")
    ax3.set_title("Estimated line binding hours")
    ax3.set_ylabel("Hours")
    ax3.set_xticks(x)
    ax3.set_xticklabels(scenario_labels, rotation=20)
    ax3.grid(axis="y", alpha=0.2)

    ax4.bar(x, df["storage_discharge_mwh"], color="#59a14f")
    ax4.set_title("Storage discharge")
    ax4.set_ylabel("MWh")
    ax4.set_xticks(x)
    ax4.set_xticklabels(scenario_labels, rotation=20)
    ax4.grid(axis="y", alpha=0.2)

    fig.suptitle(title or "Scenario comparison dashboard", y=0.98)
    fig.subplots_adjust(top=0.91, hspace=0.34, wspace=0.24)
    return fig


def build_multiregion_summary_tables(
    network,
    *,
    region_load_map: dict[str, str],
    line_name: str,
    storage_name: str | None = None,
    storage_bus: str | None = None,
):
    weights = _snapshot_hours(network)

    regional_rows = []
    for region, load_name in region_load_map.items():
        regional_rows.append(
            {
                "region": region,
                "total_demand_mwh": (network.loads_t.p[load_name] * weights).sum(),
                "average_price_aud_per_mwh": network.buses_t.marginal_price[region].mean(),
                "peak_price_aud_per_mwh": network.buses_t.marginal_price[region].max(),
                "local_generation_mwh": (
                    network.generators_t.p[
                        [g for g in network.generators.index if network.generators.at[g, "bus"] == region]
                    ]
                    .clip(lower=0.0)
                    .multiply(weights, axis=0)
                ).sum().sum(),
            }
        )

    regional_summary = pd.DataFrame(regional_rows)

    line_flow = network.lines_t.p0[line_name]
    line_capacity = float(network.lines.at[line_name, "s_nom"])
    line_summary = pd.DataFrame(
        [
            {
                "line": line_name,
                "line_capacity_mw": line_capacity,
                "average_abs_flow_mw": line_flow.abs().mean(),
                "peak_abs_flow_mw": line_flow.abs().max(),
                "hours_binding_estimate": (weights * line_flow.abs().ge(0.98 * line_capacity)).sum(),
            }
        ]
    )

    if len(region_load_map) == 2:
        region_names = list(region_load_map.keys())
        regional_summary["net_import_mwh"] = [
            -(line_flow * weights).sum(),
            (line_flow * weights).sum(),
        ]

    storage_summary = None
    if storage_name is not None and storage_name in network.storage_units.index:
        bus = storage_bus or str(network.storage_units.at[storage_name, "bus"])
        charge = network.storage_units_t.p_store[storage_name].clip(lower=0.0)
        discharge = network.storage_units_t.p_dispatch[storage_name].clip(lower=0.0)
        price = network.buses_t.marginal_price[bus]
        storage_summary = pd.DataFrame(
            [
                {
                    "storage_bus": bus,
                    "total_charge_mwh": (charge * weights).sum(),
                    "total_discharge_mwh": (discharge * weights).sum(),
                    "average_sell_price_aud_per_mwh": (
                        (discharge * price * weights).sum() / max((discharge * weights).sum(), 1e-9)
                    ),
                }
            ]
        )

    return regional_summary, line_summary, storage_summary
