"""
generate_roblox_glb.py — Generates articulated, multi-part binary glTF 2.0 (.glb)
character models (shahid.glb, friend.glb) for NoorPost's Three.js renderer.

Each .glb has named hierarchical nodes so Three.js can animate limbs, head, and
dynamic facial expressions independently:
  Root
   ├── Torso
   ├── LeftArm  (pivot at shoulder y=3.92)
   ├── RightArm (pivot at shoulder y=3.92)
   ├── LeftLeg  (pivot at hip y=2.00)
   ├── RightLeg (pivot at hip y=2.00)
   └── Head     (pivot at neck y=4.60)
        ├── HeadMesh
        ├── FaceMesh (curved front face with UV [0,1]x[0,1] for dynamic expressions)
        └── Hat / Hair / Ghutra
"""
from __future__ import annotations

import json
import math
import struct
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np

OUT_DIR = Path(__file__).resolve().parent.parent / "assets" / "roblox" / "models"


def _make_box(w: float, h: float, d: float, center=(0.0, 0.0, 0.0)) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Create a 24-vertex box with normals and UVs."""
    cx, cy, cz = center
    hx, hy, hz = w * 0.5, h * 0.5, d * 0.5

    faces = [
        # +Z front
        ([(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)], (0, 0, 1)),
        # -Z back
        ([(hx, -hy, -hz), (-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz)], (0, 0, -1)),
        # +X right
        ([(hx, -hy, hz), (hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz)], (1, 0, 0)),
        # -X left
        ([(-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz)], (-1, 0, 0)),
        # +Y top
        ([(-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz), (-hx, hy, -hz)], (0, 1, 0)),
        # -Y bottom
        ([(-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz)], (0, -1, 0)),
    ]

    pos, norm, uv, idx = [], [], [], []
    base = 0
    for quad, n in faces:
        for (x, y, z), (u, v) in zip(quad, [(0, 0), (1, 0), (1, 1), (0, 1)]):
            pos.append((x + cx, y + cy, z + cz))
            norm.append(n)
            uv.append((u, v))
        idx.extend([base, base + 1, base + 2, base, base + 2, base + 3])
        base += 4

    return (
        np.array(pos, dtype=np.float32),
        np.array(norm, dtype=np.float32),
        np.array(uv, dtype=np.float32),
        np.array(idx, dtype=np.uint16),
    )


def _make_lathe(profile: List[Tuple[float, float]], segments: int = 24, center=(0.0, 0.0, 0.0)) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Create a smooth surface of revolution around Y axis."""
    cx, cy, cz = center
    pos, norm, uv, idx = [], [], [], []
    rings = len(profile)

    for i, (r, y) in enumerate(profile):
        v = i / max(1, rings - 1)
        # Tangent in (r, y) plane for smooth normal
        r0, y0 = profile[max(0, i - 1)]
        r1, y1 = profile[min(rings - 1, i + 1)]
        dr, dy = r1 - r0, y1 - y0
        ln = math.hypot(dr, dy) or 1.0
        nr, ny = dy / ln, -dr / ln

        for j in range(segments + 1):
            u = j / segments
            ang = u * 2.0 * math.pi
            sa, ca = math.sin(ang), math.cos(ang)
            pos.append((cx + r * sa, cy + y, cz + r * ca))
            nx, nz = nr * sa, nr * ca
            nlen = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
            norm.append((nx / nlen, ny / nlen, nz / nlen))
            uv.append((u, v))

    stride = segments + 1
    for i in range(rings - 1):
        for j in range(segments):
            a = i * stride + j
            b = a + stride
            c = b + 1
            d = a + 1
            idx.extend([a, d, b, d, c, b])

    return (
        np.array(pos, dtype=np.float32),
        np.array(norm, dtype=np.float32),
        np.array(uv, dtype=np.float32),
        np.array(idx, dtype=np.uint16),
    )


def _make_curved_face_patch(radius: float = 0.646, height: float = 0.78, arc_rad: float = math.pi * 0.64, segs: int = 20) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Create a curved front cylindrical patch mapped U:[0,1], V:[0,1] for crisp 2D/dynamic face textures."""
    pos, norm, uv, idx = [], [], [], []
    half_h = height * 0.5
    start_ang = -arc_rad * 0.5

    for iy, y in enumerate([-half_h, half_h]):
        v = float(iy)  # Three.js CanvasTexture (flipY=true): v=0 at bottom (-half_h), v=1 at top (+half_h)
        for j in range(segs + 1):
            u = j / segs
            ang = start_ang + u * arc_rad
            sa, ca = math.sin(ang), math.cos(ang)
            pos.append((radius * sa, y, radius * ca))
            norm.append((sa, 0.0, ca))
            uv.append((u, v))

    stride = segs + 1
    for j in range(segs):
        a = j
        b = j + 1
        c = stride + j + 1
        d = stride + j
        idx.extend([a, b, c, a, c, d])

    return (
        np.array(pos, dtype=np.float32),
        np.array(norm, dtype=np.float32),
        np.array(uv, dtype=np.float32),
        np.array(idx, dtype=np.uint16),
    )


class GLBBuilder:
    def __init__(self) -> None:
        self.buffer = bytearray()
        self.buffer_views: List[Dict] = []
        self.accessors: List[Dict] = []
        self.materials: List[Dict] = []
        self.meshes: List[Dict] = []
        self.nodes: List[Dict] = []

    def add_material(self, name: str, rgba: Tuple[float, float, float, float], roughness: float = 0.55, metallic: float = 0.05) -> int:
        idx = len(self.materials)
        self.materials.append({
            "name": name,
            "pbrMetallicRoughness": {
                "baseColorFactor": [float(c) for c in rgba],
                "roughnessFactor": float(roughness),
                "metallicFactor": float(metallic),
            },
        })
        return idx

    def _append_bytes(self, data: bytes, target: int) -> int:
        while len(self.buffer) % 4 != 0:
            self.buffer.append(0)
        offset = len(self.buffer)
        self.buffer.extend(data)
        bv_idx = len(self.buffer_views)
        self.buffer_views.append({
            "buffer": 0,
            "byteOffset": offset,
            "byteLength": len(data),
            "target": target,
        })
        return bv_idx

    def add_mesh_primitives(self, name: str, parts: List[Tuple[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray], int]]) -> int:
        primitives = []
        for (pos, norm, uv, idx), mat_idx in parts:
            bv_pos = self._append_bytes(pos.tobytes(), 34962)
            bv_norm = self._append_bytes(norm.tobytes(), 34962)
            bv_uv = self._append_bytes(uv.tobytes(), 34962)
            bv_idx = self._append_bytes(idx.tobytes(), 34963)

            acc_pos = len(self.accessors)
            self.accessors.append({
                "bufferView": bv_pos,
                "componentType": 5126,  # FLOAT
                "count": len(pos),
                "type": "VEC3",
                "min": [float(v) for v in pos.min(axis=0)],
                "max": [float(v) for v in pos.max(axis=0)],
            })
            acc_norm = len(self.accessors)
            self.accessors.append({
                "bufferView": bv_norm,
                "componentType": 5126,
                "count": len(norm),
                "type": "VEC3",
            })
            acc_uv = len(self.accessors)
            self.accessors.append({
                "bufferView": bv_uv,
                "componentType": 5126,
                "count": len(uv),
                "type": "VEC2",
            })
            acc_idx = len(self.accessors)
            self.accessors.append({
                "bufferView": bv_idx,
                "componentType": 5123,  # UNSIGNED_SHORT
                "count": len(idx),
                "type": "SCALAR",
            })

            primitives.append({
                "attributes": {
                    "POSITION": acc_pos,
                    "NORMAL": acc_norm,
                    "TEXCOORD_0": acc_uv,
                },
                "indices": acc_idx,
                "material": mat_idx,
            })

        mesh_idx = len(self.meshes)
        self.meshes.append({"name": name, "primitives": primitives})
        return mesh_idx

    def add_node(self, name: str, translation=(0.0, 0.0, 0.0), mesh: int | None = None, children: List[int] | None = None) -> int:
        idx = len(self.nodes)
        node: Dict = {"name": name}
        if translation != (0.0, 0.0, 0.0):
            node["translation"] = [float(v) for v in translation]
        if mesh is not None:
            node["mesh"] = mesh
        if children:
            node["children"] = list(children)
        self.nodes.append(node)
        return idx

    def save_glb(self, out_path: Path, root_node: int) -> None:
        while len(self.buffer) % 4 != 0:
            self.buffer.append(0)

        gltf = {
            "asset": {"version": "2.0", "generator": "NoorPost-RobloxGLB-1.0"},
            "scene": 0,
            "scenes": [{"nodes": [root_node]}],
            "nodes": self.nodes,
            "meshes": self.meshes,
            "materials": self.materials,
            "buffers": [{"byteLength": len(self.buffer)}],
            "bufferViews": self.buffer_views,
            "accessors": self.accessors,
        }

        json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
        while len(json_bytes) % 4 != 0:
            json_bytes += b" "

        total_len = 12 + 8 + len(json_bytes) + 8 + len(self.buffer)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "wb") as f:
            f.write(struct.pack("<III", 0x46546C67, 2, total_len))
            f.write(struct.pack("<II", len(json_bytes), 0x4E4F534A))
            f.write(json_bytes)
            f.write(struct.pack("<II", len(self.buffer), 0x004E4942))
            f.write(self.buffer)


def _hex_rgba(hex_str: str, alpha: float = 1.0) -> Tuple[float, float, float, float]:
    h = hex_str.lstrip("#")
    r, g, b = int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0
    return (r, g, b, alpha)


def build_character_glb(
    out_path: Path,
    skin_hex: str,
    tunic_hex: str,
    trim_hex: str,
    pants_hex: str,
    shoe_hex: str,
    headwear_style: str = "ghutra",  # "ghutra" | "kufi" | "hair"
    headwear_hex: str = "#8f2222",
    hair_hex: str = "#3b2416",
) -> None:
    b = GLBBuilder()
    mat_skin = b.add_material("Skin", _hex_rgba(skin_hex), roughness=0.42)
    mat_tunic = b.add_material("Tunic", _hex_rgba(tunic_hex), roughness=0.58)
    mat_trim = b.add_material("Trim", _hex_rgba(trim_hex), roughness=0.50)
    mat_pants = b.add_material("Pants", _hex_rgba(pants_hex), roughness=0.55)
    mat_shoe = b.add_material("Shoes", _hex_rgba(shoe_hex), roughness=0.45)
    mat_face = b.add_material("FaceDynamic", _hex_rgba(skin_hex), roughness=0.38)
    mat_hat = b.add_material("Headwear", _hex_rgba(headwear_hex), roughness=0.62)
    mat_dark = b.add_material("DarkTrim", _hex_rgba("#18181b"), roughness=0.45)
    mat_hair = b.add_material("Hair", _hex_rgba(hair_hex), roughness=0.65)

    # 1. Torso (centered at y = 3.0)
    torso_parts = [
        (_make_box(2.02, 2.0, 1.02, (0, 0, 0)), mat_tunic),
        # Front V-collar / placket detail
        (_make_box(0.32, 1.45, 0.08, (0, 0.25, 0.51)), mat_trim),
        # Waist belt
        (_make_box(2.08, 0.22, 1.08, (0, -0.78, 0)), mat_dark),
        (_make_box(0.36, 0.26, 0.12, (0, -0.78, 0.53)), mat_trim),
    ]
    torso_mesh = b.add_mesh_primitives("TorsoMesh", torso_parts)
    torso_node = b.add_node("Torso", translation=(0.0, 3.0, 0.0), mesh=torso_mesh)

    # 2. Arms (pivot at shoulder y = 3.92, x = +/-1.50)
    def make_arm(name: str, x_pos: float, thumb_x: float) -> int:
        parts = [
            (_make_box(0.96, 1.46, 0.96, (0, -0.68, 0)), mat_tunic),
            (_make_box(0.98, 0.14, 0.98, (0, -1.36, 0)), mat_trim),
            # Hand + thumb block for clearer gestures
            (_make_box(0.88, 0.52, 0.88, (0, -1.68, 0)), mat_skin),
            (_make_box(0.22, 0.26, 0.28, (thumb_x, -1.58, 0.36)), mat_skin),
        ]
        m = b.add_mesh_primitives(f"{name}Mesh", parts)
        return b.add_node(name, translation=(x_pos, 3.92, 0.0), mesh=m)

    left_arm_node = make_arm("LeftArm", -1.50, 0.38)
    right_arm_node = make_arm("RightArm", 1.50, -0.38)

    # 3. Legs (pivot at hip y = 2.00, x = +/-0.50)
    def make_leg(name: str, x_pos: float) -> int:
        parts = [
            (_make_box(0.96, 1.68, 0.96, (0, -0.84, 0)), mat_pants),
            (_make_box(1.00, 0.34, 1.06, (0, -1.83, 0.04)), mat_shoe),
        ]
        m = b.add_mesh_primitives(f"{name}Mesh", parts)
        return b.add_node(name, translation=(x_pos, 2.00, 0.0), mesh=m)

    left_leg_node = make_leg("LeftLeg", -0.50)
    right_leg_node = make_leg("RightLeg", 0.50)

    # 4. Head (pivot at neck y = 4.62)
    head_profile = [
        (0.0, -0.60),
        (0.42, -0.60),
        (0.56, -0.54),
        (0.625, -0.40),
        (0.64, 0.0),
        (0.625, 0.40),
        (0.56, 0.54),
        (0.42, 0.60),
        (0.0, 0.60),
    ]
    head_mesh = b.add_mesh_primitives("HeadBaseMesh", [(_make_lathe(head_profile, 24), mat_skin)])
    head_base_node = b.add_node("HeadMesh", mesh=head_mesh)

    face_mesh = b.add_mesh_primitives("FaceMesh", [(_make_curved_face_patch(), mat_face)])
    face_node = b.add_node("FaceMesh", mesh=face_mesh)

    head_children = [head_base_node, face_node]

    if headwear_style == "ghutra":
        # Stylized Roblox Ghutra / Keffiyeh + Agal headband
        ghutra_parts = [
            (_make_lathe([(0.68, 0.25), (0.68, 0.52), (0.56, 0.66), (0.28, 0.72), (0.0, 0.74)], 24), mat_hat),
            # Side & back drape
            (_make_box(0.24, 0.96, 1.10, (-0.64, -0.05, -0.10)), mat_hat),
            (_make_box(0.24, 0.96, 1.10, (0.64, -0.05, -0.10)), mat_hat),
            (_make_box(1.42, 1.05, 0.28, (0.0, -0.02, -0.58)), mat_hat),
            # Black Agal cord
            (_make_lathe([(0.71, 0.36), (0.72, 0.43), (0.71, 0.50)], 24), mat_dark),
        ]
        hat_mesh = b.add_mesh_primitives("GhutraMesh", ghutra_parts)
        head_children.append(b.add_node("Headwear", mesh=hat_mesh))
    elif headwear_style == "kufi":
        kufi_parts = [
            (_make_lathe([(0.66, 0.34), (0.66, 0.50), (0.54, 0.64), (0.28, 0.71), (0.0, 0.73)], 24), mat_hat),
            (_make_lathe([(0.69, 0.34), (0.69, 0.42)], 24), mat_trim),
        ]
        hat_mesh = b.add_mesh_primitives("KufiMesh", kufi_parts)
        head_children.append(b.add_node("Headwear", mesh=hat_mesh))
    else:
        hair_parts = [
            (_make_box(1.34, 0.38, 1.34, (0.0, 0.56, -0.04)), mat_hair),
            (_make_box(1.34, 0.86, 0.36, (0.0, 0.16, -0.52)), mat_hair),
            (_make_box(0.24, 0.48, 0.45, (-0.58, 0.30, -0.15)), mat_hair),
            (_make_box(0.24, 0.48, 0.45, (0.58, 0.30, -0.15)), mat_hair),
        ]
        hair_mesh = b.add_mesh_primitives("HairMesh", hair_parts)
        head_children.append(b.add_node("Headwear", mesh=hair_mesh))

    head_node = b.add_node("Head", translation=(0.0, 4.62, 0.0), children=head_children)

    root_node = b.add_node(
        "CharacterRoot",
        children=[torso_node, left_arm_node, right_arm_node, left_leg_node, right_leg_node, head_node],
    )
    b.save_glb(out_path, root_node)


def main() -> None:
    # Shahid: Red ghutra/keffiyeh, warm brown thobe/tunic, tan pants, red-brown boots
    build_character_glb(
        OUT_DIR / "shahid.glb",
        skin_hex="#e6b88a",
        tunic_hex="#7c3e1d",
        trim_hex="#d49b4b",
        pants_hex="#c7a982",
        shoe_hex="#692018",
        headwear_style="ghutra",
        headwear_hex="#8f2020",
    )
    # Friend: Swept brown hair, emerald/teal jacket, dark pants, dark sneakers
    build_character_glb(
        OUT_DIR / "friend.glb",
        skin_hex="#eac086",
        tunic_hex="#1f4e3d",
        trim_hex="#f2f4f7",
        pants_hex="#232834",
        shoe_hex="#15171c",
        headwear_style="hair",
        hair_hex="#3b2416",
    )
    print(f"Generated articulated GLBs in {OUT_DIR}")


if __name__ == "__main__":
    main()
