#!/usr/bin/env python3
"""HFRCraft Unity asset bridge. Usage: unity_extract.py <input> <outdir>"""
import json
import os
import re
import sys

def safe(name, fallback):
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", str(name or fallback))[:80]
    return s or fallback

def main():
    if len(sys.argv) < 3:
        print("usage: unity_extract.py <input> <outdir>", file=sys.stderr)
        return 2
    src, outdir = sys.argv[1], sys.argv[2]
    try:
        import UnityPy
    except Exception as e:
        print("UnityPy import failed: %s" % e, file=sys.stderr)
        return 3
    os.makedirs(outdir, exist_ok=True)
    for sub in ("text", "textures", "audio", "meshes"):
        os.makedirs(os.path.join(outdir, sub), exist_ok=True)

    try:
        env = UnityPy.load(src)
    except Exception as e:
        print("UnityPy load failed: %s" % e, file=sys.stderr)
        return 4

    counts = {"objects": 0, "text": 0, "textures": 0, "audio": 0, "meshes": 0, "errors": 0}
    items = []
    seen_names = set()

    for obj in env.objects:
        counts["objects"] += 1
        tname = getattr(obj.type, "name", str(obj.type))
        try:
            if tname == "TextAsset":
                data = obj.read()
                text = getattr(data, "m_Script", None)
                if text is None:
                    text = getattr(data, "script", None)
                if isinstance(text, bytes):
                    text = text.decode("utf-8", "replace")
                if text is None:
                    continue
                base = safe(getattr(data, "m_Name", None), "text_%d" % counts["text"])
                name = base + ".txt"
                if name in seen_names:
                    name = base + "_%d.txt" % counts["text"]
                seen_names.add(name)
                with open(os.path.join(outdir, "text", name), "w", encoding="utf-8", errors="replace") as f:
                    f.write(str(text))
                counts["text"] += 1
                items.append({"type": "TextAsset", "name": name, "chars": len(str(text))})
            elif tname in ("Texture2D", "Sprite"):
                data = obj.read()
                img = getattr(data, "image", None)
                if img is None:
                    continue
                base = safe(getattr(data, "m_Name", None), "texture_%d" % counts["textures"])
                name = base + ".png"
                if name in seen_names:
                    name = base + "_%d.png" % counts["textures"]
                seen_names.add(name)
                img.save(os.path.join(outdir, "textures", name))
                counts["textures"] += 1
                items.append({"type": tname, "name": name, "width": getattr(img, "width", None), "height": getattr(img, "height", None)})
            elif tname == "AudioClip":
                data = obj.read()
                samples = getattr(data, "samples", None)
                if not samples:
                    continue
                if isinstance(samples, dict):
                    for sname, blob in samples.items():
                        base = safe(sname, "audio_%d" % counts["audio"])
                        name = base + ".wav"
                        if name in seen_names:
                            name = base + "_%d.wav" % counts["audio"]
                        seen_names.add(name)
                        with open(os.path.join(outdir, "audio", name), "wb") as f:
                            f.write(blob)
                        counts["audio"] += 1
                        items.append({"type": "AudioClip", "name": name})
                elif isinstance(samples, (bytes, bytearray)):
                    base = safe(getattr(data, "m_Name", None), "audio_%d" % counts["audio"])
                    name = base + ".wav"
                    with open(os.path.join(outdir, "audio", name), "wb") as f:
                        f.write(samples)
                    counts["audio"] += 1
                    items.append({"type": "AudioClip", "name": name})
            elif tname == "Mesh":
                data = obj.read()
                counts["meshes"] += 1
                items.append({"type": "Mesh", "name": safe(getattr(data, "m_Name", None), "mesh_%d" % counts["meshes"]),
                              "vertices": len(getattr(data, "m_VertexData", b"") or [])})
        except Exception as e:
            counts["errors"] += 1
            if counts["errors"] < 20:
                items.append({"type": tname, "error": str(e)[:200]})

    with open(os.path.join(outdir, "inventory.json"), "w", encoding="utf-8") as f:
        json.dump({"counts": counts, "items": items[:5000]}, f, indent=1)
    print("OK objects=%d text=%d textures=%d audio=%d meshes=%d errors=%d" %
          (counts["objects"], counts["text"], counts["textures"], counts["audio"], counts["meshes"], counts["errors"]))
    return 0

if __name__ == "__main__":
    sys.exit(main())
