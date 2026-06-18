const dashboardApiUrl = "/api/dashboard/summary";

const stockApiUrl = "/api/stocks";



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
                    <span>${ticker.code}</span>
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

    tableBody.innerHTML = items.map(
        (stock) => {
            const changeClass =
                stock.change_percent >= 0
                    ? "stock-change-up"
                    : "stock-change-down";

            const recommendationClass =
                getRecommendationClass(
                    stock.recommendation
                );

            return `
                <tr>
                    <td>
                        <div class="stock-cell-main">
                            <strong>
                                ${stock.name}
                            </strong>

                            <span class="stock-code">
                                ${stock.code}
                            </span>
                        </div>
                    </td>

                    <td>
                        ${stock.industry}
                    </td>

                    <td class="stock-price">
                        ¥${formatPrice(stock.price)}
                    </td>

                    <td class="${changeClass}">
                        ${formatChangePercent(
                            stock.change_percent
                        )}
                    </td>

                    <td class="stock-cost">
                        ¥${formatNumber(
                            stock.cost_100
                        )}
                    </td>

                    <td class="stock-benefit-value">
                        ¥${formatNumber(
                            stock.benefit_value
                        )}
                    </td>

                    <td>
                        <span
                            class="
                                stock-recommendation-badge
                                ${recommendationClass}
                            "
                        >
                            ${stock.recommendation}
                        </span>
                    </td>
                </tr>
            `;
        }
    ).join("");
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

    if (
        !searchInput
        || !industrySelect
        || !recommendationSelect
    ) {
        return;
    }

    /*
     * 读取当前查询条件。
     */
    const keyword = searchInput.value.trim();

    const industry = industrySelect.value;

    const recommendation =
        recommendationSelect.value;

    /*
     * 使用 URLSearchParams 生成查询参数。
     */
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

    const queryString =
        queryParams.toString();

    const requestUrl = queryString
        ? `${stockApiUrl}?${queryString}`
        : stockApiUrl;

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

        renderStockTable(data.items);

        renderStockResultCount(data.total);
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

    const searchButton = document.getElementById(
        "stock-search-button"
    );

    const resetButton = document.getElementById(
        "stock-reset-button"
    );

    /*
     * 点击“查询股票”按钮。
     */
    if (searchButton) {
        searchButton.addEventListener(
            "click",
            loadStocks
        );
    }

    /*
     * 点击“重置条件”按钮。
     */
    if (resetButton) {
        resetButton.addEventListener(
            "click",
            resetStockFilters
        );
    }

    /*
     * 搜索框中按回车键执行查询。
     */
    if (searchInput) {
        searchInput.addEventListener(
            "keydown",
            (event) => {
                if (event.key === "Enter") {
                    loadStocks();
                }
            }
        );
    }

    /*
     * 选择行业后立即查询。
     */
    if (industrySelect) {
        industrySelect.addEventListener(
            "change",
            loadStocks
        );
    }

    /*
     * 选择推荐等级后立即查询。
     */
    if (recommendationSelect) {
        recommendationSelect.addEventListener(
            "change",
            loadStocks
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

/*
 * 初始化页面交互。
 */
enableTickerDragScroll();

initializeStockFilters();

/*
 * 页面第一次打开时加载数据。
 */
loadDashboardSummary();

loadStocks();

/* 每30秒重新读取一次首页数据 */
setInterval(
    loadDashboardSummary,
    30000
);