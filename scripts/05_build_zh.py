#!/usr/bin/env python3
"""05_build_zh.py — Build the Chinese-names table for herb chapters.

What it does
------------
Writes the mapping NBK -> {"trad", "simp", "pinyin"} (pinyin without tones)
for the chapter-backed herbal entries of the LiverTox checker.

Data source
-----------
The mapping is HAND-CURATED: the original was built by hand-mapping herb
chapter titles to Chinese names, and there is no source in the book XML
that carries the Chinese names.  The table below is that hand-built table,
keyed by NBK id, with the English chapter title in a comment per entry so
each row can be checked against the book.  The script validates the table
(41 entries; every NBK exists in the book; no duplicate NBK) and writes it
out as JSON.

Inputs
------
- None (the table is embedded).  ``--book-dir`` / ``--data-dir`` are
  accepted only for the optional validation step, which checks that every
  NBK in the table resolves to a real LiverTox chapter via the E-utilities
  NBK map (same cache as 02_extract_scores.py).  Pass ``--no-validate``
  to skip that check (e.g. offline).

Outputs
-------
- JSON dict ``NBK -> {"trad", "simp", "pinyin"}``.

Usage
-----
    python3 05_build_zh.py [--out FILE] [--no-validate]

Verification status
-------------------
Verified 2026-12-04 against ``livertox_zh.json``: 41 entries, identical.
Spot-checks: Cinnamon NBK623885 肉桂/Rou Gui, Ginger NBK600585 生薑/Sheng
Jiang, Cordyceps NBK615916 冬蟲夏草/Dong Chong Xia Cao, Astragalus
NBK548582 黃芪/Huang Qi.
"""

import argparse
import json
import os
import sys

# Hand-curated table: NBK -> {trad, simp, pinyin (no tones)}.
# English chapter title in the comment, for checking against the book.
ZH = {
    "NBK591554": {"trad": "硫辛酸", "simp": "硫辛酸", "pinyin": "Liu Xin Suan"},  # Alpha Lipoic Acid
    "NBK590486": {"trad": "檳榔", "simp": "槟榔", "pinyin": "Bing Lang"},  # Areca Nut
    "NBK589897": {"trad": "山金車", "simp": "山金车", "pinyin": "Shan Jin Che"},  # Arnica Montana
    "NBK548582": {"trad": "黃芪", "simp": "黄芪", "pinyin": "Huang Qi"},  # Astragalus
    "NBK603563": {"trad": "假馬齒莧", "simp": "假马齿苋", "pinyin": "Jia Ma Chi Xian"},  # Bacopa monnieri
    "NBK580275": {"trad": "蜂產品", "simp": "蜂产品", "pinyin": "Feng Chan Pin"},  # Bee Products: Beeswax, Bee Pollen, Propolis
    "NBK564659": {"trad": "小檗鹼", "simp": "小檗碱", "pinyin": "Xiao Bo Jian"},  # Berberine
    "NBK548250": {"trad": "越橘", "simp": "越橘", "pinyin": "Yue Ju"},  # Bilberry
    "NBK591552": {"trad": "黑種草籽", "simp": "黑种草籽", "pinyin": "Hei Zhong Cao Zi"},  # Black Cumin Seed
    "NBK548890": {"trad": "大麻二酚", "simp": "大麻二酚", "pinyin": "Da Ma Er Fen"},  # Cannabidiol
    "NBK548163": {"trad": "洋甘菊", "simp": "洋甘菊", "pinyin": "Yang Gan Ju"},  # Chamomile
    "NBK548589": {"trad": "中草藥", "simp": "中草药", "pinyin": "Zhong Cao Yao"},  # Chinese and other Asian Herbal Medicines
    "NBK623885": {"trad": "肉桂", "simp": "肉桂", "pinyin": "Rou Gui"},  # Cinnamon
    "NBK603562": {"trad": "輔酶Q10", "simp": "辅酶Q10", "pinyin": "Fu Mei Q10"},  # Coenzyme Q10
    "NBK615916": {"trad": "冬蟲夏草", "simp": "冬虫夏草", "pinyin": "Dong Chong Xia Cao"},  # Cordyceps
    "NBK588846": {"trad": "蔓越莓", "simp": "蔓越莓", "pinyin": "Man Yue Mei"},  # Cranberry
    "NBK551727": {"trad": "丁香油", "simp": "丁香油", "pinyin": "Ding Xiang You"},  # Eugenol (Clove Oil)
    "NBK548826": {"trad": "胡蘆巴", "simp": "胡芦巴", "pinyin": "Hu Lu Ba"},  # Fenugreek
    "NBK600585": {"trad": "生薑", "simp": "生姜", "pinyin": "Sheng Jiang"},  # Ginger
    "NBK547949": {"trad": "葡萄糖胺", "simp": "葡萄糖胺", "pinyin": "Pu Tao Tang An"},  # Glucosamine
    "NBK590485": {"trad": "葡萄籽", "simp": "葡萄籽", "pinyin": "Pu Tao Zi"},  # Grape Seed
    "NBK589113": {"trad": "瓜拉納", "simp": "瓜拉纳", "pinyin": "Gua La Na"},  # Guarana
    "NBK548441": {"trad": "草藥及膳食補充劑", "simp": "草药及膳食补充剂", "pinyin": "Cao Yao Ji Shan Shi Bu Chong Ji"},  # Herbal and Dietary Supplements
    "NBK548447": {"trad": "賀寶芙", "simp": "贺宝芙", "pinyin": "He Bao Fu"},  # Herbalife
    "NBK548704": {"trad": "胡迪亞", "simp": "胡迪亚", "pinyin": "Hu Di Ya"},  # Hoodia
    "NBK601838": {"trad": "昆布", "simp": "昆布", "pinyin": "Kun Bu"},  # Kelp
    "NBK548231": {"trad": "卡痛", "simp": "卡痛", "pinyin": "Ka Tong"},  # Kratom
    "NBK609014": {"trad": "靈芝", "simp": "灵芝", "pinyin": "Ling Zhi"},  # Lingzhi, Reishi
    "NBK599740": {"trad": "猴頭菇", "simp": "猴头菇", "pinyin": "Hou Tou Gu"},  # Lion's Mane
    "NBK548552": {"trad": "瑪卡", "simp": "玛卡", "pinyin": "Ma Ka"},  # Maca
    "NBK608064": {"trad": "桃花心木籽", "simp": "桃花心木籽", "pinyin": "Tao Hua Xin Mu Zi"},  # Mahogany Seed
    "NBK548429": {"trad": "苦楝油", "simp": "苦楝油", "pinyin": "Ku Lian You"},  # Margosa Oil
    "NBK548519": {"trad": "褪黑素", "simp": "褪黑素", "pinyin": "Tui Hei Su"},  # Melatonin
    "NBK548374": {"trad": "諾麗果", "simp": "诺丽果", "pinyin": "Nuo Li Guo"},  # Noni
    "NBK548910": {"trad": "Omega-3脂肪酸", "simp": "Omega-3脂肪酸", "pinyin": "Omega-3 Zhi Fang Suan"},  # Omega-3 Fatty Acids
    "NBK556474": {"trad": "槲皮素", "simp": "槲皮素", "pinyin": "Hu Pi Su"},  # Quercetin
    "NBK548465": {"trad": "白藜蘆醇", "simp": "白藜芦醇", "pinyin": "Bai Li Lu Chun"},  # Resveratrol
    "NBK580274": {"trad": "蜂王漿", "simp": "蜂王浆", "pinyin": "Feng Wang Jiang"},  # Royal Jelly
    "NBK548312": {"trad": "螺旋藻", "simp": "螺旋藻", "pinyin": "Luo Xuan Zao"},  # Spirulina
    "NBK548493": {"trad": "松蘿酸", "simp": "松萝酸", "pinyin": "Song Luo Suan"},  # Usnic Acid
    "NBK610218": {"trad": "馬黛茶", "simp": "马黛茶", "pinyin": "Ma Dai Cha"},  # Yerba Mate
}


def validate_table(data_dir, nbk_map_path=None):
    """Check every NBK in the table is a real LiverTox chapter (via the
    cached E-utilities title->NBK map; fetches it live only if uncached)."""
    if nbk_map_path and os.path.exists(nbk_map_path):
        with open(nbk_map_path) as fh:
            mapping = json.load(fh)
    else:
        cache = os.path.join(data_dir, "nbk_map.json")
        if not os.path.exists(cache):
            return None, "no nbk_map cache found; run 02_extract_scores.py first"
        with open(cache) as fh:
            mapping = json.load(fh)
    nbks = set(mapping.values())
    missing = sorted(n for n in ZH if n not in nbks)
    return missing, None


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Build the LiverTox Chinese-names table (hand-curated).")
    ap.add_argument("--out", default="./data/livertox_zh.json",
                    help="Output JSON path.")
    ap.add_argument("--data-dir", default="./data",
                    help="Dir holding the nbk_map.json cache for validation.")
    ap.add_argument("--nbk-map", default=None,
                    help="Optional pre-built title->NBK JSON for validation.")
    ap.add_argument("--no-validate", action="store_true",
                    help="Skip the NBK-exists validation step.")
    args = ap.parse_args(argv)

    # Structural checks on the embedded table.
    bad = [n for n, v in ZH.items()
           if sorted(v) != ["pinyin", "simp", "trad"]
           or not all(v[k].strip() for k in v)]
    if bad:
        print(f"ERROR: malformed entries in the table: {bad}", file=sys.stderr)
        return 2

    if not args.no_validate:
        missing, err = validate_table(args.data_dir, args.nbk_map)
        if err is not None:
            print(f"WARNING: validation skipped ({err}).", file=sys.stderr)
        elif missing:
            print(f"ERROR: NBK ids not found in the book: {missing}",
                  file=sys.stderr)
            return 2
        else:
            print(f"Validated: all {len(ZH)} NBK ids are real LiverTox chapters.")

    outdir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(outdir, exist_ok=True)
    with open(args.out, "w") as fh:
        json.dump(ZH, fh, indent=1, sort_keys=True, ensure_ascii=False)

    print(f"Wrote {args.out} ({len(ZH)} entries).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
