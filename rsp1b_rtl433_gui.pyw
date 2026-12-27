import csv
import json
import os
import queue
import shlex
import subprocess
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, scrolledtext, ttk

# =============================================================================
# KONFIGURACJA DOMYŚLNA I SŁOWNIKI MAPUJĄCE
# =============================================================================

DEFAULT_RTL433_EXE = r"C:\Program Files\PothosSDR\bin\rtl_433-rtlsdr-soapysdr.exe"
POTHOS_BIN_DIR = r"C:\Program Files\PothosSDR\bin"

# Plik konfiguracyjny zapisywany w tym samym katalogu co skrypt
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(SCRIPT_DIR, "config.json")

# Maksymalna liczba linii w oknie konsoli (chroni pamięć przy długim nasłuchu)
MAX_LOG_LINES = 5000

# Lista popularnych pasm ISM: (czytelna etykieta w GUI, kod dla flagi -f)
FREQUENCIES = [
    ("433.92 MHz (Czujniki pogody, bramy, piloty)", "433.92M"),
    ("868.30 MHz (Alarmy, liczniki, Smart Home)", "868.3M"),
    ("868.95 MHz (W-MBus / ciepłomierze, wodomierze)", "868.95M"),
    ("433.42 MHz (Rolety Somfy / Nice)", "433.42M"),
    ("315.00 MHz (Urządzenia US/import)", "315M"),
    ("169.40 MHz (W-MBus N-mode)", "169.4M"),
]

# Dostępne częstotliwości próbkowania (Sample Rate) dla RSP1B
SAMPLE_RATES = ["250k", "1000k", "2000k"]

# Pola techniczne/radiowe pomijane w liście parametrów użytkowych
IGNORED_KEYS = {
    "time", "model", "id", "channel", "protocol", "subtype",
    "mic", "mod", "freq", "freq1", "freq2", "rssi", "snr", "noise",
    "center_freq", "sampling_rate", "raw_msg", "data", "payload",
    "len", "num_rows", "rows", "codes", "repeat", "sequence_num",
}

# Mapowanie nazw pól z JSON rtl_433 na polskie etykiety i jednostki
PARAM_LABELS = {
    "temperature_C": ("Temperatura", "°C"),
    "temperature_F": ("Temperatura", "°F"),
    "humidity": ("Wilgotność", "%"),
    "pressure_hPa": ("Ciśnienie", "hPa"),
    "pressure_kPa": ("Ciśnienie", "kPa"),
    "battery_ok": ("Bateria", ""),
    "battery_V": ("Napięcie baterii", "V"),
    "battery_mV": ("Napięcie baterii", "mV"),
    "wind_avg_km_h": ("Wiatr (średni)", "km/h"),
    "wind_avg_m_s": ("Wiatr (średni)", "m/s"),
    "wind_max_km_h": ("Wiatr (porywy)", "km/h"),
    "wind_max_m_s": ("Wiatr (porywy)", "m/s"),
    "wind_dir_deg": ("Kierunek wiatru", "°"),
    "rain_mm": ("Opady", "mm"),
    "rain_rate_mm_h": ("Intensywność opadów", "mm/h"),
    "uv": ("Indeks UV", ""),
    "uvi": ("Indeks UV", ""),
    "lux": ("Natężenie światła", "lx"),
    "light_lux": ("Natężenie światła", "lx"),
    "moisture": ("Wilgotność gleby", "%"),
    "state": ("Stan", ""),
    "status": ("Status", ""),
    "cmd": ("Komenda / Przycisk", ""),
    "button": ("Przycisk", ""),
    "code": ("Kod", ""),
    "switch": ("Przełącznik", ""),
    "alarm": ("Alarm", ""),
    "tamper": ("Sabotaż (Tamper)", ""),
    "volume_m3": ("Zużycie (objętość)", "m³"),
    "total_m3": ("Licznik całkowity", "m³"),
    "energy_kWh": ("Energia", "kWh"),
    "power_W": ("Moc", "W"),
    "current_A": ("Prąd", "A"),
    "voltage_V": ("Napięcie", "V"),
}

# Treść wbudowanej dokumentacji (sekcja: tytuł, treść)
APP_INFO_SECTIONS = [
    (
        "1. Jak działa aplikacja",
        "Program stanowi nakładkę graficzną (GUI) na narzędzie wiersza poleceń rtl_433 "
        "współpracujące z odbiornikiem SDRplay RSP1B przez sterownik SoapySDR.\n"
        "• Po kliknięciu START uruchamiany jest proces rtl_433 z podwójnym wyjściem:\n"
        "  - '-F kv' trafia bezpośrednio do zakładki 'Konsola i podsumowanie' jako czytelny log.\n"
        "  - '-F json' jest przechwytywane w osobnym wątku w tle i służy do aktualizacji tabeli "
        "'Wykryte urządzenia (na żywo)', liczenia statystyk oraz eksportu danych.\n"
        "• Komunikacja z wątku czytającego do interfejsu odbywa się przez bezpieczną kolejkę zdarzeń, "
        "dzięki czemu okno nie zawiesza się nawet przy dużym natężeniu pakietów.",
    ),
    (
        "2. Ustawienia odbiornika RSP1B",
        "• Częstotliwość (-f): wybierz jedno z gotowych pasm ISM z listy albo wpisz własną wartość "
        "(np. 433.92M, 868.3M, 433920000). Pole blokuje się, gdy aktywny jest tryb Frequency Hopping.\n"
        "• Sample Rate (-s): szybkość próbkowania odbiornika. Dla RSP1B przez SoapySDR najbardziej "
        "niezawodną natywną wartością jest 2000k (2 MS/s). Niższe wartości zmniejszają zużycie CPU, "
        "ale mogą zawęzić szerokość odbieranego pasma lub wymagać wsparcia sterownika.\n"
        "• Bias-T (4.7V LNA) (-t biasT_ctrl=true/false): podaje zasilanie 4.7V na gniazdo antenowe "
        "dla zewnętrznego przedwzmacniacza LNA.\n"
        "  UWAGA: wyłącz Bias-T, jeśli używasz anteny zwartej dla prądu stałego (DC-short) bez separatora.",
    ),
    (
        "3. Skanowanie wielu pasm (Frequency Hopping)",
        "• Zaznaczenie 'Skanowanie wielu pasm' pozwala cyklicznie przestrajać odbiornik między wieloma "
        "częstotliwościami w jednej sesji.\n"
        "• Wybierz pasma na liście checkboxów oraz opcjonalnie dopisz własne w polu 'Dodatkowe pasma', "
        "rozdzielając je przecinkiem lub średnikiem (np. 433.5M, 869.5M).\n"
        "• Interwał (-H) [s]: czas w sekundach spędzany na każdej częstotliwości przed przeskokiem na kolejną "
        "(domyślnie 15 s). Jeśli zaznaczysz tylko jedną częstotliwość, flaga -H jest automatycznie pomijana.\n"
        "• W tabeli urządzeń kolumna 'Częst. [MHz]' pokazuje dokładną częstotliwość nośną ostatniego pakietu.",
    ),
    (
        "4. Wzmocnienie (Gain / Tłumienie RFGR i IFGR)",
        "• Automatyczny Gain (AGC): pozwala odbiornikowi samodzielnie dobierać wzmocnienie "
        "(suwaki RFGR i IFGR są wtedy nieaktywne i flaga -g nie jest dodawana).\n"
        "• RFGR (RF Gain Reduction, 0–9): tłumienie na wejściu radiowym (LNA state). "
        "0 = maksymalna czułość (brak tłumienia), 9 = największe tłumienie. "
        "Zwiększ RFGR, jeśli używasz zewnętrznego LNA lub w pobliżu są silne nadajniki przesterowujące tor.\n"
        "• IFGR (IF Gain Reduction, 20–59): tłumienie toru pośredniej częstotliwości. "
        "20 = największe wzmocnienie, 59 = najmniejsze. Wartości 30–40 są dobrym punktem startowym.",
    ),
    (
        "5. Pasek akcji, komenda konsolowa i opcje",
        "• ▶ START / ⏹ STOP: uruchamia lub zatrzymuje nasłuch. Podczas działania ustawienia są zablokowane, "
        "a po zatrzymaniu w konsoli generowane jest podsumowanie sesji posortowane wg liczby pakietów.\n"
        "• Ostatnio użyta komenda + Kopiuj komendę: pokazuje dokładne polecenie wywołane po kliknięciu START "
        "(z poprawnym cudzysłowowaniem ścieżek). Możesz je skopiować i uruchomić ręcznie w CMD, PowerShellu "
        "lub MobaXterm do dalszej diagnostyki.\n"
        "• Wyczyść: czyści ekran konsoli; gdy nasłuch jest zatrzymany, zeruje również tabelę i pamięć pakietów.\n"
        "• Poziom sygnału (-M level): dołącza do pakietów metryki radiowe RSSI i SNR.\n"
        "  - RSSI [dB]: moc odebranego sygnału (im bliżej 0 dB, tym silniejszy, np. -8 dB jest mocniejsze niż -25 dB).\n"
        "  - SNR [dB]: odstęp sygnału od szumu (im wyższa wartość dodatnia, tym czystszy odbiór).\n"
        "• Zamień °F na °C: przelicza w locie pole 'temperature_F' na stopnie Celsjusza w tabeli i podsumowaniu. "
        "Surowe pakiety w pamięci pozostają niezmienione, więc możesz przełączać jednostkę nawet po imporcie pliku.\n"
        "• Auto-scroll konsoli: automatycznie przewija log do najnowszej linii (bufor ograniczony do 5000 linii).",
    ),
    (
        "6. Import i eksport danych (JSON / CSV)",
        "• Import JSON: wczytuje zapisane sesje z dysku bez uruchamiania odbiornika. Obsługuje dwa formaty:\n"
        "  1) Tablica obiektów JSON (pliki wyeksportowane przez tę aplikację),\n"
        "  2) JSON Lines — jeden obiekt JSON w linii (pliki tworzone bezpośrednio przez 'rtl_433 -F json:plik.json').\n"
        "  Po wczytaniu tabela urządzeń i podsumowanie są od razu uzupełniane.\n"
        "• Eksport JSON: zapisuje wszystkie surowe pakiety odebrane w sesji do czytelnego pliku JSON.\n"
        "• Eksport CSV: tworzy arkusz rozdzielany średnikiem (';') w kodowaniu UTF-8 z BOM, dzięki czemu "
        "polskie znaki i kolumny otwierają się poprawnie w polskim Microsoft Excelu.",
    ),
    (
        "7. Zakładki interfejsu i plik config.json",
        "• Konsola i podsumowanie: pełny strumień komunikatów z rtl_433 (błędy wyróżniane są na czerwono) "
        "oraz zbiorczy raport po zakończeniu nasłuchu lub imporcie.\n"
        "• Wykryte urządzenia (na żywo): tabela grupująca pakiety według klucza (Model, ID, Kanał). "
        "Każdy nowy pakiet odświeża licznik, czas, jakość sygnału i najnowsze pomiary danego czujnika.\n"
        "• Plik config.json: zapisywany automatycznie w katalogu skryptu przy starcie nasłuchu, zmianie jednostki "
        "temperatury oraz zamknięciu okna. Zapamiętuje ścieżkę do rtl_433, częstotliwości, ustawienia hoppingu, "
        "RFGR/IFGR, Bias-T i opcje wyświetlania.",
    ),
]


# =============================================================================
# GŁÓWNA KLASA INTERFEJSU GRAFICZNEGO
# =============================================================================

class RTL433Gui:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("RSP1B + rtl_433 Dekoder (SoapySDR)")
        self.root.geometry("1100x800")
        self.root.minsize(900, 660)

        # Wczytanie zapisanych ustawień z config.json (jeśli plik istnieje)
        cfg = self._load_config()

        default_exe = (
            DEFAULT_RTL433_EXE
            if os.path.exists(DEFAULT_RTL433_EXE)
            else "rtl_433-rtlsdr-soapysdr.exe"
        )
        self.rtl433_exe = cfg.get("rtl433_exe") or default_exe

        # Stan procesu i dane bieżącej sesji (modyfikowane wyłącznie w wątku głównym)
        self.process: subprocess.Popen | None = None
        self.event_queue: queue.Queue = queue.Queue()
        self.captured_packets: list[dict] = []
        self.devices: dict[tuple[str, str, str], dict] = {}
        self.tree_items: dict[tuple[str, str, str], str] = {}
        self.session_start: datetime | None = None
        self.session_end: datetime | None = None
        self._copy_reset_after_id: str | None = None

        # Zmienne ustawień odbiornika (z wartościami wczytanymi z config.json)
        self.freq_var = tk.StringVar(value=cfg.get("freq", FREQUENCIES[0][0]))
        self.rate_var = tk.StringVar(value=cfg.get("sample_rate", "2000k"))
        self.biast_var = tk.BooleanVar(value=bool(cfg.get("biast", True)))
        self.auto_gain_var = tk.BooleanVar(value=bool(cfg.get("auto_gain", False)))
        self.rfgr_var = tk.IntVar(value=int(cfg.get("rfgr", 2)))
        self.ifgr_var = tk.IntVar(value=int(cfg.get("ifgr", 35)))
        self.level_var = tk.BooleanVar(value=bool(cfg.get("level", True)))
        self.autoscroll_var = tk.BooleanVar(value=bool(cfg.get("autoscroll", True)))
        self.convert_f_to_c_var = tk.BooleanVar(value=bool(cfg.get("convert_f_to_c", True)))

        # Pole z ostatnio użytym poleceniem konsolowym po kliknięciu START
        self.last_cmd_var = tk.StringVar(value="(kliknij START, aby wygenerować komendę)")
        self.has_last_cmd = False

        # Zmienne trybu Frequency Hopping (-f ... -H ...)
        self.hopping_var = tk.BooleanVar(value=bool(cfg.get("hopping_enabled", False)))
        self.hop_interval_var = tk.StringVar(value=str(cfg.get("hop_interval", 15)))
        self.hop_custom_var = tk.StringVar(value=cfg.get("hop_custom_freqs", ""))

        saved_hop_freqs = set(cfg.get("hop_freqs", ["433.92M", "868.3M"]))
        self.hop_freq_vars: dict[str, tk.BooleanVar] = {
            code: tk.BooleanVar(value=(code in saved_hop_freqs))
            for _, code in FREQUENCIES
        }

        # Budowa interfejsu i start pętli kolejki zdarzeń
        self._build_ui()
        self._toggle_hopping_controls()
        self._toggle_gain_sliders()
        self.root.after(100, self._poll_events)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # -------------------------------------------------------------------------
    # ZAPIS I ODCZYT KONFIGURACJI (config.json)
    # -------------------------------------------------------------------------

    def _load_config(self) -> dict:
        """Wczytuje plik config.json; w razie braku lub błędu zwraca pusty słownik."""
        if not os.path.isfile(CONFIG_PATH):
            return {}
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_config(self):
        """Zapisuje bieżące ustawienia interfejsu do pliku config.json."""
        cfg = {
            "rtl433_exe": self.rtl433_exe,
            "freq": self.freq_var.get(),
            "hopping_enabled": self.hopping_var.get(),
            "hop_freqs": [code for code, var in self.hop_freq_vars.items() if var.get()],
            "hop_custom_freqs": self.hop_custom_var.get().strip(),
            "hop_interval": self._get_hop_interval(),
            "sample_rate": self.rate_var.get(),
            "biast": self.biast_var.get(),
            "auto_gain": self.auto_gain_var.get(),
            "rfgr": self.rfgr_var.get(),
            "ifgr": self.ifgr_var.get(),
            "level": self.level_var.get(),
            "autoscroll": self.autoscroll_var.get(),
            "convert_f_to_c": self.convert_f_to_c_var.get(),
        }
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=2, ensure_ascii=False)
        except OSError:
            pass

    def _get_hop_interval(self, default: int = 15) -> int:
        """Bezpiecznie odczytuje interwał skanowania (w sekundach) z kontrolki Spinbox."""
        try:
            val = int(self.hop_interval_var.get().strip())
            return max(1, min(val, 3600))
        except ValueError:
            return default

    # -------------------------------------------------------------------------
    # BUDOWA INTERFEJSU (UI)
    # -------------------------------------------------------------------------

    def _build_ui(self):
        # 1. Sekcja ustawień odbiornika i częstotliwości
        top_frame = ttk.LabelFrame(self.root, text="Ustawienia odbiornika RSP1B", padding=10)
        top_frame.pack(fill=tk.X, padx=10, pady=(10, 4))

        ttk.Label(top_frame, text="Częstotliwość:").grid(row=0, column=0, sticky=tk.W, padx=(0, 5))
        self.freq_combo = ttk.Combobox(
            top_frame,
            textvariable=self.freq_var,
            values=[label for label, _ in FREQUENCIES],
            width=45,
        )
        self.freq_combo.grid(row=0, column=1, sticky=tk.W, padx=(0, 15))

        ttk.Label(top_frame, text="Sample Rate:").grid(row=0, column=2, sticky=tk.W, padx=(0, 5))
        self.rate_combo = ttk.Combobox(
            top_frame,
            textvariable=self.rate_var,
            values=SAMPLE_RATES,
            state="readonly",
            width=8,
        )
        self.rate_combo.grid(row=0, column=3, sticky=tk.W, padx=(0, 15))

        self.biast_chk = ttk.Checkbutton(
            top_frame,
            text="Bias-T (4.7V LNA)",
            variable=self.biast_var,
        )
        self.biast_chk.grid(row=0, column=4, sticky=tk.W)

        # Wiersz 1: Przełącznik Frequency Hopping i interwał (-H)
        hop_bar = ttk.Frame(top_frame)
        hop_bar.grid(row=1, column=0, columnspan=5, sticky=tk.W, pady=(10, 4))

        self.hopping_chk = ttk.Checkbutton(
            hop_bar,
            text="Skanowanie wielu pasm (Frequency Hopping)",
            variable=self.hopping_var,
            command=self._toggle_hopping_controls,
        )
        self.hopping_chk.pack(side=tk.LEFT, padx=(0, 15))

        ttk.Label(hop_bar, text="Interwał (-H) [s]:").pack(side=tk.LEFT, padx=(0, 5))
        self.hop_interval_spin = ttk.Spinbox(
            hop_bar,
            from_=2,
            to=3600,
            textvariable=self.hop_interval_var,
            width=6,
        )
        self.hop_interval_spin.pack(side=tk.LEFT, padx=(0, 15))

        ttk.Label(hop_bar, text="Dodatkowe pasma (np. 433.5M, 869M):").pack(side=tk.LEFT, padx=(0, 5))
        self.hop_custom_entry = ttk.Entry(hop_bar, textvariable=self.hop_custom_var, width=26)
        self.hop_custom_entry.pack(side=tk.LEFT)

        # Wiersz 2: Checkboxy wyboru pasm do skanowania (2 wiersze x 3 kolumny)
        self.hop_grid = ttk.Frame(top_frame)
        self.hop_grid.grid(row=2, column=0, columnspan=5, sticky=tk.W, pady=(2, 0))
        self.hop_checkbuttons: list[ttk.Checkbutton] = []

        for idx, (label, code) in enumerate(FREQUENCIES):
            short_label = label.split("(")[0].strip() + " " + label[label.find("("):]
            chk = ttk.Checkbutton(
                self.hop_grid,
                text=short_label,
                variable=self.hop_freq_vars[code],
            )
            chk.grid(row=idx // 3, column=idx % 3, sticky=tk.W, padx=(0, 14), pady=1)
            self.hop_checkbuttons.append(chk)

        # 2. Sekcja wzmocnienia i tłumienia (RSP1B)
        gain_frame = ttk.LabelFrame(self.root, text="Wzmocnienie (Gain / Tłumienie)", padding=8)
        gain_frame.pack(fill=tk.X, padx=10, pady=4)

        self.auto_gain_chk = ttk.Checkbutton(
            gain_frame,
            text="Automatyczny Gain (AGC)",
            variable=self.auto_gain_var,
            command=self._toggle_gain_sliders,
        )
        self.auto_gain_chk.grid(row=0, column=0, columnspan=2, sticky=tk.W, pady=(0, 4))

        ttk.Label(gain_frame, text="RFGR (Tłumienie RF: 0=Max czułość, 9=Min):").grid(
            row=1, column=0, sticky=tk.W
        )
        self.rfgr_scale = tk.Scale(
            gain_frame,
            from_=0,
            to=9,
            orient=tk.HORIZONTAL,
            variable=self.rfgr_var,
            length=320,
            showvalue=True,
        )
        self.rfgr_scale.grid(row=1, column=1, padx=10, sticky=tk.W)

        ttk.Label(gain_frame, text="IFGR (Tłumienie IF: 20=Max gain, 59=Min):").grid(
            row=2, column=0, sticky=tk.W
        )
        self.ifgr_scale = tk.Scale(
            gain_frame,
            from_=20,
            to=59,
            orient=tk.HORIZONTAL,
            variable=self.ifgr_var,
            length=320,
            showvalue=True,
        )
        self.ifgr_scale.grid(row=2, column=1, padx=10, sticky=tk.W)

        # 3. Pasek przycisków akcji i opcji wyświetlania
        controls_wrapper = ttk.Frame(self.root, padding=(10, 4))
        controls_wrapper.pack(fill=tk.X)

        btn_row = ttk.Frame(controls_wrapper)
        btn_row.pack(fill=tk.X)

        self.start_btn = ttk.Button(btn_row, text="▶ START", command=self.start_rtl433, width=11)
        self.start_btn.pack(side=tk.LEFT, padx=(0, 6))

        self.stop_btn = ttk.Button(
            btn_row, text="⏹ STOP", command=self.stop_rtl433, width=11, state=tk.DISABLED
        )
        self.stop_btn.pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(btn_row, text="Wyczyść", command=self._clear_all, width=10).pack(
            side=tk.LEFT, padx=(0, 10)
        )

        self.import_json_btn = ttk.Button(
            btn_row, text="Import JSON", command=self._import_json, width=12
        )
        self.import_json_btn.pack(side=tk.LEFT, padx=(0, 6))

        self.export_json_btn = ttk.Button(
            btn_row, text="Eksport JSON", command=self._export_json, width=12, state=tk.DISABLED
        )
        self.export_json_btn.pack(side=tk.LEFT, padx=(0, 6))

        self.export_csv_btn = ttk.Button(
            btn_row, text="Eksport CSV", command=self._export_csv, width=11, state=tk.DISABLED
        )
        self.export_csv_btn.pack(side=tk.LEFT, padx=(0, 10))

        ttk.Button(btn_row, text="ℹ Info", command=self._open_info_tab, width=9).pack(
            side=tk.LEFT, padx=(0, 10)
        )

        self.status_lbl = ttk.Label(btn_row, text="Status: Zatrzymany", foreground="gray")
        self.status_lbl.pack(side=tk.RIGHT)

        # Drugi wiersz paska: opcje formatowania i logowania
        opts_row = ttk.Frame(controls_wrapper)
        opts_row.pack(fill=tk.X, pady=(6, 0))

        self.level_chk = ttk.Checkbutton(
            opts_row, text="Poziom sygnału (-M level)", variable=self.level_var
        )
        self.level_chk.pack(side=tk.LEFT, padx=(0, 14))

        self.convert_f_chk = ttk.Checkbutton(
            opts_row,
            text="Zamień °F na °C",
            variable=self.convert_f_to_c_var,
            command=self._on_temp_unit_changed,
        )
        self.convert_f_chk.pack(side=tk.LEFT, padx=(0, 14))

        ttk.Checkbutton(
            opts_row, text="Auto-scroll konsoli", variable=self.autoscroll_var
        ).pack(side=tk.LEFT)

        # 4. Pole tekstowe z ostatnio użytą komendą konsolową + przycisk Kopiuj
        cmd_frame = ttk.LabelFrame(
            self.root, text="Ostatnio użyta komenda w konsoli (po kliknięciu START)", padding=(8, 4)
        )
        cmd_frame.pack(fill=tk.X, padx=10, pady=(2, 4))

        self.cmd_entry = ttk.Entry(
            cmd_frame,
            textvariable=self.last_cmd_var,
            state="readonly",
            font=("Consolas", 9),
        )
        self.cmd_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))

        self.copy_cmd_btn = ttk.Button(
            cmd_frame,
            text="Kopiuj komendę",
            command=self._copy_command,
            width=16,
            state=tk.DISABLED,
        )
        self.copy_cmd_btn.pack(side=tk.RIGHT)

        # 5. Panel zakładek: Konsola + Tabela urządzeń + Info / Opis funkcji
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=(4, 10))

        # Zakładka 1: Konsola
        console_tab = ttk.Frame(self.notebook, padding=5)
        self.notebook.add(console_tab, text="Konsola i podsumowanie")

        self.output_text = scrolledtext.ScrolledText(
            console_tab,
            wrap=tk.WORD,
            font=("Consolas", 10),
            bg="#121212",
            fg="#00FF66",
            insertbackground="white",
            state=tk.DISABLED,
        )
        self.output_text.pack(fill=tk.BOTH, expand=True)

        self.output_text.tag_config("info", foreground="#80D8FF", font=("Consolas", 10, "bold"))
        self.output_text.tag_config("error", foreground="#FF5252", font=("Consolas", 10, "bold"))
        self.output_text.tag_config("summary_header", foreground="#00E5FF", font=("Consolas", 10, "bold"))
        self.output_text.tag_config("summary_body", foreground="#FFE066", font=("Consolas", 10))

        # Zakładka 2: Tabela wykrytych urządzeń
        devices_tab = ttk.Frame(self.notebook, padding=5)
        self.notebook.add(devices_tab, text="Wykryte urządzenia (na żywo)")
        devices_tab.rowconfigure(0, weight=1)
        devices_tab.columnconfigure(0, weight=1)

        columns = ("model", "id", "channel", "freq", "count", "signal", "last_seen", "params")
        self.devices_tree = ttk.Treeview(devices_tab, columns=columns, show="headings")

        self.devices_tree.heading("model", text="Model")
        self.devices_tree.heading("id", text="ID")
        self.devices_tree.heading("channel", text="Kanał")
        self.devices_tree.heading("freq", text="Częst. [MHz]")
        self.devices_tree.heading("count", text="Pakiety")
        self.devices_tree.heading("signal", text="RSSI / SNR")
        self.devices_tree.heading("last_seen", text="Ostatni odbiór")
        self.devices_tree.heading("params", text="Parametry")

        self.devices_tree.column("model", width=170, anchor=tk.W)
        self.devices_tree.column("id", width=65, anchor=tk.CENTER)
        self.devices_tree.column("channel", width=50, anchor=tk.CENTER)
        self.devices_tree.column("freq", width=85, anchor=tk.CENTER)
        self.devices_tree.column("count", width=60, anchor=tk.CENTER)
        self.devices_tree.column("signal", width=120, anchor=tk.CENTER)
        self.devices_tree.column("last_seen", width=135, anchor=tk.CENTER)
        self.devices_tree.column("params", width=330, anchor=tk.W)

        tree_scroll_y = ttk.Scrollbar(devices_tab, orient=tk.VERTICAL, command=self.devices_tree.yview)
        tree_scroll_x = ttk.Scrollbar(devices_tab, orient=tk.HORIZONTAL, command=self.devices_tree.xview)
        self.devices_tree.configure(yscrollcommand=tree_scroll_y.set, xscrollcommand=tree_scroll_x.set)

        self.devices_tree.grid(row=0, column=0, sticky="nsew")
        tree_scroll_y.grid(row=0, column=1, sticky="ns")
        tree_scroll_x.grid(row=1, column=0, sticky="ew")

        # Zakładka 3: Wbudowana instrukcja i opis wszystkich funkcji
        self.info_tab = ttk.Frame(self.notebook, padding=5)
        self.notebook.add(self.info_tab, text="ℹ Info / Opis funkcji")
        self._populate_info_tab()

    def _populate_info_tab(self):
        """Wypełnia zakładkę Info sformatowanym opisem wszystkich funkcji programu."""
        info_text = scrolledtext.ScrolledText(
            self.info_tab,
            wrap=tk.WORD,
            font=("Segoe UI", 10),
            bg="#1A1D23",
            fg="#E6EDF3",
            padx=14,
            pady=10,
            relief=tk.FLAT,
        )
        info_text.pack(fill=tk.BOTH, expand=True)

        info_text.tag_config("doc_title", foreground="#00E5FF", font=("Segoe UI", 13, "bold"))
        info_text.tag_config("sec_header", foreground="#FFD166", font=("Segoe UI", 11, "bold"))
        info_text.tag_config("sec_body", foreground="#E6EDF3", font=("Segoe UI", 10))
        info_text.tag_config("meta", foreground="#9DA7B3", font=("Consolas", 9))

        info_text.insert(tk.END, "RSP1B + rtl_433 Dekoder (SoapySDR) — Dokumentacja aplikacji\n", "doc_title")
        info_text.insert(
            tk.END,
            f"Plik konfiguracyjny: {CONFIG_PATH}\n"
            f"Domyślny plik rtl_433: {self.rtl433_exe}\n\n",
            "meta",
        )

        for title, body in APP_INFO_SECTIONS:
            info_text.insert(tk.END, f"{title}\n", "sec_header")
            info_text.insert(tk.END, f"{body}\n\n", "sec_body")

        info_text.config(state=tk.DISABLED)

    def _open_info_tab(self):
        """Przełącza widok na zakładkę z dokładnym opisem funkcji."""
        self.notebook.select(self.info_tab)

    # -------------------------------------------------------------------------
    # KOPIOWANIE KOMENDY I OBSŁUGA KONTROLEK
    # -------------------------------------------------------------------------

    @staticmethod
    def _format_cmd_for_shell(cmd: list[str]) -> str:
        """Formatuje listę argumentów na gotowe polecenie do wklejenia w konsoli."""
        if os.name == "nt":
            return subprocess.list2cmdline(cmd)
        return shlex.join(cmd)

    def _copy_command(self):
        """Kopiuje ostatnio użyte polecenie rtl_433 do schowka systemowego."""
        if not self.has_last_cmd:
            return
        cmd_str = self.last_cmd_var.get()
        self.root.clipboard_clear()
        self.root.clipboard_append(cmd_str)
        self.root.update()

        self.copy_cmd_btn.config(text="✓ Skopiowano!")
        if self._copy_reset_after_id is not None:
            self.root.after_cancel(self._copy_reset_after_id)
        self._copy_reset_after_id = self.root.after(
            1500, lambda: self.copy_cmd_btn.config(text="Kopiuj komendę")
        )

    def _toggle_hopping_controls(self):
        """Przełącza aktywność między pojedynczym pasmem a skanowaniem wielu pasm."""
        running = self.process is not None
        hopping = self.hopping_var.get()

        self.freq_combo.config(state=tk.DISABLED if (running or hopping) else tk.NORMAL)

        hop_state = tk.NORMAL if (hopping and not running) else tk.DISABLED
        self.hop_interval_spin.config(state=hop_state)
        self.hop_custom_entry.config(state=hop_state)
        for chk in self.hop_checkbuttons:
            chk.config(state=hop_state)

    def _toggle_gain_sliders(self):
        """Blokuje suwaki RFGR/IFGR, gdy włączony jest AGC lub trwa nasłuch."""
        disabled = self.auto_gain_var.get() or (self.process is not None)
        state = tk.DISABLED if disabled else tk.NORMAL
        self.rfgr_scale.config(state=state)
        self.ifgr_scale.config(state=state)

    def _set_running_state(self, running: bool):
        """Blokuje opcje konfiguracji i import podczas trwania sesji nasłuchu."""
        cfg_state = tk.DISABLED if running else tk.NORMAL
        combo_state = tk.DISABLED if running else "readonly"

        self.start_btn.config(state=tk.DISABLED if running else tk.NORMAL)
        self.stop_btn.config(state=tk.NORMAL if running else tk.DISABLED)
        self.import_json_btn.config(state=cfg_state)

        self.rate_combo.config(state=combo_state)
        self.biast_chk.config(state=cfg_state)
        self.hopping_chk.config(state=cfg_state)
        self.auto_gain_chk.config(state=cfg_state)
        self.level_chk.config(state=cfg_state)

        self._toggle_hopping_controls()
        self._toggle_gain_sliders()

    def _on_temp_unit_changed(self):
        """Natychmiast przelicza temperatury w tabeli po przełączeniu checkboxa °F -> °C."""
        self._refresh_all_device_rows()
        self._save_config()

    def _get_selected_freq(self) -> str:
        """Zamienia czytelną etykietę z Comboboxa na parametr dla rtl_433."""
        val = self.freq_var.get().strip()
        for label, code in FREQUENCIES:
            if val == label:
                return code
        return val

    def _get_hop_frequencies(self) -> list[str]:
        """Zbiera unikalną listę częstotliwości wybranych w trybie Frequency Hopping."""
        freqs: list[str] = []
        for _, code in FREQUENCIES:
            if self.hop_freq_vars[code].get():
                freqs.append(code)

        custom_raw = self.hop_custom_var.get().replace(";", ",")
        for part in custom_raw.split(","):
            cleaned = part.strip()
            if cleaned and cleaned not in freqs:
                freqs.append(cleaned)

        return freqs

    def _build_command(self) -> list[str] | None:
        """Buduje kompletną listę argumentów dla procesu rtl_433."""
        rate = self.rate_var.get()
        biast = "true" if self.biast_var.get() else "false"

        cmd = [
            self.rtl433_exe,
            "-d", "driver=sdrplay",
            "-t", f"biasT_ctrl={biast}",
        ]

        if self.hopping_var.get():
            freqs = self._get_hop_frequencies()
            if not freqs:
                messagebox.showwarning(
                    "Brak częstotliwości",
                    "Zaznacz przynajmniej jedno pasmo do skanowania lub wpisz własne częstotliwości.",
                )
                return None
            for freq in freqs:
                cmd.extend(["-f", freq])
            if len(freqs) > 1:
                cmd.extend(["-H", str(self._get_hop_interval())])
        else:
            freq = self._get_selected_freq()
            if not freq:
                messagebox.showwarning("Brak częstotliwości", "Wpisz lub wybierz częstotliwość nasłuchu.")
                return None
            cmd.extend(["-f", freq])

        cmd.extend([
            "-s", rate,
            "-F", "kv",
            "-F", "json",
        ])

        if not self.auto_gain_var.get():
            rfgr = self.rfgr_var.get()
            ifgr = self.ifgr_var.get()
            cmd.extend(["-g", f"IFGR={ifgr},RFGR={rfgr}"])

        if self.level_var.get():
            cmd.extend(["-M", "level"])

        return cmd

    # -------------------------------------------------------------------------
    # URUCHAMIANIE, ODCZYT I ZATRZYMYWANIE PROCESU RTL_433
    # -------------------------------------------------------------------------

    def start_rtl433(self):
        """Uruchamia rtl_433, wpisuje użyte polecenie do pola kopiowania i startuje wątek czytający."""
        if self.process is not None:
            return

        cmd = self._build_command()
        if cmd is None:
            return

        self._save_config()

        # Zapisanie dokładnej komendy do pola kopiowania (gotowej do wklejenia w terminalu)
        cmd_str = self._format_cmd_for_shell(cmd)
        self.last_cmd_var.set(cmd_str)
        self.has_last_cmd = True
        self.copy_cmd_btn.config(state=tk.NORMAL, text="Kopiuj komendę")

        # Reset stanu poprzedniej sesji
        self.captured_packets.clear()
        self.devices.clear()
        self._clear_devices_tree()
        self.export_json_btn.config(state=tk.DISABLED)
        self.export_csv_btn.config(state=tk.DISABLED)

        self.session_start = datetime.now()
        self.session_end = None

        self._append_log(
            f">>> [{self.session_start:%Y-%m-%d %H:%M:%S}] Start: {cmd_str}\n\n",
            tag="info",
        )

        env = os.environ.copy()
        if os.path.isdir(POTHOS_BIN_DIR) and POTHOS_BIN_DIR not in env.get("PATH", ""):
            env["PATH"] = POTHOS_BIN_DIR + os.pathsep + env.get("PATH", "")

        try:
            creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                creationflags=creationflags,
            )
        except FileNotFoundError:
            answer = messagebox.askyesno(
                "Nie znaleziono rtl_433",
                f"Nie znaleziono pliku:\n{self.rtl433_exe}\n\nCzy chcesz wskazać go ręcznie?",
            )
            if answer:
                chosen = filedialog.askopenfilename(
                    title="Wskaż plik wykonywalny rtl_433",
                    filetypes=[("Pliki wykonywalne", "*.exe"), ("Wszystkie pliki", "*.*")],
                )
                if chosen:
                    self.rtl433_exe = chosen
                    self._save_config()
                    self.start_rtl433()
            return
        except Exception as exc:
            messagebox.showerror("Błąd uruchomienia", str(exc))
            return

        self._set_running_state(True)
        self._update_status_counter()

        threading.Thread(target=self._reader_thread, args=(self.process,), daemon=True).start()

    def _reader_thread(self, proc: subprocess.Popen):
        """Czyta stdout/stderr rtl_433 w tle i przekazuje zdarzenia przez bezpieczną kolejkę."""
        if not proc.stdout:
            self.event_queue.put(("ended", -1))
            return

        try:
            for line in proc.stdout:
                stripped = line.strip()

                if stripped.startswith("{") and stripped.endswith("}"):
                    try:
                        pkt = json.loads(stripped)
                        if isinstance(pkt, dict) and "model" in pkt:
                            self.event_queue.put(("packet", pkt))
                            continue
                    except json.JSONDecodeError:
                        pass

                lower = stripped.lower()
                tag = "error" if any(w in lower for w in ("error", "failed", "fatal", "no supported")) else None
                self.event_queue.put(("log", line, tag))
        finally:
            return_code = proc.wait()
            self.event_queue.put(("ended", return_code))

    def _poll_events(self):
        """Odbiera zdarzenia z kolejki na głównym wątku GUI (limit 100/cykl dla płynności)."""
        processed = 0
        while processed < 100:
            try:
                event = self.event_queue.get_nowait()
            except queue.Empty:
                break

            kind = event[0]
            if kind == "log":
                _, line, tag = event
                self._append_log(line, tag=tag)
            elif kind == "packet":
                _, pkt = event
                self._handle_packet(pkt, refresh_ui=True)
            elif kind == "ended":
                _, return_code = event
                self._handle_process_ended(return_code)

            processed += 1

        self.root.after(100, self._poll_events)

    def _handle_packet(self, pkt: dict, refresh_ui: bool = True):
        """Zapisuje pakiet i aktualizuje surowe parametry wykrytego urządzenia."""
        self.captured_packets.append(pkt)

        model = pkt.get("model", "Nieznany model")
        dev_id = pkt.get("id", "-")
        channel = pkt.get("channel", "-")
        key = (model, str(dev_id), str(channel))

        if key not in self.devices:
            self.devices[key] = {
                "model": model,
                "id": dev_id,
                "channel": channel,
                "freq": None,
                "first_seen": pkt.get("time", "-"),
                "last_seen": pkt.get("time", "-"),
                "count": 0,
                "rssi": None,
                "snr": None,
                "raw_params": {},
            }

        entry = self.devices[key]
        entry["count"] += 1
        if "time" in pkt:
            if entry["first_seen"] == "-":
                entry["first_seen"] = pkt["time"]
            entry["last_seen"] = pkt["time"]
        if "freq" in pkt:
            entry["freq"] = pkt["freq"]
        if "rssi" in pkt:
            entry["rssi"] = pkt["rssi"]
        if "snr" in pkt:
            entry["snr"] = pkt["snr"]

        for k, v in pkt.items():
            if k in IGNORED_KEYS or v is None or v == "":
                continue
            entry["raw_params"][k] = v

        if refresh_ui:
            self._upsert_device_row(key, entry)
            self._update_status_counter()
            self.export_json_btn.config(state=tk.NORMAL)
            self.export_csv_btn.config(state=tk.NORMAL)

    def _handle_process_ended(self, return_code: int):
        """Kończy sesję po zatrzymaniu procesu rtl_433 i drukuje podsumowanie."""
        self.process = None
        self.session_end = datetime.now()
        self._set_running_state(False)

        status_text = (
            f"Status: Zatrzymany (urządzeń: {len(self.devices)}, pakietów: {len(self.captured_packets)})"
        )
        self.status_lbl.config(text=status_text, foreground="gray")

        if return_code not in (0, None, -15, 1, 15):
            self._append_log(f"\n[!] Proces zakończył się kodem błędu: {return_code}\n", tag="error")

        self._print_summary()

    def _terminate_process(self):
        """Bezpiecznie zamyka proces rtl_433."""
        proc = self.process
        if proc is None or proc.poll() is not None:
            return
        try:
            proc.terminate()
        except OSError:
            pass

    def stop_rtl433(self):
        """Obsługa przycisku STOP."""
        if self.process is not None:
            self.status_lbl.config(text="Status: Zatrzymywanie...", foreground="orange")
            self._terminate_process()

    def _on_close(self):
        """Zapisuje konfigurację i zamyka proces potomny przy wyjściu z programu."""
        self._save_config()
        self._terminate_process()
        self.root.destroy()

    # -------------------------------------------------------------------------
    # FORMATOWANIE, PRZELICZANIE °F -> °C I PODSUMOWANIE
    # -------------------------------------------------------------------------

    def _format_param_value(self, key: str, val) -> tuple[str, str]:
        """Formatuje parametr do wyświetlenia, opcjonalnie konwertując °F na °C."""
        if key == "battery_ok":
            if isinstance(val, (int, float)):
                return "Bateria", ("OK" if val >= 1 else "SŁABA!")
            return "Bateria", str(val)

        if key == "temperature_F" and self.convert_f_to_c_var.get():
            try:
                temp_c = (float(val) - 32.0) * 5.0 / 9.0
                return "Temperatura", f"{temp_c:.1f} °C"
            except (ValueError, TypeError):
                pass

        if key in PARAM_LABELS:
            label, unit = PARAM_LABELS[key]
            formatted_val = f"{val} {unit}".strip()
            return label, formatted_val

        return key, str(val)

    def _build_formatted_params(self, raw_params: dict) -> dict[str, str]:
        """Zamienia słownik surowych parametrów urządzenia na czytelne pary (etykieta: wartość)."""
        formatted: dict[str, str] = {}
        has_temp_c = "temperature_C" in raw_params
        convert_f = self.convert_f_to_c_var.get()

        for k, v in raw_params.items():
            if k == "temperature_F" and has_temp_c and convert_f:
                continue
            label, formatted_val = self._format_param_value(k, v)
            formatted[label] = formatted_val

        return formatted

    @staticmethod
    def _format_signal(rssi, snr) -> str:
        """Formatuje siłę sygnału RSSI oraz stosunek sygnału do szumu SNR."""
        parts = []
        if rssi is not None:
            parts.append(f"{rssi} dB")
        if snr is not None:
            parts.append(f"SNR {snr}")
        return " | ".join(parts) if parts else "-"

    @staticmethod
    def _format_freq(freq) -> str:
        """Formatuje częstotliwość nośną z pakietu (zwykle w MHz)."""
        if freq is None:
            return "-"
        try:
            return f"{float(freq):.3f}"
        except (ValueError, TypeError):
            return str(freq)

    def _upsert_device_row(self, key: tuple[str, str, str], entry: dict):
        """Dodaje nowy wiersz lub aktualizuje istniejący w tabeli urządzeń."""
        signal_str = self._format_signal(entry["rssi"], entry["snr"])
        freq_str = self._format_freq(entry["freq"])
        formatted_params = self._build_formatted_params(entry["raw_params"])
        params_str = (
            ", ".join(f"{k}: {v}" for k, v in formatted_params.items())
            if formatted_params
            else "(brak dodatkowych pomiarów)"
        )

        values = (
            entry["model"],
            entry["id"],
            entry["channel"],
            freq_str,
            entry["count"],
            signal_str,
            entry["last_seen"],
            params_str,
        )

        if key in self.tree_items:
            self.devices_tree.item(self.tree_items[key], values=values)
        else:
            item_id = self.devices_tree.insert("", tk.END, values=values)
            self.tree_items[key] = item_id

    def _refresh_all_device_rows(self):
        """Odświeża wszystkie wiersze tabeli (np. po zmianie jednostki °F/°C lub po imporcie)."""
        for key, entry in self.devices.items():
            self._upsert_device_row(key, entry)

    def _update_status_counter(self):
        """Aktualizuje pasek statusu liczbą wykrytych urządzeń i pakietów."""
        if self.process is not None:
            mode = "Hopping" if self.hopping_var.get() else "Nasłuch"
            self.status_lbl.config(
                text=f"Status: {mode} (urządzeń: {len(self.devices)}, pakietów: {len(self.captured_packets)})",
                foreground="green",
            )

    def _print_summary(self, title_override: str | None = None):
        """Drukuje w konsoli zbiorcze podsumowanie sesji lub zaimportowanego pliku."""
        if title_override:
            title_line = f"  {title_override}\n"
        else:
            start_str = self.session_start.strftime("%Y-%m-%d %H:%M:%S") if self.session_start else "-"
            end_str = self.session_end.strftime("%Y-%m-%d %H:%M:%S") if self.session_end else "-"
            title_line = f"  PODSUMOWANIE SESJI NASŁUCHU ({start_str}  ->  {end_str})\n"

        header = "\n" + "=" * 80 + "\n" + title_line + "=" * 80 + "\n"
        self._append_log(header, tag="summary_header")

        if not self.captured_packets:
            self._append_log(
                "  Brak zdekodowanych urządzeń.\n"
                "  Wskazówka: sprawdź częstotliwość, Bias-T lub zmniejsz tłumienie RFGR/IFGR.\n"
                + "=" * 80 + "\n",
                tag="summary_body",
            )
            return

        lines = [
            f"  Wykryto unikalnych urządzeń: {len(self.devices)}  |  Łącznie pakietów: {len(self.captured_packets)}\n"
        ]

        sorted_devices = sorted(self.devices.values(), key=lambda d: d["count"], reverse=True)

        for idx, dev in enumerate(sorted_devices, start=1):
            id_part = f" | ID: {dev['id']}" if dev["id"] != "-" else ""
            ch_part = f" | Kanał: {dev['channel']}" if dev["channel"] != "-" else ""
            freq_str = self._format_freq(dev["freq"])
            freq_part = f" | {freq_str} MHz" if freq_str != "-" else ""

            time_part = (
                dev["first_seen"]
                if dev["first_seen"] == dev["last_seen"]
                else f"{dev['first_seen']}  ->  {dev['last_seen']}"
            )
            signal_str = self._format_signal(dev["rssi"], dev["snr"])
            formatted_params = self._build_formatted_params(dev["raw_params"])

            lines.append(f"\n  [{idx}] {dev['model']}{id_part}{ch_part}{freq_part}")
            lines.append(f"      Kiedy odebrano : {time_part} (pakietów: {dev['count']})")
            if signal_str != "-":
                lines.append(f"      Sygnał (ost.)  : {signal_str}")

            if formatted_params:
                params_str = ", ".join(f"{k}: {v}" for k, v in formatted_params.items())
                lines.append(f"      Parametry      : {params_str}")
            else:
                lines.append("      Parametry      : (sygnał identyfikacyjny bez dodatkowych pomiarów)")

        lines.append("\n" + "=" * 80 + "\n")
        self._append_log("\n".join(lines), tag="summary_body")

    def _append_log(self, text: str, tag: str | None = None):
        """Dopisuje komunikat do konsoli z ograniczeniem bufora do MAX_LOG_LINES."""
        self.output_text.config(state=tk.NORMAL)
        if tag:
            self.output_text.insert(tk.END, text, tag)
        else:
            self.output_text.insert(tk.END, text)

        line_count = int(self.output_text.index("end-1c").split(".")[0])
        if line_count > MAX_LOG_LINES:
            excess = line_count - MAX_LOG_LINES
            self.output_text.delete("1.0", f"{excess}.0")

        if self.autoscroll_var.get():
            self.output_text.see(tk.END)
        self.output_text.config(state=tk.DISABLED)

    def _clear_devices_tree(self):
        """Usuwa wszystkie wiersze z tabeli urządzeń."""
        for item_id in self.devices_tree.get_children():
            self.devices_tree.delete(item_id)
        self.tree_items.clear()

    def _clear_all(self):
        """Czyści logi i (poza aktywnym nasłuchem) zeruje bufor pakietów oraz tabelę."""
        self.output_text.config(state=tk.NORMAL)
        self.output_text.delete("1.0", tk.END)
        self.output_text.config(state=tk.DISABLED)
        if self.process is None:
            self.captured_packets.clear()
            self.devices.clear()
            self._clear_devices_tree()
            self.export_json_btn.config(state=tk.DISABLED)
            self.export_csv_btn.config(state=tk.DISABLED)
            self.status_lbl.config(text="Status: Zatrzymany", foreground="gray")

    # -------------------------------------------------------------------------
    # IMPORT I EKSPORT DANYCH (JSON / CSV)
    # -------------------------------------------------------------------------

    def _import_json(self):
        """
        Wczytuje pakiety z pliku JSON (tablica obiektów) lub JSON Lines (format natywny rtl_433).
        Wypełnia tabelę urządzeń oraz wyświetla podsumowanie w konsoli.
        """
        if self.process is not None:
            messagebox.showwarning("Nasłuch aktywny", "Zatrzymaj nasłuch przed importem pliku JSON.")
            return

        path = filedialog.askopenfilename(
            title="Wybierz plik JSON z pakietami rtl_433",
            filetypes=[
                ("Pliki JSON / JSONL", "*.json *.jsonl *.log"),
                ("Wszystkie pliki", "*.*"),
            ],
        )
        if not path:
            return

        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                content = f.read().strip()
        except OSError as exc:
            messagebox.showerror("Błąd odczytu", str(exc))
            return

        if not content:
            messagebox.showwarning("Pusty plik", "Wybrany plik nie zawiera żadnych danych.")
            return

        imported_packets: list[dict] = []
        skipped_lines = 0

        try:
            parsed = json.loads(content)
            if isinstance(parsed, list):
                imported_packets = [p for p in parsed if isinstance(p, dict)]
            elif isinstance(parsed, dict):
                imported_packets = [parsed]
        except json.JSONDecodeError:
            for line in content.splitlines():
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    obj = json.loads(stripped)
                    if isinstance(obj, dict):
                        imported_packets.append(obj)
                    else:
                        skipped_lines += 1
                except json.JSONDecodeError:
                    skipped_lines += 1

        if not imported_packets:
            messagebox.showerror(
                "Błąd formatu JSON",
                "Nie udało się odczytać żadnych poprawnych pakietów JSON z wybranego pliku.",
            )
            return

        self.captured_packets.clear()
        self.devices.clear()
        self._clear_devices_tree()

        for pkt in imported_packets:
            self._handle_packet(pkt, refresh_ui=False)

        self._refresh_all_device_rows()
        self.export_json_btn.config(state=tk.NORMAL)
        self.export_csv_btn.config(state=tk.NORMAL)

        filename = os.path.basename(path)
        self.status_lbl.config(
            text=f"Status: Import ({len(self.devices)} urz., {len(self.captured_packets)} pak.)",
            foreground="blue",
        )

        self._append_log(f"\n>>> Zaimportowano plik: {path}\n", tag="info")
        if skipped_lines:
            self._append_log(f"[!] Pominięto niepoprawnych linii: {skipped_lines}\n", tag="error")
        self._print_summary(title_override=f"PODSUMOWANIE IMPORTU: {filename}")

        self.notebook.select(1)

    def _export_json(self):
        """Zapisuje wszystkie surowe pakiety z bieżącej sesji do pliku JSON."""
        if not self.captured_packets:
            return
        default_name = f"rtl433_{datetime.now():%Y%m%d_%H%M%S}.json"
        path = filedialog.asksaveasfilename(
            title="Zapisz pakiety jako JSON",
            initialfile=default_name,
            defaultextension=".json",
            filetypes=[("JSON", "*.json"), ("Wszystkie pliki", "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.captured_packets, f, indent=2, ensure_ascii=False)
            messagebox.showinfo(
                "Eksport zakończony",
                f"Zapisano {len(self.captured_packets)} pakietów do:\n{path}",
            )
        except OSError as exc:
            messagebox.showerror("Błąd zapisu", str(exc))

    def _export_csv(self):
        """Zapisuje pakiety jako plik CSV (UTF-8 z BOM i średnikiem dla polskiego Excela)."""
        if not self.captured_packets:
            return
        default_name = f"rtl433_{datetime.now():%Y%m%d_%H%M%S}.csv"
        path = filedialog.asksaveasfilename(
            title="Zapisz pakiety jako CSV",
            initialfile=default_name,
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv"), ("Wszystkie pliki", "*.*")],
        )
        if not path:
            return

        priority_cols = ["time", "model", "id", "channel", "freq", "rssi", "snr"]
        other_cols = sorted(
            {k for pkt in self.captured_packets for k in pkt.keys()} - set(priority_cols)
        )
        fieldnames = [c for c in priority_cols if any(c in p for p in self.captured_packets)] + other_cols

        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=";", extrasaction="ignore")
                writer.writeheader()
                writer.writerows(self.captured_packets)
            messagebox.showinfo(
                "Eksport zakończony",
                f"Zapisano {len(self.captured_packets)} pakietów do:\n{path}",
            )
        except OSError as exc:
            messagebox.showerror("Błąd zapisu", str(exc))


if __name__ == "__main__":
    root = tk.Tk()
    app = RTL433Gui(root)
    root.mainloop()