async function refreshStatus() {
    try {
        const res = await fetch("/api/status");
        const data = await res.json();

        // Update Text Elements
        document.getElementById("brightnessText").innerText = data.brightness;
        document.getElementById("brightnessValue").innerText = data.brightness;
        document.getElementById("modeText").innerText = data.mode;
        document.getElementById("lastUpdate").innerText = new Date().toLocaleTimeString();
        document.getElementById("slider").value = data.brightness;
        document.getElementById("slider").disabled = (data.mode == "AUTO");

        const badge = document.getElementById("modeBadge");
        badge.innerText = data.mode;
        badge.className = (data.mode === "AUTO") ? "badge auto" : "badge manual";

        // Dynamic button active state highlighting
        document.getElementById("btn-auto").className = (data.mode === "AUTO") ? "active-toggle" : "";
        document.getElementById("btn-manual").className = (data.mode === "MANUAL") ? "active-toggle" : "";
        document.getElementById("btn-on").className = (data.brightness === 255) ? "active-toggle" : "";
        document.getElementById("btn-off").className = (data.brightness === 0) ? "active-toggle" : "";

        document.getElementById("occupancy").innerText = data.occupancy;
        document.getElementById("entries").innerText = data.entries;
        document.getElementById("exits").innerText = data.exits;

        const tableBody = document.getElementById("logTableBody");
        tableBody.innerHTML = "";

        data.logs.forEach(log => {
            let logTime = '--';

            if (log.scan_time) {
                const scanDate = new Date(log.scan_time);
                const today = new Date();
                const yesterday = new Date();
                yesterday.setDate(today.getDate() - 1);

                const timeString = scanDate.toLocaleTimeString([], {
                    hour: '2-digit',
                    minute: '2-digit'
                })

                if (scanDate.toDateString() === today.toDateString()) {
                    logTime = timeString;
                } else if (scanDate.toDateString() === yesterday.toDateString()) {
                    logTime = `Yesterday, ${timeString}`;
                } else {
                    const dateString = scanDate.toLocaleDateString([],{
                        month: 'short',
                        day: 'numeric'
                    });
                    logTime = `${dateString}, ${timeString}`;
                }
            }

            const name = log.member_name || 'Unknown Card';
            const result = log.access_result || 'DENIED';
            const reason = log.deny_reason || 'NO DETAILS';

            const resultClass = (result === "GRANTED") ? "success" : "fail";

            const rowHTML = `
                <tr>
                    <td>${name}</td>
                    <td class="${resultClass}">${result}</td>
                    <td>${reason}</td>
                    <td>${logTime}</td>
                </tr>
            `;
            tableBody.innerHTML += rowHTML;
        })

    } catch (err) {
        console.error("Status synchronization error:", err);
    }
}

async function setMode(mode) {
    await fetch("/api/lighting/mode", {
        method : "POST",
        headers :{ "Content-Type": "application/json" },
        body : JSON.stringify({ mode:mode })
    });
    refreshStatus();
}

async function lightsOn() {
    await fetch("/api/lighting/control", {
        method : "POST",
        headers :{ "Content-Type":"application/json" },
        body : JSON.stringify({ action:"ON" })
    });
    refreshStatus();
}
async function lightsOff() {
    await fetch("/api/lighting/control", {
        method : "POST",
        headers : { "Content-Type":"application/json" },
        body : JSON.stringify({ action:"OFF" })
    });
    refreshStatus();
}
async function setBrightness(value) {
    await fetch("/api/lighting/control", {
        method : "POST",
        headers : { "Content-Type":"application/json" },
        body : JSON.stringify({ action:"DIM", level : value })
    });
    // Adjust text instantly before server roundtrip finishes
    document.getElementById("brightnessText").innerText = value;
    document.getElementById("brightnessValue").innerText = value;
}
// Initial pull on initialization
refreshStatus();

// Run interval loop to intercept physical button interactions cleanly
setInterval(refreshStatus, 2000);