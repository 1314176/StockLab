function updateCurrentTime() {
    const timeElement = document.getElementById("current-time");

    if (!timeElement) {
        return;
    }

    const currentTime = new Date();

    timeElement.textContent = currentTime.toLocaleString(
        "zh-CN",
        {
            hour12: false
        }
    );
}

updateCurrentTime();

setInterval(updateCurrentTime, 1000);