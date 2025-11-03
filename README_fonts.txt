To add a custom font for the app header:

1. Place a TrueType font file named `CustomFont.ttf` into this folder:

   assets/fonts/CustomFont.ttf

2. On Windows the app will attempt to temporarily register the font for the session using the Windows GDI API. After placing the TTF, restart the app and the header will use the font family name derived from the filename (e.g. `CustomFont`).

Notes:
- This is a convenience behavior for local use only; it does not permanently install the font system-wide.
- If the font does not appear, try installing it system-wide via Windows Fonts control panel and restart the app.
- If you want a different filename, update the code in `youtube.py` to reference that filename in `assets/fonts/`.
