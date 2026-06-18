const chartsApiUrl = "/api/dashboard/charts";

const advancedChartsApiUrl =
    "/api/dashboard/advanced-charts";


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

// 成本排名
function renderCostRankingChart(items) {
    const chart = getChartInstance(
        "cost-ranking-chart"
    );

    if (!chart) {
        return;
    }

    /*
     * 按 rank 从小到大排序：
     * 第1名显示在图表最上方。
     */
    const sortedItems = [...items].sort(
        (firstItem, secondItem) => {
            return firstItem.rank - secondItem.rank;
        }
    );

    const stockNames = sortedItems.map(
        (item) => item.name
    );

    const chartData = sortedItems.map(
        (item, index) => {
            return {
                value: item.cost,

                rank: item.rank,
                code: item.code,
                stockName: item.name,
                industry: item.industry,
                benefitValue: item.benefit_value,

                itemStyle: {
                    color:
                        index < 3
                            ? chartColors[index]
                            : new echarts.graphic.LinearGradient(
                                1,
                                0,
                                0,
                                0,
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
                }
            };
        }
    );

    chart.setOption({
        animationDuration: 900,

        tooltip: {
            trigger: "item",

            backgroundColor:
                "rgba(5, 15, 35, 0.96)",

            borderColor:
                "rgba(68, 221, 255, 0.35)",

            textStyle: {
                color: "#e9f7ff"
            },

            formatter(params) {
                const item = params.data;

                return `
                    <strong>
                        第 ${item.rank} 名 ·
                        ${item.stockName}
                    </strong>
                    <br>
                    股票代码：${item.code}
                    <br>
                    所属行业：${item.industry}
                    <br>
                    100股成本：
                    ${formatMoney(item.value)} 元
                    <br>
                    预计权益价值：
                    ${formatMoney(
                        item.benefitValue
                    )} 元
                `;
            }
        },

        grid: {
            top: 18,
            right: 88,
            bottom: 38,
            left: 92
        },

        xAxis: {
            type: "value",

            name: "100股成本（元）",

            nameLocation: "middle",

            nameGap: 27,

            nameTextStyle: {
                color: "#6f8aa2",
                fontSize: 10
            },

            axisLine: {
                show: false
            },

            axisTick: {
                show: false
            },

            axisLabel: {
                color: "#7894ad",
                fontSize: 9,

                formatter(value) {
                    if (value >= 10000) {
                        return `${
                            value / 10000
                        }万`;
                    }

                    return value;
                }
            },

            splitLine: createSplitLineStyle()
        },

        yAxis: {
            type: "category",

            /*
             * inverse 为 true 时，
             * 数组第一项显示在顶部。
             */
            inverse: true,

            data: stockNames,

            axisLine: {
                show: false
            },

            axisTick: {
                show: false
            },

            axisLabel: {
                color: "#9bb4c8",
                fontSize: 10,
                margin: 10
            }
        },

        series: [
            {
                name: "100股成本",
                type: "bar",
                data: chartData,

                barWidth: 11,

                showBackground: true,

                backgroundStyle: {
                    color:
                        "rgba(72, 128, 179, 0.07)",

                    borderRadius: 6
                },

                itemStyle: {
                    borderRadius: [
                        0,
                        6,
                        6,
                        0
                    ]
                },

                label: {
                    show: true,
                    position: "right",

                    color: "#b9d8eb",
                    fontSize: 9,

                    formatter(params) {
                        return formatMoney(
                            params.value
                        );
                    }
                },

                emphasis: {
                    focus: "self"
                }
            }
        ]
    });
}

// 推荐等级
function renderRecommendationChart(items) {
    const chart = getChartInstance(
        "recommendation-chart"
    );

    if (!chart) {
        return;
    }

    /*
     * 统计股票总数量。
     * 当前数据为：16 + 24 + 10 + 5 = 55。
     */
    const total = items.reduce(
        (sum, item) => sum + item.value,
        0
    );

    /*
     * 给四个推荐等级分别设置颜色。
     */
    const recommendationColors = {
        "强烈推荐": "#44ddff",
        "推荐": "#6577ff",
        "观察": "#f5b95f",
        "暂缓": "#ff657c"
    };

    /*
     * 转换为 ECharts 饼图需要的数据格式。
     */
    const chartData = items.map((item) => {
        return {
            name: item.name,
            value: item.value,
            description: item.description,

            itemStyle: {
                color:
                    recommendationColors[item.name]
                    || "#ad68ff"
            }
        };
    });

    chart.setOption({
        animationDuration: 900,

        tooltip: {
            trigger: "item",

            backgroundColor:
                "rgba(5, 15, 35, 0.96)",

            borderColor:
                "rgba(68, 221, 255, 0.35)",

            textStyle: {
                color: "#e9f7ff"
            },

            formatter(params) {
                const item = params.data;

                return `
                    <strong>${item.name}</strong>
                    <br>
                    股票数量：${item.value} 只
                    <br>
                    股票占比：${params.percent}%
                    <br>
                    评级说明：${item.description}
                `;
            }
        },

        /*
         * 图例放在图表底部。
         */
        legend: {
            bottom: 6,
            left: "center",

            itemWidth: 9,
            itemHeight: 9,
            itemGap: 18,

            textStyle: {
                color: "#829bb1",
                fontSize: 10
            }
        },

        /*
         * 环形图中心显示股票总数。
         */
        title: {
            text: String(total),
            subtext: "股票总数",

            left: "center",
            top: "34%",

            textStyle: {
                color: "#eef8ff",
                fontSize: 34,
                fontWeight: 700
            },

            subtextStyle: {
                color: "#6e8aa2",
                fontSize: 11
            }
        },

        series: [
            {
                name: "推荐等级",
                type: "pie",

                /*
                 * 内半径和外半径组成环形图。
                 */
                radius: [
                    "43%",
                    "69%"
                ],

                center: [
                    "50%",
                    "43%"
                ],

                /*
                 * 让不同数值的扇区半径略有差异，
                 * 形成更明显的极坐标视觉效果。
                 */
                roseType: "radius",

                minAngle: 8,

                padAngle: 3,

                itemStyle: {
                    borderRadius: 7,
                    borderColor: "#071226",
                    borderWidth: 3
                },

                label: {
                    show: true,

                    color: "#a8c0d3",
                    fontSize: 10,

                    formatter(params) {
                        return (
                            `${params.name}\n`
                            + `${params.value}只`
                        );
                    }
                },

                labelLine: {
                    length: 12,
                    length2: 8,

                    lineStyle: {
                        color:
                            "rgba(125, 170, 205, 0.35)"
                    }
                },

                emphasis: {
                    scale: true,
                    scaleSize: 9,

                    itemStyle: {
                        shadowBlur: 20,
                        shadowColor:
                            "rgba(68, 221, 255, 0.30)"
                    }
                },

                data: chartData
            }
        ]
    });
}

// 行业活动趋势
function renderIndustryActivityChart(data) {
    const chart = getChartInstance(
        "industry-activity-chart"
    );

    if (!chart) {
        return;
    }

    /*
     * 不同行业对应的颜色。
     */
    const industryColors = {
        "食品": "#44ddff",
        "白酒": "#ad68ff",
        "旅游": "#f5b95f",
        "家电": "#3de2b3",
        "医药": "#ff657c"
    };

    /*
     * 将后端返回的数据转换成
     * ECharts 折线图需要的 series 格式。
     */
    const chartSeries = data.series.map(
        (industry) => {
            const lineColor =
                industryColors[industry.name]
                || "#6577ff";

            return {
                name: industry.name,
                type: "line",
                data: industry.data,

                smooth: true,

                symbol: "circle",
                symbolSize: 7,

                showSymbol: false,

                lineStyle: {
                    width: 2,
                    color: lineColor
                },

                itemStyle: {
                    color: lineColor,
                    borderColor: "#071226",
                    borderWidth: 2
                },

                /*
                 * 折线下面增加半透明渐变区域。
                 */
                areaStyle: {
                    color:
                        new echarts.graphic.LinearGradient(
                            0,
                            0,
                            0,
                            1,
                            [
                                {
                                    offset: 0,
                                    color: lineColor
                                },
                                {
                                    offset: 1,
                                    color:
                                        "rgba(5, 15, 35, 0)"
                                }
                            ]
                        ),

                    opacity: 0.15
                },

                emphasis: {
                    focus: "series",

                    lineStyle: {
                        width: 3
                    }
                }
            };
        }
    );

    chart.setOption({
        animationDuration: 900,

        color: Object.values(
            industryColors
        ),

        tooltip: {
            trigger: "axis",

            backgroundColor:
                "rgba(5, 15, 35, 0.96)",

            borderColor:
                "rgba(68, 221, 255, 0.35)",

            textStyle: {
                color: "#e9f7ff"
            },

            axisPointer: {
                type: "line",

                lineStyle: {
                    color:
                        "rgba(68, 221, 255, 0.35)",
                    type: "dashed"
                }
            },

            formatter(params) {
                if (!params.length) {
                    return "";
                }

                const month = params[0].axisValue;

                const details = params.map(
                    (item) => {
                        return `
                            ${item.marker}
                            ${item.seriesName}：
                            ${item.value} 次
                        `;
                    }
                ).join("<br>");

                return `
                    <strong>${month}</strong>
                    <br>
                    ${details}
                `;
            }
        },

        legend: {
            top: 6,
            left: "center",

            itemWidth: 13,
            itemHeight: 7,
            itemGap: 20,

            textStyle: {
                color: "#829bb1",
                fontSize: 10
            }
        },

        grid: {
            top: 52,
            right: 24,
            bottom: 42,
            left: 45
        },

        xAxis: {
            type: "category",

            boundaryGap: false,

            data: data.months,

            axisLine: createAxisLineStyle(),

            axisTick: {
                show: false
            },

            axisLabel: {
                color: "#7894ad",
                fontSize: 9,
                interval: 0
            }
        },

        yAxis: {
            type: "value",

            name: "活动次数",

            min: 0,

            nameTextStyle: {
                color: "#6f8aa2",
                fontSize: 10
            },

            axisLine: {
                show: false
            },

            axisTick: {
                show: false
            },

            axisLabel: {
                color: "#7894ad",
                fontSize: 9
            },

            splitLine: createSplitLineStyle()
        },

        series: chartSeries
    });
}

// 行业综合雷达
function renderIndustryRadarChart(data) {
    const chart = getChartInstance(
        "industry-radar-chart"
    );

    if (!chart) {
        return;
    }

    /*
     * 给每个行业配置固定颜色。
     */
    const industryColors = {
        "食品": "#44ddff",
        "白酒": "#ad68ff",
        "旅游": "#f5b95f",
        "家电": "#3de2b3",
        "医药": "#ff657c"
    };

    /*
     * 后端返回格式：
     *
     * {
     *     name: "食品",
     *     values: [82, 78, 74, 88, 86]
     * }
     *
     * 转换成 ECharts 雷达图需要的格式。
     */
    const radarSeriesData = data.series.map(
        (industry) => {
            const industryColor =
                industryColors[industry.name]
                || "#6577ff";

            return {
                name: industry.name,
                value: industry.values,

                lineStyle: {
                    width: 2,
                    color: industryColor
                },

                itemStyle: {
                    color: industryColor
                },

                areaStyle: {
                    color: industryColor,
                    opacity: 0.08
                },

                symbol: "circle",
                symbolSize: 5
            };
        }
    );

    chart.setOption({
        animationDuration: 900,

        color: Object.values(
            industryColors
        ),

        tooltip: {
            trigger: "item",

            backgroundColor:
                "rgba(5, 15, 35, 0.96)",

            borderColor:
                "rgba(68, 221, 255, 0.35)",

            textStyle: {
                color: "#e9f7ff"
            },

            formatter(params) {
                const industry = params.data;

                const scoreRows = data.indicators.map(
                    (indicator, index) => {
                        return `
                            ${indicator.name}：
                            ${industry.value[index]} 分
                        `;
                    }
                ).join("<br>");

                return `
                    <strong>
                        ${industry.name}
                    </strong>
                    <br>
                    ${scoreRows}
                `;
            }
        },

        legend: {
            bottom: 5,
            left: "center",

            itemWidth: 12,
            itemHeight: 7,
            itemGap: 18,

            textStyle: {
                color: "#829bb1",
                fontSize: 10
            }
        },

        radar: {
            center: [
                "50%",
                "45%"
            ],

            radius: "64%",

            /*
             * 后端已经提供五个维度：
             * 权益价值、成本友好、关注热度、
             * 历史兑现、季节活跃。
             */
            indicator: data.indicators,

            startAngle: 90,

            splitNumber: 5,

            shape: "polygon",

            axisName: {
                color: "#a9c1d3",
                fontSize: 10
            },

            axisNameGap: 8,

            axisLine: {
                lineStyle: {
                    color:
                        "rgba(85, 150, 195, 0.20)"
                }
            },

            splitLine: {
                lineStyle: {
                    color: [
                        "rgba(68, 221, 255, 0.20)",
                        "rgba(68, 221, 255, 0.16)",
                        "rgba(68, 221, 255, 0.12)",
                        "rgba(68, 221, 255, 0.09)",
                        "rgba(68, 221, 255, 0.06)"
                    ]
                }
            },

            splitArea: {
                areaStyle: {
                    color: [
                        "rgba(7, 24, 50, 0.40)",
                        "rgba(5, 17, 38, 0.18)"
                    ]
                }
            }
        },

        series: [
            {
                name: "行业综合能力",
                type: "radar",

                data: radarSeriesData,

                emphasis: {
                    focus: "series",

                    lineStyle: {
                        width: 3
                    },

                    areaStyle: {
                        opacity: 0.20
                    }
                }
            }
        ]
    });
}

// 错误处理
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

async function loadAdvancedCharts() {

    if (typeof echarts === "undefined") {
        const container = document.getElementById(
            "cost-ranking-chart"
        );

        if (container) {
            container.innerHTML = `
                <div class="chart-error">
                    ECharts 加载失败，
                    请检查网络连接。
                </div>
            `;
        }

        return;
    }

    try {
        const response = await fetch(
            advancedChartsApiUrl,
            {
                cache: "no-store"
            }
        );

        if (!response.ok) {
            throw new Error(
                `进阶图表接口请求失败：
                HTTP ${response.status}`
            );
        }

        const data = await response.json();

        renderCostRankingChart(
            data.cost_ranking
        );
        renderRecommendationChart(
            data.recommendation_distribution
        );
        renderIndustryActivityChart(
            data.industry_activity
        );
        renderIndustryRadarChart(
        data.industry_radar
        );
    } catch (error) {
        console.error(
            "Advanced chart loading error:",
            error
        );

        const container = document.getElementById(
            "cost-ranking-chart"
        );

        if (container) {
            container.innerHTML = `
                <div class="chart-error">
                    成本排名数据加载失败，
                    请检查浏览器控制台和后端终端。
                </div>
            `;
        }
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

loadAdvancedCharts();