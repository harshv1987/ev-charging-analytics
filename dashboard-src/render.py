"""Embed only the validated aggregate data in the standalone page."""
from pathlib import Path

root = Path(__file__).resolve().parents[1]
data = (root / 'powerbi/dashboard_data.json').read_text()
for char in '&<>':
    data = data.replace(char, f'\\u{ord(char):04x}')
template = Path(__file__).with_name('dashboard_template.html').read_text()
(root / 'dashboard/index.html').write_text(template.replace('__DATA__', data))
