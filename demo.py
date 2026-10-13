"""Synthetic, deterministic audit-support demo. Python standard library only."""
from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
from decimal import Decimal, ROUND_HALF_UP, localcontext
from pathlib import Path

FIELDS = ("prior_balance", "current_balance", "prior_interest", "current_interest")
LABELS = {"prior_balance": "前期末借入金残高", "current_balance": "当期末借入金残高",
          "prior_interest": "前期支払利息", "current_interest": "当期支払利息計上額"}
LIMIT = 10**15
WARNING = "前期・当期を各12か月、利率に大きな変化がないと仮定し、前期末残高を前期平均残高の代理にした推定です。契約金利・借入日・返済日による厳密な再計算ではありません。"


def validate(data):
    if not isinstance(data, dict) or data.get("synthetic") is not True:
        raise ValueError("synthetic: true を明記した架空データを使用してください。")
    cases = data.get("cases")
    if not isinstance(cases, list) or not 1 <= len(cases) <= 20:
        raise ValueError("cases は1〜20件の配列にしてください。")
    ids = set()
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("各事例はオブジェクトにしてください。")
        for key in ("id", "title", "context"):
            if not isinstance(case.get(key), str) or not 1 <= len(case[key]) <= 500:
                raise ValueError(f"{key} は1〜500文字の文字列にしてください。")
        if case["id"] in ids:
            raise ValueError("事例IDが重複しています。")
        ids.add(case["id"])
        for key in FIELDS:
            if key not in case:
                raise ValueError(f"{key} がありません。不明値は null にしてください。")
            value = case[key]
            if value is not None and (type(value) is not int or not 0 <= value <= LIMIT):
                raise ValueError(f"{key} は0〜{LIMIT}の整数円または null にしてください。")
    return cases


def calculate(case):
    with localcontext() as ctx:
        ctx.prec = 64
        return _calculate(case)


def _calculate(case):
    values = {key: Decimal(case[key]) if case[key] is not None else None for key in FIELDS}
    pb, cb, pi, ci = (values[key] for key in FIELDS)
    average = (pb + cb) / 2 if pb is not None and cb is not None else None
    rate = pi / pb if pi is not None and pb is not None and pb > 0 else None
    # Calculate with the unrounded average, as the original procedure does.
    estimate = int((average * rate).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) if average is not None and rate is not None else None
    difference = int(ci) - estimate if ci is not None and estimate is not None else None
    missing = [LABELS[key] for key in FIELDS if case[key] is None]
    reasons = [f"未入力：{name}" for name in missing]
    if pb == 0:
        reasons.append("前期末残高が0円のため、代理利率を算定できません。")
    return {"id": case["id"], "title": case["title"], "context": case["context"],
            "input": {key: case[key] for key in FIELDS},
            "average_balance": str(average) if average is not None else None,
            "proxy_rate": str(rate) if rate is not None else None,
            "estimated_interest": estimate, "difference": difference,
            "calculation_status": "算定不能" if estimate is None else ("比較不能" if difference is None else "算定値あり"),
            "reasons": reasons, "review_status": "会計士による確認前",
            "limitation": WARNING}


def yen(value):
    return "算定不能／未入力" if value is None else f"{Decimal(str(value)):,} 円"


def render_report(results, digest):
    esc = lambda value: html.escape(str(value), quote=True)
    cards = []
    for r in results:
        rows = "".join(f"<tr><th>{LABELS[key]}</th><td>{esc(yen(r['input'][key]))}</td></tr>" for key in FIELDS)
        rate = "算定不能" if r["proxy_rate"] is None else f"{Decimal(r['proxy_rate']) * 100:.6f}%"
        cards.append(f'''<section class="case"><p class="eyebrow">{esc(r['id'])} / {esc(r['calculation_status'])}</p>
<h2>{esc(r['title'])}</h2><p>{esc(r['context'])}</p><div class="grid"><table><caption>架空の入力値</caption>{rows}</table>
<div class="result"><span>推定支払利息</span><strong>{esc(yen(r['estimated_interest']))}</strong><span>計上額 − 推定額</span><strong>{esc(yen(r['difference']))}</strong>
<p>平均残高：{esc(yen(r['average_balance']))}<br>代理利率：{esc(rate)}</p></div></div>
<p class="notice">{esc(' / '.join(r['reasons']) if r['reasons'] else '差額は判断の材料です。0円でも対象の漏れや契約条件の妥当性は確認されていません。')}</p>
<details><summary>会計士が確認すること</summary><ul><li>対象とした借入金・社債が漏れていないか。</li><li>借入・返済の時期や金利変更により、推定の前提が崩れていないか。</li><li>契約書や返済予定表に照らして、差異をどう説明するか。</li><li>追加手続と判断理由を、元の監査調書へどう記録するか。</li></ul></details>
<p class="review">確認状態：{esc(r['review_status'])}。このデモは判断・署名を確定しません。</p></section>''')
    return '''<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>支払利息の推定を、手元で確かめる | 星野宇潮</title>
<style>
:root{font-family:system-ui,"Yu Gothic",sans-serif;color:#1a3340;background:#eef3f5;line-height:1.8}*{box-sizing:border-box}body{margin:0}main{max-width:960px;margin:auto;padding:48px 24px}h1{font-size:clamp(28px,5vw,42px);line-height:1.4;margin:12px 0 20px}h2{font-size:23px;margin:6px 0}a{color:#14616d}header{padding:12px 0 32px}.eyebrow{letter-spacing:.09em;font-size:12px;color:#376a75;font-weight:700}.lead{max-width:740px;font-size:18px}.case,.intro{background:white;border:1px solid #d4dfe4;border-radius:16px;padding:28px;margin:24px 0}.grid{display:grid;grid-template-columns:1.2fr 1fr;gap:24px}table{width:100%;border-collapse:collapse;font-size:14px}caption{text-align:left;font-weight:700;padding-bottom:8px}th,td{padding:10px 8px;border-bottom:1px solid #dce5e8;text-align:left}td{text-align:right}th{font-weight:500}.result{background:#eaf3f1;padding:20px;border-radius:10px}.result span{font-size:13px;display:block}.result strong{display:block;font-size:26px;font-variant-numeric:tabular-nums}.result p{font-size:13px}.notice{background:#fff5de;padding:12px 16px;border-left:3px solid #b88226;font-size:14px}.review,footer{font-size:13px;color:#506875}summary{cursor:pointer;font-weight:600;padding:8px 0}code{overflow-wrap:anywhere}footer{margin:32px 0}@media(max-width:650px){main{padding:24px 14px}.grid{grid-template-columns:1fr}.case,.intro{padding:20px}th,td{padding:8px 4px}h2{font-size:20px}}@media print{body{background:white}main{padding:0}.case{break-inside:avoid}details{display:none}}
</style><main><header><p class="eyebrow">AUDIT SUPPORT / REPRODUCIBLE DEMO</p><h1>支払利息の推定を、<br>手元で確かめる。</h1><p class="lead">同じ入力から同じ算定値を出し、差異の理由は人が確認する。監査支援ツール「右筆」の計算方法をもとにした、架空データの公開教材です。</p>
<p>制作：星野宇潮（公認会計士・税理士） · 2026年9月24日</p><p><a href="https://github.com/USHIKUNDESUYO/audit-interest-demo">コード・実行手順</a> / <a href="https://github.com/USHIKUNDESUYO/audit-interest-demo/blob/main/docs/article.md">解説記事</a></p></header>
<section class="intro"><h2>この結果の作り方</h2><p>Pythonであらかじめ計算した結果を表示しています。生成AIや外部APIは使っていません。右筆全体のAI機能や性能を実演するものではなく、AIを業務に取り入れる際にも必要な数値の確認を扱います。</p>
<p>平均残高 ＝（前期末残高 ＋ 当期末残高）÷ 2<br>代理利率 ＝ 前期支払利息 ÷ 前期末残高<br>推定支払利息 ＝ 平均残高 × 代理利率（円未満四捨五入）</p><p class="notice">''' + WARNING + '''</p><p>入力を変える場合は、リポジトリの架空データJSONを編集して再実行してください。表示される事例・金額はすべて架空で、利用者の実測結果ではありません。</p></section>''' + "".join(cards) + f'''<footer>生成元データ SHA-256: <code>{digest}</code><br>実行手順・入力例・期待出力・自動テストをリポジトリに収録。端末上で実行でき、APIキーは不要です。</footer></main></html>'''


def unique_fields(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError(f"JSONの項目名 {key!r} が同じオブジェクト内で重複しています。1つに直してください。")
        values[key] = value
    return values


def build(source, out):
    raw = source.read_bytes()
    data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_fields)
    results = [calculate(case) for case in validate(data)]
    digest = hashlib.sha256(raw).hexdigest()
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps({"synthetic": True, "input_sha256": digest, "results": results}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (out / "results.csv").open("w", newline="", encoding="utf-8-sig") as fp:
        fields = ["id", "estimated_interest", "difference", "calculation_status", "review_status"]
        writer = csv.DictWriter(fp, fieldnames=fields)
        writer.writeheader()
        for result in results:
            # Prefix spreadsheet formula-like strings; numbers remain numeric.
            row = {key: result[key] for key in fields}
            for key, value in row.items():
                if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                    row[key] = "'" + value
            writer.writerow(row)
    (out / "index.html").write_text(render_report(results, digest), encoding="utf-8")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="架空データで支払利息の推定を再現します（AI不使用）。")
    parser.add_argument("--input", type=Path, default=Path(__file__).parent / "data" / "synthetic.json")
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "docs")
    args = parser.parse_args()
    try:
        results = build(args.input, args.out)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"入力または出力を確認してください: {exc}\n")
    print(f"Generated {len(results)} synthetic cases: {args.out / 'index.html'}")
