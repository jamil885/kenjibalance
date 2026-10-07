#!/usr/bin/env python3
from pathlib import Path
import hashlib,sys
for raw in sys.argv[1:]:
 p=Path(raw);h=hashlib.sha256(p.read_bytes()).hexdigest();print(f"{h}  {p.name}")
