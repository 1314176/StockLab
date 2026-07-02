const dashboardApiUrl =
    "/api/dashboard/summary";

const stockApiUrl =
    "/api/stocks";

const stockIndustryApiUrl =
    "/api/stocks/industries";

const eastmoneyUpdateProgressApiUrl =
    "/api/tasks/eastmoney-update";

const marketReviewApiUrl =
    "/api/market-review/today";

// 今日市场复盘股票明细接口。
const marketReviewStocksApiUrl =
    "/api/market-review/stocks";

const marketReviewAiAnalysisApiUrl =
    "/api/market-review/ai-analysis";

// 增加前端数量常量
const MARKET_HOT_STOCK_LIMIT_PER_SECTOR = 20;

// 历史接口地址
const marketReviewHistoryApiUrl =
    "/api/market-review/history?days=110";

let marketTurnoverHistoryChart = null;

let marketTurnoverHistoryCache = null;

let currentMarketReviewTradeDate = null;

let marketReviewArchiveCache = null;

let marketAiAnalysisProgressTimer = null;


const marketHotStockKlineApiUrl =
    "/api/market-review/hot-stock-klines?days=20";

/*
 * 保存每张热点股票卡片里的 ECharts 实例。
 * 股票代码作为键，方便刷新和销毁。
 */
const marketHotStockKlineCharts = {};


/*
 * 股票表格当前状态。
 *
 * page：当前页
 * pageSize：每页数量
 * sortBy：排序字段
 * sortOrder：asc升序、desc降序
 * totalPages：总页数
 */
const stockTableState = {
    page: 1,
    pageSize: 10,
    sortBy: "cost_100",
    sortOrder: "desc",
    totalPages: 1
};

function formatNumber(value) {
    return new Intl.NumberFormat("zh-CN").format(value);
}


function formatChangePercent(value) {
    const sign = value > 0 ? "+" : "";

    return `${sign}${value.toFixed(2)}%`;
}

function formatPrice(value) {
    return new Intl.NumberFormat(
        "zh-CN",
        {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        }
    ).format(value);
}

function renderTickers(tickers) {
    const tickerList = document.getElementById("ticker-list");

    if (!tickerList) {
        return;
    }

    tickerList.innerHTML = tickers.map((ticker) => {
        const trendClass = ticker.change_percent >= 0
            ? "ticker-up"
            : "ticker-down";

        return `
            <div class="ticker-item">
                <div class="ticker-name">
                    <strong>${ticker.name}</strong>
                    <span>
                        ${ticker.code} ·
                        ${StockBoard.getBoardName(
                            ticker.code
                        )}
                    </span>
                </div>

                <span class="ticker-price">
                    ${ticker.price.toFixed(2)}
                </span>

                <span class="${trendClass}">
                    ${formatChangePercent(
                        ticker.change_percent
                    )}
                </span>
            </div>
        `;
    }).join("");
}


function renderMetrics(metrics) {
    const metricsGrid = document.getElementById(
        "metrics-grid"
    );

    if (!metricsGrid) {
        return;
    }

    metricsGrid.innerHTML = metrics.map(
        (metric, index) => {
            const trendClass = metric.trend >= 0
                ? "trend-positive"
                : "trend-negative";

            const trendIcon = metric.trend >= 0
                ? "▲"
                : "▼";

            const cardNumber = String(index + 1)
                .padStart(2, "0");

            return `
                <article class="metric-card">
                    <div class="metric-card-top">
                        <span class="metric-number">
                            ${cardNumber}
                        </span>

                        <span class="${trendClass}">
                            ${trendIcon}
                            ${Math.abs(metric.trend).toFixed(1)}%
                        </span>
                    </div>

                    <p class="metric-label">
                        ${metric.label}
                    </p>

                    <div class="metric-value-row">
                        <strong class="metric-value">
                            ${formatNumber(metric.value)}
                        </strong>

                        <span class="metric-unit">
                            ${metric.unit}
                        </span>
                    </div>

                    <p class="metric-description">
                        ${metric.description}
                    </p>

                    <div class="metric-line"></div>
                </article>
            `;
        }
    ).join("");
}


function renderUpdatedTime(updatedAt) {
    const updatedElement = document.getElementById(
        "data-updated-at"
    );

    if (!updatedElement) {
        return;
    }

    updatedElement.textContent = updatedAt;
}


function renderDashboardError(message) {
    const tickerList = document.getElementById(
        "ticker-list"
    );

    const metricsGrid = document.getElementById(
        "metrics-grid"
    );

    if (tickerList) {
        tickerList.innerHTML = `
            <div class="dashboard-error">
                行情数据加载失败
            </div>
        `;
    }

    if (metricsGrid) {
        metricsGrid.innerHTML = `
            <div class="dashboard-error dashboard-error-wide">
                ${message}
            </div>
        `;
    }
}


// 首页数据请求
async function loadDashboardSummary() {
    try {
        const response = await fetch(
            dashboardApiUrl,
            {
                cache: "no-store"
            }
        );

        if (!response.ok) {
            throw new Error(
                `接口请求失败：HTTP ${response.status}`
            );
        }

        const data = await response.json();

        renderTickers(data.tickers);
        renderMetrics(data.metrics);
        renderUpdatedTime(data.updated_at);
    } catch (error) {
        console.error(
            "Dashboard loading error:",
            error
        );

        renderDashboardError(
            "无法读取Python后端数据，请检查终端是否存在报错。"
        );
    }
}

// 推荐等级样式
function getRecommendationClass(
    recommendation
) {
    const classMap = {
        "强烈推荐": "recommendation-strong",
        "推荐": "recommendation-normal",
        "观察": "recommendation-watch",
        "暂缓": "recommendation-pause"
    };

    return classMap[recommendation]
        || "recommendation-normal";
}

// 表格渲染
function renderStockTable(items) {
    const tableBody = document.getElementById(
        "stock-table-body"
    );

    if (!tableBody) {
        return;
    }

    /*
     * 没有匹配结果时，
     * 显示一行空状态提示。
     */
    if (!items.length) {
        tableBody.innerHTML = `
            <tr>
                <td
                    class="stock-table-loading"
                    colspan="7"
                >
                    没有找到符合当前条件的股票
                </td>
            </tr>
        `;

        return;
    }

    tableBody.textContent = "";

    items.forEach((stock) => {
        const row = document.createElement(
            "tr"
        );

        const stockCell = document.createElement(
            "td"
        );

        const stockCellMain = document.createElement(
            "div"
        );

        stockCellMain.className =
            "stock-cell-main";

        const stockName = document.createElement(
            "strong"
        );

        stockName.textContent =
            stock.name || "--";

        const stockCode = document.createElement(
            "span"
        );

        stockCode.className =
            "stock-code";

        stockCode.textContent =
            stock.code || "--";

        const stockBoard =
            StockBoard.createLabel(
                stock.code
            );

        stockCellMain.append(
            stockName,
            stockCode,
            stockBoard
        );

        stockCell.appendChild(
            stockCellMain
        );

        const industryCell = document.createElement(
            "td"
        );

        industryCell.textContent =
            stock.industry || "--";

        const priceCell = document.createElement(
            "td"
        );

        priceCell.className =
            "stock-price";

        priceCell.textContent =
            `¥${formatPrice(stock.price)}`;

        const changeCell = document.createElement(
            "td"
        );

        changeCell.className =
            stock.change_percent >= 0
                ? "stock-change-up"
                : "stock-change-down";

        changeCell.textContent =
            formatChangePercent(
                stock.change_percent
            );

        const costCell = document.createElement(
            "td"
        );

        costCell.className =
            "stock-cost";

        costCell.textContent =
            `¥${formatNumber(stock.cost_100)}`;

        const benefitCell = document.createElement(
            "td"
        );

        benefitCell.className =
            "stock-benefit-value";

        benefitCell.textContent =
            `¥${formatNumber(stock.benefit_value)}`;

        const recommendationCell =
            document.createElement(
                "td"
            );

        const recommendationBadge =
            document.createElement(
                "span"
            );

        recommendationBadge.className =
            [
                "stock-recommendation-badge",
                getRecommendationClass(
                    stock.recommendation
                )
            ].join(" ");

        recommendationBadge.textContent =
            stock.recommendation || "--";

        recommendationCell.appendChild(
            recommendationBadge
        );

        row.append(
            stockCell,
            industryCell,
            priceCell,
            changeCell,
            costCell,
            benefitCell,
            recommendationCell
        );

        tableBody.appendChild(
            row
        );
    });
}

// 结果数量
function renderStockResultCount(total) {
    const countElement = document.getElementById(
        "stock-result-count"
    );

    if (!countElement) {
        return;
    }

    countElement.textContent =
        `共找到 ${total} 只股票`;
}

// 加载状态
function renderStockLoading() {
    const tableBody = document.getElementById(
        "stock-table-body"
    );

    const countElement = document.getElementById(
        "stock-result-count"
    );

    if (countElement) {
        countElement.textContent =
            "正在查询股票数据";
    }

    if (tableBody) {
        tableBody.innerHTML = `
            <tr>
                <td
                    class="stock-table-loading"
                    colspan="7"
                >
                    正在加载股票明细数据……
                </td>
            </tr>
        `;
    }
}

// 错误状态
function renderStockError(message) {
    const tableBody = document.getElementById(
        "stock-table-body"
    );

    const countElement = document.getElementById(
        "stock-result-count"
    );

    if (countElement) {
        countElement.textContent =
            "股票数据加载失败";
    }

    if (tableBody) {
        tableBody.innerHTML = `
            <tr>
                <td
                    class="stock-table-loading"
                    colspan="7"
                >
                    ${message}
                </td>
            </tr>
        `;
    }
}

// 增加分页状态渲染函数
function renderStockPagination(data) {
    const currentPageElement =
        document.getElementById(
            "stock-current-page"
        );

    const totalPagesElement =
        document.getElementById(
            "stock-total-pages"
        );

    const firstPageButton =
        document.getElementById(
            "stock-first-page-button"
        );

    const previousPageButton =
        document.getElementById(
            "stock-previous-page-button"
        );

    const nextPageButton =
        document.getElementById(
            "stock-next-page-button"
        );

    const lastPageButton =
        document.getElementById(
            "stock-last-page-button"
        );

    if (currentPageElement) {
        currentPageElement.textContent =
            String(data.page);
    }

    if (totalPagesElement) {
        totalPagesElement.textContent =
            String(data.total_pages);
    }

    const isFirstPage = data.page <= 1;

    const isLastPage =
        data.page >= data.total_pages;

    if (firstPageButton) {
        firstPageButton.disabled = isFirstPage;
    }

    if (previousPageButton) {
        previousPageButton.disabled = isFirstPage;
    }

    if (nextPageButton) {
        nextPageButton.disabled = isLastPage;
    }

    if (lastPageButton) {
        lastPageButton.disabled = isLastPage;
    }
}

// 增加排序箭头更新函数
function renderStockSortState() {
    const sortButtons =
        document.querySelectorAll(
            ".stock-sort-button"
        );

    const sortIcons =
        document.querySelectorAll(
            ".stock-sort-icon"
        );

    /*
     * 先把全部排序按钮恢复为默认状态。
     */
    sortButtons.forEach((button) => {
        button.classList.remove(
            "is-active"
        );
    });

    sortIcons.forEach((icon) => {
        icon.textContent = "↕";
    });

    /*
     * 找到当前正在使用的排序按钮。
     */
    const activeButton =
    document.querySelector(
        `.stock-sort-button[data-sort-by="${stockTableState.sortBy}"]`
    );

    const activeIcon =
    document.querySelector(
        `.stock-sort-icon[data-sort-icon="${stockTableState.sortBy}"]`
    );

    if (activeButton) {
        activeButton.classList.add(
            "is-active"
        );
    }

    if (activeIcon) {
        activeIcon.textContent =
            stockTableState.sortOrder === "asc"
                ? "↑"
                : "↓";
    }
}

// 增加行业下拉框渲染函数
function renderStockIndustryOptions(
    items
) {
    const industrySelect =
        document.getElementById(
            "stock-industry-select"
        );

    if (!industrySelect) {
        return;
    }

    /*
     * 保留用户当前已经选择的行业。
     */
    const currentValue =
        industrySelect.value;

    /*
     * 先清空旧选项。
     */
    industrySelect.innerHTML = "";

    /*
     * 添加“全部行业”选项。
     */
    const allOption =
        document.createElement(
            "option"
        );

    allOption.value = "全部";
    allOption.textContent =
        `全部行业（${items.length}个）`;

    industrySelect.appendChild(
        allOption
    );

    /*
     * 根据后端返回的数据，
     * 动态创建行业选项。
     */
    items.forEach((item) => {
        const option =
            document.createElement(
                "option"
            );

        option.value = item.name;

        /*
         * 把行业代码与行业名称分开显示：
         * A01农业 → A01 农业
         * C39计算机制造业 → C39 计算机制造业
         */
        const formattedIndustryName =
            item.name.replace(
                /^([A-Za-z]\d{2})(.+)$/,
                "$1 $2"
            );

        option.textContent =
            `${formattedIndustryName}（${item.count}只）`;

        industrySelect.appendChild(
            option
        );
    });

    /*
     * 如果原来选择的行业仍然存在，
     * 就继续保持选中状态。
     */
    const optionExists = Array.from(
        industrySelect.options
    ).some(
        (option) =>
            option.value === currentValue
    );

    industrySelect.value =
        optionExists
            ? currentValue
            : "全部";
}
async function loadStockIndustries() {
    const industrySelect =
        document.getElementById(
            "stock-industry-select"
        );

    if (!industrySelect) {
        return;
    }

    industrySelect.disabled = true;

    industrySelect.innerHTML = `
        <option value="全部">
            正在加载行业……
        </option>
    `;

    try {
        const response = await fetch(
            stockIndustryApiUrl,
            {
                cache: "no-store"
            }
        );

        if (!response.ok) {
            throw new Error(
                `行业接口请求失败：HTTP ${response.status}`
            );
        }

        const data =
            await response.json();

        if (
            data.status !== "ok"
            || !Array.isArray(data.items)
        ) {
            throw new Error(
                "行业接口返回格式不正确"
            );
        }

        renderStockIndustryOptions(
            data.items
        );
    } catch (error) {
        console.error(
            "Industry loading error:",
            error
        );

        industrySelect.innerHTML = `
            <option value="全部">
                行业加载失败
            </option>
        `;
    } finally {
        industrySelect.disabled = false;
    }
}

// 添加复盘渲染函数
function formatReviewNumber(
    value,
    fractionDigits = 2
) {
    const number = Number(value);

    if (!Number.isFinite(number)) {
        return "--";
    }

    return number.toLocaleString(
        "zh-CN",
        {
            minimumFractionDigits:
                fractionDigits,

            maximumFractionDigits:
                fractionDigits
        }
    );
}


function setReviewText(
    elementId,
    value
) {
    const element =
        document.getElementById(
            elementId
        );

    if (!element) {
        return;
    }

    element.textContent = value;
}


function renderMarketHotSectors(
    sectors
) {
    const container =
        document.getElementById(
            "market-hot-sector-list"
        );

    if (!container) {
        return;
    }

    container.innerHTML = "";

    sectors.forEach((sector) => {
        const card =
            document.createElement(
                "article"
            );

        card.className =
            "market-hot-sector-card";

        const header =
            document.createElement(
                "div"
            );

        header.className =
            "market-hot-sector-card-header";

        const rank =
            document.createElement(
                "span"
            );

        rank.className =
            "market-hot-sector-rank";

        rank.textContent =
            `TOP ${sector.rank}`;

        const share =
            document.createElement(
                "span"
            );

        share.className =
            "market-hot-sector-share";

        share.textContent =
            `占比 ${formatReviewNumber(
                sector.turnover_share
            )}%`;

        header.append(
            rank,
            share
        );

        const name =
            document.createElement(
                "h4"
            );

        name.className =
            "market-hot-sector-name";

        name.textContent =
            sector.industry_display;

        const turnover =
            document.createElement(
                "div"
            );

        turnover.className =
            "market-hot-sector-turnover";

        const turnoverLabel =
            document.createElement(
                "span"
            );

        turnoverLabel.textContent =
            "行业成交额";

        const turnoverValue =
            document.createElement(
                "strong"
            );

        turnoverValue.textContent =
            `${formatReviewNumber(
                sector.turnover_yi
            )} 亿元`;

        turnover.append(
            turnoverLabel,
            turnoverValue
        );

        const stockPreview =
            document.createElement(
                "div"
            );

        stockPreview.className =
            "market-hot-stock-preview";

        sector.top_stocks
            .slice(0, 3)
            .forEach((stock) => {
                const chip =
                    document.createElement(
                        "span"
                    );

                chip.className =
                    "market-hot-stock-chip";

                const change =
                    Number(
                        stock.change_percent
                    );

                const changeText =
                    Number.isFinite(change)
                        ? `${change >= 0 ? "+" : ""}${change.toFixed(2)}%`
                        : "--";

                const chipName =
                    document.createElement(
                        "strong"
                    );

                chipName.textContent =
                    stock.name;

                const chipMeta =
                    document.createElement(
                        "small"
                    );

                chipMeta.textContent =
                    `${StockBoard.getBoardName(
                        stock.code
                    )} · ${changeText}`;

                chip.append(
                    chipName,
                    chipMeta
                );

                stockPreview.appendChild(
                    chip
                );
            });

        card.append(
            header,
            name,
            turnover,
            stockPreview
        );

        container.appendChild(card);
    });
}

// 卡片渲染
function isMissingReviewValue(value) {
    return (
        value === null
        || value === undefined
        || value === ""
        || Number.isNaN(Number(value))
    );
}


function formatReviewAmountYi(value) {
    if (isMissingReviewValue(value)) {
        return "--";
    }

    const amountYi =
        Number(value) / 100000000;

    return (
        `${formatReviewNumber(
            amountYi
        )} 亿元`
    );
}


function formatReviewMetric(
    value,
    suffix = "",
    fractionDigits = 2
) {
    if (isMissingReviewValue(value)) {
        return "--";
    }

    return (
        `${formatReviewNumber(
            Number(value),
            fractionDigits
        )}${suffix}`
    );
}


function createMarketStockMetric(
    label,
    value
) {
    const metric =
        document.createElement(
            "div"
        );

    metric.className =
        "market-hot-stock-metric";

    const labelElement =
        document.createElement(
            "span"
        );

    labelElement.textContent =
        label;

    const valueElement =
        document.createElement(
            "strong"
        );

    valueElement.textContent =
        value;

    metric.append(
        labelElement,
        valueElement
    );

    return metric;
}

function normalizeHotStockLimitReasonText(
    value
) {
    if (!value) {
        return "";
    }

    return String(value)
        .replace(/\r\n/g, "\n")
        .replace(/\r/g, "\n")
        .replace(/\n{3,}/g, "\n\n")
        .trim();
}

function extractHotStockLimitReasonSections(
    value
) {
    const text =
        normalizeHotStockLimitReasonText(
            value
        );

    const sectionTitles = [
        "今日事件/消息面",
        "行业资金/题材",
        "个股量价/基本面"
    ];

    if (!text) {
        return sectionTitles.map(
            (title) => ({
                title,
                content:
                    "暂无对应层面的AI分析。"
            })
        );
    }

    const sections = sectionTitles.map(
        (title, index) => {
            const nextTitle =
                sectionTitles[index + 1];

            const pattern = nextTitle
                ? new RegExp(
                    `${index + 1}[\\.、]?\\s*${title}[：:]?\\s*([\\s\\S]*?)(?=\\n?${index + 2}[\\.、]?\\s*${nextTitle}[：:]?)`
                )
                : new RegExp(
                    `${index + 1}[\\.、]?\\s*${title}[：:]?\\s*([\\s\\S]*)`
                );

            const match =
                text.match(pattern);

            const content = match
                ? match[1].trim()
                : "";

            return {
                title,
                content:
                    content
                    || "暂无对应层面的AI分析。"
            };
        }
    );

    const hasAnySection =
        sections.some(
            (section) =>
                section.content
                !== "暂无对应层面的AI分析。"
        );

    if (!hasAnySection) {
        sections[0].content = text;
        sections[1].content =
            "该条旧分析未按统一格式拆分，重新生成后会补齐。";
        sections[2].content =
            "该条旧分析未按统一格式拆分，重新生成后会补齐。";
    }

    return sections;
}

function renderHotStockLimitReason(
    container,
    value
) {
    container.innerHTML = "";

    const sections =
        extractHotStockLimitReasonSections(
            value
        );

    sections.forEach(
        (section, index) => {
            const item =
                document.createElement(
                    "div"
                );

            item.className =
                "market-hot-stock-limit-reason-item";

            const label =
                document.createElement(
                    "strong"
                );

            label.textContent =
                `${index + 1}. ${section.title}：`;

            const content =
                document.createElement(
                    "span"
                );

            content.textContent =
                section.content;

            item.append(
                label,
                content
            );

            container.appendChild(
                item
            );
        }
    );
}


function createMarketHotStockCard(
    stock
) {
    const card =
        document.createElement(
            "article"
        );

    card.className =
        "market-hot-stock-card";

    card.dataset.stockCode =
        stock.code;

    /*
     * 股票排名和代码。
     */
    const cardHeader =
        document.createElement(
            "div"
        );

    cardHeader.className =
        "market-hot-stock-card-header";

    const rank =
        document.createElement(
            "span"
        );

    rank.className =
        "market-hot-stock-rank";

    rank.textContent =
        `TOP ${stock.rank}`;

    const code =
        document.createElement(
            "span"
        );

    code.className =
        "market-hot-stock-code";

    code.textContent =
        stock.code;

    cardHeader.append(
        rank,
        code
    );

    /*
     * 股票名称和涨跌幅。
     */
    const nameRow =
        document.createElement(
            "div"
        );

    nameRow.className =
        "market-hot-stock-name-row";

    const name =
        document.createElement(
            "h4"
        );

    name.className =
        "market-hot-stock-name";

    name.textContent =
        stock.name;

    name.title =
        `${stock.name}（${stock.code}）`;

    const change =
        document.createElement(
            "span"
        );

    change.className =
        "market-hot-stock-change";

    if (
        isMissingReviewValue(
            stock.change_percent
        )
    ) {
        change.textContent = "--";

        change.classList.add(
            "is-neutral"
        );
    } else {
        const changeValue =
            Number(
                stock.change_percent
            );

        change.textContent =
            `${changeValue >= 0 ? "+" : ""}`
            + `${changeValue.toFixed(2)}%`;

        if (changeValue > 0) {
            change.classList.add(
                "is-up"
            );
        } else if (changeValue < 0) {
            change.classList.add(
                "is-down"
            );
        } else {
            change.classList.add(
                "is-neutral"
            );
        }
    }

    nameRow.append(
        name,
        change
    );

    const board =
        StockBoard.createLabel(
            stock.code
        );
    board.classList.add(
        "market-hot-stock-board"
    );

    /*
     * K线图容器。
     * 下一步会在这里绘制真实K线。
     */
    const kline =
        document.createElement(
            "div"
        );

    kline.className =
        "market-hot-stock-kline";

    kline.id =
        `market-stock-kline-${stock.code}`;

    kline.textContent =
        "K线图下一步接入";

    /*
     * 股票指标区域。
     */
    const metrics =
        document.createElement(
            "div"
        );

    metrics.className =
        "market-hot-stock-metrics";

    metrics.append(
        createMarketStockMetric(
            "最新价",
            formatReviewMetric(
                stock.latest_price,
                " 元"
            )
        ),

        createMarketStockMetric(
            "总市值",
            formatReviewAmountYi(
                stock.total_market_value
            )
        ),

        createMarketStockMetric(
            "成交额",
            formatReviewAmountYi(
                stock.amount
            )
        ),

        createMarketStockMetric(
            "换手率",
            formatReviewMetric(
                stock.turnover_rate,
                "%"
            )
        ),

        createMarketStockMetric(
            "量比",
            formatReviewMetric(
                stock.volume_ratio
            )
        ),

        createMarketStockMetric(
            "股东户数",
            formatReviewMetric(
                stock.shareholder_count,
                " 户",
                0
            )
        ),

        createMarketStockMetric(
            "估算控盘度",
            formatReviewMetric(
                stock.estimated_control_rate,
                "%"
            )
        ),

        createMarketStockMetric(
            "主力净流入",
            formatReviewAmountYi(
                stock.main_net_inflow
            )
        ),

        createMarketStockMetric(
            "近10日涨停",
            `${Number(
                stock.limit_up_count_10d
            ) || 0} 次`
        ),

        createMarketStockMetric(
            "当前连板",
            Number(
                stock.limit_streak
            ) > 0
                ? `${Number(
                    stock.limit_streak
                )} 板`
                : "0 板"
        )
    );

    /*
     * 涨停逻辑区域。
     */
    const limitInfo =
        document.createElement(
            "div"
        );

    limitInfo.className =
        "market-hot-stock-limit-info";

    const limitTitle =
        document.createElement(
            "div"
        );

    limitTitle.className =
        "market-hot-stock-limit-title";

    const limitTitleText =
        document.createElement(
            "span"
        );

    limitTitleText.textContent =
        "AI三层涨停逻辑";

    const limitTag =
        document.createElement(
            "span"
        );

    limitTag.className =
        "market-hot-stock-limit-tag";

    limitTag.textContent =
        stock.limit_reason
            ? "联网AI"
            : (
                stock.is_limit_up
                    ? "待分析"
                    : "非涨停"
            );

    const limitReason =
        document.createElement(
            "div"
        );

    limitReason.className =
        "market-hot-stock-limit-reason";

    if (stock.limit_reason) {
        renderHotStockLimitReason(
            limitReason,
            stock.limit_reason
        );
    } else {
        limitReason.textContent =
            "暂无涨停逻辑，后续支持补充。";
    }

    limitTitle.append(
        limitTitleText,
        limitTag
    );

    limitInfo.append(
        limitTitle,
        limitReason
    );

    card.append(
        cardHeader,
        nameRow,
        board,
        kline,
        metrics,
        limitInfo
    );

    return card;
}


function enableHorizontalWheelScroll(
    track
) {
    track.addEventListener(
        "wheel",
        (event) => {
            if (
                track.scrollWidth
                <= track.clientWidth
            ) {
                return;
            }

            /*
             * 鼠标停留在股票卡片区域时，
             * 将上下滚轮转换为左右滑动。
             */
            if (
                Math.abs(event.deltaY)
                > Math.abs(event.deltaX)
            ) {
                event.preventDefault();

                track.scrollLeft +=
                    event.deltaY;
            }
        },
        {
            passive: false
        }
    );
}

// 销毁旧 K 线实例函数
function disposeMarketHotStockKlineCharts() {
    Object.values(
        marketHotStockKlineCharts
    ).forEach((chart) => {
        if (
            chart
            && typeof chart.dispose
            === "function"
        ) {
            chart.dispose();
        }
    });

    Object.keys(
        marketHotStockKlineCharts
    ).forEach((stockCode) => {
        delete marketHotStockKlineCharts[
            stockCode
        ];
    });
}

function renderMarketHotStockSections(
    sectors
) {
    const container =
        document.getElementById(
            "market-hot-stock-sections"
        );

    if (!container) {
        return;
    }

    disposeMarketHotStockKlineCharts();

    container.innerHTML = "";

    if (
        !Array.isArray(sectors)
        || sectors.length === 0
    ) {
        container.innerHTML = `
            <div class="market-review-error">
                暂无热点行业股票数据
            </div>
        `;

        return;
    }

    sectors.forEach((sector) => {
        const group =
            document.createElement(
                "section"
            );

        group.className =
            "market-hot-stock-group";

        /*
         * 行业标题区域。
         */
        const groupHeader =
            document.createElement(
                "div"
            );

        groupHeader.className =
            "market-hot-stock-group-header";

        const titleArea =
            document.createElement(
                "div"
            );

        const eyebrow =
            document.createElement(
                "p"
            );

        eyebrow.className =
            "market-hot-stock-group-eyebrow";

        eyebrow.textContent =
            `HOT SECTOR ${sector.rank}`;

        const title =
            document.createElement(
                "h3"
            );

        title.className =
            "market-hot-stock-group-title";

        title.textContent =
            `热点行业${sector.rank} · `
            + `${sector.industry_display}`;

        titleArea.append(
            eyebrow,
            title
        );

        const summary =
            document.createElement(
                "div"
            );

        summary.className =
            "market-hot-stock-group-summary";

        summary.textContent =
            `成交额 `
            + `${formatReviewNumber(
                sector.turnover_yi
            )} 亿元`
            + ` · 占比 `
            + `${formatReviewNumber(
                sector.turnover_share
            )}%`;

        groupHeader.append(
            titleArea,
            summary
        );

        /*
         * 横向股票列表。
         */
        const track =
            document.createElement(
                "div"
            );

        track.className =
            "market-hot-stock-track";

        const stocks =
            Array.isArray(
                sector.top_stocks
            )
                ? sector.top_stocks
                : [];

        if (stocks.length === 0) {
            const emptyMessage =
                document.createElement(
                    "div"
                );

            emptyMessage.className =
                "market-review-error";

            emptyMessage.textContent =
                "该行业暂无股票数据";

            track.appendChild(
                emptyMessage
            );
        } else {
            stocks
                .slice(
                    0,
                    MARKET_HOT_STOCK_LIMIT_PER_SECTOR
                )
                .forEach((stock) => {
                    const card =
                        createMarketHotStockCard(
                            stock
                        );

                    track.appendChild(
                        card
                    );
                });
        }

        enableHorizontalWheelScroll(
            track
        );

        group.append(
            groupHeader,
            track
        );

        container.appendChild(
            group
        );
    });
}

// 添加单只股票迷你 K 线渲染函数
function renderMarketHotStockKline(
    stockCode,
    klineData
) {
    const container =
        document.getElementById(
            `market-stock-kline-${stockCode}`
        );

    if (!container) {
        return;
    }

    if (
        typeof echarts === "undefined"
    ) {
        container.textContent =
            "ECharts 未加载";

        return;
    }

    if (
        !klineData
        || !Array.isArray(
            klineData.dates
        )
        || !Array.isArray(
            klineData.values
        )
        || klineData.dates.length === 0
        || klineData.values.length === 0
    ) {
        container.textContent =
            "暂无K线数据";

        return;
    }

    /*
     * 防止同一股票重复初始化图表。
     */
    const oldChart =
        marketHotStockKlineCharts[
            stockCode
        ];

    if (oldChart) {
        oldChart.dispose();

        delete marketHotStockKlineCharts[
            stockCode
        ];
    }

    container.textContent = "";

    const chart =
        echarts.init(
            container,
            null,
            {
                renderer: "canvas"
            }
        );

    marketHotStockKlineCharts[
        stockCode
    ] = chart;

    const amountValues =
        Array.isArray(
            klineData.amounts_yi
        )
            ? klineData.amounts_yi
            : [];

    chart.setOption(
        {
            animation: false,

            grid: [
                {
                    top: 8,
                    right: 7,
                    height: "58%",
                    left: 7
                },
                {
                    right: 7,
                    bottom: 28,
                    height: "20%",
                    left: 34
                }
            ],

            tooltip: {
                trigger: "axis",
                triggerOn: "mousemove|click",
                showContent: true,
                confine: true,

                axisPointer: {
                    type: "line",

                    lineStyle: {
                        color:
                            "rgba(150, 205, 235, 0.35)"
                    }
                },

                backgroundColor:
                    "rgba(4, 15, 35, 0.96)",

                borderColor:
                    "rgba(68, 221, 255, 0.35)",

                textStyle: {
                    color: "#dff5ff",
                    fontSize: 10
                },

                formatter(params) {
                    const pointList =
                        (
                            Array.isArray(params)
                                ? params
                                : [params]
                        ).filter(Boolean);

                    const candle =
                        pointList.find(
                            (item) => {
                                return (
                                    item.seriesType
                                    === "candlestick"
                                );
                            }
                        );

                    const amount =
                        pointList.find(
                            (item) => {
                                return (
                                    item.seriesName
                                    === "成交额"
                                );
                            }
                        );

                    const firstPoint =
                        pointList[0];

                    const dataIndex =
                        candle
                            ? candle.dataIndex
                            : (
                                firstPoint
                                    ? firstPoint.dataIndex
                                    : -1
                            );

                    if (
                        !Number.isInteger(dataIndex)
                        || dataIndex < 0
                    ) {
                        return "";
                    }

                    const value =
                        candle
                            && Array.isArray(
                                candle.data
                            )
                            ? candle.data
                            : klineData.values[
                                dataIndex
                            ];

                    if (
                        !Array.isArray(value)
                        || value.length < 4
                    ) {
                        return "";
                    }

                    const date =
                        (
                            firstPoint
                            && firstPoint.axisValue
                        )
                        || klineData.dates[
                            dataIndex
                        ]
                        || "--";

                    const amountValue =
                        amount
                        && Number.isFinite(
                            Number(amount.data)
                        )
                            ? Number(amount.data)
                            : Number(
                                amountValues[
                                    dataIndex
                                ]
                            );

                    const amountText =
                        Number.isFinite(amountValue)
                            ? `${formatReviewNumber(
                                amountValue
                            )} 亿元`
                            : "--";

                    return `
                        <strong>${date}</strong>
                        <br>
                        开盘：${formatReviewNumber(value[0])}
                        <br>
                        收盘：${formatReviewNumber(value[1])}
                        <br>
                        最低：${formatReviewNumber(value[2])}
                        <br>
                        最高：${formatReviewNumber(value[3])}
                        <br>
                        每日成交额：${amountText}
                    `;
                }
            },

            axisPointer: {
                link: [
                    {
                        xAxisIndex: [
                            0,
                            1
                        ]
                    }
                ],

                label: {
                    show: false
                }
            },

            xAxis: [
                {
                    type: "category",
                    data: klineData.dates,
                    boundaryGap: true,

                    axisLine: {
                        show: false
                    },

                    axisTick: {
                        show: false
                    },

                    axisLabel: {
                        show: false
                    },

                    axisPointer: {
                        label: {
                            show: false
                        }
                    },

                    splitLine: {
                        show: false
                    }
                },
                {
                    type: "category",
                    gridIndex: 1,
                    data: klineData.dates,
                    boundaryGap: true,

                    axisLine: {
                        show: false
                    },

                    axisTick: {
                        show: false
                    },

                    axisLabel: {
                        show: false
                    },

                    axisPointer: {
                        label: {
                            show: false
                        }
                    },

                    splitLine: {
                        show: false
                    }
                },
            ],

            yAxis: [
                {
                    type: "value",
                    scale: true,

                    axisLine: {
                        show: false
                    },

                    axisTick: {
                        show: false
                    },

                    axisLabel: {
                        show: false
                    },

                    axisPointer: {
                        label: {
                            show: false
                        }
                    },

                    splitLine: {
                        show: true,

                        lineStyle: {
                            color:
                                "rgba(88, 140, 178, 0.08)",
                            type: "dashed"
                        }
                    }
                },
                {
                    type: "value",
                    gridIndex: 1,
                    scale: true,

                    axisLine: {
                        show: false
                    },

                    axisTick: {
                        show: false
                    },

                    axisLabel: {
                        show: false
                    },

                    axisPointer: {
                        label: {
                            show: false
                        }
                    },

                    splitLine: {
                        show: false
                    }
                }
            ],

            series: [
                {
                    name: klineData.name,
                    type: "candlestick",
                    data: klineData.values,

                    barMaxWidth: 8,
                    barMinWidth: 3,

                    itemStyle: {
                        /*
                         * A股习惯：
                         * 上涨红色，下降绿色。
                         */
                        color: "#ff5f78",
                        color0: "#2fd7b5",
                        borderColor:
                            "#ff5f78",
                        borderColor0:
                            "#2fd7b5"
                    },

                    emphasis: {
                        itemStyle: {
                            borderWidth: 2
                        }
                    }
                },
                {
                    name: "成交额",
                    type: "bar",
                    xAxisIndex: 1,
                    yAxisIndex: 1,
                    data: amountValues,
                    barMaxWidth: 8,

                    itemStyle: {
                        color(params) {
                            const candle =
                                klineData.values[
                                    params.dataIndex
                                ];

                            if (
                                !Array.isArray(
                                    candle
                                )
                                || candle.length < 2
                            ) {
                                return (
                                    "rgba(68, 221, 255, 0.35)"
                                );
                            }

                            return (
                                Number(candle[1])
                                >= Number(candle[0])
                            )
                                ? "rgba(255, 95, 120, 0.55)"
                                : "rgba(47, 215, 181, 0.55)";
                        }
                    }
                }
            ]
        },
        true
    );
}

function setMarketHotStockKlineMessage(
    stockCode,
    message
) {
    const container =
        document.getElementById(
            `market-stock-kline-${stockCode}`
        );

    if (!container) {
        return;
    }

    const chart =
        marketHotStockKlineCharts[
            stockCode
        ];

    if (chart) {
        chart.dispose();

        delete marketHotStockKlineCharts[
            stockCode
        ];
    }

    container.textContent =
        message;
}

// 添加批量加载 K 线函数
async function loadMarketHotStockKlines() {
    const klineContainers =
        document.querySelectorAll(
            ".market-hot-stock-kline"
        );

    if (
        klineContainers.length === 0
    ) {
        return;
    }

    klineContainers.forEach(
        (container) => {
            container.textContent =
                "正在加载K线……";
        }
    );

    try {
        const response = await fetch(
            marketHotStockKlineApiUrl,
            {
                cache: "no-store"
            }
        );

        if (!response.ok) {
            throw new Error(
                `热点股票K线接口请求失败：HTTP ${response.status}`
            );
        }

        const data =
            await response.json();

        if (
            data.status !== "ok"
            || !data.items
            || typeof data.items
            !== "object"
        ) {
            throw new Error(
                "热点股票K线接口返回格式不正确"
            );
        }

        /*
         * 为每张已经生成的股票卡片绘制K线。
         */
        klineContainers.forEach(
            (container) => {
                const stockCode =
                    container.id.replace(
                        "market-stock-kline-",
                        ""
                    );

                const klineData =
                    data.items[
                        stockCode
                    ];

                if (!klineData) {
                    setMarketHotStockKlineMessage(
                        stockCode,
                        "暂无K线数据"
                    );

                    return;
                }

                renderMarketHotStockKline(
                    stockCode,
                    klineData
                );
            }
        );

        if (
            Array.isArray(
                data.failed_items
            )
            && data.failed_items.length > 0
        ) {
            console.warn(
                "部分热点股票K线加载失败：",
                data.failed_items
            );
        }
    } catch (error) {
        console.error(
            "Hot stock kline loading error:",
            error
        );

        klineContainers.forEach(
            (container) => {
                const stockCode =
                    container.id.replace(
                        "market-stock-kline-",
                        ""
                    );

                setMarketHotStockKlineMessage(
                    stockCode,
                    "K线加载失败"
                );
            }
        );
    }
}

// 添加弹窗基础函数
    // 设置弹窗文字
function setTurnoverHistoryText(
    elementId,
    value
) {
    const element =
        document.getElementById(
            elementId
        );

    if (!element) {
        return;
    }

    element.textContent = value;
}
    // 打开弹窗
function openMarketTurnoverModal() {
    const modal =
        document.getElementById(
            "market-turnover-modal"
        );

    if (!modal) {
        return;
    }

    modal.classList.add(
        "is-open"
    );

    modal.setAttribute(
        "aria-hidden",
        "false"
    );

    document.body.classList.add(
        "is-turnover-modal-open"
    );

    window.requestAnimationFrame(
        () => {
            if (
                marketTurnoverHistoryChart
            ) {
                marketTurnoverHistoryChart
                    .resize();
            }
        }
    );
}
// 关闭弹窗
function closeMarketTurnoverModal() {
    const modal =
        document.getElementById(
            "market-turnover-modal"
        );

    if (!modal) {
        return;
    }

    /*
     * 关闭弹窗前，先把焦点从弹窗内部移走，
     * 避免 aria-hidden 无障碍警告。
     */
    const activeElement =
        document.activeElement;

    if (
        activeElement
        && activeElement instanceof HTMLElement
        && modal.contains(activeElement)
    ) {
        activeElement.blur();
    }

    modal.classList.remove(
        "is-open"
    );

    modal.setAttribute(
        "aria-hidden",
        "true"
    );

    document.body.classList.remove(
        "is-turnover-modal-open"
    );

    const trigger =
        document.getElementById(
            "market-turnover-link"
        );

    window.requestAnimationFrame(
        () => {
            if (
                trigger
                && typeof trigger.focus
                === "function"
            ) {
                trigger.focus();
            }
        }
    );
}

// 打开今日市场复盘股票明细弹窗
function openMarketStockModal() {
    const modal =
        document.getElementById(
            "market-stock-modal"
        );

    if (!modal) {
        return;
    }

    /*
     * HTML中默认设置了hidden，
     * 打开前必须先取消隐藏。
     */
    modal.hidden = false;

    modal.setAttribute(
        "aria-hidden",
        "false"
    );

    modal.classList.add(
        "is-open"
    );

    document.body.classList.add(
        "is-market-stock-modal-open"
    );
}


// 关闭今日市场复盘股票明细弹窗
function closeMarketStockModal() {
    const modal =
        document.getElementById(
            "market-stock-modal"
        );

    if (!modal) {
        return;
    }

    /*
     * 关闭弹窗前移走内部焦点，
     * 避免浏览器无障碍警告。
     */
    const activeElement =
        document.activeElement;

    if (
        activeElement
        && activeElement
            instanceof HTMLElement
        && modal.contains(
            activeElement
        )
    ) {
        activeElement.blur();
    }

    modal.classList.remove(
        "is-open"
    );

    modal.setAttribute(
        "aria-hidden",
        "true"
    );

    document.body.classList.remove(
        "is-market-stock-modal-open"
    );

    modal.hidden = true;
}

// 创建股票明细表格单元格
function createMarketStockTableCell(
    value,
    className = ""
) {
    const cell =
        document.createElement(
            "td"
        );

    const displayValue =
        value === null
        || value === undefined
        || value === ""
            ? "--"
            : String(value);

    cell.textContent =
        displayValue;

    cell.title =
        displayValue;

    if (className) {
        cell.className =
            className;
    }

    return cell;
}


// 显示股票明细加载状态
function renderMarketStockModalLoading(
    title
) {
    const titleElement =
        document.getElementById(
            "market-stock-modal-title"
        );

    const dateElement =
        document.getElementById(
            "market-stock-modal-date"
        );

    const countElement =
        document.getElementById(
            "market-stock-modal-count"
        );

    const messageElement =
        document.getElementById(
            "market-stock-modal-loading"
        );

    const tableBody =
        document.getElementById(
            "market-stock-modal-body"
        );

    if (titleElement) {
        titleElement.textContent =
            title || "股票明细";
    }

    if (dateElement) {
        dateElement.textContent =
            "--";
    }

    if (countElement) {
        countElement.textContent =
            "正在加载";
    }

    if (messageElement) {
        messageElement.hidden =
            false;

        messageElement.textContent =
            "正在加载股票明细……";
    }

    if (tableBody) {
        tableBody.innerHTML = `
            <tr>
                <td
                    colspan="9"
                    class="market-stock-modal-empty"
                >
                    正在加载股票数据……
                </td>
            </tr>
        `;
    }
}


// 显示股票明细加载错误
function renderMarketStockModalError(
    message
) {
    const countElement =
        document.getElementById(
            "market-stock-modal-count"
        );

    const messageElement =
        document.getElementById(
            "market-stock-modal-loading"
        );

    const tableBody =
        document.getElementById(
            "market-stock-modal-body"
        );

    if (countElement) {
        countElement.textContent =
            "加载失败";
    }

    if (messageElement) {
        messageElement.hidden =
            false;

        messageElement.textContent =
            message
            || "股票明细加载失败";
    }

    if (tableBody) {
        tableBody.innerHTML = `
            <tr>
                <td
                    colspan="9"
                    class="market-stock-modal-empty"
                >
                    暂时无法读取股票明细
                </td>
            </tr>
        `;
    }
}


// 渲染股票明细表格
function renderMarketStockModalStocks(
    data
) {
    const titleElement =
        document.getElementById(
            "market-stock-modal-title"
        );

    const dateElement =
        document.getElementById(
            "market-stock-modal-date"
        );

    const countElement =
        document.getElementById(
            "market-stock-modal-count"
        );

    const messageElement =
        document.getElementById(
            "market-stock-modal-loading"
        );

    const tableBody =
        document.getElementById(
            "market-stock-modal-body"
        );

    if (!tableBody) {
        return;
    }

    const stocks =
        Array.isArray(
            data.stocks
        )
            ? data.stocks
            : [];

    if (titleElement) {
        titleElement.textContent =
            data.title
            || "股票明细";
    }

    if (dateElement) {
        dateElement.textContent =
            data.trade_date
            || "--";
    }

    if (countElement) {
        countElement.textContent =
            `共 ${stocks.length} 只`;
    }

    if (messageElement) {
        messageElement.hidden =
            true;
    }

    tableBody.innerHTML = "";

    if (stocks.length === 0) {
        tableBody.innerHTML = `
            <tr>
                <td
                    colspan="9"
                    class="market-stock-modal-empty"
                >
                    当前分类暂无股票数据
                </td>
            </tr>
        `;

        return;
    }

    const fragment =
        document.createDocumentFragment();

    stocks.forEach((stock) => {
        const row =
            document.createElement(
                "tr"
            );

        /*
         * 股票名称和代码。
         */
        const stockCell =
            document.createElement(
                "td"
            );

        const stockName =
            document.createElement(
                "strong"
            );

        const stockCode =
            document.createElement(
                "span"
            );

        stockName.textContent =
            stock.name || "--";

        stockCode.textContent =
            stock.code || "--";

        stockCode.className =
            "market-stock-table-code";

        const stockBoard =
            StockBoard.createLabel(
                stock.code
            );

        stockCell.append(
            stockName,
            document.createElement("br"),
            stockCode,
            document.createElement("br"),
            stockBoard
        );

        /*
         * 涨跌幅。
         */
        const changeValue =
            Number(
                stock.change_percent
            );

        const changeText =
            Number.isFinite(
                changeValue
            )
                ? (
                    `${changeValue >= 0
                        ? "+"
                        : ""}`
                    + `${changeValue.toFixed(
                        2
                    )}%`
                )
                : "--";

        const changeClass =
            !Number.isFinite(
                changeValue
            )
                ? "is-neutral"
                : (
                    changeValue > 0
                        ? "is-up"
                        : (
                            changeValue < 0
                                ? "is-down"
                                : "is-neutral"
                        )
                );

        /*
         * 收盘价。
         */
        const priceValue =
            Number(
                stock.latest_price
            );

        const priceText =
            Number.isFinite(
                priceValue
            )
                ? (
                    `${formatReviewNumber(
                        priceValue
                    )} 元`
                )
                : "--";

        /*
         * 成交额。
         */
        const amountYiValue =
            Number(
                stock.amount_yi
            );

        const amountText =
            Number.isFinite(
                amountYiValue
            )
                ? (
                    `${formatReviewNumber(
                        amountYiValue
                    )} 亿元`
                )
                : "--";

        /*
         * 连板数。
         */
        const streakValue =
            Number(
                stock.limit_streak
            );

        const streakText =
            Number.isFinite(
                streakValue
            )
            && streakValue > 0
                ? `${streakValue} 板`
                : "--";

        /*
         * 近10日涨停次数。
         */
        const tenDayValue =
            Number(
                stock.limit_up_count_10d
            );

        const tenDayText =
            Number.isFinite(
                tenDayValue
            )
                ? `${tenDayValue} 次`
                : "--";

        row.append(
            stockCell,

            createMarketStockTableCell(
                stock.industry
                || "未分类"
            ),

            createMarketStockTableCell(
                stock.main_business
                || "暂无数据"
            ),

            createMarketStockTableCell(
                stock.main_products
                || "暂无数据"
            ),

            createMarketStockTableCell(
                changeText,
                changeClass
            ),

            createMarketStockTableCell(
                priceText
            ),

            createMarketStockTableCell(
                amountText
            ),

            createMarketStockTableCell(
                streakText
            ),

            createMarketStockTableCell(
                tenDayText
            )
        );

        fragment.appendChild(
            row
        );
    });

    tableBody.appendChild(
        fragment
    );
}

// 请求今日市场复盘股票明细
async function loadMarketReviewStocks(
    category,
    loadingTitle
) {
    renderMarketStockModalLoading(
        loadingTitle
    );

    const queryParams =
        new URLSearchParams();

    queryParams.set(
        "category",
        category
    );

    const requestUrl =
        `${marketReviewStocksApiUrl}`
        + `?${queryParams.toString()}`;

    try {
        const response = await fetch(
            requestUrl,
            {
                cache: "no-store"
            }
        );

        if (!response.ok) {
            let errorMessage =
                `股票明细接口请求失败：`
                + `HTTP ${response.status}`;

            /*
             * 尝试读取后端返回的具体错误信息。
             */
            try {
                const errorData =
                    await response.json();

                if (errorData.detail) {
                    errorMessage =
                        errorData.detail;
                }
            } catch (
                parseError
            ) {
                console.warn(
                    "无法解析股票明细错误信息：",
                    parseError
                );
            }

            throw new Error(
                errorMessage
            );
        }

        const data =
            await response.json();

        if (
            data.status !== "ok"
            || !Array.isArray(
                data.stocks
            )
        ) {
            throw new Error(
                "股票明细接口返回格式不正确"
            );
        }

        renderMarketStockModalStocks(
            data
        );
    } catch (error) {
        console.error(
            "Market review stock loading error:",
            error
        );

        renderMarketStockModalError(
            error.message
            || "股票明细加载失败"
        );
    }
}

// 绑定市场复盘股票分类卡片点击事件
function bindMarketStockModalOpenEvents() {
    const categoryButtons =
        document.querySelectorAll(
            "[data-market-stock-category]"
        );

    if (
        categoryButtons.length === 0
    ) {
        return;
    }

    const categoryTitleMap = {
        limit_up: "涨停股票",
        second_board: "二连板股票",
        high_board: "三连板及以上股票",
        limit_down: "跌停股票"
    };

    categoryButtons.forEach(
        (button) => {
            button.addEventListener(
                "click",
                async () => {
                    const category =
                        button.dataset
                            .marketStockCategory;

                    if (!category) {
                        return;
                    }

                    const loadingTitle =
                        categoryTitleMap[
                            category
                        ]
                        || "股票明细";

                    openMarketStockModal();

                    await loadMarketReviewStocks(
                        category,
                        loadingTitle
                    );
                }
            );
        }
    );
}

// 渲染顶部统计数据
function renderMarketTurnoverSummary(
    latestSummary
) {
    if (!latestSummary) {
        return;
    }

    setTurnoverHistoryText(
        "turnover-history-latest-date",
        latestSummary.trade_date || "--"
    );

    setTurnoverHistoryText(
        "turnover-history-latest-value",
        isMissingReviewValue(
            latestSummary.total_turnover_yi
        )
            ? "--"
            : `${formatReviewNumber(
                latestSummary
                    .total_turnover_yi
            )} 亿元`
    );

    setTurnoverHistoryText(
        "turnover-history-status",
        latestSummary.turnover_status
            || "--"
    );

    setTurnoverHistoryText(
        "turnover-history-ma5",
        isMissingReviewValue(
            latestSummary
                .turnover_ma5_yi
        )
            ? "--"
            : `${formatReviewNumber(
                latestSummary
                    .turnover_ma5_yi
            )} 亿元`
    );

    setTurnoverHistoryText(
        "turnover-history-ma10",
        isMissingReviewValue(
            latestSummary
                .turnover_ma10_yi
        )
            ? "--"
            : `${formatReviewNumber(
                latestSummary
                    .turnover_ma10_yi
            )} 亿元`
    );

    const changeElement =
        document.getElementById(
            "turnover-history-change"
        );

    if (!changeElement) {
        return;
    }

    changeElement.classList.remove(
        "is-up",
        "is-down",
        "is-neutral"
    );

    if (
        isMissingReviewValue(
            latestSummary
                .turnover_change_yi
        )
        || isMissingReviewValue(
            latestSummary
                .turnover_change_percent
        )
    ) {
        changeElement.textContent = "--";

        changeElement.classList.add(
            "is-neutral"
        );

        return;
    }

    const changeYi = Number(
        latestSummary.turnover_change_yi
    );

    const changePercent = Number(
        latestSummary
            .turnover_change_percent
    );

    const direction =
        changeYi >= 0
            ? "增加"
            : "减少";

    changeElement.textContent =
        `${direction} `
        + `${formatReviewNumber(
            Math.abs(changeYi)
        )}亿元 `
        + `(${Math.abs(
            changePercent
        ).toFixed(2)}%)`;

    changeElement.classList.add(
        changeYi >= 0
            ? "is-up"
            : "is-down"
    );
}

// 绘制成交额趋势图
function renderMarketTurnoverHistoryChart(
    items
) {
    const container =
        document.getElementById(
            "market-turnover-history-chart"
        );

    const message =
        document.getElementById(
            "market-turnover-chart-loading"
        );

    if (!container) {
        return;
    }

    if (
        typeof echarts === "undefined"
    ) {
        if (message) {
            message.textContent =
                "ECharts 未加载";

            message.classList.add(
                "is-error"
            );
        }

        return;
    }

    if (
        !Array.isArray(items)
        || items.length === 0
    ) {
        if (message) {
            message.textContent =
                "暂无历史成交额数据";

            message.classList.add(
                "is-error"
            );
        }

        return;
    }

    if (message) {
        message.classList.add(
            "is-hidden"
        );
    }

    container.style.display =
        "block";

    if (marketTurnoverHistoryChart) {
        marketTurnoverHistoryChart
            .dispose();
    }

    marketTurnoverHistoryChart =
        echarts.init(container);

    const dates = items.map(
        (item) => item.trade_date
    );

    const turnoverValues = items.map(
        (item) =>
            Number(
                item.total_turnover_yi
            ) || 0
    );

    const ma5Values = items.map(
        (item) =>
            item.turnover_ma5_yi
            === null
                ? null
                : Number(
                    item.turnover_ma5_yi
                )
    );

    const ma10Values = items.map(
        (item) =>
            item.turnover_ma10_yi
            === null
                ? null
                : Number(
                    item.turnover_ma10_yi
                )
    );

    const initialStart = Math.max(
        0,
        100 - (
            35 / items.length
            * 100
        )
    );

    marketTurnoverHistoryChart.setOption(
        {
            animationDuration: 450,

            legend: {
                top: 16,
                right: 18,

                data: [
                    "每日成交额（亿元）",
                    "5日均值",
                    "10日均值"
                ],

                textStyle: {
                    color: "#8ca8bd",
                    fontSize: 11
                },

                itemWidth: 15,
                itemHeight: 7
            },

            tooltip: {
                trigger: "axis",
                confine: true,

                axisPointer: {
                    type: "shadow"
                },

                backgroundColor:
                    "rgba(4, 15, 35, 0.97)",

                borderColor:
                    "rgba(68, 221, 255, 0.35)",

                textStyle: {
                    color: "#dff5ff",
                    fontSize: 11
                },

                formatter(params) {
                    const index =
                        params[0]
                            .dataIndex;

                    const item =
                        items[index];

                    const changeValue =
                        Number(
                            item
                                .turnover_change_yi
                        );

                    const changePercent =
                        Number(
                            item
                                .turnover_change_percent
                        );

                    const changeText = (
                        Number.isFinite(
                            changeValue
                        )
                        && Number.isFinite(
                            changePercent
                        )
                    )
                        ? (
                            `${changeValue >= 0
                                ? "增加"
                                : "减少"} `
                            + `${formatReviewNumber(
                                Math.abs(
                                    changeValue
                                )
                            )}亿元 `
                            + `(${Math.abs(
                                changePercent
                            ).toFixed(2)}%)`
                        )
                        : "暂无比较";

                    return `
                        <strong>
                            ${item.trade_date}
                        </strong>
                        <br>
                        成交额：
                        ${formatReviewNumber(
                            item.total_turnover_yi
                        )}亿元
                        <br>
                        较上一日：${changeText}
                        <br>
                        量能状态：
                        ${item.turnover_status}
                        <br>
                        5日均值：
                        ${
                            item.turnover_ma5_yi
                            === null
                                ? "--"
                                : `${formatReviewNumber(
                                    item
                                        .turnover_ma5_yi
                                )}亿元`
                        }
                        <br>
                        10日均值：
                        ${
                            item.turnover_ma10_yi
                            === null
                                ? "--"
                                : `${formatReviewNumber(
                                    item
                                        .turnover_ma10_yi
                                )}亿元`
                        }
                        <br>
                        涨停：
                        ${item.limit_up_count}只
                        · 跌停：
                        ${item.limit_down_count}只
                    `;
                }
            },

            grid: {
                top: 64,
                right: 24,
                bottom: 72,
                left: 68
            },

            xAxis: {
                type: "category",
                data: dates,
                boundaryGap: true,

                axisLine: {
                    lineStyle: {
                        color:
                            "rgba(104, 150, 181, 0.24)"
                    }
                },

                axisTick: {
                    show: false
                },

                axisLabel: {
                    color: "#6f8ca3",
                    fontSize: 10,
                    hideOverlap: true,

                    formatter(value) {
                        return value.slice(5);
                    }
                }
            },

            yAxis: {
                type: "value",
                name: "成交额（亿元）",
                scale: true,

                nameTextStyle: {
                    color: "#718da5",
                    fontSize: 10
                },

                axisLine: {
                    show: false
                },

                axisTick: {
                    show: false
                },

                axisLabel: {
                    color: "#6f8ca3",
                    fontSize: 10,

                    formatter(value) {
                        if (value >= 10000) {
                            return (
                                `${formatReviewNumber(
                                    value / 10000
                                )}万亿`
                            );
                        }

                        return `${formatReviewNumber(
                            value,
                            0
                        )}亿`;
                    }
                },

                splitLine: {
                    lineStyle: {
                        color:
                            "rgba(90, 142, 178, 0.09)",
                        type: "dashed"
                    }
                }
            },

            dataZoom: [
                {
                    type: "inside",
                    start: initialStart,
                    end: 100
                },
                {
                    type: "slider",
                    start: initialStart,
                    end: 100,
                    height: 18,
                    bottom: 20,
                    borderColor:
                        "rgba(68, 221, 255, 0.12)",

                    backgroundColor:
                        "rgba(4, 18, 42, 0.7)",

                    fillerColor:
                        "rgba(68, 221, 255, 0.12)",

                    handleStyle: {
                        color: "#44ddff"
                    },

                    textStyle: {
                        color: "#67859d",
                        fontSize: 9
                    }
                }
            ],

            series: [
                {
                    name: "每日成交额（亿元）",
                    type: "bar",
                    data: turnoverValues,
                    barMaxWidth: 15,

                    itemStyle: {
                        borderRadius: [
                            4,
                            4,
                            0,
                            0
                        ],

                        color(params) {
                            const item =
                                items[
                                    params.dataIndex
                                ];

                            const change =
                                Number(
                                    item
                                        .turnover_change_percent
                                );

                            if (
                                !Number.isFinite(
                                    change
                                )
                            ) {
                                return "#44ddff";
                            }

                            return change >= 0
                                ? "#ff657c"
                                : "#39dfbf";
                        }
                    }
                },
                {
                    name: "5日均值",
                    type: "line",
                    data: ma5Values,
                    smooth: true,
                    showSymbol: false,
                    connectNulls: false,
                    lineStyle: {
                        width: 2,
                        color: "#44ddff"
                    },
                    itemStyle: {
                        color: "#44ddff"
                    }
                },
                {
                    name: "10日均值",
                    type: "line",
                    data: ma10Values,
                    smooth: true,
                    showSymbol: false,
                    connectNulls: false,
                    lineStyle: {
                        width: 2,
                        color: "#b46cff"
                    },
                    itemStyle: {
                        color: "#b46cff"
                    }
                }
            ]
        },
        true
    );
}

    // 加载历史数据
async function loadMarketTurnoverHistory() {
    const message =
        document.getElementById(
            "market-turnover-chart-loading"
        );

    const chartContainer =
        document.getElementById(
            "market-turnover-history-chart"
        );

    if (message) {
        message.textContent =
            "正在加载成交额历史数据……";

        message.classList.remove(
            "is-error",
            "is-hidden"
        );
    }

    if (chartContainer) {
        chartContainer.style.display =
            "none";
    }

    try {
        let data =
            marketTurnoverHistoryCache;

        if (!data) {
            const response = await fetch(
                marketReviewHistoryApiUrl,
                {
                    cache: "no-store"
                }
            );

            if (!response.ok) {
                throw new Error(
                    `成交额历史接口失败：HTTP ${response.status}`
                );
            }

            data = await response.json();

            if (
                data.status !== "ok"
                || !Array.isArray(
                    data.items
                )
            ) {
                throw new Error(
                    "成交额历史接口返回格式不正确"
                );
            }

            marketTurnoverHistoryCache =
                data;
        }

        renderMarketTurnoverSummary(
            data.latest_summary
        );

        renderMarketTurnoverHistoryChart(
            data.items
        );

    } catch (error) {
        console.error(
            "Market turnover history error:",
            error
        );

        if (message) {
            message.textContent =
                "成交额历史数据加载失败";

            message.classList.add(
                "is-error"
            );
        }
    }
}

// 绑定点击和关闭事件
function bindMarketTurnoverModalEvents() {
    const turnoverButton =
        document.getElementById(
            "market-turnover-link"
        );

    const closeButton =
        document.getElementById(
            "market-turnover-modal-close"
        );

    const backdrop =
        document.querySelector(
            "[data-turnover-modal-close]"
        );

    if (turnoverButton) {
        turnoverButton.addEventListener(
            "click",
            async () => {
                openMarketTurnoverModal();

                await loadMarketTurnoverHistory();
            }
        );
    }

    if (closeButton) {
        closeButton.addEventListener(
            "click",
            closeMarketTurnoverModal
        );
    }

    if (backdrop) {
        backdrop.addEventListener(
            "click",
            closeMarketTurnoverModal
        );
    }

    document.addEventListener(
        "keydown",
        (event) => {
            if (event.key === "Escape") {
                closeMarketTurnoverModal();
            }
        }
    );
}

function openMarketReviewHistoryModal() {
    const modal =
        document.getElementById(
            "market-review-history-modal"
        );

    if (!modal) {
        return;
    }

    modal.hidden = false;
    modal.setAttribute(
        "aria-hidden",
        "false"
    );
    document.body.classList.add(
        "modal-open"
    );
}

function closeMarketReviewHistoryModal() {
    const modal =
        document.getElementById(
            "market-review-history-modal"
        );

    if (!modal) {
        return;
    }

    modal.hidden = true;
    modal.setAttribute(
        "aria-hidden",
        "true"
    );
    document.body.classList.remove(
        "modal-open"
    );
}

function renderMarketReviewHistoryMessage(
    message,
    isError = false
) {
    const loadingElement =
        document.getElementById(
            "market-review-history-loading"
        );

    const detailElement =
        document.getElementById(
            "market-review-history-detail"
        );

    if (detailElement) {
        detailElement.hidden = true;
    }

    if (loadingElement) {
        loadingElement.hidden = false;
        loadingElement.textContent = message;
        loadingElement.classList.toggle(
            "is-error",
            isError
        );
    }
}

function renderMarketReviewHistoryDateList(
    items
) {
    const listElement =
        document.getElementById(
            "market-review-history-date-list"
        );

    if (!listElement) {
        return [];
    }

    const historyItems = items
        .slice()
        .reverse()
        .filter((item) =>
            item.trade_date
            !== currentMarketReviewTradeDate
        );

    const displayItems = historyItems.length
        ? historyItems
        : items.slice().reverse();

    if (!displayItems.length) {
        listElement.innerHTML = `
            <div class="market-review-history-message">
                暂无历史复盘日期
            </div>
        `;

        return [];
    }

    listElement.innerHTML = "";

    displayItems.forEach((item) => {
        const button =
            document.createElement(
                "button"
            );

        button.className =
            "market-review-history-date-button";
        button.type = "button";
        button.dataset.tradeDate =
            item.trade_date;

        const dateText =
            document.createElement(
                "strong"
            );

        dateText.textContent =
            item.trade_date;

        const metaText =
            document.createElement(
                "span"
            );

        metaText.textContent =
            `成交额 ${formatReviewNumber(
                item.total_turnover_yi
            )} 亿元`;

        button.append(
            dateText,
            metaText
        );

        button.addEventListener(
            "click",
            () => {
                loadMarketReviewHistoryDetail(
                    item.trade_date,
                    button
                );
            }
        );

        listElement.appendChild(
            button
        );
    });

    return Array.from(
        listElement.querySelectorAll(
            ".market-review-history-date-button"
        )
    );
}

function setMarketReviewHistoryText(
    elementId,
    value
) {
    const element =
        document.getElementById(
            elementId
        );

    if (element) {
        element.textContent = value;
    }
}

function renderAiAnalysisWithRiskNotice(
    elementId,
    analysisText
) {
    const element =
        document.getElementById(
            elementId
        );

    if (!element) {
        return;
    }

    element.innerHTML = "";

    const contentElement =
        document.createElement(
            "span"
        );

    contentElement.textContent =
        analysisText;

    const noticeElement =
        document.createElement(
            "strong"
        );

    noticeElement.className =
        "ai-analysis-risk-notice";

    noticeElement.textContent =
        "AI分析内容仅供参考！股市有风险，投资需谨慎！";

    element.append(
        contentElement,
        document.createElement(
            "br"
        ),
        noticeElement
    );
}

function renderMarketReviewHistoryChangeSummary(
    summary
) {
    const summaryElement =
        document.getElementById(
            "market-review-history-summary"
        );

    if (!summaryElement) {
        return;
    }

    summaryElement.innerHTML = "";

    if (
        summary.turnover_change_yi === null
        || summary.turnover_change_percent === null
    ) {
        summaryElement.textContent =
            "暂无上一交易日对比";

        return;
    }

    const changeValue = Number(
        summary.turnover_change_yi
    );

    const changePercent = Number(
        summary.turnover_change_percent
    );

    if (
        !Number.isFinite(
            changeValue
        )
        || !Number.isFinite(
            changePercent
        )
    ) {
        summaryElement.textContent =
            "暂无上一交易日对比";

        return;
    }

    const isIncrease =
        changeValue >= 0;

    const changeClass = isIncrease
        ? "is-up"
        : "is-down";

    const amountElement =
        document.createElement(
            "strong"
        );

    amountElement.className =
        `market-review-history-change ${changeClass}`;

    amountElement.textContent =
        `${isIncrease ? "增加" : "减少"} ${formatReviewNumber(
            Math.abs(
                changeValue
            )
        )} 亿元`;

    const percentElement =
        document.createElement(
            "strong"
        );

    percentElement.className =
        `market-review-history-change ${changeClass}`;

    percentElement.textContent =
        `${isIncrease ? "+" : "-"}${formatReviewNumber(
            Math.abs(
                changePercent
            )
        )}%`;

    summaryElement.append(
        "较上一交易日",
        amountElement,
        "，",
        percentElement
    );
}

function renderMarketReviewHistoryDetail(
    data
) {
    const loadingElement =
        document.getElementById(
            "market-review-history-loading"
        );

    const detailElement =
        document.getElementById(
            "market-review-history-detail"
        );

    const summary = data.market_summary;

    if (loadingElement) {
        loadingElement.hidden = true;
    }

    if (detailElement) {
        detailElement.hidden = false;
    }

    setMarketReviewHistoryText(
        "market-review-history-detail-title",
        `${data.trade_date} 市场复盘`
    );

    renderMarketReviewHistoryChangeSummary(
        summary
    );

    setMarketReviewHistoryText(
        "history-total-turnover",
        `${formatReviewNumber(
            summary.total_turnover_yi
        )} 亿元`
    );

    setMarketReviewHistoryText(
        "history-limit-up",
        `${summary.limit_up_count} 只`
    );

    setMarketReviewHistoryText(
        "history-second-board",
        `${summary.second_board_count} 只`
    );

    setMarketReviewHistoryText(
        "history-high-board",
        `${summary.high_board_count} 只`
    );

    setMarketReviewHistoryText(
        "history-limit-down",
        `${summary.limit_down_count} 只`
    );

    renderAiAnalysisWithRiskNotice(
        "market-review-history-ai-text",
        summary.ai_turnover_reason
            ? summary.ai_turnover_reason
            : "该日暂未生成AI成交额分析。"
    );

    const sectorList =
        document.getElementById(
            "market-review-history-sector-list"
        );

    if (!sectorList) {
        return;
    }

    sectorList.innerHTML = "";

    data.top_sectors
        .slice(0, 9)
        .forEach((sector) => {
            const item =
                document.createElement(
                    "article"
                );

            item.className =
                "market-review-history-sector-item";

            const title =
                document.createElement(
                    "strong"
                );

            title.textContent =
                `${sector.rank}. ${sector.industry_display}`;

            const meta =
                document.createElement(
                    "span"
                );

            meta.textContent =
                `成交额 ${formatReviewNumber(
                    sector.turnover_yi
                )} 亿元 · 涨停 ${
                    sector.limit_up_count
                } 只`;

            item.append(
                title,
                meta
            );

            sectorList.appendChild(
                item
            );
        });
}

async function loadMarketReviewHistoryDetail(
    tradeDate,
    activeButton
) {
    const dateButtons =
        document.querySelectorAll(
            ".market-review-history-date-button"
        );

    dateButtons.forEach((button) => {
        button.classList.toggle(
            "is-active",
            button === activeButton
        );
    });

    renderMarketReviewHistoryMessage(
        "正在加载该日复盘内容……"
    );

    try {
        const queryParams =
            new URLSearchParams();

        queryParams.set(
            "trade_date",
            tradeDate
        );

        const response = await fetch(
            `${marketReviewApiUrl}?${queryParams.toString()}`,
            {
                cache: "no-store"
            }
        );

        if (!response.ok) {
            throw new Error(
                `历史复盘详情接口失败：HTTP ${response.status}`
            );
        }

        const data =
            await response.json();

        if (
            data.status !== "ok"
            || !data.market_summary
        ) {
            throw new Error(
                "历史复盘详情接口返回格式不正确"
            );
        }

        renderMarketReviewHistoryDetail(
            data
        );
    } catch (error) {
        console.error(
            "Market review history detail error:",
            error
        );

        renderMarketReviewHistoryMessage(
            error.message
            || "历史复盘内容加载失败",
            true
        );
    }
}

async function loadMarketReviewHistoryArchive() {
    renderMarketReviewHistoryMessage(
        "正在加载历史复盘日期……"
    );

    try {
        let data = marketReviewArchiveCache;

        if (!data) {
            const response = await fetch(
                marketReviewHistoryApiUrl,
                {
                    cache: "no-store"
                }
            );

            if (!response.ok) {
                throw new Error(
                    `历史复盘接口失败：HTTP ${response.status}`
                );
            }

            data = await response.json();

            if (
                data.status !== "ok"
                || !Array.isArray(data.items)
            ) {
                throw new Error(
                    "历史复盘接口返回格式不正确"
                );
            }

            marketReviewArchiveCache = data;
        }

        const buttons =
            renderMarketReviewHistoryDateList(
                data.items
            );

        if (buttons.length) {
            buttons[0].click();
        } else {
            renderMarketReviewHistoryMessage(
                "暂无可回顾的历史复盘",
                true
            );
        }
    } catch (error) {
        console.error(
            "Market review history archive error:",
            error
        );

        renderMarketReviewHistoryMessage(
            error.message
            || "历史复盘加载失败",
            true
        );
    }
}

function bindMarketReviewHistoryModalEvents() {
    const moreButton =
        document.getElementById(
            "market-review-more-button"
        );

    const closeButton =
        document.getElementById(
            "market-review-history-close"
        );

    const backdrop =
        document.querySelector(
            "[data-market-review-history-close]"
        );

    if (moreButton) {
        moreButton.addEventListener(
            "click",
            async () => {
                openMarketReviewHistoryModal();

                await loadMarketReviewHistoryArchive();
            }
        );
    }

    if (closeButton) {
        closeButton.addEventListener(
            "click",
            closeMarketReviewHistoryModal
        );
    }

    if (backdrop) {
        backdrop.addEventListener(
            "click",
            closeMarketReviewHistoryModal
        );
    }

    document.addEventListener(
        "keydown",
        (event) => {
            if (event.key === "Escape") {
                closeMarketReviewHistoryModal();
            }
        }
    );
}

// 绑定股票明细弹窗关闭事件
function bindMarketStockModalCloseEvents() {
    const closeButton =
        document.getElementById(
            "market-stock-modal-close"
        );

    const backdrop =
        document.querySelector(
            "[data-market-stock-modal-close]"
        );

    if (closeButton) {
        closeButton.addEventListener(
            "click",
            closeMarketStockModal
        );
    }

    if (backdrop) {
        backdrop.addEventListener(
            "click",
            closeMarketStockModal
        );
    }

    document.addEventListener(
        "keydown",
        (event) => {
            if (event.key === "Escape") {
                closeMarketStockModal();
            }
        }
    );
}

// 增加行业标签创建函数
function createMarketLimitSectorTag(
    sector
) {
    const tag =
        document.createElement(
            "div"
        );

    tag.className =
        "market-limit-sector-tag";

    const header =
        document.createElement(
            "button"
        );

    header.type =
        "button";

    header.className =
        "market-limit-sector-tag-header";

    const name =
        document.createElement(
            "span"
        );

    name.className =
        "market-limit-sector-tag-name";

    name.textContent =
        sector.industry_display
        || sector.industry
        || "未分类";

    name.title =
        name.textContent;

    const count =
        document.createElement(
            "strong"
        );

    count.className =
        "market-limit-sector-tag-count";

    count.textContent =
        `${Number(
            sector.count
        ) || 0} 只`;

    header.append(
        name,
        count
    );

    const stockList =
        document.createElement(
            "div"
        );

    stockList.className =
        "market-limit-sector-stock-list";

    stockList.hidden =
        true;

    const stocks =
        Array.isArray(
            sector.stocks
        )
            ? sector.stocks
            : [];

    if (stocks.length === 0) {
        const empty =
            document.createElement(
                "span"
            );

        empty.className =
            "market-limit-sector-stock-empty";

        empty.textContent =
            "暂无股票明细";

        stockList.appendChild(
            empty
        );
    } else {
        stocks.forEach((stock) => {
            const stockItem =
                document.createElement(
                    "div"
                );

            stockItem.className =
                "market-limit-sector-stock-item";

            const stockIdentity =
                document.createElement(
                    "div"
                );

            stockIdentity.className =
                "market-limit-sector-stock-identity";

            const stockName =
                document.createElement(
                    "strong"
                );

            stockName.textContent =
                `${stock.name || "--"} `
                + `${stock.code || "--"}`;

            const stockBoard =
                StockBoard.createLabel(
                    stock.code
                );

            const stockMeta =
                document.createElement(
                    "span"
                );

            const changeValue =
                Number(
                    stock.change_percent
                );

            const changeText =
                Number.isFinite(
                    changeValue
                )
                    ? (
                        `${changeValue >= 0
                            ? "+"
                            : ""}`
                        + `${changeValue.toFixed(
                            2
                        )}%`
                    )
                    : "--";

            const amountText =
                isMissingReviewValue(
                    stock.amount_yi
                )
                    ? "--"
                    : `${formatReviewNumber(
                        stock.amount_yi
                    )}亿元`;

            stockMeta.textContent =
                `${changeText} · ${amountText}`;

            stockIdentity.append(
                stockName,
                stockBoard
            );

            stockItem.append(
                stockIdentity,
                stockMeta
            );

            stockList.appendChild(
                stockItem
            );
        });
    }

    header.addEventListener(
        "click",
        () => {
            const nextHidden =
                !stockList.hidden;

            stockList.hidden =
                nextHidden;

            tag.classList.toggle(
                "is-expanded",
                !nextHidden
            );
        }
    );

    tag.append(
        header,
        stockList
    );

    return tag;
}

// 增加涨跌停行业分布渲染函数
function renderMarketLimitDistribution(
    data
) {
    const marketSummary =
        data.market_summary || {};

    const distribution =
        data.limit_distribution || {};

    const limitUpSectors =
        Array.isArray(
            distribution.limit_up_sectors
        )
            ? distribution.limit_up_sectors
            : [];

    const limitDownSectors =
        Array.isArray(
            distribution.limit_down_sectors
        )
            ? distribution.limit_down_sectors
            : [];

    const limitUpCount =
        Number(
            marketSummary.limit_up_count
        ) || 0;

    const secondBoardCount =
        Number(
            marketSummary.second_board_count
        ) || 0;

    const highBoardCount =
        Number(
            marketSummary.high_board_count
        ) || 0;

    const limitDownCount =
        Number(
            marketSummary.limit_down_count
        ) || 0;

    /*
     * 总数量。
     */
    const limitUpTotal =
        document.getElementById(
            "market-limit-up-total"
        );

    if (limitUpTotal) {
        limitUpTotal.textContent =
            `${limitUpCount} 只`;
    }

    const limitDownTotal =
        document.getElementById(
            "market-limit-down-total"
        );

    if (limitDownTotal) {
        limitDownTotal.textContent =
            `${limitDownCount} 只`;
    }

    /*
     * 结构说明。
     */
    const limitUpSummary =
        document.getElementById(
            "market-limit-up-summary"
        );

    if (limitUpSummary) {
        limitUpSummary.textContent =
            `当日涨停 ${limitUpCount} 只，`
            + `其中二连板 ${secondBoardCount} 只，`
            + `三连板及以上 ${highBoardCount} 只。`;
    }

    const limitDownSummary =
        document.getElementById(
            "market-limit-down-summary"
        );

    if (limitDownSummary) {
        limitDownSummary.textContent =
            `当日跌停 ${limitDownCount} 只，`
            + "以下为跌停数量较集中的行业。";
    }

    /*
     * 涨停行业标签。
     */
    const limitUpContainer =
        document.getElementById(
            "market-limit-up-sectors"
        );

    if (limitUpContainer) {
        limitUpContainer.innerHTML = "";

        if (limitUpSectors.length === 0) {
            limitUpContainer.innerHTML = `
                <span class="market-limit-sector-empty">
                    暂无涨停行业分布数据
                </span>
            `;
        } else {
            limitUpSectors
                .forEach((sector) => {
                    limitUpContainer
                        .appendChild(
                            createMarketLimitSectorTag(
                                sector
                            )
                        );
                });
        }
    }

    /*
     * 跌停行业标签。
     */
    const limitDownContainer =
        document.getElementById(
            "market-limit-down-sectors"
        );

    if (limitDownContainer) {
        limitDownContainer.innerHTML = "";

        if (limitDownSectors.length === 0) {
            limitDownContainer.innerHTML = `
                <span class="market-limit-sector-empty">
                    暂无跌停行业分布数据
                </span>
            `;
        } else {
            limitDownSectors
                .forEach((sector) => {
                    limitDownContainer
                        .appendChild(
                            createMarketLimitSectorTag(
                                sector
                            )
                        );
                });
        }
    }
}

function renderMarketAiAnalysis(
    summary
) {
    const textElement =
        document.getElementById(
            "market-ai-analysis-text"
        );

    const metaElement =
        document.getElementById(
            "market-ai-analysis-meta"
        );

    if (!textElement) {
        return;
    }

    const analysis =
        summary
        && summary.ai_turnover_reason
            ? summary.ai_turnover_reason
            : "";

    if (!analysis) {
        textElement.textContent =
            "暂未生成AI分析。";

        if (metaElement) {
            metaElement.textContent =
                summary
                && summary.ai_analysis_status
                    ? `状态：${summary.ai_analysis_status}`
                    : "--";
        }

        return;
    }

    renderAiAnalysisWithRiskNotice(
        "market-ai-analysis-text",
        analysis
    );

    if (metaElement) {
        const model =
            summary.ai_analysis_model
            || "DeepSeek";

        const generatedAt =
            summary.ai_analysis_generated_at
            || "--";

        metaElement.textContent =
            `${model} · ${generatedAt}`;
    }
}

function setMarketAiAnalysisProgress(
    percent
) {
    const progressBar =
        document.getElementById(
            "market-ai-analysis-progress-bar"
        );

    const progressValue =
        document.getElementById(
            "market-ai-analysis-progress-value"
        );

    const safePercent = Math.max(
        0,
        Math.min(
            100,
            Math.round(
                percent
            )
        )
    );

    if (progressBar) {
        progressBar.style.width =
            `${safePercent}%`;
    }

    if (progressValue) {
        progressValue.textContent =
            `${safePercent}%`;
    }
}

function startMarketAiAnalysisProgress() {
    const progressElement =
        document.getElementById(
            "market-ai-analysis-progress"
        );

    if (!progressElement) {
        return;
    }

    if (marketAiAnalysisProgressTimer) {
        clearInterval(
            marketAiAnalysisProgressTimer
        );
    }

    progressElement.hidden = false;
    progressElement.setAttribute(
        "aria-hidden",
        "false"
    );
    setMarketAiAnalysisProgress(
        8
    );

    let currentPercent = 8;

    marketAiAnalysisProgressTimer = setInterval(
        () => {
            const increment =
                currentPercent < 55
                    ? 7
                    : 3;

            currentPercent = Math.min(
                currentPercent + increment,
                92
            );

            setMarketAiAnalysisProgress(
                currentPercent
            );
        },
        700
    );
}

function finishMarketAiAnalysisProgress() {
    const progressElement =
        document.getElementById(
            "market-ai-analysis-progress"
        );

    if (marketAiAnalysisProgressTimer) {
        clearInterval(
            marketAiAnalysisProgressTimer
        );
        marketAiAnalysisProgressTimer = null;
    }

    setMarketAiAnalysisProgress(
        100
    );

    window.setTimeout(
        () => {
            if (progressElement) {
                progressElement.hidden = true;
                progressElement.setAttribute(
                    "aria-hidden",
                    "true"
                );
            }

            setMarketAiAnalysisProgress(
                0
            );
        },
        350
    );
}

async function runMarketAiAnalysis() {
    const button =
        document.getElementById(
            "market-ai-analysis-button"
        );

    const textElement =
        document.getElementById(
            "market-ai-analysis-text"
        );

    const metaElement =
        document.getElementById(
            "market-ai-analysis-meta"
        );

    if (button) {
        button.disabled = true;

        button.textContent =
            "分析中";
    }

    startMarketAiAnalysisProgress();

    if (textElement) {
        textElement.textContent =
            "正在联网搜索相关消息并调用DeepSeek分析……";
    }

    try {
        const response = await fetch(
            `${marketReviewAiAnalysisApiUrl}?scope=all&force_refresh=true&hot_limit_force_refresh=false`,
            {
                method: "POST",
                cache: "no-store"
            }
        );

        if (!response.ok) {
            let message =
                `AI分析接口失败：HTTP ${response.status}`;

            try {
                const errorData =
                    await response.json();

                if (errorData.detail) {
                    message =
                        errorData.detail;
                }
            } catch (
                parseError
            ) {
                console.warn(
                    "无法解析AI分析错误信息：",
                    parseError
                );
            }

            throw new Error(
                message
            );
        }

        const data =
            await response.json();

        if (
            data.turnover
            && data.turnover.status
            === "not_configured"
        ) {
            throw new Error(
                data.turnover.message
            );
        }

        await loadTodayMarketReview();

    } catch (error) {
        console.error(
            "Market AI analysis error:",
            error
        );

        if (textElement) {
            textElement.textContent =
                error.message
                || "AI分析生成失败";
        }

        if (metaElement) {
            metaElement.textContent =
                "生成失败";
        }

    } finally {
        if (button) {
            button.disabled = false;

            button.textContent =
                "生成AI分析";
        }

        finishMarketAiAnalysisProgress();
    }
}

function renderMarketReview(
    data
) {
    const summary =
        data.market_summary;

    currentMarketReviewTradeDate =
        data.trade_date;

    setReviewText(
        "market-review-date",
        `${data.trade_date} 复盘`
    );

    setReviewText(
        "market-turnover-link",
        `${formatReviewNumber(
            summary.total_turnover_yi
        )} 亿元`
    );

    setReviewText(
        "market-limit-up-count",
        `${summary.limit_up_count} 只`
    );

    setReviewText(
        "market-second-board-count",
        `${summary.second_board_count} 只`
    );

    setReviewText(
        "market-high-board-count",
        `${summary.high_board_count} 只`
    );

    setReviewText(
        "market-limit-down-count",
        `${summary.limit_down_count} 只`
    );

    const changeElement =
        document.getElementById(
            "market-turnover-change"
        );

    if (changeElement) {
        changeElement.classList.remove(
            "is-up",
            "is-down",
            "is-neutral"
        );

        if (
            summary.turnover_change_yi
            === null
            || summary
                .turnover_change_percent
            === null
        ) {
            changeElement.textContent =
                "暂无上一交易日数据";

            changeElement.classList.add(
                "is-neutral"
            );
        } else {
            const changeValue =
                Number(
                    summary
                        .turnover_change_yi
                );

            const changePercent =
                Number(
                    summary
                        .turnover_change_percent
                );

            const directionText =
                changeValue >= 0
                    ? "增加"
                    : "减少";

            changeElement.textContent =
                `${directionText}`
                + `${formatReviewNumber(
                    Math.abs(changeValue)
                )} 亿元`
                + `（${formatReviewNumber(
                    Math.abs(changePercent)
                )}%）`;

            changeElement.classList.add(
                changeValue >= 0
                    ? "is-up"
                    : "is-down"
            );
        }
    }
    // 调用涨跌停行业渲染函数
    renderMarketLimitDistribution(
        data
    );

    renderMarketAiAnalysis(
        summary
    );

    renderMarketHotSectors(
        data.top_sectors
    );

    renderMarketHotStockSections(
        data.top_sectors
    );

    loadMarketHotStockKlines();

}


async function loadTodayMarketReview() {
    const sectorContainer =
        document.getElementById(
            "market-hot-sector-list"
        );

    try {
        const response = await fetch(
            marketReviewApiUrl,
            {
                cache: "no-store"
            }
        );

        if (!response.ok) {
            throw new Error(
                `市场复盘接口请求失败：HTTP ${response.status}`
            );
        }

        const data =
            await response.json();

        if (
            data.status !== "ok"
            || !Array.isArray(
                data.top_sectors
            )
        ) {
            throw new Error(
                "市场复盘接口返回格式不正确"
            );
        }

        renderMarketReview(data);
    } catch (error) {
        console.error(
            "Market review loading error:",
            error
        );

        if (sectorContainer) {
            sectorContainer.innerHTML = `
                <div class="market-review-error">
                    今日市场复盘加载失败
                </div>
            `;
        }

        setReviewText(
            "market-review-date",
            "复盘数据加载失败"
        );
    }
}

// 股票接口请求
async function loadStocks() {
    const searchInput = document.getElementById(
        "stock-search-input"
    );

    const industrySelect = document.getElementById(
        "stock-industry-select"
    );

    const recommendationSelect =
        document.getElementById(
            "stock-recommendation-select"
        );

    const pageSizeSelect =
        document.getElementById(
            "stock-page-size-select"
        );

    if (
        !searchInput
        || !industrySelect
        || !recommendationSelect
    ) {
        return;
    }

    /*
     * 获取查询条件。
     */
    const keyword = searchInput.value.trim();

    const industry = industrySelect.value;

    const recommendation =
        recommendationSelect.value;

    /*
     * 从页面的“每页显示”下拉框读取数量。
     */
    if (pageSizeSelect) {
        stockTableState.pageSize =
            Number(pageSizeSelect.value);
    }

    const queryParams = new URLSearchParams();

    if (keyword) {
        queryParams.set(
            "keyword",
            keyword
        );
    }

    if (industry !== "全部") {
        queryParams.set(
            "industry",
            industry
        );
    }

    if (recommendation !== "全部") {
        queryParams.set(
            "recommendation",
            recommendation
        );
    }

    /*
     * 分页和排序参数每次都必须传给后端。
     */
    queryParams.set(
        "page",
        String(stockTableState.page)
    );

    queryParams.set(
        "page_size",
        String(stockTableState.pageSize)
    );

    queryParams.set(
        "sort_by",
        stockTableState.sortBy
    );

    queryParams.set(
        "sort_order",
        stockTableState.sortOrder
    );

    const requestUrl =
        `${stockApiUrl}?${queryParams.toString()}`;

    renderStockLoading();

    try {
        const response = await fetch(
            requestUrl,
            {
                cache: "no-store"
            }
        );

        if (!response.ok) {
            throw new Error(
                `股票接口请求失败：HTTP ${response.status}`
            );
        }

        const data = await response.json();

        /*
         * 使用后端真实返回值更新前端状态。
         */
        stockTableState.page = data.page;

        stockTableState.pageSize =
            data.page_size;

        stockTableState.totalPages =
            data.total_pages;

        stockTableState.sortBy =
            data.sort_by;

        stockTableState.sortOrder =
            data.sort_order;

        renderStockTable(data.items);

        renderStockResultCount(data.total);

        renderStockPagination(data);

        renderStockSortState();
    } catch (error) {
        console.error(
            "Stock loading error:",
            error
        );

        renderStockError(
            "无法读取股票数据，请检查后端终端。"
        );
    }
}

// 重置查询
function resetStockFilters() {
    const searchInput = document.getElementById(
        "stock-search-input"
    );

    const industrySelect = document.getElementById(
        "stock-industry-select"
    );

    const recommendationSelect =
        document.getElementById(
            "stock-recommendation-select"
        );

    if (searchInput) {
        searchInput.value = "";
    }

    if (industrySelect) {
        industrySelect.value = "全部";
    }

    if (recommendationSelect) {
    recommendationSelect.value = "全部";
}

    const pageSizeSelect =
        document.getElementById(
            "stock-page-size-select"
        );

    if (pageSizeSelect) {
        pageSizeSelect.value = "10";
    }

    stockTableState.page = 1;

    stockTableState.pageSize = 10;

    stockTableState.sortBy = "cost_100";

    stockTableState.sortOrder = "desc";

    loadStocks();
}

// 绑定按钮和筛选事件
function initializeStockFilters() {
    const searchInput = document.getElementById(
        "stock-search-input"
    );

    const industrySelect = document.getElementById(
        "stock-industry-select"
    );

    const recommendationSelect =
        document.getElementById(
            "stock-recommendation-select"
        );

    const pageSizeSelect =
        document.getElementById(
            "stock-page-size-select"
        );

    const searchButton = document.getElementById(
        "stock-search-button"
    );

    const resetButton = document.getElementById(
        "stock-reset-button"
    );

    const firstPageButton =
        document.getElementById(
            "stock-first-page-button"
        );

    const previousPageButton =
        document.getElementById(
            "stock-previous-page-button"
        );

    const nextPageButton =
        document.getElementById(
            "stock-next-page-button"
        );

    const lastPageButton =
        document.getElementById(
            "stock-last-page-button"
        );

    const sortButtons =
        document.querySelectorAll(
            ".stock-sort-button"
        );

    /*
     * 搜索或筛选时必须回到第一页。
     */
    const searchFromFirstPage = () => {
        stockTableState.page = 1;

        loadStocks();
    };

    if (searchButton) {
        searchButton.addEventListener(
            "click",
            searchFromFirstPage
        );
    }

    if (resetButton) {
        resetButton.addEventListener(
            "click",
            resetStockFilters
        );
    }

    if (searchInput) {
        searchInput.addEventListener(
            "keydown",
            (event) => {
                if (event.key === "Enter") {
                    searchFromFirstPage();
                }
            }
        );
    }

    if (industrySelect) {
        industrySelect.addEventListener(
            "change",
            searchFromFirstPage
        );
    }

    if (recommendationSelect) {
        recommendationSelect.addEventListener(
            "change",
            searchFromFirstPage
        );
    }

    /*
     * 修改每页数量。
     */
    if (pageSizeSelect) {
        pageSizeSelect.addEventListener(
            "change",
            () => {
                stockTableState.pageSize =
                    Number(pageSizeSelect.value);

                stockTableState.page = 1;

                loadStocks();
            }
        );
    }

    /*
     * 点击表头排序。
     */
    sortButtons.forEach((button) => {
        button.addEventListener(
            "click",
            () => {
                const sortBy =
                    button.dataset.sortBy;

                if (
                    stockTableState.sortBy
                    === sortBy
                ) {
                    stockTableState.sortOrder =
                        stockTableState.sortOrder
                        === "asc"
                            ? "desc"
                            : "asc";
                } else {
                    stockTableState.sortBy =
                        sortBy;

                    stockTableState.sortOrder =
                        "desc";
                }

                stockTableState.page = 1;

                loadStocks();
            }
        );
    });

    /*
     * 首页按钮。
     */
    if (firstPageButton) {
        firstPageButton.addEventListener(
            "click",
            () => {
                stockTableState.page = 1;

                loadStocks();
            }
        );
    }

    /*
     * 上一页按钮。
     */
    if (previousPageButton) {
        previousPageButton.addEventListener(
            "click",
            () => {
                if (stockTableState.page > 1) {
                    stockTableState.page -= 1;

                    loadStocks();
                }
            }
        );
    }

    /*
     * 下一页按钮。
     */
    if (nextPageButton) {
        nextPageButton.addEventListener(
            "click",
            () => {
                if (
                    stockTableState.page
                    < stockTableState.totalPages
                ) {
                    stockTableState.page += 1;

                    loadStocks();
                }
            }
        );
    }

    /*
     * 末页按钮。
     */
    if (lastPageButton) {
        lastPageButton.addEventListener(
            "click",
            () => {
                stockTableState.page =
                    stockTableState.totalPages;

                loadStocks();
            }
        );
    }
}



/**
 * 开启实时行情栏的横向拖动功能。
 *
 * 手机和平板继续使用浏览器原生触摸滑动；
 * 电脑端支持按住鼠标左键拖动；
 * 鼠标滚轮可以转换成横向滚动。
 */
function enableTickerDragScroll() {
    const tickerViewport = document.querySelector(
        ".ticker-viewport"
    );

    if (!tickerViewport) {
        return;
    }

    let isDragging = false;
    let dragStartX = 0;
    let dragStartScrollLeft = 0;

    /*
     * 按下鼠标左键时，
     * 记录鼠标起始位置和当前滚动位置。
     */
    tickerViewport.addEventListener(
        "mousedown",
        (event) => {
            if (event.button !== 0) {
                return;
            }

            isDragging = true;
            dragStartX = event.clientX;
            dragStartScrollLeft = tickerViewport.scrollLeft;

            tickerViewport.classList.add(
                "is-dragging"
            );

            event.preventDefault();
        }
    );

    /*
     * 移动鼠标时，
     * 根据鼠标移动距离调整横向滚动位置。
     */
    window.addEventListener(
        "mousemove",
        (event) => {
            if (!isDragging) {
                return;
            }

            const moveDistance =
                event.clientX - dragStartX;

            tickerViewport.scrollLeft =
                dragStartScrollLeft - moveDistance;
        }
    );

    /*
     * 松开鼠标后结束拖动。
     */
    window.addEventListener(
        "mouseup",
        () => {
            if (!isDragging) {
                return;
            }

            isDragging = false;

            tickerViewport.classList.remove(
                "is-dragging"
            );
        }
    );

    /*
     * 将鼠标竖向滚轮转换成横向滚动。
     */
    tickerViewport.addEventListener(
        "wheel",
        (event) => {
            const canScroll =
                tickerViewport.scrollWidth >
                tickerViewport.clientWidth;

            if (!canScroll) {
                return;
            }

            const useVerticalWheel =
                Math.abs(event.deltaY) >
                Math.abs(event.deltaX);

            if (!useVerticalWheel) {
                return;
            }

            tickerViewport.scrollLeft +=
                event.deltaY;

            event.preventDefault();
        },
        {
            passive: false
        }
    );

    /*
     * 防止拖动行情文字时触发浏览器原生拖拽。
     */
    tickerViewport.addEventListener(
        "dragstart",
        (event) => {
            event.preventDefault();
        }
    );
}

// 格式化数据更新任务的预计剩余时间。
function formatUpdateDuration(
    seconds
) {
    const value = Number(seconds);

    if (
        !Number.isFinite(value)
        || value < 0
    ) {
        return "正在计算剩余时间";
    }

    if (value < 60) {
        return `预计剩余 ${Math.ceil(value)} 秒`;
    }

    const totalMinutes = Math.ceil(
        value / 60
    );
    const hours = Math.floor(
        totalMinutes / 60
    );
    const minutes = (
        totalMinutes % 60
    );

    if (hours > 0) {
        return (
            `预计剩余 ${hours} 小时`
            + (
                minutes > 0
                    ? ` ${minutes} 分钟`
                    : ""
            )
        );
    }

    return `预计剩余 ${minutes} 分钟`;
}


// 渲染东方财富全量更新任务状态。
function renderEastmoneyUpdateProgress(
    data
) {
    const panel = document.getElementById(
        "eastmoney-update-panel"
    );

    if (!panel) {
        return;
    }

    const statusElement =
        document.getElementById(
            "eastmoney-update-status"
        );
    const trackElement =
        document.getElementById(
            "eastmoney-update-progress-track"
        );
    const barElement =
        document.getElementById(
            "eastmoney-update-progress-bar"
        );
    const percentElement =
        document.getElementById(
            "eastmoney-update-percent"
        );
    const stageElement =
        document.getElementById(
            "eastmoney-update-stage"
        );
    const countElement =
        document.getElementById(
            "eastmoney-update-count"
        );
    const etaElement =
        document.getElementById(
            "eastmoney-update-eta"
        );
    const heartbeatElement =
        document.getElementById(
            "eastmoney-update-heartbeat"
        );
    const messageElement =
        document.getElementById(
            "eastmoney-update-message"
        );
    const percent = Math.max(
        0,
        Math.min(
            Number(data.percent) || 0,
            100
        )
    );
    const statusTextMap = {
        idle: "尚未启动",
        running: "正常运行",
        completed: "更新完成",
        failed: "更新失败",
        stalled: "心跳超时，可能卡住"
    };

    statusElement.textContent =
        statusTextMap[data.status]
        || "状态未知";

    statusElement.className = [
        "eastmoney-update-status",
        `is-${data.status || "loading"}`
    ].join(" ");

    barElement.style.width =
        `${percent.toFixed(2)}%`;

    percentElement.textContent =
        `${percent.toFixed(2)}%`;

    trackElement.setAttribute(
        "aria-valuenow",
        percent.toFixed(2)
    );

    stageElement.textContent =
        `阶段：${data.stage_label || "--"}`;

    countElement.textContent = (
        `${data.current || 0}`
        + ` / ${data.total || 0}`
        + ` · 成功 ${data.success_total || 0}`
        + ` · 失败 ${data.failed_total || 0}`
    );

    etaElement.textContent = (
        data.status === "completed"
            ? "已全部完成"
            : formatUpdateDuration(
                data.eta_seconds
            )
    );

    const heartbeatAge = Number(
        data.heartbeat_age_seconds
    );

    heartbeatElement.textContent = (
        Number.isFinite(heartbeatAge)
            ? `最近心跳：${heartbeatAge} 秒前`
            : "最近心跳：暂无"
    );

    messageElement.textContent = (
        data.stalled
            ? (
                "任务超过120秒没有心跳，"
                + "可能已经卡住，请检查后台任务。"
            )
            : (
                data.message
                || "正在等待任务状态"
            )
    );
}


// 每两秒读取一次东方财富更新任务进度。
async function loadEastmoneyUpdateProgress() {
    try {
        const response = await fetch(
            eastmoneyUpdateProgressApiUrl,
            {
                cache: "no-store"
            }
        );

        if (!response.ok) {
            throw new Error(
                `HTTP ${response.status}`
            );
        }

        renderEastmoneyUpdateProgress(
            await response.json()
        );
    } catch (error) {
        renderEastmoneyUpdateProgress(
            {
                status: "stalled",
                stage_label: "状态读取失败",
                percent: 0,
                current: 0,
                total: 0,
                stalled: true,
                message: String(error)
            }
        );
    }
}


/*
 * 初始化页面交互。
 */
enableTickerDragScroll();

initializeStockFilters();

/*
 * 页面第一次打开时加载数据。
 */
loadDashboardSummary();

loadTodayMarketReview();

loadStockIndustries();

loadEastmoneyUpdateProgress();

// 调用事件绑定函数
bindMarketTurnoverModalEvents();

bindMarketReviewHistoryModalEvents();

bindMarketStockModalCloseEvents();

bindMarketStockModalOpenEvents();

const marketAiAnalysisButton =
    document.getElementById(
        "market-ai-analysis-button"
    );

if (marketAiAnalysisButton) {
    marketAiAnalysisButton.addEventListener(
        "click",
        runMarketAiAnalysis
    );
}

loadStocks();

/* 每30秒重新读取一次首页数据 */
setInterval(
    loadDashboardSummary,
    30000
);

setInterval(
    loadEastmoneyUpdateProgress,
    2000
);


// 增加窗口变化时的图表自适应
let marketHotStockResizeTimer = null;

window.addEventListener(
    "resize",
    () => {
        window.clearTimeout(
            marketHotStockResizeTimer
        );

        marketHotStockResizeTimer =
            window.setTimeout(
                () => {
                    /*
                     * 热点股票迷你K线自适应。
                     */
                    Object.values(
                        marketHotStockKlineCharts
                    ).forEach((chart) => {
                        if (
                            chart
                            && typeof chart.resize
                            === "function"
                        ) {
                            chart.resize();
                        }
                    });

                    /*
                     * 两市成交额历史趋势图自适应。
                     */
                    if (
                        marketTurnoverHistoryChart
                        && typeof marketTurnoverHistoryChart.resize
                        === "function"
                    ) {
                        marketTurnoverHistoryChart.resize();
                    }
                },
                160
            );
    }
);
