const chartsApiUrl = "/api/dashboard/charts";

const chartInstances = {};

const chartColors = [
    "#44ddff",
    "#6577ff",
    "#ad68ff",
    "#ff657c",
    "#3de2b3",
    "#f5b95f",
    "#5f8dff",
    "#d26aff"
];


function getChartInstance(elementId) {
    const element = document.getElementById(elementId);

    if (!element) {
        return null;
    }

    if (!chartInstances[elementId]) {
        chartInstances[elementId] = echarts.init(element);
    }

    return chartInstances[elementId];
}


function formatMoney(value) {
    return new Intl.NumberFormat("zh-CN").format(value);
}


function createAxisLineStyle() {
    return {
        lineStyle: {
            color: "rgba(120, 165, 205, 0.22)"
        }
    };
}


function createAxisLabelStyle() {
    return {
        color: "#7894ad",
        fontSize: 10
    };
}


function createSplitLineStyle() {
    return {
        lineStyle: {
            color: "rgba(87, 135, 177, 0.10)",
            type: "dashed"
        }
    };
}


function renderCostBenefitChart(items) {
    const chart = getChartInstance(
        "cost-benefit-chart"
    );

    if (!chart) {
        return;
    }

    const industryGroups = {};

    items.forEach((item) => {
        if (!industryGroups[item.industry]) {
            industryGroups[item.industry] = [];
        }

        industryGroups[item.industry].push({
            value: [
                item.cost,
                item.benefit_value,
                item.name,
                item.code,
                item.industry
            ]
        });
    });

    const series = Object.entries(industryGroups).map(
        ([industry, values], index) => {
            return {
                name: industry,
                type: "scatter",
                data: values,
                symbolSize(value) {
                    return Math.max(
                        11,
                        Math.min(28, value[1] / 10)
                    );
                },
                itemStyle: {
                    color: chartColors[
                        index % chartColors.length
                    ],
                    shadowBlur: 12,
                    shadowColor: chartColors[
                        index % chartColors.length
                    ]
                },
                emphasis: {
                    scale: 1.35
                }
            };
        }
    );

    chart.setOption({
        animationDuration: 900,

        color: chartColors,

        tooltip: {
            trigger: "item",
            backgroundColor: "rgba(5, 15, 35, 0.96)",
            borderColor: "rgba(68, 221, 255, 0.35)",
            textStyle: {
                color: "#e9f7ff"
            },
            formatter(params) {
                const value = params.value;

                return `
                    <strong>${value[2]}</strong>
                    <br>
                    股票代码：${value[3]}
                    <br>
                    所属行业：${value[4]}
                    <br>
                    100股成本：${formatMoney(value[0])} 元
                    <br>
                    预计权益价值：${formatMoney(value[1])} 元
                `;
            }
        },

        legend: {
            top: 4,
            left: 8,
            type: "scroll",
            itemWidth: 9,
            itemHeight: 9,
            textStyle: {
                color: "#829bb1",
                fontSize: 10
            }
        },

        grid: {
            top: 55,
            right: 24,
            bottom: 48,
            left: 64
        },

        xAxis: {
            type: "value",
            name: "100股成本（元）",
            nameLocation: "middle",
            nameGap: 30,
            nameTextStyle: {
                color: "#6f8aa2",
                fontSize: 10
            },
            axisLine: createAxisLineStyle(),
            axisLabel: {
                ...createAxisLabelStyle(),
                formatter(value) {
                    if (value >= 10000) {
                        return `${value / 10000}万`;
                    }

                    return value;
                }
            },
            splitLine: createSplitLineStyle()
        },

        yAxis: {
            type: "value",
            name: "权益价值（元）",
            nameTextStyle: {
                color: "#6f8aa2",
                fontSize: 10
            },
            axisLine: createAxisLineStyle(),
            axisLabel: createAxisLabelStyle(),
            splitLine: createSplitLineStyle()
        },

        series
    });
}


function renderIndustryChart(items) {
    const chart = getChartInstance(
        "industry-chart"
    );

    if (!chart) {
        return;
    }

    const total = items.reduce(
        (sum, item) => sum + item.value,
        0
    );

    chart.setOption({
        animationDuration: 900,

        color: chartColors,

        tooltip: {
            trigger: "item",
            backgroundColor: "rgba(5, 15, 35, 0.96)",
            borderColor: "rgba(68, 221, 255, 0.35)",
            textStyle: {
                color: "#e9f7ff"
            },
            formatter: "{b}<br>{c} 只（{d}%）"
        },

        legend: {
            bottom: 0,
            left: "center",
            type: "scroll",
            itemWidth: 8,
            itemHeight: 8,
            textStyle: {
                color: "#8099b0",
                fontSize: 9
            }
        },

        title: {
            text: String(total),
            subtext: "股票池",
            left: "center",
            top: "35%",
            textStyle: {
                color: "#eef8ff",
                fontSize: 30,
                fontWeight: 700
            },
            subtextStyle: {
                color: "#6e8aa2",
                fontSize: 11
            }
        },

        series: [
            {
                name: "行业分布",
                type: "pie",
                radius: ["48%", "70%"],
                center: ["50%", "43%"],
                avoidLabelOverlap: true,
                padAngle: 2,
                itemStyle: {
                    borderRadius: 5,
                    borderColor: "#071226",
                    borderWidth: 2
                },
                label: {
                    show: false
                },
                emphasis: {
                    scale: true,
                    scaleSize: 8,
                    label: {
                        show: true,
                        color: "#ffffff",
                        fontSize: 11,
                        formatter: "{b}\n{d}%"
                    }
                },
                data: items
            }
        ]
    });
}


function renderCostRangeChart(data) {
    const chart = getChartInstance(
        "cost-range-chart"
    );

    if (!chart) {
        return;
    }

    chart.setOption({
        animationDuration: 900,

        tooltip: {
            trigger: "axis",
            axisPointer: {
                type: "shadow"
            },
            backgroundColor: "rgba(5, 15, 35, 0.96)",
            borderColor: "rgba(68, 221, 255, 0.35)",
            textStyle: {
                color: "#e9f7ff"
            },
            formatter(params) {
                const item = params[0];

                return `
                    ${item.name}
                    <br>
                    股票数量：${item.value} 只
                `;
            }
        },

        grid: {
            top: 30,
            right: 14,
            bottom: 67,
            left: 43
        },

        xAxis: {
            type: "category",
            data: data.categories,
            axisLine: createAxisLineStyle(),
            axisTick: {
                show: false
            },
            axisLabel: {
                color: "#7894ad",
                fontSize: 9,
                interval: 0,
                rotate: 25
            }
        },

        yAxis: {
            type: "value",
            minInterval: 1,
            axisLine: {
                show: false
            },
            axisLabel: createAxisLabelStyle(),
            splitLine: createSplitLineStyle()
        },

        series: [
            {
                name: "股票数量",
                type: "bar",
                data: data.values,
                barWidth: "48%",
                itemStyle: {
                    borderRadius: [6, 6, 0, 0],
                    color: new echarts.graphic.LinearGradient(
                        0,
                        0,
                        0,
                        1,
                        [
                            {
                                offset: 0,
                                color: "#44ddff"
                            },
                            {
                                offset: 1,
                                color: "#655dff"
                            }
                        ]
                    )
                },
                label: {
                    show: true,
                    position: "top",
                    color: "#b9d8eb",
                    fontSize: 10
                }
            }
        ]
    });
}


function showChartsError(message) {
    const chartIds = [
        "cost-benefit-chart",
        "industry-chart",
        "cost-range-chart"
    ];

    chartIds.forEach((chartId) => {
        const element = document.getElementById(chartId);

        if (element) {
            element.innerHTML = `
                <div class="chart-error">
                    ${message}
                </div>
            `;
        }
    });
}


async function loadDashboardCharts() {
    if (typeof echarts === "undefined") {
        showChartsError(
            "ECharts 加载失败，请检查网络连接。"
        );

        return;
    }

    try {
        const response = await fetch(
            chartsApiUrl,
            {
                cache: "no-store"
            }
        );

        if (!response.ok) {
            throw new Error(
                `图表接口请求失败：HTTP ${response.status}`
            );
        }

        const data = await response.json();

        renderCostBenefitChart(data.scatter);

        renderIndustryChart(
            data.industry_distribution
        );

        renderCostRangeChart(
            data.cost_ranges
        );
    } catch (error) {
        console.error(
            "Chart loading error:",
            error
        );

        showChartsError(
            "图表数据加载失败，请检查后端终端。"
        );
    }
}


let resizeTimer = null;

window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);

    resizeTimer = setTimeout(() => {
        Object.values(chartInstances).forEach(
            (chart) => chart.resize()
        );
    }, 150);
});


loadDashboardCharts();