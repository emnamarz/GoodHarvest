import sqlite3
from pathlib import Path
from datetime import datetime
root=Path(__file__).resolve().parent
src=root/'goodharvest.db'
if not src.exists():raise SystemExit('Start the app first.')
folder=root/'backups';folder.mkdir(exist_ok=True)
out=folder/('goodharvest-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.db')
with sqlite3.connect(src) as a,sqlite3.connect(out) as b:a.backup(b)
print(out)
