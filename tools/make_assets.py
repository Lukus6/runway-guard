#!/usr/bin/env python3
"""Render README screenshots + demo video from the real demo-fixture run.

Frames are drawn with PIL from the agent's actual JSON output (demo mode,
labelled as fixture in every frame), then encoded with ffmpeg.
Data by CoinGecko API.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from runway_guard.agent import RunwayGuard  # noqa: E402
from runway_guard.clients import CoinGecko  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
W, H = 1280, 720
BG, CARD, LINE = (11, 15, 20), (18, 25, 34), (31, 42, 56)
TX, MUT, ACC = (230, 237, 243), (139, 155, 176), (20, 241, 149)
WARN, CRIT, INFO = (255, 180, 84), (255, 107, 107), (88, 166, 255)
REG = str(Path.home() / ".fonts" / "NotoSansSC-Regular.ttf")
BOLD = str(Path.home() / ".fonts" / "NotoSansSC-Bold.ttf")


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(BOLD if bold else REG, size)


def money(v) -> str:
    return "—" if v is None else f"${v:,.0f}"


def canvas(title: str, sub: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((48, 36), title, font=font(38, True), fill=TX)
    d.text((48, 88), sub, font=font(19), fill=MUT)
    d.text((48, H - 40),
           "Demo fixture data (no API key) · Data by CoinGecko API · "
           "paper plan, nothing signed",
           font=font(16), fill=MUT)
    return img, d


def card(d, x, y, w, h, k, v, note, color=TX):
    d.rounded_rectangle([x, y, x + w, y + h], 14, fill=CARD, outline=LINE)
    d.text((x + 18, y + 14), k.upper(), font=font(15), fill=MUT)
    d.text((x + 18, y + 40), v, font=font(36, True), fill=color)
    d.text((x + 18, y + 92), note, font=font(16), fill=MUT)


def wrap(d, text, fnt, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if d.textlength(trial, font=fnt) > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def frame_overview(r) -> Image.Image:
    img, d = canvas("Runway Guard",
                    "Spot value is not exit value. The agent checks both.")
    t, a, p = r["totals"], r["post_plan"], r["plan"]
    card(d, 48, 140, 280, 130, "Treasury valued", money(t["total_usd"]),
         f"{t["valued_count"]} positions · {t["unvalued_count"]} unvalued")
    card(d, 348, 140, 280, 130, "Stable runway now",
         f"{r['runway_months_now']} mo",
         f"{money(t['stable_usd'])} stables ({t['stable_pct']:.1f}%)", CRIT)
    card(d, 648, 140, 280, 130, "Plan",
         f"{len(p['tranches'])} clips / {p['days']}d",
         f"raise {money(p['raise_needed_usd'])} into stables")
    card(d, 948, 140, 284, 130, "After plan (simulated)",
         f"{a['runway_months']} mo",
         f"stables {a['stable_pct']}% · cost {money(a['execution_cost_usd'])}", ACC)
    y = 310
    d.text((48, y), "Findings, worst first", font=font(24, True), fill=TX)
    y += 44
    colors = {"critical": CRIT, "warn": WARN, "info": INFO}
    for f in r["findings"][:5]:
        d.rectangle([48, y + 4, 54, y + 52], fill=colors[f["severity"]])
        d.text((70, y), f"[{f['severity']}] {f['title']}", font=font(20, True), fill=TX)
        for i, line in enumerate(wrap(d, f["detail"], font(17), 1120)[:1]):
            d.text((70, y + 28), line, font=font(17), fill=MUT)
        y += 66
    return img


def frame_positions(r) -> Image.Image:
    img, d = canvas("Positions: spot vs exitability",
                    "Days to exit at ≤1% estimated impact per clip")
    cols = [("Token", 48), ("Value", 420), ("Weight", 580),
            ("Pool liquidity", 720), ("Days to exit", 950), ("Risk", 1120)]
    y = 150
    for name, x in cols:
        d.text((x, y), name, font=font(17, True), fill=MUT)
    y += 36
    for x in r["positions"]:
        d.line([48, y - 6, W - 48, y - 6], fill=LINE)
        tags = (" stable" if x["is_stable"] else "") + \
               (" · mint auth live" if x["mint_authority"] else "") + \
               (" · freeze auth live" if x["freeze_authority"] else "")
        d.text((48, y), x["symbol"] + tags, font=font(19, True), fill=TX)
        d.text((420, y), money(x["value_usd"]), font=font(19), fill=TX)
        d.text((580, y), f"{x['weight_pct']}%" if x["weight_pct"] else "—",
               font=font(19), fill=TX)
        d.text((720, y), money(x["pool_liquidity_usd"]), font=font(19), fill=TX)
        d.text((950, y), str(x["days_to_exit"] or "—"), font=font(19),
               fill=CRIT if (x["days_to_exit"] or 0) > 60 else TX)
        rc = CRIT if x["risk_score"] >= 55 else WARN if x["risk_score"] >= 30 else ACC
        d.text((1120, y), str(x["risk_score"]), font=font(19, True), fill=rc)
        y += 40
    return img


def frame_plan(r) -> Image.Image:
    img, d = canvas("Rebalance plan — simulated, not executed",
                    "Lane A raises runway from liquid positions; "
                    "Lane B schedules the trapped tail")
    p, a = r["plan"], r["post_plan"]
    y = 150
    for tr in p["tranches"][:7]:
        d.text((48, y), f"Day {tr['day']}", font=font(19), fill=MUT)
        d.text((170, y), f"Sell {tr['symbol']}", font=font(19, True), fill=TX)
        d.text((420, y), money(tr["gross_usd"]), font=font(19), fill=TX)
        d.text((620, y), f"→ {money(tr['est_proceeds_usd'])}", font=font(19), fill=ACC)
        d.text((860, y), f"impact {tr['est_impact_pct']:.2f}%", font=font(19), fill=MUT)
        y += 38
    d.text((48, y + 6),
           f"… {len(p['tranches'])} clips over {p['days']} days, "
           f"proceeds {money(p['est_proceeds_usd'])} after impact + fees",
           font=font(18), fill=MUT)
    y += 70
    tail = p["tail_exit"]
    d.text((48, y), "Lane B — trapped tail (excluded from runway math)",
           font=font(23, True), fill=WARN)
    y += 42
    for row in tail["positions"]:
        d.text((48, y),
               f"{row['symbol']}: spot {money(row['spot_usd'])} · clips of "
               f"{money(row['clip_usd'])} · ~{row['days']} days · nets "
               f"{money(row['est_exit_proceeds_usd'])} ({row['haircut_pct']}% haircut)",
               font=font(19), fill=TX)
        y += 38
    y += 24
    d.text((48, y),
           f"After: stables {money(a['stable_usd'])} ({a['stable_pct']}%), "
           f"runway {a['runway_months']} months, execution cost "
           f"{money(a['execution_cost_usd'])}",
           font=font(20, True), fill=ACC)
    return img


def caption(img: Image.Image, text: str) -> Image.Image:
    img = img.copy()
    d = ImageDraw.Draw(img)
    d.rectangle([0, H - 92, W, H], fill=(0, 0, 0))
    lines = wrap(d, text, font(24, True), W - 120)[:2]
    for i, line in enumerate(lines):
        w = d.textlength(line, font=font(24, True))
        d.text(((W - w) / 2, H - 82 + i * 34), line, font=font(24, True), fill=TX)
    return img


def main() -> int:
    ASSETS.mkdir(exist_ok=True)
    r = RunwayGuard(cg=CoinGecko(api_key="")).run()
    frames = [frame_overview(r), frame_positions(r), frame_plan(r)]
    for i, img in enumerate(frames, 1):
        img.save(ASSETS / f"screenshot-{i}.png")
    (ASSETS / "demo-run.json").write_text(json.dumps(
        {k: v for k, v in r.items() if k != "memo_md"}, indent=2))
    (ASSETS / "demo-memo.md").write_text(r["memo_md"])

    scenes = [
        (frames[0], "A Solana treasury can look rich on spot prices — and still "
                    "have 4.3 months of stable runway.", 9),
        (frames[0], "Runway Guard audits concentration, runway and authority "
                    "risk from CoinGecko API data.", 9),
        (frames[1], "The part spot prices hide: MEW is 73% of its own pool. "
                    "A full exit takes about 145 clips.", 10),
        (frames[1], "Unvalued look-alike tokens are excluded from every total, "
                    "never silently priced.", 8),
        (frames[2], "The agent plans Lane A: 57 clips over 29 days from liquid "
                    "positions, each capped at 1% estimated impact.", 10),
        (frames[2], "Lane B schedules the trapped tail separately — it never "
                    "counts toward the runway target.", 9),
        (frames[2], "Simulated result: stables 7.9% to 40.4%, runway 4.3 to "
                    "22.2 months. Paper only; nothing is signed.", 10),
        (frames[0], "Run it with one command. Live mode: your wallet plus a "
                    "CoinGecko Analyst key. Data by CoinGecko API.", 9),
    ]
    tmp = ASSETS / "_frames"
    tmp.mkdir(exist_ok=True)
    concat = []
    for i, (img, text, secs) in enumerate(scenes):
        path = tmp / f"scene-{i:02d}.png"
        caption(img, text).save(path)
        concat.append(f"file '{path}'\nduration {secs}")
    concat.append(f"file '{tmp}/scene-{len(scenes) - 1:02d}.png'")
    (tmp / "concat.txt").write_text("\n".join(concat))
    out = ASSETS / "demo.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i",
         str(tmp / "concat.txt"), "-vf", "fps=30,format=yuv420p",
         "-c:v", "libx264", "-preset", "medium", "-crf", "20", str(out)],
        check=True, capture_output=True)
    print(f"wrote 3 screenshots, demo-run.json, demo-memo.md, {out} "
          f"({out.stat().st_size:,} bytes, {sum(s for _, _, s in scenes)}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
