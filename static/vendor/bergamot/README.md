# Bergamot translator (vendored)

On-device neural machine translation used by the per-message Translate button
when the browser has no built-in Translator API (Safari, the CCC Mac app's
WebKit view, iOS).

- Source: npm `@browsermt/bergamot-translator` 0.4.9, unmodified
  (https://github.com/browsermt/bergamot-translator), MPL-2.0 (see LICENSE).
- Language models are not vendored. They are fetched on first use from
  Mozilla's Firefox Translations Remote Settings CDN, checked against the
  SHA-256 in the record, and cached by the browser. Only 1.x models are
  selected; that is the model format this runtime release reads.

| File | SHA-256 |
|---|---|
| translator.js | b46f0ccf834392caf097cf4eed968d72e3ec8a855faaabe1b57bcc5f661994a5 |
| worker/translator-worker.js | 90257af9ee0758983501bdce77ca7ec168cd7360d4689298c20a81b0251d6b62 |
| worker/bergamot-translator-worker.js | 748b2418418a2ffc6e70721aeb10098d8e6fb589ea156b91f4ae8bc3490d8f7a |
| worker/bergamot-translator-worker.wasm | 95a2b58dd6773bf1b3f345d71f9149928b9f75f4ec9c9064c0b3e42c298671b2 |
