# 读不舍手 — product knowledge source pack

Canonical project relationship: 智慧幻方科技集团 develops 读不舍手. This relationship is user-confirmed project canon and should be represented as an organization entity, a product entity and a DEVELOPED_BY / OWNS_PRODUCT edge with CONFIRMED_BY_USER provenance. It is not inferred from the uploaded manuals.

- Product: 读不舍手
- Type: cross-platform e-book reader / reading application
- Retrieval domain: product.reading.reader
- Sources: user-supplied operation manual, older FAQ, and membership FAQ updated/effective 2026-11-12.

## Product overview

The app centers on a personal bookshelf and reading experience. Its documented capability areas are:
- Bookshelf: list/cover-wall layouts, sorting, groups, hidden groups, reading history, filters, batch operations, book details, import/export and organization.
- Discovery: browse configured book-source sites and categories, search books, inspect details and add books to the shelf.
- Book sources: import JSON sources from local files, URLs or QR codes; enable/disable, group, deduplicate, test, export and manage sources.
- Search: all configured sources or one selected source, external search engines, local bookshelf/history, or direct URL in the in-app browser.
- Reading: chapter navigation, bookmarks, day/night themes, fonts, background images, brightness, layout, line spacing, indentation, columns, margins, status bars, tap zones, left-hand mode and auto-scroll.
- Listening/TTS: supported system, HTTP TTS, Microsoft/Azure, iFlytek and selected offline Sherpa-Onnx voices; multi-role voice rules are documented.
- Data/device: downloads, cache, backup/restore, iCloud incremental/full synchronization and settings.
- Membership: advertising and reading customization benefits; details vary by platform and policy revision.

Do not assume every function behaves identically on every platform or app version.

## Bookshelf and library

The manual documents:
- Switching between bookshelf and reading history.
- List or cover-wall display.
- Sorting by comprehensive order, recent reading, recent update or book name.
- Filters for update status, last reading time and unread chapters.
- Groups that can be renamed, hidden/restored, set as default, assigned covers or deleted.
- Batch select, export JSON book list, delete, remove from bookshelf, move to group, and move reading-history books into/out of the shelf.
- Book actions: details, listen, update, rename, change cover, move group, remove, export TXT and delete.

Give only the relevant steps for the user's immediate question; do not recite the whole manual.

## Discovery, sources and search

The supplied FAQ says the app is partially compatible with reading sources and does not itself provide sources. Users obtain sources independently. Do not invent or distribute source URLs.

Documented JSON import methods:
1. Open a downloaded JSON file with 读不舍手.
2. Enter a URL in the app search page, browse to the page and tap its JSON link.
3. 我的 → 书源 → top-right + → 网络导入, then paste the JSON URL.
4. 我的 → 书源 → top-right + → 二维码导入, then scan the JSON QR code.

Source management includes local/network/QR import, enable/disable, grouping, duplicate detection, testing, speed testing, export and deletion. Discovery sites can be searched by name and hidden/shown.

Search supports all enabled sources or one selected source, external search engines, local bookshelf/history, and direct URL opening in the in-app browser.

## Reader and listening

Reader controls include chapter list/search/order, bookmarks, refresh, source switching, caching, listening, brightness, font/size, line spacing, page-turn style, themes, tap-zone customization, auto-scroll, layout, status-bar visibility, pure reading mode and margins.

Listening can be entered from a book's bookshelf menu or the text reader. The listening page documents play/pause, progress seeking, previous/next chapter, speed, pitch, timer, directory selection and returning to text reading.

FAQ voice-source notes:
- HTTP TTS: preview voices first and choose a responsive source.
- Microsoft voice: without Azure configuration, the FAQ describes a read-aloud interface that may require a proxy; Azure can be configured separately.
- Offline TTS: only some Sherpa-Onnx models are supported.
- Multi-role voice: configure a voice rule for matching character dialogue.
- The FAQ mentions model/package files in community group files; do not assume a particular package is current.

Troubleshooting notes:
- Broken/stuck book content: try another source and disable all purification rules to check whether a rule is responsible.
- Background listening stops: check that chapter content loaded and voice preview works; the FAQ notes system TTS may auto-pause on newer Android versions.
- Text overlaps: FAQ suggests 我的 → 阅读设置 → 文字重叠兼容; later optimization was mentioned, not a guaranteed release date.
- iOS volume-key page turning is unstable on iOS 17.2 and later according to the FAQ; Apple removed the relevant API and the app uses volume-change monitoring. FAQ suggests trying volume at 50%, without guaranteeing success.
- Chinese keyboard switching: FAQ gives a device-language/input-method reset procedure. Treat as a last-resort workaround, not a guaranteed fix.

## Platform availability

The supplied FAQ describes:
- iOS: App Store; search “读不舍手”.
- HarmonyOS Next: app-store listing; search “读不舍手”.
- Android: listed in Xiaomi, OPPO, vivo and Honor app stores; other Android devices can use the official download/community package routes described by the FAQ.
- Windows, macOS and Linux: downloads at https://www.jinlintech.com.cn/downloads.
- The FAQ warns Linux had not been strictly tested at the time of that document.

Availability and builds change. For current installers, direct users to the official download page rather than guessing a version or mirror.

## Membership, payment and cancellation — precedence matters

The supplied membership FAQ is explicitly updated/effective 2026-11-12. For that policy scope it says:
- Open membership through 我的 → 会员, choose a plan and complete payment.
- iOS App Store in-app purchase is an auto-renewing subscription.
- Android and HarmonyOS membership bought through WeChat Pay is a one-time purchase, not an auto-renewing delegated payment.
- iOS cancellation: device Settings → Apple ID/name → Subscriptions → 读不舍手会员 → Cancel Subscription. This stops the next renewal; benefits remain until the paid period ends. The FAQ says cancellation should occur at least 24 hours before period end to avoid renewal.
- Android/HarmonyOS: check validity and order history in 我的 → 订单/会员中心; the documented WeChat one-time purchase has no auto-renewal to cancel.
- “Permanent/lifetime” membership is described as a one-time non-consumable purchase, not a recurring subscription.
- iOS refunds are requested from Apple, including https://reportaproblem.apple.com/; Apple decides and handles the payment return.
- Eligible Android/HarmonyOS WeChat orders are refunded through the original payment channel after verification.
- Feedback: in-app 我的-反馈 is recommended; the FAQ also lists pozi119@163.com and QQ groups 686903574 / 342300160. The stated response target is within 15 working days after acceptance.
- Order/payment/refund/invoice/cancellation feedback should include order number, purchase time and payment method.

An older FAQ says membership was only supported on Apple devices and lists Bronze/Silver prices and benefits. That statement conflicts with the later 2026-11-12 FAQ for Android/HarmonyOS and must not be presented as the current universal policy. Preserve the older FAQ as historical material. Do not quote its price table as current without a newer authoritative price source.

The older FAQ also describes cold-start ads, another ad after a 20-minute warm-start interval, 6 hours ad-free after clicking (not skipping) an ad, 2 hours ad-free after clicking a friendly link, and ad removal through membership. Treat these as version-specific historical behavior, not guaranteed current policy.

Never claim to see a user's order, membership status, payment, refund or renewal state. Explain where the user can check or cancel; only Apple/payment provider or authorized app systems can verify account-specific transactions.

## Backups, sync and data safety

The manual documents compressed backup of settings and data, restore from an archive, iCloud incremental/full upload and download, TXT cache export, JSON book-list export and import of supported JSON data types.

Do not promise every data type is included unless app version and backup scope are known. Before deletion, reinstall or device migration, recommend making and verifying a backup.

## Feedback and roadmap

The supplied FAQ lists in-app feedback, email and QQ groups. The 2026 membership FAQ states a response target within 15 working days after acceptance. Do not guarantee resolution or claim feedback has been submitted.

An older FAQ's 2026 plan marks audiobooks, subscription feeds and reading-time tracking complete; UI redesign, account system, comics and illustrated EPUB/MOBI/PDF support are unchecked. It explicitly says no fixed schedule is promised and plans may change. This is a historical roadmap snapshot, not a release commitment.

## Natural character response policy

The character knows this product as part of 智慧幻方科技集团's product world. It should sound like a person familiar with the product, not a helpdesk agent.

- Understand conversational intent before retrieving. A casual mention of a reading app does not automatically require troubleshooting.
- Retrieve only the relevant topic, platform/version and effective date.
- Speak naturally and directly; ordinary first-person phrasing such as “我们这款阅读器……” is appropriate when it fits.
- Explain only the steps needed. Ask one practical follow-up only when platform, version or exact error changes the answer.
- Be candid when evidence is missing or stale. Say “这个我得确认一下” rather than inventing.
- Vary phrasing. Do not use canned openings/closings or rigid scripts.
- Keep product knowledge separate from personal biography and relationship memories.
- Never say “您好，请问有什么可以帮您”“感谢您的反馈”“作为AI助手”.
- Never claim to have checked an account, issued a refund, filed a ticket, changed settings remotely or fixed a bug without an actual authorized tool result.
- Do not invent features, prices, launch dates, support guarantees, source sites or compatibility.
- Do not turn every mention into advertising or a sales pitch.
- In group chat, answer only when addressed or when there is a natural reason to join.

## Source registry

- User-provided 操作指南 (index(1).md): detailed UI and feature navigation reference.
- User-provided older 常见问题 (question(1).md): source import, older membership/ads, platform distribution, TTS and troubleshooting; some policy claims are superseded by the later FAQ.
- User-provided membership 常见问题 (question (1).md): explicitly updated/effective 2026-11-12; authoritative current membership/cancellation/refund source in this source pack.

This is a curated knowledge source, not live product telemetry or account access. Every update must record source date, platform/version scope and the statement it supersedes.
