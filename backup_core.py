"""存档备份与恢复，仅使用 Python 标准库。"""
import json
import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

AUTO_NAME = 'load_target_backup'


def timestamp():
    return datetime.now().strftime('%Y.%m.%d-%H.%M.%S')


def validate_name(name):
    if not name or name in ('.', '..') or name.endswith((' ', '.')):
        raise ValueError('存档名不能为空，也不能以空格或句点结尾。')
    if any(c in '<>:"/\\|?*' or ord(c) < 32 for c in name):
        raise ValueError('存档名包含 Windows 不允许的字符。')
    if name.split('.')[0].upper() in {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}:
        raise ValueError('此存档名为 Windows 保留名称。')
    if name.casefold() == AUTO_NAME.casefold() or name.startswith('.pending-'):
        raise ValueError('此名称由工具保留，请使用其他名称。')


def paths(target, storage):
    if not str(target).strip() or not str(storage).strip():
        raise ValueError('请填写备份目标路径和保存路径。')
    target, storage = Path(target).resolve(), Path(storage).resolve()
    if target == storage or target in storage.parents or storage in target.parents:
        raise ValueError('备份目标路径和保存路径不能相同或互相包含。')
    if target.exists() and not target.is_dir():
        raise ValueError('备份目标必须是目录。')
    return target, storage


def copy_directory(source, destination):
    # 拒绝链接和目录联接，避免跟随到存档目录之外或产生递归。
    for root, dirs, files in os.walk(source, followlinks=False):
        for name in dirs + files:
            p = Path(root) / name
            if p.is_symlink() or p.is_junction():
                raise ValueError(f'存档中包含链接或目录联接，无法安全备份：{p}')
    if source.is_symlink() or source.is_junction():
        raise ValueError('存档目录不能是链接或目录联接。')
    shutil.copytree(source, destination)


def publish(staged, destination):
    old = None
    if destination.exists():
        old = Path(tempfile.mkdtemp(prefix='.pending-old-', dir=destination.parent))
        old.rmdir()
        destination.rename(old)
    try:
        staged.rename(destination)
    except Exception:
        if old:
            old.rename(destination)
        raise
    if old:
        shutil.rmtree(old)


def save_backup(target, storage, name, description, overwrite=False, automatic=False, image=None):
    target, storage = paths(target, storage)
    if not automatic:
        validate_name(name)
    if not target.is_dir():
        raise ValueError('实际存档目录不存在。')
    storage.mkdir(parents=True, exist_ok=True)
    destination = storage / name
    if destination.exists() and not overwrite:
        raise FileExistsError('同名存档已存在。')
    staged = Path(tempfile.mkdtemp(prefix='.pending-', dir=storage))
    try:
        copy_directory(target, staged / 'data')
        if image is not None:
            preview = image.copy()
            preview.thumbnail((640, 360))
            preview.convert('RGB').save(staged / 'preview.jpg', quality=85)
        (staged / 'metadata.json').write_text(json.dumps({
            'name': name, 'description': description,
            'created_at': datetime.now().isoformat(timespec='seconds'),
            'original_path': str(target),
        }, ensure_ascii=False, indent=2), encoding='utf-8')
        publish(staged, destination)
    finally:
        if staged.exists():
            shutil.rmtree(staged)


def list_backups(storage):
    result = []
    storage = Path(storage)
    if not storage.is_dir():
        return result
    for folder in storage.iterdir():
        if folder.name.casefold() == AUTO_NAME.casefold() or folder.name.startswith('.pending-'):
            continue
        try:
            meta = json.loads((folder / 'metadata.json').read_text(encoding='utf-8'))
            if (folder / 'data').is_dir() and isinstance(meta, dict):
                result.append((folder, str(meta.get('description', ''))))
        except (OSError, ValueError):
            continue
    return sorted(result, key=lambda item: item[0].name.casefold(), reverse=True)


def summary(description):
    text = ' '.join(description.split())
    width = lambda c: 2 if '\u3400' <= c <= '\u9fff' or '\uf900' <= c <= '\ufaff' else 1
    if sum(map(width, text)) <= 20:
        return text
    out, count = '', 0
    for c in text:
        if count + width(c) > 17:
            break
        out += c
        count += width(c)
    return out + '...'


def load_backup(target, storage, backup):
    target, storage = paths(target, storage)
    backup = Path(backup).resolve()
    if backup.parent != storage or not (backup / 'data').is_dir():
        raise ValueError('所选备份无效。')
    target.parent.mkdir(parents=True, exist_ok=True)
    stage_root = Path(tempfile.mkdtemp(prefix='.save-restore-', dir=target.parent))
    try:
        copy_directory(backup / 'data', stage_root / 'ready')
        if target.exists():
            save_backup(target, storage, AUTO_NAME, '加载前自动备份 ' + timestamp(), overwrite=True, automatic=True)
            # 先移出旧目录，使目标路径彻底清空，保留旧目录用于失败回滚。
            target.rename(stage_root / 'previous')
        try:
            (stage_root / 'ready').rename(target)
        except Exception:
            if (stage_root / 'previous').exists():
                (stage_root / 'previous').rename(target)
            raise
    finally:
        shutil.rmtree(stage_root)
