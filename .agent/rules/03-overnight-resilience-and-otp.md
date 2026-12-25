# Rule 03: Ultra-Slow Server Patience, Overnight Recovery & OTP/CAPTCHA Guard

Applies identically to **BOTH AutoFill Mode and Smart Scraper Mode**.

## 1. Ultra-Slow Server Patience Mode (1 to 15 Minutes)
- Government and legacy portals frequently lag for 1, 2, 5, or 10+ minutes.
- Default element/navigation/network timeout must be configurable in UI from **60s up to 15 minutes (900,000 ms)** — default **600,000 ms (10 minutes)**.
- Never fail or skip a row/page merely because a page or spinner is loading slowly. Poll DOM readiness + network idle + spinner disappearance patiently until the server responds.

## 2. Overnight Server-Down Auto-Recovery (Zero-Drop Loop)
- If a page hits HTTP `500/502/503/504`, `ERR_CONNECTION_TIMED_OUT`, `ERR_NAME_NOT_RESOLVED`, `ERR_INTERNET_DISCONNECTED`, blank white page, or unexpected target crash:
  1. Do **NOT** stop the app and do **NOT** skip the current row or page.
  2. Switch Dashboard status pill to **Server Down — Auto-Recovering** (amber pulse).
  3. Enter non-blocking exponential backoff retry loop: `15s -> 30s -> 60s -> 120s` (repeats indefinitely until server recovers or user clicks Stop).
  4. Once server responds healthy, reload cleanly, verify session (if logged out, trigger Human-Alert pause for re-login), and **re-attempt the exact pending row/page** from scratch.
  5. Continue until 100% of remaining work is verified complete.

## 3. Smart OTP & CAPTCHA Auto-Detect + Human-in-the-Loop
- Scan active DOM & iframes for CAPTCHA (`captcha`, `g-recaptcha`, `h-captcha`, `cf-turnstile`, `captchaImg`) and OTP (`otp`, `one-time`, `verification code`, `enter otp`, `verify mobile`).
- When detected:
  1. Immediately pause cleanly (preserve exact row/page state).
  2. Bring the browser window to foreground.
  3. Play a distinct 3-tone alert chime using stdlib `winsound.Beep(1000, 250)`.
  4. Show a prominent UI action banner: **"OTP / CAPTCHA Detected — Solve in Browser, then click Resume"**.
  5. Optional Auto-Resume toggle: detect when CAPTCHA/OTP element disappears or URL advances, and automatically resume.

## 4. 6 Pro-Grade Global Reliability Rules
1. **Windows Keep-Awake:** Call `ctypes.windll.kernel32.SetThreadExecutionState(0x80000003)` while running so Windows never sleeps/hibernates overnight; restore `0x80000000` on finish/exit.
2. **Human-Safe Typing & Pacing Modes:** Offer `Fast`, `Normal` (150ms pacing), and `Human-Safe` (keystroke/pagination jitter) to avoid rate limits.
3. **Verified Submission / Page Change Check:** Verify success via user-picked indicator, URL change, or DOM signature change before committing progress.
4. **Auto-Scroll & Dialog Guard:** Scroll target elements into view and cleanly handle JS `alert`/`confirm` dialogs via `page.on("dialog")`.
5. **Pre-Flight Test:** Provide **Test 1 Row** (AutoFill) and **Test Page 1** (Scraper) buttons so non-developers verify 100% accuracy before starting large overnight jobs.
6. **Optional Debug Snapshot:** Off by default (preserves zero-trace privacy); if toggled ON, saves a lightweight PNG only on unrecoverable error with exact row/page + field log.

