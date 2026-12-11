# Blood Strike asset viewer. Needs BS_MPK_Ekstraktor1.py and convertir_texturas.py beside it.
import os, sys, math, queue, threading
import tkinter as tk
from tkinter import ttk, filedialog
from PIL import Image, ImageDraw, ImageTk
import texture2ddecoder
import convertir_texturas as tex
import malla
import BS_MPK_Ekstraktor1 as mpk

KINDS = ('Todos', 'Textura', 'Malla 3D', 'MESSIAH', 'OBJ', 'Otro')

def kind_of(path):
    if path.lower().endswith('.obj'): return 'OBJ'
    try:
        with open(path, 'rb') as f: head = f.read(4096)
    except OSError: return 'Otro'
    if head[:5] == b'\x02\x02\x02\x01\x01': return 'Textura'
    if head[:8] == b'.MESSIAH': return 'Malla 3D' if b'P3F' in head or b'P4H' in head or b'P3H' in head or b'P4F' in head else 'MESSIAH'
    return 'Otro'

class Out:
    def __init__(self, q): self.q = q
    def write(self, s):
        if s.strip() and not s.startswith('\r'): self.q.put(s.strip())
    def flush(self): pass

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Visor BS - version 4 (solido)'); self.geometry('1200x720')
        self.q, self.paths, self.image, self.verts = queue.Queue(), {}, None, []
        self.mesh, self.dragging = None, False
        self.rx, self.ry, self.zoom, self.busy = 0.0, 0.0, 1.0, False
        sys.stdout = sys.stderr = Out(self.q)
        bar = ttk.Frame(self); bar.pack(fill='x')
        for text, cmd in (('Abrir carpeta', self.open_folder), ('Extraer MPK', self.extract), ('Exportar PNG/OBJ', self.export)):
            ttk.Button(bar, text=text, command=cmd).pack(side='left', padx=2, pady=2)
        self.kind = ttk.Combobox(bar, values=KINDS, state='readonly', width=10); self.kind.set('Todos')
        self.kind.pack(side='left', padx=8); self.kind.bind('<<ComboboxSelected>>', lambda e: self.list_files())
        self.mode = tk.StringVar(value='Solido')
        for name in ('Wireframe', 'Solido', 'Solido + Wire'):
            ttk.Radiobutton(bar, text=name, value=name, variable=self.mode, command=self.draw, style='Toolbutton').pack(side='left')
        self.bind('<KeyPress-z>', self.next_mode)
        main = ttk.PanedWindow(self, orient='horizontal'); main.pack(fill='both', expand=True)
        left = ttk.PanedWindow(main, orient='vertical'); main.add(left, weight=1)
        self.tree = ttk.Treeview(left, show='tree'); left.add(self.tree, weight=2)
        self.files = tk.Listbox(left, exportselection=False); left.add(self.files, weight=3)
        self.log = tk.Listbox(left, height=6); left.add(self.log, weight=1)
        self.view = tk.Canvas(main, bg='#c9ddf2', highlightthickness=0); main.add(self.view, weight=4)
        self.tree.bind('<<TreeviewOpen>>', lambda e: self.fill(self.tree.focus()))
        self.tree.bind('<<TreeviewSelect>>', lambda e: self.list_files())
        self.files.bind('<<ListboxSelect>>', lambda e: self.show())
        self.view.bind('<Configure>', lambda e: self.draw())
        self.view.bind('<ButtonPress-1>', lambda e: setattr(self, 'last', (e.x, e.y)))
        self.view.bind('<B1-Motion>', self.rotate)
        self.view.bind('<ButtonRelease-1>', lambda e: (setattr(self, 'dragging', False), self.draw()))
        self.view.bind('<MouseWheel>', lambda e: self.wheel(1.15 if e.delta > 0 else 0.87))
        self.after(100, self.poll)

    def poll(self):
        while not self.q.empty():
            self.log.insert('end', self.q.get()); self.log.see('end')
        self.after(100, self.poll)

    def open_folder(self, folder=None):
        folder = folder or filedialog.askdirectory()
        if not folder: return
        self.tree.delete(*self.tree.get_children()); self.paths = {}
        node = self.add('', folder); self.fill(node)
        self.tree.item(node, open=True); self.tree.selection_set(node)

    def add(self, parent, path):
        node = self.tree.insert(parent, 'end', text=os.path.basename(path) or path)
        self.paths[node] = path
        try:
            if any(e.is_dir() for e in os.scandir(path)): self.tree.insert(node, 'end', text='...')
        except OSError: pass
        return node

    def fill(self, node):
        kids = self.tree.get_children(node)
        if len(kids) == 1 and kids[0] not in self.paths:
            self.tree.delete(kids[0])
            for e in sorted(os.scandir(self.paths[node]), key=lambda e: e.name):
                if e.is_dir(): self.add(node, e.path)

    def list_files(self):
        sel = self.tree.selection()
        if not sel: return
        self.folder, want = self.paths[sel[0]], self.kind.get()
        self.files.delete(0, 'end')
        if want == 'Malla 3D':     # search subfolders too
            names = [os.path.relpath(os.path.join(r, n), self.folder) for r, _, fs in os.walk(self.folder) for n in fs]
        else:
            names = os.listdir(self.folder)
        for name in sorted(names):
            path = os.path.join(self.folder, name)
            if os.path.isfile(path) and (want == 'Todos' or kind_of(path) == want):
                self.files.insert('end', name)
        print(f'{self.files.size()} archivos ({want})')

    def show(self):
        sel = self.files.curselection()
        if not sel: return
        path = os.path.join(self.folder, self.files.get(sel[0]))
        self.image, self.verts, self.text, self.mesh = None, [], '', None
        try:
            kind = kind_of(path)
            if kind == 'Textura':
                with open(path, 'rb') as f: w, h, data = tex.largest_level(f.read())
                self.image = Image.frombytes('RGBA', (w, h), texture2ddecoder.decode_bc7(data, w, h), 'raw', 'BGRA').convert('RGB')
            elif kind == 'OBJ': self.load_obj(path)
            elif kind == 'Malla 3D' and (mesh := malla.load_mesh(path)):
                self.mesh = mesh
                verts, _, tris = mesh
                self.set_mesh(verts, {tuple(sorted(e)) for a, b, c in tris for e in ((a, b), (b, c), (c, a))}, tris)
                print(f'Vertices: {len(verts)}  Caras: {len(tris)}')
            else:
                with open(path, 'rb') as f: d = f.read(512)
                self.text = f'{kind}: {os.path.getsize(path)} bytes - sin vista previa para este tipo\n\n' + '\n'.join(
                    d[i:i+16].hex(' ').ljust(50) + ''.join(chr(c) if 31 < c < 127 else '.' for c in d[i:i+16])
                    for i in range(0, len(d), 16))
        except Exception as e:
            self.text = f'No se pudo abrir: {e}'
        self.draw()

    def load_obj(self, path):
        verts, edges, faces = [], set(), []
        with open(path, errors='ignore') as f:
            for line in f:
                p = line.split()
                if p[:1] == ['v']: verts.append(tuple(map(float, p[1:4])))
                elif p[:1] == ['f']:
                    ids = [int(x.split('/')[0]) for x in p[1:]]
                    ids = [i - 1 if i > 0 else len(verts) + i for i in ids]
                    faces += [(ids[0], ids[i], ids[i + 1]) for i in range(1, len(ids) - 1)]
                    edges.update(tuple(sorted(e)) for e in zip(ids, ids[1:] + ids[:1]))
        self.set_mesh(verts, edges, faces)
        print(f'Vertices: {len(verts)}  Aristas: {len(edges)}')

    def set_mesh(self, verts, edges, faces):
        self.faces = faces
        lo, hi = [min(c) for c in zip(*verts)], [max(c) for c in zip(*verts)]
        size = max(h - l for l, h in zip(lo, hi)) or 1
        self.verts = [tuple((v[i] - (lo[i] + hi[i]) / 2) / size for i in range(3)) for v in verts]
        self.edges, self.rx, self.ry, self.zoom = list(edges), 0.3, 0.6, 1.0
        self.dragging = False

    def draw(self):
        c = self.view; c.delete('all')
        w, h = max(c.winfo_width(), 50), max(c.winfo_height(), 50)
        if self.image:
            im = self.image.copy(); im.thumbnail((w, h))
            self.photo = ImageTk.PhotoImage(im); c.create_image(w / 2, h / 2, image=self.photo)
        elif self.verts:
            ca, sa, cb, sb = math.cos(self.ry), math.sin(self.ry), math.cos(self.rx), math.sin(self.rx)
            k = min(w, h) * 0.85 * self.zoom
            cam = []                      # rotated vertices; third value is depth
            for x, y, z in self.verts:
                x, z = x * ca + z * sa, z * ca - x * sa
                cam.append((x, y * cb - z * sb, y * sb + z * cb))
            pts = [(w / 2 + x * k, h / 2 - y * k) for x, y, _ in cam]
            if self.mode.get() == 'Wireframe' or not self.faces:
                step = max(1, len(self.edges) // 3000) if self.dragging else 1
                for a, b in self.edges[::step]: c.create_line(*pts[a], *pts[b], fill='#666')
            else:
                self.photo = ImageTk.PhotoImage(self.solid(w, h, cam, pts))
                c.create_image(0, 0, anchor='nw', image=self.photo)
        else:
            c.create_text(10, 10, anchor='nw', font='TkFixedFont', text=getattr(self, 'text', 'Abre una carpeta.'))

    def solid(self, w, h, cam, pts):
        im = Image.new('RGB', (w, h), '#3d3d3d')
        pen = ImageDraw.Draw(im)
        wire = '#202020' if self.mode.get() == 'Solido + Wire' and not self.dragging else None
        # painter's algorithm: far faces first
        for a, b, c in sorted(self.faces, key=lambda f: cam[f[0]][2] + cam[f[1]][2] + cam[f[2]][2]):
            p, q, r = cam[a], cam[b], cam[c]
            ux, uy, uz = q[0] - p[0], q[1] - p[1], q[2] - p[2]
            vx, vy, vz = r[0] - p[0], r[1] - p[1], r[2] - p[2]
            nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
            n = math.sqrt(nx * nx + ny * ny + nz * nz) or 1
            if nz < 0: nx, ny, nz = -nx, -ny, -nz       # light both sides
            shade = int(55 + 160 * max(0.0, (0.35 * nx + 0.5 * ny + 0.79 * nz) / n))
            pen.polygon((pts[a], pts[b], pts[c]), fill=(shade, shade, shade), outline=wire)
        return im

    def next_mode(self, event=None):
        names = ('Wireframe', 'Solido', 'Solido + Wire')
        self.mode.set(names[(names.index(self.mode.get()) + 1) % 3]); self.draw()

    def rotate(self, e):
        if self.verts:
            self.ry += (e.x - self.last[0]) / 100; self.rx += (e.y - self.last[1]) / 100
            self.last, self.dragging = (e.x, e.y), True; self.draw()

    def wheel(self, factor):
        self.zoom *= factor; self.draw()

    def export(self):
        if self.mesh:
            path = filedialog.asksaveasfilename(defaultextension='.obj', filetypes=[('OBJ', '*.obj')])
            if path: malla.save_obj(path, *self.mesh); print('Guardado: ' + path)
            return
        if not self.image: return print('Selecciona una textura o malla primero.')
        path = filedialog.asksaveasfilename(defaultextension='.png', filetypes=[('PNG', '*.png')])
        if path: self.image.save(path); print('Guardado: ' + path)

    def extract(self):
        if self.busy: return print('Ya hay una extraccion en curso.')
        info = filedialog.askopenfilename(title='Elige el .mpkinfo', filetypes=[('mpkinfo', '*.mpkinfo')])
        if not info: return
        dest = filedialog.askdirectory(title='Donde crear la carpeta de salida')
        if not dest: return
        base = os.path.splitext(info)[0]
        out = os.path.join(dest, os.path.basename(base) + '_extracted')
        if os.path.exists(out): return print('Ya existe: ' + out)
        self.busy = True
        def work():
            try:
                print('Extrayendo, espera...')
                mpk.resolve_files(out, mpk.extract_archive(base, info, out))
                print('Listo: ' + out + ' (usa Abrir carpeta)')
            except (Exception, SystemExit) as e: print(f'ERROR: {e}')
            finally: self.busy = False
        threading.Thread(target=work, daemon=True).start()

if __name__ == '__main__':
    App().mainloop()
