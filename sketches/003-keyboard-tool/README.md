## Variant: Keyboard tool

### Design stance
Die Textual-TUI als Web-App: dunkel, ultra-dicht, komplett tastaturgetrieben, Master/Detail-Split, Statusleiste.

### Key choices
- Layout: Command-Bar oben, 58/42 Split (Liste/Detail), Statusleiste unten
- Typografie: durchgehend Mono, 12px
- Farbe: Dark-Grayscale + Akzent, Zebras statt Linien
- Interaktion: 1–3 Ansichten, j/k, `/`-Suche mit Live-Filter, Enter/Klick = Detail, Kontext-Pane je Ansicht

### Trade-offs
- Stark: höchste Informationsdichte, gleiche Mentalität wie die existierende TUI, Schreiben-und-Lesen ohne Maus
- Schwach: dunkles Theme polarisiert, auf Mobil ohne Tastatur eingeschränkt

### Best for
Der eigene Arbeitsplatz am Rechner — konsistent mit `python -m mytt_scraper.tui`.
