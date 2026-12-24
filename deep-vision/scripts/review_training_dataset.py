"""生成可离线查看的标注复核清单，原图和标签只读，空标签不会自动补写。"""
import argparse
import base64
import csv
import html
import io
import json
from pathlib import Path
import sys
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'backend'))
from core.dataset_audit import audit_dataset


def generate(root, output):
    audit = audit_dataset(root)
    output.mkdir(parents=True, exist_ok=True)
    (output/'audit.json').write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding='utf-8')
    with (output/'待复核清单.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['图片', '划分', '当前目标数', '需复核原因', '人工结论（补标/真实背景）'])
        for item in audit['images']:
            if item['status'] != 'labeled':
                writer.writerow([item['image'], item['split'], len(item['objects']), '；'.join(item['issues']) or '空标签，尚未确认是否真实背景', ''])
    cards = []
    for item in audit['images']:
        with Image.open(root/item['image']) as image:
            image.draft('RGB', (480,640)); image.thumbnail((480,640))
            data=io.BytesIO(); image.convert('RGB').save(data, format='JPEG', quality=80)
        src='data:image/jpeg;base64,'+base64.b64encode(data.getvalue()).decode()
        boxes=[]
        for box in item['objects']:
            points=' '.join(f'{p[0]},{p[1]}' for p in box['points'])
            color=f'hsl({box["class"]*40} 95% 55%)'
            x,y=box['points'][0]
            boxes.append(f'<polygon points="{points}" fill="none" stroke="{color}" stroke-width=".004"/><text x="{x}" y="{max(.025,y)}" font-size=".024" fill="{color}">{html.escape(box["name"])}</text>')
        status='needs_review' if item['status'] != 'labeled' else 'labeled'
        cards.append(f'<article data-status="{status}"><h3>{html.escape(Path(item["image"]).name[:6])} · {item["split"]} · {len(item["objects"])} 个目标</h3><p>{"待人工复核，不能直接当作背景" if status=="needs_review" else "已有标签，仍需核对漏标和类别"}</p><div class="photo"><img loading="lazy" src="{src}"><svg viewBox="0 0 1 1" preserveAspectRatio="none">{"".join(boxes)}</svg></div><small>{html.escape(item["image"])}</small></article>')
    document='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>电路板数据集标注复核</title>
<style>body{font:16px system-ui;background:#f5f7fb;color:#243047;margin:24px}header{position:sticky;top:0;background:white;padding:16px;z-index:2;border-radius:10px}button{padding:10px;margin-right:8px;cursor:pointer}main{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px;margin-top:16px}article{background:white;padding:16px;border-radius:10px}.photo{position:relative}.photo img{display:block;width:100%}.photo svg{position:absolute;inset:0;width:100%;height:100%}small{overflow-wrap:anywhere}h3{margin:0}article p{color:#a15b12}</style>
<header><h2>yolo_dataset_verified 标注复核</h2><p>空标签表示尚无标注，是否真实背景需人工确认。已有标签也不代表标注完整。本报告没有修改原图或标签。</p><p>共有 IMAGES 张图片，EMPTY 张空标签待复核。补齐后请使用不同实物/拍摄批次组成独立验证集。</p><button onclick="filter('needs_review')">只看待复核</button><button onclick="filter('labeled')">只看已有标注</button><button onclick="filter('all')">全部图片</button></header><main>CARDS</main>
<script>function filter(value){document.querySelectorAll('article').forEach(card=>card.hidden=value!=='all'&&card.dataset.status!==value)}filter('needs_review')</script></html>'''
    document=document.replace('IMAGES',str(len(audit['images']))).replace('EMPTY',str(audit['empty_images'])).replace('CARDS',''.join(cards))
    if not audit['empty_images']:
        document = document.replace("filter('needs_review')</script>", "filter('all')</script>")
    (output/'标注复核.html').write_text(document, encoding='utf-8')
    print(json.dumps({'images':len(audit['images']),'needs_review':audit['empty_images'],'output':str(output)}, ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', type=Path)
    parser.add_argument('output', type=Path)
    args=parser.parse_args()
    generate(args.dataset.resolve(), args.output.resolve())
