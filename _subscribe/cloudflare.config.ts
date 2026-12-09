// The signup service for Posts by Email. Deployed by hand from this folder
// with `cf deploy`; secrets RESEND_API_KEY, SEGMENT_ID and SIGNING_KEY are set
// with `cf workers secrets` (see the site's AGENTS.md).
import { bindings, defineConfig, exports } from "cf/config";

export default defineConfig({
	worker: {
		name: "davalerio-subscribe",
		compatibilityDate: "2026-11-01",
		entrypoint: "worker.js",
		workersDev: false,
		domains: [
			"subscribe.davalerio.com",
		],
		env: {
			// Caps (see worker.js): one confirmation email per address a day and
			// the day's count, as fingerprints only.
			CAPS: bindings.durableObject({
				worker: "davalerio-subscribe",
				exportName: "Caps",
			}),
			// At most 5 posts a minute from one address on the internet, to the
			// form and to the confirm button alike.
			LIMIT_IP: bindings.rateLimit({
				namespace: "4631",
				simple: {
					limit: 5,
					period: 60,
				},
			}),
		},
		exports: {
			Ledger: exports.durableObject({
				state: "deleted",
			}),
			Caps: exports.durableObject({
				storage: "sqlite",
			}),
		},
	},
});
