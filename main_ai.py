import os
import sys
import threading
import subprocess
import urllib.request
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from PIL import Image, ImageTk
import cv2
import numpy as np

APP_NAME = "本地 AI 图片与视频修复工具"
MODEL_URL = "https://huggingface.co/sapienkit/LaMa-ONNX/resolve/main/lama_fp32.onnx"
MODEL_NAME = "lama_fp32.onnx"

def model_path():
    root = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "WatermarkRepair" / "models"
    root.mkdir(parents=True, exist_ok=True)
    return root / MODEL_NAME

def ensure_model(status_callback=None):
    path = model_path()
    if path.exists() and path.stat().st_size > 50_000_000:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".download")
    if status_callback:
        status_callback("首次使用：正在下载 LaMa AI 模型（约 200 MB），请保持联网……")
    try:
        req = urllib.request.Request(MODEL_URL, headers={"User-Agent": "WatermarkRepair/1.0"})
        with urllib.request.urlopen(req, timeout=60) as response, open(tmp, "wb") as out:
            total = int(response.headers.get("Content-Length", "0") or 0)
            downloaded = 0
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)
                if status_callback and total:
                    pct = downloaded * 100 / total
                    status_callback(f"正在下载 AI 模型：{pct:.1f}%")
        if tmp.stat().st_size < 50_000_000:
            raise RuntimeError("模型文件下载不完整，请检查网络后重试。")
        os.replace(tmp, path)
        return path
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise

def lama_inpaint(frame_bgr, rect, session):
    x1, y1, x2, y2 = rect
    h, w = frame_bgr.shape[:2]
    # Include context around the selected rectangle, then map to the model's fixed 512x512 input.
    rw, rh = x2 - x1, y2 - y1
    pad = max(64, int(max(rw, rh) * 0.75))
    xa, ya = max(0, x1-pad), max(0, y1-pad)
    xb, yb = min(w, x2+pad), min(h, y2+pad)
    crop = frame_bgr[ya:yb, xa:xb]
    ch, cw = crop.shape[:2]
    side = max(ch, cw)
    # Square canvas avoids distortion and preserves context.
    square = np.zeros((side, side, 3), dtype=np.uint8)
    ox, oy = (side-cw)//2, (side-ch)//2
    square[oy:oy+ch, ox:ox+cw] = crop
    resized = cv2.resize(square, (512, 512), interpolation=cv2.INTER_AREA if side > 512 else cv2.INTER_CUBIC)
    mask = np.zeros((512, 512), dtype=np.uint8)
    mx1 = int((x1-xa+ox) * 512 / side)
    my1 = int((y1-ya+oy) * 512 / side)
    mx2 = int((x2-xa+ox) * 512 / side)
    my2 = int((y2-ya+oy) * 512 / side)
    # Expand slightly to remove antialiased watermark edges.
    expand = max(2, int(3 * 512 / side))
    mx1, my1 = max(0, mx1-expand), max(0, my1-expand)
    mx2, my2 = min(512, mx2+expand), min(512, my2+expand)
    mask[my1:my2, mx1:mx2] = 255

    rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    image_input = np.transpose(rgb, (2, 0, 1))[None, ...].astype(np.float32)
    mask_input = (mask.astype(np.float32) / 255.0)[None, None, ...]
    inputs = {session.get_inputs()[0].name: image_input,
              session.get_inputs()[1].name: mask_input}
    pred = session.run(None, inputs)[0]
    pred = np.squeeze(pred).transpose(1, 2, 0)
    pred = np.clip(pred, 0, 255).astype(np.uint8)
    pred_bgr = cv2.cvtColor(pred, cv2.COLOR_RGB2BGR)
    restored_square = cv2.resize(pred_bgr, (side, side), interpolation=cv2.INTER_CUBIC)
    restored_crop = restored_square[oy:oy+ch, ox:ox+cw]
    result = frame_bgr.copy()
    # Only replace the selected rectangle, preserving all pixels outside it.
    local_x1, local_y1 = x1-xa, y1-ya
    local_x2, local_y2 = x2-xa, y2-ya
    result[y1:y2, x1:x2] = restored_crop[local_y1:local_y2, local_x1:local_x2]
    return result

class WatermarkTool:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("1000x720")
        self.root.minsize(800, 600)
        self.path = None
        self.kind = None
        self.source_frame = None
        self.preview_photo = None
        self.scale = 1.0
        self.offset_x = 0
        self.offset_y = 0
        self.start = None
        self.selection = None
        self.session = None
        top = ttk.Frame(root, padding=10)
        top.pack(fill="x")
        ttk.Button(top, text="打开图片", command=self.open_file).pack(side="left")
        ttk.Button(top, text="视频自动识别水印", command=self.open_video_tool).pack(side="left", padx=8)
        ttk.Button(top, text="清除选区", command=self.clear_selection).pack(side="left", padx=8)
        ttk.Button(top, text="AI 智能修复并保存", command=self.start_process).pack(side="left")
        ttk.Label(top, text="修复引擎：LaMa 本地 AI（CPU）").pack(side="left", padx=16)
        self.canvas = tk.Canvas(root, bg="#20242b", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        self.canvas.bind("<ButtonPress-1>", self.mouse_down)
        self.canvas.bind("<B1-Motion>", self.mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self.mouse_up)
        self.canvas.bind("<Configure>", lambda e: self.render_preview())
        self.status = tk.StringVar(value="打开图片后，用鼠标拖动框选需要修复的区域。首次修复需联网下载 AI 模型。")
        ttk.Label(root, textvariable=self.status, padding=8, wraplength=950).pack(fill="x")

    def open_video_tool(self):
        try:
            from video_ai import VideoWatermarkTool
            VideoWatermarkTool(self.root, ensure_model, lama_inpaint)
        except Exception as exc:
            messagebox.showerror("视频模块无法启动", str(exc))

    def set_status(self, value):
        self.root.after(0, lambda v=value: self.status.set(v))

    def open_file(self):
        path = filedialog.askopenfilename(title="选择图片",
            filetypes=[("图片", "*.png *.jpg *.jpeg *.bmp *.webp"), ("所有文件", "*.*")])
        if not path:
            return
        bgr = cv2.imread(path, cv2.IMREAD_COLOR)
        if bgr is None:
            messagebox.showerror("无法打开", "图片读取失败。")
            return
        self.path, self.kind, self.source_frame = path, "image", bgr
        self.selection = None
        self.render_preview()
        self.status.set(f"已打开：{os.path.basename(path)}。请框选需要修复的区域。")

    def render_preview(self):
        if self.source_frame is None:
            return
        self.canvas.delete("all")
        h, w = self.source_frame.shape[:2]
        cw, ch = max(self.canvas.winfo_width(), 10), max(self.canvas.winfo_height(), 10)
        self.scale = min(cw / w, ch / h)
        nw, nh = int(w*self.scale), int(h*self.scale)
        self.offset_x, self.offset_y = (cw-nw)//2, (ch-nh)//2
        rgb = cv2.cvtColor(self.source_frame, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(rgb).resize((nw, nh), Image.Resampling.LANCZOS)
        self.preview_photo = ImageTk.PhotoImage(img)
        self.canvas.create_image(self.offset_x, self.offset_y, image=self.preview_photo, anchor="nw")
        if self.selection:
            x1,y1,x2,y2 = self.selection
            self.canvas.create_rectangle(self.offset_x+x1*self.scale, self.offset_y+y1*self.scale,
                self.offset_x+x2*self.scale, self.offset_y+y2*self.scale,
                outline="#ff4545", width=2)

    def canvas_to_image(self, x, y):
        h,w = self.source_frame.shape[:2]
        ix,iy = int((x-self.offset_x)/self.scale), int((y-self.offset_y)/self.scale)
        return max(0,min(w-1,ix)), max(0,min(h-1,iy))

    def mouse_down(self, event):
        if self.source_frame is None: return
        self.start = self.canvas_to_image(event.x,event.y)
        self.selection = None
        self.render_preview()

    def mouse_drag(self, event):
        if self.start is None: return
        ex,ey = self.canvas_to_image(event.x,event.y)
        x1,y1 = self.start
        self.canvas.delete("selection")
        self.canvas.create_rectangle(self.offset_x+min(x1,ex)*self.scale,
            self.offset_y+min(y1,ey)*self.scale,self.offset_x+max(x1,ex)*self.scale,
            self.offset_y+max(y1,ey)*self.scale,outline="#ff4545",width=2,tags="selection")

    def mouse_up(self, event):
        if self.start is None: return
        ex,ey = self.canvas_to_image(event.x,event.y)
        x1,y1 = self.start
        x1,x2 = sorted((x1,ex)); y1,y2 = sorted((y1,ey))
        if x2-x1 >= 3 and y2-y1 >= 3:
            self.selection = (x1,y1,x2,y2)
        self.start = None
        self.render_preview()
        if self.selection:
            self.status.set("已框选区域。点击“AI 智能修复并保存”。")

    def clear_selection(self):
        self.selection = None
        self.render_preview()
        self.status.set("已清除选区。")

    def start_process(self):
        if self.source_frame is None:
            messagebox.showinfo("提示","请先打开图片。"); return
        if not self.selection:
            messagebox.showinfo("提示","请先框选需要修复的区域。"); return
        out = filedialog.asksaveasfilename(defaultextension=".png",
            initialfile=os.path.splitext(os.path.basename(self.path))[0]+"_AI修复.png",
            filetypes=[("PNG 图片","*.png"),("JPG 图片","*.jpg")])
        if not out: return
        threading.Thread(target=self.process_worker,args=(out,),daemon=True).start()

    def process_worker(self, out):
        try:
            import onnxruntime as ort
            model = ensure_model(self.set_status)
            self.set_status("正在加载 LaMa AI 模型，请稍候……")
            if self.session is None:
                opts = ort.SessionOptions()
                opts.intra_op_num_threads = 2
                opts.inter_op_num_threads = 1
                self.session = ort.InferenceSession(str(model), sess_options=opts, providers=["CPUExecutionProvider"])
            self.set_status("AI 正在修复图片，请稍候……旧电脑可能需要几分钟。")
            result = lama_inpaint(self.source_frame, self.selection, self.session)
            if not cv2.imwrite(out, result):
                raise RuntimeError("保存失败，请换一个保存位置。")
            self.root.after(0,lambda: self.finish("AI 修复完成，已保存：\n"+out))
        except Exception as exc:
            self.root.after(0,lambda e=str(exc): self.fail(e))

    def finish(self,msg):
        self.status.set(msg)
        messagebox.showinfo("完成",msg)

    def fail(self,msg):
        self.status.set("处理失败。")
        messagebox.showerror("处理失败", "AI 修复失败：\n"+msg+"\n\n请检查网络（首次下载模型时）或把错误内容发给助手。")

if __name__ == "__main__":
    root=tk.Tk()
    app=WatermarkTool(root)
    root.mainloop()
