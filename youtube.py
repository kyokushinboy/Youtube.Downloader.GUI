import yt_dlp
import sys
import argparse
import logging
from logging.handlers import RotatingFileHandler
from typing import List, Tuple, Any
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import urllib.request
import io
import webbrowser
import os
import ctypes
import re
import traceback
from datetime import datetime
import json

# Assets
HERE = os.path.dirname(__file__)
# Flattened layout: keep all assets in the repository root (no `assets/` folder)
# This makes distribution simpler when the user requested all files in one folder.
ASSETS_DIR = HERE
# Icon and asset paths are now expected to be placed in the project root
ICON_PATH_PPM = os.path.join(HERE, 'icon.ppm')
ICON_PATH_PNG = os.path.join(HERE, 'icon.png')
ICON_PNG_B64 = os.path.join(HERE, 'icon.png.b64')
# If fonts were previously under assets/fonts, place them directly in the root
FONTS_DIR = HERE
ICON_PATH_ICO = os.path.join(HERE, 'icon.ico')
CONFIG_PATH = os.path.join(HERE, 'config.json')
QUEUE_PATH = os.path.join(HERE, 'queue.json')

# ---------------------------------------------------------------------------
# Attribution constants
# Note: per request we add visible attribution labels in the UI and README.
# We will NOT implement irreversible or hidden measures that prevent editing
# or removal; those would be harmful and are not appropriate. These constants
# are intentionally easy to find and change so the project remains maintainable.
AUTHOR_NAME = 'legend'
TELEGRAM_CHANNEL = 'Kali_legends'
# ---------------------------------------------------------------------------

# A small corporate color palette used across the UI. Keep hex strings and an RGBA
# tuple for use when generating icons with Pillow.
CORPORATE_PALETTE = {
    'dark': {
        'ACCENT': '#0B63B7',         # brand blue
        'ACCENT_HOVER': '#0954A0',
        'ACCENT_DISABLED': '#4F6D91',
        'BG': '#071427',             # deep navy background
        'APP_BAR': '#051122',
        'CARD_BG': '#0D1F2E',
        'TEXT': '#EAF1F8',
        'MUTED': '#9AA6B2',
        'SUCCESS': '#28A745',
        'ERROR': '#D32F2F',
        'PROGRESS_TROUGH': '#02101A',
        'SELECTED': '#0D3B5A',
        'SETTINGS_ACTIVE': '#063547',
        'ICON_RGBA': (11, 99, 183, 255),
    },
    'light': {
        'ACCENT': '#0B63B7',
        'ACCENT_HOVER': '#0954A0',
        'ACCENT_DISABLED': '#9FBCE6',
        'BG': '#F5F7FA',
        'APP_BAR': '#FFFFFF',
        'CARD_BG': '#FFFFFF',
        'TEXT': '#0F1724',
        'MUTED': '#6B7280',
        'SUCCESS': '#16A34A',
        'ERROR': '#DC2626',
        'PROGRESS_TROUGH': '#EEF2F7',
        'SELECTED': '#E6F0FB',
        'SETTINGS_ACTIVE': '#DCEFFF',
        'ICON_RGBA': (11, 99, 183, 255),
    }
}


def load_config() -> dict:
    try:
        os.makedirs(ASSETS_DIR, exist_ok=True)
        if os.path.isfile(CONFIG_PATH):
            with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
                return json.load(f)
    except Exception:
        logging.exception('Failed to load config')
    return {}


def save_config(cfg: dict) -> None:
    try:
        os.makedirs(ASSETS_DIR, exist_ok=True)
        with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
    except Exception:
        logging.exception('Failed to save config')


def save_queue_to_disk(queue: list[dict]) -> None:
    """Persist the download queue to `assets/queue.json`.

    Only persist serializable fields; the UI widget cache is not stored.
    """
    try:
        os.makedirs(ASSETS_DIR, exist_ok=True)
        # create a shallow serializable copy
        serial = []
        for it in queue:
            entry = {
                'id': it.get('id'),
                'url': it.get('url'),
                'format': it.get('format'),
                'status': it.get('status'),
                'title': it.get('title'),
                'progress': it.get('progress'),
                'progress_text': it.get('progress_text'),
                'thumbnail': it.get('thumbnail'),
                'available_formats': it.get('available_formats') or [],
            }
            serial.append(entry)
        with open(QUEUE_PATH, 'w', encoding='utf-8') as f:
            json.dump(serial, f, ensure_ascii=False, indent=2)
    except Exception:
        logging.exception('Failed to save queue to disk')


def load_queue_from_disk() -> list:
    try:
        if os.path.isfile(QUEUE_PATH):
            with open(QUEUE_PATH, 'r', encoding='utf-8') as f:
                data = json.load(f)
            # basic validation
            if isinstance(data, list):
                return data
    except Exception:
        logging.exception('Failed to load queue from disk')
    return []

def _maybe_install_custom_font(font_filename: str) -> str:
    """If a TTF with the given filename exists in assets/fonts, attempt to register it (Windows) and return the family name to use.

    Returns the family name to use (or empty string if none).
    """
    font_path = os.path.join(FONTS_DIR, font_filename)
    if not os.path.isfile(font_path):
        return ''

    # On Windows we can load temporary font resource for the session
    try:
        if os.name == 'nt':
            FR_PRIVATE = 0x10
            path_w = ctypes.c_wchar_p(font_path)
            added = ctypes.windll.gdi32.AddFontResourceExW(path_w, FR_PRIVATE, 0)
            if added:
                # Use filename (without extension) as family guess
                family = os.path.splitext(font_filename)[0]
                return family
    except Exception:
        pass

    return ''


def _ensure_png_icon_from_b64():
    """If a base64 PNG exists in assets, decode it to icon.png for use by Tkinter."""
    try:
        if os.path.isfile(ICON_PATH_PNG):
            return ICON_PATH_PNG
        if os.path.isfile(ICON_PNG_B64):
            import base64
            with open(ICON_PNG_B64, 'rb') as f:
                b64 = f.read()
            data = base64.b64decode(b64)
            with open(ICON_PATH_PNG, 'wb') as out:
                out.write(data)
            return ICON_PATH_PNG
    except Exception:
        pass
    return ''


def log_error(message: str, exc: Exception | None = None) -> None:
    """Append an error message and optional exception traceback to assets/error.log"""
    try:
        os.makedirs(ASSETS_DIR, exist_ok=True)
        path = os.path.join(ASSETS_DIR, 'error.log')
        with open(path, 'a', encoding='utf-8') as f:
            f.write(f"[{datetime.utcnow().isoformat()}] {message}\n")
            if exc is not None:
                traceback.print_exception(type(exc), exc, exc.__traceback__, file=f)
            f.write('\n')
    except Exception:
        # best-effort logging, do not raise
        pass


def setup_logging() -> None:
    """Configure root logger to write to `assets/error.log` and to the console.

    Safe to call multiple times; will not add duplicate handlers.
    """
    try:
        os.makedirs(ASSETS_DIR, exist_ok=True)
        log_path = os.path.join(ASSETS_DIR, 'error.log')
        root_logger = logging.getLogger()
        # avoid adding handlers multiple times if module reloaded
        if not root_logger.handlers:
            fmt = logging.Formatter('[%(asctime)s] %(levelname)s %(name)s: %(message)s')
            # Rotate log file when it reaches ~5MB, keep 5 backups
            fh = RotatingFileHandler(log_path, maxBytes=5 * 1024 * 1024, backupCount=5, encoding='utf-8')
            fh.setLevel(logging.DEBUG)
            fh.setFormatter(fmt)
            sh = logging.StreamHandler()
            sh.setLevel(logging.INFO)
            sh.setFormatter(fmt)
            root_logger.setLevel(logging.DEBUG)
            root_logger.addHandler(fh)
            root_logger.addHandler(sh)
    except Exception:
        # best-effort; do not let logging setup crash the app
        pass


setup_logging()


def write_credits_file() -> None:
    """Write a visible CREDITS.txt next to the executable (when frozen) or into assets/.

    This ensures any distributed bundle contains an easy-to-find plain-text credit file.
    """
    try:
        # If running as a PyInstaller onefile/onedir bundle, sys.executable points to the exe.
        if getattr(sys, 'frozen', False):
            target_dir = os.path.dirname(sys.executable)
        else:
            target_dir = ASSETS_DIR
        os.makedirs(target_dir, exist_ok=True)
        path = os.path.join(target_dir, 'CREDITS.txt')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(f"Author: {AUTHOR_NAME}\n")
            f.write(f"Telegram: @{TELEGRAM_CHANNEL}\n")
            f.write('\nThis file is included by the application to provide attribution.')
    except Exception:
        # best-effort only
        pass


write_credits_file()


def _maybe_generate_icon_with_pillow():
    """If Pillow is available, generate a simple 256x256 PNG and ICO app icon and save into assets."""
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return False


    def sanitize_filename(name: str) -> str:
        """Make a filename safe for most filesystems by replacing illegal characters with underscores."""
        if not name:
            return ''
        # remove control chars
        name = ''.join(ch if ch.isprintable() else '_' for ch in name)
        # replace reserved characters for Windows and common filesystems
        name = re.sub(r'[<>:"/\\|?*]', '_', name)
        # collapse whitespace
        name = re.sub(r'\s+', ' ', name).strip()
        # limit length to a reasonable amount (e.g., 200 chars)
        return name[:200]

    try:
        size = 256
        # Use corporate accent color for generated icon (dark theme accent)
        icon_rgba = CORPORATE_PALETTE.get('dark', {}).get('ICON_RGBA', (0x00, 0x78, 0xD7, 255))
        bg = icon_rgba
        fg = (255, 255, 255, 255)  # white
        img = Image.new('RGBA', (size, size), bg)
        draw = ImageDraw.Draw(img)

        # draw a rounded square card effect
        margin = 24
        draw.rounded_rectangle([margin, margin, size - margin, size - margin], radius=32, fill=bg)

        # draw a download arrow: rectangle (stem) and triangle (head)
        stem_w = size // 10
        stem_h = size // 3
        stem_x = size // 2 - stem_w // 2
        stem_y = size // 3 - stem_h // 6
        draw.rectangle([stem_x, stem_y, stem_x + stem_w, stem_y + stem_h], fill=fg)

        # triangle arrow head
        tri_h = size // 5
        tri = [(size // 2 - tri_h, stem_y + stem_h), (size // 2 + tri_h, stem_y + stem_h), (size // 2, stem_y + stem_h + tri_h)]
        draw.polygon(tri, fill=fg)

        # small base line
        base_y = stem_y + stem_h + tri_h + 8
        draw.rectangle([size // 4, base_y, 3 * size // 4, base_y + 8], fill=fg)

        # Save PNG and ICO
        try:
            os.makedirs(ASSETS_DIR, exist_ok=True)
            img.save(ICON_PATH_PNG, format='PNG')
            # ICO can contain multiple sizes; Pillow will save single-size icon
            img.save(ICON_PATH_ICO, format='ICO', sizes=[(256, 256)])
            return True
        except Exception:
            return False
    except Exception:
        return False



try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except Exception:
    PIL_AVAILABLE = False


def sanitize_filename(name: str) -> str:
    """Make a filename safe for most filesystems by replacing illegal characters with underscores."""
    if not name:
        return ''
    # remove control chars
    name = ''.join(ch if ch.isprintable() else '_' for ch in name)
    # replace reserved characters for Windows and common filesystems
    name = re.sub(r'[<>:"/\\|?*]', '_', name)
    # collapse whitespace
    name = re.sub(r'\s+', ' ', name).strip()
    # limit length to a reasonable amount (e.g., 200 chars)
    return name[:200]


def human_readable_size(num: float) -> str:
    if not num:
        return "unknown"
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if num < 1024.0:
            return f"{num:3.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} PB"


def list_qualities(video_url: str) -> List[Tuple[str, str]]:
    """Return a list of (format_id, label) for combined audio+video formats.

    Improvements:
    - deduplicate by (width,height,ext) keeping the largest filesize
    - sort by resolution (height) desc then filesize desc
    - display sizes in human-readable form
    """
    ydl_opts: Any = {}
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(video_url, download=False)
    except Exception as e:
        logging.exception("Error fetching video info")
        return []

    # ensure info is a dict and formats is a list, protecting against None
    if not isinstance(info, dict):
        info = {}
    formats = info.get('formats') or []
    quality_map = {}
    for f in formats:
        if not isinstance(f, dict):
            # skip malformed format entries
            continue
        vcodec = f.get('vcodec')
        acodec = f.get('acodec')
        if vcodec == 'none' or acodec == 'none':
            continue

        width = f.get('width') or 0
        height = f.get('height') or 0
        ext = f.get('ext', 'mp4')
        size = f.get('filesize') or f.get('filesize_approx') or 0
        key = (width, height, ext)

        # keep the format with the largest size for this resolution+ext
        existing = quality_map.get(key)
        if not existing or (size and size > (existing.get('size') or 0)):
            quality_map[key] = {
                'format_id': f['format_id'],
                'width': width,
                'height': height,
                'ext': ext,
                'size': size,
            }

    qualities = []
    for v in quality_map.values():
        size = v.get('size')
        size_str = human_readable_size(size) if size else 'unknown size'
        height = v.get('height') or 0
        width = v.get('width') or 0
        label = f"{height}p ({width}x{height}) - {v.get('ext')} - {size_str}"
        qualities.append((v['format_id'], label, height, size or 0))

    # sort by resolution (height) desc, then by filesize desc
    qualities.sort(key=lambda t: (t[2], t[3]), reverse=True)

    # return only (format_id, label)
    return [(q[0], q[1]) for q in qualities]


def download_video(video_url: str, format_id: str, outtmpl: str = '%(title)s.%(ext)s') -> None:
    """Download the given URL using yt_dlp and show progress via a hook."""

    def progress_hook(d: dict):
        status = d.get('status')
        if status == 'downloading':
            downloaded = d.get('downloaded_bytes') or 0
            total = d.get('total_bytes') or d.get('total_bytes_estimate') or 0
            speed = d.get('speed') or 0
            eta = d.get('eta')
            if total:
                percent = downloaded / total * 100 if total else 0
                print(f"\rDownloading: {percent:5.1f}% [{human_readable_size(downloaded)}/{human_readable_size(total)}] Speed: {human_readable_size(int(speed))}/s ETA: {eta}s", end='', flush=True)
            else:
                print(f"\rDownloading: {human_readable_size(downloaded)} downloaded... Speed: {human_readable_size(int(speed))}/s", end='', flush=True)
        elif status == 'finished':
            print("\nDownload finished, finalizing...")

    ydl_opts: Any = {
        'format': format_id,
        'outtmpl': outtmpl,
        'progress_hooks': [progress_hook],
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([video_url])
    except Exception as e:
        logging.exception("Error during download")
        log_error(f"Error during download: {e}", e)


def download_video_with_callback(video_url: str, format_id: str, progress_callback, outtmpl: str = '%(title)s.%(ext)s') -> None:
    """Download and call progress_callback(d) for each progress update."""

    def progress_hook(d: dict):
        progress_callback(d)

    ydl_opts: Any = {
        'format': format_id,
        'outtmpl': outtmpl,
        'progress_hooks': [progress_hook],
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([video_url])
    except Exception as e:
        logging.exception("Error during download_with_callback")
        progress_callback({'status': 'error', 'error': str(e)})
        log_error(f"Error during download_with_callback: {e}", e)


def _open_url_in_browser(url: str):
    try:
        webbrowser.open(url)
    except Exception:
        pass


def run_gui():
    root = tk.Tk()
    root.title('YouTube Downloader — Preview')
    root.geometry('760x560')
    # subtle background color for a modern (dark) look
    # will be overridden by BG below
    frm = ttk.Frame(root, padding=12)
    frm.pack(fill='both', expand=True)

    # Styles (color palette & typography)
    style = ttk.Style(root)
    try:
        style.theme_use('clam')
    except Exception:
        pass

    # Choose palette based on saved config (dark by default)
    cfg = load_config()
    theme_name = cfg.get('theme', 'dark')
    palette = CORPORATE_PALETTE.get(theme_name, CORPORATE_PALETTE['dark'])
    ACCENT = palette.get('ACCENT', '#0B63B7')
    ACCENT_HOVER = palette.get('ACCENT_HOVER', ACCENT)
    ACCENT_DISABLED = palette.get('ACCENT_DISABLED', '#4F6D91')
    BG = palette.get('BG', '#071427')
    APP_BAR = palette.get('APP_BAR', '#051122')
    CARD_BG = palette.get('CARD_BG', '#0D1F2E')
    TEXT = palette.get('TEXT', '#EAF1F8')
    MUTED = palette.get('MUTED', '#9AA6B2')
    SUCCESS = palette.get('SUCCESS', '#28A745')
    ERROR = palette.get('ERROR', '#D32F2F')
    PROGRESS_TROUGH = palette.get('PROGRESS_TROUGH', '#02101A')
    SELECTED = palette.get('SELECTED', '#0D3B5A')
    SETTINGS_ACTIVE = palette.get('SETTINGS_ACTIVE', '#063547')

    # apply app background to root
    try:
        root.configure(bg=BG)
    except Exception:
        pass

    base_font = ('Segoe UI', 10)
    header_font_default = ('Segoe UI', 14, 'bold')

    # General backgrounds / labels
    style.configure('.', background=BG)
    style.configure('TLabel', background=BG, foreground=TEXT, font=base_font)
    style.configure('Header.TLabel', font=header_font_default, background=BG, foreground=TEXT)

    # Card/frame style
    style.configure('Card.TFrame', background=CARD_BG, relief='flat')

    # Entry style
    style.configure('TEntry', fieldbackground=CARD_BG, background=CARD_BG, foreground=TEXT)

    # Accent button: primary action
    style.configure('Accent.TButton', foreground='white', background=ACCENT, font=('Segoe UI', 10, 'bold'), padding=6)
    # map for hover/active/disabled
    style.map('Accent.TButton', background=[('active', ACCENT_HOVER), ('disabled', ACCENT_DISABLED)], foreground=[('disabled', MUTED)])

    # Progressbar styling
    style.configure('Blue.Horizontal.TProgressbar', troughcolor=PROGRESS_TROUGH, background=ACCENT)
    try:
        style.configure('TProgressbar', thickness=12)
    except Exception:
        pass

    # Queue item styles (for per-row highlight)
    style.configure('Queue.Item.TFrame', background=CARD_BG, relief='flat')
    style.configure('Queue.Item.Selected.TFrame', background=SELECTED, relief='flat')
    style.configure('Queue.Item.TLabel', background=CARD_BG, foreground=TEXT)
    style.configure('Queue.Item.Selected.TLabel', background=SELECTED, foreground=ACCENT, font=('Segoe UI', 10, 'bold'))

    # Top app bar (Modern Dark)
    # Use a simple tk.Frame with slightly different bg for a clear app bar look
    header = tk.Frame(frm, bg=APP_BAR, height=56)
    header.grid(row=0, column=0, columnspan=5, sticky='we', pady=(0, 8))

    # Try to load bundled icon (PPM) and optional font
    try:
        # Prefer ICO on Windows, otherwise PNG; if Pillow is installed, try to generate icons
        if os.name == 'nt':
            # try to generate icons if Pillow available
            _maybe_generate_icon_with_pillow()
            if os.path.isfile(ICON_PATH_ICO):
                try:
                    root.iconbitmap(ICON_PATH_ICO)
                except Exception:
                    pass
            else:
                png = _ensure_png_icon_from_b64()
                if png and os.path.isfile(png):
                    icon_img = tk.PhotoImage(file=png)
                    root.wm_iconphoto(False, icon_img)
                elif os.path.isfile(ICON_PATH_PPM):
                    icon_img = tk.PhotoImage(file=ICON_PATH_PPM)
                    root.wm_iconphoto(False, icon_img)
        else:
            png = _ensure_png_icon_from_b64()
            # try generate PNG if Pillow available
            if not png:
                _maybe_generate_icon_with_pillow()
                png = ICON_PATH_PNG if os.path.isfile(ICON_PATH_PNG) else ''
            if png and os.path.isfile(png):
                icon_img = tk.PhotoImage(file=png)
                root.wm_iconphoto(False, icon_img)
            elif os.path.isfile(ICON_PATH_PPM):
                icon_img = tk.PhotoImage(file=ICON_PATH_PPM)
                root.wm_iconphoto(False, icon_img)
    except Exception:
        pass

    # Attempt to register a custom font if present (assets/fonts/CustomFont.ttf)
    custom_family = _maybe_install_custom_font('CustomFont.ttf')
    # Prefer a system semibold if available for a more professional header
    try:
        import tkinter.font as tkfont
        fams = set(tkfont.families())
    except Exception:
        fams = set()

    preferred_system_semibold = 'Segoe UI Semibold'
    if custom_family:
        header_family = custom_family
    elif preferred_system_semibold in fams:
        header_family = preferred_system_semibold
    else:
        # fallback to regular Segoe UI which is present on Windows
        header_family = 'Segoe UI'

    header_font = (header_family, 14)
    # use the chosen header font and a consistent base font
    base_font = (header_family if header_family else 'Segoe UI', 10)
    style.configure('Header.TLabel', font=header_font)

    # Helper: create a canvas-backed rounded card. Returns (canvas, inner_frame)
    def create_rounded_card(parent, bg_color=CARD_BG, radius=12, padding=8, min_width=80, min_height=40):
        c = tk.Canvas(parent, bg=BG, highlightthickness=0)
        inner = ttk.Frame(c, style='Card.TFrame')
        # create window first; size will be adjusted on configure
        win = c.create_window((padding, padding), window=inner, anchor='nw')

        def _draw(e=None):
            try:
                w = e.width if e and hasattr(e, 'width') else max(min_width, c.winfo_width())
                h = e.height if e and hasattr(e, 'height') else max(min_height, c.winfo_height())
                c.delete('bgrect')
                x1, y1, x2, y2 = padding, padding, max(padding + 10, w - padding), max(padding + 10, h - padding)
                r = max(4, min(radius, (min(x2 - x1, y2 - y1)) // 2))
                # center rectangles and corner ovals to simulate a rounded rect
                c.create_rectangle(x1 + r, y1, x2 - r, y2, fill=bg_color, outline='', tags='bgrect')
                c.create_rectangle(x1, y1 + r, x2, y2 - r, fill=bg_color, outline='', tags='bgrect')
                c.create_oval(x1, y1, x1 + 2 * r, y1 + 2 * r, fill=bg_color, outline='', tags='bgrect')
                c.create_oval(x2 - 2 * r, y1, x2, y1 + 2 * r, fill=bg_color, outline='', tags='bgrect')
                c.create_oval(x1, y2 - 2 * r, x1 + 2 * r, y2, fill=bg_color, outline='', tags='bgrect')
                c.create_oval(x2 - 2 * r, y2 - 2 * r, x2, y2, fill=bg_color, outline='', tags='bgrect')
                # ensure the bgrect is below the inner frame
                c.tag_lower('bgrect')
                # set inner size
                try:
                    c.itemconfig(win, width=max(10, x2 - x1), height=max(10, y2 - y1))
                except Exception:
                    pass
            except Exception:
                pass

        c.bind('<Configure>', _draw)
        return c, inner

    # RoundedButton: a canvas-based button with rounded corners, hover and disabled state.
    class RoundedButton(tk.Canvas):
        def __init__(self, parent, text='', command=None, width=88, height=30, radius=8,
                     bg_color=ACCENT, fg_color=TEXT, hover_color=None, disabled_color=ACCENT_DISABLED,
                     font=None, padding=6):
            super().__init__(parent, width=width, height=height, bg=BG, highlightthickness=0)
            # avoid using attribute names that tkinter uses internally
            self._width = width
            self._height = height
            self._r = radius
            self._padding = padding
            self._text = text
            self._command = command
            self._bg = bg_color
            self._fg = fg_color
            self._hover = hover_color or ACCENT_HOVER
            self._disabled = disabled_color
            self._font = font or ('Segoe UI', 10, 'bold')
            self._state = 'normal'
            self._item_bg = None
            self._item_text = None
            self.bind('<Button-1>', self._on_click)
            self.bind('<Enter>', self._on_enter)
            self.bind('<Leave>', self._on_leave)
            self.draw()

        def draw(self):
            self.delete('all')
            w = self._width
            h = self._height
            r = max(3, min(self._r, h // 2))
            fill = self._bg if self._state == 'normal' else (self._disabled if self._state == 'disabled' else self._bg)
            if self._state == 'hover':
                fill = self._hover
            # rounded rectangle via ovals + rectangles
            x1, y1, x2, y2 = 2, 2, w - 2, h - 2
            self.create_rectangle(x1 + r, y1, x2 - r, y2, fill=fill, outline='')
            self.create_rectangle(x1, y1 + r, x2, y2 - r, fill=fill, outline='')
            self.create_oval(x1, y1, x1 + 2 * r, y1 + 2 * r, fill=fill, outline='')
            self.create_oval(x2 - 2 * r, y1, x2, y1 + 2 * r, fill=fill, outline='')
            self.create_oval(x1, y2 - 2 * r, x1 + 2 * r, y2, fill=fill, outline='')
            self.create_oval(x2 - 2 * r, y2 - 2 * r, x2, y2, fill=fill, outline='')
            # text
            self._item_text = self.create_text(w // 2, h // 2, text=self._text, fill=self._fg, font=self._font)

        def _on_click(self, e=None):
            if self._state == 'disabled':
                return
            try:
                if callable(self._command):
                    self._command()
            except Exception:
                pass

        def _on_enter(self, e=None):
            if self._state == 'normal':
                self._state = 'hover'
                self.draw()

        def _on_leave(self, e=None):
            if self._state == 'hover':
                self._state = 'normal'
                self.draw()

        # compatibility methods to mimic Tk widgets
        def config(self, **kwargs):
            # support state, text, command updates
            if 'state' in kwargs:
                st = kwargs.pop('state')
                if st == 'disabled':
                    self._state = 'disabled'
                else:
                    self._state = 'normal'
            if 'text' in kwargs:
                self._text = kwargs.pop('text')
            if 'command' in kwargs:
                self._command = kwargs.pop('command')
            # redraw after applying
            self.draw()

        def set_command(self, cmd):
            self._command = cmd

    # Title in app bar (white text)
    # Try to load a small app icon into the left side of the app bar
    try:
        header_icon = None
        if os.path.isfile(ICON_PATH_PNG):
            try:
                header_icon = tk.PhotoImage(file=ICON_PATH_PNG)
                # subsample if too large
                w = header_icon.width()
                h = header_icon.height()
                max_dim = 32
                if w > max_dim or h > max_dim:
                    factor = max(1, int(round(max(w, h) / max_dim)))
                    header_icon = header_icon.subsample(factor, factor)
            except Exception:
                header_icon = None

        if header_icon:
            icon_lbl = tk.Label(header, image=header_icon, bg=APP_BAR)
            # keep a reference to avoid GC; use setattr to avoid static type checker errors
            setattr(icon_lbl, 'image', header_icon)
            icon_lbl.pack(side='left', padx=(8, 6), pady=8)
    except Exception:
        pass

    try:
        title_lbl = tk.Label(header, text='⤓ YouTube Downloader', bg=APP_BAR, fg=TEXT, font=header_font)
    except Exception:
        title_lbl = tk.Label(header, text='⤓ YouTube Downloader', bg=APP_BAR, fg=TEXT)
    title_lbl.pack(side='left', padx=6, pady=8)

    # Visible attribution in the app bar
    try:
        credit_text = f"Author: {AUTHOR_NAME} • Telegram: @{TELEGRAM_CHANNEL}"
        credit_lbl = tk.Label(header, text=credit_text, bg=APP_BAR, fg=MUTED, font=(header_font[0], 9))
        credit_lbl.pack(side='right', padx=(6, 6), pady=10)
    except Exception:
        pass

    # small settings button on the right
    def _on_settings():
        try:
            # open a small settings dialog to pick theme
            cur_cfg = load_config()
            cur_theme = cur_cfg.get('theme', 'dark')
            win = tk.Toplevel(root)
            win.title('Settings')
            win.transient(root)
            win.grab_set()
            ttk.Label(win, text='Theme:').pack(anchor='w', padx=12, pady=(12, 4))
            theme_var = tk.StringVar(value=cur_theme)
            rb1 = ttk.Radiobutton(win, text='Dark', variable=theme_var, value='dark')
            rb2 = ttk.Radiobutton(win, text='Light', variable=theme_var, value='light')
            rb1.pack(anchor='w', padx=20)
            rb2.pack(anchor='w', padx=20)

            def do_save(apply_now: bool = False):
                new_theme = theme_var.get()
                cur_cfg['theme'] = new_theme
                save_config(cur_cfg)
                if apply_now:
                    # restart the process to apply the theme cleanly
                    try:
                        root.after(100, lambda: os.execv(sys.executable, [sys.executable] + sys.argv))
                    except Exception:
                        messagebox.showinfo('Settings', 'Saved. Please restart the application to apply changes.')
                else:
                    messagebox.showinfo('Settings', 'Saved. Restart the application to apply the new theme.')
                try:
                    win.destroy()
                except Exception:
                    pass

            btn_frame = ttk.Frame(win)
            btn_frame.pack(fill='x', pady=12, padx=12)
            ttk.Button(btn_frame, text='Cancel', command=win.destroy).pack(side='right', padx=4)
            ttk.Button(btn_frame, text='Save', command=lambda: do_save(False)).pack(side='right', padx=4)
            ttk.Button(btn_frame, text='Apply now', command=lambda: do_save(True)).pack(side='right', padx=4)
        except Exception:
            pass

    try:
        # small rounded settings button
        settings_btn = RoundedButton(header, text='⚙', width=40, height=32, radius=10, bg_color=APP_BAR, fg_color=TEXT, hover_color=SETTINGS_ACTIVE)
        settings_btn.set_command(_on_settings)
        settings_btn.pack(side='right', padx=8, pady=8)
    except Exception:
        pass

    url_label = ttk.Label(frm, text='Video URL:')
    url_label.grid(row=0, column=0, sticky='w')
    url_var = tk.StringVar()
    # wider url entry to resemble a search bar
    url_entry = ttk.Entry(frm, textvariable=url_var, width=72)
    url_entry.grid(row=0, column=1, sticky='we')

    paste_btn = RoundedButton(frm, text='Paste', width=64, height=28, radius=8, bg_color=CARD_BG, fg_color=TEXT)
    paste_btn.grid(row=0, column=2, padx=(4, 2))
    clear_btn = RoundedButton(frm, text='Clear', width=64, height=28, radius=8, bg_color=CARD_BG, fg_color=TEXT)
    clear_btn.grid(row=0, column=3, padx=(2, 6))
    fetch_btn = RoundedButton(frm, text='Fetch info', width=110, height=34, radius=10, bg_color=ACCENT, fg_color='white', hover_color=ACCENT_HOVER, disabled_color=ACCENT_DISABLED)
    fetch_btn.grid(row=0, column=4, padx=5)

    title_var = tk.StringVar(value='Title will appear here')
    title_label = ttk.Label(frm, textvariable=title_var, font=('Segoe UI', 11, 'bold'))
    title_label.grid(row=1, column=0, columnspan=5, sticky='w', pady=(10, 0))

    # thumbnail card (rounded)
    thumb_canvas, thumb_card = create_rounded_card(frm, bg_color=CARD_BG, radius=12, padding=8, min_width=180, min_height=180)
    thumb_canvas.grid(row=2, column=0, rowspan=4, sticky='nw', pady=10, padx=(0, 10))
    thumb_label = ttk.Label(thumb_card)
    thumb_label.pack()

    info_frame = ttk.Frame(frm)
    info_frame.grid(row=2, column=1, columnspan=4, sticky='nw')

    filename_var = tk.StringVar(value='Suggested filename will appear here')
    ttk.Label(info_frame, text='Suggested filename:').grid(row=0, column=0, sticky='w')
    filename_entry = ttk.Entry(info_frame, textvariable=filename_var, width=48)
    filename_entry.grid(row=0, column=1, sticky='w')

    # Output directory selection
    output_dir_var = tk.StringVar(value=os.getcwd())
    ttk.Label(info_frame, text='Save to:').grid(row=1, column=0, sticky='w', pady=(8, 0))
    out_label = ttk.Label(info_frame, textvariable=output_dir_var)
    out_label.grid(row=1, column=1, sticky='w', pady=(8, 0))
    browse_btn = RoundedButton(info_frame, text='Browse', width=80, height=28, radius=8, bg_color=CARD_BG, fg_color=TEXT)
    browse_btn.grid(row=1, column=2, sticky='w', padx=(6, 0), pady=(8, 0))

    ttk.Label(info_frame, text='Choose quality:').grid(row=2, column=0, sticky='w', pady=(10, 0))
    quality_var = tk.StringVar()
    quality_combo = ttk.Combobox(info_frame, textvariable=quality_var, state='readonly', width=40)
    quality_combo.grid(row=2, column=1, sticky='w', pady=(10, 0))

    open_thumb_btn = ttk.Button(info_frame, text='Open thumbnail', command=lambda: _open_url_in_browser(thumbnail_url_var.get()))
    open_thumb_btn.grid(row=3, column=1, sticky='w', pady=(5, 0))

    progress = ttk.Progressbar(frm, orient='horizontal', mode='determinate', length=500, style='Blue.Horizontal.TProgressbar')
    progress.grid(row=6, column=0, columnspan=5, pady=(20, 0))

    status_var = tk.StringVar(value='Idle')
    status_label = ttk.Label(frm, textvariable=status_var)
    status_label.grid(row=7, column=0, columnspan=5, sticky='w', pady=(5, 0))

    # Persistent visible credits/footer (editable)
    try:
        footer_credit = f"Author: {AUTHOR_NAME} • Telegram: @{TELEGRAM_CHANNEL}"
        footer_lbl = ttk.Label(frm, text=footer_credit, foreground=MUTED, font=(header_font[0], 8))
        footer_lbl.grid(row=8, column=0, columnspan=5, sticky='w', pady=(4, 8))
    except Exception:
        pass

    download_btn = RoundedButton(frm, text='Download', width=110, height=34, radius=10, bg_color=ACCENT, fg_color='white', hover_color=ACCENT_HOVER, disabled_color=ACCENT_DISABLED)
    download_btn.grid(row=5, column=1, sticky='w', pady=(10, 0))

    # --- Download queue UI (rounded card) ---
    queue_canvas, queue_frame = create_rounded_card(frm, bg_color=CARD_BG, radius=12, padding=8, min_width=220, min_height=260)
    queue_canvas.grid(row=2, column=4, rowspan=4, sticky='ne', padx=(10, 0))

    ttk.Label(queue_frame, text='Download queue:').pack(anchor='w')
    # Use a scrollable frame of per-item widgets so we can show a real progressbar per item
    canvas = tk.Canvas(queue_frame, bg=CARD_BG, highlightthickness=0, height=260)
    vsb = ttk.Scrollbar(queue_frame, orient='vertical', command=canvas.yview)
    canvas.configure(yscrollcommand=vsb.set)
    vsb.pack(side='right', fill='y')
    canvas.pack(side='left', fill='both', expand=True, pady=(6, 6))

    items_container = ttk.Frame(canvas, style='Card.TFrame')
    items_window = canvas.create_window((0, 0), window=items_container, anchor='nw')

    def _on_container_config(e):
        canvas.configure(scrollregion=canvas.bbox('all'))

    def _on_canvas_config(e):
        # keep inner width in sync so widgets wrap nicely
        try:
            canvas.itemconfig(items_window, width=e.width - (vsb.winfo_width() or 0))
        except Exception:
            pass

    items_container.bind('<Configure>', _on_container_config)
    canvas.bind('<Configure>', _on_canvas_config)

    # selection tracking for our custom widgets
    selected_item_id = tk.StringVar(value='')
    # widget cache: id -> {'frame': Frame, 'label': Label, 'progress': Progressbar}
    item_widgets: dict[str, dict] = {}

    def select_item_by_id(iid: str):
        # set selection and update visuals + format combobox
        selected_item_id.set(iid)
        # highlight selected label
        for k, w in item_widgets.items():
            try:
                if k == iid:
                    w['frame'].config(style='Queue.Item.Selected.TFrame')
                    w['label'].config(style='Queue.Item.Selected.TLabel')
                else:
                    w['frame'].config(style='Queue.Item.TFrame')
                    w['label'].config(style='Queue.Item.TLabel')
            except Exception:
                pass

        # populate format combobox for the selected item
        item = next((it for it in download_queue if it.get('id') == iid), None)
        if not item:
            format_combo.config(values=[])
            format_combo.set('')
            apply_format_btn.config(state='disabled')
            return
        afmts = item.get('available_formats') or []
        if not afmts:
            format_combo.config(values=[])
            format_combo.set('')
            apply_format_btn.config(state='disabled')
            return
        labels = [lbl for (_fid, lbl) in afmts]
        format_combo.config(values=labels)
        # try to set current selection based on item's format id
        cur_fmt = item.get('format')
        sel_label = ''
        for fid, lbl in afmts:
            if fid == cur_fmt:
                sel_label = lbl
                break
        if not sel_label and labels:
            sel_label = labels[0]
        format_combo.set(sel_label)
        apply_format_btn.config(state='normal')

    def remove_item_by_id(iid: str):
        # remove the item with given id from the queue and update UI
        if not iid:
            return
        found = False
        for idx, it in enumerate(download_queue):
            if it.get('id') == iid:
                download_queue.pop(idx)
                found = True
                break
        # cleanup widget if present
        w = item_widgets.pop(iid, None)
        if w:
            try:
                # rows are canvas-wrapped; remove the canvas to clear the whole row
                if 'canvas' in w and w['canvas']:
                    w['canvas'].destroy()
                else:
                    w['frame'].destroy()
            except Exception:
                pass
        if found:
            # clear selection if it was the selected one
            if selected_item_id.get() == iid:
                selected_item_id.set('')
            root.after(0, update_queue_display)

    def open_format_editor(iid: str):
        """Open a small dialog to pick available formats for the given queue item."""
        item = next((it for it in download_queue if it.get('id') == iid), None)
        if not item:
            messagebox.showwarning('Format', 'Item not found')
            return
        afmts = item.get('available_formats') or []
        if not afmts:
            messagebox.showinfo('Formats', 'No format information available for this item yet. Try fetching metadata first.')
            return

        win = tk.Toplevel(root)
        win.title('Choose format')
        win.transient(root)
        win.grab_set()
        ttk.Label(win, text=f"Formats for: {item.get('title')}").pack(anchor='w', padx=12, pady=(12, 6))
        fmt_var_local = tk.StringVar()
        labels = [lbl for (_fid, lbl) in afmts]
        combo = ttk.Combobox(win, textvariable=fmt_var_local, values=labels, state='readonly', width=60)
        combo.pack(fill='x', padx=12)
        # preselect current format if present
        cur_fmt = item.get('format')
        sel_label = ''
        for fid, lbl in afmts:
            if fid == cur_fmt:
                sel_label = lbl
                break
        if not sel_label and labels:
            sel_label = labels[0]
        combo.set(sel_label)

        def _do_apply():
            chosen_label = fmt_var_local.get() or combo.get()
            chosen_fid = None
            for fid, lbl in afmts:
                if lbl == chosen_label:
                    chosen_fid = fid
                    break
            if not chosen_fid:
                messagebox.showwarning('Format', 'Selected format is not valid')
                return
            item['format'] = chosen_fid
            root.after(0, update_queue_display)
            try:
                win.destroy()
            except Exception:
                pass

        btn_frame = ttk.Frame(win)
        btn_frame.pack(fill='x', pady=12, padx=12)
        ttk.Button(btn_frame, text='Cancel', command=win.destroy).pack(side='right', padx=4)
        ttk.Button(btn_frame, text='Apply', command=_do_apply).pack(side='right', padx=4)

    qbtn_frame = ttk.Frame(queue_frame)
    qbtn_frame.pack(fill='x')
    add_queue_btn = RoundedButton(qbtn_frame, text='Add to queue', width=110, height=32, radius=8, bg_color=ACCENT, fg_color='white', hover_color=ACCENT_HOVER)
    remove_queue_btn = RoundedButton(qbtn_frame, text='Remove selected', width=120, height=32, radius=8, bg_color=CARD_BG, fg_color=TEXT)
    start_queue_btn = RoundedButton(qbtn_frame, text='Start queue', width=110, height=32, radius=8, bg_color=ACCENT, fg_color='white', hover_color=ACCENT_HOVER)
    add_queue_btn.pack(side='left', padx=2)
    remove_queue_btn.pack(side='left', padx=2)
    start_queue_btn.pack(side='right', padx=2)

    # Per-item format selector UI
    fmt_frame = ttk.Frame(queue_frame)
    fmt_frame.pack(fill='x', pady=(6, 0))
    ttk.Label(fmt_frame, text='Selected item format:').pack(anchor='w')
    format_var = tk.StringVar()
    format_combo = ttk.Combobox(fmt_frame, textvariable=format_var, state='readonly', width=36)
    format_combo.pack(side='left', padx=(0, 6))
    apply_format_btn = RoundedButton(fmt_frame, text='Apply format', width=110, height=30, radius=8, bg_color=ACCENT, fg_color='white', hover_color=ACCENT_HOVER)
    apply_format_btn.pack(side='left')

    # internal queue data (load persisted queue if present)
    download_queue: list[dict] = load_queue_from_disk() or []
    queue_worker_running = False

    def update_queue_display():
        # Ensure widgets exist for each queue item and update their content
        for i, item in enumerate(download_queue):
            status = item.get('status', 'waiting')
            title = item.get('title') or item.get('url')
            iid = item.get('id')
            if not iid:
                iid = str(id(item))
                item['id'] = iid

            w = item_widgets.get(iid)
            if not w:
                # create widget row: rounded canvas with inner frame -> label + progressbar
                row_canvas, row_fr = create_rounded_card(items_container, bg_color=CARD_BG, radius=8, padding=6, min_height=44)
                lbl = ttk.Label(row_fr, text=f"{i+1}. {title} [{status}]", wraplength=220, style='Queue.Item.TLabel')
                lbl.grid(row=0, column=0, sticky='w')
                pbar = ttk.Progressbar(row_fr, orient='horizontal', mode='determinate', length=120, style='Blue.Horizontal.TProgressbar')
                pbar.grid(row=0, column=1, sticky='e', padx=(8, 0))
                # small remove button
                remove_btn = RoundedButton(row_fr, text='✖', width=36, height=28, radius=6, bg_color=CARD_BG, fg_color=TEXT)
                remove_btn.grid(row=0, column=2, sticky='e', padx=(8, 0))
                # edit-format button (quick access to choose format for this item)
                edit_btn = RoundedButton(row_fr, text='Format', width=72, height=28, radius=6, bg_color=CARD_BG, fg_color=TEXT)
                edit_btn.grid(row=0, column=3, sticky='e', padx=(6, 0))

                # bind click to select this item (bind to both canvas and label)
                def _make_select(iid_local):
                    return lambda e: select_item_by_id(iid_local)

                row_canvas.bind('<Button-1>', _make_select(iid))
                lbl.bind('<Button-1>', _make_select(iid))

                row_canvas.pack(fill='x', pady=4, padx=4)
                item_widgets[iid] = {'canvas': row_canvas, 'frame': row_fr, 'label': lbl, 'progress': pbar, 'remove_btn': remove_btn, 'edit_btn': edit_btn}
                # bind remove action
                def _make_remove(iid_local):
                    return lambda: remove_item_by_id(iid_local)

                remove_btn.config(command=_make_remove(iid))
                # bind edit-format action
                def _make_edit(iid_local):
                    return lambda: open_format_editor(iid_local)

                edit_btn.config(command=_make_edit(iid))
                w = item_widgets[iid]

            # update label and progress
            try:
                w['label'].config(text=f"{i+1}. {title} [{status}]")
                pct = int(item.get('progress') or 0)
                w['progress'].config(value=pct)
            except Exception:
                pass

        # remove widgets for items that no longer exist
        existing_ids = {it.get('id') for it in download_queue}
        for wk in list(item_widgets.keys()):
            if wk not in existing_ids:
                try:
                    item_widgets[wk]['frame'].destroy()
                except Exception:
                    pass
                item_widgets.pop(wk, None)

    def add_to_queue():
        url = url_var.get().strip()
        if not url:
            messagebox.showwarning('No URL', 'Enter a URL to add to the queue')
            return
        # use selected quality if available, else best
        sel = quality_combo.get() if quality_combo else ''
        format_id = quality_label_to_id.get(sel) if sel else 'best'
        # assign unique id for the item
        item_id = str(len(download_queue)) + '_' + str(abs(hash(url)))
        # initial placeholder item; we'll resolve metadata in background
        item = {
            'id': item_id,
            'url': url,
            'format': format_id or 'best',
            'status': 'resolving',
            'title': 'Resolving...',
            'progress': 0,
            'progress_text': '',
            'thumbnail': None,
            'available_formats': [],
            }
        download_queue.append(item)
        save_queue_to_disk(download_queue)
        update_queue_display()

        # resolve metadata in background so UI stays responsive
        def _resolve_metadata(it_id: str, video_url: str):
            try:
                with yt_dlp.YoutubeDL({}) as ydl:
                    info = ydl.extract_info(video_url, download=False)
            except Exception as e:
                logging.exception('Failed to resolve metadata for %s', video_url)
                # mark as unresolved but keep URL as title
                for it in download_queue:
                    if it.get('id') == it_id:
                        it['status'] = 'waiting'
                        it['title'] = video_url
                        it['available_formats'] = []
                        break
                root.after(0, update_queue_display)
                return

            title = info.get('title') or video_url
            thumbnail = info.get('thumbnail')
            formats_raw = info.get('formats') or []
            # create a simple list of (format_id, label)
            afmts = []
            for f in formats_raw:
                if not isinstance(f, dict):
                    continue
                fid = f.get('format_id')
                width = f.get('width') or 0
                height = f.get('height') or 0
                ext = f.get('ext') or ''
                size = f.get('filesize') or f.get('filesize_approx') or 0
                label = f"{height}p ({width}x{height}) - {ext} - {human_readable_size(size) if size else 'unknown'}"
                if fid:
                    afmts.append((fid, label))

            # update the queue item
            for it in download_queue:
                if it.get('id') == it_id:
                    it['status'] = 'waiting'
                    it['title'] = title
                    it['thumbnail'] = thumbnail
                    it['available_formats'] = afmts
                    # if current selected format was 'best' but formats exist, keep 'best' else keep existing
                    break
            # persist the updated metadata
            save_queue_to_disk(download_queue)
            root.after(0, update_queue_display)

        threading.Thread(target=_resolve_metadata, args=(item_id, url), daemon=True).start()

    def remove_selected_from_queue():
        iid = selected_item_id.get()
        if not iid:
            messagebox.showinfo('Remove', 'No item selected. Click an item to select it.')
            return
        # find item by id and remove
        for idx, it in enumerate(download_queue):
            if it.get('id') == iid:
                download_queue.pop(idx)
                break
        # clear selection and update UI
        selected_item_id.set('')
        update_queue_display()

    def _queue_progress_cb_factory(item_id):
        def _cb(d: dict):
            st = d.get('status')
            # find item index by id
            idx = next((i for i, it in enumerate(download_queue) if it.get('id') == item_id), None)
            if idx is None:
                return
            if st == 'downloading':
                downloaded = d.get('downloaded_bytes') or 0
                total = d.get('total_bytes') or d.get('total_bytes_estimate') or 0
                percent = int(downloaded / total * 100) if total else 0
                root.after(0, lambda: progress.config(value=percent))
                root.after(0, lambda: status_var.set(f"Downloading... {percent}%"))
                download_queue[idx]['status'] = f'downloading'
                download_queue[idx]['progress'] = percent
                download_queue[idx]['progress_text'] = f"{percent}%"
                root.after(0, update_queue_display)
            elif st == 'finished':
                download_queue[idx]['status'] = 'finished'
                download_queue[idx]['progress'] = 100
                download_queue[idx]['progress_text'] = '100%'
                root.after(0, update_queue_display)
            elif st == 'error':
                download_queue[idx]['status'] = 'error'
                download_queue[idx]['progress_text'] = 'error'
                root.after(0, update_queue_display)
        return _cb

    def queue_worker():
        nonlocal queue_worker_running
        queue_worker_running = True
        start_queue_btn.config(state='disabled')
        add_queue_btn.config(state='disabled')
        remove_queue_btn.config(state='disabled')
        try:
            for idx, item in enumerate(download_queue):
                if item.get('status') == 'finished':
                    continue
                url = item.get('url')
                fmt = item.get('format') or 'best'

                # Validate and coerce URL to a non-empty string to satisfy type expectations
                if not isinstance(url, str) or not url:
                    download_queue[idx]['status'] = 'error'
                    download_queue[idx]['progress_text'] = 'error: missing url'
                    root.after(0, update_queue_display)
                    # skip this item
                    continue

                download_queue[idx]['status'] = 'starting'
                root.after(0, update_queue_display)

                # build outtmpl: use output dir and title template
                out_dir = output_dir_var.get() or os.getcwd()
                outtmpl = os.path.join(out_dir, '%(title)s.%(ext)s')

                # capture validated URL in the worker to ensure correct typing
                def worker_download(item_id=item.get('id'), video_url=url):
                    try:
                        download_video_with_callback(video_url, fmt, _queue_progress_cb_factory(item_id), outtmpl=outtmpl)
                    except Exception as e:
                        logging.exception('Queue item download failed')
                        # mark error
                        i = next((ii for ii, it in enumerate(download_queue) if it.get('id') == item_id), None)
                        if i is not None:
                            download_queue[i]['status'] = 'error'
                            download_queue[i]['progress_text'] = 'error'
                            root.after(0, update_queue_display)

                # perform download synchronously in this worker thread
                worker_download()
        finally:
            queue_worker_running = False
            root.after(0, lambda: start_queue_btn.config(state='normal'))
            root.after(0, lambda: add_queue_btn.config(state='normal'))
            root.after(0, lambda: remove_queue_btn.config(state='normal'))
            root.after(0, lambda: status_var.set('Idle'))

    def start_queue():
        if queue_worker_running:
            messagebox.showinfo('Queue', 'Queue is already running')
            return
        if not download_queue:
            messagebox.showinfo('Queue', 'Queue is empty')
            return
        threading.Thread(target=queue_worker, daemon=True).start()

    add_queue_btn.config(command=add_to_queue)
    remove_queue_btn.config(command=remove_selected_from_queue)
    start_queue_btn.config(command=start_queue)
    thumbnail_url_var = tk.StringVar(value='')

    image_cache: dict[str, Any] = {'photo': None}
    # mapping from displayed label -> format_id populated on fetch
    quality_label_to_id: dict[str, str] = {}

    # initialize format selector disabled until an item is selected
    format_combo.config(values=[]) 
    format_combo.set('')
    apply_format_btn.config(state='disabled')

    def apply_selected_format():
        iid = selected_item_id.get()
        if not iid:
            messagebox.showinfo('Format', 'No item selected. Click an item to select it.')
            return
        item = next((it for it in download_queue if it.get('id') == iid), None)
        if not item:
            return
        chosen_label = format_var.get()
        afmts = item.get('available_formats') or []
        chosen_fid = None
        for fid, lbl in afmts:
            if lbl == chosen_label:
                chosen_fid = fid
                break
        if not chosen_fid:
            messagebox.showwarning('Format', 'Selected format is not available for this item')
            return
        item['format'] = chosen_fid
        # update display so user sees the change
        update_queue_display()
        messagebox.showinfo('Format', f'Format applied for "{item.get("title")}"')

    apply_format_btn.config(command=apply_selected_format)

    def set_thumbnail_from_url(url: str):
        if not url:
            thumb_label.config(image='')
            return
        if not PIL_AVAILABLE:
            thumb_label.config(text='Pillow not installed; click "Open thumbnail" to view in browser')
            return

        try:
            # import here to ensure Image and ImageTk are bound for static analysis
            from PIL import Image, ImageTk
            with urllib.request.urlopen(url, timeout=10) as resp:
                data = resp.read()
            img = Image.open(io.BytesIO(data))
            img.thumbnail((320, 320))
            photo = ImageTk.PhotoImage(img)
            image_cache['photo'] = photo
            thumb_label.config(image=photo)
        except Exception:
            thumb_label.config(text='Failed to load thumbnail')

    # context menu for entry widgets (cut/copy/paste/select all)
    def _make_context_menu(widget):
        menu = tk.Menu(root, tearoff=0)
        menu.add_command(label='Cut', command=lambda: widget.event_generate('<<Cut>>'))
        menu.add_command(label='Copy', command=lambda: widget.event_generate('<<Copy>>'))
        menu.add_command(label='Paste', command=lambda: widget.event_generate('<<Paste>>'))
        menu.add_separator()
        menu.add_command(label='Select All', command=lambda: widget.select_range(0, 'end'))

        def show_menu(event):
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()

        widget.bind('<Button-3>', show_menu)

    _make_context_menu(url_entry)
    _make_context_menu(filename_entry)

    # Paste/Clear button behavior and browse
    def do_paste():
        try:
            txt = root.clipboard_get()
            url_var.set(txt)
        except Exception:
            pass

    def do_clear():
        url_var.set('')

    def do_browse():
        path = filedialog.askdirectory(initialdir=output_dir_var.get() or os.getcwd())
        if path:
            output_dir_var.set(path)

    paste_btn.config(command=do_paste)
    clear_btn.config(command=do_clear)
    browse_btn.config(command=do_browse)

    def on_fetch():
        url = url_var.get().strip()
        if not url:
            messagebox.showwarning('Input required', 'Please enter a video URL')
            return

        fetch_btn.config(state='disabled')
        status_var.set('Fetching info...')

        def worker():
            try:
                with yt_dlp.YoutubeDL({}) as ydl:
                    info = ydl.extract_info(url, download=False)
            except Exception as e:
                log_error(f"Failed to fetch info for {url}: {e}", e)
                root.after(0, lambda: messagebox.showerror('Error', f'Failed to fetch info: {e}'))
                root.after(0, lambda: fetch_btn.config(state='normal'))
                root.after(0, lambda: status_var.set('Idle'))
                return

            title = info.get('title') or 'Unknown title'
            thumbnail = info.get('thumbnail')
            formats_raw = info.get('formats') or []

            # prepare qualities using existing helper
            qualities = []
            for f in formats_raw:
                if not isinstance(f, dict):
                    # skip malformed or unexpected entries
                    continue
                vcodec = f.get('vcodec')
                acodec = f.get('acodec')
                if vcodec == 'none' or acodec == 'none':
                    continue
                width = f.get('width') or 0
                height = f.get('height') or 0
                ext = f.get('ext', 'mp4')
                size = f.get('filesize') or f.get('filesize_approx') or 0
                format_id = f.get('format_id')
                if not format_id:
                    continue
                label = f"{height}p ({width}x{height}) - {ext} - {human_readable_size(size) if size else 'unknown'}"
                qualities.append((format_id, label))

            # dedupe by label keeping first
            seen = set()
            unique = []
            for fid, lbl in qualities:
                if lbl in seen:
                    continue
                seen.add(lbl)
                unique.append((fid, lbl))

            suggested = unique[0][0] if unique else info.get('requested_formats', [{}])[0].get('format_id')

            suggested_ext = 'mp4'
            suggested_filename = f"{title}.{suggested_ext}"

            root.after(0, lambda: title_var.set(title))
            # set suggested filename into editable entry
            root.after(0, lambda: filename_var.set(suggested_filename))
            # populate combobox and mapping
            labels = [u[1] for u in unique]
            def _populate():
                quality_combo.config(values=labels)
                if labels:
                    quality_combo.set(labels[0])
                    download_btn.config(state='normal')
                else:
                    download_btn.config(state='disabled')
                # update mapping
                quality_label_to_id.clear()
                for fid, lbl in unique:
                    quality_label_to_id[lbl] = fid

            root.after(0, _populate)
            root.after(0, lambda: thumbnail_url_var.set(thumbnail or ''))
            root.after(0, lambda: set_thumbnail_from_url(thumbnail or ''))
            root.after(0, lambda: fetch_btn.config(state='normal'))
            root.after(0, lambda: status_var.set('Info fetched'))

        threading.Thread(target=worker, daemon=True).start()

    def on_download():
        url = url_var.get().strip()
        sel = quality_combo.get()
        if not url or not sel:
            messagebox.showwarning('Missing', 'Provide URL and select a quality')
            return

        # look up format id from the mapping created during fetch
        format_id = quality_label_to_id.get(sel)
        if not format_id:
            log_error(f"Could not determine format id for selected label: {sel} (url={url})")
            messagebox.showerror('Error', 'Could not determine format id for the selected quality. Please fetch info again and try.')
            download_btn.config(state='normal')
            return

        progress['value'] = 0
        status_var.set('Starting download...')
        download_btn.config(state='disabled')

        def progress_cb(d: dict):
            st = d.get('status')
            if st == 'downloading':
                downloaded = d.get('downloaded_bytes') or 0
                total = d.get('total_bytes') or d.get('total_bytes_estimate') or 0
                percent = int(downloaded / total * 100) if total else 0
                root.after(0, lambda: progress.config(value=percent))
                root.after(0, lambda: status_var.set(f"Downloading... {percent}%"))
            elif st == 'finished':
                root.after(0, lambda: progress.config(value=100))
                root.after(0, lambda: status_var.set('Download finished'))
                root.after(0, lambda: download_btn.config(state='normal'))
            elif st == 'error':
                root.after(0, lambda: messagebox.showerror('Error', d.get('error')))
                root.after(0, lambda: status_var.set('Error'))
                root.after(0, lambda: download_btn.config(state='normal'))

        def worker_download():
            # build outtmpl from chosen filename and output dir
            filename = filename_var.get().strip() or '%(title)s'
            # sanitize user-supplied filename to avoid filesystem errors
            safe_fname = sanitize_filename(filename)
            if not safe_fname:
                # fallback to yt-dlp templated title
                outtmpl = os.path.join(output_dir_var.get() or os.getcwd(), '%(title)s.%(ext)s')
            else:
                out_dir = output_dir_var.get() or os.getcwd()
                outtmpl = os.path.join(out_dir, safe_fname + '.%(ext)s')
            download_video_with_callback(url, format_id, progress_cb, outtmpl=outtmpl)

        threading.Thread(target=worker_download, daemon=True).start()

    fetch_btn.config(command=on_fetch)
    download_btn.config(command=on_download)

    root.mainloop()


def run_cli(argv: list[str] | None = None) -> int:
    """Simple CLI wrapper to allow headless usage.

    Supported actions:
    - --list-formats: print available formats for a URL
    - --download (default if --url provided): download the URL with optional --format and --output

    Returns exit code (0 on success, non-zero on error).
    """
    parser = argparse.ArgumentParser(prog="youtube.py", description="Headless downloader using yt-dlp")
    parser.add_argument('-u', '--url', help='Video URL to operate on')
    parser.add_argument('-l', '--list-formats', action='store_true', help='List available formats and exit')
    parser.add_argument('-f', '--format', help='Format id to download (e.g. best, 137+140)')
    parser.add_argument('-o', '--output', help='Output template or directory (if directory, filename will be templated)')
    parser.add_argument('--no-gui', action='store_true', help='Do not start GUI (for clarity when __main__ is used)')

    args = parser.parse_args(argv)

    if not args.url:
        parser.print_help()
        return 2

    url = args.url
    # If the user only wants to list formats
    if args.list_formats:
        try:
            with yt_dlp.YoutubeDL({}) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception as e:
            logging.exception("Error fetching info for CLI list-formats")
            return 1

        formats = info.get('formats') or []
        # Print minimal table: format_id, ext, resolution, filesize
        for f in formats:
            if not isinstance(f, dict):
                continue
            fid = f.get('format_id')
            ext = f.get('ext')
            width = f.get('width') or 0
            height = f.get('height') or 0
            size = f.get('filesize') or f.get('filesize_approx') or 0
            size_str = human_readable_size(size) if size else 'unknown'
            vcodec = f.get('vcodec')
            acodec = f.get('acodec')
            print(f"{fid}\t{ext}\t{width}x{height}\t{size_str}\tvcodec={vcodec}\tacodec={acodec}")
        return 0

    # Otherwise proceed to download
    fmt = args.format or 'best'
    outtmpl = args.output or '%(title)s.%(ext)s'
    # If output is a directory, join template
    if args.output and os.path.isdir(args.output):
        outtmpl = os.path.join(args.output, '%(title)s.%(ext)s')

    try:
        logging.info("Downloading %s format=%s -> %s", url, fmt, outtmpl)
        print(f"Downloading {url} format={fmt} -> {outtmpl}")
        download_video(url, fmt, outtmpl=outtmpl)
        return 0
    except Exception as e:
        logging.exception("Download failed for CLI")
        print(f"Download failed: {e}")
        log_error(f"CLI download failed for {url}: {e}", e)
        return 1


if __name__ == "__main__":
    # If any CLI-like args are provided, run in CLI mode; otherwise start GUI
    # This keeps backwards compatibility: calling `python youtube.py` starts the GUI.
    # If user passes -u/--url we interpret as CLI request.
    if len(sys.argv) > 1 and ('-u' in sys.argv or '--url' in sys.argv or '-l' in sys.argv or '--list-formats' in sys.argv):
        exit_code = run_cli(sys.argv[1:])
        sys.exit(exit_code)
    else:
        run_gui()