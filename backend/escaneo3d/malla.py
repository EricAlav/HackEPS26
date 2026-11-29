"""Lectura y escritura de mallas 3D sin dependencias (solo numpy).

Formatos: OBJ (+ UV), GLB/glTF binario (+ UV y textura incrustada), PLY (ascii y
binario) y STL (ascii y binario). Lo que exportan Scaniverse y Polycam.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


@dataclass
class Malla:
    vertices: np.ndarray  # (N, 3) float64, en las unidades del fichero (metros en glTF/Scaniverse)
    caras: np.ndarray  # (M, 3) int64
    uv: np.ndarray | None = None  # (N, 2) float32, alineado con vertices
    textura: bytes | None = None  # JPG/PNG de la textura (si la hay)
    avisos: list[str] = field(default_factory=list)

    @property
    def n_vertices(self) -> int:
        return len(self.vertices)

    @property
    def n_caras(self) -> int:
        return len(self.caras)


# --------------------------------------------------------------------------- OBJ
def leer_obj(ruta: Path) -> Malla:
    """OBJ con v/vt/f. Si un vértice tiene varias UV (costuras), se duplica."""
    vs: list[bytes] = []
    vts: list[bytes] = []
    fs: list[bytes] = []
    mtllib = None
    for linea in ruta.read_bytes().splitlines():
        c = linea[:2]
        if c == b"v ":
            vs.append(linea[2:])
        elif c == b"vt":
            vts.append(linea[3:])
        elif c == b"f ":
            fs.append(linea[2:])
        elif linea.startswith(b"mtllib "):
            mtllib = linea[7:].strip().decode("utf-8", "replace")
    if not vs or not fs:
        raise ValueError("El OBJ no tiene vértices o caras")

    def tabla(lineas: list[bytes], cols: int) -> np.ndarray:
        toks = b" ".join(lineas).split()
        if len(toks) == cols * len(lineas):
            return np.array(toks, dtype=np.float64).reshape(-1, cols)
        return np.array([l.split()[:cols] for l in lineas], dtype=np.float64)  # columnas extra (color)

    V = tabla(vs, 3)
    VT = tabla(vts, 2) if vts else None

    # Caso rápido: todos triángulos con el mismo formato (v, v/t, v/t/n o v//n).
    muestra = fs[0].split()
    partes = muestra[0].count(b"/") + 1
    toks = b" ".join(fs).replace(b"//", b"/0/").replace(b"/", b" ").split()
    if len(muestra) == 3 and len(toks) == 3 * partes * len(fs):
        A = np.array(toks, dtype=np.int64).reshape(len(fs), 3, partes)
        F, FT = A[:, :, 0], (A[:, :, 1] if partes > 1 else np.zeros_like(A[:, :, 0]))
    else:  # polígonos: abanico
        iv, it = [], []
        for l in fs:
            p = [t.split(b"/") for t in l.split()]
            pv = [int(x[0]) for x in p]
            pt = [int(x[1]) if len(x) > 1 and x[1] else 0 for x in p]
            for k in range(1, len(pv) - 1):
                iv.append((pv[0], pv[k], pv[k + 1]))
                it.append((pt[0], pt[k], pt[k + 1]))
        F, FT = np.asarray(iv, dtype=np.int64), np.asarray(it, dtype=np.int64)
    F = np.where(F < 0, F + len(V) + 1, F) - 1  # índices negativos (relativos) y base 1

    uv = None
    if VT is not None and (FT > 0).all():
        FT = np.where(FT < 0, FT + len(VT) + 1, FT) - 1
        # Un vértice nuevo por cada par (v, vt) distinto.
        pares = np.stack([F.ravel(), FT.ravel()], axis=1)
        unicos, inv = np.unique(pares, axis=0, return_inverse=True)
        V = V[unicos[:, 0]]
        uv = VT[unicos[:, 1]].astype(np.float32)
        F = inv.reshape(-1, 3).astype(np.int64)

    textura = None
    if mtllib:
        mtl = ruta.parent / Path(mtllib).name
        if mtl.exists():
            for l in mtl.read_text("utf-8", "replace").splitlines():
                if l.strip().startswith("map_Kd"):
                    img = ruta.parent / Path(l.split(None, 1)[1].strip()).name
                    if img.exists():
                        textura = img.read_bytes()
    return Malla(V, F, uv, textura)


# --------------------------------------------------------------------------- GLB
_TIPOS = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_COMPS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def _mat_nodo(n: dict) -> np.ndarray:
    if "matrix" in n:
        return np.asarray(n["matrix"], dtype=np.float64).reshape(4, 4).T
    M = np.eye(4)
    if "scale" in n:
        M = np.diag([*n["scale"], 1.0]) @ M
    if "rotation" in n:
        x, y, z, w = n["rotation"]
        R = np.array([
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ])
        T = np.eye(4)
        T[:3, :3] = R
        M = T @ M
    if "translation" in n:
        T = np.eye(4)
        T[:3, 3] = n["translation"]
        M = T @ M
    return M


def leer_glb(ruta: Path) -> Malla:
    datos = ruta.read_bytes()
    magia, _version, _largo = struct.unpack_from("<4sII", datos, 0)
    if magia != b"glTF":
        raise ValueError("No es un GLB")
    pos = 12
    js, binario = None, b""
    while pos < len(datos):
        largo, tipo = struct.unpack_from("<II", datos, pos)
        trozo = datos[pos + 8 : pos + 8 + largo]
        if tipo == 0x4E4F534A:
            js = json.loads(trozo)
        elif tipo == 0x004E4942:
            binario = trozo
        pos += 8 + largo
    if js is None:
        raise ValueError("GLB sin JSON")

    def vista(i: int) -> bytes:
        bv = js["bufferViews"][i]
        ini = bv.get("byteOffset", 0)
        return binario[ini : ini + bv["byteLength"]]

    def accesor(i: int) -> np.ndarray:
        a = js["accessors"][i]
        bv = js["bufferViews"][a["bufferView"]]
        dt = np.dtype(_TIPOS[a["componentType"]])
        nc = _COMPS[a["type"]]
        ini = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        paso = bv.get("byteStride", 0) or dt.itemsize * nc
        crudo = np.frombuffer(binario, dtype=np.uint8, count=paso * (a["count"] - 1) + dt.itemsize * nc, offset=ini)
        if paso == dt.itemsize * nc:
            arr = crudo.view(dt).reshape(a["count"], nc)
        else:
            arr = np.lib.stride_tricks.as_strided(crudo, shape=(a["count"], nc * dt.itemsize), strides=(paso, 1))
            arr = np.ascontiguousarray(arr).view(dt).reshape(a["count"], nc)
        if a.get("normalized") and dt.kind in "iu":
            arr = arr.astype(np.float32) / np.iinfo(dt).max
        return arr

    # Matrices de mundo de cada malla (recorriendo la escena).
    mats: list[tuple[int, np.ndarray]] = []
    nodos = js.get("nodes", [])

    def recorrer(i: int, padre: np.ndarray) -> None:
        M = padre @ _mat_nodo(nodos[i])
        if "mesh" in nodos[i]:
            mats.append((nodos[i]["mesh"], M))
        for h in nodos[i].get("children", []):
            recorrer(h, M)

    escena = js.get("scenes", [{}])[js.get("scene", 0)] if js.get("scenes") else {"nodes": list(range(len(nodos)))}
    for i in escena.get("nodes", []):
        recorrer(i, np.eye(4))
    if not mats:
        mats = [(i, np.eye(4)) for i in range(len(js.get("meshes", [])))]

    Vs, Fs, UVs, textura = [], [], [], None
    base = 0
    con_uv = True
    for im, M in mats:
        for prim in js["meshes"][im]["primitives"]:
            if prim.get("mode", 4) != 4:
                continue
            P = accesor(prim["attributes"]["POSITION"]).astype(np.float64)
            P = P @ M[:3, :3].T + M[:3, 3]
            if "indices" in prim:
                I = accesor(prim["indices"]).astype(np.int64).reshape(-1, 3)
            else:
                I = np.arange(len(P), dtype=np.int64).reshape(-1, 3)
            Vs.append(P)
            Fs.append(I + base)
            base += len(P)
            if "TEXCOORD_0" in prim["attributes"]:
                UVs.append(accesor(prim["attributes"]["TEXCOORD_0"]).astype(np.float32))
            else:
                con_uv = False
            if textura is None and "material" in prim:
                try:
                    mat = js["materials"][prim["material"]]
                    t = mat["pbrMetallicRoughness"]["baseColorTexture"]["index"]
                    img = js["images"][js["textures"][t]["source"]]
                    textura = vista(img["bufferView"])
                except (KeyError, IndexError):
                    pass
    if not Vs:
        raise ValueError("El GLB no tiene triángulos")
    uv = np.concatenate(UVs) if con_uv and UVs else None
    if uv is not None:
        uv = uv.copy()
        uv[:, 1] = 1.0 - uv[:, 1]  # glTF: origen arriba; lo guardamos como OBJ (origen abajo)
    return Malla(np.concatenate(Vs), np.concatenate(Fs), uv, textura)


def escribir_glb(m: Malla, ruta: Path) -> None:
    """GLB con posiciones, UV y textura (si la hay). Unidades: las de la malla."""
    P = m.vertices.astype(np.float32)
    I = m.caras.astype(np.uint32)
    trozos: list[bytes] = []
    vistas, accesores = [], []

    def anadir(buf: bytes, destino: int | None = None) -> int:
        ini = sum(len(t) for t in trozos)
        trozos.append(buf + b"\0" * ((4 - len(buf) % 4) % 4))
        v = {"buffer": 0, "byteOffset": ini, "byteLength": len(buf)}
        if destino:
            v["target"] = destino
        vistas.append(v)
        return len(vistas) - 1

    accesores.append({"bufferView": anadir(P.tobytes(), 34962), "componentType": 5126, "count": len(P),
                      "type": "VEC3", "min": P.min(0).tolist(), "max": P.max(0).tolist()})
    atributos = {"POSITION": 0}
    if m.uv is not None:
        uv = m.uv.astype(np.float32).copy()
        uv[:, 1] = 1.0 - uv[:, 1]
        accesores.append({"bufferView": anadir(uv.tobytes(), 34962), "componentType": 5126,
                          "count": len(uv), "type": "VEC2"})
        atributos["TEXCOORD_0"] = 1
    accesores.append({"bufferView": anadir(I.tobytes(), 34963), "componentType": 5125,
                      "count": I.size, "type": "SCALAR"})
    prim = {"attributes": atributos, "indices": len(accesores) - 1, "mode": 4}
    js: dict = {
        "asset": {"version": "2.0", "generator": "Rodi Vision"},
        "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [prim]}],
    }
    if m.textura and m.uv is not None:
        mime = "image/png" if m.textura[:4] == b"\x89PNG" else "image/jpeg"
        js["images"] = [{"bufferView": anadir(m.textura), "mimeType": mime}]
        js["samplers"] = [{"magFilter": 9729, "minFilter": 9987}]
        js["textures"] = [{"source": 0, "sampler": 0}]
        js["materials"] = [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0},
                                                     "metallicFactor": 0, "roughnessFactor": 1},
                            "doubleSided": True}]
        prim["material"] = 0
    else:
        js["materials"] = [{"pbrMetallicRoughness": {"baseColorFactor": [0.55, 0.57, 0.6, 1],
                                                     "metallicFactor": 0, "roughnessFactor": 1},
                            "doubleSided": True}]
        prim["material"] = 0
    binario = b"".join(trozos)
    js["buffers"] = [{"byteLength": len(binario)}]
    js["bufferViews"] = vistas
    js["accessors"] = accesores
    jb = json.dumps(js, separators=(",", ":")).encode()
    jb += b" " * ((4 - len(jb) % 4) % 4)
    total = 12 + 8 + len(jb) + 8 + len(binario)
    with open(ruta, "wb") as fh:
        fh.write(struct.pack("<4sII", b"glTF", 2, total))
        fh.write(struct.pack("<II", len(jb), 0x4E4F534A) + jb)
        fh.write(struct.pack("<II", len(binario), 0x004E4942) + binario)


# --------------------------------------------------------------------------- PLY / STL
def leer_ply(ruta: Path) -> Malla:
    datos = ruta.read_bytes()
    fin = datos.index(b"end_header") + len(b"end_header")
    fin = datos.index(b"\n", fin) + 1
    cab = datos[:fin].decode("ascii", "replace").splitlines()
    fmt = next(l.split()[1] for l in cab if l.startswith("format"))
    elementos: list[tuple[str, int, list[tuple[str, ...]]]] = []
    for l in cab:
        p = l.split()
        if p and p[0] == "element":
            elementos.append((p[1], int(p[2]), []))
        elif p and p[0] == "property" and elementos:
            elementos[-1][2].append(tuple(p[1:]))
    tipos = {"char": "i1", "uchar": "u1", "short": "i2", "ushort": "u2", "int": "i4", "uint": "u4",
             "float": "f4", "double": "f8", "int8": "i1", "uint8": "u1", "int16": "i2", "uint16": "u2",
             "int32": "i4", "uint32": "u4", "float32": "f4", "float64": "f8"}
    V = F = None
    if fmt == "ascii":
        lineas = datos[fin:].decode("ascii", "replace").splitlines()
        k = 0
        for nombre, n, props in elementos:
            bloque = lineas[k : k + n]
            k += n
            if nombre == "vertex":
                nombres = [p[-1] for p in props]
                arr = np.loadtxt(bloque, ndmin=2)
                V = arr[:, [nombres.index("x"), nombres.index("y"), nombres.index("z")]]
            elif nombre == "face":
                caras = []
                for l in bloque:
                    t = [int(x) for x in l.split()]
                    for j in range(2, t[0]):
                        caras.append((t[1], t[j], t[j + 1]))
                F = np.asarray(caras, dtype=np.int64)
    else:
        orden = "<" if "little" in fmt else ">"
        pos = fin
        for nombre, n, props in elementos:
            if any(p[0] == "list" for p in props):
                # Caras: asumimos lista de 3 (lo normal); si no, recorrido lento.
                p = props[0]
                tc, ti = np.dtype(orden + tipos[p[1]]), np.dtype(orden + tipos[p[2]])
                fila = np.dtype([("n", tc), ("i", ti, (3,))])
                arr = np.frombuffer(datos, dtype=fila, count=n, offset=pos)
                if (arr["n"] == 3).all() and len(props) == 1:
                    F = arr["i"].astype(np.int64)
                    pos += fila.itemsize * n
                else:
                    raise ValueError("PLY con polígonos no triangulares: expórtalo triangulado")
            else:
                dt = np.dtype([(p[-1], orden + tipos[p[0]]) for p in props])
                arr = np.frombuffer(datos, dtype=dt, count=n, offset=pos)
                pos += dt.itemsize * n
                if nombre == "vertex":
                    V = np.stack([arr["x"], arr["y"], arr["z"]], axis=1).astype(np.float64)
    if V is None:
        raise ValueError("PLY sin vértices")
    if F is None:
        raise ValueError("PLY sin caras (es una nube de puntos): expórtalo como malla")
    return Malla(V, F)


def leer_stl(ruta: Path) -> Malla:
    datos = ruta.read_bytes()
    if len(datos) >= 84:
        n = struct.unpack_from("<I", datos, 80)[0]
        if 84 + 50 * n == len(datos):
            fila = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
            arr = np.frombuffer(datos, dtype=fila, count=n, offset=84)
            P = arr["v"].reshape(-1, 3).astype(np.float64)
            return _soldar(P)
    lineas = [l.split()[1:] for l in datos.decode("ascii", "replace").splitlines() if l.strip().startswith("vertex")]
    return _soldar(np.asarray(lineas, dtype=np.float64))


def _soldar(P: np.ndarray) -> Malla:
    unicos, inv = np.unique(np.round(P, 7), axis=0, return_inverse=True)
    return Malla(unicos, inv.reshape(-1, 3).astype(np.int64))


EXTENSIONES = {".obj", ".glb", ".ply", ".stl"}


def leer_malla(ruta: Path) -> Malla:
    ext = ruta.suffix.lower()
    if ext == ".obj":
        m = leer_obj(ruta)
    elif ext == ".glb":
        m = leer_glb(ruta)
    elif ext == ".ply":
        m = leer_ply(ruta)
    elif ext == ".stl":
        m = leer_stl(ruta)
    else:
        raise ValueError(f"Formato no admitido: {ext}")
    ok = np.isfinite(m.vertices).all(axis=1)
    if not ok.all():
        m.avisos.append(f"{int((~ok).sum())} vértices con valores no válidos descartados")
    validas = (m.caras >= 0).all(1) & (m.caras < len(m.vertices)).all(1) & ok[m.caras].all(1)
    m.caras = m.caras[validas]
    return m
