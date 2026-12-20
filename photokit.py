"""PhotoKit - offline photo & document toolkit for Windows (also runs on Mac/Linux).
Passport photos, background removal, ID-card crop, print sheets, resize/compress, PDF tools.
"""
import io, os, sys, threading, traceback
from PIL import Image, ImageOps, ImageDraw

DPI = 300

def app_dir():
    return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
MODELS = os.path.join(app_dir(), "models")   # bundled AI models live here in the installed app
A4_MM = (210, 297)
SHEETS = {"A4": (210, 297), "4x6 inch": (101.6, 152.4), "5x7 inch": (127, 177.8)}
PRESETS = {
    "India passport / visa (35x45 mm)": (35, 45),
    "India stamp (25x35 mm)": (25, 35),
    "Photo 30x40 mm": (30, 40),
    "USA / India OCI (51x51 mm)": (50.8, 50.8),
    "UK / EU / Schengen (35x45 mm)": (35, 45),
    "China visa (33x48 mm)": (33, 48),
    "Custom": None,
}
CARD_MM = (85.6, 54.0)

def mm_px(mm, dpi=DPI):
    return int(round(mm / 25.4 * dpi))

# ---------------------------------------------------------------- core
def load(path):
    img = Image.open(path)
    img = ImageOps.exif_transpose(img)
    return img.convert("RGBA") if img.mode in ("RGBA", "LA", "P") else img.convert("RGB")

def flatten(img, color=(255, 255, 255)):
    if img.mode == "RGBA":
        bg = Image.new("RGB", img.size, color)
        bg.paste(img, mask=img.split()[3])
        return bg
    return img.convert("RGB")

def cover_crop(img, w, h, zoom=1.0, ox=0.0, oy=0.0):
    """Crop img to aspect w:h, zoom>=1, ox/oy in -1..1 pan. Resize to w x h."""
    iw, ih = img.size
    target = w / h
    if iw / ih > target:
        ch = ih; cw = ch * target
    else:
        cw = iw; ch = cw / target
    cw /= zoom; ch /= zoom
    cx = iw / 2 + ox * (iw - cw) / 2
    cy = ih / 2 + oy * (ih - ch) / 2
    cx = min(max(cx, cw / 2), iw - cw / 2)
    cy = min(max(cy, ch / 2), ih - ch / 2)
    box = tuple(int(round(v)) for v in (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2))
    return img.crop(box).resize((w, h), Image.LANCZOS)

def remove_bg(img):
    if os.path.isdir(MODELS):
        os.environ["U2NET_HOME"] = MODELS     # use the bundled model, never download
    try:
        from rembg import remove
    except ImportError:
        raise RuntimeError("Background removal needs the 'rembg' package.\nRun:  pip install rembg onnxruntime")
    return remove(img.convert("RGB")).convert("RGBA")

def make_sheet(tile, sheet_mm, count=None, gap_mm=2, margin_mm=5, cut_lines=True, landscape=False):
    sw, sh = sheet_mm
    if landscape: sw, sh = sh, sw
    W, H = mm_px(sw), mm_px(sh)
    gap, mar = mm_px(gap_mm), mm_px(margin_mm)
    tw, th = tile.size
    cols = max(0, (W - 2 * mar + gap) // (tw + gap))
    rows = max(0, (H - 2 * mar + gap) // (th + gap))
    if cols == 0 or rows == 0:
        raise ValueError("Photo is larger than the sheet.")
    n = cols * rows if not count else min(count, cols * rows)
    sheet = Image.new("RGB", (W, H), "white")
    gw, gh = cols * tw + (cols - 1) * gap, rows * th + (rows - 1) * gap
    x0, y0 = (W - gw) // 2, mar
    d = ImageDraw.Draw(sheet)
    for i in range(n):
        r, c = divmod(i, cols)
        x, y = x0 + c * (tw + gap), y0 + r * (th + gap)
        sheet.paste(tile, (x, y))
        if cut_lines:
            d.rectangle([x, y, x + tw - 1, y + th - 1], outline=(170, 170, 170))
    return sheet, n

def save_jpg_target(img, path, target_kb=None, quality=92):
    """Save as JPEG; if target_kb set, search quality then downscale until under target."""
    img = flatten(img)
    def enc(im, q):
        b = io.BytesIO(); im.save(b, "JPEG", quality=q, optimize=True, dpi=(DPI, DPI)); return b.getvalue()
    if not target_kb:
        data = enc(img, quality)
    else:
        limit = target_kb * 1024
        cur = img
        while True:
            lo, hi, best = 10, 95, None
            while lo <= hi:
                mid = (lo + hi) // 2
                d = enc(cur, mid)
                if len(d) <= limit: best, lo = d, mid + 1
                else: hi = mid - 1
            if best or min(cur.size) < 64: data = best or enc(cur, 10); break
            cur = cur.resize((int(cur.width * .9), int(cur.height * .9)), Image.LANCZOS)
    with open(path, "wb") as f: f.write(data)
    return len(data)

def images_to_pdf(paths, out):
    ims = [flatten(load(p)) for p in paths]
    ims[0].save(out, "PDF", resolution=DPI, save_all=True, append_images=ims[1:])

def parse_ranges(text, n):
    pages = []
    for part in text.replace(" ", "").split(","):
        if not part: continue
        if "-" in part:
            a, b = part.split("-"); a, b = int(a), int(b)
            pages += list(range(a, b + 1))
        else:
            pages.append(int(part))
    bad = [p for p in pages if p < 1 or p > n]
    if bad: raise ValueError(f"Page out of range (1-{n}): {bad[0]}")
    return [p - 1 for p in pages]

def pdf_merge(paths, out):
    from pypdf import PdfWriter
    w = PdfWriter()
    for p in paths: w.append(p)
    with open(out, "wb") as f: w.write(f)

def pdf_extract(path, ranges, out, password=None):
    from pypdf import PdfReader, PdfWriter
    r = PdfReader(path)
    if r.is_encrypted: r.decrypt(password or "")
    w = PdfWriter()
    for i in parse_ranges(ranges, len(r.pages)): w.add_page(r.pages[i])
    with open(out, "wb") as f: w.write(f)

def pdf_unlock(path, password, out):
    from pypdf import PdfReader, PdfWriter
    r = PdfReader(path)
    if r.is_encrypted and not r.decrypt(password):
        raise ValueError("Wrong password.")
    w = PdfWriter()
    for p in r.pages: w.add_page(p)
    with open(out, "wb") as f: w.write(f)

def pdf_lock(path, password, out):
    from pypdf import PdfReader, PdfWriter
    r = PdfReader(path); w = PdfWriter()
    for p in r.pages: w.add_page(p)
    w.encrypt(password)
    with open(out, "wb") as f: w.write(f)

def pdf_to_images(path, folder, dpi=150):
    try:
        import fitz
    except ImportError:
        raise RuntimeError("PDF to image needs PyMuPDF.\nRun:  pip install pymupdf")
    doc = fitz.open(path); base = os.path.splitext(os.path.basename(path))[0]
    for i, pg in enumerate(doc, 1):
        pg.get_pixmap(dpi=dpi).save(os.path.join(folder, f"{base}_p{i}.png"))
    return len(doc)

def pdf_compress(path, out, dpi=110, quality=60):
    """Rasterise pages to JPEG and rebuild (loses text layer). Needs PyMuPDF."""
    try:
        import fitz
    except ImportError:
        raise RuntimeError("Needs PyMuPDF.\nRun:  pip install pymupdf")
    doc = fitz.open(path); ims = []
    for pg in doc:
        pm = pg.get_pixmap(dpi=dpi)
        im = Image.frombytes("RGB", (pm.width, pm.height), pm.samples)
        b = io.BytesIO(); im.save(b, "JPEG", quality=quality); b.seek(0); ims.append(Image.open(b).convert("RGB"))
    ims[0].save(out, "PDF", resolution=dpi, save_all=True, append_images=ims[1:])


# ---------------------------------------------------------------- extra core
def _cv():
    try:
        import cv2, numpy as np
        return cv2, np
    except ImportError:
        return None, None

def save_image(img, path, fmt="JPG", target_kb=None):
    """Save as JPG/PNG/WEBP; with target_kb, lowers quality / size until under limit."""
    fmt = fmt.upper()
    if fmt == "JPG":
        return save_jpg_target(img, path, target_kb)
    def enc(im):
        b = io.BytesIO()
        if fmt == "PNG": im.save(b, "PNG", optimize=True)
        else: im.save(b, "WEBP", quality=im.info.get("_q", 90))
        return b.getvalue()
    cur = img if fmt == "PNG" else flatten(img)
    limit = target_kb * 1024 if target_kb else None
    if fmt == "WEBP" and limit:
        lo, hi, best = 5, 95, None
        while lo <= hi:
            mid = (lo + hi) // 2; b = io.BytesIO(); cur.save(b, "WEBP", quality=mid)
            if b.tell() <= limit: best, lo = b.getvalue(), mid + 1
            else: hi = mid - 1
        data = best or enc(cur)
    else:
        data = enc(cur)
        while limit and len(data) > limit and min(cur.size) > 64:
            cur = cur.resize((int(cur.width * .9), int(cur.height * .9)), Image.LANCZOS); data = enc(cur)
    with open(path, "wb") as f: f.write(data)
    return len(data)

def enhance_face(img, denoise=0.4, smooth=0.3, light=0.3, sharpen=0.5, upscale=1):
    """Classic portrait clean-up: denoise, gentle skin smoothing, lighting, detail sharpening."""
    from PIL import ImageFilter
    im = flatten(img)
    if upscale > 1: im = im.resize((im.width * upscale, im.height * upscale), Image.LANCZOS)
    cv2, np = _cv()
    if cv2 is not None:
        a = np.array(im)
        if denoise > 0:
            h = float(denoise * 8)
            a = cv2.fastNlMeansDenoisingColored(a, None, h, h, 7, 21)
        if smooth > 0:
            b = cv2.bilateralFilter(a, 9, 25 + smooth * 60, 7)
            a = cv2.addWeighted(a, 1 - smooth * .6, b, smooth * .6, 0)
        if light > 0:
            lab = cv2.cvtColor(a, cv2.COLOR_RGB2LAB)
            l, A, B = cv2.split(lab)
            l2 = cv2.createCLAHE(clipLimit=1 + light * 2.5, tileGridSize=(8, 8)).apply(l)
            a = cv2.cvtColor(cv2.merge([cv2.addWeighted(l, 1 - light, l2, light, 0), A, B]), cv2.COLOR_LAB2RGB)
        im = Image.fromarray(a)
    else:
        if denoise > 0: im = im.filter(ImageFilter.MedianFilter(3))
        if smooth > 0: im = Image.blend(im, im.filter(ImageFilter.GaussianBlur(1.5)), smooth * .4)
        if light > 0: im = Image.blend(im, ImageOps.autocontrast(im, cutoff=1), light)
    if sharpen > 0:
        im = im.filter(ImageFilter.UnsharpMask(radius=2, percent=int(sharpen * 180), threshold=2))
    return im


_AI = {"restorer": None, "key": None}
GFPGAN_URL = "https://github.com/TencentARC/GFPGAN/releases/download/v1.3.0/GFPGANv1.4.pth"

def _gfpgan_path():
    bundled = os.path.join(MODELS, "GFPGANv1.4.pth")
    if os.path.exists(bundled): return bundled
    d = os.path.join(os.path.expanduser("~"), ".photokit"); os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "GFPGANv1.4.pth")
    if not os.path.exists(p) or os.path.getsize(p) < 100_000_000:
        import urllib.request
        urllib.request.urlretrieve(GFPGAN_URL, p + ".part"); os.replace(p + ".part", p)
    return p

def enhance_face_ai(img, upscale=2, strength=0.7):
    """Neural face restoration with GFPGAN v1.4 (runs locally, CPU or GPU).
    Needs:  pip install torch torchvision gfpgan   (model ~350 MB downloads on first use)."""
    try:
        import sys, types, numpy as np
        try:
            import torchvision.transforms.functional_tensor  # noqa  (removed in newer torchvision)
        except ImportError:
            from torchvision.transforms import functional as F
            m = types.ModuleType("torchvision.transforms.functional_tensor"); m.rgb_to_grayscale = F.rgb_to_grayscale
            sys.modules["torchvision.transforms.functional_tensor"] = m
        from gfpgan import GFPGANer
    except ImportError:
        raise RuntimeError("AI mode needs PyTorch + GFPGAN.\nRun:  pip install torch torchvision gfpgan\n(about 1 GB). The normal Enhance mode works without it.")
    if _AI["restorer"] is None or _AI["key"] != upscale:
        mp = _gfpgan_path()
        base = MODELS if os.path.isdir(os.path.join(MODELS, "gfpgan", "weights")) else os.path.dirname(mp)
        old = os.getcwd(); os.chdir(base)       # face-detector weights are looked up in ./gfpgan/weights
        try:
            _AI["restorer"] = GFPGANer(model_path=mp, upscale=upscale, arch="clean", channel_multiplier=2, bg_upsampler=None)
        finally:
            os.chdir(old)
        _AI["key"] = upscale
    bgr = np.array(flatten(img))[:, :, ::-1].copy()
    faces, _, out = _AI["restorer"].enhance(bgr, has_aligned=False, only_center_face=False, paste_back=True, weight=strength)
    if not faces:
        raise RuntimeError("No face found in this photo. Use a clear, front-facing portrait.")
    return Image.fromarray(out[:, :, ::-1])

def prepare_signature(img, size=None, thresh=200, pad=4):
    """White paper -> transparent, crop to the ink, optionally fit into size=(w,h) px."""
    g = flatten(img).convert("L")
    alpha = g.point(lambda v: 0 if v >= thresh else min(255, int((thresh - v) * 255 / max(1, thresh - 60))))
    rgb = flatten(img)
    sig = rgb.convert("RGBA"); sig.putalpha(alpha)
    bb = alpha.getbbox()
    if bb: sig = sig.crop(bb)
    if size:
        w, h = size; k = min((w - 2 * pad) / sig.width, (h - 2 * pad) / sig.height)
        s2 = sig.resize((max(1, int(sig.width * k)), max(1, int(sig.height * k))), Image.LANCZOS)
        out = Image.new("RGBA", (w, h), (0, 0, 0, 0)); out.paste(s2, ((w - s2.width) // 2, (h - s2.height) // 2))
        return out
    return sig

def paste_fit(base, asset, box, mode="photo"):
    """Place photo (cover-cropped) or signature (contain, keeps transparency) into box on base."""
    x0, y0, x1, y1 = box; w, h = max(1, x1 - x0), max(1, y1 - y0)
    if mode == "photo":
        base.paste(cover_crop(flatten(asset), w, h), (x0, y0))
    else:
        k = min(w / asset.width, h / asset.height)
        a = asset.convert("RGBA").resize((max(1, int(asset.width * k)), max(1, int(asset.height * k))), Image.LANCZOS)
        base.paste(a, (x0 + (w - a.width) // 2, y0 + (h - a.height) // 2), a)
    return base

def detect_document(img):
    """Find the paper outline and straighten it. Returns None if no clear page found."""
    cv2, np = _cv()
    if cv2 is None: raise RuntimeError("Auto-detect needs OpenCV.\nRun:  pip install opencv-python-headless")
    a = np.array(flatten(img)); sc = 800 / max(a.shape[:2]); small = cv2.resize(a, None, fx=sc, fy=sc) if sc < 1 else a; sc = min(sc, 1)
    g = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_RGB2GRAY), (5, 5), 0)
    e = cv2.dilate(cv2.Canny(g, 50, 150), np.ones((3, 3), np.uint8))
    cs = sorted(cv2.findContours(e, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0], key=cv2.contourArea, reverse=True)[:6]
    for c in cs:
        ap = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
        if len(ap) == 4 and cv2.contourArea(ap) > 0.2 * small.shape[0] * small.shape[1]:
            pts = ap.reshape(4, 2).astype("float32") / sc
            s, d = pts.sum(1), np.diff(pts, axis=1).ravel()
            r = np.array([pts[s.argmin()], pts[d.argmin()], pts[s.argmax()], pts[d.argmax()]], dtype="float32")
            W = int(max(np.linalg.norm(r[0] - r[1]), np.linalg.norm(r[3] - r[2])))
            H = int(max(np.linalg.norm(r[0] - r[3]), np.linalg.norm(r[1] - r[2])))
            M = cv2.getPerspectiveTransform(r, np.array([[0, 0], [W, 0], [W, H], [0, H]], dtype="float32"))
            return Image.fromarray(cv2.warpPerspective(a, M, (W, H)))
    return None

def scan_enhance(img, mode="Clean colour"):
    im = flatten(img)
    if mode == "Original": return im
    cv2, np = _cv()
    if mode == "Grayscale": return ImageOps.autocontrast(im.convert("L"), cutoff=1).convert("RGB")
    if mode == "Black & white":
        if cv2 is None: return ImageOps.autocontrast(im.convert("L")).point(lambda v: 255 if v > 140 else 0).convert("RGB")
        g = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2GRAY)
        return Image.fromarray(cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 15)).convert("RGB")
    # Clean colour: flatten shadows + whiten paper
    if cv2 is None: return ImageOps.autocontrast(im, cutoff=1)
    a = np.array(im); bg = cv2.medianBlur(cv2.dilate(a, np.ones((7, 7), np.uint8)), 21)
    n = cv2.divide(a, bg, scale=255)
    return ImageOps.autocontrast(Image.fromarray(n), cutoff=1)

def circle_crop(img, size=600):
    sq = cover_crop(flatten(img), size, size).convert("RGBA")
    m = Image.new("L", (size * 4, size * 4), 0); ImageDraw.Draw(m).ellipse([0, 0, size * 4 - 1, size * 4 - 1], fill=255)
    sq.putalpha(m.resize((size, size), Image.LANCZOS)); return sq

def fit_a4_pdf(paths, out, margin_mm=10):
    pages = []
    W, H, m = mm_px(210), mm_px(297), mm_px(margin_mm)
    for p in paths:
        im = flatten(load(p)); k = min((W - 2 * m) / im.width, (H - 2 * m) / im.height)
        im = im.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS)
        pg = Image.new("RGB", (W, H), "white"); pg.paste(im, ((W - im.width) // 2, m)); pages.append(pg)
    pages[0].save(out, "PDF", resolution=DPI, save_all=True, append_images=pages[1:])

def pdf_visual_copy(path, password, out, dpi=150):
    """Open a password-protected PDF (you must know the password) and save a no-password image-based copy."""
    try:
        import fitz
    except ImportError:
        raise RuntimeError("Needs PyMuPDF.\nRun:  pip install pymupdf")
    doc = fitz.open(path)
    if doc.needs_pass and not doc.authenticate(password): raise ValueError("Wrong password.")
    ims = []
    for pg in doc:
        pm = pg.get_pixmap(dpi=dpi); ims.append(Image.frombytes("RGB", (pm.width, pm.height), pm.samples))
    ims[0].save(out, "PDF", resolution=dpi, save_all=True, append_images=ims[1:])

def pdf_first_page(path, dpi=150):
    import fitz
    pm = fitz.open(path)[0].get_pixmap(dpi=dpi); return Image.frombytes("RGB", (pm.width, pm.height), pm.samples)


# ---------------------------------------------------------------- GUI
def main():
    if sys.stdout is None: sys.stdout = open(os.devnull, "w")
    if sys.stderr is None: sys.stderr = open(os.devnull, "w")
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox, colorchooser
    from PIL import ImageTk

    root = tk.Tk(); root.title("PhotoKit"); root.geometry("1180x780"); root.minsize(900, 620)
    try:
        import sv_ttk
        sv_ttk.set_theme("light")
    except ImportError:
        sv_ttk = None
    def tune():
        pass
    tune()
    def Scale(parent, **kw):
        kw.pop("resolution", None); return ttk.Scale(parent, **kw)
    bar = ttk.Frame(root); bar.pack(side="bottom", fill="x", padx=12, pady=(0, 8))
    nb = ttk.Notebook(root); nb.pack(fill="both", expand=True, padx=10, pady=(10, 6))
    import webbrowser
    ft = ttk.Label(bar, text="\u00a9 sharmadghr  \u00b7  Instagram", foreground="gray", cursor="hand2")
    ft.pack(side="left", padx=(0, 14)); ft.bind("<Button-1>", lambda e: webbrowser.open("https://instagram.com/sharmadghr"))
    status = tk.StringVar(value="Ready"); ttk.Label(bar, textvariable=status, anchor="w", foreground="gray").pack(side="left")
    if sv_ttk:
        dark = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Dark mode", style="Switch.TCheckbutton", variable=dark,
                        command=lambda: (sv_ttk.set_theme("dark" if dark.get() else "light"), tune())).pack(side="right")

    def run_bg(fn, done=None, msg="Working..."):
        status.set(msg); root.config(cursor="watch")
        def work():
            try: res = fn(); err = None
            except Exception as e: res, err = None, e; traceback.print_exc()
            def fin():
                root.config(cursor=""); 
                if err: status.set("Error"); messagebox.showerror("PhotoKit", str(err))
                else:
                    status.set("Done")
                    if done: done(res)
            root.after(0, fin)
        threading.Thread(target=work, daemon=True).start()

    def tab(name):
        f = ttk.Frame(nb, padding=10); nb.add(f, text=name); return f

    def preview_label(parent, size=(380, 460)):
        lab = ttk.Label(parent, relief="sunken", anchor="center"); lab.size = size; lab.img = None; return lab

    def show(lab, im):
        t = im.copy(); t.thumbnail(lab.size)
        lab.img = ImageTk.PhotoImage(flatten(t) if t.mode != "RGB" else t); lab.config(image=lab.img)

    # ---------- Passport tab
    p = tab("Passport Photo Studio")
    st = {"src": None, "cut": None, "bgcolor": (255, 255, 255)}
    left = ttk.Frame(p); left.pack(side="left", fill="y")
    prev = preview_label(p); prev.pack(side="right", padx=10, fill="both", expand=True)
    preset = tk.StringVar(value=list(PRESETS)[0]); cw = tk.StringVar(value="35"); ch = tk.StringVar(value="45")
    zoom = tk.DoubleVar(value=1.0); px = tk.DoubleVar(value=0); py = tk.DoubleVar(value=0)
    usebg = tk.BooleanVar(value=False); sheet_sel = tk.StringVar(value="A4"); copies = tk.StringVar(value="")
    cuts = tk.BooleanVar(value=True)

    def size_mm():
        pr = PRESETS[preset.get()]
        return pr if pr else (float(cw.get()), float(ch.get()))

    def render(*_):
        if not st["src"]: return
        try: w, h = size_mm()
        except ValueError: return
        base = st["cut"] if (usebg.get() and st["cut"] is not None) else st["src"]
        base = flatten(base, st["bgcolor"]) if base.mode == "RGBA" else base
        st["tile"] = cover_crop(base, mm_px(w), mm_px(h), zoom.get(), px.get(), py.get())
        show(prev, st["tile"])

    def open_photo():
        f = filedialog.askopenfilename(filetypes=[("Images", "*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff")])
        if f: st["src"] = load(f); st["cut"] = None; render()

    def pick_color():
        c = colorchooser.askcolor(color=st["bgcolor"])[0]
        if c: st["bgcolor"] = tuple(int(v) for v in c); render()

    def toggle_bg():
        if usebg.get() and st["src"] is not None and st["cut"] is None:
            def done(r): st["cut"] = r; render()
            run_bg(lambda: remove_bg(st["src"]), done, "Removing background (first run downloads a model)...")
            usebg.set(True)
        else: render()

    ttk.Button(left, text="Open photo...", command=open_photo).pack(fill="x", pady=2)
    ttk.Label(left, text="Size preset").pack(anchor="w")
    cb = ttk.Combobox(left, textvariable=preset, values=list(PRESETS), state="readonly", width=34); cb.pack(); cb.bind("<<ComboboxSelected>>", render)
    cf = ttk.Frame(left); cf.pack(anchor="w", pady=2)
    ttk.Label(cf, text="Custom W x H mm:").pack(side="left"); ttk.Entry(cf, textvariable=cw, width=5).pack(side="left"); ttk.Entry(cf, textvariable=ch, width=5).pack(side="left")
    for lbl, var, a, b in (("Zoom", zoom, 1, 3), ("Move left/right", px, -1, 1), ("Move up/down", py, -1, 1)):
        ttk.Label(left, text=lbl).pack(anchor="w"); Scale(left, variable=var, from_=a, to=b, resolution=.01, orient="horizontal", command=render, length=250).pack()
    ttk.Checkbutton(left, text="Replace background", variable=usebg, command=toggle_bg).pack(anchor="w")
    ttk.Button(left, text="Background colour...", command=pick_color).pack(fill="x", pady=2)

    def save_single():
        if "tile" not in st: return
        f = filedialog.asksaveasfilename(defaultextension=".jpg", filetypes=[("JPEG", "*.jpg")])
        if f: kb = save_jpg_target(st["tile"], f); status.set(f"Saved {kb//1024} KB")
    ttk.Button(left, text="Save single photo", command=save_single).pack(fill="x", pady=(8, 2))
    sf = ttk.Frame(left); sf.pack(anchor="w", pady=2)
    ttk.Label(sf, text="Sheet:").pack(side="left"); ttk.Combobox(sf, textvariable=sheet_sel, values=list(SHEETS), state="readonly", width=9).pack(side="left")
    ttk.Label(sf, text=" Copies:").pack(side="left"); ttk.Entry(sf, textvariable=copies, width=4).pack(side="left")
    ttk.Checkbutton(left, text="Cut guides", variable=cuts).pack(anchor="w")
    def save_sheet():
        if "tile" not in st: return
        try:
            n = int(copies.get()) if copies.get().strip() else None
            sh, cnt = make_sheet(st["tile"], SHEETS[sheet_sel.get()], n, cut_lines=cuts.get())
        except Exception as e: return messagebox.showerror("PhotoKit", str(e))
        f = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF", "*.pdf"), ("JPEG", "*.jpg"), ("PNG", "*.png")])
        if not f: return
        if f.lower().endswith(".pdf"): sh.save(f, "PDF", resolution=DPI)
        else: sh.save(f, dpi=(DPI, DPI), quality=95)
        status.set(f"Saved sheet with {cnt} photos")
    ttk.Button(left, text="Save print sheet (PDF/JPG)", command=save_sheet).pack(fill="x", pady=2)

    # ---------- Background tab
    b = tab("Background Removal")
    bs = {"src": None, "out": None}; bprev = preview_label(b, (560, 520)); bprev.pack(side="right", padx=10, fill="both", expand=True)
    bl = ttk.Frame(b); bl.pack(side="left", fill="y"); bcol = tk.StringVar(value="Transparent")
    def b_open():
        f = filedialog.askopenfilename(filetypes=[("Images", "*.jpg *.jpeg *.png *.webp *.bmp")])
        if f: bs["src"] = load(f); bs["out"] = None; show(bprev, bs["src"])
    def b_run():
        if bs["src"] is None: return
        def done(res): bs["out"] = res; show(bprev, flatten(res, (200, 200, 200)))
        run_bg(lambda: remove_bg(bs["src"]), done, "Removing background...")
    def b_save():
        if bs["out"] is None: return
        cols = {"White": (255, 255, 255), "Blue": (67, 142, 219), "Red": (200, 30, 40), "Light grey": (230, 230, 230)}
        im = bs["out"]; c = bcol.get()
        f = filedialog.asksaveasfilename(defaultextension=".png" if c == "Transparent" else ".jpg")
        if not f: return
        if c == "Transparent": im.save(f, "PNG")
        else: save_jpg_target(flatten(im, cols[c]), f)
    ttk.Button(bl, text="Open image...", command=b_open).pack(fill="x", pady=2)
    ttk.Button(bl, text="Remove background", command=b_run).pack(fill="x", pady=2)
    ttk.Label(bl, text="Background").pack(anchor="w"); ttk.Combobox(bl, textvariable=bcol, values=["Transparent", "White", "Blue", "Red", "Light grey"], state="readonly").pack()
    ttk.Button(bl, text="Save...", command=b_save).pack(fill="x", pady=6)
    ttk.Label(bl, text="Needs:  pip install rembg onnxruntime", foreground="gray").pack(pady=10)

    # ---------- ID card tab
    c = tab("PVC Card Crop")
    cs = {"front": None, "back": None}; cl = ttk.Frame(c); cl.pack(side="left", fill="y"); cprev = preview_label(c, (480, 560)); cprev.pack(side="right", padx=10, fill="both", expand=True)
    czoom = tk.DoubleVar(value=1.0); cborder = tk.BooleanVar(value=True)
    def card_img(k):
        return cover_crop(flatten(cs[k]), mm_px(CARD_MM[0]), mm_px(CARD_MM[1]), czoom.get())
    def card_sheet():
        if not cs["front"]: return None
        sh = Image.new("RGB", (mm_px(210), mm_px(297)), "white"); d = ImageDraw.Draw(sh)
        cw_, chh = mm_px(CARD_MM[0]), mm_px(CARD_MM[1]); x = (sh.width - cw_) // 2; y = mm_px(30)
        for k in ("front", "back"):
            if cs[k]:
                sh.paste(card_img(k), (x, y))
                if cborder.get(): d.rectangle([x, y, x + cw_, y + chh], outline=(150, 150, 150))
                y += chh + mm_px(10)
        return sh
    def c_refresh(*_):
        s = card_sheet()
        if s: show(cprev, s)
    def c_open(k):
        f = filedialog.askopenfilename(filetypes=[("Images", "*.jpg *.jpeg *.png *.webp *.bmp")])
        if f: cs[k] = load(f); c_refresh()
    def c_save():
        s = card_sheet()
        if not s: return
        f = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF", "*.pdf"), ("JPEG", "*.jpg")])
        if f: (s.save(f, "PDF", resolution=DPI) if f.lower().endswith(".pdf") else s.save(f, quality=95, dpi=(DPI, DPI)))
    ttk.Button(cl, text="Open front...", command=lambda: c_open("front")).pack(fill="x", pady=2)
    ttk.Button(cl, text="Open back (optional)...", command=lambda: c_open("back")).pack(fill="x", pady=2)
    ttk.Label(cl, text="Zoom (crop tighter)").pack(anchor="w"); Scale(cl, variable=czoom, from_=1, to=2, resolution=.01, orient="horizontal", command=c_refresh, length=220).pack()
    ttk.Checkbutton(cl, text="Cut border", variable=cborder, command=c_refresh).pack(anchor="w")
    ttk.Button(cl, text="Save A4 print sheet...", command=c_save).pack(fill="x", pady=8)
    ttk.Label(cl, text="Card size 85.6 x 54 mm\n(Aadhaar / PAN / PVC)", foreground="gray").pack()

    # ---------- Resize / compress
    z = tab("Image & Signature"); zfiles = []; zl = tk.Listbox(z, height=10); zl.pack(fill="x")
    mode = tk.StringVar(value="percent"); zw = tk.StringVar(value="1280"); zp = tk.StringVar(value="50"); zkb = tk.StringVar(value=""); zfmt = tk.StringVar(value="JPG")
    def z_add():
        for f in filedialog.askopenfilenames(filetypes=[("Images", "*.jpg *.jpeg *.png *.webp *.bmp *.tif")]): zfiles.append(f); zl.insert("end", f)
    def z_clear(): zfiles.clear(); zl.delete(0, "end")
    zb = ttk.Frame(z); zb.pack(fill="x", pady=4); ttk.Button(zb, text="Add images...", command=z_add).pack(side="left"); ttk.Button(zb, text="Clear", command=z_clear).pack(side="left", padx=4)
    zo = ttk.Frame(z); zo.pack(anchor="w", pady=6)
    ttk.Radiobutton(zo, text="Scale %", variable=mode, value="percent").grid(row=0, column=0, sticky="w"); ttk.Entry(zo, textvariable=zp, width=6).grid(row=0, column=1)
    ttk.Radiobutton(zo, text="Max width px", variable=mode, value="width").grid(row=1, column=0, sticky="w"); ttk.Entry(zo, textvariable=zw, width=6).grid(row=1, column=1)
    ttk.Label(zo, text="Target size KB (optional):").grid(row=2, column=0, sticky="w"); ttk.Entry(zo, textvariable=zkb, width=6).grid(row=2, column=1)
    ttk.Label(zo, text="Convert to:").grid(row=3, column=0, sticky="w"); ttk.Combobox(zo, textvariable=zfmt, values=["JPG", "PNG", "WEBP"], width=6, state="readonly").grid(row=3, column=1)
    def z_go():
        if not zfiles: return
        out = filedialog.askdirectory(title="Output folder")
        if not out: return
        def job():
            for f in zfiles:
                im = flatten(load(f))
                if mode.get() == "percent": k = float(zp.get()) / 100
                else: k = min(1, float(zw.get()) / im.width)
                if k != 1: im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
                name = os.path.splitext(os.path.basename(f))[0] + "_small." + zfmt.get().lower()
                save_image(im, os.path.join(out, name), zfmt.get(), float(zkb.get()) if zkb.get().strip() else None)
            return len(zfiles)
        run_bg(job, lambda n: messagebox.showinfo("PhotoKit", f"{n} image(s) saved."))
    ttk.Button(z, text="Process", command=z_go).pack(anchor="w")

    # ---------- PDF tools
    q = tab("PDF Workspace"); ask_pdf = lambda: filedialog.askopenfilename(filetypes=[("PDF", "*.pdf")])
    def save_as(): return filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF", "*.pdf")])
    def guard(fn):
        def w():
            try: fn(); status.set("Done")
            except Exception as e: messagebox.showerror("PhotoKit", str(e))
        return w
    def t_img2pdf():
        fs = filedialog.askopenfilenames(filetypes=[("Images", "*.jpg *.jpeg *.png *.webp *.bmp")]); o = save_as() if fs else None
        if o: images_to_pdf(fs, o)
    def t_merge():
        fs = filedialog.askopenfilenames(filetypes=[("PDF", "*.pdf")]); o = save_as() if fs else None
        if o: pdf_merge(fs, o)
    rng = tk.StringVar(value="1-2"); pw = tk.StringVar()
    def t_split():
        f = ask_pdf(); o = save_as() if f else None
        if o: pdf_extract(f, rng.get(), o, pw.get())
    def t_unlock():
        f = ask_pdf(); o = save_as() if f else None
        if o: pdf_unlock(f, pw.get(), o)
    def t_lock():
        f = ask_pdf(); o = save_as() if f else None
        if o: pdf_lock(f, pw.get(), o)
    def t_pdf2img():
        f = ask_pdf(); d = filedialog.askdirectory() if f else None
        if d: messagebox.showinfo("PhotoKit", f"{pdf_to_images(f, d)} page(s) saved.")
    def t_comp():
        f = ask_pdf(); o = save_as() if f else None
        if o: run_bg(lambda: pdf_compress(f, o), None, "Compressing...")
    def t_visual():
        f = ask_pdf(); o = save_as() if f else None
        if o: run_bg(lambda: pdf_visual_copy(f, pw.get(), o), None, "Exporting visual copy...")
    ttk.Label(q, text="Password (unlock / lock):").grid(row=0, column=0, sticky="w"); ttk.Entry(q, textvariable=pw, show="*").grid(row=0, column=1, sticky="w")
    ttk.Label(q, text="Pages (e.g. 1,3,5-7):").grid(row=1, column=0, sticky="w"); ttk.Entry(q, textvariable=rng).grid(row=1, column=1, sticky="w")
    for i, (t, fn) in enumerate([("Images -> PDF", t_img2pdf), ("Merge PDFs", t_merge), ("Extract pages", t_split), ("Remove password", t_unlock),
                                 ("Add password", t_lock), ("Password PDF -> visual copy (no password)", t_visual), ("PDF -> images (PyMuPDF)", t_pdf2img), ("Compress PDF (PyMuPDF)", t_comp)]):
        ttk.Button(q, text=t, command=guard(fn), width=40).grid(row=2 + i, column=0, columnspan=2, sticky="w", pady=3)


    # ---------- AI Face Clean
    fc = tab("AI Face Clean"); fs_ = {"src": None, "out": None}
    fl = ttk.Frame(fc); fl.pack(side="left", fill="y"); fv = ttk.Frame(fc); fv.pack(side="right", fill="both", expand=True, padx=8)
    fb = preview_label(fv, (360, 470)); fa = preview_label(fv, (360, 470)); fb.grid(row=1, column=0, padx=4); fa.grid(row=1, column=1, padx=4)
    ttk.Label(fv, text="Before").grid(row=0, column=0); ttk.Label(fv, text="After").grid(row=0, column=1)
    fv_ = {k: tk.DoubleVar(value=v) for k, v in dict(denoise=.4, smooth=.3, light=.3, sharpen=.5).items()}; up2 = tk.BooleanVar(value=False); useai = tk.BooleanVar(value=False); aistr = tk.DoubleVar(value=0.7)
    def f_open():
        f = filedialog.askopenfilename(filetypes=[("Images", "*.jpg *.jpeg *.png *.webp *.bmp")])
        if f: fs_["src"] = load(f); fs_["out"] = None; show(fb, fs_["src"])
    def f_run():
        if fs_["src"] is None: return
        args = {k: v.get() for k, v in fv_.items()}
        def done(r): fs_["out"] = r; show(fa, r)
        if useai.get():
            run_bg(lambda: enhance_face_ai(fs_["src"], 2 if up2.get() else 1, aistr.get()), done, "AI restoring (first run downloads ~350 MB)...")
        else:
            run_bg(lambda: enhance_face(fs_["src"], upscale=2 if up2.get() else 1, **args), done, "Enhancing...")
    def f_save():
        if fs_["out"] is None: return
        f = filedialog.asksaveasfilename(defaultextension=".jpg", filetypes=[("JPEG", "*.jpg"), ("PNG", "*.png")])
        if f: save_image(fs_["out"], f, "PNG" if f.lower().endswith(".png") else "JPG")
    def f_apply():
        if fs_["out"] is None: return
        st["src"] = fs_["out"]; st["cut"] = None; usebg.set(False); render(); nb.select(p); status.set("Applied to passport photo")
    def f_from_pp():
        if st["src"] is not None: fs_["src"] = st["src"]; fs_["out"] = None; show(fb, fs_["src"])
    ttk.Button(fl, text="Open portrait...", command=f_open).pack(fill="x", pady=2)
    ttk.Button(fl, text="Use photo from Passport tab", command=f_from_pp).pack(fill="x", pady=2)
    for lbl, k in (("Denoise", "denoise"), ("Skin smoothing", "smooth"), ("Lighting / contrast", "light"), ("Detail sharpen", "sharpen")):
        ttk.Label(fl, text=lbl).pack(anchor="w"); Scale(fl, variable=fv_[k], from_=0, to=1, resolution=.05, orient="horizontal", length=220).pack()
    ttk.Checkbutton(fl, text="Upscale 2x (small / blurry photos)", variable=up2).pack(anchor="w")
    ttk.Separator(fl).pack(fill="x", pady=6)
    ttk.Checkbutton(fl, text="Use AI face restoration (GFPGAN)", variable=useai).pack(anchor="w")
    ttk.Label(fl, text="AI strength (lower = more like original)").pack(anchor="w"); Scale(fl, variable=aistr, from_=0.1, to=1, resolution=.05, orient="horizontal", length=220).pack()
    ttk.Label(fl, text="AI mode needs: torch + gfpgan (see README)", foreground="gray").pack()
    ttk.Button(fl, text="Enhance", command=f_run).pack(fill="x", pady=(8, 2))
    ttk.Button(fl, text="Apply to passport print", command=f_apply).pack(fill="x", pady=2)
    ttk.Button(fl, text="Save result...", command=f_save).pack(fill="x", pady=2)

    # ---------- Signature section (inside Image & Signature tab)
    sg = ttk.LabelFrame(z, text="Signature clean-up", padding=8); sg.pack(fill="x", pady=10)
    sgs = {"img": None}; sw_, sh_, sth, sfmt, skb = tk.StringVar(value="140"), tk.StringVar(value="60"), tk.IntVar(value=200), tk.StringVar(value="PNG"), tk.StringVar(value="")
    def s_open():
        f = filedialog.askopenfilename(filetypes=[("Images", "*.jpg *.jpeg *.png *.webp *.bmp")])
        if f: sgs["img"] = load(f); status.set("Signature loaded")
    def s_save():
        if sgs["img"] is None: return
        im = prepare_signature(sgs["img"], (int(sw_.get()), int(sh_.get())), sth.get()); fmt = sfmt.get()
        f = filedialog.asksaveasfilename(defaultextension="." + fmt.lower().replace("jpg", "jpg"))
        if f: kb = save_image(im if fmt == "PNG" else flatten(im), f, fmt, float(skb.get()) if skb.get().strip() else None); status.set(f"Saved {kb/1024:.1f} KB")
    ttk.Button(sg, text="Open signature photo...", command=s_open).grid(row=0, column=0, columnspan=2, sticky="w")
    ttk.Label(sg, text="Width x Height px").grid(row=1, column=0, sticky="w"); fr_ = ttk.Frame(sg); fr_.grid(row=1, column=1, sticky="w")
    ttk.Entry(fr_, textvariable=sw_, width=5).pack(side="left"); ttk.Entry(fr_, textvariable=sh_, width=5).pack(side="left")
    ttk.Label(sg, text="Ink threshold").grid(row=2, column=0, sticky="w"); Scale(sg, variable=sth, from_=100, to=250, orient="horizontal", length=160).grid(row=2, column=1, sticky="w")
    ttk.Label(sg, text="Format / max KB").grid(row=3, column=0, sticky="w"); fr2 = ttk.Frame(sg); fr2.grid(row=3, column=1, sticky="w")
    ttk.Combobox(fr2, textvariable=sfmt, values=["PNG", "JPG", "WEBP"], width=6, state="readonly").pack(side="left"); ttk.Entry(fr2, textvariable=skb, width=6).pack(side="left")
    ttk.Button(sg, text="Clean & save", command=s_save).grid(row=4, column=0, columnspan=2, sticky="w", pady=4)

    # ---------- More Tools (nested)
    mt = tab("More Tools"); mnb = ttk.Notebook(mt); mnb.pack(fill="both", expand=True)
    mtab = lambda n: (lambda f: (mnb.add(f, text=n), f)[1])(ttk.Frame(mnb, padding=8))

    # form placement
    fp_ = mtab("Photo / signature on form"); fp = {"cur": None, "asset": {}, "stack": [], "scale": 1.0, "rect": None, "tk": None}
    fcv = tk.Canvas(fp_, width=560, height=640, bg="#ddd"); fcv.pack(side="right", padx=8)
    fpl = ttk.Frame(fp_); fpl.pack(side="left", fill="y"); fmode = tk.StringVar(value="photo")
    def fp_draw():
        im = fp["cur"]
        if im is None: return
        fp["scale"] = min(560 / im.width, 640 / im.height); t = im.resize((int(im.width * fp["scale"]), int(im.height * fp["scale"])))
        fp["tk"] = ImageTk.PhotoImage(t); fcv.delete("all"); fcv.create_image(0, 0, anchor="nw", image=fp["tk"])
    def fp_form():
        f = filedialog.askopenfilename(filetypes=[("Form", "*.jpg *.jpeg *.png *.pdf *.webp *.bmp")])
        if not f: return
        fp["cur"] = flatten(pdf_first_page(f) if f.lower().endswith(".pdf") else load(f)); fp["stack"] = []; fp_draw()
    def fp_asset(kind):
        f = filedialog.askopenfilename(filetypes=[("Images", "*.jpg *.jpeg *.png *.webp *.bmp")])
        if f: im = load(f); fp["asset"][kind] = prepare_signature(im) if kind == "sig" else im; fmode.set(kind); status.set(f"{kind} loaded - drag a box on the form")
    def fp_press(e): fp["rect"] = [e.x, e.y, e.x, e.y]; fcv.delete("sel"); fcv.create_rectangle(e.x, e.y, e.x, e.y, outline="red", width=2, tags="sel")
    def fp_drag(e):
        if fp["rect"]: fp["rect"][2:] = [e.x, e.y]; fcv.coords("sel", *fp["rect"])
    def fp_release(e):
        r = fp["rect"]; fp["rect"] = None
        if not r or fp["cur"] is None or fmode.get() not in fp["asset"]: return messagebox.showinfo("PhotoKit", "Open the form and load the photo/signature first.") if fp["cur"] is None or fmode.get() not in fp["asset"] else None
        s = fp["scale"]; x0, x1 = sorted((r[0], r[2])); y0, y1 = sorted((r[1], r[3]))
        if x1 - x0 < 5 or y1 - y0 < 5: return
        fp["stack"].append(fp["cur"].copy()); paste_fit(fp["cur"], fp["asset"][fmode.get()], tuple(int(v / s) for v in (x0, y0, x1, y1)), fmode.get()); fp_draw()
    def fp_undo():
        if fp["stack"]: fp["cur"] = fp["stack"].pop(); fp_draw()
    def fp_save():
        if fp["cur"] is None: return
        f = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF", "*.pdf"), ("JPEG", "*.jpg"), ("PNG", "*.png")])
        if f: (fp["cur"].save(f, "PDF", resolution=150) if f.lower().endswith(".pdf") else fp["cur"].save(f, quality=95))
    fcv.bind("<ButtonPress-1>", fp_press); fcv.bind("<B1-Motion>", fp_drag); fcv.bind("<ButtonRelease-1>", fp_release)
    for t_, c_ in (("1. Open form (image/PDF)...", fp_form), ("2a. Load photo...", lambda: fp_asset("photo")), ("2b. Load signature...", lambda: fp_asset("sig"))):
        ttk.Button(fpl, text=t_, command=c_).pack(fill="x", pady=2)
    ttk.Radiobutton(fpl, text="Next box = photo", variable=fmode, value="photo").pack(anchor="w"); ttk.Radiobutton(fpl, text="Next box = signature", variable=fmode, value="sig").pack(anchor="w")
    ttk.Label(fpl, text="3. Drag a box on the form\nwhere it should go.", foreground="gray").pack(pady=6)
    ttk.Button(fpl, text="Undo", command=fp_undo).pack(fill="x", pady=2); ttk.Button(fpl, text="Save filled form...", command=fp_save).pack(fill="x", pady=2)

    # document scan
    dc = mtab("Document crop / clean scan"); dcs = {"src": None, "out": None}; dmode = tk.StringVar(value="Clean colour"); dprev = preview_label(dc, (560, 600)); dprev.pack(side="right", padx=8)
    dl = ttk.Frame(dc); dl.pack(side="left", fill="y")
    def d_show():
        if dcs["src"] is not None: dcs["out"] = scan_enhance(dcs["src"], dmode.get()); show(dprev, dcs["out"])
    def d_open():
        f = filedialog.askopenfilename(filetypes=[("Images", "*.jpg *.jpeg *.png *.webp *.bmp *.pdf")])
        if f: dcs["src"] = flatten(pdf_first_page(f) if f.lower().endswith(".pdf") else load(f)); d_show()
    def d_detect():
        if dcs["src"] is None: return
        try: r = detect_document(dcs["src"])
        except Exception as e: return messagebox.showerror("PhotoKit", str(e))
        if r is None: messagebox.showinfo("PhotoKit", "Couldn't find the page edges. Try a photo on a darker, plain surface.")
        else: dcs["src"] = r; d_show()
    def d_rot():
        if dcs["src"] is not None: dcs["src"] = dcs["src"].rotate(-90, expand=True); d_show()
    def d_save():
        if dcs["out"] is None: return
        f = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF", "*.pdf"), ("JPEG", "*.jpg")])
        if f: (dcs["out"].save(f, "PDF", resolution=200) if f.lower().endswith(".pdf") else save_jpg_target(dcs["out"], f))
    ttk.Button(dl, text="Open scan / photo / PDF...", command=d_open).pack(fill="x", pady=2); ttk.Button(dl, text="Auto-detect page & straighten", command=d_detect).pack(fill="x", pady=2)
    ttk.Button(dl, text="Rotate 90°", command=d_rot).pack(fill="x", pady=2)
    cbm = ttk.Combobox(dl, textvariable=dmode, values=["Clean colour", "Grayscale", "Black & white", "Original"], state="readonly"); cbm.pack(fill="x", pady=2); cbm.bind("<<ComboboxSelected>>", lambda e: d_show())
    ttk.Button(dl, text="Save (PDF / JPG)...", command=d_save).pack(fill="x", pady=8)

    # CV tools
    cv_ = mtab("CV tools"); cvs = {"img": None}; cshape = tk.StringVar(value="Circle"); csz = tk.StringVar(value="600")
    def cv_open():
        f = filedialog.askopenfilename(filetypes=[("Images", "*.jpg *.jpeg *.png *.webp *.bmp")])
        if f: cvs["img"] = load(f); status.set("Photo loaded")
    def cv_save():
        if cvs["img"] is None: return
        n = int(csz.get()); im = circle_crop(cvs["img"], n) if cshape.get() == "Circle" else cover_crop(flatten(cvs["img"]), n, n)
        f = filedialog.asksaveasfilename(defaultextension=".png" if cshape.get() == "Circle" else ".jpg")
        if f: save_image(im, f, "PNG" if f.lower().endswith(".png") else "JPG")
    def cv_pdf():
        fs = filedialog.askopenfilenames(filetypes=[("Images", "*.jpg *.jpeg *.png *.webp *.bmp")]); o = save_as() if fs else None
        if o: fit_a4_pdf(fs, o); status.set("A4 PDF saved")
    ttk.Label(cv_, text="CV profile picture", font=("", 10, "bold")).pack(anchor="w"); ttk.Button(cv_, text="Open photo...", command=cv_open).pack(anchor="w", pady=2)
    cr = ttk.Frame(cv_); cr.pack(anchor="w"); ttk.Combobox(cr, textvariable=cshape, values=["Circle", "Square"], state="readonly", width=8).pack(side="left"); ttk.Entry(cr, textvariable=csz, width=6).pack(side="left"); ttk.Label(cr, text="px").pack(side="left")
    ttk.Button(cv_, text="Save profile picture...", command=cv_save).pack(anchor="w", pady=2)
    ttk.Separator(cv_).pack(fill="x", pady=12); ttk.Label(cv_, text="CV / certificates to A4 PDF", font=("", 10, "bold")).pack(anchor="w")
    ttk.Button(cv_, text="Select images -> fit on A4 PDF...", command=cv_pdf).pack(anchor="w", pady=2)

    # ---------- Home screen (cards)
    home = ttk.Frame(nb, padding=24); nb.insert(0, home, text="  Home  ")
    ttk.Label(home, text="PhotoKit", font=("Segoe UI Semibold", 26)).pack(anchor="w")
    ttk.Label(home, text="Photo and document tools. Everything runs on your computer, nothing is uploaded.", foreground="gray").pack(anchor="w", pady=(2, 18))
    grid = ttk.Frame(home); grid.pack(fill="both", expand=True)
    tabs = {nb.tab(t, "text"): t for t in nb.tabs()}
    SHORT = {"Passport Photo Studio": "Passport", "AI Face Clean": "Face Clean", "Background Removal": "Background", "PVC Card Crop": "PVC Card",
             "Image & Signature": "Image & Sign", "PDF Workspace": "PDF", "More Tools": "More Tools"}
    for full, t in tabs.items(): nb.tab(t, text=SHORT.get(full, full))
    CARDS = [("\U0001F4F7", "Passport Photo Studio", "Crop and adjust photos. Combine copies on A4 or 4x6 print sheets."),
             ("\u2728", "AI Face Clean", "Restore portrait detail, compare the result and apply it to a passport print."),
             ("\U0001F9E9", "Background Removal", "Remove backgrounds on your device and choose a fresh background colour."),
             ("\U0001FAAA", "PVC Card Crop", "Prepare front and back card views with guides and print-ready layouts."),
             ("\U0001F5BC", "Image & Signature", "Resize, compress and convert images. Clean up signatures for online forms."),
             ("\U0001F4C4", "PDF Workspace", "Images to PDF, PDF pages to JPG, compression and password tools."),
             ("\U0001F6E0", "More Tools", "Photo/signature placement on forms, clean scans, document crop and CV tools.")]
    for i, (ico, name, desc) in enumerate(CARDS):
        card = ttk.Frame(grid, style="Card.TFrame", padding=16, cursor="hand2")
        card.grid(row=i // 4, column=i % 4, padx=8, pady=8, sticky="nsew")
        parts = [ttk.Label(card, text=ico, font=("Segoe UI Emoji", 24)), ttk.Label(card, text=name, font=("Segoe UI Semibold", 13)),
                 ttk.Label(card, text=desc, wraplength=190, foreground="gray", justify="left")]
        parts[0].pack(anchor="w"); parts[1].pack(anchor="w", pady=(8, 4)); parts[2].pack(anchor="w")
        go = lambda e, n=name: nb.select(tabs[n])
        for w in [card] + parts: w.bind("<Button-1>", go)
    for col in range(4): grid.columnconfigure(col, weight=1, uniform="c")
    nb.select(home)

    # ---------- optional: capture screenshots for the README (used by CI)
    shots_dir = os.environ.get("PHOTOKIT_SHOTS")
    if shots_dir:
        from PIL import ImageGrab
        root.geometry("1000x700+0+0")
        def sample_portrait():
            im = Image.new("RGB", (600, 800), (190, 205, 225)); d = ImageDraw.Draw(im)
            d.ellipse([100, 560, 500, 1000], fill=(60, 80, 120)); d.rectangle([265, 440, 335, 600], fill=(224, 180, 150))
            d.ellipse([205, 190, 395, 470], fill=(232, 190, 160)); d.pieslice([195, 150, 405, 380], 180, 360, fill=(45, 35, 30))
            d.ellipse([255, 300, 275, 318], fill=(40, 30, 30)); d.ellipse([325, 300, 345, 318], fill=(40, 30, 30)); d.arc([265, 360, 335, 410], 20, 160, fill=(150, 70, 70), width=4)
            return im
        def run_shots():
            os.makedirs(shots_dir, exist_ok=True)
            root.lift(); root.attributes("-topmost", True); root.update()
            smp = sample_portrait(); st["src"] = smp; render()
            fs_["src"] = smp; show(fb, smp); show(fa, enhance_face(smp, upscale=1))
            order = [(nb.tab(t, "text").strip(), t) for t in nb.tabs()]
            def grab(name):
                root.update(); x, y = root.winfo_rootx(), root.winfo_rooty()
                ImageGrab.grab(bbox=(x, y, x + root.winfo_width(), y + root.winfo_height())).save(os.path.join(shots_dir, name + ".png"))
            def step(i):
                if i >= len(order):
                    if sv_ttk: sv_ttk.set_theme("dark"); tune()
                    nb.select(home); root.after(600, lambda: (grab("dark-home"), root.destroy())); return
                nb.select(order[i][1]); slug = order[i][0].lower().replace(" & ", "-").replace(" ", "-").replace("/", "-")
                root.after(700, lambda: (grab(f"{i:02d}-{slug}"), step(i + 1)))
            root.after(500, lambda: step(0))
        root.after(1500, run_shots)

    root.mainloop()

if __name__ == "__main__":
    main()
