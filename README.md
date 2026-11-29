# Account Multi-Checker

A small Python desktop app (Tkinter) for checking the status of **Xtream Codes
IPTV accounts** against a single panel/server, many at a time.

It is intended for **panel owners and resellers** to validate the accounts they
manage. For each `username:password` you provide, it reads the account status,
expiry date, connection limit and active connections through the standard
`player_api.php` endpoint. It does **not** guess or brute-force passwords — you
must supply the exact credentials for every account.

> أداة لفحص حالة حسابات Xtream Codes على سيرفر واحد (الحالة، تاريخ الانتهاء،
> الاتصالات). محتاجة تحطّ اليوزر والباسورد بالظبط — مش بتخمّن ولا بتكسر باسوردات.

## Features

- Check many accounts at once with a configurable thread pool
  (default `50`, up to `300`).
- Accurate categorization: **Active / Expired / Banned / Disabled / Invalid /
  Error**, with color-coded rows.
- Real-time table with per-account details: status, expiry date, active
  connections, max connections and trial flag.
- Live statistics: `Total | Active | Expired | Dead`.
- Filter the view: All / Active only / Expired / Dead.
- Export results (All or Active only) to **`.txt`** or **`.csv`** via a save
  dialog.
- Copy selected rows (right-click or `Ctrl+C`) as `user:pass` or full line.
- Automatically adds `http://` if you omit the scheme, de-duplicates input,
  and lets you stop a run at any time.

## Download (Windows)

A standalone `multicheck.exe` is built automatically by GitHub Actions.
Grab it from the **[Actions](../../actions)** tab (latest run →
`multicheck-windows` artifact), or from the
**[Releases](../../releases)** page when a version tag is published.
No Python installation needed to run the `.exe`.

## Installation (from source)

Requires Python 3.8+ (Tkinter ships with the standard CPython installer on
Windows and macOS; on Linux install `python3-tk`).

```bash
pip install -r requirements.txt
```

## Usage

```bash
python multicheck.py
```

1. Enter the **Server URL** (e.g. `http://host:port`).
2. Paste accounts as `username:password`, one per line.
3. Adjust the thread count if needed.
4. Click **Start Check**.
5. Filter, copy or export the results.

## Notes

- A high thread count sends many simultaneous requests to the panel; keep it
  reasonable to avoid overloading the server or getting your IP throttled.
- Only use this on panels and accounts you are authorized to manage.

## License

Released under the MIT License — see [LICENSE](LICENSE).
