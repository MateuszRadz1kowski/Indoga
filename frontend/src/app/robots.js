export default function robots() {
	const BASE_URL = (process.env.NEXT_PUBLIC_SITE_URL || "https://indoga.app").replace(/\/$/, "");

	return {
		rules: {
			userAgent: "*",
			allow: ["/", "/dashboard"],
			disallow: ["/api/", "/_next/", "/stats"],
		},
		sitemap: `${BASE_URL}/sitemap.xml`,
	};
}
