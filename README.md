# Sherlock App (PC & Android)

A clean, self-contained **desktop** (Windows, Linux, macOS) and **mobile** (Android) username finder app built around the open-source [Sherlock](https://github.com/sherlock-project/sherlock) site database.

It runs **directly on your device** — no server required.

---

## Features

- **Cross-platform Desktop App** (`desktop/app.py`) built with CustomTkinter
  - Search one or multiple usernames at once
  - Optional site filter (e.g. `GitHub, Reddit, Twitter`)
  - Live progress bar & Stop/Cancel button
  - Toggle NSFW sites & "Found only" view
  - One-click **Copy URL** and **Open in Browser**
  - Export results to **TXT**, **CSV**, or **JSON**
  - **Update Sites DB** button to pull the latest Sherlock `data.json`
- **Android Mobile App** (`mobile/main.py`) built with Kivy
  - Touch-friendly dark UI
  - Runs directly on your Android phone
  - Tap-to-open and copy buttons on every match
  - Save found profiles to a `.txt` file
  - **Update DB** button to refresh the site list
- **Automated Installers via GitHub Actions**
  - Automatically builds:
    - **Windows** (`Sherlock.exe`)
    - **Linux** (`Sherlock` binary)
    - **macOS** (`Sherlock.app` zip)
    - **Android** (`.apk`)

---

## Download Installers (No PC Required)

1. Open the **[Releases](https://github.com/nobodys9299-byte/sherlock/releases)** page of this repository.
2. Download the file for your device from the **latest** release:
   - **Windows**: `Sherlock.exe`
   - **Linux**: `Sherlock` (run `chmod +x Sherlock` first)
   - **macOS**: `Sherlock-macOS.zip` (unzip to get `Sherlock.app`)
   - **Android**: `Sherlock-Android.apk` (enable *Install unknown apps* if prompted)

---

## Run Locally From Source

### Desktop (Windows / macOS / Linux)
```bash
pip install -r desktop/requirements.txt
python desktop/app.py
```

### Mobile (Preview on PC)
```bash
pip install -r mobile/requirements.txt
python mobile/main.py
```

### Run Tests
```bash
python -m unittest discover -s tests -v
```

---

## Project Structure

```
sherlock/
├── core/
│   ├── __init__.py
│   ├── sherlock_engine.py   # Shared concurrent username search engine
│   └── data.json            # Bundled Sherlock site database (offline fallback)
├── desktop/
│   ├── app.py               # CustomTkinter GUI (Windows / macOS / Linux)
│   └── requirements.txt
├── mobile/
│   ├── main.py              # Kivy Android app
│   ├── buildozer.spec       # Android APK build config
│   └── requirements.txt
├── tests/
│   └── test_engine.py       # Unit tests for the core engine
└── .github/workflows/
    ├── build-desktop.yml    # Auto-builds Windows, Linux, and macOS apps
    └── build-android.yml    # Auto-builds Android APK
```

---

## Attribution & Responsible Use

- Site definitions (`core/data.json`) are sourced from the [Sherlock Project](https://github.com/sherlock-project/sherlock) (MIT License).
- Please use this tool responsibly: only search usernames for legitimate purposes (e.g., checking your own digital footprint, brand availability, or authorized research) and respect website rate limits and privacy laws.
