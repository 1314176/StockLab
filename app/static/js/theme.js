(function () {
    const allowedThemes = new Set([
        "tech",
        "simple"
    ]);

    function switchTheme(theme) {
        const selectedTheme = allowedThemes.has(theme)
            ? theme
            : "tech";
        const nextUrl = new URL(window.location.href);

        nextUrl.searchParams.set(
            "theme",
            selectedTheme
        );

        window.location.href = nextUrl.toString();
    }

    function bindThemeSwitcher() {
        document
            .querySelectorAll("[data-theme-option]")
            .forEach((button) => {
                button.addEventListener(
                    "click",
                    () => {
                        switchTheme(
                            button.dataset.themeOption
                        );
                    }
                );
            });
    }

    if (document.readyState === "loading") {
        document.addEventListener(
            "DOMContentLoaded",
            bindThemeSwitcher
        );
    } else {
        bindThemeSwitcher();
    }
})();
