import os, threading, subprocess, tempfile
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import cv2
import numpy as np
from PIL import Image, ImageTk

class VideoWatermarkTool:
    """Experimental OCR-assisted video watermark cleanup. User confirms detected text."""
    def __init__(self, parent, ensure_model, lama_inpaint):
        self.parent, self.ensure_model, self.lama_inpaint = parent, ensure_model, lama_inpaint
        self.win = tk.Toplevel(parent)
        self.win.title("视频自动识别水印（实验功能）")
        self.win.geometry("760x560")
        self.path = None
        self.reader = None
        self.detections = []
        self.selected = []
        bar = ttk.Frame(self.win, padding=10); bar.pack(fill="x")
        ttk.Button(bar, text="打开视频", command=self.open_video).pack(side="left")
        ttk.Button(bar, text="识别文字水印", command=self.detect).pack(side="left", padx=8)
        ttk.Button(bar, text="开始修复并导出", command=self.export).pack(side="left")
        self.info = tk.StringVar(value="先打开视频，再点击“识别文字水印”。")
        ttk.Label(self.win, textvariable=self.info, wraplength=720).pack(fill="x", padx=10, pady=8)
        self.preview = ttk.Label(self.win); self.preview.pack(padx=10, pady=5)
        ttk.Label(self.win, text="勾选要清除的识别结果（请勿勾选字幕或正常文字）：").pack(anchor="w", padx=10)
        self.listbox = tk.Listbox(self.win, selectmode="multiple", height=9)
        self.listbox.pack(fill="both", expand=True, padx=10, pady=8)

    def open_video(self):
        p = filedialog.askopenfilename(parent=self.win, filetypes=[("视频", "*.mp4 *.mov *.mkv *.avi"), ("所有文件", "*.*")])
        if not p: return
        self.path = p
        cap = cv2.VideoCapture(p); ok, frame = cap.read(); cap.release()
        if not ok:
            messagebox.showerror("错误", "无法读取这个视频。", parent=self.win); return
        h,w = frame.shape[:2]; scale=min(700/w,260/h)
        rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)
        img=Image.fromarray(rgb).resize((int(w*scale),int(h*scale)))
        self.photo=ImageTk.PhotoImage(img); self.preview.configure(image=self.photo)
        self.info.set(f"已打开：{os.path.basename(p)}。自动识别目前针对画面中的文字水印。")

    def detect(self):
        if not self.path:
            messagebox.showinfo("提示","请先打开视频。",parent=self.win); return
        self.info.set("正在加载文字识别模型并扫描视频开头片段……首次使用需要联网下载 OCR 模型。")
        threading.Thread(target=self._detect_worker, daemon=True).start()

    def _detect_worker(self):
        try:
            import easyocr
            if self.reader is None:
                self.reader=easyocr.Reader(['ch_sim','en'], gpu=False, model_storage_directory=str(Path(os.environ.get("LOCALAPPDATA",str(Path.home()))) / "WatermarkRepair" / "ocr_models"))
            cap=cv2.VideoCapture(self.path); fps=cap.get(cv2.CAP_PROP_FPS) or 25
            found={}
            # Sample one frame per second, up to 20 seconds, to discover persistent text overlays.
            for sec in range(20):
                cap.set(cv2.CAP_PROP_POS_MSEC, sec*1000)
                ok, frame=cap.read()
                if not ok: break
                h,w=frame.shape[:2]
                for poly, txt, conf in self.reader.readtext(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)):
                    if conf < 0.35 or len(txt.strip()) < 1: continue
                    pts=np.array(poly).astype(int); x1=max(0,int(pts[:,0].min())); y1=max(0,int(pts[:,1].min()))
                    x2=min(w,int(pts[:,0].max())); y2=min(h,int(pts[:,1].max()))
                    if x2-x1 < 5 or y2-y1 < 5: continue
                    # Merge repeated detections at approximately the same screen location.
                    key=(round(x1/w,2),round(y1/h,2),round(x2/w,2),round(y2/h,2))
                    if key not in found: found[key]={"text":txt,"box":(x1,y1,x2,y2),"count":0}
                    found[key]["count"]+=1
            cap.release()
            self.detections=sorted(found.values(),key=lambda d:d["count"],reverse=True)
            self.win.after(0,self._show_detections)
        except Exception as e:
            self.win.after(0,lambda: messagebox.showerror("识别失败",str(e),parent=self.win))

    def _show_detections(self):
        self.listbox.delete(0,"end")
        for d in self.detections:
            x1,y1,x2,y2=d["box"]
            self.listbox.insert("end",f'{d["text"]}  |  位置 {x1},{y1}-{x2},{y2}  |  出现 {d["count"]} 次')
        self.info.set(f"识别到 {len(self.detections)} 组文字候选。请勾选真正的水印；OCR 可能把字幕、招牌识别为文字。")

    def export(self):
        if not self.path or not self.detections:
            messagebox.showinfo("提示","请先打开视频并完成文字识别。",parent=self.win); return
        ids=list(self.listbox.curselection())
        if not ids:
            messagebox.showinfo("提示","请勾选要清除的水印文字。",parent=self.win); return
        out=filedialog.asksaveasfilename(parent=self.win,defaultextension=".mp4",
            initialfile=Path(self.path).stem+"_AI修复.mp4",filetypes=[("MP4 视频","*.mp4")])
        if not out:return
        chosen=[self.detections[i]["box"] for i in ids]
        self.info.set("开始逐帧修复。CPU 处理视频会很慢，请耐心等待。")
        threading.Thread(target=self._process,args=(out,chosen),daemon=True).start()

    def _process(self,out,boxes):
        tmp=None
        try:
            import onnxruntime as ort
            model=self.ensure_model()
            opts=ort.SessionOptions(); opts.intra_op_num_threads=2; opts.inter_op_num_threads=1
            session=ort.InferenceSession(str(model),sess_options=opts,providers=["CPUExecutionProvider"])
            cap=cv2.VideoCapture(self.path)
            fps=cap.get(cv2.CAP_PROP_FPS) or 25; w=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); h=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            fd,tmp=tempfile.mkstemp(suffix=".mp4"); os.close(fd)
            writer=cv2.VideoWriter(tmp,cv2.VideoWriter_fourcc(*"mp4v"),fps,(w,h))
            total=max(1,int(cap.get(cv2.CAP_PROP_FRAME_COUNT))); n=0
            while True:
                ok,frame=cap.read()
                if not ok:break
                for b in boxes: frame=self.lama_inpaint(frame,b,session)
                writer.write(frame); n+=1
                if n%10==0:self.win.after(0,lambda n=n,t=total:self.info.set(f"正在修复视频：{n}/{t} 帧（{n*100//t}%）"))
            cap.release(); writer.release()
            # Mux the original audio back in when ffmpeg is available.
            try:
                import imageio_ffmpeg
                ffmpeg=imageio_ffmpeg.get_ffmpeg_exe()
                subprocess.run([ffmpeg,"-y","-i",tmp,"-i",self.path,"-map","0:v:0","-map","1:a?","-c:v","libx264","-preset","ultrafast","-crf","20","-c:a","aac","-shortest",out],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            except Exception:
                os.replace(tmp,out); tmp=None
                self.win.after(0,lambda:self.info.set("视频已导出，但未能合并原音频（请检查 ffmpeg 日志/格式）。"))
                return
            self.win.after(0,lambda:messagebox.showinfo("完成","视频修复完成，已尽量保留原声音：\n"+out,parent=self.win))
            self.win.after(0,lambda:self.info.set("处理完成。"))
        except Exception as e:
            self.win.after(0,lambda:messagebox.showerror("处理失败",str(e),parent=self.win))
        finally:
            if tmp and os.path.exists(tmp):
                try:os.remove(tmp)
                except OSError:pass
