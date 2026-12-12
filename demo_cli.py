"""Offline portfolio demo: copies synthetic inputs and creates a hash inventory."""
from pathlib import Path
import argparse, csv, hashlib, shutil

def inventory(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if source == destination or source in destination.parents or destination in source.parents:
        raise ValueError("Source and destination must be separate directory trees")
    entries = []
    for item in sorted(source.rglob('*')):
        if not item.is_file() or item.is_symlink():
            continue
        relative = item.relative_to(source)
        group = item.suffix.lower().lstrip('.') or 'no-extension'
        target = destination / group / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(item.read_bytes()).hexdigest()
        if target.exists() and target.read_bytes() != item.read_bytes():
            raise FileExistsError(str(target))
        shutil.copy2(item, target)
        entries.append((str(relative), str(target.relative_to(destination)), item.stat().st_size, digest))
    destination.mkdir(parents=True, exist_ok=True)
    with (destination/'inventory.csv').open('w', newline='', encoding='utf-8') as out:
        writer=csv.writer(out); writer.writerow(['source','copy','bytes','sha256']); writer.writerows(entries)
    return entries

if __name__ == '__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--output',type=Path,default=Path('demo-output'))
    args=parser.parse_args()
    source=args.output.resolve().parent/'demo-input-synthetic'
    source.mkdir(parents=True,exist_ok=True)
    for name,content in {'sample.txt':'Synthetic portfolio example\n','summary.csv':'item,value\nexample,250\n'}.items():
        p=source/name
        if not p.exists(): p.write_text(content,encoding='utf-8')
    rows=inventory(source,args.output)
    print(f'{len(rows)} synthetic files copied; inventory: {args.output / "inventory.csv"}')
