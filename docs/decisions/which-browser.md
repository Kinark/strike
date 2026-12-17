# Which browser, 2026-12-15 — decisions of record

A record of decisions, moved out of `CLAUDE.md` on 2026-12-17. It is history: where a later record or the code disagrees, the later one wins.

Igor asked "what if the user doesn't have firefox?". Simulated with the real
`SessionManager` on fake homes, the answers were:
- A Chromium-family default worked after one Keychain prompt.
- Safari without Full Disk Access said "or set browser to firefox", even on a Mac
  with no Firefox.
- Any other default (Opera, Zen, Orion, …) failed and showed a bundle id.
- A login in a browser that was not the default was never looked for.
- Firefox Developer Edition alone could be read, but `open -a Firefox` failed for it.

I proposed three changes and Igor said "do the 3 of them".

- **Auto finds the login** (`session.py`). Every installed browser strike reads is
  probed by `fetcher.last_dashboard_use`. The probe looks for an unexpired *host-only*
  cookie on `dashboard.stripe.com` and reads names and dates only, so nothing is
  decrypted and the Keychain is never asked. (stripe.com's website sets its cookies on
  `.stripe.com`, so only a store that was used for the Dashboard has one.)
  - The stores that hold such a cookie are read in this order: the default browser,
    then the browser the last session came from (`browser` is now saved in the session
    file), then by most recent use. The first usable login wins. The expected user wins
    across browsers, and someone else everywhere is `WrongUser` naming the browsers.
  - Only the browser being read is asked for its Keychain key. A refused Keychain is
    `BrowserUnreadable`, with the other browsers as the way out, and no wall.
  - When no store holds a login, `LoginNeeded` carries the browser to open: the default
    browser if strike reads it; otherwise the first installed one, with the Firefox
    family before Chromium (no question asked) and Safari last. Its `note` names the
    unreadable default ("your default browser, Orion, is not one strike reads").
  - A store closed to strike counts only when it is the default browser (Safari without
    Full Disk Access is on every Mac and must not block a Chrome user's login page).
    That case is `BrowserUnreadable` with the Full Disk Access steps and the
    alternatives.
  - Measured on Igor's Mac (metadata only, no Keychain): 7 browsers found in 31 ms, each
    probe ≤ 2 ms. Auto would try Vivaldi (his default, Dashboard used 0.6 h ago), then
    Firefox, then Safari. His config pins `firefox`, so nothing changes for him.
- **Advice names installed browsers, never a bundle id.**
  - `fetcher` errors state only the fact. `SessionManager._way_out` adds the other
    browsers whose *app* is installed. A data folder can outlive its app: Chrome, Edge
    and Arc on Igor's Mac are leftovers, still probed but never offered. `Browser.has_app`
    marks the difference.
  - Auto says "Or log in to the Stripe Dashboard in …". A set browser says "Browsers here
    that strike reads: …; set browser to … or to auto".
  - An unknown default is named by its app (`fetcher.app_name`, from the app's
    Info.plist).
  - The browser setting is now any name (`config.BROWSER_RE`: shape only), resolved when
    used (`fetcher.find`: key, browser name or app name, case and spacing ignored).
    "netscape" fails at the first call with the installed list, not at load.
- **More browsers, each from a source**.
  - **The Firefox family is found, not listed.** An installed `.app` with
    `Contents/Resources/application.ini` and an `https` URL scheme is a Gecko browser.
    Its data folder is `~/Library/Application Support/<Profile, else Name>` (Gecko's
    `nsXREDirProvider::AppendProfilePath` ignores the vendor on macOS, checked in the
    source). Homebrew's casks agree for Zen, LibreWolf, Waterfox, Floorp and Mullvad.
    Thunderbird has no `https` scheme and is refused, and so is a profile path that
    escapes (`..`, absolute). Developer Edition and Nightly share Firefox's folder, and
    the login page opens in the build the user has as default
    (`app_for(prefer=default_bundle())`, by app path: `open -a <path>`).
  - **Chromium rows**: Opera (`com.operasoftware.Opera`, cookies at the top of the
    folder, "Opera Safe Storage"/"Opera") is confirmed by yt-dlp 2026.12.12 and rookie
    0.5.6, with the folder and bundle id from Homebrew. Opera GX's Keychain item has
    rookie as its only source. The table cites its sources.
  - rookie gives Chromium's item as "Chrome Safe Storage". Chromium's own
    `components/os_crypt/common/keychain_password_mac.mm` says "Chromium Safe Storage"
    for unbranded builds, so strike's row stays. Ungoogled Chromium's bundle id was added
    (verified locally).
  - **Not added** (no Keychain source): Comet, Helium, Yandex, Whale, and the Chrome and
    Edge beta channels. Orion and DuckDuckGo are WebKit browsers whose web cookies are not
    where Safari's are.
  - **Linux**: Firefox 147+ keeps new profiles under `$XDG_CONFIG_HOME/mozilla/firefox`
    (yt-dlp cites bug 259356), plus the flatpak config path. Both were missing.
- **Tests**: `tests/test_login.py` 30 → 48, all on synthetic apps and stores. They cover:
  Gecko discovery, the probe over Firefox, Chromium and Safari stores (a binarycookies
  writer is in the test), Opera's top-level store, the default browser named by its app,
  auto ordering, the expected user across browsers, where the wall opens and why, Safari
  closed as default or not, a refused Keychain, an unknown name, status, opening Dev
  Edition by path, and the Linux XDG path. `_guard` also swaps `installed`,
  `last_dashboard_use` and `default_bundle`, and empties `APP_DIRS`. A mutation check
  (no family ranking, no `has_app` filter, no default-first) fails one test each.
- **Verified**: suite 373 (69 + 79 + 58 + 55 + 31 + 33 + 48), pyright 0 errors on the
  engine, `claude plugin validate --strict` passes. Live, reads only, Firefox pinned:
  `fetcher.py --check` 200, `GET /v1/account` 200 live. No browser was opened and no
  Keychain was asked.
  - **Not verified live**: reading a Chromium store, auto end to end on Igor's Mac (it
    would ask Vivaldi's Keychain), any Gecko fork or Opera installed for real, Linux.
