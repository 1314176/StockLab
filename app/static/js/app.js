const dashboardApiUrl = "/api/dashboard/summary";


function formatNumber(value) {
    return new Intl.NumberFormat("zh-CN").format(value);
}


function formatChangePercent(value) {
    const sign = value > 0 ? "+" : "";

    return `${sign}${value.toFixed(2)}%`;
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


loadDashboardSummary();

/* 每30秒重新读取一次数据 */
setInterval(
    loadDashboardSummary,
    30000
);