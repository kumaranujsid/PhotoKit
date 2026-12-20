"""Downloads the AI models into ./models so the build can bundle them (users never download anything).
Usage:  python prefetch_models.py          (standard: background removal model)
        python prefetch_models.py --ai     (also face-restoration models)"""
import os, sys, urllib.request
FILES = [("u2net.onnx", "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net.onnx", 100_000_000)]
AI = [("GFPGANv1.4.pth", "https://github.com/TencentARC/GFPGAN/releases/download/v1.3.0/GFPGANv1.4.pth", 100_000_000),
      ("gfpgan/weights/detection_Resnet50_Final.pth", "https://github.com/xinntao/facexlib/releases/download/v0.1.0/detection_Resnet50_Final.pth", 50_000_000),
      ("gfpgan/weights/parsing_parsenet.pth", "https://github.com/xinntao/facexlib/releases/download/v0.2.2/parsing_parsenet.pth", 50_000_000)]
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")
for name, url, minsize in FILES + (AI if "--ai" in sys.argv else []):
    dest = os.path.join(root, name); os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.exists(dest) and os.path.getsize(dest) >= minsize: print("have", name); continue
    print("downloading", name, "...")
    urllib.request.urlretrieve(url, dest + ".part"); os.replace(dest + ".part", dest)
    if os.path.getsize(dest) < minsize: sys.exit(f"{name} looks incomplete, delete it and retry")
print("models ready in", root)
