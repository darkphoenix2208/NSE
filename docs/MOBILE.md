# Mobile installation and notification setup

## Install

1. Open the deployed HTTPS URL and unlock it with the research key.
2. On Android, supported Chromium browsers offer **Install app** in the page or browser menu. On iOS/iPadOS, use Safari’s **Share → Add to Home Screen** and launch the installed icon. Desktop Chromium browsers may show an install icon or menu. The dashboard also works as a regular responsive site.
3. The app shell can open offline after a successful visit. Private market data requests require a connection. Session-scoped access may require unlocking again after closing the app.

## Enable Web Push

Generate VAPID credentials in a trusted terminal with a recognized Web Push package, for example `npx web-push generate-vapid-keys`. Set the public key as Worker secret `VAPID_PUBLIC_KEY`, and the private key as GitHub Actions secret `VAPID_PRIVATE_KEY`. Set GitHub variable `VAPID_SUBJECT` to a valid contact URI for the deployment operator. Replace browser subscriptions after changing the VAPID key pair.

On a device, open **Alerts**, enable browser push, accept the system prompt, and add at least one rule. Confirm that the rule appears in the list. An in-app history records generated events without browser permission. Service-worker notifications open the relevant interval and section. Supported conditions include threshold crossings, absolute or directional percentage moves, unusual returns, new simulated states, regime and trend changes, provider failure and stale observations. A saved rule evaluates independently per configured timeframe at each scheduled run.

- Android and desktop delivery depends on browser support, whether background delivery is allowed, OS notification settings, connectivity, and permissions.
- On iOS/iPadOS, supported Web Push starts with 16.4 and requires opening the Home Screen web app. Permission must come from a direct tap. [WebKit guidance](https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/).
- Some browser push endpoints fall outside the server’s verified host allowlist. Use in-app history for these devices. Focus modes, OS restrictions, battery management and expired subscriptions can also affect delivery.
- A push marked **sent** was accepted by the push provider. Device display is outside the app's acknowledgement path.
- Mocked delivery tests cover bounded retries and deduplication. A real-device push acceptance test requires a deployed HTTPS origin, VAPID credentials, and a browser subscription. To test with authorized data, set a rule you expect a forthcoming observation to trigger, dispatch the job when the source updates, and check both the notification centre and device notification.
