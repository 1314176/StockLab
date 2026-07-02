(function initializeStockBoard(globalObject) {
    "use strict";

    function normalizeStockCode(value) {
        const matchedCode = String(
            value || ""
        ).match(/\d{6}/);

        return matchedCode
            ? matchedCode[0]
            : "";
    }

    function getBoardName(value) {
        const code = normalizeStockCode(
            value
        );

        if (/^68\d{4}$/.test(code)) {
            return "科创板";
        }

        if (/^30\d{4}$/.test(code)) {
            return "创业板";
        }

        if (/^(?:4\d{5}|8\d{5}|92\d{4})$/.test(code)) {
            return "北交所";
        }

        if (/^6\d{5}$/.test(code)) {
            return "沪市主板";
        }

        if (/^(0|2)\d{5}$/.test(code)) {
            return "深市主板";
        }

        return "其他板块";
    }

    function createLabel(value) {
        const label = document.createElement(
            "span"
        );

        label.className =
            "stock-board-label";

        label.textContent = getBoardName(
            value
        );

        return label;
    }

    globalObject.StockBoard = Object.freeze(
        {
            getBoardName,
            createLabel
        }
    );
})(window);
