#!/usr/bin/env python3
"""
Build an episode of 《始皇在洛杉矶》 from its shots.json.

Outputs (written next to shots.json unless noted):
  - screenplay.md : reading version (scene headings + action + dialogue)
  - shotlist.md   : director's shot list with Kling prompts and durations
  - public/workflows/shihuang-in-la-epXX.json : TwitCanva workflow that
    imports straight into the canvas (character refs -> keyframes -> Kling video)

Usage: python3 drama/shihuang-in-la/build_episode.py drama/shihuang-in-la/ep01
"""
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
VIDEO_MODEL = "kling-v2-6"
IMAGE_MODEL = "gemini-pro"  # multi-reference image model for character consistency
ASPECT = "9:16"
NEGATIVE = "避免：画面变形、多余手指、脸部崩坏、文字乱码、水印、真人明星脸"


def nid(ep, tag):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"shihuang-in-la/ep{ep:02d}/{tag}"))


def fmt_time(sec):
    return f"{sec // 60}:{sec % 60:02d}"


def keyframe_prompt(data, shot):
    dna = "；".join(f"{data['characters'][c]['name']}：{data['characters'][c]['dna']}" for c in shot["chars"])
    parts = [shot["keyframe"]]
    if dna:
        parts.append(f"人物设定（与参考图保持一致）——{dna}")
    parts.append(f"景别：{shot['size']}")
    parts.append(data["style"])
    parts.append(NEGATIVE)
    return "。".join(parts)


def video_prompt(data, shot):
    return f"{shot['motion']}。人物外貌、服装与首帧保持一致，动作自然流畅，电影感运镜。{data['style']}"


def build(ep_dir: Path):
    data = json.loads((ep_dir / "shots.json").read_text(encoding="utf-8"))
    ep = data["episode"]
    shots = data["shots"]
    scenes = {s["id"]: s["label"] for s in data["scenes"]}
    total = sum(s["dur"] for s in shots)

    # ---------------- screenplay.md ----------------
    sp = [f"# 《始皇在洛杉矶》第{ep}集 ·《{data['title']}》剧本", "",
          f"> {data['logline']}", "", f"成片时长：约 {fmt_time(total)}（{len(shots)} 个镜头）", ""]
    cur = None
    for s in shots:
        if s["scene"] != cur:
            cur = s["scene"]
            sp += ["", f"## {scenes[cur]}", ""]
        sp.append(f"**△ [{s['id']:02d}]** {s['keyframe']}。{s['motion']}。")
        sp.append("")
        for who, line in s["lines"]:
            sp.append(f"> **{who}**：{line}")
        if s["lines"]:
            sp.append("")
    (ep_dir / "screenplay.md").write_text("\n".join(sp) + "\n", encoding="utf-8")

    # ---------------- shotlist.md ----------------
    sl = [f"# 第{ep}集《{data['title']}》分镜表", "",
          f"- 总时长：**{fmt_time(total)}**（≥ 5:00 ✅），共 {len(shots)} 镜",
          f"- 视频模型：Kling 2.6（`{VIDEO_MODEL}`），图生视频，{ASPECT}，1080p",
          f"- 关键帧模型：`{IMAGE_MODEL}`，接入角色参考图保持人物一致",
          "- 对白：Kling 生成画面后，用配音/TTS + 对口型单独做（Kling 原生音频对广西口音不可控）", ""]
    t = 0
    cur = None
    for s in shots:
        if s["scene"] != cur:
            cur = s["scene"]
            sl += ["", f"## {scenes[cur]}", ""]
        chars = "、".join(data["characters"][c]["name"] for c in s["chars"]) or "（空镜）"
        sl += [f"### 镜 {s['id']:02d} · {fmt_time(t)}–{fmt_time(t + s['dur'])} · {s['dur']}s · {s['size']}",
               f"- **人物**：{chars}",
               f"- **关键帧（图）**：{s['keyframe']}",
               f"- **运动/动作（Kling）**：{s['motion']}"]
        if s["lines"]:
            sl.append("- **对白**：" + " / ".join(f"{w}：「{l}」" for w, l in s["lines"]))
        sl += [f"- **声音**：{s['sfx']}", ""]
        t += s["dur"]
    (ep_dir / "shotlist.md").write_text("\n".join(sl) + "\n", encoding="utf-8")

    # ---------------- TwitCanva workflow ----------------
    nodes, groups = [], []
    used_chars = [c for c in data["characters"] if any(c in s["chars"] for s in shots)]
    char_ids = {}
    ref_ids = []
    for i, c in enumerate(used_chars):
        info = data["characters"][c]
        char_ids[c] = nid(ep, f"char-{c}")
        ref_ids.append(char_ids[c])
        nodes.append({
            "id": char_ids[c], "type": "Image", "title": f"角色定妆 · {info['name']}",
            "x": 0, "y": i * 420, "status": "idle", "parentIds": [],
            "prompt": f"角色定妆照，白色背景，全身正面站姿加半身特写，同一人物：{info['dna']}。{data['style']}。{NEGATIVE}",
            "model": "Banana Pro", "imageModel": IMAGE_MODEL, "aspectRatio": ASPECT, "resolution": "Auto",
        })
    groups.append({"id": nid(ep, "group-cast"), "nodeIds": ref_ids, "label": "角色定妆（先生成并确认这一组）"})

    scene_nodes = {}
    for row, s in enumerate(shots):
        kf_id, vid_id = nid(ep, f"kf-{s['id']}"), nid(ep, f"vid-{s['id']}")
        y = row * 420
        nodes.append({
            "id": kf_id, "type": "Image", "title": f"镜{s['id']:02d} 关键帧",
            "x": 700, "y": y, "status": "idle",
            "parentIds": [char_ids[c] for c in s["chars"]],
            "prompt": keyframe_prompt(data, s),
            "model": "Banana Pro", "imageModel": IMAGE_MODEL, "aspectRatio": ASPECT, "resolution": "Auto",
        })
        nodes.append({
            "id": vid_id, "type": "Video", "title": f"镜{s['id']:02d} · {s['dur']}s · {s['size']}",
            "x": 1200, "y": y, "status": "idle", "parentIds": [kf_id],
            "prompt": video_prompt(data, s),
            "model": "Kling", "videoModel": VIDEO_MODEL, "videoDuration": s["dur"],
            "generateAudio": False, "aspectRatio": ASPECT, "resolution": "1080p",
        })
        scene_nodes.setdefault(s["scene"], []).extend([kf_id, vid_id])
    for sc in data["scenes"]:
        groups.append({"id": nid(ep, f"group-{sc['id']}"), "nodeIds": scene_nodes.get(sc["id"], []), "label": sc["label"]})
    for g in groups:
        for n in nodes:
            if n["id"] in g["nodeIds"]:
                n["groupId"] = g["id"]

    now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    wf = {
        "id": nid(ep, "workflow"),
        "title": f"始皇在洛杉矶 第{ep}集 {data['title']}",
        "nodes": nodes, "groups": groups,
        "viewport": {"x": 0, "y": 0, "zoom": 0.5},
        "createdAt": now, "updatedAt": now, "coverUrl": "",
    }
    out = REPO / "public" / "workflows" / f"shihuang-in-la-ep{ep:02d}.json"
    out.write_text(json.dumps(wf, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"ep{ep:02d}: {len(shots)} shots, {fmt_time(total)} total, {len(nodes)} nodes -> {out.relative_to(REPO)}")


if __name__ == "__main__":
    build(Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "ep01").resolve())
