@echo off
python -m pip install Pillow pypdf rembg onnxruntime pymupdf opencv-python-headless numpy sv-ttk
python -m pip install torch torchvision gfpgan
python photokit.py
