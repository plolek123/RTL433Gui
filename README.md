# RTL433Gui

A lightweight Python desktop GUI wrapper for [`rtl_433`](https://github.com/merbanan/rtl_433) and **SoapySDR**. Designed to remove the friction of memorizing complex CLI flags, it makes configuring multi-frequency hopping, managing persistent device settings, and decoding 433.92/868 MHz ISM telemetry fast and intuitive.

<img width="1097" height="829" alt="RTL433Gui Screenshot" src="https://github.com/user-attachments/assets/22d5ed7c-bbc5-4c7e-b0a8-2e831037503b" />

---

## Features

- **SoapySDR & RTL-SDR Support** – Works directly with `rtl_433` and SoapySDR-compatible receivers (e.g., SDRplay RSP1B, RTL-SDR).
- **Multi-Frequency Hopping (`-f` / `-H`)** – Easily define multiple target frequencies and hop intervals without manually assembling CLI flags.
- **Live Command Preview** – See the exact `rtl_433` command generated in real time as you toggle options, frequencies, or output formats.
- **Persistent Configuration (`config.json`)** – Automatically saves and restores your preferred receiver setup, frequencies, and display options between sessions.
- **Unit Conversion** – Built-in Fahrenheit-to-Celsius conversion for decoded temperature readings (handy for weather stations and ISM sensors).
- **Integrated Documentation** – Quick reference notes for common flags and usage directly inside the interface.

---

## Prerequisites

Before running `RTL433Gui`, make sure the following are installed on your system:

- **Python 3.8+**
- **`rtl_433`** installed and available in your system `PATH` (or configured via the app)
- **SoapySDR** drivers/API (if using SDRplay or other SoapySDR-based hardware)

---

## Installation

1. **Clone the repository:**
   ```bash
   git clone https://github.com/plolek123/RTL433Gui.git
   cd RTL433Gui
   ```

2. **(Optional) Create and activate a virtual environment:**
   ```bash
   python -m venv .venv
   # Windows
   .venv\Scripts\activate
   # Linux / macOS
   source .venv/bin/activate
   ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
   *(If your project uses only the Python standard library, you can skip this step.)*

---

## Usage

Launch the application from the project directory:

```bash
python main.py
```

1. Select your SDR device / driver (e.g., SoapySDR or default RTL-SDR).
2. Add one or more frequencies (`-f`) and configure hop intervals (`-H`) if scanning multiple bands (such as `433.92M` and `868M`).
3. Verify the generated CLI string in the **Live Command Preview**.
4. Start decoding and monitor incoming telemetry. Your settings are saved automatically to `config.json`.

---

## Configuration (`config.json`)

`RTL433Gui` stores user preferences locally in `config.json` in the working directory. Changes made through the UI (selected frequencies, hop intervals, device arguments, and unit conversion preferences) are persisted automatically so you can pick up right where you left off.

---

## Contributing

Contributions, bug reports, and feature requests are welcome! Feel free to open an issue or submit a pull request.

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/my-feature`)
3. Commit your changes (`git commit -m "Add my feature"`)
4. Push to the branch (`git push origin feature/my-feature`)
5. Open a Pull Request

---

## License

This project is licensed under the **MIT License** – see the [LICENSE](LICENSE) file for details.
