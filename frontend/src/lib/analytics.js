/**
 * Lightweight, privacy-first UI event tracker.
 * - Zero cookies, zero IP/fingerprint/username tracking.
 * - Non-blocking via navigator.sendBeacon with keepalive fetch fallback.
 * - Silently ignores errors so it never impacts UI responsiveness.
 */
export function trackEvent(eventType, eventName, target = "") {
	try {
		if (typeof window === "undefined") return;
		if (navigator.webdriver) return;

		const apiBase = process.env.NEXT_PUBLIC_API_URL;
		if (!apiBase) return;

		const url = new URL("/events", apiBase).href;
		const storedUser = localStorage.getItem("username");
		const isLoggedIn = Boolean(storedUser && storedUser !== "null");

		const payload = JSON.stringify({
			event_type: eventType,
			event_name: eventName,
			target: target || "",
			is_logged_in: isLoggedIn,
		});

		if (typeof navigator.sendBeacon === "function") {
			const blob = new Blob([payload], { type: "application/json" });
			const sent = navigator.sendBeacon(url, blob);
			if (sent) return;
		}

		fetch(url, {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body: payload,
			keepalive: true,
		}).catch(() => {});
	} catch {
		// Never break UI on analytics failure
	}
}
