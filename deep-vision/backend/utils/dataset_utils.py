"""
数据集管理工具类
封装数据集上传、验证、结构修复等操作
"""

import os
import shutil
import random
import math
import yaml
from pathlib import Path
from typing import Optional, Tuple, Dict
import logging

logger = logging.getLogger(__name__)


def training_dataset_issue(source: Path) -> str | None:
    """Check the label prerequisites before scheduling YOLO training."""
    root = source.parent if source.is_file() else source
    config_path = source if source.is_file() else root / 'dataset.yaml'
    config = {}
    if config_path.is_file():
        try:
            config = yaml.safe_load(config_path.read_text(encoding='utf-8-sig'))
        except (UnicodeError, yaml.YAMLError):
            return '数据集的 YAML 配置无法读取，请检查文件格式。'
        if not isinstance(config, dict):
            return '数据集的 YAML 配置无效，请检查文件内容。'

    split = config.get('train', 'train')
    standard_paths = (root / 'train', root / 'train' / 'images')
    if isinstance(split, str) and (root / split).resolve() in standard_paths and standard_paths[1].is_dir():
        labels = (root / 'train' / 'labels').rglob('*.txt')
        if not any(label.is_file() and label.read_text(encoding='utf-8-sig', errors='replace').strip()
                   for label in labels):
            return '训练集没有目标标注。请先在「数据标注」完成标注，导出 YOLO 数据集 ZIP，上传后重新选择。'

    classes_file = root / 'classes.txt'
    names = config.get('names')
    if (not isinstance(names, (list, dict)) or not names) and not (
        classes_file.is_file() and classes_file.read_text(encoding='utf-8-sig', errors='replace').strip()
    ):
        return '数据集缺少类别映射。请上传带有 classes.txt 或 dataset.yaml（含 names）的 YOLO 数据集。'
    return None


def read_classes_file(path: Path) -> dict[int, str]:
    mapping = {}
    if path.is_file():
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            if not line.strip():
                continue
            index, separator, name = line.partition(':')
            if separator and index.strip().isdigit():
                mapping[int(index.strip())] = name.strip()
            else:
                mapping[len(mapping)] = line.strip()
    return mapping


class DatasetManager:
    """数据集管理器"""
    
    def __init__(self, datasets_dir: str = "datasets"):
        """
        初始化数据集管理器
        
        Args:
            datasets_dir: 数据集根目录
        """
        self.datasets_dir = Path(datasets_dir)
        self.datasets_dir.mkdir(exist_ok=True)
    
    def normalize_root(self, dataset_path: Path) -> bool:
        """识别 ZIP 的单一外包装目录，保留内部 train/val 划分及标签，不重新随机拆分。"""
        if (dataset_path / 'dataset.yaml').is_file():
            return False
        candidates = [p.parent for p in dataset_path.rglob('dataset.yaml')
                      if p.parent != dataset_path and self.validate_structure(p.parent)]
        if not candidates:
            return False
        if len(candidates) != 1:
            from fastapi import HTTPException
            raise HTTPException(422, '压缩包包含多个数据集，请分别上传')
        source = candidates[0]
        children = list(source.iterdir())
        # 先检查全部冲突；旧版本生成的空目录可以替换，任何非空文件均不能覆盖。
        for child in children:
            target = dataset_path / child.name
            if target.exists() and (not target.is_dir() or any(p.is_file() for p in target.rglob('*'))):
                from fastapi import HTTPException
                raise HTTPException(422, f'数据集包装目录与外层内容冲突：{child.name}')
        for child in children:
            target = dataset_path / child.name
            if target.exists():
                for folder in sorted(target.rglob('*'), key=lambda p: len(p.parts), reverse=True):
                    folder.rmdir()
                target.rmdir()
            child.rename(target)
        # 仅移除空包装目录，绝不递归删除原图或标签。
        while source != dataset_path:
            parent = source.parent
            if any(source.iterdir()):
                break
            source.rmdir()
            source = parent
        return True

    def validate_structure(self, dataset_path: Path) -> bool:
        """
        验证数据集结构是否符合YOLO格式
        
        Args:
            dataset_path: 数据集路径
            
        Returns:
            验证通过返回True
        """
        required_dirs = ['train', 'val']
        for dir_name in required_dirs:
            images_dir = dataset_path / dir_name / 'images'
            labels_dir = dataset_path / dir_name / 'labels'
            
            if not images_dir.exists() or not labels_dir.exists():
                return False
        
        return True
    
    def fix_structure(self, dataset_path: Path, train_ratio: float = 0.8) -> Tuple[int, int]:
        """
        修复数据集结构,自动创建train/val目录并分割数据
        
        Args:
            dataset_path: 数据集路径
            train_ratio: 训练集比例
            
        Returns:
            (训练集数量, 验证集数量)元组
        """
        logger.info("检测到数据集缺少train/val目录结构,正在自动修复...")
        
        # 创建必要的目录
        train_path = dataset_path / 'train'
        val_path = dataset_path / 'val'
        test_path = dataset_path / 'test'
        
        for split_path in [train_path, val_path, test_path]:
            (split_path / 'images').mkdir(parents=True, exist_ok=True)
            (split_path / 'labels').mkdir(parents=True, exist_ok=True)
        
        # 收集所有图片和标注文件
        all_images = []
        
        for root, dirs, files in os.walk(dataset_path):
            # 跳过已创建的train/val/test目录
            if any(subdir in root for subdir in ['train', 'val', 'test']):
                continue
            
            for file_name in files:
                if file_name.lower().endswith(('.jpg', '.jpeg', '.png')):
                    file_path = Path(root) / file_name
                    all_images.append(file_path)
        
        # 按比例分割数据
        random.shuffle(all_images)
        train_count = int(len(all_images) * train_ratio)
        train_images = all_images[:train_count]
        val_images = all_images[train_count:]
        
        # 移动训练集文件
        for img_path in train_images:
            self._move_image_and_label(img_path, train_path)
        
        # 移动验证集文件
        for img_path in val_images:
            self._move_image_and_label(img_path, val_path)
        
        logger.info(f"数据集结构修复完成:训练集{len(train_images)}张,验证集{len(val_images)}张")
        return len(train_images), len(val_images)
    
    def _move_image_and_label(self, img_path: Path, target_dir: Path):
        """
        移动图片及其对应的标注文件
        
        Args:
            img_path: 图片路径
            target_dir: 目标目录
        """
        img_name = img_path.name
        label_name = img_path.stem + '.txt'
        label_path = img_path.parent / label_name
        
        # 移动图片
        target_img = target_dir / 'images' / img_name
        if img_path.exists():
            shutil.move(str(img_path), str(target_img))
        
        # 移动对应的标注文件(如果存在)
        target_label = target_dir / 'labels' / label_name
        if label_path.exists():
            shutil.move(str(label_path), str(target_label))
    
    def fix_yaml_config(self, dataset_path: Path) -> bool:
        """
        修复dataset.yaml文件的路径配置
        
        Args:
            dataset_path: 数据集路径
            
        Returns:
            修复成功返回True
        """
        yaml_path = dataset_path / 'dataset.yaml'
        if not yaml_path.exists():
            return False
        
        try:
            with open(yaml_path, 'r', encoding='utf-8') as f:
                yaml_content = yaml.safe_load(f)
            
            # 修复path字段为绝对路径
            if 'path' in yaml_content:
                if yaml_content['path'] in ['.', '/path/to/your/dataset']:
                    yaml_content['path'] = str(dataset_path)
                    
                    # 写回修复后的配置
                    with open(yaml_path, 'w', encoding='utf-8') as f:
                        yaml.dump(yaml_content, f, default_flow_style=False, allow_unicode=True)
                    
                    logger.info(f"已修复dataset.yaml路径配置: {dataset_path}")
                    return True
        except Exception as e:
            logger.warning(f"修复dataset.yaml失败: {e}")
            return False
        
        return True
    
    def analyze_dataset(self, dataset_path: Path) -> Dict[str, int]:
        """
        分析数据集统计信息
        
        Args:
            dataset_path: 数据集路径
            
        Returns:
            包含统计信息的字典
        """
        # 统一递归扫描 train/val/test 和子目录，不因为外层存在空 train/val 就漏掉文件。
        image_suffixes = {'.jpg', '.jpeg', '.png', '.bmp', '.webp', '.tif', '.tiff'}
        files = [p for p in dataset_path.rglob('*') if p.is_file() and not p.is_symlink()]
        images = [p for p in files if p.suffix.lower() in image_suffixes]
        adjacent_labels = {p.with_suffix('.txt') for p in images}
        labels = [p for p in files if p.suffix.lower() == '.txt'
                  and p.name.lower() not in {'classes.txt', 'readme.txt'}
                  and ('labels' in p.relative_to(dataset_path).parts or p in adjacent_labels)]
        annotation_count = 0
        for label in labels:
            # 一行代表一个目标；空标签文件作为背景样本，不计入目标数。
            for line in label.read_text(encoding='utf-8-sig', errors='replace').splitlines():
                parts = line.split()
                if len(parts) == 5 or (len(parts) >= 7 and len(parts) % 2 == 1):
                    try:
                        if int(parts[0]) >= 0:
                            values = [float(value) for value in parts[1:]]
                            if all(math.isfinite(value) for value in values):
                                annotation_count += 1
                    except ValueError:
                        pass
        return {'image_count': len(images), 'label_count': len(labels),
                'annotation_count': annotation_count,
                'size': sum(p.stat().st_size for p in files), 'statistics_version': 2}

    def delete_dataset(self, dataset_id: str) -> bool:
        """
        删除数据集
        
        Args:
            dataset_id: 数据集ID
            
        Returns:
            删除成功返回True
        """
        dataset_path = self.datasets_dir / dataset_id
        
        if not dataset_path.exists():
            logger.warning(f"数据集不存在: {dataset_id}")
            return False
        
        try:
            shutil.rmtree(dataset_path)
            logger.info(f"数据集已删除: {dataset_id}")
            return True
        except Exception as e:
            logger.error(f"删除数据集失败: {e}")
            return False
    
    def list_datasets(self) -> list:
        """
        列出所有数据集
        
        Returns:
            数据集ID列表
        """
        if not self.datasets_dir.exists():
            return []
        
        return [d.name for d in self.datasets_dir.iterdir() if d.is_dir()]

