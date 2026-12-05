"""运行此文件启动存档备份工具。"""
import json
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from PIL import Image, ImageGrab, ImageTk

import backup_core as core

CONFIG = (Path(sys.executable) if getattr(sys, 'frozen', False)
          else Path(__file__).resolve()).with_name('settings.json')


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('游戏存档备份工具')
        self.geometry('720x240')
        self.minsize(620, 240)
        self.busy = False
        self.protocol('WM_DELETE_WINDOW', self.close)
        try:
            config = json.loads(CONFIG.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            config = {}
        self.target = tk.StringVar(value=config.get('target', ''))
        self.storage = tk.StringVar(value=config.get('storage', ''))
        frame = ttk.Frame(self, padding=20)
        frame.pack(fill='both', expand=True)
        frame.columnconfigure(1, weight=1)
        for row, (label, variable) in enumerate([('备份目标路径', self.target), ('保存路径', self.storage)]):
            ttk.Label(frame, text=label).grid(row=row, column=0, padx=(0, 12), pady=8)
            ttk.Entry(frame, textvariable=variable).grid(row=row, column=1, sticky='ew')
            ttk.Button(frame, text='选择目录', command=lambda v=variable: self.browse(v)).grid(row=row, column=2, padx=(10, 0))
        buttons = ttk.Frame(frame)
        buttons.grid(row=2, column=0, columnspan=3, pady=15)
        ttk.Button(buttons, text='保存', command=self.save_dialog).pack(side='left', padx=12)
        ttk.Button(buttons, text='加载', command=self.load_dialog).pack(side='left', padx=12)
        self.status = tk.StringVar(value='加载会替换实际存档；加载前自动备份保留最近一次。')
        ttk.Label(frame, textvariable=self.status).grid(row=3, column=0, columnspan=3)

    def browse(self, variable):
        path = filedialog.askdirectory(parent=self)
        if path:
            variable.set(path)

    def remember(self):
        CONFIG.write_text(json.dumps({'target': self.target.get(), 'storage': self.storage.get()}, ensure_ascii=False, indent=2), encoding='utf-8')

    def close(self):
        if self.busy:
            messagebox.showinfo('正在处理', '请等待当前操作完成。', parent=self)
            return
        try:
            self.remember()
        except OSError as exc:
            messagebox.showerror('配置保存失败', str(exc), parent=self)
        self.destroy()

    def checked_paths(self):
        try:
            result = core.paths(self.target.get(), self.storage.get())
            self.remember()
            return result
        except Exception as exc:
            messagebox.showerror('路径错误', str(exc), parent=self)

    def dialog(self, title):
        window = tk.Toplevel(self)
        window.title(title)
        window.geometry('620x440')
        window.transient(self)
        window.grab_set()
        return window

    def run_task(self, window, action, success):
        self.busy = True
        self.status.set('正在处理，请勿关闭游戏存档目录或修改其中的文件……')
        window.destroy()
        guard = self.dialog('正在处理')
        guard.geometry('420x110')
        ttk.Label(guard, text='正在复制存档，请稍候……', padding=25).pack()
        guard.protocol('WM_DELETE_WINDOW', lambda: None)
        outcome = []
        def work():
            try:
                action()
                outcome.append(None)
            except Exception as exc:
                outcome.append(exc)
        threading.Thread(target=work, daemon=True).start()
        def poll():
            if not outcome:
                self.after(100, poll)
                return
            guard.destroy()
            self.busy = False
            self.status.set('就绪')
            if outcome[0] is None:
                messagebox.showinfo('完成', success, parent=self)
            else:
                messagebox.showerror('操作失败', str(outcome[0]), parent=self)
        self.after(100, poll)

    def save_dialog(self):
        values = self.checked_paths()
        if not values:
            return
        target, storage = values
        window = self.dialog('保存存档')
        frame = ttk.Frame(window, padding=20)
        frame.pack(fill='both', expand=True)
        ttk.Label(frame, text='存档名').pack(anchor='w')
        name = tk.StringVar(value=core.timestamp())
        ttk.Entry(frame, textvariable=name).pack(fill='x', pady=(5, 15))
        ttk.Label(frame, text='描述信息').pack(anchor='w')
        description = tk.Text(frame, height=10, wrap='word')
        description.pack(fill='both', expand=True, pady=5)
        ttk.Label(frame, text='确认保存时隐藏本工具并截取全屏（最大 640×360）').pack(anchor='w')
        def confirm():
            value = name.get()
            try:
                core.validate_name(value)
            except ValueError as exc:
                messagebox.showerror('存档名错误', str(exc), parent=window)
                return
            exists = (storage / value).exists()
            if exists and not messagebox.askyesno('覆盖确认', f'存档“{value}”已存在，是否覆盖？', parent=window):
                return
            text = description.get('1.0', 'end-1c')
            self.busy = True
            window.grab_release()
            window.withdraw()
            self.withdraw()
            def capture():
                image, error = None, None
                try:
                    image = ImageGrab.grab(all_screens=True)
                except Exception as exc:
                    error = exc
                finally:
                    self.deiconify()
                    window.deiconify()
                    window.grab_set()
                    self.busy = False
                if error is not None:
                    if not messagebox.askyesno('截图失败', f'{error}\n是否仅保存文字备注和存档？', parent=window):
                        return
                self.run_task(window, lambda: core.save_backup(target, storage, value, text, overwrite=exists, image=image),
                              '存档备份完成。' + ('已保存全屏截图。' if image is not None else '未添加图片备注。'))
            self.after(500, capture)
        ttk.Button(frame, text='确认保存', command=confirm).pack(pady=10)

    def load_dialog(self):
        values = self.checked_paths()
        if not values:
            return
        target, storage = values
        try:
            backups = core.list_backups(storage)
        except OSError as exc:
            messagebox.showerror('读取失败', str(exc), parent=self)
            return
        window = self.dialog('加载存档')
        window.geometry('900x600')
        frame = ttk.Frame(window, padding=15)
        frame.pack(fill='both', expand=True)
        preview_frame = ttk.LabelFrame(frame, text='图片备注', padding=8)
        preview_frame.pack(side='right', fill='both', padx=(15, 0))
        preview = ttk.Label(preview_frame, text='请选择存档', anchor='center')
        preview.pack(fill='both', expand=True)
        left = ttk.Frame(frame)
        left.pack(side='left', fill='both', expand=True)
        frame = left
        ttk.Label(frame, text='选择存档' if backups else '暂无可用存档').pack(anchor='w')
        listing = tk.Listbox(frame, height=8, exportselection=False)
        listing.pack(fill='both', expand=True, pady=5)
        for folder, description in backups:
            listing.insert('end', f'{folder.name}（{core.summary(description)}）')
        ttk.Label(frame, text='完整描述').pack(anchor='w')
        detail = tk.Text(frame, height=6, wrap='word', state='disabled')
        detail.pack(fill='both', expand=True)
        def selected(event=None):
            selection = listing.curselection()
            detail.configure(state='normal')
            detail.delete('1.0', 'end')
            preview.configure(image='', text='无图片备注')
            preview.image = None
            if selection:
                detail.insert('1.0', backups[selection[0]][1])
                image_path = backups[selection[0]][0] / 'preview.jpg'
                if image_path.is_file():
                    try:
                        with Image.open(image_path) as picture:
                            picture.thumbnail((480, 360))
                            photo = ImageTk.PhotoImage(picture)
                        preview.configure(image=photo, text='')
                        preview.image = photo
                    except Exception:
                        preview.configure(text='图片损坏或无法读取')
            detail.configure(state='disabled')
        listing.bind('<<ListboxSelect>>', selected)
        def confirm():
            selection = listing.curselection()
            if not selection:
                messagebox.showinfo('请选择', '请先选择一个存档。', parent=window)
                return
            backup = backups[selection[0]][0]
            if messagebox.askyesno('确认加载', f'加载“{backup.name}”并替换当前实际存档？\n加载前将自动备份当前存档。', parent=window):
                self.run_task(window, lambda: core.load_backup(target, storage, backup), '存档加载完成。')
        ttk.Button(frame, text='确认加载', command=confirm).pack(pady=10)


if __name__ == '__main__':
    App().mainloop()
