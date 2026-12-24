"""为当前端子数据集生成待复核 ROI 候选版本，仅变换已有标签，不推断或补写类别。"""
import argparse
import json
import math
from pathlib import Path
import sys
import zipfile
import yaml
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'backend'))
from core.dataset_audit import audit_dataset


def prepare(source, target):
    if target.exists():
        raise ValueError('候选目录已存在，避免覆盖，请使用新版本目录')
    audit=audit_dataset(source)
    if audit['issues']: raise ValueError(audit['issues'][0])
    groups=[{'IPM1-T','IPM1-S','IPM1-R'},{'IPM1-U','IPM1-V','IPM1-W'},{'IPM1-FW','IPM1-FV','IPM1-FU'}]
    if set(audit['classes'].values()) != set.union(*groups):
        raise ValueError('此脚本只适用于当前已明确命名的九类端子，其他项目需另行定义区域')
    plans=[]
    for item in audit['images']:
        for index, group in enumerate(groups):
            selected=[box for box in item['objects'] if box['name'] in group]
            if not selected: continue
            points=[point for box in selected for point in box['points']]
            xs=[p[0]*item['width'] for p in points]; ys=[p[1]*item['height'] for p in points]
            # 留出上下文，避免只剩引脚像素而丢失端子附近的可辨认结构。
            margin=max(max(xs)-min(xs), max(ys)-min(ys))*.35
            left=max(0,math.floor(min(xs)-margin)); top=max(0,math.floor(min(ys)-margin))
            right=min(item['width'],math.ceil(max(xs)+margin)); bottom=min(item['height'],math.ceil(max(ys)+margin))
            for other in item['objects']:
                if other in selected: continue
                ox=[p[0]*item['width'] for p in other['points']]; oy=[p[1]*item['height'] for p in other['points']]
                if max(ox)>left and min(ox)<right and max(oy)>top and min(oy)<bottom:
                    raise ValueError(f"{item['image']} 的候选区域与其他已标注端子相交，需要人工裁剪")
            plans.append((item,index,selected,(left,top,right,bottom)))
    target.mkdir(parents=True)
    manifest={'review_required':True,'source':str(source),'excluded_empty_images':audit['empty_images'],
              'note':'只根据已有标签裁剪和转换外接矩形；不代表原标签完整或类别已人工核验。原图及标签未修改。', 'crops':[]}
    for split in ('train','val'):
        for kind in ('images','labels'): (target/split/kind).mkdir(parents=True)
    for item in audit['images']:
        related=[plan for plan in plans if plan[0] is item]
        if not related: continue
        with Image.open(source/item['image']) as original:
            for _,index,selected,bounds in related:
                left,top,right,bottom=bounds; width=right-left; height=bottom-top
                stem=Path(item['image']).stem+f'_roi{index+1}'
                original.crop(bounds).convert('RGB').save(target/item['split']/'images'/(stem+'.jpg'),quality=95)
                lines=[]
                for box in selected:
                    xs=[p[0]*item['width']-left for p in box['points']]; ys=[p[1]*item['height']-top for p in box['points']]
                    values=[(min(xs)+max(xs))/2/width,(min(ys)+max(ys))/2/height,(max(xs)-min(xs))/width,(max(ys)-min(ys))/height]
                    if not all(0<=v<=1 for v in values): raise ValueError('裁剪后坐标越界')
                    lines.append(str(box['class'])+' '+' '.join(f'{v:.8f}' for v in values))
                (target/item['split']/'labels'/(stem+'.txt')).write_text('\n'.join(lines)+'\n',encoding='utf-8')
                manifest['crops'].append({'source':item['image'],'split':item['split'],'crop':stem+'.jpg',
                                          'original_bounds':list(bounds),'objects':len(selected)})
    (target/'dataset.yaml').write_text(yaml.safe_dump({'path':'.','train':'train/images','val':'val/images','task':'detect',
        'nc':len(audit['classes']),'names':audit['classes']},allow_unicode=True,sort_keys=False),encoding='utf-8')
    (target/'review_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    (target/'README.md').write_text('# 待复核的端子 ROI 检测候选集\n\n仅根据已有标注生成。原多边形转为外接矩形，适用于框检测，不用于轮廓分割。\n未给32张空标签原图补标或判为背景；这些原图仍须复核。\n训练/验证按原图继承，同一原图的裁剪不会跨越划分；相同实物或相邻拍摄批次仍可能泄漏，需要进一步人工核对。\n人工核对裁剪范围、类别及漏标后，才能作为正式训练数据。\n',encoding='utf-8')
    with zipfile.ZipFile(target.with_suffix('.zip'),'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for file in target.rglob('*'):
            if file.is_file(): archive.write(file,file.relative_to(target))
    checked=audit_dataset(target)
    if checked['issues'] or checked['empty_images']: raise ValueError('候选集几何或文件检查失败')
    print(json.dumps({'crops':len(plans),'objects':sum(p['objects'] for p in manifest['crops']),
                      'excluded_unreviewed_originals':audit['empty_images'],'splits':checked['splits']},ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path); parser.add_argument('target',type=Path)
    args=parser.parse_args(); prepare(args.source.resolve(),args.target.resolve())
