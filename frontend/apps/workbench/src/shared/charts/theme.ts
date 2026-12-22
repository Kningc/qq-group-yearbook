/** Colours and axis styles shared by all charts, so that every page reads the same way. */
import type { ChartOption } from "./echarts";

/** Fixed order, checked for colour-blind separation between neighbours. Never cycled. */
export const SERIES = [
  "#257de0",
  "#f47230",
  "#00b894",
  "#f2a600",
  "#ee7fac",
  "#008a17",
  "#6a4ce2",
  "#ec4647",
] as const;
export const NEUTRAL = "#a3a9b5";
/** Light to dark: the lightest step means almost nothing. */
export const HEAT = ["#f1f5fa", "#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"];

/** Canvas charts cannot read CSS variables; these repeat the text colours of styles/theme.css. */
export const INK = "#17191e";
export const TEXT = "#69707d";
export const EDGE = "#7b8494";
const LINE = "#e4e6eb";

export const tooltip = {
  backgroundColor: "#ffffff",
  borderColor: LINE,
  textStyle: { color: "#17191e", fontSize: 13 },
  extraCssText: "box-shadow: 0 6px 20px rgb(23 25 30 / 12%); border-radius: 6px;",
};

export const legend = {
  type: "scroll" as const,
  top: 0,
  left: 0,
  itemWidth: 14,
  itemHeight: 8,
  itemGap: 16,
  icon: "roundRect",
  textStyle: { color: "#4a505c", fontSize: 13 },
};

export function categoryAxis(data: string[], extra: object = {}) {
  return {
    type: "category" as const,
    data,
    axisTick: { show: false },
    axisLine: { lineStyle: { color: "#a3a9b5" } },
    axisLabel: { color: TEXT, fontSize: 12, hideOverlap: true },
    ...extra,
  };
}

export function valueAxis(name = "", extra: object = {}) {
  return {
    type: "value" as const,
    name,
    nameTextStyle: { color: TEXT, fontSize: 12, align: "left" as const },
    nameGap: 12,
    splitNumber: 4,
    splitLine: { lineStyle: { color: LINE } },
    axisLabel: { color: TEXT, fontSize: 12 },
    ...extra,
  };
}

/**
 * Two measures over the same days, one above the other. They have different units, so they get
 * their own scale instead of sharing one plot with two axes.
 */
export function stackedDaily(
  dates: string[],
  upper: { name: string; data: number[] },
  lower: { name: string; data: number[] },
  highlight = -1,
): ChartOption {
  const shared = { left: 44, right: 12 };
  return {
    tooltip: { ...tooltip, trigger: "axis", axisPointer: { type: "shadow" } },
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    grid: [
      { ...shared, top: 28, height: "50%" },
      { ...shared, bottom: 26, height: "20%" },
    ],
    xAxis: [
      categoryAxis(dates, { gridIndex: 0, axisLabel: { show: false } }),
      categoryAxis(dates, { gridIndex: 1 }),
    ],
    yAxis: [
      valueAxis(upper.name, { gridIndex: 0 }),
      valueAxis(lower.name, { gridIndex: 1, splitNumber: 2, minInterval: 1 }),
    ],
    series: [
      {
        name: upper.name,
        type: "bar",
        data: upper.data.map((value, i) =>
          i === highlight ? { value, itemStyle: { color: SERIES[1] } } : value,
        ),
        itemStyle: { color: SERIES[0], borderRadius: [2, 2, 0, 0] },
        barMaxWidth: 24,
        barCategoryGap: "20%",
      },
      {
        name: lower.name,
        type: "line",
        xAxisIndex: 1,
        yAxisIndex: 1,
        data: lower.data,
        showSymbol: false,
        lineStyle: { width: 1.5, color: "#4a505c" },
        itemStyle: { color: "#4a505c" },
      },
    ],
  };
}
