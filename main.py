import os
import threading
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk
import cv2
import numpy as np

APP_NAME = "本地图片视频修复工具"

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
        self.rect_id = None
        self.selection = None

        top = ttk.Frame(root, padding=10)
        top.pack(fill="x")
        ttk.Button(top, text="打开图片 / 视频", command=self.open_file).pack(side="left")
        ttk.Button(top, text="清除选区", command=self.clear_selection).pack(side="left", padx=8)
        ttk.Button(top, text="开始处理并导出", command=self.start_process).pack(side="left")
        self.method = tk.StringVar(value="TELEA")
        ttk.Label(top, text="修复算法：").pack(side="left", padx=(20, 4))
        ttk.Combobox(top, textvariable=self.method, values=["TELEA", "NS"], width=9, state="readonly").pack(side="left")

        self.canvas = tk.Canvas(root, bg="#20242b", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        self.canvas.bind("<ButtonPress-1>", self.mouse_down)
        self.canvas.bind("<B1-Motion>", self.mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self.mouse_up)
        self.canvas.bind("<Configure>", lambda e: self.render_preview())

        self.status = tk.StringVar(value="请打开一张图片或一个视频，然后用鼠标拖动框选需要修复的水印区域。")
        ttk.Label(root, textvariable=self.status, padding=8, wraplength=950).pack(fill="x")

    def open_file(self):
        path = filedialog.askopenfilename(
            title="选择图片或视频",
            filetypes=[("支持的媒体", "*.png *.jpg *.jpeg *.bmp *.webp *.mp4 *.mov *.mkv *.avi *.m4v"),
                       ("所有文件", "*.*")]
        )
        if not path:
            return
        ext = os.path.splitext(path)[1].lower()
        self.path = path
        self.selection = None
        if ext in [".png", ".jpg", ".jpeg", ".bmp", ".webp"]:
            self.kind = "image"
            bgr = cv2.imread(path, cv2.IMREAD_COLOR)
            if bgr is None:
                messagebox.showerror("无法打开", "图片读取失败。")
                return
            self.source_frame = bgr
        else:
            self.kind = "video"
            cap = cv2.VideoCapture(path)
            ok, frame = cap.read()
            cap.release()
            if not ok:
                messagebox.showerror("无法打开", "视频读取失败或格式不受支持。")
                return
            self.source_frame = frame
        self.render_preview()
        self.status.set(f"已打开：{os.path.basename(path)}。请在预览图上拖动鼠标框选水印区域。")

    def render_preview(self):
        if self.source_frame is None:
            return
        self.canvas.delete("all")
        h, w = self.source_frame.shape[:2]
        cw = max(self.canvas.winfo_width(), 10)
        ch = max(self.canvas.winfo_height(), 10)
        self.scale = min(cw / w, ch / h)
        nw, nh = int(w * self.scale), int(h * self.scale)
        self.offset_x = (cw - nw) // 2
        self.offset_y = (ch - nh) // 2
        rgb = cv2.cvtColor(self.source_frame, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(rgb).resize((nw, nh), Image.Resampling.LANCZOS)
        self.preview_photo = ImageTk.PhotoImage(img)
        self.canvas.create_image(self.offset_x, self.offset_y, image=self.preview_photo, anchor="nw")
        if self.selection:
            x1, y1, x2, y2 = self.selection
            self.rect_id = self.canvas.create_rectangle(
                self.offset_x + x1*self.scale, self.offset_y + y1*self.scale,
                self.offset_x + x2*self.scale, self.offset_y + y2*self.scale,
                outline="#ff4545", width=2
            )

    def canvas_to_image(self, x, y):
        h, w = self.source_frame.shape[:2]
        ix = int((x - self.offset_x) / self.scale)
        iy = int((y - self.offset_y) / self.scale)
        return max(0, min(w-1, ix)), max(0, min(h-1, iy))

    def mouse_down(self, event):
        if self.source_frame is None:
            return
        self.start = self.canvas_to_image(event.x, event.y)
        self.selection = None
        self.render_preview()

    def mouse_drag(self, event):
        if self.start is None:
            return
        end = self.canvas_to_image(event.x, event.y)
        x1, y1 = self.start
        x2, y2 = end
        self.canvas.delete("selection")
        self.canvas.create_rectangle(
            self.offset_x + min(x1,x2)*self.scale, self.offset_y + min(y1,y2)*self.scale,
            self.offset_x + max(x1,x2)*self.scale, self.offset_y + max(y1,y2)*self.scale,
            outline="#ff4545", width=2, tags="selection"
        )

    def mouse_up(self, event):
        if self.start is None:
            return
        end = self.canvas_to_image(event.x, event.y)
        x1, y1 = self.start
        x2, y2 = end
        x1, x2 = sorted((x1, x2))
        y1, y2 = sorted((y1, y2))
        if x2-x1 >= 3 and y2-y1 >= 3:
            self.selection = (x1, y1, x2, y2)
        self.start = None
        self.render_preview()
        if self.selection:
            self.status.set(f"已选择区域：{self.selection}。确认范围后点击“开始处理并导出”。")

    def clear_selection(self):
        self.selection = None
        self.render_preview()
        self.status.set("已清除选区。")

    def inpaint(self, frame, rect):
        x1, y1, x2, y2 = rect
        mask = np.zeros(frame.shape[:2], dtype=np.uint8)
        # Slightly expand mask to cover watermark edges and antialiasing.
        pad = max(2, int(min(frame.shape[:2]) * 0.002))
        xa, ya = max(0, x1-pad), max(0, y1-pad)
        xb, yb = min(frame.shape[1], x2+pad), min(frame.shape[0], y2+pad)
        mask[ya:yb, xa:xb] = 255
        algo = cv2.INPAINT_TELEA if self.method.get() == "TELEA" else cv2.INPAINT_NS
        return cv2.inpaint(frame, mask, 5, algo)

    def start_process(self):
        if not self.path or self.source_frame is None:
            messagebox.showinfo("提示", "请先打开图片或视频。")
            return
        if not self.selection:
            messagebox.showinfo("提示", "请先用鼠标框选水印区域。")
            return
        if self.kind == "image":
            default = os.path.splitext(self.path)[0] + "_修复.png"
            out = filedialog.asksaveasfilename(defaultextension=".png",
                initialfile=os.path.basename(default),
                filetypes=[("PNG 图片", "*.png"), ("JPG 图片", "*.jpg")])
        else:
            default = os.path.splitext(self.path)[0] + "_修复.mp4"
            out = filedialog.asksaveasfilename(defaultextension=".mp4",
                initialfile=os.path.basename(default),
                filetypes=[("MP4 视频", "*.mp4")])
        if not out:
            return
        self.status.set("正在处理，请稍候……")
        threading.Thread(target=self.process_worker, args=(out,), daemon=True).start()

    def process_worker(self, out):
        try:
            if self.kind == "image":
                result = self.inpaint(self.source_frame, self.selection)
                if not cv2.imwrite(out, result):
                    raise RuntimeError("图片保存失败。")
                self.root.after(0, lambda: self.finish(f"图片处理完成：{out}"))
            else:
                self.process_video(out)
        except Exception as exc:
            self.root.after(0, lambda e=str(exc): self.fail(e))

    def process_video(self, out):
        cap = cv2.VideoCapture(self.path)
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        temp = out[:-4] + "_silent_temp.mp4" if out.lower().endswith(".mp4") else out + "_silent_temp.mp4"
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(temp, fourcc, fps, (width, height))
        if not writer.isOpened():
            cap.release()
            raise RuntimeError("无法创建视频文件，请尝试另一个保存位置。")
        count = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            writer.write(self.inpaint(frame, self.selection))
            count += 1
            if count % 30 == 0:
                pct = (count / total * 100) if total > 0 else 0
                self.root.after(0, lambda p=pct, c=count: self.status.set(f"正在处理视频：{c} 帧（约 {p:.1f}%）"))
        cap.release()
        writer.release()

        # Try to mux the original audio back into the processed video.
        try:
            import imageio_ffmpeg
            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
            cmd = [ffmpeg, "-y", "-i", temp, "-i", self.path,
                   "-map", "0:v:0", "-map", "1:a:0?", "-c:v", "copy",
                   "-c:a", "aac", "-shortest", out]
            subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
            os.remove(temp)
            note = "视频处理完成，已尝试保留原音频。"
        except Exception:
            if os.path.exists(out):
                os.remove(out)
            os.replace(temp, out)
            note = "视频处理完成。当前环境无法合并原音频，导出文件可能没有声音。"
        self.root.after(0, lambda: self.finish(f"{note}\n保存位置：{out}"))

    def finish(self, message):
        self.status.set(message)
        messagebox.showinfo("完成", message)

    def fail(self, message):
        self.status.set("处理失败。")
        messagebox.showerror("处理失败", message)

if __name__ == "__main__":
    root = tk.Tk()
    app = WatermarkTool(root)
    root.mainloop()