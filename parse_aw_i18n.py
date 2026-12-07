import re

s = open(r'C:\Users\Administrator\Downloads\aw_index.js', encoding='utf-8', errors='ignore').read()
# The file was downloaded to /tmp in Git Bash — fall back there
if len(s) < 1000:
    s = open('/tmp/aw_index.js', encoding='utf-8', errors='ignore').read()

print('file size:', len(s))

# Find all "title":"<chinese>" occurrences with 200 chars of context to guess the key
pat = re.compile(r'"title":"([\u4e00-\u9fff][^"]{0,24})"')
seen = set()
for m in pat.finditer(s):
    title = m.group(1)
    if title in seen:
        continue
    seen.add(title)
    ctx = s[max(0, m.start() - 120):m.start()]
    keys = re.findall(r'([A-Za-z][A-Za-z0-9_-]{1,30}):\{', ctx)
    key = keys[-1] if keys else '?'
    print(f'{key:28s} -> {title}')
