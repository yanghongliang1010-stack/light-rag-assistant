/** Reference-matched charts, implemented with ECharts rather than hand-drawn graphics. */
import { graphic } from "echarts/core";
/* 旧图表强调色：
const colors = {
  blue: "#087dff",
  lime: "#a5ed35",
  cyan: "#00b6f2",
  amber: "#ffbe00",
  pink: "#fb0094",
};
*/
const colors = {
  blue: "#cc9674",
  lime: "#a8bb94",
  cyan: "#88b4a3",
  amber: "#e7c98a",
  pink: "#cb8588",
};
const rgba = (hex, alpha) =>
  `rgba(${parseInt(hex.slice(1, 3), 16)},${parseInt(hex.slice(3, 5), 16)},${parseInt(hex.slice(5, 7), 16)},${alpha})`;
const gradient = (top, bottom) =>
  new graphic.LinearGradient(0, 0, 0, 1, [
    { offset: 0, color: top },
    { offset: 1, color: bottom },
  ]);
const tooltip = {
  trigger: "axis",
  backgroundColor: "#271b1b",
  borderColor: "#705348",
  textStyle: {
    color: "#f6f7fa",
    fontFamily: "Roboto, sans-serif",
    fontSize: 12,
  },
  confine: true,
};
export function sparkline(metric) {
  const color = colors[metric.color];
  return {
    tooltip,
    grid: { left: 0, right: 0, top: 7, bottom: 0 },
    xAxis: {
      type: "category",
      show: false,
      data: metric.trend.map((_, i) => String(i + 1)),
      boundaryGap: metric.type === "bar",
    },
    yAxis: { show: false, min: 0 },
    series: [
      {
        name: metric.label,
        type: metric.type === "bar" ? "bar" : "line",
        data: metric.trend,
        smooth: true,
        symbol: "none",
        lineStyle: { width: 1.6, color },
        areaStyle: {
          opacity: 1,
          color: gradient(rgba(color, 0.44), rgba(color, 0)),
        },
        barWidth: "48%",
        itemStyle: {
          color: gradient("#b87852", "#e7c98a"),
          borderRadius: [3, 3, 0, 0],
          borderColor: "#e7c98a",
          borderWidth: metric.type === "bar" ? 1.4 : 0,
        },
      },
    ],
  };
}
export function growthChart(data) {
  const values = data.values.map((value, index) => [
    index === 0
      ? 0
      : index === data.values.length - 1
        ? data.values.length - 3
        : index - 1,
    value,
  ]);
  return {
    tooltip,
    grid: { left: 2, right: 2, top: 4, bottom: 5 },
    xAxis: {
      type: "value",
      show: false,
      min: 0,
      max: Math.max(1, data.values.length - 3),
    },
    yAxis: { show: false, min: 0, max: Math.max(1, ...data.values) },
    series: [
      {
        name: "访客增长",
        type: "line",
        data: values,
        symbol: "circle",
        symbolSize: 7,
        smooth: false,
        lineStyle: { width: 1.5, color: colors.lime },
        itemStyle: {
          color: colors.lime,
          borderColor: "#fff",
          borderWidth: 1.4,
        },
        areaStyle: {
          opacity: 1,
          color: gradient("rgba(168,187,148,.3)", "rgba(168,187,148,0)"),
        },
      },
    ],
  };
}
export function salesViewsChart(data) {
  return {
    tooltip,
    grid: { left: 35, right: 3, top: 7, bottom: 27 },
    textStyle: { fontFamily: "Roboto, sans-serif" },
    xAxis: {
      type: "category",
      data: data.labels,
      axisTick: {
        show: true,
        alignWithLabel: true,
        lineStyle: { color: "#c1c4c6" },
      },
      axisLine: { lineStyle: { color: "#b9bec2", width: 1 } },
      axisLabel: { color: "#c4c5c7", fontSize: 11, margin: 13 },
    },
    yAxis: {
      type: "value",
      min: 0,
      max: Math.max(
        1200,
        Math.ceil(Math.max(0, ...data.sales, ...data.views) / 300) * 300,
      ),
      interval: Math.max(
        300,
        Math.ceil(Math.max(0, ...data.sales, ...data.views) / 1200) * 300,
      ),
      axisLine: { show: true, lineStyle: { color: "#b9bec2" } },
      axisTick: { show: true },
      axisLabel: {
        color: "#c4c5c7",
        fontSize: 11,
        formatter: (value) => String(value),
      },
      splitLine: { show: false },
    },
    series: [
      {
        name: "销售额",
        type: "bar",
        data: data.sales,
        barWidth: "34%",
        barGap: "18%",
        itemStyle: {
          color: gradient("#e7c98a", "#b87852"),
          borderRadius: [8, 8, 8, 8],
        },
      },
      {
        name: "访问量",
        type: "bar",
        data: data.views,
        barWidth: "34%",
        itemStyle: {
          color: gradient("#88b4a3", "#507f6b"),
          borderRadius: [8, 8, 8, 8],
        },
      },
    ],
  };
}
export function profitChart(data) {
  return {
    tooltip,
    grid: { left: 0, right: 0, top: 8, bottom: 0 },
    xAxis: {
      type: "category",
      show: false,
      data: data.values.map((_, i) => String(i + 1)),
    },
    yAxis: { show: false, min: 0, max: 100 },
    series: [
      {
        name: "利润",
        type: "bar",
        data: data.values,
        barWidth: "42%",
        itemStyle: {
          color: gradient("#9d6469", "#cb8588"),
          borderColor: "#cb8588",
          borderWidth: 1,
          borderRadius: [3, 3, 3, 3],
        },
      },
    ],
  };
}
export function budgetChart(data) {
  const percent = Math.round(
    data.planned ? (data.spent / data.planned) * 100 : 0,
  );
  return {
    tooltip: {
      ...tooltip,
      trigger: "item",
      formatter: (p) => `${p.name} ${p.percent}%`,
    },
    series: [
      {
        name: "月度预算",
        type: "pie",
        radius: ["74%", "85%"],
        center: ["50%", "50%"],
        startAngle: 245,
        silent: false,
        label: { show: false },
        labelLine: { show: false },
        emphasis: { scale: false },
        data: [
          {
            value: percent,
            name: "已使用",
            itemStyle: {
              color: new graphic.LinearGradient(0, 1, 1, 0, [
                { offset: 0, color: "#cb8588" },
                { offset: 1, color: "#794e55" },
              ]),
              borderRadius: 8,
            },
          },
          {
            value: 100 - percent,
            name: "剩余预算",
            itemStyle: { color: "#d3d4d5", borderRadius: 8 },
          },
        ],
      },
    ],
    graphic: [
      {
        type: "text",
        left: "center",
        top: "center",
        style: {
          text: `${percent}%`,
          font: "500 26px Roboto, sans-serif",
          fill: "#f5f5f7",
        },
      },
    ],
  };
}
