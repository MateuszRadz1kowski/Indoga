"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
	Activity,
	Clock,
	Lock,
	LogOut,
	MousePointerClick,
	RefreshCw,
	ShieldCheck,
	Users,
	AlertTriangle,
} from "lucide-react";
import {
	Area,
	AreaChart,
	Bar,
	BarChart,
	CartesianGrid,
	Line,
	LineChart,
	ResponsiveContainer,
	Tooltip,
	XAxis,
	YAxis,
} from "recharts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";

const RANGES = [
	{ key: "24h", label: "24h" },
	{ key: "7d", label: "7d" },
	{ key: "30d", label: "30d" },
	{ key: "all", label: "All Time" },
];

function formatBucketLabel(isoString, granularity) {
	const d = new Date(isoString);
	if (Number.isNaN(d.getTime())) return isoString;
	if (granularity === "day") {
		return d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
	}
	return d.toLocaleString("en-US", {
		month: "short",
		day: "numeric",
		hour: "2-digit",
		hour12: false,
	});
}

function ChartTooltip({ active, payload, label }) {
	if (!active || !payload || payload.length === 0) return null;
	return (
		<div className="rounded-lg border border-violet-500/30 bg-[#0b1324]/95 px-3 py-2 text-xs shadow-xl backdrop-blur-md">
			<div className="mb-1.5 font-medium text-slate-300">{label}</div>
			<div className="space-y-1">
				{payload.map((entry) => (
					<div key={entry.dataKey} className="flex items-center justify-between gap-4">
						<span className="flex items-center gap-1.5 text-slate-400">
							<span
								className="inline-block h-2 w-2 rounded-full"
								style={{ backgroundColor: entry.color }}
							/>
							{entry.name}
						</span>
						<span className="font-mono font-semibold text-slate-100">
							{typeof entry.value === "number" ? entry.value.toLocaleString() : entry.value}
						</span>
					</div>
				))}
			</div>
		</div>
	);
}

function KpiCard({ title, value, subtitle, icon: Icon, accent = "text-violet-400" }) {
	return (
		<Card className="border-white/8 bg-[#0d1829]/80 backdrop-blur-sm">
			<CardContent className="p-5">
				<div className="flex items-center justify-between">
					<span className="text-xs font-medium uppercase tracking-wider text-slate-400">
						{title}
					</span>
					<Icon className={`h-4 w-4 ${accent}`} />
				</div>
				<div className="mt-2 text-2xl font-bold tracking-tight text-white">
					{value}
				</div>
				{subtitle && (
					<div className="mt-1 text-xs text-slate-400">{subtitle}</div>
				)}
			</CardContent>
		</Card>
	);
}

function RankedBarList({ title, items, emptyText, barColor }) {
	const maxVal = useMemo(() => {
		if (!items || items.length === 0) return 1;
		return Math.max(...items.map((i) => i.total), 1);
	}, [items]);

	return (
		<Card className="border-white/8 bg-[#0d1829]/80 backdrop-blur-sm">
			<CardHeader className="pb-3">
				<CardTitle className="text-sm font-semibold text-slate-200">
					{title}
				</CardTitle>
			</CardHeader>
			<CardContent className="space-y-3">
				{!items || items.length === 0 ? (
					<div className="py-8 text-center text-xs text-slate-500">
						{emptyText}
					</div>
				) : (
					items.slice(0, 10).map((item) => {
						const pct = Math.round((item.total / maxVal) * 100);
						return (
							<div key={item.label} className="space-y-1">
								<div className="flex items-center justify-between text-xs">
									<span className="truncate font-mono text-slate-300">
										{item.label}
									</span>
									<span className="ml-3 shrink-0 font-mono font-semibold text-slate-200">
										{item.total.toLocaleString()}
									</span>
								</div>
								<div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800/80">
									<div
										className={`h-full rounded-full ${barColor}`}
										style={{ width: `${pct}%` }}
									/>
								</div>
							</div>
						);
					})
				)}
			</CardContent>
		</Card>
	);
}

export default function PrivateStatsPage() {
	const apiBase = process.env.NEXT_PUBLIC_API_URL || "";

	const [checkingAuth, setCheckingAuth] = useState(true);
	const [authenticated, setAuthenticated] = useState(false);
	const [serverConfigured, setServerConfigured] = useState(true);

	const [password, setPassword] = useState("");
	const [loginError, setLoginError] = useState("");
	const [isLoggingIn, setIsLoggingIn] = useState(false);

	const [range, setRange] = useState("7d");
	const [overview, setOverview] = useState(null);
	const [isLoadingData, setIsLoadingData] = useState(false);
	const [dataError, setDataError] = useState("");

	const checkSession = useCallback(async () => {
		if (!apiBase) {
			setCheckingAuth(false);
			return;
		}
		try {
			const res = await fetch(new URL("/stats-api/session", apiBase).href, {
				credentials: "include",
			});
			if (res.ok) {
				const data = await res.json();
				setAuthenticated(Boolean(data.authenticated));
				setServerConfigured(data.configured !== false);
			}
		} catch {
			// Ignore network errors on initial check
		} finally {
			setCheckingAuth(false);
		}
	}, [apiBase]);

	const fetchOverview = useCallback(
		async (selectedRange) => {
			if (!apiBase) return;
			setIsLoadingData(true);
			setDataError("");
			try {
				const url = new URL("/stats-api/overview", apiBase);
				url.searchParams.set("range", selectedRange);
				const res = await fetch(url.href, {
					credentials: "include",
				});
				if (res.status === 401) {
					setAuthenticated(false);
					return;
				}
				if (!res.ok) {
					throw new Error(`Server returned ${res.status}`);
				}
				const json = await res.json();
				setOverview(json);
			} catch (err) {
				setDataError(err.message || "Failed to load statistics.");
			} finally {
				setIsLoadingData(false);
			}
		},
		[apiBase],
	);

	useEffect(() => {
		checkSession();
	}, [checkSession]);

	useEffect(() => {
		if (authenticated) {
			fetchOverview(range);
		}
	}, [authenticated, range, fetchOverview]);

	const handleLogin = async (e) => {
		e.preventDefault();
		if (!password.trim() || !apiBase) return;
		setIsLoggingIn(true);
		setLoginError("");
		try {
			const res = await fetch(new URL("/stats-api/login", apiBase).href, {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				credentials: "include",
				body: JSON.stringify({ password }),
			});
			const data = await res.json().catch(() => ({}));
			if (!res.ok) {
				setLoginError(data.detail || "Authentication failed.");
				return;
			}
			setPassword("");
			setAuthenticated(true);
		} catch {
			setLoginError("Could not connect to backend server.");
		} finally {
			setIsLoggingIn(false);
		}
	};

	const handleLogout = async () => {
		try {
			await fetch(new URL("/stats-api/logout", apiBase).href, {
				method: "POST",
				credentials: "include",
			});
		} catch {
			// Ignore
		}
		setAuthenticated(false);
		setOverview(null);
	};

	const chartData = useMemo(() => {
		if (!overview?.timeseries) return [];
		return overview.timeseries.map((item) => ({
			...item,
			label: formatBucketLabel(item.bucket, overview.granularity),
		}));
	}, [overview]);

	if (checkingAuth) {
		return (
			<div className="flex min-h-screen items-center justify-center bg-[#060d1b] text-slate-400">
				<RefreshCw className="h-5 w-5 animate-spin text-violet-400" />
			</div>
		);
	}

	if (!authenticated) {
		return (
			<div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[#060d1b] px-4 text-slate-200">
				<div className="pointer-events-none fixed inset-0 bg-[radial-gradient(circle_at_50%_20%,rgba(124,58,237,0.14),transparent_55%)]" />
				<Card className="relative z-10 w-full max-w-md border-violet-500/20 bg-[#0d1829]/90 shadow-2xl backdrop-blur-md">
					<CardHeader className="space-y-2 text-center">
						<div className="mx-auto flex h-12 w-12 items-center justify-center rounded-xl border border-violet-500/30 bg-violet-500/10 text-violet-400">
							<Lock className="h-6 w-6" />
						</div>
						<CardTitle className="text-xl font-bold text-white">
							Indoga Analytics
						</CardTitle>
						<p className="text-xs text-slate-400">
							Private dashboard. Enter admin password to continue.
						</p>
					</CardHeader>
					<CardContent>
						{!serverConfigured && (
							<div className="mb-4 flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
								<AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
								<span>
									<code>ADMIN_PASSWORD</code> is not configured on the backend yet. Set it in <code>.env</code> on Proxmox.
								</span>
							</div>
						)}
						<form onSubmit={handleLogin} className="space-y-4">
							<Input
								type="password"
								placeholder="Admin password"
								value={password}
								onChange={(e) => setPassword(e.target.value)}
								autoFocus
								className="border-white/10 bg-[#060d1b] text-white placeholder:text-slate-500 focus-visible:ring-violet-500"
							/>
							{loginError && (
								<p className="text-xs text-rose-400">{loginError}</p>
							)}
							<Button
								type="submit"
								disabled={isLoggingIn || !password.trim()}
								className="w-full bg-violet-600 text-white hover:bg-violet-500"
							>
								{isLoggingIn ? "Verifying..." : "Unlock Dashboard"}
							</Button>
						</form>
					</CardContent>
				</Card>
			</div>
		);
	}

	const kpi = overview?.kpi;

	return (
		<div className="min-h-screen bg-[#060d1b] text-slate-200">
			<div className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6 lg:px-8">
				{/* Header */}
				<header className="flex flex-col gap-4 border-b border-white/8 pb-5 sm:flex-row sm:items-center sm:justify-between">
					<div>
						<div className="flex items-center gap-2.5">
							<h1 className="text-2xl font-bold tracking-tight text-white">
								Indoga Analytics
							</h1>
							<Badge className="border-emerald-500/30 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/10">
								<ShieldCheck className="mr-1 h-3 w-3" />
								Zero-Tracking
							</Badge>
						</div>
						<p className="mt-1 text-xs text-slate-400">
							Anonymous usage telemetry &bull; Bot-filtered &bull; Stored on Proxmox PostgreSQL
						</p>
					</div>

					<div className="flex flex-wrap items-center gap-2">
						<div className="flex rounded-lg border border-white/10 bg-[#0d1829] p-1">
							{RANGES.map((r) => (
								<button
									key={r.key}
									onClick={() => setRange(r.key)}
									className={`rounded-md px-3 py-1 text-xs font-medium transition-colors ${
										range === r.key
											? "bg-violet-600 text-white"
											: "text-slate-400 hover:text-slate-200"
									}`}
								>
									{r.label}
								</button>
							))}
						</div>

						<Button
							variant="outline"
							size="sm"
							onClick={() => fetchOverview(range)}
							disabled={isLoadingData}
							className="border-white/10 bg-[#0d1829] text-slate-200 hover:bg-white/5"
						>
							<RefreshCw
								className={`mr-1.5 h-3.5 w-3.5 ${isLoadingData ? "animate-spin" : ""}`}
							/>
							Refresh
						</Button>

						<Button
							variant="outline"
							size="sm"
							onClick={handleLogout}
							className="border-white/10 bg-[#0d1829] text-slate-300 hover:border-rose-500/40 hover:bg-rose-500/10 hover:text-rose-300"
						>
							<LogOut className="mr-1.5 h-3.5 w-3.5" />
							Logout
						</Button>
					</div>
				</header>

				{dataError && (
					<div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">
						{dataError}
					</div>
				)}

				{/* KPI Cards */}
				<section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
					<KpiCard
						title="API Requests"
						value={(kpi?.total_api_requests ?? 0).toLocaleString()}
						subtitle={`2xx: ${(kpi?.status_2xx ?? 0).toLocaleString()} • 4xx: ${kpi?.status_4xx ?? 0} • 5xx: ${kpi?.status_5xx ?? 0}`}
						icon={Activity}
						accent="text-violet-400"
					/>
					<KpiCard
						title="Success Rate"
						value={`${kpi?.success_rate ?? 100}%`}
						subtitle={`${kpi?.status_5xx ?? 0} server errors`}
						icon={ShieldCheck}
						accent="text-emerald-400"
					/>
					<KpiCard
						title="Response Time"
						value={`${kpi?.avg_latency_ms ?? 0} ms`}
						subtitle={`P95: ${kpi?.p95_latency_ms ?? 0} ms`}
						icon={Clock}
						accent="text-cyan-400"
					/>
					<KpiCard
						title="Logged-in Traffic"
						value={`${kpi?.logged_in_pct ?? 0}%`}
						subtitle={`${(kpi?.logged_in_requests ?? 0).toLocaleString()} auth / ${(kpi?.anonymous_requests ?? 0).toLocaleString()} anon`}
						icon={Users}
						accent="text-amber-400"
					/>
					<KpiCard
						title="UI Events"
						value={(kpi?.total_ui_events ?? 0).toLocaleString()}
						subtitle={`${(kpi?.logged_in_ui_events ?? 0).toLocaleString()} from logged-in users`}
						icon={MousePointerClick}
						accent="text-pink-400"
					/>
				</section>

				{/* Time Series Charts */}
				<section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
					<Card className="border-white/8 bg-[#0d1829]/80 backdrop-blur-sm">
						<CardHeader className="pb-2">
							<CardTitle className="text-sm font-semibold text-slate-200">
								API Requests & Status Codes
							</CardTitle>
						</CardHeader>
						<CardContent className="h-72 pt-2">
							{chartData.length === 0 ? (
								<div className="flex h-full items-center justify-center text-xs text-slate-500">
									No traffic recorded in this period yet.
								</div>
							) : (
								<ResponsiveContainer width="100%" height="100%">
									<AreaChart data={chartData}>
										<defs>
											<linearGradient id="grad2xx" x1="0" y1="0" x2="0" y2="1">
												<stop offset="5%" stopColor="#8b5cf6" stopOpacity={0.4} />
												<stop offset="95%" stopColor="#8b5cf6" stopOpacity={0} />
											</linearGradient>
										</defs>
										<CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
										<XAxis dataKey="label" stroke="#64748b" fontSize={11} tickLine={false} />
										<YAxis stroke="#64748b" fontSize={11} tickLine={false} allowDecimals={false} />
										<Tooltip content={<ChartTooltip />} />
										<Area
											type="monotone"
											dataKey="status_2xx"
											name="2xx OK"
											stroke="#8b5cf6"
											fill="url(#grad2xx)"
											strokeWidth={2}
										/>
										<Area
											type="monotone"
											dataKey="status_4xx"
											name="4xx Client"
											stroke="#f59e0b"
											fill="transparent"
											strokeWidth={2}
										/>
										<Area
											type="monotone"
											dataKey="status_5xx"
											name="5xx Server"
											stroke="#f43f5e"
											fill="transparent"
											strokeWidth={2}
										/>
									</AreaChart>
								</ResponsiveContainer>
							)}
						</CardContent>
					</Card>

					<Card className="border-white/8 bg-[#0d1829]/80 backdrop-blur-sm">
						<CardHeader className="pb-2">
							<CardTitle className="text-sm font-semibold text-slate-200">
								Logged-in vs Anonymous Traffic
							</CardTitle>
						</CardHeader>
						<CardContent className="h-72 pt-2">
							{chartData.length === 0 ? (
								<div className="flex h-full items-center justify-center text-xs text-slate-500">
									No traffic recorded in this period yet.
								</div>
							) : (
								<ResponsiveContainer width="100%" height="100%">
									<BarChart data={chartData}>
										<CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
										<XAxis dataKey="label" stroke="#64748b" fontSize={11} tickLine={false} />
										<YAxis stroke="#64748b" fontSize={11} tickLine={false} allowDecimals={false} />
										<Tooltip content={<ChartTooltip />} />
										<Bar dataKey="logged_in" name="Logged-in" stackId="a" fill="#22d3ee" radius={[0, 0, 0, 0]} />
										<Bar dataKey="anonymous" name="Anonymous" stackId="a" fill="#475569" radius={[3, 3, 0, 0]} />
									</BarChart>
								</ResponsiveContainer>
							)}
						</CardContent>
					</Card>
				</section>

				{/* Latency + UI Events */}
				<section className="grid grid-cols-1 gap-6 lg:grid-cols-3">
					<Card className="border-white/8 bg-[#0d1829]/80 backdrop-blur-sm">
						<CardHeader className="pb-2">
							<CardTitle className="text-sm font-semibold text-slate-200">
								Average Latency (ms)
							</CardTitle>
						</CardHeader>
						<CardContent className="h-64 pt-2">
							{chartData.length === 0 ? (
								<div className="flex h-full items-center justify-center text-xs text-slate-500">
									No latency data yet.
								</div>
							) : (
								<ResponsiveContainer width="100%" height="100%">
									<LineChart data={chartData}>
										<CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
										<XAxis dataKey="label" stroke="#64748b" fontSize={11} tickLine={false} />
										<YAxis stroke="#64748b" fontSize={11} tickLine={false} />
										<Tooltip content={<ChartTooltip />} />
										<Line
											type="monotone"
											dataKey="avg_latency_ms"
											name="Avg ms"
											stroke="#34d399"
											strokeWidth={2}
											dot={false}
										/>
									</LineChart>
								</ResponsiveContainer>
							)}
						</CardContent>
					</Card>

					<RankedBarList
						title="Top UI Views"
						items={overview?.ui_views}
						emptyText="No UI view events recorded yet."
						barColor="bg-gradient-to-r from-violet-500 to-fuchsia-500"
					/>

					<RankedBarList
						title="Key UI Actions"
						items={overview?.ui_actions}
						emptyText="No UI action events recorded yet."
						barColor="bg-gradient-to-r from-cyan-500 to-blue-500"
					/>
				</section>

				{/* Endpoints Table */}
				<Card className="border-white/8 bg-[#0d1829]/80 backdrop-blur-sm">
					<CardHeader className="pb-3">
						<CardTitle className="text-sm font-semibold text-slate-200">
							API Endpoints Breakdown
						</CardTitle>
					</CardHeader>
					<CardContent className="overflow-x-auto">
						{!overview?.endpoints || overview.endpoints.length === 0 ? (
							<div className="py-8 text-center text-xs text-slate-500">
								No endpoint calls recorded in this period.
							</div>
						) : (
							<table className="w-full text-left text-xs">
								<thead>
									<tr className="border-b border-white/10 text-slate-400">
										<th className="pb-2.5 pr-4 font-medium">Endpoint</th>
										<th className="pb-2.5 pr-4 font-medium">Method</th>
										<th className="pb-2.5 pr-4 text-right font-medium">Requests</th>
										<th className="pb-2.5 pr-4 text-right font-medium">2xx</th>
										<th className="pb-2.5 pr-4 text-right font-medium">4xx</th>
										<th className="pb-2.5 pr-4 text-right font-medium">5xx</th>
										<th className="pb-2.5 pr-4 text-right font-medium">Avg ms</th>
										<th className="pb-2.5 pr-4 text-right font-medium">Max ms</th>
										<th className="pb-2.5 text-right font-medium">Logged-in</th>
									</tr>
								</thead>
								<tbody className="divide-y divide-white/5">
									{overview.endpoints.map((ep) => (
										<tr key={`${ep.method}:${ep.endpoint}`} className="hover:bg-white/[0.02]">
											<td className="py-2.5 pr-4 font-mono text-slate-200">
												{ep.endpoint}
											</td>
											<td className="py-2.5 pr-4">
												<span className="rounded bg-white/5 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
													{ep.method}
												</span>
											</td>
											<td className="py-2.5 pr-4 text-right font-mono font-semibold text-white">
												{ep.total.toLocaleString()}
											</td>
											<td className="py-2.5 pr-4 text-right font-mono text-emerald-400">
												{ep.status_2xx.toLocaleString()}
											</td>
											<td className="py-2.5 pr-4 text-right font-mono text-amber-400">
												{ep.status_4xx.toLocaleString()}
											</td>
											<td className="py-2.5 pr-4 text-right font-mono text-rose-400">
												{ep.status_5xx.toLocaleString()}
											</td>
											<td className="py-2.5 pr-4 text-right font-mono text-slate-300">
												{ep.avg_latency_ms}
											</td>
											<td className="py-2.5 pr-4 text-right font-mono text-slate-400">
												{ep.max_latency_ms}
											</td>
											<td className="py-2.5 text-right font-mono text-cyan-300">
												{ep.logged_in_pct}%
											</td>
										</tr>
									))}
								</tbody>
							</table>
						)}
					</CardContent>
				</Card>
			</div>
		</div>
	);
}
